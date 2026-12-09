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
echo "== code signature"
codesign -dv "$APP" 2>&1 | grep -E '^(Identifier|Format|Signature)='
codesign --verify --deep --strict "$APP" && echo "codesign --verify --deep --strict: OK"
echo
echo "== built $APP in $((end - start)) s"
du -sh "$APP"
