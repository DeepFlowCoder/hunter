#!/bin/sh
# Downloads the Sparkle pinned in SHA256SUMS (version and hash), checks the hash and unpacks it whole into the folder
# given: `Sparkle.framework` and `bin/sign_update` land directly in it, which is what HUNTER_SPARKLE_DIR names.
# Used by the release workflow's jobs; the same steps anyone can run to run tests/test_canal_sparkle.py.
set -eu
[ $# -eq 1 ] || { echo "usage: descargar.sh <folder>" >&2; exit 2; }
AQUI="$(cd "$(dirname "$0")" && pwd)"
read -r SUMA ARCHIVO < "$AQUI/SHA256SUMS"
VER="${ARCHIVO#Sparkle-}"; VER="${VER%.tar.xz}"
mkdir -p "$1"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
curl -fsSL --retry 3 -o "$TMP/sparkle.tar.xz" "https://github.com/sparkle-project/Sparkle/releases/download/$VER/$ARCHIVO"
echo "$SUMA  $TMP/sparkle.tar.xz" | shasum -a 256 -c -
tar -xJf "$TMP/sparkle.tar.xz" -C "$1"
