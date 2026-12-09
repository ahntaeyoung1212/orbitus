import os

import numpy as np
import pytest

from conftest import LECTURE, needs_lecture
from quantumchem_tus.engine import options, xyzio


def test_xyz_basic_and_extra_columns():
    text = "3\nwater\nO 0 0 0.1173 extra 1\nh 0 0.7572 -0.4692\nH 0 -0.7572 -0.4692 q=0.4\n"
    s, X, c = xyzio.parse_structure(text, "w.xyz")
    assert s == ["O", "H", "H"]
    assert X.shape == (3, 3)
    assert c == "water"
    assert xyzio.formula(s) == "H2O"
    assert xyzio.display_formula(s) == "H2O"
    assert xyzio.formula_html("H2O") == "H<sub>2</sub>O"


@pytest.mark.parametrize("text, words", [
    ("", "空"),
    ("x\n\nO 0 0 0\n", "原子の数"),
    ("2\n\nO 0 0 0\n", "1 行しか"),
    ("1\n\nO 0 0 a\n", "数値ではありません"),
    ("1\n\nQq 0 0 0\n", "元素記号"),
])
def test_xyz_errors_are_japanese(text, words):
    with pytest.raises(xyzio.StructureError) as e:
        xyzio.parse_structure(text, "bad.xyz")
    assert words in str(e.value)
    assert "、" not in str(e.value) and "。" not in str(e.value)


def test_xyz_roundtrip(tmp_path):
    s, X = ["C", "O"], np.array([[0, 0, 0], [0, 0, 1.128]])
    p = tmp_path / "co.xyz"
    xyzio.write_xyz(p, s, X, "co")
    s2, X2, _ = xyzio.read_file(p)
    assert s2 == s and np.allclose(X2, X)


def test_bonds_angles_and_stretched_start():
    s = ["O", "H", "H"]
    X = np.array([[0, 0, 0], [0.9584, 0, 0], [-0.24, 0.928, 0]])
    b, a = xyzio.bonds_and_angles(s, X)
    assert [(x["i"], x["j"]) for x in b] == [(0, 1), (0, 2)]
    assert len(a) == 1 and a[0]["j"] == 0 and {a[0]["i"], a[0]["k"]} == {1, 2}
    # O-H = 1.54 A (lecture start geometry) is still drawn as a bond
    b, _ = xyzio.bonds_and_angles(s, X * 1.6)
    assert len(b) == 2


def test_examples_all_readable():
    ex = options.example_list()
    ids = {e["id"] for e in ex}
    for need in ["H2", "O2", "N2", "HF", "CO", "CO2", "H2O", "NH3", "CH4", "C2H4", "C6H6", "H", "He", "C", "O"]:
        assert need in ids
    assert len(ex) == len(options.EXAMPLES)


def test_sdf_reader_inline():
    text = ("water\n  test\n\n  3  2  0  0  0  0  0  0  0  0999 V2000\n"
            "    0.0000    0.0000    0.1173 O   0  0\n"
            "    0.0000    0.7572   -0.4692 H   0  0\n"
            "    0.0000   -0.7572   -0.4692 H   0  0\n"
            "  1  2  1  0\n  1  3  1  0\nM  END\n$$$$\n")
    s, X, _ = xyzio.parse_structure(text, "water.sdf")
    assert s == ["O", "H", "H"] and abs(X[1, 1] - 0.7572) < 1e-9
    # detected from the content too
    s2, _, _ = xyzio.parse_structure(text, "")
    assert s2 == s


@needs_lecture
@pytest.mark.parametrize("fname, formula, n", [
    ("XYZ_H2O.xyz", "H2O", 3), ("XYZ_O2.xyz", "O2", 2), ("XYZ_CH4.xyz", "CH4", 5),
    ("XYZ_C6H6.xyz", "C6H6", 12), ("XYZ_Ti.xyz", "Ti", 1), ("SDF_D-glucose.sdf", "C6H12O6", 24),
])
def test_lecture_files(fname, formula, n):
    s, X, _ = xyzio.read_file(os.path.join(LECTURE, fname))
    assert len(s) == n
    assert xyzio.formula(s) == formula


@needs_lecture
def test_lecture_h2o_is_stretched():
    s, X, _ = xyzio.read_file(os.path.join(LECTURE, "XYZ_H2O.xyz"))
    d = np.linalg.norm(X[1] - X[0])
    assert 1.5 < d < 1.6


def test_suggested_spin():
    assert xyzio.suggested_spin(["O", "O"]) == 2
    assert xyzio.suggested_spin(["Ti"]) == 2
    assert xyzio.suggested_spin(["N"]) == 3
    assert xyzio.suggested_spin(["O", "H"]) == 1
    assert xyzio.suggested_spin(["O", "H", "H"]) == 0


def test_parity_check_message():
    st = options.normalize_settings({"spin": 0})
    with pytest.raises(options.SettingsError) as e:
        options.check_electrons(["H"], st)
    assert e.value.code == "bad_spin"
    assert "電子数が奇数なので，スピン 2S を 1" in e.value.message
    st = options.normalize_settings({"spin": 1})
    assert options.check_electrons(["H"], st) == 1
