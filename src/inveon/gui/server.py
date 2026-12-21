"""HTTP server of the GUI (standard library only).

:class:`GuiApp` holds the state (protocol catalogue, job manager, legacy
directory of the session) and implements every API route as a plain method
returning ``(status, payload)``; :func:`make_server` wraps it in a
:class:`http.server.ThreadingHTTPServer`. The app is importable and testable
without a browser.

Routes (all ``/api/*`` need the session token; see :mod:`.security`)::

    GET  /                          page (static)
    GET  /static/<name>             static assets (fixed list)
    GET  /api/status                versions, banner, legacy dir, roots
    GET  /api/protocols?modality=   protocol list
    GET  /api/protocol?id=          form schema + YAML of one protocol, schematic
                                    numbers, as-built geometry images
    GET  /api/geometry/image?name=  one whitelisted as-built geometry PNG
    POST /api/protocol/path         {path}: open a user-typed YAML file
    POST /api/legacy                {path}: legacy archive for this session
    POST /api/rescan                rescan the configuration roots
    POST /api/validate              {protocol_id, overrides | yaml}
    POST /api/jobs                  {protocol_id, overrides | yaml, kind, output_dir,
                                     study}
    GET  /api/jobs                  history
    GET  /api/jobs/<id>             job, manifest summary, files
    GET  /api/jobs/<id>/log?offset= log text from a byte offset
    POST /api/jobs/<id>/cancel      cancel
    GET  /api/jobs/<id>/previews    preview items
    GET  /api/jobs/<id>/text?root=&path=   small text file (JSON)
    GET  /api/jobs/<id>/file?root=&path=   download
"""

from __future__ import annotations

import argparse
import json
import logging
import mimetypes
import os
import re
import shutil
import sys
import threading
import webbrowser
from collections.abc import Callable, Mapping, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from . import TESTED_OPENGATE_VERSIONS, add_arguments, check_dependencies
from . import configs as gcfg
from . import console as con
from . import previews as pv
from . import security as sec
from .jobs import ACTIVE_STATES, CONFIG_FILE, Job, JobManager, default_command

__all__ = ["GuiApp", "add_arguments", "main", "make_server", "serve"]

log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"
_STATIC_FILES = {
    "index.html": "text/html; charset=utf-8",
    "app.js": "text/javascript; charset=utf-8",
    "util.js": "text/javascript; charset=utf-8",
    "schematic.js": "text/javascript; charset=utf-8",
    "service.js": "text/javascript; charset=utf-8",
    "review.js": "text/javascript; charset=utf-8",
    "app.css": "text/css; charset=utf-8",
}
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,160}$")
MAX_LOG_CHUNK = 256 * 1024
MAX_TEXT_BYTES = 1024 * 1024
STUDY_FILE = "study.json"
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

Response = tuple[int, Any]


class ApiError(Exception):
    """An error answered as JSON ``{"error": ...}``."""

    def __init__(self, status: int, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra


def _project_docs() -> dict[str, str | None]:
    root = gcfg.package_checkout_configs().parent / "project"
    out: dict[str, str | None] = {}
    for name in ("VALIDATION_RESULTS.md", "KNOWN_LIMITATIONS.md"):
        p = root / name
        out[name] = str(p) if p.is_file() else None
    return out


class GuiApp:
    """State and API of one GUI session."""

    def __init__(
        self,
        *,
        work_dir: str | Path,
        config_roots: Sequence[Path],
        max_jobs: int = 1,
        token: str | None = None,
        command_builder: Callable[[Job], list[str]] = default_command,
        grace_s: float = 10.0,
        legacy_dir: str | None = None,
    ) -> None:
        self.token = token or sec.new_token()
        self.work_dir = Path(work_dir).resolve()
        self.catalogue = gcfg.ProtocolCatalogue(config_roots)
        self._legacy_session: str | None = legacy_dir
        self._lock = threading.Lock()
        self.jobs = JobManager(
            self.work_dir,
            max_jobs=max_jobs,
            command_builder=command_builder,
            env_provider=self._child_env_extra,
            grace_s=grace_s,
            cwd=Path.cwd(),
        )
        self.allowed_hosts: frozenset[str] = frozenset()
        _, self.dep_warnings = check_dependencies()
        #: Geant4 version (None until :meth:`probe_geant4` has answered)
        self.geant4: str | None = None
        self.geant4_state = "not probed"

    def probe_geant4(self, timeout_s: float = 120.0) -> None:
        """Ask a child Python for the Geant4 version, in the background.

        A subprocess (same interpreter and package as the simulations) so
        that the GUI process never loads Geant4 itself.
        """
        from .jobs import child_env

        def run() -> None:
            import subprocess

            self.geant4_state = "pending"
            code = (
                "from inveon.core.manifest import geant4_version; "
                "print(geant4_version() or '')"
            )
            try:
                r = subprocess.run(
                    [sys.executable, "-c", code],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout_s,
                    env=child_env(),
                    stdin=subprocess.DEVNULL,
                )
                lines = r.stdout.strip().splitlines()
                v = lines[-1].strip() if r.returncode == 0 and lines else ""
            except (OSError, subprocess.SubprocessError):
                v = ""
            self.geant4 = v or None
            self.geant4_state = "done" if v else "unavailable"

        threading.Thread(target=run, daemon=True, name="geant4-probe").start()

    # ------------------------------------------------------------ helpers
    def set_bound_address(self, host: str, port: int) -> None:
        """Record the bound address (for the ``Host``/``Origin`` checks)."""
        self.allowed_hosts = sec.allowed_hosts(host, port)

    def legacy_dir(self) -> tuple[str | None, str | None]:
        """(path, source) of the legacy archive used for new jobs."""
        if self._legacy_session:
            return self._legacy_session, "session"
        # $INVEON_LEGACY_DIR, else the repository's extracted legacy/inveon
        from inveon.core.legacy import find_legacy_dir

        path, source = find_legacy_dir()
        return (str(path), source) if path is not None else (None, None)

    def _child_env_extra(self) -> dict[str, str]:
        path, _ = self.legacy_dir()
        return {"INVEON_LEGACY_DIR": path} if path else {}

    def _info(self, pid: Any) -> gcfg.ProtocolInfo:
        if not isinstance(pid, str):
            raise ApiError(400, "protocol_id is required")
        try:
            return self.catalogue.get(pid)
        except KeyError as exc:
            raise ApiError(
                404, "unknown protocol (rescan the configuration roots?)"
            ) from exc

    def _job(self, jid: str) -> Job:
        if not _JOB_ID_RE.match(jid):
            raise ApiError(400, "bad job id")
        try:
            return self.jobs.get(jid)
        except KeyError as exc:
            raise ApiError(404, "unknown job") from exc

    def _job_root(self, job: Job, root: str) -> Path:
        if root == "run":
            return Path(job.run_dir)
        if root == "out":
            return Path(job.output_dir)
        raise ApiError(400, "root must be 'run' or 'out'")

    # ------------------------------------------------------------ routes
    def status(self) -> Response:
        from inveon import __version__

        path, source = self.legacy_dir()
        try:
            from importlib import metadata

            og = metadata.version("opengate")
        except Exception:
            og = None
        return 200, {
            "version": __version__,
            "python": sys.executable,
            "platform": sys.platform,
            "opengate": og,
            "geant4": self.geant4,
            "geant4_state": self.geant4_state,
            "tested_opengate": list(TESTED_OPENGATE_VERSIONS),
            "dependency_warnings": self.dep_warnings,
            "work_dir": str(self.work_dir),
            "config_roots": [str(r) for r in self.catalogue.roots],
            "counts": {m: len(self.catalogue.list(m)) for m in gcfg.MODALITIES},
            "legacy": gcfg.legacy_status(path, source),
            "max_jobs": self.jobs.max_jobs,
            "large_primaries": gcfg.LARGE_PRIMARIES,
            "project_docs": _project_docs(),
        }

    def protocols(self, modality: str) -> Response:
        if modality not in gcfg.MODALITIES:
            raise ApiError(400, "modality must be pet, spect or ct")
        return 200, {
            "modality": modality,
            "roots": [str(r) for r in self.catalogue.roots],
            "protocols": [i.summary() for i in self.catalogue.list(modality)],
        }

    @staticmethod
    def _detail(info: gcfg.ProtocolInfo) -> dict[str, Any]:
        d = gcfg.protocol_detail(info)
        d["scanner"] = (
            con.scanner_constants(info.modality, d["resolved"])
            if d.get("resolved")
            else {}
        )
        d["geometry_images"] = con.geometry_images(info.path, info.modality)
        return d

    def protocol(self, pid: str) -> Response:
        return 200, self._detail(self._info(pid))

    def protocol_from_path(self, body: Mapping[str, Any]) -> Response:
        try:
            path = sec.validate_user_config_path(str(body.get("path") or ""))
            info = self.catalogue.add_explicit(path)
        except (sec.PathRejectedError, gcfg.ConfigError) as exc:
            raise ApiError(400, str(exc)) from exc
        return 200, self._detail(info)

    def geometry_image(self, name: str) -> Path:
        try:
            return con.geometry_image_path(name)
        except KeyError as exc:
            raise ApiError(404, "no such geometry image") from exc

    def set_legacy(self, body: Mapping[str, Any]) -> Response:
        value = body.get("path")
        if value in (None, ""):
            self._legacy_session = None
        else:
            st = gcfg.legacy_status(str(value), "session")
            if not st["valid"]:
                return 400, {"error": "; ".join(st["problems"]), "legacy": st}
            self._legacy_session = str(Path(str(value)).expanduser().resolve())
        path, source = self.legacy_dir()
        return 200, {"legacy": gcfg.legacy_status(path, source)}

    def _compose_args(self, body: Mapping[str, Any]) -> dict[str, Any]:
        overrides = body.get("overrides") or {}
        if not isinstance(overrides, Mapping):
            raise ApiError(400, "overrides must be an object")
        yaml_text = body.get("yaml")
        if yaml_text is not None and not isinstance(yaml_text, str):
            raise ApiError(400, "yaml must be a string")
        return {"overrides": dict(overrides), "yaml_text": yaml_text}

    def validate(self, body: Mapping[str, Any]) -> Response:
        info = self._info(body.get("protocol_id"))
        try:
            res = gcfg.compose(info, **self._compose_args(body))
        except (gcfg.ConfigError, OSError) as exc:
            raise ApiError(400, str(exc)) from exc
        out = res.to_json()
        if res.ok and res.config is not None:
            # schematic numbers of the edited configuration (e.g. swapped macros)
            out["scanner"] = con.scanner_constants(info.modality, res.config.to_dict())
        return 200, out

    def _output_dir(self, requested: Any, run_dir: Path) -> Path:
        if requested in (None, ""):
            return run_dir / "output"
        if not isinstance(requested, str) or "\x00" in requested:
            raise ApiError(400, "bad output directory")
        p = Path(requested).expanduser()
        if not p.is_absolute():
            p = self.work_dir / p
        p = p.resolve()
        if p.exists() and (not p.is_dir() or any(p.iterdir())):
            raise ApiError(
                400,
                f"output directory {p} exists and is not empty; choose a new or empty directory",
                field="output_dir",
            )
        return p

    def submit(self, body: Mapping[str, Any]) -> Response:
        info = self._info(body.get("protocol_id"))
        kind = body.get("kind", "run")
        if kind not in ("run", "dry_run"):
            raise ApiError(400, "kind must be 'run' or 'dry_run'")
        args = self._compose_args(body)
        try:
            study = con.study_from_body(body.get("study"))
        except con.StudyError as exc:
            raise ApiError(400, str(exc), field="study") from exc
        jid, run_dir = self.jobs.new_run_dir(
            info.modality, info.name, con.study_slug(study)
        )
        try:
            out = self._output_dir(body.get("output_dir"), run_dir)
            cfg_path = run_dir / CONFIG_FILE
            res = gcfg.compose(info, output_dir=str(out), write_to=cfg_path, **args)
        except ApiError:
            shutil.rmtree(run_dir, ignore_errors=True)
            raise
        except (gcfg.ConfigError, OSError) as exc:
            shutil.rmtree(run_dir, ignore_errors=True)
            raise ApiError(400, str(exc)) from exc
        if not res.ok:
            shutil.rmtree(run_dir, ignore_errors=True)
            return 400, {"error": "the configuration is invalid", **res.to_json()}
        job = Job(
            id=jid,
            kind=kind,
            modality=info.modality,
            protocol_name=info.name,
            protocol_path=str(info.path),
            run_dir=str(run_dir),
            output_dir=str(out),
            config_path=str(cfg_path),
            modified=res.modified,
            estimate=res.estimate,
            study=study,
        )
        if study is not None:
            # bookkeeping next to the run configuration; not read by the run
            (run_dir / STUDY_FILE).write_text(
                json.dumps({"study": study, "job": jid}, indent=1, ensure_ascii=False),
                encoding="utf-8",
            )
        self.jobs.submit(job)
        return 201, {"job": self.jobs.get(jid).to_json(), **res.to_json()}

    def job_list(self) -> Response:
        return 200, {
            "jobs": [j.to_json() for j in self.jobs.list()],
            "max_jobs": self.jobs.max_jobs,
        }

    def job_detail(self, jid: str) -> Response:
        job = self._job(jid)
        d = job.to_json()
        man = Path(job.output_dir) / "run_manifest.json"
        summary: dict[str, Any] | None = None
        if man.is_file():
            try:
                m = json.loads(man.read_text(encoding="utf-8"))
                summary = {
                    "status": m.get("status"),
                    "seed": m.get("seed"),
                    "expected_primaries_total": m.get("expected_primaries_total"),
                    "expected_primaries_per_run": m.get("expected_primaries_per_run"),
                    "wall_time_s": m.get("wall_time_s"),
                    "started_utc": m.get("started_utc"),
                    "finished_utc": m.get("finished_utc"),
                    "run_timing_intervals_s": m.get("run_timing_intervals_s"),
                    "geant4": (m.get("environment") or {}).get("geant4"),
                    "console": con.manifest_console(m),
                }
            except (OSError, json.JSONDecodeError) as exc:
                summary = {"error": f"unreadable manifest: {exc}"}
        d["manifest"] = summary
        d["files"] = {
            "run": pv.list_files(job.run_dir),
            "out": []
            if sec.is_within(
                Path(job.output_dir).resolve(), Path(job.run_dir).resolve()
            )
            else pv.list_files(job.output_dir),
        }
        return 200, d

    def job_log(self, jid: str, offset: int) -> Response:
        job = self._job(jid)
        text, new = "", max(offset, 0)
        try:
            with job.log_path.open("rb") as f:
                f.seek(new)
                chunk = f.read(MAX_LOG_CHUNK)
            new += len(chunk)
            text = _ANSI_RE.sub("", chunk.decode("utf-8", errors="replace"))
        except FileNotFoundError:
            pass
        return 200, {
            "text": text,
            "offset": new,
            "status": job.status,
            "elapsed_s": job.to_json()["elapsed_s"],
            "more": len(text) >= MAX_LOG_CHUNK,
        }

    def job_cancel(self, jid: str) -> Response:
        self._job(jid)
        return 200, {"job": self.jobs.cancel(jid).to_json()}

    def job_previews(self, jid: str) -> Response:
        job = self._job(jid)
        if job.status in ACTIVE_STATES:
            return 200, {"items": [], "pending": True}
        return 200, {"items": pv.previews_for(job.modality, job.output_dir)}

    def job_file(self, jid: str, root: str, rel: str) -> Path:
        job = self._job(jid)
        try:
            return sec.resolve_within(self._job_root(job, root), rel)
        except sec.PathRejectedError as exc:
            raise ApiError(404, str(exc)) from exc

    def job_text(self, jid: str, root: str, rel: str) -> Response:
        p = self.job_file(jid, root, rel)
        size = p.stat().st_size
        with p.open("rb") as f:
            data = f.read(MAX_TEXT_BYTES)
        return 200, {
            "path": rel,
            "size": size,
            "truncated": size > MAX_TEXT_BYTES,
            "text": _ANSI_RE.sub("", data.decode("utf-8", errors="replace")),
        }


# --------------------------------------------------------------------------
# HTTP layer
# --------------------------------------------------------------------------


#: An unread request body up to this size is read and dropped before an early
#: error response, so that the keep-alive connection stays usable; larger
#: ones close the connection.
_DRAIN_LIMIT = 2 * sec.MAX_BODY_BYTES + 1


def _handler_class(app: GuiApp) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "inveon-gui"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            # never log the query string (it may hold the token)
            msg = fmt % args
            log.debug("%s %s", self.address_string(), msg.split("?", 1)[0])

        def parse_request(self) -> bool:
            self._body_done = False
            return super().parse_request()

        def _discard_unread_body(self) -> None:
            """Before an early response: read the request body nobody read.

            On a keep-alive connection an unread body would otherwise be
            parsed as the next request. Bodies up to ``_DRAIN_LIMIT`` bytes
            are read and dropped; anything else closes the connection.
            """
            if getattr(self, "_body_done", True):
                return
            self._body_done = True
            if self.headers.get("Transfer-Encoding"):
                self.close_connection = True
                return
            length = (self.headers.get("Content-Length") or "0").strip()
            if not length.isdigit():
                self.close_connection = True
                return
            n = int(length)
            if n > _DRAIN_LIMIT:
                self.close_connection = True
                return
            while n > 0:
                chunk = self.rfile.read(min(n, 1 << 16))
                if not chunk:
                    self.close_connection = True
                    return
                n -= len(chunk)

        # ---------------------------------------------------- responses
        def _headers(
            self,
            status: int,
            ctype: str,
            length: int,
            extra: Mapping[str, str] | None = None,
        ) -> None:
            self._discard_unread_body()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", CSP)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()

        def _json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, default=str, allow_nan=False).encode("utf-8")
            self._headers(status, "application/json; charset=utf-8", len(body))
            self.wfile.write(body)

        def _error(self, status: int, message: str, **extra: Any) -> None:
            self._json(status, {"error": message, **extra})

        # ---------------------------------------------------- checks
        def _host_ok(self) -> bool:
            if not sec.check_host(self.headers.get("Host"), app.allowed_hosts):
                self._error(421, "unexpected Host header")
                return False
            if not sec.check_origin(self.headers.get("Origin"), app.allowed_hosts):
                self._error(403, "cross-origin request refused")
                return False
            return True

        def _token_ok(
            self, query: Mapping[str, list[str]], *, header_only: bool
        ) -> bool:
            given = self.headers.get("X-Inveon-Token")
            if given is None and not header_only:
                given = (query.get("token") or [None])[0]
            if not sec.check_token(app.token, given):
                self._error(401, "missing or wrong session token")
                return False
            return True

        def _body(self) -> dict[str, Any] | None:
            length = self.headers.get("Content-Length")
            if length is None or not length.isdigit():
                self._error(411, "Content-Length required")
                return None
            n = int(length)
            if n > sec.MAX_BODY_BYTES:
                self._error(413, "request body too large")
                return None
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip()
            if ctype != "application/json":
                self._error(415, "Content-Type must be application/json")
                return None
            raw = self.rfile.read(n)
            self._body_done = True
            try:
                data = json.loads(raw.decode("utf-8") or "{}")
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._error(400, "invalid JSON")
                return None
            if not isinstance(data, dict):
                self._error(400, "JSON body must be an object")
                return None
            return data

        # ---------------------------------------------------- dispatch
        def do_OPTIONS(self) -> None:
            self._error(403, "CORS is not supported")

        def do_PUT(self) -> None:
            self._error(405, "method not allowed")

        do_DELETE = do_PATCH = do_PUT  # noqa: N815 - http.server naming

        def do_GET(self) -> None:
            if not self._host_ok():
                return
            url = urlsplit(self.path)
            q = parse_qs(url.query)
            path = url.path
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path.startswith("/static/"):
                return self._static(path[len("/static/") :])
            if path == "/favicon.ico":
                return self._headers(204, "image/x-icon", 0)
            if not path.startswith("/api/"):
                return self._error(404, "not found")
            if not self._token_ok(q, header_only=False):
                return
            self._run(lambda: self._get_api(path, q))

        def do_POST(self) -> None:
            if not self._host_ok():
                return
            url = urlsplit(self.path)
            if not url.path.startswith("/api/"):
                return self._error(404, "not found")
            if not self._token_ok({}, header_only=True):
                return
            body = self._body()
            if body is None:
                return
            self._run(lambda: self._post_api(url.path, body))

        def _run(self, fn: Callable[[], Response | None]) -> None:
            try:
                res = fn()
            except ApiError as exc:
                return self._error(exc.status, exc.message, **exc.extra)
            except Exception as exc:  # pragma: no cover - defensive
                log.exception("internal error")
                return self._error(500, f"internal error: {type(exc).__name__}: {exc}")
            if res is not None:
                self._json(*res)

        def _static(self, name: str) -> None:
            if name not in _STATIC_FILES:
                return self._error(404, "not found")
            data = (STATIC_DIR / name).read_bytes()
            self._headers(200, _STATIC_FILES[name], len(data))
            self.wfile.write(data)

        def _get_api(self, path: str, q: Mapping[str, list[str]]) -> Response | None:
            def arg(name: str, default: str = "") -> str:
                return (q.get(name) or [default])[0]

            if path == "/api/status":
                return app.status()
            if path == "/api/protocols":
                return app.protocols(arg("modality"))
            if path == "/api/protocol":
                return app.protocol(arg("id"))
            if path == "/api/jobs":
                return app.job_list()
            if path == "/api/geometry/image":
                self._send_image(app.geometry_image(arg("name")))
                return None
            m = re.fullmatch(r"/api/jobs/([^/]+)(?:/(log|previews|text|file))?", path)
            if not m:
                raise ApiError(404, "not found")
            jid, sub = m.group(1), m.group(2)
            if sub is None:
                return app.job_detail(jid)
            if sub == "log":
                off = arg("offset", "0")
                return app.job_log(jid, int(off) if off.isdigit() else 0)
            if sub == "previews":
                return app.job_previews(jid)
            if sub == "text":
                return app.job_text(jid, arg("root", "run"), arg("path"))
            p = app.job_file(jid, arg("root", "run"), arg("path"))
            self._send_file(p)
            return None

        def _send_file(self, p: Path) -> None:
            ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/json",):
                ctype = "text/plain; charset=utf-8"
            size = p.stat().st_size
            disp = f"attachment; filename*=UTF-8''{quote(p.name)}"
            self._headers(200, ctype, size, {"Content-Disposition": disp})
            with p.open("rb") as f:
                shutil.copyfileobj(f, self.wfile, 1024 * 1024)

        def _send_image(self, p: Path) -> None:
            data = p.read_bytes()
            self._headers(200, "image/png", len(data))
            self.wfile.write(data)

        def _post_api(self, path: str, body: dict[str, Any]) -> Response:
            if path == "/api/validate":
                return app.validate(body)
            if path == "/api/jobs":
                return app.submit(body)
            if path == "/api/legacy":
                return app.set_legacy(body)
            if path == "/api/protocol/path":
                return app.protocol_from_path(body)
            if path == "/api/rescan":
                app.catalogue.refresh()
                return app.status()
            m = re.fullmatch(r"/api/jobs/([^/]+)/cancel", path)
            if m:
                return app.job_cancel(m.group(1))
            raise ApiError(404, "not found")

    return Handler


class GuiServer(ThreadingHTTPServer):
    """Threading HTTP server that owns a :class:`GuiApp`."""

    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request: Any, client_address: Any) -> None:
        # A client that goes away mid-response (browser tab closed, request
        # aborted; on Windows typically WinError 10053/10054) is not an
        # error of the server: log it instead of printing a traceback.
        exc = sys.exc_info()[1]
        if isinstance(exc, ConnectionError):
            log.debug("client %s disconnected: %s", client_address, exc)
            return
        super().handle_error(request, client_address)

    def __init__(self, addr: tuple[str, int], app: GuiApp) -> None:
        self.app = app
        super().__init__(addr, _handler_class(app))
        host, port = self.server_address[:2]
        app.set_bound_address(addr[0] or str(host), int(port))

    @property
    def url(self) -> str:
        port = self.server_address[1]
        h = self.app_host
        if ":" in h:
            h = f"[{h}]"
        return f"http://{h}:{port}/?token={self.app.token}"

    @property
    def app_host(self) -> str:
        host = str(self.server_address[0])
        return "127.0.0.1" if host in ("", "0.0.0.0") else host


def make_server(app: GuiApp, host: str = "127.0.0.1", port: int = 0) -> GuiServer:
    """Bind a server for ``app`` (port 0 = any free port)."""
    return GuiServer((host, port), app)


# --------------------------------------------------------------------------
# command line
# --------------------------------------------------------------------------


def serve(args: argparse.Namespace, *, out: Any = None) -> int:
    """Start the GUI from parsed :func:`add_arguments` options; blocks."""
    out = out or sys.stdout
    if args.max_jobs < 1:
        print("error: --max-jobs must be >= 1", file=sys.stderr)
        return 2
    roots = gcfg.default_config_roots(
        args.config_dir, os.environ.get("INVEON_CONFIG_DIR")
    )
    app = GuiApp(work_dir=args.work_dir, config_roots=roots, max_jobs=args.max_jobs)
    app.probe_geant4()
    try:
        server = make_server(app, args.host, args.port)
    except OSError as exc:
        print(f"error: cannot bind {args.host}:{args.port}: {exc}", file=sys.stderr)
        return 1
    if not sec.is_loopback(args.host):
        print(
            f"WARNING: listening on {args.host}, not on a loopback address. Anyone "
            "who can reach this address and has the URL token can start processes "
            "on this computer.",
            file=sys.stderr,
        )
    for w in app.dep_warnings:
        print(f"warning: {w}", file=sys.stderr)
    if not roots:
        print(
            "warning: no configuration directory found; use --config-dir or "
            "INVEON_CONFIG_DIR",
            file=sys.stderr,
        )
    print(f"inveon GUI: {server.url}", file=out, flush=True)
    print(f"work directory: {app.work_dir}", file=out, flush=True)
    print(
        "press Ctrl-C to stop (running simulations are terminated)",
        file=out,
        flush=True,
    )
    if not args.no_browser:
        try:
            webbrowser.open(server.url)
        except Exception as exc:  # pragma: no cover - environment dependent
            print(f"could not open a browser: {exc}", file=sys.stderr)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        print("stopping...", file=out, flush=True)
    finally:
        app.jobs.shutdown(grace_s=5.0)
        server.server_close()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """``python -m inveon.gui.server`` / ``run_gui.py`` entry point."""
    parser = argparse.ArgumentParser(
        prog="run_gui.py", description="Local web GUI for inveon simulations."
    )
    add_arguments(parser)
    parser.add_argument("-v", "--verbose", action="count", default=0)
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.WARNING - 10 * min(args.verbose, 2),
        format="%(levelname)s %(name)s: %(message)s",
    )
    return serve(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
