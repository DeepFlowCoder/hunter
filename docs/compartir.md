# Compartir la app con tu gente (sin terminal, sin firma)

Un paquete `.app` con su propio Python, los paquetes del proyecto y su ventana
adentro: quien lo recibe no instala nada. Sin firma de Apple, así que la
primera apertura pide un permiso en Ajustes del Sistema, una sola vez (abajo,
paso a paso para macOS Sequoia).

## Versiones descargables (GitHub)

Quien mantiene el repositorio publica una versión subiendo una etiqueta que coincide con
`tooling/version.py` (por ejemplo `v1.1` para `VERSION = "1.1"`):

```sh
git tag v1.1 && git push origin v1.1
```

GitHub Actions (`.github/workflows/version.yml`) corre las pruebas, revisa la tabla de precios de IA
(`tooling/notas_version.py`: se niega a publicar si los precios de `providers.py` se verificaron hace más de
45 días o falta el de un modelo), arma `Hunter.app` en un runner Apple Silicon y en uno Intel, y publica
`Hunter-<versión>-apple-silicon.zip`, `Hunter-<versión>-intel.zip`, `SHA256SUMS` y notas en español.
Cada persona descarga el zip de su Mac. En **Ajustes → Buscar versión nueva** Hunter pregunta a GitHub si hay
una más reciente, solo cuando se presiona el botón, y enlaza la página de esa versión; no descarga ni instala nada.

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

Los dos pasos de red (el runtime y los paquetes) solo pasan cuando corres el
guion. Si el SHA256 no coincide, no arma nada.

## Quien la recibe

1. Mueve `Hunter.app` a Aplicaciones (o donde quiera).
2. **Ábrela con doble clic.** En macOS Sequoia (15) y posteriores sale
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
su llave de Gmail en su propio Llavero. **Ajustes → Apagar Hunter** la
apaga; para desinstalar, la carpeta a la papelera y listo.

## Límites conocidos

- El mismo puerto 8094 que la app del repo: en una misma Mac no corren las
  dos a la vez (la segunda lo dice y no interfiere).
- La extensión de prellenado viaja dentro del paquete; quien la recibe la carga
  desde `Hunter.app/Contents/Resources/app/extension` (`docs/prellenado.md`).
- El paquete es del macOS y la arquitectura donde lo armaste (Apple Silicon o
  Intel); para la otra arquitectura, ármalo ahí.
