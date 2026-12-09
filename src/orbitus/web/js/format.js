// Number formatting and label typography.
import { S } from './strings.js';

export const HA_EV = 27.211386245988;
const MINUS = '−';

/** Fixed decimals with a typographic minus. */
export function fmt(x, d) {
  if (x === null || x === undefined || !isFinite(x)) return '–';
  let s = Number(x).toFixed(d);
  if (/^-0\.?0*$/.test(s)) s = s.slice(1);
  return s.replace('-', MINUS);
}

export function fmtSigned(x, d) {
  const s = fmt(x, d);
  return x > 0 ? '+' + s : s;
}

export function fmtExp(x) {
  if (x === null || x === undefined || !isFinite(x)) return '–';
  if (x === 0) return '0';
  const e = Math.floor(Math.log10(Math.abs(x)));
  if (e >= -3 && e < 4) return fmt(x, Math.max(0, 3 - e));
  const m = x / Math.pow(10, e);
  return `${fmt(m, 1)} × 10<sup>${String(e).replace('-', MINUS)}</sup>`;
}

export function fmtTime(s) {
  s = Math.max(0, Math.floor(s));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, '0')}`;
}

export function clockTime(d) {
  d = d || new Date();
  return [d.getHours(), d.getMinutes(), d.getSeconds()].map((v) => String(v).padStart(2, '0')).join(':');
}

export function esc(s) {
  return String(s === null || s === undefined ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

/** Backend HTML fragments (formula_html, label_html, gamma_vib_html): allow only sub/sup. */
export function safeHtml(s) {
  return esc(s).replace(/&lt;(\/?)(sub|sup)&gt;/g, '<$1$2>');
}

export function multName(m) {
  const names = S.multNames;
  return names[m - 1] || `${m} 重項`;
}

/**
 * Split an orbital / irrep label into typographic parts.
 * '1a1' -> [{t:'1a'},{t:'1',sub:true}] ; '3t2g' -> 3t + sub '2g' ; '1πu' -> 1π + sub 'u' ;
 * "1a1'" -> 1a + sub 1 + '′' ; 'MO 3–5' unchanged ; '2p' unchanged.
 */
export function labelParts(label) {
  if (!label) return [];
  label = String(label);
  if (/^MO\b/.test(label) || /\s/.test(label)) return [{ t: label }];
  const m = /^(\d*)([A-Za-zσπδφΣΠΔΦ])([0-9gu]*)(['"′″]*)([+\-−]?)(.*)$/.exec(label);
  if (!m) return [{ t: label }];
  const [, n, letter, sub, primes, sign, rest] = m;
  const parts = [{ t: n + letter }];
  if (sub) parts.push({ t: sub, sub: true });
  if (primes) {
    const p = primes.replace(/''|"/g, '″').replace(/'/g, '′');
    parts.push({ t: p });
  }
  if (sign) parts.push({ t: sign === '-' ? '−' : sign, sup: true });
  if (rest) parts.push({ t: rest });
  return parts;
}

export function labelHtml(label) {
  return labelParts(label).map((p) => (p.sub ? `<sub>${esc(p.t)}</sub>` : p.sup ? `<sup>${esc(p.t)}</sup>` : esc(p.t))).join('');
}

/** Irrep label in upper case for vibrations (a1 -> A1). Atom/linear labels are kept. */
export function irrepHtml(irrep) {
  if (!irrep) return '';
  return labelHtml(irrep);
}

/** SVG <tspan> markup for a label (dy-based subscripts, works in WebKit and Blink). */
export function labelSvg(label, fontSize) {
  const parts = labelParts(label);
  const d = Math.round(fontSize * 0.3);
  const u = Math.round(fontSize * 0.38);
  const small = Math.round(fontSize * 0.72);
  let out = '';
  let off = 0; // current baseline offset (positive = down)
  for (const p of parts) {
    const want = p.sub ? d : p.sup ? -u : 0;
    const dy = want - off;
    off = want;
    const fs = p.sub || p.sup ? ` font-size="${small}"` : '';
    out += `<tspan${dy ? ` dy="${dy}"` : ''}${fs}>${esc(p.t)}</tspan>`;
  }
  if (off) out += `<tspan dy="${-off}"></tspan>`;
  return out;
}

/** 1-based atom name, e.g. O1, H2. */
export function atomName(atoms, i) {
  return `${atoms[i].el}${i + 1}`;
}

export function debounce(fn, ms) {
  let id = null;
  const f = (...args) => {
    clearTimeout(id);
    id = setTimeout(() => fn(...args), ms);
  };
  f.cancel = () => clearTimeout(id);
  return f;
}

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const k of Object.keys(attrs)) {
      const v = attrs[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'html') el.innerHTML = v;
      else if (k === 'text') el.textContent = v;
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (v === true) el.setAttribute(k, '');
      else el.setAttribute(k, v);
    }
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}
