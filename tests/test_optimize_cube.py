import os

import numpy as np
import pytest

from conftest import LECTURE, needs_lecture, prepare, settings
from quantumchem_tus.engine import calc, orbitals, symmetry, xyzio
from quantumchem_tus.session import Session


def test_h2o_optimisation_rhf_sto3g(tmp_path):
    s, X = ["O", "H", "H"], np.array([[0, 0, 0], [0, 1.2, -0.8], [0, -1.2, -0.8]])
    sess = Session(str(tmp_path))
    st0 = sess.load(s, X, "stretched", True, 0.1)
    steps = []
    opt = calc.optimize(s, sess.coords, settings(), sess.sym, 0.1, True, 100,
                        emit=lambda t, **k: steps.append(k) if t == "geom_step" else None)
    assert opt["converged"]
    traj = opt["trajectory"]
    assert len(traj) == len(steps) and [t["step"] for t in traj] == list(range(len(traj)))
    assert traj[-1]["energy_ha"] < traj[0]["energy_ha"]
    assert traj[-1]["grad_max"] < 4.5e-4 * 1.01
    W, pg, sym = symmetry.analyze(s, opt["final_coords"], 0.1, True)
    assert pg["schoenflies"] == "C2v"
    b, a = xyzio.bonds_and_angles(s, W)
    assert abs(b[0]["length"] - 0.989) < 0.002 and abs(a[0]["angle"] - 100.0) < 0.3
    # through the session: saves <name>-finish.xyz into the workspace
    res, arrays, _, _ = calc.single_point(s, W, settings(), sym)
    out = {"opt": opt, "final": {"coords": W, "point_group": pg, "sym": sym}, "scf": res, "arrays": arrays}
    r = sess.apply("optimize", out, st0["revision"])
    assert r["structure"]["revision"] == st0["revision"] + 1
    assert r["saved_xyz"] == os.path.join(str(tmp_path), "stretched", "stretched-finish.xyz")
    s2, X2, _ = xyzio.read_file(r["saved_xyz"])
    assert np.allclose(X2, W, atol=1e-7)
    assert r["energy_change_ev"] < 0
    assert r["scf"]["revision"] == r["structure"]["revision"]


def test_optimisation_not_converged_is_reported():
    s, W, pg, sym = prepare(("O H H".split(), np.array([[0, 0, 0], [0, 1.2, -0.8], [0, -1.2, -0.8]])))
    opt = calc.optimize(s, W, settings(), sym, 0.1, True, max_steps=2)
    assert opt["converged"] is False
    assert 2 <= len(opt["trajectory"]) <= 3  # the start point + max_steps steps


def _cube_parse(text):
    lines = text.splitlines()
    nat = int(lines[2].split()[0])
    origin = np.array([float(v) for v in lines[2].split()[1:4]])
    n = [int(lines[3 + i].split()[0]) for i in range(3)]
    h = [float(lines[3 + i].split()[1 + i]) for i in range(3)]
    vals = np.array(" ".join(lines[6 + nat:]).split(), float)
    return nat, origin, n, h, vals


def test_cube_header_and_normalisation():
    s, W, pg, sym = prepare("H2O")
    res, arrays, mf, mol = calc.single_point(s, W, settings(), sym)
    C = arrays["mo_coeff"]["restricted"]
    text, info = orbitals.cube_text(mol, C[:, 4], points=60)
    nat, origin, n, h, vals = _cube_parse(text)
    assert nat == 3 and max(n) == 60 and all(x > 0 for x in n)
    assert len(vals) == n[0] * n[1] * n[2]
    assert np.allclose(h, h[0])
    # integral of |psi|^2 over the box: close to 1 for a valence orbital
    norm = np.sum(vals ** 2) * h[0] ** 3
    assert abs(norm - 1) < 0.03
    # the box has a margin of 3 Bohr
    R = mol.atom_coords()
    assert np.all(origin <= R.min(0) - 3.0 + 1e-6)
    # deterministic sign
    text2, _ = orbitals.cube_text(mol, -C[:, 4], points=60)
    assert text2 == text


def test_cube_sign_rule():
    c = np.array([0.1, -0.7, 0.3])
    assert orbitals.fix_sign(c)[1] > 0
