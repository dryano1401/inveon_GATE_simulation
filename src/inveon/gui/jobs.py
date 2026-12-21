"""Job queue of the GUI: simulations run as subprocesses.

Each job runs ``sys.executable -m inveon.cli simulate <modality> --config
<run dir>/config.yaml --output-dir <output dir> [--dry-run]`` with an
argument list (never a shell). Output (stdout and stderr) goes to
``<run dir>/run.log``; the browser polls it. At most ``max_jobs`` jobs run at
the same time; the others wait in the queue.

The child gets ``PYTHONPATH`` with the directory that contains the imported
``inveon`` package prepended, so a GUI started from a source checkout
(``python run_gui.py``, no installation) launches simulations from the same
code.

Cancellation is cross-platform:

* POSIX: the child starts a new session (its own process group);
  ``SIGTERM`` is sent to the group, ``SIGKILL`` after a grace period.
* Windows: the child starts in a new process group
  (``CREATE_NEW_PROCESS_GROUP``); ``CTRL_BREAK_EVENT`` is sent first, then
  ``taskkill /T /F`` (whole tree) after the grace period, falling back to
  ``Popen.kill``.

The job history is a small JSON index (``<work dir>/jobs.json``) written
atomically.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import json
import logging
import os
import secrets
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

__all__ = [
    "ACTIVE_STATES",
    "FINAL_STATES",
    "Job",
    "JobManager",
    "child_env",
    "default_command",
    "package_parent",
    "popen_platform_kwargs",
    "terminate_tree",
]

log = logging.getLogger(__name__)

ACTIVE_STATES = ("queued", "running")
FINAL_STATES = ("finished", "failed", "cancelled", "interrupted")
INDEX_FILE = "jobs.json"
LOG_FILE = "run.log"
CONFIG_FILE = "config.yaml"


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Job:
    """One simulation (or dry run) launched from the GUI."""

    id: str
    kind: str  # "run" | "dry_run"
    modality: str
    protocol_name: str
    protocol_path: str
    run_dir: str
    output_dir: str
    config_path: str
    status: str = "queued"
    created: str = field(default_factory=_now)
    started: str | None = None
    finished: str | None = None
    started_epoch: float | None = None
    finished_epoch: float | None = None
    returncode: int | None = None
    command: list[str] = field(default_factory=list)
    modified: list[dict[str, Any]] = field(default_factory=list)
    estimate: dict[str, Any] | None = None
    error: str | None = None
    cancel_requested: bool = False
    pid: int | None = None
    #: study registration (bookkeeping only, never a simulation input)
    study: dict[str, str] | None = None

    @property
    def log_path(self) -> Path:
        return Path(self.run_dir) / LOG_FILE

    def to_json(self) -> dict[str, Any]:
        """JSON view including the elapsed time."""
        d = asdict(self)
        if self.started_epoch is not None:
            end = self.finished_epoch or time.time()
            d["elapsed_s"] = round(end - self.started_epoch, 1)
        else:
            d["elapsed_s"] = None
        return d

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> Job:
        names = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in d.items() if k in names})


CommandBuilder = Callable[[Job], list[str]]


def default_command(job: Job) -> list[str]:
    """``python -m inveon.cli simulate ...`` for a job (argument list)."""
    cmd = [
        sys.executable,
        "-m",
        "inveon.cli",
        "simulate",
        job.modality,
        "--config",
        job.config_path,
        "--output-dir",
        job.output_dir,
    ]
    if job.kind == "dry_run":
        cmd.append("--dry-run")
    return cmd


def package_parent() -> Path:
    """Directory containing the imported ``inveon`` package (``src`` in a checkout)."""
    import inveon

    return Path(inveon.__file__).resolve().parent.parent


def child_env(
    base: Mapping[str, str] | None = None, extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Environment of a simulation subprocess.

    ``PYTHONPATH`` gets :func:`package_parent` prepended (``os.pathsep``), so
    the child imports the same ``inveon`` as the GUI even without an
    installation; output is unbuffered UTF-8.
    """
    env = dict(os.environ if base is None else base)
    parent = str(package_parent())
    old = env.get("PYTHONPATH", "")
    parts = [p for p in old.split(os.pathsep) if p and p != parent]
    env["PYTHONPATH"] = os.pathsep.join([parent, *parts])
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if extra:
        env.update(extra)
    return env


def popen_platform_kwargs(os_name: str | None = None) -> dict[str, Any]:
    """``Popen`` keywords that put the child in its own process group."""
    if (os_name or os.name) == "nt":
        flag = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        return {"creationflags": flag}
    return {"start_new_session": True}


def _posix_signal_group(proc: subprocess.Popen[Any], sig: int) -> None:
    try:
        os.killpg(proc.pid, sig)  # pgid == pid with start_new_session
    except (ProcessLookupError, PermissionError):
        pass
    except OSError:
        proc.send_signal(sig)


def terminate_tree(
    proc: subprocess.Popen[Any],
    *,
    grace_s: float = 10.0,
    os_name: str | None = None,
    run: Callable[..., Any] = subprocess.run,
) -> str:
    """Stop a child and its descendants; returns how it was stopped.

    Gentle first (POSIX ``SIGTERM`` to the group, Windows
    ``CTRL_BREAK_EVENT``), then forceful after ``grace_s`` (POSIX ``SIGKILL``
    to the group, Windows ``taskkill /T /F`` then ``Popen.kill``).
    """
    if proc.poll() is not None:
        return "already exited"
    nt = (os_name or os.name) == "nt"
    if nt:
        brk = getattr(signal, "CTRL_BREAK_EVENT", None)
        try:
            if brk is not None:
                proc.send_signal(brk)
            else:
                proc.terminate()
        except (OSError, ValueError):
            proc.terminate()
    else:
        _posix_signal_group(proc, signal.SIGTERM)
    try:
        proc.wait(timeout=grace_s)
        return "terminated"
    except subprocess.TimeoutExpired:
        pass
    if nt:
        with contextlib.suppress(OSError):
            run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        if proc.poll() is None:
            proc.kill()
    else:
        _posix_signal_group(proc, getattr(signal, "SIGKILL", signal.SIGTERM))
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:  # pragma: no cover - defensive
        proc.kill()
    return "killed"


class JobManager:
    """Queue, launch, watch, cancel and remember simulation jobs."""

    def __init__(
        self,
        work_dir: str | Path,
        *,
        max_jobs: int = 1,
        command_builder: CommandBuilder = default_command,
        env_provider: Callable[[], Mapping[str, str]] | None = None,
        grace_s: float = 10.0,
        cwd: str | Path | None = None,
    ) -> None:
        if max_jobs < 1:
            raise ValueError("max_jobs must be >= 1")
        self.work_dir = Path(work_dir).resolve()
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.max_jobs = max_jobs
        self.command_builder = command_builder
        self.env_provider = env_provider or (lambda: {})
        self.grace_s = grace_s
        self.cwd = str(cwd) if cwd is not None else None
        self._lock = threading.RLock()
        self._jobs: dict[str, Job] = {}
        self._procs: dict[str, subprocess.Popen[Any]] = {}
        self._closed = False
        self._load_index()

    # ------------------------------------------------------------ index
    @property
    def index_path(self) -> Path:
        return self.work_dir / INDEX_FILE

    def _load_index(self) -> None:
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for d in data.get("jobs", []):
            try:
                job = Job.from_json(d)
            except TypeError:
                continue
            if job.status in ACTIVE_STATES:
                job.status = "interrupted"
                job.error = "the GUI server stopped while this job was active"
            self._jobs[job.id] = job

    def _save_index(self) -> None:
        with self._lock:
            payload = {
                "version": 1,
                "jobs": [asdict(j) for j in self._jobs.values()],
            }
            tmp = self.index_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
            os.replace(tmp, self.index_path)

    # ------------------------------------------------------------ API
    def new_run_dir(
        self, modality: str, name: str, label: str = ""
    ) -> tuple[str, Path]:
        """A fresh job id and its run directory under the work dir.

        ``label`` (a study name already reduced by
        :func:`inveon.gui.security.safe_path_component`) is put in front of
        the protocol name.
        """
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)[:60]
        lab = "".join(
            c if c.isascii() and (c.isalnum() or c in "-_.") else "_" for c in label
        )[:40]
        if lab:
            safe = f"{lab}-{safe}"
        jid = f"{stamp}-{modality}-{safe}-{secrets.token_hex(3)}"
        d = self.work_dir / jid
        d.mkdir(parents=True, exist_ok=False)
        return jid, d

    def submit(self, job: Job) -> Job:
        """Queue a job (its config must already be written)."""
        with self._lock:
            if self._closed:
                raise RuntimeError("the job manager is shut down")
            job.status = "queued"
            self._jobs[job.id] = job
            self._save_index()
        self._schedule()
        return job

    def get(self, jid: str) -> Job:
        with self._lock:
            return self._jobs[jid]

    def list(self) -> list[Job]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created, reverse=True)

    def running_count(self) -> int:
        with self._lock:
            return sum(1 for j in self._jobs.values() if j.status == "running")

    def cancel(self, jid: str) -> Job:
        """Cancel a queued job, or stop a running one (in the background)."""
        with self._lock:
            job = self._jobs[jid]
            if job.status == "queued":
                job.status = "cancelled"
                job.cancel_requested = True
                job.finished = _now()
                self._save_index()
                return job
            if job.status != "running":
                return job
            job.cancel_requested = True
            proc = self._procs.get(jid)
            self._save_index()
        if proc is not None:
            threading.Thread(
                target=terminate_tree,
                args=(proc,),
                kwargs={"grace_s": self.grace_s},
                daemon=True,
                name=f"cancel-{jid}",
            ).start()
        return job

    def wait(self, jid: str, timeout: float = 60.0) -> Job:
        """Block until a job is final (tests / scripts)."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            job = self.get(jid)
            if job.status in FINAL_STATES:
                return job
            time.sleep(0.05)
        raise TimeoutError(f"job {jid} still {self.get(jid).status}")

    def shutdown(self, grace_s: float | None = None) -> None:
        """Cancel queued jobs and stop running ones (Ctrl-C of the server)."""
        with self._lock:
            self._closed = True
            for j in self._jobs.values():
                if j.status == "queued":
                    j.status = "cancelled"
                    j.finished = _now()
                    j.cancel_requested = True
            procs = list(self._procs.items())
            for jid, _ in procs:
                self._jobs[jid].cancel_requested = True
            self._save_index()
        for _, p in procs:
            terminate_tree(p, grace_s=self.grace_s if grace_s is None else grace_s)
        deadline = time.monotonic() + 10
        while self._procs and time.monotonic() < deadline:
            time.sleep(0.05)

    # ------------------------------------------------------------ internals
    def _schedule(self) -> None:
        with self._lock:
            if self._closed:
                return
            queued = sorted(
                (j for j in self._jobs.values() if j.status == "queued"),
                key=lambda j: j.created,
            )
            free = self.max_jobs - self.running_count()
            for job in queued[: max(free, 0)]:
                self._launch(job)

    def _launch(self, job: Job) -> None:
        cmd = self.command_builder(job)
        job.command = list(cmd)
        try:
            logf = job.log_path.open("ab")
        except OSError as exc:
            job.status = "failed"
            job.error = f"cannot write the log: {exc}"
            job.finished = _now()
            self._save_index()
            return
        try:
            logf.write(f"$ {' '.join(cmd)}\n".encode())
            logf.flush()
            proc = subprocess.Popen(
                cmd,
                stdout=logf,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                cwd=self.cwd,
                env=child_env(extra=self.env_provider()),
                shell=False,
                **popen_platform_kwargs(),
            )
        except OSError as exc:
            job.status = "failed"
            job.error = f"could not start: {exc}"
            job.finished = _now()
            self._save_index()
            return
        finally:
            logf.close()  # the child holds its own handle
        job.status = "running"
        job.pid = proc.pid
        job.started = _now()
        job.started_epoch = time.time()
        self._procs[job.id] = proc
        self._save_index()
        threading.Thread(
            target=self._watch, args=(job.id, proc), daemon=True, name=f"job-{job.id}"
        ).start()

    def _watch(self, jid: str, proc: subprocess.Popen[Any]) -> None:
        rc = proc.wait()
        with self._lock:
            job = self._jobs[jid]
            job.returncode = rc
            job.finished = _now()
            job.finished_epoch = time.time()
            if job.cancel_requested:
                job.status = "cancelled"
            elif rc == 0:
                job.status = "finished"
            else:
                job.status = "failed"
                job.error = job.error or f"exit status {rc}"
            self._procs.pop(jid, None)
            self._save_index()
        self._schedule()
