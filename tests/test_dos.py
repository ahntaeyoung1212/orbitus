"""Density of states, PDOS and COOP / COHP."""

import importlib.util
import os

import numpy as np
import pytest

from conftest import LECTURE, needs_lecture, prepare, settings
from quantumchem_tus.engine import calc, dos

H = calc.HARTREE_TO_EV


def _scf(name, **kw):
    symbols, X, _, sym = prepare(name)
    res, arrays, mf, mol = calc.single_point(symbols, X, settings(**kw), sym)
    res["revision"] = 1
    return res, arrays, mf, mol


@pytest.fixture(scope="module")
def h2o():
    return _scf("H2O", basis="6-31g")


def _onsite(arrays, M, C):
    atom = np.asarray(arrays["ao_atom"])
    same = atom[:, None] == atom[None, :]
    return np.einsum("mi,mn,ni->i", C, same * M, C)


@pytest.mark.parametrize("projection", ["lowdin", "mulliken"])
def test_h2o_weights_and_sums(h2o, projection):
    res, arrays, mf, mol = h2o
    d = dos.dos_data(arrays, res, projection)
    assert d["projection"] == projection and d["channels"] == ["restricted"] and d["states_per_orbital"] == 2
    assert [g["key"] for g in d["groups"]] == ["O:s", "O:p", "H:s"]
    assert d["groups"][0]["color"] == "#fe0300" and d["groups"][2]["color"] == "#ffcccc"
    W = np.asarray(d["weights"]["restricted"])
    assert W.shape == (3, mol.nao_nr())
    assert np.allclose(W.sum(axis=0), 1.0, atol=1e-10)
    assert W[0, 0] > 0.99                        # O 1s
    assert d["orbitals"]["restricted"]["energy_ev"][0] == pytest.approx(mf.mo_energy[0] * H)
    assert [p["key"] for p in d["pairs"]] == ["O-H", "H-H"]
    assert d["icoop"]["restricted"]["O-H"] > 0
    assert d["icohp"]["restricted"]["O-H"] < 0
    assert d["homo_ev"] == pytest.approx(res["homo"]["energy_ev"])
    assert d["defaults"] == {"sigma_ev": 0.3, "points": 2000, "align": "absolute"}


def test_sum_rules(h2o):
    """On-site + all pair populations = 1 (COOP) and = ε_i (COHP) for every orbital."""
    res, arrays, mf, mol = h2o
    d = dos.dos_data(arrays, res)
    C = arrays["mo_coeff"]["restricted"]
    S, F = arrays["ovlp"], arrays["fock"]["restricted"]
    pairs_op = sum(np.asarray(d["coop"]["restricted"][p["key"]]) for p in d["pairs"])
    pairs_hp = sum(np.asarray(d["cohp"]["restricted"][p["key"]]) for p in d["pairs"])
    assert np.allclose(_onsite(arrays, S, C) + pairs_op, 1.0, atol=1e-10)
    assert np.allclose(_onsite(arrays, F, C) * H + pairs_hp, mf.mo_energy * H, atol=1e-3)
    occ = arrays["mo_occ"]["restricted"]
    assert d["icoop"]["restricted"]["O-H"] == pytest.approx(float(np.sum(occ * d["coop"]["restricted"]["O-H"])))


def test_curves_integral_and_csv(h2o, tmp_path):
    res, arrays, mf, mol = h2o
    d = dos.dos_data(arrays, res)
    sigma = 0.3
    grid, cols = dos.curves(d, sigma_ev=sigma, points=4000, pair="O-H")
    names = [c[0] for c in cols]
    assert names == ["total", "O:s", "O:p", "H:s", "COOP_O-H", "COHP_O-H"]
    c = dict(cols)
    e = np.asarray(d["orbitals"]["restricted"]["energy_ev"])
    pad = max(3.0, 6 * sigma)
    assert grid[0] == pytest.approx(e.min() - pad) and grid[-1] == pytest.approx(e.max() + pad)
    assert np.trapezoid(c["total"], grid) == pytest.approx(2 * mol.nao_nr(), abs=1e-3)
    assert np.allclose(c["O:s"] + c["O:p"] + c["H:s"], c["total"], atol=1e-10)
    # the page's formula, written out independently
    g = lambda x: np.exp(-x ** 2 / (2 * sigma ** 2)) / (sigma * np.sqrt(2 * np.pi))  # noqa: E731
    coop = np.asarray(d["coop"]["restricted"]["O-H"])
    w_op = np.asarray(d["weights"]["restricted"][1])
    ref_total = sum(2 * g(grid - ei) for ei in e)
    ref_op = sum(2 * w * g(grid - ei) for w, ei in zip(w_op, e))
    ref_coop = sum(2 * q * g(grid - ei) for q, ei in zip(coop, e))
    assert np.allclose(c["total"], ref_total, atol=1e-12)
    assert np.allclose(c["O:p"], ref_op, atol=1e-12)
    assert np.allclose(c["COOP_O-H"], ref_coop, atol=1e-12)
    text = dos.csv_text(grid, cols)
    lines = text.strip().split("\n")
    assert lines[0] == "energy_eV,total,O:s,O:p,H:s,COOP_O-H,COHP_O-H"
    arr = np.loadtxt(lines[1:], delimiter=",")
    assert arr.shape == (4000, 7)
    assert np.allclose(arr[:, 1], c["total"], rtol=1e-9, atol=1e-12)
    # aligned to the HOMO, explicit range
    grid2, cols2 = dos.curves(d, align="homo", e_min=-10, e_max=5, points=300)
    assert grid2[0] == -10 and grid2[-1] == 5
    assert dict(cols2)["total"][np.argmin(abs(grid2))] > 0.5     # the HOMO peak sits at 0
    with pytest.raises(dos.DosError):
        dos.curves(d, pair="C-H")
    with pytest.raises(dos.DosError):
        dos.curves(d, e_min=3, e_max=1)


def test_h2_coop_sign():
    res, arrays, mf, mol = _scf("H2")
    d = dos.dos_data(arrays, res)
    assert [p["key"] for p in d["pairs"]] == ["H-H"]
    op = d["coop"]["restricted"]["H-H"]
    hp = d["cohp"]["restricted"]["H-H"]
    assert op[0] > 0 and op[1] < 0          # σg bonding, σu* antibonding
    assert hp[0] < 0 and hp[1] > 0
    assert d["icoop"]["restricted"]["H-H"] == pytest.approx(2 * op[0])


def test_o2_uhf_two_channels():
    res, arrays, mf, mol = _scf("O2", basis="6-31g", spin=2)
    d = dos.dos_data(arrays, res)
    assert d["channels"] == ["alpha", "beta"] and d["states_per_orbital"] == 1
    nalpha = sum(1 for o in d["orbitals"]["alpha"]["occ"] if o > 0.5)
    nbeta = sum(1 for o in d["orbitals"]["beta"]["occ"] if o > 0.5)
    assert (nalpha, nbeta) == (9, 7)
    grid, cols = dos.curves(d, pair="O-O")
    c = dict(cols)
    assert [n for n, _ in cols][:4] == ["total_alpha", "total_beta", "O:s_alpha", "O:s_beta"]
    assert (c["total_beta"] <= 0).all() and (c["total_alpha"] >= 0).all()
    n = mol.nao_nr()
    assert np.trapezoid(c["total_alpha"], grid) == pytest.approx(n, abs=1e-3)
    assert np.trapezoid(c["total_beta"], grid) == pytest.approx(-n, abs=1e-3)
    for ch in ("alpha", "beta"):
        assert np.allclose(np.asarray(d["weights"][ch]).sum(0), 1, atol=1e-10)
    names = [n for n, _ in cols]
    assert names[-6:] == ["COOP_O-O_alpha", "COOP_O-O_beta", "COOP_O-O",
                          "COHP_O-O_alpha", "COHP_O-O_beta", "COHP_O-O"]
    # physical sign in both channels; the sum is what the page draws
    sigma = 0.3
    g = lambda x: np.exp(-x ** 2 / (2 * sigma ** 2)) / (sigma * np.sqrt(2 * np.pi))  # noqa: E731
    for ch in ("alpha", "beta"):
        e = np.asarray(d["orbitals"][ch]["energy_ev"])
        ref = sum(q * g(grid - ei) for q, ei in zip(d["coop"][ch]["O-O"], e))
        assert np.allclose(c[f"COOP_O-O_{ch}"], ref, atol=1e-12)
    assert np.allclose(c["COOP_O-O"], c["COOP_O-O_alpha"] + c["COOP_O-O_beta"], atol=1e-12)
    assert np.allclose(c["COHP_O-O"], c["COHP_O-O_alpha"] + c["COHP_O-O_beta"], atol=1e-12)


def test_mp2_dos_is_reference(h2o):
    symbols, X, _, sym = prepare("H2O")
    res, arrays, _, _ = calc.single_point(symbols, X, settings(basis="6-31g", theory="mp2"), sym)
    res["revision"] = 1
    a = dos.dos_data(arrays, res)
    b = dos.dos_data(h2o[1], h2o[0])
    assert np.allclose(a["orbitals"]["restricted"]["energy_ev"], b["orbitals"]["restricted"]["energy_ev"], atol=1e-6)


@needs_lecture
def test_lecture_script_weights_and_pair_population(h2o):
    """Same weights as the lecture script; our COOP is its one-sided pair
    population counted in both directions (Mulliken)."""
    spec = importlib.util.spec_from_file_location("lecture_dos", os.path.join(LECTURE, "calc_pyscf_dos.py"))
    lec = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lec)
    res, arrays, mf, mol = h2o
    C = mf.mo_coeff
    groups = lec.ao_element_angular_groups(mol)
    for proj in ("lowdin", "mulliken"):
        w_lec = lec.mo_group_weights(mol, C, groups, proj)
        d = dos.dos_data(arrays, res, proj)
        for g, w in zip(d["groups"], d["weights"]["restricted"]):
            assert np.allclose(w_lec[(g["element"], g["l"])], w, atol=1e-10)
    el = lec.ao_element_groups(mol)
    S = mol.intor_symmetric("int1e_ovlp")
    d = dos.dos_data(arrays, res)
    for i in range(C.shape[1]):
        one = lec.bond_population_for_mo(C[:, i], S, el["O"], el["H"])
        assert d["coop"]["restricted"]["O-H"][i] == pytest.approx(2 * one, abs=1e-12)
