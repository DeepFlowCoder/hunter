"""Session-owned reviewed Claude work. Only the worker waits on the network."""
import threading
import urllib.parse

try:
    import app_core as core
    import bank_ui as ui
    import failures
    import second_reader
except ImportError:
    from tooling import app_core as core
    from tooling import bank_ui as ui
    from tooling import failures
    from tooling import second_reader


try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

class Jobs:
    def routes(self):
        return [
            rutas.Route("GET", "/claude", self.show),
        ]

    def __init__(self, lock):
        self.lock = lock

    def start(self, h, action, *, label, back, key=None, after=None, source=None):
        # Called by an authenticated, CSRF-checked POST under the app lock.
        # `after()` runs once the action succeeded, in the same locked step that ends the job, so it can
        # start the session's next job without a page ever seeing the slot empty.
        current = h.sess.get('llm_job')
        if current and current['running']:
            raise ValueError('El modelo ya está trabajando. Espera el resultado antes de pedir otro.')
        job = {'running': True, 'label': label, 'back': back, 'key': key, 'done': threading.Event()}
        h.sess['llm_job'] = job

        source = source or failures.route(h)  # taken now when not given: the worker outlives the request

        def work():
            try:
                url = action()
                with self.lock:
                    job['url'] = url
            except (ValueError, OSError) as exc:
                with self.lock:
                    job['error'] = str(exc)
            except Exception as exc:
                failures.record(source, exc)
                with self.lock:
                    job['error'] = 'No pude completar el trabajo del modelo. Intenta de nuevo.'
            finally:
                with self.lock:
                    job['running'] = False
                    job['done'].set()
                    if after and 'error' not in job:
                        try:
                            after()
                        except Exception as exc:
                            failures.record(source, exc)
                            job['error'] = 'No pude iniciar la lectura. Abre la vacante y pide «Leer con el modelo».'

        try:
            threading.Thread(target=work, daemon=True).start()
        except RuntimeError:
            h.sess.pop('llm_job', None)
            raise ValueError('No pude iniciar el trabajo del modelo. Intenta de nuevo.') from None

    def read_role(self, h, key, profiles, *, targets_path):
        """Read one role's description with the model in the background: "started", "busy" (this
        session already has a job) or "no-description"."""
        with self.lock:
            row = core.find_row(key, targets_path)
        if not row or not row['jd_path']:
            return 'no-description'
        secs = second_reader.typical_seconds('evaluador', second_reader.selection('calificacion')['model'])
        back = '/vacante?k=' + urllib.parse.quote(key, safe='')

        def work():
            caller = second_reader.Caller(lock=self.lock)
            core._read_captured(key, profiles, lock=self.lock, targets_path=targets_path, caller=caller)
            # A provider failure returns no reading and no exception: say its cause instead of reverting silently.
            # Only this job's own call counts: last_error() is process-wide and a concurrent search can set it.
            error = second_reader.last_error()
            if caller.failed and error:
                raise ValueError(second_reader.error_message(error))
            if second_reader.pending_reason(key) == 'unpriced':
                raise ValueError('La app no tiene precio para este modelo y no gasta en él. Elige otro en Claude y gastos.')
            if second_reader.pending_reason(key) == 'unreadable':
                raise ValueError('No pude leer el archivo de estado; no llamé al modelo ni gasté nada.')
            return back

        try:
            with self.lock:  # start() mutates the session's job and expects the app lock, which /pegar and /capturar do not hold
                self.start(h, work, label='Leyendo la descripción…' + (f' ≈{round(secs)} s' if secs else ''),
                           back=back, key=key)
        except ValueError:
            return 'busy'
        return 'started'

    def reading(self, h, key):
        """This session's reading of role `key`: {'running', 'label'} or, once finished, {'error'} (consumed)."""
        job = h.sess.get('llm_job')
        if not job or job.get('key') != key:
            return None
        if job['running']:
            return {'running': True, 'label': job['label']}
        h.sess.pop('llm_job', None)
        return {'running': False, 'error': job.get('error')}

    def show(self, h):
        job = h.sess.get('llm_job')
        if not job:
            return h._redirect('/')
        if job['running'] and job.get('opens'):
            return h._redirect(job['back'])  # a capture's reading: the vacante shows its own progress
        if not job['running']:
            h.sess.pop('llm_job', None)
            if job.get('error'):
                h._flash('err', job['error'])
            return h._redirect(job.get('url') or job['back'])
        h.page('/en-curso', 'Modelo',
               f'<h1 role=status>{ui.e(job["label"])}</h1>'
               '<p>Puedes seguir usando la app. Esta página se actualiza sola.</p>'
               '<p><a href=/claude>Actualizar estado</a> · <a href=/>Ir al inicio</a></p>'
               f'<script nonce="{h.nonce}">setTimeout(() => location.reload(), 1500);</script>')
