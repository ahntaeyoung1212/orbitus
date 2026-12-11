// 3D viewer: wraps the vendored 3Dmol.js (global $3Dmol).
import { fmt } from './format.js';
import { dist, angle } from './geom.js';
import { isoMesh } from './isosurface.js';

const ACCENT = '#06A654';
const POS_COLOR = '#F2C200'; // positive lobe: yellow (VESTA convention)
const NEG_COLOR = '#1F5FD1'; // negative lobe: blue
const ARROW_COLOR = '#D9480F';
const AXIS_COLORS = { x: '#D7263D', y: '#2E9E44', z: '#1F5FD1' };

function qmul(a, b) {
  return [
    a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
    a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
    a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
    a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2],
  ];
}
function qaxis(ax, deg) {
  const hh = (deg * Math.PI) / 360;
  const s = Math.sin(hh);
  return [ax[0] * s, ax[1] * s, ax[2] * s, Math.cos(hh)];
}
// Default orientation: principal axis z points up, x towards the viewer, slightly tilted for depth.
const DEFAULT_Q = qmul(qmul(qaxis([0, 1, 0], -24), qaxis([1, 0, 0], 12)), [-0.5, -0.5, -0.5, 0.5]);

/** MDL molfile (V2000) text with the backend's bonds, so 3Dmol does not guess bonds. */
function toMolfile(atoms, bonds, name) {
  const p3 = (n) => String(n).padStart(3);
  const lines = [String(name || 'molecule').slice(0, 70), '  ORBITUS', ''];
  lines.push(`${p3(atoms.length)}${p3(bonds.length)}  0  0  0  0  0  0  0  0999 V2000`);
  for (const a of atoms) {
    const c = [a.x, a.y, a.z].map((v) => Number(v).toFixed(4).padStart(10)).join('');
    lines.push(`${c} ${String(a.el).padEnd(3)} 0  0  0  0  0  0  0  0  0  0  0  0`);
  }
  for (const b of bonds) lines.push(`${p3(b.i + 1)}${p3(b.j + 1)}  1  0  0  0  0  0  0`);
  lines.push('M  END', '$$$$');
  return lines.join('\n');
}

export class Viewer {
  constructor(el, callbacks) {
    this.el = el;
    this.cb = callbacks || {};
    this.v = $3Dmol.createViewer(el, { backgroundColor: 'white', antialias: true });
    this.model = null;
    this.atoms = []; // current displayed coordinates [[x,y,z]]
    this.elements = [];
    this.bonds = [];
    this.style = 'ballstick';
    this.showLabels = false;
    this.showAxes = false;
    this.labelObjs = [];
    this.axisObjs = [];
    this.picks = [];
    this.measureObjs = [];
    this.pickObjs = [];
    this.iso = { vol: null, shapes: [], value: 0.03, opacity: 0.85 };
    this.vib = null;
    this.vibArrows = [];
    this.raf = null;
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => this.resize()) : null;
    if (ro) ro.observe(el);
    else window.addEventListener('resize', () => this.resize());
  }

  resize() {
    try {
      this.v.resize();
      this.v.render();
    } catch (e) { /* not ready */ }
  }

  // ---------- structure ----------
  setStructure(structure, opts) {
    opts = opts || {};
    this.stopVibration();
    this.clearOrbital();
    this.clearMeasure();
    this.v.removeAllModels();
    this.v.removeAllShapes();
    this.v.removeAllLabels();
    this.labelObjs = [];
    this.axisObjs = [];
    this.model = null;
    if (!structure) {
      this.atoms = [];
      this.v.render();
      return;
    }
    this.elements = structure.atoms.map((a) => a.el);
    this.atoms = structure.atoms.map((a) => [a.x, a.y, a.z]);
    this.bonds = structure.bonds || [];
    this.model = this.v.addModel(toMolfile(structure.atoms, this.bonds, structure.name), 'sdf', { keepH: true });
    this.applyStyle();
    this.model.setClickable({}, true, (atom) => this.onAtomClick(atom));
    this.drawLabels();
    this.drawAxes();
    if (!opts.keepView) this.defaultView();
    this.orbitalFitted = !!opts.keepView;
    this.v.render();
  }

  applyStyle() {
    if (!this.model) return;
    const single = this.atoms.length === 1;
    let st;
    if (this.style === 'spacefill') st = { sphere: { scale: 1.0, colorscheme: 'Jmol' } };
    else if (this.style === 'stick') {
      st = { stick: { radius: 0.15, colorscheme: 'Jmol' } };
      if (single) st.sphere = { scale: 0.3, colorscheme: 'Jmol' };
    } else st = { stick: { radius: 0.13, colorscheme: 'Jmol' }, sphere: { scale: single ? 0.5 : 0.27, colorscheme: 'Jmol' } };
    this.model.setStyle({}, st);
  }

  setStyleMode(mode) {
    this.style = mode;
    this.applyStyle();
    this.v.render();
  }

  setLabels(on) {
    this.showLabels = on;
    this.drawLabels();
    this.v.render();
  }

  setAxes(on) {
    this.showAxes = on;
    this.drawAxes();
    this.v.render();
  }

  resetView() {
    if (!this.model) return;
    this.defaultView();
    this.v.render();
  }

  defaultView() {
    this.v.zoomTo();
    const cur = this.v.getView();
    this.v.setView([cur[0], cur[1], cur[2], cur[3], DEFAULT_Q[0], DEFAULT_Q[1], DEFAULT_Q[2], DEFAULT_Q[3]]);
    this.fitView(this.paddedAtoms(1.0), 0.5);
  }

  paddedAtoms(pad) {
    const offs = [[0, 0, 0], [pad, 0, 0], [-pad, 0, 0], [0, pad, 0], [0, -pad, 0], [0, 0, pad], [0, 0, -pad]];
    const pts = [];
    for (const p of this.atoms) for (const o of offs) pts.push({ x: p[0] + o[0], y: p[1] + o[1], z: p[2] + o[2] });
    return pts;
  }

  /** Corners of the box (Å) holding every voxel with |value| >= iso, or [] if unknown. */
  isoBox(vol, iso) {
    try {
      const n = vol.size;
      const d = vol.data;
      if (!n || !d || d.length !== n.x * n.y * n.z) return [];
      let i0 = Infinity; let i1 = -1; let j0 = Infinity; let j1 = -1; let k0 = Infinity; let k1 = -1;
      let idx = 0;
      for (let i = 0; i < n.x; i++) {
        for (let j = 0; j < n.y; j++) {
          for (let k = 0; k < n.z; k++, idx++) {
            const v = d[idx];
            if (v >= iso || v <= -iso) {
              if (i < i0) i0 = i;
              if (i > i1) i1 = i;
              if (j < j0) j0 = j;
              if (j > j1) j1 = j;
              if (k < k0) k0 = k;
              if (k > k1) k1 = k;
            }
          }
        }
      }
      if (i1 < 0) return [];
      const pts = [];
      for (const i of [i0, i1]) {
        for (const j of [j0, j1]) {
          for (const k of [k0, k1]) {
            if (vol.matrix) {
              const p = new $3Dmol.Vector3(i, j, k).applyMatrix4(vol.matrix);
              pts.push({ x: p.x, y: p.y, z: p.z });
            } else {
              pts.push({ x: vol.origin.x + i * vol.unit.x, y: vol.origin.y + j * vol.unit.y, z: vol.origin.z + k * vol.unit.z });
            }
          }
        }
      }
      return pts;
    } catch (e) {
      return [];
    }
  }

  /**
   * Zoom (keeping centre and orientation) so that the points (Å) span about frac
   * of the viewer height and at most 85 % of its width.
   */
  fitView(pts, frac) {
    if (!this.model || !pts.length) return;
    const W = this.el.clientWidth;
    const H = this.el.clientHeight;
    if (!(W > 0 && H > 0)) return;
    for (let it = 0; it < 3; it++) {
      const sc = this.v.modelToScreen(pts);
      let x0 = Infinity; let x1 = -Infinity; let y0 = Infinity; let y1 = -Infinity;
      for (const q of sc) {
        if (q.x < x0) x0 = q.x;
        if (q.x > x1) x1 = q.x;
        if (q.y < y0) y0 = q.y;
        if (q.y > y1) y1 = q.y;
      }
      const w = x1 - x0;
      const hh = y1 - y0;
      if (!(w > 0 && hh > 0) || !isFinite(w + hh)) return;
      const k = Math.min((frac * H) / hh, (0.85 * W) / w);
      if (Math.abs(k - 1) < 0.03) return;
      this.v.zoom(k);
    }
  }

  drawLabels() {
    for (const l of this.labelObjs) this.v.removeLabel(l);
    this.labelObjs = [];
    if (!this.showLabels || !this.model) return;
    this.atoms.forEach((p, i) => {
      this.labelObjs.push(this.v.addLabel(`${this.elements[i]}${i + 1}`, {
        position: { x: p[0], y: p[1], z: p[2] },
        fontSize: 12, fontColor: '#111', backgroundColor: '#ffffff', backgroundOpacity: 0.8,
        borderThickness: 0, inFront: true, alignment: 'center', font: 'sans-serif',
      }));
    });
  }

  drawAxes() {
    for (const o of this.axisObjs) {
      if (o.kind === 'shape') this.v.removeShape(o.obj);
      else this.v.removeLabel(o.obj);
    }
    this.axisObjs = [];
    if (!this.showAxes || !this.model) return;
    let r = 0;
    for (const p of this.atoms) r = Math.max(r, Math.hypot(p[0], p[1], p[2]));
    const L = r + 1.4;
    const ends = { x: [L, 0, 0], y: [0, L, 0], z: [0, 0, L] };
    for (const k of ['x', 'y', 'z']) {
      const e = ends[k];
      const shape = this.v.addArrow({
        start: { x: 0, y: 0, z: 0 }, end: { x: e[0], y: e[1], z: e[2] },
        radius: 0.035, radiusRatio: 2.6, mid: 0.88, color: AXIS_COLORS[k],
      });
      this.axisObjs.push({ kind: 'shape', obj: shape });
      const lab = this.v.addLabel(k, {
        position: { x: e[0] * 1.07, y: e[1] * 1.07, z: e[2] * 1.07 },
        fontSize: 14, fontColor: AXIS_COLORS[k], showBackground: false, inFront: true, alignment: 'center',
        font: 'sans-serif',
      });
      this.axisObjs.push({ kind: 'label', obj: lab });
    }
  }

  /** Replace displayed coordinates (same atoms, same bonds). coords: [[x,y,z]]. */
  setCoords(coords, opts) {
    if (!this.model || !coords || coords.length !== this.atoms.length) return;
    this.model.setCoordinates([coords.map((c) => [Number(c[0]), Number(c[1]), Number(c[2])])], 'array');
    this.atoms = coords.map((c) => [c[0], c[1], c[2]]);
    if (!(opts && opts.fast)) {
      this.clearMeasure();
      this.drawLabels();
    }
    this.v.render();
  }

  // ---------- measurement ----------
  onAtomClick(atom) {
    if (this.vib) return;
    const i = atom.index;
    if (i === undefined || i === null) return;
    const last = this.picks[this.picks.length - 1];
    if (last === i || this.picks.length >= 3) {
      this.picks = [];
    }
    if (last === i) {
      this.clearPickMarks();
      this.v.render();
      return;
    }
    if (this.picks.length === 0) this.clearPickMarks();
    this.picks.push(i);
    const p = this.atoms[i];
    this.pickObjs.push(this.v.addSphere({ center: { x: p[0], y: p[1], z: p[2] }, radius: 0.5, color: ACCENT, opacity: 0.45 }));
    const n = this.picks.length;
    if (n >= 2) {
      const a = this.atoms[this.picks[n - 2]];
      const b = this.atoms[this.picks[n - 1]];
      this.measureObjs.push({ kind: 'shape', obj: this.v.addCylinder({
        start: { x: a[0], y: a[1], z: a[2] }, end: { x: b[0], y: b[1], z: b[2] },
        radius: 0.03, color: ACCENT, dashed: true, dashLength: 0.12, gapLength: 0.1, fromCap: 1, toCap: 1,
      }) });
      this.measureObjs.push({ kind: 'label', obj: this.v.addLabel(`${fmt(dist(a, b), 4)} Å`, {
        position: { x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, z: (a[2] + b[2]) / 2 },
        fontSize: 13, fontColor: '#ffffff', backgroundColor: ACCENT, backgroundOpacity: 0.95,
        inFront: true, alignment: 'center', font: 'sans-serif',
      }) });
    }
    if (n === 3) {
      const [a, b, c] = this.picks.map((k) => this.atoms[k]);
      const ang = angle(a, b, c);
      this.measureObjs.push({ kind: 'label', obj: this.v.addLabel(`${fmt(ang, 2)}°`, {
        position: { x: b[0], y: b[1], z: b[2] },
        fontSize: 13, fontColor: '#ffffff', backgroundColor: '#1f2a33', backgroundOpacity: 0.92,
        inFront: true, alignment: 'bottomCenter', font: 'sans-serif',
      }) });
    }
    if (this.cb.onMeasure) this.cb.onMeasure(this.picks.slice());
    this.v.render();
  }

  clearPickMarks() {
    for (const s of this.pickObjs) this.v.removeShape(s);
    this.pickObjs = [];
  }

  clearMeasure() {
    this.clearPickMarks();
    for (const o of this.measureObjs) {
      if (o.kind === 'shape') this.v.removeShape(o.obj);
      else this.v.removeLabel(o.obj);
    }
    this.measureObjs = [];
    this.picks = [];
    if (this.v) this.v.render();
  }

  // ---------- orbital ----------
  showOrbital(cubeText, opts) {
    this.stopVibration();
    this.clearOrbital();
    this.iso.vol = new $3Dmol.VolumeData(cubeText, 'cube');
    if (opts) {
      if (opts.value !== undefined) this.iso.value = opts.value;
      if (opts.opacity !== undefined) this.iso.opacity = opts.opacity;
    }
    // first orbital of a structure: zoom out a little so the lobes fit (later ones keep the user's view)
    if (!this.orbitalFitted) {
      this.orbitalFitted = true;
      this.fitView(this.paddedAtoms(0.6).concat(this.isoBox(this.iso.vol, this.iso.value)), 0.55);
    }
    this.drawIso();
  }

  /**
   * Grid of a parsed cube for isoMesh: data, size and the position of grid point (i, j, k)
   * = origin + (i, j, k) * unit in Å. Our cubes are orthogonal; 3Dmol keeps the cube axes as
   * a matrix (index -> Å), which is then diagonal.
   */
  isoGrid(vol) {
    const n = vol.size;
    let origin = [vol.origin.x, vol.origin.y, vol.origin.z];
    let unit = [vol.unit.x, vol.unit.y, vol.unit.z];
    if (vol.matrix) {
      const e = vol.matrix.elements; // column-major
      const off = Math.max(Math.abs(e[1]), Math.abs(e[2]), Math.abs(e[4]), Math.abs(e[6]), Math.abs(e[8]), Math.abs(e[9]));
      if (off > 1e-6 * Math.max(Math.abs(e[0]), Math.abs(e[5]), Math.abs(e[10]))) {
        console.warn('isosurface: non-orthogonal cube axes are not supported');
      }
      origin = [e[12], e[13], e[14]];
      unit = [e[0], e[5], e[10]];
    }
    return { data: vol.data, nx: n.x, ny: n.y, nz: n.z, origin, unit };
  }

  /** The two lobes (psi = +iso yellow, psi = -iso blue) as custom meshes (isosurface.js). */
  drawIso() {
    for (const s of this.iso.shapes) this.v.removeShape(s);
    this.iso.shapes = [];
    if (!this.iso.vol) return;
    const g = this.isoGrid(this.iso.vol);
    for (const [sign, color] of [[1, POS_COLOR], [-1, NEG_COLOR]]) {
      const m = isoMesh(g.data, g.nx, g.ny, g.nz, g.origin, g.unit, sign * this.iso.value);
      if (!m.indices.length) continue;
      const V = m.vertices;
      const N = m.normals;
      const nv = V.length / 3;
      const vertexArr = new Array(nv);
      const normalArr = new Array(nv);
      let cx = 0; let cy = 0; let cz = 0;
      for (let i = 0, o = 0; i < nv; i++, o += 3) {
        vertexArr[i] = { x: V[o], y: V[o + 1], z: V[o + 2] };
        normalArr[i] = { x: N[o], y: N[o + 1], z: N[o + 2] };
        cx += V[o]; cy += V[o + 1]; cz += V[o + 2];
      }
      const shape = this.v.addCustom({ vertexArr, normalArr, faceArr: m.indices, color, opacity: this.iso.opacity });
      // bounding sphere of the lobe (addCustom leaves it empty for non-clickable shapes)
      cx /= nv; cy /= nv; cz /= nv;
      let r2 = 0;
      for (let o = 0; o < V.length; o += 3) r2 = Math.max(r2, (V[o] - cx) ** 2 + (V[o + 1] - cy) ** 2 + (V[o + 2] - cz) ** 2);
      if (shape.boundingSphere) {
        shape.boundingSphere.center = new $3Dmol.Vector3(cx, cy, cz);
        shape.boundingSphere.radius = Math.sqrt(r2);
      }
      this.iso.shapes.push(shape);
    }
    this.v.render();
  }

  setIso(value, opacity) {
    if (value !== undefined && value !== null) this.iso.value = value;
    if (opacity !== undefined && opacity !== null) this.iso.opacity = opacity;
    this.drawIso();
  }

  clearOrbital() {
    for (const s of this.iso.shapes) this.v.removeShape(s);
    this.iso.shapes = [];
    this.iso.vol = null;
    if (this.v) this.v.render();
  }

  // ---------- vibration ----------
  /** disp: [[dx,dy,dz]] per atom (max length 1). amplitude in Å, speed in cycles per second. */
  startVibration(disp, opts) {
    this.stopVibration();
    this.clearOrbital();
    this.clearMeasure();
    if (!this.model || !disp || disp.length !== this.atoms.length) return;
    this.vib = {
      base: this.atoms.map((p) => p.slice()),
      disp,
      amplitude: opts.amplitude,
      speed: opts.speed,
      arrows: !!opts.arrows,
      playing: true,
      phase: 0,
      lastT: null,
    };
    this.drawVibArrows();
    // Frames come from rAF; a slower timer keeps the mode moving where WebKit pauses rAF
    // (occluded or background window), so the animation never just freezes.
    let gen = 0;
    const schedule = () => {
      const my = ++gen;
      const fire = (t) => { if (my === gen) tick(typeof t === 'number' ? t : performance.now()); };
      this.raf = requestAnimationFrame(fire);
      this.vibTimer = setTimeout(fire, 120);
    };
    const tick = (now) => {
      if (!this.vib) return;
      clearTimeout(this.vibTimer);
      schedule();
      const vb = this.vib;
      if (vb.lastT === null) vb.lastT = now;
      const dt = Math.min(0.1, (now - vb.lastT) / 1000);
      if (dt < 1 / 40) return; // ~40 fps is enough
      vb.lastT = now;
      if (!vb.playing) return;
      vb.phase = (vb.phase + 2 * Math.PI * vb.speed * dt) % (2 * Math.PI);
      this.applyVibPhase();
    };
    schedule();
  }

  applyVibPhase() {
    const vb = this.vib;
    if (!vb) return;
    const s = vb.amplitude * Math.sin(vb.phase);
    const coords = vb.base.map((p, i) => [p[0] + s * vb.disp[i][0], p[1] + s * vb.disp[i][1], p[2] + s * vb.disp[i][2]]);
    this.model.setCoordinates([coords], 'array');
    this.v.render();
  }

  drawVibArrows() {
    for (const s of this.vibArrows) this.v.removeShape(s);
    this.vibArrows = [];
    const vb = this.vib;
    if (!vb || !vb.arrows) return;
    const L = Math.max(0.7, vb.amplitude * 2.4);
    vb.base.forEach((p, i) => {
      const d = vb.disp[i];
      const len = Math.hypot(d[0], d[1], d[2]);
      if (len < 0.06) return;
      this.vibArrows.push(this.v.addArrow({
        start: { x: p[0], y: p[1], z: p[2] },
        end: { x: p[0] + L * d[0], y: p[1] + L * d[1], z: p[2] + L * d[2] },
        radius: 0.05, radiusRatio: 2.2, mid: 0.72, color: ARROW_COLOR,
      }));
    });
  }

  setVibration(opts) {
    const vb = this.vib;
    if (!vb) return;
    if (opts.amplitude !== undefined) vb.amplitude = opts.amplitude;
    if (opts.speed !== undefined) vb.speed = opts.speed;
    if (opts.arrows !== undefined && opts.arrows !== vb.arrows) vb.arrows = opts.arrows;
    if (opts.amplitude !== undefined || opts.arrows !== undefined) this.drawVibArrows();
    if (opts.playing !== undefined) {
      vb.playing = opts.playing;
      vb.lastT = null;
    }
    if (!vb.playing) this.applyVibPhase();
    else this.v.render();
  }

  stopVibration() {
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = null;
    clearTimeout(this.vibTimer);
    if (this.vib) {
      for (const s of this.vibArrows) this.v.removeShape(s);
      this.vibArrows = [];
      const base = this.vib.base;
      this.vib = null;
      if (this.model) {
        this.model.setCoordinates([base], 'array');
        this.v.render();
      }
    }
  }
}
