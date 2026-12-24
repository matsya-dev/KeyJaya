#!/bin/bash
# Shared build steps for KeyJaya for Mac. Sourced by mac/build.sh (developer install)
# and mac/package.sh (release installer). Nothing here installs, quits or changes
# anything outside mac/build and mac/dist.

MAC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROOT="$(cd "$MAC_DIR/.." && pwd)"
BUILD="$MAC_DIR/build"
BUNDLE_ID="com.keyjaya.mac"
MIN_MACOS="13.0"

step() { printf "\n\033[1m%s\033[0m\n" "$*"; }
fail() { printf "\n\033[31mError: %s\033[0m\n" "$*" >&2; exit 1; }

# The VERSION file at the repository root is the single source of truth.
read_version() {
  [ -f "$ROOT/VERSION" ] || fail "VERSION file is missing at $ROOT/VERSION."
  VERSION="$(tr -d ' \r\n' < "$ROOT/VERSION")"
  [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "VERSION must look like 1.2.3 (found '$VERSION')."
}

check_tools() {
  command -v swiftc >/dev/null 2>&1 || fail "Apple's developer tools are missing. Run:  xcode-select --install"
  command -v dotnet >/dev/null 2>&1 || fail ".NET 8 SDK is missing. Install it from https://dotnet.microsoft.com/download (or: brew install --cask dotnet-sdk)."
  [ -f "$ROOT/src/Core.cs" ] && [ -d "$ROOT/data" ] || fail "Run this from a KeyJaya checkout (../src and ../data are missing)."
}

# publish_engine <osx-arm64|osx-x64> <output dir>
# A self-contained single-file .NET engine for one architecture. No global .NET is
# needed to run it. Each architecture gets its own folder: the two are never merged.
publish_engine() {
  local rid="$1" out="$2"
  rm -rf "$out"
  dotnet publish "$MAC_DIR/engine/KeyJayaEngine.csproj" -c Release -r "$rid" --self-contained true \
    -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:PublishReadyToRun=true \
    -p:DebugType=none -p:KeyJayaSrc="$ROOT/src" ${NUGET_SOURCE:+--source "$NUGET_SOURCE"} \
    -o "$out" --nologo -v quiet || fail "Publishing the $rid engine failed."
  [ -x "$out/keyjaya-engine" ] || fail "The $rid engine was not produced."
}

# build_swift <output binary> <arch...>   (arm64 and/or x86_64; two arches → universal)
build_swift() {
  local out="$1"; shift
  local slices=()
  for arch in "$@"; do
    swiftc -O -swift-version 5 -target "$arch-apple-macos$MIN_MACOS" \
      -o "$BUILD/KeyJaya-$arch" "$MAC_DIR/app/main.swift" || fail "Compiling the app for $arch failed."
    slices+=("$BUILD/KeyJaya-$arch")
  done
  if [ "${#slices[@]}" -eq 1 ]; then
    cp "${slices[0]}" "$out"
  else
    lipo -create "${slices[@]}" -output "$out" || fail "Combining the app architectures failed."
  fi
}

# The official KeyJaya logo (docs/images/keyjaya-logo.png) as the app icon.
make_icon() {
  local out="$1" src="$ROOT/docs/images/keyjaya-logo.png" set="$BUILD/AppIcon.iconset"
  [ -f "$src" ] || fail "Logo not found: $src"
  rm -rf "$set"; mkdir -p "$set"
  for size in 16 32 128 256; do
    sips -z "$size" "$size" "$src" --out "$set/icon_${size}x${size}.png" >/dev/null
  done
  sips -z 32 32 "$src" --out "$set/icon_16x16@2x.png" >/dev/null
  sips -z 64 64 "$src" --out "$set/icon_32x32@2x.png" >/dev/null
  cp "$src" "$set/icon_128x128@2x.png"
  iconutil -c icns "$set" -o "$out" || fail "Making the app icon failed."
}

# assemble_app <app path> <swift binary> <engine dir for arm64 or ""> <engine dir for x64 or "">
assemble_app() {
  local app="$1" binary="$2" arm="$3" x64="$4"
  local res="$app/Contents/Resources"
  rm -rf "$app"
  mkdir -p "$app/Contents/MacOS" "$res/licenses" "$res/engine"
  cp "$MAC_DIR/app/Info.plist" "$app/Contents/Info.plist"
  /usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" \
    -c "Set :CFBundleVersion $VERSION" "$app/Contents/Info.plist"
  cp "$binary" "$app/Contents/MacOS/KeyJaya"
  make_icon "$res/AppIcon.icns"
  [ -n "$arm" ] && ditto "$arm" "$res/engine/arm64"
  [ -n "$x64" ] && ditto "$x64" "$res/engine/x64"
  ditto "$ROOT/data" "$res/data"
  ditto "$ROOT/assets" "$res/assets"
  ditto "$ROOT/defaults" "$res/defaults"
  cp "$ROOT/LICENSE" "$ROOT/THIRD_PARTY_NOTICES.md" "$ROOT/docs/LICENSING.md" "$res/licenses/"
  find "$app" -name .DS_Store -delete
  # The installer puts the app in place owned by root, so every file must be world-readable
  # (and folders/executables world-executable), whatever the source checkout's permissions are.
  chmod -R u+rwX,go+rX,go-w "$app"
  xattr -cr "$app" 2>/dev/null || true   # build-machine metadata only; not a downloaded file
}

# Ad-hoc signature (no Apple Developer account or secrets). Engines first, then the app.
sign_app() {
  local app="$1"
  find "$app/Contents/Resources/engine" -type f -perm +111 -print0 |
    xargs -0 -n1 codesign --force --sign - || fail "Signing the engine failed."
  codesign --force --sign - --identifier "$BUNDLE_ID" "$app" || fail "Signing the app failed."
  codesign --verify --strict "$app" || fail "The app signature does not verify."
}

# engine_smoke <engine executable> <app Resources dir>
# Starts the engine the way the app does (temporary root, data/assets linked from the
# bundle, defaults copied) with a stripped environment, so no global .NET can be used.
engine_smoke() {
  local engine="$1" res="$2" tmp reply
  tmp="$(mktemp -d)"
  mkdir -p "$tmp/config"
  ln -s "$res/data" "$tmp/data"
  ln -s "$res/assets" "$tmp/assets"
  cp "$res/defaults/"* "$tmp/config/" 2>/dev/null
  rm -f "$tmp/config/README.md"
  cp "$res/assets/short-trigger-defaults.yml" "$tmp/config/short-triggers.yml"
  reply="$(printf 'ping\ntap\tKrishna\tunicode\n' |
    env -i HOME="$tmp" PATH=/usr/bin:/bin TMPDIR="${TMPDIR:-/tmp}" DOTNET_ROOT=/nonexistent \
    "$engine" "$tmp" 2>"$tmp/stderr")" || { cat "$tmp/stderr" >&2; rm -rf "$tmp"; return 1; }
  rm -rf "$tmp"
  printf '%s\n' "$reply" | grep -q '"pong"' || { echo "no pong: $reply" >&2; return 1; }
  printf '%s\n' "$reply" | grep -q 'Kṛṣṇa' || { echo "no conversion: $reply" >&2; return 1; }
}
