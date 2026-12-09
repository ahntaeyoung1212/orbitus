"""Background jobs: one at a time, each in a fresh process.

The worker is started with the multiprocessing "spawn" context (the same on
macOS and Windows, and compatible with a PyInstaller-frozen app as long as
``multiprocessing.freeze_support()`` is called first in ``__main__``). Events
come back through a ``multiprocessing.Queue``; cancelling terminates the
process. A worker that dies without an answer (crash, out of memory, killed)
becomes status "error" with a readable message.

Each job gets its own scratch folder (PYSCF_TMPDIR: PySCF's chkfile and HDF5
scratch files), removed by the parent when the worker has ended. A terminated
worker cannot clean up after itself, and on Windows PySCF deletes its temporary
files only at interpreter exit (lib.NamedTemporaryFile forces delete=False there).
"""

from __future__ import annotations

import itertools
import multiprocessing as mp
import os
import queue as queue_mod
import shutil
import sys
import tempfile
import threading
import time
import traceback

_CTX = mp.get_context("spawn")


# ------------------------------------------------------------------ worker

def _worker_main(kind, payload, q, tmpdir=None):
    """Entry point of the worker process (must stay importable at module level)."""
    t0 = time.perf_counter()
    if tmpdir:
        # read by pyscf.__config__ at import time (nothing has imported PySCF yet)
        os.environ["PYSCF_TMPDIR"] = tmpdir
        if "pyscf.lib" in sys.modules:
            sys.modules["pyscf.lib"].param.TMPDIR = tmpdir

    def emit(type_, **fields):
        fields["type"] = type_
        fields["t"] = round(time.perf_counter() - t0, 3)
        q.put(("event", fields))

    try:
        emit("stage", text="計算の準備中…")
        from .engine import calc, modiagram, symmetry
        symbols = payload["symbols"]
        coords = payload["coords"]
        settings = payload["settings"]
        sym = payload.get("sym") or {}
        if kind == "scf":
            res, arrays, _, _ = calc.single_point(symbols, coords, settings, sym, emit)
            out = {"scf": res, "arrays": arrays}
        elif kind == "vibration":
            res, arrays, vib = calc.vibration(symbols, coords, settings, sym, emit)
            out = {"scf": res, "arrays": arrays, "vibration": vib}
        elif kind == "optimize":
            opt = calc.optimize(symbols, coords, settings, sym, payload["tolerance"], payload["symmetrize"],
                                payload.get("max_steps", 100), emit)
            emit("stage", text="緩和した構造の点群を判定し，標準の向きにそろえています…")
            working, pg, sym2 = symmetry.analyze(symbols, opt["final_coords"], payload["tolerance"],
                                                 payload["symmetrize"])
            emit("log", text=f"final structure: point group {pg['schoenflies']}, symmetrisation shift {pg['max_shift']:.2e} A")
            res, arrays, _, _ = calc.single_point(symbols, working, settings, sym2, emit)
            out = {"opt": opt, "final": {"coords": working, "point_group": pg, "sym": sym2},
                   "scf": res, "arrays": arrays}
            opt.pop("final_coords", None)
        elif kind == "modiagram":
            emit("stage", text="CrystOD で分子軌道ダイアグラムを作成中（SCF を 3 回計算します）…")
            md = modiagram.run(symbols, coords, settings, payload.get("tolerance", 0.1),
                               payload.get("left", ""), payload.get("right", ""))
            out = {"modiagram": md}
        elif kind == "scan":
            sc = calc.scan(symbols, coords, settings, payload["r_min"], payload["r_max"], payload["n_points"], emit)
            out = {"scan": sc}
        elif kind == "_sleep":  # used by the tests: a slow, cancellable job
            if payload.get("scratch") and os.environ.get("PYSCF_TMPDIR"):
                with open(os.path.join(os.environ["PYSCF_TMPDIR"], "scratch.bin"), "wb") as f:
                    f.write(b"\0" * 1024)
            for i in range(int(payload.get("seconds", 30) * 10)):
                time.sleep(0.1)
                if i % 10 == 0:
                    emit("progress", fraction=i / (payload.get("seconds", 30) * 10), text="sleeping")
            out = {}
        elif kind == "_crash":  # used by the tests: a worker that dies
            os._exit(3)
        else:
            raise ValueError(f"unknown job kind {kind}")
        q.put(("result", out))
    except BaseException as exc:  # noqa: BLE001
        code = getattr(exc, "code", None)
        message = getattr(exc, "message", None)
        if not isinstance(code, str) or not message:
            code, message = "calc_failed", "計算中にエラーが起きました．設定（基底，電荷，スピン）や構造を確認してください．"
        detail = getattr(exc, "detail", "") or ""
        tb = traceback.format_exc(limit=8)
        q.put(("error", {"code": code, "message": message,
                         "detail": (detail + "\n" if detail else "") + tb}))
    finally:
        try:
            q.close()
            q.join_thread()
        except Exception:
            pass


# ---------------------------------------------------------------- manager

def _prepare_worker_env():
    """Windows, not frozen: run the workers in Python's UTF-8 mode (the frozen
    app gets it from the spec). Libraries such as CrystOD write files with the
    default encoding, which is cp932 on Japanese Windows; the app reads them as
    UTF-8. multiprocessing passes the parent's environment to the child."""
    if sys.platform == "win32" and not getattr(sys, "frozen", False) and not sys.flags.utf8_mode:
        os.environ.setdefault("PYTHONUTF8", "1")


def _remove_tmpdir(path):
    if not path:
        return
    for _ in range(10):      # Windows: files of a just-terminated process can stay locked briefly
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return
        time.sleep(0.2)


class Busy(Exception):
    pass


class Job:
    def __init__(self, job_id, kind, revision):
        self.id = job_id
        self.kind = kind
        self.revision = revision
        self.status = "running"
        self.events = []
        self.result = None
        self.error = None
        self.t0 = time.time()
        self.t_end = None
        self.proc = None
        self.tmpdir = None
        self.lock = threading.Lock()

    def add_event(self, ev):
        with self.lock:
            ev = dict(ev)
            ev["seq"] = len(self.events)
            if "t" not in ev:
                ev["t"] = round(time.time() - self.t0, 3)
            self.events.append(ev)

    def summary(self):
        return {"id": self.id, "kind": self.kind, "status": self.status}

    def snapshot(self, since=0):
        with self.lock:
            since = max(0, int(since))
            ev = self.events[since:]
            end = self.t_end or time.time()
            return {"id": self.id, "kind": self.kind, "status": self.status, "events": ev,
                    "next": len(self.events), "elapsed_s": round(end - self.t0, 2),
                    "result": self.result if self.status == "done" else None,
                    "error": self.error if self.status == "error" else None}


class JobManager:
    """Runs one job at a time. ``on_result(job, out)`` turns the worker output
    into the API result (raises to make the job an error)."""

    def __init__(self, on_result, on_event=None):
        self.on_result = on_result
        self.on_event = on_event      # optional: f(job, event), e.g. the self-test log
        self.jobs = {}
        self.current = None
        self.last = None
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def busy(self):
        return self.current is not None and self.current.status == "running"

    def start(self, kind, payload, revision):
        with self._lock:
            if self.busy():
                raise Busy()
            job = Job(f"j{next(self._ids)}", kind, revision)
            self.jobs[job.id] = job
            # keep a bounded history
            if len(self.jobs) > 50:
                for k in list(self.jobs)[:-50]:
                    self.jobs.pop(k, None)
            self.current = job
            self.last = job
        _prepare_worker_env()
        try:
            job.tmpdir = tempfile.mkdtemp(prefix=f"orbitus-{job.id}-")
        except OSError:
            job.tmpdir = None             # PySCF falls back to the system temp folder
        q = _CTX.Queue()
        proc = _CTX.Process(target=_worker_main, args=(kind, payload, q, job.tmpdir), daemon=True,
                            name=f"orbitus-{job.id}-{kind}")
        job.proc = proc
        proc.start()
        threading.Thread(target=self._watch, args=(job, q), daemon=True, name=f"watch-{job.id}").start()
        return job

    def _finish(self, job, status, result=None, error=None):
        with job.lock:
            if job.status != "running":
                return
            job.result = result
            job.error = error
            job.status = status
            job.t_end = time.time()

    def _watch(self, job, q):
        proc = job.proc
        answered = False
        while True:
            try:
                msg, data = q.get(timeout=0.2)
            except queue_mod.Empty:
                if job.status != "running":
                    break
                if not proc.is_alive():
                    # drain anything left, then give up
                    try:
                        msg, data = q.get(timeout=0.5)
                    except queue_mod.Empty:
                        code = proc.exitcode
                        self._finish(job, "error", error={
                            "code": "worker_died",
                            "message": "計算プロセスが途中で終了しました（メモリ不足などの可能性があります）．"
                                       "小さい基底や小さい分子で試してください．",
                            "detail": f"worker exit code {code}"})
                        break
                else:
                    continue
            if job.status != "running":
                break
            if msg == "event":
                job.add_event(data)
                if self.on_event is not None:
                    try:
                        self.on_event(job, data)
                    except Exception:
                        pass
            elif msg == "result":
                answered = True
                try:
                    result = self.on_result(job, data)
                    self._finish(job, "done", result=result)
                except Exception as exc:  # noqa: BLE001
                    self._finish(job, "error", error={
                        "code": "apply_failed",
                        "message": "計算結果を取り込めませんでした（計算中に構造が変わった可能性があります）．",
                        "detail": f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=5)}"})
                break
            elif msg == "error":
                answered = True
                job.add_event({"type": "log", "text": "ERROR: " + data.get("detail", "")[-2000:]})
                if self.on_event is not None:
                    try:
                        self.on_event(job, {"type": "error", "text": f"{data.get('code')}: {data.get('detail', '')}"})
                    except Exception:
                        pass
                self._finish(job, "error", error=data)
                break
        try:
            proc.join(timeout=5 if answered else 0.5)
        except Exception:
            pass
        if proc.is_alive() and job.status != "running":
            proc.terminate()
            try:
                proc.join(timeout=3)
            except Exception:
                pass
        if not proc.is_alive():
            _remove_tmpdir(job.tmpdir)
        with self._lock:
            if self.current is job:
                self.current = None

    def cancel(self, job_id):
        job = self.jobs.get(job_id)
        if job is None:
            return None
        if job.status == "running":
            self._finish(job, "cancelled")
            job.add_event({"type": "stage", "text": "計算を中止しました．"})
            if job.proc is not None and job.proc.is_alive():
                job.proc.terminate()
                job.proc.join(timeout=3)
                if job.proc.is_alive() and hasattr(job.proc, "kill"):
                    job.proc.kill()
                    job.proc.join(timeout=3)
            if job.proc is not None and not job.proc.is_alive():
                _remove_tmpdir(job.tmpdir)     # also when the app quits right after cancel_all()
            with self._lock:
                if self.current is job:
                    self.current = None
        return job

    def cancel_all(self):
        """On shutdown: stop the running job and remove every scratch folder left."""
        cur = self.current
        if cur is not None:
            self.cancel(cur.id)
        for job in list(self.jobs.values()):
            if job.tmpdir and os.path.exists(job.tmpdir) and (job.proc is None or not job.proc.is_alive()):
                _remove_tmpdir(job.tmpdir)

    def get(self, job_id):
        return self.jobs.get(job_id)
