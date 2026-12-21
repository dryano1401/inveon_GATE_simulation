/* Parameter controls (shared by the console and the service form) and the
 * service / advanced panel: full form, raw YAML, open by path, legacy
 * archive, rescan, session information. */
import {
  $, el, api, state, emit, fieldById, fieldDefaultRaw, valueOf, sameValue,
  clientHint, formValues, show, fmtNum,
} from "./util.js";

// ------------------------------------------------------------------ shared field controls
let uid = 0;

/** Set a field value and update every control bound to it. */
export function setValue(fid, raw, source) {
  state.values[fid] = raw;
  for (const input of document.querySelectorAll('[data-fid="' + CSS.escape(fid) + '"]')) {
    if (input !== source && input.value !== raw) input.value = raw;
  }
  markAll(fid);
  emit("values-changed", fid, source);
}

/** Refresh the "modified" marks and error hints of every control of a field. */
export function markAll(fid) {
  const f = fieldById(fid);
  if (!f) return;
  const raw = valueOf(fid);
  const mod = !sameValue(f, raw);
  const hint = clientHint(f, raw) || state.fieldErrors[fid] || "";
  for (const wrap of document.querySelectorAll('[data-fid-wrap="' + CSS.escape(fid) + '"]')) {
    wrap.classList.toggle("modified", mod);
    const b = wrap.querySelector(".badge-mod");
    if (b) b.hidden = !mod;
    const e = wrap.querySelector(".ferr");
    if (e) e.textContent = hint;
    for (const i of wrap.querySelectorAll("input, select")) i.setAttribute("aria-invalid", hint ? "true" : "false");
  }
}

export function markEverything() {
  for (const f of (state.detail && state.detail.fields) || []) if (!f.readonly) markAll(f.id);
}

/**
 * A labelled control for field ``f``. ``opts.label`` / ``opts.help``
 * replace the schema's label and help (console vocabulary); the schema
 * label is kept as a secondary line so the config key stays visible.
 */
export function fieldControl(f, opts) {
  opts = opts || {};
  const id = "c" + (++uid) + "-" + f.id.replace(/[^A-Za-z0-9_-]/g, "_");
  const helpId = "h-" + id, errId = "e-" + id;
  const val = valueOf(f.id);
  let input;
  if (f.readonly) {
    input = el("output", { id, class: "ro-value", text: val });
  } else if (f.type === "select") {
    input = el("select", { id });
    for (const o of f.options) input.append(el("option", { value: String(o), text: String(o) }));
    input.value = val;
  } else {
    const attrs = { id, value: val, spellcheck: "false", autocomplete: "off" };
    if (f.type === "number") { attrs.type = "number"; attrs.step = "any"; if (f.min !== null) attrs.min = f.min; }
    else if (f.type === "integer") { attrs.type = "number"; attrs.step = "1"; if (f.min !== null) attrs.min = f.min; }
    else if (f.type === "seed") { attrs.type = "text"; attrs.pattern = "auto|[0-9]+"; attrs.inputmode = "numeric"; }
    else attrs.type = "text";
    if (f.nullable) attrs.placeholder = "empty = as written";
    else attrs.required = true;
    input = el("input", attrs);
  }
  const help = opts.help !== undefined ? opts.help : f.help;
  input.setAttribute("aria-describedby", [help ? helpId : null, errId].filter(Boolean).join(" "));
  if (!f.readonly) {
    input.dataset.fid = f.id;
    const handler = () => setValue(f.id, input.value, input);
    input.addEventListener("input", handler);
    input.addEventListener("change", handler);
  }
  const label = el("label", { class: "field-label", for: id }, opts.label || f.label,
    el("span", { class: "badge-mod", hidden: true, text: "modified from protocol default" }));
  const control = el("div", { class: "control" }, input, opts.unit !== undefined ? (opts.unit ? el("span", { class: "unit", text: opts.unit }) : null) : (f.unit ? el("span", { class: "unit", text: f.unit }) : null));
  const wrap = el("div", { class: "field" + (opts.cls ? " " + opts.cls : "") }, label, control,
    opts.key ? el("p", { class: "keyname", text: f.path === f.id ? f.id : f.id + " (" + f.path + ")" }) : null,
    help ? el("p", { class: "help", id: helpId, text: help }) : null,
    el("p", { class: "ferr", id: errId, role: "alert" }));
  wrap.dataset.fidWrap = f.id;
  return wrap;
}

// ------------------------------------------------------------------ service form
export function renderServiceForm() {
  const d = state.detail;
  const box = $("fields");
  box.replaceChildren();
  if (!d) return;
  const groups = new Map();
  for (const f of d.fields || []) {
    if (!groups.has(f.group)) groups.set(f.group, []);
    groups.get(f.group).push(f);
  }
  for (const [g, fs] of groups) {
    const fsEl = el("fieldset", { class: "group" }, el("legend", { text: g }));
    for (const f of fs) fsEl.append(fieldControl(f, { key: true }));
    if (g === "Acquisition") fsEl.append(el("p", { class: "help", id: "derived-timing" }));
    box.append(fsEl);
  }
  $("yaml-text").value = d.yaml || "";
  $("resolved").textContent = d.resolved ? JSON.stringify(d.resolved, null, 2) : "";
  $("f-output-dir").value = "";
  $("validation").replaceChildren();
  setYamlMode(false);
  markEverything();
  for (const b of ["btn-validate", "btn-dry", "btn-run"]) $(b).disabled = !d.ok;
}

export function setYamlMode(on) {
  state.yamlMode = on;
  $("yaml-use").checked = on;
  $("yaml-mode-note").hidden = !on;
  for (const fs of document.querySelectorAll("#fields fieldset")) fs.disabled = on;
  emit("yaml-mode", on);
}

/** Request body for /api/validate and /api/jobs. */
export function requestBody(kind, extra) {
  const b = { protocol_id: state.detail.id };
  if (state.yamlMode) b.yaml = $("yaml-text").value;
  else b.overrides = formValues();
  if (kind) { b.kind = kind; b.output_dir = $("f-output-dir").value.trim() || null; }
  return Object.assign(b, extra || {});
}

export function showServiceValidation(r, title) {
  const box = $("validation");
  box.replaceChildren();
  const errs = (r.errors || []).slice();
  const fe = Object.entries(r.field_errors || {}).filter(([, v]) => !errs.includes(v)).map(([k, v]) => k + ": " + v);
  if (r.error && !errs.length && !fe.length) errs.push(r.error);
  if (errs.length || fe.length) {
    box.append(el("div", { class: "err-box", role: "alert", text: "Not valid:\n" + errs.concat(fe).join("\n") }));
  } else if (r.ok) {
    box.append(el("div", { class: "ok-box", text: title || "Valid: the configuration passes the project's validator (load_config)." }));
  }
  if (r.modified) box.append(modifiedList(r.modified, "Modified from protocol default (recorded in the saved YAML):"));
  if ($("yaml-text").value === "" && r.yaml) $("yaml-text").value = r.yaml;
}

export function modifiedList(mods, title) {
  if (!mods.length) return el("div", { class: "info-box small", text: "No changes from the protocol default." });
  const ul = el("ul", { class: "modlist" });
  for (const m of mods) ul.append(el("li", {}, el("code", { text: m.path }), ": ", m.removed ? "removed" : show(m.protocol) + " \u2192 " + show(m.new)));
  return el("div", { class: "info-box small" }, el("strong", { text: title }), ul);
}

export function updateDerivedTiming(ivs) {
  const p = $("derived-timing");
  if (!p) return;
  if (!Array.isArray(ivs) || !ivs.length) { p.textContent = ""; return; }
  const total = ivs.reduce((t, x) => t + (Number(x[1]) - Number(x[0])), 0);
  let txt = ivs.length + " run(s) / view(s), total acquisition " + fmtNum(total) + " s (simulated time).";
  const sp = valueOf("spect.head_orbit_speed_deg_per_s");
  if (fieldById("spect.head_orbit_speed_deg_per_s") && sp !== "") txt += " Orbit covered: " + fmtNum(Number(sp) * total) + " deg.";
  p.textContent = txt;
}

// ------------------------------------------------------------------ legacy, session, status
export function renderLegacy(lg) {
  const pill = $("legacy-pill");
  const box = $("legacy-status");
  box.replaceChildren();
  if (lg.valid) {
    pill.textContent = "legacy archive: found (" + lg.source + ")";
    pill.className = "pill ok";
    box.append(el("p", { class: "ok-box small", text: "OK: " + lg.path + " (" + lg.found.join(", ") + ", from " + lg.source + ")" }));
  } else {
    pill.textContent = lg.set ? "legacy archive: invalid" : "legacy archive: not set";
    pill.className = "pill bad";
    box.append(el("p", { class: "warn-box small", text: (lg.path ? lg.path + ": " : "") + lg.problems.join(" ") }));
  }
}

export function renderSession(s) {
  const info = $("session-info");
  info.replaceChildren();
  const kv = [
    ["Python", s.python],
    ["opengate", (s.opengate || "unknown") + (s.tested_opengate.includes(s.opengate) ? " (tested)" : " (untested)")],
    ["Geant4", s.geant4 || (s.geant4_state === "pending" ? "asking..." : "not known")],
    ["Work directory", s.work_dir],
    ["Config roots", s.config_roots.length ? s.config_roots.join("\n") : "none found"],
    ["Concurrent runs", String(s.max_jobs)],
  ];
  for (const [k, v] of kv) info.append(el("dt", { text: k }), el("dd", { text: v }));
}

// ------------------------------------------------------------------ wiring
export function wireService(hooks) {
  $("param-form").addEventListener("submit", (e) => e.preventDefault());
  $("yaml-load").addEventListener("click", async () => {
    const r = await api("/api/validate", { body: { protocol_id: state.detail.id, overrides: formValues() } });
    $("yaml-text").value = r.yaml || "";
    showServiceValidation(r);
  });
  $("yaml-use").addEventListener("change", (e) => setYamlMode(e.target.checked));
  $("yaml-text").addEventListener("input", () => { if (!state.yamlMode) setYamlMode(true); });
  $("btn-reset").addEventListener("click", () => hooks.reset());
  const guard = (fn) => async () => {
    const btns = ["btn-validate", "btn-dry", "btn-run"].map($);
    btns.forEach((b) => (b.disabled = true));
    try { await fn(); }
    catch (e) { $("validation").replaceChildren(el("div", { class: "err-box", role: "alert", text: String(e.message) })); }
    finally { btns.forEach((b) => (b.disabled = !(state.detail && state.detail.ok))); }
  };
  $("btn-validate").addEventListener("click", guard(async () => {
    const r = await api("/api/validate", { body: requestBody(null) });
    hooks.validated(r);
    showServiceValidation(r);
  }));
  $("btn-dry").addEventListener("click", guard(() => hooks.submit("dry_run")));
  $("btn-run").addEventListener("click", guard(() => hooks.submit("run")));
  $("path-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("path-error").textContent = "";
    try {
      const r = await api("/api/protocol/path", { body: { path: $("path-input").value.trim() } });
      if (r._status === 400) { $("path-error").textContent = r.error; return; }
      hooks.openDetail(r);
    } catch (err) { $("path-error").textContent = err.message; }
  });
  $("legacy-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("legacy-error").textContent = "";
    const r = await api("/api/legacy", { body: { path: $("legacy-input").value.trim() } });
    if (r._status === 400) { $("legacy-error").textContent = r.error; return; }
    state.status.legacy = r.legacy;
    renderLegacy(r.legacy);
    emit("legacy-changed");
  });
  $("legacy-clear").addEventListener("click", async () => {
    const r = await api("/api/legacy", { body: { path: null } });
    $("legacy-input").value = "";
    state.status.legacy = r.legacy;
    renderLegacy(r.legacy);
    emit("legacy-changed");
  });
  $("btn-rescan").addEventListener("click", async () => {
    const s = await api("/api/rescan", { body: {} });
    $("rescan-note").textContent = "Rescanned: " + s.counts.pet + " PET, " + s.counts.spect + " SPECT, " + s.counts.ct + " CT protocols.";
    hooks.rescanned(s);
  });
}

export { fieldDefaultRaw };
