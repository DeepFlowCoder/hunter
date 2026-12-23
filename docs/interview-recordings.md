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
data/transcription-env/bin/python -m pip install -U pip "mlx-audio==0.6.10" huggingface_hub
data/transcription-env/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('mlx-community/cohere-transcribe-2.0-8bit', local_dir='data/models/cohere-transcribe-2.0-8bit')"
```

La última línea descarga el modelo una sola vez (aprox. 2,6 GB). Es la única
descarga del flujo y no se ejecuta desde la app. Si la memoria aprieta, usa
`mlx-community/cohere-transcribe-2.0-nano-8bit` (0,8 GB al transcribir, más
rápido) en la misma carpeta de modelos y apúntalo con `INTERVIEW_TRANSCRIBE_MODEL`.
Con esas rutas, en la instalación desde el proyecto, no hay nada más que configurar: la app usa por defecto
`data/transcription-env/bin/python` (si existe) y `data/models/cohere-transcribe-2.0-8bit`,
también al abrirla desde el icono del Escritorio. Solo si los tienes en otro
lugar, indícalo al abrir la app (cada variable gana sobre su valor por defecto):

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
data/transcription-env/bin/python -m pip install sherpa-onnx==2.0.3 && mkdir -p data/models/diarization && cd data/models/diarization && curl -fL -o seg.tar.bz2 https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2 && tar xjf seg.tar.bz2 --strip-components=1 sherpa-onnx-pyannote-segmentation-3-0/model.onnx && mv model.onnx segmentation.onnx && rm seg.tar.bz2 && curl -fL -o embedding.onnx.part https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/nemo_en_titanet_small.onnx && mv embedding.onnx.part embedding.onnx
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


## Ensayar en voz alta (Preparar → Practicar)

Solo en la ventana de Hunter en la Mac. La voz de macOS (`say`, Paulina) dice la pregunta, tu respuesta se graba en la
ventana y se pasa a texto en este Mac con el modelo chico Cohere Nano (0,8 GB), que se instala como el resto de esta
guía, solo después de tu OK:

```sh
data/transcription-env/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('mlx-community/cohere-transcribe-2.0-nano-8bit', local_dir='data/models/cohere-transcribe-2.0-nano-8bit')"
```

Sin Nano, el ensayo usa el modelo de 2 mil millones si ya está instalado. El audio del ensayo se borra al terminar de
transcribirlo; solo quedan el texto, los segundos y la lista de cuatro revisiones (menos de dos minutos, resultado,
cifra, una de tus historias), la misma que usa la revisión de entrevistas reales. La primera vez macOS pide permiso para
el micrófono; Hunter solo lo pide para su propia ventana.

## Ofertas guardadas cifradas

Hunter marca un correo que parece una oferta (solo guarda su id). Si dices que sí, lo lee una vez en tu Gmail y guarda su
texto cifrado con AES-GCM en este Mac; la llave está en tu Llavero y la carpeta nunca viaja en «Tus datos». Se borra 30
días después de que la vacante sale de Oferta, o cuando tú lo pidas. El coach de negociación lee los términos con reglas,
tú los confirmas y compara con tus cifras; las cifras del mensaje las pone el código.
