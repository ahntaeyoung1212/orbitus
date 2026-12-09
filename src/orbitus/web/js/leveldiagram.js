// SVG molecular-orbital energy-level diagram.
import { S } from './strings.js';
import { fmt, esc, labelSvg, labelHtml, HA_EV } from './format.js';
import { niceTicks, safeRange } from './plot.js';

const LABEL_GAP = 18; // min vertical distance between labels (px)

/** Group orbitals into levels if the backend sent none (same label, |ΔE| < 2e-3 eV). */
function levelsFromOrbitals(orbs) {
  const out = [];
  for (const o of orbs) {
    const last = out[out.length - 1];
    if (last && Math.abs(last.energy_ev - o.energy_ev) < 2e-3 && last._lab === (o.label || '')) {
      last.orbitals.push(o.index);
      last.degeneracy++;
      last.electrons += o.occ;
    } else {
      out.push({
        label: o.label || `MO ${o.index}`, irrep: o.irrep || '', energy_ev: o.energy_ev, energy_ha: o.energy_ha,
        degeneracy: 1, electrons: o.occ, orbitals: [o.index], is_homo: false, is_lumo: false, _lab: o.label || '',
      });
    }
  }
  return out;
}

/** Keep at most cap labels: all with prio > 0, the rest evenly spaced. Returns items sorted by y. */
export function thinLabels(items, cap) {
  const sorted = items.slice().sort((a, b) => a.y - b.y);
  if (sorted.length <= cap) return sorted;
  const pri = sorted.filter((it) => it.prio > 0).slice(0, cap);
  const rest = sorted.filter((it) => !(it.prio > 0));
  const k = Math.max(0, cap - pri.length);
  const pick = [];
  for (let i = 0; i < k; i++) pick.push(rest[Math.floor(((i + 0.5) * rest.length) / k)]);
  return pri.concat(pick).sort((a, b) => a.y - b.y);
}

/** Spread labels so that they do not overlap: clusters are centred on their wanted positions. */
export function spreadLabels(items, gap, lo, hi) {
  // items: [{y}] sorted by y ascending. Sets item.ly.
  let clusters = items.map((it) => ({ items: [it], top: it.y }));
  const wanted = (c) => c.items.reduce((s, it) => s + it.y, 0) / c.items.length - ((c.items.length - 1) * gap) / 2;
  let changed = true;
  let guard = 0;
  while (changed && guard++ < 500) {
    changed = false;
    for (let i = 0; i < clusters.length - 1; i++) {
      const a = clusters[i];
      const b = clusters[i + 1];
      if (a.top + a.items.length * gap > b.top) {
        a.items = a.items.concat(b.items);
        a.top = wanted(a);
        clusters.splice(i + 1, 1);
        changed = true;
        break;
      }
    }
    for (const c of clusters) {
      const h = (c.items.length - 1) * gap;
      if (c.top < lo) { c.top = lo; }
      if (c.top + h > hi) { c.top = Math.max(lo, hi - h); }
    }
  }
  for (const c of clusters) c.items.forEach((it, k) => { it.ly = c.top + k * gap; });
}

export class LevelDiagram {
  constructor(container, callbacks) {
    this.box = container;
    this.cb = callbacks || {};
    this.scf = null;
    this.sel = null;
    this.stale = false;
    this.view = null; // [eMin, eMax]
    this.full = null;
    this.svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    this.svg.setAttribute('class', 'lvl-svg');
    this.tip = document.createElement('div');
    this.tip.className = 'tooltip';
    this.tip.hidden = true;
    this.box.append(this.svg, this.tip);
    this.drag = null;
    this.hover = null;
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => this.render()) : null;
    if (ro) ro.observe(this.box);
    this.bindEvents();
  }

  setData(scf, stale) {
    const changed = scf !== this.scf;
    this.scf = scf;
    this.stale = !!stale;
    if (!scf) {
      this.svg.innerHTML = '';
      return;
    }
    if (changed) {
      this.prepare();
      this.setValence(true);
    }
    this.render();
  }

  setSelected(sel) {
    this.sel = sel;
    if (sel && this.scf) this.ensureVisible(sel);
    this.render();
  }

  prepare() {
    const scf = this.scf;
    this.cols = scf.channels.map((ch) => {
      const orbs = (scf.orbitals && scf.orbitals[ch]) || [];
      const byIndex = new Map(orbs.map((o) => [o.index, o]));
      let levels = scf.levels && scf.levels[ch] && scf.levels[ch].length ? scf.levels[ch] : levelsFromOrbitals(orbs);
      levels = levels.slice().sort((a, b) => a.energy_ev - b.energy_ev);
      return { ch, orbs, byIndex, levels };
    });
    let lo = Infinity;
    let hi = -Infinity;
    for (const c of this.cols) for (const l of c.levels) { lo = Math.min(lo, l.energy_ev); hi = Math.max(hi, l.energy_ev); }
    if (!isFinite(lo)) { lo = -10; hi = 10; }
    if (hi - lo < 2) { lo -= 1; hi += 1; }
    const pad = (hi - lo) * 0.04;
    this.full = [lo - pad, hi + pad];
  }

  /** Valence region: levels above the core (≥ max(HOMO − 60 eV, −70 eV)) and a few empty levels. */
  setValence(silent) {
    if (!this.scf) return;
    const homoE = this.scf.homo ? this.scf.homo.energy_ev : null;
    const lumoE = this.scf.lumo ? this.scf.lumo.energy_ev : null;
    const all = [];
    for (const c of this.cols) for (const l of c.levels) all.push(l.energy_ev);
    all.sort((a, b) => a - b);
    let lo;
    let hi;
    if (homoE === null) {
      lo = this.full[0];
      hi = this.full[1];
    } else {
      const cut = Math.max(homoE - 60, -70);
      const val = all.filter((e) => e >= cut && e <= homoE + 1e-9);
      lo = val.length ? val[0] : homoE - 5;
      const virt = all.filter((e) => e > homoE + 1e-9);
      const ref = lumoE !== null ? lumoE : virt.length ? virt[0] : homoE;
      const upto = virt.slice(0, 4).filter((e) => e <= ref + 15);
      hi = upto.length ? upto[upto.length - 1] : ref + 4;
      hi = Math.max(hi, ref + 2);
    }
    const span = Math.max(hi - lo, 4);
    const mid = (lo + hi) / 2;
    const pad = span * 0.08;
    this.view = [mid - span / 2 - pad, mid + span / 2 + pad];
    if (!silent) this.render();
  }

  setAll() {
    if (!this.full) return;
    this.view = this.full.slice();
    this.render();
  }

  energyOf(sel) {
    const c = this.cols && this.cols.find((x) => x.ch === sel.channel);
    if (!c) return null;
    const o = c.byIndex.get(sel.index);
    return o ? o.energy_ev : null;
  }

  ensureVisible(sel) {
    const e = this.energyOf(sel);
    if (e === null || !this.view) return;
    const [a, b] = this.view;
    const m = (b - a) * 0.06;
    if (e < a + m) this.view = [e - m * 2, e - m * 2 + (b - a)];
    else if (e > b - m) this.view = [e + m * 2 - (b - a), e + m * 2];
  }

  geometry() {
    const W = Math.max(260, this.box.clientWidth);
    const H = Math.max(200, this.box.clientHeight);
    const nch = this.cols.length;
    const top = nch > 1 ? 34 : 14;
    const bottom = 14;
    const axisW = 74;
    const colW = (W - axisW - 6) / nch;
    return { W, H, top, bottom, axisW, colW, nch, ph: H - top - bottom };
  }

  y(e, g) {
    const [a, b] = this.view;
    return g.top + (1 - (e - a) / (b - a)) * g.ph;
  }

  render() {
    if (!this.scf || !this.view) return;
    this.view = safeRange(this.view[0], this.view[1], 0.5, this.full);
    const g = this.geometry();
    this.g = g;
    const { W, H } = g;
    this.svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    this.svg.setAttribute('width', W);
    this.svg.setAttribute('height', H);
    const [eMin, eMax] = this.view;
    let s = '';
    // clip for plot area
    s += `<defs><clipPath id="lvl-clip"><rect x="0" y="${g.top - 6}" width="${W}" height="${g.ph + 12}"/></clipPath></defs>`;
    // axis
    const ticks = niceTicks(eMin, eMax, Math.max(3, Math.round(g.ph / 55)));
    const dec = Math.max(0, Math.min(3, -Math.floor(Math.log10(ticks.step) + 1e-9)));
    s += `<g class="lvl-axis">`;
    s += `<line x1="${g.axisW}" x2="${g.axisW}" y1="${g.top}" y2="${g.top + g.ph}" class="axis-line"/>`;
    for (const v of ticks.ticks) {
      const y = this.y(v, g);
      s += `<line x1="${g.axisW}" x2="${W - 4}" y1="${y}" y2="${y}" class="grid${Math.abs(v) < 1e-9 ? ' grid-zero' : ''}"/>`;
      s += `<line x1="${g.axisW - 5}" x2="${g.axisW}" y1="${y}" y2="${y}" class="axis-line"/>`;
      s += `<text x="${g.axisW - 8}" y="${y + 4.5}" text-anchor="end" class="tick">${esc(fmt(v, dec))}</text>`;
    }
    const cy = g.top + g.ph / 2;
    s += `<text transform="translate(16 ${cy}) rotate(-90)" text-anchor="middle" class="axis-title">${esc(S.energyAxis)}</text>`;
    s += `</g>`;
    s += `<g clip-path="url(#lvl-clip)" class="${this.stale ? 'lvl-stale' : ''}">`;
    const homo = this.scf.homo;
    const lumo = this.scf.lumo;
    this.cols.forEach((col, ci) => {
      s += this.renderColumn(col, ci, g, homo, lumo);
    });
    // gap arrow
    if (homo && lumo && this.scf.gap_ev !== null && this.scf.gap_ev !== undefined) {
      const ci = Math.max(0, this.cols.findIndex((c) => c.ch === homo.channel));
      const L = this.layout(ci, g);
      const y1 = this.y(homo.energy_ev, g);
      const y2 = this.y(lumo.energy_ev, g);
      const x = L.barsX + 6;
      if (Math.abs(y1 - y2) > 16) {
        s += `<g class="gap">`;
        s += `<line x1="${x}" x2="${x}" y1="${y1 - 4}" y2="${y2 + 4}" class="gap-line"/>`;
        s += `<path d="M${x - 4},${y2 + 9} L${x},${y2 + 2} L${x + 4},${y2 + 9}" class="gap-head"/>`;
        s += `<path d="M${x - 4},${y1 - 9} L${x},${y1 - 2} L${x + 4},${y1 - 9}" class="gap-head"/>`;
        if (Math.abs(y1 - y2) > 44) {
          const ym = (y1 + y2) / 2;
          s += `<text x="${x + 8}" y="${ym - 3}" class="gap-text">${esc(S.gapShort)}</text>`;
          s += `<text x="${x + 8}" y="${ym + 15}" class="gap-val">${esc(fmt(this.scf.gap_ev, 2))} eV</text>`;
        }
        s += `</g>`;
      }
    }
    s += `</g>`;
    // channel headers
    if (g.nch > 1) {
      this.cols.forEach((col, ci) => {
        const L = this.layout(ci, g);
        const name = col.ch === 'alpha' ? S.alpha : col.ch === 'beta' ? S.beta : '';
        s += `<text x="${L.barsX + L.barsW / 2}" y="20" text-anchor="middle" class="col-title">${esc(name)}</text>`;
        if (ci > 0) s += `<line x1="${L.x0 - 3}" x2="${L.x0 - 3}" y1="8" y2="${H - 8}" class="col-sep"/>`;
      });
    }
    this.svg.innerHTML = s;
  }

  layout(ci, g) {
    const x0 = g.axisW + ci * g.colW + 4;
    const tagW = g.nch > 1 ? 44 : 54;
    const tagX = x0;
    const barsX = x0 + tagW;
    const barsW = Math.min(g.nch > 1 ? 76 : 132, Math.max(50, g.colW * (g.nch > 1 ? 0.38 : 0.36)));
    const labX = barsX + barsW + 10;
    const labW = x0 + g.colW - labX - 4;
    return { x0, tagX, tagW, barsX, barsW, labX, labW };
  }

  renderColumn(col, ci, g, homo, lumo) {
    const L = this.layout(ci, g);
    const [eMin, eMax] = this.view;
    const restricted = col.ch === 'restricted';
    let s = '';
    const vis = col.levels.filter((l) => l.energy_ev >= eMin - 0.01 * (eMax - eMin) && l.energy_ev <= eMax + 0.01 * (eMax - eMin));
    // spacing between neighbouring levels (for arrow size)
    const ys = vis.map((l) => this.y(l.energy_ev, g));
    const labelItems = [];
    vis.forEach((lv, k) => {
      const y = ys[k];
      const nb = Math.min(k > 0 ? Math.abs(ys[k - 1] - y) : 99, k < vis.length - 1 ? Math.abs(ys[k + 1] - y) : 99);
      const deg = lv.orbitals.length;
      const gapX = 6;
      const bw = Math.min(deg === 1 ? 52 : 40, (L.barsW - (deg - 1) * gapX) / deg);
      const totalW = deg * bw + (deg - 1) * gapX;
      const startX = L.barsX + (L.barsW - totalW) / 2;
      const ah = Math.max(0, Math.min(20, nb * 0.85 - 2));
      lv.orbitals.forEach((idx, j) => {
        const o = col.byIndex.get(idx) || { occ: 0 };
        const x = startX + j * (bw + gapX);
        const isSel = this.sel && this.sel.channel === col.ch && this.sel.index === idx;
        const isHover = this.hover && this.hover.ch === col.ch && this.hover.idx === idx;
        const occ = Number(o.occ) || 0;
        const cls = ['bar', occ > 0 ? 'bar-occ' : 'bar-virt', isSel ? 'bar-sel' : '', isHover ? 'bar-hover' : ''].join(' ');
        if (isSel) s += `<rect x="${x - 4}" y="${y - 12}" width="${bw + 8}" height="24" rx="4" class="bar-sel-bg"/>`;
        s += `<line x1="${x}" x2="${x + bw}" y1="${y}" y2="${y}" class="${cls}"/>`;
        // electrons
        if (ah >= 7) {
          const cx = x + bw / 2;
          if (restricted) {
            if (occ >= 1.5) {
              s += arrowPath(cx - 6, y, ah, true) + arrowPath(cx + 6, y, ah, false);
            } else if (occ >= 0.5) {
              s += arrowPath(cx, y, ah, true);
            }
          } else if (occ >= 0.5) {
            s += arrowPath(cx, y, ah, col.ch !== 'beta');
          }
        }
        // hit area
        s += `<rect x="${x - 3}" y="${y - 9}" width="${bw + 6}" height="18" class="hit" data-ch="${col.ch}" data-idx="${idx}"/>`;
      });
      // HOMO/LUMO tags
      const isHomo = homo && homo.channel === col.ch && lv.orbitals.indexOf(homo.index) >= 0;
      const isLumo = lumo && lumo.channel === col.ch && lv.orbitals.indexOf(lumo.index) >= 0;
      if (isHomo || isLumo) {
        const txt = isHomo ? S.homo : S.lumo;
        s += `<text x="${L.barsX - 6}" y="${y + 4.5}" text-anchor="end" class="tag ${isHomo ? 'tag-homo' : 'tag-lumo'}">${txt}</text>`;
      }
      const selHere = this.sel && this.sel.channel === col.ch && lv.orbitals.indexOf(this.sel.index) >= 0;
      labelItems.push({ y, lv, prio: (selHere ? 4 : 0) + (isHomo ? 3 : 0) + (isLumo ? 3 : 0), sel: selHere, x2: startX + totalW });
    });
    // labels: thin out if they do not fit
    const capacity = Math.max(1, Math.floor(g.ph / LABEL_GAP));
    const shown = thinLabels(labelItems, capacity);
    spreadLabels(shown, LABEL_GAP, g.top + 6, g.top + g.ph - 4);
    const showE = restricted && L.labW >= 118;
    for (const it of shown) {
      const moved = Math.abs(it.ly - it.y) > 1.5;
      if (moved) {
        s += `<path d="M${it.x2 + 3},${it.y} L${L.labX - 8},${it.y} L${L.labX - 2},${it.ly}" class="leader"/>`;
      }
      const cls = it.sel ? 'lab lab-sel' : 'lab';
      s += `<text x="${L.labX}" y="${it.ly + 5}" class="${cls}">${labelSvg(it.lv.label, 15)}`;
      if (showE) s += `<tspan class="lab-e" dx="8">${esc(fmt(it.lv.energy_ev, 2))}</tspan>`;
      s += `</text>`;
    }
    return s;
  }

  bindEvents() {
    const svg = this.svg;
    svg.addEventListener('wheel', (e) => {
      if (!this.view || !this.g) return;
      e.preventDefault();
      const rect = svg.getBoundingClientRect();
      const py = e.clientY - rect.top;
      const [a, b] = this.view;
      const em = a + (1 - (py - this.g.top) / this.g.ph) * (b - a);
      const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
      let f = Math.exp(dy * 0.0018);
      const span = (b - a) * f;
      const fullSpan = (this.full[1] - this.full[0]) * 1.3;
      if (span < 0.3 || span > fullSpan) f = 1;
      this.view = [em - (em - a) * f, em + (b - em) * f];
      this.hideTip();
      this.render();
    }, { passive: false });
    svg.addEventListener('pointerdown', (e) => {
      if (!this.view || e.button !== 0) return;
      this.drag = { y: e.clientY, view: this.view.slice(), moved: false, target: e.target };
      try { svg.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    });
    svg.addEventListener('pointermove', (e) => {
      if (this.drag) {
        const dy = e.clientY - this.drag.y;
        if (Math.abs(dy) > 4) this.drag.moved = true;
        if (this.drag.moved) {
          const [a, b] = this.drag.view;
          const dE = (dy / this.g.ph) * (b - a);
          this.view = [a + dE, b + dE];
          svg.classList.add('dragging');
          this.hideTip();
          this.render();
        }
        return;
      }
      const t = e.target;
      if (t && t.classList && t.classList.contains('hit')) {
        const ch = t.getAttribute('data-ch');
        const idx = Number(t.getAttribute('data-idx'));
        if (!this.hover || this.hover.ch !== ch || this.hover.idx !== idx) {
          this.hover = { ch, idx };
          this.render();
        }
        this.showTip(ch, idx, e);
      } else if (this.hover) {
        this.hover = null;
        this.hideTip();
        this.render();
      }
    });
    const end = (e) => {
      if (!this.drag) return;
      const d = this.drag;
      this.drag = null;
      svg.classList.remove('dragging');
      if (!d.moved && e.type === 'pointerup') {
        const t = document.elementFromPoint(e.clientX, e.clientY);
        if (t && t.classList && t.classList.contains('hit') && this.cb.onSelect) {
          this.cb.onSelect({ channel: t.getAttribute('data-ch'), index: Number(t.getAttribute('data-idx')) });
        }
      }
    };
    svg.addEventListener('pointerup', end);
    svg.addEventListener('pointercancel', end);
    svg.addEventListener('pointerleave', () => {
      if (this.hover && !this.drag) {
        this.hover = null;
        this.hideTip();
        this.render();
      }
    });
  }

  showTip(ch, idx, e) {
    const col = this.cols.find((c) => c.ch === ch);
    const o = col && col.byIndex.get(idx);
    if (!o) return;
    const chName = ch === 'alpha' ? `${S.alpha}，` : ch === 'beta' ? `${S.beta}，` : '';
    this.tip.innerHTML =
      `<div class="tip-title">${labelHtml(o.label || `MO ${o.index}`)} <span class="tip-sub">(${chName}MO ${o.index})</span></div>` +
      `<div class="num">${esc(fmt(o.energy_ev, 4))} eV</div>` +
      `<div class="num tip-sub">${esc(fmt(o.energy_ha !== undefined ? o.energy_ha : o.energy_ev / HA_EV, 6))} Hartree</div>` +
      `<div>${esc(S.occupation)} <span class="num">${esc(fmt(o.occ, o.occ % 1 ? 3 : 0))}</span></div>`;
    this.tip.hidden = false;
    const rect = this.box.getBoundingClientRect();
    let x = e.clientX - rect.left + 14;
    let y = e.clientY - rect.top + 12;
    const tw = this.tip.offsetWidth;
    const th = this.tip.offsetHeight;
    if (x + tw > rect.width - 4) x = e.clientX - rect.left - tw - 14;
    if (y + th > rect.height - 4) y = e.clientY - rect.top - th - 12;
    this.tip.style.left = `${Math.max(2, x)}px`;
    this.tip.style.top = `${Math.max(2, y)}px`;
  }

  hideTip() {
    this.tip.hidden = true;
  }
}

function arrowPath(cx, cy, h, up) {
  const y0 = up ? cy + h / 2 : cy - h / 2;
  const y1 = up ? cy - h / 2 : cy + h / 2;
  const hd = Math.min(5, h * 0.35);
  const dir = up ? 1 : -1;
  return `<path d="M${cx},${y0} L${cx},${y1} M${cx - 3.6},${y1 + dir * hd} L${cx},${y1} L${cx + 3.6},${y1 + dir * hd}" class="e-arrow"/>`;
}
