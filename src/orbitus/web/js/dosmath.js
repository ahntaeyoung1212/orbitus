// Density of states from per-orbital data (docs/API.md 6.2). Pure functions, no DOM.
//   g(E) = exp(-E^2 / 2 sigma^2) / (sigma sqrt(2 pi))
//   DOS(E) = n sum_i g(E - e_i),  partial: n sum_i w_i g(E - e_i),  COOP / COHP likewise.

const SQRT2PI = Math.sqrt(2 * Math.PI);

/** Uniform grid of n points from lo to hi (inclusive). */
export function makeGrid(lo, hi, n) {
  n = Math.max(2, Math.round(n));
  const de = (hi - lo) / (n - 1);
  const x = new Float64Array(n);
  for (let k = 0; k < n; k++) x[k] = lo + k * de;
  return { lo, hi, n, de, x };
}

/**
 * Sum of Gaussians on a grid. eps: energies (eV), coef: per-orbital factors (null = 1),
 * shift: subtracted from every energy (alignment), n: states per orbital.
 */
export function gaussSum(grid, eps, coef, sigma, n, shift) {
  const out = new Float64Array(grid.n);
  const norm = n / (sigma * SQRT2PI);
  const inv = 1 / (2 * sigma * sigma);
  const cut = 7 * sigma;
  const s0 = shift || 0;
  for (let i = 0; i < eps.length; i++) {
    const c = coef ? coef[i] : 1;
    if (!c) continue;
    const e = eps[i] - s0;
    let k0 = Math.ceil((e - cut - grid.lo) / grid.de);
    let k1 = Math.floor((e + cut - grid.lo) / grid.de);
    if (k1 < 0 || k0 >= grid.n) continue;
    if (k0 < 0) k0 = 0;
    if (k1 > grid.n - 1) k1 = grid.n - 1;
    const a = c * norm;
    for (let k = k0; k <= k1; k++) {
      const d = grid.x[k] - e;
      out[k] += a * Math.exp(-d * d * inv);
    }
  }
  return out;
}

/** Trapezoidal integral of y over the grid. */
export function integrate(grid, y) {
  let s = 0;
  for (let k = 1; k < grid.n; k++) s += 0.5 * (y[k - 1] + y[k]) * grid.de;
  return s;
}

/** All orbital energies (eV) of all channels. */
export function allEnergies(dos) {
  let out = [];
  for (const ch of dos.channels) out = out.concat(dos.orbitals[ch].energy_ev);
  return out;
}

/** The lecture-script range: lowest orbital − pad … highest orbital + pad, pad = max(3 eV, 6σ). */
export function fullRange(dos, sigma, shift) {
  const es = allEnergies(dos);
  let lo = Infinity;
  let hi = -Infinity;
  for (const e of es) {
    if (e < lo) lo = e;
    if (e > hi) hi = e;
  }
  if (!isFinite(lo)) { lo = -10; hi = 10; }
  const pad = Math.max(3, 6 * sigma);
  const s0 = shift || 0;
  return [lo - pad - s0, hi + pad - s0];
}

/** Per-orbital coefficient of a sum of groups: c_i = sum_g weights[ch][g][i]. */
export function groupCoef(dos, ch, groupIdx) {
  const n = dos.orbitals[ch].energy_ev.length;
  const c = new Float64Array(n);
  const W = dos.weights[ch];
  for (const g of groupIdx) {
    const w = W[g];
    for (let i = 0; i < n; i++) c[i] += w[i];
  }
  return c;
}

/**
 * Curve definitions for a decomposition: 'none' | 'l' | 'el' | 'ell'.
 * Returns [{key, label, l, element, groups: [indices]}] (without the total).
 */
export function decompose(dos, decomp) {
  const G = dos.groups || [];
  const out = [];
  if (decomp === 'l') {
    for (const l of ['s', 'p', 'd', 'f', 'g']) {
      const idx = [];
      G.forEach((g, k) => { if (g.l === l) idx.push(k); });
      if (idx.length) out.push({ key: `l:${l}`, label: l, l, element: null, groups: idx });
    }
  } else if (decomp === 'el') {
    const seen = [];
    G.forEach((g) => { if (seen.indexOf(g.element) < 0) seen.push(g.element); });
    for (const el of seen) {
      const idx = [];
      G.forEach((g, k) => { if (g.element === el) idx.push(k); });
      out.push({ key: `el:${el}`, label: el, l: null, element: el, groups: idx });
    }
  } else if (decomp === 'ell') {
    G.forEach((g, k) => out.push({ key: `g:${g.key}`, label: `${g.element} ${g.l}`, l: g.l, element: g.element, groups: [k] }));
  }
  return out;
}

/** Sum over channels of a per-pair quantity (coop / cohp / icoop / icohp). */
export function pairSum(dos, what, pair) {
  let s = 0;
  for (const ch of dos.channels) {
    const v = dos[what] && dos[what][ch] ? dos[what][ch][pair] : null;
    if (typeof v === 'number') s += v;
  }
  return s;
}
