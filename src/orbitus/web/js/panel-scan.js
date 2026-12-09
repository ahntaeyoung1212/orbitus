// Action ⑤ 「結合長の走査」 (dialog) and tab 「走査」 (energy against bond length).
import { S, t } from './strings.js';
import { h, esc, fmt, safeHtml } from './format.js';
import { api } from './api.js';
import { state, on, touch, jobRunning } from './store.js';
import { runJob, bondLength, showBondLength, fmtDuration, exportFile, sanitizeSettings } from './actions.js';
import { modal, showError } from './ui.js';
import { niceTicks, safeRange } from './plot.js';
import { saveSvgFigure, composeFigure } from './figure.js';

const SVGNS = 'http://www.w3.org/2000/svg';
const COLORS = ['#1F6FD1', '#D1342F', '#1E9E4A', '#8A4FC7', '#B7791F', '#0F8B8D', '#C2185B', '#5D4037'];
const LIVE = '__live__';

const round05 = (x) => Math.round(x / 0.05) * 0.05;

// ---------------- dialog ----------------

// Range last used in this session, per pair of elements (e.g. 'O-O'), so overlaid curves share a grid.
const lastRange = {};
function pairKey(st) {
  return st.atoms.map((a) => String(a.el)).sort().join('-');
}
function rememberedRange(st) {
  const k = pairKey(st);
  if (lastRange[k]) return lastRange[k];
  try {
    const v = JSON.parse(sessionStorage.getItem('qc-scan-range') || '{}')[k];
    if (v && isFinite(v.a) && isFinite(v.b) && isFinite(v.n)) return v;
  } catch (e) { /* storage unavailable */ }
  return null;
}
function rememberRange(st, v) {
  const k = pairKey(st);
  lastRange[k] = { a: v.a, b: v.b, n: v.n };
  try {
    const all = JSON.parse(sessionStorage.getItem('qc-scan-range') || '{}');
    all[k] = lastRange[k];
    sessionStorage.setItem('qc-scan-range', JSON.stringify(all));
  } catch (e) { /* storage unavailable */ }
}

export function openScanDialog() {
  const s = state.structure;
  const r0 = bondLength(s);
  if (r0 === null || jobRunning()) return;
  const last = rememberedRange(s);
  const rMin = h('input', { type: 'number', step: '0.05', min: '0.2', max: '10', value: last ? String(last.a) : fmt(Math.max(0.2, round05(0.6 * r0)), 2) });
  const rMax = h('input', { type: 'number', step: '0.05', min: '0.2', max: '10', value: last ? String(last.b) : fmt(Math.min(10, round05(2.5 * r0)), 2) });
  const nPts = h('input', { type: 'number', step: '1', min: '3', max: '101', value: String(last ? last.n : 21) });
  const est = h('div', { class: 'estimate', text: S.estimating });
  const err = h('div', { class: 'banner banner-bad', hidden: true, text: S.scanBadRange });
  const body = h('div', { class: 'scan-dialog' },
    h('p', { class: 'sub', text: S.scanHelp }),
    h('p', null, h('b', { text: t('scanCurrent', { r: fmt(r0, 4) }) })),
    h('div', { class: 'scan-grid' },
      h('label', null, h('span', { class: 'lbl', text: S.scanMin }), rMin),
      h('label', null, h('span', { class: 'lbl', text: S.scanMax }), rMax),
      h('label', null, h('span', { class: 'lbl', text: S.scanN }), nPts)),
    err, est);
  const read = () => {
    const a = parseFloat(String(rMin.value).replace('−', '-'));
    const b = parseFloat(String(rMax.value).replace('−', '-'));
    const n = parseInt(nPts.value, 10);
    const ok = a >= 0.2 && b <= 10 && a < b && n >= 3 && n <= 101;
    return { a, b, n, ok };
  };
  let estSeq = 0;
  let lastEst = null;
  const updateEst = async () => {
    const v = read();
    err.hidden = v.ok;
    if (!v.ok) return;
    const my = ++estSeq;
    try {
      const e = await api.estimate(sanitizeSettings(Object.assign({}, state.settings)), { scan: { n_points: v.n } });
      if (my !== estSeq) return;
      lastEst = e;
      if (!e.ok) {
        est.className = 'estimate bad';
        est.textContent = e.message || S.unknownError;
        return;
      }
      est.className = 'estimate';
      const sec = e.seconds && typeof e.seconds.scan === 'number' ? fmtDuration(e.seconds.scan) : '–';
      est.innerHTML = `${e.hint ? `${esc(e.hint)}<br>` : ''}<b>${esc(t('scanEstimate', { n: v.n, time: sec }))}</b>`;
      if (e.cost && e.cost.scan === 'heavy') est.className = 'estimate heavy';
    } catch (ex) {
      if (my !== estSeq) return;
      est.className = 'estimate bad';
      est.textContent = ex.message;
    }
  };
  for (const inp of [rMin, rMax, nPts]) inp.addEventListener('input', updateEst);
  updateEst();
  const m = modal({
    title: S.scanTitle,
    body,
    buttons: [
      { label: S.cancel, value: null },
      {
        label: S.scanRun,
        kind: 'primary',
        onClick: (close) => {
          const v = read();
          if (!v.ok) { err.hidden = false; return; }
          if (lastEst && lastEst.ok === false) return;
          close(true);
          rememberRange(s, v);
          runJob('scan', { r_min: v.a, r_max: v.b, n_points: v.n }, { confirmed: true });
        },
      },
    ],
  });
  return m;
}

// ---------------- tab ----------------

const view = { axis: 'abs', active: null };
let el = {};
let chart = null;

export function initScan() {
  const page = document.getElementById('page-scan');
  const empty = h('div', { class: 'empty-state', text: S.scanEmpty });
  const axisSeg = h('div', { class: 'seg seg-small' });
  const axBtns = [['abs', S.scanAxisAbs], ['min0', S.scanAxisMin0]].map(([v, l]) => {
    const b = h('button', { type: 'button', text: l });
    b.addEventListener('click', () => { view.axis = v; render(state); });
    axisSeg.append(b);
    return [v, b];
  });
  const bCsv = h('button', { class: 'btn btn-small', type: 'button', text: S.saveCsv });
  const bFig = h('button', { class: 'btn btn-small', type: 'button', text: S.saveFigure });
  const bClr = h('button', { class: 'btn btn-small btn-ghost leg-clear', type: 'button', text: S.scanClearAll });
  bCsv.addEventListener('click', () => exportFile({ what: 'scan_csv' }));
  bFig.addEventListener('click', () => saveSvgFigure(scanFigure(), 'scan', { drop: '.hit' }));
  bClr.addEventListener('click', () => clearScans(null));
  const tools = h('div', { class: 'ctl-row ctl-nowrap' }, axisSeg, h('span', { class: 'spacer' }), bCsv, bFig);
  const legend = h('div', { class: 'scan-legend' });
  const box = h('div', { class: 'diagram-box scan-box' });
  const showing = h('div', { class: 'scan-showing', hidden: true });
  const hint = h('div', { class: 'hint dos-hint', text: S.scanHint });
  const fit = h('div', { class: 'card scan-fit', hidden: true });
  const content = h('div', { class: 'dos-content' }, tools, legend, box, showing, hint, fit);
  page.append(empty, content);
  el = { empty, content, axBtns, legend, box, showing, fit, bClr, bCsv, bFig };
  chart = new ScanChart(box, (r) => showBondLength(r));
  on(['results', 'structure', 'job', 'scanLive', 'tab'], render);
  on(['scanView'], renderShowing);
  render(state);
}

async function clearScans(id) {
  try {
    const r = await api.clearScans(id);
    state.results.scans = r.scans || [];
    if (view.active && !state.results.scans.some((x) => x.id === view.active)) view.active = null;
    touch('results');
  } catch (e) {
    showError(e);
  }
}

function series(st) {
  const out = (st.results.scans || []).map((sc, k) => ({
    id: sc.id, label: sc.label || sc.id, points: sc.points || [], minimum: sc.minimum, fit: sc.fit, scan: sc, color: COLORS[k % COLORS.length],
  }));
  const j = st.job;
  if (j && j.kind === 'scan' && j.status === 'running') {
    out.push({ id: LIVE, label: S.scanRunning, points: j.scanPoints.slice(), live: true, color: COLORS[out.length % COLORS.length] });
  }
  return out;
}

function render(st) {
  if (!el.content) return;
  const ser = series(st);
  el.empty.hidden = ser.length > 0;
  el.content.hidden = !ser.length;
  for (const [v, b] of el.axBtns) b.classList.toggle('on', view.axis === v);
  if (!ser.length) return;
  const busy = jobRunning();
  el.bClr.disabled = busy || !(st.results.scans || []).length;
  el.bCsv.disabled = !(st.results.scans || []).length;
  // active series for the numbers: chosen one, else the newest finished
  const done = ser.filter((x) => !x.live);
  let act = done.find((x) => x.id === view.active) || done[done.length - 1] || null;
  // legend
  el.legend.innerHTML = '';
  for (const x of ser) {
    const name = h('button', { type: 'button', class: `leg${act && act.id === x.id ? ' active' : ''}`, html: `<i style="background:${x.color}"></i><span>${esc(x.label)}</span>` });
    name.addEventListener('click', () => { if (!x.live) { view.active = x.id; render(state); } });
    const item = h('span', { class: 'leg-item' }, name);
    if (!x.live) {
      const del = h('button', { type: 'button', class: 'leg-del', title: S.scanRemove, 'aria-label': S.scanRemove, text: '×' });
      del.disabled = busy;
      del.addEventListener('click', () => clearScans(x.id));
      item.append(del);
    }
    el.legend.append(item);
  }
  el.legend.append(el.bClr);
  chart.setData(ser, { axis: view.axis, active: act ? act.id : null, rCurrent: bondLength(st.structure), shown: st.scanView });
  renderFit(act);
  renderShowing(st);
}

function renderFit(act) {
  if (!act) {
    el.fit.hidden = true;
    return;
  }
  const f = act.fit || {};
  let html = `<h3><span><i class="sw" style="background:${act.color}"></i>${esc(S.scanFitTitle)}: ${esc(act.label)}</span></h3>`;
  if (f.ok) {
    const kv = [
      [S.scanRe, `<b class="num">${esc(fmt(f.r_e, 4))} Å</b>`],
      [S.scanEmin, `<span class="num">${esc(fmt(f.e_min_ev, 6))} eV</span> <span class="sub num">${esc(fmt(f.e_min_ha, 8))} Hartree</span>`],
      [S.scanK, `<span class="num">${esc(fmt(f.k_ev_per_A2, 2))} eV/Å²</span>`],
      [S.scanFreq, `<span class="num">${esc(fmt(f.freq_cm, 0))} cm⁻¹</span>`],
    ];
    html += `<div class="kv">${kv.map(([k, v]) => `<div class="k">${safeHtml(k)}</div><div class="v">${v}</div>`).join('')}</div>`;
  }
  if (act.minimum) {
    html += `<div class="sub" style="margin-top:4px">${esc(S.scanLowest)}: R = <span class="num">${esc(fmt(act.minimum.r, 3))} Å</span>，E = <span class="num">${esc(fmt(act.minimum.e_tot_ev, 6))} eV</span></div>`;
  }
  if (f.note) html += `<div class="banner ${f.ok ? 'banner-info' : 'banner-warn'}" style="margin-top:6px">${esc(f.note)}</div>`;
  if (act.points.some((p) => p.converged === false)) html += `<div class="sub" style="margin-top:4px">${esc(S.scanNotConverged)}</div>`;
  el.fit.innerHTML = html;
  el.fit.hidden = false;
}

function renderShowing(st) {
  if (!el.showing) return;
  const r = st.scanView;
  if (r === null || r === undefined || jobRunning()) {
    el.showing.hidden = true;
  } else {
    el.showing.hidden = false;
    el.showing.innerHTML = '';
    const back = h('button', { class: 'btn btn-small', type: 'button', text: S.scanBackToStructure });
    back.addEventListener('click', () => showBondLength(null));
    el.showing.append(h('span', { text: t('scanShowing', { r: fmt(r, 3) }) }), back);
  }
  if (chart) chart.setShown(r);
}

// ---------------- chart ----------------

class ScanChart {
  constructor(box, onPick) {
    this.box = box;
    this.onPick = onPick;
    this.svg = document.createElementNS(SVGNS, 'svg');
    this.svg.setAttribute('class', 'dos-svg');
    box.append(this.svg);
    this.ser = [];
    this.o = {};
    if (typeof ResizeObserver !== 'undefined') new ResizeObserver(() => this.render()).observe(box);
    else window.addEventListener('resize', () => this.render());
    this.svg.addEventListener('click', (e) => {
      const tg = e.target;
      if (tg && tg.classList && tg.classList.contains('hit') && this.onPick) this.onPick(Number(tg.getAttribute('data-r')));
    });
  }

  setData(ser, o) {
    this.ser = ser;
    this.o = o;
    this.render();
  }

  setShown(r) {
    this.o.shown = r;
    this.render();
  }

  render() {
    const W = Math.max(280, this.box.clientWidth);
    const H = Math.max(200, this.box.clientHeight);
    if (!this.box.clientWidth) return;
    const g = { l: 70, r: 14, t: 14, b: 44 };
    const pw = W - g.l - g.r;
    const ph = H - g.t - g.b;
    const rel = this.o.axis === 'min0';
    const ys = (x) => {
      const good = x.points.filter((p) => p.converged !== false);
      const base = rel ? (good.length ? Math.min(...good.map((p) => p.e_tot_ev)) : 0) : 0;
      return x.points.map((p) => ({ r: p.r, e: p.e_tot_ev - base, conv: p.converged !== false, p }));
    };
    const data = this.ser.map((x) => ({ x, pts: ys(x) }));
    let r0 = Infinity;
    let r1 = -Infinity;
    let e0 = Infinity;
    let e1 = -Infinity;
    for (const { pts } of data) {
      for (const p of pts) {
        if (!isFinite(p.r) || !isFinite(p.e)) continue;
        r0 = Math.min(r0, p.r);
        r1 = Math.max(r1, p.r);
        e0 = Math.min(e0, p.e);
        e1 = Math.max(e1, p.e);
      }
    }
    const rc = this.o.rCurrent;
    if (typeof rc === 'number') { r0 = Math.min(r0, rc); r1 = Math.max(r1, rc); }
    // no point yet / one point / all equal (e.g. 「各曲線の最小を 0」 with one point): finite window
    [r0, r1] = safeRange(r0, r1, 0.1, [0.5, 2.5]);
    [e0, e1] = safeRange(e0, e1, 1, [0, 1]);
    const rp = (r1 - r0) * 0.04;
    const ep = (e1 - e0) * 0.08;
    r0 -= rp; r1 += rp; e0 -= ep; e1 += ep;
    const X = (r) => g.l + ((r - r0) / (r1 - r0)) * pw;
    const Y = (e) => g.t + (1 - (e - e0) / (e1 - e0)) * ph;
    const xt = niceTicks(r0, r1, Math.max(3, Math.round(pw / 70)));
    const yt = niceTicks(e0, e1, Math.max(3, Math.round(ph / 50)));
    const xd = Math.max(0, Math.min(3, -Math.floor(Math.log10(xt.step) + 1e-9)));
    const yd = Math.max(0, Math.min(4, -Math.floor(Math.log10(yt.step) + 1e-9)));
    let s = `<defs><clipPath id="scan-clip"><rect x="${g.l}" y="${g.t - 6}" width="${pw}" height="${ph + 12}"/></clipPath></defs>`;
    for (const v of xt.ticks) {
      const x = X(v);
      s += `<line x1="${x}" x2="${x}" y1="${g.t}" y2="${g.t + ph}" stroke="#EEF1F3"/>`;
      s += `<line x1="${x}" x2="${x}" y1="${g.t + ph}" y2="${g.t + ph + 4}" stroke="#7E8A95"/>`;
      s += `<text x="${x}" y="${g.t + ph + 17}" text-anchor="middle" font-size="12.5" fill="#3D4A55">${esc(fmt(v, xd))}</text>`;
    }
    for (const v of yt.ticks) {
      const y = Y(v);
      s += `<line x1="${g.l}" x2="${g.l + pw}" y1="${y}" y2="${y}" stroke="#EEF1F3"/>`;
      s += `<line x1="${g.l - 4}" x2="${g.l}" y1="${y}" y2="${y}" stroke="#7E8A95"/>`;
      s += `<text x="${g.l - 7}" y="${y + 4.3}" text-anchor="end" font-size="12" fill="#3D4A55">${esc(fmt(v, yd))}</text>`;
    }
    s += `<line x1="${g.l}" x2="${g.l}" y1="${g.t}" y2="${g.t + ph}" stroke="#7E8A95"/>`;
    s += `<line x1="${g.l}" x2="${g.l + pw}" y1="${g.t + ph}" y2="${g.t + ph}" stroke="#7E8A95"/>`;
    s += `<text x="${g.l + pw / 2}" y="${H - 8}" text-anchor="middle" font-size="12.5" fill="#66737F">${esc(S.scanAxisX)}</text>`;
    s += `<text transform="translate(14 ${g.t + ph / 2}) rotate(-90)" text-anchor="middle" font-size="12.5" fill="#66737F">${esc(rel ? S.scanAxisYRel : S.scanAxisYAbs)}</text>`;
    s += `<g clip-path="url(#scan-clip)">`;
    if (typeof rc === 'number') {
      const x = X(rc);
      s += `<line x1="${x}" x2="${x}" y1="${g.t}" y2="${g.t + ph}" stroke="#04813F" stroke-width="1.3" stroke-dasharray="5 4"/>`;
      s += `<text x="${x + 4}" y="${g.t + 12}" font-size="11.5" font-weight="700" fill="#04813F">${esc(S.scanCurrentMarker)}</text>`;
    }
    const shown = this.o.shown;
    if (typeof shown === 'number') {
      const x = X(shown);
      s += `<line x1="${x}" x2="${x}" y1="${g.t}" y2="${g.t + ph}" stroke="#06A654" stroke-width="2" stroke-opacity="0.5"/>`;
    }
    for (const { x, pts } of data) {
      const good = pts.filter((p) => p.conv);
      const act = this.o.active === x.id;
      if (good.length > 1) {
        s += `<path d="${good.map((p, k) => `${k ? 'L' : 'M'}${X(p.r).toFixed(1)},${Y(p.e).toFixed(1)}`).join('')}" fill="none" stroke="${x.color}" stroke-width="${act ? 2.4 : 1.6}"${x.live ? ' stroke-dasharray="4 3"' : ''}/>`;
      }
      for (const p of pts) {
        const cx = X(p.r).toFixed(1);
        const cy = Y(p.e).toFixed(1);
        s += p.conv
          ? `<circle cx="${cx}" cy="${cy}" r="${act ? 4 : 3.2}" fill="${x.color}"/>`
          : `<circle cx="${cx}" cy="${cy}" r="${act ? 4 : 3.4}" fill="#ffffff" stroke="${x.color}" stroke-width="1.6"/>`;
        s += `<circle class="hit" cx="${cx}" cy="${cy}" r="8" fill="transparent" data-r="${p.r}" style="cursor:pointer"><title>R = ${esc(fmt(p.r, 3))} Å，E = ${esc(fmt(p.p.e_tot_ev, 6))} eV</title></circle>`;
      }
      if (x.minimum && !x.live) {
        const mp = pts.find((p) => Math.abs(p.r - x.minimum.r) < 1e-9);
        if (mp) {
          s += `<circle cx="${X(mp.r).toFixed(1)}" cy="${Y(mp.e).toFixed(1)}" r="8" fill="none" stroke="${x.color}" stroke-width="2"/>`;
          if (act) s += `<text x="${X(mp.r).toFixed(1)}" y="${(Y(mp.e) + 22).toFixed(1)}" text-anchor="middle" font-size="11.5" font-weight="700" fill="${x.color}">${esc(S.scanLowest)}</text>`;
        }
      }
      if (act && x.fit && x.fit.ok && typeof x.fit.r_e === 'number') {
        const base = rel ? (good.length ? Math.min(...x.points.filter((p) => p.converged !== false).map((p) => p.e_tot_ev)) : 0) : 0;
        const fx = X(x.fit.r_e);
        const fy = Y(x.fit.e_min_ev - base);
        s += `<path d="M${fx - 6},${fy} L${fx},${fy - 6} L${fx + 6},${fy} L${fx},${fy + 6} Z" fill="#ffffff" stroke="${x.color}" stroke-width="1.8"/>`;
      }
    }
    s += '</g>';
    this.svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    this.svg.setAttribute('width', W);
    this.svg.setAttribute('height', H);
    this.svg.innerHTML = s;
  }
}

/** For the self-test. */
/** Off-screen SVG of the scan chart with one legend entry per curve (tells overlaid curves apart). */
export function scanFigure() {
  const items = (chart.ser || []).map((x) => ({ label: x.label, color: x.color, marker: true, dash: x.live ? '4 3' : '' }));
  return composeFigure([chart.svg], items);
}

export function scanDebug() {
  return { get chart() { return chart; }, view };
}
