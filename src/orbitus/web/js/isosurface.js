// Isosurface of a scalar field on an orthogonal grid. Pure functions, no DOM, no $3Dmol
// (so that it also runs under node for the tests).
//
// Method: marching tetrahedra. Every grid cell is cut into 6 tetrahedra that share the
// cell's main diagonal (Kuhn / Freudenthal decomposition); every face of a cell is then
// cut by the diagonal from its lowest to its highest corner, the same in both cells that
// share the face, so the surface is watertight (no ambiguous cases, unlike the classic
// marching-cubes table). The crossing point on each grid edge is found by linear
// interpolation of the field; each crossed edge gives exactly one vertex (indexed mesh).
// Normals come from the gradient of the field (central differences, one-sided at the box
// faces), interpolated along the edge, and point out of the lobe: along -grad psi for
// the surface at +iso, along +grad psi for the surface at -iso. The triangle winding is
// counter-clockwise seen from outside, i.e. it agrees with the normals.

// cell corner c (0..7): offset (c & 1, (c >> 1) & 1, (c >> 2) & 1) along (x, y, z)
// the 6 tetrahedra: 0 -> one axis -> two axes -> 7 (all permutations of the axes)
const TETS = [];
for (const [a, b] of [[1, 2], [1, 4], [2, 1], [2, 4], [4, 1], [4, 2]]) TETS.push([0, a, a | b, 7]);

function cornerPos(c) {
  return [c & 1, (c >> 1) & 1, (c >> 2) & 1];
}
function sub(a, b) { return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }
function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
function dot(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }

// CASES[t * 16 + mask]: flat list of triangles; each vertex is an edge given as
// (lower corner, higher corner) of the cell, the lower corner's bits a subset of the
// higher one's. mask bit m is set when corner TETS[t][m] is inside (field > level).
// The order of each triangle is fixed once here (with the crossing points at the edge
// midpoints) so that its normal points from the inside corners to the outside ones;
// it does not depend on where the crossings actually are, so neighbouring triangles
// always agree.
const CASES = (() => {
  const out = [];
  for (let t = 0; t < 6; t++) {
    const tc = TETS[t];
    for (let mask = 0; mask < 16; mask++) {
      const ins = [];
      const outs = [];
      for (let m = 0; m < 4; m++) (mask >> m) & 1 ? ins.push(tc[m]) : outs.push(tc[m]);
      const edge = (p, q) => (p < q ? [p, q] : [q, p]); // subset order == numeric order here
      let polys = [];
      if (ins.length === 1) polys = [[edge(ins[0], outs[0]), edge(ins[0], outs[1]), edge(ins[0], outs[2])]];
      else if (ins.length === 3) polys = [[edge(outs[0], ins[0]), edge(outs[0], ins[1]), edge(outs[0], ins[2])]];
      else if (ins.length === 2) {
        const [a, b] = ins;
        const [c, d] = outs;
        const q = [edge(a, c), edge(a, d), edge(b, d), edge(b, c)]; // a cycle around the quad
        polys = [[q[0], q[1], q[2]], [q[0], q[2], q[3]]];
      }
      const mean = (cs) => {
        const s = [0, 0, 0];
        for (const c of cs) { const p = cornerPos(c); s[0] += p[0] / cs.length; s[1] += p[1] / cs.length; s[2] += p[2] / cs.length; }
        return s;
      };
      const outward = ins.length && outs.length ? sub(mean(outs), mean(ins)) : [0, 0, 0];
      const tris = [];
      for (const tri of polys) {
        const P = tri.map(([p, q]) => { const A = cornerPos(p); const B = cornerPos(q); return [(A[0] + B[0]) / 2, (A[1] + B[1]) / 2, (A[2] + B[2]) / 2]; });
        const n = cross(sub(P[1], P[0]), sub(P[2], P[0]));
        tris.push(dot(n, outward) >= 0 ? tri : [tri[0], tri[2], tri[1]]);
      }
      out.push(tris);
    }
  }
  return out;
})();

function vec3(v) {
  return Array.isArray(v) || ArrayBuffer.isView(v) ? [v[0], v[1], v[2]] : [v.x, v.y, v.z];
}

/**
 * Triangle mesh of the surface psi = isoval.
 *   data: values, index (i * ny + j) * nz + k (x outermost, z innermost, as in a cube file)
 *   origin: position of grid point (0, 0, 0); unit: grid spacing along x, y, z
 *     ({x, y, z} or [x, y, z])
 *   isoval: > 0 encloses the region psi > isoval, < 0 the region psi < isoval
 * Returns { vertices: Float32Array (3 per vertex), normals: Float32Array (3 per vertex,
 * unit length, outward), indices: Uint32Array (3 per triangle) }.
 * The surface is closed except where it reaches the faces of the grid.
 */
export function isoMesh(data, nx, ny, nz, origin, unit, isoval) {
  const O = vec3(origin);
  const U = vec3(unit);
  const s = isoval < 0 ? -1 : 1;
  const level = s * isoval;
  const sx = ny * nz;
  const sy = nz;
  const N = nx * ny * nz;
  const inside = new Uint8Array(N);
  let any = false;
  for (let p = 0; p < N; p++) {
    if (s * data[p] > level) { inside[p] = 1; any = true; }
  }
  let vCap = 4096;
  let tCap = 8192;
  let verts = new Float32Array(3 * vCap);
  let norms = new Float32Array(3 * vCap);
  let idx = new Uint32Array(3 * tCap);
  let nv = 0;
  let nt = 0;
  if (!any || nx < 2 || ny < 2 || nz < 2) {
    return { vertices: verts.subarray(0, 0), normals: norms.subarray(0, 0), indices: idx.subarray(0, 0) };
  }
  const off = [];
  for (let c = 0; c < 8; c++) off.push((c & 1) * sx + ((c >> 1) & 1) * sy + ((c >> 2) & 1));
  // vertex index of each crossed edge, for the edges whose lower end lies in grid slab i
  // (slab[0]) or i + 1 (slab[1]); 7 edge directions per grid point (bit pattern 1..7)
  const slabSize = sx * 7;
  let slab0 = new Int32Array(slabSize).fill(-1);
  let slab1 = new Int32Array(slabSize).fill(-1);
  const g0 = [0, 0, 0];
  const g1 = [0, 0, 0];

  function grad(p, i, j, k, g) {
    // d psi / d (x, y, z) at grid point p = (i, j, k)
    if (i === 0) g[0] = (data[p + sx] - data[p]) / U[0];
    else if (i === nx - 1) g[0] = (data[p] - data[p - sx]) / U[0];
    else g[0] = (data[p + sx] - data[p - sx]) / (2 * U[0]);
    if (j === 0) g[1] = (data[p + sy] - data[p]) / U[1];
    else if (j === ny - 1) g[1] = (data[p] - data[p - sy]) / U[1];
    else g[1] = (data[p + sy] - data[p - sy]) / (2 * U[1]);
    if (k === 0) g[2] = (data[p + 1] - data[p]) / U[2];
    else if (k === nz - 1) g[2] = (data[p] - data[p - 1]) / U[2];
    else g[2] = (data[p + 1] - data[p - 1]) / (2 * U[2]);
  }

  function vertex(i, j, k, lo, hi) {
    // vertex on the edge from cell corner lo to corner hi of cell (i, j, k)
    const dir = lo ^ hi;
    const li = i + (lo & 1);
    const lj = j + ((lo >> 1) & 1);
    const lk = k + ((lo >> 2) & 1);
    const map = lo & 1 ? slab1 : slab0;
    const key = (lj * nz + lk) * 7 + dir - 1;
    const have = map[key];
    if (have >= 0) return have;
    const pa = (li * ny + lj) * nz + lk;
    const di = dir & 1;
    const dj = (dir >> 1) & 1;
    const dk = (dir >> 2) & 1;
    const pb = pa + di * sx + dj * sy + dk;
    const fa = s * data[pa];
    const fb = s * data[pb];
    let t = (level - fa) / (fb - fa);
    if (!(t >= 0)) t = 0; else if (t > 1) t = 1;
    if (nv === vCap) {
      vCap *= 2;
      const v2 = new Float32Array(3 * vCap); v2.set(verts); verts = v2;
      const n2 = new Float32Array(3 * vCap); n2.set(norms); norms = n2;
    }
    const o = 3 * nv;
    verts[o] = O[0] + U[0] * (li + t * di);
    verts[o + 1] = O[1] + U[1] * (lj + t * dj);
    verts[o + 2] = O[2] + U[2] * (lk + t * dk);
    grad(pa, li, lj, lk, g0);
    grad(pb, li + di, lj + dj, lk + dk, g1);
    // outward = -grad(s psi)
    let nx_ = -s * ((1 - t) * g0[0] + t * g1[0]);
    let ny_ = -s * ((1 - t) * g0[1] + t * g1[1]);
    let nz_ = -s * ((1 - t) * g0[2] + t * g1[2]);
    let len = Math.hypot(nx_, ny_, nz_);
    if (!(len > 0)) {
      // flat field: from the inside end of the edge to the outside end
      const sg = fa > level ? 1 : -1;
      nx_ = sg * di * U[0]; ny_ = sg * dj * U[1]; nz_ = sg * dk * U[2];
      len = Math.hypot(nx_, ny_, nz_);
    }
    norms[o] = nx_ / len;
    norms[o + 1] = ny_ / len;
    norms[o + 2] = nz_ / len;
    map[key] = nv;
    return nv++;
  }

  for (let i = 0; i < nx - 1; i++) {
    if (i > 0) {
      const tmp = slab0; slab0 = slab1; slab1 = tmp;
      slab1.fill(-1);
    }
    for (let j = 0; j < ny - 1; j++) {
      for (let k = 0; k < nz - 1; k++) {
        const p = (i * ny + j) * nz + k;
        let cm = 0;
        for (let c = 0; c < 8; c++) cm |= inside[p + off[c]] << c;
        if (cm === 0 || cm === 255) continue;
        for (let t = 0; t < 6; t++) {
          const tc = TETS[t];
          const mask = ((cm >> tc[0]) & 1) | (((cm >> tc[1]) & 1) << 1) | (((cm >> tc[2]) & 1) << 2) | (((cm >> tc[3]) & 1) << 3);
          if (mask === 0 || mask === 15) continue;
          const tris = CASES[t * 16 + mask];
          for (let q = 0; q < tris.length; q++) {
            const tri = tris[q];
            if (nt === tCap) {
              tCap *= 2;
              const i2 = new Uint32Array(3 * tCap); i2.set(idx); idx = i2;
            }
            const o = 3 * nt;
            idx[o] = vertex(i, j, k, tri[0][0], tri[0][1]);
            idx[o + 1] = vertex(i, j, k, tri[1][0], tri[1][1]);
            idx[o + 2] = vertex(i, j, k, tri[2][0], tri[2][1]);
            nt++;
          }
        }
      }
    }
  }
  return { vertices: verts.slice(0, 3 * nv), normals: norms.slice(0, 3 * nv), indices: idx.slice(0, 3 * nt) };
}
