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

`codesign` refuses a script inside `Contents/MacOS`, so `MacOS/servidor` is a symbolic link to
`Resources/servidor.sh`. Nothing writes inside the signed bundle: the `.pyc` files go to the data folder.

## Versiones descargables (GitHub)

Whoever maintains the repository publishes a version by pushing a tag that matches `tooling/version.py` (for example
`v1.1` for `VERSION = "1.1"`):

```sh
git tag v1.1 && git push origin v1.1
```

**Choosing the number.** Any `feat` since the last tag takes the next minor (1.6 → 1.7); only fixes take the next patch
(1.6 → 1.6.1); 2.0 stays reserved for the person to call. A test version is `<X.Y>-prueba.<N>` (see Canales below).

**One release pull request.** It carries both `docs/novedades/<V>.md` and the `tooling/version.py` bump, so the tag is
pushed from a main that already has both. Before proposing the version, write the notes and run `python3 -m tooling.notas_version --version <V> --salida /dev/null`:
it fails while the AI price table in `providers.py` is older than 45 days (the table expires and then no version can be
published), so an expiring table shows before anyone says yes, not after the tag.

`.github/workflows/version.yml` then runs the tests, checks the AI price table (`tooling/notas_version.py`: it refuses
to publish when the prices in `providers.py` were verified more than 45 days ago or one model has none), builds
`Hunter.app` on an Apple Silicon and an Intel runner, and publishes `Hunter-apple-silicon.dmg`, `Hunter-intel.dmg` (each
with the app and a shortcut to Applications, built by `tooling/imagen.sh`), `SHA256SUMS` and notes in Spanish. Before
publishing, it starts the built package on each chip and asks for its cover (`tooling/probar_paquete.py`). People
download the image for their Mac; the public page offers one button per chip and highlights Apple Silicon.

**A version counts as published only when an installed copy can see it.** The release run:

1. Before signing the lists, runs `tests/test_canal_sparkle.py` with `HUNTER_SPARKLE_DIR` on the macOS runner (Linux CI
   skips it: it needs macOS, `swiftc` and the pinned Sparkle, which `tooling/sparkle/descargar.sh` unpacks); a skipped
   run fails the job. These tests run in their own job, `sparkle`. The job that signs, `lista`, waits for it, installs
   nothing and runs its scripts as `python3 -E -S` (standard library only, no site-packages), so no package from PyPI
   runs on the machine that holds the update key; `llave.yml` checks the key the same way.
2. Publishes the release (job `publicar`); then job `pagina` dispatches `pagina.yml` on main and waits for that run,
   found by its title (`pagina <tag>`), failing if it fails. The `github-pages` environment only accepts deploys from
   main, so the deploy never runs on the tag. `pagina.yml` is a build job (lists from the newest release,
   download-page data, one `github-pages` artifact) and a deploy job; if only the deploy fails, re-run that job alone
   in the page's own run and it reuses the artifact (re-running everything uploads a second artifact and
   `deploy-pages` refuses).
3. Its last job, `comprobar` (macOS), compiles `tests/canal_sonda` with the pinned Sparkle and the real `CLAVE_PUBLICA`
   (`tooling/sonda_publicacion.py`) and runs it as the previous published release against each chip's live list URL
   with a cache-busting query, retrying while Pages' CDN catches up. For a stable version the previous release is the
   newest earlier stable one, on Estable; for a test version it is the newest earlier release of any kind, on Prueba.
   It fails unless that copy is offered the new version.

If the release run is red after the release exists, the version is not published as far as people are concerned: fix
the cause (re-run the failed jobs of the release run: the release already exists, so only `pagina` and `comprobar` run again)
before announcing it.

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
pierde, ningún Hunter con esa clave pública vuelve a actualizarse). When a version is published, the workflow redeploys the page, which serves those lists under
`actualizaciones/`, and waits for that deploy (see the section above). Desde la instalación del proyecto el botón sigue
consultando a GitHub y enlaza la página de la versión; no descarga ni instala nada.

**The update control in the title bar** (downloadable app only; `tooling/ventana/ControlDeVersion.swift`): one item
right after the window title runs the same command as the menu's «Buscar versión nueva…» and is enabled exactly when
that command is. It says what Sparkle last told the window (`AvisoDeVersion.swift`): quiet «Buscar versión nueva»,
«Buscando…» while a check runs, a soft green «Actualizar a <versión>» (plus a «Prueba» tag for the test channel) after the
person closed the dialog with «Recordármelo», a filled «<versión> lista para instalar» once the update is downloaded
(it installs on Cmd+Q, and Hunter turns the server off first), «Volver a buscar» after a failed check, and quiet again
after «No instalar esta versión». A click in any state only opens Sparkle's own dialog; nothing installs without its
buttons. The last offer (version and channel) is kept in the window's defaults, so reopening Hunter shows it with no
network; it is dropped when the running version reaches it, when the Ajustes channel changes or when it is skipped.
Checks stay manual: no automatic or scheduled check runs.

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

## The iPhone app on TestFlight (built and signed in GitHub Actions)

Nobody needs Xcode: the `xcode-27` runners of GitHub carry it (Xcode 27, the iOS 27 SDK that App Store Connect requires), and Apple signs in its cloud. A version tag does three
things for the iPhone, after the Mac release is published.

1. Job `testflight` of `.github/workflows/version.yml` waits for `publicar`, then runs `tooling/testflight_upload.sh`:
   it generates the project with the pinned XcodeGen (as `ios.yml` does), archives with automatic cloud signing
   (`xcodebuild -allowProvisioningUpdates` with the API key), stops if a bundle of the archive kept the test host's
   http exception (`tooling/testflight.py bundle`), exports with `destination` set to `upload`, waits for
   Apple to process the build and adds it to the internal TestFlight group (`tooling/testflight.py`). The extensions'
   bundle ids and the capabilities of all four are registered by the same signing run, from the entitlements of
   `ios/project.yml`; the App Group itself is not (see «Setting it up» below). App Store Connect refuses an upload whose
app has no icon (errors 90713 and 90022): the asset catalog `ios/Hunter/Assets.xcassets`, drawn by `tooling/icono.py`,
gives it one, and `ios.yml` checks that the Release build carries it. A test version (`-prueba.N`) has no iPhone build:
its number is not numeric.
2. **The iPhone shows the Mac's version.** `MARKETING_VERSION` is `tooling/version.py`'s `VERSION`; the build number
   is `version.sparkle_version`. A rebuild of the same version raises the last of three numbers (1.12, then 1.12.1,
   1.12.2), because iOS takes one to three integers and a build number must keep rising.
3. **Nothing uploads without the version approval.** The only start is the tag that approval pushes; pull requests and
   branches never run the job.

**Where the key lives.** The App Store Connect API key is four secrets of the GitHub environment `testflight`:
`HUNTER_ASC_KEY` (the `.p8`), `HUNTER_ASC_KEY_ID`, `HUNTER_ASC_ISSUER_ID` and `HUNTER_ASC_TEAM_ID`. The environment's
deployment policy allows only tags matching `v*`, so no pull request, branch or workflow on main can read them. They
are set without anyone reading them, like `HUNTER_LLAVE_ACTUALIZACIONES`. The key needs the
**Admin** role: forum reports agree that App Manager cannot use cloud-managed distribution certificates, and
`testflight_upload.sh` says so when xcodebuild answers "Cloud signing permission error".

**Setting it up, once, in this order.** First the App ID `io.github.deepflowcoder.hunter` (Certificates, Identifiers
& Profiles), because App Store Connect's New App offers only registered bundle ids. Then the app record for it, by hand,
since the API cannot create one (`testflight.py` says so when it is missing). «Hunter» was taken on the App Store, so
the record is named «Hunter: búsqueda de empleo», a name only TestFlight and the store show. Then an internal group
named «Interno», or a single internal group of any name; when the group has automatic distribution, `testflight.py`
leaves adding the build to Apple. Last the key: the Account Holder requests access once in Users and Access →
Integrations → App Store Connect API, then generates a team key with Admin access, whose `.p8` downloads only once.
The team also needs at least one registered device (Certificates, Identifiers & Profiles → Devices, by the iPhone's
UDID): the archive signs for development before the export signs for the App Store, and without a device Apple makes no
development profile, so `xcodebuild archive` stops with "Your team has no devices from which to generate a
provisioning profile". The App Group `group.io.github.deepflowcoder.hunter` is registered by hand too (Identifiers →
App Groups): signing with the API key turns the capability on but never creates the group. It is then assigned to the
app and its three extensions (`.widget`, `.notificationservice`, `.share`) in each App ID's App Groups → Configure. On a
new team the extensions' App IDs do not exist yet. Either register them by hand first (Identifiers → App IDs), or let
the first upload's signing run register them: that run then stops with "doesn't match the entitlements file's value for
the com.apple.security.application-groups entitlement", and once the group is assigned to all four App IDs, the upload
is run again.

**Builds expire after 90 days.** `testflight-renew.yml` runs daily on main without any secret and starts
`testflight-rebuild.yml` on the newest stable tag (the environment refuses main, so the rebuild runs on the tag).
That run builds the same code with a higher build number only when the newest build of the version is 75 days old, and
otherwise exits green having built nothing. A tag from before this workflow existed is skipped; the next version
starts the iPhone builds. Re-running the failed `testflight` job after a build was already uploaded uploads one more
build of the same version with the next build number.

**Checking the key.** `testflight-key-check.yml` is run by hand (Actions → testflight-key-check → Run workflow) with a
version tag as the ref, because only tags may use the environment. A tag carries the workflow only if it was made after
this workflow was merged, so the first time the check can run is on the first version made after that: the release of
that version tries the upload first, and the check is for the runs after it. The check signs a request for the app
record and prints «works» or «does not work» with the reason, never the key. It cannot show the key's role; the first
upload does.

**The environment comes first.** GitHub creates a missing environment with no rules the first time a job names it, so
`testflight` is created with its `v*` tag rule (Settings → Environments, or the API) before the first tag after the
merge; otherwise that tag's job would hold no secret and fail, and the environment would stay open to any branch until
its rule is set.

## Tus datos: exportar e importar

Hunter and your data are separate things: you can remove Hunter, install it again (or open it on another Mac) and fill it back from a .zip or a folder. It works the same in the downloaded app and in the project install; only where your folder lives changes (`Mi búsqueda`, or the project root).

**Export** (Ajustes → Tus datos → «Exportar mis datos», Mac only). The window opens its save panel with `Hunter-datos-AAAA-MM-DD.zip`. If the chosen folder syncs to iCloud (it, or a folder above it, carries the CloudDocs file-provider mark as `instalar-icono.sh` reads it, or it is anything under `~/Library/Mobile Documents`, iCloud Drive and its app folders, which carry no mark), it warns with «Elegir otra carpeta» as the default button. The .zip holds `hunter-datos.json` (format 1, version, date, and each file's path, size and sha256), `data/`, `Opportunities/`, `recordings/` and `canal-versiones`. Left out is whatever each Mac rebuilds or ties to its own connections: `data/respaldos`, `data/models`, `data/transcription-env`, locks (`*.lock`), logs (`*.log`), `tmp`, `__pycache__`, the extension copy, `antes-de-importar`, the import record (`data/import_record.json`), and the Gmail, phone and paired-Chrome state. No keys: they live in the Keychain, which Hunter does not read. The files and the database (as sqlite's online backup copy) are copied under the app's lock; the .zip is built from that copy and streamed outside it, so the app keeps answering while the save panel is open. If the files add up to more than the 2 GB the importer accepts, the export first says Hunter could not import that .zip back (delete recordings you no longer use first) and hands it over after one confirming click («Exportar de todos modos»); it streams the .zip to the browser instead of loading it.

**Import** (Ajustes → Tus datos → «Importar una carpeta o un .zip», the «Empecemos» card's fold «¿Ya usabas Hunter? Trae tus datos» that the home shows on a first start, and step 1 of Bienvenida: «¿Ya usabas Hunter? Trae tus datos»). A .zip arrives in the request body, streamed to a private temp folder; a folder arrives as files from the open panel, one by one with their path inside the folder, never as a disk path. Both routes share one limit of 2 GB. The page sends only `data/`, `Opportunities/`, `recordings/`, `canal-versiones` and `hunter-datos.json`, and drops the same excluded paths as the export; the server reads and discards any body it does not keep. The root is the folder that holds `data/` or `Opportunities/` (at the top or one folder down): a Hunter .zip, a copy of `Mi búsqueda` or the project folder all work, and from a project folder only those folders enter, never code or `.git`.

Before writing anything, Hunter rejects with a reason: absolute or `..` paths, links or special files (for a folder the window detects them when it is chosen), more than 50,000 files or 2 GB, a hash that differs from the list, a database that fails `PRAGMA integrity_check`, or a format newer than the one Hunter reads. Then it shows how many vacantes, perfiles, documentos and historias it holds, and its date.

On «Importar»: if a search already exists, Hunter first saves a .zip of what is there in `antes-de-importar/`. It builds the new folders beside the live ones and swaps them with journaled renames, so any failure (the final re-read included) puts the previous data back. The import replaces everything: every live top folder (`data/`, `Opportunities/`, `recordings/`) is moved aside, including the ones the package lacks, so two searches are never mixed; the backup .zip holds the old ones. Only what belongs to this Mac (backups, models, locks, logs and connections) stays in place. File dates are kept from the package. Then Hunter re-reads every file against the package and says «N archivos, iguales al .zip», and lists «Lo que falta» (AI key, Gmail, extension, daily search, phone) without reading the Keychain. The import leaves its day in `data/import_record.json`, and Ajustes keeps that list as a «Lo que falta» card until you press «Ya quedó». If the app is cut off midway, the next server start undoes a journal it finds and removes any half-built `.importando-*` folder.

## El repositorio es público (y la guardia que lo cuida)

El código vive en el repositorio público `DeepFlowCoder/hunter`, bajo licencia MIT. Nada de tus datos
entra: `data/` y `Opportunities/` están en `.gitignore`, y las cifras de una búsqueda real
(`findings.md`) viven en `data/`, fuera de git. Cada commit que se publica lleva solo la identidad
pública (`DeepFlowCoder`) como autor y como committer.

Una guardia revisa cada empuje a ese repositorio antes de que salga de tu Mac. Se activa una vez por
copia del repositorio:

    sh tooling/ganchos.sh

Eso apunta `core.hooksPath`, con ruta absoluta, al `.githooks/` de la copia principal (así lo comparten todos
sus worktrees, aunque su rama no lo tenga), que tiene su propio `commit-msg` (entrega primero el mensaje
al `commit-msg` global, para que sus reglas sigan valiendo) y un `pre-push`. The guard
(`python3 -m tooling.publicar guardia`) refuses the whole push when a commit it would send:

- does not descend from the public root (`PUBLIC_ROOT` in `tooling/publicar.py`; when the repository is recreated,
  the first push carries the new root in `HUNTER_RAIZ_PUBLICA`, and it is then pinned as `PUBLIC_ROOT`),
- has an author or a committer other than `DeepFlowCoder` (also the author of an annotated tag),
- carries, in its files, message, author or committer, a task key, vocabulary of the maintainer's tool, a home
  path, a personal email address or a term from `data/publicar_privado.txt`.

The tree of each pushed tip is a separate rule: any file in it that holds one of those same leaks refuses the push,
even when the commit that carries the file is already public. CI (`pruebas`) runs the built-in part of that tree
scan through `tests/test_publicar.py`; the private terms exist only on this Mac.

The guard names the commit, the place and the reason (for example, `docs/app.md line 1: private term #2`), never
the text that matched. Without the terms file it refuses to push: an empty list proves nothing. The commit checks
cover only what the destination does not have yet: commits that already reach its tracking refs and descend from
the public root are left out (for example, the commits of a merge made by GitHub); a tracking ref of the private
line, which survives a change of `origin`, does not count. It also checks the names of the pushed branches and
tags. Pushes to any other destination pass unchecked.

To check a range by hand: `python3 -m tooling.publicar rango origin/main..HEAD`. The tests
(`tests/test_publicar.py`) make real pushes between disposable repositories; their two test points are
`HUNTER_RAIZ_PUBLICA` and `HUNTER_TERMINOS_PRIVADOS`. The guard's own patterns hide one letter in brackets, so
`publicar.py` passes its own scan, and the tests build their leak samples from pieces for the same reason.

## Armar el paquete a mano (tú, una vez por versión)

Quien arma necesita `swiftc` (Herramientas de línea de comandos de Xcode:
`xcode-select --install`), `curl`, `awk` y `shasum`. Quien solo abre el paquete
no necesita nada de eso.

```sh
sh tooling/empaquetar.sh
```

The script downloads a Python 3.12 pinned by version (python-build-standalone, from its GitHub release) and checks it
against the SHA256 this repository keeps in `tooling/python/SHA256SUMS`, never one read from the download site; bumping
`PBS_TAG` or `PBS_PY` in the script means replacing both lines of that file (`tests/test_pinning.py` fails until they
match). It then installs `requirements.txt` with that Python's pip, hash-checked and wheels only, and copies the code
(`tooling/`, `templates/`, `docs/`, `extension/`). Nunca copia `data/`, `Opportunities/` ni
`recordings/`: **el paquete no lleva ni un dato tuyo**. Queda en
`dist/Hunter.app` (ignorado por git).

The three network steps (the runtime, Sparkle and the packages) happen only when you run the script;
`BUSQUEDA_SIN_ACTUALIZADOR=1` builds without Sparkle (the tests use it, with no network). If a SHA256 does not match,
it builds nothing.

## Quien la recibe

1. Abre la imagen de disco y **arrastra Hunter a Aplicaciones**; expulsa la imagen. Si abre Hunter desde la
   imagen (o desde la ruta temporal que macOS da a una app recién descargada), Hunter no enciende y pide
   arrastrarlo primero.
2. **Ábrela con doble clic desde Aplicaciones.** En macOS Sequoia (15) y posteriores sale
   «Hunter no se abrió» y solo ofrece *Listo* o *Mover a la papelera*: pulsa
   **Listo**. En Sequoia ya no sirve «clic derecho → Abrir» para apps sin firma.
3. Open **Ajustes del Sistema → Privacidad y seguridad** and scroll to *Seguridad*. You will
   see «“Hunter” fue bloqueada para proteger tu Mac»: press **Abrir igualmente**, enter your
   Mac's password and press **Aceptar**. The button shows up only after you try to open the
   app and lasts about an hour; if it is gone, repeat step 2. You do this once: afterwards
   it opens with a double click. (On macOS 12 to 14, «clic derecho → Abrir → Abrir» also works.)
4. The app opens on **Oportunidades** with one card, «Empecemos»: anyone new
   presses «Crear mi perfil», which opens the **Bienvenida**, and someone who already
   used Hunter opens the fold «¿Ya usabas Hunter? Trae tus datos» and picks their
   exported .zip or data folder. The Bienvenida: choose their country and
   cities, create their own profile (which roles they look for, salary), the example
   companies to start with and, if they want, their own Gmail with their own Google
   project (**Fuentes → Gmail → Guía paso a paso**, or `docs/gmail.md`). Nothing of
   yours travels with the app. Hunter's version shows at the end of **Ajustes**.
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
`SURVEY_PATH`, `MEMORIA_PATH`, `CONTACTOS_PATH`, `INTERVIEW_DATA_DIR`…): las pone la cabecera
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
