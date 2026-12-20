"""GUI in a real browser (node + Playwright, skipped when unavailable).

The server runs in-process with a fake simulation command, so no Geant4 is
needed: the page is loaded, the three modality tabs are switched, a dry run
is started and its result (status, log, manifest number) is checked.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest

from inveon.gui import server as sv
from inveon.gui.jobs import Job

REPO = Path(__file__).resolve().parents[2]


def _node_playwright() -> str | None:
    node = shutil.which("node")
    if node is None:
        return None
    try:
        r = subprocess.run(
            [node, "-e", "require('playwright')"], capture_output=True, timeout=60
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return node if r.returncode == 0 else None


NODE = _node_playwright()
pytestmark = pytest.mark.skipif(
    NODE is None, reason="node with playwright not available"
)


def fake_builder(job: Job) -> list[str]:
    code = (
        "import json, os, sys; out = sys.argv[1]; os.makedirs(out, exist_ok=True);"
        "json.dump({'status': 'built', 'expected_primaries_total': 1234.0},"
        " open(os.path.join(out, 'run_manifest.json'), 'w'));"
        "print('dry run done')"
    )
    return [sys.executable, "-c", code, job.output_dir]


SCRIPT = textwrap.dedent(
    """
    const { chromium } = require('playwright');
    (async () => {
      const browser = await chromium.launch();
      const page = await browser.newPage();
      const errors = [];
      page.on('pageerror', e => errors.push(String(e)));
      page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
      await page.goto(process.argv[2]);
      await page.waitForSelector('#detail-body:not([hidden])');
      const seen = {};
      for (const mod of ['spect', 'ct', 'pet']) {
        await page.click('#tab-' + mod);
        await page.waitForFunction(m => document.querySelector('#p-name').textContent === m + '_smoke', mod);
        seen[mod] = await page.textContent('#p-name');
      }
      await page.waitForLoadState('networkidle');
      await page.click('#btn-dry');
      await page.waitForFunction(() => document.querySelector('#job-status').textContent.startsWith('finished'), null, { timeout: 60000 });
      await page.waitForFunction(() => document.querySelector('#job-text').textContent.includes('dry run done'));
      const summary = await page.textContent('#job-summary');
      console.log(JSON.stringify({ seen, summary, errors }));
      await browser.close();
    })().catch(e => { console.error(e); process.exit(1); });
    """
)


def test_browser_tabs_and_dry_run(tmp_path: Path) -> None:
    app = sv.GuiApp(
        work_dir=tmp_path / "runs",
        config_roots=[REPO / "configs"],
        command_builder=fake_builder,
    )
    srv = sv.make_server(app)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    script = tmp_path / "check.js"
    script.write_text(SCRIPT, encoding="utf-8")
    try:
        r = subprocess.run(
            [NODE, str(script), srv.url],
            capture_output=True,
            text=True,
            timeout=180,
            cwd=tmp_path,
        )
    finally:
        srv.shutdown()
        app.jobs.shutdown(grace_s=1)
        srv.server_close()
    assert r.returncode == 0, r.stderr + r.stdout
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["seen"] == {"spect": "spect_smoke", "ct": "ct_smoke", "pet": "pet_smoke"}
    assert "1,234 (manifest)" in out["summary"]
    assert out["errors"] == []
