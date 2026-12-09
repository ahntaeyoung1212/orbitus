"""Frozen entry point of QuantumChem-TUS (used by packaging/quantumchem-tus.spec).

Order matters:

1. Give the process usable sys.stdout / sys.stderr. A windowed PyInstaller app
   on Windows starts with both set to None, and PySCF, geomeTRIC and
   http.server write to them; worker processes (which never return from
   freeze_support) would crash on the first print. This uses only sys/os and
   starts nothing, so it is safe before freeze_support(). On macOS the streams
   exist (connected to /dev/null under Finder/`open`), so nothing changes there.
2. multiprocessing.freeze_support(): in a frozen app a "spawn" worker
   re-executes this binary; freeze_support() runs the worker and exits, so the
   child never reaches the GUI code (no second window).
3. Skip the reverse-DNS lookup in http.server.HTTPServer.server_bind(). The
   stdlib calls socket.getfqdn("127.0.0.1"); when the .app was started by
   LaunchServices (double-click / `open`) that lookup blocked for ~35 s on the
   build Mac (measured with the freezing probe, 2026-12-06), i.e. the window
   appeared only after 35 s. Starting the same binary from a terminal: 0.000 s.
   The proper fix belongs in quantumchem_tus/server.py (override server_bind in
   its Server class); this patch is a safety net and is harmless once that
   exists.
4. Run the application.
"""
import os
import sys

# macOS only: cap OpenBLAS threads before anything imports numpy / scipy (worker
# processes re-execute this file too). Unset, OpenBLAS starts one thread per core
# (32 on the build Mac) that spin on the app's small matrices: benzene B3LYP/6-31G(d)
# 3.99 s wall / 96.8 s sys unset vs 2.11 s / 6.6 s with 4 threads (measured
# 2026-12-09; details in quantumchem_tus/__init__.py, which sets the same value).
# setdefault: a user's own OPENBLAS_NUM_THREADS wins.
if sys.platform == "darwin":
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "4")


def _fix_streams():
    if sys.stdout is not None and sys.stderr is not None:
        return
    is_worker = "--multiprocessing-fork" in sys.argv or any(a.startswith("parent_pid=") for a in sys.argv)
    stream = None
    if not is_worker:
        if sys.platform == "win32":
            base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
            logdir = os.path.join(base, "QuantumChem-TUS", "logs")
        elif sys.platform == "darwin":
            logdir = os.path.expanduser("~/Library/Logs/QuantumChem-TUS")
        else:
            logdir = os.path.expanduser("~/.cache/QuantumChem-TUS")
        try:
            os.makedirs(logdir, exist_ok=True)
            stream = open(os.path.join(logdir, "quantumchem-tus.log"), "a", encoding="utf-8", buffering=1)
        except OSError:
            stream = None
    if stream is None:
        stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _skip_reverse_dns_in_http_server():
    import http.server
    import socketserver

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port

    http.server.HTTPServer.server_bind = server_bind


if __name__ == "__main__":
    _fix_streams()
    import multiprocessing
    multiprocessing.freeze_support()
    _skip_reverse_dns_in_http_server()
    from quantumchem_tus.__main__ import main
    sys.exit(main())
