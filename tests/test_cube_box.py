"""The box of an orbital cube: no isosurface down to the slider minimum is cut by it."""

import os
import re

import numpy as np
import pytest

import orbitus
from orbitus.engine import calc, orbitals

from conftest import prepare, settings


def _cube_parse(text):
    lines = text.splitlines()
    nat = int(lines[2].split()[0])
    origin = np.array([float(v) for v in lines[2].split()[1:4]])
    n = [int(lines[3 + i].split()[0]) for i in range(3)]
    h = float(lines[3].split()[1])
    vals = np.array(" ".join(lines[6 + nat:]).split(), float).reshape(n)
    return origin, h, np.array(n), vals


def _walls(vals):
    """max |psi| on the walls: (x lo, x hi, y lo, y hi, z lo, z hi)."""
    a = np.abs(vals)
    return np.array([a[0].max(), a[-1].max(), a[:, 0].max(), a[:, -1].max(), a[:, :, 0].max(), a[:, :, -1].max()])


def _scf(name, **kw):
    s, W, pg, sym = prepare(name)
    res, arrays, mf, mol = calc.single_point(s, W, settings(**kw), sym)
    return res, arrays, mol


@pytest.fixture(scope="module")
def ti():
    return _scf("Ti", spin=2)


@pytest.fixture(scope="module")
def h2o():
    return _scf("H2O")


def test_slider_minimum_matches_iso_min():
    path = os.path.join(os.path.dirname(orbitus.__file__), "web", "js", "panel-viewer.js")
    with open(path, encoding="utf-8") as f:
        m = re.search(r"const iso = slider\(([0-9.]+),", f.read())
    assert m and float(m.group(1)) == orbitals.ISO_MIN


def test_ti_every_orbital_inside_box(ti):
    res, arrays, mol = ti
    R = mol.atom_coords()
    for ch in ("alpha", "beta"):
        C = arrays["mo_coeff"][ch]
        for j in range(C.shape[1]):
            text, info = orbitals.cube_text(mol, C[:, j], points=40)
            origin, h, n, vals = _cube_parse(text)
            assert max(n) == 40
            w = _walls(vals)
            assert w.max() < orbitals.ISO_MIN, (ch, j + 1, w)
            assert abs(info["wall_max"] - w.max()) < 1e-4
            # a single atom: the box stays centred on it (the cube text rounds h: use info)
            centre = np.array(info["origin"]) + (np.array(info["shape"]) - 1) * info["spacing"] / 2
            assert np.allclose(centre, R[0], atol=1e-9), (ch, j + 1)


def test_ti_4s_regression(ti):
    """The bug report: alpha 4s (MO 10) was cut by the walls of the atoms ± 3 Bohr box."""
    res, arrays, mol = ti
    orb = res["orbitals"]["alpha"][9]
    assert orb["label"] == "4s" and orb["occ"] > 0.5
    coeff = orbitals.fix_sign(arrays["mo_coeff"]["alpha"][:, 9])
    origin, h, shape = orbitals.grid_for(mol, 60)  # the old box
    assert np.isclose((shape[0] - 1) * h, 2 * orbitals.MARGIN_BOHR)
    old = orbitals.orbital_values(mol, coeff, origin, h, shape).reshape(shape)
    assert _walls(old).max() >= 0.03
    text, info = orbitals.cube_text(mol, coeff, points=60)
    origin, h, n, vals = _cube_parse(text)
    assert _walls(vals).max() < orbitals.ISO_MIN
    assert abs(info["norm"] - 1) < 0.01


def test_h2o_box_contains_minimum_box(h2o):
    res, arrays, mol = h2o
    R = mol.atom_coords()
    C = arrays["mo_coeff"]["restricted"]
    for j in range(C.shape[1]):
        text, info = orbitals.cube_text(mol, C[:, j], points=40)
        origin, h, n, vals = _cube_parse(text)
        assert np.all(origin <= R.min(0) - orbitals.MARGIN_BOHR + 1e-6)
        assert np.all(origin + (n - 1) * h >= R.max(0) + orbitals.MARGIN_BOHR - 1e-4)
        assert _walls(vals).max() < orbitals.ISO_MIN


@pytest.mark.parametrize("which", ["h2o", "ti"])
def test_core_orbital_keeps_minimum_box(which, request):
    res, arrays, mol = request.getfixturevalue(which)
    ch = "restricted" if which == "h2o" else "alpha"
    text, info = orbitals.cube_text(mol, arrays["mo_coeff"][ch][:, 0], points=60)
    origin, h, shape = orbitals.grid_for(mol, 60)  # atoms ± 3 Bohr, as before
    assert info["shape"] == list(shape) and info["spacing"] == h
    assert np.allclose(info["origin"], origin, atol=1e-12)


def test_diffuse_basis_inside_cap():
    res, arrays, mol = _scf("H2O", basis="aug-cc-pvdz")
    R = mol.atom_coords()
    cap_lo = R.min(0) - orbitals.MAX_MARGIN_BOHR
    cap_hi = R.max(0) + orbitals.MAX_MARGIN_BOHR
    C = arrays["mo_coeff"]["restricted"]
    for j in range(C.shape[1]):  # occupied and virtual
        text, info = orbitals.cube_text(mol, C[:, j], points=40)
        origin, h, n, vals = _cube_parse(text)
        top = origin + (n - 1) * h
        assert np.all(origin >= cap_lo - 1e-4) and np.all(top <= cap_hi + 1e-4)
        assert np.all(origin <= R.min(0) - orbitals.MARGIN_BOHR + 1e-6)
        w = _walls(vals)
        at_cap = np.ravel(np.column_stack([origin <= cap_lo + h, top >= cap_hi - h]))
        assert np.all((w < orbitals.ISO_MIN) | at_cap), (j + 1, w)


def test_wall_check_moves_walls(ti, monkeypatch):
    """When the coarse scan underestimates the reach, the wall check widens the box."""
    res, arrays, mol = ti
    monkeypatch.setattr(orbitals, "CUTOFF", 0.05)
    text, info = orbitals.cube_text(mol, arrays["mo_coeff"]["alpha"][:, 9], points=40)
    origin, h, n, vals = _cube_parse(text)
    assert info["rounds"] > 0
    assert _walls(vals).max() < orbitals.ISO_MIN


def test_cap_is_respected(ti, monkeypatch):
    res, arrays, mol = ti
    monkeypatch.setattr(orbitals, "MAX_MARGIN_BOHR", 4.0)
    text, info = orbitals.cube_text(mol, arrays["mo_coeff"]["alpha"][:, 9], points=40)
    origin, h, n, vals = _cube_parse(text)
    assert np.allclose(origin, -4.0) and np.allclose(origin + (n - 1) * h, 4.0)
    assert info["wall_max"] >= orbitals.ISO_MIN  # accepted: the surface may be cut at the cap
