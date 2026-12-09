"""Structure files: XYZ and SDF/MOL V2000 readers, XYZ writer, formula, bonds.

Pure functions, no PySCF, no CrystOD. Coordinates are in Angstrom.

The XYZ reader follows pyscf-cli (``core.read_xyz``): line 1 is the number of
atoms, line 2 a comment, then ``element x y z`` lines; extra columns are
ignored. The SDF reader follows pyscf-cli (``convert.sdf_to_atoms``): the
atom block of a V2000 file (PubChem "3D Conformer" downloads).
"""

from __future__ import annotations

import math
import re

import numpy as np

HARTREE_TO_EV = 27.211386245988

ELEMENTS = [
    "X", "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
    "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
    "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
    "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
    "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
    "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
    "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn",
]
Z_OF = {el: z for z, el in enumerate(ELEMENTS) if z > 0}

# Covalent radii in Angstrom (Cordero et al., Dalton Trans. 2008, 2832).
COVALENT_RADII = {
    "H": 0.31, "He": 0.28, "Li": 1.28, "Be": 0.96, "B": 0.84, "C": 0.76,
    "N": 0.71, "O": 0.66, "F": 0.57, "Ne": 0.58, "Na": 1.66, "Mg": 1.41,
    "Al": 1.21, "Si": 1.11, "P": 1.07, "S": 1.05, "Cl": 1.02, "Ar": 1.06,
    "K": 2.03, "Ca": 1.76, "Sc": 1.70, "Ti": 1.60, "V": 1.53, "Cr": 1.39,
    "Mn": 1.39, "Fe": 1.32, "Co": 1.26, "Ni": 1.24, "Cu": 1.32, "Zn": 1.22,
    "Ga": 1.22, "Ge": 1.20, "As": 1.19, "Se": 1.20, "Br": 1.20, "Kr": 1.16,
    "Rb": 2.20, "Sr": 1.95, "Y": 1.90, "Zr": 1.75, "Nb": 1.64, "Mo": 1.54,
    "Tc": 1.47, "Ru": 1.46, "Rh": 1.42, "Pd": 1.39, "Ag": 1.45, "Cd": 1.44,
    "In": 1.42, "Sn": 1.39, "Sb": 1.39, "Te": 1.38, "I": 1.39, "Xe": 1.40,
}
BOND_FACTOR = 1.25  # as in pyscf-cli (vibmovie.infer_bonds)

# Ground-state 2S of the free atoms (Hund's rules), used for suggested_spin.
ATOM_GROUND_SPIN = {
    "H": 1, "He": 0, "Li": 1, "Be": 0, "B": 1, "C": 2, "N": 3, "O": 2, "F": 1,
    "Ne": 0, "Na": 1, "Mg": 0, "Al": 1, "Si": 2, "P": 3, "S": 2, "Cl": 1,
    "Ar": 0, "K": 1, "Ca": 0, "Sc": 1, "Ti": 2, "V": 3, "Cr": 6, "Mn": 5,
    "Fe": 4, "Co": 3, "Ni": 2, "Cu": 1, "Zn": 0, "Ga": 1, "Ge": 2, "As": 3,
    "Se": 2, "Br": 1, "Kr": 0, "Rb": 1, "Sr": 0, "Ag": 1, "I": 1, "Xe": 0,
}


_ASCII_MAP = {"σ": "sigma", "π": "pi", "δ": "delta", "φ": "phi", "Σ": "Sigma", "Π": "Pi", "Δ": "Delta",
              "Φ": "Phi", "ν": "nu", "∞": "inf", "–": "-", "Å": "A"}


def ascii_text(text: str) -> str:
    """Comment lines of XYZ / cube files: ASCII only (σg -> sigmag, ν1 -> nu1;
    anything else non-ASCII, e.g. a Japanese file name, becomes '?')."""
    out = "".join(_ASCII_MAP.get(ch, ch) for ch in str(text))
    return out.encode("ascii", "replace").decode("ascii")


class StructureError(ValueError):
    """A structure file that cannot be read. The message is Japanese."""


def normalize_element(symbol: str) -> str:
    """'h' -> 'H', 'CL' -> 'Cl', 'C1' -> 'C' (labels with numbers), 'D' -> 'H'."""
    m = re.match(r"([A-Za-z]{1,2})", symbol.strip())
    if not m:
        raise StructureError(f"元素記号「{symbol}」を読めません．")
    s = m.group(1)
    cand = s[0].upper() + s[1:].lower()
    if cand in Z_OF:
        return cand
    if s[0].upper() in Z_OF:
        return s[0].upper()
    if cand in ("D", "T"):
        return "H"
    raise StructureError(f"元素記号「{symbol}」を読めません．")


def _parse_xyz(text: str):
    lines = text.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        raise StructureError("ファイルが空です．")
    try:
        natoms = int(lines[0].split()[0])
    except (ValueError, IndexError):
        raise StructureError(
            "XYZ ファイルの 1 行目は原子の数でなければなりません"
            f"（読んだ内容: 「{lines[0].strip()[:40]}」）．")
    if natoms <= 0:
        raise StructureError(f"1 行目の原子数が {natoms} です．1 以上にしてください．")
    atom_lines = lines[2:2 + natoms]
    if len(atom_lines) < natoms:
        raise StructureError(
            f"1 行目では原子が {natoms} 個とされていますが，座標の行が {len(atom_lines)} 行しかありません．")
    symbols, coords = [], []
    for n, line in enumerate(atom_lines, start=3):
        fields = line.split()
        if len(fields) < 4:
            raise StructureError(f"{n} 行目は「元素 x y z」の形でなければなりません（読んだ内容: 「{line.strip()[:40]}」）．")
        try:
            xyz = [float(v.replace("D", "E").replace("d", "e")) for v in fields[1:4]]
        except ValueError:
            raise StructureError(f"{n} 行目の座標が数値ではありません（読んだ内容: 「{line.strip()[:40]}」）．")
        el = fields[0]
        if el.isdigit():
            z = int(el)
            if not 0 < z < len(ELEMENTS):
                raise StructureError(f"{n} 行目の原子番号 {el} は扱えません．")
            el = ELEMENTS[z]
        symbols.append(normalize_element(el))
        coords.append(xyz)
    comment = lines[1].strip() if len(lines) > 1 else ""
    return symbols, np.array(coords, dtype=float), comment


def _parse_sdf(text: str):
    lines = text.splitlines()
    if len(lines) < 5:
        raise StructureError("SDF ファイルが短すぎます（ヘッダー 3 行，カウント行，原子の行が必要です）．")
    if "V3000" in lines[3]:
        raise StructureError("V3000 形式の SDF には対応していません．PubChem の「3D Conformer」の SDF（V2000）を使ってください．")
    counts = lines[3]
    try:
        natoms = int(counts[0:3]) if counts[0:3].strip() else int(counts.split()[0])
    except ValueError:
        try:
            natoms = int(counts.split()[0])
        except (ValueError, IndexError):
            raise StructureError("SDF ファイルの 4 行目から原子の数を読めません．V2000 形式の SDF ですか？")
    if natoms <= 0:
        raise StructureError(f"SDF ファイルの原子数が {natoms} です．")
    atom_lines = lines[4:4 + natoms]
    if len(atom_lines) < natoms:
        raise StructureError(f"SDF ファイルの原子は {natoms} 個とされていますが，原子の行が足りません．")
    symbols, coords = [], []
    for n, line in enumerate(atom_lines, start=5):
        fields = line.split()
        if len(fields) < 4:
            raise StructureError(f"SDF ファイルの {n} 行目を読めません．")
        try:
            xyz = [float(fields[0]), float(fields[1]), float(fields[2])]
        except ValueError:
            raise StructureError(f"SDF ファイルの {n} 行目の座標が数値ではありません．")
        symbols.append(normalize_element(fields[3]))
        coords.append(xyz)
    return symbols, np.array(coords, dtype=float), lines[0].strip()


def looks_like_sdf(text: str, filename: str = "") -> bool:
    name = filename.lower()
    if name.endswith((".sdf", ".mol", ".sd")):
        return True
    if name.endswith(".xyz"):
        return False
    lines = text.splitlines()
    if len(lines) >= 4 and ("V2000" in lines[3] or "V3000" in lines[3]):
        return True
    return "M  END" in text


def parse_structure(text: str, filename: str = ""):
    """Read XYZ or SDF/MOL V2000 text. Returns ``(symbols, coords (n,3) Å, comment)``."""
    if text is None or not text.strip():
        raise StructureError("ファイルが空です．")
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    if looks_like_sdf(text, filename):
        symbols, coords, comment = _parse_sdf(text)
    else:
        symbols, coords, comment = _parse_xyz(text)
    if not np.all(np.isfinite(coords)):
        raise StructureError("座標に数値でない値（nan，inf）が含まれています．")
    return symbols, coords, comment


def read_file(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    return parse_structure(text, str(path))


def xyz_text(symbols, coords, comment: str = "") -> str:
    out = [f"{len(symbols)}", ascii_text(comment.replace("\n", " "))]
    for s, (x, y, z) in zip(symbols, np.asarray(coords, dtype=float)):
        out.append(f"{s:2s} {x:15.8f} {y:15.8f} {z:15.8f}")
    return "\n".join(out) + "\n"


def write_xyz(path, symbols, coords, comment: str = ""):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(xyz_text(symbols, coords, comment))


def formula(symbols) -> str:
    """Hill formula (C first, then H, then alphabetical; no C: alphabetical)."""
    counts: dict[str, int] = {}
    for s in symbols:
        counts[s] = counts.get(s, 0) + 1
    if "C" in counts:
        keys = ["C"] + (["H"] if "H" in counts else []) + sorted(k for k in counts if k not in ("C", "H"))
    else:
        keys = sorted(counts)
    return "".join(f"{k}{counts[k] if counts[k] > 1 else ''}" for k in keys)


# Conventional formulas of common teaching molecules (Hill order is unusual for them).
_CONVENTIONAL = {"H2O": "H2O", "H3N": "NH3", "H2S": "H2S", "ClH": "HCl", "FH": "HF",
                 "BrH": "HBr", "HO": "OH", "CO2": "CO2", "CHN": "HCN", "BF3": "BF3",
                 "F6S": "SF6", "H4Si": "SiH4", "H3P": "PH3", "HLi": "LiH"}


def display_formula(symbols) -> str:
    f = formula(symbols)
    return _CONVENTIONAL.get(f, f)


def formula_html(f: str) -> str:
    return re.sub(r"(\d+)", r"<sub>\1</sub>", f)


def n_electrons(symbols, charge: int = 0) -> int:
    return int(sum(Z_OF[s] for s in symbols) - charge)


def bonds_and_angles(symbols, coords):
    coords = np.asarray(coords, dtype=float)
    n = len(symbols)
    bonds = []
    neighbours = [[] for _ in range(n)]
    if n > 1:
        d = np.linalg.norm(coords[:, None, :] - coords[None, :, :], axis=2)
        for i in range(n):
            ri = COVALENT_RADII.get(symbols[i], 1.5)
            for j in range(i + 1, n):
                rj = COVALENT_RADII.get(symbols[j], 1.5)
                if d[i, j] <= BOND_FACTOR * (ri + rj):
                    bonds.append({"i": i, "j": j, "length": round(float(d[i, j]), 4)})
                    neighbours[i].append(j)
                    neighbours[j].append(i)
        # An atom without any bond (a deliberately stretched start geometry,
        # such as the lecture's XYZ_H2O.xyz with O-H = 1.54 A) is bonded to its
        # nearest neighbour when that one is within 1.7 x the covalent sum.
        for i in range(n):
            if neighbours[i]:
                continue
            dd = d[i].copy()
            dd[i] = np.inf
            j = int(np.argmin(dd))
            ri = COVALENT_RADII.get(symbols[i], 1.5)
            rj = COVALENT_RADII.get(symbols[j], 1.5)
            if dd[j] <= 1.7 * (ri + rj):
                a, b = min(i, j), max(i, j)
                bonds.append({"i": a, "j": b, "length": round(float(d[a, b]), 4)})
                neighbours[i].append(j)
                neighbours[j].append(i)
        bonds.sort(key=lambda b: (b["i"], b["j"]))
    angles = []
    for j in range(n):
        nb = sorted(neighbours[j])
        for a in range(len(nb)):
            for b in range(a + 1, len(nb)):
                i, k = nb[a], nb[b]
                v1, v2 = coords[i] - coords[j], coords[k] - coords[j]
                c = float(v1 @ v2 / (np.linalg.norm(v1) * np.linalg.norm(v2)))
                angles.append({"i": i, "j": j, "k": k,
                               "angle": round(math.degrees(math.acos(max(-1.0, min(1.0, c)))), 2)})
    return bonds, angles


def suggested_spin(symbols, charge: int = 0) -> int:
    nel = n_electrons(symbols, charge)
    if len(symbols) == 1 and charge == 0 and symbols[0] in ATOM_GROUND_SPIN:
        return ATOM_GROUND_SPIN[symbols[0]]
    if sorted(symbols) == ["O", "O"] and charge == 0:
        return 2  # triplet oxygen
    return nel % 2


def geometry_warnings(symbols, coords) -> list[str]:
    coords = np.asarray(coords, dtype=float)
    out = []
    n = len(symbols)
    if n > 1:
        d = np.linalg.norm(coords[:, None, :] - coords[None, :, :], axis=2)
        d[np.diag_indices(n)] = np.inf
        if d.min() < 0.5:
            i, j = np.unravel_index(int(np.argmin(d)), d.shape)
            out.append(f"原子 {i + 1}（{symbols[i]}）と原子 {j + 1}（{symbols[j]}）が {d.min():.2f} Å しか離れていません．"
                       "座標の単位（Å）を確認してください．")
        bonds, _ = bonds_and_angles(symbols, coords)
        # connected components
        parent = list(range(n))

        def find(a):
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        for b in bonds:
            parent[find(b["i"])] = find(b["j"])
        ncomp = len({find(a) for a in range(n)})
        if ncomp > 1:
            out.append(f"結合でつながっていない部分が {ncomp} つあります（複数の分子，または原子間距離が長すぎる可能性があります）．")
    if n > 60:
        out.append(f"原子が {n} 個あります．計算に長い時間がかかります．")
    return out
