"""GUI end to end: ``python run_gui.py`` + real smoke simulations via the HTTP API.

Starts the launcher from a temporary working directory with ``PYTHONPATH``
unset (the no-installation mode), so the GUI must find ``<repo>/src`` and
``<repo>/configs`` itself, and the simulations it spawns must import the
package from this checkout (checked through the materials-database path
recorded in each manifest). Then runs the PET, SPECT and CT smoke
configurations (CT: ``smoke.yaml`` with the legacy archive, otherwise the air
scan scaled down to 1e5 photons) and checks outputs and previews.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.geant4

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src"


class Api:
    def __init__(self, url: str) -> None:
        m = re.match(r"http://([^:/]+):(\d+)/\?token=(\S+)", url)
        assert m, url
        self.host, self.port, self.token = m.group(1), int(m.group(2)), m.group(3)

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=60)
        headers = {"Host": f"{self.host}:{self.port}", "X-Inveon-Token": self.token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        out = json.loads(r.read())
        conn.close()
        return r.status, out

    def pid(self, modality: str, rel: str) -> str:
        _, d = self.call("GET", f"/api/protocols?modality={modality}")
        return next(p["id"] for p in d["protocols"] if p["relpath"] == rel)

    def wait(self, jid: str, timeout: float = 900) -> dict[str, Any]:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            _, d = self.call("GET", f"/api/jobs/{jid}")
            if d["status"] not in ("queued", "running"):
                return d
            time.sleep(0.5)
        raise TimeoutError(jid)


@pytest.fixture(scope="module")
def gui(tmp_path_factory: pytest.TempPathFactory):
    cwd = tmp_path_factory.mktemp("gui_cwd")
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTHONPATH", "INVEON_CONFIG_DIR")
    }
    proc = subprocess.Popen(
        [
            sys.executable,
            str(REPO / "run_gui.py"),
            "--no-browser",
            "--port",
            "0",
            "--max-jobs",
            "2",
        ],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
    )
    url = None
    lines = []
    t0 = time.monotonic()
    while time.monotonic() - t0 < 60:
        line = proc.stdout.readline()
        if not line:
            break
        lines.append(line)
        m = re.search(r"(http://\S+)", line)
        if m:
            url = m.group(1)
            break
    assert url, "".join(lines)
    yield Api(url), cwd
    proc.terminate()
    try:
        proc.wait(timeout=30)
    finally:
        proc.stdout.close()


def _materials_path(job: dict[str, Any]) -> str:
    man = json.loads(
        (Path(job["output_dir"]) / "run_manifest.json").read_text(encoding="utf-8")
    )
    return next(f["path"] for f in man["input_files"] if f["path"].endswith(".db"))


def test_run_gui_starts_without_install_and_uses_this_checkout(gui) -> None:
    api, cwd = gui
    _, st = api.call("GET", "/api/status")
    assert Path(st["config_roots"][-1]) == (REPO / "configs").resolve()
    assert Path(st["work_dir"]) == (cwd / "inveon_runs").resolve()
    status, r = api.call(
        "POST",
        "/api/jobs",
        {"protocol_id": api.pid("pet", "pet/smoke.yaml"), "kind": "dry_run"},
    )
    assert status == 201, r
    job = api.wait(r["job"]["id"])
    assert job["status"] == "finished", job
    assert job["manifest"]["status"] == "built"
    assert job["manifest"]["expected_primaries_total"] == pytest.approx(2000.0)
    assert Path(_materials_path(job)).resolve().is_relative_to(SRC.resolve())


def test_smoke_runs_for_all_modalities(gui) -> None:
    api, _ = gui
    legacy = os.environ.get("INVEON_LEGACY_DIR")
    specs = [
        ("pet", "pet/smoke.yaml", {}),
        ("spect", "spect/smoke.yaml", {}),
        ("ct", "ct/smoke.yaml", {})
        if legacy
        else (
            "ct",
            "ct/air_scan.yaml",
            {"ct.source.activity_Bq": "100000", "seed": "7"},
        ),
    ]
    jobs = {}
    for mod, rel, ov in specs:
        status, r = api.call(
            "POST",
            "/api/jobs",
            {"protocol_id": api.pid(mod, rel), "kind": "run", "overrides": ov},
        )
        assert status == 201, r
        jobs[mod] = r["job"]["id"]
    for mod, jid in jobs.items():
        job = api.wait(jid)
        assert job["status"] == "finished", (mod, job)
        assert job["manifest"]["status"] == "completed"
        assert Path(_materials_path(job)).resolve().is_relative_to(SRC.resolve())
        files = {f["path"] for f in job["files"]["run"]}
        _, prev = api.call("GET", f"/api/jobs/{jid}/previews")
        kinds = [i["kind"] for i in prev["items"]]
        if mod == "pet":
            assert "output/pet.root" in files
            counts = next(i for i in prev["items"] if i["kind"] == "counts")["counts"]
            assert counts["Singles"] > 0 and "Coincidences" in counts
            assert "svg" in kinds
        elif mod == "spect":
            assert "output/projection_run0.bin" in files
            imgs = [i for i in prev["items"] if i["kind"] == "image"]
            assert {i["file"] for i in imgs} == {
                "projection_run0.bin",
                "projection_merged.bin",
            }
            assert all(i["png"].startswith("data:image/png;base64,") for i in imgs)
        else:
            assert "output/ct_counts.mha" in files
            imgs = [i for i in prev["items"] if i["kind"] == "image"]
            assert any(i["file"].startswith("ct_counts") for i in imgs)
            assert any(i["file"].startswith("ct_energy_keV") for i in imgs)
