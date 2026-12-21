/* Inveon GUI: acquisition-console front end (vanilla JavaScript modules,
 * no external requests). The console edits the same parameter values as
 * the service form; every request goes through the existing API. */
import {
  $, el, api, state, on, emit, getToken, fmtNum, fmtClock, fmtSeconds, fieldById, valueOf,
  formValues, currentIntervals, phaseFromLog, jobConsoleState, STATE_TEXT, ACTIVITY_UNITS,
  toBq, fromBq, tidy,
} from "./util.js";
import {
  fieldControl, setValue, markEverything, renderServiceForm, requestBody, showServiceValidation,
  renderLegacy, renderSession, wireService, updateDerivedTiming, setYamlMode,
} from "./service.js";
import { drawSchematic, renderAsBuilt } from "./schematic.js";
import { loadJobs, openJob, wireReview, counterTable, statusText } from "./review.js";

function fatal(msg) {
  const f = $("fatal");
  f.textContent = msg;
  f.hidden = false;
}

// ------------------------------------------------------------------ status strip
let statusPolls = 0;
async function loadStatus() {
  const s = await api("/api/status");
  state.status = s;
  const og = (s.opengate || "unknown") + (s.tested_opengate.includes(s.opengate) ? " (tested)" : " (untested)");
  const g4 = s.geant4 ? s.geant4 : (s.geant4_state === "pending" ? "asking..." : "not known");
  $("software-line").textContent = "inveon-opengate " + s.version + " \u00b7 opengate " + og + " \u00b7 Geant4 " + g4;
  const docs = s.project_docs || {};
  const paths = Object.values(docs).filter(Boolean);
  const dir = paths.length ? paths[0].replace(/[\\/][^\\/]+$/, "") : "";
  $("doc-paths").textContent = dir ? " (in " + dir + ")" : "";
  const dw = $("dep-warnings");
  if (s.dependency_warnings && s.dependency_warnings.length) { dw.textContent = s.dependency_warnings.join(" "); dw.hidden = false; }
  else dw.hidden = true;
  renderLegacy(s.legacy);
  renderSession(s);
  $("jobs-note").textContent = "Each study is a run folder under " + s.work_dir + ". At most " + s.max_jobs + " simulation(s) run at once; the others wait in the queue.";
  if (s.geant4_state === "pending" && statusPolls++ < 40) setTimeout(() => loadStatus().catch(() => {}), 3000);
}

function updateSysState() {
  const box = $("sysstate");
  let st, sub = "";
  const cj = state.consoleJob;
  const pj = state.prescan && state.prescan.job;
  const active = (j) => j && (j.status === "queued" || j.status === "running");
  if (active(cj)) {
    st = jobConsoleState(cj, state.phase);
    sub = (cj.study && cj.study.name ? cj.study.name + " \u00b7 " : "") + cj.protocol_name;
    if (cj.status === "queued") sub += " \u00b7 queued, waiting for a free slot";
    if (cj.cancel_requested) sub += " \u00b7 abort requested";
  } else if (active(pj)) {
    st = "setup";
    sub = "prescan check (dry run) \u00b7 " + pj.protocol_name;
  } else if (cj && !state.ack) {
    st = jobConsoleState(cj, state.phase);
    sub = (cj.study && cj.study.name ? cj.study.name + " \u00b7 " : "") + cj.protocol_name;
    if (st === "fault" && cj.error) sub += " \u00b7 " + cj.error;
  } else if (state.detail && state.detail.ok && !state.invalid) {
    st = "ready";
    sub = state.detail.name;
  } else {
    st = "notready";
    sub = state.detail ? (state.detail.ok ? "the current parameters do not validate" : "the protocol does not validate") : "no protocol selected";
  }
  box.dataset.state = st;
  $("sysstate-text").textContent = STATE_TEXT[st];
  $("sysstate-sub").textContent = sub;
  // gantries in use
  const busy = new Set((state.jobs || []).filter(active).map((j) => j.modality));
  for (const b of document.querySelectorAll(".gantry")) b.dataset.busy = busy.has(b.dataset.mod) ? "true" : "false";
  const running = active(cj) || active(pj);
  $("btn-abort").disabled = !active(cj);
  $("btn-start").disabled = !(state.detail && state.detail.ok) || active(cj);
  $("btn-check").disabled = !(state.detail && state.detail.ok) || active(pj);
  $("btn-start").textContent = active(cj) ? "Acquisition running" : "Start acquisition";
  document.body.classList.toggle("is-running", !!running);
}

function acknowledge() {
  if (state.consoleJob && !["queued", "running"].includes(state.consoleJob.status)) state.ack = true;
  updateSysState();
}

// ------------------------------------------------------------------ gantry / protocols
function selectGantry(mod) {
  state.modality = mod;
  for (const b of document.querySelectorAll(".gantry")) b.setAttribute("aria-pressed", b.dataset.mod === mod ? "true" : "false");
  acknowledge();
  loadProtocols();
}

async function loadProtocols() {
  const mod = state.modality;
  const d = await api("/api/protocols?modality=" + mod);
  if (state.modality !== mod) return;
  state.protocols = d.protocols;
  const none = $("no-configs");
  if (!d.protocols.length) {
    none.replaceChildren(
      el("strong", { text: "No " + mod.toUpperCase() + " configurations found." }),
      el("p", { class: "small", text: "Searched: " + (d.roots.length ? d.roots.join(", ") : "no configuration directory found") + "." }),
      el("p", { class: "small", text: "Start the GUI from the repository (it contains configs/), pass --config-dir DIR, set INVEON_CONFIG_DIR, or open a YAML file by path in Service / advanced." }));
    none.hidden = false;
  } else none.hidden = true;
  renderProtocolList();
  const keep = state.detail && state.detail.modality === mod ? state.detail.id : null;
  const first = d.protocols.find((p) => p.id === keep) || d.protocols[0];
  if (first) await selectProtocol(first.id);
  else { state.detail = null; $("detail-body").hidden = true; $("detail-empty").hidden = false; renderAll(); }
}

function tagEls(p) {
  const out = [];
  for (const t of p.tags) out.push(el("span", { class: "tag " + t, text: t }));
  if (p.needs_legacy === "yes") out.push(el("span", { class: "tag legacy", text: "needs legacy archive" }));
  if (p.needs_legacy === "user_files") out.push(el("span", { class: "tag legacy", text: "needs user files" }));
  return out;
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
    const b = el("button", {
      type: "button",
      "aria-current": state.detail && state.detail.id === p.id ? "true" : "false",
      onclick: () => { acknowledge(); selectProtocol(p.id); },
    }, el("span", { class: "pname", text: p.name }), el("span", { class: "prel", text: p.relpath }), el("span", { class: "tags" }, ...tagEls(p)));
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
  state.values = {};
  state.fieldErrors = {};
  state.prescan = null;
  state.invalid = !d.ok;
  state.validation = null;
  state.scanner = d.scanner || {};
  for (const b of document.querySelectorAll("#protocol-list button")) b.setAttribute("aria-current", b.dataset.id === d.id ? "true" : "false");
  $("detail-empty").hidden = true;
  $("detail-body").hidden = false;
  $("p-name").textContent = d.name;
  $("p-tags").replaceChildren(...tagEls(d));
  $("p-path").textContent = d.path;
  $("p-desc").textContent = d.description || "";
  $("p-header").textContent = d.header || "(no header comment)";
  $("p-header-box").hidden = !d.header;
  const perr = $("p-errors");
  if (!d.ok) { perr.textContent = "This protocol does not validate: " + d.errors.join("; "); perr.hidden = false; }
  else perr.hidden = true;
  if (state.modality !== d.modality) {
    // a file opened by path of another modality: switch the gantry without reloading
    state.modality = d.modality;
    for (const b of document.querySelectorAll(".gantry")) b.setAttribute("aria-pressed", b.dataset.mod === d.modality ? "true" : "false");
  }
  renderServiceForm();
  renderAll();
}

function renderAll() {
  renderSubject();
  renderAcqParams();
  resetChecklist();
  renderEstimate(state.detail ? state.detail.estimate : null);
  drawSchematic();
  renderAsBuilt();
  updateDerived();
  updateSlug();
  updateSysState();
}

// ------------------------------------------------------------------ activity control
let activityRefreshers = [];
on("values-changed", (k, src) => { for (const [fid, fn] of activityRefreshers) if (fid === k) fn(src); });

function activityControl(fid, label, extraHelp) {
  const f = fieldById(fid);
  if (!f) return null;
  const id = "act-" + fid.replace(/[^A-Za-z0-9_-]/g, "_");
  const unitSel = el("select", { id: id + "-unit", "aria-label": label + " unit" });
  for (const u of Object.keys(ACTIVITY_UNITS)) unitSel.append(el("option", { value: u, text: u }));
  unitSel.value = "MBq";
  const input = el("input", { id, type: "number", step: "any", min: "0", autocomplete: "off", "aria-describedby": id + "-written " + id + "-err" });
  const written = el("p", { class: "written", id: id + "-written" });
  const refresh = (fromSource) => {
    const bq = valueOf(fid);
    if (fromSource !== input) input.value = bq === "" ? "" : String(fromBq(bq, unitSel.value));
    written.textContent = "Written to the configuration: " + (bq === "" ? "-" : Number(bq).toLocaleString("en-US", { maximumSignificantDigits: 12 })) + " Bq (" + f.path + ")";
  };
  input.addEventListener("input", () => {
    if (input.value === "") { setValue(fid, "", input); return; }
    const x = Number(input.value);
    setValue(fid, Number.isFinite(x) ? String(toBq(x, unitSel.value)) : input.value, input);
  });
  unitSel.addEventListener("change", () => refresh(null));
  activityRefreshers.push([fid, refresh]);
  const wrap = el("div", { class: "field activity" },
    el("label", { class: "field-label", for: id }, label, el("span", { class: "badge-mod", hidden: true, text: "modified from protocol default" })),
    el("div", { class: "control" }, input, unitSel),
    written,
    el("p", { class: "help", text: "1 MBq = 10^6 Bq; 1 \u00b5Ci = 0.037 MBq = 37 000 Bq (exact)." + (extraHelp ? " " + extraHelp : "") }),
    el("p", { class: "ferr", id: id + "-err", role: "alert" }));
  wrap.dataset.fidWrap = fid;
  refresh(null);
  return wrap;
}

function activityText(bq) {
  if (bq === null || bq === undefined) return "n/a";
  return fmtNum(tidy(bq / 1e6)) + " MBq (" + fmtNum(tidy(bq / 3.7e4)) + " \u00b5Ci)";
}

function kv(rows) {
  const dl = el("dl", { class: "kv small" });
  for (const [k, v] of rows) if (v !== null && v !== undefined && v !== "") dl.append(el("dt", { text: k }), el("dd", { text: v }));
  return dl;
}

// ------------------------------------------------------------------ 2 subject & source
function renderSubject() {
  activityRefreshers = [];
  const box = $("subject-body");
  box.replaceChildren();
  const d = state.detail;
  if (!d || !d.resolved) { box.append(el("p", { class: "muted small", text: d ? "Not available: the protocol does not validate." : "Select a protocol." })); return; }
  const r = d.resolved;
  if (d.modality === "pet") {
    const pet = r.pet;
    const ph = pet.phantom || {};
    box.append(el("h3", { text: "Subject (phantom)" }), kv([
      ["Phantom", ph.type],
      ["Image", ph.image],
      ["Label table", ph.label_table],
      ["Size", ph.size_mm ? ph.size_mm.join(" x ") + " mm" : null],
      ["Material", ph.material],
      ["Bed", state.scanner.bed ? "polyethylene bed (BED) of the " + state.scanner.variant + " geometry" : "no bed in the " + state.scanner.variant + " geometry"],
    ]));
    box.append(el("h3", { text: "Source" }));
    if (!pet.sources.length) box.append(el("p", { class: "small muted", text: "No source in this protocol." }));
    pet.sources.forEach((s, i) => {
      const card = el("div", { class: "source-card" });
      card.append(el("strong", { text: s.name + " (" + s.kind + ")" }), kv([
        ["Particle", s.particle],
        ["Half-life", s.half_life_s ? fmtNum(s.half_life_s) + " s (decay applied)" : "not set (no decay)"],
        ["Position", s.centre_mm ? s.centre_mm.join(", ") + " mm" : null],
        ["Radius / size", s.radius_mm ? s.radius_mm + " mm" : (s.size_mm ? s.size_mm.join(" x ") + " mm" : null)],
        ["Emission image", s.image],
      ]));
      const act = activityControl("pet.sources." + i + ".activity_Bq", "Activity");
      if (act) card.append(act);
      const scale = fieldById("pet.sources." + i + ".scale_Bq_per_value");
      if (scale) card.append(fieldControl(scale, { label: "Activity scale (voxel source)", help: "Activity = scale x sum of the emission image; the total is reported by the prescan check." }));
      box.append(card);
    });
    box.append(el("p", { class: "small muted", text: "The configuration has no isotope name for PET sources; the emitted particle and the half-life (if set) are what the simulation uses." }));
  } else if (d.modality === "spect") {
    const sp = r.spect;
    box.append(el("div", { id: "spect-sources" }));
    renderSpectSources();
    if (sp.test_source) {
      const ts = sp.test_source;
      const card = el("div", { class: "source-card" }, el("strong", { text: "Test source (test-only point source)" }), kv([
        ["Energy", fmtNum(ts.energy_kev) + " keV"],
        ["Position", ts.position_mm.join(", ") + " mm"],
        ["Replaces the macro sources", ts.replace_legacy_sources ? "yes" : "no"],
      ]));
      const act = activityControl("spect.test_source.activity_bq", "Activity");
      if (act) card.append(act);
      box.append(card);
    }
    if (sp.paper_sources && sp.paper_sources.length) box.append(el("p", { class: "small", text: "Sources defined by the protocol (paper_sources): " + sp.paper_sources.join(", ") + ". Their activity is set in the package; the prescan check reports the built sources." }));
    if (sp.paper_phantoms && sp.paper_phantoms.length) box.append(el("p", { class: "small", text: "Phantoms defined by the protocol (paper_phantoms): " + sp.paper_phantoms.join(", ") + "." }));
  } else {
    const ct = r.ct;
    const ph = ct.phantom || {};
    box.append(el("h3", { text: "Subject (phantom)" }), kv([
      ["Phantom", ph.type],
      ["Voxel image", ph.voxel ? ph.voxel.image : null],
      ["Label table", ph.voxel ? ph.voxel.label_table : null],
      ["Test object", ph.test_object ? JSON.stringify(ph.test_object) : null],
      ["Phantom box", ph.box_size_mm ? ph.box_size_mm.join(" x ") + " mm" : null],
    ]));
    const s = ct.source;
    box.append(el("h3", { text: "X-ray source" }), kv([
      ["Spectrum file", s.spectrum],
      ["Energy range", fmtNum(s.emin_keV) + " to " + fmtNum(s.emax_keV) + " keV"],
      ["Focal spot (half size)", s.focal_spot_half_mm.join(" x ") + " mm"],
      ["Position", s.centre_mm.join(", ") + " mm"],
    ]));
    const f = fieldById("ct.source.activity_Bq");
    if (f) box.append(fieldControl(f, { label: "Source output (photon emission rate)", unit: "photons/s", help: "Simulated photons per second, written as ct.source.activity_Bq. The configuration has no tube current or kVp; the spectrum file sets the energies." }));
  }
}

function renderSpectSources() {
  const box = $("spect-sources");
  if (!box) return;
  box.replaceChildren();
  const mi = (state.scanner && state.scanner.macros) || {};
  box.append(el("h3", { text: "Source and subject (replayed macros)" }));
  if (mi.error) { box.append(el("p", { class: "warn-box small", text: "The macros could not be read here: " + mi.error })); return; }
  const srcs = mi.sources || [];
  if (!srcs.length) box.append(el("p", { class: "small muted", text: "The replayed macros define no source." }));
  else {
    const t = el("table", { class: "table small" }, el("thead", {}, el("tr", {},
      el("th", { scope: "col", text: "Source" }), el("th", { scope: "col", text: "Emission" }), el("th", { scope: "col", class: "num", text: "Activity" }), el("th", { scope: "col", text: "Defined in" }))));
    const tb = el("tbody");
    for (const s of srcs) {
      const em = s.monoenergy_keV !== null ? s.particle + ", " + fmtNum(s.monoenergy_keV) + " keV" : s.particle + (s.spectrum_points ? ", spectrum of " + s.spectrum_points + " lines" : "");
      tb.append(el("tr", {}, el("td", { text: s.name }), el("td", { text: em }), el("td", { class: "num", text: activityText(s.activity_bq) }), el("td", { class: "mono small", text: s.source })));
    }
    t.append(tb);
    box.append(t);
    const total = srcs.reduce((a, s) => a + (s.activity_bq || 0), 0);
    box.append(el("p", { class: "small", text: "Total in the macros: " + activityText(total) + ". Read-only here: these activities are set in the legacy macros (not a configuration key)." }));
  }
  if (mi.missing && mi.missing.length) box.append(el("p", { class: "warn-box small", text: "Macros not in the archive (skipped): " + mi.missing.join(", ") }));
}

// ------------------------------------------------------------------ 3 acquisition parameters
const VOCAB = {
  pet: [
    ["Energy window", [
      ["pet.digitizer.energy_window_keV.0", "Lower level discriminator (LLD)"],
      ["pet.digitizer.energy_window_keV.1", "Upper level discriminator (ULD)"],
    ]],
    ["Coincidence", [
      ["pet.coincidence.prompt_window_ns", "Coincidence timing window"],
      ["pet.coincidence.multiples_policy", "Multiples policy"],
    ]],
  ],
  spect: [
    ["Collimator and orbit", [
      ["spect.collimator", "Collimator"],
      ["spect.ror_mm", "Radius of rotation (ROR)", "Empty = the head position written in the macros."],
      ["spect.heads", "Number of heads", "Empty = as in the macros."],
      ["spect.head_orbit_speed_deg_per_s", "Gantry rotation speed", "Empty = as in the macros. Each view (run) is taken at angle = speed x view start time."],
    ]],
    ["Energy window", [
      ["spect.digitizer", "Energy window (digitizer macro)", "The window limits are defined in this macro; they are shown below."],
    ]],
  ],
  ct: [
    ["Detector", [
      ["ct.detector.variant", "Detector"],
      ["ct.detector.extent", "Detector extent"],
      ["ct.output.rebin", "Projection rebin factor"],
    ]],
    ["X-ray cone", [
      ["ct.source.theta_deg.1", "Cone half-angle"],
      ["ct.source.axis_sign", "Source axis direction"],
    ]],
  ],
};

const TIMING = {
  pet: { start: "Scan start", stop: "Scan end", slice: "Frame length (one run per frame)", iv: "Frames (start, stop pairs)" },
  spect: { start: "Acquisition start", stop: "Acquisition end", slice: "Time per view (one run per view)", iv: "Views (start, stop pairs)" },
  ct: { start: "Exposure start", stop: "Exposure end", slice: "Exposure per projection (one run per projection)", iv: "Projections (start, stop pairs)" },
};

function group(title, ...children) {
  return el("fieldset", { class: "group" }, el("legend", { text: title }), ...children.filter(Boolean));
}

function renderAcqParams() {
  const box = $("acq-params");
  box.replaceChildren();
  const d = state.detail;
  if (!d || !d.ok) return;
  const mod = d.modality;
  const ctl = (fid, label, help) => { const f = fieldById(fid); return f ? fieldControl(f, { label, help }) : null; };
  for (const [title, items] of VOCAB[mod]) {
    box.append(group(title, ...items.map(([fid, label, help]) => ctl(fid, label, help))));
  }
  if (mod === "spect") box.append(el("div", { id: "spect-window" }));
  // timing in scanner terms
  const tv = TIMING[mod];
  const timing = fieldById("timing.intervals_s")
    ? group("Acquisition time (simulated)", ctl("timing.intervals_s", tv.iv), el("p", { class: "derived", id: "acq-derived" }))
    : group("Acquisition time (simulated)", ctl("timing.start_s", tv.start), ctl("timing.stop_s", tv.stop), ctl("timing.slice_s", tv.slice), el("p", { class: "derived", id: "acq-derived" }));
  box.append(timing);
  const r = d.resolved;
  box.append(group("Geometry",
    mod === "pet" ? ctl("pet.geometry_variant", "Scanner geometry variant") : null,
    ctl("geometry.mode", "Geometry mode"),
    ctl("geometry.clean_precedence", "Clean-geometry precedence")));
  box.append(group("Physics", ctl("physics.atomic_deexcitation", mod === "spect" ? "Atomic de-excitation (fluorescence, Auger, PIXE)" : "Atomic de-excitation"), ctl("physics.physics_list", "Physics list")));
  // fixed values of the protocol, read-only
  const fixed = [];
  if (mod === "pet") {
    const dg = r.pet.digitizer, co = r.pet.coincidence;
    fixed.push(["Energy resolution (blurring)", fmtNum(dg.blur_resolution * 100) + " % at " + fmtNum(dg.blur_reference_keV) + " keV"],
      ["Dead time", fmtNum(dg.dead_time_ns) + " ns, " + dg.dead_time_mode],
      ["Delayed window", fmtNum(co.delay_window_ns) + " ns, offset " + fmtNum(co.delay_offset_ns) + " ns"],
      ["Minimum sector difference", String(co.min_sector_difference)]);
  } else if (mod === "ct") {
    const s = r.ct.source;
    fixed.push(["Cone (theta)", s.theta_deg.join(" to ") + " deg"], ["Detector threshold", fmtNum(r.ct.digitizer.threshold_keV) + " keV"],
      ["Pixels", r.ct.detector.pixel_repeat.slice(0, 2).join(" x ") + " of " + r.ct.detector.pixel_size_mm.slice(0, 2).join(" x ") + " mm"]);
  } else {
    fixed.push(["Replayed macros", (r.spect.macros || []).map((m) => m.split("/").pop()).join(", ")]);
  }
  fixed.push(["Random seed", String(r.seed)], ["Threads", String(r.number_of_threads)]);
  box.append(el("details", { class: "fixed" }, el("summary", { text: "Fixed in this protocol (change in Service / advanced)" }), kv(fixed)));
  box.append(el("div", { id: "acq-validation", class: "validation", "aria-live": "polite" }));
  if (mod === "spect") renderSpectWindow();
  lockForYaml();
  markEverything();
}

function renderSpectWindow() {
  const box = $("spect-window");
  if (!box) return;
  const mi = (state.scanner && state.scanner.macros) || {};
  const pre = state.prescan && state.prescan.console && state.prescan.console.spect;
  box.replaceChildren();
  const rows = [];
  if (mi.energy_window_keV) rows.push(["Energy window (macros)", fmtNum(mi.energy_window_keV[0]) + " to " + fmtNum(mi.energy_window_keV[1]) + " keV (" + mi.energy_window_source.map((x) => x.split("/").pop()).join(", ") + ")"]);
  if (pre && pre.energy_window_keV) rows.push(["Energy window (prescan)", fmtNum(pre.energy_window_keV[0]) + " to " + fmtNum(pre.energy_window_keV[1]) + " keV"]);
  if (mi.heads !== undefined) rows.push(["Heads in the macros", String(mi.heads)]);
  if (mi.head_translation_mm !== undefined) rows.push(["Head position in the macros", fmtNum(mi.head_translation_mm) + " mm (" + mi.head_translation_source.split("/").pop() + ")"]);
  const orb = mi.orbit_speeds_deg_per_s || {};
  for (const [v, s] of Object.entries(orb)) rows.push(["Orbit of " + v + " (macros)", fmtNum(s) + " deg/s"]);
  const ivs = currentIntervals();
  if (ivs.length) rows.push(["Views", ivs.length + " of " + fmtSeconds(ivs[0][1] - ivs[0][0]) + (ivs.length > 1 ? " each" : "")]);
  box.append(kv(rows));
}

function lockForYaml() {
  $("yaml-lock").hidden = !state.yamlMode;
  for (const fs of document.querySelectorAll("#acq-params fieldset, #subject-body .field")) {
    if (fs.tagName === "FIELDSET") fs.disabled = state.yamlMode;
    else for (const i of fs.querySelectorAll("input, select")) i.disabled = state.yamlMode;
  }
}

function updateDerived() {
  const ivs = currentIntervals();
  updateDerivedTiming(ivs);
  const p = $("acq-derived");
  if (p) {
    if (!ivs.length) p.textContent = "Frames cannot be derived from these values.";
    else {
      const total = ivs.reduce((t, x) => t + (Number(x[1]) - Number(x[0])), 0);
      const what = state.modality === "spect" ? "view(s)" : state.modality === "ct" ? "projection(s)" : "frame(s)";
      p.textContent = "Scan duration " + fmtSeconds(total) + " of simulated time in " + ivs.length + " " + what + ".";
    }
  }
}

// ------------------------------------------------------------------ live validation
let valTimer = null;
let valSeq = 0;
function scheduleValidate() {
  clearTimeout(valTimer);
  valTimer = setTimeout(() => liveValidate().catch(() => {}), 450);
}

async function liveValidate() {
  if (!state.detail || !state.detail.ok) return null;
  const seq = ++valSeq;
  const r = await api("/api/validate", { body: requestBody(null) });
  if (seq !== valSeq) return null;
  applyValidation(r);
  return r;
}

function applyValidation(r) {
  state.validation = r;
  state.fieldErrors = r.field_errors || {};
  state.invalid = !r.ok;
  markEverything();
  const box = $("acq-validation");
  if (box) {
    box.replaceChildren();
    const errs = (r.errors || []).slice();
    for (const [k, v] of Object.entries(r.field_errors || {})) if (!errs.includes(v)) errs.push(k + ": " + v);
    if (r.error && !errs.length) errs.push(r.error);
    if (errs.length) box.append(el("div", { class: "err-box small", role: "alert", text: "These parameters are not valid:\n" + errs.join("\n") }));
    else if (r.modified && r.modified.length) box.append(el("p", { class: "small mod-note", text: r.modified.length + " change(s) from the protocol default; all are recorded in the run configuration." }));
  }
  if (r.ok && r.scanner) {
    state.scanner = r.scanner;
    renderSpectSources();
    renderSpectWindow();
  }
  if (r.estimate) renderEstimate(r.estimate);
  drawSchematic();
  updateSysState();
}

on("values-changed", () => {
  acknowledge();
  if (state.prescan && state.prescan.done) markChecklistStale();
  updateDerived();
  if (state.modality === "spect") renderSpectWindow();
  drawSchematic();
  scheduleValidate();
});
on("yaml-mode", () => { lockForYaml(); scheduleValidate(); });
on("legacy-changed", () => resetChecklist());

// ------------------------------------------------------------------ estimate
function renderEstimate(est, dry) {
  const box = $("estimate");
  box.replaceChildren();
  if (!est) return;
  const thr = est.threshold || 1e7;
  const value = dry !== null && dry !== undefined ? dry : est.value;
  const large = value !== null && value !== undefined && value > thr;
  const div = el("div", { class: "est" + (large ? " large" : "") });
  if (value !== null && value !== undefined) {
    div.append(el("div", {}, "Expected primaries: ", el("span", { class: "big", text: fmtNum(value) })));
    div.append(el("div", { class: "small", text: dry !== null && dry !== undefined ? "From the prescan check (the simulation's expected_primaries())." : "Computed as " + est.method + "." }));
  } else {
    div.append(el("div", {}, "Expected primaries: ", el("strong", { text: "known after the prescan check" })));
    div.append(el("div", { class: "small", text: est.note + " The dry run writes expected_primaries_total to its manifest." }));
  }
  div.append(el("div", { class: "small", text: "Simulated acquisition: " + fmtSeconds(est.acquisition_time_s) + " in " + est.runs + " run(s)." }));
  if (large) div.append(el("p", { class: "small", text: "Warning: more than " + fmtNum(thr) + " primaries. A run of this size can take hours or days of computing time; consider a smaller activity or a shorter time for a first test." }));
  box.append(div);
}

// ------------------------------------------------------------------ study registration
function studyValues() {
  return {
    name: $("study-name").value,
    subject: $("study-subject").value,
    operator: $("study-operator").value,
    notes: $("study-notes").value,
  };
}

/** Same reduction as inveon.gui.security.safe_path_component (preview only; the server decides). */
function slugPreview(s) {
  let t = (s || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "");
  t = Array.from(t).map((c) => (/^[A-Za-z0-9._-]$/.test(c) ? c : "_")).join("");
  t = t.replace(/_{2,}/g, "_").replace(/\.{2,}/g, ".").replace(/^[._-]+|[._-]+$/g, "").slice(0, 40).replace(/[._-]+$/g, "");
  if (/^(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM\d|LPT\d)$/i.test(t.split(".")[0])) t += "_";
  return t;
}

function updateSlug() {
  const sv = studyValues();
  const slug = slugPreview(sv.name || sv.subject);
  const p = state.detail ? state.detail.name.replace(/[^A-Za-z0-9_.-]/g, "_") : "protocol";
  $("study-slug").textContent = "<date>-" + state.modality + "-" + (slug ? slug + "-" : "") + p + "-<id>";
}

// ------------------------------------------------------------------ 4 prescan check
const CHECKS = [
  ["valid", "Configuration valid (the project's validator, as used by inveon simulate)"],
  ["legacy", "Legacy archive"],
  ["folder", "Run folder created and the run configuration written"],
  ["build", "Simulation builds: geometry, physics, sources and actors initialised (no particles tracked)"],
  ["outdir", "Output folder writable (run manifest written)"],
];

function resetChecklist() {
  const ul = $("checklist");
  ul.replaceChildren();
  for (const [id, text] of CHECKS) {
    ul.append(el("li", { class: "check-item", "data-check": id, "data-result": "idle" },
      el("span", { class: "check-mark", "aria-hidden": "true" }), el("span", { class: "check-text", text }), el("span", { class: "check-res small" })));
  }
  $("prescan-extra").replaceChildren();
  $("check-note").textContent = state.detail && state.detail.ok ? "" : "";
  if (state.detail) setCheck("legacy", "idle", legacyNote());
}

function legacyNote() {
  const d = state.detail;
  if (!d) return "";
  if (d.needs_legacy === "yes") return "needed by this protocol";
  if (d.needs_legacy === "user_files") return "this protocol needs user files (spect.user_files)";
  return "not needed by this protocol";
}

const RESULT_TEXT = { idle: "not checked", run: "checking", pass: "pass", fail: "fail", na: "not applicable", skip: "not run", stale: "parameters changed since" };
function setCheck(id, result, note) {
  const li = document.querySelector('#checklist [data-check="' + id + '"]');
  if (!li) return;
  li.dataset.result = result;
  li.querySelector(".check-res").textContent = RESULT_TEXT[result] + (note ? ": " + note : "");
}

function markChecklistStale() {
  for (const li of document.querySelectorAll("#checklist .check-item")) {
    if (li.dataset.result === "pass" || li.dataset.result === "fail") { li.dataset.result = "stale"; li.querySelector(".check-res").textContent = "parameters changed since this check: check again"; }
  }
  state.prescan.done = false;
}

async function runCheck() {
  acknowledge();
  resetChecklist();
  const d = state.detail;
  const extra = $("prescan-extra");
  for (const [id] of CHECKS) setCheck(id, "run");
  setCheck("legacy", "run", legacyNote());
  const v = await api("/api/validate", { body: requestBody(null) });
  applyValidation(v);
  showServiceValidation(v);
  if (!v.ok) {
    setCheck("valid", "fail", (v.errors || [])[0] || v.error || Object.values(v.field_errors || {})[0] || "not valid");
    for (const id of ["legacy", "folder", "build", "outdir"]) setCheck(id, "skip");
    return;
  }
  setCheck("valid", "pass", v.modified.length ? v.modified.length + " change(s) from the protocol default" : "protocol as written");
  const lg = state.status.legacy;
  if (d.needs_legacy === "yes") setCheck("legacy", lg.valid ? "pass" : "fail", lg.valid ? lg.path : lg.problems.join(" "));
  else setCheck("legacy", "na", legacyNote());
  const r = await api("/api/jobs", { body: requestBody("dry_run", { study: studyValues() }) });
  if (r._status !== 201) {
    setCheck("folder", "fail", r.error || "could not be created");
    for (const id of ["build", "outdir"]) setCheck(id, "skip");
    showServiceValidation(r);
    return;
  }
  setCheck("folder", "pass", r.job.run_dir);
  state.prescan = { jobId: r.job.id, job: r.job, done: false, console: null };
  updateSysState();
  loadJobs().catch(() => {});
  let j = r.job;
  while (j.status === "queued" || j.status === "running") {
    await new Promise((res) => setTimeout(res, 700));
    if (!state.prescan || state.prescan.jobId !== r.job.id) return;
    j = await api("/api/jobs/" + encodeURIComponent(j.id));
    state.prescan.job = j;
    updateSysState();
  }
  const m = j.manifest || {};
  const built = j.status === "finished" && m.status === "built";
  if (built) {
    setCheck("build", "pass", m.wall_time_s ? "in " + fmtSeconds(m.wall_time_s) : "manifest status built");
    setCheck("outdir", "pass", j.output_dir);
  } else {
    setCheck("build", "fail", j.status === "cancelled" ? "aborted" : (j.error || "manifest status " + (m.status || "missing")));
    setCheck("outdir", m.status ? "pass" : "fail", m.status ? j.output_dir : "no manifest written");
    try {
      const lg = await api("/api/jobs/" + encodeURIComponent(j.id) + "/log?offset=0");
      const tail = (lg.text || "").trim().split("\n").slice(-12).join("\n");
      extra.append(el("pre", { class: "pre small", text: tail }));
    } catch (e) { /* ignore */ }
  }
  state.prescan.done = true;
  state.prescan.console = m.console || null;
  if (built && m.expected_primaries_total !== undefined && m.expected_primaries_total !== null) {
    renderEstimate(state.validation ? state.validation.estimate : d.estimate, m.expected_primaries_total);
  }
  // what the build reported
  const c = m.console || {};
  const rows = [["Prescan run", j.id]];
  if (m.expected_primaries_total !== undefined) rows.push(["Expected primaries (manifest)", fmtNum(m.expected_primaries_total)]);
  if (c.spect) {
    if (c.spect.energy_window_keV) rows.push(["Energy window built", fmtNum(c.spect.energy_window_keV[0]) + " to " + fmtNum(c.spect.energy_window_keV[1]) + " keV"]);
    if (c.spect.total_activity_bq !== null && c.spect.total_activity_bq !== undefined) rows.push(["Source activity built", activityText(c.spect.total_activity_bq)]);
    for (const s of c.spect.sources || []) rows.push(["Source " + s.name, activityText(s.activity_bq) + (s.energies_keV.length ? ", " + s.energies_keV.map(fmtNum).join(", ") + " keV" : "") + (s.origin ? " (" + s.origin + ")" : "")]);
    if (c.spect.run_orbit_angles_deg && c.spect.run_orbit_angles_deg.length) rows.push(["Views built", String(c.spect.run_orbit_angles_deg.length)]);
  }
  for (const s of c.pet_sources || []) rows.push(["Source " + s.name, (s.activity_Bq !== null ? activityText(s.activity_Bq) : "") + " (" + s.kind + ", " + s.particle + ")"]);
  if (built) extra.append(el("div", { class: "info-box small" }, el("strong", { text: "Reported by the build (run manifest)" }), kv(rows)));
  if (state.modality === "spect") renderSpectWindow();
  drawSchematic();
  updateSysState();
  loadJobs().catch(() => {});
}

// ------------------------------------------------------------------ 5 acquire
const mon = { timer: null, tick: null, offset: 0, carry: "", logText: "", t0: 0, elapsed0: 0, final: null };

async function startAcquisition() {
  acknowledge();
  const pre = await api("/api/validate", { body: requestBody(null) });
  applyValidation(pre);
  showServiceValidation(pre);
  if (!pre.ok) { $("step-protocol").scrollIntoView({ behavior: "smooth", block: "start" }); return; }
  if (pre.estimate && pre.estimate.large) {
    if (!window.confirm("About " + fmtNum(pre.estimate.value) + " primaries: this simulation can take hours or days of computing time. Start it?")) return;
  }
  const r = await api("/api/jobs", { body: requestBody("run", { study: studyValues() }) });
  if (r._status !== 201) { applyValidation(Object.assign({ ok: false }, r)); showServiceValidation(r); return; }
  showServiceValidation(r, "Simulation queued: " + r.job.id);
  followJob(r.job);
  loadJobs().catch(() => {});
}

function followJob(job) {
  clearTimeout(mon.timer);
  clearInterval(mon.tick);
  state.consoleJob = job;
  state.ack = false;
  state.phase = "";
  Object.assign(mon, { offset: 0, carry: "", logText: "", t0: Date.now(), elapsed0: job.elapsed_s || 0, final: null });
  $("acq-monitor").hidden = false;
  $("live-log").textContent = "";
  $("acq-counters").replaceChildren();
  $("acq-title").textContent = (job.study && job.study.name ? job.study.name + ": " : "") + job.protocol_name;
  const est = job.estimate || {};
  $("ro-simtime").textContent = est.acquisition_time_s !== undefined ? fmtSeconds(est.acquisition_time_s) : "-";
  $("ro-frames").textContent = est.runs !== undefined ? String(est.runs) : "-";
  $("ro-primaries").textContent = est.value !== null && est.value !== undefined ? fmtNum(est.value) + " (estimate)" : "from the manifest when the run ends";
  mon.tick = setInterval(renderClock, 1000);
  renderMonitor();
  pollMonitor();
}

function renderClock() {
  const j = state.consoleJob;
  if (!j) return;
  let s = null;
  if (j.status === "running") s = mon.elapsed0 + (Date.now() - mon.t0) / 1000;
  else if (j.elapsed_s !== null && j.elapsed_s !== undefined) s = j.elapsed_s;
  $("ro-wall").textContent = s === null ? (j.status === "queued" ? "queued" : "-") : fmtClock(s);
}

const PHASE_TEXT = { "": "not reported yet", setup: "initialising (geometry, physics, sources)", acquiring: "tracking particles", processing: "writing output", done: "manifest written" };

function renderMonitor() {
  const j = state.consoleJob;
  const st = jobConsoleState(j, state.phase);
  const s = $("acq-status");
  s.textContent = STATE_TEXT[st];
  s.className = "status cs-" + st;
  $("ro-phase").textContent = j.status === "queued" ? "queued" : (["running"].includes(j.status) ? PHASE_TEXT[state.phase] : statusText(j.status));
  const bar = $("acq-progress");
  const activeNow = j.status === "queued" || j.status === "running";
  bar.dataset.mode = activeNow ? "indeterminate" : (j.status === "finished" ? "done" : "stopped");
  if (activeNow) { bar.removeAttribute("aria-valuenow"); bar.setAttribute("aria-valuetext", "in progress; the simulation does not report a fraction done"); }
  else { bar.setAttribute("aria-valuetext", statusText(j.status)); }
  $("acq-progress-note").textContent = activeNow
    ? "The simulation does not report how far it is, so no percentage is shown. Simulated scan time is the protocol's acquisition time; computing time is the wall-clock time this computer needs."
    : (j.status === "finished" ? "Finished." : j.status === "cancelled" ? "Aborted: the output is incomplete." : "Stopped with an error: " + (j.error || "see the log") + ".");
  renderClock();
  updateSysState();
}

async function pollMonitor() {
  const j = state.consoleJob;
  if (!j) return;
  let r;
  try { r = await api("/api/jobs/" + encodeURIComponent(j.id) + "/log?offset=" + mon.offset); }
  catch (e) { mon.timer = setTimeout(pollMonitor, 2000); return; }
  if (state.consoleJob !== j) return;
  if (r.text) {
    mon.offset = r.offset;
    const text = mon.carry + r.text;
    const cut = text.lastIndexOf("\n");
    const complete = cut >= 0 ? text.slice(0, cut + 1) : "";
    mon.carry = cut >= 0 ? text.slice(cut + 1) : text;
    state.phase = phaseFromLog(complete, state.phase);
    mon.logText += r.text;
    if (mon.logText.length > 200000) mon.logText = "[... earlier output trimmed ...]\n" + mon.logText.slice(-150000);
    const pre = $("live-log");
    const atBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 40;
    pre.textContent = mon.logText;
    if (atBottom) pre.scrollTop = pre.scrollHeight;
  }
  if (r.status !== j.status || r.elapsed_s !== null) {
    j.status = r.status;
    if (r.elapsed_s !== null) { mon.elapsed0 = r.elapsed_s; mon.t0 = Date.now(); j.elapsed_s = r.elapsed_s; }
  }
  renderMonitor();
  if (r.status === "queued" || r.status === "running" || r.more) {
    mon.timer = setTimeout(pollMonitor, r.more ? 50 : 1000);
    return;
  }
  // final: read the manifest summary once
  if (mon.carry) { state.phase = phaseFromLog(mon.carry, state.phase); mon.carry = ""; }
  const d = await api("/api/jobs/" + encodeURIComponent(j.id));
  state.consoleJob = d;
  clearInterval(mon.tick);
  const m = d.manifest || {};
  const rows = [];
  if (m.wall_time_s) rows.push(["Computing time in Geant4 (manifest)", fmtSeconds(m.wall_time_s)]);
  if (m.expected_primaries_total !== undefined && m.expected_primaries_total !== null) { $("ro-primaries").textContent = fmtNum(m.expected_primaries_total) + " (manifest)"; }
  if (Array.isArray(m.run_timing_intervals_s)) {
    const t = m.run_timing_intervals_s.reduce((a, x) => a + (x[1] - x[0]), 0);
    $("ro-simtime").textContent = fmtSeconds(t);
    $("ro-frames").textContent = String(m.run_timing_intervals_s.length);
  }
  const box = $("acq-counters");
  box.replaceChildren();
  if (rows.length) box.append(kv(rows));
  const ct = counterTable(m.console);
  if (ct) box.append(ct);
  renderMonitor();
  loadJobs().catch(() => {});
}

async function abortAcquisition(jobId) {
  const id = jobId || (state.consoleJob && state.consoleJob.id);
  if (!id) return;
  const r = await api("/api/jobs/" + encodeURIComponent(id) + "/cancel", { body: {} });
  if (state.consoleJob && state.consoleJob.id === id && r.job) {
    state.consoleJob.cancel_requested = r.job.cancel_requested;
    state.consoleJob.status = r.job.status;
    renderMonitor();
  }
  loadJobs().catch(() => {});
}

// ------------------------------------------------------------------ wiring
function wire() {
  for (const b of document.querySelectorAll(".gantry")) b.addEventListener("click", () => selectGantry(b.dataset.mod));
  $("filter").addEventListener("input", renderProtocolList);
  $("service-toggle").addEventListener("click", () => {
    const on = $("service-toggle").getAttribute("aria-pressed") !== "true";
    $("service-toggle").setAttribute("aria-pressed", on ? "true" : "false");
    $("service").hidden = !on;
    document.body.classList.toggle("service-on", on);
    if (on) $("service").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  const guarded = (btn, fn) => async () => {
    btn.disabled = true;
    try { await fn(); }
    catch (e) { $("check-note").textContent = "Error: " + e.message; }
    finally { updateSysState(); }
  };
  $("btn-check").addEventListener("click", guarded($("btn-check"), runCheck));
  $("btn-start").addEventListener("click", guarded($("btn-start"), startAcquisition));
  $("btn-abort").addEventListener("click", async () => {
    if (!window.confirm("Abort the running simulation? It is stopped and its output is incomplete.")) return;
    await abortAcquisition();
  });
  $("btn-review-current").addEventListener("click", () => state.consoleJob && openJob(state.consoleJob.id, true));
  for (const id of ["study-name", "study-subject", "study-operator", "study-notes"]) $(id).addEventListener("input", updateSlug);
  wireService({
    reset: () => state.detail && showDetail(state.detail),
    validated: (r) => applyValidation(r),
    submit: (kind) => (kind === "run" ? startAcquisition() : runCheck()),
    openDetail: (d) => { showDetail(d); loadProtocolsQuiet(); },
    rescanned: () => loadProtocols(),
  });
  wireReview({ cancel: (id) => abortAcquisition(id) });
  on("jobs-loaded", (jobs) => {
    // keep the console job in step with the list (e.g. aborted from the review panel)
    const cj = state.consoleJob;
    if (cj) { const x = jobs.find((j) => j.id === cj.id); if (x && x.cancel_requested && !cj.cancel_requested) { cj.cancel_requested = true; renderMonitor(); } }
    updateSysState();
  });
}

async function loadProtocolsQuiet() {
  const d = await api("/api/protocols?modality=" + state.modality);
  state.protocols = d.protocols;
  renderProtocolList();
}

async function init() {
  wire();
  if (!getToken()) { fatal("No session token: open the URL printed by 'inveon gui' (it contains ?token=...)."); return; }
  try {
    await loadStatus();
    const [, jobs] = await Promise.all([loadProtocols(), loadJobs()]);
    updateSlug();
    // a page reload while a simulation runs: follow it again
    const act = (jobs || []).find((j) => j.kind === "run" && (j.status === "running" || j.status === "queued"));
    if (act) followJob(act);
  } catch (e) {
    fatal(e.status === 401 ? "The session token is not valid (the server was restarted?). Open the URL printed by 'inveon gui'." : "Cannot reach the GUI server: " + e.message);
  }
}

document.addEventListener("DOMContentLoaded", init);
export { setYamlMode, formValues, valueOf, emit };
