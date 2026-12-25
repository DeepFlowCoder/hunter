#!/usr/bin/env bash
# tooling/empaquetar.sh — builds «dist/Hunter.app»: the app with its OWN Python, its own
# window (tooling/ventana, Swift over the Mac's WebKit) and packages inside, to share with
# loved ones (D5: ad hoc signature only, no Apple identity; first open is Ajustes → Privacidad y seguridad → Abrir igualmente).
#
#   sh tooling/empaquetar.sh
#
# LO CORRE QUIEN ARMA EL PAQUETE. Downloads the pinned python-build-standalone runtime from its
# GitHub release and verifies it against the hash this repository keeps in tooling/python/SHA256SUMS,
# compiles the window with swiftc (Xcode Command Line Tools) and installs requirements.txt, whose
# packages are pinned by hash and taken only as wheels, with the bundled pip. The first two need network;
# nothing is downloaded any other time. Each person's data lives in their own ~/Library/Application Support/
# «Mi búsqueda» — never inside the .app, so the bundle carries no private data.
#
# The first run of the bundle is the app's own Bienvenida: new profile, own Gmail, own
# companies. The bundle's code is a copy of this repo's tooling/, templates/ and docs/.
#
# Overrides exist for the tests (BUSQUEDA_PAQUETE_URL/SUMAS/SALIDA, BUSQUEDA_PIP) and never change
# the real behavior.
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
# The runtime's hash comes from this repository, never from the site it is downloaded from: a file changed there is
# refused instead of trusted. Bumping PBS_TAG or PBS_PY means replacing both lines of that file.
SUMAS="${BUSQUEDA_PAQUETE_SUMAS:-$RAIZ/tooling/python/SHA256SUMS}"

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

# ── Python propio: descarga fijada por versión y verificada con la suma de tooling/python/SHA256SUMS ──
# «<sha256>  <archivo>» por línea (con «*» antes del nombre si es binario): se busca el archivo exacto.
[ -f "$SUMAS" ] || { echo "no encuentro $SUMAS. No armé nada." >&2; exit 1; }
SHA256="$(awk -v f="$ARCHIVO" '$2 == f || $2 == "*" f { print $1 }' "$SUMAS")"
[ "$(printf '%s\n' "$SHA256" | wc -l)" -eq 1 ] && printf '%s' "$SHA256" | grep -Eq '^[0-9a-fA-F]{64}$' || {
  echo "$SUMAS no trae una suma válida para $ARCHIVO. No armé nada." >&2; exit 1; }
SHA256="$(printf '%s' "$SHA256" | tr -d '[:space:]')"
echo "descargando Python $PBS_PY ($PBS_ARCH):"
echo "  $URL"
curl -fsSL --retry 3 -o "$TMP/python.tar.gz" "$URL"
echo "$SHA256  $TMP/python.tar.gz" | shasum -a 256 -c - >/dev/null || {
  echo "EL SHA256 NO COINCIDE. No armé nada; el descargado se borró." >&2; exit 1; }
tar -xzf "$TMP/python.tar.gz" -C "$CONT/Resources"
PYDIST="$CONT/Resources/python/bin/python3"
[ -x "$PYDIST" ] || { echo "el runtime no trae bin/python3; no armé nada." >&2; exit 1; }

# ── Sparkle 2: el actualizador. Fijado por versión y huella en tooling/sparkle/SHA256SUMS ──
# La suma del archivo sale de ese archivo del repositorio, no de lo que se descargue. BUSQUEDA_SIN_ACTUALIZADOR
# existe solo para las pruebas sin red: arma una ventana sin Sparkle (el botón de Ajustes queda como en la
# instalación desde el proyecto).
SPARKLE_SUMAS="$RAIZ/tooling/sparkle/SHA256SUMS"
CON_SPARKLE=1
[ -z "${BUSQUEDA_SIN_ACTUALIZADOR:-}" ] || CON_SPARKLE=""
if [ -n "$CON_SPARKLE" ]; then
  SPARKLE_ARCHIVO="$(awk 'NF == 2 { print $2 }' "$SPARKLE_SUMAS")"
  SPARKLE_SHA="$(awk 'NF == 2 { print $1 }' "$SPARKLE_SUMAS")"
  [ "$(printf '%s\n' "$SPARKLE_ARCHIVO" | wc -l)" -eq 1 ] && printf '%s' "$SPARKLE_SHA" | grep -Eq '^[0-9a-f]{64}$' || {
    echo "tooling/sparkle/SHA256SUMS debe traer una sola línea «<sha256>  <archivo>». No armé nada." >&2; exit 1; }
  SPARKLE_VERSION="$(printf '%s' "$SPARKLE_ARCHIVO" | sed -n 's/^Sparkle-\(.*\)\.tar\.xz$/\1/p')"
  [ -n "$SPARKLE_VERSION" ] || { echo "no entiendo el nombre $SPARKLE_ARCHIVO en tooling/sparkle/SHA256SUMS. No armé nada." >&2; exit 1; }
  SPARKLE_URL="https://github.com/sparkle-project/Sparkle/releases/download/$SPARKLE_VERSION/$SPARKLE_ARCHIVO"
  echo "descargando Sparkle $SPARKLE_VERSION:"
  echo "  $SPARKLE_URL"
  curl -fsSL --retry 3 -o "$TMP/sparkle.tar.xz" "$SPARKLE_URL"
  echo "$SPARKLE_SHA  $TMP/sparkle.tar.xz" | shasum -a 256 -c - >/dev/null || {
    echo "EL SHA256 DE SPARKLE NO COINCIDE con tooling/sparkle/SHA256SUMS. No armé nada." >&2; exit 1; }
  mkdir "$TMP/sparkle"
  tar -xJf "$TMP/sparkle.tar.xz" -C "$TMP/sparkle" Sparkle.framework
fi

# ── paquetes del proyecto, dentro de la app ──
# An array, never one string split on spaces: BUSQUEDA_PIP names one program, and its path may hold spaces.
PIP=("$PYDIST" -m pip)
[ -z "${BUSQUEDA_PIP:-}" ] || PIP=("$BUSQUEDA_PIP")
# Also named on the line, so the bundle refuses an unhashed or source-only package even if the file loses its options.
"${PIP[@]}" install --disable-pip-version-check --require-hashes --only-binary :all: --target "$CONT/Resources/pkgs" -r requirements.txt

# ── solo lo que Hunter usa: sin pruebas, sin pip ni su instalador, sin editor, sin Tcl/Tk, sin lib2to3 ──
# Se poda DESPUÉS de instalar los paquetes (pip es del que arma, no de quien la recibe). Ningún dato ni
# código de Hunter vive en estas rutas; el límite de tamaño lo vigila tooling/probar_paquete.py.
PYLIB="$CONT/Resources/python/lib/python3.12"
rm -rf "$CONT/Resources/python/include" "$CONT/Resources/python/share" "$CONT/Resources/python/lib/pkgconfig" \
  "$CONT/Resources/python"/lib/tcl* "$CONT/Resources/python"/lib/tk* "$CONT/Resources/python"/lib/itcl* \
  "$CONT/Resources/python"/lib/thread* "$CONT/Resources/python"/lib/libtcl* "$CONT/Resources/python"/lib/libtk* \
  "$CONT/Resources/python/bin"/pip* "$CONT/Resources/python/bin"/idle* "$CONT/Resources/python/bin"/2to3* \
  "$CONT/Resources/python/bin"/pydoc* "$CONT/Resources/python/bin"/python3*-config \
  "$PYLIB/site-packages" "$PYLIB/ensurepip" "$PYLIB/idlelib" "$PYLIB/lib2to3" "$PYLIB/tkinter" \
  "$PYLIB/turtledemo" "$PYLIB/turtle.py" "$PYLIB/test" "$PYLIB/pydoc_data" "$PYLIB/config-3.12-darwin" \
  "$PYLIB/lib-dynload"/_tkinter* "$PYLIB/venv" "$PYLIB/distutils" "$PYLIB/pydoc.py"
find "$CONT/Resources/python" "$CONT/Resources/pkgs" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$CONT/Resources/pkgs" -type d \( -name tests -o -name test \) -prune -exec rm -rf {} +
rm -rf "$CONT/Resources/pkgs/bin"

# ── el código: copia explícita, jamás data/ ni Opportunities/ (privados) ──
mkdir -p "$CONT/Resources/app"
cp -R tooling templates docs extension requirements.txt README.md LICENSE "$CONT/Resources/app/"
# El programa de la ventana ya va compilado en MacOS/: sus fuentes Swift no hacen falta.
rm -rf "$CONT/Resources/app/tooling/ventana"
find "$CONT/Resources/app" -name __pycache__ -type d -prune -exec rm -rf {} +

# ── la ventana: tooling/ventana compilada para ESTA arquitectura (Apple Silicon o Intel), macOS 12+ ──
# Con Sparkle: se enlaza con swiftc solo (sin Xcode ni SwiftPM) y la app lo busca en Contents/Frameworks.
ENLACE=()
[ -z "$CON_SPARKLE" ] || ENLACE=(-F "$TMP/sparkle" -framework Sparkle -Xlinker -rpath -Xlinker @executable_path/../Frameworks)
swiftc -O -swift-version 5 -target "$(uname -m)-apple-macos12.0" tooling/ventana/*.swift ${ENLACE[@]+"${ENLACE[@]}"} \
  -o "$CONT/MacOS/$EJECUTABLE" || { echo "no pude compilar la ventana de tooling/ventana. No armé nada." >&2; exit 1; }

# ── icono (mismo procedimiento que tooling/instalar-icono.sh) ──
"$PY" -m tooling.icono --iconset "$TMP/icono.iconset"
iconutil -c icns "$TMP/icono.iconset" -o "$CONT/Resources/busqueda.icns"

if [ -n "$CON_SPARKLE" ]; then
  # Solo lo que Sparkle usa sin sandbox: sin los servicios XPC, sin encabezados ni módulos.
  mkdir -p "$CONT/Frameworks"
  ditto "$TMP/sparkle/Sparkle.framework" "$CONT/Frameworks/Sparkle.framework"
  rm -rf "$CONT/Frameworks/Sparkle.framework/Versions/B/XPCServices" "$CONT/Frameworks/Sparkle.framework/XPCServices" \
    "$CONT/Frameworks/Sparkle.framework"/Versions/B/{Headers,PrivateHeaders,Modules} \
    "$CONT/Frameworks/Sparkle.framework"/{Headers,PrivateHeaders,Modules}
  "$PY" -m tooling.sparkle_textos "$CONT/Frameworks/Sparkle.framework"
  "$PY" -m tooling.info_plist "$CONT" "$NOMBRE" "$IDENTIFICADOR" "$EJECUTABLE" --sparkle
else
  "$PY" -m tooling.info_plist "$CONT" "$NOMBRE" "$IDENTIFICADOR" "$EJECUTABLE"
fi

# ── «servidor»: lo que la ventana lanza. Python propio, paquetes propios, datos de la persona en SU Mac ──
# El guion vive en Resources y MacOS/servidor es un enlace a él: codesign exige firmar todo lo que hay en
# MacOS/, y un guion no se puede firmar solo; como recurso queda sellado igual. `$0` sigue siendo la ruta
# de MacOS/servidor, de donde el guion saca la suya.
SERVIDOR="$CONT/Resources/servidor.sh"
{
  printf '#!/bin/sh\n'
  printf '# GENERADO por tooling/empaquetar.sh. No se edita a mano: se reconstruye.\n'
  printf 'CARPETA_DATOS=%q\n' "$CARPETA_DATOS"
  # Con Sparkle, Ajustes deja la búsqueda de versión a la ventana (tooling/actualizaciones.py).
  [ -z "$CON_SPARKLE" ] || printf 'export HUNTER_ACTUALIZA=1\n'
  cat <<'CUERPO'
CONT="$(cd "$(dirname "$0")/.." && pwd)"
RES="$CONT/Resources"
RAIZ="$RES/app"
DATOS="$HOME/Library/Application Support/$CARPETA_DATOS"
mkdir -p "$DATOS/tmp" "$DATOS/data" "$DATOS/Opportunities" "$DATOS/recordings" "$DATOS/pycache"
LOG_PREDETERMINADO="$DATOS/app.log"
SIN_APP="El paquete está incompleto: falta la app en su interior. Vuelve a armarlo con tooling/empaquetar.sh."
SIN_PYTHON="El paquete está incompleto: falta su Python. Vuelve a armarlo con tooling/empaquetar.sh."
SIN_INSTALAR="Arrastra Hunter a la carpeta Aplicaciones antes de abrirlo.

Desde la imagen de disco (o desde una ubicación temporal de macOS) Hunter no enciende, porque al expulsar la imagen la app desaparecería. Arrástrala a Aplicaciones, expulsa la imagen y ábrela desde Aplicaciones."

# Abierta desde la imagen de disco (volumen de solo lectura bajo /Volumes) o desde la ruta temporal que
# macOS le da a una app recién descargada (AppTranslocation): no se enciende nada desde ahí.
case "$CONT" in
  */AppTranslocation/*) echo "$SIN_INSTALAR"; exit 1 ;;
  /Volumes/*)
    VOLUMEN="/Volumes/$(printf '%s' "$CONT" | cut -d/ -f3)"
    if /sbin/mount | grep -F " on $VOLUMEN (" | grep -q "read-only"; then echo "$SIN_INSTALAR"; exit 1; fi ;;
esac

# Cada dato privado apunta a la carpeta de la persona; NADA escribe dentro del .app.
export PYTHON="$RES/python/bin/python3"
export PYTHONPATH="$RES/pkgs${PYTHONPATH:+:$PYTHONPATH}"
export TMPDIR="$DATOS/tmp"
# La carpeta de datos, para lo que Hunter muestra de ella (la copia de la extensión, «Quitar Hunter de esta Mac»).
export HUNTER_DATOS="$DATOS"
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
export APNS_STATE="$DATOS/data/apns.json"
export SAME_COMPANY_STATE="$DATOS/data/misma_empresa.json"
export MAIL_EVENTS="$DATOS/data/mail_events.json"
export DAILY_NOTICE_STATE="$DATOS/data/daily_notice.json"
export SECOND_READER_DIR="$DATOS/data/segundo_lector"
export PREFILL_DATA="$DATOS/data/postular.yaml"
export PREFILL_DIR="$DATOS/data/prellenado"
export CV_DIR="$DATOS/data/cv"
export BANK_DIR="$DATOS/data/banco"
export SURVEY_PATH="$DATOS/data/encuesta.json"
export MEMORIA_PATH="$DATOS/data/memoria/perfil.json"
export CONTACTOS_PATH="$DATOS/data/contactos.yaml"
export TARGETING_PROFILE="$DATOS/data/targeting_profile.yaml"
export INTERVIEW_DATA_DIR="$DATOS/data"
# El .app no se escribe nunca: los .pyc van a la carpeta de la persona.
export PYTHONPYCACHEPREFIX="$DATOS/pycache"
export PATH="/usr/bin:/bin:/usr/sbin:/sbin"

# Versiones anteriores guardaban datos dentro del .app (se borran al reemplazarlo): se mudan a la
# carpeta de la persona sin sobrescribir, y el agente de la búsqueda diaria se pone al día con la
# ruta actual de la app (el servidor, si ya está encendido, se reusa sin pasar por aquí). Si algo falla,
# Hunter abre igual; los avisos van a arranque.log, que servidor.sh no trunca como app.log.
(cd "$RAIZ" && "$PYTHON" -m tooling.mudanza "$RAIZ/data" "$DATOS/data") 2>>"$DATOS/arranque.log" || true
(cd "$RAIZ" && "$PYTHON" -m tooling.daily_schedule) 2>>"$DATOS/arranque.log" || true

CUERPO
  cat "$RAIZ/tooling/ventana/servidor.sh"
} > "$SERVIDOR"
chmod 755 "$SERVIDOR"
ln -s ../Resources/servidor.sh "$CONT/MacOS/servidor"

# ── firma ad hoc de TODO el paquete, de adentro hacia afuera, con sus recursos sellados ──
# Sin identidad de Apple (D5), pero sellada: la verificación estricta detecta cualquier cambio posterior,
# y por eso el paquete no se escribe nunca después de armado. Tras podar y escribir todo; lo último que se hace.
# El ejecutable principal (MacOS/busqueda) lo firma el paquete mismo al final.
find "$TMP/$NOMBRE.app" -type f -not -path "$TMP/$NOMBRE.app/Contents/MacOS/*" > "$TMP/archivos.txt"
while IFS= read -r F; do
  if file -b "$F" | grep -q 'Mach-O'; then
    codesign --force --sign - --timestamp=none "$F" || { echo "no pude firmar $F. No armé nada." >&2; exit 1; }
  fi
done < "$TMP/archivos.txt"
# Los paquetes anidados de Sparkle (su instalador y el framework) se sellan como paquetes, de adentro hacia afuera.
if [ -n "$CON_SPARKLE" ]; then
  for B in "$TMP/$NOMBRE.app/Contents/Frameworks/Sparkle.framework/Versions/B/Updater.app" \
           "$TMP/$NOMBRE.app/Contents/Frameworks/Sparkle.framework"; do
    codesign --force --sign - --timestamp=none "$B" || { echo "no pude firmar $B. No armé nada." >&2; exit 1; }
  done
fi
codesign --force --sign - --timestamp=none "$TMP/$NOMBRE.app" || { echo "no pude firmar el paquete. No armé nada." >&2; exit 1; }
codesign --verify --deep --strict "$TMP/$NOMBRE.app" || { echo "la firma del paquete no pasa la verificación estricta. No armé nada." >&2; exit 1; }

mkdir -p "$SALIDA"
rm -rf "$APP"
mv "$TMP/$NOMBRE.app" "$APP"
touch "$APP"
echo "LISTO: $APP"
echo "  para repartirla: sh tooling/imagen.sh (imagen de disco con acceso a Aplicaciones). Quien la recibe: arrastra a Aplicaciones, doble clic y Listo, luego Ajustes → Privacidad y seguridad → Abrir igualmente (docs/compartir.md)."
echo "  cada quien tiene sus datos en ~/Library/Application Support/$CARPETA_DATOS — la app no trae ninguno."
echo "  sin firma: en macOS Sequoia «clic derecho → Abrir» ya no funciona."
