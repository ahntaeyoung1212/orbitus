"""Windows-related behaviour that can be checked on any platform."""
import os
import time

import pytest

from quantumchem_tus import winsupport
from quantumchem_tus.jobs import JobManager
from quantumchem_tus.session import safe_name


# ------------------------------------------------------------- file names

@pytest.mark.parametrize("raw, expected", [
    ("CON.xyz", "_CON"), ("con", "_con"), ("nul.xyz", "_nul"), ("COM1.xyz", "_COM1"), ("lpt9", "_lpt9"),
    ("aux.data.xyz", "_aux.data"), ("CO.xyz", "CO"), ("CON2.xyz", "CON2"), ("console", "console"),
    ("H2O.xyz", "H2O"), ("水分子.xyz", "水分子"), ("a:b*c?d<e>f|g.xyz", "a_b_c_d_e_f_g"),
    ("._.xyz", "molecule"), ("", "molecule"),
])
def test_safe_name_windows(raw, expected):
    assert safe_name(raw, windows=True) == expected


def test_safe_name_reserved_untouched_elsewhere():
    assert safe_name("CON.xyz", windows=False) == "CON"


def test_safe_name_trailing_dot_windows():
    name = "a" * 79 + ".b"          # cut at 80 characters ends in "."
    assert safe_name(name + ".xyz", windows=True) == "a" * 79
    assert safe_name(name + ".xyz", windows=False) == "a" * 79 + "."


# --------------------------------------------------------------- WebView2

def _registry(values):
    def read(hive, path, name):
        return values.get((hive, path, name))
    return read


NETFX = (winsupport.HKLM, r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full", "Release")
RT = winsupport.WEBVIEW2_RUNTIME_GUID


def test_webview2_found_per_machine_and_per_user():
    machine = (winsupport.HKLM, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{RT}", "pv")
    user = (winsupport.HKCU, rf"Software\Microsoft\EdgeUpdate\Clients\{RT}", "pv")
    assert winsupport.webview2_version(_registry({machine: "131.0.2903.70"})) == "131.0.2903.70"
    assert winsupport.webview2_version(_registry({user: "120.0.1.2"})) == "120.0.1.2"
    assert winsupport.webview2_version(_registry({machine: "120.0.1.2", user: "131.0.0.1"})) == "131.0.0.1"


@pytest.mark.parametrize("pv", [None, "", "0.0.0.0", "garbage", "85.0.1.1"])
def test_webview2_missing(pv):
    machine = (winsupport.HKLM, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{RT}", "pv")
    read = _registry({machine: pv, NETFX: 528040})
    assert winsupport.webview2_version(read) is None
    msg, url = winsupport.missing_runtime(read)
    assert "WebView2" in msg and url.startswith("https://developer.microsoft.com/")
    assert "、" not in msg and "。" not in msg


def test_runtime_ok_and_old_netfx():
    machine = (winsupport.HKLM, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{RT}", "pv")
    assert winsupport.missing_runtime(_registry({machine: "131.0.2903.70", NETFX: 533320})) is None
    msg, url = winsupport.missing_runtime(_registry({machine: "131.0.2903.70", NETFX: 394802}))
    assert ".NET Framework" in msg and "dotnet" in url
    assert winsupport.missing_runtime(_registry({machine: "131.0.2903.70"})) is None   # Release unreadable


def test_fit_window():
    assert winsupport.fit_window((1440, 900), (1100, 700), None) == ((1440, 900), (1100, 700))
    assert winsupport.fit_window((1440, 900), (1100, 700), (2560, 1400)) == ((1440, 900), (1100, 700))
    # 1366x768 at 100 % (task bar 40 px) and 1920x1080 at 150 %
    assert winsupport.fit_window((1440, 900), (1100, 700), (1366, 728)) == ((1342, 680), (1100, 680))
    assert winsupport.fit_window((1440, 900), (1100, 700), (1280, 680)) == ((1256, 632), (1100, 632))


# ------------------------------------------------------- static file paths

@pytest.mark.parametrize("path", ["/C:/Windows/win.ini", "/js/main.js:stream", "/js%5Cmain.js",
                                  "/..%5C..%5Csrc", "/%00", "/CON", "/js/NUL.js"])
def test_static_rejects_windows_paths(server, path):
    st, r = server.get(path, token=False)
    assert st == 404, (path, r)


def test_static_still_serves(server):
    st, r = server.get("/js/main.js", token=False, text=True)
    assert st == 200 and "import" in r


# ------------------------------------------------------ job scratch folder

def _wait(job, timeout=60):
    t0 = time.time()
    while job.status == "running" and time.time() - t0 < timeout:
        time.sleep(0.05)


def _gone(path, timeout=10):
    t0 = time.time()
    while os.path.exists(path) and time.time() - t0 < timeout:
        time.sleep(0.05)
    return not os.path.exists(path)


def test_job_scratch_removed_after_finish():
    jm = JobManager(lambda job, out: out)
    job = jm.start("_sleep", {"symbols": [], "coords": [], "settings": {}, "seconds": 0.3, "scratch": True}, 1)
    assert job.tmpdir and os.path.isdir(job.tmpdir)
    _wait(job)
    assert job.status == "done"
    assert _gone(job.tmpdir)


def test_job_scratch_removed_after_cancel():
    jm = JobManager(lambda job, out: out)
    job = jm.start("_sleep", {"symbols": [], "coords": [], "settings": {}, "seconds": 30, "scratch": True}, 1)
    t0 = time.time()
    while not os.path.exists(os.path.join(job.tmpdir, "scratch.bin")) and time.time() - t0 < 30:
        time.sleep(0.05)
    assert os.path.exists(os.path.join(job.tmpdir, "scratch.bin"))
    jm.cancel(job.id)
    assert job.status == "cancelled"
    assert _gone(job.tmpdir)


# ------------------------------------------------ UTF-8 mode of the workers

def test_prepare_worker_env_sets_utf8_on_windows(monkeypatch):
    import sys
    import types
    from quantumchem_tus import jobs
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    fake = types.SimpleNamespace(platform="win32", flags=types.SimpleNamespace(utf8_mode=0))
    monkeypatch.setattr(jobs, "sys", fake)
    jobs._prepare_worker_env()
    assert os.environ.get("PYTHONUTF8") == "1"
    monkeypatch.delenv("PYTHONUTF8", raising=False)
    monkeypatch.setattr(jobs, "sys", types.SimpleNamespace(platform="darwin", flags=sys.flags))
    jobs._prepare_worker_env()
    assert "PYTHONUTF8" not in os.environ


@pytest.mark.slow
def test_modiagram_worker_in_utf8_mode_under_shift_jis_locale(monkeypatch):
    """CrystOD writes its HTML with the default encoding: under a Shift_JIS (cp932-like)
    locale that fails ('\\u2022' cannot be encoded) unless the worker runs in UTF-8 mode,
    which the app gives it on Windows (spec "X utf8" / PYTHONUTF8)."""
    import locale
    import sys
    from conftest import prepare, settings
    if sys.platform != "win32":
        try:
            locale.setlocale(locale.LC_CTYPE, "ja_JP.SJIS")
        except locale.Error:
            pytest.skip("ja_JP.SJIS locale not available")
        finally:
            locale.setlocale(locale.LC_CTYPE, "")
        monkeypatch.setenv("LC_ALL", "ja_JP.SJIS")
    monkeypatch.setenv("PYTHONUTF8", "1")
    symbols, W, pg, sym = prepare("H2O")
    jm = JobManager(lambda job, out: out)
    job = jm.start("modiagram", {"symbols": symbols, "coords": W, "settings": settings(basis="sto-3g"),
                                 "sym": sym, "tolerance": 0.1, "left": "", "right": ""}, 1)
    _wait(job, timeout=240)
    assert job.status == "done", job.error
    assert job.result["modiagram"]["html"].lstrip().lower().startswith("<!doctype html")
