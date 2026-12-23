#!/bin/bash
# Builds KeyJaya for Mac from this repository and installs it to /Applications.
# The Mac app lives in mac/; it compiles the shared engine in ../src and bundles ../data.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"

step() { printf "\n\033[1m%s\033[0m\n" "$*"; }
fail() { printf "\n\033[31m%s\033[0m\n" "$*"; exit 1; }

command -v swiftc >/dev/null 2>&1 || fail "Apple's developer tools are missing. Run:  xcode-select --install   then run ./build.sh again."
command -v dotnet >/dev/null 2>&1 || fail ".NET is missing. Install it with:  brew install --cask dotnet-sdk
(or download the .NET SDK installer from https://dotnet.microsoft.com/download), then open a new Terminal window and run ./build.sh again."
[ -f "$ROOT/src/Core.cs" ] && [ -d "$ROOT/data" ] || fail "Run this from the mac/ folder of a KeyJaya checkout (../src and ../data are missing)."

case "$(uname -m)" in
  arm64)  RID=osx-arm64; ARCH=arm64 ;;
  x86_64) RID=osx-x64;   ARCH=x86_64 ;;
  *) fail "Unsupported Mac architecture: $(uname -m)" ;;
esac
echo "KeyJaya engine version: $(cat "$ROOT/VERSION")"

step "1/3  Building the conversion engine (.NET)…"
rm -rf build
dotnet publish engine/KeyJayaEngine.csproj -c Release -r "$RID" --self-contained true \
  -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true -p:PublishReadyToRun=true \
  -p:DebugType=none -p:KeyJayaSrc="$ROOT/src" \
  -o build/engine --nologo -v quiet

step "2/3  Building the menu bar app (Swift)…"
swiftc -O -swift-version 5 -target "$ARCH-apple-macos13.0" -o build/KeyJaya app/main.swift

step "3/3  Putting KeyJaya.app together…"
APP=build/KeyJaya.app
RES="$APP/Contents/Resources"
mkdir -p "$APP/Contents/MacOS" "$RES/licenses"
cp app/Info.plist "$APP/Contents/Info.plist"
cp build/KeyJaya "$APP/Contents/MacOS/KeyJaya"
ditto build/engine "$RES/engine"
ditto "$ROOT/data" "$RES/data"
ditto "$ROOT/assets" "$RES/assets"
ditto "$ROOT/defaults" "$RES/defaults"
cp "$ROOT/LICENSE" "$ROOT/THIRD_PARTY_NOTICES.md" "$ROOT/docs/LICENSING.md" "$RES/licenses/"
# Apple Silicon only runs signed code: sign the engine first, then the app (ad-hoc, for this Mac).
find "$RES/engine" -type f -perm +111 -exec codesign --force --sign - {} \; 2>/dev/null || fail "Signing the engine failed."
codesign --force --sign - "$APP" 2>/dev/null || fail "Signing the app failed."

step "Installing…"
pkill -x KeyJaya 2>/dev/null || true
pkill -f keyjaya-engine 2>/dev/null || true
sleep 1
DEST=/Applications
if ! { rm -rf "$DEST/KeyJaya.app" && ditto "$APP" "$DEST/KeyJaya.app"; } 2>/dev/null; then
  DEST="$HOME/Applications"
  mkdir -p "$DEST"
  rm -rf "$DEST/KeyJaya.app"
  ditto "$APP" "$DEST/KeyJaya.app"
fi
open "$DEST/KeyJaya.app"

cat <<MSG

Done! KeyJaya is installed in $DEST and running. Look for की in the menu bar.

First time only: macOS will ask you to allow KeyJaya under
  System Settings → Privacy & Security → Accessibility.
Turn KeyJaya on there. It starts working within a couple of seconds.
(After every rebuild, remove KeyJaya from that list with the – button and add it again.)

Try it: open Notes, type Krishna, then tap Left Control.
MSG
