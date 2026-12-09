// SVG vibrational-level diagram and harmonic-potential panel.
import { S } from './strings.js';
import { fmt, esc, labelSvg } from './format.js';
import { niceTicks } from './plot.js';
import { spreadLabels, thinLabels } from './leveldiagram.js';

const GAP = 22;

function badge(x, y, text, state) {
  // state: true (filled), false (hollow), null/undefined (hidden)
  if (state === null || state === undefined) return { svg: '', w: 0 };
  const w = text.length * 6.4 + 12;
  const cls = state ? 'badge badge-on' : 'badge badge-off';
  return {
    svg: `<g class="${cls}"><rect x="${x}" y="${y - 11}" width="${w}" height="16" rx="8"/>` +
      `<text x="${x + w / 2}" y="${y + 1}" text-anchor="middle">${esc(text)}</text></g>`,
    w: w + 4,
  };
}

/** 'ν7, ν8, ν9' -> 'ν7–ν9' for consecutive modes. */
function compactLabel(lv) {
  const m = lv.modes || [];
  if (m.length > 2 && m[m.length - 1] - m[0] === m.length - 1) return `ν${m[0] + 1}–ν${m[m.length - 1] + 1}`;
  return lv.label;
}

export class VibDiagram {
  constructor(container, callbacks) {
    this.box = container;
    this.cb = callbacks || {};
    this.vib = null;
    this.sel = null;
    this.stale = false;
    this.svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    this.svg.setAttribute('class', 'vib-svg');
    this.box.append(this.svg);
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => this.render()) : null;
    if (ro) ro.observe(this.box);
    this.svg.addEventListener('click', (e) => {
      const t = e.target.closest ? e.target.closest('[data-mode]') : null;
      if (t && this.cb.onSelect) this.cb.onSelect(Number(t.getAttribute('data-mode')));
    });
  }

  setData(vib, stale) {
    this.vib = vib;
    this.stale = !!stale;
    this.render();
  }

  setSelected(mode) {
    this.sel = mode;
    this.render();
  }

  render() {
    const vib = this.vib;
    if (!vib) {
      this.svg.innerHTML = '';
      return;
    }
    const W = Math.max(260, this.box.clientWidth);
    const H = Math.max(160, this.box.clientHeight);
    this.svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    this.svg.setAttribute('width', W);
    this.svg.setAttribute('height', H);
    const levels = vib.levels || [];
    const real = levels.filter((l) => !l.imaginary);
    const imag = levels.filter((l) => l.imaginary);
    const axisW = 74;
    const top = 16;
    const bandH = imag.length ? 30 + 22 * imag.length : 0;
    const bottom = 14 + (bandH ? bandH + 14 : 0);
    const ph = H - top - bottom;
    const fmax = Math.max(100, ...real.map((l) => l.freq_cm)) * 1.08;
    const Y = (f) => top + (1 - f / fmax) * ph;
    let s = '';
    // axis
    const ticks = niceTicks(0, fmax, Math.max(3, Math.round(ph / 55)));
    s += `<line x1="${axisW}" x2="${axisW}" y1="${top}" y2="${top + ph}" class="axis-line"/>`;
    for (const v of ticks.ticks) {
      const y = Y(v);
      s += `<line x1="${axisW}" x2="${W - 4}" y1="${y}" y2="${y}" class="grid"/>`;
      s += `<line x1="${axisW - 5}" x2="${axisW}" y1="${y}" y2="${y}" class="axis-line"/>`;
      s += `<text x="${axisW - 8}" y="${y + 4.5}" text-anchor="end" class="tick">${v}</text>`;
    }
    s += `<text transform="translate(16 ${top + ph / 2}) rotate(-90)" text-anchor="middle" class="axis-title">${esc(S.wavenumberAxis)}</text>`;
    const barsX = axisW + 18;
    const barsW = Math.min(92, W * 0.22);
    const labX = barsX + barsW + 12;
    s += `<g class="${this.stale ? 'lvl-stale' : ''}">`;
    const items = [];
    for (const lv of real) {
      const y = Y(lv.freq_cm);
      s += this.bars(lv, barsX, barsW, y, false);
      const isSel = this.sel !== null && lv.modes.indexOf(this.sel) >= 0;
      items.push({ y, lv, prio: isSel ? 1 : 0, sel: isSel });
    }
    const cap = Math.max(1, Math.floor(ph / GAP));
    const shown = thinLabels(items, cap);
    spreadLabels(shown, GAP, top + 6, top + ph - 4);
    for (const it of shown) {
      s += this.label(it.lv, labX, it.y, it.ly, barsX + barsW, it.sel, W);
    }
    // imaginary band
    if (imag.length) {
      const y0 = top + ph + 16;
      s += `<rect x="${axisW}" y="${y0}" width="${W - axisW - 4}" height="${bandH}" rx="6" class="imag-band"/>`;
      s += `<text x="${axisW + 10}" y="${y0 + 17}" class="imag-title">${esc(S.imaginary)}</text>`;
      imag.forEach((lv, k) => {
        const y = y0 + 34 + k * 22;
        s += this.bars(lv, barsX, barsW, y, true);
        s += this.label(lv, labX, y, y, barsX + barsW, this.sel !== null && lv.modes.indexOf(this.sel) >= 0, W);
      });
    }
    s += `</g>`;
    this.svg.innerHTML = s;
  }

  bars(lv, barsX, barsW, y, imag) {
    const deg = lv.modes.length;
    const gap = 6;
    const bw = Math.min(40, (barsW - (deg - 1) * gap) / deg);
    const total = deg * bw + (deg - 1) * gap;
    const x0 = barsX + (barsW - total) / 2;
    let s = '';
    lv.modes.forEach((m, j) => {
      const x = x0 + j * (bw + gap);
      const sel = this.sel === m;
      if (sel) s += `<rect x="${x - 4}" y="${y - 11}" width="${bw + 8}" height="22" rx="4" class="bar-sel-bg"/>`;
      s += `<line x1="${x}" x2="${x + bw}" y1="${y}" y2="${y}" class="bar ${imag ? 'bar-imag' : 'bar-occ'} ${sel ? 'bar-sel' : ''}"/>`;
      s += `<rect x="${x - 3}" y="${y - 9}" width="${bw + 6}" height="18" class="hit" data-mode="${m}"/>`;
    });
    return s;
  }

  label(lv, x, y, ly, barEnd, sel, W) {
    let s = '';
    if (Math.abs(ly - y) > 1.5) s += `<path d="M${barEnd + 3},${y} L${x - 8},${y} L${x - 2},${ly}" class="leader"/>`;
    const freq = lv.imaginary ? `${fmt(Math.abs(lv.freq_cm), 1)}i` : fmt(lv.freq_cm, 1);
    s += `<g class="vlab${sel ? ' lab-sel' : ''}" data-mode="${lv.modes[0]}">`;
    s += `<rect x="${x - 4}" y="${ly - 11}" width="${Math.max(10, W - x - 2)}" height="20" class="hit-lab"/>`;
    // columns: name | irrep | frequency (right aligned) | IR | Raman
    s += `<text x="${x}" y="${ly + 5}" class="lab">${esc(compactLabel(lv))}</text>`;
    if (lv.irrep) s += `<text x="${x + 54}" y="${ly + 5}" class="lab lab-irrep">${labelSvg(lv.irrep, 15)}</text>`;
    s += `<text x="${x + 146}" y="${ly + 5}" text-anchor="end" class="lab-e">${esc(freq)}</text>`;
    let bx = x + 152;
    const b1 = badge(bx, ly, 'IR', lv.ir_active);
    s += b1.svg;
    bx += b1.w || 0;
    s += badge(bx, ly, 'Raman', lv.raman_active).svg;
    s += `</g>`;
    return s;
  }

}

/** Harmonic potential with levels E_n = (n + 1/2) hν̃, n = 0..3. Returns SVG markup. */
export function harmonicSvg(mode, width) {
  const W = Math.max(240, width || 380);
  const H = 190;
  if (!mode) return '';
  const hv = mode.energy_ev;
  let s = `<svg class="harm-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}">`;
  if (mode.imaginary) {
    s += `<text x="12" y="30" class="harm-note">${esc(S.imagPotential)}</text></svg>`;
    return s;
  }
  const plotW = Math.min(W * 0.48, 200);
  const cx = 18 + plotW / 2;
  const top = 12;
  const base = H - 22;
  const Emax = 4.2 * hv;
  const Y = (E) => base - (E / Emax) * (base - top);
  let d = '';
  for (let k = 0; k <= 60; k++) {
    const x = -1 + (2 * k) / 60;
    const E = x * x * Emax;
    d += `${k ? 'L' : 'M'}${(cx + (x * plotW) / 2).toFixed(1)},${Y(E).toFixed(1)}`;
  }
  s += `<line x1="${cx - plotW / 2 - 4}" x2="${cx + plotW / 2 + 4}" y1="${base}" y2="${base}" class="axis-line"/>`;
  s += `<path d="${d}" class="harm-curve"/>`;
  for (let n = 0; n <= 3; n++) {
    const E = (n + 0.5) * hv;
    const half = Math.sqrt(E / Emax) * (plotW / 2);
    const y = Y(E);
    s += `<line x1="${cx - half}" x2="${cx + half}" y1="${y}" y2="${y}" class="harm-level${n === 0 ? ' harm-zpe' : ''}"/>`;
    s += `<text x="${cx + plotW / 2 + 14}" y="${y + 5}" class="harm-lab">n = ${n}<tspan dx="10" class="num">${esc(fmt(E, 4))} eV</tspan>${n === 0 ? `<tspan dx="8" class="harm-zpe-text">${esc(S.zpeShort)}</tspan>` : ''}</text>`;
  }
  // zero-point bracket
  const y0 = Y(0.5 * hv);
  s += `<line x1="${cx}" x2="${cx}" y1="${base}" y2="${y0 + 2}" class="harm-zpe-arrow"/>`;
  s += `<text x="${cx + plotW / 2 + 14}" y="${H - 6}" class="harm-note">hν̃ = ${esc(fmt(hv, 4))} eV</text>`;
  s += '</svg>';
  return s;
}
