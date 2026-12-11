// Application actions: everything that talks to the backend or changes shared state.
import { api } from './api.js';
import { S, t } from './strings.js';
import { state, set, touch, jobRunning, mark } from './store.js';
import { addLog, toast, showError, confirmDialog } from './ui.js';
import { debounce } from './format.js';
import { alignTrajectory } from './geom.js';

export const ctx = { viewer: null, onModResult: null };

// ---------------- structure ----------------

function xyzFromAtoms(atoms, title) {
  const lines = [String(atoms.length), title || ''];
  for (const a of atoms) lines.push(`${a.el} ${Number(a.x).toFixed(8)} ${Number(a.y).toFixed(8)} ${Number(a.z).toFixed(8)}`);
  return lines.join('\n') + '\n';
}

let structureBusy = false;

export async function loadStructure(body, opts) {
  opts = opts || {};
  if (jobRunning()) {
    toast(S.jobRunning, { kind: 'error' });
    return false;
  }
  if (structureBusy) return false;
  structureBusy = true;
  setSpinner(S.loading);
  try {
    const req = Object.assign({ symmetrize: state.symmetrize, tolerance: state.tolerance }, body);
    mark('structure_request');
    const s = await api.postStructure(req);
    mark('structure_answered');
    applyNewStructure(s, { resetSettings: !opts.keepSettings, keepResults: false });
    addLog('info', `構造を読み込みました: ${s.name} (${s.formula}，点群 ${s.point_group ? s.point_group.schoenflies : '?'}，revision ${s.revision})`);
    if (s.warnings && s.warnings.length) for (const w of s.warnings) { addLog('warn', w); toast(w); }
    return true;
  } catch (e) {
    showError(e, S.fileReadError);
    return false;
  } finally {
    structureBusy = false;
    setSpinner(null);
  }
}

export function loadFile(file) {
  if (!file) return;
  if (!/\.(xyz|sdf|mol)$/i.test(file.name)) {
    toast(S.unsupportedFile, { kind: 'error' });
    return;
  }
  const r = new FileReader();
  r.onload = () => loadStructure({ text: String(r.result), filename: file.name });
  r.onerror = () => toast(S.fileReadError, { kind: 'error' });
  r.readAsText(file);
}

export function loadExample(id) {
  return loadStructure({ example: id });
}

/** Re-post the current structure with new symmetry options (keeps the settings). */
export function reapplySymmetry() {
  const s = state.structure;
  if (!s) return;
  // a bundled example is loaded again by its id (keeps its formula and suggested spin)
  if (s.example) {
    loadStructure({ example: s.example }, { keepSettings: true });
    return;
  }
  const atoms = s.input_atoms && s.input_atoms.length ? s.input_atoms : s.atoms;
  loadStructure({ text: xyzFromAtoms(atoms, s.name), filename: `${s.name}.xyz` }, { keepSettings: true });
}

export function applyNewStructure(s, opts) {
  opts = opts || {};
  stopDisplays();
  state.structure = s;
  // the previous estimate (and any request still in flight) belongs to the old structure
  estSeq++;
  state.estimate = null;
  state.trajStep = null;
  state.scanView = null;
  if (!opts.keepResults) {
    state.results = { scf: null, optimize: null, vibration: null, modiagram: null, scans: [] };
    cubeCache.clear();
  }
  if (opts.resetSettings && state.settings) {
    state.settings = Object.assign({}, state.settings, { charge: 0, spin: s.suggested_spin || 0 });
  }
  if (s.point_group) {
    if (typeof s.point_group.tolerance === 'number') state.tolerance = s.point_group.tolerance;
  }
  if (ctx.viewer) ctx.viewer.setStructure(s, { keepView: !!opts.keepView });
  mark('model_drawn');
  touch('structure', 'results', 'settings', 'orbital', 'mode', 'trajStep', 'scanView', 'estimate');
  scheduleEstimate();
}

/** Human-readable duration for estimates ("約 20 秒", "約 3 分"). */
export function fmtDuration(sec) {
  if (typeof sec !== 'number' || !isFinite(sec)) return '';
  if (sec < 1) return S.lessThanSecond;
  if (sec < 90) return t('seconds', { n: sec < 10 ? Math.max(1, Math.round(sec)) : Math.round(sec / 5) * 5 });
  if (sec < 5400) return t('minutes', { n: Math.round(sec / 60) });
  return t('hours', { n: Math.round(sec / 360) / 10 });
}

/** Is the theory a correlation method (MP2, CCSD, CCSD(T))? */
export function isCorrelated(theory) {
  return theory === 'mp2' || theory === 'ccsd' || theory === 'ccsd_t';
}

// ---------------- bond length (scan) ----------------

/** Bond length (Å) of a two-atom structure, else null. */
export function bondLength(s) {
  if (!s || !s.atoms || s.atoms.length !== 2) return null;
  const [a, b] = s.atoms;
  return Math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2);
}

/** Coordinates of the working structure stretched to bond length r (about the midpoint). */
function stretched(r) {
  const s = state.structure;
  const [a, b] = s.atoms;
  const m = [(a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2];
  let u = [b.x - a.x, b.y - a.y, b.z - a.z];
  const n = Math.sqrt(u[0] * u[0] + u[1] * u[1] + u[2] * u[2]) || 1;
  u = u.map((x) => x / n);
  return [m.map((c, k) => c - (u[k] * r) / 2), m.map((c, k) => c + (u[k] * r) / 2)];
}

function leaveScanView() {
  if (state.scanView !== null && !jobRunning()) showBondLength(null);
}

/** Show the molecule at bond length r in the viewer (null: back to the working structure). */
export function showBondLength(r, opts) {
  const s = state.structure;
  if (!s || bondLength(s) === null || !ctx.viewer) return;
  if (r === null || r === undefined) {
    state.scanView = null;
    ctx.viewer.setCoords(s.atoms.map((a) => [a.x, a.y, a.z]));
    touch('scanView');
    return;
  }
  if (!(opts && opts.live)) {
    if (state.mode !== null) stopVibration();
    if (state.orbital) clearOrbital();
    if (state.trajStep !== null) setTrajStep(null);
  }
  state.scanView = r;
  ctx.viewer.setCoords(stretched(r), { fast: !!(opts && opts.live) });
  touch('scanView');
}

// ---------------- estimate ----------------

let estSeq = 0;
const doEstimate = debounce(async () => {
  if (!state.structure || !state.settings) {
    set('estimate', null);
    return;
  }
  const my = ++estSeq;
  set('estimatePending', true);
  try {
    const r = await api.estimate(state.settings);
    if (my !== estSeq) return;
    state.estimate = r;
  } catch (e) {
    if (my !== estSeq) return;
    state.estimate = { ok: false, message: e.message, nao: null, cost: {} };
    if (e.code !== 'network') addLog('error', `estimate: ${e.message}`);
  }
  state.estimatePending = false;
  touch('estimate', 'estimatePending');
}, 300);

export function scheduleEstimate() {
  doEstimate();
}

/** Never keep a functional that this build cannot run (meta.functionals[].available === false). */
export function sanitizeSettings(s) {
  const fs = (state.meta && state.meta.functionals) || [];
  const f = fs.find((x) => x.id === s.xc);
  if (f && f.available === false) {
    const ok = fs.find((x) => x.available !== false);
    if (ok) s.xc = ok.id;
  }
  return s;
}

export function updateSettings(patch) {
  state.settings = sanitizeSettings(Object.assign({}, state.settings, patch));
  touch('settings');
  scheduleEstimate();
}

// ---------------- displays (orbital / vibration / trajectory) ----------------

const cubeCache = new Map(); // key -> cube text
let orbitalSeq = 0;
export const orbView = { iso: 0.03, opacity: 0.85, points: 60, loading: false };
export const vibView = { amplitude: 0.3, speed: 0.8, arrows: true, playing: true };

function scfKey(scf) {
  return `${scf.revision}|${scf.e_tot_ha}|${scf.method_label}|${scf.settings ? scf.settings.basis : ''}`;
}

export function setSpinner(text) {
  const sp = document.getElementById('viewer-spinner');
  if (!sp) return;
  sp.hidden = !text;
  document.getElementById('spinner-text').textContent = text || '';
}

export function stopDisplays() {
  if (ctx.viewer) {
    ctx.viewer.stopVibration();
    ctx.viewer.clearOrbital();
  }
  orbitalSeq++;
  orbView.loading = false;
  setSpinner(null);
  state.orbital = null;
  state.mode = null;
  touch('orbital', 'mode');
}

export async function selectOrbital(sel) {
  const scf = state.results.scf;
  if (!scf || !sel) return;
  if (state.structure && scf.revision !== state.structure.revision) {
    toast(S.staleStructure, { kind: 'error' });
    return;
  }
  // leave vibration / trajectory
  if (state.mode !== null) {
    ctx.viewer.stopVibration();
    state.mode = null;
    touch('mode');
  }
  if (state.trajStep !== null) setTrajStep(null);
  leaveScanView();
  state.orbital = { channel: sel.channel, index: sel.index };
  touch('orbital');
  await fetchOrbital();
}

export async function fetchOrbital() {
  const scf = state.results.scf;
  const sel = state.orbital;
  if (!scf || !sel) return;
  const key = `${scfKey(scf)}|${sel.channel}|${sel.index}|${orbView.points}`;
  const my = ++orbitalSeq;
  let cube = cubeCache.get(key);
  if (!cube) {
    orbView.loading = true;
    touch('orbital');
    setSpinner(S.orbitalLoading);
    try {
      cube = await api.orbital(sel.channel, sel.index, orbView.points);
      cubeCache.set(key, cube);
      if (cubeCache.size > 48) cubeCache.delete(cubeCache.keys().next().value);
    } catch (e) {
      if (my === orbitalSeq) {
        setSpinner(null);
        orbView.loading = false;
        state.orbital = null;
        touch('orbital');
        showError(e);
      }
      return;
    }
  }
  if (my !== orbitalSeq) return; // superseded
  orbView.loading = false;
  setSpinner(null);
  try {
    ctx.viewer.showOrbital(cube, { value: orbView.iso, opacity: orbView.opacity });
  } catch (e) {
    showError({ message: S.unknownError, detail: String(e && e.stack ? e.stack : e) });
  }
  touch('orbital');
}

export function clearOrbital() {
  orbitalSeq++;
  ctx.viewer.clearOrbital();
  setSpinner(null);
  orbView.loading = false;
  state.orbital = null;
  touch('orbital');
}

/** Move the selected orbital by ±1 within its channel. */
export function stepOrbital(delta) {
  const scf = state.results.scf;
  if (!scf) return;
  let sel = state.orbital;
  if (!sel) {
    const ref = scf.homo || { channel: scf.channels[0], index: 1 };
    selectOrbital({ channel: ref.channel, index: ref.index });
    return;
  }
  const orbs = scf.orbitals[sel.channel] || [];
  const n = orbs.length;
  const idx = Math.max(1, Math.min(n, sel.index + delta));
  if (idx !== sel.index) selectOrbital({ channel: sel.channel, index: idx });
}

export function selectMode(i) {
  const vib = state.results.vibration;
  if (!vib || i === null || i === undefined) return;
  const m = vib.modes[i];
  if (!m) return;
  if (state.trajStep !== null) setTrajStep(null);
  if (state.orbital) clearOrbital();
  leaveScanView();
  // vibration displacements refer to the working geometry of their revision
  if (state.structure && vib.revision !== state.structure.revision) toast(S.staleStructure);
  state.mode = i;
  vibView.playing = true;
  ctx.viewer.startVibration(m.displacements, vibView);
  touch('mode');
}

export function stopVibration() {
  ctx.viewer.stopVibration();
  state.mode = null;
  touch('mode');
}

let alignedFor = null;
let alignedFrames = null;
export function trajectoryFrames() {
  const opt = state.results.optimize;
  if (!opt || !opt.trajectory || !opt.trajectory.length) return null;
  if (alignedFor !== opt) {
    alignedFor = opt;
    const target = opt.structure && opt.structure.atoms ? opt.structure.atoms.map((a) => [a.x, a.y, a.z]) : null;
    alignedFrames = alignTrajectory(opt.trajectory.map((s) => s.coords), target);
  }
  return alignedFrames;
}

/** Show step k of the optimisation trajectory (null = back to the working structure). */
export function setTrajStep(k) {
  const frames = trajectoryFrames();
  if (k === null || !frames) {
    state.trajStep = null;
    if (state.structure) ctx.viewer.setCoords(state.structure.atoms.map((a) => [a.x, a.y, a.z]));
    touch('trajStep');
    return;
  }
  if (state.mode !== null) stopVibration();
  if (state.orbital) clearOrbital();
  leaveScanView();
  k = Math.max(0, Math.min(frames.length - 1, k));
  state.trajStep = k;
  const last = k === frames.length - 1 && state.structure && state.results.optimize.structure &&
    state.results.optimize.structure.revision === state.structure.revision;
  ctx.viewer.setCoords(last ? state.structure.atoms.map((a) => [a.x, a.y, a.z]) : frames[k]);
  touch('trajStep');
}

// ---------------- jobs ----------------

const POLL_MS = 400;
let pollTimer = null;

function newJob(id, kind) {
  return {
    id, kind, status: 'running', next: 0, stage: '', elapsed: 0, polledAt: Date.now(),
    progress: null, scfIters: [], geomSteps: [], ccIters: [], scanPoints: [], cancelling: false, failures: 0,
  };
}

export async function runJob(kind, options, opts) {
  if (jobRunning() || !state.structure) return;
  const est = state.estimate;
  if (!(opts && opts.confirmed) && est && est.cost && est.cost[kind] === 'heavy') {
    const sec = est.seconds && est.seconds[kind];
    const time = typeof sec === 'number' ? fmtDuration(sec) : S.heavyTimeUnknown;
    const ok = await confirmDialog(S.heavyTitle, t('heavyBody', { what: S.kindNames[kind], time, hint: est.hint ? est.hint : '' }), S.heavyOk);
    if (!ok) return;
  }
  const settings = sanitizeSettings(Object.assign({}, state.settings));
  try {
    const r = await api.startJob(kind, settings, options || {});
    state.job = newJob(r.job_id, kind);
    rememberJobSettings(r.job_id, settings);
    stopDisplaysForJob(kind);
    if (kind === 'scan') set('tab', 'scan');
    addLog('stage', `${S.kindNames[kind]} を開始しました (${r.job_id})`);
    touch('job');
    schedulePoll(50);
  } catch (e) {
    showError(e);
  }
}

function stopDisplaysForJob(kind) {
  if (kind === 'optimize' || kind === 'scan') {
    stopDisplays();
    if (state.trajStep !== null) setTrajStep(null);
  }
}

function rememberJobSettings(id, settings) {
  try { window.localStorage.setItem(`orbitus.job.${id}`, JSON.stringify(settings)); } catch (e) { /* storage unavailable */ }
}

function recalledJobSettings(id) {
  try {
    const v = window.localStorage.getItem(`orbitus.job.${id}`);
    return v ? JSON.parse(v) : null;
  } catch (e) {
    return null;
  }
}

export function resumeJob(job) {
  state.job = newJob(job.id, job.kind);
  state.job.resumed = true; // started before this page was loaded
  // show the settings that are being computed: remembered at job start, else the job's own field if any
  const rs = recalledJobSettings(job.id) || job.settings || null;
  if (rs && Object.keys(rs).length) {
    state.settings = Object.assign({}, state.settings, rs);
    touch('settings');
    scheduleEstimate();
  }
  touch('job');
  schedulePoll(10);
}

function schedulePoll(ms) {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(poll, ms);
}

async function poll() {
  const j = state.job;
  if (!j || j.status !== 'running') return;
  let r;
  try {
    r = await api.job(j.id, j.next);
  } catch (e) {
    if (e.code === 'network') {
      j.failures++;
      setConn('down');
      schedulePoll(Math.min(4000, 600 * j.failures));
      return;
    }
    if (e.status === 404) {
      j.status = 'error';
      showError(e);
      touch('job');
      return;
    }
    j.failures++;
    addLog('error', `poll: ${e.message}`);
    schedulePoll(1500);
    return;
  }
  setConn('ok');
  j.failures = 0;
  if (state.job !== j) return;
  if (j.resumed && !j.settingsSeen && r.settings && Object.keys(r.settings).length) {
    j.settingsSeen = true;
    state.settings = Object.assign({}, state.settings, r.settings);
    touch('settings');
  }
  for (const ev of r.events || []) handleEvent(j, ev);
  if (typeof r.next === 'number') j.next = r.next;
  j.elapsed = r.elapsed_s || j.elapsed;
  j.polledAt = Date.now();
  if (r.status !== 'running') {
    finishJob(j, r);
  } else {
    schedulePoll(POLL_MS);
  }
  touch('job');
}

function handleEvent(j, ev) {
  switch (ev.type) {
    case 'stage':
      j.stage = ev.text;
      addLog('stage', ev.text, ev);
      break;
    case 'log':
      addLog('log', ev.text, ev);
      break;
    case 'scf_iter': {
      const last = j.scfIters[j.scfIters.length - 1];
      if (last && ev.cycle <= last.cycle) j.scfIters = [];
      j.scfIters.push({ cycle: ev.cycle, e: ev.e_tot_ha });
      break;
    }
    case 'geom_step':
      j.geomSteps.push(ev);
      addLog('log', `step ${ev.step}: E = ${(ev.energy_ev !== undefined ? ev.energy_ev : ev.energy_ha * 27.211386245988).toFixed(6)} eV，grad_max = ${ev.grad_max}`, ev);
      if (ctx.viewer && ev.coords) ctx.viewer.setCoords(ev.coords, { fast: true });
      break;
    case 'progress':
      j.progress = { fraction: ev.fraction, text: ev.text };
      break;
    case 'cc_iter':
      j.ccIters.push({ cycle: ev.cycle, e: ev.e_corr_ha });
      break;
    case 'scan_point':
      j.scanPoints.push(ev);
      addLog('log', `R = ${Number(ev.r).toFixed(4)} Å: E = ${Number(ev.e_tot_ev).toFixed(6)} eV${ev.converged === false ? ' (未収束)' : ''}`, ev);
      if (state.structure && bondLength(state.structure) !== null) showBondLength(ev.r, { live: true });
      touch('scanLive');
      break;
    default:
      break;
  }
}

function finishJob(j, r) {
  j.status = r.status;
  if (j.kind === 'scan' && state.structure) showBondLength(null); // back to the working geometry
  if (r.status === 'done') {
    if (j.resumed && r.result) {
      const rs = r.result.settings || (r.result.scf && r.result.scf.settings) || null;
      if (rs && Object.keys(rs).length) {
        state.settings = Object.assign({}, state.settings, rs);
        touch('settings');
        scheduleEstimate();
      }
    }
    applyResult(j.kind, r.result);
    addLog('stage', `${S.kindNames[j.kind]}: ${S.jobDone}`);
    toast(`${S.kindNames[j.kind]}: ${S.jobDone}`, { kind: 'ok' });
  } else if (r.status === 'cancelled') {
    addLog('stage', S.jobCancelled);
    toast(S.jobCancelled);
    if (j.kind === 'optimize' && state.structure) ctx.viewer.setCoords(state.structure.atoms.map((a) => [a.x, a.y, a.z]));
  } else {
    const err = r.error || { message: S.jobFailed };
    showError(err);
    if (j.kind === 'optimize' && state.structure) ctx.viewer.setCoords(state.structure.atoms.map((a) => [a.x, a.y, a.z]));
  }
  touch('job');
}

export function applyResult(kind, res) {
  if (!res) return;
  const R = state.results;
  if (kind === 'scf') {
    R.scf = res;
    state.orbital = null;
    set('tab', 'levels');
  } else if (kind === 'vibration') {
    if (res.scf) R.scf = res.scf;
    R.vibration = res.vibration || null;
    set('tab', 'vib');
  } else if (kind === 'optimize') {
    R.optimize = res;
    if (res.structure && res.structure.atoms) {
      applyNewStructure(res.structure, { keepResults: true, keepView: true });
    }
    if (res.scf) R.scf = res.scf;
    set('tab', 'structure');
  } else if (kind === 'modiagram') {
    R.modiagram = res;
    if (ctx.onModResult) ctx.onModResult(res);
  } else if (kind === 'scan') {
    R.scans = (R.scans || []).filter((x) => x.id !== res.id).concat([res]).slice(-8);
    set('tab', 'scan');
  }
  touch('results', 'orbital');
}

export async function cancelJob() {
  const j = state.job;
  if (!j || j.status !== 'running' || j.cancelling) return;
  j.cancelling = true;
  touch('job');
  try {
    await api.cancelJob(j.id);
  } catch (e) {
    showError(e);
    j.cancelling = false;
  }
  schedulePoll(100);
}

// ---------------- misc ----------------

export async function exportFile(what) {
  try {
    const r = await api.exportFile(what);
    toast(S.savedShort, { kind: 'ok', path: r.path });
    addLog('info', t('saved', { path: r.path }));
  } catch (e) {
    showError(e);
  }
}

export async function openWorkspace() {
  try {
    const r = await api.openWorkspace();
    addLog('info', `${S.openWorkspace}: ${r.path}`);
  } catch (e) {
    showError(e);
  }
}

// connection state
let connListeners = [];
export function setConn(c) {
  if (state.conn !== c) {
    state.conn = c;
    touch('conn');
    for (const f of connListeners) f(c);
  }
}
export function onConn(f) { connListeners.push(f); }
