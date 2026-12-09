"""PySCF calculations: Mole, SCF with per-cycle events, geometry optimisation,
Hessian and harmonic analysis.

Pure functions: they take the working geometry (Å, in the frame of the
Structure), the settings and an ``emit(type, **fields)`` callback, and return
JSON-ready dicts (plus numpy arrays for the session). The Mole is always built
with ``symmetry=False`` so that PySCF never moves the atoms.
"""

from __future__ import annotations

import logging
import os
import re
import tempfile
import time

import numpy as np

from . import options, symmetry, xyzio

HARTREE_TO_EV = 27.211386245988
CM1_TO_EV = 1.239841984e-4          # h c × 1 cm^-1 in eV
EV_TO_KJMOL = 96.48533212
BOHR_TO_ANG = 0.529177210903


POSTHF_HESSIAN_MESSAGE = ("MP2 / CCSD / CCSD(T) では振動解析はできません（このアプリでは HF と DFT だけ）．"
                          "理論を HF か DFT にしてください．")


def _noop(*_a, **_k):
    pass


class CalcError(Exception):
    def __init__(self, code, message, detail=""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


# ---------------------------------------------------------------- building

def _ecp_for(basis, symbols):
    from pyscf.gto import basis as basis_library
    out = {}
    for s in sorted(set(symbols)):
        try:
            if basis_library.load_ecp(basis, s):
                out[s] = basis
        except Exception:
            pass
    return out


def build_mol(symbols, coords_ang, settings, verbose=0):
    from pyscf import gto
    atom = [(s, tuple(float(v) for v in xyz)) for s, xyz in zip(symbols, np.asarray(coords_ang, float))]
    kw = {}
    ecp = _ecp_for(settings["basis"], symbols)
    if ecp:
        kw["ecp"] = ecp
    try:
        mol = gto.M(atom=atom, basis=settings["basis"], charge=settings["charge"], spin=settings["spin"],
                    unit="Angstrom", symmetry=False, verbose=verbose, **kw)
    except (RuntimeError, KeyError, ValueError, TypeError, AttributeError) as exc:
        text = str(exc)
        missing = [s for s in sorted(set(symbols)) if not _basis_has(settings["basis"], s)]
        if missing:
            raise CalcError("bad_basis",
                            f"基底「{settings['basis']}」には元素 {', '.join(missing)} のデータがありません．別の基底を選んでください．",
                            text)
        if "spin" in text.lower() or "electron" in text.lower():
            raise CalcError("bad_spin", "電子の数とスピン 2S の組み合わせが正しくありません．", text)
        raise CalcError("bad_basis", f"分子を組み立てられませんでした（基底「{settings['basis']}」）．", text)
    mol.max_memory = 4000
    return mol


def _basis_has(basis, symbol):
    from pyscf.gto import basis as basis_library
    try:
        return bool(basis_library.load(basis, symbol))
    except Exception:
        return False


def make_mf(mol, settings):
    from pyscf import dft, scf
    kind = options.resolve_method(settings)
    if settings["theory"] == "dft":
        cls = {"restricted": dft.RKS, "unrestricted": dft.UKS, "rohf": dft.ROKS}[kind]
        mf = cls(mol)
        mf.xc = settings["xc"]
    else:
        cls = {"restricted": scf.RHF, "unrestricted": scf.UHF, "rohf": scf.ROHF}[kind]
        mf = cls(mol)
    mf.verbose = 0
    return mf


# --------------------------------------------------------------------- SCF

def run_scf(mf, emit=_noop, label="SCF"):
    """Kernel with one ``scf_iter`` event per cycle; one robust retry if needed."""
    cycle = {"n": 0}

    def cb(envs):
        cycle["n"] += 1
        e = envs.get("e_tot")
        if e is not None:
            emit("scf_iter", cycle=cycle["n"], e_tot_ha=float(e))

    mf.callback = cb
    t0 = time.perf_counter()
    mf.kernel()
    emit("log", text=f"{label}: {cycle['n']} cycles, E = {mf.e_tot:.10f} Ha, converged = {bool(mf.converged)}")
    if not mf.converged:
        emit("stage", text="SCF が収束しなかったので，設定を変えて（レベルシフト + 二次収束法）もう一度計算します…")
        emit("log", text="SCF not converged: retry with level_shift = 0.3, damping = 0.3, max_cycle = 200, then Newton (SOSCF)")
        dm = mf.make_rdm1()
        mf.level_shift = 0.3
        mf.damp = 0.3
        mf.max_cycle = 200
        mf.kernel(dm0=dm)
        mf.level_shift = 0
        mf.damp = 0
        # Newton (second-order SCF) from that point: converges tightly and
        # removes any bias of the level shift
        try:
            mf2 = mf.newton()
            mf2.callback = cb
            mf2.verbose = 0
            mf2.kernel(mf.mo_coeff, mf.mo_occ)
            if mf2.converged or not mf.converged:
                _copy_solution(mf, mf2)
        except Exception as exc:  # noqa: BLE001
            emit("log", text=f"Newton step failed: {exc}")
        emit("log", text=f"retry: E = {mf.e_tot:.10f} Ha, converged = {bool(mf.converged)}")
    mf.callback = None
    return time.perf_counter() - t0


def _copy_solution(mf, mf2):
    for k in ("mo_coeff", "mo_energy", "mo_occ", "e_tot", "converged"):
        setattr(mf, k, getattr(mf2, k))


def _channels(mf):
    """List of (channel name, mo_energy, mo_occ, mo_coeff)."""
    e = np.asarray(mf.mo_energy)
    if e.ndim == 2:  # UHF/UKS
        return [("alpha", e[0], np.asarray(mf.mo_occ[0]), np.asarray(mf.mo_coeff[0])),
                ("beta", e[1], np.asarray(mf.mo_occ[1]), np.asarray(mf.mo_coeff[1]))]
    return [("restricted", e, np.asarray(mf.mo_occ), np.asarray(mf.mo_coeff))]


def scf_result(mf, mol, settings, sym, timing):
    """ScfResult dict (API) and the arrays the session keeps for cubes."""
    chans = _channels(mf)
    orbitals, levels = {}, {}
    notes = []
    for name, e, occ, C in chans:
        irr, lab, note = symmetry.mo_labels(mol, sym, C, e)
        if note and note not in notes:
            notes.append(note)
        orbitals[name] = [{"index": i + 1, "energy_ha": float(e[i]), "energy_ev": float(e[i] * HARTREE_TO_EV),
                           "occ": float(occ[i]), "irrep": irr[i], "label": lab[i]} for i in range(len(e))]
    # HOMO / LUMO over all channels
    homo = lumo = None
    for name, e, occ, _ in chans:
        occd = np.where(occ > 1e-6)[0]
        virt = np.where(occ <= 1e-6)[0]
        if len(occd):
            i = int(occd[np.argmax(e[occd])])
            if homo is None or e[i] > homo[2]:
                homo = (name, i, float(e[i]))
        if len(virt):
            i = int(virt[np.argmin(e[virt])])
            if lumo is None or e[i] < lumo[2]:
                lumo = (name, i, float(e[i]))

    def frontier(t):
        if t is None:
            return None
        name, i, en = t
        return {"channel": name, "index": i + 1, "energy_ev": en * HARTREE_TO_EV,
                "energy_ha": en, "label": orbitals[name][i]["label"]}

    for name, e, occ, _ in chans:
        levels[name] = build_levels(orbitals[name], name, homo, lumo)
    kind = options.resolve_method(settings)
    if kind == "unrestricted":
        try:
            s2, mult = mf.spin_square()
        except Exception:
            s2, mult = float("nan"), float("nan")
    elif kind == "rohf":
        S = settings["spin"] / 2
        s2, mult = S * (S + 1), 2 * S + 1
    else:
        s2, mult = 0.0, 1.0
    try:
        dip = np.asarray(mf.dip_moment(unit="Debye", verbose=0), float)
    except Exception:
        dip = np.zeros(3)
    if sym.get("kind") == "no_table" and not notes:
        notes.append("この点群には指標表がないため，軌道のラベルはありません．")
    res = {
        "settings": dict(settings),
        "method_label": options.method_label(settings),
        "converged": bool(mf.converged),
        "e_tot_ha": float(mf.e_tot), "e_tot_ev": float(mf.e_tot * HARTREE_TO_EV),
        "s2": float(s2), "multiplicity": float(mult),
        "nao": int(mol.nao_nr()), "nelec": [int(mol.nelec[0]), int(mol.nelec[1])],
        "channels": [c[0] for c in chans],
        "orbitals": orbitals, "levels": levels,
        "homo": frontier(homo), "lumo": frontier(lumo),
        "gap_ev": (lumo[2] - homo[2]) * HARTREE_TO_EV if (homo and lumo) else None,
        "dipole_debye": [float(dip[0]), float(dip[1]), float(dip[2]), float(np.linalg.norm(dip))],
        "symmetry_note": " ".join(notes),
        "timing_s": round(float(timing), 3),
    }
    res["theory_label"] = options.theory_label(settings)
    res["correlation"] = None
    if not mf.converged:
        res["note"] = "SCF が収束しませんでした．結果は参考値です．構造や電荷・スピンを確認してください．"
    arrays = {
        "channels": [c[0] for c in chans],
        "mo_coeff": {c[0]: c[3] for c in chans},
        "mo_energy": {c[0]: c[1] for c in chans},
        "mo_occ": {c[0]: c[2] for c in chans},
    }
    arrays.update(dos_matrices(mf, mol))
    return res, arrays


def dos_matrices(mf, mol):
    """What the density of states needs later without PySCF: the overlap
    matrix, the Fock matrix of every channel (Ha) and the atom / element /
    angular momentum of every AO."""
    S = np.asarray(mol.intor_symmetric("int1e_ovlp"), float)
    try:
        F = np.asarray(mf.get_fock(), float)
    except Exception:  # noqa: BLE001
        F = None
    fock = {}
    if F is not None:
        if F.ndim == 3:
            fock = {"alpha": F[0], "beta": F[1]}
        else:
            fock = {"restricted": F}
    ao_atom, ao_l = [], []
    for lab in mol.ao_labels(fmt=False):
        ao_atom.append(int(lab[0]))
        ao_l.append(next((c for c in lab[2] if c in "spdfghi"), "?"))
    return {"ovlp": S, "fock": fock, "ao_atom": ao_atom, "ao_l": ao_l,
            "atom_symbols": [mol.atom_pure_symbol(i) for i in range(mol.natm)]}


# ------------------------------------------------------------ correlation

def correlation(mf, settings, emit=_noop):
    """MP2 / CCSD / CCSD(T) on top of the converged Hartree-Fock reference.

    All electrons are correlated (no frozen core). RHF → RMP2 / RCCSD, UHF →
    UMP2 / UCCSD. ROHF: MP2 is PySCF's semi-canonical ROMP2; CCSD and (T)
    run as UCCSD on the semi-canonical ROHF orbitals (spin-unrestricted
    amplitudes on a restricted open-shell reference, the usual
    ROHF-CCSD(T)). Returns the ``correlation`` dict of the API.
    """
    from pyscf import cc, mp
    theory = settings["theory"]
    kind = options.resolve_method(settings)
    label = options.theory_label(settings)
    t0 = time.perf_counter()
    e_ref = float(mf.e_tot)
    e_t = None
    converged = True
    ref_text = {"restricted": "RHF", "unrestricted": "UHF", "rohf": "ROHF"}[kind]
    if theory == "mp2":
        emit("stage", text=f"MP2 の相関エネルギーを計算中…（参照 {ref_text}，全電子を相関）")
        pt = mp.MP2(mf)
        pt.verbose = 0
        pt.max_memory = mf.mol.max_memory
        e_corr = float(pt.kernel()[0])
        emit("log", text=f"MP2 ({type(pt).__name__}): E_corr = {e_corr:.10f} Ha")
    else:
        emit("stage", text=f"CCSD の反復計算中…（参照 {ref_text}，全電子を相関）")
        if kind == "rohf":
            from pyscf.mp import romp2
            c_semi, _, occ_semi, _ = romp2.semi_canonicalize(mf)
            mycc = cc.UCCSD(mf.to_uhf(), mo_coeff=c_semi, mo_occ=occ_semi)
        else:
            mycc = cc.CCSD(mf)
        mycc.verbose = 0
        mycc.max_memory = mf.mol.max_memory
        cycle = {"n": 0}

        def cb(envs):
            cycle["n"] += 1
            try:
                ecc = float(mycc.energy(envs["t1new"], envs["t2new"], envs["eris"]))
            except Exception:  # noqa: BLE001
                ecc = None
            emit("cc_iter", cycle=cycle["n"], e_corr_ha=ecc)

        mycc.callback = cb
        mycc.kernel()
        emit("log", text=f"CCSD ({type(mycc).__name__}): {cycle['n']} iterations, E_corr = {mycc.e_corr:.10f} Ha, "
                         f"converged = {bool(mycc.converged)}")
        if not mycc.converged:
            emit("stage", text="CCSD が収束しなかったので，反復回数と DIIS の空間を増やしてもう一度計算します…")
            mycc.max_cycle = 200
            mycc.diis_space = 12
            mycc.kernel(mycc.t1, mycc.t2)
            emit("log", text=f"CCSD retry: E_corr = {mycc.e_corr:.10f} Ha, converged = {bool(mycc.converged)}")
        mycc.callback = None
        converged = bool(mycc.converged)
        e_corr = float(mycc.e_corr)
        if theory == "ccsd_t":
            emit("stage", text="(T) 補正（3 電子励起の摂動）を計算中…")
            e_t = float(mycc.ccsd_t())
            emit("log", text=f"(T): E_T = {e_t:.10f} Ha")
            e_corr += e_t
    dt = time.perf_counter() - t0
    H = HARTREE_TO_EV
    return {"method": theory, "label": label, "reference": ref_text,
            "e_ref_ha": e_ref, "e_ref_ev": e_ref * H,
            "e_corr_ha": e_corr, "e_corr_ev": e_corr * H,
            "e_t_ha": e_t, "e_t_ev": None if e_t is None else e_t * H,
            "converged": converged, "timing_s": round(dt, 3)}


def apply_correlation(res, corr):
    """Put the correlation energy into a ScfResult (e_tot = e_ref + e_corr)."""
    res["correlation"] = corr
    res["e_tot_ha"] = corr["e_ref_ha"] + corr["e_corr_ha"]
    res["e_tot_ev"] = res["e_tot_ha"] * HARTREE_TO_EV
    res["converged"] = bool(res["converged"] and corr["converged"])
    if not corr["converged"]:
        note = "CCSD の反復が収束しませんでした．エネルギーは参考値です．"
        res["note"] = (res.get("note", "") + " " + note).strip()
    res["timing_s"] = round(res["timing_s"] + corr["timing_s"], 3)
    return res


def build_levels(orbs, channel, homo, lumo):
    out = []
    cur = None
    for o in orbs:  # PySCF orbitals are in energy order within a channel
        if cur and abs(o["energy_ev"] - cur["_e"]) < symmetry.MO_DEGENERACY_EV and o["irrep"] == cur["irrep"]:
            cur["orbitals"].append(o["index"])
            cur["electrons"] += o["occ"]
            cur["_last"] = o["energy_ev"]
            continue
        cur = {"label": o["label"], "irrep": o["irrep"], "energy_ev": o["energy_ev"], "energy_ha": o["energy_ha"],
               "degeneracy": 1, "electrons": o["occ"], "orbitals": [o["index"]], "_e": o["energy_ev"]}
        out.append(cur)
    for lv in out:
        lv.pop("_e", None)
        lv.pop("_last", None)
        lv["degeneracy"] = len(lv["orbitals"])
        el = lv["electrons"]
        lv["electrons"] = int(round(el)) if abs(el - round(el)) < 1e-6 else el
        if not lv["irrep"]:
            o = lv["orbitals"]
            lv["label"] = f"MO {o[0]}" if len(o) == 1 else f"MO {o[0]}–{o[-1]}"
        lv["is_homo"] = bool(homo and homo[0] == channel and (homo[1] + 1) in lv["orbitals"])
        lv["is_lumo"] = bool(lumo and lumo[0] == channel and (lumo[1] + 1) in lv["orbitals"])
    return out


def single_point(symbols, coords, settings, sym, emit=_noop):
    """SCF at the given geometry → (ScfResult, arrays, mf, mol)."""
    mol = build_mol(symbols, coords, settings)
    mf = make_mf(mol, settings)
    emit("stage", text=f"SCF 計算中…（{options.method_label(settings)}/{settings['basis']}，基底関数 {mol.nao_nr()} 個）")
    t = run_scf(mf, emit)
    if not mf.converged:
        emit("log", text="WARNING: SCF did not converge")
    emit("stage", text="軌道のラベル（既約表現）を決めています…")
    res, arrays = scf_result(mf, mol, settings, sym, t)
    if options.is_correlated(settings):
        apply_correlation(res, correlation(mf, settings, emit))
    return res, arrays, mf, mol


# --------------------------------------------------------- optimisation

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class _EmitLogHandler(logging.Handler):
    """Routes geomeTRIC's logging into ``log`` events (installed through log.ini)."""
    emit_fn = None

    def emit(self, record):  # noqa: D401
        fn = _EmitLogHandler.emit_fn
        if fn is None:
            return
        try:
            msg = record.getMessage()
        except Exception:
            return
        for line in _ANSI.sub("", msg).rstrip().splitlines():
            line = line.rstrip()
            if sum(ch.isalnum() for ch in line) >= 3:
                fn("log", text="geomeTRIC: " + line[:200])


_LOG_INI = """[loggers]
keys=root

[handlers]
keys=h

[formatters]
keys=f

[logger_root]
level=INFO
handlers=h

[handler_h]
class=quantumchem_tus.engine.calc._EmitLogHandler
level=INFO
formatter=f
args=()

[formatter_f]
format=%(message)s
"""


def _kabsch(P, Q):
    """Proper rotation R minimising |P R^T - Q| for centred P, Q."""
    H = P.T @ Q
    U, _, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    D = np.diag([1.0, 1.0, d])
    return Vt.T @ D @ U.T


def optimize(symbols, coords, settings, sym, tolerance, symmetrize, max_steps=100, emit=_noop):
    """Geometry optimisation with geomeTRIC (default thresholds).

    Returns a dict with ``converged``, ``trajectory`` (coords in the frame of
    the starting structure), ``final_coords`` (geomeTRIC's last geometry in
    that frame), ``timing_s``, plus ``e_start``.
    """
    from pyscf.geomopt import geometric_solver
    from pyscf import lib

    mol = build_mol(symbols, coords, settings)
    mf = make_mf(mol, settings)
    if mol.natm < 2:
        raise CalcError("needs_molecule", "原子 1 個では構造緩和はできません．")
    start = np.asarray(coords, float)
    mass = mol.atom_mass_list()
    traj = []
    t0 = time.perf_counter()

    def cb(env):
        engine = env.get("self")
        X = np.asarray(env["coords"]).reshape(-1, 3) * BOHR_TO_ANG
        g = np.asarray(env["gradients"]).reshape(-1, 3)
        e = float(env["energy"])
        # express in the frame of the starting structure (geomeTRIC may
        # translate / rotate): centre of mass + Kabsch rotation
        com_x = (mass[:, None] * X).sum(0) / mass.sum()
        com_s = (mass[:, None] * start).sum(0) / mass.sum()
        R = _kabsch(X - com_x, start - com_s)
        Xs = (X - com_x) @ R.T + com_s
        gs = g @ R.T
        step = {"step": len(traj), "energy_ha": e, "energy_ev": e * HARTREE_TO_EV,
                "grad_rms": float(np.sqrt(np.mean(g ** 2))), "grad_max": float(np.max(np.abs(g))),
                "grad_norm": float(np.linalg.norm(gs)),
                "coords": [[round(float(v), 6) for v in row] for row in Xs]}
        traj.append(step)
        emit("geom_step", **step)
        cyc = getattr(engine, "cycle", len(traj))
        emit("progress", fraction=min(0.95, len(traj) / max(max_steps, 1)),
             text=f"ステップ {len(traj)}: E = {e * HARTREE_TO_EV:.4f} eV，勾配の最大値 {step['grad_max']:.2e} Ha/Bohr")
        emit("log", text=f"opt cycle {cyc}: E = {e:.10f} Ha, grad rms {step['grad_rms']:.3e}, max {step['grad_max']:.3e}")

    tmpdir = tempfile.mkdtemp(prefix="qctus-geomopt-", dir=lib.param.TMPDIR)  # inside the job's scratch folder
    old_tmp = lib.param.TMPDIR
    old_cwd = os.getcwd()
    lib.param.TMPDIR = tmpdir
    ini = os.path.join(tmpdir, "log.ini")
    with open(ini, "w", encoding="utf-8") as f:
        f.write(_LOG_INI)
    _EmitLogHandler.emit_fn = emit
    emit("stage", text=f"構造緩和中（geomeTRIC，{options.method_label(settings)}/{settings['basis']}）…")
    try:
        os.chdir(tmpdir)
        try:
            conv, mol_eq = geometric_solver.kernel(mf, callback=cb, maxsteps=int(max_steps),
                                                   assert_convergence=False, logIni=ini)
        except Exception as exc:  # geomeTRIC errors (e.g. linear angles)
            raise CalcError("opt_failed", "構造緩和の途中でエラーが起きました．初期構造を確認してください．",
                            f"{type(exc).__name__}: {exc}")
    finally:
        os.chdir(old_cwd)
        lib.param.TMPDIR = old_tmp
        _EmitLogHandler.emit_fn = None
        logging.getLogger().handlers[:] = []
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)
    X = mol_eq.atom_coords(unit="Angstrom")
    com_x = (mass[:, None] * X).sum(0) / mass.sum()
    com_s = (mass[:, None] * start).sum(0) / mass.sum()
    R = _kabsch(X - com_x, start - com_s)
    final = (X - com_x) @ R.T + com_s
    return {"converged": bool(conv), "trajectory": traj, "final_coords": final,
            "timing_s": time.perf_counter() - t0}


# --------------------------------------------------------------- vibration

def vibration(symbols, coords, settings, sym, emit=_noop):
    """SCF + analytic Hessian + harmonic analysis → (ScfResult, arrays, VibrationResult)."""
    from pyscf.hessian import thermo
    if len(symbols) < 2:
        raise CalcError("needs_molecule", "原子 1 個には振動はありません．")
    if options.is_correlated(settings):
        raise CalcError("posthf_hessian", POSTHF_HESSIAN_MESSAGE)
    if options.resolve_method(settings) == "rohf":
        raise CalcError("rohf_hessian",
                        "制限開殻 (ROHF / ROKS) では振動解析（解析的ヘシアン）ができません．計算方法を「自動」か「非制限」にしてください．")
    t0 = time.perf_counter()
    scf_res, arrays, mf, mol = single_point(symbols, coords, settings, sym, emit)
    if not mf.converged:
        emit("log", text="WARNING: Hessian from a non-converged SCF")
    emit("stage", text=f"ヘシアン（エネルギーの 2 階微分）を計算中…（原子 {mol.natm} 個，基底関数 {mol.nao_nr()} 個）")
    emit("progress", fraction=0.2, text="ヘシアン計算中")
    t1 = time.perf_counter()
    hobj = mf.Hessian()
    hobj.verbose = 0
    hess = hobj.kernel()
    emit("log", text=f"Hessian: {time.perf_counter() - t1:.2f} s")
    emit("stage", text="基準振動を求めています…")
    res = thermo.harmonic_analysis(mol, hess, exclude_trans=True, exclude_rot=True, imaginary_freq=True)
    fw = np.asarray(res["freq_wavenumber"])
    freqs = np.where(np.abs(np.imag(fw)) > 1e-9, -np.abs(np.imag(fw)), np.real(fw)).astype(float) \
        if np.iscomplexobj(fw) else fw.astype(float)
    modes = np.asarray(res["norm_mode"], float)           # (nmode, natm, 3)
    red_mass = np.asarray(res["reduced_mass"], float)
    fc = np.asarray(res["force_const_dyne"])
    fc = np.real(fc).astype(float) if np.iscomplexobj(fc) else fc.astype(float)
    order = np.argsort(freqs, kind="stable")
    freqs, modes, red_mass, fc = freqs[order], modes[order], red_mass[order], fc[order]
    coords_ang = mol.atom_coords(unit="Angstrom")
    lab = symmetry.vib_labels(symbols, coords_ang, mol.atom_mass_list(), freqs, modes, sym)
    vib = vibration_result(freqs, modes, red_mass, fc, lab, scf_res, settings, sym)
    vib["timing_s"] = round(time.perf_counter() - t0, 3)
    vib["hessian_timing_s"] = round(time.perf_counter() - t1, 3)
    return scf_res, arrays, vib


def _fix_sign(d):
    flat = d.reshape(-1)
    k = int(np.argmax(np.abs(flat)))
    return -d if flat[k] < 0 else d


def vibration_result(freqs, modes, red_mass, fc, lab, scf_res, settings, sym):
    modes_out = []
    for i, f in enumerate(freqs):
        d = modes[i]
        norms = np.linalg.norm(d, axis=1)
        d = d / norms.max() if norms.max() > 0 else d
        d = _fix_sign(d)
        modes_out.append({
            "index": i, "label": f"ν{i + 1}", "freq_cm": float(f), "imaginary": bool(f < 0),
            "irrep": lab["irreps"][i], "ir_active": lab["ir"][i], "raman_active": lab["raman"][i],
            "energy_ev": float(abs(f) * CM1_TO_EV),
            "reduced_mass_amu": float(red_mass[i]), "force_const_mdyne_A": float(fc[i]),
            "level": None,
            "displacements": [[round(float(v), 6) for v in row] for row in d],
        })
    # levels: degenerate sets, split by label
    levels = []
    for s in lab["sets"]:
        s = sorted(s)
        parts = []
        for i in s:
            key = modes_out[i]["irrep"]
            for p in parts:
                if p[0] == key and key:
                    p[1].append(i)
                    break
            else:
                parts.append((key, [i]))
        for key, idx in parts:
            if not key and len(idx) > 1:
                # unlabelled: only group modes within 1 cm-1
                sub = [[idx[0]]]
                for i in idx[1:]:
                    if abs(freqs[i] - freqs[sub[-1][-1]]) <= 1.0:
                        sub[-1].append(i)
                    else:
                        sub.append([i])
            else:
                sub = [idx]
            for grp in sub:
                m0 = modes_out[grp[0]]
                lvl = {"label": ", ".join(modes_out[i]["label"] for i in grp), "irrep": key,
                       "freq_cm": float(np.mean([freqs[i] for i in grp])),
                       "energy_ev": float(np.mean([abs(freqs[i]) for i in grp]) * CM1_TO_EV),
                       "degeneracy": len(grp), "modes": list(grp), "imaginary": bool(m0["imaginary"]),
                       "ir_active": m0["ir_active"], "raman_active": m0["raman_active"]}
                for i in grp:
                    modes_out[i]["level"] = len(levels)
                levels.append(lvl)
    levels.sort(key=lambda lv: lv["freq_cm"])
    for k, lv in enumerate(levels):
        for i in lv["modes"]:
            modes_out[i]["level"] = k
    real = [f for f in freqs if f > 0]
    zpe = 0.5 * sum(real) * CM1_TO_EV
    has_imag = bool(any(f < 0 for f in freqs))
    notes = []
    if has_imag:
        n_im = sum(1 for f in freqs if f < 0)
        notes.append(f"虚数振動数が {n_im} 個あります（負の値で表示）．この構造はエネルギー極小ではありません．"
                     "先に構造緩和をしてから振動解析をしてください．")
    if lab.get("note"):
        notes.append(lab["note"])
    if sym.get("kind") == "no_table":
        notes.append("この点群には指標表がないため，既約表現と IR / Raman 活性はわかりません．")
    if not scf_res.get("converged", True):
        notes.append("SCF が収束していないため，振動数は信頼できません．")
    linear = sym.get("kind") == "linear"
    return {
        "settings": dict(settings), "method_label": scf_res["method_label"],
        "e_tot_ha": scf_res["e_tot_ha"], "e_tot_ev": scf_res["e_tot_ev"],
        "linear": linear, "n_modes": len(freqs),
        "gamma_vib": lab["gamma_text"], "gamma_vib_html": lab["gamma_html"],
        "gamma_vib_counts": [[k, n] for k, n in lab["gamma"]],
        "modes": modes_out, "levels": levels,
        "zpe_ev": float(zpe), "zpe_kjmol": float(zpe * EV_TO_KJMOL),
        "has_imaginary": has_imag, "note": " ".join(notes),
    }


# ------------------------------------------------------------ bond scan

AMU_KG = 1.66053906660e-27
EV_J = 1.602176634e-19
C_CM_S = 2.99792458e10


def scan_geometry(coords, r):
    """Two atoms at distance r (Å) on the bond axis of ``coords``, same midpoint."""
    X = np.asarray(coords, float)
    mid = 0.5 * (X[0] + X[1])
    d = X[1] - X[0]
    n = np.linalg.norm(d)
    u = d / n if n > 1e-8 else np.array([0.0, 0.0, 1.0])
    return np.array([mid - 0.5 * r * u, mid + 0.5 * r * u])


def scan(symbols, coords, settings, r_min, r_max, n_points, emit=_noop):
    """Single points at equally spaced bond lengths of a diatomic molecule.

    Every point starts from PySCF's default initial guess (as pyscf-cli
    ``energy --pes``): the points are independent, each equals a single
    point at that bond length, and a point that lands on another SCF
    solution cannot drag the following points with it. A point that does
    not converge gets the usual retry (level shift, damping, Newton).
    """
    if len(symbols) != 2:
        raise CalcError("needs_diatomic", "結合長の走査は原子 2 個の分子だけでできます．")
    t0 = time.perf_counter()
    rs = np.linspace(float(r_min), float(r_max), int(n_points))
    quiet = (lambda t, **k: None if t == "scf_iter" else emit(t, **k))
    points = []
    mol = None
    for i, r in enumerate(rs):
        X = scan_geometry(coords, r)
        mol = build_mol(symbols, X, settings)
        mf = make_mf(mol, settings)
        emit("stage", text=f"点 {i + 1}/{len(rs)}: r = {r:.3f} Å の SCF を計算中…")
        run_scf(mf, quiet, label=f"scan r = {r:.4f} A")
        e = float(mf.e_tot)
        conv = bool(mf.converged)
        if options.is_correlated(settings) and conv:
            corr = correlation(mf, settings, quiet)
            e = corr["e_ref_ha"] + corr["e_corr_ha"]
            conv = bool(corr["converged"])
        p = {"index": i, "r": float(r), "e_tot_ha": e, "e_tot_ev": e * HARTREE_TO_EV, "converged": conv}
        points.append(p)
        emit("scan_point", **p)
        emit("progress", fraction=(i + 1) / len(rs), text=f"点 {i + 1}/{len(rs)}: r = {r:.3f} Å，E = {e * HARTREE_TO_EV:.4f} eV")
    masses = mol.atom_mass_list(isotope_avg=True)   # as pyscf.hessian.thermo.harmonic_analysis
    mu = float(masses[0] * masses[1] / (masses[0] + masses[1]))
    conv_pts = [p for p in points if p["converged"]]
    minimum = None
    if conv_pts:
        m = min(conv_pts, key=lambda p: p["e_tot_ha"])
        minimum = {k: m[k] for k in ("index", "r", "e_tot_ha", "e_tot_ev")}
    fit = fit_minimum(points, mu)
    r_cur = float(np.linalg.norm(np.asarray(coords, float)[1] - np.asarray(coords, float)[0]))
    s = settings
    label = f"{options.theory_label(s)} / {options.basis_label(s['basis'])}，2S = {s['spin']}"
    if s["charge"]:
        label += f"，電荷 {s['charge']:+d}"
    if s["method"] not in ("auto",):
        label += f"，{options.method_label(s)}"
    return {"label": label, "settings": dict(s), "method_label": options.method_label(s),
            "theory_label": options.theory_label(s), "atoms": list(symbols),
            "points": points, "minimum": minimum, "fit": fit, "r_current": r_cur,
            "reduced_mass_amu": mu, "timing_s": round(time.perf_counter() - t0, 3)}


FIT_NOTE = "曲線の当てはめによる見積もりです．正確な値は ② 構造緩和と ③ 振動解析で求めてください．"


def fit_minimum(points, mu_amu):
    """Equilibrium bond length, energy, force constant and wavenumber from
    the points around the lowest converged point.

    The (up to) five converged points nearest to the lowest one, two on each
    side when possible, are fitted with a polynomial of degree n − 1 (n
    points: interpolation, quartic for five points). Interpolation keeps the
    fit exact at the computed points; for a smooth curve and the usual
    steps (0.02-0.1 Å) the quartic reproduces r_e and the curvature far
    better than a parabola, which is biased by the anharmonicity. The
    minimum is the root of dE/dr between the neighbours of the lowest point,
    k = d²E/dr² there and ν̃ = √(k/μ) / 2πc.
    """
    fail = {"ok": False, "r_e": None, "e_min_ha": None, "e_min_ev": None, "k_ev_per_A2": None,
            "freq_cm": None, "points_used": 0}
    conv = sorted((p for p in points if p["converged"]), key=lambda p: p["r"])
    if len(conv) < 3:
        return dict(fail, note="収束した点が 3 個未満なので，極小を見積もれません．" + FIT_NOTE)
    k = min(range(len(conv)), key=lambda i: conv[i]["e_tot_ha"])
    if k == 0 or k == len(conv) - 1:
        where = "短い" if k == 0 else "長い"
        return dict(fail, note=f"いちばん低い点が走査範囲の{where}側の端にあるので，極小は範囲の外にあるかもしれません．"
                               f"範囲を広げてもう一度走査してください．" + FIT_NOTE)
    lo, hi = max(0, k - 2), min(len(conv), k + 3)
    use = conv[lo:hi]
    r = np.array([p["r"] for p in use])
    e = np.array([p["e_tot_ha"] for p in use])
    r0 = conv[k]["r"]
    x = r - r0
    deg = len(use) - 1
    c = np.polyfit(x, e - e.min(), deg)
    p = np.poly1d(c)
    dp, d2p = p.deriv(), p.deriv(2)
    a, b = conv[k - 1]["r"] - r0, conv[k + 1]["r"] - r0
    roots = [float(np.real(t)) for t in dp.roots if abs(np.imag(t)) < 1e-12 and a <= np.real(t) <= b]
    roots = [t for t in roots if d2p(t) > 0]
    if not roots:
        return dict(fail, points_used=len(use), note="当てはめた曲線に極小が見つかりませんでした．点を増やすか範囲を変えてください．" + FIT_NOTE)
    xe = min(roots, key=abs)
    e_min = float(p(xe) + e.min())
    k_ha = float(d2p(xe))                   # Ha / Å²
    k_ev = k_ha * HARTREE_TO_EV            # eV / Å²
    k_si = k_ev * EV_J / 1e-20             # N / m
    freq = float(np.sqrt(k_si / (mu_amu * AMU_KG)) / (2 * np.pi * C_CM_S))
    return {"ok": True, "r_e": float(r0 + xe), "e_min_ha": e_min, "e_min_ev": e_min * HARTREE_TO_EV,
            "k_ev_per_A2": k_ev, "freq_cm": freq, "points_used": len(use), "note": FIT_NOTE}
