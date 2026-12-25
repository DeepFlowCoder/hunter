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
# NO LEVANTA DOS SERVIDORES. «Esta app» es esta instalación: el servidor cuyo directorio de trabajo
# es RAIZ. Si el puerto lo tiene OTRA Hunter (la del proyecto y la descargada comparten línea de
# comando), `abrir` se niega sin señales y `cerrar` no la apaga. Si el puerto ya lo tiene ESTA app, `abrir` le pide una entrada nueva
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
# Same pattern as finanzas-control's ops/app.sh. BUSQUEDA_ABRIR changes in the tests (otherwise
# every run would open a real browser for whoever runs it) and in the window, which asks for `salida`.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$RAIZ"
PUERTO="${BUSQUEDA_PUERTO:-18094}"   # el mismo número que app.PORT (lo comprueba una prueba)
# Hasta Hunter 1.0 la app escuchaba en el 8094, que finco fija para su hogar. Quien abre sin
# elegir puerto mueve a esa app vieja; BUSQUEDA_MUDANZA_DESDE existe solo para las pruebas, porque
# con BUSQUEDA_PUERTO puesto (como en ellas) nunca se toca el 8094 de nadie.
DESDE="${BUSQUEDA_MUDANZA_DESDE:-}"
if [ -z "$DESDE" ] && [ -z "${BUSQUEDA_PUERTO:-}" ]; then DESDE=8094; fi
PY="${PYTHON:-python3}"
ABRIR="${BUSQUEDA_ABRIR:-open}"
DIR_ENTRADA="${TMPDIR:-/tmp}"
DIR_ENTRADA="${DIR_ENTRADA%/}/busqueda-app-$(id -u)-$PUERTO"
ENTRADA="$DIR_ENTRADA/entrada"
# The form window's credential (formulario_ui.py): the app leaves it beside the entry file and only Hunter's window, which
# exports BUSQUEDA_VENTANA, receives it, as `&v=` on the same link; a browser never sees it.
CLAVE_VENTANA="$DIR_ENTRADA/entrada-ventana"
POLL_PID=""

# Prefijo para lanzar python: "arch -arm64" en Apple Silicon si ese python arranca así; si no, nada.
nativo() {
  if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = "1" ] && command -v arch >/dev/null 2>&1 \
     && arch -arm64 "$PY" -c 'import yaml' >/dev/null 2>&1; then
    echo "arch -arm64"
  fi
}

quien() { lsof -nP -tiTCP:"${1:-$PUERTO}" -sTCP:LISTEN 2>/dev/null || true; }

# Carpeta de cada Hunter que escucha en el puerto, una por línea: su línea de comando dice que es
# una Hunter y su directorio de trabajo (app.sh hace cd a RAIZ antes de lanzarla) dice de cuál;
# todas usan la misma línea de comando, así que ella sola no distingue. Sin locale UTF-8 (como
# cuando el Dock abre Hunter) lsof escribe cada byte no ASCII como \xNN, y `printf %b` los vuelve
# a su carácter; con locale UTF-8 ya vienen crudos y `printf %b` los deja igual.
hunters() {
  local pid dir
  for pid in $(quien "${1:-$PUERTO}"); do
    ps -o command= -p "$pid" 2>/dev/null | grep -Eq -- '(tooling/app\.py|-m tooling\.app) --app( |$)' || continue
    dir="$(lsof -nP -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1)"
    printf '%b\n' "$dir"
  done
}

esNuestro() { hunters "${1:-}" | grep -Fxq -- "$RAIZ"; }

# ¿Lo que escucha es OTRA Hunter? Imprime su carpeta.
otraHunter() { local d; d="$(hunters "${1:-}" | head -n 1)"; [ -n "$d" ] && echo "$d"; }

avisarOtraHunter() { echo "Otra Hunter está encendida en esta Mac ($1). Apágala en su Ajustes → Apagar Hunter y abre esta de nuevo." >&2; }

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
  local puerto="${1:-$PUERTO}" pids otra
  pids="$(quien "$puerto")"
  if [ -n "$pids" ]; then
    if ! esNuestro "$puerto"; then
      if otra="$(otraHunter "$puerto")"; then
        avisarOtraHunter "$otra"
        echo "No la apago desde aquí." >&2
        return 1
      fi
      echo "el puerto $puerto lo tiene OTRO proceso (PID $pids): no lo apago." >&2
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
  rm -f "${DIR_ENTRADA%-*}-$puerto/entrada" "${DIR_ENTRADA%-*}-$puerto/entrada-ventana"
  if [ -n "$(quien "$puerto")" ]; then
    echo "NO SE APAGÓ: el puerto $puerto sigue ocupado (PID $(quien "$puerto"))." >&2
    return 1
  fi
  echo "APAGADA: puerto $puerto cerrado."
}

# Mudanza del 8094: solo si lo tiene ESTA app; un proceso ajeno ahí no se toca ni se menciona.
mudar() {
  [ -n "$DESDE" ] && [ "$DESDE" != "$PUERTO" ] || return 0
  [ -n "$(quien "$DESDE")" ] && esNuestro "$DESDE" || return 0
  echo "Hunter ahora usa el puerto $PUERTO (antes $DESDE). Apago la app que estaba en el $DESDE."
  cerrar "$DESDE"
}

limpiar() {
  if [ -n "$POLL_PID" ]; then kill "$POLL_PID" 2>/dev/null || true; fi
  cerrar >/dev/null 2>&1 || true
}

# Espera la entrada (la app la crea al escuchar), la lee, la BORRA y abre el navegador.
# Si no aparece, lo DICE: un navegador contra un puerto muerto es una página en blanco.
esperarYEntrar() {
  local i t v url
  for i in $(seq 1 100); do
    if [ -s "$ENTRADA" ]; then
      t="$(cat "$ENTRADA")"
      rm -f "$ENTRADA"
      v=""
      if [ -n "${BUSQUEDA_VENTANA:-}" ] && [ -s "$CLAVE_VENTANA" ]; then v="&v=$(cat "$CLAVE_VENTANA")"; fi
      rm -f "$CLAVE_VENTANA"
      url="http://127.0.0.1:$PUERTO/entrar?t=$t$v"
      # `salida` writes the link with the shell's own printf to standard output, the pipe Hunter's window reads:
      # a program handed it as an argument would carry both credentials where the same user's `ps` can read them.
      if [ "$ABRIR" = "salida" ]; then printf '%s\n' "$url"; return $?; fi
      "$ABRIR" "$url"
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
    mudar || exit 1
    if [ -n "$(quien)" ]; then
      if esNuestro; then
        rm -f "$ENTRADA" "$CLAVE_VENTANA"
        kill -USR2 $(quien)
        echo "ya estaba encendida (PID $(quien)). Entro de nuevo."
        esperarYEntrar
        exit $?
      fi
      if otra="$(otraHunter)"; then avisarOtraHunter "$otra"; exit 1; fi
      echo "el puerto $PUERTO lo tiene OTRO proceso (PID $(quien)). No lo mato a ciegas:"
      echo "  ps -o command= -p $(quien)"
      exit 1
    fi
    NATIVO="$(nativo)"
    $NATIVO "$PY" -c 'import yaml' 2>/dev/null || {
      echo "a $PY le falta PyYAML: $PY -m pip install -r requirements.txt" >&2; exit 1; }
    rm -f "$ENTRADA" "$CLAVE_VENTANA"
    trap limpiar EXIT INT TERM
    esperarYEntrar &
    POLL_PID=$!
    echo "LA APP: se abre sola en el navegador (127.0.0.1:$PUERTO).${NATIVO:+ Python nativo arm64.}"
    echo "para apagarla: el botón «Apagar» de la página, Ctrl-C aquí, o sh tooling/app.sh cerrar"
    $NATIVO "$PY" -m tooling.app --app --puerto "$PUERTO" --entrada "$ENTRADA"
    ;;
  estado)
    P="$(quien)"
    if [ -z "$P" ]; then
      echo "apagada: nadie escucha en el puerto $PUERTO"
    elif esNuestro; then
      echo "ENCENDIDA: puerto $PUERTO, PID $P"
    elif otra="$(otraHunter)"; then
      echo "OCUPADO POR OTRA HUNTER: puerto $PUERTO, PID $P ($otra)"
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
