"""The «Ensayar en voz alta» block of Preparar's Practicar view and its three routes (Mac only)."""
import json

try:
    import bank
    import ensayo
    import interviews
    import prep
    import uploads
except ImportError:
    from tooling import bank, ensayo, interviews, prep, uploads

from html import escape as e

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

# Read once at import: the spool ceiling is the product's, not a test's patch of the handler's constant.
SPOOL_AUDIO = ensayo.MAX_AUDIO


SCRIPT = r'''
const rehearsal = document.querySelector('[data-rehearsal]');
if (rehearsal) {
  const say = rehearsal.querySelector('[data-say]'), stop = rehearsal.querySelector('[data-stop]');
  const clock = rehearsal.querySelector('[data-rec-clock]');
  const note = rehearsal.querySelector('[role=status]'), out = rehearsal.querySelector('[data-result]');
  let recorder, chunks = [], began = 0, ticker = 0;
  const finish = () => { clearInterval(ticker); clock.hidden = true; };
  const upload = async (blob, seconds) => {
    note.textContent = 'Pasando tu respuesta a texto en este Mac…';
    const type = recorder.mimeType.includes('mp4') ? '.mp4' : '.webm';
    const query = new URLSearchParams({k: rehearsal.dataset.k, ronda: rehearsal.dataset.round, n: rehearsal.dataset.n,
                                       extension: type, segundos: String(seconds)});
    const response = await fetch('/preparar/ensayo/subir?' + query, {method: 'POST',
      headers: {'X-CSRF-Token': rehearsal.dataset.csrf, 'Content-Type': 'application/octet-stream'}, body: blob});
    const started = await response.json();
    if (!response.ok) throw new Error(started.error || 'No pude guardar tu respuesta.');
    for (;;) {
      await new Promise(done => setTimeout(done, 1500));
      const state = await (await fetch('/preparar/ensayo/estado?id=' + encodeURIComponent(started.id))).json();
      if (state.status === 'working') continue;
      if (state.status === 'ok') { out.innerHTML = state.html; note.textContent = ''; return; }
      throw new Error(state.error || 'No pude pasar tu respuesta a texto.');
    }
  };
  say.addEventListener('click', async () => {
    say.disabled = true; out.textContent = '';
    try {
      note.textContent = 'Preparando la pregunta…';
      const stream = await navigator.mediaDevices.getUserMedia({audio: true});
      const spoken = new Audio('/preparar/ensayo/voz?' + new URLSearchParams({k: rehearsal.dataset.k, ronda: rehearsal.dataset.round, n: rehearsal.dataset.n}));
      await new Promise((done, fail) => { spoken.onended = done; spoken.onerror = () => fail(new Error('No pude decir la pregunta.')); spoken.play().catch(fail); });
      chunks = []; recorder = new MediaRecorder(stream);
      recorder.ondataavailable = event => chunks.push(event.data);
      recorder.onstop = async () => {
        stream.getTracks().forEach(track => track.stop()); finish();
        try { await upload(new Blob(chunks, {type: recorder.mimeType}), Math.round((Date.now() - began) / 1000)); }
        catch (error) { note.textContent = error.message; }
        say.disabled = false; say.hidden = false; stop.hidden = true;
      };
      began = Date.now(); recorder.start(); say.hidden = true; stop.hidden = false;
      note.textContent = 'Grabando tu respuesta…'; clock.textContent = '0:00'; clock.hidden = false;
      ticker = setInterval(() => { const s = Math.floor((Date.now() - began) / 1000); clock.textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }, 250);
    } catch (error) {
      note.textContent = error.name === 'NotAllowedError' ? 'Hunter no tiene permiso para el micrófono. Actívalo en Ajustes del Sistema → Privacidad y seguridad → Micrófono.' : error.message;
      say.disabled = false;
    }
  });
  stop.addEventListener('click', () => { if (recorder && recorder.state === 'recording') recorder.stop(); });
}
'''


def result_html(done):
    items = ''.join(f'<li class="{"ok" if done["marks"][m] else "miss"}">{"✓" if done["marks"][m] else "✗"} {e(ensayo.LABELS[m])}</li>'
                    for m in ensayo.MARKS)
    minutes, seconds = divmod(done['seconds'], 60)
    return (f'<section class=box><p class=eyebrow>Tu respuesta · {minutes}:{seconds:02d}</p><ul>{items}</ul>'
            f'<details><summary>Lo que entendí</summary><p>{e(done["answer"])}</p></details></section>')


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/preparar/ensayo/voz", self.voice, lock="own"),
            rutas.Route("GET", "/preparar/ensayo/estado", self.state),
            rutas.Route("POST", "/preparar/ensayo/subir", self.upload, upload=SPOOL_AUDIO),
        ]

    def __init__(self, app, find_row, today, assemble, jobs=None, roles=lambda: [], debriefs=interviews.records):
        self.app, self.find_row, self.today, self.assemble = app, find_row, today, assemble
        self.rows, self.debriefs = roles, debriefs
        self.jobs = jobs or ensayo.Jobs()

    def usable(self, h):
        return ensayo.available() and (h.sess or {}).get('via') != 'phone'

    def focus_html(self, rows, debriefs):
        """The four checklist tallies across real interviews, debriefs and practice; the weakest one is named in words."""
        ranked = ensayo.weak_spots(rows, debriefs)
        if not any(x['total'] for x in ranked):
            return ''
        top = ensayo.weakest(ranked)
        tallies = ''.join(f'<li>{e(ensayo.LABELS[x["mark"]])}: faltó en {x["misses"]} de {x["total"]}</li>' for x in ranked if x['total'])
        words = (f'<p><b>{e(ensayo.LABELS[top["mark"]])}</b>: faltó en {top["misses"]} de {top["total"]} respuestas '
                 f'entre tus entrevistas reales y tus ensayos.</p><p>{e(ensayo.ADVICE[top["mark"]])}</p>' if top else
                 '<p class=hint>Aún hay pocas respuestas para decir qué te falla más; con tres o más lo digo.</p>')
        mark = f' data-weakest="{e(top["mark"])}"' if top else ''
        return f'<section class=box{mark}><p class=eyebrow>Lo que más te falla</p>{words}<ul>{tallies}</ul></section>'

    def can_record(self, h):
        """True where `block` draws the recorder: the Mac window with its transcription model in place."""
        return self.usable(h) and not ensayo.lacking()

    def block(self, h, row, round_name, n):
        if not self.usable(h):
            return ''
        lacking = ensayo.lacking()
        if lacking:
            steps = ''.join(f'<li>{e(name)}: <code>{e(command)}</code></li>' for name, command in lacking)
            return ('<section class=box><p class=eyebrow>Ensayar en voz alta</p><p>Antes de grabar, este Mac necesita pasar tu voz a texto '
                    f'sin salir de él. Falta:</p><ul>{steps}</ul><p class=hint>Hunter no instala nada: corre esos pasos en tu terminal '
                    'y vuelve a abrir esta página.</p></section>')
        data = {'k': row['key'], 'round': round_name, 'n': n, 'csrf': h.sess['csrf']}
        attrs = ' '.join(f'data-{k}="{e(str(v))}"' for k, v in data.items())
        return (f'<section class=box data-rehearsal {attrs}><p class=eyebrow>Ensayar en voz alta</p>'
                '<p>Hunter te hace la pregunta con la voz de tu Mac y graba tu respuesta aquí. El audio no sale de tu Mac y se borra '
                'en cuanto tiene su texto.</p><button class="btn p" type=button data-say>Hacerme la pregunta</button> '
                '<p class=count role=timer aria-live=off data-rec-clock hidden>0:00</p><p role=status class=hint></p>'
                '<button class=btn type=button data-stop hidden>Terminar mi respuesta</button> '
                '<div data-result></div></section>')

    def _question(self, h):
        row = self.find_row(h.q.get('k', ''))
        if row is None:
            raise ValueError('No encuentro esa vacante.')
        round_name = prep.round_for(row, h.q.get('ronda', ''))
        items = prep.plan(self.assemble(row, round_name))
        try:
            n = int(h.q.get('n', ''))
        except ValueError:
            n = 0
        if not 1 <= n <= len(items):
            raise ValueError('No encuentro esa pregunta.')
        item = items[n - 1]
        return row, round_name, item.get('say') or item['ask']  # the words Practicar shows, so the voice and the saved attempt match them

    def _refuse(self, h):
        if not self.usable(h):
            h._send(403, json.dumps({'error': 'El ensayo hablado solo funciona en la Mac, en la ventana de Hunter.'}), 'application/json')
            return True
        return False

    def voice(self, h):
        if self._refuse(h):
            return
        try:
            with self.app.lock:  # this route is unlocked in the dispatcher: `say` must not hold every screen
                _, _, ask = self._question(h)
            wav = ensayo.speak(ask)
        except (ValueError, OSError) as exc:
            return h._send(400, json.dumps({'error': str(exc)}), 'application/json')
        h._send(200, wav, 'audio/wav')

    def upload(self, h):
        if self._refuse(h):
            return
        try:
            row, round_name, ask = self._question(h)
            length = uploads.read_length(h, ensayo.MAX_AUDIO)
            extension = ensayo.clean_extension(h.q.get('extension', ''))
            try:
                seconds = min(max(float(h.q.get('segundos', '0')), 0), ensayo.MAX_SECONDS)
            except ValueError:
                seconds = 0.0
            audio = ensayo.receive(h.rfile, length, extension)
        except (ValueError, OSError) as exc:
            h.close_connection = True
            return h._send(400, json.dumps({'error': str(exc)}), 'application/json')
        today = self.today()

        def work():
            try:
                text = ensayo.transcribe(audio)
            finally:
                ensayo.discard(audio)  # practice audio never outlives its transcription attempt
            if not text:
                raise ValueError('No escuché nada en tu respuesta; inténtalo otra vez.')
            records = bank.library()
            with self.app.lock:
                done = ensayo.record(row, ask, text, seconds, today, records)
            return result_html(done)
        h._send(200, json.dumps({'id': self.jobs.start(work)}), 'application/json')

    def state(self, h):
        if self._refuse(h):
            return
        state = self.jobs.get(h.q.get('id', ''))
        h._send(200, json.dumps({'status': state['status'], 'error': state.get('error', ''), 'html': state.get('result', '')}),
                'application/json')
