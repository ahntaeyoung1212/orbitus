#!/usr/bin/env bash
# Build a distributable disk image from an already built and signed
# QuantumChem-TUS.app (packaging/build_macos.sh makes the app; this script
# never modifies it).
#
#   packaging/build_dmg.sh
#
# Environment:
#   QCTUS_DISTPATH     folder holding QuantumChem-TUS.app and receiving the
#                      .dmg (default: <repo>/dist)
#   QCTUS_DMG_FORMAT   hdiutil image format (default: ULMO = lzma, readable on
#                      macOS 10.15+; the app itself needs macOS 12.3).
#                      Measured on 0.2.0 (206 MB app, M3 Ultra):
#                        UDZO zlib-9  96.8 MB  20 s
#                        ULFO lzfse   96.0 MB  12 s
#                        ULMO lzma    80.7 MB  38 s
#
# Output: <dist>/QuantumChem-TUS-<version>-macOS-arm64.dmg and .dmg.sha256
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="${QCTUS_DISTPATH:-$ROOT/dist}"
APP="$DIST/QuantumChem-TUS.app"
FORMAT="${QCTUS_DMG_FORMAT:-ULMO}"
README_SRC="$ROOT/packaging/dmg/はじめにお読みください.txt"

# Version from pyproject.toml ([project] version = "x.y.z").
VERSION="$(sed -nE 's/^version[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' "$ROOT/pyproject.toml" | head -n 1)"
if [[ -z "$VERSION" ]]; then
    echo "error: could not read version from $ROOT/pyproject.toml" >&2
    exit 1
fi

if [[ ! -d "$APP" ]]; then
    echo "error: $APP not found; build it first (packaging/build_macos.sh)" >&2
    exit 1
fi
if [[ ! -f "$README_SRC" ]]; then
    echo "error: $README_SRC not found" >&2
    exit 1
fi
echo "==> codesign --verify --deep --strict $APP"
if ! codesign --verify --deep --strict "$APP"; then
    echo "error: the app's signature does not verify; refusing to package it" >&2
    exit 1
fi
APP_VERSION="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$APP/Contents/Info.plist" 2>/dev/null || true)"
if [[ -n "$APP_VERSION" && "$APP_VERSION" != "$VERSION" ]]; then
    echo "warning: app reports version $APP_VERSION but pyproject.toml says $VERSION" >&2
fi

DMG="$DIST/QuantumChem-TUS-$VERSION-macOS-arm64.dmg"
VOLNAME="QuantumChem-TUS $VERSION"

STAGE_PARENT="$(mktemp -d "${TMPDIR:-/tmp}/qctus-dmg.XXXXXX")"
cleanup() { rm -rf "$STAGE_PARENT"; }
trap cleanup EXIT
STAGE="$STAGE_PARENT/$VOLNAME"
mkdir -p "$STAGE"

echo "==> staging in $STAGE"
ditto "$APP" "$STAGE/QuantumChem-TUS.app"
ln -s /Applications "$STAGE/Applications"
cp "$README_SRC" "$STAGE/"
codesign --verify --deep --strict "$STAGE/QuantumChem-TUS.app"

echo "==> hdiutil create ($FORMAT) -> $DMG"
FORMAT_ARGS=(-format "$FORMAT")
if [[ "$FORMAT" == "UDZO" ]]; then
    FORMAT_ARGS+=(-imagekey zlib-level=9)
fi
rm -f "$DMG" "$DMG.sha256"
START=$SECONDS
hdiutil create -quiet -volname "$VOLNAME" -srcfolder "$STAGE" -fs HFS+ \
    "${FORMAT_ARGS[@]}" -ov "$DMG"
echo "    created in $((SECONDS - START)) s"

echo "==> hdiutil verify"
hdiutil verify -quiet "$DMG"

SIZE_BYTES="$(stat -f %z "$DMG")"
(cd "$DIST" && shasum -a 256 "$(basename "$DMG")" > "$(basename "$DMG").sha256")
echo "==> done"
echo "    image : $DMG"
echo "    size  : $SIZE_BYTES bytes ($(awk -v b="$SIZE_BYTES" 'BEGIN{printf "%.1f", b/1e6}') MB)"
echo "    sha256: $(cut -d' ' -f1 "$DMG.sha256")"
