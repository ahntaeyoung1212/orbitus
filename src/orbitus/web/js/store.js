// Small app-state store: set(key, value) notifies listeners of that key (batched per frame).

export const state = {
  meta: null,
  conn: 'connecting', // 'connecting' | 'ok' | 'down'
  structure: null,
  source: null, // how the structure was loaded (for re-posting)
  settings: null,
  symmetrize: true,
  tolerance: 0.1,
  estimate: null, // answer of /api/estimate, or null
  estimatePending: false,
  results: { scf: null, optimize: null, vibration: null, modiagram: null, scans: [] },
  scanView: null, // bond length (Å) shown in the viewer from a scan point, or null
  job: null, // {id, kind, status, stage, elapsed, progress, scfIters:[], geomSteps:[], cancelling}
  orbital: null, // {channel, index}
  mode: null, // selected vibrational mode index (0-based)
  trajStep: null, // index into results.optimize.trajectory being replayed, or null
  log: [],
  tab: 'levels',
};

const listeners = new Map(); // key -> Set(fn)
let pending = new Set();
let scheduled = false;

export function on(keys, fn) {
  for (const k of [].concat(keys)) {
    if (!listeners.has(k)) listeners.set(k, new Set());
    listeners.get(k).add(fn);
  }
}

function flush() {
  if (!scheduled) return; // already flushed by the other trigger
  scheduled = false;
  const keys = pending;
  pending = new Set();
  if (!marks.first_flush) mark('first_flush');
  const called = new Set();
  for (const k of keys) {
    const ls = listeners.get(k);
    if (!ls) continue;
    for (const fn of ls) {
      if (called.has(fn)) continue;
      called.add(fn);
      try {
        fn(state, keys);
      } catch (e) {
        console.error(e);
      }
    }
  }
}

export function touch(...keys) {
  for (const k of keys) pending.add(k);
  if (!scheduled) {
    scheduled = true;
    // rAF batches updates into the next frame, but WKWebView pauses rAF while the window
    // is occluded or still appearing: the timer guarantees progress anyway.
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(flush);
    setTimeout(flush, 60);
  }
}

export function set(key, value) {
  state[key] = value;
  touch(key);
}

export function patch(obj) {
  for (const k of Object.keys(obj)) {
    state[k] = obj[k];
    pending.add(k);
  }
  touch();
}

/** Compare two Settings objects as far as they affect a result. */
export function sameSettings(a, b) {
  if (!a || !b) return false;
  if (a.theory !== b.theory || a.basis !== b.basis || a.method !== b.method) return false;
  if (Number(a.charge) !== Number(b.charge) || Number(a.spin) !== Number(b.spin)) return false;
  if (a.theory === 'dft' && a.xc !== b.xc) return false;
  return true;
}

/** Why a result is outdated: null | 'structure' | 'settings'. */
export function staleReason(result) {
  if (!result || !state.structure) return null;
  if (result.revision !== undefined && result.revision !== state.structure.revision) return 'structure';
  if (result.settings && Object.keys(result.settings).length && !sameSettings(result.settings, state.settings)) return 'settings';
  return null;
}

export function jobRunning() {
  return !!(state.job && state.job.status === 'running');
}

// Timing marks (ms since navigation start) for the self-test report; cheap, always on.
export const marks = {};
export function mark(name) {
  const now = typeof performance !== 'undefined' && performance.now ? performance.now() : Date.now();
  marks[name] = Math.round(now);
}
