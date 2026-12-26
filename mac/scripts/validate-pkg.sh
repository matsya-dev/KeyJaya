#!/bin/bash
# Checks the built installer's contents and metadata.   Usage: validate-pkg.sh <pkg> <version>
set -euo pipefail
source "$(dirname "$0")/common.sh"
PKG="${1:?pkg path}"; WANT="${2:?version}"
ok() { printf '  ✓ %s\n' "$*"; }
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT

pkgutil --expand "$PKG" "$tmp/x" || fail "The installer could not be expanded."
dist="$tmp/x/Distribution"
grep -q 'hostArchitectures="arm64,x86_64"' "$dist" || fail "Installer is not marked for Apple silicon and Intel."
grep -q "min=\"$MIN_MACOS\"" "$dist" || fail "Installer does not require macOS $MIN_MACOS."
grep -q "version=\"$WANT\"" "$dist" || fail "Installer version is not $WANT."
ok "installer metadata: version $WANT, macOS $MIN_MACOS+, arm64 + x86_64"

component="$(find "$tmp/x" -maxdepth 1 -name '*.pkg' -type d | head -1)"
grep -q 'install-location="/Applications"' "$component/PackageInfo" || fail "Not installing to /Applications."
grep -q "identifier=\"$BUNDLE_ID.pkg\"" "$component/PackageInfo" || fail "Wrong package identifier."
grep -q 'relocatable="false"' "$component/PackageInfo" || fail "App bundle is relocatable."
[ -x "$component/Scripts/preinstall" ] && [ -x "$component/Scripts/postinstall" ] || fail "Install scripts are missing."
ok "installs to /Applications as $BUNDLE_ID.pkg, not relocatable, with pre/postinstall"

files="$(pkgutil --payload-files "$PKG" | sed 's#^\./##')"
for path in KeyJaya.app/Contents/MacOS/KeyJaya \
            KeyJaya.app/Contents/Resources/engine/arm64/keyjaya-engine \
            KeyJaya.app/Contents/Resources/engine/x64/keyjaya-engine \
            KeyJaya.app/Contents/Resources/data/english.hash \
            KeyJaya.app/Contents/_CodeSignature/CodeResources; do
  grep -qxF "$path" <<<"$files" || fail "Installer payload is missing $path"
done
if grep -q 'Application Support\|Preferences' <<<"$files"; then
  fail "Installer payload writes outside the app bundle."
fi
ok "payload contains the app, both engines, data and signature only"
