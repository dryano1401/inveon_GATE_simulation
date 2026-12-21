/* Scanner view: inline-SVG schematic drawn from the current parameters.
 *
 * Every number comes from the protocol (resolved configuration and the
 * current console values), from the package constants the server sends
 * ("scanner" in /api/protocol) or from the prescan (dry-run) manifest.
 * Nothing is typed in here.
 */
import { $, el, svg, state, valueOf, currentIntervals, fmtNum, tokenParam } from "./util.js";

const W = 420, H = 380, CX = 210, CY = 190;
let viewTimer = null;

const reduceMotion = () => window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function label(x, y, text, cls, anchor) {
  return svg("text", { x, y, class: "sx-text " + (cls || ""), "text-anchor": anchor || "start", text });
}

function frame(title) {
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "sx", role: "img", "aria-labelledby": "sx-title sx-desc" });
  root.append(svg("title", { id: "sx-title", text: title }));
  return root;
}

function desc(root, text) { root.append(svg("desc", { id: "sx-desc", text })); }

// ------------------------------------------------------------------ PET
function drawPet(d) {
  const sc = d.scanner || {};
  const pet = (d.resolved && d.resolved.pet) || {};
  const n = sc.heads, rc = sc.head_centre_r_mm, hs = sc.head_size_mm || [0, 0, 0];
  const root = frame("PET gantry, transaxial schematic");
  const reach = Math.max(sc.shield_rmax_mm || 0, rc + hs[0] / 2) * 1.04;
  const k = 170 / reach; // px per mm: the detector ring is drawn to scale
  const g = svg("g", { transform: `translate(${CX},${CY})` });
  if (sc.shield_rmax_mm) {
    g.append(svg("circle", { r: sc.shield_rmax_mm * k, class: "sx-shield" }));
    g.append(svg("circle", { r: sc.shield_rmin_mm * k, class: "sx-shield-in" }));
  }
  g.append(svg("circle", { r: sc.ring_rmax_mm * k, class: "sx-env" }));
  g.append(svg("circle", { r: sc.ring_rmin_mm * k, class: "sx-env" }));
  for (let i = 0; i < n; i++) {
    const a = (360 * i) / n;
    g.append(svg("rect", {
      x: (rc - hs[0] / 2) * k, y: (-hs[1] / 2) * k, width: hs[0] * k, height: hs[1] * k,
      class: "sx-det", transform: `rotate(${a})`,
    }));
  }
  if (sc.bed && sc.bed_size_mm) {
    const [bx, by] = sc.bed_size_mm, ty = sc.bed_translation_mm[1];
    // SVG y grows downwards: scanner +y is up
    g.append(svg("rect", { x: (-bx / 2) * k, y: (-ty - by / 2) * k, width: bx * k, height: Math.max(by * k, 1.5), class: "sx-bed" }));
  }
  const ph = pet.phantom || {};
  if (ph.type && ph.type !== "none") {
    const s = ph.size_mm;
    const t = ph.translation_mm || [0, 0, 0];
    if (Array.isArray(s) && s.length >= 2) {
      g.append(svg("rect", { x: (t[0] - s[0] / 2) * k, y: (-t[1] - s[1] / 2) * k, width: s[0] * k, height: s[1] * k, class: "sx-phantom" }));
    } else {
      g.append(svg("rect", { x: -18 * k, y: -18 * k, width: 36 * k, height: 36 * k, class: "sx-phantom dashed" }));
    }
  }
  for (const s of pet.sources || []) {
    const c = s.centre_mm || [0, 0, 0];
    if (s.kind === "point") g.append(svg("circle", { cx: c[0] * k, cy: -c[1] * k, r: 3, class: "sx-source" }));
    else if (s.kind === "cylinder" && s.radius_mm) g.append(svg("circle", { cx: c[0] * k, cy: -c[1] * k, r: s.radius_mm * k, class: "sx-source-area" }));
    else if (s.kind === "box" && s.size_mm) g.append(svg("rect", { x: (c[0] - s.size_mm[0] / 2) * k, y: (-c[1] - s.size_mm[1] / 2) * k, width: s.size_mm[0] * k, height: s.size_mm[1] * k, class: "sx-source-area" }));
    else g.append(svg("circle", { cx: 0, cy: 0, r: 4, class: "sx-source-area" }));
  }
  root.append(g);
  // scale bar: 50 mm
  root.append(svg("line", { x1: 16, y1: H - 18, x2: 16 + 50 * k, y2: H - 18, class: "sx-scale" }));
  root.append(label(16, H - 24, "50 mm", "small"));
  const lo = valueOf("pet.digitizer.energy_window_keV.0"), hi = valueOf("pet.digitizer.energy_window_keV.1");
  root.append(label(12, 20, `${n} detector heads, ${sc.blocks_per_head_axial} blocks axially each`, ""));
  root.append(label(12, 36, `geometry ${sc.variant}, r = ${fmtNum(rc)} mm`, "muted"));
  root.append(label(W - 12, 20, `window ${lo}-${hi} keV`, "", "end"));
  root.append(label(W - 12, 36, `coincidence ${valueOf("pet.coincidence.prompt_window_ns")} ns`, "muted", "end"));
  root.append(label(W - 12, H - 20, "phantom: " + (ph.type || "?"), "muted", "end"));
  desc(root, `${n} heads at radius ${rc} mm, end shields ${sc.shield_rmin_mm || "-"} to ${sc.shield_rmax_mm || "-"} mm, phantom ${ph.type}.`);
  return {
    root,
    caption: "Schematic, transaxial plane. The detector ring, end shields and bed are drawn to scale from the package constants of the " + sc.variant + " geometry; the subject outline is indicative. Not the as-built geometry.",
  };
}

// ------------------------------------------------------------------ SPECT
function spectRor() {
  const v = valueOf("spect.ror_mm");
  if (v !== "" && Number.isFinite(Number(v))) return { ror: Number(v), how: "set in the protocol" };
  // not set by the configuration: report the macro's head position instead
  // of inferring an ROR (the legacy comments and the SP-1 rule can differ)
  const mi = (state.scanner && state.scanner.macros) || {};
  const pre = state.prescan && state.prescan.console && state.prescan.console.spect;
  const t = pre && pre.head_translation_mm !== null && pre.head_translation_mm !== undefined ? pre.head_translation_mm : mi.head_translation_mm;
  if (t !== undefined && t !== null) return { ror: null, how: "not set; head centre at " + fmtNum(t) + " mm as written in the macros" };
  return { ror: null, how: "as written in the macros" };
}

function spectAngles() {
  const pre = state.prescan && state.prescan.console && state.prescan.console.spect;
  const ivs = currentIntervals();
  const sp = valueOf("spect.head_orbit_speed_deg_per_s");
  if (sp !== "" && Number.isFinite(Number(sp))) {
    // GATE orbits once per run, at the run start: angle = speed * t_start
    return { angles: ivs.map((iv) => Number(sp) * Number(iv[0])), how: "speed x run start time" };
  }
  if (pre && pre.run_orbit_angles_deg && pre.run_orbit_angles_deg.length) {
    const a = pre.run_orbit_angles_deg.map((r) => (r.SPECThead !== undefined ? r.SPECThead : 0));
    return { angles: a, how: "from the prescan" };
  }
  const orb = ((state.scanner && state.scanner.macros) || {}).orbit_speeds_deg_per_s || {};
  if (orb.SPECThead !== undefined) return { angles: ivs.map((iv) => orb.SPECThead * Number(iv[0])), how: "macro speed x run start time" };
  return { angles: ivs.map(() => 0), how: "heads do not orbit in the macros" };
}

function drawSpect() {
  const root = frame("SPECT gantry, transaxial schematic");
  const coll = valueOf("spect.collimator") || "?";
  const headsRaw = valueOf("spect.heads");
  const mi = (state.scanner && state.scanner.macros) || {};
  const heads = headsRaw !== "" ? Number(headsRaw) : (mi.heads || 1);
  const headsHow = headsRaw !== "" ? "set in the protocol" : (mi.heads ? "from the macros" : "not readable from the macros, 1 drawn");
  const { ror, how } = spectRor();
  const { angles, how: ahow } = spectAngles();
  const rPx = ror === null ? 70 : 40 + 110 * Math.min(ror, 360) / 360;
  const g = svg("g", { transform: `translate(${CX},${CY + 8})` });
  // ghost positions of all views
  const uniq = [...new Set(angles.map((a) => Math.round(a * 1000) / 1000))];
  for (const a of uniq.slice(0, 120)) {
    for (let h = 0; h < heads; h++) {
      g.append(svg("line", { x1: rPx, y1: -32, x2: rPx, y2: 32, class: "sx-ghost", transform: `rotate(${-(a + (360 * h) / heads)})` }));
    }
  }
  // subject
  g.append(svg("circle", { r: 16, class: "sx-phantom" }));
  g.append(svg("circle", { r: 2.5, class: "sx-source" }));
  const rot = svg("g", { class: "sx-rot" });
  for (let h = 0; h < heads; h++) {
    const hg = svg("g", { transform: `rotate(${-(360 * h) / heads})` });
    hg.append(svg("rect", { x: rPx + 10, y: -40, width: 46, height: 80, class: "sx-head" }));
    hg.append(svg("rect", { x: rPx + 34, y: -36, width: 10, height: 72, class: "sx-det" }));
    hg.append(svg("rect", { x: rPx, y: -40, width: 6, height: 80, class: "sx-coll" }));
    const nh = /^5/.test(coll) ? 5 : 1;
    for (let p = 0; p < nh; p++) {
      const y = nh === 1 ? 0 : -24 + 12 * p;
      hg.append(svg("rect", { x: rPx - 0.5, y: y - 1.4, width: 7, height: 2.8, class: "sx-pinhole" }));
    }
    rot.append(hg);
  }
  g.append(rot);
  if (ror !== null) {
    g.append(svg("line", { x1: 0, y1: 0, x2: rPx, y2: 0, class: "sx-dim" }));
    g.append(svg("line", { x1: rPx / 2, y1: 4, x2: rPx / 2, y2: 44, class: "sx-dim" }));
    g.append(label(rPx / 2, 56, "ROR " + fmtNum(ror) + " mm", "small", "middle"));
  }
  root.append(g);
  const views = angles.length;
  root.append(label(12, 20, `${heads} head(s) (${headsHow}), collimator ${coll}`, ""));
  root.append(label(12, 36, "ROR " + (ror === null ? how : fmtNum(ror) + " mm, " + how), "muted"));
  const vt = label(W - 12, H - 36, "", "", "end");
  root.append(vt);
  root.append(label(W - 12, H - 20, "views " + views + ", angles: " + ahow, "muted", "end"));
  desc(root, `SPECT with ${heads} heads, collimator ${coll}, radius of rotation ${ror === null ? "as written in the macros" : ror + " mm"}, ${views} views.`);
  // step through the views
  let i = 0;
  const step = () => {
    const a = angles.length ? angles[i % angles.length] : 0;
    rot.setAttribute("transform", `rotate(${-a})`);
    vt.textContent = angles.length ? `view ${(i % angles.length) + 1} of ${angles.length} at ${fmtNum(a)} deg` : "";
    i++;
  };
  step();
  clearInterval(viewTimer);
  if (uniq.length > 1 && !reduceMotion()) viewTimer = setInterval(step, 1200);
  return {
    root,
    caption: "Schematic, not to scale. Heads drawn at the radius of rotation; lines show every view position. Collimator " + coll + "; distances are labels, not drawn lengths.",
  };
}

// ------------------------------------------------------------------ CT
function drawCt(d) {
  const sc = d.scanner || {};
  const root = frame("CT gantry, side schematic");
  const zs = sc.source_centre_mm ? sc.source_centre_mm[2] : -150;
  const zd = sc.detector_translation_mm ? sc.detector_translation_mm[2] : 125;
  const ds = sc.detector_size_mm || [100, 60, 1];
  const thetaMax = Number(valueOf("ct.source.theta_deg.1")) || (sc.theta_deg ? sc.theta_deg[1] : 0);
  const sign = Number(valueOf("ct.source.axis_sign") || 1);
  const span = Math.abs(zd - zs);
  const k = 330 / (span * 1.15); // px per mm, to scale along the source-detector axis
  const x0 = 210 - ((zs + zd) / 2) * k;
  const X = (z) => x0 + z * k;
  const Y = (x) => CY - x * k;
  const g = svg("g", {});
  // cone (half-angle theta max about the source axis, towards +z for sign +1)
  const L = span * 1.02;
  const half = Math.tan((thetaMax * Math.PI) / 180) * L;
  const tip = X(zs), end = X(zs + sign * L);
  g.append(svg("path", { d: `M ${tip} ${Y(0)} L ${end} ${Y(half)} L ${end} ${Y(-half)} Z`, class: "sx-cone" }));
  // phantom box (indicative) at the centre
  const pb = sc.phantom_box_mm || [40, 40, 80];
  g.append(svg("rect", { x: X(-pb[2] / 2), y: Y(pb[0] / 2), width: pb[2] * k, height: pb[0] * k, class: "sx-phantom dashed" }));
  // detector
  g.append(svg("rect", { x: X(zd) - 3, y: Y(ds[0] / 2), width: 6, height: ds[0] * k, class: "sx-det" }));
  // source
  g.append(svg("circle", { cx: tip, cy: Y(0), r: 5, class: "sx-tube" }));
  const yd = Math.max(Y(-half), Y(-ds[0] / 2)) + 18;
  g.append(svg("line", { x1: tip, y1: yd, x2: X(zd), y2: yd, class: "sx-dim" }));
  root.append(g);
  root.append(label((tip + X(zd)) / 2, yd + 16, "source to detector " + fmtNum(span) + " mm", "small", "middle"));
  root.append(label(X(0), Y(0) + 4, "phantom", "small muted", "middle"));
  root.append(label(tip, Y(0) - 14, "source", "small", "middle"));
  root.append(label(X(zd), Y(ds[0] / 2) - 8, "detector " + fmtNum(ds[0]) + " mm", "small", "middle"));
  root.append(label(12, 20, `cone half-angle ${fmtNum(thetaMax)} deg, axis sign ${sign > 0 ? "+1 (towards the detector)" : "-1 (away from the detector)"}`, ""));
  root.append(label(12, 36, "spectrum " + (sc.spectrum || "?") + ", detector extent " + valueOf("ct.detector.extent"), "muted"));
  root.append(label(W - 12, H - 20, "projections: " + currentIntervals().length + " run(s)", "muted", "end"));
  desc(root, `CT source at z = ${zs} mm, detector at z = ${zd} mm, cone half-angle ${thetaMax} deg.`);
  return {
    root,
    caption: "Schematic, side view along the source-detector axis. Source position, detector position and width and the cone angle are drawn to scale from the configuration; the phantom box is indicative. Not the as-built geometry.",
  };
}

export function drawSchematic() {
  const box = $("schematic");
  const d = state.detail;
  clearInterval(viewTimer);
  if (!d || !d.ok) { box.replaceChildren(el("p", { class: "muted small", text: d ? "The protocol does not validate; no schematic." : "No protocol selected." })); $("schematic-caption").textContent = ""; return; }
  let r;
  try {
    r = d.modality === "pet" ? drawPet(d) : d.modality === "spect" ? drawSpect() : drawCt(d);
  } catch (e) {
    box.replaceChildren(el("p", { class: "muted small", text: "Schematic unavailable: " + e.message }));
    return;
  }
  box.replaceChildren(r.root);
  $("schematic-caption").textContent = r.caption;
}

// ------------------------------------------------------------------ as-built images
function imgUrl(name) { return "/api/geometry/image?name=" + encodeURIComponent(name) + "&" + tokenParam(); }

function figure(it, lazy) {
  const img = el("img", { alt: it.caption + " (as-built geometry rendered from " + it.config + ")", loading: "lazy" });
  if (!lazy) img.src = imgUrl(it.name);
  else img.dataset.src = imgUrl(it.name);
  return el("figure", { class: "asbuilt-fig" },
    el("a", { href: imgUrl(it.name), target: "_blank", rel: "noopener", "aria-label": "Open full size: " + it.caption }, img),
    el("figcaption", { text: it.caption }));
}

export function renderAsBuilt() {
  const box = $("asbuilt");
  box.replaceChildren();
  const d = state.detail;
  const gi = d && d.geometry_images;
  if (!gi) return;
  box.append(el("h3", { text: "As-built geometry" }));
  if (!gi.available) {
    box.append(el("p", { class: "small muted", text: "Pre-rendered geometry images are not available (they are part of a source checkout, docs/images/geometry, not of the installed package)." }));
    return;
  }
  if (gi.exact.length) {
    box.append(el("p", { class: "small", text: "Rendered from this configuration (" + gi.exact_config + ") by reading the built Geant4 geometry back (tools/render_geometry.py)." }));
    const grid = el("div", { class: "asbuilt-grid" });
    for (const it of gi.exact) grid.append(figure(it, false));
    box.append(grid);
  } else {
    box.append(el("p", { class: "small muted", text: "No pre-rendered image of this configuration." }));
  }
  if (gi.reference.length) {
    const det = el("details", { class: "asbuilt-ref" }, el("summary", { text: "Renders of other " + d.modality.toUpperCase() + " configurations (" + gi.reference.length + ")" }));
    const grid = el("div", { class: "asbuilt-grid" });
    let last = null;
    for (const it of gi.reference) {
      if (it.config !== last) { grid.append(el("p", { class: "small muted span-all", text: "From " + it.config + " (not the selected configuration):" })); last = it.config; }
      grid.append(figure(it, true));
    }
    det.append(grid);
    det.addEventListener("toggle", () => {
      if (!det.open) return;
      for (const img of det.querySelectorAll("img[data-src]")) { img.src = img.dataset.src; img.removeAttribute("data-src"); }
    });
    box.append(det);
  }
}
