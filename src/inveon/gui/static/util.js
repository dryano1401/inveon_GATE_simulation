/* Shared helpers of the console front end (no external requests). */

// ------------------------------------------------------------------ token
const params = new URLSearchParams(window.location.search);
let token = params.get("token");
if (token) {
  sessionStorage.setItem("inveon-token", token);
  window.history.replaceState(null, "", window.location.pathname);
} else {
  token = sessionStorage.getItem("inveon-token") || "";
}
export function getToken() { return token; }

export const $ = (id) => document.getElementById(id);

export function el(tag, attrs, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : String(v));
  }
  for (const c of children) {
    if (c === null || c === undefined || c === false) continue;
    e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return e;
}

const SVGNS = "http://www.w3.org/2000/svg";
export function svg(tag, attrs, ...children) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") e.textContent = v;
    else e.setAttribute(k, String(v));
  }
  for (const c of children) if (c) e.append(c);
  return e;
}

export async function api(path, opts) {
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

export const tokenParam = () => "token=" + encodeURIComponent(token);

// ------------------------------------------------------------------ formatting
export const fmtNum = (x) => {
  if (x === null || x === undefined || Number.isNaN(x)) return "n/a";
  const a = Math.abs(x);
  if (a !== 0 && (a >= 1e6 || a < 1e-3)) return x.toExponential(3);
  return Number(x.toPrecision(6)).toLocaleString("en-US");
};
export const fmtSize = (n) => {
  if (n < 1024) return n + " B";
  const u = ["kB", "MB", "GB", "TB"];
  let i = -1;
  do { n /= 1024; i++; } while (n >= 1024 && i < u.length - 1);
  return n.toFixed(n < 10 ? 1 : 0) + " " + u[i];
};
export const fmtElapsed = (s) => {
  if (s === null || s === undefined) return "";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return (h ? h + " h " : "") + (h || m ? m + " min " : "") + sec + " s";
};
export const fmtClock = (s) => {
  if (s === null || s === undefined || !Number.isFinite(s)) return "-";
  s = Math.max(0, Math.floor(s));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  const p = (n) => String(n).padStart(2, "0");
  return p(h) + ":" + p(m) + ":" + p(sec);
};
/** Seconds, with a unit that suits the size (simulated time can be ms). */
export const fmtSeconds = (s) => {
  if (s === null || s === undefined || !Number.isFinite(s)) return "n/a";
  if (s !== 0 && Math.abs(s) < 1) return fmtNum(s * 1000) + " ms";
  if (s >= 120) return fmtNum(s) + " s (" + fmtElapsed(s) + ")";
  return fmtNum(s) + " s";
};
export const show = (v) => (v === null || v === undefined ? "" : (typeof v === "object" ? JSON.stringify(v) : String(v)));

// ------------------------------------------------------------------ activity units
/** Bq per unit. 1 uCi = 3.7e4 Bq exactly (1 Ci = 3.7e10 Bq); 1 MBq = 1e6 Bq. */
export const ACTIVITY_UNITS = { MBq: 1e6, "\u00b5Ci": 3.7e4, Bq: 1 };

/** Round away binary noise of a decimal product (12 significant digits). */
export function tidy(x) {
  if (!Number.isFinite(x)) return x;
  return Number(x.toPrecision(12));
}
export function toBq(value, unit) {
  return tidy(Number(value) * ACTIVITY_UNITS[unit]);
}
export function fromBq(bq, unit) {
  return tidy(Number(bq) / ACTIVITY_UNITS[unit]);
}

// ------------------------------------------------------------------ log phases
/**
 * Phase of a simulation from its console output (opengate prints
 * "Simulation: START" before the first event and "Simulation: STOP" after
 * the last; the inveon CLI prints "manifest: <path>" when it has written the
 * manifest). Returns one of: "", "setup", "acquiring", "processing", "done".
 */
export function phaseFromLog(text, previous) {
  let phase = previous || "";
  const lines = text.split("\n");
  for (const line of lines) {
    if (/^manifest: /.test(line)) phase = "done";
    else if (/Simulation: STOP\b/.test(line)) phase = "processing";
    else if (/Simulation: START\b/.test(line)) phase = "acquiring";
    else if (/Simulation: (create|initialize)\b/.test(line) && (phase === "" || phase === "setup")) phase = "setup";
  }
  return phase;
}

// ------------------------------------------------------------------ shared state
export const state = {
  modality: "pet",
  status: null,
  protocols: [],
  detail: null,
  values: {},          // field id -> raw string value (console and service form share it)
  fieldErrors: {},
  yamlMode: false,
  prescan: null,       // {jobId, validation, job, done}
  consoleJob: null,    // job followed by the Acquire panel
  ack: true,           // the final state of consoleJob has been acknowledged
  reviewJob: null,
  jobs: [],
};

/** Simple event hub between the modules. */
const handlers = {};
export function on(name, fn) { (handlers[name] = handlers[name] || []).push(fn); }
export function emit(name, ...args) { for (const fn of handlers[name] || []) fn(...args); }

export function fieldById(fid) {
  return ((state.detail && state.detail.fields) || []).find((f) => f.id === fid) || null;
}

export function fieldDefaultRaw(f) {
  if (f.default === null || f.default === undefined) return "";
  return f.type === "intervals" ? JSON.stringify(f.default) : String(f.default);
}

/** Current raw value of a field (what the user set, else the protocol value). */
export function valueOf(fid) {
  if (Object.prototype.hasOwnProperty.call(state.values, fid)) return state.values[fid];
  const f = fieldById(fid);
  return f ? fieldDefaultRaw(f) : "";
}

export function sameValue(f, raw) {
  const d = f.default;
  if (raw === "" || raw === null || raw === undefined) return d === null || d === undefined || d === "";
  if (f.type === "number" || f.type === "integer") return d !== null && Number(raw) === Number(d);
  if (f.type === "intervals") {
    try { return JSON.stringify(JSON.parse(raw).map((p) => p.map(Number))) === JSON.stringify(d.map((p) => p.map(Number))); }
    catch (e) { return false; }
  }
  return String(raw) === String(d);
}

export function clientHint(f, raw) {
  if (f.readonly) return "";
  if (raw === "") return f.nullable ? "" : "a value is required";
  if (f.type === "number" || f.type === "integer") {
    const x = Number(raw);
    if (!Number.isFinite(x)) return "expected a number";
    if (f.type === "integer" && !Number.isInteger(x)) return "expected an integer";
    if (f.min !== null && x < f.min) return "must be >= " + f.min;
  }
  if (f.type === "seed" && !/^(auto|[0-9]+)$/.test(String(raw).trim())) return "integer >= 0 or 'auto'";
  if (f.type === "intervals") {
    try {
      const v = JSON.parse(raw);
      if (!Array.isArray(v) || !v.length || !v.every((p) => Array.isArray(p) && p.length === 2)) return "expected [[start, stop], ...]";
    } catch (e) { return "expected [[start, stop], ...]"; }
  }
  return "";
}

/** Overrides to send: every changed, editable field. */
export function formValues() {
  const out = {};
  for (const f of (state.detail && state.detail.fields) || []) {
    if (f.readonly) continue;
    if (!Object.prototype.hasOwnProperty.call(state.values, f.id)) continue;
    const raw = state.values[f.id];
    if (!sameValue(f, raw)) out[f.id] = raw;
  }
  return out;
}

/** Timing intervals from the current values ([] if not determinable). */
export function currentIntervals() {
  const f = fieldById("timing.intervals_s");
  try {
    if (f) return JSON.parse(valueOf("timing.intervals_s"));
    const a = Number(valueOf("timing.start_s")), b = Number(valueOf("timing.stop_s")), s = Number(valueOf("timing.slice_s"));
    const n = Math.round((b - a) / s);
    if (!(n >= 1 && Number.isFinite(n) && n < 100000)) return [];
    const out = [];
    for (let i = 0; i < n; i++) out.push([a + i * s, a + (i + 1) * s]);
    return out;
  } catch (e) { return []; }
}

export const STATE_TEXT = {
  ready: "Ready",
  notready: "Not ready",
  setup: "Setting up",
  acquiring: "Acquiring",
  processing: "Processing",
  completed: "Completed",
  aborted: "Aborted",
  fault: "Fault",
};

/** Console state of a job from its status and (if known) its log phase. */
export function jobConsoleState(job, phase) {
  if (!job) return null;
  const s = job.status;
  if (s === "queued") return "setup";
  if (s === "running") {
    if (job.cancel_requested) return "processing";
    if (phase === "acquiring") return "acquiring";
    if (phase === "processing" || phase === "done") return "processing";
    return job.kind === "dry_run" || phase === "setup" || phase === "" ? "setup" : "acquiring";
  }
  if (s === "finished") return "completed";
  if (s === "cancelled") return "aborted";
  return "fault"; // failed, interrupted
}
