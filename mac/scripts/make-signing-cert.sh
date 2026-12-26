#!/bin/bash
# Makes a free, self-signed "KeyJaya Signing" code-signing certificate.
#
# Why: an ad-hoc signed app looks like a brand-new app to macOS after every update, so
# users must allow Accessibility again each time. Signing every build with the same
# certificate (even a self-signed one) keeps the permission. It does NOT notarize the
# app: the first-install "Not Opened" warning stays until an Apple Developer ID is used.
#
#   bash mac/scripts/make-signing-cert.sh            # make it and add it to this Mac's keychain
#   bash mac/scripts/make-signing-cert.sh --no-import  # only make the files (e.g. for CI)
#
# Output in mac/build/signing/ (git-ignored, keep it private and backed up):
#   KeyJaya-Signing.p12          certificate + private key, protected by the password below
#   KeyJaya-Signing.p12.base64   the same, as text for the MACOS_SIGNING_P12 repository secret
#   password.txt                 for the MACOS_SIGNING_PASSWORD repository secret
#
# Use ONE certificate for all releases: a new certificate is a new identity, and users
# would have to allow Accessibility one more time.
set -euo pipefail

MAC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$MAC_DIR/build/signing"
NAME="KeyJaya Signing"
IMPORT=1
[ "${1:-}" = "--no-import" ] && IMPORT=0

fail() { printf "\n\033[31mError: %s\033[0m\n" "$*" >&2; exit 1; }

# macOS's own LibreSSL writes a .p12 that the macOS keychain can read (Homebrew's OpenSSL 3
# uses newer encryption by default, which `security import` rejects).
OPENSSL=/usr/bin/openssl
[ -x "$OPENSSL" ] || fail "/usr/bin/openssl is missing."

if [ -e "$OUT/KeyJaya-Signing.p12" ]; then
  fail "$OUT/KeyJaya-Signing.p12 already exists. Keep using it (a new certificate means users allow Accessibility again), or move it away first."
fi

mkdir -p "$OUT"
chmod 700 "$OUT"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

cat > "$tmp/cert.cnf" <<CNF
[req]
distinguished_name = dn
x509_extensions = ext
prompt = no
[dn]
CN = $NAME
[ext]
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature
extendedKeyUsage = critical,codeSigning
subjectKeyIdentifier = hash
CNF

"$OPENSSL" req -x509 -newkey rsa:2048 -nodes -days 3650 -sha256 \
  -config "$tmp/cert.cnf" -keyout "$tmp/key.pem" -out "$tmp/cert.pem" 2>"$tmp/openssl.log" ||
  { cat "$tmp/openssl.log" >&2; fail "Making the certificate failed."; }

password="$("$OPENSSL" rand -hex 24)"
"$OPENSSL" pkcs12 -export -name "$NAME" -inkey "$tmp/key.pem" -in "$tmp/cert.pem" \
  -out "$OUT/KeyJaya-Signing.p12" -passout "pass:$password" ||
  fail "Packing the certificate failed."
base64 < "$OUT/KeyJaya-Signing.p12" | tr -d '\n' > "$OUT/KeyJaya-Signing.p12.base64"
printf '%s' "$password" > "$OUT/password.txt"
chmod 600 "$OUT"/*

if [ "$IMPORT" = 1 ]; then
  # -T lets codesign use the key. macOS may still ask once: click "Always Allow".
  security import "$OUT/KeyJaya-Signing.p12" -k "$HOME/Library/Keychains/login.keychain-db" \
    -P "$password" -T /usr/bin/codesign >/dev/null || fail "Adding the certificate to your keychain failed."
  echo "Added \"$NAME\" to your login keychain. mac/build.sh and mac/package.sh now use it."
fi

cat <<MSG

Made $OUT:
  KeyJaya-Signing.p12, KeyJaya-Signing.p12.base64, password.txt

For GitHub releases, add two repository secrets (Settings → Secrets and variables → Actions):
  MACOS_SIGNING_P12       the contents of KeyJaya-Signing.p12.base64
  MACOS_SIGNING_PASSWORD  the contents of password.txt
Keep these files private and backed up; don't commit them or paste them anywhere public.
MSG
