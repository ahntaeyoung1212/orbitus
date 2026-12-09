# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for QuantumChem-TUS (onedir; .app bundle on macOS).

Build with packaging/build_macos.sh (macOS) or packaging/build_windows.ps1 (Windows x64,
result dist\\QuantumChem-TUS\\QuantumChem-TUS.exe; the Windows branch below was written from
the win_amd64 wheels' file lists and has not been run on Windows yet).

What is collected and why was established with a freezing probe (PySCF RHF/B3LYP/
UHF, gradient, Hessian + thermo.harmonic_analysis, eval_gto, geomeTRIC via
pyscf.geomopt, CrystOD get_symmetry / point_group_table / PyscfDiagram.write_html,
multiprocessing "spawn" + terminate, pywebview + 3Dmol.js/WebGL) on macOS 15.6 arm64,
PyInstaller 6.22.3 + pyinstaller-hooks-contrib 2026.10, 2026-12-06:
  REQUIRED (the probe fails without it)
    - pyscf dylibs (pyscf/lib/*.dylib + lib/deps/lib/libcint, libxc, libxcfun):
      "OSError: Library libnp_helper not found" on the first PySCF call.
    - pyscf data (gto/basis/*.dat, bse_meta.json, geomopt/log.ini, ...):
      "FileNotFoundError: .../pyscf/gto/basis/bse_meta.json".
    - pymatgen data (core/periodic_table.json.gz, ...):
      FileNotFoundError on the first Molecule(...).
    - pymatgen.io.xyz: pymatgen.io.registry imports file readers by name, so
      Molecule.from_file(*.xyz) (used by CrystOD's PyscfDiagram) raised
      "ModuleNotFoundError: No module named 'pymatgen.io.xyz'". It imports pandas,
      so pandas cannot be excluded.
  DEFENSIVE (not needed by the probe; cheap, about 9 MB, kept because the app calls
  more of CrystOD and PySCF than the probe does)
    - all pyscf / crystod submodules (CrystOD resolves its domain modules lazily,
      PEP 562), crystod/geometric/phonopy/spgrep data files, libsymspg from spglib.
  EXCLUDED (the probe passes with these excluded; nothing on the probed paths
  imports them): tkinter, matplotlib, plotly, IPython, PIL, lxml, pytest/_pytest/py,
  pygments, setuptools/pkg_resources, Qt bindings. If a new feature imports one of
  them (e.g. pymatgen.io.gaussian imports matplotlib), remove it from EXCLUDES.
"""
import os
import re
import sys

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
    copy_metadata,
)

SPEC_DIR = os.path.dirname(os.path.abspath(SPEC))  # noqa: F821 (SPEC is defined by PyInstaller)
ROOT = os.path.dirname(SPEC_DIR)
SRC = os.path.join(ROOT, "src")
PKG = os.path.join(SRC, "quantumchem_tus")

APP_NAME = "QuantumChem-TUS"
BUNDLE_ID = "jp.ac.tus.mochizuki.quantumchem-tus"
# Set to True only once the app handles "open file" events itself: pywebview 6.2
# does not forward application:openFile: to Python, so registering .xyz would
# let Finder offer the app for .xyz files without the file ever arriving.
REGISTER_XYZ_DOCUMENT_TYPE = False


def read_version():
    # Read __version__ without importing the package (keeps the build light).
    with open(os.path.join(PKG, "__init__.py"), encoding="utf-8") as f:
        m = re.search(r'^__version__\s*=\s*["\']([^"\']+)["\']', f.read(), re.M)
    if not m:
        raise SystemExit("quantumchem_tus.__version__ not found")
    return m.group(1)


VERSION = read_version()

DATA_EXCLUDES = ["**/tests/**", "**/test/**", "**/*.h", "**/include/**", "**/cmake/**",
                 "**/pkgconfig/**", "**/*.pyi", "**/*.c", "**/*.pyx", "**/__pycache__/**"]

datas = [
    (os.path.join(PKG, "web"), "quantumchem_tus/web"),
    (os.path.join(PKG, "data"), "quantumchem_tus/data"),
]
binaries = []
hiddenimports = collect_submodules("quantumchem_tus")

# --- PySCF: ctypes libraries (kept in pyscf/lib, pyscf/lib/deps/lib because they
#     reference each other via @loader_path / the same folder) + basis sets + log.ini.
binaries += collect_dynamic_libs("pyscf")
datas += collect_data_files("pyscf", excludes=DATA_EXCLUDES)
hiddenimports += collect_submodules("pyscf", filter=lambda n: ".test" not in n)

# --- geomeTRIC (the log.ini that pyscf.geomopt passes in lives in pyscf/geomopt)
datas += collect_data_files("geometric", excludes=DATA_EXCLUDES)

# --- CrystOD (CIR_data.txt.gz, magnetic_unified.txt, vesta_element_rgb.json;
#     the 9 MB of examples are documentation only)
datas += collect_data_files("crystod", excludes=DATA_EXCLUDES + ["examples/**"])
hiddenimports += collect_submodules("crystod", filter=lambda n: not n.startswith("crystod.cli"))

# --- pymatgen (pymatgen-core): data files; readers imported by name via
#     pymatgen.io.registry (xyz is required; cif/vasp for crystal files).
datas += collect_data_files("pymatgen", excludes=DATA_EXCLUDES + ["analysis/chemenv/**", "util/structures/**"])
hiddenimports += ["pymatgen.io.xyz", "pymatgen.io.cif", "pymatgen.io.vasp"]

# --- symmetry stack
datas += collect_data_files("phonopy", excludes=DATA_EXCLUDES)
datas += collect_data_files("spgrep", excludes=DATA_EXCLUDES)
binaries += collect_dynamic_libs("spglib")

# --- distribution metadata: server._versions() calls importlib.metadata.version()
for dist in ("pyscf", "CrystOD", "geometric", "numpy", "scipy", "pywebview"):
    datas += copy_metadata(dist)

EXCLUDES = [
    "tkinter", "_tkinter", "matplotlib", "plotly", "IPython", "notebook", "jupyter",
    "PIL", "lxml", "pytest", "_pytest", "py", "pygments", "setuptools", "pkg_resources",
    "PyQt5", "PyQt6", "PySide2", "PySide6",
]

if sys.platform == "darwin":
    ICON = os.path.join(SPEC_DIR, "icon.icns")
    TARGET_ARCH = "arm64"          # the wheels in .venv are arm64-only (pyscf 2.15.0)
elif sys.platform == "win32":
    # Written from the file lists of the win_amd64 / py3-none-any wheels of the pinned
    # versions (packaging/requirements-windows.txt), 2026-12-09; not yet built on Windows.
    #  - pyscf 2.15.0 win_amd64: every DLL sits flat in pyscf/lib (libcint, libcgto, ...,
    #    libxc, libxcfun, libopenblas and the MinGW runtime libgomp-1, libgfortran-5,
    #    libgcc_s_seh-1, libquadmath-0, libstdc++-6, libwinpthread-1). pyscf.lib.misc
    #    loads them from that folder with numpy.ctypeslib, so they must stay together
    #    in pyscf/lib: collect_dynamic_libs("pyscf") above does that (destination keeps
    #    the package-relative folder).
    #  - pywebview 6.2.1: webview/lib/Microsoft.Web.WebView2.{Core,WinForms}.dll,
    #    WebBrowserInterop.x64.dll, runtimes/win-x64/native/WebView2Loader.dll; collected
    #    by pywebview's own hook (webview/__pyinstaller/hook-webview.py), repeated here.
    #  - pythonnet 3.2.1: clr.py + pythonnet/runtime/Python.Runtime.dll (+ deps.json);
    #    clr_loader 0.3.1: clr_loader/ffi/dlls/amd64/ClrLoader.dll, loaded through cffi.
    #  - spglib 2.8.0 is a delvewheel wheel: spglib.libs/msvcp140-<hash>.dll next to the
    #    package, added to the DLL path by spglib/__init__.py; numpy/scipy/pandas hooks
    #    collect their own .libs folders, the others are collected here.
    from PyInstaller.utils.hooks import collect_delvewheel_libs_directory
    ICON = os.path.join(SPEC_DIR, "icon.ico")
    TARGET_ARCH = None
    hiddenimports += ["clr", "pythonnet", "clr_loader", "clr_loader.ffi", "_cffi_backend",
                      "webview.platforms.winforms", "webview.platforms.edgechromium",
                      "webview.platforms.win32", "quantumchem_tus.winsupport"]
    binaries += collect_dynamic_libs("webview")
    datas += collect_data_files("webview", subdir="lib")
    binaries += collect_dynamic_libs("clr_loader")
    datas += collect_data_files("pythonnet", includes=["runtime/*.json"])
    binaries += collect_dynamic_libs("pythonnet")
    for _pkg in ("spglib", "h5py", "moyopy", "phonors", "orjson", "hsnf", "spgrep"):
        try:
            datas, binaries = collect_delvewheel_libs_directory(_pkg, datas=datas, binaries=binaries)
        except Exception as exc:   # package without a .libs folder or not installed
            print(f"spec: no delvewheel folder for {_pkg}: {exc}")
    for dist in ("pythonnet", "clr_loader"):
        datas += copy_metadata(dist)
else:
    ICON = None
    TARGET_ARCH = None

a = Analysis(  # noqa: F821
    [os.path.join(SPEC_DIR, "launcher.py")],
    pathex=[SRC],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=EXCLUDES,
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

EXE_OPTIONS = []
VERSION_INFO = None
if sys.platform == "win32":
    # Python UTF-8 mode in the app and in its worker processes (same exe): libraries
    # such as CrystOD (mo_diagram.render_diagram_page) write files with the locale's
    # default encoding, which is cp932 on Japanese Windows; the app reads them as UTF-8,
    # and characters such as "—" or "•" cannot be written in cp932 at all.
    EXE_OPTIONS = [("X utf8", None, "OPTION")]

    from PyInstaller.utils.win32 import versioninfo as vi
    _nums = [int(n) for n in re.findall(r"\d+", VERSION)[:4]]
    _nums += [0] * (4 - len(_nums))
    VERSION_INFO = vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(filevers=tuple(_nums), prodvers=tuple(_nums), mask=0x3F, flags=0x0,
                             OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
        kids=[
            vi.StringFileInfo([vi.StringTable("041104B0", [      # Japanese, Unicode
                vi.StringStruct("CompanyName", "Mochizuki Laboratory, Tokyo University of Science"),
                vi.StringStruct("FileDescription", APP_NAME),
                vi.StringStruct("FileVersion", VERSION),
                vi.StringStruct("InternalName", APP_NAME),
                vi.StringStruct("LegalCopyright", "MIT License, Mochizuki Laboratory, Tokyo University of Science"),
                vi.StringStruct("OriginalFilename", f"{APP_NAME}.exe"),
                vi.StringStruct("ProductName", APP_NAME),
                vi.StringStruct("ProductVersion", VERSION),
            ])]),
            vi.VarFileInfo([vi.VarStruct("Translation", [0x0411, 1200])]),
        ],
    )

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    EXE_OPTIONS,
    exclude_binaries=True,
    name=APP_NAME,
    console=False,               # never show a terminal
    debug=False,
    strip=False,
    upx=False,                   # UPX breaks code signatures on macOS; not worth it on Windows either
    target_arch=TARGET_ARCH,
    codesign_identity=None,      # None = ad-hoc on macOS; Developer ID signing is done after the build
    entitlements_file=None,
    icon=ICON,
    version=VERSION_INFO,        # Windows only (None elsewhere)
)

coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=APP_NAME,
)

if sys.platform == "darwin":
    info_plist = {
        "CFBundleName": APP_NAME,
        "CFBundleDisplayName": APP_NAME,
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "NSHighResolutionCapable": True,
        # = highest minos of the bundled Mach-O files (scipy 1.18.1 macosx_12_0_arm64 wheel:
        # its .so files and libgfortran/libquadmath are built for 12.3); build_macos.sh checks.
        "LSMinimumSystemVersion": "12.3",
        "LSApplicationCategoryType": "public.app-category.education",
        "NSHumanReadableCopyright": "Mochizuki Laboratory, Tokyo University of Science",
    }
    if REGISTER_XYZ_DOCUMENT_TYPE:
        info_plist["CFBundleDocumentTypes"] = [{
            "CFBundleTypeName": "XYZ molecular structure",
            "CFBundleTypeRole": "Viewer",
            "LSHandlerRank": "Alternate",
            "LSItemContentTypes": ["jp.ac.tus.mochizuki.xyz"],
        }]
        info_plist["UTImportedTypeDeclarations"] = [{
            "UTTypeIdentifier": "jp.ac.tus.mochizuki.xyz",
            "UTTypeDescription": "XYZ molecular structure",
            "UTTypeConformsTo": ["public.plain-text"],
            "UTTypeTagSpecification": {"public.filename-extension": ["xyz"]},
        }]
    app = BUNDLE(  # noqa: F821
        coll,
        name=f"{APP_NAME}.app",
        icon=ICON,
        bundle_identifier=BUNDLE_ID,
        version=VERSION,
        info_plist=info_plist,
    )
elif sys.platform == "win32":
    # onedir folder dist\QuantumChem-TUS\QuantumChem-TUS.exe (+ _internal\); the
    # installer (packaging/windows/installer.iss) and the zip are made from this folder
    # by packaging/build_windows.ps1. Not code-signed.
    pass
