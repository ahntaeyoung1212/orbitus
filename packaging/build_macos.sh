#!/bin/bash
# Build dist/QuantumChem-TUS.app (PyInstaller onedir + .app bundle, arm64, ad-hoc signed).
#
#   packaging/build_macos.sh
#
# Uses the project venv explicitly (.venv/bin/python, arm64, Python 3.12; needs the
# dev extra: pyinstaller). Output locations can be overridden for test builds:
#   QCTUS_WORKPATH=/some/tmp/work QCTUS_DISTPATH=/some/tmp/dist packaging/build_macos.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/bin/python"
SPEC="$ROOT/packaging/quantumchem-tus.spec"
WORKPATH="${QCTUS_WORKPATH:-$ROOT/build/pyinstaller}"
DISTPATH="${QCTUS_DISTPATH:-$ROOT/dist}"
APP="$DISTPATH/QuantumChem-TUS.app"

if [[ ! -x "$PY" ]]; then
  echo "error: $PY not found (create the venv first)" >&2; exit 1
fi
if [[ "$("$PY" -c 'import platform; print(platform.machine())')" != "arm64" ]]; then
  echo "error: $PY is not an arm64 Python" >&2; exit 1
fi
"$PY" -c 'import PyInstaller' 2>/dev/null || {
  echo "error: PyInstaller is missing: uv pip install --python $PY pyinstaller" >&2; exit 1; }
"$PY" -m quantumchem_tus --help >/dev/null || {
  echo "error: '$PY -m quantumchem_tus --help' fails; fix the app before packaging" >&2; exit 1; }

if [[ ! -f "$ROOT/packaging/icon.icns" ]]; then
  "$PY" "$ROOT/packaging/make_icon.py"
fi

start=$(date +%s)
"$PY" -m PyInstaller --noconfirm --clean \
  --workpath "$WORKPATH" --distpath "$DISTPATH" \
  "$SPEC"
end=$(date +%s)

echo
echo "== Mach-O deployment targets (minos) vs LSMinimumSystemVersion"
# Every Mach-O file in the bundle must run on the macOS version the app claims, and must
# contain arm64 (arm64-only or universal). Fails the build otherwise.
"$PY" - "$APP" <<'PYEOF'
import collections, os, plistlib, subprocess, sys
app = sys.argv[1]
with open(os.path.join(app, "Contents", "Info.plist"), "rb") as fh:
    lsmin = plistlib.load(fh).get("LSMinimumSystemVersion")
if not lsmin:
    sys.exit("error: Info.plist has no LSMinimumSystemVersion")
vkey = lambda v: tuple(int(x) for x in v.split("."))
magics = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"}
files = []
for dp, _dn, fn in os.walk(app):
    for f in fn:
        p = os.path.join(dp, f)
        if os.path.islink(p) or not os.path.isfile(p):
            continue
        with open(p, "rb") as fh:
            if fh.read(4) not in magics:
                continue
        files.append(p)
minos, bad_arch, no_version = {}, [], []
for p in files:
    lines = subprocess.run(["otool", "-l", p], capture_output=True, text=True,
                           check=True).stdout.splitlines()
    vers = []
    for i, line in enumerate(lines):
        cmd = line.strip()
        if cmd in ("cmd LC_BUILD_VERSION", "cmd LC_VERSION_MIN_MACOSX"):
            field = "minos" if cmd.endswith("BUILD_VERSION") else "version"
            for nxt in lines[i + 1:i + 6]:
                parts = nxt.split()
                if parts and parts[0] == field:
                    vers.append(parts[1]); break
    if vers:
        minos[p] = max(vers, key=vkey)
    else:
        no_version.append(p)
    archs = subprocess.run(["lipo", "-archs", p], capture_output=True, text=True).stdout.split()
    if "arm64" not in archs:
        bad_arch.append((p, archs))
rel = lambda p: os.path.relpath(p, app)
counts = collections.Counter(minos.values())
print(f"{len(files)} Mach-O files; minos: "
      + ", ".join(f"{v} x{n}" for v, n in sorted(counts.items(), key=lambda kv: vkey(kv[0]))))
top = max(counts, key=vkey) if counts else None
print(f"highest minos {top}; LSMinimumSystemVersion {lsmin}")
fail = False
too_new = sorted((p for p, v in minos.items() if vkey(v) > vkey(lsmin)), key=lambda p: rel(p))
if too_new:
    fail = True
    print(f"error: {len(too_new)} file(s) need a newer macOS than LSMinimumSystemVersion {lsmin}:")
    for p in too_new[:40]:
        print(f"  {minos[p]}  {rel(p)}")
if bad_arch:
    fail = True
    print(f"error: {len(bad_arch)} file(s) without arm64:")
    for p, a in bad_arch[:40]:
        print(f"  {a}  {rel(p)}")
if no_version:
    print(f"note: {len(no_version)} file(s) without a deployment-target load command:")
    for p in no_version[:20]:
        print(f"  {rel(p)}")
if fail:
    sys.exit(1)
print("deployment-target / architecture check: OK")
PYEOF

echo
echo "== code signature"
codesign -dv "$APP" 2>&1 | grep -E '^(Identifier|Format|Signature)='
codesign --verify --deep --strict "$APP" && echo "codesign --verify --deep --strict: OK"
echo
echo "== built $APP in $((end - start)) s"
du -sh "$APP"
