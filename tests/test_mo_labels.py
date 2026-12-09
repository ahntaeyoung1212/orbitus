import os

import numpy as np
import pytest

from conftest import LECTURE, needs_lecture, prepare, settings
from quantumchem_tus.engine import calc, symmetry, xyzio


def run(name, **kw):
    s, W, pg, sym = prepare(name)
    res, arrays, mf, mol = calc.single_point(s, W, settings(**kw), sym)
    assert res["converged"]
    return res


def labels(res, ch="restricted"):
    return [o["label"] for o in res["orbitals"][ch]]


def test_h2o_rhf_sto3g():
    res = run("H2O")
    assert labels(res) == ["1a1", "2a1", "1b2", "3a1", "1b1", "4a1", "2b2"]
    assert res["homo"]["label"] == "1b1" and res["homo"]["index"] == 5
    assert res["lumo"]["label"] == "4a1"
    lv = res["levels"]["restricted"]
    assert [l["label"] for l in lv] == labels(res)
    assert lv[4]["is_homo"] and lv[5]["is_lumo"]
    assert abs(res["gap_ev"] - (res["lumo"]["energy_ev"] - res["homo"]["energy_ev"])) < 1e-9
    # C2v: the dipole is along the principal axis z
    d = res["dipole_debye"]
    assert abs(d[0]) < 1e-6 and abs(d[1]) < 1e-6 and abs(abs(d[2]) - d[3]) < 1e-9


def test_nh3():
    res = run("NH3")
    lv = res["levels"]["restricted"]
    names = [l["label"] for l in lv]
    assert "1e" in names
    e = next(l for l in lv if l["label"] == "1e")
    assert e["degeneracy"] == 2 and e["electrons"] == 4
    assert res["homo"]["label"] == "3a1"


def test_ch4():
    res = run("CH4")
    homo_level = next(l for l in res["levels"]["restricted"] if l["is_homo"])
    assert homo_level["label"] == "1t2" and homo_level["degeneracy"] == 3 and homo_level["electrons"] == 6
    assert homo_level["orbitals"] == [3, 4, 5]


def test_c6h6_homo_e1g():
    res = run("C6H6")
    homo_level = next(l for l in res["levels"]["restricted"] if l["is_homo"])
    assert homo_level["irrep"] == "e1g" and homo_level["degeneracy"] == 2
    assert all(labels(res))


def test_co2_sigma_pi_gu():
    res = run("CO2")
    labs = labels(res)
    assert all(labs)
    assert set(o["irrep"] for o in res["orbitals"]["restricted"]) <= {"σg", "σu", "πg", "πu"}
    assert "1πu" in labs and "1πg" in labs
    assert res["homo"]["label"] == "1πg"
    assert sum(1 for l in labs if l == "1πu") == 2


def test_n2():
    res = run("N2")
    lv = [l["label"] for l in res["levels"]["restricted"] if l["electrons"] > 0]
    assert lv == ["1σg", "1σu", "2σg", "2σu", "1πu", "3σg"]


def test_o2_triplet_uhf():
    res = run("O2", spin=2)
    assert res["channels"] == ["alpha", "beta"]
    assert res["method_label"] == "UHF"
    na, nb = res["nelec"]
    assert na - nb == 2
    assert abs(res["multiplicity"] - 3.0) < 0.05 and abs(res["s2"] - 2.0) < 0.05
    # the two π* (1πg) orbitals are occupied in alpha, empty in beta
    pig_a = [o for o in res["orbitals"]["alpha"] if o["irrep"] == "πg"][:2]
    pig_b = [o for o in res["orbitals"]["beta"] if o["irrep"] == "πg"][:2]
    assert [o["occ"] for o in pig_a] == [1.0, 1.0]
    assert [o["occ"] for o in pig_b] == [0.0, 0.0]
    assert res["homo"]["channel"] == "alpha" and res["homo"]["label"] == "1πg"


def test_o_atom_and_li():
    res = run("O", spin=2)
    assert labels(res, "alpha")[:2] == ["1s", "2s"]
    assert {o["irrep"] for o in res["orbitals"]["alpha"]} == {"s", "p"}
    assert res["multiplicity"] > 2.9
    res = run("Li", spin=1, method="rohf")
    assert res["method_label"] == "ROHF" and res["channels"] == ["restricted"]
    occ = [o["occ"] for o in res["orbitals"]["restricted"]]
    assert occ[:2] == [2.0, 1.0]
    assert labels(res)[:2] == ["1s", "2s"]
    res = run("Li", spin=1)
    assert res["method_label"] == "UHF"
    assert abs(res["s2"] - 0.75) < 0.01 and abs(res["multiplicity"] - 2.0) < 0.01


def test_h_atom_minimal_basis_has_no_alpha_lumo():
    res = run("H", spin=1)
    # alpha: one orbital, occupied; beta: one orbital, empty -> LUMO is beta 1s
    assert res["homo"]["channel"] == "alpha"
    assert res["lumo"]["channel"] == "beta"


@needs_lecture
def test_ti_atom_s_p_d():
    s, X, _ = xyzio.read_file(os.path.join(LECTURE, "XYZ_Ti.xyz"))
    s, W, pg, sym = prepare((s, X))
    res, _, _, _ = calc.single_point(s, W, settings(spin=2), sym)
    assert res["converged"]
    irr = {o["irrep"] for o in res["orbitals"]["alpha"]}
    assert {"s", "p", "d"} <= irr
    occ_d = [o for o in res["orbitals"]["alpha"] if o["irrep"] == "d" and o["occ"] > 0]
    assert len(occ_d) == 2 and all(o["label"] == "3d" for o in occ_d)


def test_degenerate_levels_have_same_energy():
    res = run("CH4")
    for lv in res["levels"]["restricted"]:
        es = [res["orbitals"]["restricted"][i - 1]["energy_ev"] for i in lv["orbitals"]]
        assert max(es) - min(es) < 2e-3


def test_no_table_group_has_empty_labels():
    # D4d: square antiprism of 8 H around nothing is odd; use a Cs-free fake with kind no_table
    sym = {"kind": "no_table"}
    s, W, pg, _ = prepare("H2O")
    res, _, _, _ = calc.single_point(s, W, settings(), sym)
    assert all(o["label"] == "" for o in res["orbitals"]["restricted"])
    assert res["levels"]["restricted"][0]["label"].startswith("MO ")
    assert res["symmetry_note"]


def test_scf_retry_is_reported():
    s, W, pg, sym = prepare("H2O")
    mol = calc.build_mol(s, W, settings())
    mf = calc.make_mf(mol, settings())
    mf.max_cycle = 2
    events = []
    calc.run_scf(mf, lambda t, **k: events.append((t, k)))
    assert mf.converged
    assert any(t == "stage" and "もう一度" in k["text"] for t, k in events)
    ref = calc.make_mf(mol, settings())
    calc.run_scf(ref)
    assert abs(ref.e_tot - mf.e_tot) < 1e-8


def test_group_without_table_s8_crown():
    # S8 crown: D4d, no CrystOD table -> kind no_table, empty labels, a Japanese note
    import math
    r, h = 2.0, 0.5
    X = np.array([[r * math.cos(k * math.pi / 4), r * math.sin(k * math.pi / 4), h * (-1) ** k] for k in range(8)])
    s = ["S"] * 8
    W, pg, sym = symmetry.analyze(s, X, 0.1, True)
    assert pg["schoenflies"] == "D4d" and pg["kind"] == "no_table"
    assert pg["note"].endswith("．")
    # principal axis along z
    assert np.allclose(W[:, 2] ** 2, h ** 2, atol=1e-6)
    res, _, _, _ = calc.single_point(s, W, settings(), sym)
    assert all(o["label"] == "" for o in res["orbitals"]["restricted"])
    lv = res["levels"]["restricted"]
    assert any(l["degeneracy"] == 2 and l["label"].startswith("MO ") and "–" in l["label"] for l in lv)
