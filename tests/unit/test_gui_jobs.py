"""GUI job queue with a fake, fast command (no Geant4)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from inveon.gui import jobs as jm


def _job(mgr: jm.JobManager, name: str = "t", kind: str = "run") -> jm.Job:
    jid, run_dir = mgr.new_run_dir("pet", name)
    cfg = run_dir / jm.CONFIG_FILE
    cfg.write_text("x: 1\n", encoding="utf-8")
    return jm.Job(
        id=jid,
        kind=kind,
        modality="pet",
        protocol_name=name,
        protocol_path="/dev/null",
        run_dir=str(run_dir),
        output_dir=str(run_dir / "output"),
        config_path=str(cfg),
    )


def _builder(code: str):
    def build(job: jm.Job) -> list[str]:
        return [sys.executable, "-c", code, job.kind]

    return build


def test_job_finishes_and_logs(tmp_path: Path) -> None:
    code = "import sys, os; print('hello', sys.argv[1]); print(os.environ['PYTHONPATH'].split(os.pathsep)[0])"
    mgr = jm.JobManager(tmp_path, command_builder=_builder(code))
    job = mgr.submit(_job(mgr, kind="dry_run"))
    done = mgr.wait(job.id, timeout=30)
    assert done.status == "finished" and done.returncode == 0
    log = done.log_path.read_text(encoding="utf-8")
    assert "hello dry_run" in log
    assert str(jm.package_parent()) in log  # child gets the package dir first
    assert done.to_json()["elapsed_s"] is not None


def test_job_failure(tmp_path: Path) -> None:
    mgr = jm.JobManager(
        tmp_path, command_builder=_builder("import sys; print('boom'); sys.exit(3)")
    )
    done = mgr.wait(mgr.submit(_job(mgr)).id, timeout=30)
    assert done.status == "failed" and done.returncode == 3
    assert "exit status 3" in done.error


def test_cancel_running_and_queue(tmp_path: Path) -> None:
    code = "import time; print('start', flush=True); time.sleep(60)"
    mgr = jm.JobManager(
        tmp_path, command_builder=_builder(code), grace_s=2.0, max_jobs=1
    )
    a = mgr.submit(_job(mgr, "a"))
    b = mgr.submit(_job(mgr, "b"))
    assert mgr.get(a.id).status == "running"
    assert mgr.get(b.id).status == "queued"  # max_jobs = 1
    t0 = time.monotonic()
    while (
        "start" not in mgr.get(a.id).log_path.read_text(encoding="utf-8")
        and time.monotonic() - t0 < 20
    ):
        time.sleep(0.05)
    mgr.cancel(a.id)
    assert mgr.wait(a.id, timeout=30).status == "cancelled"
    assert time.monotonic() - t0 < 25
    # b starts after a ends; cancel it while running too
    t0 = time.monotonic()
    while mgr.get(b.id).status != "running" and time.monotonic() - t0 < 20:
        time.sleep(0.05)
    assert mgr.get(b.id).status == "running"
    mgr.cancel(b.id)
    assert mgr.wait(b.id, timeout=30).status == "cancelled"


def test_cancel_queued(tmp_path: Path) -> None:
    mgr = jm.JobManager(
        tmp_path, command_builder=_builder("import time; time.sleep(30)"), grace_s=1
    )
    a = mgr.submit(_job(mgr, "a"))
    b = mgr.submit(_job(mgr, "b"))
    assert mgr.cancel(b.id).status == "cancelled"
    mgr.shutdown(grace_s=1)
    assert mgr.get(a.id).status == "cancelled"
    with pytest.raises(RuntimeError):
        mgr.submit(_job(mgr, "c"))


def test_history_persists_and_marks_interrupted(tmp_path: Path) -> None:
    mgr = jm.JobManager(tmp_path, command_builder=_builder("print(1)"))
    done = mgr.wait(mgr.submit(_job(mgr)).id, timeout=30)
    data = json.loads((tmp_path / jm.INDEX_FILE).read_text(encoding="utf-8"))
    assert data["jobs"][0]["status"] == "finished"
    data["jobs"].append({**data["jobs"][0], "id": "x-running", "status": "running"})
    (tmp_path / jm.INDEX_FILE).write_text(json.dumps(data), encoding="utf-8")
    again = jm.JobManager(tmp_path)
    assert again.get(done.id).status == "finished"
    assert again.get("x-running").status == "interrupted"


def test_unstartable_command(tmp_path: Path) -> None:
    mgr = jm.JobManager(
        tmp_path, command_builder=lambda j: [str(tmp_path / "no-such-exe")]
    )
    job = mgr.submit(_job(mgr))
    assert mgr.get(job.id).status == "failed"
    assert "could not start" in mgr.get(job.id).error


def test_default_command_is_argument_list() -> None:
    job = jm.Job("i", "dry_run", "spect", "n", "p", "/r", "/r/out", "/r/config.yaml")
    cmd = jm.default_command(job)
    assert cmd[:4] == [sys.executable, "-m", "inveon.cli", "simulate"]
    assert cmd[4:] == [
        "spect",
        "--config",
        "/r/config.yaml",
        "--output-dir",
        "/r/out",
        "--dry-run",
    ]
    job.kind = "run"
    assert "--dry-run" not in jm.default_command(job)


def test_child_env_prepends_package_dir() -> None:
    env = jm.child_env(
        {"PYTHONPATH": os.pathsep.join(["/x", str(jm.package_parent())])}, {"A": "1"}
    )
    parts = env["PYTHONPATH"].split(os.pathsep)
    assert parts[0] == str(jm.package_parent())
    assert parts.count(str(jm.package_parent())) == 1 and "/x" in parts
    assert env["A"] == "1" and env["PYTHONUNBUFFERED"] == "1"


def test_popen_kwargs_both_platforms() -> None:
    assert jm.popen_platform_kwargs("posix") == {"start_new_session": True}
    nt = jm.popen_platform_kwargs("nt")
    assert nt["creationflags"] == getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)


class _FakeProc:
    def __init__(self, exits_on_gentle: bool) -> None:
        self.pid = 4242
        self.exits = exits_on_gentle
        self.signals: list[Any] = []
        self.killed = False
        self.terminated = False
        self.done = False

    def poll(self) -> int | None:
        return 0 if self.done else None

    def send_signal(self, sig: Any) -> None:
        self.signals.append(sig)
        if self.exits:
            self.done = True

    def terminate(self) -> None:
        self.terminated = True
        if self.exits:
            self.done = True

    def kill(self) -> None:
        self.killed = True
        self.done = True

    def wait(self, timeout: float | None = None) -> int:
        if not self.done:
            raise subprocess.TimeoutExpired("x", timeout or 0)
        return 0


def test_terminate_tree_windows_gentle() -> None:
    p = _FakeProc(exits_on_gentle=True)
    calls: list[Any] = []
    how = jm.terminate_tree(
        p, grace_s=0.01, os_name="nt", run=lambda *a, **k: calls.append(a)
    )
    assert how == "terminated"
    assert p.signals or p.terminated
    assert calls == []


def test_terminate_tree_windows_escalates_to_taskkill() -> None:
    p = _FakeProc(exits_on_gentle=False)
    calls: list[Any] = []
    how = jm.terminate_tree(
        p, grace_s=0.01, os_name="nt", run=lambda *a, **k: calls.append(a[0])
    )
    assert how == "killed"
    assert calls == [["taskkill", "/T", "/F", "/PID", "4242"]]
    assert p.killed  # taskkill was a no-op here: Popen.kill fallback


@pytest.mark.skipif(os.name == "nt", reason="POSIX process groups")
def test_terminate_tree_posix_kills_group(tmp_path: Path) -> None:
    # parent ignores SIGTERM and has a child: SIGKILL to the group stops both
    code = (
        "import signal, subprocess, sys, time;"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN);"
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
        "print(c.pid, flush=True); time.sleep(60)"
    )
    p = subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    child = int(p.stdout.readline())
    how = jm.terminate_tree(p, grace_s=0.5, os_name="posix")
    assert how == "killed"
    time.sleep(0.3)
    stat = Path(f"/proc/{child}/stat")
    if stat.exists():  # reparented orphan may stay a zombie until reaped by init
        assert stat.read_text(encoding="utf-8").split(")")[-1].split()[0] in ("Z", "X")
    else:
        with pytest.raises(ProcessLookupError):
            os.kill(child, 0)
    p.stdout.close()
