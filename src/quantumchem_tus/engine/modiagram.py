"""CrystOD's quantitative MO diagram (``crystod.mol.PyscfDiagram``) as an HTML string.

PyscfDiagram runs three restricted SCF calculations (molecule, left
fragment, right fragment) in the AO space of the whole molecule and writes a
standalone interactive HTML page. It raises ``SystemExit`` on bad input, so
every call is wrapped with ``except BaseException``.

Default fragments (the API lets the student give both formulas):

1. the heaviest element that occurs exactly once is the right fragment
   ("O" of H2O, "N" of NH3, "C" of CH4, "S" of SF6, "O" of H2CO), the rest
   is the left fragment;
2. otherwise, with two elements: one element per fragment ("H6" | "C6" for
   benzene, "H4" | "C2" for ethylene);
3. otherwise, a homonuclear molecule with an even number of atoms is cut in
   half ("N" | "N");
4. otherwise no guess: the student is asked to give the fragments.
"""

from __future__ import annotations

import os
import re
import tempfile

from . import xyzio


class DiagramError(Exception):
    def __init__(self, code, message, detail=""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


def _counts(symbols):
    c = {}
    for s in symbols:
        c[s] = c.get(s, 0) + 1
    return c


def _fmt(counts):
    # H first for ligand-like fragments ("H2", "H3"), otherwise alphabetical
    keys = sorted(counts, key=lambda k: (k != "C", k != "H", k))
    return "".join(f"{k}{counts[k] if counts[k] > 1 else ''}" for k in keys if counts[k] > 0)


def parse_formula(spec: str):
    spec = spec.strip()
    counts, pos = {}, 0
    for m in re.finditer(r"([A-Z][a-z]?)(\d*)", spec):
        if m.start() != pos:
            break
        counts[m.group(1)] = counts.get(m.group(1), 0) + int(m.group(2) or 1)
        pos = m.end()
    if pos != len(spec) or not counts:
        raise DiagramError("bad_fragment", f"フラグメント「{spec}」を化学式として読めません（例: H2，CH3，O）．")
    return counts


def default_fragments(symbols):
    """(left, right) formulas, or None when no sensible split can be guessed."""
    c = _counts(symbols)
    unique = [s for s in c if c[s] == 1]
    if len(symbols) >= 2 and unique:
        right = max(unique, key=lambda s: xyzio.Z_OF[s])
        rest = dict(c)
        rest[right] -= 1
        return _fmt(rest), right
    if len(c) == 2:
        a, b = sorted(c, key=lambda s: xyzio.Z_OF[s])
        return _fmt({a: c[a]}), _fmt({b: c[b]})
    if len(c) == 1:
        (el, n), = c.items()
        if n % 2 == 0:
            half = _fmt({el: n // 2})
            return half, half
    return None


def check_fragments(symbols, left, right):
    lc, rc = parse_formula(left), parse_formula(right)
    total = _counts(symbols)
    comb = {k: lc.get(k, 0) + rc.get(k, 0) for k in set(lc) | set(rc)}
    if comb != total:
        raise DiagramError("bad_fragment",
                           f"フラグメント {left} と {right} を合わせても分子（{xyzio.display_formula(symbols)}）になりません．"
                           "左右の化学式の原子数の合計が分子と一致するようにしてください．")


def run(symbols, coords, settings, tolerance=0.1, left="", right=""):
    """Returns ``{"html", "left", "right", "note", "homo", "lumo"}``."""
    if len(symbols) < 2:
        raise DiagramError("needs_molecule", "原子 1 個では分子軌道ダイアグラム（フラグメントの組み合わせ）は描けません．")
    left = (left or "").strip()
    right = (right or "").strip()
    if bool(left) != bool(right):
        raise DiagramError("bad_fragment", "左右のフラグメントは両方とも指定するか，両方とも空にしてください．")
    note = ""
    if not left:
        guess = default_fragments(symbols)
        if guess is None:
            raise DiagramError("bad_fragment",
                               "フラグメントの分け方を自動では決められません．左右のフラグメントを化学式で指定してください（例: 左 CH3，右 OH）．")
        left, right = guess
        note = f"フラグメントは自動で {left}（左）と {right}（右）に分けました．"
    check_fragments(symbols, left, right)
    from crystod import mol as cmol
    theory = "dft" if settings["theory"] == "dft" else "scf"
    tmp = tempfile.mkdtemp(prefix="qctus-modiagram-", dir=os.environ.get("PYSCF_TMPDIR") or None)
    xyz = os.path.join(tmp, "molecule.xyz")
    out = os.path.join(tmp, "diagram.html")
    try:
        from . import symmetry
        xin = symmetry.orientation_for_crystod(symbols, coords, max(float(tolerance), 0.01))
        xyzio.write_xyz(xyz, symbols, xin, "QuantumChem-TUS working geometry")
        try:
            d = cmol.PyscfDiagram(xyz, tolerance=max(float(tolerance), 0.01), left_spec=left, right_spec=right,
                                  basis=settings["basis"], theory=theory, xc=settings["xc"],
                                  charge=settings["charge"], spin=settings["spin"])
            d.write_html(out)
        except BaseException as exc:  # SystemExit from CrystOD
            if isinstance(exc, KeyboardInterrupt):
                raise
            msg = str(exc).replace("ERROR: ", "")
            raise DiagramError("modiagram_failed",
                               "CrystOD で分子軌道ダイアグラムを作れませんでした．フラグメントの分け方や基底を変えてみてください．",
                               f"{type(exc).__name__}: {msg}")
        with open(out, encoding="utf-8") as f:
            html = f.read()
        homo = getattr(d, "homo", None)
        lumo = getattr(d, "lumo", None)
        conv = all(c.get("converged", True) for c in getattr(d, "calculations", {}).values())
        if not conv:
            note += " 一部の SCF 計算が収束していません．図は参考程度にしてください．"
        if settings["spin"] != 0:
            note += " 開殻なので，CrystOD は制限開殻 (ROHF / ROKS) で計算しています．"
        if settings["theory"] in ("mp2", "ccsd", "ccsd_t"):
            note += (" 分子軌道は Hartree–Fock の軌道です（MP2 / CCSD / CCSD(T) は全エネルギーを補正しますが，"
                     "軌道の図は参照の HF で描きます）．")
        return {"html": html, "left": d.left_name, "right": d.right_name, "note": note.strip(),
                "schoenflies": getattr(d, "schoenflies", ""),
                "homo": ({"label": homo.label, "energy_ev": float(homo.energy)} if homo else None),
                "lumo": ({"label": lumo.label, "energy_ev": float(lumo.energy)} if lumo else None)}
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
