"""Entry point: ``python -m orbitus`` (or the ``orbitus`` GUI script).

Options:
  --port N          port on 127.0.0.1 (default: a free port)
  --no-window       serve only and print the URL (Ctrl+C stops)
  --browser         open the default web browser instead of a window
  --workspace PATH  folder for the results in this run (overrides the folder chosen in
                    the page; default: the saved setting, else ~/OrbiTUS; or $ORBITUS_WORKSPACE)
  --settings FILE   settings file (default: see orbitus/settings.py; or $ORBITUS_SETTINGS)
"""

from __future__ import annotations

import argparse
import multiprocessing
import os
import sys
import threading
import time


def _prewarm():
    """Import the heavy modules in the background so the first load is fast."""
    try:
        import pyscf.gto  # noqa: F401
        import pyscf.scf  # noqa: F401
        from pymatgen.core import Molecule  # noqa: F401
        from crystod import mol  # noqa: F401
        from crystod import molecular_salc  # noqa: F401
    except Exception:
        pass


def main(argv=None):
    multiprocessing.freeze_support()
    try:
        multiprocessing.set_start_method("spawn", force=False)
    except RuntimeError:
        pass
    p = argparse.ArgumentParser(prog="orbitus", description="OrbiTUS: PySCF + CrystOD GUI")
    p.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: a free port)")
    p.add_argument("--no-window", action="store_true", help="serve only and print the URL")
    p.add_argument("--browser", action="store_true", help="open the default browser instead of a window")
    p.add_argument("--workspace", default=None,
                   help="folder for the results in this run (fixed; default: the folder chosen in the app, else ~/OrbiTUS)")
    p.add_argument("--settings", default=None, metavar="FILE",
                   help="settings file (default: the per-user settings.json of OrbiTUS)")
    p.add_argument("--self-test", default=None, metavar="DIR",
                   help="run the page's self-test scenario, write DIR/report.json and exit (0 ok, 1 failed, 2 timeout)")
    p.add_argument("--self-test-timeout", type=float, default=240.0, metavar="S",
                   help="seconds to wait for the self-test report (default 240)")
    args = p.parse_args(argv)

    selftest = None
    if args.self_test:
        from .selftest import SelfTest
        selftest = SelfTest(args.self_test, args.self_test_timeout)
        # never the user's settings or folder: DIR/settings.json points at DIR/workspace,
        # and no override, so that the scenario can change the folder like a student
        args.workspace = None
        args.settings = selftest.settings_path
        os.environ.pop("ORBITUS_WORKSPACE", None)
    if args.workspace:
        os.environ["ORBITUS_WORKSPACE"] = os.path.abspath(os.path.expanduser(args.workspace))
    if args.settings:
        os.environ["ORBITUS_SETTINGS"] = os.path.abspath(os.path.expanduser(args.settings))

    from . import server
    try:
        httpd, _ = server.serve_in_thread(args.port, args.workspace, selftest,
                                          os.environ.get("ORBITUS_SETTINGS") if args.settings else None)
    except OSError as exc:
        print(f"OrbiTUS: cannot listen on 127.0.0.1:{args.port}: {exc}", file=sys.stderr)
        if selftest:
            selftest.fail([f"cannot listen: {exc}"])
        return 2
    threading.Thread(target=_prewarm, daemon=True, name="prewarm").start()
    url = server.url_of(httpd) + ("?selftest=1" if selftest else "")
    if selftest:
        selftest.log(f"serving {url}")
        selftest.start_timer()

    def finish():
        server.shutdown(httpd)          # also terminates a running worker
        return selftest.exit_code if (selftest and selftest.exit_code is not None) else 0

    if args.no_window or args.browser:
        print(f"OrbiTUS {url}", flush=True)
        if args.browser:
            import webbrowser
            webbrowser.open(url)
        try:
            if selftest:
                selftest.done.wait()
                time.sleep(0.5)          # let the answer to the report leave
            else:
                server.wait_forever()
        except KeyboardInterrupt:
            pass
        return finish()

    try:
        import webview
    except Exception as exc:  # pywebview missing or no GUI backend
        print(f"OrbiTUS: no window available ({exc}); open {url} in a browser.", file=sys.stderr)
        if selftest:
            selftest.fail([f"no window available: {exc}"])
            return finish()
        import webbrowser
        webbrowser.open(url)
        try:
            server.wait_forever()
        except KeyboardInterrupt:
            pass
        return finish()

    size, min_size, start_kwargs = (1440, 900), (1100, 700), {}
    if sys.platform == "win32":
        from . import winsupport
        try:
            problem = winsupport.missing_runtime()
        except Exception as exc:  # never block the start because of the check itself
            print(f"OrbiTUS: runtime check failed: {exc}", file=sys.stderr)
            problem = None
        if problem:
            # without WebView2 pywebview would silently use MSHTML, which cannot run the page
            print(f"OrbiTUS: {problem[0]} {problem[1]}", file=sys.stderr)
            if selftest:
                selftest.fail([f"missing runtime: {problem[0]} {problem[1]}"])
                return finish()
            winsupport.show_missing_runtime(*problem)
            finish()
            return 3
        size, min_size = winsupport.fit_window(size, min_size, winsupport.work_area_logical())
        start_kwargs["storage_path"] = winsupport.storage_path()

    window = webview.create_window("OrbiTUS", url, width=size[0], height=size[1], min_size=min_size)
    httpd.app.window = window          # for the native folder dialog (POST /api/settings/workspace/pick)

    def on_closed():
        httpd.app.window = None
        server.shutdown(httpd)

    window.events.closed += on_closed
    if selftest:
        def close_when_done():
            selftest.done.wait()
            time.sleep(0.5)
            try:
                window.destroy()
            except Exception as exc:
                selftest.log(f"window.destroy failed: {exc}")
        threading.Thread(target=close_when_done, daemon=True, name="selftest-close").start()
    try:
        webview.start(**start_kwargs)
    except Exception as exc:
        if selftest:
            selftest.fail([f"window failed: {type(exc).__name__}: {exc}"])
        else:
            raise
    finally:
        try:
            server.shutdown(httpd)
        except Exception:
            pass
    if selftest and selftest.exit_code is None:
        # the window was closed by hand before a report arrived
        selftest.fail(["window closed before the report"])
    return finish()


if __name__ == "__main__":
    sys.exit(main())
