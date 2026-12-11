"""HTTP server: the web UI (static files) and the JSON API of docs/API.md.

Standard library only (``http.server.ThreadingHTTPServer``), bound to
127.0.0.1. Every ``/api/`` request needs the header ``X-ORBITUS-Token``; the
``Host`` header must be ``127.0.0.1:<port>`` or ``localhost:<port>``.
"""

from __future__ import annotations

import json
import mimetypes
import os
import platform
import secrets
import socketserver
import subprocess
import sys
import threading
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

import numpy as np

from . import __version__
from . import settings as settings_mod
from .engine import options, xyzio
from .jobs import Busy, JobManager
from .session import Session, safe_name

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
MAX_BODY = 20 * 1024 * 1024

MIME = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
    ".ico": "image/x-icon", ".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf",
    ".txt": "text/plain; charset=utf-8", ".map": "application/json; charset=utf-8",
    ".wasm": "application/wasm",
}

PLACEHOLDER = ("<!DOCTYPE html><html lang=\"ja\"><head><meta charset=\"utf-8\">"
               "<meta name=\"orbitus-token\" content=\"__ORBITUS_TOKEN__\"><title>OrbiTUS</title></head>"
               "<body><p>OrbiTUS: 画面（web/index.html）はまだありません．API は動いています．</p></body></html>")


class ApiError(Exception):
    def __init__(self, status, code, message, detail=""):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.detail = detail


def _json_default(o):
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    raise TypeError(type(o))


def _clean(o):
    """NaN / inf are not JSON: make them null."""
    if isinstance(o, float):
        return o if np.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def _versions():
    out = {"python": platform.python_version()}
    for mod in ("pyscf", "crystod", "geometric", "numpy", "scipy", "webview"):
        try:
            from importlib.metadata import version
            dist = {"crystod": "CrystOD", "webview": "pywebview"}.get(mod, mod)
            out[mod] = version(dist)
        except Exception:
            out[mod] = None
    return out


class App:
    """State shared by the request handlers."""

    def __init__(self, workspace_root=None, port=0, selftest=None, settings_file=None):
        self.token = secrets.token_urlsafe(24)
        # results folder: --workspace / $ORBITUS_WORKSPACE > settings file > ~/OrbiTUS
        self.settings_file = os.path.abspath(settings_file) if settings_file else settings_mod.settings_path()
        ws = settings_mod.resolve_workspace(workspace_root, self.settings_file)
        self.workspace_source = ws["source"]
        self.workspace_locked = ws["locked"]
        self.workspace_warning = ws["warning"]
        self.session = Session(ws["root"])
        self.selftest = selftest
        self.window = None            # the pywebview window (set by __main__), for the folder dialog
        self._settings_lock = threading.Lock()
        self._pick_lock = threading.Lock()
        if self.workspace_warning:
            self.log(self.workspace_warning)
            try:
                print(f"OrbiTUS: {self.workspace_warning}", file=sys.stderr, flush=True)
            except Exception:
                pass
        self.jobs = JobManager(self._on_result, self._on_event if selftest else None)
        self.port = port
        self._meta = None
        self._versions = None

    # ------------------------------------------------------------ helpers

    def _on_event(self, job, ev):
        if self.selftest and ev.get("type") in ("stage", "error"):
            self.selftest.log(f"[{job.id} {job.kind}] {ev['type']}: {ev.get('text', '')}")

    def log(self, text):
        if self.selftest:
            self.selftest.log(text)

    def _on_result(self, job, out):
        return self.session.apply(job.kind, out, job.revision)

    def job_summary(self):
        j = self.jobs.current or self.jobs.last
        return j.summary() if j else None

    def meta(self):
        if self._versions is None:
            self._versions = _versions()
        if self._meta is None:
            self._meta = {"app": {"name": "OrbiTUS", "version": __version__},
                          **options.meta_lists(),
                          "defaults": {"settings": dict(options.DEFAULT_SETTINGS), "symmetrize": True,
                                       "tolerance": options.DEFAULT_TOLERANCE},
                          "examples": options.example_list(),
                          "example_groups": options.example_groups()}
        m = dict(self._meta)
        m["versions"] = self._versions
        m["workspace"] = self.session.workspace_root
        m["platform"] = sys.platform
        return m

    def require_structure(self):
        s = self.session
        if s.structure is None:
            raise ApiError(400, "no_structure", "先に分子の構造を読み込んでください．")
        return s

    def settings_for(self, raw):
        try:
            st = options.normalize_settings(raw)
        except options.SettingsError as e:
            raise ApiError(400, e.code, e.message, e.detail)
        s = self.require_structure()
        try:
            options.check_electrons(s.symbols, st)
        except options.SettingsError as e:
            raise ApiError(400, e.code, e.message, e.detail)
        from .engine.calc import _basis_has
        missing = [el for el in sorted(set(s.symbols)) if not _basis_has(st["basis"], el)]
        if missing:
            raise ApiError(400, "bad_basis",
                           f"基底「{st['basis']}」には元素 {', '.join(missing)} のデータがありません．別の基底を選んでください．")
        if st["theory"] == "dft" and not options.xc_available(st["xc"]):
            raise ApiError(400, "bad_xc", f"汎関数「{st['xc']}」はこのバージョンの PySCF では使えません．別の汎関数を選んでください．")
        return st

    # ------------------------------------------------------------ actions

    def load_structure(self, body):
        if self.jobs.busy():
            raise ApiError(409, "busy", "計算中は新しい構造を読み込めません．計算が終わるのを待つか，計算を中止してください．")
        symmetrize = bool(body.get("symmetrize", True))
        try:
            tolerance = float(body.get("tolerance", options.DEFAULT_TOLERANCE))
        except (TypeError, ValueError):
            raise ApiError(400, "bad_tolerance", "許容誤差は数値で指定してください．")
        if not 0.0 < tolerance <= 1.0:
            raise ApiError(400, "bad_tolerance", "許容誤差は 0 より大きく 1 Å 以下にしてください．")
        overrides = {}
        if body.get("example"):
            path = options.example_path(str(body["example"]))
            if path is None or not os.path.exists(path):
                raise ApiError(404, "no_example", f"例題「{body['example']}」はありません．")
            with open(path, encoding="utf-8") as f:
                text = f.read()
            name = str(body["example"])
            filename = os.path.basename(path)
            example_id = name
        else:
            text = body.get("text")
            filename = str(body.get("filename") or "molecule.xyz")
            name = os.path.splitext(os.path.basename(filename))[0] or "molecule"
            if not isinstance(text, str):
                raise ApiError(400, "bad_file", "ファイルの内容（text）がありません．")
        try:
            symbols, coords, _ = xyzio.parse_structure(text, filename)
        except xyzio.StructureError as e:
            raise ApiError(400, "bad_file", str(e))
        if len(symbols) > 500:
            raise ApiError(400, "too_large", f"原子が {len(symbols)} 個あります．このアプリで扱えるのは 500 個までです．")
        if body.get("example"):
            overrides = {"formula": options.example_formula(example_id, symbols),
                         "spin": options.example_spin(example_id, symbols), "example": example_id}
        return self.session.load(symbols, coords, safe_name(name), symmetrize, tolerance, **overrides)

    def estimate(self, body):
        s = self.require_structure()
        try:
            st = options.normalize_settings(body.get("settings"))
        except options.SettingsError as e:
            return {"nao": None, "n_electrons": None, "ok": False, "message": e.message,
                    "cost": None, "hint": ""}
        nel = xyzio.n_electrons(s.symbols, st["charge"])
        try:
            self.settings_for(body.get("settings"))
        except ApiError as e:
            return {"nao": None, "n_electrons": nel, "ok": False, "message": e.message, "code": e.code,
                    "cost": None, "hint": ""}
        from .engine import calc
        try:
            mol = calc.build_mol(s.symbols, s.coords, st)
        except calc.CalcError as e:
            return {"nao": None, "n_electrons": nel, "ok": False, "message": e.message, "code": e.code,
                    "cost": None, "hint": ""}
        nao = int(mol.nao_nr())
        sc = body.get("scan") or {}
        try:
            n_scan = max(3, min(101, int(sc.get("n_points", 21)))) if isinstance(sc, dict) else 21
        except (TypeError, ValueError):
            n_scan = 21
        cost, hint, secs = options.cost_summary(nao, len(s.symbols), st, int(mol.nelectron), n_scan)
        return {"nao": nao, "n_electrons": int(mol.nelectron), "ok": True, "message": "", "cost": cost,
                "hint": hint, "seconds": {k: round(v, 1) for k, v in secs.items()},
                "method_label": options.method_label(st), "theory_label": options.theory_label(st)}

    def start_job(self, body):
        kind = body.get("kind")
        if kind not in ("scf", "optimize", "vibration", "modiagram", "scan"):
            raise ApiError(400, "bad_kind", f"計算の種類「{kind}」はありません．")
        if self.jobs.busy():
            raise ApiError(409, "busy", "ほかの計算が実行中です．終わるのを待つか，中止してから実行してください．")
        st = self.settings_for(body.get("settings"))
        s = self.session
        opts = body.get("options") or {}
        n = len(s.symbols)
        if kind in ("optimize", "vibration", "modiagram") and n == 1:
            what = {"optimize": "構造緩和", "vibration": "振動解析", "modiagram": "分子軌道ダイアグラム"}[kind]
            raise ApiError(400, "needs_molecule", f"原子 1 個では{what}はできません．SCF 計算を使ってください．")
        if kind == "scan" and n != 2:
            raise ApiError(400, "needs_diatomic",
                           f"結合長の走査は原子 2 個の分子（H2，O2，CO など）だけでできます．この分子の原子は {n} 個です．")
        if kind == "vibration" and options.is_correlated(st):
            from .engine.calc import POSTHF_HESSIAN_MESSAGE
            raise ApiError(400, "posthf_hessian", POSTHF_HESSIAN_MESSAGE)
        if kind == "vibration" and options.resolve_method(st) == "rohf":
            raise ApiError(400, "rohf_hessian",
                           "制限開殻 (ROHF / ROKS) では振動解析（解析的ヘシアン）ができません．計算方法を「自動」か「非制限」にしてください．")
        if kind == "modiagram" and st["method"] == "unrestricted":
            raise ApiError(400, "needs_restricted",
                           "分子軌道ダイアグラムは制限法（RHF / RKS，開殻は ROHF / ROKS）でしか描けません．計算方法を「自動」か「制限」にしてください．")
        with s.lock:
            payload = {"symbols": list(s.symbols), "coords": s.coords.copy(), "settings": st, "sym": s.sym,
                       "tolerance": s.load_options["tolerance"], "symmetrize": s.load_options["symmetrize"]}
            revision = s.revision
        if kind == "optimize":
            try:
                payload["max_steps"] = max(1, min(1000, int(opts.get("max_steps", 100))))
            except (TypeError, ValueError):
                raise ApiError(400, "bad_options", "最大ステップ数は整数で指定してください．")
        if kind == "scan":
            payload.update(self._scan_options(opts))
        if kind == "modiagram":
            payload["left"] = str(opts.get("left") or "")
            payload["right"] = str(opts.get("right") or "")
            from .engine import modiagram
            if bool(payload["left"]) != bool(payload["right"]):
                raise ApiError(400, "bad_fragment", "左右のフラグメントは両方とも指定するか，両方とも空にしてください．")
            try:
                if payload["left"]:
                    modiagram.check_fragments(s.symbols, payload["left"], payload["right"])
                elif modiagram.default_fragments(s.symbols) is None:
                    raise modiagram.DiagramError(
                        "bad_fragment",
                        "フラグメントの分け方を自動では決められません．左右のフラグメントを化学式で指定してください（例: 左 CH3，右 OH）．")
            except modiagram.DiagramError as e:
                raise ApiError(400, e.code, e.message)
        try:
            job = self.jobs.start(kind, payload, revision)
        except Busy:
            raise ApiError(409, "busy", "ほかの計算が実行中です．終わるのを待つか，中止してから実行してください．")
        return job

    def export(self, body):
        s = self.require_structure()
        what = body.get("what")
        folder = s.workspace_dir()
        name = s.structure["name"]
        if what == "structure_xyz":
            path = os.path.join(folder, f"{name}-structure.xyz")
            pg = s.structure["point_group"]["schoenflies"]
            xyzio.write_xyz(path, s.symbols, s.coords,
                            f"{s.structure['formula']} working geometry ({pg}, standard orientation) "
                            f"from OrbiTUS, revision {s.revision} (Angstrom)")
            return path
        if what == "orbital_cube":
            channel = str(body.get("channel") or "restricted")
            index = self._int(body.get("index"), "index")
            points = self._points(body.get("points", 80))
            out = self._cube(channel, index, points)
            text = out[0]
            scf = s.results["scf"]
            tag = ""
            if scf.get("homo") and scf["homo"]["channel"] == channel and scf["homo"]["index"] == index:
                tag = "_HOMO"
            elif scf.get("lumo") and scf["lumo"]["channel"] == channel and scf["lumo"]["index"] == index:
                tag = "_LUMO"
            else:
                lab = scf["orbitals"][channel][index - 1]["label"]
                if lab:
                    tag = "_" + safe_name(xyzio.ascii_text(lab))
            prefix = "" if channel == "restricted" else f"{channel}_"
            path = os.path.join(folder, f"MO_{prefix}{index:03d}{tag}.cube")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            return path
        if what == "vibration_xyz":
            vib = s.results["vibration"]
            if not vib or vib.get("revision") != s.revision:
                raise ApiError(404, "no_result", "振動解析の結果がありません．先に振動解析を実行してください．")
            mode = self._int(body.get("mode"), "mode")
            if not 0 <= mode < len(vib["modes"]):
                raise ApiError(400, "bad_options", "振動モードの番号が範囲外です．")
            frames = max(4, min(200, self._int(body.get("frames", 32), "frames")))
            try:
                amp = float(body.get("amplitude", 0.25))
            except (TypeError, ValueError):
                raise ApiError(400, "bad_options", "振幅は数値で指定してください．")
            m = vib["modes"][mode]
            d = np.asarray(m["displacements"], float)
            freq = m["freq_cm"]
            lines = []
            for k in range(frames):
                X = s.coords + amp * np.sin(2 * np.pi * k / frames) * d
                lines.append(xyzio.xyz_text(s.symbols, X, f"{m['label']} {freq:.1f} cm-1 {m['irrep']} frame {k + 1}/{frames}"))
            ftag = f"{abs(freq):.0f}{'i' if freq < 0 else ''}cm-1"
            path = os.path.join(folder, f"VIB_{mode + 1:02d}_{ftag}.xyz")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write("".join(lines))
            return path
        if what == "modiagram_html":
            md = s.results["modiagram"]
            if not md or md.get("revision") != s.revision:
                raise ApiError(404, "no_result", "分子軌道ダイアグラムがありません．先に作成してください．")
            path = os.path.join(folder, f"{name}-MO_diagram.html")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(md["html"])
            return path
        if what == "dos_csv":
            from .engine import dos as dos_mod
            data = self.dos(body.get("projection") or "lowdin")
            try:
                grid, cols = dos_mod.curves(data, body.get("sigma_ev"), body.get("points"), body.get("align"),
                                            body.get("e_min"), body.get("e_max"), body.get("pair"))
            except dos_mod.DosError as e:
                raise ApiError(400, e.code, e.message)
            path = os.path.join(folder, f"DOS_{name}.csv")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(dos_mod.csv_text(grid, cols))
            return path
        if what == "scan_csv":
            if not s.results["scans"]:
                raise ApiError(404, "no_result", "走査の結果がありません．先に結合長の走査を実行してください．")
            path = os.path.join(folder, f"{name}-scan.csv")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(s.scan_csv())
            return path
        if what == "figure_png":
            import re
            fig = body.get("name")
            if not isinstance(fig, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", fig):
                raise ApiError(400, "bad_options", "図の名前は英数字，-，_ の 40 文字以内にしてください．")
            png = _decode_png(body.get("data"))
            path = os.path.join(folder, f"{name}-{fig}.png")
            with open(path, "wb") as f:
                f.write(png)
            return path
        if what == "results_json":
            path = os.path.join(folder, f"{name}-results.json")
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(s.results_json())
            return path
        raise ApiError(400, "bad_export", f"書き出しの種類「{what}」はありません．")

    @staticmethod
    def _scan_options(opts):
        try:
            r_min = float(opts.get("r_min", 0.5))
            r_max = float(opts.get("r_max", 2.5))
            n_raw = opts.get("n_points", 21)
            n_points = int(n_raw)
            if isinstance(n_raw, float) and n_raw != n_points:
                raise ValueError
        except (TypeError, ValueError):
            raise ApiError(400, "bad_options", "r_min，r_max は数値，n_points は整数で指定してください．")
        if not (np.isfinite(r_min) and np.isfinite(r_max) and 0.2 <= r_min < r_max <= 10.0):
            raise ApiError(400, "bad_options", "結合長の範囲は 0.2 Å ≦ 最小 < 最大 ≦ 10 Å にしてください．")
        if not 3 <= n_points <= 101:
            raise ApiError(400, "bad_options", "点の数は 3 から 101 の間にしてください．")
        return {"r_min": r_min, "r_max": r_max, "n_points": n_points}

    def dos(self, projection):
        from .engine import dos as dos_mod
        s = self.require_structure()
        try:
            out = s.dos(projection)
        except dos_mod.DosError as e:
            raise ApiError(400, e.code, e.message)
        if out is None:
            raise ApiError(404, "no_result", "この構造の SCF の結果がありません．先に SCF 計算を実行してください．")
        return out

    def clear_scans(self, body):
        s = self.require_structure()
        sid = body.get("id")
        if sid is not None and not any(sc["id"] == sid for sc in s.results["scans"]):
            raise ApiError(404, "no_result", f"走査「{sid}」はありません．")
        return {"scans": s.clear_scans(None if sid is None else str(sid))}

    @staticmethod
    def _int(v, what):
        try:
            return int(v)
        except (TypeError, ValueError):
            raise ApiError(400, "bad_options", f"{what} は整数で指定してください．")

    @staticmethod
    def _points(v):
        try:
            p = int(v)
        except (TypeError, ValueError):
            raise ApiError(400, "bad_options", "points は整数で指定してください．")
        if not 30 <= p <= 120:
            raise ApiError(400, "bad_options", "格子点の数（points）は 30 から 120 の間にしてください．")
        return p

    def _cube(self, channel, index, points):
        s = self.require_structure()
        try:
            out = s.cube(channel, index, points)
        except KeyError:
            raise ApiError(400, "bad_options", f"スピンチャネル「{channel}」はありません．")
        except IndexError:
            raise ApiError(400, "bad_options", f"軌道番号 {index} は範囲外です．")
        if out is None:
            raise ApiError(404, "no_result", "この構造の SCF の結果がありません．先に SCF 計算を実行してください．")
        return out

    # ----------------------------------------------------------- settings

    def settings_info(self):
        root = self.session.workspace_root
        default = settings_mod.default_workspace()
        return {"workspace": root, "default": default, "is_default": settings_mod.same_path(root, default),
                "locked": self.workspace_locked, "source": self.workspace_source,
                "settings_file": self.settings_file, "can_pick": self.window is not None,
                "warning": self.workspace_warning}

    def set_workspace(self, body):
        """Change the results folder (``{"path": ...}`` or ``{"reset": true}``) and save it."""
        if self.workspace_locked:
            raise ApiError(409, "locked",
                           "保存先は起動オプション（--workspace または環境変数 ORBITUS_WORKSPACE）で決められているため，"
                           "この画面では変更できません．")
        reset = body.get("reset") is True
        if not reset and not isinstance(body.get("path"), str):
            raise ApiError(400, "bad_path", "保存先のフォルダ（path）を文字列で指定してください．")
        with self._settings_lock:
            if self.jobs.busy():
                raise ApiError(409, "busy", "計算中は保存先を変更できません．計算が終わるのを待つか，計算を中止してから変更してください．")
            try:
                new = settings_mod.validate_folder(settings_mod.default_workspace() if reset else body["path"])
            except settings_mod.WorkspaceError as e:
                raise ApiError(400, e.code, e.message, e.detail)
            data = settings_mod.load(self.settings_file)
            if reset:
                data.pop("workspace", None)
            else:
                data["workspace"] = new
            try:
                settings_mod.save(data, self.settings_file)
            except OSError as exc:
                raise ApiError(500, "settings_not_saved",
                               f"設定を保存できませんでした（{exc.strerror or exc}）．保存先は変わっていません．",
                               f"{self.settings_file}: {type(exc).__name__}: {exc}")
            with self.session.lock:
                self.session.workspace_root = new
            self.workspace_source = "default" if reset else "settings"
            self.workspace_warning = None
        self.log(f"results folder changed to {new}")
        return self.settings_info()

    def pick_folder(self):
        """Open the native folder dialog of the window; blocks until it is closed."""
        window = self.window
        if window is None:
            raise ApiError(409, "no_dialog", "この画面ではフォルダを選ぶ画面を開けません．フォルダの場所を入力してください．")
        if not self._pick_lock.acquire(blocking=False):
            raise ApiError(409, "dialog_open", "フォルダを選ぶ画面がすでに開いています．")
        try:
            start = self.session.workspace_root
            if not os.path.isdir(start):
                start = os.path.expanduser("~")
            try:
                try:
                    import webview
                    folder = int(webview.FileDialog.FOLDER)
                except Exception:      # pragma: no cover - pywebview < 5 has no FileDialog
                    folder = 20
                chosen = window.create_file_dialog(folder, directory=start)
            except Exception as exc:  # noqa: BLE001
                self.log(f"folder dialog failed: {type(exc).__name__}: {exc}")
                raise ApiError(500, "dialog_failed",
                               "フォルダを選ぶ画面を開けませんでした．フォルダの場所を入力してください．",
                               f"{type(exc).__name__}: {exc}")
        finally:
            self._pick_lock.release()
        if isinstance(chosen, str):
            path = chosen
        elif chosen:
            path = chosen[0]
        else:
            path = None
        return {"path": str(path) if path else None}

    def open_workspace(self):
        s = self.session
        path = s.workspace_dir() if s.structure else s.workspace_root
        os.makedirs(path, exist_ok=True)
        if os.environ.get("ORBITUS_NO_OPEN"):
            return path
        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", path])
            elif sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            raise ApiError(500, "open_failed", "フォルダを開けませんでした．", str(exc))
        return path


def _decode_png(data):
    """PNG bytes from a data URL or bare base64; ApiError if it is not a PNG."""
    import base64
    import binascii
    if not isinstance(data, str) or not data:
        raise ApiError(400, "bad_options", "画像のデータ（data）がありません．")
    if data.startswith("data:"):
        head, _, data = data.partition(",")
        if not head.startswith("data:image/png;base64"):
            raise ApiError(400, "bad_options", "画像は PNG（data:image/png;base64,…）で送ってください．")
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "bad_options", "画像のデータを読めません（base64 ではありません）．")
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ApiError(400, "bad_options", "画像のデータが PNG ではありません．")
    return raw


class Handler(BaseHTTPRequestHandler):
    server_version = "OrbiTUS"
    protocol_version = "HTTP/1.1"

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def address_string(self):  # never a reverse lookup
        return str(self.client_address[0])

    def log_message(self, fmt, *args):  # quiet unless ORBITUS_HTTP_LOG is set
        if os.environ.get("ORBITUS_HTTP_LOG"):
            sys.stderr.write("%s - %s\n" % (self.client_address[0], fmt % args))

    # ------------------------------------------------------------ output

    def _send(self, status, body: bytes, ctype, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, status=200):
        body = json.dumps(_clean(obj), ensure_ascii=False, default=_json_default, allow_nan=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, status, code, message, detail=""):
        self._json({"error": {"code": code, "message": message, "detail": detail}}, status)

    # ------------------------------------------------------------ checks

    def _host_ok(self):
        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.server_address[1]
        return host in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _token_ok(self):
        return secrets.compare_digest(self.headers.get("X-ORBITUS-Token", ""), self.app.token)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ApiError(413, "too_large", "送られたデータが大きすぎます（20 MB まで）．")
        raw = self.rfile.read(n) if n else b""
        if not raw:
            return {}
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "bad_json", "リクエストを読めません（JSON ではありません）．")
        if not isinstance(obj, dict):
            raise ApiError(400, "bad_json", "リクエストは JSON のオブジェクトでなければなりません．")
        return obj

    # ------------------------------------------------------------ routing

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        try:
            if not self._host_ok():
                self._error(403, "bad_host", "このアドレスからは接続できません．")
                return
            url = urlsplit(self.path)
            path = unquote(url.path)
            if path.startswith("/api/"):
                if not self._token_ok():
                    self._error(403, "bad_token", "アクセスが許可されていません（トークンがありません）．")
                    return
                self._api(method, path, parse_qs(url.query))
            elif method == "GET":
                self._static(path)
            else:
                self._error(405, "method", "この操作はできません．")
        except ApiError as e:
            self._error(e.status, e.code, e.message, e.detail)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:  # noqa: BLE001
            try:
                self.app.log(f"500 {self.command} {self.path}\n{traceback.format_exc()}")
            except Exception:
                pass
            try:
                self._error(500, "internal", "内部エラーが起きました．アプリを再起動してください．",
                            f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=8)}")
            except Exception:
                pass

    def _api(self, method, path, query):
        app = self.app
        parts = [p for p in path.split("/") if p][1:]  # drop "api"
        if method == "GET" and parts == ["meta"]:
            return self._json(app.meta())
        if method == "GET" and parts == ["state"]:
            return self._json(app.session.state(app.job_summary()))
        if method == "POST" and parts == ["structure"]:
            return self._json(app.load_structure(self._body()))
        if method == "POST" and parts == ["estimate"]:
            return self._json(app.estimate(self._body()))
        if method == "POST" and parts == ["jobs"]:
            job = app.start_job(self._body())
            return self._json({"job_id": job.id}, 202)
        if len(parts) == 2 and parts[0] == "jobs" and method == "GET":
            job = app.jobs.get(parts[1])
            if job is None:
                raise ApiError(404, "no_job", "その計算はありません．")
            since = (query.get("since") or ["0"])[0]
            try:
                since = int(since)
            except ValueError:
                since = 0
            return self._json(job.snapshot(since))
        if len(parts) == 3 and parts[0] == "jobs" and parts[2] == "cancel" and method == "POST":
            self._body()
            job = app.jobs.cancel(parts[1])
            if job is None:
                raise ApiError(404, "no_job", "その計算はありません．")
            return self._json({"status": job.status})
        if method == "GET" and parts == ["orbital"]:
            channel = (query.get("channel") or ["restricted"])[0]
            index = App._int((query.get("index") or [""])[0], "index")
            points = App._points((query.get("points") or ["60"])[0])
            text, info = app._cube(channel, index, points)
            return self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8",
                              {"X-Cube-Shape": ",".join(str(n) for n in info["shape"])})
        if method == "GET" and parts == ["dos"]:
            projection = (query.get("projection") or ["lowdin"])[0]
            return self._json(app.dos(projection))
        if method == "POST" and parts == ["scans", "clear"]:
            return self._json(app.clear_scans(self._body()))
        if method == "POST" and parts == ["export"]:
            return self._json({"path": app.export(self._body())})
        if method == "GET" and parts == ["settings"]:
            return self._json(app.settings_info())
        if method == "POST" and parts == ["settings", "workspace"]:
            return self._json(app.set_workspace(self._body()))
        if method == "POST" and parts == ["settings", "workspace", "pick"]:
            self._body()
            return self._json(app.pick_folder())
        if method == "POST" and parts == ["workspace", "open"]:
            self._body()
            return self._json({"path": app.open_workspace()})
        if method == "POST" and parts == ["selftest", "report"]:
            if app.selftest is None:
                raise ApiError(404, "not_found", "その API はありません．")
            from .selftest import ReportError
            body = self._body()
            try:
                written = app.selftest.write_report(body, app.meta())
            except ReportError as e:
                app.log(f"bad self-test report: {e}")
                raise ApiError(400, "bad_report", "自己テストの報告を受け取れません．", str(e))
            return self._json({"written": written})
        if method == "GET" and len(parts) == 2 and parts[0] == "examples":
            p = options.example_path(parts[1])
            if p is None or not os.path.exists(p):
                raise ApiError(404, "no_example", f"例題「{parts[1]}」はありません．")
            with open(p, "rb") as f:
                return self._send(200, f.read(), "text/plain; charset=utf-8")
        raise ApiError(404, "not_found", "その API はありません．")

    def _static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        # No web file has ":" or "\" in its name. On Windows they would mean a
        # drive ("/C:/..."), an alternate data stream ("x.js:s") or a second
        # separator; a NUL byte makes realpath raise.
        if ":" in path or "\\" in path or "\x00" in path:
            return self._error(404, "not_found", "ファイルがありません．")
        root = os.path.realpath(WEB_DIR)
        try:
            full = os.path.realpath(os.path.join(root, path.lstrip("/").replace("/", os.sep)))
            inside = os.path.commonpath([root, full]) == root
        except ValueError:     # Windows: other drive, or a device name such as CON ("\\.\CON")
            inside = False
        if not inside:
            return self._error(404, "not_found", "ファイルがありません．")
        if path == "/index.html":
            if os.path.isfile(full):
                with open(full, encoding="utf-8") as f:
                    html = f.read()
            else:
                html = PLACEHOLDER
            html = html.replace("__ORBITUS_TOKEN__", self.app.token)
            return self._send(200, html.encode("utf-8"), MIME[".html"])
        if not os.path.isfile(full):
            return self._error(404, "not_found", "ファイルがありません．")
        ext = os.path.splitext(full)[1].lower()
        ctype = MIME.get(ext) or mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as f:
            data = f.read()
        return self._send(200, data, ctype)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # restart on the same port at once (TIME_WAIT); on Windows SO_REUSEADDR
    # would let two servers share a port, so it stays off there
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self):
        # HTTPServer.server_bind calls socket.getfqdn(host), a reverse DNS
        # lookup that can hang ~35 s in mDNS when the app is started from
        # Finder. The name is known: bind without resolving anything.
        socketserver.TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = self.server_address[1]


def make_server(port=0, workspace=None, selftest=None, settings_file=None):
    """Bind 127.0.0.1:port (0 = free port). Returns the server; ``server.app`` holds the state.

    ``workspace`` is an override for this run (like ``--workspace``); without it the
    folder comes from ``$ORBITUS_WORKSPACE``, the settings file or the default.
    """
    httpd = Server(("127.0.0.1", int(port)), Handler)
    httpd.app = App(workspace, httpd.server_address[1], selftest, settings_file)  # type: ignore[attr-defined]
    return httpd


def serve_in_thread(port=0, workspace=None, selftest=None, settings_file=None):
    httpd = make_server(port, workspace, selftest, settings_file)
    t = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True,
                         name="orbitus-http")
    t.start()
    return httpd, t


def url_of(httpd):
    return f"http://127.0.0.1:{httpd.server_address[1]}/"


def shutdown(httpd):
    if getattr(httpd, "_orbitus_closed", False):
        return
    httpd._orbitus_closed = True
    try:
        httpd.app.jobs.cancel_all()
    except Exception:
        pass
    httpd.shutdown()
    httpd.server_close()


def wait_forever():
    while True:
        time.sleep(3600)
