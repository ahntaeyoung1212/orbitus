// Thin client for the OrbiTUS HTTP API (docs/API.md).
import { S } from './strings.js';

const meta = document.querySelector('meta[name="orbitus-token"]');
const TOKEN = meta ? meta.getAttribute('content') : '';

export class ApiError extends Error {
  constructor(code, message, detail, status) {
    super(message);
    this.code = code;
    this.detail = detail || '';
    this.status = status || 0;
  }
}

/** Hooks for connection state: down() after a network failure, up() after any answer. */
export const netHooks = { down: null, up: null };

async function request(method, path, body, opts) {
  opts = opts || {};
  const headers = { 'X-ORBITUS-Token': TOKEN };
  const init = { method, headers, cache: 'no-store' };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, init);
  } catch (e) {
    if (netHooks.down) netHooks.down();
    throw new ApiError('network', S.networkError, String(e), 0);
  }
  if (netHooks.up && res.status !== 403) netHooks.up();
  if (!res.ok) {
    let code = 'http_' + res.status;
    let message = S.unknownError;
    let detail = `${method} ${path}: HTTP ${res.status}`;
    try {
      const j = await res.json();
      if (j && j.error) {
        code = j.error.code || code;
        message = j.error.message || message;
        detail = j.error.detail || detail;
      }
    } catch (e) { /* not JSON */ }
    throw new ApiError(code, message, detail, res.status);
  }
  if (opts.text) return res.text();
  try {
    return await res.json();
  } catch (e) {
    throw new ApiError('bad_json', S.unknownError, `${method} ${path}: invalid JSON`, res.status);
  }
}

export const api = {
  meta: () => request('GET', '/api/meta'),
  state: () => request('GET', '/api/state'),
  postStructure: (body) => request('POST', '/api/structure', body),
  estimate: (settings, extra) => request('POST', '/api/estimate', Object.assign({ settings }, extra || {})),
  dos: (projection) => request('GET', `/api/dos?projection=${encodeURIComponent(projection || 'lowdin')}`),
  clearScans: (id) => request('POST', '/api/scans/clear', id ? { id } : {}),
  startJob: (kind, settings, options) => request('POST', '/api/jobs', { kind, settings, options: options || {} }),
  job: (id, since) => request('GET', `/api/jobs/${encodeURIComponent(id)}?since=${since | 0}`),
  cancelJob: (id) => request('POST', `/api/jobs/${encodeURIComponent(id)}/cancel`, {}),
  orbital: (channel, index, points) =>
    request('GET', `/api/orbital?channel=${encodeURIComponent(channel)}&index=${index | 0}&points=${points | 0}`, undefined, { text: true }),
  exportFile: (what) => request('POST', '/api/export', what),
  openWorkspace: () => request('POST', '/api/workspace/open', {}),
  settings: () => request('GET', '/api/settings'),
  setWorkspace: (body) => request('POST', '/api/settings/workspace', body),
  pickFolder: () => request('POST', '/api/settings/workspace/pick', {}),
  selfTestReport: (report) => request('POST', '/api/selftest/report', report),
  example: (id) => request('GET', `/api/examples/${encodeURIComponent(id)}`, undefined, { text: true }),
};
