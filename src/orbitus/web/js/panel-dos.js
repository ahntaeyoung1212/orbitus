// Tab 「状態密度」: total and partial density of states, orbital sticks, COOP / −COHP of a pair.
import { S } from './strings.js';
import { h, esc, fmt, labelHtml, HA_EV } from './format.js';
import { api } from './api.js';
import { state, on, staleReason } from './store.js';
import { selectOrbital, exportFile } from './actions.js';
import { showError } from './ui.js';
import { niceTicks, safeRange } from './plot.js';
import { saveSvgFigure, composeFigure } from './figure.js';
import { makeGrid, gaussSum, fullRange, groupCoef, decompose, pairSum } from './dosmath.js';

const SVGNS = 'http://www.w3.org/2000/svg';
const INK = '#15202B';
const L_COLORS = { s: '#1F6FD1', p: '#D1342F', d: '#1E9E4A', f: '#8A4FC7', g: '#B7791F' };
const L_DASH = { s: '', p: '6 3', d: '2 3', f: '8 3 2 3', g: '1 2' };
const BACKUP = ['#1F6FD1', '#D1342F', '#1E9E4A', '#8A4FC7', '#B7791F', '#0F8B8D', '#C2185B', '#5D4037'];
const COOP_COLOR = '#0B7A75';
const TOTAL_LIGHT = '#8C98A3';
const COHP_COLOR = '#C25E00';

// ---------- colours ----------
// Partial-DOS lines keep the element's VESTA hue when it is saturated enough.  Every line gets
// a minimum saturation, a minimum contrast against white (and is never near-black), and stays
// clearly apart (CIELAB ΔE) from the grey total and from the other elements.
const MIN_SAT = 0.55;
const MIN_CONTRAST = 3.2;
const MIN_LIGHT = 0.27;
const MIN_DE = 30;
// VESTA's H (#FFCCCC) is a pale pink: darkened along its hue it turns into plain red (= O).
const LINE_OVERRIDE = { H: '#D63384' };
function hexRgb(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || '').trim());
  if (!m) return [128, 128, 128];
  const v = parseInt(m[1], 16);
  return [(v >> 16) & 255, (v >> 8) & 255, v & 255];
}
function rgbHex(c) {
  return `#${c.map((x) => Math.max(0, Math.min(255, Math.round(x))).toString(16).padStart(2, '0')).join('')}`;
}
function lin(x) {
  const v = x / 255;
  return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
}
function luminance(c) {
  return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
}
function contrastWhite(c) {
  return 1.05 / (luminance(c) + 0.05);
}
function rgbHsl(c) {
  const r = c[0] / 255, g = c[1] / 255, b = c[2] / 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
  const l = (mx + mn) / 2;
  if (mx === mn) return [0, 0, l];
  const d = mx - mn;
  const s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
  let hh;
  if (mx === r) hh = (g - b) / d + (g < b ? 6 : 0);
  else if (mx === g) hh = (b - r) / d + 2;
  else hh = (r - g) / d + 4;
  return [hh * 60, s, l];
}
function hslRgb(hh, s, l) {
  hh = ((hh % 360) + 360) % 360;
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  const f = (t) => {
    t = ((t % 1) + 1) % 1;
    if (t < 1 / 6) return p + (q - p) * 6 * t;
    if (t < 1 / 2) return q;
    if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
    return p;
  };
  return [f(hh / 360 + 1 / 3) * 255, f(hh / 360) * 255, f(hh / 360 - 1 / 3) * 255];
}
function lab(c) {
  const r = lin(c[0]), g = lin(c[1]), b = lin(c[2]);
  const x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047;
  const y = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883;
  const f = (t) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  return [116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))];
}
function deltaE(a, b) {
  const p = lab(hexRgb(a));
  const q = lab(hexRgb(b));
  return Math.sqrt((p[0] - q[0]) * (p[0] - q[0]) + (p[1] - q[1]) * (p[1] - q[1]) + (p[2] - q[2]) * (p[2] - q[2]));
}
/** A line colour with hue `hue`: saturation ≥ MIN_SAT, contrast on white ≥ MIN_CONTRAST. */
function lineFromHsl(hue, s, l) {
  s = Math.min(0.85, Math.max(MIN_SAT, s));
  l = Math.min(l, 0.5);
  let c = hslRgb(hue, s, l);
  while (l > MIN_LIGHT && contrastWhite(c) < MIN_CONTRAST) {
    l -= 0.01;
    c = hslRgb(hue, s, l);
  }
  return rgbHex(c);
}
/** Readable line colour for a (VESTA) colour, keeping its hue. */
export function lineColor(hex) {
  const [hue, s, l] = rgbHsl(hexRgb(hex));
  return lineFromHsl(hue, s, l);
}
/** Element → { color, dash }: VESTA hue when saturated, all mutually distinct and apart from the total. */
function elementColours(dos) {
  const els = [];
  for (const g of dos.groups || []) {
    if (els.some((e) => e.el === g.element)) continue;
    const hsl = rgbHsl(hexRgb(g.color || '#808080'));
    els.push({ el: g.element, hsl, sat: hsl[2] > 0.85 || hsl[2] < 0.12 ? hsl[1] * 0.3 : hsl[1] });
  }
  // saturated VESTA colours first: they keep their hue, pale / grey ones move
  const order = els.slice().sort((a, b) => b.sat - a.sat);
  const avoid = [INK, TOTAL_LIGHT];
  const out = {};
  let b = 0;
  for (const e of order) {
    let c;
    const ok = (x) => avoid.every((u) => deltaE(u, x) >= MIN_DE);
    if (LINE_OVERRIDE[e.el] && ok(LINE_OVERRIDE[e.el])) c = LINE_OVERRIDE[e.el];
    else if (e.sat >= 0.25) {
      c = lineFromHsl(e.hsl[0], e.hsl[1], e.hsl[2]);
      for (let k = 1; k <= 8 && !ok(c); k++) {
        const step = (k % 2 ? 1 : -1) * Math.ceil(k / 2) * 22;
        c = lineFromHsl(e.hsl[0] + step, e.hsl[1], e.hsl[2]);
      }
    }
    if (!c || !ok(c)) {
      // grey / unresolved: next free colour of the backup palette
      while (b < BACKUP.length && !ok(BACKUP[b])) b++;
      c = b < BACKUP.length ? BACKUP[b++] : c || BACKUP[0];
    }
    const dash = ok(c) ? '' : '7 3';
    out[e.el] = { color: c, dash };
    avoid.push(c);
  }
  return out;
}

// ---------- module state ----------
const view = { sigma: 0.3, decomp: 'none', projection: 'lowdin', align: 'absolute', pair: '', hidden: {} };
const cache = { scf: null, projection: null, data: null, loading: false, error: null, seq: 0 };
let el = {};
let chart = null;

function scfKey(scf) {
  return scf ? `${scf.revision}|${scf.e_tot_ha}|${scf.method_label}` : '';
}

export function initDos() {
  const page = document.getElementById('page-dos');
  const empty = h('div', { class: 'empty-state', text: S.dosEmpty });
  const msg = h('div', { class: 'empty-state', hidden: true });
  const staleBanner = h('div', { class: 'banner banner-warn', hidden: true });
  const corrNote = h('div', { class: 'corr-note', hidden: true, text: S.corrOrbitalNote });

  // controls
  const decSel = h('select', { class: 'dos-decomp' });
  for (const [v, l] of [['none', S.dosDecompNone], ['l', S.dosDecompL], ['el', S.dosDecompEl], ['ell', S.dosDecompElL]]) decSel.append(h('option', { value: v, text: l }));
  decSel.addEventListener('change', () => { view.decomp = decSel.value; view.hidden = {}; redraw(); });
  const projSeg = segmented([['lowdin', 'Löwdin'], ['mulliken', 'Mulliken']], () => view.projection, (v) => { view.projection = v; ensureData(true); });
  const alignSeg = segmented([['absolute', S.dosAlignAbs], ['homo', S.dosAlignHomo]], () => view.align, (v) => setAlign(v));
  const sig = h('input', { type: 'range', min: '0.05', max: '1', step: '0.01', value: String(view.sigma), class: 'dos-sigma' });
  const sigVal = h('span', { class: 'val num' });
  sig.addEventListener('input', () => { view.sigma = Number(sig.value); sigVal.textContent = `${fmt(view.sigma, 2)} eV`; redraw(); });
  sigVal.textContent = `${fmt(view.sigma, 2)} eV`;
  const bVal = h('button', { class: 'btn btn-small', type: 'button', text: S.viewValence });
  const bAll = h('button', { class: 'btn btn-small', type: 'button', text: S.viewAll });
  bVal.addEventListener('click', () => chart && chart.setValence());
  bAll.addEventListener('click', () => chart && chart.setAll());
  const bCsv = h('button', { class: 'btn btn-small', type: 'button', text: S.saveCsv });
  const bFig = h('button', { class: 'btn btn-small', type: 'button', text: S.saveFigure });
  bCsv.addEventListener('click', saveCsv);
  bFig.addEventListener('click', () => saveSvgFigure(dosFigure(), 'DOS', { drop: '.hit, .cursor' }));
  const controls = h('div', { class: 'dos-controls' },
    h('div', { class: 'ctl-row' },
      h('label', { class: 'ctl' }, h('span', { class: 'ctl-l', text: S.dosDecomp }), decSel),
      h('div', { class: 'ctl' }, h('span', { class: 'ctl-l', text: S.dosProjection }), projSeg.el)),
    h('div', { class: 'ctl-row' },
      h('label', { class: 'ctl ctl-grow' }, h('span', { class: 'ctl-l', text: S.dosSigma }), sig, sigVal),
      h('div', { class: 'ctl' }, h('span', { class: 'ctl-l', text: S.dosAlign }), alignSeg.el)),
    h('div', { class: 'ctl-row' }, bVal, bAll, h('span', { class: 'spacer' }), bCsv, bFig));
  const legend = h('div', { class: 'dos-legend' });
  const box = h('div', { class: 'diagram-box dos-box' });
  const hint = h('div', { class: 'hint dos-hint', text: S.dosHint });

  // bond analysis
  const pairSel = h('select', { class: 'dos-pair' });
  pairSel.addEventListener('change', () => { view.pair = pairSel.value; redraw(); });
  const pairRow = h('div', { class: 'ctl-row dos-pair-row' }, h('label', { class: 'ctl' }, h('span', { class: 'ctl-l', text: S.dosBond }), pairSel));
  const coopBox = h('div', { class: 'diagram-box coop-box', hidden: true });
  const coopInfo = h('div', { class: 'coop-info', hidden: true });

  const content = h('div', { class: 'dos-content' }, corrNote, staleBanner, controls, legend, box, hint, pairRow, coopBox, coopInfo);
  page.append(empty, msg, content);
  el = { page, empty, msg, content, staleBanner, corrNote, decSel, projSeg, alignSeg, sig, sigVal, legend, box, pairSel, pairRow, coopBox, coopInfo };
  chart = new DosChart(box, coopBox, { onSelect: (sel) => selectOrbital(sel), onHoverOff: () => {} });

  on(['tab', 'results', 'structure', 'settings'], (st) => {
    if (st.tab === 'dos') ensureData(false);
    renderFrame(st);
  });
  on(['orbital'], (st) => chart.setSelected(st.orbital));
  renderFrame(state);
}

function segmented(items, get, set) {
  const wrap = h('div', { class: 'seg seg-small' });
  const btns = items.map(([v, l]) => {
    const b = h('button', { type: 'button', text: l, 'data-v': v });
    b.addEventListener('click', () => { set(v); sync(); });
    wrap.append(b);
    return b;
  });
  const sync = () => btns.forEach((b, i) => b.classList.toggle('on', items[i][0] === get()));
  sync();
  return { el: wrap, sync, btns };
}

function setAlign(v) {
  const d = cache.data;
  const old = view.align;
  view.align = v;
  if (d && chart && chart.view && old !== v && typeof d.homo_ev === 'number') {
    const s = v === 'homo' ? -d.homo_ev : d.homo_ev;
    chart.view = [chart.view[0] + s, chart.view[1] + s];
  }
  redraw();
}

/** Fetch /api/dos when needed (first show for a result, projection change). */
export async function ensureData(force) {
  const scf = state.results.scf;
  if (!scf) return null;
  const key = scfKey(scf);
  if (!force && cache.data && cache.scf === key && cache.projection === view.projection) return cache.data;
  if (!force && cache.loading && cache.scf === key && cache.projection === view.projection) return null;
  const my = ++cache.seq;
  cache.loading = true;
  cache.error = null;
  cache.scf = key;
  cache.projection = view.projection;
  renderFrame(state);
  try {
    const d = await api.dos(view.projection);
    if (my !== cache.seq) return null;
    cache.data = d;
    if (d.defaults && typeof d.defaults.sigma_ev === 'number' && !cache.sigmaSet) {
      cache.sigmaSet = true;
      view.sigma = d.defaults.sigma_ev;
      el.sig.value = String(view.sigma);
      el.sigVal.textContent = `${fmt(view.sigma, 2)} eV`;
    }
    chart.reset();
  } catch (e) {
    if (my !== cache.seq) return null;
    cache.data = null;
    cache.error = e;
    if (e.status !== 404) showError(e);
  } finally {
    if (my === cache.seq) cache.loading = false;
  }
  renderFrame(state);
  return cache.data;
}

function renderFrame(st) {
  const scf = st.results.scf;
  el.empty.hidden = !!scf;
  if (!scf) {
    el.content.hidden = true;
    el.msg.hidden = true;
    return;
  }
  const d = cache.data && cache.scf === scfKey(scf) ? cache.data : null;
  if (!d) {
    el.content.hidden = true;
    el.msg.hidden = false;
    el.msg.textContent = cache.loading ? S.dosLoading : cache.error ? cache.error.message : S.dosLoading;
    return;
  }
  el.msg.hidden = true;
  el.content.hidden = false;
  const stale = staleReason(scf);
  el.staleBanner.hidden = !stale;
  el.staleBanner.textContent = stale === 'structure' ? S.staleStructure : S.staleSettings;
  el.corrNote.hidden = !scf.correlation;
  // pairs
  const pairs = d.pairs || [];
  const cur = Array.prototype.map.call(el.pairSel.options, (o) => o.value).join('|');
  const want = [''].concat(pairs.map((p) => p.key)).join('|');
  if (cur !== want) {
    el.pairSel.innerHTML = '';
    el.pairSel.append(h('option', { value: '', text: S.dosBondNone }));
    for (const p of pairs) el.pairSel.append(h('option', { value: p.key, text: `${p.a}–${p.b}` }));
    if (!pairs.some((p) => p.key === view.pair)) view.pair = '';
    el.pairSel.value = view.pair;
  }
  el.pairRow.hidden = !pairs.length;
  redraw();
}

function curves(d) {
  const shift = view.align === 'homo' && typeof d.homo_ev === 'number' ? d.homo_ev : 0;
  const defs = decompose(d, view.decomp);
  const elc = elementColours(d);
  const list = [{ key: 'total', label: S.dosTotal, color: INK, dash: '', total: true }];
  for (const c of defs) {
    let color;
    let dash = '';
    if (view.decomp === 'l') color = L_COLORS[c.l] || '#555';
    else if (view.decomp === 'el') ({ color, dash } = elc[c.element]);
    else {
      // 元素 × 軌道: the element's hue, s / p / d / f told apart by the dash pattern
      color = elc[c.element].color;
      dash = L_DASH[c.l] || '';
    }
    list.push({ key: c.key, label: c.label, color, dash, groups: c.groups, l: c.l, element: c.element });
  }
  return { list, shift };
}

/** Off-screen SVG of the DOS chart (+ COOP / −COHP chart when shown) with the legend on top. */
export function dosFigure() {
  return chart.figureSvg(legendItems());
}

/** The legend as drawn on the page (visible series only), for the exported figure. */
function legendItems() {
  if (!cache.data) return [];
  const { list } = curves(cache.data);
  const vis = list.filter((c) => !view.hidden[c.key]);
  const parts = vis.some((c) => !c.total);
  return vis.map((c) => (c.total && parts
    ? { label: c.label, color: TOTAL_LIGHT, area: true }
    : { label: c.label, color: c.color, dash: c.dash, width: c.total ? 2.4 : 2 }));
}

function redraw() {
  const d = cache.data;
  if (!d || el.content.hidden) return;
  const { list, shift } = curves(d);
  // legend
  el.legend.innerHTML = '';
  for (const c of list) {
    const off = !!view.hidden[c.key];
    const parts = list.some((x) => !x.total && !view.hidden[x.key]);
    const sw = c.total && parts
      ? '<svg width="22" height="10" aria-hidden="true"><rect x="1" y="1" width="20" height="8" fill="#15202B" fill-opacity="0.13" stroke="' + TOTAL_LIGHT + '" stroke-width="1.2"/></svg>'
      : `<svg width="22" height="10" aria-hidden="true"><line x1="1" y1="5" x2="21" y2="5" stroke="${c.color}" stroke-width="${c.total ? 2.4 : 2}"${c.dash ? ` stroke-dasharray="${c.dash}"` : ''}/></svg>`;
    const b = h('button', { type: 'button', class: `leg${off ? ' off' : ''}`, 'data-key': c.key, html: `${sw}<span>${esc(c.label)}</span>` });
    b.addEventListener('click', () => {
      view.hidden[c.key] = !view.hidden[c.key];
      redraw();
    });
    el.legend.append(b);
  }
  el.legend.hidden = list.length < 2;
  const stale = !!staleReason(state.results.scf);
  chart.setData(d, { list, shift, sigma: view.sigma, hidden: view.hidden, pair: view.pair, stale, align: view.align });
  chart.setSelected(state.orbital);
  // COOP numbers
  if (view.pair) {
    const p = (d.pairs || []).find((x) => x.key === view.pair);
    const ic = pairSum(d, 'icoop', view.pair);
    const ih = pairSum(d, 'icohp', view.pair);
    el.coopInfo.hidden = false;
    el.coopInfo.innerHTML =
      `<div class="coop-nums"><span><b>${esc(S.dosIcoop)}</b> (${esc(p ? `${p.a}–${p.b}` : view.pair)}) <span class="num">${esc(fmt(ic, 4))}</span></span>` +
      `<span><b>${esc(S.dosIcohp)}</b> <span class="num">${esc(fmt(ih, 3))} eV</span></span></div>` +
      `<div class="sub">${esc(S.dosBondExplain)}${d.channels.length > 1 ? ` ${esc(S.dosUhfBondNote)}` : ''} ${esc(S.dosCsvCohpNote)}</div>`;
  } else {
    el.coopInfo.hidden = true;
  }
}

function saveCsv() {
  const d = cache.data;
  if (!d || !chart.view) return;
  exportFile({
    what: 'dos_csv', projection: view.projection, sigma_ev: view.sigma, points: 2000, align: view.align,
    e_min: chart.view[0], e_max: chart.view[1], pair: view.pair || null,
  });
}

// ====================== chart ======================

class DosChart {
  constructor(box, coopBox, cb) {
    this.box = box;
    this.coopBox = coopBox;
    this.cb = cb || {};
    this.d = null;
    this.o = null;
    this.view = null;
    this.sel = null;
    this.svg = document.createElementNS(SVGNS, 'svg');
    this.svg.setAttribute('class', 'dos-svg');
    this.coop = document.createElementNS(SVGNS, 'svg');
    this.coop.setAttribute('class', 'dos-svg');
    this.tip = h('div', { class: 'tooltip', hidden: true });
    box.append(this.svg, this.tip);
    coopBox.append(this.coop);
    this.cursor = null;
    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(() => this.render());
      ro.observe(box);
      ro.observe(coopBox);
    } else window.addEventListener('resize', () => this.render());
    this.bind(this.svg, false);
    this.bind(this.coop, true);
  }

  reset() { this.view = null; }

  setData(d, o) {
    this.d = d;
    this.o = o;
    this.full = fullRange(d, o.sigma, o.shift);
    if (!this.view) this.setValence(true);
    this.render();
  }

  setSelected(sel) {
    this.sel = sel;
    this.render();
  }

  energiesAligned() {
    const out = [];
    for (const ch of this.d.channels) {
      const o = this.d.orbitals[ch];
      o.energy_ev.forEach((e, i) => out.push({ ch, i, e: e - this.o.shift, occ: o.occ[i] }));
    }
    return out;
  }

  /** Valence region: orbitals above the core (≥ HOMO − 45 eV) up to some empty levels. */
  setValence(silent) {
    if (!this.d) return;
    const d = this.d;
    const sh = this.o.shift;
    const homo = typeof d.homo_ev === 'number' ? d.homo_ev - sh : null;
    const lumo = typeof d.lumo_ev === 'number' ? d.lumo_ev - sh : null;
    const es = this.energiesAligned().map((x) => x.e).sort((a, b) => a - b);
    const pad = Math.max(2, 4 * this.o.sigma);
    let lo;
    let hi;
    if (homo === null) {
      [lo, hi] = this.full;
    } else {
      const val = es.filter((e) => e >= homo - 45);
      lo = (val.length ? val[0] : homo - 10) - pad;
      hi = (lumo !== null ? lumo : homo + 5) + 8;
    }
    lo = Math.max(lo, this.full[0]);
    hi = Math.min(hi, this.full[1]);
    if (hi - lo < 4) { const m = (hi + lo) / 2; lo = m - 2; hi = m + 2; }
    this.view = [lo, hi];
    if (!silent) this.render();
  }

  setAll() {
    if (!this.full) return;
    this.view = this.full.slice();
    this.render();
  }

  geometry(svgBox, coop) {
    const W = Math.max(280, svgBox.clientWidth);
    const H = Math.max(coop ? 120 : 200, svgBox.clientHeight);
    const nch = this.d.channels.length;
    const l = 62;
    const r = coop ? 62 : 14;
    const t = coop ? 10 : 14;
    const sticks = coop ? 0 : nch * 12 + 8;
    const b = sticks + 40;
    return { W, H, l, r, t, b, sticks, pw: W - l - 14 - (coop ? 48 : 0), ph: H - t - b, nch };
  }

  X(e, g) {
    const [a, b] = this.view;
    return g.l + ((e - a) / (b - a)) * g.pw;
  }

  render() {
    if (!this.d || !this.view || !this.o) return;
    this.view = safeRange(this.view[0], this.view[1], 0.5, this.full);
    if (this.box.clientWidth > 0) this.renderDos();
    const showCoop = !!this.o.pair;
    this.coopBox.hidden = !showCoop;
    if (showCoop && this.coopBox.clientWidth > 0) this.renderCoop();
  }

  xAxis(g, yAxis) {
    const [a, b] = this.view;
    const tk = niceTicks(a, b, Math.max(3, Math.round(g.pw / 70)));
    const dec = Math.max(0, Math.min(3, -Math.floor(Math.log10(tk.step) + 1e-9)));
    let s = `<line x1="${g.l}" x2="${g.l + g.pw}" y1="${yAxis}" y2="${yAxis}" stroke="#7E8A95" stroke-width="1"/>`;
    for (const v of tk.ticks) {
      const x = this.X(v, g);
      s += `<line x1="${x}" x2="${x}" y1="${g.t}" y2="${g.t + g.ph}" stroke="#EEF1F3" stroke-width="1"/>`;
      s += `<line x1="${x}" x2="${x}" y1="${yAxis}" y2="${yAxis + 4}" stroke="#7E8A95" stroke-width="1"/>`;
    }
    return { s, tk, dec };
  }

  xLabels(g, tk, dec, y) {
    let s = '';
    for (const v of tk.ticks) {
      s += `<text x="${this.X(v, g)}" y="${y}" text-anchor="middle" font-size="12.5" fill="#3D4A55">${esc(fmt(v, dec))}</text>`;
    }
    return s;
  }

  renderDos() {
    const g = this.geometry(this.box, false);
    this.g = g;
    const { W, H } = g;
    const o = this.o;
    const d = this.d;
    const [a, b] = this.view;
    const n = Math.max(200, Math.min(1600, Math.round(g.pw * 2)));
    const grid = makeGrid(a, b, n);
    this.grid = grid;
    const multi = d.channels.length > 1;
    const nst = d.states_per_orbital || (multi ? 1 : 2);
    // curves per channel
    const data = [];
    let ymax = 0;
    for (const c of o.list) {
      const ys = d.channels.map((ch) => {
        const coef = c.total ? null : groupCoef(d, ch, c.groups);
        return gaussSum(grid, d.orbitals[ch].energy_ev, coef, o.sigma, nst, o.shift);
      });
      data.push({ c, ys });
      if (!o.hidden[c.key]) for (const y of ys) for (let k = 0; k < y.length; k++) if (y[k] > ymax) ymax = y[k];
    }
    this.curveData = data;
    if (!(ymax > 0)) ymax = 1;
    const yt = niceTicks(0, ymax * 1.08, Math.max(2, Math.round(g.ph / (multi ? 90 : 55))));
    const ytop = yt.ticks[yt.ticks.length - 1] >= ymax * 1.02 ? yt.ticks[yt.ticks.length - 1] : ymax * 1.08;
    const y0 = multi ? g.t + g.ph / 2 : g.t + g.ph;
    const half = multi ? g.ph / 2 : g.ph;
    const Y = (v) => y0 - (v / ytop) * half;
    this.Y = Y;
    let s = `<defs><clipPath id="dos-clip"><rect x="${g.l}" y="${g.t - 2}" width="${g.pw}" height="${g.ph + 4}"/></clipPath></defs>`;
    const ax = this.xAxis(g, g.t + g.ph);
    s += ax.s;
    // y axis + ticks
    const ydec = Math.max(0, Math.min(3, -Math.floor(Math.log10(yt.step) + 1e-9)));
    s += `<line x1="${g.l}" x2="${g.l}" y1="${g.t}" y2="${g.t + g.ph}" stroke="#7E8A95" stroke-width="1"/>`;
    const yts = multi ? yt.ticks.concat(yt.ticks.filter((v) => v > 0).map((v) => -v)) : yt.ticks;
    for (const v of yts) {
      const y = Y(v);
      if (y < g.t - 0.5 || y > g.t + g.ph + 0.5) continue;
      if (Math.abs(v) > 1e-12) s += `<line x1="${g.l}" x2="${g.l + g.pw}" y1="${y}" y2="${y}" stroke="#EEF1F3" stroke-width="1"/>`;
      s += `<line x1="${g.l - 4}" x2="${g.l}" y1="${y}" y2="${y}" stroke="#7E8A95" stroke-width="1"/>`;
      s += `<text x="${g.l - 7}" y="${y + 4.3}" text-anchor="end" font-size="12" fill="#3D4A55">${esc(fmt(Math.abs(v), ydec))}</text>`;
    }
    if (multi) s += `<line x1="${g.l}" x2="${g.l + g.pw}" y1="${y0}" y2="${y0}" stroke="#7E8A95" stroke-width="1"/>`;
    s += `<text transform="translate(15 ${g.t + g.ph / 2}) rotate(-90)" text-anchor="middle" font-size="12.5" fill="#66737F">${esc(S.dosAxisY)}</text>`;
    // curves
    s += `<g clip-path="url(#dos-clip)"${o.stale ? ' opacity="0.4"' : ''}>`;
    const path = (ys, sign) => {
      let p = '';
      for (let k = 0; k < grid.n; k++) p += `${k ? 'L' : 'M'}${this.X(grid.x[k], g).toFixed(1)},${Y(sign * ys[k]).toFixed(1)}`;
      return p;
    };
    for (const { c, ys } of data) {
      if (o.hidden[c.key]) continue;
      ys.forEach((y, ci) => {
        const sign = multi && d.channels[ci] === 'beta' ? -1 : 1;
        const p = path(y, sign);
        if (c.total) {
          // with partial curves the total becomes a grey area, so that dark element colours (C) stay distinct
          const withParts = o.list.some((x) => !x.total && !o.hidden[x.key]);
          s += `<path d="${p}L${this.X(b, g).toFixed(1)},${y0}L${this.X(a, g).toFixed(1)},${y0}Z" fill="#15202B" fill-opacity="${withParts ? 0.13 : 0.09}" stroke="none"/>`;
          s += `<path d="${p}" fill="none" stroke="${withParts ? TOTAL_LIGHT : INK}" stroke-width="${withParts ? 1.3 : 2}" stroke-linejoin="round" data-total="1"/>`;
        } else {
          s += `<path d="${p}" fill="none" stroke="${c.color}" stroke-width="1.9" stroke-linejoin="round"${c.dash ? ` stroke-dasharray="${c.dash}"` : ''}/>`;
        }
      });
    }
    // HOMO line
    if (typeof d.homo_ev === 'number') {
      const xh = this.X(d.homo_ev - o.shift, g);
      if (xh >= g.l && xh <= g.l + g.pw) {
        s += `<line x1="${xh}" x2="${xh}" y1="${g.t}" y2="${g.t + g.ph}" stroke="#04813F" stroke-width="1.3" stroke-dasharray="5 4"/>`;
        s += `<text x="${xh + 4}" y="${g.t + 11}" font-size="11.5" font-weight="700" fill="#04813F">HOMO</text>`;
      }
    }
    s += '</g>';
    if (multi) {
      s += `<text x="${g.l + 8}" y="${g.t + 14}" font-size="13" font-weight="700" fill="#15202B">${esc(S.alpha)} ↑</text>`;
      s += `<text x="${g.l + 8}" y="${g.t + g.ph - 6}" font-size="13" font-weight="700" fill="#15202B">${esc(S.beta)} ↓</text>`;
    }
    // sticks
    const sy = g.t + g.ph + 6;
    d.channels.forEach((ch, ci) => {
      const oc = d.orbitals[ch];
      const yA = sy + ci * 12;
      if (multi) s += `<text x="${g.l - 7}" y="${yA + 9}" text-anchor="end" font-size="11" fill="#66737F">${ch === 'alpha' ? 'α' : 'β'}</text>`;
      oc.energy_ev.forEach((e0, i) => {
        const x = this.X(e0 - o.shift, g);
        if (x < g.l - 1 || x > g.l + g.pw + 1) return;
        const isSel = this.sel && this.sel.channel === ch && this.sel.index === i + 1;
        const occ = oc.occ[i] > 0;
        const col = isSel ? '#06A654' : occ ? '#15202B' : '#A9B3BC';
        s += `<line x1="${x.toFixed(1)}" x2="${x.toFixed(1)}" y1="${yA}" y2="${yA + 10}" stroke="${col}" stroke-width="${isSel ? 3 : 1.4}"/>`;
        s += `<rect class="hit" x="${(x - 3).toFixed(1)}" y="${yA - 1}" width="6" height="12" fill="transparent" data-ch="${ch}" data-idx="${i + 1}" style="cursor:pointer"/>`;
      });
    });
    // selected orbital also marked in the curve area
    if (this.sel && d.orbitals[this.sel.channel]) {
      const e0 = d.orbitals[this.sel.channel].energy_ev[this.sel.index - 1];
      if (typeof e0 === 'number') {
        const x = this.X(e0 - o.shift, g);
        if (x >= g.l && x <= g.l + g.pw) s += `<line x1="${x}" x2="${x}" y1="${g.t}" y2="${g.t + g.ph}" stroke="#06A654" stroke-width="1.6" stroke-opacity="0.75"/>`;
      }
    }
    const labY = sy + g.sticks + 6;
    s += this.xLabels(g, ax.tk, ax.dec, labY);
    s += `<text x="${g.l + g.pw / 2}" y="${labY + 18}" text-anchor="middle" font-size="12.5" fill="#66737F">${esc(o.align === 'homo' ? S.dosAxisXHomo : S.dosAxisXAbs)}</text>`;
    // hover cursor
    s += `<line class="cursor" x1="0" x2="0" y1="${g.t}" y2="${g.t + g.ph}" stroke="#66737F" stroke-width="1" stroke-dasharray="2 3" visibility="hidden"/>`;
    this.svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    this.svg.setAttribute('width', W);
    this.svg.setAttribute('height', H);
    this.svg.innerHTML = s;
  }

  renderCoop() {
    const g = this.geometry(this.coopBox, true);
    this.gc = g;
    const { W, H } = g;
    const o = this.o;
    const d = this.d;
    const [a, b] = this.view;
    const n = Math.max(200, Math.min(1600, Math.round(g.pw * 2)));
    const grid = makeGrid(a, b, n);
    const nst = d.states_per_orbital || (d.channels.length > 1 ? 1 : 2);
    const coop = new Float64Array(grid.n);
    const mcohp = new Float64Array(grid.n);
    for (const ch of d.channels) {
      const e = d.orbitals[ch].energy_ev;
      const c1 = gaussSum(grid, e, d.coop[ch][o.pair], o.sigma, nst, o.shift);
      const c2 = gaussSum(grid, e, d.cohp[ch][o.pair], o.sigma, nst, o.shift);
      for (let k = 0; k < grid.n; k++) { coop[k] += c1[k]; mcohp[k] -= c2[k]; }
    }
    let m1 = 0;
    let m2 = 0;
    for (let k = 0; k < grid.n; k++) { m1 = Math.max(m1, Math.abs(coop[k])); m2 = Math.max(m2, Math.abs(mcohp[k])); }
    if (!(m1 > 0)) m1 = 1;
    if (!(m2 > 0)) m2 = 1;
    m1 *= 1.1;
    m2 *= 1.1;
    const y0 = g.t + g.ph / 2;
    const Y1 = (v) => y0 - (v / m1) * (g.ph / 2);
    const Y2 = (v) => y0 - (v / m2) * (g.ph / 2);
    let s = `<defs><clipPath id="coop-clip"><rect x="${g.l}" y="${g.t - 2}" width="${g.pw}" height="${g.ph + 4}"/></clipPath></defs>`;
    const ax = this.xAxis(g, g.t + g.ph);
    s += ax.s;
    s += `<line x1="${g.l}" x2="${g.l}" y1="${g.t}" y2="${g.t + g.ph}" stroke="${COOP_COLOR}" stroke-width="1"/>`;
    s += `<line x1="${g.l + g.pw}" x2="${g.l + g.pw}" y1="${g.t}" y2="${g.t + g.ph}" stroke="${COHP_COLOR}" stroke-width="1"/>`;
    s += `<line x1="${g.l}" x2="${g.l + g.pw}" y1="${y0}" y2="${y0}" stroke="#7E8A95" stroke-width="1"/>`;
    const t1 = niceTicks(0, m1, 2);
    const t2 = niceTicks(0, m2, 2);
    const d1 = Math.max(0, Math.min(3, -Math.floor(Math.log10(t1.step) + 1e-9)));
    const d2 = Math.max(0, Math.min(3, -Math.floor(Math.log10(t2.step) + 1e-9)));
    for (const v of t1.ticks.concat(t1.ticks.filter((x) => x > 0).map((x) => -x))) {
      const y = Y1(v);
      s += `<text x="${g.l - 6}" y="${y + 4}" text-anchor="end" font-size="11.5" fill="${COOP_COLOR}">${esc(fmt(v, d1))}</text>`;
    }
    for (const v of t2.ticks.concat(t2.ticks.filter((x) => x > 0).map((x) => -x))) {
      const y = Y2(v);
      s += `<text x="${g.l + g.pw + 6}" y="${y + 4}" font-size="11.5" fill="${COHP_COLOR}">${esc(fmt(v, d2))}</text>`;
    }
    const path = (ys, Y) => {
      let p = '';
      for (let k = 0; k < grid.n; k++) p += `${k ? 'L' : 'M'}${this.X(grid.x[k], g).toFixed(1)},${Y(ys[k]).toFixed(1)}`;
      return p;
    };
    s += `<g clip-path="url(#coop-clip)"${o.stale ? ' opacity="0.4"' : ''}>`;
    s += `<path d="${path(mcohp, Y2)}" fill="none" stroke="${COHP_COLOR}" stroke-width="1.7" stroke-dasharray="6 3"/>`;
    s += `<path d="${path(coop, Y1)}" fill="none" stroke="${COOP_COLOR}" stroke-width="2"/>`;
    if (typeof d.homo_ev === 'number') {
      const xh = this.X(d.homo_ev - o.shift, g);
      s += `<line x1="${xh}" x2="${xh}" y1="${g.t}" y2="${g.t + g.ph}" stroke="#04813F" stroke-width="1.3" stroke-dasharray="5 4"/>`;
    }
    s += '</g>';
    s += `<text x="${g.l + 6}" y="${g.t + 12}" font-size="11.5" font-weight="700" fill="#3D4A55">${esc(S.dosBonding)} ↑</text>`;
    s += `<text x="${g.l + 6}" y="${g.t + g.ph - 5}" font-size="11.5" font-weight="700" fill="#3D4A55">${esc(S.dosAntibonding)} ↓</text>`;
    // legend in the chart
    const lx = g.l + g.pw - 150;
    s += `<line x1="${lx}" x2="${lx + 18}" y1="${g.t + 9}" y2="${g.t + 9}" stroke="${COOP_COLOR}" stroke-width="2"/><text x="${lx + 22}" y="${g.t + 13}" font-size="11.5" fill="#15202B">${esc(S.dosCoop)}</text>`;
    s += `<line x1="${lx + 70}" x2="${lx + 88}" y1="${g.t + 9}" y2="${g.t + 9}" stroke="${COHP_COLOR}" stroke-width="1.7" stroke-dasharray="6 3"/><text x="${lx + 92}" y="${g.t + 13}" font-size="11.5" fill="#15202B">${esc(S.dosCohp)}</text>`;
    s += this.xLabels(g, ax.tk, ax.dec, g.t + g.ph + 16);
    s += `<text transform="translate(13 ${g.t + g.ph / 2}) rotate(-90)" text-anchor="middle" font-size="11.5" fill="${COOP_COLOR}">${esc(S.dosCoop)}</text>`;
    s += `<text transform="translate(${W - 8} ${g.t + g.ph / 2}) rotate(90)" text-anchor="middle" font-size="11.5" fill="${COHP_COLOR}">${esc(S.dosCohp)} (eV)</text>`;
    s += `<line class="cursor" x1="0" x2="0" y1="${g.t}" y2="${g.t + g.ph}" stroke="#66737F" stroke-width="1" stroke-dasharray="2 3" visibility="hidden"/>`;
    this.coop.setAttribute('viewBox', `0 0 ${W} ${H}`);
    this.coop.setAttribute('width', W);
    this.coop.setAttribute('height', H);
    this.coop.innerHTML = s;
  }

  /** The SVG to export: the DOS chart, with the COOP chart below when it is shown. */
  figureSvg(items) {
    const coop = !this.coopBox.hidden && this.coop.getAttribute('width') ? this.coop : null;
    return composeFigure([this.svg, coop], items || []);
  }

  eAt(svg, clientX) {
    const g = svg === this.coop ? this.gc : this.g;
    if (!g) return null;
    const r = svg.getBoundingClientRect();
    const [a, b] = this.view;
    return a + ((clientX - r.left - g.l) / g.pw) * (b - a);
  }

  bind(svg, isCoop) {
    svg.addEventListener('wheel', (e) => {
      if (!this.view) return;
      e.preventDefault();
      const em = this.eAt(svg, e.clientX);
      const [a, b] = this.view;
      const dy = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
      let f = Math.exp(dy * 0.0018);
      const span = (b - a) * f;
      if (span < 0.5 || span > (this.full[1] - this.full[0]) * 1.3) f = 1;
      this.view = [em - (em - a) * f, em + (b - em) * f];
      this.tip.hidden = true;
      this.render();
    }, { passive: false });
    svg.addEventListener('pointerdown', (e) => {
      if (!this.view || e.button !== 0) return;
      this.drag = { x: e.clientX, view: this.view.slice(), moved: false, svg };
      try { svg.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    });
    svg.addEventListener('pointermove', (e) => {
      const g = isCoop ? this.gc : this.g;
      if (!g) return;
      if (this.drag) {
        const dx = e.clientX - this.drag.x;
        if (Math.abs(dx) > 4) this.drag.moved = true;
        if (this.drag.moved) {
          const [a, b] = this.drag.view;
          const dE = -(dx / g.pw) * (b - a);
          this.view = [a + dE, b + dE];
          svg.classList.add('dragging');
          this.tip.hidden = true;
          this.render();
        }
        return;
      }
      const E = this.eAt(svg, e.clientX);
      const r = svg.getBoundingClientRect();
      const px = e.clientX - r.left;
      if (px < g.l || px > g.l + g.pw) {
        this.hoverOff();
        return;
      }
      this.cursor = E;
      this.moveCursor();
      if (!isCoop) this.showTip(E, e);
    });
    const end = (e) => {
      const dr = this.drag;
      this.drag = null;
      svg.classList.remove('dragging');
      if (dr && !dr.moved && e.type === 'pointerup') {
        const t = document.elementFromPoint(e.clientX, e.clientY);
        if (t && t.classList && t.classList.contains('hit') && this.cb.onSelect) {
          this.cb.onSelect({ channel: t.getAttribute('data-ch'), index: Number(t.getAttribute('data-idx')) });
        }
      }
    };
    svg.addEventListener('pointerup', end);
    svg.addEventListener('pointercancel', end);
    svg.addEventListener('pointerleave', () => { if (!this.drag) this.hoverOff(); });
  }

  hoverOff() {
    if (this.cursor === null) return;
    this.cursor = null;
    this.tip.hidden = true;
    this.moveCursor();
  }

  /** Move the dashed read-out line in both charts without redrawing them. */
  moveCursor() {
    for (const [svg, g] of [[this.svg, this.g], [this.coop, this.gc]]) {
      const c = svg.querySelector('.cursor');
      if (!c || !g) continue;
      if (this.cursor === null) { c.setAttribute('visibility', 'hidden'); continue; }
      const x = this.X(this.cursor, g);
      c.setAttribute('x1', x);
      c.setAttribute('x2', x);
      c.setAttribute('visibility', x >= g.l && x <= g.l + g.pw ? 'visible' : 'hidden');
    }
  }

  showTip(E, e) {
    if (!this.grid || !this.curveData) return;
    const grid = this.grid;
    const k = Math.max(0, Math.min(grid.n - 1, Math.round((E - grid.lo) / grid.de)));
    const d = this.d;
    const tot = this.curveData[0].ys;
    let html = `<div class="num"><b>${esc(fmt(E, 3))} eV</b></div>`;
    if (d.channels.length > 1) {
      html += `<div class="num">${esc(S.dosTotal)} α ${esc(fmt(tot[0][k], 3))}，β ${esc(fmt(tot[1][k], 3))}</div>`;
    } else {
      html += `<div class="num">${esc(S.dosTotal)} ${esc(fmt(tot[0][k], 3))}</div>`;
    }
    html += `<div class="tip-sub">states/eV</div>`;
    // the orbital under the cursor (nearest stick within 3 px)
    const t = e.target;
    if (t && t.classList && t.classList.contains('hit')) {
      const ch = t.getAttribute('data-ch');
      const idx = Number(t.getAttribute('data-idx'));
      const scf = state.results.scf;
      const orb = scf && scf.orbitals[ch] ? scf.orbitals[ch].find((x) => x.index === idx) : null;
      if (orb) html = `<div class="tip-title">${labelHtml(orb.label || `MO ${idx}`)} <span class="tip-sub">(MO ${idx})</span></div><div class="num">${esc(fmt(orb.energy_ev, 4))} eV</div><div class="num tip-sub">${esc(fmt(orb.energy_ha !== undefined ? orb.energy_ha : orb.energy_ev / HA_EV, 6))} Hartree</div>`;
    }
    this.tip.innerHTML = html;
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
}

/** For the self-test: the current DOS data, view settings and chart. */
export function dosDebug() {
  return { get data() { return cache.data; }, view, get chart() { return chart; }, ensureData };
}
