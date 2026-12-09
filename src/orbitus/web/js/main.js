// Entry point: boot, restore state, header, tabs, drag & drop, keyboard.
import { api, netHooks } from './api.js';
import { S, t } from './strings.js';
import { h, esc, safeHtml } from './format.js';
import { state, on, set, touch, jobRunning, mark } from './store.js';
import { Viewer } from './viewer.js';
import { ctx, applyNewStructure, loadFile, loadExample, openWorkspace, resumeJob, stepOrbital, sanitizeSettings, onConn, setConn, scheduleEstimate, stopVibration } from './actions.js';
import { addLog, toast } from './ui.js';
import { initLeft } from './panel-left.js';
import { initViewerPanel } from './panel-viewer.js';
import { initLevels } from './panel-levels.js';
import { initVib } from './panel-vib.js';
import { initStructure } from './panel-structure.js';
import { initLog } from './panel-log.js';
import { initDos } from './panel-dos.js';
import { initScan } from './panel-scan.js';
import { initSettings, openSettingsDialog, showWorkspace } from './settings-dialog.js';
import './modiagram.js';

// ---- self-test mode (?selftest=1): collect every error from the very start ----
const SELFTEST = new URLSearchParams(location.search).get('selftest') === '1';
if (SELFTEST) {
  const errs = [];
  window.__orbitusSelfTestErrors = errs;
  window.addEventListener('error', (e) => {
    errs.push(`error: ${e.message || (e.target && e.target.src) || 'resource'}${e.filename ? ` (${e.filename}:${e.lineno})` : ''}`);
  }, true);
  window.addEventListener('unhandledrejection', (e) => {
    const r = e.reason;
    errs.push(`unhandledrejection: ${r && r.stack ? r.stack : String(r)}`);
  });
  const orig = console.error.bind(console);
  console.error = (...args) => {
    try { errs.push(`console.error: ${args.map((a) => (a && a.stack) || String(a)).join(' ')}`); } catch (err) { /* ignore */ }
    orig(...args);
  };
}

const TABS = [['levels', S.tabLevels], ['dos', S.tabDos], ['vib', S.tabVib], ['scan', S.tabScan], ['structure', S.tabStructure], ['log', S.tabLog]];

function showConnOverlay(mode) {
  const ov = document.getElementById('conn-overlay');
  if (!mode) {
    ov.hidden = true;
    return;
  }
  ov.hidden = false;
  ov.innerHTML = '';
  const btn = h('button', { class: 'btn btn-primary', type: 'button', text: S.retry });
  btn.addEventListener('click', () => (mode === 'boot' ? boot() : ping()));
  ov.append(h('div', { class: 'conn-box' },
    h('h2', { text: S.networkError }),
    h('p', { text: mode === 'boot' ? S.networkRetry : S.connLost }),
    btn));
}

let pingTimer = null;
async function ping() {
  clearTimeout(pingTimer);
  try {
    await api.meta();
    setConn('ok');
  } catch (e) {
    // a restarted server has a new token and a new session: reload the page
    if (e.status === 403) location.reload();
    else pingTimer = setTimeout(ping, 3000);
  }
}

let bootTimer = null;
async function boot() {
  clearTimeout(bootTimer);
  let meta;
  let st;
  mark('boot_fetch_start');
  try {
    [meta, st] = await Promise.all([api.meta(), api.state()]);
    mark('meta_state_answered');
  } catch (e) {
    showConnOverlay('boot');
    bootTimer = setTimeout(boot, 3000);
    return;
  }
  showConnOverlay(null);
  state.conn = 'ok';
  start(meta, st);
}

let started = false;
function start(meta, st) {
  if (started) return;
  started = true;
  state.meta = meta;
  const d = meta.defaults || {};
  state.settings = Object.assign({ theory: 'hf', xc: 'b3lyp', basis: 'sto-3g', charge: 0, spin: 0, method: 'auto' }, d.settings || {});
  state.symmetrize = d.symmetrize !== undefined ? !!d.symmetrize : true;
  state.tolerance = typeof d.tolerance === 'number' ? d.tolerance : 0.1;

  ctx.viewer = new Viewer(document.getElementById('viewer'));
  mark('viewer_created');
  window.orbitus = { state, ctx }; // for debugging from the browser console
  initHeader();
  initTabs();
  initLeft();
  initViewerPanel();
  initLevels();
  initDos();
  initVib();
  initScan();
  initStructure();
  initLog();
  initDrop();
  initKeys();
  netHooks.down = () => setConn('down');
  netHooks.up = () => setConn('ok');
  setInterval(() => { if (state.conn === 'ok' && !jobRunning()) api.meta().catch((e) => { if (e.status === 403) location.reload(); }); }, 5000);
  onConn((c) => {
    if (c === 'down') {
      showConnOverlay('lost');
      ping();
    } else showConnOverlay(null);
  });
  addLog('info', `${meta.app ? meta.app.name : 'OrbiTUS'} ${meta.app ? meta.app.version : ''}`);

  // restore
  if (st && st.structure) {
    const R = st.results || {};
    const resSettings = (R.scf && R.scf.settings) || (R.vibration && R.vibration.settings) || null;
    if (resSettings && Object.keys(resSettings).length) state.settings = Object.assign({}, state.settings, resSettings);
    else state.settings.spin = st.structure.suggested_spin || 0;
    applyNewStructure(st.structure, { keepResults: true });
    state.results = { scf: R.scf || null, optimize: R.optimize || null, vibration: R.vibration || null, modiagram: R.modiagram || null,
      scans: Array.isArray(R.scans) ? R.scans : [] };
    if (state.results.vibration && !state.results.scf) state.results.scf = null;
    touch('results', 'settings');
    scheduleEstimate();
    addLog('info', `状態を復元しました: ${st.structure.name}`);
  }
  if (st && st.job && st.job.status === 'running') {
    resumeJob(st.job);
  }
  state.settings = sanitizeSettings(state.settings);
  touch('meta', 'structure', 'settings', 'results', 'tab');
  mark('start_done');
  if (SELFTEST) {
    import('./selftest.js')
      .then((m) => m.runSelfTest())
      .catch((e) => console.error('selftest', e));
  }
}

function initHeader() {
  document.getElementById('brand-name').textContent = S.appName;
  document.getElementById('brand-sub').textContent = S.appSub;
  const openBtn = document.getElementById('btn-open');
  const sampBtn = document.getElementById('btn-samples');
  const wsBtn = document.getElementById('btn-workspace');
  const setBtn = document.getElementById('btn-settings');
  const menu = document.getElementById('samples-menu');
  const fileIn = document.getElementById('file-input');
  openBtn.textContent = S.openFile;
  sampBtn.textContent = `${S.samples} ▾`;
  wsBtn.textContent = S.openWorkspace;
  setBtn.textContent = S.settingsButton;
  openBtn.addEventListener('click', () => fileIn.click());
  fileIn.addEventListener('change', () => {
    if (fileIn.files && fileIn.files[0]) loadFile(fileIn.files[0]);
    fileIn.value = '';
  });
  for (const ex of state.meta.examples || []) {
    const b = h('button', { type: 'button', 'data-id': ex.id },
      h('span', { class: 'm-formula', html: safeHtml(ex.formula_html || ex.id) }), h('span', { class: 'm-label', text: ex.label }));
    b.addEventListener('click', () => {
      menu.hidden = true;
      loadExample(ex.id);
    });
    menu.append(b);
  }
  sampBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    menu.hidden = !menu.hidden;
  });
  document.addEventListener('click', (e) => {
    if (!menu.hidden && !menu.contains(e.target)) menu.hidden = true;
  });
  wsBtn.addEventListener('click', openWorkspace);
  setBtn.addEventListener('click', () => { openSettingsDialog(); });
  showWorkspace(state.meta.workspace);
  initSettings();
  on(['structure', 'estimate', 'settings'], renderMolInfo);
  on(['job'], (st) => {
    const busy = jobRunning();
    openBtn.disabled = busy;
    sampBtn.disabled = busy;
    openBtn.title = busy ? S.jobRunning : '';
    sampBtn.title = busy ? S.jobRunning : '';
  });
  renderMolInfo(state);
}

function renderMolInfo(st) {
  const box = document.getElementById('molinfo');
  const s = st.structure;
  if (!s) {
    box.innerHTML = `<span class="empty">${esc(S.noMolecule)}</span>`;
    return;
  }
  const pg = s.point_group || {};
  const nel = typeof s.n_electrons === 'number' ? s.n_electrons - (st.settings ? st.settings.charge | 0 : 0)
    : st.estimate && typeof st.estimate.n_electrons === 'number' ? st.estimate.n_electrons : '–';
  box.innerHTML =
    `<span class="formula">${safeHtml(s.formula_html || s.formula)}</span>` +
    `<span class="chip">${esc(S.pointGroup)} <b>${safeHtml(pg.label_html || pg.schoenflies || '–')}</b></span>` +
    `<span class="chip num">${esc(t('atomsCount', { n: s.natoms }))}</span>` +
    `<span class="chip num">${esc(t('electronsCount', { n: nel }))}</span>` +
    `<span class="molname" title="${esc(s.name)}">${esc(s.name)}</span>`;
}

function initTabs() {
  const nav = document.getElementById('tabs');
  const btns = {};
  for (const [id, label] of TABS) {
    const b = h('button', { type: 'button', role: 'tab', text: label });
    b.addEventListener('click', () => set('tab', id));
    btns[id] = b;
    nav.append(b);
  }
  const pages = { levels: 'page-levels', dos: 'page-dos', vib: 'page-vib', scan: 'page-scan', structure: 'page-structure', log: 'page-log' };
  on(['tab'], (st) => {
    for (const [id] of TABS) {
      btns[id].classList.toggle('on', st.tab === id);
      btns[id].setAttribute('aria-selected', st.tab === id ? 'true' : 'false');
      document.getElementById(pages[id]).hidden = st.tab !== id;
    }
  });
}

function initDrop() {
  const ov = document.getElementById('drop-overlay');
  document.getElementById('drop-text').textContent = S.dropOverlay;
  let depth = 0;
  const hasFiles = (e) => e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types || [], 'Files') >= 0;
  window.addEventListener('dragenter', (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    depth++;
    ov.hidden = false;
  });
  window.addEventListener('dragover', (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  });
  window.addEventListener('dragleave', () => {
    depth = Math.max(0, depth - 1);
    if (!depth) ov.hidden = true;
  });
  window.addEventListener('drop', (e) => {
    e.preventDefault();
    depth = 0;
    ov.hidden = true;
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) loadFile(f);
  });
}

function initKeys() {
  document.addEventListener('keydown', (e) => {
    const tg = e.target;
    if (tg && (tg.tagName === 'INPUT' || tg.tagName === 'SELECT' || tg.tagName === 'TEXTAREA' || tg.isContentEditable)) return;
    if (document.querySelector('.modal-back')) return;
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
      if (!state.results.scf || (state.tab !== 'levels' && state.tab !== 'dos')) return;
      e.preventDefault();
      stepOrbital(e.key === 'ArrowUp' ? 1 : -1);
    } else if (e.key === 'Escape') {
      if (state.mode !== null) stopVibration();
    }
  });
}

window.addEventListener('error', (e) => {
  try { addLog('error', `JS: ${e.message}`); } catch (err) { /* ignore */ }
});

if (typeof $3Dmol === 'undefined') {
  document.body.innerHTML = '<p style="padding:40px;font:16px sans-serif">3Dmol.js を読み込めませんでした．</p>';
} else {
  boot();
}
export { toast };
