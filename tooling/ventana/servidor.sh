# Cuerpo común de «servidor», el programa que la ventana (tooling/ventana) lanza para
# encender Hunter. Cada empaquetador (empaquetar.sh, instalar-icono.sh) antepone su
# cabecera: RAIZ, PYTHON, PATH, LOG_PREDETERMINADO, SIN_APP y SIN_PYTHON (los avisos), y sus
# variables de datos.
#
# Hace lo mismo que el lanzador de siempre: `app.sh abrir` enciende la app, o reusa la que ya
# está encendida, y deja su enlace de entrada. La ventana solo muestra Hunter: no vigila ni
# apaga este servidor (salvo `--apagar`, que la actualización pide antes de reemplazar la app, también al salir
# con Cmd+Q si una ya descargada espera instalarse);
# seguirá encendido al cerrar la ventana o salir con Cmd+Q, y se apaga con «Apagar» en Hunter
# o con `sh tooling/app.sh cerrar`.
#
# El enlace de entrada es de un solo uso. El servidor lo deja un instante en un archivo privado
# (0600, en una carpeta 0700 tuya, escrito vía un temporal); app.sh lo lee, BORRA el archivo y lo
# pasa a BUSQUEDA_ABRIR, que aquí imprime por la salida estándar hacia la ventana, la única que
# lo lee. Esa salida no es el log: el log solo recibe la salida de error del servidor, sin el
# token. Si la app no enciende, las últimas líneas del log salen también hacia la ventana.
AQUI="$(cd "$(dirname "$0")" && pwd)"
# «servidor --log»: la ventana pregunta dónde está el registro (Ayuda ▸ Ver el registro) sin encender nada.
if [ "${1:-}" = "--log" ]; then echo "${BUSQUEDA_LOG:-$LOG_PREDETERMINADO}"; exit 0; fi
# «servidor --canal»: el canal de versiones que la persona eligió en Ajustes (tooling/canal.py), o nada si no ha elegido.
if [ "${1:-}" = "--canal" ]; then head -n 1 "${DATOS:-/nonexistent}/canal-versiones" 2>/dev/null; exit 0; fi
# «servidor --apagar»: lo que la actualización pide antes de reemplazar la app (el servidor corre código de dentro de ella).
if [ "${1:-}" = "--apagar" ]; then sh "$RAIZ/tooling/app.sh" cerrar; exit $?; fi
# Cómo imprime PDF app.py cuando no hay Chrome (tooling/documents.py): con el WebKit de esta misma ventana.
export BUSQUEDA_VENTANA="$AQUI/busqueda"
if [ ! -f "$RAIZ/tooling/app.sh" ]; then echo "$SIN_APP"; exit 1; fi
if [ ! -x "$PYTHON" ]; then echo "$SIN_PYTHON"; exit 1; fi
# BUSQUEDA_ABRIR solo cambia en las pruebas; en uso, `echo` entrega el enlace a la ventana.
export BUSQUEDA_ABRIR="${BUSQUEDA_ABRIR:-/bin/echo}"
# BUSQUEDA_LOG solo cambia en las pruebas.
LOG="${BUSQUEDA_LOG:-$LOG_PREDETERMINADO}"
# El log conserva los arranques anteriores (ahí queda la causa de una falla); solo se recorta a sus últimos 256 KiB.
if [ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 262144 ]; then
  # El mismo archivo, no uno nuevo: un servidor que sigue encendido conserva el suyo abierto.
  tail -c 262144 "$LOG" > "$LOG.recorte" && cat "$LOG.recorte" > "$LOG"
  rm -f "$LOG.recorte"
fi
ANTES=$(wc -c < "$LOG" 2>/dev/null || echo 0)
# El servidor sobrevive a la ventana: sin hangup si la ventana (o su sesión) termina.
trap '' HUP
# Sin `exec`: al terminar con error, este guion añade las últimas líneas del log para el aviso de la ventana.
sh "$RAIZ/tooling/app.sh" abrir 2>>"$LOG"
SALIDA=$?
if [ "$SALIDA" -ne 0 ]; then
  tail -c +"$((ANTES + 1))" "$LOG" | tail -n 8 | sed -E 's/([?&]t=)[A-Za-z0-9_-]+/\1…/g'
  echo "El detalle está en: $LOG"
fi
exit "$SALIDA"
