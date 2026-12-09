// Left panel: 計算設定, estimate hint, the four actions, running job card.
import { S, t } from './strings.js';
import { h, esc, fmt, fmtTime, multName, HA_EV } from './format.js';
import { state, on, jobRunning, set } from './store.js';
import { updateSettings, runJob, cancelJob, reapplySymmetry, fmtDuration, isCorrelated, bondLength } from './actions.js';
import { openScanDialog } from './panel-scan.js';
import { linePlot } from './plot.js';
import { openModDialog } from './modiagram.js';

let el = {};

function stepper(onStep, onInput) {
  const input = h('input', { type: 'number', step: '1', inputmode: 'numeric' });
  const minus = h('button', { type: 'button', text: '−', 'aria-label': '−1' });
  const plus = h('button', { type: 'button', text: '+', 'aria-label': '+1' });
  minus.addEventListener('click', () => onStep(-1));
  plus.addEventListener('click', () => onStep(1));
  input.addEventListener('change', () => onInput(input.value));
  return { box: h('div', { class: 'stepper' }, minus, input, plus), input };
}

function intOr(v, d) {
  const n = parseInt(v, 10);
  return Number.isFinite(n) ? n : d;
}

export function initLeft() {
  const root = document.getElementById('left');
  const meta = state.meta;

  // theory: two labelled rows (平均場 | 電子相関) of segmented buttons
  const theories = Array.isArray(meta.theories) && meta.theories.length ? meta.theories
    : [{ id: 'hf', label: 'HF', group: S.theoryGroupMean }, { id: 'dft', label: 'DFT', group: S.theoryGroupMean }];
  const theoryBtns = {};
  const groupRows = [];
  const byGroup = new Map();
  for (const th of theories) {
    const g = th.group || '';
    if (!byGroup.has(g)) byGroup.set(g, []);
    byGroup.get(g).push(th);
  }
  for (const [g, list] of byGroup) {
    const seg = h('div', { class: 'seg' });
    for (const th of list) {
      const b = h('button', { type: 'button', text: th.label, 'data-theory': th.id });
      b.title = (S.theoryTitles && S.theoryTitles[th.id]) || th.label;
      b.addEventListener('click', () => updateSettings({ theory: th.id }));
      theoryBtns[th.id] = b;
      seg.append(b);
    }
    groupRows.push(h('div', { class: 'theory-row' }, h('span', { class: 'theory-group', text: g }), seg));
  }
  const theoryNote = h('div', { class: 'note' });
  const theory = h('div', { class: 'field' }, h('div', { class: 'lbl', text: S.theory }), h('div', { class: 'theory-rows' }, groupRows), theoryNote);

  // functional
  const xcSel = h('select');
  for (const f of meta.functionals || []) {
    const off = f.available === false;
    xcSel.append(h('option', { value: f.id, text: off ? `${f.label} ${S.xcUnavailable}` : f.label, disabled: off }));
  }
  xcSel.addEventListener('change', () => {
    const f = (meta.functionals || []).find((x) => x.id === xcSel.value);
    if (f && f.available === false) { xcSel.value = state.settings.xc; return; }
    updateSettings({ xc: xcSel.value });
  });
  const xcNote = h('div', { class: 'note' });
  const xcField = h('div', { class: 'field' }, h('label', { text: S.functional }), xcSel, xcNote);

  // basis (grouped)
  const bSel = h('select');
  const groups = new Map();
  for (const b of meta.basis_sets || []) {
    const g = b.group || '';
    if (!groups.has(g)) {
      const og = g ? h('optgroup', { label: g }) : bSel;
      groups.set(g, og);
      if (g) bSel.append(og);
    }
    groups.get(g).append(h('option', { value: b.id, text: b.label }));
  }
  bSel.addEventListener('change', () => updateSettings({ basis: bSel.value }));
  const bNote = h('div', { class: 'note' });
  const basis = h('div', { class: 'field' }, h('label', { text: S.basis }), bSel, bNote);

  // charge / spin
  const ch = stepper(
    (d) => updateSettings({ charge: (state.settings.charge | 0) + d }),
    (v) => updateSettings({ charge: intOr(v, 0) }),
  );
  const sp = stepper(
    (d) => updateSettings({ spin: Math.max(0, (state.settings.spin | 0) + d) }),
    (v) => updateSettings({ spin: Math.max(0, intOr(v, 0)) }),
  );
  sp.input.min = '0';
  const spinInfo = h('div', { class: 'spininfo' });
  const chargeSpin = h('div', { class: 'field' },
    h('div', { class: 'row2' },
      h('div', null, h('div', { class: 'lbl', text: S.charge }), ch.box),
      h('div', null, h('div', { class: 'lbl', text: S.spin }), sp.box)),
    spinInfo);

  // advanced
  const mSel = h('select');
  for (const m of meta.methods || []) mSel.append(h('option', { value: m.id, text: m.label }));
  mSel.addEventListener('change', () => updateSettings({ method: mSel.value }));
  const symChk = h('input', { type: 'checkbox' });
  symChk.addEventListener('change', () => {
    state.symmetrize = symChk.checked;
    reapplySymmetry();
  });
  const tolIn = h('input', { type: 'number', step: '0.01', min: '0.001', max: '1' });
  const tolBtn = h('button', { class: 'btn btn-small', type: 'button', text: S.applyStructure });
  const applyTol = () => {
    const v = parseFloat(tolIn.value);
    if (!(v > 0)) { tolIn.value = state.tolerance; return; }
    state.tolerance = v;
    reapplySymmetry();
  };
  tolBtn.addEventListener('click', applyTol);
  tolIn.addEventListener('keydown', (e) => { if (e.key === 'Enter') applyTol(); });
  const adv = h('details', { class: 'adv' },
    h('summary', { text: S.advanced }),
    h('div', { class: 'field' }, h('label', { text: S.method }), mSel),
    h('div', { class: 'field' },
      h('label', { class: 'check' }, symChk, h('span', { text: S.symmetrize })),
      h('div', { class: 'lbl', style: 'margin-top:8px', text: S.tolerance }),
      h('div', { class: 'tol-row' }, tolIn, tolBtn),
      h('div', { class: 'note', text: S.symHelp })));

  const est = h('div', { class: 'estimate' });

  // actions
  const mk = (n, kind, title, desc) => {
    const b = h('button', { class: 'action', type: 'button' },
      h('span', { class: 'a-num', text: n }), h('span', { class: 'a-title', text: title }), h('span', { class: 'a-desc', text: desc }));
    b.addEventListener('click', () => {
      if (kind === 'modiagram') openModDialog();
      else if (kind === 'scan') openScanDialog();
      else runJob(kind);
    });
    return b;
  };
  const actScf = mk('1', 'scf', S.actScf, S.actScfDesc);
  const actOpt = mk('2', 'optimize', S.actOpt, S.actOptDesc);
  const actVib = mk('3', 'vibration', S.actVib, S.actVibDesc);
  const actMod = mk('4', 'modiagram', S.actMod, S.actModDesc);
  const actScan = mk('5', 'scan', S.actScan, S.actScanDesc);

  // job card
  const jcKind = h('span', { class: 'jc-kind' });
  const jcTime = h('span', { class: 'jc-time' });
  const jcStage = h('div', { class: 'jc-stage' });
  const jcProg = h('div', { class: 'progress' }, h('div'));
  const jcPlotTitle = h('div', { class: 'jc-plot-title' });
  const jcPlot = h('div', { class: 'jc-plot' });
  const jcStop = h('button', { class: 'btn btn-small btn-danger', type: 'button', text: S.stop });
  jcStop.addEventListener('click', cancelJob);
  const jobcard = h('div', { class: 'jobcard', hidden: true },
    h('div', { class: 'jc-head' }, h('div', null, h('span', { class: 'pulse' }), jcKind), jcStop),
    h('div', { class: 'jc-head' }, jcStage, jcTime),
    jcProg, jcPlotTitle, jcPlot);

  root.append(
    h('div', { class: 'sec-title', text: S.settingsTitle }),
    theory, xcField, basis, chargeSpin, adv, est, jobcard,
    h('div', { class: 'sec-title', text: S.actionsTitle }),
    h('div', { class: 'actions' }, actScf, actOpt, actVib, actMod, actScan),
  );
  el = { theoryBtns, theoryNote, theories, actScan, xcSel, xcNote, xcField, bSel, bNote, ch, sp, spinInfo, mSel, symChk, tolIn, est,
    actScf, actOpt, actVib, actMod, jobcard, jcKind, jcTime, jcStage, jcProg, jcPlotTitle, jcPlot, jcStop };

  on(['settings', 'structure', 'meta', 'estimate'], renderSettings);
  on(['estimate', 'estimatePending', 'structure', 'settings'], renderEstimate);
  on(['estimate', 'structure', 'settings', 'job', 'results'], renderActions);
  on(['job'], renderJob);
  setInterval(tickJob, 500);
  renderSettings(state);
  renderEstimate(state);
  renderActions(state);
  renderJob(state);
}

function renderSettings(st) {
  const s = st.settings;
  if (!s) return;
  const meta = st.meta;
  for (const id of Object.keys(el.theoryBtns)) el.theoryBtns[id].classList.toggle('on', s.theory === id);
  const th = el.theories.find((x) => x.id === s.theory);
  const tnote = [th && th.note ? th.note : '', isCorrelated(s.theory) ? S.corrRefNote : ''].filter(Boolean).join(' ');
  el.theoryNote.textContent = tnote;
  el.theoryNote.hidden = !tnote;
  el.xcField.hidden = s.theory !== 'dft';
  el.xcSel.value = s.xc;
  const f = (meta.functionals || []).find((x) => x.id === s.xc);
  el.xcNote.textContent = f && f.note ? f.note : '';
  el.bSel.value = s.basis;
  const b = (meta.basis_sets || []).find((x) => x.id === s.basis);
  el.bNote.textContent = b && b.note ? b.note : '';
  if (document.activeElement !== el.ch.input) el.ch.input.value = s.charge;
  if (document.activeElement !== el.sp.input) el.sp.input.value = s.spin;
  el.mSel.value = s.method;
  el.symChk.checked = st.symmetrize;
  if (document.activeElement !== el.tolIn) el.tolIn.value = st.tolerance;
  // spin info
  const m = (s.spin | 0) + 1;
  let html = `${esc(S.spinHelp)}<br><b>${esc(t('multiplicity', { m, name: multName(m) }))}</b>`;
  // always from the current structure and charge (an estimate may still belong to the previous molecule)
  const N = st.structure && typeof st.structure.n_electrons === 'number' ? st.structure.n_electrons - (s.charge | 0)
    : st.estimate && typeof st.estimate.n_electrons === 'number' ? st.estimate.n_electrons : null;
  if (N !== null && (N - s.spin) % 2 === 0 && s.spin <= N) {
    html += `，${esc(t('spinCounts', { a: (N + s.spin) / 2, b: (N - s.spin) / 2 }))}`;
  }
  el.spinInfo.innerHTML = html;
}

function renderEstimate(st) {
  const e = st.estimate;
  el.est.classList.remove('bad');
  if (!st.structure) {
    el.est.textContent = S.needMolecule;
    return;
  }
  if (!e) {
    el.est.textContent = S.estimating;
    return;
  }
  if (!e.ok) {
    el.est.classList.add('bad');
    el.est.textContent = e.message || S.unknownError;
    return;
  }
  // Line 1: the backend's one-sentence hint (basis size + qualitative), used as given.
  // Line 2: the per-action seconds.  Neither repeats the other.
  let first = e.hint ? String(e.hint).trim() : (typeof e.nao === 'number' ? t('nao', { n: e.nao }) : '');
  if (first && !/[．。.!！?？]$/.test(first)) first += '．';
  let html = first ? `<div class="est-hint">${esc(first)}</div>` : '';
  const sec = e.seconds || {};
  const items = [['①', 'scf'], ['②', 'optimize'], ['③', 'vibration']]
    .filter(([, k]) => typeof sec[k] === 'number' && !blockReason(k, st, true))
    .map(([n, k]) => `<span class="est-t${e.cost && e.cost[k] === 'heavy' ? ' heavy' : ''}">${n} ${esc(fmtDuration(sec[k]))}</span>`);
  const pending = st.estimatePending ? ` <span class="sub">(${esc(S.estimating)})</span>` : '';
  if (items.length) html += `<div class="est-times"><span class="est-lab">${esc(S.estTimes)}</span> ${items.join('<span class="est-sep">，</span>')}${pending}</div>`;
  else html += pending;
  el.est.innerHTML = html;
}

/** Why an action cannot run right now ('' = it can). */
export function blockReason(kind, st, ignoreJob) {
  if (!st.structure) return S.needMolecule;
  if (!ignoreJob && jobRunning()) return S.jobRunning;
  if (!ignoreJob && st.estimate && st.estimate.ok === false) return st.estimate.message || S.unknownError;
  const single = st.structure.natoms === 1;
  const s = st.settings;
  if (kind === 'optimize' && single) return S.singleAtomOpt;
  if (kind === 'vibration') {
    if (single) return S.singleAtomVib;
    if (isCorrelated(s.theory)) return S.vibMeanFieldOnly;
    if (s.method === 'rohf') return S.rohfVib;
  }
  if (kind === 'scan' && bondLength(st.structure) === null) return S.scanNeedsDiatomic;
  if (kind === 'modiagram') {
    if (single) return S.singleAtomMod;
    const unrestricted = s.method === 'unrestricted' || (s.method === 'auto' && (s.spin | 0) !== 0);
    if (unrestricted) return S.modRestrictedOnly;
  }
  return '';
}

function renderActions(st) {
  const pairs = [[el.actScf, 'scf'], [el.actOpt, 'optimize'], [el.actVib, 'vibration'], [el.actMod, 'modiagram'], [el.actScan, 'scan']];
  for (const [b, kind] of pairs) {
    const why = blockReason(kind, st);
    b.disabled = !!why;
    b.title = why;
    const R = st.results;
    const done = kind === 'scf' ? R.scf : kind === 'optimize' ? R.optimize : kind === 'vibration' ? R.vibration
      : kind === 'modiagram' ? R.modiagram : (R.scans && R.scans.length);
    b.classList.toggle('done', !!done);
  }
}

function renderJob(st) {
  const j = st.job;
  const running = j && j.status === 'running';
  el.jobcard.hidden = !running;
  el.est.hidden = !!running; // the job card takes the place of the estimate hint
  if (!running) return;
  el.jcKind.textContent = S.kindNames[j.kind] || j.kind;
  el.jcStage.textContent = j.cancelling ? S.stopping : j.stage || '…';
  el.jcStop.disabled = !!j.cancelling;
  if (j.progress && typeof j.progress.fraction === 'number') {
    el.jcProg.classList.remove('indet');
    el.jcProg.firstChild.style.width = `${Math.round(j.progress.fraction * 100)}%`;
    if (j.progress.text && j.kind !== 'scan') el.jcStage.textContent = `${j.stage || ''} ${j.progress.text}`.trim();
  } else {
    el.jcProg.classList.add('indet');
  }
  let pts;
  if (j.kind === 'scan') {
    el.jcPlotTitle.textContent = S.plotScan;
    pts = j.scanPoints.map((p) => ({ x: p.r, y: p.e_tot_ev }));
  } else if (j.kind === 'optimize' && j.geomSteps.length) {
    el.jcPlotTitle.textContent = S.plotOpt;
    pts = j.geomSteps.map((g) => ({ x: g.step, y: g.energy_ev !== undefined ? g.energy_ev : g.energy_ha * HA_EV }));
  } else if (j.ccIters.length) {
    el.jcPlotTitle.textContent = S.plotCc;
    pts = j.ccIters.map((c) => ({ x: c.cycle, y: c.e * HA_EV }));
  } else {
    el.jcPlotTitle.textContent = S.plotScf;
    pts = j.scfIters.map((c) => ({ x: c.cycle, y: c.e * HA_EV }));
  }
  el.jcPlotTitle.hidden = !pts.length;
  el.jcPlot.innerHTML = pts.length ? linePlot(pts, { width: 270, height: 104, highlight: pts.length - 1 }) : '';
  tickJob();
}

function tickJob() {
  const j = state.job;
  if (!j || j.status !== 'running') return;
  const el2 = el.jcTime;
  const s = (j.elapsed || 0) + (Date.now() - (j.polledAt || Date.now())) / 1000;
  el2.textContent = t('elapsed', { t: fmtTime(s) });
}

