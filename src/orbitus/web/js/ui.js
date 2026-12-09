// Shared UI helpers: toasts, modal dialogs, log.
import { S } from './strings.js';
import { h, clockTime } from './format.js';
import { state, touch } from './store.js';

const MAX_LOG = 3000;

export function addLog(type, text, extra) {
  state.log.push({ time: clockTime(), type, text: String(text), t: extra && extra.t });
  if (state.log.length > MAX_LOG) state.log.splice(0, state.log.length - MAX_LOG);
  touch('log');
}

export function toast(message, opts) {
  opts = opts || {};
  const box = document.getElementById('toasts');
  const close = h('button', { class: 'x', 'aria-label': S.close, text: '×' });
  const body = h('div', null, h('div', { text: message }), opts.path ? h('div', { class: 'path', text: opts.path }) : null);
  const el = h('div', { class: `toast ${opts.kind || ''}` }, body, close);
  const remove = () => { if (el.parentNode) el.parentNode.removeChild(el); };
  close.addEventListener('click', remove);
  box.append(el);
  while (box.children.length > 4) box.removeChild(box.firstChild);
  setTimeout(remove, opts.ms || (opts.kind === 'error' ? 9000 : 5000));
}

/** Show an API error: toast with the Japanese message, detail into the log. */
export function showError(err, context) {
  const msg = (err && err.message) || S.unknownError;
  toast(msg, { kind: 'error' });
  addLog('error', context ? `${context}: ${msg}` : msg);
  if (err && err.detail) addLog('detail', err.detail);
  if (err && !err.code) console.error(err);
}

let modalCount = 0;

/**
 * Generic modal. opts: {title, body (Node|string), buttons: [{label, kind, value}], size, className, onClose}
 * Returns {close, el, result: Promise}.
 */
export function modal(opts) {
  const root = document.getElementById('modal-root');
  let resolve;
  const result = new Promise((r) => { resolve = r; });
  const back = h('div', { class: 'modal-back' });
  const closeBtn = h('button', { class: 'btn btn-ghost btn-small', text: S.close });
  const titleId = `modal-title-${++modalCount}`;
  const head = h('div', { class: 'modal-head' }, h('h2', { id: titleId, text: opts.title || '' }), h('div', { class: 'modal-head-tools' }, opts.headTools || null, closeBtn));
  const body = h('div', { class: 'modal-body' });
  if (typeof opts.body === 'string') body.innerHTML = opts.body;
  else if (opts.body) body.append(opts.body);
  const foot = opts.buttons && opts.buttons.length ? h('div', { class: 'modal-foot' }) : null;
  const box = h('div', { class: `modal modal-${opts.size || 'small'}${opts.className ? ` ${opts.className}` : ''}`, role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': titleId }, head, body, foot);
  // focus goes back to where it was (e.g. the button that opened the dialog)
  const returnFocus = document.activeElement && document.activeElement !== document.body ? document.activeElement : null;
  back.append(box);
  let closed = false;
  const close = (value) => {
    if (closed) return;
    closed = true;
    document.removeEventListener('keydown', onKey, true);
    if (back.parentNode) back.parentNode.removeChild(back);
    if (returnFocus && returnFocus.isConnected && typeof returnFocus.focus === 'function') {
      try { returnFocus.focus(); } catch (e) { /* ignore */ }
    }
    if (opts.onClose) opts.onClose(value);
    resolve(value);
  };
  const onKey = (e) => {
    if (e.key === 'Escape') { e.preventDefault(); close(null); }
  };
  document.addEventListener('keydown', onKey, true);
  closeBtn.addEventListener('click', () => close(null));
  back.addEventListener('mousedown', (e) => { if (e.target === back && !opts.sticky) close(null); });
  if (foot) {
    for (const b of opts.buttons) {
      const btn = h('button', { class: `btn ${b.kind === 'primary' ? 'btn-primary' : ''}`, text: b.label });
      btn.addEventListener('click', () => {
        if (b.onClick) b.onClick(close);
        else close(b.value);
      });
      foot.append(btn);
    }
  }
  const headTools = head.querySelector('.modal-head-tools');
  headTools.style.display = 'flex';
  headTools.style.gap = '8px';
  root.append(back);
  const focusable = box.querySelector('input, .modal-foot .btn-primary');
  if (focusable) setTimeout(() => focusable.focus(), 0);
  return { close, el: box, body, result };
}

export function confirmDialog(title, text, okLabel) {
  return modal({
    title,
    body: h('p', { text }),
    buttons: [{ label: S.cancel, value: false }, { label: okLabel || 'OK', kind: 'primary', value: true }],
  }).result;
}

export async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch (e) { /* fall back */ }
  const ta = h('textarea', { style: 'position:fixed;left:-9999px;top:0' });
  ta.value = text;
  document.body.append(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
  ta.remove();
  return ok;
}
