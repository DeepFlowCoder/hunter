#!/usr/bin/env bash
# tooling/instalar-icono.sh — pone en el Escritorio «Hunter.app», el icono de doble clic de
# la app local (tooling/app.sh), que abre Hunter en su propia ventana (tooling/ventana, Swift
# sobre el WebKit de la Mac). Sin firmar: la primera vez macOS pide «Abrir igualmente».
#
#   sh tooling/instalar-icono.sh          # lo pone (o lo reemplaza si ya es el nuestro)
#   sh tooling/instalar-icono.sh quitar   # lo saca
#
# LO CORRES TÚ, UNA VEZ, A PROPÓSITO. Es lo único de este repo que escribe fuera del repo, por eso
# no se instala solo y ningún test lo apunta al Escritorio real (BUSQUEDA_ESCRITORIO lo manda a
# un temporal). Lo que se pone con un comando se saca con otro.
#
# QUÉ CONSTRUYE: una carpeta .app mínima —Contents/MacOS/busqueda (la ventana, compilada con
# swiftc de las Xcode Command Line Tools), Contents/MacOS/servidor (un guion que enciende la app),
# Info.plist y el icono— sin Automator, sin firmar, sin instalar nada. Se tira a la papelera y no
# queda rastro.
#
# LOS TRES REQUISITOS, y dónde se resuelve cada uno (igual que en finanzas-control):
#   (a) dos doble clic no levantan dos servidores ni dos ventanas: macOS trae al frente la
#       ventana abierta, y `tooling/app.sh abrir` reconoce la app viva si se enciende desde otro lado.
#   (b) se apaga sin terminal: el botón «Apagar» de la página. La ventana solo muestra Hunter:
#       cerrarla o salir con Cmd+Q no apaga el servidor, y cerrarla solo la esconde en el Dock.
#   (c) si no arranca, lo dice: la ventana abre un diálogo con las últimas líneas que dijo la app.
#
# SE HORNEAN la ruta del repo, el python3 de esta terminal (debe tener PyYAML) y el PATH de lsof: un doble clic desde el Finder no hereda el PATH de tu terminal. Si mueves el repo o
# cambias de python, el icono lo dice en un diálogo: vuelve a correr este guion.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
ESCRITORIO="${BUSQUEDA_ESCRITORIO:-$HOME/Desktop}"
NOMBRE="Hunter"
# El icono se llamaba «Mi búsqueda.app»: instalar y quitar también sacan ese, solo si es el nuestro.
NOMBRE_VIEJO="Mi búsqueda"
EJECUTABLE="busqueda"
IDENTIFICADOR="local.job-search-as-a-process.busqueda"
APP="$ESCRITORIO/$NOMBRE.app"
APP_VIEJO="$ESCRITORIO/$NOMBRE_VIEJO.app"
PY="${PYTHON:-$(command -v python3 || true)}"

esNuestro() { [ -f "$1/Contents/Info.plist" ] && grep -qF "<string>$IDENTIFICADOR</string>" "$1/Contents/Info.plist"; }

path_lanzador() {
  local c d out=""
  for c in lsof; do
    d="$(command -v "$c" 2>/dev/null)" || continue
    d="$(dirname "$d")"
    case ":$out:" in *":$d:"*) ;; *) out="${out:+$out:}$d" ;; esac
  done
  for d in /usr/bin /bin /usr/sbin /sbin; do
    case ":$out:" in *":$d:"*) ;; *) out="${out:+$out:}$d" ;; esac
  done
  printf '%s' "$out"
}

# El Escritorio con «Escritorio y Documentos» de iCloud es una carpeta de iCloud Drive: iCloud puede
# bajar a la nube el contenido de Hunter.app y, mientras tanto, macOS no lee su icono y dibuja la
# plantilla en blanco. La marca com.apple.fileprovider.ignore#P lo deja fuera de la sincronización;
# vale solo en esta Mac (el paquete lleva sus rutas). BUSQUEDA_ICLOUD=1 fuerza la detección (tests).
escritorio_en_icloud() {
  [ "${BUSQUEDA_ICLOUD:-}" = "1" ] && return 0
  [ "$(uname -s)" = "Darwin" ] || return 1
  xattr -p com.apple.file-provider-domain-id "$ESCRITORIO" 2>/dev/null | grep -q CloudDocs
}

instalar() {
  [ -n "$PY" ] && [ -x "$PY" ] || { echo "no encuentro python3 en esta terminal." >&2; exit 1; }
  "$PY" -c 'import yaml' 2>/dev/null || {
    echo "a $PY le falta PyYAML: $PY -m pip install -r requirements.txt" >&2; exit 1; }
  local falta="" h
  for h in sips iconutil swiftc; do command -v "$h" >/dev/null 2>&1 || falta="$falta $h"; done
  [ -z "$falta" ] || { echo "faltan herramientas del sistema:$falta (swiftc viene con: xcode-select --install)" >&2; exit 1; }
  [ -d "$ESCRITORIO" ] || { echo "no existe el Escritorio: $ESCRITORIO" >&2; exit 1; }
  if [ -e "$APP" ] && ! esNuestro "$APP"; then
    echo "ya hay algo en $APP y NO es este icono. No lo toco: muévelo o renómbralo." >&2
    exit 1
  fi

  TMP="$(mktemp -d)"
  trap 'rm -rf "$TMP"' EXIT
  CONT="$TMP/$NOMBRE.app/Contents"
  mkdir -p "$CONT/MacOS" "$CONT/Resources" "$TMP/icono.iconset"

  # ── la ventana: tooling/ventana compilada para ESTA arquitectura, macOS 12+ ──
  swiftc -O -swift-version 5 -target "$(uname -m)-apple-macos12.0" tooling/ventana/*.swift \
    -o "$CONT/MacOS/$EJECUTABLE" || { echo "no pude compilar la ventana de tooling/ventana." >&2; exit 1; }

  # ── icono: tooling/icono.py → los diez tamaños → .icns ──
  "$PY" tooling/icono.py --iconset "$TMP/icono.iconset"
  iconutil -c icns "$TMP/icono.iconset" -o "$CONT/Resources/busqueda.icns"

  "$PY" tooling/info_plist.py "$CONT" "$NOMBRE" "$IDENTIFICADOR" "$EJECUTABLE"

  SERVIDOR="$CONT/MacOS/servidor"
  {
    printf '#!/bin/sh\n'
    printf '# GENERADO por tooling/instalar-icono.sh. No se edita a mano: se reinstala.\n'
    printf 'RAIZ=%q\n' "$RAIZ"
    printf 'PYTHON=%q\n' "$PY"
    printf 'PATH=%q\n' "$(path_lanzador)"
    printf 'export PATH PYTHON\n'
    cat <<'CUERPO'
LOG_PREDETERMINADO="${TMPDIR:-/tmp}/busqueda-app.log"
SIN_APP="No encuentro el repo donde estaba al instalar el icono:

$RAIZ

Se movió o se borró. Corre de nuevo tooling/instalar-icono.sh desde la ruta nueva."
SIN_PYTHON="No encuentro python3 donde estaba al instalar el icono:

$PYTHON

Corre de nuevo tooling/instalar-icono.sh desde la terminal."
CUERPO
    cat "$RAIZ/tooling/ventana/servidor.sh"
  } > "$SERVIDOR"
  chmod 755 "$SERVIDOR"

  local excluido=""
  if escritorio_en_icloud; then
    xattr -w 'com.apple.fileprovider.ignore#P' 1 "$TMP/$NOMBRE.app" \
      || { echo "no pude marcar el paquete como excluido de iCloud." >&2; exit 1; }
    excluido=1
  fi
  rm -rf "$APP"
  mv "$TMP/$NOMBRE.app" "$APP"
  touch "$APP"
  quitar_viejo
  echo "LISTO: $APP"
  [ -z "$excluido" ] || echo "  el Escritorio es de iCloud: el icono quedó excluido de la sincronización (solo en esta Mac), para que iCloud no lo baje a la nube."
  echo "  doble clic abre «${NOMBRE}» en su propia ventana; para apagarla, el botón «Apagar» de la página."
  echo "  primera vez: doble clic, Listo, y Ajustes del Sistema → Privacidad y seguridad → Abrir igualmente (en macOS 12 a 14 también sirve clic derecho → Abrir)."
  echo "  para sacarlo: sh tooling/instalar-icono.sh quitar"
}

quitar_viejo() {
  [ -e "$APP_VIEJO" ] || return 0
  if esNuestro "$APP_VIEJO"; then
    rm -rf "$APP_VIEJO"
    echo "QUITADO el icono viejo: $APP_VIEJO"
  else
    echo "en $APP_VIEJO hay algo que NO es este icono. No lo toco." >&2
  fi
}

quitar() {
  quitar_viejo
  if [ ! -e "$APP" ]; then echo "no hay nada que quitar en $APP"; return 0; fi
  if ! esNuestro "$APP"; then echo "lo que hay en $APP NO es este icono. No lo toco." >&2; return 1; fi
  rm -rf "$APP"
  echo "QUITADO: $APP"
}

case "${1:-instalar}" in
  instalar) [ -z "${2:-}" ] || { echo "uso: sh tooling/instalar-icono.sh [quitar]"; exit 2; }; instalar ;;
  quitar) quitar ;;
  *) echo "uso:"; echo "  sh tooling/instalar-icono.sh"; echo "  sh tooling/instalar-icono.sh quitar"; exit 2 ;;
esac
