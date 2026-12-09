// Tab 「振動準位」: summary, level diagram, harmonic potential, table of modes.
import { S, t } from './strings.js';
import { h, esc, fmt, labelHtml, safeHtml } from './format.js';
import { state, on, staleReason } from './store.js';
import { selectMode } from './actions.js';
import { VibDiagram, harmonicSvg } from './vibdiagram.js';
import { saveSvgFigure } from './figure.js';

let el = {};
let diagram = null;
let tableFor = null;

function mark(v) {
  if (v === null || v === undefined) return '<span class="mark-off">–</span>';
  return v ? `<span class="mark-on">${esc(S.active)}</span>` : `<span class="mark-off">${esc(S.inactive)}</span>`;
}

export function initVib() {
  const page = document.getElementById('page-vib');
  page.classList.add('fill');
  const empty = h('div', { class: 'empty-state', text: S.vibEmpty });
  const summary = h('div', { class: 'summary' });
  const banner = h('div', { class: 'banner banner-warn', hidden: true });
  const imagBanner = h('div', { class: 'banner banner-bad', hidden: true });
  const bFig = h('button', { class: 'btn btn-small btn-fig', type: 'button', text: S.saveFigure });
  bFig.addEventListener('click', () => saveSvgFigure(diagram.svg, 'vib_levels', { drop: '.hit' }));
  const hint = h('div', { class: 'diag-tools' }, h('span', { class: 'hint', style: 'margin-left:0', text: S.vibHint }), bFig);
  const box = h('div', { class: 'diagram-box', style: 'min-height:220px' });
  const harm = h('div', { class: 'harm-box', hidden: true });
  const tbody = h('tbody');
  const table = h('table', { class: 'data' },
    h('thead', { html: `<tr><th class="l">${esc(S.colMode)}</th><th>${esc(S.colFreq)}</th><th class="l">${esc(S.colIrrep)}</th><th>${esc(S.colIR)}</th><th>${esc(S.colRaman)}</th><th>${esc(S.colHnu)}</th><th>${esc(S.colRedMass)}</th><th>${esc(S.colForce)}</th></tr>` }),
    tbody);
  table.addEventListener('click', (e) => {
    const tr = e.target.closest('tr[data-mode]');
    if (tr) selectMode(Number(tr.getAttribute('data-mode')));
  });
  const det = h('details', { class: 'tbl' }, h('summary', { text: S.vibTable }), h('div', { class: 'tbl-scroll' }, table));
  const content = h('div', { style: 'display:flex;flex-direction:column;flex:1 1 auto;min-height:0' },
    summary, banner, imagBanner, hint, box, harm, det);
  page.append(empty, content);
  diagram = new VibDiagram(box, { onSelect: (m) => selectMode(m) });
  el = { empty, content, summary, banner, imagBanner, harm, tbody, det };
  on(['results', 'settings', 'structure'], render);
  on(['mode'], renderSel);
  render(state);
}

function render(st) {
  const vib = st.results.vibration;
  el.empty.hidden = !!vib;
  el.content.hidden = !vib;
  if (!vib) {
    diagram.setData(null);
    el.harm.hidden = true;
    return;
  }
  const stale = staleReason(vib);
  el.banner.hidden = !stale;
  el.banner.textContent = stale === 'structure' ? S.staleStructure : S.staleSettings;
  el.imagBanner.hidden = !vib.has_imaginary;
  el.imagBanner.textContent = vib.note || S.imaginary;
  const n = st.structure ? st.structure.natoms : null;
  const formula = vib.linear ? '3N − 5' : '3N − 6';
  const rows = [];
  rows.push([S.nModes, `<span class="num"><b>${vib.n_modes}</b></span> <span class="sub">(${formula}${n ? ` = ${3 * n} − ${vib.linear ? 5 : 6}` : ''})</span>`]);
  if (vib.gamma_vib_html || vib.gamma_vib) {
    rows.push([null, `<span class="num">${vib.gamma_vib_html ? safeHtml(vib.gamma_vib_html) : esc(vib.gamma_vib)}</span>`, S.gammaVib]);
  }
  rows.push([S.zpe, `<span class="num"><b>${esc(fmt(vib.zpe_ev, 4))} eV</b></span> <span class="sub num">(${esc(fmt(vib.zpe_kjmol, 1))} kJ/mol)</span>`]);
  rows.push([S.method, `<span class="badge-method">${esc(vib.method_label || '')}</span>`]);
  el.summary.innerHTML = rows.map(([k, v, kh]) => `<div class="k">${kh || esc(k)}</div><div class="v">${v}</div>`).join('');
  diagram.setData(vib, !!stale);
  diagram.setSelected(st.mode);
  if (tableFor !== vib) {
    tableFor = vib;
    el.tbody.innerHTML = vib.modes.map((m) => {
      const freq = m.imaginary ? `${fmt(Math.abs(m.freq_cm), 2)}i` : fmt(m.freq_cm, 2);
      return `<tr class="clickable${m.imaginary ? ' imag' : ''}" data-mode="${m.index}"><td class="l">${esc(m.label)}</td><td>${esc(freq)}</td>` +
        `<td class="l">${labelHtml(m.irrep || '')}</td><td>${mark(m.ir_active)}</td><td>${mark(m.raman_active)}</td>` +
        `<td>${esc(fmt(m.energy_ev, 4))}</td><td>${esc(fmt(m.reduced_mass_amu, 3))}</td><td>${esc(fmt(m.force_const_mdyne_A, 3))}</td></tr>`;
    }).join('');
  }
  renderSel(st);
}

function renderSel(st) {
  const vib = st.results.vibration;
  diagram.setSelected(st.mode);
  for (const tr of el.tbody.querySelectorAll('tr.sel')) tr.classList.remove('sel');
  if (!vib || st.mode === null || !vib.modes[st.mode]) {
    el.harm.hidden = true;
    return;
  }
  const m = vib.modes[st.mode];
  const tr = el.tbody.querySelector(`tr[data-mode="${st.mode}"]`);
  if (tr) tr.classList.add('sel');
  el.harm.hidden = false;
  const freq = m.imaginary ? `${fmt(Math.abs(m.freq_cm), 2)}i` : fmt(m.freq_cm, 2);
  el.harm.innerHTML = `<h4>${esc(S.harmonicTitle)}: ${esc(m.label)} ${labelHtml(m.irrep || '')} <span class="sub num" style="font-weight:400">${esc(freq)} cm⁻¹</span></h4>` +
    harmonicSvg(m, Math.max(240, (el.harm.clientWidth || 400) - 22));
}

export { t };
