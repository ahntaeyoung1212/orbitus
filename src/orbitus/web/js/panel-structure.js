// Tab 「構造」: point group, bonds, angles, coordinates, optimisation result.
import { S, t } from './strings.js';
import { h, esc, fmt, fmtExp, fmtSigned, safeHtml, atomName } from './format.js';
import { state, on } from './store.js';
import { exportFile, setTrajStep, trajectoryFrames } from './actions.js';
import { copyText, toast } from './ui.js';
import { linePlot } from './plot.js';
import { dist } from './geom.js';

let el = {};

export function initStructure() {
  const page = document.getElementById('page-structure');
  const empty = h('div', { class: 'empty-state', text: S.structureEmpty });
  const opt = h('div', { class: 'card', hidden: true });
  const sym = h('div', { class: 'card' });
  const bonds = h('div', { class: 'card' });
  const copyBtn = h('button', { class: 'btn btn-small', type: 'button', text: S.copy });
  const saveBtn = h('button', { class: 'btn btn-small', type: 'button', text: S.saveXyz });
  copyBtn.addEventListener('click', async () => {
    const s = state.structure;
    if (!s) return;
    const txt = [String(s.natoms), s.name].concat(s.atoms.map((a) => `${a.el.padEnd(2)} ${fmtPlain(a.x)} ${fmtPlain(a.y)} ${fmtPlain(a.z)}`)).join('\n') + '\n';
    const ok = await copyText(txt);
    toast(ok ? S.copied : S.unknownError, { kind: ok ? 'ok' : 'error' });
  });
  saveBtn.addEventListener('click', () => exportFile({ what: 'structure_xyz' }));
  const coordsBody = h('div', { class: 'tbl-scroll', style: 'max-height:260px' });
  const coords = h('div', { class: 'card' },
    h('h3', null, h('span', { text: S.coordsTitle }), h('span', { style: 'display:flex;gap:6px' }, copyBtn, saveBtn)),
    coordsBody);
  const content = h('div', null, opt, sym, bonds, coords);
  page.append(empty, content);
  el = { empty, content, opt, sym, bonds, coordsBody };
  on(['structure', 'results'], render);
  on(['trajStep'], renderTraj);
  render(state);
}

function fmtPlain(x) {
  return Number(x).toFixed(6).padStart(11);
}

function render(st) {
  const s = st.structure;
  el.empty.hidden = !!s;
  el.content.hidden = !s;
  if (!s) return;
  const pg = s.point_group || {};
  const kv = [];
  kv.push([S.pointGroup, `<span class="pg-big">${safeHtml(pg.label_html || pg.schoenflies || '')}</span>${pg.order ? ` <span class="sub">(${esc(S.order)} ${pg.order})</span>` : ''}`]);
  kv.push([S.symmetrized, pg.symmetrized ? esc(S.symYes) : esc(S.symNo)]);
  if (pg.symmetrized) kv.push([S.maxShift, `<span class="num">${fmtExp(pg.max_shift)} Å</span>`]);
  kv.push([S.tolerance, `<span class="num">${esc(String(pg.tolerance))}</span>`]);
  let html = `<h3>${esc(S.symmetryTitle)}</h3><div class="kv">${kv.map(([k, v]) => `<div class="k">${esc(k)}</div><div class="v">${v}</div>`).join('')}</div>`;
  if (pg.note) html += `<div class="banner banner-info" style="margin-top:8px">${esc(pg.note)}</div>`;
  if (s.warnings && s.warnings.length) html += s.warnings.map((w) => `<div class="banner banner-warn" style="margin-top:6px">${esc(S.warnings)}: ${esc(w)}</div>`).join('');
  el.sym.innerHTML = html;

  // bonds and angles (with before -> after after an optimisation)
  const optRes = st.results.optimize;
  const before = optRes && optRes.structure && optRes.structure.revision === s.revision && optRes.trajectory && optRes.trajectory.length
    ? optRes.trajectory[0].coords : null;
  let b = `<h3>${esc(S.bondsTitle)}</h3>`;
  if (!s.bonds || !s.bonds.length) b += `<div class="sub">${esc(S.noBonds)}</div>`;
  else {
    b += `<table class="data"><thead><tr><th class="l"></th>${before ? `<th>${esc(S.before)}</th><th></th>` : ''}<th>${before ? esc(S.after) : ''} (Å)</th>${before ? '<th>Δ</th>' : ''}</tr></thead><tbody>`;
    for (const bd of s.bonds) {
      const name = `${atomName(s.atoms, bd.i)}–${atomName(s.atoms, bd.j)}`;
      if (before) {
        const d0 = dist(before[bd.i], before[bd.j]);
        const dd = bd.length - d0;
        b += `<tr><td class="l">${esc(name)}</td><td>${esc(fmt(d0, 4))}</td><td class="arrow-r">→</td><td><b>${esc(fmt(bd.length, 4))}</b></td><td class="${dd > 0 ? 'delta-pos' : 'delta-neg'}">${esc(fmtSigned(dd, 4))}</td></tr>`;
      } else {
        b += `<tr><td class="l">${esc(name)}</td><td>${esc(fmt(bd.length, 4))}</td></tr>`;
      }
    }
    b += '</tbody></table>';
  }
  b += `<h3 style="margin-top:10px">${esc(S.anglesTitle)}</h3>`;
  if (!s.angles || !s.angles.length) b += `<div class="sub">${esc(S.noAngles)}</div>`;
  else {
    b += '<table class="data"><tbody>';
    for (const a of s.angles) {
      b += `<tr><td class="l">${esc(`${atomName(s.atoms, a.i)}–${atomName(s.atoms, a.j)}–${atomName(s.atoms, a.k)}`)}</td><td>${esc(fmt(a.angle, 2))}°</td></tr>`;
    }
    b += '</tbody></table>';
  }
  el.bonds.innerHTML = b;

  // coordinates
  let c = `<table class="data"><thead><tr><th class="l">#</th><th class="l"></th><th>x</th><th>y</th><th>z</th></tr></thead><tbody>`;
  s.atoms.forEach((a, i) => {
    c += `<tr><td class="l">${i + 1}</td><td class="l"><b>${esc(a.el)}</b></td><td>${esc(fmt(a.x, 6))}</td><td>${esc(fmt(a.y, 6))}</td><td>${esc(fmt(a.z, 6))}</td></tr>`;
  });
  c += '</tbody></table>';
  el.coordsBody.innerHTML = c;

  renderOpt(st);
}

function renderOpt(st) {
  const o = st.results.optimize;
  el.opt.hidden = !o;
  if (!o) return;
  const traj = o.trajectory || [];
  const kv = [
    [S.converged, o.converged ? `<span class="badge-ok">${esc(S.optConverged)}</span>` : `<span class="badge-bad">${esc(S.optNotConverged)}</span>`],
    [S.nSteps, `<span class="num">${o.n_steps}</span>`],
    [S.energyChange, `<span class="num"><b>${esc(fmtSigned(o.energy_change_ev, 6))} eV</b></span>`],
  ];
  if (o.scf) kv.push([S.totalEnergy, `<span class="num">${esc(fmt(o.scf.e_tot_ev, 6))} eV</span>`]);
  let html = `<h3>${esc(S.optTitle)}</h3><div class="kv">${kv.map(([k, v]) => `<div class="k">${esc(k)}</div><div class="v">${v}</div>`).join('')}</div>`;
  if (o.note) html += `<div class="banner banner-info" style="margin-top:6px">${esc(o.note)}</div>`;
  if (o.saved_xyz) html += `<div class="sub" style="font-size:12px;margin-top:4px;word-break:break-all">${esc(o.saved_xyz)}</div>`;
  html += `<div class="jc-plot-title" style="margin-top:8px">${esc(S.plotOpt)}</div><div class="opt-plot"></div>`;
  html += `<div class="jc-plot-title" style="margin-top:6px">${esc(S.replay)}</div>`;
  html += `<div class="traj-row"><input type="range" min="0" max="${Math.max(0, traj.length - 1)}" step="1" value="${traj.length - 1}"><span class="val"></span></div>`;
  el.opt.innerHTML = html;
  const range = el.opt.querySelector('input[type=range]');
  range.addEventListener('input', () => setTrajStep(Number(range.value)));
  el.optRange = range;
  el.optVal = el.opt.querySelector('.traj-row .val');
  el.optPlot = el.opt.querySelector('.opt-plot');
  renderTraj(st);
}

function renderTraj(st) {
  const o = st.results.optimize;
  if (!o || !el.optRange) return;
  const traj = o.trajectory || [];
  const k = st.trajStep === null ? traj.length - 1 : st.trajStep;
  if (Number(el.optRange.value) !== k) el.optRange.value = k;
  const e = traj[k] ? traj[k].energy_ev : null;
  el.optVal.textContent = `${t('trajStep', { i: k, n: traj.length - 1 })}${e !== null ? `  ${fmt(e, 4)} eV` : ''}`;
  const pts = traj.map((s) => ({ x: s.step, y: s.energy_ev }));
  el.optPlot.innerHTML = linePlot(pts, { width: 400, height: 120, highlight: k });
  trajectoryFrames();
}
