"""Density of states of a molecule: partial DOS by element × angular momentum
and the COOP / COHP bonding analysis between two elements.

The numbers follow the professor's pyscf-cli (``dos.py``) and the lecture
script ``calc_pyscf_dos.py``:

* weight of an AO group in orbital i — Löwdin: Σ_{μ∈g} |(S^{1/2} C)_{μi}|²;
  Mulliken: Σ_{μ∈g} C_{μi} (S C)_{μi}. Either way the weights of all groups add
  up to 1 for every orbital (Mulliken weights may be slightly negative).
* broadening with the normalised Gaussian
  g(E) = exp(−E²/2σ²) / (σ √(2π)), so that ∫DOS dE = number of states.

COOP / COHP of an element pair (a, b), per orbital i and per state:

    COOP_i = Σ_{μ,ν} M_{μν} C_{μi} S_{μν} C_{νi}
    COHP_i = Σ_{μ,ν} M_{μν} C_{μi} F_{μν} C_{νi}      (eV)

with M_{μν} = 1 when μ sits on an atom of element a and ν on a *different*
atom of element b, or the other way round. This is the Mulliken overlap
population between the two sets of atoms (both orders μ∈A, ν∈B and μ∈B, ν∈A,
so that the on-site populations plus all pair populations add up to 1 per
orbital). pyscf-cli sums one order only (half of this) and uses the core
Hamiltonian; here the Fock matrix of the converged SCF is used, as in
LOBSTER-type COHP, so that the on-site and pair COHP of an orbital add up
to its orbital energy. Bonding: COOP > 0, COHP < 0.

Everything works on the numpy arrays the session keeps (no PySCF needed).
"""

from __future__ import annotations

import io
import json

import numpy as np

HARTREE_TO_EV = 27.211386245988
L_ORDER = "spdfghi"
DEFAULTS = {"sigma_ev": 0.3, "points": 2000, "align": "absolute"}
NEUTRAL = "#808080"
_COLORS = None


class DosError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def _vesta_table():
    global _COLORS
    if _COLORS is None:
        try:
            from importlib import resources
            text = (resources.files("crystod") / "vesta_element_rgb.json").read_text(encoding="utf-8")
            _COLORS = {k: v for k, v in json.loads(text).items() if not k.startswith("_")}
        except Exception:  # noqa: BLE001
            _COLORS = {}
    return _COLORS


def element_color(el):
    rgb = _vesta_table().get(el)
    if not rgb or len(rgb) != 3:
        return NEUTRAL
    return "#%02x%02x%02x" % tuple(int(max(0, min(255, round(c)))) for c in rgb)


def _elements_in_order(atom_symbols):
    out = []
    for s in atom_symbols:
        if s not in out:
            out.append(s)
    return out


def _groups(arrays):
    """[(key, element, l, ao indices)] in element order (first appearance), then s, p, d, …"""
    syms = arrays["atom_symbols"]
    el_of_ao = [syms[a] for a in arrays["ao_atom"]]
    out = []
    for el in _elements_in_order(syms):
        for l in L_ORDER:
            idx = [i for i, (e, ll) in enumerate(zip(el_of_ao, arrays["ao_l"])) if e == el and ll == l]
            if idx:
                out.append((f"{el}:{l}", el, l, np.asarray(idx, int)))
    return out


def _pairs(arrays):
    syms = arrays["atom_symbols"]
    els = _elements_in_order(syms)
    count = {e: syms.count(e) for e in els}
    out = []
    for i, a in enumerate(els):
        for b in els[i:]:
            if a == b and count[a] < 2:
                continue
            out.append((f"{a}-{b}", a, b))
    # hetero pairs first (the bonds students look for), then the homo pairs
    out.sort(key=lambda p: p[1] == p[2])
    return out


def _pair_mask(arrays, a, b):
    syms = arrays["atom_symbols"]
    atom = np.asarray(arrays["ao_atom"], int)
    el = np.asarray([syms[k] for k in atom])
    diff_atom = atom[:, None] != atom[None, :]
    m = ((el[:, None] == a) & (el[None, :] == b)) | ((el[:, None] == b) & (el[None, :] == a))
    return (m & diff_atom).astype(float)


def _sqrt_overlap(S):
    w, v = np.linalg.eigh(S)
    w = np.clip(w, 0.0, None)
    return (v * np.sqrt(w)) @ v.T


def dos_data(arrays, scf, projection="lowdin"):
    """The ``GET /api/dos`` object for the current ScfResult."""
    projection = (projection or "lowdin").lower()
    if projection not in ("lowdin", "mulliken"):
        raise DosError("bad_options", "projection は lowdin か mulliken です．")
    S = np.asarray(arrays["ovlp"], float)
    channels = list(arrays["channels"])
    groups = _groups(arrays)
    pairs = _pairs(arrays)
    masks = {key: _pair_mask(arrays, a, b) for key, a, b in pairs}
    S_half = _sqrt_overlap(S) if projection == "lowdin" else None
    orbitals, weights, coop, cohp, icoop, icohp = {}, {}, {}, {}, {}, {}
    for ch in channels:
        C = np.asarray(arrays["mo_coeff"][ch], float)
        e = np.asarray(arrays["mo_energy"][ch], float)
        occ = np.asarray(arrays["mo_occ"][ch], float)
        orbitals[ch] = {"energy_ev": (e * HARTREE_TO_EV).tolist(), "occ": occ.tolist()}
        if projection == "lowdin":
            P = (S_half @ C) ** 2
        else:
            P = C * (S @ C)
        weights[ch] = [P[idx].sum(axis=0).tolist() for _, _, _, idx in groups]
        F = (arrays.get("fock") or {}).get(ch)
        coop[ch], cohp[ch], icoop[ch], icohp[ch] = {}, {}, {}, {}
        for key, _, _ in pairs:
            M = masks[key]
            op = np.einsum("mi,mn,ni->i", C, M * S, C)
            coop[ch][key] = op.tolist()
            icoop[ch][key] = float(np.sum(occ * op))
            if F is not None:
                hp = np.einsum("mi,mn,ni->i", C, M * np.asarray(F, float), C) * HARTREE_TO_EV
                cohp[ch][key] = hp.tolist()
                icohp[ch][key] = float(np.sum(occ * hp))
    homo = scf.get("homo")
    lumo = scf.get("lumo")
    return {
        "revision": scf.get("revision"),
        "projection": projection,
        "channels": channels,
        "states_per_orbital": 2 if channels == ["restricted"] else 1,
        "orbitals": orbitals,
        "groups": [{"key": k, "element": el, "l": l, "color": element_color(el)} for k, el, l, _ in groups],
        "weights": weights,
        "pairs": [{"key": k, "a": a, "b": b} for k, a, b in pairs],
        "coop": coop, "cohp": cohp, "icoop": icoop, "icohp": icohp,
        "homo_ev": homo["energy_ev"] if homo else None,
        "lumo_ev": lumo["energy_ev"] if lumo else None,
        "defaults": dict(DEFAULTS),
    }


def gaussian(x, sigma):
    return np.exp(-0.5 * (x / sigma) ** 2) / (sigma * np.sqrt(2.0 * np.pi))


def check_curve_options(sigma_ev=None, points=None, align=None, e_min=None, e_max=None):
    try:
        sigma = float(DEFAULTS["sigma_ev"] if sigma_ev is None else sigma_ev)
        npts = int(DEFAULTS["points"] if points is None else points)
        e_min = None if e_min is None else float(e_min)
        e_max = None if e_max is None else float(e_max)
    except (TypeError, ValueError):
        raise DosError("bad_options", "sigma_ev，points，e_min，e_max は数値で指定してください．")
    align = str(align or DEFAULTS["align"]).lower()
    if not (np.isfinite(sigma) and 0.005 <= sigma <= 10.0):
        raise DosError("bad_options", "ガウス関数の幅 σ は 0.005 から 10 eV の間にしてください．")
    if not 50 <= npts <= 20000:
        raise DosError("bad_options", "点の数（points）は 50 から 20000 の間にしてください．")
    if align not in ("absolute", "homo"):
        raise DosError("bad_options", "align は absolute か homo です．")
    for v in (e_min, e_max):
        if v is not None and not np.isfinite(v):
            raise DosError("bad_options", "エネルギーの範囲が正しくありません．")
    if e_min is not None and e_max is not None and e_min >= e_max:
        raise DosError("bad_options", "エネルギーの範囲は 最小 < 最大 にしてください．")
    return sigma, npts, align, e_min, e_max


def curves(data, sigma_ev=None, points=None, align=None, e_min=None, e_max=None, pair=None):
    """Broadened curves exactly as the page draws them.

    Returns (grid, columns) with columns an ordered list of (name, values).
    Restricted: ``total``, one column per group key, ``COOP_<pair>``,
    ``COHP_<pair>``. UHF/UKS: ``total`` and the groups per channel with
    ``_alpha`` / ``_beta`` (β negative, as drawn downwards), e.g.
    ``total_alpha``, ``O:p_beta``; COOP / COHP per channel with their
    physical sign (``COOP_O-O_alpha``, ``COOP_O-O_beta``) plus the sum
    ``COOP_O-O`` that the page draws. COHP columns hold COHP itself (the page
    plots −COHP).
    """
    sigma, npts, align, e_min, e_max = check_curve_options(sigma_ev, points, align, e_min, e_max)
    if pair is not None and pair != "":
        keys = [p["key"] for p in data["pairs"]]
        if pair not in keys:
            raise DosError("bad_options", f"元素の組「{pair}」はこの分子にはありません（{', '.join(keys) or 'なし'}）．")
    else:
        pair = None
    shift = 0.0
    if align == "homo":
        if data.get("homo_ev") is None:
            raise DosError("bad_options", "HOMO がないので HOMO にそろえられません．")
        shift = float(data["homo_ev"])
    chans = data["channels"]
    energies = {ch: np.asarray(data["orbitals"][ch]["energy_ev"], float) - shift for ch in chans}
    allE = np.concatenate([energies[ch] for ch in chans])
    pad = max(3.0, 6.0 * sigma)
    lo = float(allE.min() - pad) if e_min is None else e_min
    hi = float(allE.max() + pad) if e_max is None else e_max
    if lo >= hi:
        raise DosError("bad_options", "エネルギーの範囲は 最小 < 最大 にしてください．")
    grid = np.linspace(lo, hi, npts)
    n = float(data["states_per_orbital"])
    unrestricted = chans != ["restricted"]
    cols = []
    per = {}
    pair_cols = {"COOP": {}, "COHP": {}}
    for ch in chans:
        G = gaussian(grid[:, None] - energies[ch][None, :], sigma)   # (points, norb)
        sign = -1.0 if ch == "beta" else 1.0       # DOS / PDOS only: β drawn downwards
        suf = f"_{ch}" if unrestricted else ""
        per[ch] = [("total" + suf, sign * n * G.sum(axis=1))]
        for g, w in zip(data["groups"], data["weights"][ch]):
            per[ch].append((g["key"] + suf, sign * n * (G @ np.asarray(w, float))))
        if pair:
            # COOP / COHP keep their physical sign in every channel
            pair_cols["COOP"][ch] = n * (G @ np.asarray(data["coop"][ch][pair], float))
            if pair in data["cohp"].get(ch, {}):
                pair_cols["COHP"][ch] = n * (G @ np.asarray(data["cohp"][ch][pair], float))
    # order: totals, groups (α before β inside each), then COOP, COHP
    nkind = len(per[chans[0]])
    for k in range(nkind):
        for ch in chans:
            cols.append(per[ch][k])
    for kind in ("COOP", "COHP"):
        vals = pair_cols[kind]
        if not vals:
            continue
        if unrestricted:
            for ch in chans:
                cols.append((f"{kind}_{pair}_{ch}", vals[ch]))
        cols.append((f"{kind}_{pair}", sum(vals[ch] for ch in chans)))
    return grid, cols


def csv_text(grid, cols):
    buf = io.StringIO()
    buf.write(",".join(["energy_eV"] + [name for name, _ in cols]) + "\n")
    data = np.column_stack([grid] + [v for _, v in cols])
    for row in data:
        buf.write(",".join(f"{x:.10g}" for x in row) + "\n")
    return buf.getvalue()
