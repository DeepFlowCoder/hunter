# Grabaciones y feedback

Desde una vacante abre **Grabaciones y feedback**. Arrastra o elige un audio
M4A/MP3/WAV/MP4/WebM/OGG/FLAC de hasta 256 MB, confirma fecha y ronda y guárdalo.
Se copia a `recordings/<Empresa>/`; no se mueve el archivo que elegiste.
También puedes dejar un audio o TXT en esa carpeta mediante AirDrop o una
grabación local de Zoom/Meet y **adjuntarlo** a la vacante y ronda correctas.
La misma empresa puede tener varias vacantes: la asociación siempre es explícita.
El acceso desde teléfono pertenece a la configuración de acceso de la app.

Pregunta al empezar: «¿Les importa si grabo para mis notas?». Si dicen que no,
usa el resumen de cinco toques. No compartas las grabaciones; ante la duda,
pregunta. Esta nota de etiqueta no sustituye las reglas aplicables al encuentro.

## Transcribir en este Mac (opcional, requiere autorización para instalar)

La app no instala paquetes ni descarga modelos. Funciona sin transcriptor:
conserva el audio y permite pegar o adjuntar un TXT producido localmente.
Hunter transcribe con **Cohere Transcribe 2.0** (Apache 2.0, 8 bits) corriendo
en este Mac con [mlx-audio](https://github.com/Blaizzy/mlx-audio): sin PyTorch y sin
mandar audio ni texto a ningún servicio. Para prepararlo en un entorno separado,
**solo después de tu OK**, con Python 3.11 o más, desde la raíz del repo:

```sh
brew install ffmpeg
python3 -m venv data/transcription-env
data/transcription-env/bin/python -m pip install -r tooling/requirements-pip.txt
data/transcription-env/bin/python -m pip install -r tooling/requirements-transcription.txt
data/transcription-env/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('mlx-community/cohere-transcribe-2.0-8bit', local_dir='data/models/cohere-transcribe-2.0-8bit')"
```

The packages install only from `tooling/requirements-pip.txt` and `tooling/requirements-transcription.txt`: exact
versions with the hash of each wheel (`--require-hashes`, nothing built: `--only-binary :all:`), so a changed or
pulled version never gets in unnoticed. pip goes first and alone: a new venv brings the pip its Python bundles, and
the older ones stop on mlx-audio's extras before installing anything. The last line downloads the model once (about
2.6 GB). It is the only download of the setup and the app never runs it. If memory is tight, use
`mlx-community/cohere-transcribe-2.0-nano-8bit` (0.8 GB while transcribing, faster) in the same models folder and
point `INTERVIEW_TRANSCRIBE_MODEL` at it. With these paths, in the install from the project, there is nothing else to
configure: the app uses `data/transcription-env/bin/python` (if it exists) and `data/models/cohere-transcribe-2.0-8bit`
by default, also when opened from the Desktop icon. Only if you keep them elsewhere, say so when opening the app (each
variable wins over its default):

```sh
INTERVIEW_TRANSCRIBE_PYTHON=/ruta/a/python \
INTERVIEW_TRANSCRIBE_MODEL=/ruta/al/modelo tooling/app.sh abrir
```

**En el paquete `Hunter.app`:** busca lo mismo en el `data` de la persona (`INTERVIEW_DATA_DIR`, bajo Application Support): el entorno virtual no se puede mover, hay que crearlo ahí con las mismas órdenes (cambia `data/` por esa carpeta). Aunque el paquete solo ve `/usr/bin:/bin:/usr/sbin:/sbin`, Hunter busca `ffmpeg` también en `/opt/homebrew/bin` y `/usr/local/bin` y se lo pasa al transcriptor. La pantalla de la grabación dice qué falta (ffmpeg, el entorno mlx-audio, el modelo) y muestra el paso exacto de cada pieza; la app sigue sin instalar ni descargar nada.

El transcriptor recibe la **ruta de una carpeta de modelo ya descargada** y corre
con `HF_HUB_OFFLINE=1`: nunca descarga ni usa la red. Procesa en segundo plano,
una grabación a la vez; puedes seguir usando la app. Con la memoria llena por
otro trabajo el modelo de 2 mil millones puede ir más lento que el audio. Los
tramos se cortan donde hay una pausa de 0,5 s o más entre palabras. No hay
transcripción en la nube.

**Entrevistas que cambian de idioma:** el modelo omite sin avisar las frases del
idioma menos hablado (fijar el idioma tampoco lo evita). Si pasa, revisa los
huecos contra el audio y completa el texto a mano.

Para proponer quién habla, Hunter corre **sherpa-onnx** con pyannote segmentation 3.0 y un modelo de voz (titanet) en el mismo entorno que Cohere, sin red, con dos voces (tú y quien entrevista). Es opcional y solo con tu OK (unos 50 MB):

```sh
data/transcription-env/bin/python -m pip install -r tooling/requirements-diarization.txt && mkdir -p data/models/diarization && cd data/models/diarization && curl -fL -o seg.tar.bz2 https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2 && tar xjf seg.tar.bz2 --strip-components=1 sherpa-onnx-pyannote-segmentation-3-0/model.onnx && mv model.onnx segmentation.onnx && rm seg.tar.bz2 && curl -fL -o embedding.onnx.part https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/nemo_en_titanet_small.onnx && mv embedding.onnx.part embedding.onnx
```

Se eligió por medición en audio público en español (OpenSLR 71, voces chilenas, audio limpio y sin traslape; no es una entrevista real). Con clips de unos 100 s y dos voces, Sortformer v1 (mlx-audio) acertó todos los turnos; sherpa-onnx, tal como lo usa Hunter (titanet, dos voces fijas), acertó 100 % con voz mixta y 53 % con dos voces del mismo sexo en clips de 3 a 4 minutos, pero **Sortformer v1 no sirve con entrevistas largas**: en un Mac M1 con 8 GB funcionó con 12 minutos y falló con 15, 29 y 35 (se queda sin memoria de GPU; el límite crece con la memoria del Mac), y Sortformer en flujo intercambia las voces a mitad de la grabación (55 %). Con 35 minutos sherpa-onnx acertó 100 % con voz mixta y con 29 minutos 68 % con dos voces del mismo sexo, en unos 4 minutos. Con el modelo instalado, Hunter propone qué voz habla en cada tramo y pregunta **«¿Cuál voz eres tú?»**: tu elección solo rellena una propuesta. Sin ese modelo, o si falla, todo queda «Por confirmar». En ambos casos escucha el audio y confirma o corrige **Soy yo / Otra persona**
en cada tramo, corrigiendo el texto cuando sea necesario. No se presentan
porcentajes mientras haya voces por confirmar. El TXT acepta una intervención
por línea con prefijos `yo:` y `otra:`; sin tiempos, los porcentajes y duraciones
quedan sin datos. Las correcciones invalidan el feedback anterior hasta evaluar
de nuevo; volver a transcribir nunca reemplaza una transcripción existente.

## Feedback y preparación

**Evaluar localmente** calcula el porcentaje del tiempo de habla confirmado,
duración media de respuesta (meta: dos minutos), preguntas detectadas, presencia
de un resultado y de una cifra. Son heurísticas, no verificaciones: revisa la
transcripción y las historias sugeridas por palabras compartidas. Se comparan
las preguntas con tu banco y las nuevas se agregan localmente con la empresa.
El resumen de cinco toques se toma del día de esa entrevista, sin sustituirlo
por una ronda posterior. Si hay varias rondas ese día, elige explícitamente
el resumen que corresponde antes de evaluar. «Para la próxima» aparece en la preparación de esa
vacante; el coaching también se recupera allí.

Los documentos quedan en `Opportunities/<vacante>/Entrevistas/<fecha>_<ronda>_<id>/`:
`transcripcion.md`, segmentos editables en JSON, `feedback.md` y, si existe,
`resumen.md` y `coaching.md`. Un TXT local permite a `retro_watch` detectar lo
pendiente. Las evaluaciones nuevas usan un recibo por transcripción y hash:
evaluar una ronda no oculta otra del mismo día y editar reabre su evaluación.
Los recibos antiguos conservan su compatibilidad.

## Coaching con Claude: D2 y D7

Usa exclusivamente tu propia clave del Llavero de macOS. La pantalla y el
inicio de la app **no consultan el Llavero**. La lectura ocurre al pulsar
**Enviar este texto y evaluar**, después de revisar el texto. Save the key
from **Ajustes → Claude y gastos → Claves de Anthropic y DeepSeek** (it never goes to a file), or
set the generic password through **Acceso a Llaveros**, without putting the
key in a command, file, environment variable or message:

- Nombre del ítem/servicio: `job-search-as-a-process.anthropic`
- Cuenta: `api-key`
- Contraseña: tu propia clave Anthropic.

Coaching uses Anthropic by default (`INTERVIEW_COACH_MODEL`). In
**Ajustes → Claude y gastos → Modelos de IA** (row «Revisar entrevistas») you can pick another provider or model
for coaching only (today also DeepSeek, key in
`job-search-as-a-process.deepseek` / `api-key`); the review screen always names
the company that receives the text.

La detección local usa Swift y NaturalLanguage de macOS (no servicio remoto).
Si faltan las herramientas de desarrollo, el coaching se deshabilita y el
feedback local sigue funcionando. Con tu autorización se instalan con
`xcode-select --install`; no las instala la app.

**Preparar texto sin nombres** detecta nombres de personas, organizaciones y
lugares localmente, añade la empresa del rol y las empresas del banco, y aplica
tus nombres/apodos adicionales (uno por línea). También oculta emails y URLs.
Se redacta **todo** el contexto: transcripción, JD, historias, preguntas y debrief;
no se envían rutas de origen, claves del pipeline ni archivos. La detección puede
omitir nombres: revisa la vista completa y, si queda uno, vuelve y añádelo a la
lista. Debes confirmar que no quedan nombres antes de poder enviar.

Se envía exactamente la vista revisada, en memoria, como texto al endpoint fijo
`https://api.anthropic.com/v1/messages`; no se siguen redirecciones. Un cambio en
la transcripción, banco o JD invalida la revisión. Nunca se envía audio ni se
sube el archivo de transcripción. La transcripción original y el audio permanecen
locales; la copia de texto redactada sí sale a Anthropic para el coaching.
Modelo configurable por `INTERVIEW_COACH_MODEL` (predeterminado
`claude-sonnet-5-5`). Sin clave, detector local o conexión, conserva el feedback
local y explica qué falta. [API de mensajes](https://platform.claude.com/docs/en/api/messages),
[IDs de modelos](https://platform.claude.com/docs/en/about-claude/models/model-ids-and-versions).

## Retención y seguridad

El envío revisado a Claude termina en segundo plano: la página muestra
**Evaluando entrevista con Claude...** y se actualiza sola. El timeout de 90 s
no retiene el candado de la app; una corrección durante la espera invalida el
resultado antes de guardar. No hay reintentos automáticos de coaching. Los
errores explican la causa y los tokens se suman al gasto de Mi perfil junto con
los borradores y la evaluación. Ver [llm-safety.md](llm-safety.md) para el
registro compartido, concurrencia y modelo de amenaza.

Audio subido desde la app: plazo predeterminado de 30 días desde que se guarda.
Al volver a la pantalla de la vacante se elimina el audio vencido **solo cuando
ya hay transcripción local**; si falta, se conserva para no perder la entrevista.
No es un borrado que corra mientras la app está cerrada. Los audios/TXT adjuntos
preexistentes nunca se borran. La transcripción y feedback se conservan.
Todo está bajo `recordings/`, `data/` u `Opportunities/`, excluidos de git.

Todas las escrituras se serializan con el lock compartido de la app, incluido el
resultado del trabajo de transcripción. Las pruebas usan exclusivamente audio,
texto y credenciales sintéticos, con transcriptor, detección y API simulados;
`security` y `op` son stubs en toda la suite. No hay prueba que use una clave real.


## Spoken practice («Ensayar en voz alta», Preparar → Practicar)

Only in Hunter's window on the Mac. macOS `say` (voice Paulina) speaks the question, the window records your answer, and
the small Cohere Nano model (0.8 GB) turns it into text on this Mac. Nano is installed like the rest of this guide, only
after your OK:

```sh
data/transcription-env/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('mlx-community/cohere-transcribe-2.0-nano-8bit', local_dir='data/models/cohere-transcribe-2.0-nano-8bit')"
```

Without Nano, practice uses the 2B model if it is already installed; with neither, the block lists the missing step
instead of offering to record. The practice audio is deleted when its transcription ends, success or failure, and when saving
it fails partway, such as on a full disk; a practice folder an app closed mid-transcription leaves is removed at the next start, once it is
an hour old. Only the text, the seconds and the four-check list stay (under two minutes, a result, a figure, one of your stories), the same list
real interviews use. «Lo que más te falla» tallies the four checks across real interviews, debriefs and practice. The first
time, macOS asks for the microphone; Hunter's own window grants it only to Hunter's own address, and the «Llenar en Hunter»
window refuses it for every employer page.

Not measured yet: if loading the model makes you wait more than 10 s per answer, practice should transcribe at the end of
the session instead and say so. That rule waits for one real run on a Mac.

In the code (`ensayo.py`, `ensayo_ui.py`): `say -v Paulina` reads the question from stdin, and the question comes from
the server's own plan, never from the client. The window's `MediaRecorder` posts the answer to the raw-body door
`/preparar/ensayo/subir`; `recordings.local_transcribe(model=nano_model())` runs outside the app lock (the 2B model is
only a fallback) and `ensayo.marks` scores the text with the checks `recordings.analyze` uses. Only the text, seconds and
four marks stay, in the role's `Ensayos/`. `ensayo.weak_spots` is code only and names the item that fails most once there
are at least 3 answers. The window grants the microphone only to Hunter's own origin (`Destino.permiteMicrofono`,
`requestMediaCapturePermissionFor`); the form window also rejects `getUserMedia` from a page script injected at document
start (`VentanaFormulario.sinMicrofono`), because WebKit asks macOS before it asks its delegate.

## Sealed offers («Oferta»)

Hunter flags a mail that reads like an offer and stores only its id. If you say yes (on the role's card or on `/oferta`),
it reads that one message from your Gmail once, or takes the text you paste or drop, and keeps it sealed with AES-GCM on
this Mac and moves the role to Oferta whatever its stage (a role Hunter closed as Ghosted included), so the deletion clock starts only when it leaves Oferta. The key is in your Keychain and the folder never travels in «Tus datos». The text is deleted 30 days after the
role leaves Oferta, or when you ask. The negotiation coach reads the terms (base pay, bonus, aguinaldo, vacation, equity,
start date, reply-by date) with rules and you confirm them; your confirmed terms and chosen ask are your own data and do
travel in «Tus datos», filed by role, so another Mac and the days after the text is deleted still show them on `/oferta`. Hunter compares the base pay with your figures per year in the offer's currency, never converting,
and writes a message and a call outline in which code inserts every figure. The confirmed reply-by date becomes the role's
deadline.
`/oferta` lists every confirmed term in a table (Término · La oferta · Por año, per year in the offer's currency: the bonus
as a share of the base, the aguinaldo as days of the base's daily pay over 365), with dates read as «11 ene 2027» while the
stored ones stay ISO, and above it the days left to reply with its basis (`negociacion.term_rows`, `days_to_reply`).
«¿Qué vas a pedir?» shows only the chosen ask's field when the page's script runs (all three without it) and a one-line
comparison (`negociacion.ask_line`). With Gmail not connected an empty page says so and links Fuentes. The sheet is `oferta_css`.

In the code (`ofertas.py`, `oferta_ui.py`, `/oferta`): `mail_replies` only sets `offer: True` on an event (an id, never
text). The text is sealed through the window program's windowless `--cifrar`/`--descifrar` modes (key and bytes on stdin;
`ventana/Cifrado.swift`); the key lives in the Keychain (`ofertas.SERVICE`). The folder `ofertas-cifradas` is per Mac:
`datos_zip.EXCLUDED_DIRS` and `Ventana.primerNoRegular` repeat it. Keeping an offer moves any role not already in Oferta,
closed ones included, to Oferta (`workflow.offer_received`), so `ofertas.sweep` deletes the text 30 days after the role
leaves Oferta, never before it arrived. The confirmed terms, the chosen ask and the last draft live in
`ofertas-terminos.json` by role key (`ofertas.save_terms`), and the confirmed reply-by date becomes the deadline through
`mail_replies.set_offer_deadline`. A possible offer is asked as an «¿Es una oferta?» card in the role's case
(`decision_cards._offers`), or pasted or dropped on `/oferta`; the page's nonce'd script wires the drop, because the app's
CSP blocks inline handlers. `/oferta` and `/preparar/ensayo/voz` are unlocked GETs, and `/oferta/guardar`, `/terminos`,
`/pedir`, `/pegar` and `/redactar` are unlocked POSTs: the Keychain, the window program and `say` run outside the app lock,
and each route locks only its own reads and writes. Keychain, Gmail and file failures become one sentence
(`oferta_ui._ERRORS`), never a 500. The coach (`negociacion.py`) is code only, and `negociacion.message` inserts every
figure; the optional model draft is in `docs/llm-safety.md` (`negociacion_ai.compose` inserts the figures).
