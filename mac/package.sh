#!/bin/bash
# Builds the downloadable macOS installer: mac/dist/KeyJaya-Setup.pkg (+ .sha256).
#
#   bash mac/package.sh
#
# Needs Apple's command line tools and the .NET 8 SDK on the build machine only.
# People who download the .pkg need neither. This script does NOT install KeyJaya,
# quit a running copy, or touch your settings; it only writes mac/build and mac/dist.
set -euo pipefail
source "$(dirname "$0")/scripts/common.sh"

check_tools
read_version
for tool in lipo pkgbuild productbuild codesign iconutil sips shasum; do
  command -v "$tool" >/dev/null 2>&1 || fail "'$tool' is missing (it ships with Apple's command line tools)."
done

DIST="$MAC_DIR/dist"
APP="$BUILD/release/KeyJaya.app"
PKG="$DIST/KeyJaya-Setup.pkg"
echo "Packaging KeyJaya $VERSION for macOS $MIN_MACOS or later (Apple silicon + Intel)"

step "1/6  Publishing the engine for Apple silicon and Intel…"
rm -rf "$BUILD" "$DIST"
mkdir -p "$BUILD/release" "$DIST"
publish_engine osx-arm64 "$BUILD/engine-arm64"
publish_engine osx-x64 "$BUILD/engine-x64"

step "2/6  Compiling the universal app…"
build_swift "$BUILD/KeyJaya" arm64 x86_64

step "3/6  Assembling KeyJaya.app…"
assemble_app "$APP" "$BUILD/KeyJaya" "$BUILD/engine-arm64" "$BUILD/engine-x64"

step "4/6  Signing (ad-hoc)…"
sign_app "$APP"

step "5/6  Checking the app…"
bash "$MAC_DIR/scripts/validate-app.sh" "$APP" "$VERSION"

step "6/6  Building the installer…"
STAGE="$BUILD/pkgroot"
mkdir -p "$STAGE"
ditto "$APP" "$STAGE/KeyJaya.app"
COMPONENTS="$BUILD/components.plist"
pkgbuild --analyze --root "$STAGE" "$COMPONENTS" >/dev/null
# Always install to /Applications/KeyJaya.app (never "upgrade" a stray copy elsewhere).
/usr/libexec/PlistBuddy -c "Set :0:BundleIsRelocatable false" \
  -c "Set :0:BundleOverwriteAction upgrade" "$COMPONENTS"
SCRIPTS="$BUILD/pkg-scripts"
ditto "$MAC_DIR/installer/scripts" "$SCRIPTS"
chmod 755 "$SCRIPTS"/*
pkgbuild --root "$STAGE" --component-plist "$COMPONENTS" --scripts "$SCRIPTS" \
  --identifier "$BUNDLE_ID.pkg" --version "$VERSION" --install-location /Applications \
  "$BUILD/KeyJaya-component.pkg" >/dev/null || fail "pkgbuild failed."
RESOURCES="$BUILD/pkg-resources"
ditto "$MAC_DIR/installer/resources" "$RESOURCES"
sed "s/@VERSION@/$VERSION/g" "$MAC_DIR/installer/distribution.xml" > "$BUILD/distribution.xml"
productbuild --distribution "$BUILD/distribution.xml" --resources "$RESOURCES" \
  --package-path "$BUILD" "$PKG" >/dev/null || fail "productbuild failed."

bash "$MAC_DIR/scripts/validate-pkg.sh" "$PKG" "$VERSION"
(cd "$DIST" && shasum -a 256 KeyJaya-Setup.pkg > KeyJaya-Setup.pkg.sha256)

cat <<MSG

Built: $PKG ($(du -h "$PKG" | cut -f1))
SHA-256: $(cut -d' ' -f1 "$DIST/KeyJaya-Setup.pkg.sha256")

To try it, double-click the .pkg (it installs into /Applications).
MSG
