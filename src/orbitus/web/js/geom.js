// Small geometry helpers: distances, angles, rigid alignment (Horn quaternion method).

export function sub(a, b) { return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }
export function norm(a) { return Math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2]); }
export function dist(a, b) { return norm(sub(a, b)); }

/** Angle a–b–c in degrees (b is the centre). */
export function angle(a, b, c) {
  const u = sub(a, b);
  const v = sub(c, b);
  const cs = (u[0] * v[0] + u[1] * v[1] + u[2] * v[2]) / (norm(u) * norm(v));
  return (Math.acos(Math.max(-1, Math.min(1, cs))) * 180) / Math.PI;
}

function centroid(P) {
  const c = [0, 0, 0];
  for (const p of P) { c[0] += p[0]; c[1] += p[1]; c[2] += p[2]; }
  return c.map((v) => v / P.length);
}

/** Jacobi eigen-decomposition of a symmetric n×n matrix. Returns {values, vectors (columns)}. */
function jacobi(A) {
  const n = A.length;
  const a = A.map((r) => r.slice());
  const v = a.map((r, i) => r.map((_, j) => (i === j ? 1 : 0)));
  for (let sweep = 0; sweep < 60; sweep++) {
    let off = 0;
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) off += a[i][j] * a[i][j];
    if (off < 1e-22) break;
    for (let p = 0; p < n; p++) {
      for (let q = p + 1; q < n; q++) {
        if (Math.abs(a[p][q]) < 1e-30) continue;
        const theta = (a[q][q] - a[p][p]) / (2 * a[p][q]);
        const t = Math.sign(theta || 1) / (Math.abs(theta) + Math.sqrt(theta * theta + 1));
        const c = 1 / Math.sqrt(t * t + 1);
        const s = t * c;
        for (let k = 0; k < n; k++) {
          const akp = a[k][p];
          const akq = a[k][q];
          a[k][p] = c * akp - s * akq;
          a[k][q] = s * akp + c * akq;
        }
        for (let k = 0; k < n; k++) {
          const apk = a[p][k];
          const aqk = a[q][k];
          a[p][k] = c * apk - s * aqk;
          a[q][k] = s * apk + c * aqk;
        }
        for (let k = 0; k < n; k++) {
          const vkp = v[k][p];
          const vkq = v[k][q];
          v[k][p] = c * vkp - s * vkq;
          v[k][q] = s * vkp + c * vkq;
        }
      }
    }
  }
  return { values: a.map((r, i) => r[i]), vectors: v };
}

/**
 * Rigid transform (rotation R, then translation) that maps point set P onto Q best (least squares).
 * Returns a function p -> p'.
 */
export function bestFit(P, Q) {
  const cp = centroid(P);
  const cq = centroid(Q);
  const S = [[0, 0, 0], [0, 0, 0], [0, 0, 0]];
  for (let k = 0; k < P.length; k++) {
    const p = sub(P[k], cp);
    const q = sub(Q[k], cq);
    for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) S[i][j] += p[i] * q[j];
  }
  const [[xx, xy, xz], [yx, yy, yz], [zx, zy, zz]] = S;
  const N = [
    [xx + yy + zz, yz - zy, zx - xz, xy - yx],
    [yz - zy, xx - yy - zz, xy + yx, zx + xz],
    [zx - xz, xy + yx, -xx + yy - zz, yz + zy],
    [xy - yx, zx + xz, yz + zy, -xx - yy + zz],
  ];
  const { values, vectors } = jacobi(N);
  let best = 0;
  for (let i = 1; i < 4; i++) if (values[i] > values[best]) best = i;
  const [q0, q1, q2, q3] = [0, 1, 2, 3].map((i) => vectors[i][best]);
  const R = [
    [q0 * q0 + q1 * q1 - q2 * q2 - q3 * q3, 2 * (q1 * q2 - q0 * q3), 2 * (q1 * q3 + q0 * q2)],
    [2 * (q1 * q2 + q0 * q3), q0 * q0 - q1 * q1 + q2 * q2 - q3 * q3, 2 * (q2 * q3 - q0 * q1)],
    [2 * (q1 * q3 - q0 * q2), 2 * (q2 * q3 + q0 * q1), q0 * q0 - q1 * q1 - q2 * q2 + q3 * q3],
  ];
  return (p) => {
    const d = sub(p, cp);
    return [
      R[0][0] * d[0] + R[0][1] * d[1] + R[0][2] * d[2] + cq[0],
      R[1][0] * d[0] + R[1][1] * d[1] + R[1][2] * d[2] + cq[1],
      R[2][0] * d[0] + R[2][1] * d[1] + R[2][2] * d[2] + cq[2],
    ];
  };
}

/** Express all trajectory frames in the frame of `target` (aligned on the last frame). */
export function alignTrajectory(frames, target) {
  if (!frames.length || !target || frames[frames.length - 1].length !== target.length) return frames;
  if (target.length < 2) return frames;
  const f = bestFit(frames[frames.length - 1], target);
  return frames.map((fr) => fr.map(f));
}
