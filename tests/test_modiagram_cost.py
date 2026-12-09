import pytest

from conftest import example, prepare, settings
from quantumchem_tus.engine import calc, modiagram, options


@pytest.mark.parametrize("name, left, right", [
    ("H2O", "H2", "O"), ("NH3", "H3", "N"), ("CO2", "O2", "C"), ("C6H6", "H6", "C6"),
    ("N2", "N", "N"), ("HF", "H", "F"), ("C2H4", "H4", "C2"),
])
def test_default_fragments(name, left, right):
    s, _ = example(name)
    assert modiagram.default_fragments(s) == (left, right)


def test_no_default_for_three_elements_with_repeats():
    assert modiagram.default_fragments(["C"] * 6 + ["H"] * 12 + ["O"] * 6) is None
    with pytest.raises(modiagram.DiagramError):
        modiagram.check_fragments(["O", "H", "H"], "H", "O")


@pytest.mark.parametrize("name", ["H2O", "C2H4", "C6H6", "NH3"])
def test_diagram_labels_agree_with_scf_labels(name):
    s, W, pg, sym = prepare(name)
    res, _, _, _ = calc.single_point(s, W, settings(), sym)
    md = modiagram.run(s, W, settings(), 0.1)
    assert md["html"].lstrip().lower().startswith("<!doctype html")
    assert md["homo"]["label"] == res["homo"]["label"]
    assert md["lumo"]["label"] == res["lumo"]["label"]
    assert abs(md["homo"]["energy_ev"] - res["homo"]["energy_ev"]) < 1e-4


def test_cost_classes():
    st = options.normalize_settings({})
    cost, hint, t = options.cost_summary(7, 3, st)
    assert cost == {"scf": "light", "optimize": "light", "vibration": "light", "scan": "light"}
    assert hint.endswith("．")
    st = options.normalize_settings({"basis": "6-31g*", "theory": "dft"})
    cost, hint, t = options.cost_summary(96, 12, st)   # benzene B3LYP/6-31G*: Hessian 81 s measured
    assert cost["scf"] == "light" and cost["vibration"] in ("medium", "heavy")
    assert t["vibration"] > 81


def test_modiagram_with_mp2_notes_hf_orbitals():
    from conftest import prepare
    symbols, X, _, _ = prepare("H2")
    md = modiagram.run(symbols, X, options.normalize_settings({"theory": "mp2"}), 0.1, "", "")
    assert "Hartree–Fock" in md["note"] and md["html"]
