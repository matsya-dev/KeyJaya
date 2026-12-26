#!/bin/bash
# Developer build: compiles KeyJaya for THIS Mac's architecture and installs it into
# /Applications (or ~/Applications), replacing and restarting any running copy.
# To make the downloadable installer instead, run:  bash mac/package.sh
set -euo pipefail
source "$(dirname "$0")/scripts/common.sh"

check_tools
read_version
case "$(uname -m)" in
  arm64)  RID=osx-arm64; ARCH=arm64;  DIR=arm64 ;;
  x86_64) RID=osx-x64;   ARCH=x86_64; DIR=x64 ;;
  *) fail "Unsupported Mac architecture: $(uname -m)" ;;
esac
echo "KeyJaya $VERSION (developer build for $ARCH)"

step "1/3  Building the conversion engine (.NET)…"
rm -rf "$BUILD/dev"
mkdir -p "$BUILD/dev"
publish_engine "$RID" "$BUILD/dev/engine"

step "2/3  Building the menu bar app (Swift)…"
build_swift "$BUILD/dev/KeyJaya" "$ARCH"

step "3/3  Putting KeyJaya.app together…"
APP="$BUILD/dev/KeyJaya.app"
if [ "$DIR" = arm64 ]; then
  assemble_app "$APP" "$BUILD/dev/KeyJaya" "$BUILD/dev/engine" ""
else
  assemble_app "$APP" "$BUILD/dev/KeyJaya" "" "$BUILD/dev/engine"
fi
sign_app "$APP"

step "Installing…"
pkill -x KeyJaya 2>/dev/null || true
pkill -x keyjaya-engine 2>/dev/null || true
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

Done! KeyJaya $VERSION is installed in $DEST and running. Look for की in the menu bar.
MSG
if [ "$SIGN_KIND" = "ad-hoc" ]; then cat <<MSG
Each ad-hoc build looks like a new app to macOS, so Accessibility may need allowing again:
remove KeyJaya from System Settings → Privacy & Security → Accessibility with –, then
follow the welcome window. To avoid this, run once:  bash mac/scripts/make-signing-cert.sh
MSG
fi
