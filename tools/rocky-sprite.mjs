// Draws the Rocky sprite as pixel maps (palette + rows) and builds tiles/rocky-tile.html
// from rocky-sprite.template.html. Edit the shapes and poses here, then run it again.
// Rocky here: a blocky boulder carapace hanging between five thick, slab-like stone legs,
// each of two blocks and a three-fingered hand, with green mineral patches.
// Usage: node tools/rocky-sprite.mjs [sandstone|dusk] [out.html]
// Standard library only (Node 18 or newer). The built tile is committed, so nobody needs Node to use it.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

function rng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6D2B79F5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

class Grid {
  constructor(w, h) { this.w = w; this.h = h; this.a = Array.from({ length: h }, () => Array(w).fill('.')); }
  get(x, y) { return x < 0 || y < 0 || x >= this.w || y >= this.h ? '.' : this.a[y][x]; }
  set(x, y, c) { x = Math.round(x); y = Math.round(y); if (x >= 0 && y >= 0 && x < this.w && y < this.h) this.a[y][x] = c; }
  over(l, outline = 'o') {
    const soft = outline !== 'o';
    for (let y = 0; y < this.h; y++) for (let x = 0; x < this.w; x++) {
      const c = l.get(x, y);
      if (c !== '.') this.a[y][x] = c;
      else if (outline && !(soft && this.a[y][x] === '.') && (l.get(x - 1, y) !== '.' || l.get(x + 1, y) !== '.' || l.get(x, y - 1) !== '.' || l.get(x, y + 1) !== '.')) this.a[y][x] = outline;
    }
  }
  rows() { return this.a.map(r => r.join('')); }
}

const SH = 'abcdef';                       // stone shades, dark to light
const shade = v => SH[Math.max(0, Math.min(5, Math.round(v)))];
const darker = (c, n = 1) => SH.includes(c) ? SH[Math.max(0, SH.indexOf(c) - n)] : c === 'G' ? 'g' : c === 'H' ? 'G' : c;
const lighter = c => SH.includes(c) ? SH[Math.min(5, SH.indexOf(c) + 1)] : c;

const inPoly = (x, y, p) => {
  let c = false;
  for (let i = 0, j = p.length - 1; i < p.length; j = i++) {
    const [xi, yi] = p[i], [xj, yj] = p[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c;
  }
  return c;
};

// Light the edges: top edge one shade up, bottom edge one shade down.
function rim(g) {
  const src = g.a.map(r => r.slice());
  const at = (x, y) => (y < 0 || y >= g.h || x < 0 || x >= g.w) ? '.' : src[y][x];
  for (let y = 0; y < g.h; y++) for (let x = 0; x < g.w; x++) {
    const c = src[y][x];
    if (!SH.includes(c)) continue;
    if (at(x, y - 1) === '.') g.a[y][x] = lighter(c);
    else if (at(x, y + 1) === '.' || at(x + 1, y) === '.') g.a[y][x] = darker(c);
  }
  return g;
}

// The carapace: a faceted boulder. poly is in sprite pixels.
function body(D, dx, dy, bright) {
  const g = new Grid(D.w, D.h), r = rng(D.body.seed), p = D.body.poly;
  const xs = p.map(q => q[0]), ys = p.map(q => q[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, rx = (x1 - x0) / 2, ry = (y1 - y0) / 2;
  const seeds = [];
  for (let i = 0; i < D.body.facets; i++) {
    const sx = x0 + r() * (x1 - x0), sy = y0 + r() * (y1 - y0);
    const lam = -((sx - cx) / rx * 0.5 + (sy - cy) / ry * 1.0);
    seeds.push([sx, sy, 2.6 + lam * 1.7 + (r() - 0.5) * 1.3]);
  }
  for (let y = 0; y < D.h; y++) for (let x = 0; x < D.w; x++) {
    if (!inPoly(x + 0.5, y + 0.5, p)) continue;
    let d1 = 1e9, d2 = 1e9, v = 0;
    for (const [sx, sy, sv] of seeds) {
      const d = Math.hypot(x + 0.5 - sx, y + 0.5 - sy);
      if (d < d1) { d2 = d1; d1 = d; v = sv; } else if (d < d2) d2 = d;
    }
    let c = shade(v);
    if (d2 - d1 < 0.5 * D.sc) c = darker(c, 1);
    g.a[y][x] = c;
  }
  rim(g);
  for (const [x, y, rad] of D.body.greens) patch(g, x, y, rad * D.sc, bright);
  const out = new Grid(D.w, D.h);
  for (let y = 0; y < D.h; y++) for (let x = 0; x < D.w; x++) out.a[y][x] = g.get(x - dx, y - dy);
  return out;
}

function patch(g, cx, cy, rad, bright) {
  for (let y = Math.floor(cy - rad); y <= cy + rad; y++) for (let x = Math.floor(cx - rad); x <= cx + rad; x++) {
    if (g.get(x, y) === '.') continue;
    const d = Math.hypot(x - cx, (y - cy) * 1.3);
    if (d <= rad) g.a[y][x] = d < rad * 0.55 ? (bright ? 'H' : 'G') : (bright ? 'G' : 'g');
  }
}

// One block of a leg: a tapered stone slab from A to B, textured in its own coordinates
// so the facets travel with the block from frame to frame.
function slab(D, A, B, wa, wb, o = {}) {
  const g = new Grid(D.w, D.h), r = rng(o.seed || 1);
  const dx = B[0] - A[0], dy = B[1] - A[1], len = Math.hypot(dx, dy) || 1, ux = dx / len, uy = dy / len, nx = -uy, ny = ux;
  const cap = 1.2 * D.sc;
  const seeds = [];
  const nf = Math.max(3, Math.round(len * (wa + wb) / (9 * D.sc * D.sc)));
  for (let i = 0; i < nf; i++) seeds.push([r() * len, (r() * 2 - 1) * Math.max(wa, wb), (r() - 0.5) * 1.5]);
  // which side of the slab faces the light (up and to the left)
  const side = -(nx * 0.45 + ny * 0.9);
  for (let y = 0; y < D.h; y++) for (let x = 0; x < D.w; x++) {
    const px = x + 0.5 - A[0], py = y + 0.5 - A[1];
    const t = px * ux + py * uy, v = px * nx + py * ny;
    if (t < -cap || t > len + cap) continue;
    const tt = Math.max(0, Math.min(1, t / len)), hw = wa + (wb - wa) * tt;
    const end = Math.min(t + cap, len + cap - t);
    if (Math.abs(v) > hw - (end < 1 ? 1 : 0)) continue;           // chipped corners
    let d1 = 1e9, d2 = 1e9, sv = 0;
    for (const [st, svv, j] of seeds) {
      const d = Math.hypot(t - st, v - svv);
      if (d < d1) { d2 = d1; d1 = d; sv = j; } else if (d < d2) d2 = d;
    }
    let c = shade(2.5 + side * (v / hw) * 1.6 + sv);
    if (d2 - d1 < 0.32 * D.sc) c = darker(c, 1);
    if (o.band && tt > o.band[0] && tt < o.band[1]) c = ((x + y) & 1) && v * side > -hw * 0.3 ? 'K' : 'k';
    g.a[y][x] = c;
  }
  rim(g);
  for (const [tu, tv, rad] of o.greens || []) {
    const t = tu * len, v = tv * (wa + (wb - wa) * tu);
    patch(g, A[0] + ux * t + nx * v, A[1] + uy * t + ny * v, rad * D.sc, o.bright);
  }
  if (o.dark) for (const row of g.a) for (let x = 0; x < D.w; x++) row[x] = darker(row[x], o.dark);
  return g;
}

// A leg: upper block, lower block, hand. Returns layers in drawing order.
function leg(D, L, bright) {
  const [H, E, F] = L.pts, w = L.w || D.legW, layers = [];
  const dark = L.back ? 2 : 0;
  layers.push(slab(D, H, E, w[0], w[1], { seed: L.seed, greens: L.greensU, dark, bright }));
  const low = slab(D, E, F, w[1] * 0.95, w[2], { seed: L.seed + 50, greens: L.greensL, band: L.band, dark, bright });
  const dir = L.dir != null ? L.dir * Math.PI / 180 : Math.atan2(F[1] - E[1], F[0] - E[0]);
  const hand = L.hand || 'open', fl = (L.finger || 3) * D.sc, fw = Math.max(0.95, 1.05 * D.sc);
  const px = -Math.sin(dir), py = Math.cos(dir);
  if (hand === 'open') {
    const spread = L.spread ?? 0.3;
    [-1, 0, 1].forEach((k, i) => {
      const bx = F[0] + px * k * w[2] * 0.72, by = F[1] + py * k * w[2] * 0.72, a = dir + k * spread;
      const f = slab(D, [bx, by], [bx + Math.cos(a) * fl, by + Math.sin(a) * fl], fw, fw * 0.85, { seed: L.seed + 90 + i, dark });
      for (let y = 0; y < D.h; y++) for (let x = 0; x < D.w; x++) if (f.a[y][x] !== '.' && low.a[y][x] === '.') low.a[y][x] = f.a[y][x];
    });
    layers.push(low);
  } else if (hand === 'fist') {
    layers.push(low);
    layers.push(slab(D, [F[0] + Math.cos(dir) * 0.5, F[1] + Math.sin(dir) * 0.5], [F[0] + Math.cos(dir) * 5 * D.sc, F[1] + Math.sin(dir) * 5 * D.sc], w[2] * 1.25, w[2] * 1.15, { seed: L.seed + 95 }));
  } else layers.push(low);
  return layers;
}

function frame(D, pose) {
  const g = new Grid(D.w, D.h), dx = Math.round((pose.dx || 0) * D.sc), dy = Math.round((pose.dy || 0) * D.sc);
  const legs = D.legs.map((base, i) => {
    const L = { ...base, ...(pose.legs?.[i] || {}) };
    const pts = L.pts.map(p => [p[0] * D.sc, p[1] * D.sc]);
    pts[0] = [pts[0][0] + dx, pts[0][1] + dy];
    return { ...L, pts, w: (L.w || D.legW0).map(v => Math.max(1.3, v * D.sc)) };
  });
  const put = L => { for (const l of leg(D, L, pose.bright)) g.over(l, L.front ? 'a' : 'o'); };
  for (const L of legs) if (L.back) put(L);
  for (const L of legs) if (!L.back && !L.front) put(L);
  g.over(body(D, dx, dy, pose.bright));
  for (const L of legs) if (L.front) put(L);
  const a = pose.anchor != null ? legs[pose.anchor].pts[2] : [D.w / 2, 6 * D.sc + dy];
  return { rows: g.rows(), ax: Math.round(a[0]), ay: Math.round(a[1]) };
}

function design(id, sc, W, H, pal) {
  const S = p => p.map(q => [q[0] * sc, q[1] * sc]);
  const G = 36;
  const D = { id, sc, w: W, h: H, pal, legW0: [3.5, 3.1, 3.5],
    body: { seed: 4, facets: Math.round(8 + 14 * sc), poly: S([[24, 8], [29, 5], [37, 5], [42, 9], [43, 18], [39, 26], [32, 29], [26, 26], [22, 18], [22, 11]]),
      greens: [[26 * sc, 10 * sc, 1.7], [40 * sc, 21 * sc, 1.4]] },
    legs: [
      { pts: [[25, 11], [11, 10], [7, G]], seed: 11, greensU: [[0.75, -0.5, 1.8]], greensL: [[0.55, 0.6, 1.3]] },           // 0 outer left
      { pts: [[39, 11], [53, 10], [57, G]], seed: 12, greensU: [[0.6, -0.6, 2.0]] },                                         // 1 outer right
      { pts: [[27, 14], [19, 14], [18, G]], seed: 13, front: 1, band: [0.2, 0.34], greensU: [[0.5, -0.7, 1.4]] },            // 2 front left
      { pts: [[37, 14], [45, 14], [46, G]], seed: 14, front: 1, greensL: [[0.3, 0.7, 1.5]] },                                // 3 front right
      { pts: [[32, 24], [33, 30], [32, G]], seed: 15, back: 1, w: [2.4, 2.4, 2.6], finger: 2 },                              // 4 back centre
    ] };
  const tuck = { 0: { pts: [[25, 11], [12, 25], [5, 35]], dir: 170 }, 1: { pts: [[39, 11], [52, 25], [59, 35]], dir: 10 },
    2: { pts: [[27, 15], [20, 30], [15, 36]], dir: 160, finger: 2 }, 3: { pts: [[37, 15], [44, 30], [49, 36]], dir: 20, finger: 2 },
    4: { pts: [[32, 24], [32, 34], [32, 36]], hand: 'none' } };
  D.poses = {
    rest: {},
    blink: { bright: 1 },
    breathe: { dy: 1 },
    step: { dy: 1, legs: { 2: { pts: [[27, 14], [19, 13], [19, G - 3]] } } },
    work1: { anchor: 3, legs: { 3: { pts: [[37, 14], [46, 12], [53, 19]], dir: 80 } } },
    work2: { anchor: 3, dy: 1, legs: { 3: { pts: [[37, 14], [46, 14], [52, 25]], dir: 80 } } },
    ask1: { anchor: 1, legs: { 1: { pts: [[39, 11], [51, 14], [54, 5]], dir: -90, front: 1, finger: 4, spread: 0.5 } } },
    ask2: { anchor: 1, legs: { 1: { pts: [[39, 11], [51, 14], [58, 6]], dir: -62, front: 1, finger: 4, spread: 0.5 } } },
    err1: { dy: 4, legs: { 0: { pts: [[25, 11], [9, 14], [4, G]] }, 1: { pts: [[39, 11], [55, 14], [60, G]] }, 2: { pts: [[27, 14], [18, 19], [15, G]] }, 3: { pts: [[37, 14], [46, 19], [49, G]] } } },
    err2: { dy: 5, bright: 1, legs: { 0: { pts: [[25, 11], [10, 15], [5, G]] }, 1: { pts: [[39, 11], [54, 15], [59, G]] }, 2: { pts: [[27, 14], [19, 20], [16, G]] }, 3: { pts: [[37, 14], [45, 20], [48, G]] } } },
    bump1: { anchor: 3, legs: { 3: { pts: [[37, 14], [45, 16], [50, 17]], hand: 'fist', dir: 0 } } },
    bump2: { anchor: 3, dx: 1, legs: { 3: { pts: [[37, 14], [47, 16], [56, 16]], hand: 'fist', dir: 0 } } },
    doze1: { dy: 9, legs: tuck },
    doze2: { dy: 8, legs: tuck },
  };
  return D;
}

const SAND = { o: '#1c0f09', a: '#3b2014', b: '#5c3520', c: '#80502e', d: '#a36d40', e: '#c28f58', f: '#e0b582', g: '#2f7a62', G: '#5fc29a', H: '#b4f7d4', k: '#4b475c', K: '#918da8', w: '#ffffff' };
const DUSK = { o: '#120e0d', a: '#2a211e', b: '#40332d', c: '#5a493f', d: '#776253', e: '#96806c', f: '#b9a48c', g: '#1f8271', G: '#3fd0ae', H: '#b0ffe6', k: '#3c3a4e', K: '#7f7c99', w: '#ffffff' };

// ---- build: draw every frame, pack the rows, fill the template ----
const here = path.dirname(fileURLToPath(import.meta.url));
const palName = process.argv[2] || 'sandstone';
const pal = { sandstone: SAND, dusk: DUSK }[palName];
if (!pal) { console.error('palette: sandstone | dusk'); process.exit(1); }
const D = design('rocky', 1, 64, 41, pal);
// Run-length pack a row: "....aab" -> ".4a2b". Digits never occur as pixel characters.
const pack = row => row.replace(/(.)\1+/g, (m, c) => c + m.length);
const frames = {};
for (const [name, pose] of Object.entries(D.poses)) {
  const f = frame(D, pose);
  frames[name] = { r: f.rows.map(pack).join('/'), ax: f.ax, ay: f.ay };
}
const sprite = { w: D.w, h: D.h, refl: 41, pal, frames };
const data = JSON.stringify(sprite);
const tpl = fs.readFileSync(path.join(here, 'rocky-sprite.template.html'), 'utf8');
const core = fs.readFileSync(path.join(here, '..', 'pixel', 'pixel-core.js'), 'utf8').trim();
const outFile = process.argv[3] || path.join(here, '..', 'tiles', 'rocky-tile.html');
fs.writeFileSync(outFile, tpl.replace('/*SPRITE*/null', () => data).replace('/*PIXEL_CORE*/null', () => core));
console.log(outFile, fs.statSync(outFile).size, 'bytes,', Object.keys(frames).length, 'frames');

// The same animal for the buddy tile (species = "rocky-pixel"; apply.py reads this file): the sprite, a
// default name, the colour of its level and bars, and what it says under itself in each of the buddy's states.
// Written only by a default build, so trying a palette into another file leaves the buddy as it is.
if (!process.argv[3]) {
  const buddy = { name: 'Rocky', color: pal.e, sprite,
    say: { idle: 'All quiet. Rocky watch.', busy: 'Rocky work.', busy3: 'Work work work.', attention: 'Question? Rocky need you.',
           dizzy: 'Bad bad bad.', celebrate: 'Good good good. Fist my bump.', sleep: 'Rocky sleep. You watch.', heart: 'All clear.' } };
  const jsonFile = path.join(here, '..', 'pixel', 'rocky-pixel.json');
  fs.writeFileSync(jsonFile, JSON.stringify(buddy) + '\n');
  console.log(jsonFile, fs.statSync(jsonFile).size, 'bytes');
}
