"""Basis sets, functionals, methods, examples and the cost estimate.

The lists follow the professor's pyscf-cli (``core.BASIS_SETS`` and
``core.XC_FUNCTIONALS``: 24 basis sets, 10 functionals); the notes are short
Japanese texts for the students (「，」「．」).
"""

from __future__ import annotations

import os

from . import xyzio

DEFAULT_SETTINGS = {"theory": "hf", "xc": "b3lyp", "basis": "sto-3g",
                    "charge": 0, "spin": 0, "method": "auto"}
DEFAULT_TOLERANCE = 0.1

# (id, label, group, note)
BASIS_SETS = [
    ("sto-3g", "STO-3G", "最小基底", "最も小さい基底．計算は速いが精度は低い．最初の練習に．"),
    ("3-21g", "3-21G", "分割原子価 (double-ζ)", "小さな分割原子価基底．速いが粗い．"),
    ("6-31g", "6-31G", "分割原子価 (double-ζ)", "標準的な分割原子価基底．授業でよく使う．"),
    ("6-31g*", "6-31G*", "分割原子価 (double-ζ)", "6-31G に水素以外の原子の d 分極関数を加えたもの．"),
    ("6-31g**", "6-31G**", "分割原子価 (double-ζ)", "6-31G にすべての原子の分極関数を加えたもの．有機分子に向く．"),
    ("6-31+g", "6-31+G", "分散関数つき", "6-31G に分散関数を加えたもの．陰イオンや弱い相互作用に．"),
    ("6-31+g*", "6-31+G*", "分散関数つき", "分散関数と分極関数（水素以外）を加えたもの．"),
    ("6-31+g**", "6-31+G**", "分散関数つき", "分散関数と分極関数（全原子）を加えたもの．"),
    ("6-311g", "6-311G", "triple-ζ", "原子価を 3 つに分けた基底．"),
    ("6-311g*", "6-311G*", "triple-ζ", "triple-ζ に分極関数（水素以外）を加えたもの．"),
    ("6-311g**", "6-311G**", "triple-ζ", "triple-ζ に分極関数（全原子）を加えたもの．"),
    ("6-311+g", "6-311+G", "triple-ζ", "triple-ζ に分散関数を加えたもの．"),
    ("6-311+g*", "6-311+G*", "triple-ζ", "triple-ζ に分散関数と分極関数（水素以外）を加えたもの．"),
    ("6-311+g**", "6-311+G**", "triple-ζ", "triple-ζ に分散関数と分極関数（全原子）を加えたもの．"),
    ("cc-pvdz", "cc-pVDZ", "相関無撞着 (Dunning)", "相関無撞着 double-ζ．MP2 や CCSD と組み合わせる標準．"),
    ("cc-pvtz", "cc-pVTZ", "相関無撞着 (Dunning)", "相関無撞着 triple-ζ．精度は高いが遅い．"),
    ("cc-pvqz", "cc-pVQZ", "相関無撞着 (Dunning)", "相関無撞着 quadruple-ζ．非常に重い．"),
    ("aug-cc-pvdz", "aug-cc-pVDZ", "相関無撞着 (Dunning)", "cc-pVDZ に分散関数を加えたもの．"),
    ("aug-cc-pvtz", "aug-cc-pVTZ", "相関無撞着 (Dunning)", "cc-pVTZ に分散関数を加えたもの．重い．"),
    ("aug-cc-pvqz", "aug-cc-pVQZ", "相関無撞着 (Dunning)", "cc-pVQZ に分散関数を加えたもの．非常に重い．"),
    ("def2-svp", "def2-SVP", "Karlsruhe (def2)", "double-ζ と分極関数．重い元素まで使える万能型．"),
    ("def2-tzvp", "def2-TZVP", "Karlsruhe (def2)", "triple-ζ と分極関数．"),
    ("def2-tzvpp", "def2-TZVPP", "Karlsruhe (def2)", "triple-ζ と二重の分極関数．"),
    ("def2-qzvp", "def2-QZVP", "Karlsruhe (def2)", "quadruple-ζ．基底関数の極限に近いが非常に重い．"),
]
BASIS_IDS = [b[0] for b in BASIS_SETS]

# (id, label, note)
FUNCTIONALS = [
    ("lda,vwn", "LDA (SVWN)", "局所密度近似．歴史的な基準．"),
    ("pbe", "PBE", "GGA．汎用で安定．"),
    ("pbe0", "PBE0", "混成 GGA（厳密交換 25%）．"),
    ("b3lyp", "B3LYP", "最も有名な混成汎関数．授業の標準．"),
    ("blyp", "BLYP", "GGA（Becke 88 交換 + LYP 相関）．"),
    ("bp86", "BP86", "GGA（Becke 88 交換 + Perdew 86 相関）．"),
    ("m06", "M06", "ミネソタ系の混成メタ GGA．"),
    ("m06-2x", "M06-2X", "混成メタ GGA．典型元素の熱化学に強い．"),
    ("wb97x", "ωB97X", "長距離補正混成汎関数．"),
    ("wb97x-d", "ωB97X-D", "長距離補正混成汎関数と分散力補正．"),
]
XC_IDS = [f[0] for f in FUNCTIONALS]

# (id, label, group, note)
THEORIES = [
    ("hf", "HF", "平均場", "ハートリー・フォック法．電子相関を含まない基本の方法．"),
    ("dft", "DFT", "平均場", "密度汎関数法．汎関数を選ぶ．電子相関を近似的に含み，速い．"),
    ("mp2", "MP2", "電子相関", "HF に 2 次の摂動で電子相関を加える．計算量は基底関数の数の約 5 乗．"),
    ("ccsd", "CCSD", "電子相関", "結合クラスター法（1 電子・2 電子励起）．反復計算で，計算量は約 6 乗．"),
    ("ccsd_t", "CCSD(T)", "電子相関", "CCSD に 3 電子励起を摂動で加える．「化学の金標準」だが計算量は約 7 乗で重い．"),
]
THEORY_IDS = [t[0] for t in THEORIES]
CORRELATED = ("mp2", "ccsd", "ccsd_t")
THEORY_ALIASES = {"scf": "hf", "rhf": "hf", "uhf": "hf", "ks": "dft", "ccsd(t)": "ccsd_t", "ccsdt": "ccsd_t"}

METHODS = [
    ("auto", "自動 (閉殻は制限，開殻は非制限)"),
    ("restricted", "制限 (RHF / RKS)"),
    ("unrestricted", "非制限 (UHF / UKS)"),
    ("rohf", "制限開殻 (ROHF / ROKS)"),
]
METHOD_IDS = [m[0] for m in METHODS]

# Bundled examples, shown in the sample picker group by group.
EXAMPLE_GROUPS = [
    ("diatomic", "二原子分子"),
    ("triatomic", "三原子分子"),
    ("hydride", "水素化物"),
    ("halide", "ハロゲン化物と超原子価分子"),
    ("oxide", "酸化物・オキソ酸・単体"),
    ("hydrocarbon", "炭化水素"),
    ("aromatic", "芳香族と複素環"),
    ("functional", "官能基をもつ有機分子"),
    ("bio", "生体に関わる分子"),
    ("atom", "原子"),
]
EXAMPLE_GROUP_IDS = [g[0] for g in EXAMPLE_GROUPS]


def _ex(eid, label, group, name_en, formula=None, spin=None, featured=False):
    """One bundled example. The file is data/examples/<id>.xyz. ``formula``
    overrides the displayed formula (Hill order is unusual for many inorganic
    molecules, e.g. H2O4S); ``spin`` overrides the suggested 2S (triplet O2,
    B2, S2); ``featured`` examples are also shown on the start screen."""
    return {"id": eid, "label": label, "group": group, "name_en": name_en, "file": eid + ".xyz",
            "formula": formula, "spin": spin, "featured": bool(featured)}


# Sources: the 31 examples of 0.2.2 (hand-made, unchanged); the new
# diatomics use experimental equilibrium bond lengths; BeH2, XeF2, BH3 and
# B2H6 are hand-built; all others are PubChem 3D conformers (symmetrised) or
# idealised structures, with the provenance in line 2 of each file.
EXAMPLES = [
    # diatomic
    _ex("H2", "水素分子", "diatomic", "Hydrogen", featured=True),
    _ex("N2", "窒素分子", "diatomic", "Nitrogen", featured=True),
    _ex("O2", "酸素分子 (三重項: スピン 2)", "diatomic", "Oxygen", spin=2, featured=True),
    _ex("F2", "フッ素分子", "diatomic", "Fluorine"),
    _ex("HF", "フッ化水素", "diatomic", "Hydrogen fluoride", featured=True),
    _ex("CO", "一酸化炭素", "diatomic", "Carbon monoxide", featured=True),
    _ex("OH", "ヒドロキシラジカル (スピン 1)", "diatomic", "Hydroxyl radical"),
    _ex("Li2", "二リチウム", "diatomic", "Dilithium"),
    _ex("B2", "二ホウ素 (三重項: スピン 2)", "diatomic", "Diboron", spin=2),
    _ex("Cl2", "塩素分子", "diatomic", "Chlorine"),
    _ex("Br2", "臭素分子", "diatomic", "Bromine"),
    _ex("I2", "ヨウ素分子", "diatomic", "Iodine"),
    _ex("HCl", "塩化水素", "diatomic", "Hydrogen chloride"),
    _ex("HBr", "臭化水素", "diatomic", "Hydrogen bromide"),
    _ex("HI", "ヨウ化水素", "diatomic", "Hydrogen iodide"),
    _ex("LiH", "水素化リチウム", "diatomic", "Lithium hydride"),
    _ex("NO", "一酸化窒素 (スピン 1)", "diatomic", "Nitric oxide"),
    _ex("S2", "二硫黄 (三重項: スピン 2)", "diatomic", "Disulfur", spin=2),
    _ex("LiF", "フッ化リチウム", "diatomic", "Lithium fluoride", formula="LiF"),
    _ex("NaCl", "塩化ナトリウム (気体の分子)", "diatomic", "Sodium chloride", formula="NaCl"),
    # triatomic
    _ex("CO2", "二酸化炭素", "triatomic", "Carbon dioxide", featured=True),
    _ex("HCN", "シアン化水素", "triatomic", "Hydrogen cyanide"),
    _ex("H2O", "水", "triatomic", "Water", featured=True),
    _ex("H2S", "硫化水素", "triatomic", "Hydrogen sulfide"),
    _ex("O3", "オゾン", "triatomic", "Ozone"),
    _ex("SO2", "二酸化硫黄", "triatomic", "Sulfur dioxide", formula="SO2"),
    _ex("NO2", "二酸化窒素 (スピン 1)", "triatomic", "Nitrogen dioxide"),
    _ex("N2O", "一酸化二窒素 (亜酸化窒素)", "triatomic", "Nitrous oxide"),
    _ex("CS2", "二硫化炭素", "triatomic", "Carbon disulfide"),
    _ex("OCS", "硫化カルボニル", "triatomic", "Carbonyl sulfide", formula="OCS"),
    _ex("H2Se", "セレン化水素", "triatomic", "Hydrogen selenide"),
    _ex("OF2", "二フッ化酸素", "triatomic", "Oxygen difluoride", formula="OF2"),
    _ex("BeH2", "水素化ベリリウム", "triatomic", "Beryllium hydride"),
    _ex("XeF2", "二フッ化キセノン (基底は def2 系を選ぶ)", "triatomic", "Xenon difluoride", formula="XeF2"),
    # hydride
    _ex("NH3", "アンモニア", "hydride", "Ammonia", featured=True),
    _ex("CH4", "メタン", "hydride", "Methane", featured=True),
    _ex("PH3", "ホスフィン", "hydride", "Phosphine"),
    _ex("AsH3", "アルシン", "hydride", "Arsine"),
    _ex("SiH4", "シラン", "hydride", "Silane"),
    _ex("GeH4", "ゲルマン", "hydride", "Germane"),
    _ex("H2O2", "過酸化水素", "hydride", "Hydrogen peroxide"),
    _ex("N2H4", "ヒドラジン", "hydride", "Hydrazine", formula="N2H4"),
    _ex("BH3", "ボラン", "hydride", "Borane"),
    _ex("B2H6", "ジボラン", "hydride", "Diborane"),
    # halide
    _ex("BF3", "三フッ化ホウ素", "halide", "Boron trifluoride"),
    _ex("SF6", "六フッ化硫黄", "halide", "Sulfur hexafluoride"),
    _ex("BCl3", "三塩化ホウ素", "halide", "Boron trichloride"),
    _ex("NF3", "三フッ化窒素", "halide", "Nitrogen trifluoride", formula="NF3"),
    _ex("PCl3", "三塩化リン", "halide", "Phosphorus trichloride", formula="PCl3"),
    _ex("CF4", "四フッ化炭素", "halide", "Carbon tetrafluoride"),
    _ex("CCl4", "四塩化炭素", "halide", "Carbon tetrachloride"),
    _ex("SiCl4", "四塩化ケイ素", "halide", "Silicon tetrachloride", formula="SiCl4"),
    _ex("TiCl4", "四塩化チタン", "halide", "Titanium tetrachloride", formula="TiCl4"),
    _ex("SF4", "四フッ化硫黄", "halide", "Sulfur tetrafluoride", formula="SF4"),
    _ex("ClF3", "三フッ化塩素", "halide", "Chlorine trifluoride"),
    _ex("BrF5", "五フッ化臭素", "halide", "Bromine pentafluoride"),
    _ex("PF5", "五フッ化リン", "halide", "Phosphorus pentafluoride", formula="PF5"),
    _ex("PCl5", "五塩化リン", "halide", "Phosphorus pentachloride", formula="PCl5"),
    _ex("XeF4", "四フッ化キセノン (基底は def2 系を選ぶ)", "halide", "Xenon tetrafluoride", formula="XeF4"),
    _ex("MoF6", "六フッ化モリブデン", "halide", "Molybdenum hexafluoride", formula="MoF6"),
    # oxide
    _ex("SO3", "三酸化硫黄", "oxide", "Sulfur trioxide", formula="SO3"),
    _ex("N2O4", "四酸化二窒素", "oxide", "Dinitrogen tetroxide"),
    _ex("HNO3", "硝酸", "oxide", "Nitric acid"),
    _ex("H2SO4", "硫酸", "oxide", "Sulfuric acid", formula="H2SO4"),
    _ex("H3PO4", "リン酸", "oxide", "Phosphoric acid", formula="H3PO4"),
    _ex("P4", "白リン", "oxide", "White phosphorus"),
    _ex("S8", "八硫黄 (王冠形の環)", "oxide", "Octasulfur"),
    # hydrocarbon
    _ex("C2H2", "アセチレン", "hydrocarbon", "Acetylene"),
    _ex("C2H4", "エチレン", "hydrocarbon", "Ethylene", featured=True),
    _ex("C2H6", "エタン", "hydrocarbon", "Ethane"),
    _ex("C3H8", "プロパン", "hydrocarbon", "Propane"),
    _ex("butane", "ブタン", "hydrocarbon", "Butane"),
    _ex("neopentane", "ネオペンタン", "hydrocarbon", "Neopentane"),
    _ex("cyclopropane", "シクロプロパン", "hydrocarbon", "Cyclopropane"),
    _ex("cyclohexane", "シクロヘキサン (いす形)", "hydrocarbon", "Cyclohexane"),
    _ex("propene", "プロペン (プロピレン)", "hydrocarbon", "Propene"),
    _ex("butadiene", "1,3-ブタジエン", "hydrocarbon", "1,3-Butadiene"),
    _ex("hexatriene", "1,3,5-ヘキサトリエン", "hydrocarbon", "1,3,5-Hexatriene"),
    _ex("cyclobutadiene", "シクロブタジエン", "hydrocarbon", "Cyclobutadiene"),
    _ex("cyclopentadiene", "シクロペンタジエン", "hydrocarbon", "Cyclopentadiene"),
    _ex("cyclooctatetraene", "シクロオクタテトラエン", "hydrocarbon", "Cyclooctatetraene"),
    _ex("propyne", "プロピン", "hydrocarbon", "Propyne"),
    _ex("cubane", "キュバン", "hydrocarbon", "Cubane"),
    _ex("adamantane", "アダマンタン", "hydrocarbon", "Adamantane"),
    # aromatic
    _ex("C6H6", "ベンゼン", "aromatic", "Benzene", featured=True),
    _ex("toluene", "トルエン", "aromatic", "Toluene"),
    _ex("naphthalene", "ナフタレン", "aromatic", "Naphthalene"),
    _ex("anthracene", "アントラセン", "aromatic", "Anthracene"),
    _ex("azulene", "アズレン", "aromatic", "Azulene"),
    _ex("pyridine", "ピリジン", "aromatic", "Pyridine"),
    _ex("pyrrole", "ピロール", "aromatic", "Pyrrole"),
    _ex("furan", "フラン", "aromatic", "Furan"),
    _ex("thiophene", "チオフェン", "aromatic", "Thiophene"),
    _ex("imidazole", "イミダゾール", "aromatic", "Imidazole"),
    _ex("phenol", "フェノール", "aromatic", "Phenol"),
    _ex("aniline", "アニリン", "aromatic", "Aniline"),
    _ex("nitrobenzene", "ニトロベンゼン", "aromatic", "Nitrobenzene"),
    _ex("benzoquinone", "p-ベンゾキノン", "aromatic", "1,4-Benzoquinone"),
    # functional
    _ex("H2CO", "ホルムアルデヒド", "functional", "Formaldehyde", featured=True),
    _ex("methanol", "メタノール", "functional", "Methanol"),
    _ex("ethanol", "エタノール", "functional", "Ethanol"),
    _ex("dimethyl_ether", "ジメチルエーテル", "functional", "Dimethyl ether"),
    _ex("ethylene_oxide", "エチレンオキシド", "functional", "Ethylene oxide"),
    _ex("acetaldehyde", "アセトアルデヒド", "functional", "Acetaldehyde"),
    _ex("acetone", "アセトン", "functional", "Acetone"),
    _ex("acrolein", "アクロレイン", "functional", "Acrolein"),
    _ex("formic_acid", "ギ酸", "functional", "Formic acid"),
    _ex("acetic_acid", "酢酸", "functional", "Acetic acid"),
    _ex("methylamine", "メチルアミン", "functional", "Methylamine"),
    _ex("formamide", "ホルムアミド", "functional", "Formamide"),
    _ex("urea", "尿素", "functional", "Urea"),
    _ex("acetonitrile", "アセトニトリル", "functional", "Acetonitrile"),
    _ex("nitromethane", "ニトロメタン", "functional", "Nitromethane"),
    _ex("CH3F", "フルオロメタン", "functional", "Fluoromethane"),
    _ex("CH3Cl", "クロロメタン", "functional", "Chloromethane"),
    _ex("CHCl3", "クロロホルム", "functional", "Chloroform"),
    _ex("DMSO", "ジメチルスルホキシド (DMSO)", "functional", "Dimethyl sulfoxide"),
    # bio
    _ex("glycine", "グリシン", "bio", "Glycine"),
    _ex("alanine", "L-アラニン", "bio", "L-Alanine"),
    _ex("adenine", "アデニン", "bio", "Adenine"),
    _ex("thymine", "チミン", "bio", "Thymine"),
    _ex("guanine", "グアニン", "bio", "Guanine"),
    _ex("cytosine", "シトシン", "bio", "Cytosine"),
    _ex("glucose", "β-D-グルコース", "bio", "beta-D-Glucopyranose"),
    _ex("caffeine", "カフェイン", "bio", "Caffeine"),
    # atom
    _ex("H", "水素原子 (スピン 1)", "atom", "Hydrogen atom"),
    _ex("He", "ヘリウム原子", "atom", "Helium atom"),
    _ex("Li", "リチウム原子 (スピン 1)", "atom", "Lithium atom"),
    _ex("Be", "ベリリウム原子", "atom", "Beryllium atom"),
    _ex("C", "炭素原子 (スピン 2)", "atom", "Carbon atom"),
    _ex("N", "窒素原子 (スピン 3)", "atom", "Nitrogen atom"),
    _ex("O", "酸素原子 (スピン 2)", "atom", "Oxygen atom"),
    _ex("F", "フッ素原子 (スピン 1)", "atom", "Fluorine atom"),
    _ex("Ne", "ネオン原子", "atom", "Neon atom"),
    _ex("Na", "ナトリウム原子 (スピン 1)", "atom", "Sodium atom"),
    _ex("Cl", "塩素原子 (スピン 1)", "atom", "Chlorine atom"),
    _ex("Ti", "チタン原子 (スピン 2)", "atom", "Titanium atom"),
]
_EXAMPLE_BY_ID = {e["id"]: e for e in EXAMPLES}

EXAMPLES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "examples")


def example_info(example_id: str):
    """The table entry of an example (dict) or None."""
    return _EXAMPLE_BY_ID.get(example_id)


def example_path(example_id: str):
    e = _EXAMPLE_BY_ID.get(example_id)
    return os.path.join(EXAMPLES_DIR, e["file"]) if e else None


def example_formula(example_id: str, symbols) -> str:
    """Displayed formula of an example: the explicit one, else display_formula."""
    e = _EXAMPLE_BY_ID.get(example_id)
    return (e and e["formula"]) or xyzio.display_formula(symbols)


def example_spin(example_id: str, symbols) -> int:
    """Suggested 2S of an example: the explicit one, else suggested_spin."""
    e = _EXAMPLE_BY_ID.get(example_id)
    if e and e["spin"] is not None:
        return int(e["spin"])
    return xyzio.suggested_spin(symbols, 0)


def example_list():
    out = []
    for e in EXAMPLES:
        path = os.path.join(EXAMPLES_DIR, e["file"])
        if not os.path.exists(path):
            continue
        symbols, _, _ = xyzio.read_file(path)
        f = example_formula(e["id"], symbols)
        out.append({"id": e["id"], "label": e["label"], "group": e["group"], "name_en": e["name_en"],
                    "featured": e["featured"], "formula": f, "formula_html": xyzio.formula_html(f),
                    "natoms": len(symbols)})
    return out


def example_groups():
    return [{"id": i, "label": l} for i, l in EXAMPLE_GROUPS]


_XC_OK: dict = {}


def xc_available(xc: str) -> bool:
    """True when this PySCF can run the functional (ωB97X-D needs a dispersion
    library that the PySCF 2.15 wheel does not have)."""
    xc = xc.lower()
    if xc not in _XC_OK:
        try:
            from pyscf.dft import libxc
            from pyscf.scf import dispersion
            dispersion.parse_dft(xc)
            libxc.parse_xc(xc)
            _XC_OK[xc] = True
        except Exception:
            _XC_OK[xc] = False
    return _XC_OK[xc]


def meta_lists():
    funcs = []
    for i, l, n in FUNCTIONALS:
        ok = xc_available(i)
        funcs.append({"id": i, "label": l, "available": ok,
                      "note": n if ok else n + "（このバージョンの PySCF では使えません．）"})
    return {
        "basis_sets": [{"id": i, "label": l, "group": g, "note": n} for i, l, g, n in BASIS_SETS],
        "functionals": funcs,
        "methods": [{"id": i, "label": l} for i, l in METHODS],
        "theories": [{"id": i, "label": l, "group": g, "note": n} for i, l, g, n in THEORIES],
    }


class SettingsError(ValueError):
    def __init__(self, code, message, detail=""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


def normalize_settings(settings: dict | None) -> dict:
    """Fill defaults, lower-case the ids and check the types. Raises SettingsError."""
    s = dict(DEFAULT_SETTINGS)
    for k, v in (settings or {}).items():
        if k in s and v is not None:
            s[k] = v
    s["theory"] = str(s["theory"]).lower()
    s["theory"] = THEORY_ALIASES.get(s["theory"], s["theory"])
    if s["theory"] not in THEORY_IDS:
        raise SettingsError("bad_settings", f"理論「{s['theory']}」は使えません．{', '.join(THEORY_IDS)} から選んでください．")
    s["basis"] = str(s["basis"]).strip().lower()
    s["xc"] = str(s["xc"]).strip().lower()
    s["method"] = str(s["method"]).strip().lower()
    if s["method"] not in METHOD_IDS:
        raise SettingsError("bad_settings", f"計算方法「{s['method']}」は使えません．")
    try:
        s["charge"] = int(s["charge"])
        s["spin"] = int(s["spin"])
    except (TypeError, ValueError):
        raise SettingsError("bad_settings", "電荷とスピンは整数で指定してください．")
    if s["spin"] < 0:
        raise SettingsError("bad_spin", "スピン 2S は 0 以上の整数です．")
    return s


def method_label(settings: dict) -> str:
    """'RHF', 'UKS', 'ROHF', … from the settings (method 'auto' resolved)."""
    kind = resolve_method(settings)
    if settings["theory"] != "dft":   # hf and the correlation methods (HF reference)
        return {"restricted": "RHF", "unrestricted": "UHF", "rohf": "ROHF"}[kind]
    return {"restricted": "RKS", "unrestricted": "UKS", "rohf": "ROKS"}[kind]


def is_correlated(settings: dict) -> bool:
    return settings["theory"] in CORRELATED


def theory_label(settings: dict) -> str:
    """'HF', the functional label ('B3LYP'), 'MP2', 'CCSD' or 'CCSD(T)'."""
    t = settings["theory"]
    if t == "dft":
        for i, l, _ in FUNCTIONALS:
            if i == settings["xc"]:
                return l
        return settings["xc"].upper()
    for i, l, _, _ in THEORIES:
        if i == t:
            return l
    return t.upper()


def basis_label(basis: str) -> str:
    for i, l, _, _ in BASIS_SETS:
        if i == basis:
            return l
    return basis


def resolve_method(settings: dict) -> str:
    m = settings["method"]
    if m == "auto":
        return "restricted" if settings["spin"] == 0 else "unrestricted"
    if m == "restricted" and settings["spin"] != 0:
        return "rohf"
    return m


def check_electrons(symbols, settings: dict):
    """Parity of electrons and spin. Raises SettingsError(bad_spin/bad_charge)."""
    nel = xyzio.n_electrons(symbols, settings["charge"])
    spin = settings["spin"]
    if nel <= 0:
        raise SettingsError("bad_charge", f"電荷 {settings['charge']} では電子が {nel} 個になります．電荷を小さくしてください．")
    if (nel - spin) % 2:
        if nel % 2:
            fix = "電子数が奇数なので，スピン 2S を 1（または 3, 5, …）にしてください．"
        else:
            fix = "電子数が偶数なので，スピン 2S を 0（または 2, 4, …）にしてください．"
        raise SettingsError("bad_spin", f"電子が {nel} 個あり，スピン 2S = {spin} とは偶奇が合いません．{fix}")
    if spin > nel:
        raise SettingsError("bad_spin", f"スピン 2S = {spin} は電子数 {nel} より大きくできません．")
    return nel


# ---------------------------------------------------------------- cost model
#
# Calibration (Mac Studio M3 Ultra, PySCF 2.15.0 wheel, one thread; measured
# with this code, 2026-12-06, plus the two benzene numbers given by the
# course):
#   benzene  RHF/6-31G     nao  66, 12 atoms: SCF 0.5-0.9 s, Hessian 28-29 s
#   benzene  B3LYP/6-31G*  nao  96, 12 atoms: SCF 1.9 s,     Hessian 81 s
#   glucose  RHF/STO-3G    nao  72, 24 atoms: SCF 1.7 s,     Hessian 93 s
#   glucose  RHF/6-31G*    nao 192, 24 atoms: SCF 11 s
#   methane  B3LYP/6-31G*  nao  22,  5 atoms: SCF 0.2 s,     Hessian 1.1 s
# With integral screening the SCF grows roughly like nao^3 here; the
# Hessian needs 3N coupled-perturbed solutions, i.e. natoms * nao^3. The
# constants below are at the upper end of these points. Students' laptops are
# slower than the calibration machine (single-thread speed 1.5-3x lower), so
# the estimate is multiplied by SAFETY before it is classified.
SAFETY = 3.0
_C_SCF = 3.0e-6       # s per nao^3 (HF)
_C_HESS = 1.0e-5      # s per nao^3 per atom
_DFT_FACTOR = 1.5     # SCF with a hybrid functional vs HF at the same nao (grid work)


def _class(seconds: float) -> str:
    if seconds < 15:
        return "light"
    if seconds < 180:
        return "medium"
    return "heavy"


def _human(seconds: float) -> str:
    if seconds < 10:
        return "数秒"
    if seconds < 60:
        return "数十秒"
    if seconds < 300:
        return "数分"
    if seconds < 1800:
        return "十数分から数十分"
    return "1 時間以上"


# Correlation step (same machine, all electrons correlated, o = occupied and
# v = virtual orbitals per spin; measured with this code, 2026-12-07):
#   H2O / CH4 in 6-31G*, cc-pVDZ (nao 18-34): MP2 < 0.01 s, CCSD(T) < 0.1 s
#   H2O    cc-pVTZ  nao  58, o  5: MP2 0.01 s, CCSD 0.28 s, CCSD(T) 0.44 s
#   C6H6   6-31G    nao  66, o 21: MP2 0.07 s, CCSD 1.2 s,  CCSD(T) 3.8 s
#   C6H6   6-31G*   nao  96, o 21: MP2 0.21 s, CCSD 3.6 s
#   glucose 6-31G*  nao 192, o 48: MP2 2.4 s
#   glucose STO-3G  nao  72, o 48: CCSD 3.1 s
# MP2 is dominated by the integral transformation (o·nao^4); one CCSD
# iteration costs o^2 v^4 + o^3 v^3 (about 15 iterations are in the
# constants); (T) costs o^3 v^4. UHF references are not calibrated: a factor
# 2 (MP2) and 3 (CCSD, (T)) for the three spin blocks.
_C_MP2 = 6.0e-11      # s per o·nao^4
_C_CC4 = 2.5e-10      # s per o^2 v^4 (whole CCSD)
_C_CC3 = 1.3e-9       # s per o^3 v^3 (whole CCSD)
_C_T = 8.0e-11        # s per o^3 v^4


def correlation_seconds(nao: int, nelec: int, theory: str, unrestricted: bool) -> float:
    """Estimated seconds of the correlation step alone (calibration machine, no safety factor)."""
    if theory not in CORRELATED:
        return 0.0
    o = max(1.0, nelec / 2.0)
    v = max(1.0, nao - o)
    if theory == "mp2":
        return (0.05 + _C_MP2 * o * nao ** 4) * (2.0 if unrestricted else 1.0)
    t = 0.1 + _C_CC4 * o ** 2 * v ** 4 + _C_CC3 * o ** 3 * v ** 3
    if theory == "ccsd_t":
        t += 0.05 + _C_T * o ** 3 * v ** 4
    return t * (3.0 if unrestricted else 1.0)


def estimate_times(nao: int, natoms: int, theory: str, unrestricted: bool, nelec: int | None = None,
                   n_scan: int = 21):
    f = (_DFT_FACTOR if theory == "dft" else 1.0) * (1.6 if unrestricted else 1.0)
    t_scf = 0.1 + _C_SCF * nao ** 3 * f
    t_corr = correlation_seconds(nao, nelec if nelec is not None else nao, theory, unrestricted)
    t_hess = 0.5 + _C_HESS * nao ** 3 * max(natoms, 1) * (1.6 if unrestricted else 1.0) + t_scf
    n_steps = 6 + 1.5 * natoms
    t_opt = n_steps * 3.0 * t_scf + t_corr  # SCF + gradient per step (reference surface), final correlation
    t_scan = n_scan * (t_scf + t_corr)
    return {"scf": (t_scf + t_corr) * SAFETY, "optimize": t_opt * SAFETY, "vibration": t_hess * SAFETY,
            "scan": t_scan * SAFETY}


def cost_summary(nao: int, natoms: int, settings: dict, nelec: int | None = None, n_scan: int = 21):
    unrestricted = resolve_method(settings) == "unrestricted"
    t = estimate_times(nao, natoms, settings["theory"], unrestricted, nelec, n_scan)
    cost = {k: _class(v) for k, v in t.items()}
    # one short sentence: size + the heaviest relevant step, qualitatively
    # (the UI shows the seconds itself)
    if natoms == 1:
        step, sec = "エネルギー準位の計算", t["scf"]
    elif settings["theory"] in CORRELATED:
        step, sec = "構造緩和", t["optimize"]
    else:
        step, sec = "振動解析", t["vibration"]
    word = {"light": "すぐに終わります", "medium": "少し時間がかかります", "heavy": "かなり時間がかかります"}[_class(sec)]
    hint = f"基底関数 {nao} 個．{step}は{word}．"
    return cost, hint, t
