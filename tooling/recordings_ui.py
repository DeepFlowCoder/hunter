"""Role-scoped recording views; invoked only by authenticated app dispatch."""
import datetime as dt
import json
from pathlib import Path
import secrets
import threading
import urllib.parse

try:
    import ui_text
except ImportError:
    from tooling import ui_text

try:
    import bank_ui as ui
    import failures
    import interview_coach as coach
    import providers
    import recordings as rec
    import second_reader
    import uploads
except ImportError:
    from tooling import bank_ui as ui, failures, interview_coach as coach, providers, recordings as rec, second_reader, uploads

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

# Read once at import: the spool ceiling is the product's, not a test's patch of the handler's constant.
SPOOL_AUDIO = rec.MAX_AUDIO


e, hidden = ui.e, ui.hidden
SCRIPT = r'''
const upload = document.querySelector('[data-recording-upload]');
if (upload) {
  const input = upload.querySelector('input[type=file]');
  const status = upload.querySelector('[role=status]');
  upload.addEventListener('dragover', event => { event.preventDefault(); });
  upload.addEventListener('drop', event => {
    event.preventDefault();
    if (event.dataTransfer.files.length) input.files = event.dataTransfer.files;
    status.textContent = 'Grabación elegida. Revisa la fecha y pulsa Guardar grabación.';
  });
  upload.addEventListener('submit', async event => {
    event.preventDefault();
    const audio = input.files[0];
    if (!audio || audio.size > 268435456) {
      status.textContent = 'Elige una grabación de hasta 256 MB.'; return;
    }
    const values = new FormData(upload);
    const query = new URLSearchParams({k:values.get('k'),fecha:values.get('fecha'),ronda:values.get('ronda'),extension:audio.name.slice(audio.name.lastIndexOf('.')).toLowerCase()});
    upload.querySelector('button').disabled = true;
    status.textContent = 'Guardando en este Mac…';
    try {
      const response = await fetch('/grabaciones/subir?' + query, {method:'POST',
        headers:{'X-CSRF-Token':values.get('csrf'),'Content-Type':'application/octet-stream'}, body:audio});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'No pude guardar la grabación.');
      location.href = result.url;
    } catch (error) {
      status.textContent = error.message;
      upload.querySelector('button').disabled = false;
    }
  });
}
'''


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/grabaciones", self.show),
            rutas.Route("GET", "/grabaciones/audio", self.audio, lock="own"),
            rutas.Route("POST", "/grabaciones/subir", self.upload, upload=SPOOL_AUDIO),
            rutas.Route("POST", "/grabaciones/adjuntar", lambda h, f: self.action(h, f, "attach")),
            rutas.Route("POST", "/grabaciones/transcribir", lambda h, f: self.action(h, f, "transcribe")),
            rutas.Route("POST", "/grabaciones/texto", lambda h, f: self.action(h, f, "text")),
            rutas.Route("POST", "/grabaciones/revisar", lambda h, f: self.action(h, f, "review")),
            rutas.Route("POST", "/grabaciones/voz", lambda h, f: self.action(h, f, "voice")),
            rutas.Route("POST", "/grabaciones/evaluar", lambda h, f: self.action(h, f, "evaluate")),
            rutas.Route("POST", "/grabaciones/privacidad", self.privacy),
            rutas.Route("POST", "/grabaciones/coaching", self.coaching),
        ]

    def __init__(self, app, find_row, today, llm_jobs):
        self.app, self.find_row, self.today = app, find_row, today
        self.llm_jobs = llm_jobs
        self.jobs = {}  # one worker at a time, protected by app.lock

    def row(self, h, form=None):
        row = self.find_row((h.q if form is None else form).get('k', ''))
        if row is None:
            raise ValueError('No encuentro esa vacante.')
        return row

    def url(self, row, session=''):
        return '/grabaciones?' + urllib.parse.urlencode({'k': row['key'], 'sesion': session})

    def show(self, h):
        try:
            row = self.row(h)
            sessions = rec.sessions(row)
            rec.cleanup(row, self.today())
        except (ValueError, OSError) as exc:
            return h._plain(404, str(exc))
        key = urllib.parse.quote(row['key'], safe='')
        out = [f'<h1>Grabaciones y comentarios</h1><p class=sub>{e(row["company"])} · {e(row["title"])}</p>',
               f'<p><a href="/vacante?k={key}">Vacante</a> · <a href="/preparar?k={key}">Preparar entrevista</a> · <a href="/resumen?k={key}">Resumen de 5 toques</a></p>',
               '<p class=hint>Pregunta al empezar: «¿Les importa si grabo para mis notas?». Si dicen que no, usa el resumen de cinco toques. No compartas las grabaciones; ante la duda, pregunta.</p>',
               f'<form class=box data-recording-upload>{hidden(h, k=row["key"])}<h3>Arrastra aquí una grabación</h3>'
               '<label for=audio>O elige un archivo · hasta 256 MB</label><input id=audio type=file accept=".m4a,.mp3,.wav,.mp4,.webm,.ogg,.flac" required>'
               f'<label for=fecha>Fecha de entrevista</label><input id=fecha type=date name=fecha value="{self.today()}" required>'
               '<label for=ronda>Ronda</label><input id=ronda name=ronda value=entrevista required>'
               '<p class=hint>Audio y transcripción permanecen en este Mac. El audio subido caduca a los 30 días cuando ya hay transcripción. Los originales adjuntos no se borran.</p>'
               '<button>Guardar grabación</button><p role=status aria-live=polite></p><noscript>Para subir archivos activa JavaScript o adjunta una grabación local abajo.</noscript></form>']
        choices = rec.available(row)
        if choices:
            options = ''.join(f'<option value="{e(p)}">{e(Path(p).name)}</option>' for p in choices)
            out += [f'<form class=box method=post action=/grabaciones/adjuntar>{hidden(h, k=row["key"])}<h3>Desde Grabaciones / AirDrop / Zoom</h3>'
                    '<p class=hint>Guarda el archivo en la carpeta de grabaciones de esta empresa. Elige a qué ronda pertenece; el original no se mueve.</p>'
                    f'<label for=existente>Archivo local</label><select id=existente name=archivo>{options}</select>'
                    f'<label>Fecha<input type=date name=fecha value="{self.today()}" required></label>'
                    '<label>Ronda<input name=ronda value=entrevista required></label><button>Adjuntar a esta vacante</button></form>']
        for session in sessions:
            saved = rec.load(row, session)
            out.append(f'<p><a href="{e(self.url(row,session))}">{e(ui_text.date(saved["date"]))} · {e(rec.interviews.workflow.STAGES.get(saved["round"], "Entrevista"))}</a></p>')
        selected = h.q.get('sesion')
        if selected:
            if selected not in sessions:
                return h._plain(404, 'No encuentro esa entrevista en esta vacante.')
            out.append(self.detail(h, row, selected))
        h.page('/en-curso', 'Grabaciones', ''.join(out))

    def detail(self, h, row, session):
        saved = rec.load(row, session)
        data = rec.transcript(row, session)
        base = hidden(h, k=row['key'], sesion=session)
        out = [f'<section class=box><h2>{e(ui_text.date(saved["date"]))} · {e(rec.interviews.workflow.STAGES.get(saved["round"], "Entrevista"))}</h2>']
        if rec.audio_path(saved).is_file() and rec.audio_path(saved).suffix.lower() in rec.AUDIO:
            out.append(f'<audio controls preload=none style="width:100%" src="/grabaciones/audio?{urllib.parse.urlencode({"k":row["key"],"sesion":session})}"></audio>')
        elif saved.get('audio_deleted'):
            out.append('<p class=hint>Audio eliminado al vencer su plazo; transcripción conservada.</p>')
        job = self.jobs.get((row['key'], session))
        if job:
            out.append(f'<p role=status>{e(job)}</p><p><a class=btn href="{e(self.url(row,session))}">Actualizar estado</a></p>')
        if not data:
            lacking = rec.missing()
            available = not lacking
            if lacking:
                steps = ''.join(f'<li>Falta {e(name)}: <code>{e(step)}</code></li>' for name, step in lacking)
                out.append('<div class=warn><p>Transcripción local pendiente de instalar. Hunter no instala ni descarga nada por su cuenta: '
                           'ejecuta cada paso tú en la Terminal, y vuelve a abrir esta pantalla.</p>'
                           f'<ol>{steps}</ol><p class=hint>Mientras tanto puedes pegar o adjuntar un TXT.</p></div>')
            optional = rec.diar_missing()
            if available and optional:
                out.append(f'<p class=hint>Para que Hunter proponga quién habla en cada tramo falta {e(optional[0])}: <code>{e(optional[1])}</code>. Sin él, confirmas cada tramo a mano.</p>')
            if available:
                out.append(f'<form method=post action=/grabaciones/transcribir>{base}<button>Transcribir en este Mac</button></form>')
            out.append('<p>También puedes pegar una transcripción obtenida localmente. Sin tiempos no se inventarán duraciones ni porcentajes.</p>'
                       f'<form method=post action=/grabaciones/texto>{base}<label for=transcripcion>Transcripción local</label><textarea id=transcripcion name=texto required></textarea><button>Guardar transcripción local</button></form>')
        else:
            out.append('<h3>Voces y tramos</h3>')
            proposed = rec.voices(data)
            if proposed and any(s['speaker'] == '?' and s.get('voice') and not s.get('proposal') for s in data['segments']):
                radios = ''
                for voice in proposed:
                    sample = next(s['text'] for s in data['segments'] if s.get('voice') == voice)
                    radios += f'<label><input style="width:auto" type=radio name=voz value="{e(voice)}" required> Voz {e(voice)}: «{e(sample[:90])}»</label>'
                out.append(f'<form class=box method=post action=/grabaciones/voz>{base}{hidden(h, revision=rec.revision(row,session))}'
                           f'<h3>¿Cuál voz eres tú?</h3><p class=hint>Hunter separó las voces en este Mac y es solo una propuesta. Elige la tuya; luego confirmas y corriges cada tramo.</p>{radios}<button>Proponer mis tramos</button></form>')
            out.append('<p class=hint>Escucha el audio y confirma o corrige cada tramo; corrige el texto al revisar. Si la entrevista cambió de idioma, revisa los huecos: el modelo puede omitir las frases del idioma menos hablado sin avisar. Las métricas solo se calculan con todas las voces confirmadas.</p>'
                       f'<form method=post action=/grabaciones/revisar>{base}{hidden(h, revision=rec.revision(row,session))}')
            for i, segment in enumerate(data['segments']):
                minute = f'{segment["start"]/60:.1f} min' if data['timed'] else 'Sin tiempos'
                shown = segment['speaker'] if segment['speaker'] != '?' else segment.get('proposal', '?')
                options = ''.join(f'<option value="{value}" {"selected" if shown == value else ""}>{label}</option>' for value,label in [('?', 'Por confirmar'), ('yo','Soy yo'), ('otra','Otra persona')])
                out.append(f'<fieldset><legend>Tramo {i+1} · {minute}{' · propuesta: guarda para confirmar' if segment['speaker'] == '?' and segment.get('proposal') else ''}</legend><label for=voz{i}>Voz</label><select id=voz{i} name=voz{i}>{options}</select>'
                           f'<label for=texto{i}>Texto</label><textarea id=texto{i} name=texto{i}>{e(segment["text"])}</textarea></fieldset>')
            out.append('<button>Guardar voces y correcciones</button></form>')
            notes = [n for n in rec.interviews.records(row['key']) if n['saved_on'] == saved['date']]
            out.append(f'<form class=box method=post action=/grabaciones/evaluar>{base}')
            if notes:
                options = ''.join(f'<option value="{n["id"]}">{e(n["stage"])} · {e(n["weakness"])}</option>' for n in notes)
                out.append(f'<label for=debrief>Resumen de cinco toques de esta ronda</label><select id=debrief name=debrief>{options}</select>')
            out.append('<button class=p>Evaluar localmente</button></form>')
        result = rec.feedback(row, session)
        if result:
            out += ['<h3>Para la próxima</h3><ol>' + ''.join(f'<li>{e(p)}</li>' for p in result['next']) + '</ol>',
                    f'<p>Hablaste: {str(result["talk_ratio"])+"%" if result["talk_ratio"] is not None else "sin datos de tiempo"} · '
                    f'Respuesta media: {str(result["average_answer"])+" s" if result["average_answer"] is not None else "sin datos"} · meta 120 s.</p>'
                    f'<p>Resultado explícito: {result["results"]}/{result["answers"]} · cifra: {result["numbers"]}/{result["answers"]}.</p>',
                    '<p class=hint>Son señales del texto y sugerencias de historia por palabras compartidas; confirma cada una. No verifican cifras ni prueban qué historia usaste.</p>',
                    '<div style="overflow-x:auto"><table><tr><th>Min</th><th>Pregunta / historia sugerida</th><th>Duración</th><th>Resultado / cifra</th></tr>']
            for q in result['questions']:
                minute = str(q['minute']) if q['minute'] is not None else '—'
                bank_match = 'En tu banco' if q['bank_id'] else 'Nueva · añadida al banco'
                story = next((r['title'] for r in rec.bank.library() if r['id'] == q['story_id']), 'Sin historia identificada')
                out.append(f'<tr><td>{minute}</td><td>{e(q["question"])}<br><small>{bank_match}<br>{e(story)}</small></td>'
                           f'<td>{str(round(q["duration"])) + " s" if data["timed"] else "—"}</td><td>{"Sí" if q["result"] else "Falta"} / {"Sí" if q["number"] else "Falta"}</td></tr>')
            out.append('</table></div><h3>Cruce con tus cinco toques</h3>')
            debrief = result.get('debrief')
            if debrief:
                out.append(f'<p>Dijiste: {e(debrief["weakness"])}. Preguntaron: {e(debrief["question"])} · {e(debrief["mood"])}.</p>')
                out.append('<p class=hint>Compara ese recuerdo con las señales de arriba; la revisión puede señalar coincidencias y discrepancias.</p>')
            else:
                out.append('<p>No hay resumen guardado para ese día. Puedes completar tus cinco toques.</p>')
            if result.get('coaching'):
                out.append(f'<h3>Revisar con {second_reader.credit("coaching")}</h3><pre>' + e(result['coaching']) + '</pre>')
            out.append(f'<form class=box method=post action=/grabaciones/privacidad>{base}<h3>Revisar con {second_reader.credit("coaching")} · solo texto sin nombres</h3>'
                       '<p>Se eliminarán nombres de personas y empresas en este Mac. Antes de enviar verás el texto completo. El audio nunca se envía.</p>'
                       '<label for=nombres>Nombres, apodos y empresas que deben ocultarse (uno por línea)</label><textarea id=nombres name=nombres></textarea>'
                       '<button>Preparar texto sin nombres</button></form>')
        out.append('</section>')
        return ''.join(out)

    def upload(self, h):
        try:
            row = self.row(h)
            n = uploads.read_length(h, rec.MAX_AUDIO)
            session = rec.receive(row, h.rfile, n, h.q.get('extension',''), h.q.get('fecha',''), h.q.get('ronda',''), self.today())
            h._send(200, json.dumps({'url':self.url(row,session)}), 'application/json')
        except (ValueError, OSError) as exc:
            h.close_connection = True
            h._send(400, json.dumps({'error':str(exc)}), 'application/json')

    def action(self, h, form, action):
        try:
            row = self.row(h,form)
            session = form.get('sesion','')
            if action == 'attach':
                if dt.date.fromisoformat(form.get('fecha','')) > dt.date.fromisoformat(self.today()):
                    raise ValueError('La fecha está en el futuro.')
                session = rec.attach(row,form.get('archivo',''),form.get('fecha',''),form.get('ronda',''))
            else:
                rec.load(row,session)  # validates role ownership before every operation
            if action == 'transcribe':
                self.start_transcription(row,session)
            elif action == 'text':
                if rec.transcript(row,session):
                    raise ValueError('Ya hay una transcripción; corrígela en la revisión.')
                rec.save_segments(row,session,rec.text_segments(form.get('texto','')),timed=False)
            elif action == 'review':
                data = rec.transcript(row,session)
                segments = [{**{k:v for k,v in s.items() if k != 'proposal'},'speaker':form.get('voz'+str(i),'?'),'text':form.get('texto'+str(i),s['text'])} for i,s in enumerate(data['segments'])]
                rec.save_segments(row,session,segments,data['timed'],form.get('revision',''))
            elif action == 'voice':
                rec.propose_self(row,session,form.get('voz',''),form.get('revision',''))
            elif action == 'evaluate':
                rec.evaluate(row,session,form.get('debrief'))
            h._flash('ok','Transcripción en curso; puedes seguir usando la app.' if action == 'transcribe' else 'Guardado en este Mac.')
        except (ValueError, OSError) as exc:
            h._flash('err',str(exc))
        h._redirect('/grabaciones?' + urllib.parse.urlencode({'k':form.get('k',''),'sesion':locals().get('session','')}))

    def start_transcription(self, row, session):
        rec.dependencies()  # fail gracefully before starting a long-running worker
        if any(value == 'Transcribiendo en este Mac…' for value in self.jobs.values()):
            raise ValueError('Ya se está transcribiendo una grabación. Espera a que termine.')
        if rec.transcript(row,session):
            raise ValueError('La transcripción ya existe; no se reemplazan tus correcciones.')
        saved = rec.load(row,session)
        audio = rec.audio_path(saved)
        identity = (row['key'],session)
        self.jobs[identity] = 'Transcribiendo en este Mac…'
        def work():
            try:
                segments = rec.local_transcribe(audio)
                segments, problem = rec.with_voices(audio, segments)
                with self.app.lock:
                    if not rec.transcript(row,session):
                        rec.save_segments(row,session,segments)
                    self.jobs[identity] = 'Transcripción lista. Confirma tu voz y revisa el texto.' + (' ' + problem if problem else '')
            except Exception as exc:
                failures.record('POST /grabaciones/transcribir', exc)
                with self.app.lock:
                    self.jobs[identity] = 'No pude transcribir. El audio sigue local; revisa la instalación o pega una transcripción.'
        threading.Thread(target=work,daemon=True).start()

    def privacy(self, h, form):
        try:
            row = self.row(h,form)
            session = form.get('sesion','')
            snapshot = coach.preview(row,session,form.get('nombres','').splitlines())
            token = secrets.token_urlsafe(18)
            h.sess['coach_preview'] = (token,snapshot)
            provider = providers.PROVIDERS[second_reader.selection('coaching')['provider']]
            body = ('<h1>Revisar antes de enviar</h1><p class=sub>Solo este texto saldrá a ' + e(provider['company']) + '; el audio y los archivos de transcripción permanecen locales.</p>'
                    '<p>Comprueba nombres, apodos y empresas en TODO el texto. Si queda alguno, vuelve y agrégalo a la lista. La detección automática puede omitir nombres. El proveedor se elige en Claude y gastos.</p>'
                    '<div class=box><pre>' + e(snapshot['text']) + '</pre></div>'
                    f'<form method=post action=/grabaciones/coaching>{hidden(h,k=row["key"],sesion=session,revision=token)}'
                    '<label><input style="width:auto" type=checkbox name=confirmo value=si required> Revisé el texto completo y no quedan nombres de personas ni empresas.</label>'
                    '<button>Enviar este texto y evaluar con ' + e(provider['label']) + '</button></form>'
                    f'<p><a href="{e(self.url(row,session))}">Volver para corregir nombres</a></p>')
            h.page('/en-curso','Revisar texto sin nombres',body)
        except (ValueError,OSError) as exc:
            h._flash('err',str(exc))
            h._redirect('/grabaciones?' + urllib.parse.urlencode({'k':form.get('k',''),'sesion':form.get('sesion','')}))

    def coaching(self, h, form):
        try:
            row = self.row(h,form)
            preview = h.sess.get('coach_preview')
            if not preview or preview[0] != form.get('revision'):
                raise ValueError('La revisión venció; prepara el texto sin nombres de nuevo.')
            session, snapshot = form.get('sesion', ''), preview[1]
            coach.validate_preview(row, session, snapshot, form.get('confirmo') == 'si')
            def work():
                coach.coach(row, session, snapshot, True, lock=self.app.lock)
                return self.url(row, session)
            self.llm_jobs.start(h, work, label=f"Evaluando entrevista con {second_reader.credit('coaching')}...", back=self.url(row, session))
            h.sess.pop('coach_preview',None)
            return h._redirect('/claude')
        except (ValueError,OSError) as exc:
            h._flash('err',str(exc))
        h._redirect('/grabaciones?' + urllib.parse.urlencode({'k':form.get('k',''),'sesion':form.get('sesion','')}))

    def audio(self, h):
        """Runs outside the app lock (its route is declared lock="own"): the lock covers finding the recording and reading the
        range asked for, and the answer goes out after it, so an audio element that stops reading once it has buffered
        enough keeps no screen waiting."""
        with self.app.lock:
            try:
                row = self.row(h)
                path = rec.audio_path(rec.load(row,h.q.get('sesion','')))
                if not path.is_file() or path.suffix.lower() not in rec.AUDIO:
                    raise ValueError('Audio no disponible.')
                # A recording is bounded at intake. Seeking uses standard byte ranges.
                size = path.stat().st_size
                start,end = 0,size-1
                requested = h.headers.get('Range')
                if requested:
                    import re
                    m = re.fullmatch(r'bytes=(\d+)-(\d*)',requested)
                    if not m: return h._send(416,'',headers=[('Content-Range',f'bytes */{size}')])
                    start,end = int(m[1]),int(m[2]) if m[2] else size-1
                    if not 0 <= start <= end < size: return h._send(416,'',headers=[('Content-Range',f'bytes */{size}')])
                copy = uploads.snapshot(path, start, end-start+1)
            except (ValueError,OSError) as exc:
                return h._plain(404,str(exc))
        with copy:
            mime = {'.m4a':'audio/mp4','.mp4':'audio/mp4','.mp3':'audio/mpeg','.wav':'audio/wav','.webm':'audio/webm','.ogg':'audio/ogg','.flac':'audio/flac'}[path.suffix.lower()]
            headers=[('Accept-Ranges','bytes')]
            if requested: headers.append(('Content-Range',f'bytes {start}-{end}/{size}'))
            h._send(206 if requested else 200,copy,mime,headers)
