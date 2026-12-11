"""Molecular orbital on a grid → Gaussian cube text (3Dmol.js reads it).

The grid: cubic voxels, at most ``points`` points along the longest edge of a
box that depends on the orbital. The box is at least the atoms ± 3.0 Bohr
(pyscf-cli convention) and is widened until |psi| on every wall is below
``ISO_MIN``, the smallest isovalue the viewer offers, so that no isosurface is
cut by the box; it never extends beyond the atoms ± ``MAX_MARGIN_BOHR``.
How far the orbital reaches is found on a coarse grid over the largest
allowed box (a full 3D scan, so that a lobe lying entirely outside the small
box is not missed); the walls of the final grid are then checked and moved
out if needed. The box is symmetric about the centre of the atoms when the
orbital is.
The AOs are evaluated in blocks so that the memory stays small
(block × nao × 8 bytes, about 16 MB per block for 200 AOs).
"""

from __future__ import annotations

import numpy as np

MARGIN_BOHR = 3.0       # minimum margin around the atoms
MAX_MARGIN_BOHR = 20.0  # the box never extends further than this beyond the atoms
# Smallest isovalue of the viewer's slider: keep equal to the first argument of
# ``slider(0.005, ...)`` in web/js/panel-viewer.js (the two belong together).
ISO_MIN = 0.005
CUTOFF = 0.8 * ISO_MIN  # threshold of the coarse scan (a little below ISO_MIN)
COARSE_POINTS = 33      # coarse scan: points per axis (odd: the centre is a grid point)
WALL_ROUNDS = 3         # at most this many times the walls are moved out after the check
BLOCK = 10000


def fix_sign(c):
    """Overall sign of an orbital: the largest-magnitude AO coefficient is positive.

    Ties (|c| equal within 1e-8, as for symmetric partners) are broken by the
    lowest AO index, so the choice is deterministic.
    """
    c = np.asarray(c, float)
    a = np.abs(c)
    k = int(np.flatnonzero(a >= a.max() - 1e-8)[0])
    return -c if c[k] < 0 else c


def _grid_points(origin, h, shape):
    nx, ny, nz = shape
    xs = origin[0] + h * np.arange(nx)
    ys = origin[1] + h * np.arange(ny)
    zs = origin[2] + h * np.arange(nz)
    return xs, ys, zs


def _box(lo, hi, points):
    """Cubic voxels, at most ``points`` along the longest edge, centred on [lo, hi]."""
    L = hi - lo
    h = float(L.max()) / (points - 1)
    shape = np.maximum(np.ceil(L / h - 1e-9).astype(int) + 1, 2)
    # centre the (slightly larger) box on the required region
    span = (shape - 1) * h
    origin = (lo + hi) / 2 - span / 2
    return origin, h, tuple(int(n) for n in shape)


def required_region(mol, coeff, margin=MARGIN_BOHR):
    """(lo, hi) in Bohr: the atoms ± margin, widened to every point of a coarse grid
    where |psi| >= CUTOFF (padded by one coarse cell), clipped to the atoms ±
    MAX_MARGIN_BOHR. The coarse grid is symmetric about the centre of the atoms."""
    R = mol.atom_coords()  # Bohr
    lo = R.min(axis=0) - margin
    hi = R.max(axis=0) + margin
    cap_lo = R.min(axis=0) - MAX_MARGIN_BOHR
    cap_hi = R.max(axis=0) + MAX_MARGIN_BOHR
    if coeff is None:
        return lo, hi
    c = (R.min(axis=0) + R.max(axis=0)) / 2
    m = (COARSE_POINTS - 1) // 2
    hc = (cap_hi - cap_lo) / (2 * m)          # coarse spacing per axis
    k = np.arange(-m, m + 1)
    axes = [c[i] + hc[i] * k for i in range(3)]
    vals = orbital_values(mol, np.asarray(coeff, float), None, None, None, axes=axes)
    big = np.abs(vals.reshape(len(k), len(k), len(k))) >= CUTOFF
    if big.any():
        for i in range(3):
            hit = np.flatnonzero(big.any(axis=tuple(j for j in range(3) if j != i)))
            lo[i] = min(lo[i], axes[i][hit[0]] - hc[i])
            hi[i] = max(hi[i], axes[i][hit[-1]] + hc[i])
    return np.maximum(lo, cap_lo), np.minimum(hi, cap_hi)


def grid_for(mol, points=60, margin=MARGIN_BOHR, coeff=None):
    """(origin (3,), spacing h, shape (nx, ny, nz)) in Bohr.

    Without ``coeff`` the box is the atoms ± margin; with it, the box of
    ``required_region`` (the walls are checked once more in ``cube_text``)."""
    lo, hi = required_region(mol, coeff, margin)
    return _box(lo, hi, points)


def orbital_values(mol, coeff, origin, h, shape, axes=None):
    xs, ys, zs = axes if axes is not None else _grid_points(origin, h, shape)
    nx, ny, nz = len(xs), len(ys), len(zs)
    # x outermost, z innermost (cube order)
    grid = np.empty((nx * ny * nz, 3))
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    grid[:, 0] = gx.ravel()
    grid[:, 1] = gy.ravel()
    grid[:, 2] = gz.ravel()
    out = np.empty(len(grid))
    key = "GTOval_cart" if mol.cart else "GTOval_sph"
    for i0 in range(0, len(grid), BLOCK):
        ao = mol.eval_gto(key, grid[i0:i0 + BLOCK])
        out[i0:i0 + BLOCK] = ao @ coeff
    return out


def cube_text(mol, coeff, points=60, comment="", margin=MARGIN_BOHR):
    """Gaussian cube of one orbital (coefficients in the AO basis of ``mol``)."""
    coeff = fix_sign(coeff)
    lo, hi = required_region(mol, coeff, margin)
    R = mol.atom_coords()
    cap_lo = R.min(axis=0) - MAX_MARGIN_BOHR
    cap_hi = R.max(axis=0) + MAX_MARGIN_BOHR
    for rnd in range(WALL_ROUNDS + 1):
        origin, h, shape = _box(lo, hi, points)
        vals = orbital_values(mol, coeff, origin, h, shape)
        # max |psi| on the six walls of the grid: (x lo, x hi, y lo, y hi, z lo, z hi)
        a = np.abs(vals.reshape(shape))
        walls = [float(a[0].max()), float(a[-1].max()), float(a[:, 0].max()), float(a[:, -1].max()),
                 float(a[:, :, 0].max()), float(a[:, :, -1].max())]
        step = max(1.0, 2 * h)
        moved = False
        if rnd < WALL_ROUNDS:
            for i in range(3):
                if walls[2 * i] >= ISO_MIN and lo[i] > cap_lo[i] + 1e-9:
                    lo[i] = max(lo[i] - step, cap_lo[i])
                    moved = True
                if walls[2 * i + 1] >= ISO_MIN and hi[i] < cap_hi[i] - 1e-9:
                    hi[i] = min(hi[i] + step, cap_hi[i])
                    moved = True
        if not moved:
            break
    nx, ny, nz = shape
    from .xyzio import ascii_text
    lines = [ascii_text(comment.replace("\n", " "))[:200] or "OrbiTUS orbital",
             "Generated by OrbiTUS (PySCF); units Bohr; x outer, z inner"]
    R = mol.atom_coords()
    lines.append(f"{mol.natm:5d} {origin[0]:12.6f} {origin[1]:12.6f} {origin[2]:12.6f}")
    lines.append(f"{nx:5d} {h:12.6f} {0.0:12.6f} {0.0:12.6f}")
    lines.append(f"{ny:5d} {0.0:12.6f} {h:12.6f} {0.0:12.6f}")
    lines.append(f"{nz:5d} {0.0:12.6f} {0.0:12.6f} {h:12.6f}")
    charges = mol.atom_charges()
    for i in range(mol.natm):
        z = int(charges[i])
        # with an ECP the nuclear charge is reduced; the cube wants the element
        try:
            from pyscf.data.elements import charge as _charge
            z = int(_charge(mol.atom_pure_symbol(i)))
        except Exception:
            pass
        lines.append(f"{z:5d} {float(z):12.6f} {R[i, 0]:12.6f} {R[i, 1]:12.6f} {R[i, 2]:12.6f}")
    head = "\n".join(lines) + "\n"
    # data: rows of 6 values, a new line after every z column
    v = vals.reshape(nx * ny, nz)
    full, rest = divmod(nz, 6)
    fmt_full = " ".join(["%13.5E"] * 6)
    chunks = []
    row_fmt_parts = [fmt_full] * full + ([" ".join(["%13.5E"] * rest)] if rest else [])
    row_fmt = "\n".join(row_fmt_parts) + "\n"
    for row in v:
        chunks.append(row_fmt % tuple(row))
    return head + "".join(chunks), {"origin": origin.tolist(), "spacing": h, "shape": list(shape),
                                    "norm": float(np.sum(vals ** 2) * h ** 3),
                                    "wall_max": max(walls), "rounds": rnd}
