"""User settings that survive a restart (for now: the results folder).

The file is UTF-8 JSON, ``{"version": 1, "workspace": "/path/to/folder"}``.
Location: ``$ORBITUS_SETTINGS`` (a file path; tests and the self-test) if set,
otherwise

- macOS:   ``~/Library/Application Support/OrbiTUS/settings.json``
- Windows: ``%LOCALAPPDATA%\\OrbiTUS\\settings.json``
- others:  ``$XDG_CONFIG_HOME/orbitus/settings.json`` (default ``~/.config``)

A missing or unreadable file means "no settings"; it never stops the app.
Saving writes a temporary file next to it and moves it into place
(``os.replace``), so a crash cannot leave half a file.

Which results folder is used (``resolve_workspace``):

1. ``--workspace`` / ``$ORBITUS_WORKSPACE``: an override for this run; the
   setting is "locked" and cannot be changed from the page;
2. the folder saved in the settings file, if it can be used (created and
   written to); otherwise the default for this run, with a warning, and the
   file is left as it is;
3. the default ``~/OrbiTUS``.
"""

from __future__ import annotations

import json
import ntpath
import os
import sys
import tempfile

ENV_SETTINGS = "ORBITUS_SETTINGS"
ENV_WORKSPACE = "ORBITUS_WORKSPACE"
APP_DIR = "OrbiTUS"
FILE_NAME = "settings.json"
VERSION = 1


class WorkspaceError(ValueError):
    """A folder that cannot be used as the results folder (Japanese ``message``)."""

    def __init__(self, code, message, detail=""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail


# ------------------------------------------------------------------ paths

def settings_path(platform=None, environ=None):
    """Absolute path of the settings file (the file need not exist)."""
    env = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    explicit = (env.get(ENV_SETTINGS) or "").strip()
    if explicit:
        return os.path.abspath(os.path.expanduser(explicit))
    home = os.path.expanduser("~")
    if platform == "darwin":
        return os.path.join(home, "Library", "Application Support", APP_DIR, FILE_NAME)
    if platform == "win32":
        base = (env.get("LOCALAPPDATA") or "").strip() or os.path.join(home, "AppData", "Local")
        return os.path.join(base, APP_DIR, FILE_NAME)
    base = (env.get("XDG_CONFIG_HOME") or "").strip() or os.path.join(home, ".config")
    return os.path.join(base, "orbitus", FILE_NAME)


def default_workspace():
    """The default results folder, ``~/OrbiTUS`` (independent of any override)."""
    return os.path.join(os.path.expanduser("~"), APP_DIR)


# ------------------------------------------------------------- read/write

def load(path=None):
    """The settings as a dict; ``{}`` when the file is missing or not valid JSON."""
    path = path or settings_path()
    try:
        # utf-8-sig: tolerate a BOM written by an editor (Notepad, PowerShell 5)
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(data, path=None):
    """Write the settings atomically (temporary file + os.replace). Raises OSError."""
    path = path or settings_path()
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    data = dict(data)
    data["version"] = VERSION
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def saved_workspace(data):
    """The folder stored in the settings dict, or None."""
    ws = data.get("workspace") if isinstance(data, dict) else None
    return ws if isinstance(ws, str) and ws.strip() else None


# ------------------------------------------------------------- validation

def _is_absolute(path, windows):
    if windows:
        # "C:foo" and "\foo" are relative to a drive / the current drive: not accepted
        drive, rest = ntpath.splitdrive(path)
        return bool(drive) and rest[:1] in ("\\", "/")
    return os.path.isabs(path)


def _reason(exc):
    if isinstance(exc, OSError) and exc.strerror:
        return exc.strerror
    return str(exc)


def check_writable(folder):
    """Create and remove a temporary file in ``folder`` (raises OSError)."""
    fd, tmp = tempfile.mkstemp(prefix=".orbitus-write-test-", dir=folder)
    os.close(fd)
    os.remove(tmp)


def validate_folder(path, windows=None):
    """Check a folder for the results; create it. Returns the absolute path.

    Raises WorkspaceError (code ``bad_path``, ``not_a_folder``,
    ``cannot_create`` or ``not_writable``) with a Japanese message.
    """
    if windows is None:
        windows = sys.platform == "win32"
    if not isinstance(path, str) or not path.strip():
        raise WorkspaceError("bad_path", "保存先のフォルダを入力してください．")
    p = path.strip()
    if len(p) >= 2 and p[0] == p[-1] == '"':      # Windows「パスのコピー」adds quotes
        p = p[1:-1].strip()
    if "\x00" in p:
        raise WorkspaceError("bad_path", "フォルダの名前に使えない文字が入っています．")
    p = os.path.expanduser(p)
    if not _is_absolute(p, windows):
        example = "C:\\Users\\名前\\OrbiTUS" if windows else "/Users/名前/OrbiTUS"
        raise WorkspaceError("bad_path",
                             f"「{path.strip()}」はフォルダの場所の全体（絶対パス）ではありません．"
                             f"{example} のように，最初から書いてください．")
    p = os.path.normpath(os.path.abspath(p))
    if os.path.exists(p) and not os.path.isdir(p):
        raise WorkspaceError("not_a_folder", f"{p} はフォルダではなくファイルです．フォルダを指定してください．")
    try:
        os.makedirs(p, exist_ok=True)
    except OSError as exc:
        raise WorkspaceError("cannot_create", f"フォルダ {p} を作れません（{_reason(exc)}）．",
                             f"{type(exc).__name__}: {exc}")
    if not os.path.isdir(p):
        raise WorkspaceError("cannot_create", f"フォルダ {p} を作れません．")
    try:
        check_writable(p)
    except OSError as exc:
        raise WorkspaceError("not_writable", f"フォルダ {p} に書き込めません（{_reason(exc)}）．",
                             f"{type(exc).__name__}: {exc}")
    return p


def same_path(a, b):
    if not a or not b:
        return False
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


# ------------------------------------------------------------- resolution

def resolve_workspace(explicit=None, path=None, environ=None):
    """Decide the results folder at start-up.

    Returns a dict: ``root``, ``source`` ("override" | "settings" | "default"),
    ``locked`` (bool), ``warning`` (Japanese text or None), ``saved`` (the folder
    in the settings file, or None).
    """
    env = os.environ if environ is None else environ
    data = load(path)
    saved = saved_workspace(data)
    override = explicit or (env.get(ENV_WORKSPACE) or "").strip() or None
    if override:
        root = os.path.abspath(os.path.expanduser(override))
        return {"root": root, "source": "override", "locked": True, "warning": None, "saved": saved}
    default = default_workspace()
    if saved:
        try:
            root = validate_folder(saved)
            return {"root": root, "source": "settings", "locked": False, "warning": None, "saved": saved}
        except WorkspaceError as e:
            warning = f"保存先 {saved} が使えないため，既定の {default} に保存します．{e.message}"
            return {"root": default, "source": "default", "locked": False, "warning": warning, "saved": saved}
    return {"root": default, "source": "default", "locked": False, "warning": None, "saved": None}
