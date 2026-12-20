"""GUI HTTP server: token/Host/Origin enforcement, API, downloads (fake jobs)."""

from __future__ import annotations

import http.client
import json
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from inveon.gui import TESTED_OPENGATE_VERSIONS, check_dependencies
from inveon.gui import server as sv
from inveon.gui.jobs import Job

REPO = Path(__file__).resolve().parents[2]


def fake_builder(job: Job) -> list[str]:
    """Pretend to simulate: write a manifest and a file into the output dir."""
    code = (
        "import json, os, sys; out = sys.argv[1]; os.makedirs(out, exist_ok=True);"
        "json.dump({'status': 'built', 'expected_primaries_total': 2000.0},"
        " open(os.path.join(out, 'run_manifest.json'), 'w'));"
        "open(os.path.join(out, 'data.txt'), 'w').write('payload');"
        "print('fake simulate', sys.argv[2])"
    )
    return [sys.executable, "-c", code, job.output_dir, job.kind]


class Client:
    def __init__(self, server: sv.GuiServer) -> None:
        self.host, self.port = server.server_address[:2]
        self.token = server.app.token

    def request(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        token: str | None = "default",
        headers: dict[str, str] | None = None,
        raw: bytes | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=30)
        h = {"Host": f"127.0.0.1:{self.port}"}
        if token == "default":
            token = self.token
        if token:
            h["X-Inveon-Token"] = token
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        payload = r.read()
        conn.close()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, payload

    def json(
        self, method: str, path: str, body: Any = None, **kw: Any
    ) -> tuple[int, Any]:
        st, _, data = self.request(method, path, body, **kw)
        return st, json.loads(data)


@pytest.fixture
def served(tmp_path: Path) -> Iterator[tuple[sv.GuiServer, Client]]:
    app = sv.GuiApp(
        work_dir=tmp_path / "runs",
        config_roots=[REPO / "configs"],
        command_builder=fake_builder,
        grace_s=1.0,
    )
    srv = sv.make_server(app, "127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv, Client(srv)
    srv.shutdown()
    app.jobs.shutdown(grace_s=1)
    srv.server_close()


def _pid(c: Client, modality: str, rel: str) -> str:
    st, d = c.json("GET", f"/api/protocols?modality={modality}")
    assert st == 200
    return next(p["id"] for p in d["protocols"] if p["relpath"] == rel)


def _wait(c: Client, jid: str) -> dict[str, Any]:
    t0 = time.monotonic()
    while time.monotonic() - t0 < 30:
        _, d = c.json("GET", f"/api/jobs/{jid}")
        if d["status"] not in ("queued", "running"):
            return d
        time.sleep(0.05)
    raise TimeoutError(jid)


def test_token_required(served: tuple[sv.GuiServer, Client]) -> None:
    _, c = served
    assert c.request("GET", "/api/status", token=None)[0] == 401
    assert c.request("GET", "/api/status", token="wrong")[0] == 401
    assert c.request("GET", "/api/status")[0] == 200
    # query token works for GET (download links) ...
    st, _, _ = c.request("GET", f"/api/status?token={c.token}", token=None)
    assert st == 200
    # ... but not for POST (must be the header)
    st, _, _ = c.request("POST", f"/api/validate?token={c.token}", {"x": 1}, token=None)
    assert st == 401


def test_host_and_origin_checks(served: tuple[sv.GuiServer, Client]) -> None:
    _, c = served
    st, _, _ = c.request("GET", "/api/status", headers={"Host": "evil.example:80"})
    assert st == 421
    st, _, _ = c.request("GET", "/", headers={"Host": "evil.example"}, token=None)
    assert st == 421  # even the static page (DNS rebinding)
    st, _, _ = c.request(
        "POST", "/api/validate", {}, headers={"Origin": "http://evil.example"}
    )
    assert st == 403
    st, _, _ = c.request(
        "GET", "/api/status", headers={"Origin": f"http://localhost:{c.port}"}
    )
    assert st == 200
    assert c.request("OPTIONS", "/api/jobs")[0] == 403
    assert c.request("DELETE", "/api/jobs")[0] == 405


def test_body_limits(served: tuple[sv.GuiServer, Client]) -> None:
    _, c = served
    big = b"x" * (2 * 1024 * 1024 + 1)
    st, _, _ = c.request(
        "POST", "/api/validate", raw=big, headers={"Content-Type": "application/json"}
    )
    assert st == 413
    st, _, _ = c.request(
        "POST", "/api/validate", raw=b"{}", headers={"Content-Type": "text/plain"}
    )
    assert st == 415
    st, _, _ = c.request(
        "POST",
        "/api/validate",
        raw=b"[1]",
        headers={"Content-Type": "application/json"},
    )
    assert st == 400


def test_unread_body_is_not_parsed_as_next_request(
    served: tuple[sv.GuiServer, Client],
) -> None:
    """An early error (wrong token, body too large) must not leave the body
    on the keep-alive connection, where it would be read as a request."""
    _, c = served
    host = {"Host": f"127.0.0.1:{c.port}"}
    conn = http.client.HTTPConnection(c.host, c.port, timeout=30)
    try:
        smuggled = f"GET /api/status HTTP/1.1\r\nHost: 127.0.0.1:{c.port}\r\n\r\n"
        conn.request(
            "POST",
            "/api/validate",
            body=smuggled.encode(),
            headers={**host, "Content-Type": "application/json"},
        )
        r = conn.getresponse()
        r.read()
        assert r.status == 401
        conn.request("GET", "/api/status", headers={**host, "X-Inveon-Token": c.token})
        r = conn.getresponse()
        assert r.status == 200 and "counts" in json.loads(r.read())
        conn.request(
            "POST",
            "/api/validate",
            body=b"x" * (2 * 1024 * 1024 + 1),
            headers={
                **host,
                "X-Inveon-Token": c.token,
                "Content-Type": "application/json",
            },
        )
        r = conn.getresponse()
        r.read()
        assert r.status == 413
        conn.request("GET", "/api/status", headers={**host, "X-Inveon-Token": c.token})
        r = conn.getresponse()
        assert r.status == 200 and "counts" in json.loads(r.read())
    finally:
        conn.close()
    # a body too large to drain: answered, then the connection is closed
    conn = http.client.HTTPConnection(c.host, c.port, timeout=30)
    try:
        conn.putrequest("POST", "/api/validate", skip_host=True)
        for k, v in {
            **host,
            "X-Inveon-Token": c.token,
            "Content-Type": "application/json",
            "Content-Length": str(64 * 1024 * 1024),
        }.items():
            conn.putheader(k, v)
        conn.endheaders()
        r = conn.getresponse()
        r.read()
        assert r.status == 413
        assert r.getheader("Connection", "").lower() == "close"
    finally:
        conn.close()


def test_client_disconnect_is_not_printed_as_error(
    served: tuple[sv.GuiServer, Client], capsys: pytest.CaptureFixture[str]
) -> None:
    srv, _ = served
    for exc in (ConnectionResetError(10054, "reset"), BrokenPipeError()):
        try:
            raise exc
        except OSError:
            srv.handle_error(None, ("127.0.0.1", 1))
    assert capsys.readouterr().err == ""
    try:
        raise RuntimeError("real bug")
    except RuntimeError:
        srv.handle_error(None, ("127.0.0.1", 1))
    assert "RuntimeError: real bug" in capsys.readouterr().err


def test_static_page_and_headers(served: tuple[sv.GuiServer, Client]) -> None:
    _, c = served
    st, h, body = c.request("GET", "/", token=None)
    assert st == 200 and b"Inveon simulations" in body
    assert "default-src 'none'" in h["content-security-policy"]
    assert h["referrer-policy"] == "no-referrer"
    assert b"http://" not in body and b"https://" not in body  # no external resources
    for name in ("app.js", "app.css"):
        st, _, data = c.request("GET", f"/static/{name}", token=None)
        assert st == 200
        assert b"https://" not in data and b"http://" not in data
    assert c.request("GET", "/static/../server.py", token=None)[0] == 404


def test_status_protocols_and_detail(served: tuple[sv.GuiServer, Client]) -> None:
    _, c = served
    st, s = c.json("GET", "/api/status")
    assert st == 200 and s["counts"]["pet"] > 0 and s["counts"]["ct"] > 0
    assert s["max_jobs"] == 1
    for m in ("pet", "spect", "ct"):
        pid = _pid(c, m, f"{m}/smoke.yaml")
        st, d = c.json("GET", f"/api/protocol?id={pid}")
        assert st == 200 and d["ok"] and d["fields"]
    assert c.json("GET", "/api/protocols?modality=mri")[0] == 400
    assert c.json("GET", "/api/protocol?id=unknown")[0] == 404


def test_validate_reports_errors(served: tuple[sv.GuiServer, Client]) -> None:
    _, c = served
    pid = _pid(c, "pet", "pet/smoke.yaml")
    st, r = c.json(
        "POST",
        "/api/validate",
        {"protocol_id": pid, "overrides": {"pet.digitizer.energy_window_keV.1": "100"}},
    )
    assert st == 200 and not r["ok"]
    assert "high must be > low" in r["errors"][0]
    assert "pet.digitizer.energy_window_keV.1" in r["field_errors"]
    st, r = c.json(
        "POST", "/api/validate", {"protocol_id": pid, "overrides": {"seed": "5"}}
    )
    assert r["ok"] and r["modified"] == [{"path": "seed", "protocol": 12345, "new": 5}]


def test_job_lifecycle_and_downloads(
    served: tuple[sv.GuiServer, Client], tmp_path: Path
) -> None:
    _srv, c = served
    pid = _pid(c, "ct", "ct/air_scan.yaml")
    st, r = c.json(
        "POST",
        "/api/jobs",
        {
            "protocol_id": pid,
            "kind": "dry_run",
            "overrides": {"ct.source.activity_Bq": "1000"},
        },
    )
    assert st == 201, r
    jid = r["job"]["id"]
    d = _wait(c, jid)
    assert d["status"] == "finished"
    assert d["manifest"]["expected_primaries_total"] == 2000.0
    run_files = {f["path"] for f in d["files"]["run"]}
    assert {"config.yaml", "run.log", "output/data.txt"} <= run_files
    cfg_text = (Path(d["run_dir"]) / "config.yaml").read_text(encoding="utf-8")
    assert "ct.source.activity_Bq: 925000000.0 -> 1000" in cfg_text
    st, log = c.json("GET", f"/api/jobs/{jid}/log?offset=0")
    assert "fake simulate dry_run" in log["text"] and log["offset"] > 0
    st, log2 = c.json("GET", f"/api/jobs/{jid}/log?offset={log['offset']}")
    assert log2["text"] == ""
    st, h, body = c.request(
        "GET",
        f"/api/jobs/{jid}/file?root=run&path=output/data.txt",
        token=None,
        headers={},
    )
    assert st == 401
    st, h, body = c.request(
        "GET",
        f"/api/jobs/{jid}/file?root=run&path=output/data.txt&token={c.token}",
        token=None,
    )
    assert st == 200 and body == b"payload" and "attachment" in h["content-disposition"]
    for bad in (
        "../../etc/passwd",
        "/etc/passwd",
        "..%2F..%2Fjobs.json",
        "output/../../jobs.json",
    ):
        assert c.request("GET", f"/api/jobs/{jid}/file?root=run&path={bad}")[0] == 404
    assert c.request("GET", f"/api/jobs/{jid}/file?root=etc&path=x")[0] == 400
    st, t = c.json("GET", f"/api/jobs/{jid}/text?root=run&path=config.yaml")
    assert st == 200 and "Modified from protocol default" in t["text"]
    st, p = c.json("GET", f"/api/jobs/{jid}/previews")
    assert st == 200 and p["items"][0]["kind"] == "message"  # no CT images: graceful
    st, lst = c.json("GET", "/api/jobs")
    assert [j["id"] for j in lst["jobs"]] == [jid]
    assert c.json("GET", "/api/jobs/bad$id")[0] == 400
    assert c.json("GET", "/api/jobs/unknown")[0] == 404


def test_invalid_job_is_not_queued(served: tuple[sv.GuiServer, Client]) -> None:
    srv, c = served
    pid = _pid(c, "pet", "pet/smoke.yaml")
    st, r = c.json(
        "POST",
        "/api/jobs",
        {"protocol_id": pid, "kind": "run", "overrides": {"number_of_threads": "0"}},
    )
    assert st == 400 and r["errors"]
    assert c.json("GET", "/api/jobs")[1]["jobs"] == []
    assert not any(srv.app.work_dir.glob("*-pet-*"))  # run dir removed again
    st, r = c.json("POST", "/api/jobs", {"protocol_id": pid, "kind": "rm -rf"})
    assert st == 400


def test_output_dir_must_be_new_or_empty(
    served: tuple[sv.GuiServer, Client], tmp_path: Path
) -> None:
    _, c = served
    pid = _pid(c, "pet", "pet/smoke.yaml")
    full = tmp_path / "full"
    full.mkdir()
    (full / "x").write_text("x", encoding="utf-8")
    st, r = c.json(
        "POST",
        "/api/jobs",
        {"protocol_id": pid, "kind": "dry_run", "output_dir": str(full)},
    )
    assert st == 400 and "not empty" in r["error"]
    st, r = c.json(
        "POST",
        "/api/jobs",
        {
            "protocol_id": pid,
            "kind": "dry_run",
            "output_dir": str(tmp_path / "new_out"),
        },
    )
    assert st == 201
    d = _wait(c, r["job"]["id"])
    assert d["status"] == "finished"
    assert [f["path"] for f in d["files"]["out"]] == ["data.txt", "run_manifest.json"]
    st, _, body = c.request("GET", f"/api/jobs/{d['id']}/file?root=out&path=data.txt")
    assert st == 200 and body == b"payload"


def test_cancel_via_api(tmp_path: Path) -> None:
    def slow(job: Job) -> list[str]:
        return [
            sys.executable,
            "-c",
            "import time; print('x', flush=True); time.sleep(60)",
        ]

    app = sv.GuiApp(
        work_dir=tmp_path,
        config_roots=[REPO / "configs"],
        command_builder=slow,
        grace_s=1,
    )
    srv = sv.make_server(app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    c = Client(srv)
    try:
        pid = _pid(c, "pet", "pet/smoke.yaml")
        st, r = c.json("POST", "/api/jobs", {"protocol_id": pid, "kind": "run"})
        jid = r["job"]["id"]
        assert c.json("GET", f"/api/jobs/{jid}")[1]["status"] == "running"
        st, r = c.json("POST", f"/api/jobs/{jid}/cancel", {})
        assert st == 200
        assert _wait(c, jid)["status"] == "cancelled"
    finally:
        srv.shutdown()
        app.jobs.shutdown(grace_s=1)
        srv.server_close()


def test_legacy_and_explicit_path(
    served: tuple[sv.GuiServer, Client], tmp_path: Path
) -> None:
    srv, c = served
    st, r = c.json("POST", "/api/legacy", {"path": str(tmp_path / "nope")})
    assert st == 400
    leg = tmp_path / "legacy"
    (leg / "PET" / "data").mkdir(parents=True)
    (leg / "PET" / "data" / "GateMaterials.db").write_text("", encoding="utf-8")
    st, r = c.json("POST", "/api/legacy", {"path": str(leg)})
    assert st == 200 and r["legacy"]["valid"] and r["legacy"]["source"] == "session"
    assert srv.app._child_env_extra() == {"INVEON_LEGACY_DIR": str(leg.resolve())}
    st, r = c.json("POST", "/api/protocol/path", {"path": str(tmp_path / "x.txt")})
    assert st == 400
    y = tmp_path / "mine.yml"
    y.write_text(
        (REPO / "configs" / "spect" / "smoke.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    st, r = c.json("POST", "/api/protocol/path", {"path": str(y)})
    assert st == 200 and r["modality"] == "spect" and r["ok"]


def test_check_dependencies_reports_missing_and_versions() -> None:
    missing, warn = check_dependencies(
        find_spec=lambda m: None if m in ("itk", "uproot") else object(),
        version_of=lambda d: "9.9.9",
    )
    assert missing == ["itk", "uproot"]
    assert "9.9.9 is untested" in warn[0]
    missing, warn = check_dependencies(
        find_spec=lambda m: object(), version_of=lambda d: TESTED_OPENGATE_VERSIONS[0]
    )
    assert missing == [] and warn == []
    missing, warn = check_dependencies(
        find_spec=lambda m: object(), version_of=lambda d: None
    )
    assert "version is unknown" in warn[0]


def test_cli_has_gui_subcommand() -> None:
    from inveon.cli import build_parser

    args = build_parser().parse_args(
        ["gui", "--no-browser", "--port", "0", "--max-jobs", "2"]
    )
    assert args.no_browser and args.port == 0 and args.max_jobs == 2
    assert args.host == "127.0.0.1"
