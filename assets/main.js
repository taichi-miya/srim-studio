/* SRIM Studio の紹介ページ。図の描き方はアプリの qml/components/Scene.qml と BeamFlow.qml に合わせている */
(function () {
"use strict";
const D = JSON.parse(document.getElementById("data").textContent), T = D.t, A = D.A, B = D.B;
const $ = (s, r) => (r || document).querySelector(s), $$ = (s, r) => [...(r || document).querySelectorAll(s)];
const root = document.documentElement;
const clamp = (x, a, b) => Math.max(a, Math.min(b, x)), lerp = (a, b, t) => a + (b - a) * t;
const ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const fmt = (s, o) => s.replace(/\{(\w+)\}/g, (m, k) => o[k]);
const comma = v => String(v).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
const jit = (a, b) => { const s = Math.sin(a * 12.9898 + b * 78.233) * 43758.5453; return s - Math.floor(s) };

/* ---- 設定（見た目・配色・動き・言語）---- */
let cfg = {};
try { cfg = JSON.parse(localStorage.getItem("srim-lp") || "{}") } catch (e) {}
const save = () => { try { localStorage.setItem("srim-lp", JSON.stringify(cfg)) } catch (e) {} };
const mq = matchMedia("(prefers-color-scheme:dark)");
const isDark = () => cfg.theme === "dark" || (cfg.theme !== "light" && mq.matches);
let C = {};
function readColors() {
  const s = getComputedStyle(root), g = k => s.getPropertyValue("--" + k).trim();
  const rgb = h => { h = h.replace("#", ""); if (h.length === 3) h = [...h].map(x => x + x).join(""); return [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16)).join(",") };
  for (const k of ["text", "textMuted", "accent", "surface", "signalLine", "line"]) C[k] = rgb(g(k));
}
const col = (k, a) => `rgba(${C[k]},${a === undefined ? 1 : a})`;
function applyLook() {
  if (cfg.theme === "light" || cfg.theme === "dark") root.dataset.theme = cfg.theme; else delete root.dataset.theme;
  const p = D.palettes.find(x => x.id === cfg.palette), v = p && p[isDark() ? "dark" : "light"];
  for (const k of ["bg", "surface", "surfaceRaised", "text", "accent", "accentText", "signal", "signalText", "signalLine", "textMuted", "line", "fieldBorder", "focus"])
    v && v[k] ? root.style.setProperty("--" + k, v[k]) : root.style.removeProperty("--" + k);
  readColors(); dirty = true; drawBadges();
  $$("#theme button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === (cfg.theme || "system")));
  $$("#motion button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === (cfg.motion || "full")));
  $$("#pals button").forEach(b => b.setAttribute("aria-pressed", b.dataset.v === (cfg.palette || "cherenkov")));
}
const calm = () => cfg.motion === "reduce";

/* ---- 数値 ---- */
const Z = 2, N = 520, RP = 1.471, DRP = .126, PHI0 = A.phi / 1e16;
const interp = (ys, z) => { const i = clamp((z - A.depth[0]) / (A.depth[1] - A.depth[0]), 0, ys.length - 1), k = Math.floor(i); return lerp(ys[k], ys[Math.min(k + 1, ys.length - 1)], i - k) };
const dots = (() => {          // 止まった深さは、例題 A の RANGE（10,000 イオン）の分布から引く
  const cum = []; let s = 0;
  A.at.forEach(v => cum.push(s += v));
  const out = [];
  for (let j = 0; j < N; j++) {
    const q = (j + .5) / N * s; let k = cum.findIndex(v => v >= q); if (k < 0) k = cum.length - 1;
    out.push({ z: A.depth[k] + (jit(j, 5) - .5) * .02, h: ((j * .61803) % 1), a: jit(j, 1), b: jit(j, 2), o: jit(j, 9) });
  }
  return out.map((d, i) => ({ d, k: jit(i, 3) })).sort((x, y) => x.k - y.k).map(x => x.d);
})();
const SQ = [null, ["SiO2", 2.65], ["Al2O3", 3.98]].map(m => m && { ...D.S[m[0]], rho: m[1] }), ZS = 3;
let phi = 1, cur = 1, concUser = 0;
const sci = v => { const e = Math.floor(Math.log10(v)); return `${(v / 10 ** e).toFixed(1)} × 10<sup>${e}</sup>` };
const duration = s => { const m = Math.floor(s / 60); return m >= 60 ? fmt(T["time.hms"], { h: Math.floor(m / 60), m: m % 60 }) : fmt(T["time.ms"], { m, s: Math.round(s - m * 60) }) };

/* ---- 部品の中身 ---- */
const sub = s => s.replace(/([A-Za-z\)])(\d+)/g, "$1<sub>$2</sub>");
const lib = $("#lib"), PICK = D.lib.findIndex(r => r.id === "sic-3c");
lib.innerHTML = D.lib.map(r => `<li><div><strong>${r.f ? sub(r.t) : r.t}</strong>${r.g ? `<b style="color:var(--grade${r.g})">${r.g}</b>` : ""}</div><i class="num" style="font-style:normal">${r.d} g/cm³</i><span>${r.s ? sub(r.s) : "&nbsp;"}</span></li>`).join("");
$("#methods").textContent = D.methods; $("#bib").textContent = D.bib;
const xr = $("#xls");
const irrTime = () => phi * 1e16 * 2 * 1.602176634e-19 / (cur * 1e-6);
function fillSheet() {         // core/xlsx_export.py の「dpa計算」シートの上のほうと同じ並び。黒い数字は式、入力は枠
  const s = irrTime(), p2 = v => String(v).padStart(2, "0"), ex = v => v.toExponential(2).replace("e+", "E+");
  const rows = [[4, "Irradiation time", "Fluence Φ", "Mean dpa in range", "Peak dpa"], [5, `${Math.floor(s / 3600)}:${p2(Math.floor(s / 60) % 60)}:${p2(Math.floor(s % 60))}`, ex(phi * 1e16), (A.mean * phi).toFixed(3), (A.peak * phi).toFixed(3)], [6, Math.round(s) + " s", "ions/cm²", `0.000–${A.end.toFixed(3)} µm`, `at ${A.peak_um.toFixed(3)} µm`],
    [8, "<b>01 Beam</b>", "", "", ""], [9, "Fluence from", "<u>Fluence</u>", "", ""], [10, "Beam current", `<u>${cur.toFixed(1)}</u>`, "µA", ""], [11, "Charge state q", "<u>2</u>", "", ""], [12, "Irradiated area", "<u>1</u>", "cm²", ""]];
  xr.innerHTML = rows.map(r => `<tr${r[0] === 5 ? ' class="ans"' : ""}>${r.map((c, i) => i ? `<td>${c}</td>` : `<th>${c}</th>`).join("")}</tr>`).join("");
}
const setRange = el => el.style.setProperty("--v", (el.value - el.min) / (el.max - el.min) * 100 + "%");
function fillResults() {
  $("#phiOut").innerHTML = sci(phi * 1e16) + " ions/cm²";
  $("#vMean").textContent = (A.mean * phi).toFixed(phi < .4 ? 2 : 1);
  $("#vPeak").textContent = (A.peak * phi).toFixed(phi < .4 ? 2 : 1);
  $("#vAt").textContent = (A.at_peak * phi).toFixed(3);
  $("#curOut").textContent = cur.toFixed(1) + " µA";
  $("#vTime").textContent = duration(irrTime());
  DMAX = top(A.peak * phi, [.4, .8, 1.6, 2, 4, 8]); AMAX = top(A.at_peak * phi, [.05, .1, .2, .5, 1]); setRange($("#phi")); setRange($("#cur")); fillSheet(); dirty = true;
}
$("#phi").addEventListener("input", e => { phi = e.target.value / 10; fillResults() });
$("#cur").addEventListener("input", e => { cur = +e.target.value; fillResults() });
$("#conc").addEventListener("input", e => { concUser = +e.target.value; dirty = true });

/* ---- スクロールの位置 → 段と進み ---- */
const arts = ["hero", "material", "beam", "calc", "run", "sequence", "analysis", "plan", "export"].map(id => document.getElementById(id));
const stage = $("#stage"), cv = $("#scene"), cx = cv.getContext("2d"), tour = $("#tour");
const mobile = () => innerWidth < 1000;
let W = 0, H = 0, tops = [], pos = -1, dirty = true, FONT = "";
function measure() {
  const r = stage.getBoundingClientRect(), dpr = Math.min(2, devicePixelRatio || 1);
  W = r.width; H = r.height;
  cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cx.setTransform(dpr, 0, 0, dpr, 0, 0);
  tops = arts.map(a => a.getBoundingClientRect().top + scrollY);
  FONT = getComputedStyle(document.body).fontFamily; dirty = true;
}
const focusLine = () => innerHeight * (mobile() ? .74 : .4);
function target() {            // 段の番号＋段の中の進み（0〜1）
  const y = scrollY + focusLine(); let i = arts.length - 1;
  while (i > 0 && y < tops[i]) i--;
  return i + clamp((y - tops[i]) / arts[i].offsetHeight, 0, .999);
}
function go(id, smooth) {
  const i = arts.findIndex(a => a.id === id); if (i < 0) return;
  scrollTo({ top: tops[i] + arts[i].offsetHeight * (i ? .66 : 0) - (i ? focusLine() : 0), behavior: smooth && !calm() ? "smooth" : "auto" });
}
$$("[data-go]").forEach(a => a.addEventListener("click", e => { e.preventDefault(); go(a.dataset.go, true); history.replaceState(null, "", "#" + a.dataset.go) }));

/* ---- 描画 ---- */
const poly = (pts, fill, stroke, lw) => { cx.beginPath(); pts.forEach((p, i) => i ? cx.lineTo(p[0], p[1]) : cx.moveTo(p[0], p[1])); cx.closePath(); if (fill) { cx.fillStyle = fill; cx.fill() } if (stroke) { cx.strokeStyle = stroke; cx.lineWidth = lw || 1; cx.stroke() } };
const text = (s, x, y, o) => { o = o || {}; cx.font = `${o.w || 400} ${o.s || 13}px ${o.mono ? '"Studio Mono",' : ""}${FONT}`; cx.fillStyle = o.c || col("textMuted"); cx.textAlign = o.a || "left"; cx.textBaseline = o.b || "middle"; cx.fillText(s, x, y) };

function block(R, o) {         // R: {x,y,w,h,dx,dy,top}
  const { x, y, w, h, dx, dy, top } = R, al = o.alpha === undefined ? 1 : o.alpha;
  if (al <= .01) return;
  const n = Math.max(1, o.n || 1), ni = Math.ceil(n - .001), la = i => clamp(n - i, 0, 1);
  const face = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], side = [[x + w, y], [x + w + dx, y - dy], [x + w + dx, y - dy + h], [x + w, y + h]], lid = [[x, y], [x + dx, y - dy], [x + w + dx, y - dy], [x + w, y]];
  cx.save(); cx.globalAlpha = al;
  if (o.mat < 1) { cx.save(); cx.globalAlpha = al * (1 - o.mat); cx.setLineDash([5, 4]); [face, side, lid].forEach(p => poly(p, null, col("textMuted", .7))); cx.restore() }
  if (o.mat > 0) {
    cx.save(); cx.globalAlpha = al * o.mat;
    const a = Math.min(.19, .03 + .032 * o.rho);
    poly(face, col("text", a)); poly(side, col("text", a + .05)); poly(lid, col("text", .035));
    if (o.known) { const yr = y + h * (o.rp || RP) / (R.z || Z), b = h * (o.drp || DRP) / (R.z || Z); cx.fillStyle = col("accent", .10 * o.beam); cx.fillRect(x, yr - b, w, 2 * b); poly([[x + w, yr - b], [x + w + dx, yr - b - dy], [x + w + dx, yr + b - dy], [x + w, yr + b]], col("accent", .10 * o.beam)) }
    for (let j = 1; j < ni; j++) { const xx = x + w * j / n; cx.strokeStyle = col("surface", la(j)); cx.lineWidth = R.gap || 4; cx.beginPath(); cx.moveTo(xx + dx, y - dy - .5); cx.lineTo(xx, y); cx.lineTo(xx, y + h + .5); cx.stroke() }
    [face, side, lid].forEach(p => poly(p, null, col("textMuted", .7)));
    cx.restore();
  }
  if (o.beam > 0) beam(R, o, n, ni, la);
  cx.restore();
}
function geom(R, n) {
  const { x, y, w, h, top } = R, tw = Math.min(w * .3, 104);
  return { tw, y0: top + (y - top) * .30, y1: top + (y - top) * .64, c: x + w / 2, laneX: i => x + w * (i + .5) / n, band: Math.min(tw, w / n * .5) };
}
function beam(R, o, n, ni, la) {
  const { y, h, top } = R, g = geom(R, n), S = Math.max(R.strands || 32, ni), split = n > 1.001;
  const endY = y + h * (o.rp || RP) / (R.z || Z), spread = h * (o.drp || DRP) / (R.z || Z);
  const head = top + (endY + spread * 2 - top) * o.beam;
  cx.save(); cx.beginPath(); cx.rect(0, 0, W, head); cx.clip();
  const lane = j => Math.min(ni - 1, Math.floor((j + .5) * n / S)), cnt = {}, seen = {};
  for (let j = 0; j < S; j++) cnt[lane(j)] = (cnt[lane(j)] || 0) + 1;
  for (let j = 0; j < S; j++) {
    const l = lane(j), r = seen[l] = (seen[l] === undefined ? 0 : seen[l] + 1), a = split ? la(l) : 1; if (a <= 0) continue;
    const xt = g.c + ((j + .5) / S - .5) * g.tw, lc = split ? g.laneX(l) : g.c, xl = cnt[l] > 1 ? lc + ((r + .5) / cnt[l] - .5) * g.band : lc, ym = (g.y0 + g.y1) / 2;
    cx.strokeStyle = col("accent", .62 * a); cx.lineWidth = R.lw || 1.25; cx.beginPath(); cx.moveTo(xt, top);
    if (split) { cx.lineTo(xt, g.y0); cx.bezierCurveTo(xt, ym, xl, ym, xl, g.y1) }
    cx.lineTo(xl, y); cx.stroke();
    cx.strokeStyle = col("accent", .28 * a); cx.lineWidth = 1;
    cx.beginPath(); cx.moveTo(xl, y + 1); cx.lineTo(xl + (jit(l, j + 7) - .5) * g.band * .8, endY + (jit(j, l) - .5) * 2 * spread); cx.stroke();
  }
  cx.restore();
  if (o.flow > 0) {            // 走っているあいだ、イオンの点が束を下る
    const per = ni > 10 ? 2 : ni > 5 ? 2 : 4, cntD = ni * per, t = calm() ? 0 : o.t;
    for (let i = 0; i < cntD; i++) {
      const l = Math.floor(i / per), k = i % per, p = calm() ? .35 + .5 * jit(l, k) : (t / 2.1 + (k + jit(l, k) * .8) / per + jit(l, 4)) % 1;
      const xt = g.c + ((l + (k + .5) / per) / n - .5) * g.tw, xl = (split ? g.laneX(l) : g.c) + ((k + .5) / per - .5) * g.band, yy = top + p * (endY - top);
      let px = xl, py = yy;
      if (split && yy <= g.y0) px = xt; else if (split && yy < g.y1) { const s = (yy - g.y0) / (g.y1 - g.y0), u = 1 - s, ym = (g.y0 + g.y1) / 2; px = u * u * u * xt + 3 * u * u * s * xt + 3 * u * s * s * xl + s * s * s * xl; py = u * u * u * g.y0 + 3 * u * s * ym + s * s * s * g.y1 }
      cx.fillStyle = col("signalLine", o.flow * la(l) * Math.min(1, p / .08, (1 - p) / .1)); cx.beginPath(); cx.arc(px, py, R.dot || 2.4, 0, 7); cx.fill();
    }
  }
}
function stopped(R, o) {        // 止まったイオン。深さは実際の計算の分布
  cx.fillStyle = col("accent", .72 * (o.alpha === undefined ? 1 : o.alpha));
  o.zs.forEach((z, j) => { if (jit(j, 9) > o.show) return; const xx = R.x + R.w * (Math.floor(jit(j, 3) * 16) + .5) / 16 + (jit(j, 1) - .5) * R.w / 16 * .72; cx.beginPath(); cx.arc(xx, R.y + R.h * z / (R.z || Z), o.r, 0, 7); cx.fill() });
}
function depthRuler(R, a) {
  if (a <= .01) return; cx.save(); cx.globalAlpha = a; cx.strokeStyle = col("textMuted"); cx.lineWidth = 1; cx.beginPath();
  const x = R.x - 10; cx.moveTo(x, R.y); cx.lineTo(x, R.y + R.h);
  for (let k = 0; k <= 8; k++) { const yy = R.y + R.h * k / 8; cx.moveTo(x, yy); cx.lineTo(x - (k % 2 ? 3 : 6), yy) } cx.stroke();
  for (let k = 0; k <= 4; k += R.h < 85 ? 2 : 1) text((k * .5).toFixed(1), x - 11, R.y + R.h * k / 4, { a: "right", mono: 1 });
  text("µm", x - 11, R.y + R.h + 18, { a: "right" }); cx.restore();
}

function layout(k, v, ex) {    // カードの位置（k：0 はじめの画面 → 1 作業の画面、v：右の欄）
  const m = mobile(), cs = getComputedStyle(root), story = m ? 10 : lerp(10, parseFloat(cs.getPropertyValue("--story")), k), ins = parseFloat(cs.getPropertyValue("--ins"));
  if (m) {
    const top = lerp(6, 42, k), strip = lerp(0, clamp(H * .4, 200, 220), v), bot = H - 8 - innerHeight * (+cs.getPropertyValue("--hc") || 8) / 100 * (1 - k); stage.style.setProperty("--sh", bot + 8 + "px");
    return { main: { x: 10, y: top, w: W - 20, h: bot - top - strip - (v ? 8 * v : 0) }, side: { x: 10, y: bot - strip, w: W - 20, h: strip }, m };
  }
  const top = lerp(62, 98, k), bot = H - lerp(10, 40, k), sw = ins * v, right = W - 10 - sw - 10 * v;
  return { main: { x: story, y: top, w: right - story, h: bot - top }, side: { x: W - 10 - ins, y: top, w: ins, h: bot - top }, m };
}
const css = (el, r) => { el.style.left = r.x + "px"; el.style.top = r.y + "px"; el.style.width = r.w + "px"; el.style.height = r.h + "px" };
function workRect(M, m) {
  const pad = m ? 14 : 36, rul = m ? 40 : 52, room = m ? 46 : 128, head = m ? 40 : 76;
  let w = Math.min((M.w - pad * 2 - rul) / 1.2, m ? 250 : 560), dx = w * .18, dy = w * .075, y = M.y + head + room + dy, h = M.y + M.h - (m ? 26 : 46) - y;
  if (!m && h > w * 1.15) { y += (h - w * 1.15) * .5; h = w * 1.15 } const x = M.x + (M.w - (w + dx + rul)) / 2 + rul;
  return { x, y, w, h, dx, dy, top: M.y + head, gap: m ? 2 : 4, lw: m ? 1 : 1.25, dot: m ? 1.8 : 2.4 };
}
function heroRect(M, m) {
  if (m) { const w = Math.min(M.w * .72, 340), dx = w * .18, dy = w * .075, x = M.x + (M.w - w - dx) / 2, y = M.y + M.h * .34 + dy; return { x, y, w, h: M.y + M.h - 22 - y, dx, dy, top: M.y + 16, gap: 2, lw: 1, dot: 2 } }
  const w = Math.min(M.w * .345, 620), dx = w * .2, dy = w * .085, x = M.x + M.w * .55, y = M.y + M.h * .36 + dy;
  return { x, y, w, h: Math.min(M.y + M.h - 56 - y, w), dx, dy, top: M.y + 34, gap: 4, lw: 1.25, dot: 2.6, strands: 48 };
}
const mixR = (a, b, t) => { const o = {}; for (const k in b) o[k] = typeof b[k] === "number" && typeof a[k] === "number" ? lerp(a[k], b[k], t) : b[k]; return o };

function plots(M, m) {         // 分析の 2 つの図の枠
  const l = m ? 40 : 76, r = m ? 16 : 40, t = m ? 54 : 104, b = m ? 42 : 58, x = M.x + l, w = M.w - l - r, y = M.y + t, h = M.h - t - b, gap = m ? 24 : 44, h1 = (h - gap) * (m ? .6 : .6);
  return { x, w, y1: y, h1, y2: y + h1 + gap, h2: h - gap - h1, fs: m ? 11 : 13 };
}
function slotPlots() {
  const s = stage.getBoundingClientRect(), r = $("#figSlot").getBoundingClientRect(), m = mobile();
  const x = r.left - s.left + (m ? 40 : 52), w = r.width - (m ? 54 : 76), y = r.top - s.top + (m ? 48 : 60), h = r.height - (m ? 92 : 108), gap = m ? 24 : 32, h1 = (h - gap) * .6;
  return { x, w, y1: y, h1, y2: y + h1 + gap, h2: h - gap - h1, fs: m ? 10 : 12 };
}
const top = (v, s) => s.find(x => x >= v);
let DMAX = 4, AMAX = .5;
function graph(G, a, curve, pie, paper) {
  const X = z => G.x + z / Z * G.w, Y1 = v => G.y1 + G.h1 * (1 - v / DMAX), Y2 = v => G.y2 + G.h2 * (1 - v / AMAX), fs = G.fs, small = G.h1 < 130;
  cx.save(); cx.globalAlpha = a; cx.lineWidth = 1;
  const ax = (y, h, ticks, Y, f) => {
    cx.strokeStyle = col("text", .75); cx.beginPath(); cx.moveTo(G.x, y); cx.lineTo(G.x, y + h); cx.lineTo(G.x + G.w, y + h);
    ticks.forEach(v => { cx.moveTo(G.x, Y(v)); cx.lineTo(G.x - 5, Y(v)) }); for (let k = 0; k <= 4; k++) { cx.moveTo(X(k / 2), y + h); cx.lineTo(X(k / 2), y + h + 5) } cx.stroke();
    ticks.forEach(v => text(f(v), G.x - 9, Y(v), { a: "right", mono: 1, s: fs }));
  };
  ax(G.y1, G.h1, (small ? [0, .5, 1] : [0, .25, .5, .75, 1]).map(v => v * DMAX), Y1, v => String(+v.toFixed(2))); ax(G.y2, G.h2, [0, .5, 1].map(v => v * AMAX), Y2, v => String(+v.toFixed(3)));
  for (let k = 0; k <= 4; k++) text((k / 2).toFixed(1), X(k / 2), G.y2 + G.h2 + 15, { a: "center", mono: 1, s: fs });
  text("dpa", G.x, G.y1 - 6, { s: fs, c: col("text"), w: 500, b: "bottom" }); text("Si [at.%]", G.x, G.y2 - 6, { s: fs, c: col("text"), w: 500, b: "bottom" });
  text("Depth [µm]", G.x + G.w, G.y2 + G.h2 + (small ? 28 : 34), { a: "right", s: fs, c: col("text") });
  if (curve > 0) {
    cx.save(); cx.beginPath(); cx.rect(G.x - 2, 0, G.w * curve + 2, H); cx.clip(); cx.lineJoin = "round"; cx.strokeStyle = col("text"); cx.lineWidth = small ? 1.6 : 2;
    [[A.dpa, Y1], [A.at, Y2]].forEach(([ys, Y]) => { cx.beginPath(); A.depth.forEach((z, i) => i ? cx.lineTo(X(z), Y(ys[i] * phi)) : cx.moveTo(X(z), Y(ys[i] * phi))); cx.stroke() });
    cx.restore();
    const lab = clamp((curve - .8) / .2, 0, 1) * (1 - paper) ;
    if (lab > 0) { cx.globalAlpha = a * lab; const d = (z, v, Y, s) => { cx.fillStyle = col("surface"); cx.strokeStyle = col("text"); cx.lineWidth = 2; cx.beginPath(); cx.arc(X(z), Y(v), 3.5, 0, 7); cx.fill(); cx.stroke(); text(s, X(z) + (small ? -8 : -10), Y(v) - 8, { a: "right", mono: 1, w: 500, c: col("text"), s: fs }) };
      d(A.peak_um, A.peak * phi, Y1, (A.peak * phi).toFixed(phi < .4 ? 2 : 1) + " dpa"); d(A.at_peak_um, A.at_peak * phi, Y2, (A.at_peak * phi).toFixed(3)); cx.globalAlpha = a }
  }
  if (pie > 0 && paper < 1) {  // 押し込み深さの上限：t/5 は実線、t/8.4 は破線
    cx.globalAlpha = a * pie * (1 - paper); cx.strokeStyle = col("text"); cx.lineWidth = 1.5; const yb = G.y1 + G.h1, yt = lerp(yb, G.y1, pie);
    cx.beginPath(); cx.moveTo(X(.34), yb); cx.lineTo(X(.34), yt); cx.stroke(); if (!mobile()) { cx.setLineDash([5, 4]); cx.beginPath(); cx.moveTo(X(.2024), yb); cx.lineTo(X(.2024), yt); cx.stroke(); cx.setLineDash([]); text("t/8.4", X(.2024), G.y1 - 6, { a: "center", b: "bottom", w: 500, c: col("text"), s: fs }) }
    text("t/5", X(.34) - 2, G.y1 - 6, { b: "bottom", w: 500, c: col("text"), s: fs });
    if (!mobile()) { const yy = G.y1 + G.h1 + 20; cx.strokeStyle = col("text", .7); cx.lineWidth = 1; cx.beginPath(); cx.moveTo(X(0), yy - 5); cx.lineTo(X(0), yy + 5); cx.moveTo(X(1.7), yy - 5); cx.lineTo(X(1.7), yy + 5); cx.moveTo(X(0), yy); cx.lineTo(X(1.7), yy); cx.stroke(); cx.fillStyle = col("surface"); cx.fillRect(X(.85) - 52, yy - 9, 104, 18); text("t = 1.70 µm", X(.85), yy, { a: "center", mono: 1, s: fs, c: col("text") }) }
  }
  cx.restore();
}

const el = { main: $("#mainCard"), side: $("#sideCard"), flow: $(".flow"), exp: $("#exportBtn"), head: $(".cardhead"), status: $(".status"), docs: $("#docs"), title: $("#sceneTitle"), tag: $("#sceneTag"), typed: $("#typed"), hero: $("#hero .copy"), st: $("#stText") };
const setText = (e, s) => { if (e.textContent !== s) e.textContent = s };
const NAME = "Si 3 MeV 2+";
let lastStep = -1;
function draw(time) {
  const i = Math.floor(pos), t = pos - i, m = mobile();
  const S = (at, a, b) => i > at ? 1 : i < at ? 0 : ease(clamp((t - a) / (b - a), 0, 1)), L = (at, a, b) => i > at ? 1 : i < at ? 0 : clamp((t - a) / (b - a), 0, 1);
  const k = m ? S(1, -.35, .05) || (i === 0 ? ease(clamp((t - .72) / .28, 0, 1)) : 0) : ease(clamp(scrollY / (innerHeight * .62), 0, 1));
  const rew = clamp(k * 1.35, 0, 1), exp = S(8, 0, .12), page = L(8, .03, .09), late = m && innerWidth < 640 && i === 8 && t > .5, v = ease(clamp(k * 2 - 1, 0, 1)) * (1 - S(8, 0, .1));
  const Lg = layout(k, v, exp); css(el.main, Lg.main); css(el.side, Lg.side);
  el.side.style.opacity = v; el.side.style.visibility = v < .02 ? "hidden" : ""; el.side.style.transform = m ? "" : `translateX(${(1 - v) * 40}px)`;
  el.flow.style.left = Lg.main.x + 6 + "px"; el.flow.style.opacity = el.status.style.opacity = clamp(k * 2 - 1, 0, 1); const an = i > 6 ? 1 : i === 6 ? clamp(t * 12, 0, 1) : 0; el.flow.style.opacity = clamp(k * 2 - 1, 0, 1) * (1 - an); el.flow.style.visibility = k < .5 || an > .98 ? "hidden" : ""; el.exp.style.opacity = i === 8 ? 1 - clamp(t * 8, 0, 1) : an; el.exp.style.visibility = +el.exp.style.opacity < .02 ? "hidden" : ""; el.exp.style.left = Lg.main.x + (m ? 0 : 2) + "px"; el.exp.style.top = (m ? 2 : 57) + "px"; const pv = i === 6 ? clamp((t - .2) * 10, 0, 1) : 1; $$('[data-p="6"] strong').forEach(e => e.style.opacity = pv);
  el.head.style.opacity = clamp(k * 3 - 2, 0, 1) * (1 - clamp(exp * 4, 0, 1));
  el.status.style.left = Lg.main.x + 6 + "px"; if (!m) el.hero.style.opacity = 1 - clamp(k * 2.4 - .5, 0, 1); else el.hero.style.opacity = "";
  el.docs.style.opacity = page; el.docs.style.visibility = page > .01 ? "visible" : "hidden"; el.docs.classList.toggle("late", late);

  const mat = Math.max(1 - rew * 1.6, S(1, .5, .66)), typed = Math.round(L(2, .22, .5) * NAME.length);
  let n = i < 3 ? lerp(16, 1, ease(rew)) : lerp(1, 16, S(3, .3, .72)); if (i === 3 && concUser) n = concUser;
  const b = Math.max(1 - rew * 1.4, S(2, .52, .8)), done = L(4, .2, .82), seq = S(5, .02, .2) * (1 - S(6, 0, .05)), done2 = L(5, .24, .9);
  const rot = S(6, .02, .22), curve = L(6, .2, .34), pie = S(7, .12, .4);

  /* 欄の中身 */
  const step = i === 0 ? (k > .5 ? 1 : 0) : i;
  if (step !== lastStep) {
    $$(".panel").forEach(p => p.classList.toggle("on", +p.dataset.p === step));
    const f = Math.min(step === 4 ? 3 : step === 5 ? 4 : step, 5);
    $$(".flow a").forEach(a => { const q = +a.dataset.f; a.classList.toggle("on", q === f); a.classList.toggle("done", q < f) });
    $$(".mode a").forEach(a => a.classList.toggle("on", (step >= 6) === (a.dataset.mode === "analysis")));
    el.st.textContent = T.status[step] || ""; if (lastStep === 3) { concUser = 0 }
    $$(".st").forEach(s => s.classList.toggle("on", (step === 4 || step === 5) && s.dataset.s === "run" || step === 5 && s.dataset.s === "q"));

    lastStep = step;
  }
  setText(el.title, step < 2 ? (mat > .5 && i === 1 ? "SiC" : T.newmat) : step === 5 ? T.seqtitle : "3 MeV Si → SiC"); el.tag.style.display = step === 3 || step === 4 || step >= 6 ? "" : "none";
  if (step === 1) {
    const h = Math.min(PICK, Math.floor(L(1, .22, .46) * (PICK + 1))), rh = 56, win = lib.parentNode.clientHeight;
    [...lib.children].forEach((li, q) => li.classList.toggle("on", q === h && i === 1)); lib.style.transform = `translateY(${-clamp((h + (m ? 1 : 2)) * rh - win, 0, 999)}px)`;
    $("#picked").classList.toggle("on", i === 1 && t > .5);
  }
  if (step === 2) { setText(el.typed, NAME.slice(0, typed)); $$("#beamFields>div").forEach((d, q) => d.classList.toggle("on", typed >= [2, 8, 11, 11][q])) }
  if (step === 3) { const c = Math.max(1, Math.round(n)), r = $("#conc"); if (+r.value !== c) r.value = c; setRange(r); setText($("#concOut"), String(c)); setText($("#split"), c === 1 ? fmt(T.split1, { a: "10,000" }) : fmt(T.split, { n: c, a: comma(Math.round(10000 / c)) })); const la = $("#lanes"); if (la.children.length !== c) la.innerHTML = Array.from({ length: c }, (_, j) => `<li><b>TRIM ${j + 1}</b>seed ${j + 1}</li>`).join("") }
  if (step === 4) { $("#progBar").style.width = done * 100 + "%"; setText($("#chunks"), fmt(T.chunks, { done: Math.floor(done * 16 + .001), total: 16 })); const g = S(4, .04, .24); $("#race1").style.width = g * 100 + "%"; $("#race2").style.width = g * 10.1 + "%" }
  if (step === 5) $$(".st")[1].classList.toggle("on", done2 < .5);
  if (step === 5) $$("#gantt li").forEach((li, q) => { const p = clamp(done2 * 2 - (q - 1), 0, 1), w = q === 0 ? 1 : p; li.querySelector("i>i").style.setProperty("--v", w * 100 + "%"); setText(li.querySelector("em"), w >= 1 ? T.done : w > 0 ? T.running : T.queued) });
  setText($("#stConc"), String(Math.max(1, Math.round(n))));

  /* 図 */
  cx.clearRect(0, 0, W, H);
  let R = mixR(heroRect(Lg.main, m), workRect(Lg.main, m), k);
  const flow = i === 0 ? clamp(1 - rew * 2, 0, 1) : i === 4 ? clamp(done * 20, 0, 1) * clamp((1 - done) * 12, 0, 1) : i === 5 ? 0 : 0;
  const full = R;
  if (seq > 0) {
    const M = Lg.main, w = (M.w - (m ? 40 : 96)) / 3 / 1.18, gapx = w * 1.18 + (m ? 6 : 16), h = Math.min(w * 1.45, M.h * .44), y = M.y + M.h * (m ? .5 : .43), x0 = M.x + (m ? 14 : 32), mk = q => ({ x: x0 + q * gapx, y, w, h, dx: w * .18, dy: w * .075, top: y - (m ? 44 : 130), gap: m ? 1 : 2, lw: 1, dot: 1.8, strands: 16, z: ZS });
    const sa = clamp((seq - .7) / .3, 0, 1);
    [1, 2].forEach(q => { const p = clamp(done2 * 2 - (q - 1), 0, 1); const r = mk(q), o = SQ[q]; block(r, { mat: 1, rho: o.rho, rp: o.rp, drp: o.drp, beam: p > 0 ? 1 : 0, n: 16, known: true, flow: p > 0 && p < 1 ? 1 : 0, t: time, alpha: sa }); stopped(r, { zs: o.z, show: p, r: 1.2, alpha: sa }); if (!m) label(r, q, sa) });
    R = mixR({ ...full, z: Z }, mk(0), seq); R.strands = seq > .5 ? 16 : 32; if (!m) label(mk(0), 0, sa);
  }
  function label(r, q, a) { cx.save(); cx.globalAlpha = a; text(String(q + 1), r.x + 2, r.y + r.h + 24, { mono: 1, s: 14 }); let x = r.x + 20; for (const c of ["SiC", "SiO2", "Al2O3"][q].split(/(\d)/)) { const n = /\d/.test(c); text(c, x, r.y + r.h + (n ? 28 : 24), { s: n ? 11.5 : 16, w: 500, c: col("text") }); x += cx.measureText(c).width } cx.restore() }

  if (rot <= 0) {
    block(R, { mat, rho: 3.21, beam: b, n, known: true, flow, t: time });
    depthRuler(R, clamp(k * 3 - 2, 0, 1) * (1 - seq));
    const heroDone = i === 0 ? 1 - rew : 0, show = i === 0 ? heroDone : done;
    if (show > 0) dots.forEach((d, j) => { if (d.o > show || (seq > .5 && (j >> 4) % 2)) return; const l = j % 16, xx = R.x + R.w * (l + .5) / 16 + (d.a - .5) * R.w / 16 * .72; cx.fillStyle = col("accent", .72); cx.beginPath(); cx.arc(xx, R.y + R.h * d.z / (R.z || Z), m || seq > .5 ? 1.2 : 1.7, 0, 7); cx.fill() });
    if (i === 3 && !m && n > 1.5) { cx.save(); cx.globalAlpha = clamp(n - 1.5, 0, 1); text(fmt(T.sum, { n: Math.round(n) }), R.x + R.w / 2, R.y + R.h + 24, { a: "center", s: 14 }); cx.restore() }
  } else {
    /* ブロックが横に倒れて、深さの軸がそのままグラフの横軸になる */
    if (late) return false;
    const G0 = plots(Lg.main, m), G = exp > 0 ? mixR(G0, slotPlots(), exp) : G0, gx = G.x + G.w / 2, gh = G.y2 + G.h2 - G.y1, gy = G.y1 + gh / 2;
    const th = -Math.PI / 2 * ease(clamp(rot / .72, 0, 1)), q = ease(clamp(rot / .72, 0, 1)), ga = clamp((rot - .66) / .34, 0, 1), drop = ease(clamp((rot - .6) / .4, 0, 1));
    const cxx = lerp(R.x + R.w / 2, gx, q), cyy = lerp(R.y + R.h / 2, gy, q), ww = lerp(R.w, gh, q), hh = lerp(R.h, G.w, q), cs = Math.cos(th), sn = Math.sin(th);
    const P = (u, z) => { const a = (u - .5) * ww, c = (z / Z - .5) * hh; return [cxx + a * cs - c * sn, cyy + a * sn + c * cs] };
    if (b > 0 && rot < .3) block(R, { mat: 1, rho: 3.21, beam: 1, n: 16, known: true, flow: 0, t: 0, alpha: 1 - rot / .3 });
    const zE = lerp(Z, A.end, ga), al = clamp(rot / .2, 0, 1) * lerp(1, .75, ga) * (1 - clamp(exp * 4, 0, 1));
    poly([P(0, 0), P(1, 0), P(1, zE), P(0, zE)], col("text", .115 * al), ga < 1 ? col("textMuted", .7 * (1 - ga) * al) : null);
    if (ga < 1) for (let j = 1; j < 16; j++) { const p1 = P(j / 16, 0), p2 = P(j / 16, zE); cx.strokeStyle = col("surface", (1 - ga) * clamp(rot / .2, 0, 1)); cx.lineWidth = 3; cx.beginPath(); cx.moveTo(...p1); cx.lineTo(...p2); cx.stroke() }
    if (!late) graph(G, ga, curve, pie, clamp(exp * 4, 0, 1));
    const X = z => G.x + z / Z * G.w, dA = 1 - clamp(exp * 4, 0, 1);
    if (dA > .01) dots.forEach((d, j) => { const l = j % 16, p = P((l + .5 + (d.a - .5) * .72) / 16, d.z), f = interp(A.at, d.z) * phi, ty = G.y2 + G.h2 * (1 - clamp(f / AMAX, 0, 1) * d.h), x = lerp(p[0], X(d.z), drop), y = lerp(p[1], ty, drop); cx.fillStyle = col("accent", lerp(.72, .5, drop) * dA); cx.beginPath(); cx.arc(x, y, m ? 1.2 : 1.7, 0, 7); cx.fill() });
  }
  return flow > 0 || (i === 5 && done2 < 1);
}

/* ---- 進める ---- */
let raf = 0, seen = true;
function frame(ms) {
  raf = 0; const to = target(); if (pos < 0) pos = to;
  const d = to - pos; pos = calm() || Math.abs(d) > 2.5 ? to : Math.abs(d) < .0008 ? to : pos + d * .16;
  const moving = pos !== to; let live = false;
  if (moving || dirty || frame.live) { dirty = false; live = draw(ms / 1000) }
  frame.live = live && !calm();
  if ((moving || frame.live || dirty) && seen) kick();
}
const kick = () => { if (!raf) raf = requestAnimationFrame(frame) };
addEventListener("scroll", () => { dirty = true; kick(); spinWheel(); $(".mode").classList.toggle("out", scrollY > tour.offsetHeight - innerHeight * .5) }, { passive: true });
addEventListener("resize", () => { measure(); plotB(); kick() });
new IntersectionObserver(e => { seen = e[0].isIntersecting; if (seen) { dirty = true; kick() } }).observe(tour);
document.addEventListener("input", kick);

/* ---- ディグレーダー ---- */
const NS = "http://www.w3.org/2000/svg", types = [["open", T.deg.open, fmt(T.deg.pass, {})], ["foil1", "Al 5 µm", fmt(T.deg.after, { e: "1.78" })], ["foil2", "Al 5.5 µm", fmt(T.deg.after, { e: "1.64" })], ["foil3", "Al 6 µm", fmt(T.deg.after, { e: "1.50" })], ["shield", "Ta", T.deg.stop]];
const shade = [0, .09, .17, .25, .42], cnts = [0, 1, 2, 3, 4].map(k => B.slots.filter(s => s === k).length);
const arc = (r1, r2, a0, a1) => { const p = (r, a) => (200 + r * Math.cos(a)).toFixed(2) + " " + (200 + r * Math.sin(a)).toFixed(2); return `M${p(r2, a0)}A${r2} ${r2} 0 0 1 ${p(r2, a1)}L${p(r1, a1)}A${r1} ${r1} 0 0 0 ${p(r1, a0)}Z` };
(function () {
  const st = Math.PI / 9;
  let s = `<svg viewBox="0 0 400 400" role="img" aria-label="${fmt(T.deg.slots, { n: 18 })}"><g id="rot">`;
  B.slots.forEach((k, i) => { const c = -Math.PI / 2 + i * st, mid = 143; s += `<path data-k="${k}" d="${arc(104, 182, c - st / 2, c + st / 2)}" fill="var(--text)" fill-opacity="${shade[k]}" stroke="var(--textMuted)"/>` + (k ? `<text x="${200 + mid * Math.cos(c)}" y="${200 + mid * Math.sin(c)}" transform="rotate(${i * 20} ${200 + mid * Math.cos(c)} ${200 + mid * Math.sin(c)})" text-anchor="middle" dominant-baseline="central" font-size="18" font-family="Studio Mono,Studio Sans" fill="var(--text)">${["", "5", "5.5", "6", "Ta"][k]}</text>` : "") });
  s += `</g><path d="M200 15L191 1H209Z" fill="var(--signalLine)"/><path d="${arc(104, 182, -Math.PI / 2 - st / 2, -Math.PI / 2 + st / 2)}" fill="none" stroke="var(--signalLine)" stroke-width="2.5" id="wSel"/><text x="200" y="194" text-anchor="middle" font-size="20" font-weight="500" fill="var(--text)" id="wNow"></text><text x="200" y="220" text-anchor="middle" font-size="18" fill="var(--textMuted)" id="wSub"></text></svg>`;
  $("#wheel").innerHTML = s;
  $("#slots").innerHTML = types.map((t, k) => `<button data-k="${k}" type="button"><svg viewBox="0 0 24 24"><rect x="2" y="2" width="20" height="20" rx="4" fill="var(--text)" fill-opacity="${shade[k]}" stroke="var(--textMuted)"/></svg><span>${t[1]} <small>${cnts[k]}/18</small></span><small>${t[2]}</small></button>`).join("");
})();
function plotB() {
  const w = $("#plotB").clientWidth, h = innerWidth < 1000 ? 220 : 250, b = h - 40, l = 34, X = z => l + z / 6 * (w - l - 6), mx = Math.max(...B.combined) * 1.08, Y = v => b - v / mx * (b - 26);
  const line = ys => ys.map((v, i) => (i ? "L" : "M") + X(B.depth[i]).toFixed(1) + " " + Y(v).toFixed(1)).join("");
  let g = `<svg width="${w}" height="${h}" role="img" aria-label="${T.deg.y}, Depth [µm]"><path d="M${l} 22V${b}H${X(6)}" fill="none" stroke="var(--text)" stroke-opacity=".75"/>`;
  for (let z = 0; z <= 6; z++) g += `<path d="M${X(z)} ${b}v5" stroke="var(--text)" stroke-opacity=".75"/><text x="${X(z) + (z ? 0 : 0)}" y="${b + 19}" text-anchor="${z ? z === 6 ? "end" : "middle" : "start"}">${z}</text>`;
  g += `<text x="${X(6)}" y="${h - 3}" text-anchor="end">Depth [µm]</text><text x="${l}" y="13">He [10³ cm⁻¹]</text>`;
  for (let v = 0; v < mx; v += 5000) g += `<path d="M${l} ${Y(v)}h-5" stroke="var(--text)" stroke-opacity=".75"/><text x="${l - 9}" y="${Y(v) + 4}" text-anchor="end">${v / 1000}</text>`;
  ["open", "foil1", "foil2", "foil3"].forEach((k, i) => g += `<path class="comp" data-k="${i}" d="${line(B[k])}" fill="none" stroke="var(--text)" stroke-opacity=".4"/>`);
  g += `<path d="${line(B.combined)}" fill="none" stroke="var(--text)" stroke-width="2" stroke-linejoin="round"/></svg>`;
  $("#plotB").innerHTML = g;
  const k = wNow; wNow = -1; if (k >= 0) pickSlot(k);
}
let hold = -1, wNow = -1;
function pickSlot(k) {
  if (k === wNow) return; wNow = k;
  $$("#slots button").forEach(b => b.classList.toggle("on", +b.dataset.k === k));
  $$(".comp").forEach(p => { const on = +p.dataset.k === k; p.setAttribute("stroke", on ? "var(--signalLine)" : "var(--text)"); p.setAttribute("stroke-opacity", on ? 1 : .4); p.setAttribute("stroke-width", on ? 2.5 : 1) });
  $("#wNow").textContent = types[k][1]; $("#wSub").textContent = types[k][2];
}
function spinWheel() {
  const r = $("#wheel").getBoundingClientRect(); if (r.bottom < -200 || r.top > innerHeight + 200) return;
  const p = clamp((innerHeight - r.top) / (innerHeight + r.height), 0, 1), a = hold >= 0 ? -hold * 20 : -(p * 400 - 60);
  const g = $("#rot"); const n = Math.round(-a / 20); g.style.transform = `rotate(${-n * 20}deg)`;
  pickSlot(B.slots[((n % 18) + 18) % 18]);
}
$$("#slots button").forEach(b => { const on = () => { hold = B.slots.indexOf(+b.dataset.k); if (+b.dataset.k && +b.dataset.k < 4) hold += 1; spinWheel() }; b.addEventListener("click", on); b.addEventListener("focus", on); b.addEventListener("mouseenter", on); b.addEventListener("mouseleave", () => { hold = -1; spinWheel() }); b.addEventListener("blur", () => { hold = -1; spinWheel() }) });

/* ---- バッジ（qml/tutorial/GymBadge.qml と同じ形）と確認問題 ---- */
const kinds = ["crystal", "ion", "split", "graph"], bst = kinds.map(() => ({ ring: 0, fill: 0 }));
$("#badges").innerHTML = D.chapters.map(c => `<div><canvas width="208" height="208" aria-hidden="true"></canvas>${c}</div>`).join("");
function badge(cv, kind, st) {
  const c = cv.getContext("2d"), w = 208, o = w / 2, lw = w * .05, r = o - lw / 2 - .5, s = (r - lw * 1.4) * 2 * .72 * (st.fill ? .92 + .08 * st.fill : 1), h = s / 2, on = st.fill > .01, TAU = Math.PI * 2;
  c.clearRect(0, 0, w, w); c.lineWidth = lw; c.strokeStyle = col("text", .1); c.beginPath(); c.arc(o, o, r, 0, TAU); c.stroke();
  if (st.ring > 0) { c.strokeStyle = col("accent"); c.lineCap = st.ring < 1 ? "round" : "butt"; c.beginPath(); c.arc(o, o, r, -TAU / 4, -TAU / 4 + TAU * st.ring); c.stroke() }
  const shape = k => { c.beginPath();
    if (kind === "crystal") for (let i = 0; i < 6; i++) { const a = -TAU / 4 + i * TAU / 6; c.lineTo(o + h * k * Math.cos(a), o + h * k * Math.sin(a)) }
    else if (kind === "ion") { const rr = h * .72 * k, y = o - h * .18, tip = o + h * k, a = Math.asin(Math.min(.99, rr / (tip - y))); c.moveTo(o, tip); c.lineTo(o - rr * Math.cos(a), y + rr * Math.sin(a)); c.arc(o, y, rr, Math.PI - a, TAU + a) }
    else if (kind === "split") { const q = h * .9 * k; c.roundRect(o - q, o - q, 2 * q, 2 * q, q * .28) }
    else { const x0 = o - h * .85 * k, x1 = o + h * .85 * k, y0 = o - h * .9 * k, y1 = o + h * k, rc = h * .18 * k; c.moveTo(x0 + rc, y0); c.lineTo(x1 - rc, y0); c.quadraticCurveTo(x1, y0, x1, y0 + rc); c.lineTo(x1, y0 + (y1 - y0) * .5); c.quadraticCurveTo(x1, y1 - (y1 - y0) * .12, o, y1); c.quadraticCurveTo(x0, y1 - (y1 - y0) * .12, x0, y0 + (y1 - y0) * .5); c.lineTo(x0, y0 + rc); c.quadraticCurveTo(x0, y0, x0 + rc, y0) }
    c.closePath() };
  if (on) { c.globalAlpha = st.fill; c.fillStyle = col("accent"); shape(1); c.fill(); c.strokeStyle = col("surface", .5); c.lineWidth = 2.5; shape(.86); c.stroke(); c.globalAlpha = 1 } else { c.strokeStyle = col("textMuted"); c.lineWidth = 3; c.setLineDash([5, 5]); shape(1); c.stroke(); c.setLineDash([]) }
  c.strokeStyle = c.fillStyle = on ? col("surface") : col("textMuted", .45); c.lineWidth = 4.2; c.lineCap = c.lineJoin = "round"; const m = h, ln = (...p) => { c.beginPath(); c.moveTo(p[0], p[1]); for (let i = 2; i < p.length; i += 2) c.lineTo(p[i], p[i + 1]); c.stroke() }, dot = (x, y, q) => { c.beginPath(); c.arc(x, y, q, 0, TAU); c.fill() };
  if (kind === "crystal") { for (let i = 0; i < 6; i++) { const a = -TAU / 4 + i * TAU / 6, x = o + m * .5 * Math.cos(a), y = o + m * .5 * Math.sin(a); ln(o, o, x, y); dot(x, y, m * .09) } dot(o, o, m * .07) }
  else if (kind === "ion") { const y = o - m * .12, q = m * .2; dot(o, y, q); for (let j = -1; j <= 1; j++) ln(o + j * q * .7, y - q * 1.35, o + j * q * .7, y - q * 2.1); for (let k = 0; k < 3; k++) { const f = m * (.26 - k * .06), yy = o + m * (.32 + k * .12); ln(o - f, yy, o + f, yy) } }
  else if (kind === "split") { const y = o - m * .12, b = o + m * .22; ln(o, o - m * .62, o, y); for (let n = 0; n < 4; n++) { const x = o + (n - 1.5) * m * .36; ln(o, y, x, b); c.fillRect(x - m * .1, b + m * .04, m * .2, m * .34) } }
  else { const x0 = o - m * .58, x1 = o + m * .58, g = o + m * .32, t = o - m * .22; c.beginPath(); c.moveTo(x0, g - m * .12); c.bezierCurveTo(o - m * .1, g - m * .18, o + m * .05, t, o + m * .2, t); c.bezierCurveTo(o + m * .34, t, o + m * .36, g, x1, g); c.stroke(); const y = o - m * .62; c.beginPath(); c.moveTo(o - m * .12, y); c.lineTo(o + m * .12, y); c.lineTo(o, y + m * .2); c.fill() }
}
function drawBadges() { $$("#badges canvas").forEach((c, i) => badge(c, kinds[i], bst[i])) }
function earn(i) { const t0 = performance.now(); if (calm()) { bst[i] = { ring: 1, fill: 1 }; return drawBadges() } (function f(t) { const p = clamp((t - t0) / 700, 0, 1); bst[i].ring = Math.max(bst[i].ring, clamp(p / .6, 0, 1)); bst[i].fill = clamp((p - .55) / .45, 0, 1); drawBadges(); if (p < 1) requestAnimationFrame(f) })(t0) }
function quiz() {
  const q = D.quiz, box = $("#quiz");
  box.innerHTML = `<h3>${T.tut.try}</h3><p class="q">${q.prompt}</p>${q.options.map((o, i) => `<button class="o" type="button" data-i="${i}"><span>${o}</span></button>`).join("")}<div class="ex" aria-live="polite"></div>`;
  $$(".o", box).forEach(b => b.addEventListener("click", () => {
    const i = +b.dataset.i, ex = $(".ex", box);
    if (i === 0) { $$(".o", box).forEach(x => x.disabled = true); b.classList.add("right"); ex.textContent = q.explain; earn(0) }
    else { $$(".o", box).forEach(x => x.classList.remove("wrong")); b.classList.add("wrong"); b.disabled = true; ex.textContent = q.wrong[i] }
  }));
}
quiz();

/* ---- 見た目 ---- */
$("#pals").innerHTML = [{ id: "cherenkov", colors: ["#E6E8EB", "#15171A", "#2860EA"], name: T.std }, ...D.palettes].map(p => `<button type="button" data-v="${p.id}"><span>${p.colors.map(c => `<i style="background:${c}"></i>`).join("")}</span><b>${p.name.replace(/×|(?=ラベンダー)/g, "$&<wbr>")}</b></button>`).join("");
$("#pals").addEventListener("click", e => { const b = e.target.closest("button"); if (!b) return; cfg.palette = b.dataset.v; save(); applyLook(); kick() });
$("#theme").addEventListener("click", e => { if (e.target.dataset.v) { cfg.theme = e.target.dataset.v; save(); applyLook(); kick() } });
$("#motion").addEventListener("click", e => { if (e.target.dataset.v) { cfg.motion = e.target.dataset.v; save(); applyLook(); kick() } });
mq.addEventListener("change", () => { applyLook(); kick() });

/* ---- 言語を変えても、同じ場所から読める ---- */
function keep() { try { const i = Math.floor(target()), inTour = scrollY < tour.offsetHeight - innerHeight; const s = $$(".block").find(b => b.getBoundingClientRect().bottom > innerHeight * .4); sessionStorage.setItem("srim-lp-at", JSON.stringify(inTour ? { a: i, f: target() - i, top: scrollY < 40 } : { s: s && s.id })) } catch (e) {} }
$$(".langs a").forEach(a => a.addEventListener("click", keep));
$(".langsel select").addEventListener("change", e => { keep(); location.href = e.target.value });
function restore() {
  let at; try { at = JSON.parse(sessionStorage.getItem("srim-lp-at")); sessionStorage.removeItem("srim-lp-at") } catch (e) {}
  if (at && at.s) return $("#" + at.s).scrollIntoView();
  if (at && !at.top) return scrollTo(0, tops[at.a] + arts[at.a].offsetHeight * at.f - focusLine());
  const h = location.hash.slice(1); if (arts.some(a => a.id === h)) go(h);
}
$$(".cmd button").forEach(b => b.addEventListener("click", async () => {
  const s = b.previousElementSibling.textContent; try { await navigator.clipboard.writeText(s) } catch (e) { const r = document.createRange(); r.selectNode(b.previousElementSibling); getSelection().removeAllRanges(); getSelection().addRange(r); document.execCommand("copy") }
  b.textContent = T.copied; setTimeout(() => b.textContent = T.copy, 1600);
}));

readColors(); applyLook(); fillResults(); measure(); plotB(); restore(); spinWheel(); kick();
document.fonts.ready.then(() => { measure(); drawBadges(); kick() });
addEventListener("load", () => { measure(); kick() });
window.__lp = { go, state: () => ({ pos, target: target() }) };
})();
