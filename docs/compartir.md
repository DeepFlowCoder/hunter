# Compartir la app con tu gente (sin terminal, sin firma de Apple)

Un paquete `.app` con su propio Python, los paquetes del proyecto y su ventana
adentro, dentro de una imagen de disco: quien lo recibe no instala nada, solo lo
arrastra a Aplicaciones. Lleva una firma local («ad hoc») de todo el paquete, con
sus recursos sellados, pero no la de Apple, así que la primera apertura pide un
permiso en Ajustes del Sistema, una sola vez (abajo, paso a paso para macOS Sequoia).

El paquete pesa 65 MB o menos en disco: no lleva pytest, pygments, pip, ensurepip,
idlelib, Tcl/Tk ni lib2to3. `tooling/probar_paquete.py` lo comprueba (con la firma
estricta y la portada) en cada versión. Su `Info.plist` lleva la versión de
`tooling/version.py`, macOS 12 como mínimo, el español como idioma (con su
`es.lproj`, para que los controles de la Mac, como el botón de elegir archivo,
salgan en español), la categoría y los derechos; `tooling/info_plist.py` lo escribe
para los dos empaquetadores.

## Versiones descargables (GitHub)

Quien mantiene el repositorio publica una versión subiendo una etiqueta que coincide con
`tooling/version.py` (por ejemplo `v1.1` para `VERSION = "1.1"`):

```sh
git tag v1.1 && git push origin v1.1
```

GitHub Actions (`.github/workflows/version.yml`) corre las pruebas, revisa la tabla de precios de IA
(`tooling/notas_version.py`: se niega a publicar si los precios de `providers.py` se verificaron hace más de
45 días o falta el de un modelo), arma `Hunter.app` en un runner Apple Silicon y en uno Intel, y publica
`Hunter-apple-silicon.dmg`, `Hunter-intel.dmg` (cada una con la app y un acceso a Aplicaciones, armada con
`tooling/imagen.sh`), `SHA256SUMS` y notas en español. Antes de publicar, el flujo arranca el paquete armado
en cada chip y pide su portada (`tooling/probar_paquete.py`). Cada persona descarga la imagen de su Mac; la
página pública ofrece un botón por chip y destaca Apple Silicon.

**Notas «Qué hay de nuevo»:** cada versión lleva sus notas, en español y para personas, en
`docs/novedades/<versión>.md` (una sección `## Qué hay de nuevo` con viñetas). Sin ese archivo el flujo falla
y no publica. Se escriben antes de subir la etiqueta.

**Actualizar con un clic:** en la app descargable, **Ajustes → Buscar versión nueva** (o el mismo comando del menú
Hunter) abre el diálogo de Sparkle 2 en español con «Qué hay de nuevo». Solo consulta cuando se presiona; nada se
descarga ni se instala sin otro clic en «Instalar actualización» y «Instalar y reiniciar», que apaga el servidor,
reemplaza la app y abre la nueva; los datos, que viven fuera de la app, no se tocan. Si cierras el diálogo con la
actualización ya descargada, Sparkle la instala al salir de Hunter (Cmd+Q); es la única vez que salir apaga el servidor. Sparkle viene fijado por versión y
huella en `tooling/sparkle/SHA256SUMS`. Cada versión publica `lista-apple-silicon.xml` y `lista-intel.xml`, firmadas con
la llave de actualizaciones de Hunter: su parte pública está en `tooling/actualizaciones.py`; la privada es el secreto
`HUNTER_LLAVE_ACTUALIZACIONES` del repositorio público, nunca vive en el código y debe tener un respaldo propio (si se
pierde, ningún Hunter con esa clave pública vuelve a actualizarse). Al publicar la versión, el flujo vuelve a
desplegar la página, que sirve esas listas en `actualizaciones/`. Desde la instalación del proyecto el botón sigue
consultando a GitHub y enlaza la página de la versión; no descarga ni instala nada.

**Canales Estable y Prueba:** en la app descargable (no desde el teléfono), **Ajustes → Canal de versiones** deja
elegir entre «Estable» (las versiones publicadas) y «Prueba» (también las anticipadas). Cambiar de canal nunca
instala una versión anterior y no consulta nada por sí solo. La elección vive en la carpeta de datos de la persona
(`canal-versiones`, una palabra: la lee `tooling/canal.py` y la ventana, con `servidor --canal`), así que sobrevive a
cada actualización; sin elección empieza en Estable, y una versión de prueba recién instalada empieza en Prueba. La
ventana pasa a Sparkle los canales permitidos (`allowedChannels`).

Una versión de prueba se publica a propósito: la versión de `tooling/version.py` es `<X.Y>-prueba.<N>` (por ejemplo
`1.3-prueba.1`), la etiqueta es `v1.3-prueba.1` y sus notas van en `docs/novedades/1.3-prueba.1.md`. El flujo la
marca como *prerelease* en GitHub, así que el botón «Descargar» de la página (`releases/latest`) y la consulta de la
instalación del proyecto siguen dando solo la estable. Sparkle compara `CFBundleVersion` y `<sparkle:version>`, y su
comparador ignora todo lo que sigue a un guion: por eso ambos llevan `1.3.prueba.1` (`version.sparkle_version`), con
el orden 1.2 < 1.3.prueba.1 < 1.3.prueba.2 < 1.3. Cada versión publica por chip una lista firmada con la estable más
nueva (un `<item>` sin canal) y, solo si es más nueva, la de prueba con `<sparkle:channel>prueba</sparkle:channel>`;
`tooling/lista_versiones.py` toma la que esta versión no reemplaza de la lista de la versión publicada antes
(`--previa`). La página sirve las listas de la versión más reciente, estable o de prueba, y Estable nunca se queda con una
lista que solo traiga una de prueba. Pasar de Prueba a Estable estando en una versión de prueba no ofrece nada hasta
que salga una estable más nueva.

## Armar el paquete a mano (tú, una vez por versión)

Quien arma necesita `swiftc` (Herramientas de línea de comandos de Xcode:
`xcode-select --install`), `curl`, `awk` y `shasum`. Quien solo abre el paquete
no necesita nada de eso.

```sh
sh tooling/empaquetar.sh
```

El guion descarga un Python 3.12 fijado por versión (python-build-standalone,
desde su release de GitHub) y lo verifica con el SHA256 publicado junto a él,
instala `requirements.txt` con el pip de ese Python y copia el código
(`tooling/`, `templates/`, `docs/`, `extension/`). Nunca copia `data/`, `Opportunities/` ni
`recordings/`: **el paquete no lleva ni un dato tuyo**. Queda en
`dist/Hunter.app` (ignorado por git).

Los tres pasos de red (el runtime, Sparkle y los paquetes) solo pasan cuando corres el
guion; `BUSQUEDA_SIN_ACTUALIZADOR=1` arma sin Sparkle (lo usan las pruebas, sin red). Si el SHA256 no coincide, no arma nada.

## Quien la recibe

1. Abre la imagen de disco y **arrastra Hunter a Aplicaciones**; expulsa la imagen. Si abre Hunter desde la
   imagen (o desde la ruta temporal que macOS da a una app recién descargada), Hunter no enciende y pide
   arrastrarlo primero.
2. **Ábrela con doble clic desde Aplicaciones.** En macOS Sequoia (15) y posteriores sale
   «Hunter no se abrió» y solo ofrece *Listo* o *Mover a la papelera*: pulsa
   **Listo**. En Sequoia ya no sirve «clic derecho → Abrir» para apps sin firma.
3. Abre **Ajustes del Sistema → Privacidad y seguridad** y baja hasta
   *Seguridad*. Verás «“Hunter” fue bloqueada para proteger tu Mac»: pulsa
   **Abrir igualmente**, escribe la contraseña de tu Mac y pulsa **Abrir
   igualmente** otra vez. El botón aparece solo después de intentar abrirla y
   dura cerca de una hora; si ya no está, repite el paso 2.
   Se hace una sola vez: después abre con doble clic.
   (En macOS 12 a 14, «clic derecho → Abrir → Abrir» también funciona.)
4. La app abre su **Bienvenida**: elegir su país y ciudades, crear el perfil
   propio (qué puestos busca esa persona, sueldo), las empresas de ejemplo para
   empezar y, si quiere, su propio Gmail con su propio proyecto de Google
   (**Fuentes → Gmail → Guía paso a paso**, o `docs/gmail.md`). Nada tuyo
   viaja con la app. La versión de Hunter se ve al final de **Ajustes**.
5. **Opcional: una llave de IA.** Hunter funciona sin ninguna: califica solo con
   reglas. Si quiere que Claude (Anthropic) o DeepSeek lean las vacantes,
   cada persona pone su propia llave en **Ajustes → Claude y gastos**; se
   guarda en su Llavero y nunca viaja con la app ni se pide en la Bienvenida.
   Gasta como máximo US$1 al día mientras no cambie el presupuesto.

Sus datos viven en su Mac, en `~/Library/Application Support/Mi búsqueda/` (la
carpeta conserva el nombre anterior de la app para que nada se migre), y
su llave de Gmail en su propio Llavero. **Esta versión no
guarda nada dentro de `Hunter.app`**: el CV (`data/cv`), el banco de historias
(`data/banco`), la encuesta, los contactos a mano y el modelo de transcripción
van a esa carpeta, así que reemplazar o borrar la app no toca lo que ya está ahí. Los archivos
compilados de Python también van ahí (`pycache`), y el paquete no se escribe
nunca. Cada ruta tiene su variable de entorno (`CV_DIR`, `BANK_DIR`,
`SURVEY_PATH`, `CONTACTOS_PATH`, `INTERVIEW_DATA_DIR`…): las pone la cabecera
de `servidor` en `tooling/empaquetar.sh`; `daily_schedule.DATA_ENV` lleva las rutas
(y `BUNDLE_ENV` las bibliotecas del paquete) al agente de la búsqueda diaria.

**Si venías de una versión (1.0) que guardaba datos dentro de la app:** al abrir la
versión nueva, Hunter mueve lo que encuentre en el `data` de *ese* paquete a la
carpeta de arriba, sin sobrescribir. Si el archivo ya existe, deja el tuyo y
guarda el del paquete al lado, con el sufijo `.del-paquete`; los avisos quedan
en `arranque.log`. Solo ve el paquete que abre: **antes de reemplazar la
versión 1.0, conserva la app anterior** (o copia su
`Contents/Resources/app/data` a la carpeta de datos, sin reemplazar nada: si ya
existe un archivo con ese nombre, guarda el de la app anterior con otro nombre)
hasta ver tu CV y tus historias en la nueva.

La búsqueda diaria (Fuentes) es un agente de launchd que lleva la ruta de las
bibliotecas del paquete y la asociación a Hunter (`AssociatedBundleIdentifiers`)
para que macOS pueda mostrarla como «Hunter» en Ítems de inicio; la etiqueta no
cambia y lo que muestre depende de la versión de macOS. Si mueves la
app a otra carpeta, el siguiente arranque corrige la ruta del agente; si el
servidor seguía encendido al moverla, usa **Ajustes → Apagar Hunter** y ábrela de nuevo
antes de volver a activar la búsqueda diaria.

**Ajustes → Apagar Hunter** solo cierra el servidor; no apaga la búsqueda diaria,
que sigue corriendo a las 6:30.

**Ajustes → Quitar Hunter de esta Mac** apaga la búsqueda diaria, ofrece borrar las llaves de Hunter del
Llavero (Gmail, Claude y DeepSeek) con una confirmación aparte, y muestra la carpeta de datos con un botón
para abrirla. **Nunca borra tus datos**: esa carpeta la tiras tú. Después de usarlo, apaga Hunter y
arrastra la app a la papelera; tirar la app sin quitarla antes deja el agente en Ítems de inicio.

**La extensión de Chrome:** **Mis datos → Mostrar la carpeta de la extensión** abre en el Finder
`Extensión de Chrome`, dentro de la carpeta de datos: una copia de `extension/` que cada arranque de
Hunter actualiza (el paquete no se escribe). En Chrome: `chrome://extensions` → Modo de desarrollador →
Cargar descomprimida → esa carpeta (`docs/prellenado.md`). La extensión no se publica en la tienda.

## Límites conocidos

- El mismo puerto 18094 que la app del repo: en una misma Mac no corren las
  dos a la vez. `app.sh` reconoce su propio servidor por su directorio de trabajo (la carpeta de
  su instalación), no por la línea de comando, que es la misma en las dos. Si el puerto lo tiene
  la otra Hunter, `abrir` sale enseguida diciendo dónde está y que se apague en Ajustes → Apagar
  Hunter, sin mandarle señales; `cerrar` (también el de «Instalar y reiniciar») no la apaga.
- Las llaves del Llavero son de la cuenta de macOS, no de una instalación: «Quitar Hunter» con
  «También borrar mis llaves» se las quita también a cualquier otra Hunter de esa cuenta, y la
  confirmación lo dice.
- Cada paquete es de la arquitectura donde se armó (Apple Silicon o Intel): el flujo de versiones arma
  uno por chip; no hay una descarga única para los dos.
- Sin firma de Apple ni notarización: la firma local sella el paquete contra cambios, pero macOS pide
  «Abrir igualmente» la primera vez.
