// 分子軌道ダイアグラム: fragment dialog and result viewer (sandboxed iframe).
import { S } from './strings.js';
import { h } from './format.js';
import { state } from './store.js';
import { modal, toast } from './ui.js';
import { runJob, exportFile, ctx } from './actions.js';

let lastInputs = { left: '', right: '', auto: true };

export function openModDialog() {
  const auto = h('input', { type: 'checkbox' });
  auto.checked = lastInputs.auto;
  const left = h('input', { type: 'text', placeholder: 'H2', value: lastInputs.left, autocomplete: 'off', spellcheck: 'false' });
  const right = h('input', { type: 'text', placeholder: 'O', value: lastInputs.right, autocomplete: 'off', spellcheck: 'false' });
  const sync = () => {
    left.disabled = auto.checked;
    right.disabled = auto.checked;
  };
  auto.addEventListener('change', sync);
  sync();
  const body = h('div', null,
    h('label', { class: 'check', style: 'margin-bottom:12px' }, auto, h('span', { text: S.modAuto })),
    h('div', { class: 'frag-grid' },
      h('div', { class: 'field' }, h('label', { text: S.modLeft }), left),
      h('div', { class: 'plus', text: '+' }),
      h('div', { class: 'field' }, h('label', { text: S.modRight }), right)),
    h('div', { class: 'note', style: 'font-size:13px;color:var(--muted)', text: S.modHelp }));
  const buttons = [];
  if (state.results.modiagram) {
    buttons.push({ label: S.modShowLast, onClick: (close) => { close(null); showModResult(state.results.modiagram); } });
  }
  buttons.push({ label: S.cancel, value: null });
  buttons.push({
    label: S.modRun, kind: 'primary',
    onClick: (close) => {
      const l = left.value.trim();
      const r = right.value.trim();
      if (!auto.checked && (!l || !r)) {
        toast(S.modNeedBoth, { kind: 'error' });
        return;
      }
      lastInputs = { left: l, right: r, auto: auto.checked };
      close(true);
      runJob('modiagram', auto.checked ? { left: '', right: '' } : { left: l, right: r });
    },
  });
  modal({ title: S.modTitle, body, buttons });
}

export function showModResult(res) {
  if (!res || !res.html) return;
  const frame = h('iframe', { sandbox: 'allow-scripts', title: S.modTitle });
  frame.srcdoc = res.html;
  const save = h('button', { class: 'btn btn-small btn-primary', type: 'button', text: S.modSaveHtml });
  save.addEventListener('click', () => exportFile({ what: 'modiagram_html' }));
  const title = res.left || res.right ? `${S.modTitle}: ${res.left || ''} + ${res.right || ''}` : S.modTitle;
  const m = modal({ title, body: frame, size: 'large', headTools: save });
  if (res.note) toast(res.note);
  return m;
}

ctx.onModResult = showModResult;
