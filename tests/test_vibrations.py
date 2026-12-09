from collections import Counter

import numpy as np
import pytest

from conftest import example, prepare, settings
from quantumchem_tus.engine import calc, options, symmetry

CM1_TO_EV = 1.239841984e-4


def relaxed(name, **kw):
    """Optimise (RHF/STO-3G unless given) and return the standardised geometry."""
    st = settings(**kw)
    s, W, pg, sym = prepare(name)
    opt = calc.optimize(s, W, st, sym, 0.1, True, 100)
    assert opt["converged"]
    W2, pg2, sym2 = symmetry.analyze(s, opt["final_coords"], 0.1, True)
    return s, W2, pg2, sym2, st


def vib(name, **kw):
    s, W, pg, sym, st = relaxed(name, **kw)
    scf, arrays, v = calc.vibration(s, W, st, sym)
    return v


def counts_from_modes(v):
    c = Counter()
    for m in v["modes"]:
        c[m["irrep"]] += 1
    return c


def check_labels_match_gamma(v, dims):
    """The per-mode labels add up to Γ_vib from the character reduction."""
    want = Counter()
    for name, n in v["gamma_vib_counts"]:
        low = name[0].lower() + name[1:]
        want[low] += n * dims(name)
    assert counts_from_modes(v) == want


def dim_of(name):
    return {"A": 1, "B": 1, "E": 2, "T": 3, "Σ": 1, "Π": 2}[name[0]]


def test_h2o():
    v = vib("H2O")
    assert v["gamma_vib"] == "2A1 + B2"
    assert v["n_modes"] == 3 and not v["has_imaginary"]
    assert [m["irrep"] for m in v["modes"]] == ["a1", "a1", "b2"]
    assert all(m["ir_active"] and m["raman_active"] for m in v["modes"])
    check_labels_match_gamma(v, dim_of)
    zpe = 0.5 * sum(m["freq_cm"] for m in v["modes"]) * CM1_TO_EV
    assert abs(v["zpe_ev"] - zpe) < 1e-12
    for m in v["modes"]:
        assert abs(m["energy_ev"] - m["freq_cm"] * CM1_TO_EV) < 1e-6
        d = np.asarray(m["displacements"])
        assert abs(np.linalg.norm(d, axis=1).max() - 1) < 1e-6
        assert m["reduced_mass_amu"] > 0 and m["force_const_mdyne_A"] > 0
    assert abs(v["zpe_kjmol"] - v["zpe_ev"] * 96.48533212) < 1e-9


def test_ch4():
    v = vib("CH4")
    assert v["gamma_vib"] == "A1 + E + 2T2"
    check_labels_match_gamma(v, dim_of)
    for lv in v["levels"]:
        if lv["irrep"] in ("a1", "e"):
            assert lv["raman_active"] and not lv["ir_active"]
        if lv["irrep"] == "t2":
            assert lv["raman_active"] and lv["ir_active"] and lv["degeneracy"] == 3
    assert [lv["degeneracy"] for lv in v["levels"]] == [3, 2, 1, 3]


def test_nh3():
    v = vib("NH3")
    assert v["gamma_vib"] == "2A1 + 2E"
    check_labels_match_gamma(v, dim_of)
    assert sum(1 for lv in v["levels"] if lv["degeneracy"] == 2) == 2


def test_co2_linear():
    v = vib("CO2")
    assert v["linear"] and v["n_modes"] == 4
    assert v["gamma_vib"] == "Σg+ + Σu+ + Πu"
    check_labels_match_gamma(v, dim_of)
    by = {m["irrep"]: m for m in v["modes"]}
    assert by["πu"]["ir_active"] and not by["πu"]["raman_active"]
    assert by["σg+"]["raman_active"] and not by["σg+"]["ir_active"]
    assert by["σu+"]["ir_active"] and not by["σu+"]["raman_active"]
    pi = [lv for lv in v["levels"] if lv["irrep"] == "πu"]
    assert len(pi) == 1 and pi[0]["degeneracy"] == 2


def test_imaginary_mode_convention():
    # planar NH3 (D3h): the umbrella mode is a saddle point with RHF/STO-3G
    s = ["N", "H", "H", "H"]
    r = 1.0
    X = np.array([[0, 0, 0]] + [[r * np.cos(2 * np.pi * k / 3), r * np.sin(2 * np.pi * k / 3), 0] for k in range(3)])
    W, pg, sym = symmetry.analyze(s, X, 0.1, True)
    assert pg["schoenflies"] == "D3h"
    scf, _, v = calc.vibration(s, W, settings(), sym)
    assert v["has_imaginary"]
    im = [m for m in v["modes"] if m["imaginary"]]
    assert len(im) == 1 and im[0]["freq_cm"] < 0 and im[0]["irrep"] == "a2''"
    assert v["modes"][0] is im[0] or v["modes"][0]["freq_cm"] < 0  # sorted: negative first
    zpe = 0.5 * sum(m["freq_cm"] for m in v["modes"] if m["freq_cm"] > 0) * CM1_TO_EV
    assert abs(v["zpe_ev"] - zpe) < 1e-12
    assert "虚数" in v["note"]


def test_unrelaxed_lecture_like_start_gives_valid_result():
    # a stretched water (O-H 1.2 A): frequencies are computed, labels still C2v
    s = ["O", "H", "H"]
    X = np.array([[0, 0, 0], [0, 0.95, -0.75], [0, -0.95, -0.75]])
    W, pg, sym = symmetry.analyze(s, X, 0.1, True)
    _, _, v = calc.vibration(s, W, settings(), sym)
    assert v["gamma_vib"] == "2A1 + B2"
    assert sorted(m["irrep"] for m in v["modes"]) == ["a1", "a1", "b2"]


def test_rohf_refused():
    s, W, pg, sym = prepare("O2")
    with pytest.raises(calc.CalcError) as e:
        calc.vibration(s, W, settings(spin=2, method="rohf"), sym)
    assert e.value.code == "rohf_hessian"


@pytest.mark.slow
def test_c6h6_vibration_labels():
    s, W, pg, sym = prepare("C6H6")
    _, _, v = calc.vibration(s, W, settings(), sym)
    assert v["n_modes"] == 30
    assert sum(n * dim_of(k) for k, n in v["gamma_vib_counts"]) == 30
    check_labels_match_gamma(v, dim_of)
    # mutual exclusion in a centrosymmetric molecule
    for m in v["modes"]:
        assert not (m["ir_active"] and m["raman_active"])


def test_no_table_vibration_has_null_activity():
    s, W, pg, sym = prepare("H2O")
    _, _, v = calc.vibration(s, W, settings(), {"kind": "no_table", "tolerance": 0.1})
    assert all(m["ir_active"] is None and m["raman_active"] is None and m["irrep"] == "" for m in v["modes"])
    assert v["gamma_vib"] == ""


def test_c1_vibration_all_active():
    s, W, pg, sym = prepare("H2O")
    _, _, v = calc.vibration(s, W, settings(), {"kind": "c1", "tolerance": 0.1})
    assert all(m["ir_active"] and m["raman_active"] and m["irrep"] == "a" for m in v["modes"])
    assert v["gamma_vib"] == "3A"
