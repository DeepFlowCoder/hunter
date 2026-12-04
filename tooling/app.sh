#!/usr/bin/env bash
# tooling/app.sh — la app local en UNA línea: encenderla y entrar, ver si está, apagarla.
#
#   sh tooling/app.sh abrir     # enciende (o reusa la encendida) y abre el navegador ya dentro
#   sh tooling/app.sh estado
#   sh tooling/app.sh cerrar
#
# LA ENTRADA ES DE UN SOLO USO Y SOLO LA VE EL NAVEGADOR. tooling/app.py la crea al escuchar y la
# deja en un archivo 0600 dentro de un directorio 0700 tuyo; este guion la lee, BORRA el archivo y
# abre http://127.0.0.1:<puerto>/entrar?t=<entrada>. No se imprime en ninguna terminal. Lo que
# queda abierto, dicho: el instante en que `open` la lleva en sus argumentos (un solo uso, 2 min).
#
# NO LEVANTA DOS SERVIDORES. Si el puerto ya lo tiene ESTA app, `abrir` le pide una entrada nueva
# (SIGUSR2) y solo abre el navegador. Si lo tiene otro proceso, se niega y dice quién.
#
# APAGAR: el botón «Apagar» de la página, Ctrl-C aquí, o `cerrar`. `cerrar` mira solo el
# LISTENER (un lsof a secas también trae las conexiones del navegador), manda TERM antes que KILL
# y comprueba: si el puerto sigue tomado lo dice y sale ≠ 0.
#
# EN APPLE SILICON, PYTHON NATIVO. El doble clic del icono puede correr este guion bajo Rosetta
# (emulación Intel) y entonces python3, aunque sea universal, también arranca emulado y varias
# veces más lento. `sysctl hw.optional.arm64` vale 1 en Apple Silicon aunque el proceso esté
# traducido (`uname -m` no sirve: dice x86_64); si este python arranca como arm64, se lanza con
# `arch -arm64`. En Intel, o con un python solo Intel, se lanza como siempre. `abrir` dice cuál.
#
# Mismo patrón que ops/app.sh de finanzas-control. BUSQUEDA_ABRIR existe solo para las pruebas
# (si no, cada corrida le abriría un navegador de verdad a quien la corre).
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"
PUERTO="${BUSQUEDA_PUERTO:-8094}"
PY="${PYTHON:-python3}"
ABRIR="${BUSQUEDA_ABRIR:-open}"
DIR_ENTRADA="${TMPDIR:-/tmp}"
DIR_ENTRADA="${DIR_ENTRADA%/}/busqueda-app-$(id -u)-$PUERTO"
ENTRADA="$DIR_ENTRADA/entrada"
POLL_PID=""

# Prefijo para lanzar python: "arch -arm64" en Apple Silicon si ese python arranca así; si no, nada.
nativo() {
  if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = "1" ] && command -v arch >/dev/null 2>&1 \
     && arch -arm64 "$PY" -c 'import yaml' >/dev/null 2>&1; then
    echo "arch -arm64"
  fi
}

quien() { lsof -nP -tiTCP:"$PUERTO" -sTCP:LISTEN 2>/dev/null || true; }

# ¿El que escucha es ESTA app? Se le pregunta al proceso por su línea de comando.
esNuestro() {
  local pid
  for pid in $(quien); do
    ps -o command= -p "$pid" 2>/dev/null | grep -Eq -- 'tooling/app\.py --app( |$)' && return 0
  done
  return 1
}

# La ventana de Hunter (BUSQUEDA_VENTANA) imprime los PDF cuando no hay Chrome; el servidor, que
# puede haberse encendido antes desde otra terminal, la encuentra en este archivo (documents._motor).
anotarVentana() {
  [ -n "${BUSQUEDA_VENTANA:-}" ] || return 0
  # Each open writes its own temporary (two opens at once must not share one), and a failure here
  # must not keep Hunter from opening: without the marker only the WebKit PDF fallback is lost.
  ( umask 077
    tmp="$(mktemp "$DIR_ENTRADA/ventana.XXXXXX")" || exit 1
    printf '%s' "$BUSQUEDA_VENTANA" > "$tmp" && mv -f "$tmp" "$DIR_ENTRADA/ventana" || { rm -f "$tmp"; exit 1; }
  ) 2>/dev/null || true
}

cerrar() {
  local pids; pids="$(quien)"
  if [ -n "$pids" ]; then
    if ! esNuestro; then
      echo "el puerto $PUERTO lo tiene OTRO proceso (PID $pids): no lo apago." >&2
      return 1
    fi
    kill $pids 2>/dev/null || true
    local intentos=0 vivos="$pids" pid
    while [ -n "$vivos" ] && [ "$intentos" -lt 30 ]; do
      sleep 0.1
      vivos=""
      for pid in $pids; do kill -0 "$pid" 2>/dev/null && vivos="$vivos $pid"; done
      intentos=$((intentos + 1))
    done
    [ -z "$vivos" ] || kill -KILL $vivos 2>/dev/null || true
  fi
  rm -f "$ENTRADA"
  if [ -n "$(quien)" ]; then
    echo "NO SE APAGÓ: el puerto $PUERTO sigue ocupado (PID $(quien))." >&2
    return 1
  fi
  echo "APAGADA: puerto $PUERTO cerrado."
}

limpiar() {
  if [ -n "$POLL_PID" ]; then kill "$POLL_PID" 2>/dev/null || true; fi
  cerrar >/dev/null 2>&1 || true
}

# Espera la entrada (la app la crea al escuchar), la lee, la BORRA y abre el navegador.
# Si no aparece, lo DICE: un navegador contra un puerto muerto es una página en blanco.
esperarYEntrar() {
  local i t
  for i in $(seq 1 100); do
    if [ -s "$ENTRADA" ]; then
      t="$(cat "$ENTRADA")"
      rm -f "$ENTRADA"
      "$ABRIR" "http://127.0.0.1:$PUERTO/entrar?t=$t"
      return $?
    fi
    sleep 0.1
  done
  echo "NO ARRANCÓ: la app no dejó su entrada en 10 s (mira el error de arriba)." >&2
  return 1
}

case "${1:-}" in
  abrir)
    [ -z "${2:-}" ] || { echo "abrir no lleva nada más."; exit 2; }
    mkdir -p "$DIR_ENTRADA"
    chmod 700 "$DIR_ENTRADA"
    anotarVentana
    if [ -n "$(quien)" ]; then
      if esNuestro; then
        rm -f "$ENTRADA"
        kill -USR2 $(quien)
        echo "ya estaba encendida (PID $(quien)). Entro de nuevo."
        esperarYEntrar
        exit $?
      fi
      echo "el puerto $PUERTO lo tiene OTRO proceso (PID $(quien)). No lo mato a ciegas:"
      echo "  ps -o command= -p $(quien)"
      exit 1
    fi
    NATIVO="$(nativo)"
    $NATIVO "$PY" -c 'import yaml' 2>/dev/null || {
      echo "a $PY le falta PyYAML: $PY -m pip install -r requirements.txt" >&2; exit 1; }
    rm -f "$ENTRADA"
    trap limpiar EXIT INT TERM
    esperarYEntrar &
    POLL_PID=$!
    echo "LA APP: se abre sola en el navegador (127.0.0.1:$PUERTO).${NATIVO:+ Python nativo arm64.}"
    echo "para apagarla: el botón «Apagar» de la página, Ctrl-C aquí, o sh tooling/app.sh cerrar"
    $NATIVO "$PY" tooling/app.py --app --puerto "$PUERTO" --entrada "$ENTRADA"
    ;;
  estado)
    P="$(quien)"
    if [ -z "$P" ]; then
      echo "apagada: nadie escucha en el puerto $PUERTO"
    elif esNuestro; then
      echo "ENCENDIDA: puerto $PUERTO, PID $P"
    else
      echo "OCUPADO POR OTRO: puerto $PUERTO, PID $P (no es esta app)"
    fi
    ;;
  cerrar) cerrar ;;
  *)
    echo "uso:"
    echo "  sh tooling/app.sh abrir"
    echo "  sh tooling/app.sh estado"
    echo "  sh tooling/app.sh cerrar"
    exit 2
    ;;
esac
