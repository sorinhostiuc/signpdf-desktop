#!/bin/bash
# ============================================================================
# SignPDF — macOS Build Script
# Creates a standalone .app bundle using PyInstaller.
#
# Usage:
#   ./build_macos.sh              # Build unsigned .app
#   ./build_macos.sh --sign       # Build + code sign (requires Apple Developer ID)
#   ./build_macos.sh --dmg        # Build + create DMG
#   ./build_macos.sh --sign --dmg # Build + sign + DMG
#   ./build_macos.sh --notarize   # Build + sign + notarize + DMG
# ============================================================================
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

APP_NAME="SignPDF"
VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)"
BUNDLE_ID="com.signpdf.app"
DIST_DIR="dist"
BUILD_DIR="build"
APP_PATH="$DIST_DIR/$APP_NAME.app"
DMG_PATH="$DIST_DIR/${APP_NAME}-${VERSION}-macOS-$(uname -m).dmg"

# ── Parse arguments ────────────────────────────────────────────────────────
DO_SIGN=false
DO_DMG=false
DO_NOTARIZE=false

# Code signing identity (set your Developer ID here or via environment variable)
SIGN_IDENTITY="${CODESIGN_IDENTITY:-}"
TEAM_ID="${APPLE_TEAM_ID:-}"
APPLE_ID="${APPLE_ID:-}"
APPLE_APP_PASSWORD="${APPLE_APP_PASSWORD:-}"

for arg in "$@"; do
    case $arg in
        --sign) DO_SIGN=true ;;
        --dmg) DO_DMG=true ;;
        --notarize) DO_NOTARIZE=true; DO_SIGN=true; DO_DMG=true ;;
        --identity=*) SIGN_IDENTITY="${arg#*=}" ;;
        --help|-h)
            echo "Usage: $0 [--sign] [--dmg] [--notarize] [--identity=<Developer ID>]"
            echo ""
            echo "Options:"
            echo "  --sign       Code sign the .app bundle (requires Apple Developer ID)"
            echo "  --dmg        Create a DMG disk image for distribution"
            echo "  --notarize   Sign, notarize with Apple, and create DMG"
            echo "  --identity=  Override code signing identity"
            echo ""
            echo "Environment variables:"
            echo "  CODESIGN_IDENTITY    Apple Developer ID Application identity"
            echo "  APPLE_TEAM_ID        Apple Developer Team ID"
            echo "  APPLE_ID             Apple ID email for notarization"
            echo "  APPLE_APP_PASSWORD   App-specific password for notarization"
            exit 0
            ;;
    esac
done

# ── Colors ─────────────────────────────────────────────────────────────────
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

info()  { echo -e "${BLUE}[INFO]${NC} $1"; }
ok()    { echo -e "${GREEN}[OK]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

# ── Pre-checks ─────────────────────────────────────────────────────────────
info "Checking prerequisites..."

command -v python3 >/dev/null 2>&1 || error "python3 not found"
python3 -c "import PyInstaller" 2>/dev/null || error "PyInstaller not found. Install with: python3 -m pip install pyinstaller"

# Verify key dependencies
python3 -c "import PySide6" 2>/dev/null || error "PySide6 not installed"
python3 -c "import fitz" 2>/dev/null || error "PyMuPDF not installed"
python3 -c "import pyhanko" 2>/dev/null || error "pyhanko not installed"

ok "All prerequisites found"

# ── Clean previous build ──────────────────────────────────────────────────
info "Cleaning previous build..."
rm -rf "$BUILD_DIR/$APP_NAME" "$BUILD_DIR/$APP_NAME.iconset"
rm -rf "$APP_PATH"
rm -f "$DMG_PATH"
ok "Clean complete"

# ── Build with PyInstaller ────────────────────────────────────────────────
info "Building $APP_NAME.app with PyInstaller..."
echo ""

python3 -m PyInstaller \
    --noconfirm \
    --clean \
    "$APP_NAME.spec"

echo ""

if [ ! -d "$APP_PATH" ]; then
    error "Build failed — $APP_PATH not found"
fi

# Get bundle size
BUNDLE_SIZE=$(du -sh "$APP_PATH" | cut -f1)
ok "Build complete: $APP_PATH ($BUNDLE_SIZE)"

# ── Code Signing ──────────────────────────────────────────────────────────
if [ "$DO_SIGN" = true ]; then
    info "Code signing $APP_NAME.app..."

    if [ -z "$SIGN_IDENTITY" ]; then
        # List available identities
        echo ""
        warn "No signing identity specified."
        echo "Available identities:"
        security find-identity -v -p codesigning 2>/dev/null | head -10
        echo ""
        echo "Set with: export CODESIGN_IDENTITY='Developer ID Application: Your Name (TEAM_ID)'"
        echo "Or pass: --identity='Developer ID Application: Your Name (TEAM_ID)'"
        echo ""
        error "Cannot sign without identity. Use --sign --identity='...' or set CODESIGN_IDENTITY"
    fi

    ENTITLEMENTS="macos/entitlements.plist"

    # Sign all frameworks and dylibs first (deep sign)
    info "Signing embedded frameworks and libraries..."
    find "$APP_PATH" -name "*.dylib" -o -name "*.so" -o -name "*.framework" | while read lib; do
        codesign --force --options runtime --sign "$SIGN_IDENTITY" \
            --entitlements "$ENTITLEMENTS" \
            --timestamp "$lib" 2>/dev/null || true
    done

    # Sign the main executable
    info "Signing main bundle..."
    codesign --force --options runtime --sign "$SIGN_IDENTITY" \
        --entitlements "$ENTITLEMENTS" \
        --timestamp --deep \
        "$APP_PATH"

    # Verify
    codesign --verify --deep --strict --verbose=2 "$APP_PATH" 2>&1 || warn "Signature verification had warnings"
    ok "Code signing complete"
fi

# ── Create DMG ────────────────────────────────────────────────────────────
if [ "$DO_DMG" = true ]; then
    info "Creating DMG disk image..."

    DMG_STAGING="$BUILD_DIR/dmg_staging"
    rm -rf "$DMG_STAGING"
    mkdir -p "$DMG_STAGING"

    # Copy app to staging
    cp -R "$APP_PATH" "$DMG_STAGING/"

    # Create Applications symlink
    ln -s /Applications "$DMG_STAGING/Applications"

    # Create DMG
    hdiutil create -volname "$APP_NAME" \
        -srcfolder "$DMG_STAGING" \
        -ov -format UDZO \
        "$DMG_PATH"

    rm -rf "$DMG_STAGING"

    DMG_SIZE=$(du -sh "$DMG_PATH" | cut -f1)
    ok "DMG created: $DMG_PATH ($DMG_SIZE)"

    # Sign DMG too
    if [ "$DO_SIGN" = true ] && [ -n "$SIGN_IDENTITY" ]; then
        codesign --sign "$SIGN_IDENTITY" --timestamp "$DMG_PATH"
        ok "DMG signed"
    fi
fi

# ── Notarize ──────────────────────────────────────────────────────────────
if [ "$DO_NOTARIZE" = true ]; then
    info "Submitting for notarization..."

    if [ -z "$APPLE_ID" ] || [ -z "$APPLE_APP_PASSWORD" ] || [ -z "$TEAM_ID" ]; then
        error "Notarization requires APPLE_ID, APPLE_APP_PASSWORD, and APPLE_TEAM_ID environment variables"
    fi

    xcrun notarytool submit "$DMG_PATH" \
        --apple-id "$APPLE_ID" \
        --password "$APPLE_APP_PASSWORD" \
        --team-id "$TEAM_ID" \
        --wait

    # Staple the notarization ticket
    xcrun stapler staple "$DMG_PATH"
    xcrun stapler staple "$APP_PATH"

    ok "Notarization complete and stapled"
fi

# ── Summary ───────────────────────────────────────────────────────────────
echo ""
echo "════════════════════════════════════════════════════════"
echo -e "  ${GREEN}✓ $APP_NAME build complete!${NC}"
echo "════════════════════════════════════════════════════════"
echo "  App:     $APP_PATH"
[ "$DO_DMG" = true ] && echo "  DMG:     $DMG_PATH"
[ "$DO_SIGN" = true ] && echo "  Signed:  Yes"
[ "$DO_NOTARIZE" = true ] && echo "  Notarized: Yes"
echo "  Version: $VERSION"
echo "════════════════════════════════════════════════════════"
echo ""
echo "To test: open $APP_PATH"
echo ""
