// Minimal SVG line plot (no dependencies).
import { fmt, esc } from './format.js';

function niceStep(range, n) {
  const raw = range / Math.max(1, n);
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / p;
  const nice = f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10;
  return nice * p;
}

/**
 * A finite axis window [lo, hi] with hi - lo >= minSpan.  Non-finite ends are replaced by the
 * other end (or by `fallback` when both are missing); a degenerate range (one point, or all
 * values equal) is widened symmetrically so the point sits in the middle.
 */
export function safeRange(lo, hi, minSpan, fallback) {
  const fin = (v) => typeof v === 'number' && isFinite(v);
  const span = fin(minSpan) && minSpan > 0 ? minSpan : 1;
  if (!fin(lo) && !fin(hi)) return fallback && fin(fallback[0]) && fin(fallback[1]) && fallback[1] > fallback[0] ? [fallback[0], fallback[1]] : [0, span];
  if (!fin(lo)) lo = hi;
  if (!fin(hi)) hi = lo;
  if (hi < lo) { const t = lo; lo = hi; hi = t; }
  if (hi - lo < span) {
    const c = (lo + hi) / 2;
    lo = c - span / 2;
    hi = c + span / 2;
  }
  return [lo, hi];
}

export function niceTicks(lo, hi, n) {
  if (!isFinite(lo) || !isFinite(hi)) return { step: 1, ticks: [] };
  if (!(hi > lo)) return { step: 1, ticks: [lo] };
  const step = niceStep(hi - lo, n);
  const ticks = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) ticks.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  return { step, ticks };
}

function decimalsFor(step) {
  return Math.max(0, Math.min(6, -Math.floor(Math.log10(step) + 1e-9)));
}

/**
 * points: [{x, y}], opts: {width, height, xLabel, yLabel, highlight (index), relative (subtract last y)}
 * Returns SVG markup.
 */
export function linePlot(points, opts) {
  opts = opts || {};
  const W = opts.width || 280;
  const H = opts.height || 110;
  const m = { l: 62, r: 10, t: 8, b: 24 };
  const pw = W - m.l - m.r;
  const ph = H - m.t - m.b;
  if (!points.length) {
    return `<svg class="plot" viewBox="0 0 ${W} ${H}" width="100%" height="${H}" preserveAspectRatio="none"></svg>`;
  }
  const xs = points.map((p) => p.x);
  const ys = points.map((p) => p.y);
  const fx = xs.filter(isFinite);
  const fy = ys.filter(isFinite);
  let [x0, x1] = safeRange(Math.min(...fx), Math.max(...fx), 1e-9, [0, 1]);
  if (x1 - x0 < 1e-6) x1 = x0 + 1;
  let [y0, y1] = safeRange(Math.min(...fy), Math.max(...fy), 1e-3, [0, 1]);
  const pad = (y1 - y0) * 0.08;
  y0 -= pad;
  y1 += pad;
  const X = (x) => m.l + ((x - x0) / (x1 - x0)) * pw;
  const Y = (y) => m.t + (1 - (y - y0) / (y1 - y0)) * ph;
  const yt = niceTicks(y0, y1, 3);
  const xt = niceTicks(x0, x1, Math.min(6, x1 - x0));
  const yd = decimalsFor(yt.step);
  let s = `<svg class="plot" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">`;
  s += `<rect x="${m.l}" y="${m.t}" width="${pw}" height="${ph}" class="plot-bg"/>`;
  for (const v of yt.ticks) {
    const y = Y(v);
    s += `<line x1="${m.l}" x2="${m.l + pw}" y1="${y}" y2="${y}" class="plot-grid"/>`;
    s += `<text x="${m.l - 5}" y="${y + 4}" text-anchor="end" class="plot-tick">${esc(fmt(v, yd))}</text>`;
  }
  for (const v of xt.ticks) {
    if (Math.abs(v - Math.round(v)) > 1e-9) continue;
    const x = X(v);
    s += `<text x="${x}" y="${H - 8}" text-anchor="middle" class="plot-tick">${v}</text>`;
  }
  const okp = (p) => isFinite(p.x) && isFinite(p.y);
  const d = points.filter(okp).map((p, i) => `${i ? 'L' : 'M'}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`).join('');
  s += `<path d="${d}" class="plot-line"/>`;
  points.forEach((p, i) => {
    if (!okp(p)) return;
    const cls = i === opts.highlight ? 'plot-dot plot-dot-hl' : 'plot-dot';
    s += `<circle cx="${X(p.x).toFixed(1)}" cy="${Y(p.y).toFixed(1)}" r="${i === opts.highlight ? 5 : 2.6}" class="${cls}"/>`;
  });
  if (opts.xLabel) s += `<text x="${m.l + pw}" y="${H - 8}" text-anchor="end" class="plot-axis-label" dx="0" dy="0"></text>`;
  s += '</svg>';
  return s;
}
