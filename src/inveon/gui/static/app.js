/* Inveon GUI front end: vanilla JavaScript, no external requests. */
"use strict";

(function () {
  // ------------------------------------------------------------------ token
  const params = new URLSearchParams(window.location.search);
  let token = params.get("token");
  if (token) {
    sessionStorage.setItem("inveon-token", token);
    window.history.replaceState(null, "", window.location.pathname);
  } else {
    token = sessionStorage.getItem("inveon-token") || "";
  }

  const $ = (id) => document.getElementById(id);
  const el = (tag, attrs, ...children) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else e.setAttribute(k, v === true ? "" : String(v));
    }
    for (const c of children) {
      if (c === null || c === undefined) continue;
      e.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return e;
  };

  const state = {
    modality: "pet",
    status: null,
    protocols: [],
    detail: null,
    fieldErrors: {},
    job: null,
    jobView: "log",
    logOffset: 0,
    logText: "",
    pollTimer: null,
    listTimer: null,
    lastFinal: null,
  };

  async function api(path, opts) {
    const o = Object.assign({ headers: {} }, opts || {});
    o.headers["X-Inveon-Token"] = token;
    if (o.body !== undefined) {
      o.method = o.method || "POST";
      o.headers["Content-Type"] = "application/json";
      o.body = JSON.stringify(o.body);
    }
    const r = await fetch(path, o);
    let data = null;
    try { data = await r.json(); } catch (e) { data = { error: "invalid response" }; }
    if (!r.ok && r.status !== 400) {
      const err = new Error((data && data.error) || ("HTTP " + r.status));
      err.status = r.status; err.data = data;
      throw err;
    }
    data._status = r.status;
    return data;
  }

  function fatal(msg) {
    const f = $("fatal");
    f.textContent = msg;
    f.hidden = false;
  }

  const fmtNum = (x) => {
    if (x === null || x === undefined || Number.isNaN(x)) return "n/a";
    const a = Math.abs(x);
    if (a !== 0 && (a >= 1e6 || a < 1e-3)) return x.toExponential(3);
    return Number(x.toPrecision(6)).toLocaleString("en-US");
  };
  const fmtSize = (n) => {
    if (n < 1024) return n + " B";
    const u = ["kB", "MB", "GB", "TB"];
    let i = -1;
    do { n /= 1024; i++; } while (n >= 1024 && i < u.length - 1);
    return n.toFixed(n < 10 ? 1 : 0) + " " + u[i];
  };
  const fmtElapsed = (s) => {
    if (s === null || s === undefined) return "";
    s = Math.round(s);
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
    return (h ? h + " h " : "") + (h || m ? m + " min " : "") + sec + " s";
  };
  const show = (v) => (v === null || v === undefined ? "" : (typeof v === "object" ? JSON.stringify(v) : String(v)));

  // ------------------------------------------------------------------ status
  async function loadStatus() {
    const s = await api("/api/status");
    state.status = s;
    $("version").textContent = "inveon-opengate " + s.version;
    const docs = s.project_docs || {};
    const paths = Object.values(docs).filter(Boolean);
    const dir = paths.length ? paths[0].replace(/[\\/][^\\/]+$/, "") : "";
    $("doc-paths").textContent = dir ? " (in " + dir + ")" : "";
    const dw = $("dep-warnings");
    if (s.dependency_warnings && s.dependency_warnings.length) {
      dw.textContent = s.dependency_warnings.join(" ");
      dw.hidden = false;
    } else dw.hidden = true;
    renderLegacy(s.legacy);
    const info = $("session-info");
    info.replaceChildren();
    const kv = [
      ["Python", s.python],
      ["opengate", (s.opengate || "unknown") + (s.tested_opengate.includes(s.opengate) ? " (tested)" : " (untested)")],
      ["Work directory", s.work_dir],
      ["Config roots", s.config_roots.length ? s.config_roots.join("\n") : "none found"],
      ["Concurrent runs", String(s.max_jobs)],
    ];
    for (const [k, v] of kv) info.append(el("dt", { text: k }), el("dd", { text: v }));
    $("jobs-note").textContent = "Run directories are kept in " + s.work_dir + ". At most " + s.max_jobs + " simulation(s) run at once; the others wait in the queue.";
  }

  function renderLegacy(lg) {
    const pill = $("legacy-pill");
    const box = $("legacy-status");
    box.replaceChildren();
    if (lg.valid) {
      pill.textContent = "legacy archive: set (" + lg.source + ")";
      pill.className = "pill ok";
      box.append(el("p", { class: "ok-box small", text: "OK: " + lg.path + " (" + lg.found.join(", ") + ", from " + lg.source + ")" }));
    } else {
      pill.textContent = lg.set ? "legacy archive: invalid" : "legacy archive: not set";
      pill.className = "pill bad";
      box.append(el("p", { class: "warn-box small", text: (lg.path ? lg.path + ": " : "") + lg.problems.join(" ") }));
    }
  }

  // ------------------------------------------------------------------ tabs
  function selectTab(mod, focus) {
    state.modality = mod;
    for (const b of document.querySelectorAll(".tabs [role=tab]")) {
      const on = b.dataset.mod === mod;
      b.setAttribute("aria-selected", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
      if (on && focus) b.focus();
    }
    $("panel").setAttribute("aria-labelledby", "tab-" + mod);
    loadProtocols();
  }

  function tabKeys(container, onSelect) {
    container.addEventListener("keydown", (ev) => {
      const tabs = Array.from(container.querySelectorAll("[role=tab]"));
      const i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      let j = null;
      if (ev.key === "ArrowRight") j = (i + 1) % tabs.length;
      else if (ev.key === "ArrowLeft") j = (i - 1 + tabs.length) % tabs.length;
      else if (ev.key === "Home") j = 0;
      else if (ev.key === "End") j = tabs.length - 1;
      if (j === null) return;
      ev.preventDefault();
      onSelect(tabs[j]);
    });
  }

  // ------------------------------------------------------------------ protocols
  async function loadProtocols() {
    const mod = state.modality;
    $("protocols-title").textContent = mod.toUpperCase() + " protocols";
    const d = await api("/api/protocols?modality=" + mod);
    if (state.modality !== mod) return;
    state.protocols = d.protocols;
    const none = $("no-configs");
    if (!d.protocols.length) {
      none.replaceChildren(
        el("strong", { text: "No " + mod.toUpperCase() + " configurations found." }),
        el("p", { class: "small", text: "Searched: " + (d.roots.length ? d.roots.join(", ") : "no configuration directory found") + "." }),
        el("p", { class: "small", text: "Start the GUI from the repository (it contains configs/), pass --config-dir DIR, set INVEON_CONFIG_DIR, or open a YAML file by path below." })
      );
      none.hidden = false;
    } else none.hidden = true;
    renderProtocolList();
    const keep = state.detail && state.detail.modality === mod ? state.detail.id : null;
    const first = d.protocols.find((p) => p.id === keep) || d.protocols[0];
    if (first) selectProtocol(first.id);
    else { state.detail = null; $("detail-body").hidden = true; $("detail-empty").hidden = false; }
  }

  function renderProtocolList() {
    const q = $("filter").value.trim().toLowerCase();
    const ul = $("protocol-list");
    ul.replaceChildren();
    let n = 0;
    for (const p of state.protocols) {
      const hay = (p.name + " " + p.relpath + " " + p.tags.join(" ") + " " + p.description).toLowerCase();
      if (q && !hay.includes(q)) continue;
      n++;
      const tags = el("span", { class: "tags" });
      for (const t of p.tags) tags.append(el("span", { class: "tag " + t, text: t }));
      if (p.needs_legacy === "yes") tags.append(el("span", { class: "tag legacy", text: "needs legacy archive" }));
      if (p.needs_legacy === "user_files") tags.append(el("span", { class: "tag legacy", text: "needs user files" }));
      const b = el("button", {
        type: "button",
        "aria-current": state.detail && state.detail.id === p.id ? "true" : "false",
        onclick: () => selectProtocol(p.id),
      }, el("span", { class: "pname", text: p.name }), el("span", { class: "prel", text: p.relpath }), tags);
      b.dataset.id = p.id;
      ul.append(el("li", {}, b));
    }
    $("protocol-count").textContent = n + " of " + state.protocols.length + " shown";
  }

  async function selectProtocol(id) {
    const d = await api("/api/protocol?id=" + encodeURIComponent(id));
    showDetail(d);
  }

  function showDetail(d) {
    state.detail = d;
    state.fieldErrors = {};
    for (const b of document.querySelectorAll("#protocol-list button")) {
      b.setAttribute("aria-current", b.dataset.id === d.id ? "true" : "false");
    }
    $("detail-empty").hidden = true;
    $("detail-body").hidden = false;
    $("p-name").textContent = d.name;
    const tags = $("p-tags");
    tags.replaceChildren();
    for (const t of d.tags) tags.append(el("span", { class: "tag " + t, text: t }));
    if (d.needs_legacy === "yes") tags.append(el("span", { class: "tag legacy", text: "needs legacy archive" }));
    if (d.needs_legacy === "user_files") tags.append(el("span", { class: "tag legacy", text: "needs user files" }));
    $("p-path").textContent = d.path;
    $("p-desc").textContent = d.description || "";
    $("p-header").textContent = d.header || "(no header comment)";
    $("p-header-box").hidden = !d.header;
    const perr = $("p-errors");
    if (!d.ok) { perr.textContent = "This protocol does not validate: " + d.errors.join("; "); perr.hidden = false; }
    else perr.hidden = true;
    $("yaml-text").value = d.yaml || "";
    $("yaml-use").checked = false;
    $("resolved").textContent = d.resolved ? JSON.stringify(d.resolved, null, 2) : "";
    $("f-output-dir").value = "";
    renderFields(d.fields || []);
    setYamlMode(false);
    renderEstimate(d.estimate, null);
    $("validation").replaceChildren();
    if (d.needs_legacy === "yes" && state.status && !state.status.legacy.valid) {
      $("validation").append(el("div", { class: "warn-box small", text: "This protocol reads files from the legacy archive, which is not set or not valid (see the Legacy archive panel). The run will fail without it." }));
    }
    for (const b of ["btn-validate", "btn-dry", "btn-run"]) $(b).disabled = !d.ok;
    if (state.modality !== d.modality) {
      // an explicitly opened file of another modality: switch tab without reloading
      state.modality = d.modality;
      for (const b of document.querySelectorAll(".tabs [role=tab]")) {
        const on = b.dataset.mod === d.modality;
        b.setAttribute("aria-selected", on ? "true" : "false");
        b.tabIndex = on ? 0 : -1;
      }
    }
  }

  // ------------------------------------------------------------------ form
  function fieldInput(f) {
    const id = "f-" + f.id.replace(/[^A-Za-z0-9_-]/g, "_");
    const helpId = "h-" + id;
    const errId = "e-" + id;
    let input;
    const val = f.default === null || f.default === undefined ? "" : (f.type === "intervals" ? JSON.stringify(f.default) : String(f.default));
    if (f.readonly) {
      input = el("output", { id: id, class: "ro-value", text: val });
    } else if (f.type === "select") {
      input = el("select", { id: id });
      for (const o of f.options) input.append(el("option", { value: String(o), text: String(o) }));
      input.value = val;
    } else {
      const attrs = { id: id, value: val, spellcheck: "false", autocomplete: "off" };
      if (f.type === "number") { attrs.type = "number"; attrs.step = "any"; if (f.min !== null) attrs.min = f.min; }
      else if (f.type === "integer") { attrs.type = "number"; attrs.step = "1"; if (f.min !== null) attrs.min = f.min; }
      else if (f.type === "seed") { attrs.type = "text"; attrs.pattern = "auto|[0-9]+"; attrs.inputmode = "numeric"; }
      else attrs.type = "text";
      if (f.nullable) attrs.placeholder = "empty = as written";
      else attrs.required = true;
      input = el("input", attrs);
    }
    const describedBy = [f.help ? helpId : null, errId].filter(Boolean).join(" ");
    input.setAttribute("aria-describedby", describedBy);
    input.dataset.fid = f.id;
    const label = el("label", { class: "field-label", for: id }, f.label, el("span", { class: "badge-mod", hidden: true, text: "modified from protocol default" }));
    const control = el("div", { class: "control" }, input, f.unit ? el("span", { class: "unit", text: f.unit }) : null);
    const wrap = el("div", { class: "field" }, label, control,
      f.help ? el("p", { class: "help", id: helpId, text: f.help }) : null,
      el("p", { class: "ferr", id: errId, role: "alert" }));
    wrap.dataset.fid = f.id;
    if (!f.readonly) {
      input.addEventListener("input", () => { markField(f, wrap, input); updateDerived(); });
      input.addEventListener("change", () => { markField(f, wrap, input); updateDerived(); });
    }
    return wrap;
  }

  function sameValue(f, raw) {
    const d = f.default;
    if (raw === "" || raw === null) return d === null || d === undefined || d === "";
    if (f.type === "number" || f.type === "integer") return d !== null && Number(raw) === Number(d);
    if (f.type === "intervals") {
      try { return JSON.stringify(JSON.parse(raw).map((p) => p.map(Number))) === JSON.stringify(d.map((p) => p.map(Number))); }
      catch (e) { return false; }
    }
    return String(raw) === String(d);
  }

  function clientHint(f, raw) {
    if (f.readonly) return "";
    if (raw === "") return f.nullable ? "" : "a value is required";
    if (f.type === "number" || f.type === "integer") {
      const x = Number(raw);
      if (!Number.isFinite(x)) return "expected a number";
      if (f.type === "integer" && !Number.isInteger(x)) return "expected an integer";
      if (f.min !== null && x < f.min) return "must be >= " + f.min;
    }
    if (f.type === "seed" && !/^(auto|[0-9]+)$/.test(raw.trim())) return "integer >= 0 or 'auto'";
    if (f.type === "intervals") {
      try {
        const v = JSON.parse(raw);
        if (!Array.isArray(v) || !v.length || !v.every((p) => Array.isArray(p) && p.length === 2)) return "expected [[start, stop], ...]";
      } catch (e) { return "expected [[start, stop], ...]"; }
    }
    return "";
  }

  function markField(f, wrap, input) {
    const raw = input.value;
    const mod = !sameValue(f, raw);
    wrap.classList.toggle("modified", mod);
    wrap.querySelector(".badge-mod").hidden = !mod;
    const hint = clientHint(f, raw) || state.fieldErrors[f.id] || "";
    wrap.querySelector(".ferr").textContent = hint;
    input.setAttribute("aria-invalid", hint ? "true" : "false");
  }

  function renderFields(fields) {
    const box = $("fields");
    box.replaceChildren();
    const groups = new Map();
    for (const f of fields) {
      if (!groups.has(f.group)) groups.set(f.group, []);
      groups.get(f.group).push(f);
    }
    for (const [g, fs] of groups) {
      const fsEl = el("fieldset", { class: "group" }, el("legend", { text: g }));
      for (const f of fs) fsEl.append(fieldInput(f));
      if (g === "Acquisition") fsEl.append(el("p", { class: "help", id: "derived-timing" }));
      box.append(fsEl);
    }
    updateDerived();
  }

  function formValues() {
    const out = {};
    for (const f of (state.detail && state.detail.fields) || []) {
      if (f.readonly) continue;
      const input = document.querySelector('#fields [data-fid="' + CSS.escape(f.id) + '"] input, #fields [data-fid="' + CSS.escape(f.id) + '"] select');
      if (input && !sameValue(f, input.value)) out[f.id] = input.value;
    }
    return out;
  }

  function currentInput(fid) {
    return document.querySelector('#fields [data-fid="' + CSS.escape(fid) + '"] input, #fields [data-fid="' + CSS.escape(fid) + '"] select');
  }

  function updateDerived() {
    const p = $("derived-timing");
    if (!p) return;
    let ivs = null;
    const iv = currentInput("timing.intervals_s");
    try {
      if (iv) ivs = JSON.parse(iv.value);
      else {
        const a = Number(currentInput("timing.start_s").value), b = Number(currentInput("timing.stop_s").value), s = Number(currentInput("timing.slice_s").value);
        const n = Math.round((b - a) / s);
        if (n >= 1 && Number.isFinite(n)) { ivs = []; for (let i = 0; i < n; i++) ivs.push([a + i * s, a + (i + 1) * s]); }
      }
    } catch (e) { ivs = null; }
    if (!Array.isArray(ivs) || !ivs.length) { p.textContent = ""; return; }
    const total = ivs.reduce((t, x) => t + (Number(x[1]) - Number(x[0])), 0);
    let txt = ivs.length + " run(s) / view(s), total acquisition " + fmtNum(total) + " s.";
    const sp = currentInput("spect.head_orbit_speed_deg_per_s");
    if (sp && sp.value !== "") txt += " Orbit covered: " + fmtNum(Number(sp.value) * total) + " deg.";
    p.textContent = txt;
  }

  function setYamlMode(on) {
    $("yaml-use").checked = on;
    $("yaml-mode-note").hidden = !on;
    for (const fs of document.querySelectorAll("#fields fieldset")) fs.disabled = on;
  }

  function requestBody(kind) {
    const b = { protocol_id: state.detail.id };
    if ($("yaml-use").checked) b.yaml = $("yaml-text").value;
    else b.overrides = formValues();
    if (kind) { b.kind = kind; b.output_dir = $("f-output-dir").value.trim() || null; }
    return b;
  }

  function renderEstimate(est, dry) {
    const box = $("estimate");
    box.replaceChildren();
    if (!est) return;
    const thr = est.threshold || 1e7;
    const value = dry !== null && dry !== undefined ? dry : est.value;
    const large = value !== null && value !== undefined && value > thr;
    const div = el("div", { class: "est" + (large ? " large" : "") });
    if (value !== null && value !== undefined) {
      div.append(el("div", {}, "Estimated primaries: ", el("span", { class: "big", text: fmtNum(value) })));
      div.append(el("div", { class: "small", text: dry !== null && dry !== undefined ? "From the dry run (simulation's expected_primaries())." : "Computed as " + est.method + "." }));
    } else {
      div.append(el("div", {}, "Estimated primaries: ", el("strong", { text: "not computed here" })));
      div.append(el("div", { class: "small", text: est.note + " The dry run writes expected_primaries_total to its manifest." }));
    }
    div.append(el("div", { class: "small", text: est.runs + " run(s), " + fmtNum(est.acquisition_time_s) + " s acquisition." }));
    if (large) div.append(el("p", { class: "small", text: "Warning: more than " + fmtNum(thr) + " primaries. A run of this size can take hours or days; consider a smaller activity or shorter time for a first test." }));
    box.append(div);
  }

  function showValidation(r, title) {
    const box = $("validation");
    box.replaceChildren();
    state.fieldErrors = r.field_errors || {};
    for (const f of state.detail.fields) {
      const wrap = document.querySelector('#fields [data-fid="' + CSS.escape(f.id) + '"]');
      if (wrap && !f.readonly) markField(f, wrap, wrap.querySelector("input, select"));
    }
    const errs = (r.errors || []).slice();
    const fe = Object.entries(r.field_errors || {}).filter(([k, v]) => !errs.includes(v)).map(([k, v]) => k + ": " + v);
    if (r.error && !errs.length && !fe.length) errs.push(r.error);
    if (errs.length || fe.length) {
      box.append(el("div", { class: "err-box", role: "alert", text: "Not valid:\n" + errs.concat(fe).join("\n") }));
    } else if (r.ok) {
      box.append(el("div", { class: "ok-box", text: title || "Valid: the configuration passes the project's validator (load_config)." }));
    }
    if (r.modified) {
      if (r.modified.length) {
        const ul = el("ul", { class: "modlist" });
        for (const m of r.modified) {
          ul.append(el("li", {}, el("code", { text: m.path }), ": ", m.removed ? "removed" : show(m.protocol) + " \u2192 " + show(m.new)));
        }
        box.append(el("div", { class: "info-box small" }, el("strong", { text: "Modified from protocol default (recorded in the saved YAML):" }), ul));
      } else {
        box.append(el("div", { class: "info-box small", text: "No changes from the protocol default." }));
      }
    }
    if (r.estimate) renderEstimate(r.estimate, null);
    if ($("yaml-text").value === "" && r.yaml) $("yaml-text").value = r.yaml;
  }

  async function doValidate() {
    const r = await api("/api/validate", { body: requestBody(null) });
    showValidation(r);
    return r;
  }

  async function doSubmit(kind) {
    const pre = await api("/api/validate", { body: requestBody(null) });
    showValidation(pre);
    if (!pre.ok) return;
    if (kind === "run" && pre.estimate && pre.estimate.large) {
      if (!window.confirm("About " + fmtNum(pre.estimate.value) + " primaries: this run can take hours or days. Start it?")) return;
    }
    const r = await api("/api/jobs", { body: requestBody(kind) });
    if (r._status !== 201) {
      showValidation(r);
      return;
    }
    showValidation(r, (kind === "dry_run" ? "Dry run" : "Run") + " queued: " + r.job.id);
    await loadJobs();
    openJob(r.job.id, true);
  }

  // ------------------------------------------------------------------ jobs
  async function loadJobs() {
    const d = await api("/api/jobs");
    const tb = $("jobs-table").querySelector("tbody");
    tb.replaceChildren();
    for (const j of d.jobs) {
      const tr = el("tr", { class: state.job && state.job.id === j.id ? "current" : "" },
        el("td", {}, el("span", { class: "status st-" + j.status, text: j.status })),
        el("td", { text: j.kind === "dry_run" ? "dry run" : "run" }),
        el("td", {}, el("strong", { text: j.protocol_name }), el("br"), el("span", { class: "small muted", text: j.modality.toUpperCase() + (j.modified.length ? ", " + j.modified.length + " change(s)" : "") })),
        el("td", { text: j.created.replace("T", " ").replace("Z", "") }),
        el("td", { class: "num", text: fmtElapsed(j.elapsed_s) }),
        el("td", {}, el("button", { type: "button", class: "btn", onclick: () => openJob(j.id, true), "aria-label": "Open run " + j.id, text: "Open" })));
      tb.append(tr);
    }
    $("jobs-empty").hidden = d.jobs.length > 0;
    const active = d.jobs.some((j) => j.status === "queued" || j.status === "running");
    clearTimeout(state.listTimer);
    if (active) state.listTimer = setTimeout(() => loadJobs().catch(() => {}), 3000);
  }

  async function openJob(id, scroll) {
    clearTimeout(state.pollTimer);
    const j = await api("/api/jobs/" + encodeURIComponent(id));
    const changed = !state.job || state.job.id !== id;
    state.job = j;
    if (changed) { state.logOffset = 0; state.logText = ""; state.jobView = "log"; state.lastFinal = null; }
    $("job").hidden = false;
    renderJob(j);
    if (scroll) $("job").scrollIntoView({ behavior: "smooth", block: "start" });
    await pollLog();
  }

  function renderJob(j) {
    $("job-title").textContent = (j.kind === "dry_run" ? "Dry run: " : "Run: ") + j.protocol_name;
    const st = $("job-status");
    st.textContent = j.status + (j.elapsed_s !== null ? " \u00b7 " + fmtElapsed(j.elapsed_s) : "");
    st.className = "status st-" + j.status;
    $("job-dir").textContent = j.run_dir;
    $("job-cancel").disabled = !(j.status === "queued" || j.status === "running");
    const dl = $("job-summary");
    dl.replaceChildren();
    const m = j.manifest || {};
    const rows = [
      ["Job", j.id],
      ["Modality", j.modality.toUpperCase()],
      ["Protocol", j.protocol_path],
      ["Output", j.output_dir],
      ["Return code", j.returncode === null ? "" : String(j.returncode)],
      ["Error", j.error || ""],
      ["Manifest status", m.status || ""],
      ["Seed used", m.seed ? String(m.seed.used) + " (requested " + m.seed.requested + ")" : ""],
      ["Expected primaries", m.expected_primaries_total !== undefined && m.expected_primaries_total !== null ? fmtNum(m.expected_primaries_total) + " (manifest)" : (j.estimate && j.estimate.value !== null ? fmtNum(j.estimate.value) + " (estimate)" : "")],
      ["Geant4 wall time", m.wall_time_s ? fmtElapsed(m.wall_time_s) : ""],
    ];
    for (const [k, v] of rows) if (v) dl.append(el("dt", { text: k }), el("dd", { text: v }));
    const mod = $("job-modified");
    mod.replaceChildren();
    if (j.modified && j.modified.length) {
      const ul = el("ul", { class: "modlist" });
      for (const x of j.modified) ul.append(el("li", {}, el("code", { text: x.path }), ": ", x.removed ? "removed" : show(x.protocol) + " \u2192 " + show(x.new)));
      mod.append(el("div", { class: "info-box small" }, el("strong", { text: "Modified from protocol default:" }), ul));
    }
    if (state.detail && j.kind === "dry_run" && j.status === "finished" && m.expected_primaries_total !== undefined && state.detail.path === j.protocol_path) {
      renderEstimate(state.detail.estimate || j.estimate, m.expected_primaries_total);
    }
    renderFiles(j);
  }

  function fileUrl(j, root, path) {
    return "/api/jobs/" + encodeURIComponent(j.id) + "/file?root=" + root + "&path=" + encodeURIComponent(path) + "&token=" + encodeURIComponent(token);
  }

  function renderFiles(j) {
    const tb = $("files-table").querySelector("tbody");
    tb.replaceChildren();
    const textLike = /\.(ya?ml|json|txt|log|stat|hdr|csv|md)$/i;
    for (const root of ["run", "out"]) {
      for (const f of (j.files && j.files[root]) || []) {
        const actions = el("td", {});
        if (textLike.test(f.path) && f.size < 1024 * 1024) {
          actions.append(el("button", { type: "button", class: "linkbtn", text: "view", "aria-label": "View " + f.path, onclick: () => viewFile(root, f.path) }));
        }
        actions.append(el("a", { href: fileUrl(j, root, f.path), download: "", text: "download", "aria-label": "Download " + f.path }));
        tb.append(el("tr", {}, el("td", { class: "file", text: (root === "out" ? "[output] " : "") + f.path }), el("td", { class: "num", text: fmtSize(f.size) }), actions));
      }
    }
  }

  async function viewFile(root, path) {
    const r = await api("/api/jobs/" + encodeURIComponent(state.job.id) + "/text?root=" + root + "&path=" + encodeURIComponent(path));
    state.jobView = "file";
    setSubtab("file");
    $("job-text").textContent = r.error ? r.error : (r.text + (r.truncated ? "\n[truncated at 1 MB]" : ""));
  }

  function setSubtab(view) {
    for (const b of document.querySelectorAll(".subtabs [role=tab]")) {
      const on = b.dataset.view === view;
      b.setAttribute("aria-selected", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
    }
  }

  async function showJobView(view) {
    state.jobView = view;
    setSubtab(view);
    const pre = $("job-text");
    if (view === "log") { pre.textContent = state.logText; pre.scrollTop = pre.scrollHeight; return; }
    if (view === "file") { pre.textContent = "Choose 'view' next to a file below."; return; }
    const path = view === "config" ? "config.yaml" : relOutput("run_manifest.json");
    const root = view === "manifest" && !manifestInRun() ? "out" : "run";
    try {
      const r = await api("/api/jobs/" + encodeURIComponent(state.job.id) + "/text?root=" + root + "&path=" + encodeURIComponent(path));
      pre.textContent = r.text !== undefined ? r.text : r.error;
    } catch (e) {
      pre.textContent = view === "manifest" ? "No manifest yet (written when the simulation ends)." : String(e.message);
    }
  }

  function manifestInRun() {
    const j = state.job;
    return j.output_dir.startsWith(j.run_dir);
  }
  function relOutput(name) {
    const j = state.job;
    if (!manifestInRun()) return name;
    let rel = j.output_dir.slice(j.run_dir.length).replace(/^[\\/]+/, "");
    return (rel ? rel.replace(/\\/g, "/") + "/" : "") + name;
  }

  async function pollLog() {
    const j = state.job;
    if (!j) return;
    let r;
    try {
      r = await api("/api/jobs/" + encodeURIComponent(j.id) + "/log?offset=" + state.logOffset);
    } catch (e) { return; }
    if (!state.job || state.job.id !== j.id) return;
    if (r.text) {
      state.logText += r.text;
      if (state.logText.length > 400000) state.logText = "[... earlier output trimmed ...]\n" + state.logText.slice(-300000);
      state.logOffset = r.offset;
      if (state.jobView === "log") {
        const pre = $("job-text");
        const atBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 40;
        pre.textContent = state.logText;
        if (atBottom) pre.scrollTop = pre.scrollHeight;
      }
    }
    const st = $("job-status");
    st.textContent = r.status + (r.elapsed_s !== null ? " \u00b7 " + fmtElapsed(r.elapsed_s) : "");
    st.className = "status st-" + r.status;
    $("job-cancel").disabled = !(r.status === "queued" || r.status === "running");
    if (r.status === "queued" || r.status === "running" || r.more) {
      $("previews").replaceChildren(el("p", { class: "muted small", text: "Previews appear when the run has ended." }));
      state.pollTimer = setTimeout(pollLog, r.more ? 50 : 1000);
    } else if (state.lastFinal !== j.id) {
      state.lastFinal = j.id;
      const d = await api("/api/jobs/" + encodeURIComponent(j.id));
      state.job = d;
      renderJob(d);
      loadJobs().catch(() => {});
      loadPreviews(d);
    }
  }

  async function loadPreviews(j) {
    const box = $("previews");
    box.replaceChildren(el("p", { class: "muted small", text: "Loading previews..." }));
    let r;
    try { r = await api("/api/jobs/" + encodeURIComponent(j.id) + "/previews"); }
    catch (e) { box.replaceChildren(el("p", { class: "error small", text: "Previews unavailable: " + e.message })); return; }
    box.replaceChildren();
    if (!r.items.length) box.append(el("p", { class: "muted small", text: "No previews." }));
    for (const it of r.items) {
      const fig = el("figure", { class: "preview" + (it.kind === "message" ? " message" : "") + (it.wide ? " wide" : "") }, el("figcaption", { text: it.title }));
      if (it.kind === "image") {
        fig.append(el("img", { src: it.png, alt: it.title + ", " + it.shape.join(" x ") + " pixels, linear grey scale" }));
        const scale = it.block > 1
          ? "Data range " + fmtNum(it.min) + " to " + fmtNum(it.max) + "; linear grey scale over the displayed block sums (black = " + fmtNum(it.display_min) + ", white = " + fmtNum(it.display_max) + ")"
          : "Linear grey scale: black = " + fmtNum(it.min) + ", white = " + fmtNum(it.max);
        fig.append(el("div", { class: "scale", text: scale + "; total " + fmtNum(it.sum) + (it.note ? ". " + it.note : "") }));
      } else if (it.kind === "svg") {
        const holder = el("div", {});
        holder.innerHTML = it.svg; // generated by the server from numbers only
        fig.append(holder, el("div", { class: "scale", text: it.note || "" }));
      } else if (it.kind === "counts") {
        const t = el("table", { class: "table counts" }, el("thead", {}, el("tr", {}, el("th", { scope: "col", text: "Tree" }), el("th", { scope: "col", class: "num", text: "Entries" }))));
        const tb = el("tbody");
        for (const [k, v] of Object.entries(it.counts)) tb.append(el("tr", {}, el("td", { text: k }), el("td", { class: "num", text: v.toLocaleString("en-US") })));
        t.append(tb);
        fig.append(t);
      } else {
        fig.append(el("p", { text: it.text }));
      }
      box.append(fig);
    }
  }

  // ------------------------------------------------------------------ wiring
  function wire() {
    for (const b of document.querySelectorAll(".tabs [role=tab]")) b.addEventListener("click", () => selectTab(b.dataset.mod, false));
    tabKeys(document.querySelector(".tabs"), (b) => selectTab(b.dataset.mod, true));
    for (const b of document.querySelectorAll(".subtabs [role=tab]")) b.addEventListener("click", () => showJobView(b.dataset.view));
    tabKeys(document.querySelector(".subtabs"), (b) => { b.focus(); showJobView(b.dataset.view); });
    $("filter").addEventListener("input", renderProtocolList);
    const guard = (fn) => async (ev) => {
      if (ev) ev.preventDefault();
      const btns = ["btn-validate", "btn-dry", "btn-run"].map($);
      btns.forEach((b) => (b.disabled = true));
      try { await fn(); }
      catch (e) { $("validation").replaceChildren(el("div", { class: "err-box", role: "alert", text: String(e.message) })); }
      finally { btns.forEach((b) => (b.disabled = !(state.detail && state.detail.ok))); }
    };
    $("btn-validate").addEventListener("click", guard(doValidate));
    $("btn-dry").addEventListener("click", guard(() => doSubmit("dry_run")));
    $("btn-run").addEventListener("click", guard(() => doSubmit("run")));
    $("btn-reset").addEventListener("click", () => state.detail && showDetail(state.detail));
    $("param-form").addEventListener("submit", (e) => e.preventDefault());
    $("yaml-load").addEventListener("click", async () => {
      const b = { protocol_id: state.detail.id, overrides: formValues() };
      const r = await api("/api/validate", { body: b });
      $("yaml-text").value = r.yaml || "";
      showValidation(r);
    });
    $("yaml-use").addEventListener("change", (e) => setYamlMode(e.target.checked));
    $("yaml-text").addEventListener("input", () => { if (!$("yaml-use").checked) setYamlMode(true); });
    $("path-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("path-error").textContent = "";
      try {
        const r = await api("/api/protocol/path", { body: { path: $("path-input").value.trim() } });
        if (r._status === 400) { $("path-error").textContent = r.error; return; }
        showDetail(r);
      } catch (err) { $("path-error").textContent = err.message; }
    });
    $("legacy-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("legacy-error").textContent = "";
      const r = await api("/api/legacy", { body: { path: $("legacy-input").value.trim() } });
      if (r._status === 400) { $("legacy-error").textContent = r.error; return; }
      state.status.legacy = r.legacy;
      renderLegacy(r.legacy);
    });
    $("legacy-clear").addEventListener("click", async () => {
      const r = await api("/api/legacy", { body: { path: null } });
      $("legacy-input").value = "";
      state.status.legacy = r.legacy;
      renderLegacy(r.legacy);
    });
    $("job-cancel").addEventListener("click", async () => {
      if (!state.job) return;
      await api("/api/jobs/" + encodeURIComponent(state.job.id) + "/cancel", { body: {} });
      loadJobs().catch(() => {});
    });
    $("job-close").addEventListener("click", () => { clearTimeout(state.pollTimer); state.job = null; $("job").hidden = true; loadJobs(); });
  }

  async function init() {
    wire();
    if (!token) { fatal("No session token: open the URL printed by 'inveon gui' (it contains ?token=...)."); return; }
    try {
      await loadStatus();
      await Promise.all([loadProtocols(), loadJobs()]);
    } catch (e) {
      fatal(e.status === 401 ? "The session token is not valid (the server was restarted?). Open the URL printed by 'inveon gui'." : "Cannot reach the GUI server: " + e.message);
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
