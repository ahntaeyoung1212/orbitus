"""The single in-memory session: current structure, results and arrays.

One student, one molecule at a time. The working geometry (centred, standard
orientation, symmetrised) is the frame of every result. Loading a structure
discards all results; an optimisation replaces the structure (new revision)
and keeps only its own results.
"""

from __future__ import annotations

import collections
import json
import os
import re
import sys
import threading
import time

import numpy as np

from .engine import options, symmetry, xyzio

HARTREE_TO_EV = 27.211386245988


def default_workspace_root():
    env = os.environ.get("ORBITUS_WORKSPACE")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    return os.path.join(os.path.expanduser("~"), "OrbiTUS")


_WINDOWS_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³])$", re.IGNORECASE)


def safe_name(name: str, windows: bool | None = None) -> str:
    """A file / folder name made of word characters, "-", "." and "+".

    On Windows (or with ``windows=True``) a device name such as CON or COM1 gets
    a leading "_": Windows cannot create a folder ``CON`` (or ``con.data``).
    """
    if windows is None:
        windows = sys.platform == "win32"
    # Not os.path.basename(): on Windows it would also cut a "drive" off a name
    # like "a:b.xyz", so the result would depend on the platform.
    name = os.path.splitext(re.split(r"[\\/]", name or "")[-1])[0]
    name = re.sub(r"[^\w\-.+]", "_", name, flags=re.UNICODE).strip("._") or "molecule"
    name = name[:80]
    if windows:
        name = name.rstrip(".") or "molecule"   # Windows drops a trailing dot
    if windows and _WINDOWS_RESERVED.match(name.split(".")[0]):
        name = "_" + name[:79]
    return name


def _atoms_json(symbols, coords):
    return [{"el": s, "x": round(float(x), 6), "y": round(float(y), 6), "z": round(float(z), 6)}
            for s, (x, y, z) in zip(symbols, np.asarray(coords, float))]


def make_structure(revision, name, symbols, input_coords, coords, point_group, extra_warnings=(),
                   formula=None, spin=None, example=None):
    """``formula`` and ``spin`` override the displayed formula and the
    suggested 2S (bundled examples: H2SO4 instead of H2O4S, triplet S2);
    ``example`` is the id of a bundled example (None for a file)."""
    f = formula or xyzio.display_formula(symbols)
    bonds, angles = xyzio.bonds_and_angles(symbols, coords)
    warnings = list(extra_warnings) + xyzio.geometry_warnings(symbols, coords)
    pg = dict(point_group)
    if pg.get("symmetrized") and pg.get("max_shift", 0) > 0.01:
        warnings.append(f"対称化で原子が最大 {pg['max_shift']:.3f} Å 動きました．")
    return {
        "revision": revision, "name": name, "formula": f, "formula_html": xyzio.formula_html(f),
        "natoms": len(symbols), "n_electrons": xyzio.n_electrons(symbols, 0),
        "atoms": _atoms_json(symbols, coords), "input_atoms": _atoms_json(symbols, input_coords),
        "point_group": pg, "bonds": bonds, "angles": angles,
        "suggested_spin": int(spin) if spin is not None else xyzio.suggested_spin(symbols, 0),
        "example": example,
        "warnings": warnings,
    }


class Session:
    CUBE_CACHE = 8
    MAX_SCANS = 8

    def __init__(self, workspace_root=None):
        self.lock = threading.RLock()
        self.workspace_root = os.path.abspath(workspace_root or default_workspace_root())
        self._revision = 0
        self.clear()

    def clear(self):
        with self.lock:
            self.structure = None
            self.symbols = None
            self.coords = None
            self.sym = None
            self.overrides = {}     # formula / spin of a bundled example
            self.load_options = {"symmetrize": True, "tolerance": options.DEFAULT_TOLERANCE}
            self.results = {"scf": None, "optimize": None, "vibration": None, "modiagram": None,
                            "scans": []}
            self.arrays = None          # mo coefficients etc. of the current ScfResult
            self.cubes = collections.OrderedDict()
            self.dos_cache = {}
            self._scan_ids = 0

    # ---------------------------------------------------------- structure

    def next_revision(self):
        self._revision += 1
        return self._revision

    def load(self, symbols, coords, name, symmetrize=True, tolerance=options.DEFAULT_TOLERANCE,
             formula=None, spin=None, example=None):
        tolerance = float(tolerance)
        if not 0.0 < tolerance <= 1.0:
            raise ValueError("許容誤差は 0 より大きく 1 Å 以下にしてください．")
        working, pg, sym = symmetry.analyze(symbols, coords, tolerance, bool(symmetrize))
        with self.lock:
            self.clear()
            self.load_options = {"symmetrize": bool(symmetrize), "tolerance": tolerance}
            rev = self.next_revision()
            self.symbols = list(symbols)
            self.coords = np.asarray(working, float)
            self.input_coords = np.asarray(coords, float)
            self.sym = sym
            self.overrides = {"formula": formula, "spin": spin, "example": example}
            self.structure = make_structure(rev, safe_name(name), self.symbols, coords, working, pg,
                                            **self.overrides)
            return self.structure

    def replace_geometry(self, coords, pg, sym, input_coords=None):
        """After an optimisation: new working geometry, new revision."""
        with self.lock:
            rev = self.next_revision()
            self.coords = np.asarray(coords, float)
            self.sym = sym
            inp = self.input_coords if input_coords is None else input_coords
            self.structure = make_structure(rev, self.structure["name"], self.symbols, inp, coords, pg,
                                            **self.overrides)
            # the scans belong to the molecule, not to one geometry: keep them
            self.results = {"scf": None, "optimize": None, "vibration": None, "modiagram": None,
                            "scans": self.results.get("scans", [])}
            self.arrays = None
            self.cubes.clear()
            self.dos_cache = {}
            return self.structure

    @property
    def revision(self):
        return self.structure["revision"] if self.structure else None

    # --------------------------------------------------------- workspace

    def workspace_dir(self, create=True):
        name = self.structure["name"] if self.structure else None
        path = os.path.join(self.workspace_root, name) if name else self.workspace_root
        if create:
            os.makedirs(path, exist_ok=True)
        return path

    # ----------------------------------------------------------- results

    def set_scf(self, scf, arrays, settings):
        with self.lock:
            scf["revision"] = self.revision
            self.results["scf"] = scf
            self.arrays = dict(arrays, revision=self.revision, settings=dict(settings),
                               symbols=list(self.symbols), coords=self.coords.copy(),
                               scf_id=time.time_ns())
            self.cubes.clear()
            self.dos_cache = {}

    def apply(self, kind, out, job_revision):
        """Store the output of a finished job. Returns the API result object."""
        with self.lock:
            if job_revision != self.revision:
                raise RuntimeError("structure changed while the job was running")
            if kind == "scf":
                self.set_scf(out["scf"], out["arrays"], out["scf"]["settings"])
                return self.results["scf"]
            if kind == "vibration":
                self.set_scf(out["scf"], out["arrays"], out["scf"]["settings"])
                vib = out["vibration"]
                vib["revision"] = self.revision
                self.results["vibration"] = vib
                return {"scf": self.results["scf"], "vibration": vib}
            if kind == "modiagram":
                md = out["modiagram"]
                md["revision"] = self.revision
                self.results["modiagram"] = md
                return md
            if kind == "scan":
                sc = out["scan"]
                self._scan_ids += 1
                sc["id"] = f"s{self._scan_ids}"
                sc["revision"] = self.revision
                scans = self.results["scans"]
                scans.append(sc)
                del scans[:-self.MAX_SCANS]
                return sc
            if kind == "optimize":
                e_start = out["opt"]["trajectory"][0]["energy_ev"] if out["opt"]["trajectory"] else None
                corr = out["scf"].get("correlation")
                # the trajectory holds reference (HF) energies: compare like with like
                e_end = corr["e_ref_ev"] if corr else out["scf"]["e_tot_ev"]
                fin = out["final"]
                structure = self.replace_geometry(fin["coords"], fin["point_group"], fin["sym"])
                self.set_scf(out["scf"], out["arrays"], out["scf"]["settings"])
                path = os.path.join(self.workspace_dir(), f"{structure['name']}-finish.xyz")
                saved = None
                try:
                    xyzio.write_xyz(path, self.symbols, self.coords,
                                    f"{structure['formula']} optimised with {out['scf']['method_label']}/"
                                    f"{out['scf']['settings']['basis']} by OrbiTUS, "
                                    f"E = {out['scf']['e_tot_ha']:.10f} Ha (Angstrom)")
                    saved = path
                except OSError as exc:
                    out["opt"].setdefault("notes", []).append(f"{path} を保存できませんでした: {exc}")
                notes = list(out["opt"].get("notes", []))
                if corr:
                    notes.append(f"構造は HF（{out['scf']['method_label']}）のエネルギー面で緩和しました"
                                 f"（授業の calc_pyscf_relax.py と同じ）．各ステップのエネルギーは HF の値です．"
                                 f"最後の構造で {corr['label']} のエネルギーを計算しました．")
                if not out["opt"]["converged"]:
                    notes.insert(0, "最大ステップ数までに構造緩和が収束しませんでした．最後の構造を表示しています．"
                                    "もう一度構造緩和を実行すると続きから計算できます．")
                res = {
                    "converged": out["opt"]["converged"],
                    "n_steps": len(out["opt"]["trajectory"]),
                    "trajectory": out["opt"]["trajectory"],
                    "energy_change_ev": (e_end - e_start) if e_start is not None else None,
                    "structure": structure, "scf": self.results["scf"],
                    "saved_xyz": saved, "note": " ".join(notes),
                    "timing_s": round(out["opt"]["timing_s"], 3),
                    "revision": structure["revision"],
                }
                self.results["optimize"] = res
                return res
            raise ValueError(kind)

    def state(self, job=None):
        with self.lock:
            return {"structure": self.structure, "results": dict(self.results), "job": job}

    # --------------------------------------------------------------- cubes

    def cube(self, channel, index, points):
        from .engine import calc, orbitals
        with self.lock:
            a = self.arrays
            if a is None or self.results["scf"] is None or a["revision"] != self.revision:
                return None
            if channel not in a["channels"]:
                raise KeyError(channel)
            C = a["mo_coeff"][channel]
            if not 1 <= index <= C.shape[1]:
                raise IndexError(index)
            key = (a["scf_id"], channel, index, points)
            if key in self.cubes:
                self.cubes.move_to_end(key)
                return self.cubes[key]
            symbols, coords, settings = a["symbols"], a["coords"], a["settings"]
            coeff = C[:, index - 1].copy()
            orb = self.results["scf"]["orbitals"][channel][index - 1]
        mol = calc.build_mol(symbols, coords, settings)
        lab = orb["label"] or f"MO {index}"
        comment = (f"{self.structure['formula']} {self.results['scf']['method_label']}/{settings['basis']} "
                   f"{channel} orbital {index} ({lab}) E = {orb['energy_ev']:.4f} eV")
        text, info = orbitals.cube_text(mol, coeff, points, comment)
        with self.lock:
            self.cubes[key] = (text, info)
            while len(self.cubes) > self.CUBE_CACHE:
                self.cubes.popitem(last=False)
        return text, info

    # ----------------------------------------------------------------- DOS

    def dos(self, projection="lowdin"):
        """The DOS object of the current ScfResult, or None."""
        from .engine import dos as dos_mod
        with self.lock:
            a = self.arrays
            scf = self.results["scf"]
            if a is None or scf is None or a["revision"] != self.revision or "ovlp" not in a:
                return None
            key = (a["scf_id"], str(projection).lower())
            if key not in self.dos_cache:
                self.dos_cache[key] = dos_mod.dos_data(a, scf, projection)
            return self.dos_cache[key]

    # --------------------------------------------------------------- scans

    def clear_scans(self, scan_id=None):
        with self.lock:
            if scan_id is None:
                self.results["scans"] = []
            else:
                self.results["scans"] = [sc for sc in self.results["scans"] if sc["id"] != scan_id]
            return list(self.results["scans"])

    def scan_csv(self):
        with self.lock:
            scans = list(self.results["scans"])
        lines = ["series,label,r_A,E_Ha,E_eV,converged"]
        for sc in scans:
            label = '"' + sc["label"].replace('"', '""') + '"'
            for p in sc["points"]:
                lines.append(f"{sc['id']},{label},{p['r']:.6f},{p['e_tot_ha']:.10f},{p['e_tot_ev']:.6f},"
                             f"{'true' if p['converged'] else 'false'}")
        return "\n".join(lines) + "\n"

    # -------------------------------------------------------------- export

    def results_json(self):
        with self.lock:
            res = dict(self.results)
            md = res.get("modiagram")
            if md:
                res["modiagram"] = {k: v for k, v in md.items() if k != "html"}
            return json.dumps({"app": "OrbiTUS", "structure": self.structure, "results": res},
                              ensure_ascii=False, indent=1)
