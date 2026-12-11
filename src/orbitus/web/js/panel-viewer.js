// Centre: 3D viewer toolbar, start screen, orbital and vibration overlays.
import { S, t } from './strings.js';
import { h, esc, fmt, labelHtml, safeHtml } from './format.js';
import { state, on, staleReason } from './store.js';
import { ctx, orbView, vibView, clearOrbital, fetchOrbital, stopVibration, exportFile, loadExample } from './actions.js';
import { saveFigure } from './figure.js';
import { openSamplePicker } from './sample-picker.js';

let el = {};

function slider(min, max, step, value, onInput, digits) {
  const input = h('input', { type: 'range', min, max, step, value });
  const val = h('span', { class: 'val', text: fmt(value, digits) });
  input.addEventListener('input', () => {
    val.textContent = fmt(Number(input.value), digits);
    onInput(Number(input.value));
  });
  return { input, val };
}

export function initViewerPanel() {
  const v = ctx.viewer;
  // ---------- toolbar ----------
  const bar = document.getElementById('viewer-toolbar');
  const styles = [['ballstick', S.styleBallStick], ['spacefill', S.styleSpacefill], ['stick', S.styleStick]];
  const seg = h('div', { class: 'seg' });
  const segBtns = styles.map(([id, label]) => {
    const b = h('button', { type: 'button', text: label });
    b.addEventListener('click', () => {
      v.setStyleMode(id);
      segBtns.forEach((x, i) => x.classList.toggle('on', styles[i][0] === id));
    });
    seg.append(b);
    return b;
  });
  segBtns[0].classList.add('on');
  const lblBtn = h('button', { class: 'btn', type: 'button', text: S.labels });
  lblBtn.addEventListener('click', () => {
    const onNow = !lblBtn.classList.contains('on');
    lblBtn.classList.toggle('on', onNow);
    v.setLabels(onNow);
  });
  const axBtn = h('button', { class: 'btn', type: 'button', text: S.axes });
  axBtn.addEventListener('click', () => {
    const onNow = !axBtn.classList.contains('on');
    axBtn.classList.toggle('on', onNow);
    v.setAxes(onNow);
  });
  const resetBtn = h('button', { class: 'btn', type: 'button', text: S.resetView });
  resetBtn.addEventListener('click', () => v.resetView());
  const clrBtn = h('button', { class: 'btn', type: 'button', text: S.clearMeasure });
  clrBtn.addEventListener('click', () => v.clearMeasure());
  const imgBtn = h('button', { class: 'btn', type: 'button', text: S.saveImage });
  imgBtn.addEventListener('click', () => {
    if (!state.structure) return;
    v.v.render();
    saveFigure('viewer3d', v.v.pngURI());
  });
  bar.append(seg, lblBtn, axBtn, resetBtn, h('span', { class: 'spacer' }), clrBtn, imgBtn);

  const hint = document.getElementById('measure-hint');
  hint.textContent = S.measureHint;

  // ---------- start screen ----------
  const start = document.getElementById('start-screen');
  start.innerHTML = '';
  const drop = h('div', { class: 'dropzone', role: 'button', tabindex: '0', text: S.dropHere });
  drop.addEventListener('click', () => document.getElementById('file-input').click());
  drop.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') document.getElementById('file-input').click(); });
  const samples = h('div', { class: 'start-samples' }, h('span', { class: 'lbl', text: S.orChooseSample }));
  const allExamples = state.meta.examples || [];
  for (const ex of allExamples.filter((x) => x.featured)) {
    const b = h('button', { class: 'btn sample-btn', type: 'button', 'data-id': ex.id },
      h('span', { class: 's-formula', html: safeHtml(ex.formula_html || ex.id) }), h('span', { class: 's-label', text: ex.label }));
    b.addEventListener('click', () => loadExample(ex.id));
    samples.append(b);
  }
  const allBtn = h('button', { class: 'btn sample-all', type: 'button', id: 'btn-all-samples', 'aria-haspopup': 'dialog',
    text: t('samplesAll', { n: allExamples.length }) });
  allBtn.addEventListener('click', (e) => {
    e.stopPropagation();   // the click must not reach the "click outside closes" handler
    openSamplePicker();
  });
  samples.append(h('div', { class: 'start-all' }, allBtn));
  const lines = h('ol', { class: 'start-lines' });
  S.startLines.forEach((tx, i) => lines.append(h('li', null, h('span', { class: 'n', text: String(i + 1) }), h('span', { text: tx }))));
  start.append(h('div', { class: 'start-inner' }, h('h1', { text: S.startTitle }), lines, drop, samples));

  // ---------- orbital card ----------
  const oc = document.getElementById('orbital-panel');
  const ocTitle = h('span', { class: 'oc-title' });
  const ocTag = h('span', { class: 'oc-tag' });
  const ocMeta = h('span', { class: 'oc-meta' });
  const legend = h('span', { class: 'oc-legend', html: `<i style="background:#F2C200"></i>${esc(S.positive)} <i style="background:#1F5FD1;margin-left:6px"></i>${esc(S.negative)}` });
  // the minimum (0.005) belongs together with ISO_MIN in engine/orbitals.py: the cube box is made
  // so large that |psi| on its walls stays below it (change both together)
  const iso = slider(0.005, 0.15, 0.005, orbView.iso, (x) => { orbView.iso = x; v.setIso(x, null); }, 3);
  const op = slider(0.2, 1, 0.05, orbView.opacity, (x) => { orbView.opacity = x; v.setIso(null, x); }, 2);
  const ptsSeg = h('div', { class: 'seg', style: 'width:180px' });
  const ptsBtns = [40, 60, 80].map((n) => {
    const b = h('button', { type: 'button', text: String(n) });
    b.addEventListener('click', () => {
      orbView.points = n;
      ptsBtns.forEach((x) => x.classList.toggle('on', x === b));
      fetchOrbital();
    });
    ptsSeg.append(b);
    return b;
  });
  ptsBtns[1].classList.add('on');
  const hideBtn = h('button', { class: 'btn btn-small', type: 'button', text: S.hideOrbital });
  hideBtn.addEventListener('click', clearOrbital);
  const saveBtn = h('button', { class: 'btn btn-small', type: 'button', text: S.saveCube });
  saveBtn.addEventListener('click', () => {
    if (!state.orbital) return;
    exportFile({ what: 'orbital_cube', channel: state.orbital.channel, index: state.orbital.index, points: Math.max(80, orbView.points) });
  });
  const ocStale = h('div', { class: 'oc-stale' });
  oc.append(
    h('div', { class: 'oc-head' }, ocTitle, ocTag, ocMeta),
    h('div', { class: 'oc-grid' },
      h('span', { text: S.isoValue }), iso.input, iso.val,
      h('span', { text: S.opacity }), op.input, op.val,
      h('span', { text: S.gridPoints }), ptsSeg, h('span')),
    ocStale,
    h('div', { class: 'oc-actions' }, legend, h('span', { style: 'flex:1' }), hideBtn, saveBtn));

  // ---------- vibration card ----------
  const vc = document.getElementById('vib-panel');
  const vcTitle = h('span', { class: 'oc-title' });
  const vcMeta = h('span', { class: 'oc-meta' });
  const playBtn = h('button', { class: 'btn btn-small btn-primary', type: 'button' });
  playBtn.addEventListener('click', () => {
    vibView.playing = !vibView.playing;
    v.setVibration({ playing: vibView.playing });
    renderVib(state);
  });
  const amp = slider(0.05, 0.8, 0.05, vibView.amplitude, (x) => { vibView.amplitude = x; v.setVibration({ amplitude: x }); }, 2);
  const spd = slider(0.2, 2, 0.1, vibView.speed, (x) => { vibView.speed = x; v.setVibration({ speed: x }); }, 1);
  const arrChk = h('input', { type: 'checkbox' });
  arrChk.checked = vibView.arrows;
  arrChk.addEventListener('change', () => { vibView.arrows = arrChk.checked; v.setVibration({ arrows: arrChk.checked }); });
  const stopBtn = h('button', { class: 'btn btn-small', type: 'button', text: S.hideVibration });
  stopBtn.addEventListener('click', stopVibration);
  const vxyz = h('button', { class: 'btn btn-small', type: 'button', text: S.saveVibXyz });
  vxyz.addEventListener('click', () => {
    if (state.mode === null) return;
    exportFile({ what: 'vibration_xyz', mode: state.mode, frames: 32, amplitude: vibView.amplitude });
  });
  const vcStale = h('div', { class: 'oc-stale' });
  vc.append(
    h('div', { class: 'oc-head' }, vcTitle, vcMeta),
    h('div', { class: 'oc-grid' },
      h('span', { text: `${S.amplitude} (Å)` }), amp.input, amp.val,
      h('span', { text: S.speed }), spd.input, spd.val),
    h('div', { class: 'oc-actions' }, playBtn, h('label', { class: 'check' }, arrChk, h('span', { text: S.arrows })),
      h('span', { style: 'flex:1' }), stopBtn, vxyz),
    vcStale);

  el = { bar, hint, start, oc, ocTitle, ocTag, ocMeta, ocStale, vc, vcTitle, vcMeta, playBtn, vcStale, saveBtn };
  on(['structure'], renderStart);
  on(['orbital', 'results', 'settings', 'structure'], renderOrbital);
  on(['mode', 'results', 'structure'], renderVib);
  on(['orbital', 'mode', 'structure'], renderHint);
  renderStart(state);
  renderOrbital(state);
  renderVib(state);
  renderHint(state);
}

function renderStart(st) {
  el.start.hidden = !!st.structure;
  el.bar.hidden = !st.structure;
}

function renderHint(st) {
  el.hint.hidden = !st.structure || !!st.orbital || st.mode !== null;
}

function renderOrbital(st) {
  const sel = st.orbital;
  const scf = st.results.scf;
  if (!sel || !scf) {
    el.oc.hidden = true;
    return;
  }
  const orbs = scf.orbitals[sel.channel] || [];
  const o = orbs.find((x) => x.index === sel.index);
  if (!o) {
    el.oc.hidden = true;
    return;
  }
  el.oc.hidden = false;
  const ch = sel.channel === 'alpha' ? ` (${S.alpha})` : sel.channel === 'beta' ? ` (${S.beta})` : '';
  el.ocTitle.innerHTML = `${labelHtml(o.label || `MO ${o.index}`)}<span class="oc-meta" style="font-weight:400">${esc(ch)} MO ${o.index}</span>`;
  const isHomo = scf.homo && scf.homo.channel === sel.channel && scf.homo.index === sel.index;
  const isLumo = scf.lumo && scf.lumo.channel === sel.channel && scf.lumo.index === sel.index;
  el.ocTag.hidden = !(isHomo || isLumo);
  el.ocTag.textContent = isHomo ? S.homo : isLumo ? S.lumo : '';
  el.ocMeta.textContent = `${fmt(o.energy_ev, 4)} eV (${fmt(o.energy_ha, 6)} Hartree)，${S.occupation} ${fmt(o.occ, o.occ % 1 ? 3 : 0)}`;
  const stale = staleReason(scf);
  el.ocStale.textContent = stale === 'settings' ? S.staleSettings : '';
}

function renderVib(st) {
  const vib = st.results.vibration;
  const i = st.mode;
  if (!vib || i === null || !vib.modes[i]) {
    el.vc.hidden = true;
    return;
  }
  const m = vib.modes[i];
  el.vc.hidden = false;
  const freq = m.imaginary ? `${fmt(Math.abs(m.freq_cm), 2)}i` : fmt(m.freq_cm, 2);
  el.vcTitle.innerHTML = `${esc(m.label)} <span style="font-weight:500">${labelHtml(m.irrep || '')}</span>`;
  const act = [];
  if (m.ir_active !== null && m.ir_active !== undefined) act.push(m.ir_active ? S.irActive : S.irInactive);
  if (m.raman_active !== null && m.raman_active !== undefined) act.push(m.raman_active ? S.ramanActive : S.ramanInactive);
  el.vcMeta.textContent = `${freq} cm⁻¹，hν̃ = ${fmt(m.energy_ev, 4)} eV${act.length ? '，' + act.join('，') : ''}`;
  el.playBtn.textContent = vibView.playing ? S.pause : S.play;
  const stale = staleReason(vib);
  el.vcStale.textContent = stale === 'structure' ? S.staleStructure : stale === 'settings' ? S.staleSettings : '';
}
