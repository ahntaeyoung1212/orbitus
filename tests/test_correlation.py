"""MP2 / CCSD / CCSD(T) on a Hartree-Fock reference, compared with PySCF called directly."""

import numpy as np
import pytest
from pyscf import cc, gto, mp, scf

from conftest import prepare, settings
from quantumchem_tus.engine import calc, options


def _direct_mol(symbols, coords, basis, spin=0):
    return gto.M(atom=[(s, tuple(x)) for s, x in zip(symbols, coords)], basis=basis, spin=spin,
                 unit="Angstrom", verbose=0)


def test_theory_options():
    m = options.meta_lists()
    assert [t["id"] for t in m["theories"]] == ["hf", "dft", "mp2", "ccsd", "ccsd_t"]
    assert {t["group"] for t in m["theories"]} == {"平均場", "電子相関"}
    for alias, want in (("CCSD(T)", "ccsd_t"), ("scf", "hf"), ("MP2", "mp2")):
        assert options.normalize_settings({"theory": alias})["theory"] == want
    with pytest.raises(options.SettingsError):
        options.normalize_settings({"theory": "cisd"})
    s = settings(theory="ccsd_t", spin=2)
    assert options.method_label(s) == "UHF" and options.theory_label(s) == "CCSD(T)"
    assert options.theory_label(settings(theory="dft", xc="b3lyp")) == "B3LYP"
    assert options.method_label(settings(theory="mp2", spin=1, method="rohf")) == "ROHF"


def test_h2o_rhf_correlation_matches_pyscf():
    symbols, X, _, sym = prepare("H2O")
    mol = _direct_mol(symbols, X, "6-31g*")
    mf = scf.RHF(mol).run()
    e_mp2 = mf.e_tot + mp.MP2(mf).run().e_corr
    mycc = cc.CCSD(mf).run()
    e_ccsd = mf.e_tot + mycc.e_corr
    e_t = mycc.ccsd_t()
    got = {}
    for th in ("hf", "mp2", "ccsd", "ccsd_t"):
        events = []
        res, _, _, _ = calc.single_point(symbols, X, settings(theory=th, basis="6-31g*"), sym,
                                         lambda t, **k: events.append(dict(k, type=t)))
        got[th] = res
        assert res["method_label"] == "RHF"
        assert res["converged"]
        if th == "hf":
            assert res["correlation"] is None and res["theory_label"] == "HF"
            continue
        c = res["correlation"]
        assert c["method"] == th and c["label"] == res["theory_label"]
        assert abs(c["e_ref_ha"] + c["e_corr_ha"] - res["e_tot_ha"]) < 1e-12
        assert abs(res["e_tot_ev"] - res["e_tot_ha"] * calc.HARTREE_TO_EV) < 1e-9
        assert abs(c["e_ref_ha"] - got["hf"]["e_tot_ha"]) < 1e-8
        assert c["converged"] is True
        if th != "mp2":
            cyc = [e for e in events if e["type"] == "cc_iter"]
            assert cyc and cyc[0]["cycle"] == 1 and cyc[-1]["e_corr_ha"] < 0
        # orbitals / HOMO stay those of the reference
        assert res["homo"]["energy_ha"] == pytest.approx(got["hf"]["homo"]["energy_ha"], abs=1e-7)
    assert abs(got["mp2"]["e_tot_ha"] - e_mp2) < 1e-9
    assert abs(got["ccsd"]["e_tot_ha"] - e_ccsd) < 1e-9
    assert abs(got["ccsd_t"]["e_tot_ha"] - (e_ccsd + e_t)) < 1e-9
    ct = got["ccsd_t"]["correlation"]
    assert ct["e_t_ha"] < 0 and got["ccsd"]["correlation"]["e_t_ha"] is None
    assert got["mp2"]["correlation"]["e_t_ha"] is None
    assert abs(ct["e_corr_ha"] - (got["ccsd"]["correlation"]["e_corr_ha"] + ct["e_t_ha"])) < 1e-9
    for th in ("mp2", "ccsd", "ccsd_t"):
        assert got[th]["correlation"]["e_corr_ha"] < 0


def test_o2_triplet_uhf_correlation_matches_pyscf():
    symbols, X, _, sym = prepare("O2")
    mol = _direct_mol(symbols, X, "6-31g", spin=2)
    mf = scf.UHF(mol).run()
    e_mp2 = mf.e_tot + mp.MP2(mf).run().e_corr
    mycc = cc.CCSD(mf).run()
    e_t = mycc.ccsd_t()
    r_mp2 = calc.single_point(symbols, X, settings(theory="mp2", basis="6-31g", spin=2), sym)[0]
    r_t = calc.single_point(symbols, X, settings(theory="ccsd_t", basis="6-31g", spin=2), sym)[0]
    assert r_mp2["method_label"] == "UHF" and r_mp2["channels"] == ["alpha", "beta"]
    assert abs(r_mp2["e_tot_ha"] - e_mp2) < 1e-9
    assert abs(r_t["e_tot_ha"] - (mf.e_tot + mycc.e_corr + e_t)) < 1e-9
    assert r_t["correlation"]["e_t_ha"] < 0
    assert r_t["correlation"]["reference"] == "UHF"


def test_o2_rohf_reference():
    """ROHF: semi-canonical ROMP2; CCSD as UCCSD on the ROHF orbitals (the CCSD
    energy does not depend on the semi-canonical rotation)."""
    symbols, X, _, sym = prepare("O2")
    mol = _direct_mol(symbols, X, "6-31g", spin=2)
    mf = scf.ROHF(mol).run()
    e_mp2 = mf.e_tot + mp.MP2(mf).run().e_corr
    e_ccsd = mf.e_tot + cc.CCSD(mf).run().e_corr
    st = settings(theory="mp2", basis="6-31g", spin=2, method="rohf")
    r = calc.single_point(symbols, X, st, sym)[0]
    assert r["method_label"] == "ROHF" and r["correlation"]["reference"] == "ROHF"
    assert abs(r["e_tot_ha"] - e_mp2) < 1e-8
    r = calc.single_point(symbols, X, dict(st, theory="ccsd"), sym)[0]
    assert abs(r["e_tot_ha"] - e_ccsd) < 1e-7
    r = calc.single_point(symbols, X, dict(st, theory="ccsd_t"), sym)[0]
    assert r["correlation"]["e_t_ha"] < 0
    assert r["channels"] == ["restricted"]


def test_posthf_vibration_refused():
    symbols, X, _, sym = prepare("H2O")
    with pytest.raises(calc.CalcError) as e:
        calc.vibration(symbols, X, settings(theory="mp2"), sym)
    assert e.value.code == "posthf_hessian"


def test_cost_model_correlation_and_scan():
    hf = options.cost_summary(66, 12, settings(basis="6-31g"), 42)[2]
    t = options.cost_summary(66, 12, settings(basis="6-31g", theory="ccsd_t"), 42)[2]
    m = options.cost_summary(66, 12, settings(basis="6-31g", theory="mp2"), 42)[2]
    assert t["scf"] > m["scf"] > hf["scf"]
    # benzene CCSD(T)/6-31G: measured 0.5 s SCF + 3.8 s correlation on the calibration machine
    assert 4.3 <= t["scf"] / options.SAFETY <= 15
    for d in (hf, t, m):
        assert set(d) == {"scf", "optimize", "vibration", "scan"}
    cost, hint, secs = options.cost_summary(10, 2, settings(), 2, n_scan=41)
    assert secs["scan"] == pytest.approx(41 * secs["scf"])
    assert hint.startswith("基底関数 10 個．") and hint.count("．") == 2
    for word in ("最適化", "スキャン", "秒", "分"):
        assert word not in hint
