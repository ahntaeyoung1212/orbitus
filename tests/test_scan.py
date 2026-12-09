"""Bond-length scan of a diatomic molecule and the fit of its minimum."""

import numpy as np
import pytest

from conftest import prepare, settings
from quantumchem_tus.engine import calc


@pytest.fixture(scope="module")
def h2_scan():
    symbols, X, _, sym = prepare("H2")
    events = []
    sc = calc.scan(symbols, X, settings(), 0.5, 1.1, 13, lambda t, **k: events.append(dict(k, type=t)))
    return symbols, X, sym, sc, events


def test_points_equal_single_points(h2_scan):
    symbols, X, sym, sc, events = h2_scan
    assert [round(p["r"], 10) for p in sc["points"]] == [round(r, 10) for r in np.linspace(0.5, 1.1, 13)]
    assert all(p["converged"] for p in sc["points"])
    sp = [e for e in events if e["type"] == "scan_point"]
    assert [e["index"] for e in sp] == list(range(13))
    assert not any(e["type"] == "scf_iter" for e in events)
    for p in sc["points"][::4]:
        Xr = calc.scan_geometry(X, p["r"])
        assert np.linalg.norm(Xr[1] - Xr[0]) == pytest.approx(p["r"], abs=1e-12)
        res = calc.single_point(symbols, Xr, settings(), sym)[0]
        assert abs(res["e_tot_ha"] - p["e_tot_ha"]) < 1e-9
        assert p["e_tot_ev"] == pytest.approx(p["e_tot_ha"] * calc.HARTREE_TO_EV)
    assert sc["label"] == "HF / STO-3G，2S = 0"
    assert sc["method_label"] == "RHF" and sc["theory_label"] == "HF" and sc["atoms"] == ["H", "H"]
    assert sc["minimum"]["index"] == 4 and sc["minimum"]["r"] == pytest.approx(0.7)
    assert sc["r_current"] == pytest.approx(np.linalg.norm(X[1] - X[0]))


def test_fit_against_optimiser_and_hessian(h2_scan):
    symbols, X, sym, sc, _ = h2_scan
    fit = sc["fit"]
    assert fit["ok"] and fit["points_used"] == 5
    assert "③" in fit["note"]
    opt = calc.optimize(symbols, X, settings(), sym, 0.1, True)
    Xo = opt["final_coords"]
    r_opt = float(np.linalg.norm(Xo[1] - Xo[0]))
    assert abs(fit["r_e"] - r_opt) < 0.005
    _, _, vib = calc.vibration(symbols, Xo, settings(), sym)
    nu = vib["modes"][0]["freq_cm"]
    assert abs(fit["freq_cm"] - nu) / nu < 0.03
    assert fit["e_min_ha"] <= sc["minimum"]["e_tot_ha"] + 1e-12
    assert fit["e_min_ev"] == pytest.approx(fit["e_min_ha"] * calc.HARTREE_TO_EV)
    # k = μ (2π c ν̃)²
    mu = sc["reduced_mass_amu"] * calc.AMU_KG
    k_si = mu * (2 * np.pi * calc.C_CM_S * fit["freq_cm"]) ** 2
    assert fit["k_ev_per_A2"] == pytest.approx(k_si * 1e-20 / calc.EV_J, rel=1e-10)


def test_fit_synthetic():
    # exact parabola: k and r_e come back exactly; μ = 1 amu
    k_ha = 0.5
    pts = [{"r": r, "e_tot_ha": 0.5 * k_ha * (r - 1.234) ** 2 - 1.0, "converged": True}
           for r in np.linspace(1.0, 1.5, 11)]
    f = calc.fit_minimum(pts, 1.0)
    assert f["ok"] and f["r_e"] == pytest.approx(1.234, abs=1e-10)
    assert f["k_ev_per_A2"] == pytest.approx(k_ha * calc.HARTREE_TO_EV, rel=1e-8)
    assert f["e_min_ha"] == pytest.approx(-1.0, abs=1e-12)
    # a non-converged point next to the minimum is skipped, not used
    pts[5]["converged"] = False
    pts[5]["e_tot_ha"] = -5.0
    f2 = calc.fit_minimum(pts, 1.0)
    assert f2["ok"] and f2["r_e"] == pytest.approx(1.234, abs=1e-8)
    # minimum at the end of the range
    f3 = calc.fit_minimum(pts[:3], 1.0)
    assert not f3["ok"] and "端" in f3["note"] and f3["r_e"] is None
    f4 = calc.fit_minimum(pts[:2], 1.0)
    assert not f4["ok"] and "3 個未満" in f4["note"]


def test_edge_minimum_not_ok():
    symbols, X, _, _ = prepare("H2")
    sc = calc.scan(symbols, X, settings(), 0.9, 1.5, 4)
    assert sc["minimum"]["index"] == 0
    assert sc["fit"]["ok"] is False and "短い" in sc["fit"]["note"]


def test_needs_diatomic_and_correlation():
    symbols, X, _, _ = prepare("H2O")
    with pytest.raises(calc.CalcError) as e:
        calc.scan(symbols, X, settings(), 0.5, 1.5, 5)
    assert e.value.code == "needs_diatomic"
    symbols, X, _, sym = prepare("H2")
    sc = calc.scan(symbols, X, settings(theory="ccsd"), 0.6, 0.8, 3)
    sp = calc.single_point(symbols, calc.scan_geometry(X, 0.7), settings(theory="ccsd"), sym)[0]
    assert abs(sc["points"][1]["e_tot_ha"] - sp["e_tot_ha"]) < 1e-9
    assert sc["theory_label"] == "CCSD" and sc["label"].startswith("CCSD / STO-3G")
