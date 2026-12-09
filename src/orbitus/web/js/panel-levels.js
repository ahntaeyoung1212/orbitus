// Tab 「エネルギー準位」: summary, level diagram, orbital table.
import { S } from './strings.js';
import { h, esc, fmt, labelHtml, multName } from './format.js';
import { state, on, staleReason } from './store.js';
import { selectOrbital } from './actions.js';
import { LevelDiagram } from './leveldiagram.js';
import { saveSvgFigure } from './figure.js';

let el = {};
let diagram = null;
let tableFor = null;

export function initLevels() {
  const page = document.getElementById('page-levels');
  page.classList.add('fill');
  const empty = h('div', { class: 'empty-state', text: S.levelsEmpty });
  const summary = h('div', { class: 'summary' });
  const banner = h('div', { class: 'banner banner-warn', hidden: true });
  const convBanner = h('div', { class: 'banner banner-bad', hidden: true, text: S.notConvergedWarn });
  const ccBanner = h('div', { class: 'banner banner-bad', hidden: true, text: S.ccNotConverged });
  const corrNote = h('div', { class: 'corr-note', hidden: true, text: S.corrOrbitalNote });
  const noteBanner = h('div', { class: 'banner banner-info', hidden: true });
  const bAll = h('button', { class: 'btn btn-small', type: 'button', text: S.viewAll });
  const bVal = h('button', { class: 'btn btn-small', type: 'button', text: S.viewValence });
  bAll.addEventListener('click', () => diagram.setAll());
  bVal.addEventListener('click', () => diagram.setValence());
  const bFig = h('button', { class: 'btn btn-small btn-fig', type: 'button', text: S.saveFigure });
  bFig.addEventListener('click', () => saveSvgFigure(diagram.svg, 'levels', { drop: '.hit' }));
  const tools = h('div', { class: 'diag-tools' }, bVal, bAll, h('span', { class: 'hint', text: S.levelsHint }), bFig);
  const box = h('div', { class: 'diagram-box' });
  const tbody = h('tbody');
  const thead = h('thead');
  const table = h('table', { class: 'data' }, thead, tbody);
  table.addEventListener('click', (e) => {
    const tr = e.target.closest('tr[data-idx]');
    if (tr) selectOrbital({ channel: tr.getAttribute('data-ch'), index: Number(tr.getAttribute('data-idx')) });
  });
  const det = h('details', { class: 'tbl' }, h('summary', { text: S.orbitalTable }), h('div', { class: 'tbl-scroll' }, table));
  const content = h('div', { style: 'display:flex;flex-direction:column;flex:1 1 auto;min-height:0' },
    summary, corrNote, convBanner, ccBanner, banner, noteBanner, tools, box, det);
  page.append(empty, content);
  diagram = new LevelDiagram(box, { onSelect: (sel) => selectOrbital(sel) });
  el = { empty, content, summary, banner, convBanner, ccBanner, corrNote, noteBanner, tbody, thead, det };
  det.addEventListener('toggle', () => render(state));
  on(['results', 'settings', 'structure'], render);
  on(['orbital'], (st) => {
    diagram.setSelected(st.orbital);
    markTable(st);
  });
  render(state);
}

function render(st) {
  const scf = st.results.scf;
  el.empty.hidden = !!scf;
  el.content.hidden = !scf;
  if (!scf) {
    diagram.setData(null);
    return;
  }
  const stale = staleReason(scf);
  el.banner.hidden = !stale;
  el.banner.textContent = stale === 'structure' ? S.staleStructure : S.staleSettings;
  const corr = scf.correlation || null;
  el.ccBanner.hidden = !(corr && corr.converged === false);
  el.convBanner.hidden = scf.converged !== false || !!(corr && corr.converged === false);
  el.corrNote.hidden = !corr;
  const notes = [];
  if (scf.symmetry_note) notes.push(scf.symmetry_note);
  if (!scf.lumo) notes.push(S.noLumo);
  el.noteBanner.hidden = !notes.length;
  el.noteBanner.textContent = notes.join(' ');
  // summary
  const rows = [];
  const conv = scf.converged === false
    ? `<span class="badge-bad">${esc(S.notConverged)}</span>`
    : `<span class="badge-ok">${esc(S.converged)}</span>`;
  if (corr) {
    rows.push([`${S.totalEnergy} (${corr.label})`, `<span class="big num">${esc(fmt(scf.e_tot_ev, 6))} eV</span> <span class="sub num">${esc(fmt(scf.e_tot_ha, 8))} Hartree</span>`]);
    rows.push([S.refEnergy, `<span class="num">${esc(fmt(corr.e_ref_ev, 6))} eV</span> <span class="sub num">${esc(fmt(corr.e_ref_ha, 8))} Hartree</span>`]);
    rows.push([S.corrEnergy, `<span class="num"><b>${esc(fmt(corr.e_corr_ev, 6))} eV</b></span> <span class="sub num">${esc(fmt(corr.e_corr_ha, 8))} Hartree</span>`]);
    if (corr.e_t_ev !== null && corr.e_t_ev !== undefined) {
      rows.push([`${S.tripleCorr}`, `<span class="num">${esc(fmt(corr.e_t_ev, 6))} eV</span> <span class="sub num">${esc(fmt(corr.e_t_ha, 8))} Hartree</span>`]);
    }
    rows.push([S.method, `<span class="badge-method">${esc(corr.label)}</span><span class="sub">${esc(S.reference)} ${esc(scf.method_label)}</span> ${conv}<span class="sub">${esc(basisLabel(scf.settings))}</span>`]);
  } else {
    rows.push([S.totalEnergy, `<span class="big num">${esc(fmt(scf.e_tot_ev, 6))} eV</span><br><span class="sub num">${esc(fmt(scf.e_tot_ha, 8))} Hartree</span>`]);
    const tl = scf.theory_label && scf.theory_label !== 'HF' && scf.method_label.indexOf(scf.theory_label) < 0 ? ` ${scf.theory_label}` : '';
    rows.push([S.method, `<span class="badge-method">${esc(scf.method_label + tl)}</span>${conv}<span class="sub">${esc(basisLabel(scf.settings))}</span>`]);
  }
  const open = (scf.settings && scf.settings.spin) || scf.channels.length > 1;
  if (open) {
    const m = Math.round(scf.multiplicity || (scf.settings.spin + 1));
    rows.push([`${S.s2}，${S.multShort}`, `<span class="num">${esc(fmt(scf.s2, 4))}</span>，<span class="num">${esc(fmt(scf.multiplicity, 3))}</span> <span class="sub">(${esc(multName(m))})</span>`]);
  }
  if (scf.gap_ev !== null && scf.gap_ev !== undefined) {
    rows.push([S.gap, `<span class="num"><b>${esc(fmt(scf.gap_ev, 4))} eV</b></span>`]);
  }
  if (scf.dipole_debye && scf.dipole_debye.length >= 4) {
    const d = scf.dipole_debye;
    rows.push([S.dipole, `<span class="num">${esc(fmt(d[3], 4))} D</span> <span class="sub num">(${d.slice(0, 3).map((x) => esc(fmt(x, 3))).join(', ')})</span>`]);
  }
  // a long label such as 「全エネルギー (CCSD(T))」 may break before the parenthesis, never inside a word
  const keyHtml = (k) => String(k).split(' (').map((x, i) => `<span class="nw">${esc(i ? `(${x}` : x)}</span>`).join(' ');
  el.summary.innerHTML = rows.map(([k, v]) => `<div class="k">${keyHtml(k)}</div><div class="v">${v}</div>`).join('');
  diagram.setData(scf, !!stale);
  diagram.setSelected(st.orbital);
  if (el.det.open) renderTable(st);
}

function basisLabel(settings) {
  if (!settings) return '';
  const b = (state.meta.basis_sets || []).find((x) => x.id === settings.basis);
  return ` / ${b ? b.label : settings.basis}`;
}

function renderTable(st) {
  const scf = st.results.scf;
  if (!scf) return;
  if (tableFor !== scf) {
    tableFor = scf;
    const multi = scf.channels.length > 1;
    el.thead.innerHTML = `<tr>${multi ? '<th class="l">スピン</th>' : ''}<th>${esc(S.colIndex)}</th><th class="l">${esc(S.colLabel)}</th><th>${esc(S.colEnergyHa)}</th><th>${esc(S.colEnergyEv)}</th><th>${esc(S.colOcc)}</th></tr>`;
    let html = '';
    for (const ch of scf.channels) {
      const orbs = scf.orbitals[ch] || [];
      for (const o of orbs) {
        const isHomo = scf.homo && scf.homo.channel === ch && scf.homo.index === o.index;
        const cls = ['clickable', o.occ > 0 ? '' : 'virt', isHomo ? 'homo' : ''].join(' ');
        const chName = ch === 'alpha' ? 'α' : ch === 'beta' ? 'β' : '';
        html += `<tr class="${cls}" data-ch="${ch}" data-idx="${o.index}">${multi ? `<td class="l">${chName}</td>` : ''}` +
          `<td>${o.index}</td><td class="l">${labelHtml(o.label || '')}</td>` +
          `<td>${esc(fmt(o.energy_ha, 6))}</td><td>${esc(fmt(o.energy_ev, 4))}</td><td>${esc(fmt(o.occ, o.occ % 1 ? 3 : 1))}</td></tr>`;
      }
    }
    el.tbody.innerHTML = html;
  }
  markTable(st);
}

function markTable(st) {
  const sel = st.orbital;
  for (const tr of el.tbody.querySelectorAll('tr.sel')) tr.classList.remove('sel');
  if (!sel) return;
  const tr = el.tbody.querySelector(`tr[data-ch="${sel.channel}"][data-idx="${sel.index}"]`);
  if (tr) {
    tr.classList.add('sel');
    if (el.det.open && tr.scrollIntoView) tr.scrollIntoView({ block: 'nearest' });
  }
}

export function levelDiagram() { return diagram; }
