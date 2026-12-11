// Run by tests/test_isosurface_js.py under node: node isosurface_check.mjs <path of isosurface.js>
// Prints one JSON object with the measured properties of each case.
import { pathToFileURL } from 'node:url';

const { isoMesh } = await import(pathToFileURL(process.argv[2]).href);

function grid(n, L, f) {
  // n^3 points over [-L/2, L/2]^3
  const h = L / (n - 1);
  const o = -L / 2;
  const d = new Float64Array(n * n * n);
  let p = 0;
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) for (let k = 0; k < n; k++) d[p++] = f(o + i * h, o + j * h, o + k * h);
  return { d, n, h, origin: [o, o, o], unit: [h, h, h] };
}

/** Topology: edges not shared by exactly two triangles, and edges used twice in the same
 *  direction (inconsistent winding). Interior = both ends not on the box faces. */
function topology(m, g) {
  const nv = m.vertices.length / 3;
  const onFace = new Uint8Array(nv);
  const lo = g.origin[0];
  const hi = g.origin[0] + (g.n - 1) * g.h;
  for (let v = 0; v < nv; v++) {
    for (let a = 0; a < 3; a++) {
      const x = m.vertices[3 * v + a];
      if (Math.abs(x - lo) < 1e-4 * g.h || Math.abs(x - hi) < 1e-4 * g.h) onFace[v] = 1;
    }
  }
  const count = new Map();
  const directed = new Map();
  const I = m.indices;
  for (let t = 0; t < I.length; t += 3) {
    for (let e = 0; e < 3; e++) {
      const a = I[t + e];
      const b = I[t + ((e + 1) % 3)];
      const key = a < b ? a * nv + b : b * nv + a;
      count.set(key, (count.get(key) || 0) + 1);
      const dk = a * nv + b;
      directed.set(dk, (directed.get(dk) || 0) + 1);
    }
  }
  let badInterior = 0;
  let badBoundary = 0;
  for (const [key, c] of count) {
    if (c === 2) continue;
    const a = Math.floor(key / nv);
    const b = key % nv;
    if (onFace[a] && onFace[b]) badBoundary++;
    else badInterior++;
  }
  let sameDirection = 0;
  for (const c of directed.values()) if (c > 1) sameDirection++;
  let degenerate = 0;
  for (let t = 0; t < I.length; t += 3) if (I[t] === I[t + 1] || I[t + 1] === I[t + 2] || I[t] === I[t + 2]) degenerate++;
  return { badInterior, badBoundary, sameDirection, degenerate };
}

/** Components of the mesh (vertices joined by triangle edges). */
function components(m) {
  const nv = m.vertices.length / 3;
  const parent = new Int32Array(nv);
  for (let i = 0; i < nv; i++) parent[i] = i;
  const find = (x) => { while (parent[x] !== x) { parent[x] = parent[parent[x]]; x = parent[x]; } return x; };
  const I = m.indices;
  for (let t = 0; t < I.length; t += 3) {
    const a = find(I[t]); const b = find(I[t + 1]); const c = find(I[t + 2]);
    parent[b] = a; parent[find(c)] = a;
  }
  const comps = new Map();
  for (let v = 0; v < nv; v++) {
    const r = find(v);
    if (!comps.has(r)) comps.set(r, []);
    comps.get(r).push(v);
  }
  return [...comps.values()];
}

/** Worst agreement of the face normal (winding) with the mean vertex normal, over
 *  triangles of non-negligible area. */
function windingMin(m, h) {
  const V = m.vertices; const N = m.normals; const I = m.indices;
  let worst = 1;
  let counted = 0;
  let bad = 0;
  for (let t = 0; t < I.length; t += 3) {
    const a = 3 * I[t]; const b = 3 * I[t + 1]; const c = 3 * I[t + 2];
    const e1 = [V[b] - V[a], V[b + 1] - V[a + 1], V[b + 2] - V[a + 2]];
    const e2 = [V[c] - V[a], V[c + 1] - V[a + 1], V[c + 2] - V[a + 2]];
    const n = [e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0]];
    const len = Math.hypot(n[0], n[1], n[2]);
    if (len < 1e-3 * h * h) continue; // (twice the area) tiny sliver: direction undefined
    const vn = [N[a] + N[b] + N[c], N[a + 1] + N[b + 1] + N[c + 1], N[a + 2] + N[b + 2] + N[c + 2]];
    const vl = Math.hypot(vn[0], vn[1], vn[2]);
    const d = (n[0] * vn[0] + n[1] * vn[1] + n[2] * vn[2]) / (len * vl);
    if (d < worst) worst = d;
    if (d < 0) bad++;
    counted++;
  }
  return { worst, counted, bad };
}

function normalsUnit(m) {
  let worst = 0;
  const N = m.normals;
  for (let v = 0; v < N.length; v += 3) worst = Math.max(worst, Math.abs(Math.hypot(N[v], N[v + 1], N[v + 2]) - 1));
  return worst;
}

const out = {};

// ---- sphere: psi = exp(-r^2 / a^2), surface r = R
{
  const a = 3.0;
  const R = 3.0;
  const iso = Math.exp(-(R * R) / (a * a));
  const g = grid(60, 12.5, (x, y, z) => Math.exp(-(x * x + y * y + z * z) / (a * a)));
  const res = {};
  for (const [name, sign] of [['pos', 1], ['neg', -1]]) {
    const d = sign > 0 ? g.d : g.d.map((v) => -v);
    const t0 = performance.now();
    const m = isoMesh(d, g.n, g.n, g.n, g.origin, g.unit, sign * iso);
    const ms = performance.now() - t0;
    let maxErr = 0;
    let minDot = 1;
    const V = m.vertices; const N = m.normals;
    for (let v = 0; v < V.length; v += 3) {
      const r = Math.hypot(V[v], V[v + 1], V[v + 2]);
      maxErr = Math.max(maxErr, Math.abs(r - R));
      minDot = Math.min(minDot, (N[v] * V[v] + N[v + 1] * V[v + 1] + N[v + 2] * V[v + 2]) / r);
    }
    res[name] = {
      vertices: V.length / 3, triangles: m.indices.length / 3, maxErrOverH: maxErr / g.h, minDot,
      winding: windingMin(m, g.h), unitErr: normalsUnit(m), topo: topology(m, g), ms,
      components: components(m).length,
    };
    res[name].key = Array.from(V.slice(0, 30)).map((x) => x.toFixed(5)).join(',') + '|' + Array.from(m.indices.slice(0, 30)).join(',');
  }
  out.sphere = res;
}

// ---- p-like field: x exp(-r^2 / 4), +iso and -iso: two lobes, mirror images in x
{
  const g = grid(60, 12.5, (x, y, z) => x * Math.exp(-(x * x + y * y + z * z) / 4));
  const iso = 0.05;
  const mp = isoMesh(g.d, g.n, g.n, g.n, g.origin, g.unit, iso);
  const mn = isoMesh(g.d, g.n, g.n, g.n, g.origin, g.unit, -iso);
  const lobe = (m) => {
    const V = m.vertices; let xmin = Infinity; let xmax = -Infinity; let cx = 0;
    for (let v = 0; v < V.length; v += 3) { xmin = Math.min(xmin, V[v]); xmax = Math.max(xmax, V[v]); cx += V[v]; }
    return { xmin, xmax, cx: cx / (V.length / 3) };
  };
  // both lobes lie on the exact surfaces f = +iso and f = -iso, so they are mirror images
  // of each other (the meshes are not vertex-for-vertex mirrors: the cell decomposition
  // into tetrahedra has no mirror symmetry). Distance to the surface ~ |f - iso| / |grad f|.
  const fp = (x, y, z) => x * Math.exp(-(x * x + y * y + z * z) / 4);
  const surfErr = (m, target) => {
    const Vv = m.vertices; let worst = 0;
    for (let v = 0; v < Vv.length; v += 3) {
      const x = Vv[v]; const y = Vv[v + 1]; const z = Vv[v + 2]; const e = 1e-5;
      const gx = (fp(x + e, y, z) - fp(x - e, y, z)) / (2 * e);
      const gy = (fp(x, y + e, z) - fp(x, y - e, z)) / (2 * e);
      const gz = (fp(x, y, z + e) - fp(x, y, z - e)) / (2 * e);
      worst = Math.max(worst, Math.abs(fp(x, y, z) - target) / Math.hypot(gx, gy, gz) / g.h);
    }
    return worst;
  };
  // outward normals: at the outermost point of each lobe in x the normal points outward
  const outer = (m, sgn) => {
    const Vv = m.vertices; let best = -1; let bx = -Infinity;
    for (let v = 0; v < Vv.length; v += 3) if (sgn * Vv[v] > bx) { bx = sgn * Vv[v]; best = v; }
    return sgn * m.normals[best];
  };
  const outerNormal = Math.min(outer(mp, 1), outer(mn, -1));
  const surfErrOverH = Math.max(surfErr(mp, iso), surfErr(mn, -iso));
  out.p = {
    pos: { ...lobe(mp), components: components(mp).length, topo: topology(mp, g), winding: windingMin(mp, g.h), vertices: mp.vertices.length / 3, triangles: mp.indices.length / 3 },
    neg: { ...lobe(mn), components: components(mn).length, topo: topology(mn, g), winding: windingMin(mn, g.h), vertices: mn.vertices.length / 3, triangles: mn.indices.length / 3 },
    outerNormal, surfErrOverH,
  };
}

// ---- random smooth field: a few dozen Gaussians of both signs (fixed seed)
{
  let seed = 12345;
  const rnd = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
  const G = [];
  for (let q = 0; q < 40; q++) G.push({ c: [rnd() * 8 - 4, rnd() * 8 - 4, rnd() * 8 - 4], w: 0.4 + rnd() * 1.2, a: (rnd() < 0.5 ? -1 : 1) * (0.2 + rnd()) });
  const f = (x, y, z) => {
    let s = 0;
    for (const g of G) { const dx = x - g.c[0]; const dy = y - g.c[1]; const dz = z - g.c[2]; s += g.a * Math.exp(-(dx * dx + dy * dy + dz * dz) / (g.w * g.w)); }
    return s;
  };
  const res = [];
  for (const n of [37, 60]) {
    const g = grid(n, 12.5, f);
    for (const iso of [0.005, 0.03, 0.1, 0.3, -0.005, -0.03, -0.1, -0.3]) {
      const m = isoMesh(g.d, g.n, g.n, g.n, g.origin, g.unit, iso);
      res.push({ n, iso, triangles: m.indices.length / 3, topo: topology(m, g), winding: windingMin(m, g.h), unitErr: normalsUnit(m) });
    }
  }
  out.random = res;
}

// ---- a surface cut by the box: must not throw; open edges only on the faces
{
  const g = grid(30, 6, (x, y, z) => Math.exp(-(x * x + y * y + z * z) / 9));
  const m = isoMesh(g.d, g.n, g.n, g.n, g.origin, g.unit, 0.3); // r = 3.3 > half box 3
  out.cut = { triangles: m.indices.length / 3, topo: topology(m, g) };
  const e = isoMesh(g.d, g.n, g.n, g.n, g.origin, g.unit, 5); // nothing inside
  out.empty = { vertices: e.vertices.length, triangles: e.indices.length };
  const all = isoMesh(g.d, g.n, g.n, g.n, g.origin, g.unit, 1e-6); // whole box inside
  out.full = { triangles: all.indices.length / 3, topo: topology(all, g) };
}

console.log(JSON.stringify(out));
