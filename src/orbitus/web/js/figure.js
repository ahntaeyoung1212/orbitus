// Figures for reports: render an <svg> of the page to a PNG (white background, 2x)
// and save it through POST /api/export {what: "figure_png"}.
// WebKit-safe: the styles the SVG needs are inlined (no external CSS, no foreignObject).
import { S } from './strings.js';
import { api } from './api.js';
import { toast, addLog, showError } from './ui.js';
import { t } from './strings.js';

const SVGNS = 'http://www.w3.org/2000/svg';

// presentation properties copied from the computed style onto every element
const PROPS = [
  'fill', 'fill-opacity', 'stroke', 'stroke-width', 'stroke-opacity', 'stroke-dasharray', 'stroke-linecap',
  'stroke-linejoin', 'opacity', 'font-family', 'font-size', 'font-weight', 'font-style', 'text-anchor',
  'dominant-baseline', 'visibility', 'display', 'letter-spacing',
];

function inlineStyles(src, dst) {
  const a = [src].concat(Array.prototype.slice.call(src.querySelectorAll('*')));
  const b = [dst].concat(Array.prototype.slice.call(dst.querySelectorAll('*')));
  for (let i = 0; i < a.length && i < b.length; i++) {
    const cs = window.getComputedStyle(a[i]);
    let style = '';
    for (const p of PROPS) {
      const v = cs.getPropertyValue(p);
      if (v !== null && v !== undefined && v !== '') style += `${p}:${v};`;
    }
    b[i].setAttribute('style', style);
    b[i].removeAttribute('class');
  }
}

/**
 * Render an SVG element (live in the page) to a PNG data URL.
 * opts: {scale = 2, width, height, drop: CSS selector of elements to leave out (e.g. hit areas)}
 */
export function svgToPng(svg, opts) {
  opts = opts || {};
  const scale = opts.scale || 2;
  const r = svg.getBoundingClientRect();
  const W = Math.round(opts.width || Number(svg.getAttribute('width')) || r.width);
  const H = Math.round(opts.height || Number(svg.getAttribute('height')) || r.height);
  const clone = svg.cloneNode(true);
  inlineStyles(svg, clone);
  if (opts.drop) {
    for (const e of Array.prototype.slice.call(clone.querySelectorAll(opts.drop))) e.parentNode.removeChild(e);
  }
  clone.setAttribute('xmlns', SVGNS);
  clone.setAttribute('width', String(W));
  clone.setAttribute('height', String(H));
  if (!clone.getAttribute('viewBox')) clone.setAttribute('viewBox', `0 0 ${W} ${H}`);
  clone.style.position = 'static';
  const bg = document.createElementNS(SVGNS, 'rect');
  bg.setAttribute('x', '0');
  bg.setAttribute('y', '0');
  bg.setAttribute('width', String(W));
  bg.setAttribute('height', String(H));
  bg.setAttribute('fill', '#ffffff');
  clone.insertBefore(bg, clone.firstChild);
  const text = new XMLSerializer().serializeToString(clone);
  const url = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(text)}`;
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      try {
        const c = document.createElement('canvas');
        c.width = Math.round(W * scale);
        c.height = Math.round(H * scale);
        const g = c.getContext('2d');
        g.fillStyle = '#ffffff';
        g.fillRect(0, 0, c.width, c.height);
        g.setTransform(scale, 0, 0, scale, 0, 0);
        g.drawImage(img, 0, 0, W, H);
        resolve(c.toDataURL('image/png'));
      } catch (e) {
        reject(e);
      }
    };
    img.onerror = () => reject(new Error('SVG image could not be decoded'));
    img.src = url;
  });
}

/** Save a PNG data URL as <name>-<figure>.png in the workspace (toast with the path). */
export async function saveFigure(name, dataUrl) {
  try {
    const r = await api.exportFile({ what: 'figure_png', name, data: dataUrl });
    toast(S.savedShort, { kind: 'ok', path: r.path });
    addLog('info', t('saved', { path: r.path }));
    return r.path;
  } catch (e) {
    showError(e);
    return null;
  }
}

/** Render an SVG to PNG and save it; errors become a toast. */
export async function saveSvgFigure(svg, name, opts) {
  if (!svg) return null;
  let png;
  try {
    png = await svgToPng(svg, opts);
  } catch (e) {
    showError({ message: S.figureFailed, detail: String(e && e.message ? e.message : e) });
    return null;
  }
  return saveFigure(name, png);
}

// ---------------- figures with a legend ----------------

function escXml(s) {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

let measureCtx = null;
function textWidth(s, px) {
  if (!measureCtx) measureCtx = document.createElement('canvas').getContext('2d');
  const ff = window.getComputedStyle(document.body).fontFamily || 'sans-serif';
  measureCtx.font = `${px}px ${ff}`;
  return measureCtx.measureText(String(s)).width;
}

/** One legend swatch (22 × 12) at (x, y = row centre). item: {color, dash, area, marker, width} */
function swatch(it, x, y) {
  if (it.area) {
    return `<rect x="${x + 1}" y="${y - 4}" width="20" height="8" fill="${it.areaFill || '#15202B'}" fill-opacity="${it.areaOpacity || 0.13}" stroke="${it.color}" stroke-width="1.2"/>`;
  }
  let s = `<line x1="${x}" x2="${x + 22}" y1="${y}" y2="${y}" stroke="${it.color}" stroke-width="${it.width || 2}"${it.dash ? ` stroke-dasharray="${it.dash}"` : ''}/>`;
  if (it.marker) s += `<circle cx="${x + 11}" cy="${y}" r="3.4" fill="${it.color}"/>`;
  return s;
}

/**
 * An off-screen <svg> for export: a legend row (wrapped to the width) above the given charts,
 * which are stacked vertically with an 8 px gap.  Pass the result to saveSvgFigure.
 * items: [{label, color, dash, area, marker, width}] — only the series that are visible.
 */
export function composeFigure(svgs, items) {
  svgs = svgs.filter(Boolean);
  const W = Math.max.apply(null, svgs.map((s) => Number(s.getAttribute('width')) || s.getBoundingClientRect().width));
  const PX = 12.5;
  const ROW = 20;
  const pad = 10;
  let x = pad;
  let row = 0;
  let leg = '';
  for (const it of items || []) {
    const w = 22 + 6 + textWidth(it.label, PX) + 16;
    if (x > pad && x + w > W - pad) { row++; x = pad; }
    const y = pad + row * ROW + ROW / 2;
    leg += swatch(it, x, y);
    leg += `<text x="${x + 28}" y="${y + 4.3}" font-size="${PX}" fill="#15202B">${escXml(it.label)}</text>`;
    x += w;
  }
  const legH = items && items.length ? pad + (row + 1) * ROW + 4 : 0;
  let y = legH;
  let body = '';
  for (const s of svgs) {
    const h = Number(s.getAttribute('height')) || s.getBoundingClientRect().height;
    body += `<g transform="translate(0 ${y})">${s.innerHTML}</g>`;
    y += h + 8;
  }
  const H = Math.round(y - 8);
  const out = document.createElementNS(SVGNS, 'svg');
  out.setAttribute('width', String(Math.round(W)));
  out.setAttribute('height', String(H));
  out.setAttribute('viewBox', `0 0 ${Math.round(W)} ${H}`);
  out.innerHTML = leg + body;
  out.style.position = 'absolute';
  out.style.left = '-99999px';
  out.style.top = '0';
  document.body.append(out);
  setTimeout(() => { if (out.parentNode) out.parentNode.removeChild(out); }, 3000);
  return out;
}
