# Cuerpo común de «servidor», el programa que la ventana (tooling/ventana) lanza para
# encender Hunter. Cada empaquetador (empaquetar.sh, instalar-icono.sh) antepone su
# cabecera: RAIZ, PYTHON, PATH, LOG_PREDETERMINADO, SIN_APP y SIN_PYTHON (los avisos), y sus
# variables de datos.
#
# Hace lo mismo que el lanzador de siempre: `app.sh abrir` enciende la app, o reusa la que ya
# está encendida, y deja su enlace de entrada. La ventana solo muestra Hunter: no vigila ni
# apaga este servidor; seguirá encendido al cerrar la ventana o salir con Cmd+Q, y se apaga
# con «Apagar» en Hunter o con `sh tooling/app.sh cerrar`.
#
# El enlace de entrada es de un solo uso. El servidor lo deja un instante en un archivo privado
# (0600, en una carpeta 0700 tuya, escrito vía un temporal); app.sh lo lee, BORRA el archivo y lo
# pasa a BUSQUEDA_ABRIR, que aquí imprime por la salida estándar hacia la ventana, la única que
# lo lee. Esa salida no es el log: el log solo recibe la salida de error del servidor, sin el
# token. Si la app no enciende, las últimas líneas del log salen también hacia la ventana.
AQUI="$(cd "$(dirname "$0")" && pwd)"
# Cómo imprime PDF app.py cuando no hay Chrome (tooling/documents.py): con el WebKit de esta misma ventana.
export BUSQUEDA_VENTANA="$AQUI/busqueda"
if [ ! -f "$RAIZ/tooling/app.sh" ]; then echo "$SIN_APP"; exit 1; fi
if [ ! -x "$PYTHON" ]; then echo "$SIN_PYTHON"; exit 1; fi
# BUSQUEDA_ABRIR solo cambia en las pruebas; en uso, `echo` entrega el enlace a la ventana.
export BUSQUEDA_ABRIR="${BUSQUEDA_ABRIR:-/bin/echo}"
# BUSQUEDA_LOG solo cambia en las pruebas.
LOG="${BUSQUEDA_LOG:-$LOG_PREDETERMINADO}"
: > "$LOG"
# El servidor sobrevive a la ventana: sin hangup si la ventana (o su sesión) termina.
trap '' HUP
# Sin `exec`: al terminar con error, este guion añade las últimas líneas del log para el aviso de la ventana.
sh "$RAIZ/tooling/app.sh" abrir 2>>"$LOG"
SALIDA=$?
if [ "$SALIDA" -ne 0 ]; then
  tail -n 8 "$LOG" | sed -E 's/([?&]t=)[A-Za-z0-9_-]+/\1…/g'
  echo "El detalle está en: $LOG"
fi
exit "$SALIDA"
