#!/usr/bin/env bash
# tooling/empaquetar.sh — builds «dist/Hunter.app»: the app with its OWN Python, its own
# window (tooling/ventana, Swift over the Mac's WebKit) and packages inside, to share with
# loved ones (D5: unsigned; first open is Ajustes → Privacidad y seguridad → Abrir igualmente).
#
#   sh tooling/empaquetar.sh
#
# LO CORRE QUIEN ARMA EL PAQUETE. Downloads the pinned python-build-standalone runtime from its
# GitHub release and verifies it against the SHA256SUMS published beside it (the release
# no longer ships one .sha256 per file), compiles the window with swiftc (Xcode Command Line
# Tools) and installs requirements.txt with the bundled pip. The first two need network;
# nothing is downloaded any other time. Each person's data lives in their own ~/Library/Application Support/
# «Mi búsqueda» — never inside the .app, so the bundle carries no private data.
#
# The first run of the bundle is the app's own Bienvenida: new profile, own Gmail, own
# companies. The bundle's code is a copy of this repo's tooling/, templates/ and docs/.
#
# Overrides exist for the tests (BUSQUEDA_PAQUETE_URL/SALIDA, BUSQUEDA_PIP) and never change
# the real behavior. BUSQUEDA_PAQUETE_URL's folder must hold a SHA256SUMS too.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
SALIDA="${BUSQUEDA_PAQUETE_SALIDA:-$RAIZ/dist}"
NOMBRE="Hunter"
# The data folder keeps the product's former name so existing installs need no migration.
CARPETA_DATOS="Mi búsqueda"
APP="$SALIDA/$NOMBRE.app"
EJECUTABLE="busqueda"   # the compiled window: CFBundleExecutable, so the Dock icon is Hunter's own
IDENTIFICADOR="local.job-search-as-a-process.busqueda-portatil"
# The one place a version lives: the bundle, Ajustes and the release tag all follow it.
VERSION="$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' tooling/version.py)"
PBS_TAG="20261124"
PBS_PY="3.12.16"
PY="${PYTHON:-$(command -v python3 || true)}"

case "$(uname -m)" in
  arm64)  PBS_ARCH="aarch64" ;;
  x86_64) PBS_ARCH="x86_64" ;;
  *) echo "arquitectura no soportada: $(uname -m)" >&2; exit 1 ;;
esac
ASSET="cpython-$PBS_PY+$PBS_TAG-$PBS_ARCH-apple-darwin-install_only.tar.gz"
URL="${BUSQUEDA_PAQUETE_URL:-https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG/$ASSET}"
ARCHIVO="${URL##*/}"
SUMAS_URL="${URL%/*}/SHA256SUMS"

esNuestro() { [ -f "$1/Contents/Info.plist" ] && grep -qF "<string>$IDENTIFICADOR</string>" "$1/Contents/Info.plist"; }

[ -n "$VERSION" ] || { echo "no encuentro VERSION en tooling/version.py." >&2; exit 1; }
[ "$(uname -s)" = "Darwin" ] || { echo "el paquete .app solo se construye en macOS." >&2; exit 1; }
[ -n "$PY" ] && [ -x "$PY" ] || { echo "no encuentro python3 en esta terminal." >&2; exit 1; }
FALTA="" H=""
for H in curl shasum tar sips iconutil swiftc awk; do command -v "$H" >/dev/null 2>&1 || FALTA="$FALTA $H"; done
[ -z "$FALTA" ] || { echo "faltan herramientas del sistema:$FALTA (swiftc viene con: xcode-select --install)" >&2; exit 1; }
if [ -e "$APP" ] && ! esNuestro "$APP"; then
  echo "ya hay algo en $APP y NO es un paquete nuestro. No lo toco: muévelo o renómbralo." >&2
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
CONT="$TMP/$NOMBRE.app/Contents"
mkdir -p "$CONT/MacOS" "$CONT/Resources" "$TMP/icono.iconset"

# ── Python propio: descarga fijada por versión y verificada con el SHA256SUMS publicado ──
echo "descargando Python $PBS_PY ($PBS_ARCH):"
echo "  $URL"
curl -fsSL --retry 3 -o "$TMP/python.tar.gz" "$URL"
# «<sha256>  <archivo>» por línea (con «*» antes del nombre si es binario): se busca el archivo exacto.
curl -fsSL --retry 3 -o "$TMP/SHA256SUMS" "$SUMAS_URL" || {
  echo "no pude bajar $SUMAS_URL. No armé nada." >&2; exit 1; }
SHA256="$(awk -v f="$ARCHIVO" '$2 == f || $2 == "*" f { print $1 }' "$TMP/SHA256SUMS")"
[ "$(printf '%s\n' "$SHA256" | wc -l)" -eq 1 ] && printf '%s' "$SHA256" | grep -Eq '^[0-9a-fA-F]{64}$' || {
  echo "SHA256SUMS no trae una suma válida para $ARCHIVO. No armé nada." >&2; exit 1; }
SHA256="$(printf '%s' "$SHA256" | tr -d '[:space:]')"
echo "$SHA256  $TMP/python.tar.gz" | shasum -a 256 -c - >/dev/null || {
  echo "EL SHA256 NO COINCIDE. No armé nada; el descargado se borró." >&2; exit 1; }
tar -xzf "$TMP/python.tar.gz" -C "$CONT/Resources"
PYDIST="$CONT/Resources/python/bin/python3"
[ -x "$PYDIST" ] || { echo "el runtime no trae bin/python3; no armé nada." >&2; exit 1; }
"$PYDIST" -m ensurepip --quiet 2>/dev/null || true

# ── paquetes del proyecto, dentro de la app ──
PIP="${BUSQUEDA_PIP:-$PYDIST -m pip}"
$PIP install --disable-pip-version-check --target "$CONT/Resources/pkgs" -r requirements.txt

# ── el código: copia explícita, jamás data/ ni Opportunities/ (privados) ──
mkdir -p "$CONT/Resources/app"
cp -R tooling templates docs extension requirements.txt README.md LICENSE "$CONT/Resources/app/"

# ── la ventana: tooling/ventana compilada para ESTA arquitectura (Apple Silicon o Intel), macOS 12+ ──
swiftc -O -swift-version 5 -target "$(uname -m)-apple-macos12.0" tooling/ventana/*.swift \
  -o "$CONT/MacOS/$EJECUTABLE" || { echo "no pude compilar la ventana de tooling/ventana. No armé nada." >&2; exit 1; }

# ── icono (mismo procedimiento que tooling/instalar-icono.sh) ──
"$PY" tooling/icono.py --salida "$TMP/maestro.png"
for LADO in 16 32 128 256 512; do
  sips -z "$LADO" "$LADO" "$TMP/maestro.png" --out "$TMP/icono.iconset/icon_${LADO}x${LADO}.png" >/dev/null
  DOBLE=$((LADO * 2))
  sips -z "$DOBLE" "$DOBLE" "$TMP/maestro.png" --out "$TMP/icono.iconset/icon_${LADO}x${LADO}@2x.png" >/dev/null
done
iconutil -c icns "$TMP/icono.iconset" -o "$CONT/Resources/busqueda.icns"

cat > "$CONT/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>$NOMBRE</string>
  <key>CFBundleDisplayName</key><string>$NOMBRE</string>
  <key>CFBundleIdentifier</key><string>$IDENTIFICADOR</string>
  <key>CFBundleExecutable</key><string>$EJECUTABLE</string>
  <key>CFBundleIconFile</key><string>busqueda</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST

# ── «servidor»: lo que la ventana lanza. Python propio, paquetes propios, datos de la persona en SU Mac ──
SERVIDOR="$CONT/MacOS/servidor"
{
  printf '#!/bin/sh\n'
  printf '# GENERADO por tooling/empaquetar.sh. No se edita a mano: se reconstruye.\n'
  printf 'CARPETA_DATOS=%q\n' "$CARPETA_DATOS"
  cat <<'CUERPO'
CONT="$(cd "$(dirname "$0")/.." && pwd)"
RES="$CONT/Resources"
RAIZ="$RES/app"
DATOS="$HOME/Library/Application Support/$CARPETA_DATOS"
mkdir -p "$DATOS/tmp" "$DATOS/data" "$DATOS/Opportunities" "$DATOS/recordings"
LOG_PREDETERMINADO="$DATOS/app.log"
SIN_APP="El paquete está incompleto: falta la app en su interior. Vuelve a armarlo con tooling/empaquetar.sh."
SIN_PYTHON="El paquete está incompleto: falta su Python. Vuelve a armarlo con tooling/empaquetar.sh."

# Cada dato privado apunta a la carpeta de la persona; NADA escribe dentro del .app.
export PYTHON="$RES/python/bin/python3"
export PYTHONPATH="$RES/pkgs${PYTHONPATH:+:$PYTHONPATH}"
export TMPDIR="$DATOS/tmp"
export PIPELINE_DB="$DATOS/data/pipeline.sqlite"
export PIPELINE_XLSX="$DATOS/data/pipeline.xlsx"
export PIPELINE_JS="$DATOS/data/pipeline_data.js"
export PIPELINE_SQL="$DATOS/data/pipeline.sql"
export PIPELINE_FMAP="$DATOS/data/opp_folder_map.json"
export PIPELINE_JH_TASKS="$DATOS/data/jh_tasks.json"
export OPPORTUNITIES_DIR="$DATOS/Opportunities"
export DISCOVER_TARGETS="$DATOS/data/targets.yaml"
export REPORTS_DIR="$DATOS/data/reports"
export GMAIL_STATE="$DATOS/data/gmail_state.json"
export LINKEDIN_INBOX="$DATOS/data/linkedin/inbox"
export LINKEDIN_CONNECTIONS="$DATOS/data/linkedin/Connections.csv"
export BOARD_DISCOVERY_CACHE="$DATOS/data/board_discovery.sqlite"
export PROFILES_DIR="$DATOS/data/profiles"
export CV_VARIANTS_DIR="$DATOS/data/cv/variantes"
export CV_LEGACY_VARIANTS_DIR="$DATOS/data/cv-variants"
export RECORDINGS_DIR="$DATOS/recordings"
export EVALUATIONS_DIR="$DATOS/data/evaluations"
export PHONE_STATE="$DATOS/data/phone.json"
export SAME_COMPANY_STATE="$DATOS/data/misma_empresa.json"
export MAIL_EVENTS="$DATOS/data/mail_events.json"
export DAILY_NOTICE_STATE="$DATOS/data/daily_notice.json"
export SECOND_READER_DIR="$DATOS/data/segundo_lector"
export PREFILL_DATA="$DATOS/data/postular.yaml"
export PREFILL_DIR="$DATOS/data/prellenado"
export PATH="/usr/bin:/bin:/usr/sbin:/sbin"

CUERPO
  cat "$RAIZ/tooling/ventana/servidor.sh"
} > "$SERVIDOR"
chmod 755 "$SERVIDOR"

mkdir -p "$SALIDA"
rm -rf "$APP"
mv "$TMP/$NOMBRE.app" "$APP"
touch "$APP"
echo "LISTO: $APP"
echo "  mándala como quieras (AirDrop, zip). Quien la recibe: doble clic y Listo, luego Ajustes → Privacidad y seguridad → Abrir igualmente, y Hunter abre en su propia ventana (docs/compartir.md)."
echo "  cada quien tiene sus datos en ~/Library/Application Support/$CARPETA_DATOS — la app no trae ninguno."
echo "  sin firma: en macOS Sequoia «clic derecho → Abrir» ya no funciona."
