import os

import numpy as np
import pytest

from conftest import LECTURE, example, needs_lecture, prepare, random_rotation, settings
from quantumchem_tus.engine import calc, symmetry, xyzio


@pytest.mark.parametrize("name, group, kind", [
    ("H2O", "C2v", "table"), ("NH3", "C3v", "table"), ("CH4", "Td", "table"),
    ("C6H6", "D6h", "table"), ("CO2", "Dinfh", "linear"), ("CO", "Cinfv", "linear"),
    ("O", "Kh", "atom"), ("BF3", "D3h", "table"), ("SF6", "Oh", "table"), ("C2H4", "D2h", "table"),
])
def test_point_groups(name, group, kind):
    _, W, pg, sym = prepare(name)
    assert pg["schoenflies"] == group
    assert pg["kind"] == kind


def test_c1_molecule():
    # CHFClBr: no symmetry
    s = ["C", "H", "F", "Cl", "Br"]
    X = np.array([[0, 0, 0], [0.63, 0.63, 0.63], [-0.78, -0.78, 0.78], [-1.0, 1.0, -1.0], [1.1, -1.1, -1.1]])
    W, pg, sym = symmetry.analyze(s, X, 0.1, True)
    assert pg["schoenflies"] == "C1" and pg["kind"] == "c1"
    # only centred (centre of mass at the origin), not rotated
    com = symmetry._centre_of_mass(s, X)
    assert np.allclose(W, X - com)


def test_standard_orientation_is_exactly_symmetric():
    _, W, pg, sym = prepare("NH3")
    for R in sym["ops"]:
        perm = symmetry.atom_permutation(W, ["N", "H", "H", "H"], R, 1e-9)
        assert perm is not None
    assert pg["symmetrized"]
    # z is the principal axis
    assert abs(W[0, 0]) < 1e-12 and abs(W[0, 1]) < 1e-12


def test_linear_axis_along_z():
    s, X = example("CO2")
    rng = np.random.default_rng(1)
    X = X @ random_rotation(rng).T
    W, pg, _ = symmetry.analyze(s, X, 0.1, True)
    assert pg["kind"] == "linear"
    assert np.allclose(W[:, :2], 0, atol=1e-12)
    assert abs(W[1, 2] + W[2, 2]) < 1e-12


def test_symmetrize_distorted_input_reports_shift():
    s, X = example("CH4")
    rng = np.random.default_rng(3)
    Xd = X + rng.normal(scale=0.01, size=X.shape)
    W, pg, sym = symmetry.analyze(s, Xd, 0.1, True)
    assert pg["schoenflies"] == "Td"
    assert 1e-3 < pg["max_shift"] < 0.1
    for R in sym["ops"]:
        assert symmetry.atom_permutation(W, s, R, 1e-9) is not None


@needs_lecture
def test_lecture_h2o_is_c2v():
    s, X, _ = xyzio.read_file(os.path.join(LECTURE, "XYZ_H2O.xyz"))
    W, pg, sym = symmetry.analyze(s, X, 0.1, True)
    assert pg["schoenflies"] == "C2v" and pg["kind"] == "table"


@pytest.mark.parametrize("name", ["H2O", "NH3", "CH4", "CO2", "C6H6"])
def test_rotated_copy_same_group_energy_labels(name):
    s, X = example(name)
    rng = np.random.default_rng(7)
    Xr = X @ random_rotation(rng).T + rng.normal(size=3) * 5
    out = []
    for coords in (X, Xr):
        W, pg, sym = symmetry.analyze(s, coords, 0.1, True)
        res, _, _, _ = calc.single_point(s, W, settings(), sym)
        out.append((pg["schoenflies"], res["e_tot_ha"],
                    [o["label"] for o in res["orbitals"]["restricted"]]))
    assert out[0][0] == out[1][0]
    assert abs(out[0][1] - out[1][1]) <= 1e-8
    assert out[0][2] == out[1][2]
    assert all(out[0][2])


def test_chiral_molecule_is_not_mirrored():
    # H2O2-like C2 molecule: the standard orientation must be a proper rotation
    s = ["O", "O", "H", "H"]
    X = np.array([[0.0, 0.7, 0.0], [0.0, -0.7, 0.0], [0.9, 0.85, 0.3], [-0.9, -0.85, 0.3]])
    W, pg, sym = symmetry.analyze(s, X, 0.1, True)
    assert pg["schoenflies"] == "C2"

    def chirality(Y):
        return np.linalg.det(np.array([Y[2] - Y[0], Y[1] - Y[0], Y[3] - Y[0]]))
    assert np.sign(chirality(W)) == np.sign(chirality(X))


def test_irrep_html():
    assert symmetry.irrep_html("A1g") == "A<sub>1g</sub>"
    assert symmetry.irrep_html("Σg+") == "Σ<sub>g</sub><sup>+</sup>"
    assert symmetry.gamma_text([("A1", 2), ("B2", 1)]) == ("2A1 + B2", "2A<sub>1</sub> + B<sub>2</sub>")
    assert symmetry.label_html("C2v") == "C<sub>2v</sub>"
    assert symmetry.label_html("Dinfh") == "D<sub>∞h</sub>"
