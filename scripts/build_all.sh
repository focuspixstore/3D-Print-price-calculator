#!/usr/bin/env bash
# ==============================================================================
# PrintQuote 3D — Cross-Platform Build & Code-Signing Orchestrator
# Targets: windows | macos | linux | apk | aab | ipa | all
# ==============================================================================
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

APP_NAME="PrintQuote 3D"
PKG_NAME="printquote-3d"
APP_VERSION="${APP_VERSION:-1.0.0}"
FLET_BIN="${FLET_BIN:-flet}"
if [[ -x "$REPO_ROOT/.venv/bin/flet" ]]; then
  FLET_BIN="$REPO_ROOT/.venv/bin/flet"
fi

TARGET="all"
SKIP_SIGNING="${SKIP_SIGNING:-false}"

usage() {
  cat <<EOF
Usage: $0 [--target windows|macos|linux|apk|aab|ipa|all] [--skip-signing]

Environment variables for code signing (see DEPLOYMENT.md for full instructions):
  macOS:   APPLE_DEVELOPER_ID_APP, APPLE_NOTARY_PROFILE (or APPLE_ID + APPLE_APP_PASSWORD + APPLE_TEAM_ID)
  Linux:   LINUX_GPG_KEY_ID (optional AppImage signing)
  Android: ANDROID_KEYSTORE_PATH, ANDROID_KEYSTORE_PASSWORD, ANDROID_KEY_ALIAS, ANDROID_KEY_PASSWORD
           (or signing/key.properties)
  iOS:     APPLE_TEAM_ID, IOS_PROVISIONING_PROFILE, IOS_EXPORT_METHOD (default: app-store)
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --target)
      TARGET="$2"
      shift 2
      ;;
    --skip-signing)
      SKIP_SIGNING="true"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage
      exit 1
      ;;
  esac
done

mkdir -p "$REPO_ROOT/dist"

build_windows() {
  echo "==> [Windows] Building via flet build windows..."
  "$FLET_BIN" build windows --verbose
  if [[ "$SKIP_SIGNING" != "true" ]]; then
    echo "NOTE: Run scripts/build_windows.ps1 on Windows with signtool.exe for Authenticode signing."
  fi
}

build_macos() {
  if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "SKIP [macOS]: macOS .app/.dmg builds require a macOS host with Xcode." >&2
    return 0
  fi

  echo "==> [macOS] Building Universal .app bundle..."
  "$FLET_BIN" build macos --verbose

  APP_BUNDLE="$(find "$REPO_ROOT/build/macos" -maxdepth 3 -name "*.app" | head -n 1)"
  if [[ -z "${APP_BUNDLE:-}" ]]; then
    echo "ERROR: .app bundle not found in build/macos" >&2
    exit 1
  fi

  DMG_OUT="$REPO_ROOT/dist/${PKG_NAME}-${APP_VERSION}-macos-universal.dmg"

  if [[ "$SKIP_SIGNING" != "true" ]]; then
    : "${APPLE_DEVELOPER_ID_APP:?Set APPLE_DEVELOPER_ID_APP='Developer ID Application: Your Name (TEAMID)'}"

    echo "==> [macOS] Signing .app with Hardened Runtime & entitlements..."
    codesign --deep --force --verify --verbose --options runtime --timestamp \
      --entitlements "$REPO_ROOT/assets/macos/entitlements.plist" \
      --sign "$APPLE_DEVELOPER_ID_APP" \
      "$APP_BUNDLE"

    codesign --verify --deep --strict --verbose=2 "$APP_BUNDLE"
  fi

  echo "==> [macOS] Creating .dmg installer..."
  rm -f "$DMG_OUT"
  hdiutil create -volname "$APP_NAME" -srcfolder "$APP_BUNDLE" -ov -format UDZO "$DMG_OUT"

  if [[ "$SKIP_SIGNING" != "true" ]]; then
    echo "==> [macOS] Signing .dmg..."
    codesign --force --timestamp --sign "$APPLE_DEVELOPER_ID_APP" "$DMG_OUT"

    if [[ -n "${APPLE_NOTARY_PROFILE:-}" ]]; then
      echo "==> [macOS] Submitting to Apple Notary Service (profile: $APPLE_NOTARY_PROFILE)..."
      xcrun notarytool submit "$DMG_OUT" --keychain-profile "$APPLE_NOTARY_PROFILE" --wait
      xcrun stapler staple "$DMG_OUT"
      spctl --assess --type open --context context:primary-signature -v "$DMG_OUT"
    else
      echo "WARNING: APPLE_NOTARY_PROFILE not set; skipping xcrun notarytool notarization."
    fi
  fi
  echo "==> [macOS] Done: $DMG_OUT"
}

build_linux() {
  if [[ "$(uname -s)" != "Linux" ]]; then
    echo "SKIP [Linux]: Linux AppImage/.deb builds require a Linux host." >&2
    return 0
  fi

  echo "==> [Linux] Building Linux desktop bundle..."
  "$FLET_BIN" build linux --verbose

  BUILD_DIR="$REPO_ROOT/build/linux"
  ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"

  # 1. Build .deb package
  DEB_STAGE="$REPO_ROOT/dist/deb_stage"
  rm -rf "$DEB_STAGE"
  mkdir -p "$DEB_STAGE/DEBIAN" \
           "$DEB_STAGE/usr/lib/$PKG_NAME" \
           "$DEB_STAGE/usr/share/applications" \
           "$DEB_STAGE/usr/share/icons/hicolor/512x512/apps"

  cp -r "$BUILD_DIR"/* "$DEB_STAGE/usr/lib/$PKG_NAME/"
  cp "$REPO_ROOT/assets/linux/printquote-3d.desktop" "$DEB_STAGE/usr/share/applications/$PKG_NAME.desktop"
  cp "$REPO_ROOT/assets/icon.png" "$DEB_STAGE/usr/share/icons/hicolor/512x512/apps/$PKG_NAME.png"

  cat > "$DEB_STAGE/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${APP_VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Maintainer: Precision 3D Labs <quotes@precision3dlabs.in>
Description: Cross-platform 3D Print Cost Calculator & Quote Generator
 Calculate FDM 3D printing production costs, margins, Indian GST, and export PDF quotes.
EOF

  if command -v dpkg-deb >/dev/null 2>&1; then
    DEB_OUT="$REPO_ROOT/dist/${PKG_NAME}_${APP_VERSION}_${ARCH}.deb"
    dpkg-deb --build "$DEB_STAGE" "$DEB_OUT"
    echo "==> [Linux] Created Debian package: $DEB_OUT"
  fi

  # 2. Build AppImage if appimagetool is installed
  if command -v appimagetool >/dev/null 2>&1; then
    APPDIR="$REPO_ROOT/dist/PrintQuote3D.AppDir"
    rm -rf "$APPDIR"
    mkdir -p "$APPDIR/usr/bin"
    cp -r "$BUILD_DIR"/* "$APPDIR/usr/bin/"
    cp "$REPO_ROOT/assets/linux/printquote-3d.desktop" "$APPDIR/$PKG_NAME.desktop"
    cp "$REPO_ROOT/assets/icon.png" "$APPDIR/$PKG_NAME.png"
    cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
exec "$HERE/usr/bin/printquote_3d" "$@"
EOF
    chmod +x "$APPDIR/AppRun"
    APPIMAGE_OUT="$REPO_ROOT/dist/${PKG_NAME}-${APP_VERSION}-x86_64.AppImage"
    if [[ "$SKIP_SIGNING" != "true" && -n "${LINUX_GPG_KEY_ID:-}" ]]; then
      appimagetool --sign --sign-key "$LINUX_GPG_KEY_ID" "$APPDIR" "$APPIMAGE_OUT"
    else
      appimagetool "$APPDIR" "$APPIMAGE_OUT"
    fi
    echo "==> [Linux] Created AppImage: $APPIMAGE_OUT"
  else
    echo "INFO: appimagetool not found; skipped AppImage creation (see DEPLOYMENT.md)."
  fi
}

load_android_signing_env() {
  if [[ -f "$REPO_ROOT/signing/key.properties" ]]; then
    while IFS='=' read -r k v; do
      [[ -z "$k" || "$k" == \#* ]] && continue
      case "$k" in
        storeFile) export ANDROID_KEYSTORE_PATH="${ANDROID_KEYSTORE_PATH:-$v}" ;;
        storePassword) export ANDROID_KEYSTORE_PASSWORD="${ANDROID_KEYSTORE_PASSWORD:-$v}" ;;
        keyAlias) export ANDROID_KEY_ALIAS="${ANDROID_KEY_ALIAS:-$v}" ;;
        keyPassword) export ANDROID_KEY_PASSWORD="${ANDROID_KEY_PASSWORD:-$v}" ;;
      esac
    done < "$REPO_ROOT/signing/key.properties"
  fi
}

build_android() {
  local format="$1"  # apk or aab
  load_android_signing_env

  local extra_args=()
  if [[ "$SKIP_SIGNING" != "true" && -n "${ANDROID_KEYSTORE_PATH:-}" ]]; then
    extra_args+=(
      "--android-signing-key-store" "$ANDROID_KEYSTORE_PATH"
      "--android-signing-key-store-password" "${ANDROID_KEYSTORE_PASSWORD:?Set ANDROID_KEYSTORE_PASSWORD}"
      "--android-signing-key-alias" "${ANDROID_KEY_ALIAS:?Set ANDROID_KEY_ALIAS}"
      "--android-signing-key-password" "${ANDROID_KEY_PASSWORD:?Set ANDROID_KEY_PASSWORD}"
    )
  elif [[ "$SKIP_SIGNING" != "true" ]]; then
    echo "WARNING: Android keystore not configured; building unsigned/debug-signed $format."
  fi

  echo "==> [Android] Building $format..."
  "$FLET_BIN" build "$format" "${extra_args[@]}" --verbose

  if [[ "$format" == "apk" && "$SKIP_SIGNING" != "true" ]] && command -v apksigner >/dev/null 2>&1; then
    APK_OUT="$(find "$REPO_ROOT/build/apk" -name "*.apk" | head -n 1 || true)"
    if [[ -n "${APK_OUT:-}" ]]; then
      apksigner verify --verbose "$APK_OUT" || true
    fi
  fi
}

build_ios() {
  if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "SKIP [iOS]: iOS .ipa builds require a macOS host with Xcode." >&2
    return 0
  fi

  local extra_args=()
  if [[ "$SKIP_SIGNING" != "true" ]]; then
    : "${APPLE_TEAM_ID:?Set APPLE_TEAM_ID to your 10-character Apple Developer Team ID}"
    extra_args+=("--ios-team-id" "$APPLE_TEAM_ID")
    extra_args+=("--ios-export-method" "${IOS_EXPORT_METHOD:-app-store}")
    if [[ -n "${IOS_PROVISIONING_PROFILE:-}" ]]; then
      extra_args+=("--ios-provisioning-profile" "$IOS_PROVISIONING_PROFILE")
    fi
  fi

  echo "==> [iOS] Building signed .ipa..."
  "$FLET_BIN" build ipa "${extra_args[@]}" --verbose
  echo "==> [iOS] Build complete. Upload .ipa to TestFlight / App Store Connect via Transporter or xcrun altool."
}

case "$TARGET" in
  windows) build_windows ;;
  macos)   build_macos ;;
  linux)   build_linux ;;
  apk)     build_android apk ;;
  aab)     build_android aab ;;
  ipa)     build_ios ;;
  all)
    case "$(uname -s)" in
      Darwin)
        build_macos
        build_ios
        build_android apk
        build_android aab
        ;;
      Linux)
        build_linux
        build_android apk
        build_android aab
        ;;
      MINGW*|MSYS*|CYGWIN*)
        build_windows
        build_android apk
        build_android aab
        ;;
      *)
        echo "Unsupported host OS: $(uname -s)" >&2
        exit 1
        ;;
    esac
    ;;
  *)
    echo "Invalid target: $TARGET" >&2
    usage
    exit 1
    ;;
esac
