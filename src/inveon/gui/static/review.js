/* Study list (worklist) and acquisition data review of one study. */
import { $, el, api, state, emit, fmtNum, fmtSize, fmtElapsed, tokenParam, show } from "./util.js";
import { modifiedList } from "./service.js";

const STATUS_TEXT = {
  queued: "queued", running: "running", finished: "completed",
  failed: "fault", cancelled: "aborted", interrupted: "interrupted",
};
export const statusText = (s) => STATUS_TEXT[s] || s;

let listTimer = null;
const rv = { logOffset: 0, logText: "", view: "log", pollTimer: null, lastFinal: null };

// ------------------------------------------------------------------ worklist
export async function loadJobs() {
  const d = await api("/api/jobs");
  state.jobs = d.jobs;
  const tb = $("jobs-table").querySelector("tbody");
  tb.replaceChildren();
  for (const j of d.jobs) {
    const st = j.study || {};
    const tr = el("tr", { class: state.reviewJob && state.reviewJob.id === j.id ? "current" : "" },
      el("td", {}, el("span", { class: "status st-" + j.status, text: statusText(j.status) })),
      el("td", {}, st.name ? el("strong", { text: st.name }) : el("span", { class: "muted", text: "(no study name)" })),
      el("td", { text: st.subject || "" }),
      el("td", { text: j.modality.toUpperCase() }),
      el("td", {}, j.protocol_name, j.modified.length ? el("span", { class: "small muted", text: " (" + j.modified.length + " change(s))" }) : null),
      el("td", { text: j.kind === "dry_run" ? "prescan (dry run)" : "acquisition" }),
      el("td", { text: j.created.replace("T", " ").replace("Z", "") }),
      el("td", { class: "num", text: fmtElapsed(j.elapsed_s) }),
      el("td", {}, el("button", { type: "button", class: "btn small-btn", onclick: () => openJob(j.id, true), "aria-label": "Review " + (st.name || j.protocol_name) + " " + j.id, text: "Review" })));
    tb.append(tr);
  }
  $("jobs-empty").hidden = d.jobs.length > 0;
  const active = d.jobs.some((j) => j.status === "queued" || j.status === "running");
  clearTimeout(listTimer);
  if (active) listTimer = setTimeout(() => loadJobs().catch(() => {}), 3000);
  emit("jobs-loaded", d.jobs);
  return d.jobs;
}

// ------------------------------------------------------------------ review
export async function openJob(id, scroll) {
  clearTimeout(rv.pollTimer);
  const j = await api("/api/jobs/" + encodeURIComponent(id));
  const changed = !state.reviewJob || state.reviewJob.id !== id;
  state.reviewJob = j;
  if (changed) { rv.logOffset = 0; rv.logText = ""; rv.view = "log"; rv.lastFinal = null; setSubtab("log"); $("job-text").textContent = ""; }
  $("job").hidden = false;
  renderJob(j);
  for (const tr of $("jobs-table").querySelectorAll("tbody tr")) tr.classList.remove("current");
  if (scroll) $("job").scrollIntoView({ behavior: "smooth", block: "start" });
  await pollLog();
}

export function closeReview() {
  clearTimeout(rv.pollTimer);
  state.reviewJob = null;
  $("job").hidden = true;
}

export function counterTable(c) {
  if (!c || !c.counters || !c.counters.length) return null;
  const t = el("table", { class: "table counters" }, el("caption", { class: "small", text: "Counters reported in the run manifest (simulated)" }),
    el("thead", {}, el("tr", {}, el("th", { scope: "col", text: "Quantity" }), el("th", { scope: "col", class: "num", text: "Value" }))));
  const tb = el("tbody");
  for (const [k, v] of c.counters) tb.append(el("tr", {}, el("td", { text: k }), el("td", { class: "num", text: v.toLocaleString("en-US") })));
  t.append(tb);
  return t;
}

function renderJob(j) {
  const st = j.study || {};
  $("job-title").textContent = "Acquisition data review: " + (st.name || j.protocol_name) + (j.kind === "dry_run" ? " (prescan)" : "");
  const sEl = $("job-status");
  sEl.textContent = statusText(j.status) + (j.elapsed_s !== null ? " \u00b7 " + fmtElapsed(j.elapsed_s) : "");
  sEl.className = "status st-" + j.status;
  $("job-dir").textContent = j.run_dir;
  $("job-cancel").disabled = !(j.status === "queued" || j.status === "running");
  const sd = $("job-study");
  sd.replaceChildren();
  for (const [k, v] of [["Study", st.name], ["Subject / phantom", st.subject], ["Operator", st.operator], ["Notes", st.notes]]) {
    if (v) sd.append(el("dt", { text: k }), el("dd", { class: k === "Notes" ? "notes" : "", text: v }));
  }
  if (!sd.childNodes.length) sd.append(el("dt", { text: "Study" }), el("dd", { class: "muted", text: "not registered" }));
  const dl = $("job-summary");
  dl.replaceChildren();
  const m = j.manifest || {};
  const ivs = m.run_timing_intervals_s;
  const simT = Array.isArray(ivs) ? ivs.reduce((t, x) => t + (x[1] - x[0]), 0) : (j.estimate ? j.estimate.acquisition_time_s : null);
  const rows = [
    ["Gantry", j.modality.toUpperCase()],
    ["Protocol", j.protocol_path],
    ["Type", j.kind === "dry_run" ? "prescan (dry run: built, no particles tracked)" : "acquisition (simulation)"],
    ["Output", j.output_dir],
    ["Return code", j.returncode === null ? "" : String(j.returncode)],
    ["Error", j.error || ""],
    ["Manifest status", m.status || ""],
    ["Seed used", m.seed ? String(m.seed.used) + " (requested " + m.seed.requested + ")" : ""],
    ["Simulated scan time", simT !== null && simT !== undefined ? fmtNum(simT) + " s in " + (Array.isArray(ivs) ? ivs.length : (j.estimate ? j.estimate.runs : "?")) + " frame(s)" : ""],
    ["Expected primaries", m.expected_primaries_total !== undefined && m.expected_primaries_total !== null ? fmtNum(m.expected_primaries_total) + " (manifest)" : (j.estimate && j.estimate.value !== null ? fmtNum(j.estimate.value) + " (estimate)" : "")],
    ["Geant4 wall time", m.wall_time_s ? fmtElapsed(m.wall_time_s) : ""],
    ["Geant4", m.geant4 || ""],
  ];
  for (const [k, v] of rows) if (v) dl.append(el("dt", { text: k }), el("dd", { text: v }));
  const cbox = $("job-counters");
  cbox.replaceChildren();
  const ct = counterTable(m.console);
  if (ct) cbox.append(ct);
  const mod = $("job-modified");
  mod.replaceChildren();
  if (j.modified && j.modified.length) mod.append(modifiedList(j.modified, "Modified from protocol default:"));
  renderFiles(j);
}

function fileUrl(j, root, path) {
  return "/api/jobs/" + encodeURIComponent(j.id) + "/file?root=" + root + "&path=" + encodeURIComponent(path) + "&" + tokenParam();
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
  const r = await api("/api/jobs/" + encodeURIComponent(state.reviewJob.id) + "/text?root=" + root + "&path=" + encodeURIComponent(path));
  rv.view = "file";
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

function manifestInRun() {
  const j = state.reviewJob;
  return j.output_dir.startsWith(j.run_dir);
}
function relOutput(name) {
  const j = state.reviewJob;
  if (!manifestInRun()) return name;
  const rel = j.output_dir.slice(j.run_dir.length).replace(/^[\\/]+/, "");
  return (rel ? rel.replace(/\\/g, "/") + "/" : "") + name;
}

async function showJobView(view) {
  rv.view = view;
  setSubtab(view);
  const pre = $("job-text");
  if (view === "log") { pre.textContent = rv.logText; pre.scrollTop = pre.scrollHeight; return; }
  if (view === "file") { pre.textContent = "Choose 'view' next to a file below."; return; }
  const path = view === "config" ? "config.yaml" : relOutput("run_manifest.json");
  const root = view === "manifest" && !manifestInRun() ? "out" : "run";
  try {
    const r = await api("/api/jobs/" + encodeURIComponent(state.reviewJob.id) + "/text?root=" + root + "&path=" + encodeURIComponent(path));
    pre.textContent = r.text !== undefined ? r.text : r.error;
  } catch (e) {
    pre.textContent = view === "manifest" ? "No manifest yet (written when the simulation ends)." : String(e.message);
  }
}

async function pollLog() {
  const j = state.reviewJob;
  if (!j) return;
  let r;
  try {
    r = await api("/api/jobs/" + encodeURIComponent(j.id) + "/log?offset=" + rv.logOffset);
  } catch (e) { return; }
  if (!state.reviewJob || state.reviewJob.id !== j.id) return;
  if (r.text) {
    rv.logText += r.text;
    if (rv.logText.length > 400000) rv.logText = "[... earlier output trimmed ...]\n" + rv.logText.slice(-300000);
    rv.logOffset = r.offset;
    if (rv.view === "log") {
      const pre = $("job-text");
      const atBottom = pre.scrollHeight - pre.scrollTop - pre.clientHeight < 40;
      pre.textContent = rv.logText;
      if (atBottom) pre.scrollTop = pre.scrollHeight;
    }
  }
  const st = $("job-status");
  st.textContent = statusText(r.status) + (r.elapsed_s !== null ? " \u00b7 " + fmtElapsed(r.elapsed_s) : "");
  st.className = "status st-" + r.status;
  $("job-cancel").disabled = !(r.status === "queued" || r.status === "running");
  if (r.status === "queued" || r.status === "running" || r.more) {
    $("previews").replaceChildren(el("p", { class: "muted small", text: "Images appear when the run has ended." }));
    rv.pollTimer = setTimeout(pollLog, r.more ? 50 : 1000);
  } else if (rv.lastFinal !== j.id) {
    rv.lastFinal = j.id;
    const d = await api("/api/jobs/" + encodeURIComponent(j.id));
    state.reviewJob = d;
    renderJob(d);
    loadPreviews(d);
  }
}

async function loadPreviews(j) {
  const box = $("previews");
  box.replaceChildren(el("p", { class: "muted small", text: "Loading images..." }));
  let r;
  try { r = await api("/api/jobs/" + encodeURIComponent(j.id) + "/previews"); }
  catch (e) { box.replaceChildren(el("p", { class: "error small", text: "Previews unavailable: " + e.message })); return; }
  box.replaceChildren();
  if (!r.items.length) box.append(el("p", { class: "muted small", text: "No previews." }));
  for (const it of r.items) {
    const fig = el("figure", { class: "preview" + (it.kind === "message" ? " message" : "") + (it.wide ? " wide" : "") }, el("figcaption", { text: it.title + (it.kind === "message" ? "" : " (simulated)") }));
    if (it.kind === "image") {
      fig.append(el("img", { src: it.png, alt: it.title + ", simulated, " + it.shape.join(" x ") + " pixels, linear grey scale" }));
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

function tabKeys(container, onSelect) {
  container.addEventListener("keydown", (ev) => {
    const tabs = Array.from(container.querySelectorAll("[role=tab]"));
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    let k = null;
    if (ev.key === "ArrowRight") k = (i + 1) % tabs.length;
    else if (ev.key === "ArrowLeft") k = (i - 1 + tabs.length) % tabs.length;
    else if (ev.key === "Home") k = 0;
    else if (ev.key === "End") k = tabs.length - 1;
    if (k === null) return;
    ev.preventDefault();
    onSelect(tabs[k]);
  });
}

export function wireReview(hooks) {
  for (const b of document.querySelectorAll(".subtabs [role=tab]")) b.addEventListener("click", () => showJobView(b.dataset.view));
  tabKeys(document.querySelector(".subtabs"), (b) => { b.focus(); showJobView(b.dataset.view); });
  $("job-cancel").addEventListener("click", async () => {
    if (!state.reviewJob) return;
    if (!window.confirm("Abort this simulation? It is stopped and its output is incomplete.")) return;
    await hooks.cancel(state.reviewJob.id);
  });
  $("job-close").addEventListener("click", () => { closeReview(); loadJobs().catch(() => {}); });
}

export { show };
