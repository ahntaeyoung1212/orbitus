"""Point groups, standard orientation, symmetrisation and irrep labels.

This is the ONLY module of OrbiTUS that imports CrystOD (0.5.x from
PyPI). It uses CrystOD's public API (``crystod.mol.get_symmetry``,
``get_permutation_matrices``, ``SCHOENFLIES_TO_HM``) and a few private helpers
(``molecular_salc._table_operations_cartesian``, ``_match_operations``,
``mo_diagram_pyscf._ao_representation``, ``_atom_permutation``); the upper
bound ``CrystOD<0.6`` in pyproject.toml protects them.

Every failure here degrades to "no labels" plus a Japanese note; it never
breaks a calculation.

Kinds of point group (``point_group.kind`` of the API):

- ``table``: CrystOD has the character table; MO labels from the characters
  tr(C^T S Gamma(R) C) of every degenerate set, vibrational labels from the
  characters of kron(P(R), R) on the normal modes, IR/Raman activity from
  ``crystod.phonon_activity.classify_gamma_irreps``.
- ``linear``: C∞v / D∞h. Labels σ, π, δ, φ from the behaviour under rotations
  about the axis (Fourier analysis over N rotation angles), g/u from the
  inversion.
- ``atom``: labels s, p, d, f from the angular momentum of the orbital.
- ``no_table``: the group is known but CrystOD has no table (D4d, D6d, C7v,
  …): no labels.
- ``c1``: labels ``a`` (1a, 2a, …); every vibration is IR and Raman active.
"""

from __future__ import annotations

import math
import re
import threading

import numpy as np

from . import xyzio

HARTREE_TO_EV = 27.211386245988
MO_DEGENERACY_EV = 2e-3          # API: orbitals within 2e-3 eV form one level
SET_MATCH_TOL = 0.2              # max |chi - chi_irrep| for a clear match
ORBITAL_WEIGHT_MIN = 0.75        # projection weight for a per-orbital label
N_LINEAR_ANGLES = 16             # rotation angles of the linear Fourier analysis


# ------------------------------------------------------------------ helpers

def _crystod_ok():
    try:
        import crystod  # noqa: F401
        return True
    except Exception:
        return False


def label_html(schoenflies: str) -> str:
    if schoenflies == "Cinfv":
        return "C<sub>∞v</sub>"
    if schoenflies == "Dinfh":
        return "D<sub>∞h</sub>"
    if not schoenflies:
        return ""
    return schoenflies[0] + (f"<sub>{schoenflies[1:]}</sub>" if len(schoenflies) > 1 else "")


def irrep_html(name: str) -> str:
    """'A1g' -> 'A<sub>1g</sub>', "E'" -> 'E′', 'Σg+' -> 'Σ<sub>g</sub><sup>+</sup>'."""
    m = re.match(r"^([A-Za-zΣΠΔΦσπδφ])([0-9]*[gu]?)('*|\"?)([+-]?)$", name)
    if not m:
        return name
    head, sub, prime, sign = m.groups()
    out = head
    if sub:
        out += f"<sub>{sub}</sub>"
    if prime:
        out += prime.replace("''", "″").replace('"', "″").replace("'", "′")
    if sign:
        out += f"<sup>{sign}</sup>"
    return out


def gamma_text(counts: list[tuple[str, int]]):
    parts = [(f"{n}{k}" if n > 1 else k) for k, n in counts if n > 0]
    parts_html = [(f"{n}{irrep_html(k)}" if n > 1 else irrep_html(k)) for k, n in counts if n > 0]
    return " + ".join(parts), " + ".join(parts_html)


def lower_irrep(name: str) -> str:
    return name[0].lower() + name[1:] if name else name


def _rotation_to_z(axis):
    """Proper rotation matrix Q with Q @ axis = +z."""
    axis = np.asarray(axis, float)
    axis = axis / np.linalg.norm(axis)
    z = np.array([0.0, 0.0, 1.0])
    v = np.cross(axis, z)
    s = np.linalg.norm(v)
    c = float(axis @ z)
    if s < 1e-12:
        return np.eye(3) if c > 0 else np.diag([1.0, -1.0, -1.0])
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]]) / s
    ang = math.atan2(s, c)
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * K @ K


def _rot_z(phi):
    c, s = math.cos(phi), math.sin(phi)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def atom_permutation(coords, symbols, R, tol):
    """perm[j] = i when R maps atom j onto atom i (same element), else None."""
    mapped = np.asarray(coords) @ np.asarray(R).T
    perm = []
    used = set()
    for j, pos in enumerate(mapped):
        d = np.linalg.norm(coords - pos, axis=1)
        d = np.where(np.array(symbols) == symbols[j], d, np.inf)
        i = int(np.argmin(d))
        if d[i] > tol or i in used:
            return None
        perm.append(i)
        used.add(i)
    return perm


def _centre_of_mass(symbols, coords):
    from pyscf.data import elements
    m = np.array([elements.MASSES[xyzio.Z_OF[s]] for s in symbols])
    return (m[:, None] * coords).sum(axis=0) / m.sum()


# --------------------------------------------------------------- detection

_PATCH_LOCK = threading.Lock()
EIGEN_TOLERANCES = (0.01, 0.03, 0.1, 1e-4)   # 1e-4 last: on ties the earlier result is kept


def _detect(symbols, X0, tol):
    """``crystod.mol.get_symmetry`` with a few eigenvalue tolerances of pymatgen.

    pymatgen's PointGroupAnalyzer first classifies the molecule by its
    principal moments of inertia with a relative ``eigen_tolerance`` (0.01 by
    default). A methane with 0.01 Å of noise is then an asymmetric top and
    comes out as Cs although every Td operation holds within the distance
    tolerance. CrystOD does not pass that parameter, so the analyzer class is
    wrapped for the duration of the call. Every operation found is still
    checked by pymatgen against the distance tolerance, so the group with the
    most operations is a genuine symmetry group within ``tol``.

    The opposite failure needs a tiny tolerance: two moments that are equal by
    accident (cyclopentadiene, C2v: 0.5036 and 0.5102 normalised) make every
    wider ``eigen_tolerance`` call the molecule a symmetric top, so pymatgen
    looks for a rotation axis only along the unique axis and ends with Cs; with
    1e-4 it is an asymmetric top and comes out as C2v. That value comes last,
    so a molecule that gains no operations keeps the result of the wider ones.
    """
    import pymatgen.symmetry.analyzer as pa
    from pymatgen.core import Molecule
    from crystod import mol as cmol
    molecule = Molecule(symbols, X0)
    best = None
    with _PATCH_LOCK:
        original = pa.PointGroupAnalyzer
        try:
            for et in EIGEN_TOLERANCES:
                class _Analyzer(original):
                    def __init__(self, mol, tolerance=0.3, eigen_tolerance=0.01, matrix_tolerance=0.1,
                                 _et=et):
                        super().__init__(mol, tolerance=tolerance, eigen_tolerance=_et,
                                         matrix_tolerance=matrix_tolerance)
                pa.PointGroupAnalyzer = _Analyzer
                try:
                    sch, ops = cmol.get_symmetry(molecule, tol)
                except BaseException as exc:
                    if isinstance(exc, KeyboardInterrupt):
                        raise
                    continue
                sch = str(sch)
                if "*" in sch and not _linear_ok(symbols, X0, sch, tol):
                    continue  # a wide eigen_tolerance can call a bent molecule linear
                rank = (1, 0) if "*" in sch else (0, len(ops))
                if best is None or rank > best[0]:
                    best = (rank, sch, ops)
                if "*" in sch:
                    break
        finally:
            pa.PointGroupAnalyzer = original
    if best is None:
        raise RuntimeError("point group detection failed")
    return best[1], best[2]


def _linear_ok(symbols, X0, sch, tol):
    """All atoms within ``tol`` of one line (and inversion-symmetric for D∞h)."""
    _, _, Vt = np.linalg.svd(X0)
    a = Vt[0]
    perp = X0 - np.outer(X0 @ a, a)
    if np.max(np.linalg.norm(perp, axis=1)) > tol:
        return False
    if sch.startswith("D"):
        return atom_permutation(X0, symbols, -np.eye(3), 2 * tol) is not None
    return True


# Classes on which atoms are preferred (in this order) when several
# orientations of the same table fit the molecule: a planar C2v molecule lies
# in the yz plane (Mulliken's convention, H2O HOMO = 1b1); the C2' axes of
# D4h / D6h pass through atoms (benzene). This canonical frame does not depend
# on the input orientation; _crystod_convention then applies CrystOD's own
# choice to it (for planar D2h molecules CrystOD uses the xz plane, so the
# HOMO of ethylene is 1b2u, as in CrystOD's MO diagram).
_PREFERRED_CLASSES = ("sgvyz", "sgyz", "C2", "C2'", "C'2", "sgv")
_NORMALIZERS: dict = {}


def _normalizer(hm, table_ops):
    """Orthogonal matrices N with N G N^T = G for the table group G (cached).

    Candidates: the 48 signed permutation matrices times rotations about z by
    multiples of 15°; enough for every table of CrystOD (cubic, hexagonal,
    tetragonal, orthorhombic and the fivefold groups with their own axes).
    """
    if hm in _NORMALIZERS:
        return _NORMALIZERS[hm]
    import itertools
    T = np.asarray(table_ops, float)
    flat = T.reshape(len(T), 9)
    out = []
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1.0, -1.0), repeat=3):
            P = np.zeros((3, 3))
            for i, j in enumerate(perm):
                P[i, j] = signs[i]
            for k in range(24):
                N = _rot_z(math.pi * k / 12) @ P
                C = np.einsum("ij,njk,lk->nil", N, T, N).reshape(len(T), 9)
                d = np.abs(C[:, None, :] - flat[None, :, :]).max(axis=2)
                if np.all(d.min(axis=1) < 1e-6):
                    if not any(np.allclose(N, M, atol=1e-8) for M in out):
                        out.append(N)
    _NORMALIZERS[hm] = out
    return out


def _canonical_frame(hm, symbols, X0, U, table_ops, table_classes, rotation_list, tol):
    """Choose among the orientations that fit the table the conventional one.

    ``U`` (from CrystOD's ``_match_operations``) is one rotation that maps the
    molecular operations onto the table operations; N U fits as well for every
    N of the normalizer. The choice depends on the input orientation, which
    would make labels such as b1u / b2u of benzene change when the input file
    is rotated. Here the orientation is chosen by an orientation-free rule:
    most atoms on the symmetry elements of the classes in
    ``_PREFERRED_CLASSES``, then of the other classes in table order, then a
    canonical ordering of the coordinates. The result is always a proper
    rotation (a chiral molecule is never mirrored).
    """
    rot = [rotation_list] if isinstance(rotation_list, str) else list(rotation_list)
    order = [c for c in _PREFERRED_CLASSES if c in rot] + [c for c in rot if c not in _PREFERRED_CLASSES]
    T = np.asarray(table_ops, float)
    Z = np.array([xyzio.Z_OF[s] for s in symbols])
    best = None
    for N in _normalizer(hm, table_ops):
        V = N @ U
        if np.linalg.det(V) < 0:
            # -V gives the same conjugation of the operations but is proper
            V = -V
        X = X0 @ V.T
        fixed = np.linalg.norm(np.einsum("nij,aj->nai", T, X) - X[None], axis=2) < tol  # (ops, atoms)
        counts = {}
        for k, c in enumerate(table_classes):
            counts[c] = counts.get(c, 0) + int(fixed[k].sum())
        score = tuple(counts.get(c, 0) for c in order)
        rows = sorted(zip(Z, *np.round(X.T, 2).tolist()))
        key = (score, tuple(rows))
        if best is None or key > best[0]:
            best = (key, V)
    return best[1]


def _crystod_frame(symbols, X, tol):
    """The coordinates PyscfDiagram would work in for input ``X`` (or None)."""
    from pymatgen.core import Molecule
    from crystod import mol as cmol
    from crystod.molecular_salc import _match_operations, _table_operations_cartesian, point_group_table
    m = Molecule(symbols, X)
    sch, ops = cmol.get_symmetry(m.get_centered_molecule(), tol)
    hm = cmol.SCHOENFLIES_TO_HM.get(str(sch))
    if hm is None:
        return None, None, None
    ct = point_group_table(hm)
    table_ops, table_classes = _table_operations_cartesian(ct)
    U, _ = _match_operations(ops, table_ops, table_classes)
    return (np.asarray(X) - np.asarray(m.center_of_mass)) @ np.asarray(U).T, np.asarray(U, float), str(sch)


def _crystod_input(X):
    """Coordinates rounded to 1e-8 Å (the precision of the XYZ file that
    PyscfDiagram reads). CrystOD's choice among equivalent orientations
    depends on the last bits of its input (the order in which pymatgen finds
    the operations), so it gets bit-identical input in both places."""
    return np.round(np.asarray(X, float), 8) + 0.0


def _crystod_convention(symbols, X, schoenflies, table_ops, table_classes, tol):
    """Rotate the canonical frame into the frame CrystOD's PyscfDiagram picks.

    CrystOD (``_match_operations``) chooses among the equivalent orientations
    by its own rule (for D2h it puts a planar molecule into the xz plane).
    Taking over that choice keeps the labels of the SCF result (b3u, b2u, …)
    the same as those of the MO diagram. Starting from the canonical frame the
    result does not depend on the input orientation. An improper choice is
    made proper with an improper operation of the molecule; a chiral molecule
    keeps the canonical frame.
    """
    try:
        Y, U, sch = _crystod_frame(symbols, _crystod_input(X), max(tol, 0.01))
        if Y is None or sch != schoenflies:
            return X
        if np.linalg.det(U) < 0:
            improper = [np.asarray(R, float) for R in table_ops if np.linalg.det(R) < 0]
            if not improper:
                return X
            U = U @ improper[0]
        # U maps one table frame onto another, so it is (up to the noise of
        # pymatgen's operations) an element of the normalizer: use the exact one
        from crystod import mol as cmol
        hm = cmol.SCHOENFLIES_TO_HM.get(schoenflies)
        cands = [N for N in _normalizer(hm, table_ops) if np.linalg.det(N) > 0]
        N = min(cands, key=lambda M: float(np.abs(M - U).max()))
        if float(np.abs(N - U).max()) > 1e-3:
            return X
        X2 = np.asarray(X, float) @ N.T
        for R in table_ops:
            if atom_permutation(X2, symbols, R, 1e-6) is None:
                return X
        return X2
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt):
            raise
        return X


def orientation_for_crystod(symbols, coords, tolerance=0.1):
    """Input coordinates for CrystOD's PyscfDiagram that keep our working frame.

    The working frame is CrystOD's choice applied to the canonical frame (see
    ``_crystod_convention``), so the canonical frame of ``coords`` is the input
    that PyscfDiagram maps back onto ``coords``. Falls back to ``coords``.
    """
    W = np.asarray(coords, float)
    try:
        Xc, pg, _ = analyze(symbols, W, tolerance, True, _crystod_step=False)
        if pg.get("kind") != "table":
            return W
        Xin = _crystod_input(Xc)
        Y, _, _ = _crystod_frame(symbols, Xin, max(tolerance, 0.01))
        if Y is not None and _same_set(Y, W, symbols):
            return Xin
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt):
            raise
    return W


def _same_set(Y, W, symbols):
    for j, y in enumerate(Y):
        d = np.linalg.norm(W - y, axis=1)
        d = np.where(np.array(symbols) == symbols[j], d, np.inf)
        if d.min() > 1e-3:
            return False
    return True


# --------------------------------------------------------------- analysis

def _group_average(symbols, coords, ops, tol, max_iter=8):
    """Average the structure over the group (exact operations).

    For every operation R with atom map j -> i (R x_j ≈ x_i), R^T x_i is an
    estimate of x_j; the mean over the group is invariant to machine
    precision when the operations form a group. Iterated (at most
    ``max_iter`` times) until the change is below 1e-12 Å, because the atom
    matching of a strongly distorted input can improve after the first pass.
    Returns ``(coords, ok)``.
    """
    X = np.array(coords, float)
    for _ in range(max_iter):
        total = np.zeros_like(X)
        for R in ops:
            perm = atom_permutation(X, symbols, R, tol)
            if perm is None:
                return np.array(coords, float), False
            total += X[perm] @ np.asarray(R)
        Xn = total / len(ops)
        change = float(np.max(np.linalg.norm(Xn - X, axis=1))) if len(X) else 0.0
        X = Xn
        if change < 1e-12:
            break
    return X, True


def _point_group_dict(**kw):
    base = {"schoenflies": "C1", "label_html": "C<sub>1</sub>", "order": 1, "kind": "c1",
            "irreps": ["A"], "tolerance": 0.1, "symmetrized": False, "max_shift": 0.0, "note": ""}
    base.update(kw)
    return base


def analyze(symbols, coords, tolerance=0.1, symmetrize=True, _crystod_step=True):
    """Centre, detect the point group, rotate into the standard orientation and
    (optionally) symmetrise.

    Returns ``(working_coords, point_group, symdata)``: the working geometry
    (Å), the ``point_group`` object of the API, and a picklable dict that the
    labelling functions need (``kind``, ``hm``, ``ops`` (list of 3x3 in the
    working frame), ``classes``, ``tolerance``, ``schoenflies``).
    """
    symbols = list(symbols)
    X0 = np.array(coords, float)
    X0 = X0 - _centre_of_mass(symbols, X0)
    tol = float(tolerance)
    sym = {"kind": "c1", "hm": None, "ops": [], "classes": [], "tolerance": tol,
           "schoenflies": "C1", "symmetrized": False}

    if len(symbols) == 1:
        pg = _point_group_dict(schoenflies="Kh", label_html="K<sub>h</sub>", order=None, kind="atom",
                               irreps=["s", "p", "d", "f"], tolerance=tol, symmetrized=bool(symmetrize),
                               max_shift=0.0)
        sym.update(kind="atom", schoenflies="Kh", symmetrized=bool(symmetrize))
        return np.zeros((1, 3)), pg, sym

    try:
        from crystod import mol as cmol
        schoenflies, ops = _detect(symbols, X0, tol)
        ops = [_snap_operation(R) for R in ops]
    except BaseException as exc:  # SystemExit from CrystOD, pymatgen errors
        if isinstance(exc, KeyboardInterrupt):
            raise
        pg = _point_group_dict(kind="no_table", schoenflies="?", label_html="?", order=None, irreps=[],
                               tolerance=tol,
                               note=f"点群を判定できませんでした（{type(exc).__name__}）．既約表現のラベルはつけません．")
        sym.update(kind="no_table", schoenflies="?")
        return X0, pg, sym

    # ---- linear molecules
    if "*" in schoenflies:
        centro = schoenflies.startswith("D")
        name = "Dinfh" if centro else "Cinfv"
        _, _, Vt = np.linalg.svd(X0)
        Q = _rotation_to_z(Vt[0])
        X = X0 @ Q.T
        shift = 0.0
        did = False
        if symmetrize:
            Xs = X.copy()
            Xs[:, :2] = 0.0
            ok = True
            if centro:
                inv = -np.eye(3)
                Xs, ok = _group_average(symbols, Xs, [np.eye(3), inv], max(tol, 1e-3) * 2)
            if ok:
                Xs[:, 2] -= _centre_of_mass(symbols, Xs)[2]
                shift = float(np.max(np.linalg.norm(Xs - X, axis=1)))
                X, did = Xs, True
        pg = _point_group_dict(schoenflies=name, label_html=label_html(name), order=None, kind="linear",
                               irreps=(["Σg+", "Σu+", "Πg", "Πu", "Δg", "Δu"] if centro else ["Σ+", "Π", "Δ"]),
                               tolerance=tol, symmetrized=did, max_shift=shift)
        sym.update(kind="linear", schoenflies=name, centro=centro, symmetrized=did)
        return X, pg, sym

    if schoenflies == "C1":
        pg = _point_group_dict(tolerance=tol)
        return X0, pg, sym

    # ---- groups with a CrystOD character table
    hm = cmol.SCHOENFLIES_TO_HM.get(schoenflies)
    if hm is not None:
        try:
            from crystod.molecular_salc import (_match_operations, _table_operations_cartesian,
                                                point_group_table)
            ct = point_group_table(hm)
            table_ops, table_classes = _table_operations_cartesian(ct)
            U, matched = _match_operations(ops, table_ops, table_classes)
            U = _canonical_frame(hm, symbols, X0, np.asarray(U, float), table_ops, table_classes,
                                 ct["rotation_list"], tol)
            X = X0 @ U.T
            # in this frame the molecule is invariant under the table operations
            ops_std = [np.asarray(R, float) for R in table_ops]
            classes = list(table_classes)
            shift, did = 0.0, False
            note = ""
            if symmetrize:
                Xs, ok = _group_average(symbols, X, ops_std, max(2 * tol, 1e-3))
                if ok:
                    shift = float(np.max(np.linalg.norm(Xs - X, axis=1)))
                    X, did = Xs, True
                else:
                    note = "対称化に失敗しました（原子の対応がとれません）．入力の構造をそのまま使います．"
            if _crystod_step:
                X = _crystod_convention(symbols, X, schoenflies, table_ops, table_classes, tol)
            irreps = list(ct["character_table"])
            pg = _point_group_dict(schoenflies=schoenflies, label_html=label_html(schoenflies),
                                   order=len(ops_std), kind="table", irreps=irreps, tolerance=tol,
                                   symmetrized=did, max_shift=shift, note=note)
            sym.update(kind="table", hm=hm, ops=ops_std, classes=classes, schoenflies=schoenflies,
                       symmetrized=did)
            return X, pg, sym
        except BaseException as exc:
            if isinstance(exc, KeyboardInterrupt):
                raise
            note = (f"点群 {schoenflies} の対称操作を指標表と対応づけられませんでした．"
                    "許容誤差を変えると判定できることがあります．既約表現のラベルはつけません．")
            return _no_table(symbols, X0, schoenflies, ops, tol, symmetrize, note, sym)

    note = f"点群 {schoenflies} の指標表が CrystOD にないため，既約表現のラベルはつけません．"
    return _no_table(symbols, X0, schoenflies, ops, tol, symmetrize, note, sym)


def _no_table(symbols, X0, schoenflies, ops, tol, symmetrize, note, sym):
    """Recognised group without a table: principal axis along z, approximate symmetrisation."""
    best = None
    for R in ops:
        R = np.asarray(R, float)
        if np.linalg.det(R) < 0:
            continue
        ang = math.acos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2)))
        if ang < 1e-3:
            continue
        w, v = np.linalg.eig(R)
        axis = np.real(v[:, int(np.argmin(np.abs(w - 1)))])
        order = round(2 * math.pi / ang)
        if best is None or order > best[0]:
            best = (order, axis)
    Q = _rotation_to_z(best[1]) if best else np.eye(3)
    X = X0 @ Q.T
    shift, did = 0.0, False
    if symmetrize and ops:
        ops_q = [Q @ np.asarray(R, float) @ Q.T for R in ops]
        # make the pymatgen matrices orthogonal before averaging
        ops_q = [_nearest_orthogonal(R) for R in ops_q]
        Xs, ok = _group_average(symbols, X, ops_q, max(2 * tol, 1e-3), max_iter=1)
        if ok:
            shift = float(np.max(np.linalg.norm(Xs - X, axis=1)))
            X, did = Xs, True
    pg = _point_group_dict(schoenflies=schoenflies, label_html=label_html(schoenflies), order=len(ops) or None,
                           kind="no_table", irreps=[], tolerance=tol, symmetrized=did, max_shift=shift, note=note)
    sym.update(kind="no_table", schoenflies=schoenflies, symmetrized=did)
    return X, pg, sym


def _snap_operation(R):
    """The exact point operation closest to an approximate one.

    pymatgen returns the operations of a slightly distorted input with errors
    of the order of the distortion (a mirror that is a rotoreflection by
    179.99°, for example). CrystOD's matching compares rotation angles
    rounded to 1e-3 rad, so the angle is snapped to 2πk/n (n ≤ 12) and the
    matrix rebuilt from axis and angle (Rodrigues); improper operations are
    handled as -1 times a proper rotation.
    """
    R = np.asarray(R, float)
    det = 1.0 if np.linalg.det(R) > 0 else -1.0
    P = _nearest_orthogonal(det * R)
    c = max(-1.0, min(1.0, (np.trace(P) - 1.0) / 2.0))
    v = np.array([P[2, 1] - P[1, 2], P[0, 2] - P[2, 0], P[1, 0] - P[0, 1]])
    ang = math.atan2(np.linalg.norm(v) / 2.0, c)
    best = (abs(ang), 0.0)
    for n in range(1, 13):
        for k in range(0, n + 1):
            a = 2 * math.pi * k / n
            if a > math.pi + 1e-9:
                continue
            if abs(ang - a) < best[0] - 1e-12:
                best = (abs(ang - a), a)
    target = best[1] if best[0] < 0.02 else ang
    if target < 1e-9:
        return det * np.eye(3)
    if abs(target - math.pi) < 1e-9 or np.linalg.norm(v) < 1e-6:
        w, vec = np.linalg.eigh((P + P.T) / 2)
        axis = vec[:, int(np.argmax(w))]
    else:
        axis = v / np.linalg.norm(v)
    K = np.array([[0, -axis[2], axis[1]], [axis[2], 0, -axis[0]], [-axis[1], axis[0], 0]])
    Pn = np.eye(3) + math.sin(target) * K + (1 - math.cos(target)) * K @ K
    return det * Pn


def _nearest_orthogonal(R):
    u, _, vt = np.linalg.svd(R)
    return u @ vt


# --------------------------------------------------------- table helpers

def _table(sym):
    from crystod.molecular_salc import point_group_table
    ct = point_group_table(sym["hm"])
    rot = ct["rotation_list"]
    rot = [rot] if isinstance(rot, str) else list(rot)
    chars = {k: np.real(np.atleast_1d(np.asarray(v, dtype=complex))).astype(float)
             for k, v in ct["character_table"].items()}
    return ct, rot, chars


def _per_op_chars(sym, rot, chars):
    idx = [rot.index(c) for c in sym["classes"]]
    return {k: v[idx] for k, v in chars.items()}


def _irrep_dims_and_norms(per_op, h, chars):
    dims = {k: int(round(v[0])) for k, v in chars.items()}  # class E first in every table
    norms = {k: float(v @ v) / h for k, v in per_op.items()}
    return dims, norms


def _identity_index(ops):
    for k, R in enumerate(ops):
        if np.allclose(R, np.eye(3), atol=1e-8):
            return k
    return 0


def _match_set(chi, per_op, dims, dim):
    """Irrep whose characters match ``chi`` (per op) for a set of size ``dim``."""
    best, dev = None, np.inf
    for k, v in per_op.items():
        if dims[k] != dim:
            continue
        d = float(np.max(np.abs(v - chi)))
        if d < dev:
            best, dev = k, d
    return (best, dev) if dev <= SET_MATCH_TOL else (None, dev)


def _projection_weights(vectors, metric_ops, per_op, dims, norms, h):
    """weights[i][irrep] = v_i^T (M Gamma-projector) v_i / v_i^T M v_i.

    ``metric_ops[k]`` is M Gamma(R_k) (S Gamma for MOs, Gamma for modes).
    """
    out = {}
    for name, chi in per_op.items():
        A = sum(c * Mk for c, Mk in zip(chi, metric_ops)) * (dims[name] / (h * norms[name]))
        out[name] = np.einsum("pi,pq,qi->i", vectors, A, vectors)
    return out


def _numbered(labels_in_energy_order, dims):
    """'a1' -> '1a1', '2a1', … with n = 1 + k // dim (k orbitals of that irrep before)."""
    count = {}
    out = []
    for lab in labels_in_energy_order:
        if not lab:
            out.append("")
            continue
        k = count.get(lab, 0)
        count[lab] = k + 1
        out.append(f"{1 + k // dims.get(lab, 1)}{lab}")
    return out


def _groups_by_value(values, tol):
    """Consecutive groups (in the given order, assumed sorted) within ``tol``."""
    groups = []
    for i, v in enumerate(values):
        if groups and abs(values[groups[-1][-1]] - v) < tol:
            groups[-1].append(i)
        else:
            groups.append([i])
    return groups


# ------------------------------------------------------------- MO labels

def mo_labels(mol, sym, mo_coeff, mo_energy):
    """Irrep and numbered label of every orbital of one spin channel.

    ``mol`` is the PySCF Mole in the working frame (spherical AOs). Returns
    ``(irreps, labels, note)`` where ``irreps[i]`` is lower case ('' when
    unknown) and ``labels[i]`` e.g. '1b1' ('' when unknown).
    """
    n = mo_coeff.shape[1]
    empty = ([""] * n, [""] * n)
    kind = sym.get("kind")
    try:
        if kind == "c1":
            irr = ["a"] * n
            return irr, _numbered(irr, {"a": 1}), ""
        if kind == "no_table":
            return (*empty, "")
        if mol.cart:
            return (*empty, "直交座標型の基底関数ではラベルをつけられません．")
        S = mol.intor_symmetric("int1e_ovlp")
        if kind == "atom":
            return _atom_mo_labels(mol, S, mo_coeff)
        coords = mol.atom_coords(unit="Angstrom")
        symbols = [mol.atom_pure_symbol(i) for i in range(mol.natm)]
        ptol = 1e-3 if sym.get("symmetrized") else max(2 * sym["tolerance"], 1e-3)
        if kind == "linear":
            return _linear_mo_labels(mol, S, mo_coeff, coords, symbols, sym, ptol)
        if kind == "table":
            return _table_mo_labels(mol, S, mo_coeff, mo_energy, coords, symbols, sym, ptol)
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt):
            raise
        return (*empty, f"既約表現のラベルづけに失敗しました（{type(exc).__name__}: {exc}）．")
    return (*empty, "")


def _ao_rep(mol, R, perm):
    from crystod.mo_diagram_pyscf import _ao_representation
    return _ao_representation(mol, np.asarray(R, float), perm)


def _table_mo_labels(mol, S, C, e, coords, symbols, sym, ptol):
    ct, rot, chars = _table(sym)
    ops = sym["ops"]
    h = len(ops)
    per_op = _per_op_chars(sym, rot, chars)
    dims, norms = _irrep_dims_and_norms(per_op, h, chars)
    SG = []
    for R in ops:
        perm = atom_permutation(coords, symbols, R, ptol)
        if perm is None:
            n = C.shape[1]
            return [""] * n, [""] * n, "構造が点群の対称性をもたないため，軌道のラベルをつけられません．"
        SG.append(S @ _ao_rep(mol, R, perm))
    n = C.shape[1]
    e_ev = np.asarray(e) * HARTREE_TO_EV
    order = np.argsort(e_ev, kind="stable")
    groups = _groups_by_value(list(e_ev[order]), MO_DEGENERACY_EV)
    irreps = [""] * n
    weights = None
    unclear = 0
    for g in groups:
        idx = [int(order[i]) for i in g]
        Cg = C[:, idx]
        chi = np.array([np.trace(Cg.T @ M @ Cg) for M in SG])
        name, _ = _match_set(chi, per_op, dims, len(idx))
        if name is not None:
            for i in idx:
                irreps[i] = lower_irrep(name)
            continue
        # accidental degeneracy or a slightly unsymmetric set: per orbital
        if weights is None:
            weights = _projection_weights(C, SG, per_op, dims, norms, h)
        for i in idx:
            best = max(weights, key=lambda k: weights[k][i])
            if weights[best][i] >= ORBITAL_WEIGHT_MIN:
                irreps[i] = lower_irrep(best)
            else:
                unclear += 1
    ldims = {lower_irrep(k): v for k, v in dims.items()}
    labels_sorted = _numbered([irreps[int(i)] for i in order], ldims)
    labels = [""] * n
    for pos, i in enumerate(order):
        labels[int(i)] = labels_sorted[pos]
    note = ""
    if unclear:
        note = f"{unclear} 個の軌道は既約表現をはっきり決められなかったため，ラベルを空にしています．"
    return irreps, labels, note


def _linear_mo_labels(mol, S, C, coords, symbols, sym, ptol):
    n = C.shape[1]
    ident = list(range(mol.natm))
    N = N_LINEAR_ANGLES
    phis = [2 * math.pi * k / N for k in range(N)]
    f = np.zeros((N, n))
    for k, phi in enumerate(phis):
        G = _ao_rep(mol, _rot_z(phi), ident)
        f[k] = np.einsum("pi,pq,qi->i", C, S @ G, C)
    names = {0: "σ", 1: "π", 2: "δ", 3: "φ"}
    parity = None
    if sym.get("centro"):
        perm = atom_permutation(coords, symbols, -np.eye(3), ptol)
        if perm is None:
            return [""] * n, [""] * n, "構造が反転対称をもたないため，軌道のラベルをつけられません．"
        parity = np.einsum("pi,pq,qi->i", C, S @ _ao_rep(mol, -np.eye(3), perm), C)
    irreps = []
    unclear = 0
    for i in range(n):
        w = {}
        for m in range(0, 4):
            a = float(np.mean([f[k, i] * math.cos(m * phis[k]) for k in range(N)]))
            w[m] = a if m == 0 else 2 * a
        m_best = max(w, key=w.get)
        lab = names[m_best] if w[m_best] >= ORBITAL_WEIGHT_MIN else ""
        if lab and parity is not None:
            p = parity[i]
            lab = lab + ("g" if p >= ORBITAL_WEIGHT_MIN else "u" if p <= -ORBITAL_WEIGHT_MIN else "?")
            if lab.endswith("?"):
                lab = ""
        if not lab:
            unclear += 1
        irreps.append(lab)
    dims = {}
    for lab in set(irreps):
        if lab:
            dims[lab] = 1 if lab.startswith("σ") else 2
    e_order = list(range(n))  # PySCF orbitals are in energy order
    labels = _numbered([irreps[i] for i in e_order], dims)
    note = f"{unclear} 個の軌道は σ，π，δ を決められなかったため，ラベルを空にしています．" if unclear else ""
    return irreps, labels, note


def _atom_mo_labels(mol, S, C):
    n = C.shape[1]
    ao_l = np.zeros(mol.nao_nr(), dtype=int)
    loc = mol.ao_loc_nr()
    for sh in range(mol.nbas):
        ao_l[loc[sh]:loc[sh + 1]] = mol.bas_angular(sh)
    SC = S @ C
    names = "spdfghi"
    irreps = []
    unclear = 0
    for i in range(n):
        pop = C[:, i] * SC[:, i]
        w = {l: float(pop[ao_l == l].sum()) for l in set(ao_l.tolist())}
        l = max(w, key=w.get)
        if w[l] >= ORBITAL_WEIGHT_MIN:
            irreps.append(names[l])
        else:
            irreps.append("")
            unclear += 1
    labels = []
    count = {}
    for lab in irreps:
        if not lab:
            labels.append("")
            continue
        l = names.index(lab)
        k = count.get(lab, 0)
        count[lab] = k + 1
        labels.append(f"{l + 1 + k // (2 * l + 1)}{lab}")
    note = f"{unclear} 個の軌道は s，p，d を決められませんでした．" if unclear else ""
    return irreps, labels, note


# ------------------------------------------------------ vibrational labels

LINEAR_ACTIVITY = {
    # D∞h: IR = Σu+, Πu ; Raman = Σg+, Πg, Δg
    "σg+": (False, True), "σu+": (True, False), "πg": (False, True), "πu": (True, False),
    # C∞v: everything active
    "σ+": (True, True), "π": (True, True),
}


def vib_tolerance_cm(freq):
    """Frequencies of one degenerate set agree within max(2 cm-1, 0.2 %).

    Why: on a symmetrised geometry the analytic Hessian (CPHF converged to
    ~1e-9) splits a degenerate pair by < 0.01 cm-1 with HF; DFT integration
    grids are not exactly symmetric and split pairs by up to ~0.5 cm-1. A
    geometry that was not symmetrised (or an optimised geometry before
    re-symmetrisation) splits them by up to a few cm-1, roughly in proportion
    to the frequency. Distinct modes of the same molecule closer than 2 cm-1
    are rare in teaching molecules; when a set is split or merged wrongly the
    per-mode projection below still gives the right irrep.
    """
    return max(2.0, 2e-3 * abs(freq))


def vib_labels(symbols, coords_ang, masses, freqs_cm, modes_cart, sym):
    """Irrep and activity of each normal mode, plus Γ_vib from the character reduction.

    ``modes_cart`` has shape (nmode, natm, 3) (Cartesian, not mass-weighted).
    Returns a dict with ``irreps`` (lower case, '' unknown), ``ir`` / ``raman``
    (True/False/None per mode), ``gamma`` (list of (Irrep, n)), ``gamma_text``,
    ``gamma_html``, ``sets`` (list of index lists = degenerate sets), ``note``.
    """
    nm = len(freqs_cm)
    out = {"irreps": [""] * nm, "ir": [None] * nm, "raman": [None] * nm,
           "gamma": [], "gamma_text": "", "gamma_html": "", "note": ""}
    order = list(np.argsort(freqs_cm, kind="stable"))
    sets = []
    for i in order:
        if sets and abs(freqs_cm[sets[-1][-1]] - freqs_cm[i]) <= vib_tolerance_cm(freqs_cm[i]):
            sets[-1].append(int(i))
        else:
            sets.append([int(i)])
    out["sets"] = sets
    kind = sym.get("kind")
    try:
        sqrt_m = np.sqrt(np.repeat(np.asarray(masses, float), 3))
        Q = np.array([m.reshape(-1) for m in modes_cart]).T * sqrt_m[:, None]   # (3N, nm)
        Q = Q / np.linalg.norm(Q, axis=0)
        coords = np.asarray(coords_ang, float)
        ptol = 1e-3 if sym.get("symmetrized") else max(2 * sym.get("tolerance", 0.1), 1e-3)
        if kind == "c1":
            out["irreps"] = ["a"] * nm
            out["ir"] = [True] * nm
            out["raman"] = [True] * nm
            out["gamma"] = [("A", nm)]
        elif kind == "table":
            _vib_table(out, symbols, coords, Q, sets, sym, ptol)
        elif kind == "linear":
            _vib_linear(out, symbols, coords, Q, sym, ptol)
        elif kind == "no_table":
            out["note"] = ""
        out["gamma_text"], out["gamma_html"] = gamma_text(out["gamma"])
    except BaseException as exc:
        if isinstance(exc, KeyboardInterrupt):
            raise
        out.update(irreps=[""] * nm, ir=[None] * nm, raman=[None] * nm, gamma=[], gamma_text="", gamma_html="",
                   note=f"振動モードの既約表現を決められませんでした（{type(exc).__name__}: {exc}）．")
    return out


def _vib_table(out, symbols, coords, Q, sets, sym, ptol):
    from crystod.direct_product import decompose_representation
    from crystod.phonon_activity import classify_gamma_irreps
    ct, rot, chars = _table(sym)
    ops = sym["ops"]
    h = len(ops)
    per_op = _per_op_chars(sym, rot, chars)
    dims, norms = _irrep_dims_and_norms(per_op, h, chars)
    n = len(symbols)
    G = []
    for R in ops:
        perm = atom_permutation(coords, symbols, R, ptol)
        if perm is None:
            out["note"] = "構造が点群の対称性をもたないため，振動モードの既約表現を決められません．"
            return
        P = np.zeros((n, n))
        for j, i in enumerate(perm):
            P[i, j] = 1.0
        G.append(np.kron(P, R))
    # activities per irrep (selection rules)
    names = list(per_op)
    acts = classify_gamma_irreps(np.array(ops), [per_op[k] for k in names])
    activity = {k: (a.n_ir > 0, a.n_raman > 0) for k, a in zip(names, acts)}
    # Γ_vib by the character reduction (independent of the Hessian)
    first = {}
    for k, c in enumerate(sym["classes"]):
        first.setdefault(c, k)
    chi_vib = []
    for c in rot:
        k = first[c]
        R = ops[k]
        chi_vib.append(np.trace(G[k]) - np.trace(R) - np.linalg.det(R) * np.trace(R))
    gam = decompose_representation(ct, np.array(chi_vib))
    out["gamma"] = [(k, int(gam.get(k, 0))) for k in ct["character_table"] if gam.get(k, 0)]
    # per set, then per mode as fallback
    weights = None
    unclear = 0
    for s in sets:
        Qs = Q[:, s]
        q, _ = np.linalg.qr(Qs)
        chi = np.array([np.trace(q.T @ Gk @ q) for Gk in G])
        name, _ = _match_set(chi, per_op, dims, len(s))
        if name is not None:
            for i in s:
                out["irreps"][i] = lower_irrep(name)
                out["ir"][i], out["raman"][i] = activity[name]
            continue
        if weights is None:
            weights = _projection_weights(Q, G, per_op, dims, norms, h)
        for i in s:
            best = max(weights, key=lambda k: weights[k][i])
            if weights[best][i] >= ORBITAL_WEIGHT_MIN:
                out["irreps"][i] = lower_irrep(best)
                out["ir"][i], out["raman"][i] = activity[best]
            else:
                unclear += 1
    if unclear:
        out["note"] = f"{unclear} 個の振動モードは既約表現をはっきり決められませんでした．"


def _vib_linear(out, symbols, coords, Q, sym, ptol):
    n = len(symbols)
    nm = Q.shape[1]
    N = N_LINEAR_ANGLES
    phis = [2 * math.pi * k / N for k in range(N)]
    f = np.zeros((N, nm))
    for k, phi in enumerate(phis):
        Gk = np.kron(np.eye(n), _rot_z(phi))
        f[k] = np.einsum("pi,pq,qi->i", Q, Gk, Q)
    centro = sym.get("centro")
    parity = None
    if centro:
        perm = atom_permutation(coords, symbols, -np.eye(3), ptol)
        if perm is None:
            out["note"] = "構造が反転対称をもたないため，振動モードの既約表現を決められません．"
            return
        P = np.zeros((n, n))
        for j, i in enumerate(perm):
            P[i, j] = 1.0
        parity = np.einsum("pi,pq,qi->i", Q, np.kron(P, -np.eye(3)), Q)
    unclear = 0
    for i in range(nm):
        w0 = float(np.mean(f[:, i]))
        w1 = 2 * float(np.mean([f[k, i] * math.cos(phis[k]) for k in range(N)]))
        lab = ""
        if w0 >= ORBITAL_WEIGHT_MIN:
            lab = "σ"
        elif w1 >= ORBITAL_WEIGHT_MIN:
            lab = "π"
        if lab and centro:
            p = parity[i]
            lab = lab + ("g" if p >= ORBITAL_WEIGHT_MIN else "u" if p <= -ORBITAL_WEIGHT_MIN else "?")
            if lab.endswith("?"):
                lab = ""
        if lab.startswith("σ"):
            lab += "+"
        if not lab:
            unclear += 1
            continue
        out["irreps"][i] = lab
        out["ir"][i], out["raman"][i] = LINEAR_ACTIVITY[lab]
    # Γ_vib for linear molecules (closed formula from the character reduction
    # in C∞v / D∞h: N atoms, c = 1 if an atom sits on the centre, p pairs)
    if centro:
        X = np.asarray(coords)
        c = int(np.sum(np.linalg.norm(X, axis=1) < 1e-3))
        p = (n - c) // 2
        out["gamma"] = [("Σg+", p), ("Σu+", p + c - 1), ("Πg", p - 1), ("Πu", p + c - 1)]
    else:
        out["gamma"] = [("Σ+", n - 1), ("Π", n - 2)]
    if unclear:
        out["note"] = f"{unclear} 個の振動モードは σ，π を決められませんでした．"
