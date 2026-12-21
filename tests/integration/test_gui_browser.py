"""GUI in a real browser (node + Playwright, skipped when unavailable).

The server runs in-process with a fake simulation command, so no Geant4 is
needed: the page is loaded, the three gantries are selected, an activity is
entered in microcurie, the prescan check (validate + dry run) and an
acquisition are run and their results (checklist, system state, log,
manifest number, study record) are checked, and service mode is opened.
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
      page.on('dialog', d => d.accept());
      await page.goto(process.argv[2]);
      await page.waitForSelector('#detail-body:not([hidden])');
      const seen = {};
      for (const mod of ['spect', 'ct', 'pet']) {
        await page.click('#gantry-' + mod);
        await page.waitForFunction(m => document.querySelector('#p-name').textContent === m + '_smoke', mod);
        seen[mod] = await page.textContent('#p-name');
      }
      await page.waitForLoadState('networkidle');
      // activity entry in microcurie: 2.7 uCi = 99 900 Bq exactly
      await page.selectOption('#act-pet_sources_0_activity_Bq-unit', '\u00b5Ci');
      await page.fill('#act-pet_sources_0_activity_Bq', '2.7');
      const written = await page.textContent('#act-pet_sources_0_activity_Bq-written');
      await page.fill('#study-name', 'Browser study');
      // prescan check = validate + dry run
      await page.click('#btn-check');
      await page.waitForFunction(() => document.querySelector('[data-check="build"]').dataset.result === 'pass', null, { timeout: 60000 });
      const checks = await page.$$eval('#checklist li', ls => ls.map(l => l.dataset.check + '=' + l.dataset.result));
      const prescan = await page.textContent('#prescan-extra');
      // acquisition with the fake command
      await page.click('#btn-start');
      await page.waitForFunction(() => document.querySelector('#sysstate-text').textContent === 'Completed', null, { timeout: 60000 });
      await page.click('#btn-review-current');
      await page.waitForFunction(() => document.querySelector('#job-text').textContent.includes('dry run done'));
      const summary = await page.textContent('#job-summary');
      const study = await page.textContent('#job-study');
      // service mode keeps the full form and the YAML editor
      await page.click('#service-toggle');
      const service = await page.isVisible('#yaml-text') || await page.isVisible('#advanced');
      const nfields = await page.$$eval('#fields [data-fid]', x => x.length);
      console.log(JSON.stringify({ seen, written, checks, prescan, summary, study, service, nfields, errors }));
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
    assert "99,900 Bq" in out["written"]
    assert "valid=pass" in out["checks"] and "build=pass" in out["checks"]
    assert "1,234" in out["prescan"]
    assert "1,234 (manifest)" in out["summary"]
    assert "Browser study" in out["study"]
    assert out["service"] and out["nfields"] > 5
    assert out["errors"] == []
