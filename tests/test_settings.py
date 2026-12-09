"""The results-folder setting: settings file, precedence, HTTP routes, folder dialog."""

import json
import os
import sys
import threading
import time

import pytest

from conftest import REAL_DEFAULT_WORKSPACE, Client
from orbitus import server as srv
from orbitus import settings as st_mod

JP = "結果 フォルダ（テスト）"


# ------------------------------------------------------------- the file

@pytest.mark.parametrize("platform, env, parts", [
    ("darwin", {}, ("Library", "Application Support", "OrbiTUS", "settings.json")),
    ("win32", {"LOCALAPPDATA": "LAD"}, None),
    ("linux", {"XDG_CONFIG_HOME": "XDG"}, None),
    ("linux", {}, (".config", "orbitus", "settings.json")),
])
def test_settings_path_per_platform(monkeypatch, tmp_path, platform, env, parts):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    environ = {k: str(tmp_path / v) for k, v in env.items()}
    monkeypatch.setattr(sys, "platform", platform)
    got = st_mod.settings_path(environ=environ)
    if platform == "win32":
        assert got == os.path.join(str(tmp_path / "LAD"), "OrbiTUS", "settings.json")
    elif env:
        assert got == os.path.join(str(tmp_path / "XDG"), "orbitus", "settings.json")
    else:
        assert got == os.path.join(str(home), *parts)


def test_settings_path_windows_without_localappdata(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    got = st_mod.settings_path(platform="win32", environ={})
    assert got == os.path.join(str(tmp_path), "AppData", "Local", "OrbiTUS", "settings.json")


def test_settings_path_env_wins(tmp_path):
    p = tmp_path / "x" / "my settings.json"
    assert st_mod.settings_path(platform="darwin", environ={"ORBITUS_SETTINGS": str(p)}) == str(p)
    # the autouse fixture: never the real file
    assert st_mod.settings_path() == os.environ["ORBITUS_SETTINGS"]
    assert "Application Support" not in st_mod.settings_path()


def test_default_workspace_is_home_orbitus():
    assert REAL_DEFAULT_WORKSPACE() == os.path.join(os.path.expanduser("~"), "OrbiTUS")


def test_missing_and_corrupt_file(tmp_path):
    p = tmp_path / "s.json"
    assert st_mod.load(str(p)) == {}
    for content in (b"{not json", b"[1, 2]", b"\xff\xfe\x00garbage", b""):
        p.write_bytes(content)
        assert st_mod.load(str(p)) == {}
    p.write_bytes('\ufeff{"workspace": "/x/日本語"}'.encode("utf-8"))      # BOM tolerated
    assert st_mod.load(str(p)) == {"workspace": "/x/日本語"}
    # a directory where the file should be
    d = tmp_path / "dir.json"
    d.mkdir()
    assert st_mod.load(str(d)) == {}


def test_save_is_atomic_utf8(tmp_path, monkeypatch):
    p = tmp_path / "new folder" / "settings.json"
    st_mod.save({"workspace": "/Users/名前/結果 フォルダ", "other": 1}, str(p))
    raw = p.read_bytes()
    assert "結果 フォルダ".encode("utf-8") in raw          # ensure_ascii=False
    data = json.loads(raw.decode("utf-8"))
    assert data == {"workspace": "/Users/名前/結果 フォルダ", "other": 1, "version": 1}
    # a failure while writing leaves the old file and no temporary file
    def boom(src, dst):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(st_mod.os, "replace", boom)
    with pytest.raises(OSError):
        st_mod.save({"workspace": "/elsewhere"}, str(p))
    assert p.read_bytes() == raw
    assert sorted(os.listdir(p.parent)) == ["settings.json"]


# ------------------------------------------------------------ validation

def test_validate_folder(tmp_path):
    target = tmp_path / "a b" / JP
    got = st_mod.validate_folder(str(target))
    assert got == str(target) and target.is_dir() and os.listdir(target) == []
    assert st_mod.validate_folder(f'"{target}"') == str(target)          # Windows "copy as path"
    f = tmp_path / "file.txt"
    f.write_text("x")
    with pytest.raises(st_mod.WorkspaceError) as e:
        st_mod.validate_folder(str(f))
    assert e.value.code == "not_a_folder" and "ファイル" in e.value.message
    with pytest.raises(st_mod.WorkspaceError) as e:
        st_mod.validate_folder(str(f / "sub"))
    assert e.value.code == "cannot_create" and "作れません" in e.value.message
    for bad in ("relative/folder", "", "   "):
        with pytest.raises(st_mod.WorkspaceError) as e:
            st_mod.validate_folder(bad)
        assert e.value.code == "bad_path"


def test_validate_folder_expands_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert st_mod.validate_folder(os.path.join("~", "res")) == str(tmp_path / "res")


def test_windows_absolute_rule():
    assert st_mod._is_absolute("C:\\Users\\名前\\結果 フォルダ", True)
    assert st_mod._is_absolute("C:/Users/x", True)
    assert st_mod._is_absolute("\\\\server\\share\\x", True)
    assert not st_mod._is_absolute("C:foo", True)
    assert not st_mod._is_absolute("\\foo", True)
    assert not st_mod._is_absolute("foo\\bar", True)


@pytest.mark.skipif(sys.platform == "win32" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="needs POSIX permissions and a non-root user")
def test_validate_folder_unwritable_chmod(tmp_path):
    d = tmp_path / "ro"
    d.mkdir()
    os.chmod(d, 0o555)
    try:
        with pytest.raises(st_mod.WorkspaceError) as e:
            st_mod.validate_folder(str(d))
        assert e.value.code == "not_writable" and "書き込めません" in e.value.message
    finally:
        os.chmod(d, 0o755)


# ------------------------------------------------------------ precedence

def test_precedence(tmp_path, monkeypatch, settings_file):
    saved = tmp_path / "saved"
    st_mod.save({"workspace": str(saved)}, str(settings_file))
    over = tmp_path / "override"
    # explicit override > environment > settings > default
    r = st_mod.resolve_workspace(str(over), str(settings_file))
    assert r == {"root": str(over), "source": "override", "locked": True, "warning": None, "saved": str(saved)}
    monkeypatch.setenv("ORBITUS_WORKSPACE", str(tmp_path / "env"))
    r = st_mod.resolve_workspace(None, str(settings_file))
    assert r["root"] == str(tmp_path / "env") and r["locked"]
    monkeypatch.delenv("ORBITUS_WORKSPACE")
    r = st_mod.resolve_workspace(None, str(settings_file))
    assert r["root"] == str(saved) and r["source"] == "settings" and not r["locked"] and saved.is_dir()
    os.remove(settings_file)
    r = st_mod.resolve_workspace(None, str(settings_file))
    assert r["root"] == st_mod.default_workspace() and r["source"] == "default" and r["warning"] is None


def test_unusable_saved_folder_falls_back(tmp_path, settings_file):
    blocker = tmp_path / "usb-stick"
    blocker.write_text("not a folder")
    saved = str(blocker / "OrbiTUS")             # cannot be created
    st_mod.save({"workspace": saved}, str(settings_file))
    before = settings_file.read_bytes()
    r = st_mod.resolve_workspace(None, str(settings_file))
    assert r["root"] == st_mod.default_workspace() and r["source"] == "default"
    assert r["warning"].startswith(f"保存先 {saved} が使えないため，既定の {st_mod.default_workspace()} に保存します．")
    assert settings_file.read_bytes() == before
    # the same through the app: warning in GET /api/settings, file unchanged
    httpd, _ = srv.serve_in_thread(0)
    try:
        c = Client(srv.url_of(httpd).rstrip("/"), httpd.app.token)
        s, r = c.get("/api/settings")
        assert s == 200 and r["warning"] and saved in r["warning"] and r["source"] == "default"
        assert r["workspace"] == st_mod.default_workspace() and r["is_default"]
        assert c.get("/api/meta")[1]["workspace"] == st_mod.default_workspace()
    finally:
        srv.shutdown(httpd)
    assert settings_file.read_bytes() == before


# ------------------------------------------------------------------ HTTP

@pytest.fixture
def app_server(tmp_path, settings_file):
    """A server without an override (folder from the settings file / default)."""
    servers = []

    def start(**kw):
        httpd, _ = srv.serve_in_thread(0, kw.pop("workspace", None))
        c = Client(srv.url_of(httpd).rstrip("/"), httpd.app.token)
        c.httpd = httpd
        servers.append(httpd)
        return c
    yield start
    for h in servers:
        srv.shutdown(h)


def test_get_settings(app_server, settings_file):
    c = app_server()
    s, r = c.get("/api/settings")
    assert s == 200
    assert r == {"workspace": st_mod.default_workspace(), "default": st_mod.default_workspace(), "is_default": True,
                 "locked": False, "source": "default", "settings_file": str(settings_file), "can_pick": False,
                 "warning": None}
    assert c.get("/api/settings", token=False)[0] == 403
    assert c.post("/api/settings/workspace", {"reset": True}, token=False)[0] == 403
    assert c.post("/api/settings/workspace/pick", {}, token=False)[0] == 403


def test_change_persist_and_reset(app_server, tmp_path, settings_file):
    c = app_server()
    target = tmp_path / "space and 日本語" / JP
    s, r = c.post("/api/settings/workspace", {"path": str(target)})
    assert s == 200, r
    assert r["workspace"] == str(target) and r["source"] == "settings" and not r["is_default"]
    assert target.is_dir()
    assert json.loads(settings_file.read_text(encoding="utf-8"))["workspace"] == str(target)
    assert c.get("/api/meta")[1]["workspace"] == str(target)
    # written afterwards: inside the new folder
    c.post("/api/structure", {"example": "H2O"})
    s, p = c.post("/api/export", {"what": "structure_xyz"})
    assert s == 200 and p["path"].startswith(str(target) + os.sep) and os.path.exists(p["path"])
    s, p = c.post("/api/workspace/open", {})
    assert p["path"].startswith(str(target))
    # a second app (a restart) uses the saved folder
    c2 = app_server()
    s, r2 = c2.get("/api/settings")
    assert r2["workspace"] == str(target) and r2["source"] == "settings" and r2["warning"] is None
    # reset: default again, key removed, old files stay
    s, r = c.post("/api/settings/workspace", {"reset": True})
    assert s == 200 and r["is_default"] and r["source"] == "default"
    assert r["workspace"] == st_mod.default_workspace() and os.path.isdir(st_mod.default_workspace())
    assert "workspace" not in json.loads(settings_file.read_text(encoding="utf-8"))
    s, p2 = c.post("/api/export", {"what": "structure_xyz"})
    assert p2["path"].startswith(st_mod.default_workspace() + os.sep)
    # nothing was moved or deleted
    saved_in_target = [os.path.join(dp, f) for dp, _, fs in os.walk(target) for f in fs]
    assert saved_in_target and all(f.endswith("-structure.xyz") for f in saved_in_target)


@pytest.mark.parametrize("body, code", [
    ({"path": "relative/folder"}, "bad_path"),
    ({"path": ""}, "bad_path"),
    ({"path": 5}, "bad_path"),
    ({}, "bad_path"),
])
def test_change_rejected(app_server, settings_file, body, code):
    c = app_server()
    s, r = c.post("/api/settings/workspace", body)
    assert s == 400 and r["error"]["code"] == code and r["error"]["message"]
    assert not settings_file.exists()
    assert c.get("/api/settings")[1]["workspace"] == st_mod.default_workspace()


def test_change_to_a_file_or_unwritable(app_server, tmp_path, settings_file, monkeypatch):
    c = app_server()
    f = tmp_path / "a file.txt"
    f.write_text("x")
    s, r = c.post("/api/settings/workspace", {"path": str(f)})
    assert s == 400 and r["error"]["code"] == "not_a_folder" and str(f) in r["error"]["message"]

    def no_write(folder):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(st_mod, "check_writable", no_write)
    s, r = c.post("/api/settings/workspace", {"path": str(tmp_path / "ro")})
    assert s == 400 and r["error"]["code"] == "not_writable" and "書き込めません" in r["error"]["message"]
    assert not settings_file.exists()
    assert c.get("/api/settings")[1]["workspace"] == st_mod.default_workspace()


def test_change_refused_while_busy(app_server, tmp_path, settings_file):
    c = app_server()
    app = c.httpd.app
    job = app.jobs.start("_sleep", {"seconds": 20}, None)
    try:
        s, r = c.post("/api/settings/workspace", {"path": str(tmp_path / "x")})
        assert s == 409 and r["error"]["code"] == "busy" and "計算中" in r["error"]["message"]
        s, r = c.post("/api/settings/workspace", {"reset": True})
        assert s == 409 and r["error"]["code"] == "busy"
    finally:
        app.jobs.cancel(job.id)
    assert not (tmp_path / "x").exists() and not settings_file.exists()
    s, r = c.post("/api/settings/workspace", {"path": str(tmp_path / "x")})
    assert s == 200


def test_locked_under_override(app_server, tmp_path, settings_file, monkeypatch):
    st_mod.save({"workspace": str(tmp_path / "saved")}, str(settings_file))
    before = settings_file.read_bytes()
    over = tmp_path / "over"
    c = app_server(workspace=str(over))
    s, r = c.get("/api/settings")
    assert r["locked"] and r["source"] == "override" and r["workspace"] == str(over)
    s, r = c.post("/api/settings/workspace", {"path": str(tmp_path / "other")})
    assert s == 409 and r["error"]["code"] == "locked" and "--workspace" in r["error"]["message"]
    s, r = c.post("/api/settings/workspace", {"reset": True})
    assert s == 409
    assert settings_file.read_bytes() == before
    # the environment variable locks too
    monkeypatch.setenv("ORBITUS_WORKSPACE", str(over))
    c2 = app_server()
    assert c2.get("/api/settings")[1]["locked"]


def test_settings_not_saved_leaves_folder(app_server, tmp_path, monkeypatch):
    c = app_server()

    def fail(data, path=None):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(st_mod, "save", fail)
    s, r = c.post("/api/settings/workspace", {"path": str(tmp_path / "x")})
    assert s == 500 and r["error"]["code"] == "settings_not_saved"
    assert c.get("/api/settings")[1]["workspace"] == st_mod.default_workspace()


# ----------------------------------------------------------- pick route

class FakeWindow:
    def __init__(self, result=None, exc=None, wait=None):
        self.result = result
        self.exc = exc
        self.wait = wait            # threading.Event to block on
        self.calls = []
        self.entered = threading.Event()

    def create_file_dialog(self, dialog_type, directory="", **kw):
        self.calls.append((int(dialog_type), directory))
        self.entered.set()
        if self.wait is not None:
            self.wait.wait(10)
        if self.exc:
            raise self.exc
        return self.result


def test_pick_no_window(app_server):
    c = app_server()
    s, r = c.post("/api/settings/workspace/pick", {})
    assert s == 409 and r["error"]["code"] == "no_dialog"


def test_pick_chosen_and_cancelled(app_server, tmp_path):
    c = app_server()
    chosen = str(tmp_path / JP)
    win = FakeWindow(result=(chosen,))
    c.httpd.app.window = win
    assert c.get("/api/settings")[1]["can_pick"] is True
    s, r = c.post("/api/settings/workspace/pick", {})
    assert s == 200 and r == {"path": chosen}
    import webview
    assert win.calls[0][0] == int(webview.FileDialog.FOLDER) == 20
    # the dialog starts in the current folder when it exists, otherwise in the home folder
    assert win.calls[0][1] in (st_mod.default_workspace(), os.path.expanduser("~"))
    # picking does not change the setting
    assert c.get("/api/settings")[1]["workspace"] == st_mod.default_workspace()
    win.result = None
    assert c.post("/api/settings/workspace/pick", {}) == (200, {"path": None})
    win.result = ()
    assert c.post("/api/settings/workspace/pick", {}) == (200, {"path": None})
    win.result = chosen                 # some backends answer a string
    assert c.post("/api/settings/workspace/pick", {}) == (200, {"path": chosen})


def test_pick_exception_is_an_answer(app_server):
    c = app_server()
    c.httpd.app.window = FakeWindow(exc=RuntimeError("no GUI"))
    s, r = c.post("/api/settings/workspace/pick", {})
    assert s == 500 and r["error"]["code"] == "dialog_failed" and "no GUI" in r["error"]["detail"]
    # the server still answers, and the lock was released
    c.httpd.app.window = FakeWindow(result=("/x",))
    assert c.post("/api/settings/workspace/pick", {})[0] == 200


def test_pick_second_while_open(app_server):
    c = app_server()
    release = threading.Event()
    win = FakeWindow(result=("/chosen",), wait=release)
    c.httpd.app.window = win
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("r", c.post("/api/settings/workspace/pick", {})))
    t.start()
    try:
        assert win.entered.wait(5)
        # other requests are answered while the dialog is open (threading server)
        t0 = time.time()
        assert c.get("/api/meta")[0] == 200 and time.time() - t0 < 5
        s, r = c.post("/api/settings/workspace/pick", {})
        assert s == 409 and r["error"]["code"] == "dialog_open"
    finally:
        release.set()
        t.join(10)
    assert out["r"] == (200, {"path": "/chosen"})
