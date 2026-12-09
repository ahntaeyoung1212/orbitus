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

# Bundled examples: (id, Japanese label, file name in data/examples/)
EXAMPLES = [
    ("H2", "水素分子", "H2.xyz"),
    ("N2", "窒素分子", "N2.xyz"),
    ("O2", "酸素分子 (三重項: スピン 2)", "O2.xyz"),
    ("F2", "フッ素分子", "F2.xyz"),
    ("HF", "フッ化水素", "HF.xyz"),
    ("CO", "一酸化炭素", "CO.xyz"),
    ("OH", "ヒドロキシラジカル (スピン 1)", "OH.xyz"),
    ("CO2", "二酸化炭素", "CO2.xyz"),
    ("HCN", "シアン化水素", "HCN.xyz"),
    ("C2H2", "アセチレン", "C2H2.xyz"),
    ("H2O", "水", "H2O.xyz"),
    ("H2S", "硫化水素", "H2S.xyz"),
    ("NH3", "アンモニア", "NH3.xyz"),
    ("BF3", "三フッ化ホウ素", "BF3.xyz"),
    ("CH4", "メタン", "CH4.xyz"),
    ("H2CO", "ホルムアルデヒド", "H2CO.xyz"),
    ("C2H4", "エチレン", "C2H4.xyz"),
    ("C6H6", "ベンゼン", "C6H6.xyz"),
    ("SF6", "六フッ化硫黄", "SF6.xyz"),
    ("H", "水素原子 (スピン 1)", "H.xyz"),
    ("He", "ヘリウム原子", "He.xyz"),
    ("Li", "リチウム原子 (スピン 1)", "Li.xyz"),
    ("Be", "ベリリウム原子", "Be.xyz"),
    ("C", "炭素原子 (スピン 2)", "C.xyz"),
    ("N", "窒素原子 (スピン 3)", "N.xyz"),
    ("O", "酸素原子 (スピン 2)", "O.xyz"),
    ("F", "フッ素原子 (スピン 1)", "F.xyz"),
    ("Ne", "ネオン原子", "Ne.xyz"),
    ("Na", "ナトリウム原子 (スピン 1)", "Na.xyz"),
    ("Cl", "塩素原子 (スピン 1)", "Cl.xyz"),
    ("Ti", "チタン原子 (スピン 2)", "Ti.xyz"),
]

EXAMPLES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "examples")


def example_path(example_id: str):
    for eid, _, fname in EXAMPLES:
        if eid == example_id:
            return os.path.join(EXAMPLES_DIR, fname)
    return None


def example_list():
    out = []
    for eid, label, fname in EXAMPLES:
        path = os.path.join(EXAMPLES_DIR, fname)
        if not os.path.exists(path):
            continue
        symbols, _, _ = xyzio.read_file(path)
        f = xyzio.display_formula(symbols)
        out.append({"id": eid, "label": label, "formula": f, "formula_html": xyzio.formula_html(f),
                    "natoms": len(symbols)})
    return out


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
