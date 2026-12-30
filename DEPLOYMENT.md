# Cross-Platform Packaging & Code-Signing Guide (`PrintQuote 3D`)

This guide covers building, signing, notarizing, and distributing **PrintQuote 3D** across all **6 target outputs**:
1. **Windows 10 / 11** (`.exe` / `.msix`)
2. **macOS** (`.app` / `.dmg`)
3. **Linux** (`AppImage` / `.deb`)
4. **Android Sideload** (`.apk`)
5. **Android Google Play** (`.aab`)
6. **iOS App Store / TestFlight** (`.ipa`)

---

## 0. Common Prerequisites

Install these base tools on every build machine:
- **Python 3.11+** (recommended: Python 3.13 via `uv`)
- **Flet CLI 1.2.1+**: installed automatically via `requirements.txt` (`flet[all]==1.2.1`)
- **Flutter SDK** (stable channel; `flet build` invokes Flutter under the hood)

```bash
# Bootstrap virtual environment
uv venv --python 3.13 .venv
# Windows:
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
# macOS / Linux:
uv pip install --python .venv/bin/python -r requirements.txt
```

> **Security Rule:** Never commit `.pfx`, `.p12`, `.jks`, `.mobileprovision`, `signing/key.properties`, or signing passwords to Git. Store all secrets in environment variables or CI/CD encrypted secrets (GitHub Actions Secrets, Azure Key Vault, AWS Secrets Manager).

---

## 1. Windows 10 & 11 (`.exe` Installer, `.msix` & Portable `.zip`)

### Prerequisites
- Windows 10 or Windows 11 (x64)
- **Visual Studio 2022 or 2026** with the *"Desktop development with C++"* workload
- **Windows 10/11 SDK** (provides `signtool.exe` and `makeappx.exe`; auto-discovered by `scripts\build_windows.ps1`)
- **Inno Setup 6** (provides `ISCC.exe` to compile the Setup wizard `.exe`):
  ```powershell
  winget install --id JRSoftware.InnoSetup --scope user
  ```
- **Authenticode Code-Signing Certificate** (for public release):
  - **OV Certificate (`.pfx`):** Standard trusted publisher certificate (builds Microsoft SmartScreen reputation over installs).
  - **EV Code-Signing Certificate (Hardware USB Token / Azure Trusted Signing / Cloud HSM):** Provides immediate Microsoft SmartScreen trust with zero "Windows protected your PC" warning on first release.

### Windows Packaging Assets
- [`assets/windows/installer.iss`](assets/windows/installer.iss) — Inno Setup 6 script (per-user install by default with optional all-users dialog, Start Menu & Desktop shortcuts, Add/Remove Programs uninstaller)
- [`assets/windows/AppxManifest.xml`](assets/windows/AppxManifest.xml) — MSIX Desktop Bridge (`runFullTrust`) manifest
- [`assets/windows/icon.ico`](assets/windows/icon.ico) & `assets/windows/msix/*.png` — multi-resolution Windows icon and MSIX visual tiles (regenerable via `.venv\Scripts\python.exe scripts\generate_assets.py`)

### Build & Sign Commands

**Option A — Using `.pfx` Certificate (Signed Setup `.exe`, `.msix`, and Portable `.zip`):**
```powershell
$env:WINDOWS_PFX_PATH = "C:\secure\certs\focuspix_codesign.pfx"
$env:WINDOWS_PFX_PASSWORD = "REPLACE_WITH_PFX_PASSWORD"
.\scripts\build_windows.ps1 -BuildInstaller -BuildMsix
```

**Option B — Using EV Hardware USB Token / Certificate Store Thumbprint:**
```powershell
# Find your certificate SHA-1 thumbprint:
Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Format-List Subject, Thumbprint

$env:WINDOWS_CERT_THUMBPRINT = "REPLACE_WITH_40_CHAR_SHA1_THUMBPRINT"
.\scripts\build_windows.ps1 -BuildInstaller -BuildMsix
```

**Option C — Unsigned Local Test Build (All Windows Installers):**
```powershell
.\scripts\build_windows.ps1 -SkipSigning -BuildInstaller -BuildMsix
```
*(Pass `-SkipFletBuild` to re-package or re-sign an existing `build\windows` directory without recompiling Flutter.)*

### Output Artifacts (`dist\`)
- `dist\Print Quote 3D - Price Estimate_1.0.1_Setup_x64.exe` — Standard Windows Setup wizard (Inno Setup 6)
- `dist\Print Quote 3D - Price Estimate_1.0.1.0_x64.msix` — MSIX package for Microsoft Store / enterprise sideloading
- `dist\Print Quote 3D - Price Estimate_1.0.1_Portable_x64.zip` — Self-contained portable x64 bundle
- `build\windows\printquote_3d.exe` — Compiled native desktop executable + Flutter/Python runtime

### Manual `flet build` + `signtool` Reference
```powershell
.venv\Scripts\flet.exe build windows --yes --no-rich-output --verbose

# Sign the executable with SHA-256 + RFC 3161 DigiCert timestamp
signtool.exe sign /f "C:\secure\certs\company.pfx" /p "$env:WINDOWS_PFX_PASSWORD" `
  /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /v `
  "build\windows\printquote_3d.exe"

# Verify signature chain and timestamp
signtool.exe verify /pa /v "build\windows\printquote_3d.exe"
```

### Packaging `.msix` (Microsoft Store / Enterprise Sideload)
`scripts\build_windows.ps1 -BuildMsix` automatically stages `build\windows\*`, `assets\windows\msix\*.png`, and `assets\windows\AppxManifest.xml` (pre-configured for Microsoft Store identity `FocusPix.PrintQuote3D-PriceEstimate` / `CN=6BD80EB5-C61E-4925-87D2-F4DD2A89D41C`, updating `Publisher`, 4-part `Version`, and `Executable`) into `build\msix_stage`, packs via `makeappx.exe`, cleans up the staging directory, and signs the resulting `.msix` when `-SkipSigning` is not set:
```powershell
# Equivalent manual makeappx + signtool commands (from a clean staging folder):
makeappx.exe pack /d build\msix_stage /p "dist\Print Quote 3D - Price Estimate_1.0.1.0_x64.msix" /o
signtool.exe sign /f "C:\secure\certs\company.pfx" /p "$env:WINDOWS_PFX_PASSWORD" `
  /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 `
  "dist\Print Quote 3D - Price Estimate_1.0.1.0_x64.msix"
```

---

## 2. macOS (`.app` & `.dmg`)

### Prerequisites
- macOS host (Apple Silicon or Intel) with **Xcode 15+** & Xcode Command Line Tools (`xcode-select --install`)
- **CocoaPods** (`brew install cocoapods`)
- Active **Apple Developer Program** membership ($99/year)
- **Developer ID Application** certificate installed in your macOS Keychain (`security find-identity -v -p codesigning`)
- **Notarytool Keychain Profile** (one-time setup using an App-Specific Password from `appleid.apple.com`):
  ```bash
  xcrun notarytool store-credentials "PRINTQUOTE_NOTARY" \
    --apple-id "developer@precision3dlabs.in" \
    --team-id "YOUR_APPLE_TEAM_ID" \
    --password "xxxx-xxxx-xxxx-xxxx"
  ```

### Entitlements
Pre-configured in [`assets/macos/entitlements.plist`](assets/macos/entitlements.plist) with Hardened Runtime flags (`allow-jit`, `allow-unsigned-executable-memory`, `disable-library-validation`) required by embedded CPython + `files.user-selected.read-write` for PDF export and SQLite backup/restore.

### Build, Sign, Create `.dmg`, and Notarize
```bash
export APPLE_DEVELOPER_ID_APP="Developer ID Application: Precision 3D Labs (YOUR_APPLE_TEAM_ID)"
export APPLE_NOTARY_PROFILE="PRINTQUOTE_NOTARY"
chmod +x scripts/build_all.sh
./scripts/build_all.sh --target macos
```

Or run each step manually:
```bash
flet build macos --verbose

codesign --deep --force --verify --verbose --options runtime --timestamp \
  --entitlements assets/macos/entitlements.plist \
  --sign "$APPLE_DEVELOPER_ID_APP" \
  "build/macos/PrintQuote 3D.app"

hdiutil create -volname "PrintQuote 3D" \
  -srcfolder "build/macos/PrintQuote 3D.app" \
  -ov -format UDZO "dist/printquote-3d-1.0.0-macos-universal.dmg"

codesign --force --timestamp --sign "$APPLE_DEVELOPER_ID_APP" \
  "dist/printquote-3d-1.0.0-macos-universal.dmg"

xcrun notarytool submit "dist/printquote-3d-1.0.0-macos-universal.dmg" \
  --keychain-profile "PRINTQUOTE_NOTARY" --wait

xcrun stapler staple "dist/printquote-3d-1.0.0-macos-universal.dmg"
spctl --assess --type open --context context:primary-signature -v \
  "dist/printquote-3d-1.0.0-macos-universal.dmg"
```

---

## 3. Linux (`AppImage` & `.deb`)

### Prerequisites
- Ubuntu 22.04 / 24.04 (or Debian/Fedora equivalent)
- System libraries:
  ```bash
  sudo apt-get update && sudo apt-get install -y \
    clang cmake ninja-build pkg-config libgtk-3-dev liblzma-dev libstdc++-12-dev dpkg-dev
  ```
- Optional for AppImage: download [`appimagetool-x86_64.AppImage`](https://github.com/AppImage/AppImageKit/releases) into `/usr/local/bin/appimagetool`.

### Desktop Entry & Build
- Freedesktop launcher entry is pre-configured in [`assets/linux/printquote-3d.desktop`](assets/linux/printquote-3d.desktop).
- Build `.deb` and `AppImage` (optionally GPG-signed):
  ```bash
  export LINUX_GPG_KEY_ID="YOUR_GPG_KEY_FINGERPRINT" # optional
  ./scripts/build_all.sh --target linux
  ```
- Outputs:
  - `dist/printquote-3d_1.0.0_amd64.deb` (install with `sudo apt install ./dist/printquote-3d_1.0.0_amd64.deb`)
  - `dist/printquote-3d-1.0.0-x86_64.AppImage` (`chmod +x` and run directly)

---

## 4 & 5. Android (`.apk` & `.aab`)

### Prerequisites
- **Java JDK 17** (`java -version`, `keytool`)
- **Android SDK** + Build-Tools + Platform-Tools (`ANDROID_HOME` configured; `flutter doctor --android-licenses` accepted)

### Step 1: Generate an Android Release Keystore (One-Time)
```bash
keytool -genkey -v \
  -keystore signing/printquote-release.jks \
  -storetype JKS \
  -keyalg RSA \
  -keysize 2048 \
  -validity 10000 \
  -alias printquote_release
```
> Keep `printquote-release.jks` backed up safely in an encrypted vault. If lost, you cannot push updates to the same Google Play package without a Play App Signing key reset.

### Step 2: Configure `signing/key.properties`
Copy the template and fill in your credentials (never commit `signing/key.properties`):
```bash
cp signing/key.properties.example signing/key.properties
```
Contents:
```properties
storeFile=signing/printquote-release.jks
storePassword=YOUR_KEYSTORE_PASSWORD
keyAlias=printquote_release
keyPassword=YOUR_KEY_PASSWORD
```

### Step 3: Build Signed `.apk` (Sideloading) & `.aab` (Google Play Store)
```bash
# Direct sideload APK
./scripts/build_all.sh --target apk

# Google Play Store App Bundle (.aab)
./scripts/build_all.sh --target aab
```

Or invoke `flet build` directly:
```bash
flet build apk \
  --android-signing-key-store signing/printquote-release.jks \
  --android-signing-key-store-password "$ANDROID_KEYSTORE_PASSWORD" \
  --android-signing-key-alias printquote_release \
  --android-signing-key-password "$ANDROID_KEY_PASSWORD"

flet build aab \
  --android-signing-key-store signing/printquote-release.jks \
  --android-signing-key-store-password "$ANDROID_KEYSTORE_PASSWORD" \
  --android-signing-key-alias printquote_release \
  --android-signing-key-password "$ANDROID_KEY_PASSWORD"
```

Verify APK signature:
```bash
apksigner verify --verbose build/apk/app-release.apk
```

---

## 6. iOS (`.ipa` for TestFlight & App Store)

### Prerequisites
- macOS host with **Xcode 15+** & **CocoaPods**
- **Apple Developer Program** account
- App Store Connect App ID & Bundle Identifier registered: `com.focuspix.printquote-3d` (configured in `pyproject.toml` `[tool.flet] org`)
- **Apple Distribution** certificate installed in Keychain
- **App Store Distribution Provisioning Profile** downloaded from Apple Developer Portal (`~/Library/MobileDevice/Provisioning Profiles/`)

### Configuration
1. Update `team_id = "YOUR_APPLE_TEAM_ID"` inside `pyproject.toml` under `[tool.flet.ios]`, or export `APPLE_TEAM_ID`.
2. Customize [`assets/ios/ExportOptions.plist.example`](assets/ios/ExportOptions.plist.example) if performing manual Xcode archive export.

### Build Signed `.ipa`
```bash
export APPLE_TEAM_ID="YOUR_APPLE_TEAM_ID"
export IOS_EXPORT_METHOD="app-store"
export IOS_PROVISIONING_PROFILE="PrintQuote3D_AppStore_Profile"

./scripts/build_all.sh --target ipa
```

Or run `flet build ipa` directly:
```bash
flet build ipa \
  --ios-team-id "$APPLE_TEAM_ID" \
  --ios-export-method app-store \
  --ios-provisioning-profile "$IOS_PROVISIONING_PROFILE"
```

### Upload to TestFlight / App Store Connect
```bash
xcrun altool --upload-app \
  --type ios \
  --file "build/ipa/PrintQuote 3D.ipa" \
  --username "developer@precision3dlabs.in" \
  --password "@keychain:PRINTQUOTE_NOTARY"
```
*(Or drag-and-drop `build/ipa/PrintQuote 3D.ipa` into Apple's **Transporter** app on macOS.)*

---

## 7. Quick Platform Matrix Summary

| Target Platform | Output Artifact | Primary Build Command | Signing Tool / Requirement |
| :--- | :--- | :--- | :--- |
| **Windows 10/11** | `Setup.exe` / `.msix` / portable `.zip` | `.\scripts\build_windows.ps1` (`flet build windows`) | Inno Setup 6 (`ISCC.exe`) + `makeappx.exe` + `signtool.exe` (Authenticode `.pfx` or EV Token) |
| **macOS** | `.app` / `.dmg` | `flet build macos` | `codesign` + `entitlements.plist` + `xcrun notarytool` |
| **Linux** | `.deb` / `AppImage` | `flet build linux` | `dpkg-deb` / `appimagetool` + optional GPG key |
| **Android (Direct)** | `.apk` | `flet build apk` | `keytool` JKS keystore + `key.properties` / `apksigner` |
| **Android (Play Store)** | `.aab` | `flet build aab` | `keytool` Upload Key + Google Play App Signing |
| **iOS** | `.ipa` | `flet build ipa` | Apple Distribution Cert + Provisioning Profile + Team ID |
