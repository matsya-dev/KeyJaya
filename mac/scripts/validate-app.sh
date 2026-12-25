#!/bin/bash
# Checks a built KeyJaya.app: architectures, resources, version, signature, and that the
# bundled engine runs with no global .NET.   Usage: validate-app.sh <KeyJaya.app> <version>
set -euo pipefail
source "$(dirname "$0")/common.sh"
APP="${1:?app path}"; WANT="${2:?version}"
RES="$APP/Contents/Resources"
ok() { printf '  ✓ %s\n' "$*"; }

archs="$(lipo -archs "$APP/Contents/MacOS/KeyJaya")"
[[ " $archs " == *" arm64 "* && " $archs " == *" x86_64 "* ]] || fail "App binary is not universal (has: $archs)."
ok "universal app binary ($archs)"

for pair in "arm64:arm64" "x64:x86_64"; do
  dir="${pair%%:*}"; arch="${pair##*:}"
  engine="$RES/engine/$dir/keyjaya-engine"
  [ -x "$engine" ] || fail "Missing engine: $engine"
  [ "$(lipo -archs "$engine")" = "$arch" ] || fail "$engine is not $arch."
  ok "engine/$dir is a $arch executable"
done

for path in data/english.hash data/contractions.hash assets/short-trigger-defaults.yml \
            defaults/settings.ini licenses/LICENSE licenses/THIRD_PARTY_NOTICES.md \
            licenses/LICENSING.md AppIcon.icns; do
  [ -e "$RES/$path" ] || fail "Missing resource: $path"
done
want_data="$(find "$ROOT/data" -type f | wc -l | tr -d ' ')"
have_data="$(find "$RES/data" -type f | wc -l | tr -d ' ')"
[ "$want_data" = "$have_data" ] || fail "Data files: expected $want_data, bundled $have_data."
ok "resources present ($have_data data files, defaults, assets, licenses, icon)"

plist="$APP/Contents/Info.plist"
for key in CFBundleShortVersionString CFBundleVersion; do
  [ "$(/usr/libexec/PlistBuddy -c "Print :$key" "$plist")" = "$WANT" ] || fail "$key is not $WANT."
done
[ "$(/usr/libexec/PlistBuddy -c "Print :CFBundleIdentifier" "$plist")" = "$BUNDLE_ID" ] || fail "Wrong bundle id."
[ "$(/usr/libexec/PlistBuddy -c "Print :LSMinimumSystemVersion" "$plist")" = "$MIN_MACOS" ] || fail "Wrong minimum macOS."
ok "version $WANT, $BUNDLE_ID, macOS $MIN_MACOS+"

if strings "$APP/Contents/MacOS/KeyJaya" | grep -qF "$ROOT"; then
  fail "App binary refers to the build folder ($ROOT)."
fi
ok "no references to the source checkout"

unreadable="$(find "$APP" ! -perm -o+r | head -3)"
[ -z "$unreadable" ] || fail "Files other users can't read (the app runs as you, installed as root): $unreadable"
ok "all files readable once installed"

codesign --verify --strict "$APP" || fail "Signature does not verify."
if codesign -dvv "$APP" 2>&1 | grep -q '^Signature=adhoc'; then
  ok "ad-hoc signature verifies"
else
  ok "certificate signature verifies ($(codesign -dvv "$APP" 2>&1 | sed -n 's/^Authority=//p' | head -1))"
fi

native="arm64"; [ "$(uname -m)" = "x86_64" ] && native="x64"
engine_smoke "$RES/engine/$native/keyjaya-engine" "$RES" || fail "The bundled $native engine did not answer."
ok "bundled $native engine converts Krishna → Kṛṣṇa with no global .NET"
other="x64"; [ "$native" = "x64" ] && other="arm64"
if [ "$other" = "x64" ] && arch -x86_64 /usr/bin/true 2>/dev/null; then
  engine_smoke "$RES/engine/x64/keyjaya-engine" "$RES" || fail "The bundled x64 engine did not answer (Rosetta)."
  ok "bundled x64 engine also works (run under Rosetta here)"
else
  echo "  – $other engine checked by architecture only (cannot run it on this machine)"
fi
