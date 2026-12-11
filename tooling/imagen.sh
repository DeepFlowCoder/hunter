#!/usr/bin/env bash
# tooling/imagen.sh — la imagen de disco de Hunter: la app y un acceso a Aplicaciones, para instalarla arrastrando.
#
#   sh tooling/imagen.sh dist/Hunter.app Hunter-apple-silicon.dmg
#
# La corre el flujo de versiones (una imagen por chip) o quien arma el paquete. `ditto` conserva la firma del
# paquete; la imagen es de solo lectura, y por eso Hunter, si se abre desde ella, pide arrastrarlo a Aplicaciones.
set -euo pipefail

APP="${1:-}"
SALIDA="${2:-}"
[ -n "$APP" ] && [ -n "$SALIDA" ] || { echo "uso: sh tooling/imagen.sh <Hunter.app> <salida.dmg>" >&2; exit 2; }
[ -f "$APP/Contents/Info.plist" ] || { echo "no encuentro $APP/Contents/Info.plist." >&2; exit 1; }
command -v hdiutil >/dev/null 2>&1 || { echo "la imagen de disco solo se arma en macOS (falta hdiutil)." >&2; exit 1; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir "$TMP/Hunter"
ditto "$APP" "$TMP/Hunter/Hunter.app"
ln -s /Applications "$TMP/Hunter/Aplicaciones"
rm -f "$SALIDA"
hdiutil create -quiet -volname "Hunter" -srcfolder "$TMP/Hunter" -fs HFS+ -format UDZO -ov "$SALIDA"
echo "LISTO: $SALIDA"
