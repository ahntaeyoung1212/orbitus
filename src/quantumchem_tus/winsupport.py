"""Windows-only start-up checks (imported by __main__ only when sys.platform == "win32").

1. WebView2: pywebview's WinForms backend falls back to the old MSHTML (Internet
   Explorer) control when it cannot find the Edge WebView2 runtime, and that
   control cannot run this page (ES modules, WebGL 2). We look for the runtime
   ourselves, the way Microsoft documents it, and stop with a clear message.
2. .NET Framework: pythonnet (used by pywebview) needs 4.7.2 or later.
3. Window size: WinForms does not keep a new window inside the screen, and many
   student laptops have 1366x768 or 1920x1080 at 150 % (1280x720 logical).

The registry and screen readers are parameters so that the logic is testable
on any platform.
"""

from __future__ import annotations

import sys

# https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution#detect-if-a-webview2-runtime-is-already-installed
WEBVIEW2_RUNTIME_GUID = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
# Beta / Dev / Canary channels of Edge also provide WebView2 (pywebview accepts them too).
WEBVIEW2_PREVIEW_GUIDS = (
    "{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}",
    "{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}",
    "{65C35B14-6C1D-4122-AC46-7148CC9D6497}",
)
WEBVIEW2_MIN_VERSION = (86, 0, 622, 0)      # the minimum pywebview 6 accepts
WEBVIEW2_DOWNLOAD_URL = "https://developer.microsoft.com/microsoft-edge/webview2/"
NETFX_MIN_RELEASE = 461808                  # .NET Framework 4.7.2 (pythonnet 3)
NETFX_DOWNLOAD_URL = "https://dotnet.microsoft.com/download/dotnet-framework"

HKLM = "HKEY_LOCAL_MACHINE"
HKCU = "HKEY_CURRENT_USER"


def _version_tuple(text):
    try:
        parts = tuple(int(p) for p in str(text).strip().split("."))
    except ValueError:
        return None
    return parts if parts and any(parts) else None     # "0.0.0.0" = not installed


def _winreg_reader(hive, path, name):
    import winreg
    try:
        with winreg.OpenKey(getattr(winreg, hive), path) as key:
            value, _ = winreg.QueryValueEx(key, name)
            return value
    except OSError:
        return None


def webview2_version(read=None):
    """The installed WebView2 runtime version as a string, or None."""
    read = read or _winreg_reader
    best = None
    for guid in (WEBVIEW2_RUNTIME_GUID,) + WEBVIEW2_PREVIEW_GUIDS:
        for hive, path in (
            (HKLM, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),   # per-machine, 64-bit Windows
            (HKLM, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),               # per-machine, 32-bit Windows
            (HKCU, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}"),               # per-user
        ):
            v = _version_tuple(read(hive, path, "pv"))
            if v and v >= WEBVIEW2_MIN_VERSION and (best is None or v > best):
                best = v
    return ".".join(str(p) for p in best) if best else None


def netfx_release(read=None):
    read = read or _winreg_reader
    v = read(HKLM, r"SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full", "Release")
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def missing_runtime(read=None):
    """None if the window can be shown, else (message, url) in Japanese."""
    rel = netfx_release(read)
    # an unreadable value does not block the start (pywebview would then report the problem)
    if rel is not None and rel < NETFX_MIN_RELEASE:
        return ("QuantumChem-TUS の画面を表示するには .NET Framework 4.7.2 以降が必要です．\n"
                "Windows Update を実行するか，Microsoft のサイトから .NET Framework 4.8 を"
                "インストールしてから，もう一度起動してください．", NETFX_DOWNLOAD_URL)
    if webview2_version(read) is None:
        return ("QuantumChem-TUS の画面を表示するには「Microsoft Edge WebView2 ランタイム」が必要ですが，"
                "このパソコンには見つかりませんでした．\n"
                "Microsoft のサイトから「Evergreen ブートストラップ」をダウンロードしてインストールし，"
                "もう一度起動してください．\n\n"
                "「はい」を押すとダウンロードのページを開きます．", WEBVIEW2_DOWNLOAD_URL)
    return None


def show_missing_runtime(message, url):
    """Native message box (no WebView needed). Opens the URL on "Yes"."""
    import ctypes
    MB_YESNO, MB_ICONWARNING, IDYES = 0x04, 0x30, 6
    try:
        answer = ctypes.windll.user32.MessageBoxW(None, f"{message}\n\n{url}", "QuantumChem-TUS",
                                                  MB_YESNO | MB_ICONWARNING)
    except Exception:
        return
    if answer == IDYES:
        try:
            import os
            os.startfile(url)  # type: ignore[attr-defined]
        except Exception:
            pass


# ------------------------------------------------------------ window size

def fit_window(size, min_size, work_area, margin=(24, 48)):
    """Shrink (width, height) and min_size so that the window fits work_area
    (logical pixels); never grows anything."""
    if not work_area or work_area[0] <= 0 or work_area[1] <= 0:
        return tuple(size), tuple(min_size)
    max_w = max(640, int(work_area[0]) - margin[0])
    max_h = max(480, int(work_area[1]) - margin[1])
    w, h = min(size[0], max_w), min(size[1], max_h)
    return (w, h), (min(min_size[0], w), min(min_size[1], h))


def work_area_logical():
    """Work area of the primary monitor in logical (96 dpi) pixels, or None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        rect = wintypes.RECT()
        if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):   # SPI_GETWORKAREA
            return None
        w, h = rect.right - rect.left, rect.bottom - rect.top
        # A DPI-aware process gets physical pixels; scale them back to logical ones.
        if user32.IsProcessDPIAware():
            try:
                dpi = user32.GetDpiForSystem()
            except AttributeError:
                hdc = user32.GetDC(None)
                dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)   # LOGPIXELSX
                user32.ReleaseDC(None, hdc)
            if dpi and dpi > 96:
                w, h = int(w * 96 / dpi), int(h * 96 / dpi)
        return (w, h)
    except Exception:
        return None


def storage_path():
    """A fixed WebView2 profile folder (private mode stays on), instead of a new
    %TEMP% folder on every start that pywebview never removes."""
    import os
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "QuantumChem-TUS", "WebView2")
