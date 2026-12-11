// 「サンプル分子 ▾」: the grouped, searchable picker of the bundled examples (meta.examples,
// meta.example_groups). Opened from the header button and from the start screen.
import { S, t } from './strings.js';
import { h, safeHtml } from './format.js';
import { state } from './store.js';

let panel = null;
let button = null;
let input = null;
let list = null;
let empty = null;
let onPick = null;
let entries = [];   // { ex, btn, text }
let sections = [];  // { sec, count, items }

/** Search key: NFKC (full-width letters and digits become ASCII), lower case, hiragana as katakana. */
export function normalizeQuery(s) {
  let x = String(s || '');
  if (x.normalize) x = x.normalize('NFKC');
  x = x.toLowerCase();
  return x.replace(/[ぁ-ゖ]/g, (c) => String.fromCharCode(c.charCodeAt(0) + 0x60));
}

function plainFormula(ex) {
  return ex.formula || ex.id;
}

/** The examples that match the query, in display order (all of them for an empty query). */
export function filterExamples(examples, query) {
  const terms = normalizeQuery(query).split(/\s+/).filter(Boolean);
  if (!terms.length) return examples.slice();
  return examples.filter((ex) => {
    const hay = normalizeQuery([ex.label, plainFormula(ex), ex.name_en, ex.id].join(' '));
    return terms.every((w) => hay.indexOf(w) >= 0);
  });
}

function build() {
  const examples = (state.meta && state.meta.examples) || [];
  const groups = (state.meta && state.meta.example_groups) || [];
  input = h('input', {
    type: 'search', id: 'sample-search', class: 'sp-search', spellcheck: 'false', autocomplete: 'off',
    placeholder: S.samplesSearchPlaceholder, 'aria-label': S.samplesSearchLabel,
  });
  const head = h('div', { class: 'sp-head' }, input, h('div', { class: 'sp-hint', text: S.samplesSearchHint }));
  list = h('div', { class: 'sp-list' });
  empty = h('div', { class: 'sp-empty', role: 'status', text: S.samplesNoMatch });
  empty.hidden = true;
  entries = [];
  sections = [];
  const known = new Set(groups.map((g) => g.id));
  const order = groups.slice();
  // an example whose group is not listed would otherwise disappear
  if (examples.some((ex) => !known.has(ex.group))) order.push({ id: '', label: S.samplesOther });
  for (const g of order) {
    const items = examples.filter((ex) => (g.id ? ex.group === g.id : !known.has(ex.group)));
    if (!items.length) continue;
    const count = h('span', { class: 'sp-count num' });
    const grid = h('div', { class: 'sp-grid' });
    const sec = h('section', { class: 'sp-group', 'data-group': g.id },
      h('h3', null, h('span', { text: g.label }), count), grid);
    const mine = [];
    for (const ex of items) {
      const btn = h('button', { type: 'button', class: 'sp-item', 'data-id': ex.id,
        title: ex.name_en ? `${ex.label} / ${ex.name_en}` : ex.label },
        h('span', { class: 'sp-formula', html: safeHtml(ex.formula_html || ex.id) }),
        h('span', { class: 'sp-label', text: ex.label }));
      btn.addEventListener('click', () => pick(ex.id));
      const e = { ex, btn };
      entries.push(e);
      mine.push(e);
      grid.append(btn);
    }
    sections.push({ sec, count, items: mine });
    list.append(sec);
  }
  list.append(empty);
  panel.append(head, list);
  input.addEventListener('input', applyFilter);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.isComposing) {
      e.preventDefault();
      const first = entries.find((x) => !x.btn.hidden);
      if (first) pick(first.ex.id);
    } else if (e.key === 'ArrowDown') {
      const first = entries.find((x) => !x.btn.hidden);
      if (first) {
        e.preventDefault();
        first.btn.focus();
      }
    }
  });
  applyFilter();
}

function applyFilter() {
  const hits = new Set(filterExamples(entries.map((e) => e.ex), input.value).map((ex) => ex.id));
  let total = 0;
  for (const s of sections) {
    let n = 0;
    for (const e of s.items) {
      const show = hits.has(e.ex.id);
      e.btn.hidden = !show;
      if (show) n++;
    }
    s.sec.hidden = n === 0;
    s.count.textContent = t('samplesGroupCount', { n });
    total += n;
  }
  empty.hidden = total > 0;
  list.scrollTop = 0;
}

function pick(id) {
  closeSamplePicker();
  if (onPick) onPick(id);
}

export function isSamplePickerOpen() {
  return !!panel && !panel.hidden;
}

export function openSamplePicker() {
  if (!panel || (button && button.disabled)) return;
  if (!list) build();
  input.value = '';
  applyFilter();
  panel.hidden = false;
  if (button) button.setAttribute('aria-expanded', 'true');
  input.focus();
}

export function closeSamplePicker(returnFocus) {
  if (!panel || panel.hidden) return;
  panel.hidden = true;
  if (button) {
    button.setAttribute('aria-expanded', 'false');
    if (returnFocus) button.focus();
  }
}

/** Wire the header button and the panel (#btn-samples, #samples-menu). */
export function initSamplePicker(loadExample) {
  onPick = loadExample;
  button = document.getElementById('btn-samples');
  panel = document.getElementById('samples-menu');
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-label', S.samples);
  button.setAttribute('aria-expanded', 'false');
  // built at once, so that every entry exists (the self-test looks the buttons up before opening)
  build();
  button.addEventListener('click', (e) => {
    e.stopPropagation();
    if (isSamplePickerOpen()) closeSamplePicker();
    else openSamplePicker();
  });
  document.addEventListener('click', (e) => {
    if (isSamplePickerOpen() && !panel.contains(e.target)) closeSamplePicker();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && isSamplePickerOpen()) {
      e.preventDefault();
      closeSamplePicker(true);
    }
  });
}
