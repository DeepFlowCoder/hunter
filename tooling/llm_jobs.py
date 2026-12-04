"""Session-owned reviewed Claude work. Only the worker waits on the network."""
import threading

try:
    import bank_ui as ui
except ImportError:
    from tooling import bank_ui as ui


class Jobs:
    def __init__(self, lock):
        self.lock = lock

    def start(self, h, action, *, label, back):
        # Called by an authenticated, CSRF-checked POST under the app lock.
        current = h.sess.get('llm_job')
        if current and current['running']:
            raise ValueError('Claude ya está trabajando. Espera el resultado antes de pedir otro.')
        job = {'running': True, 'label': label, 'back': back, 'done': threading.Event()}
        h.sess['llm_job'] = job

        def work():
            try:
                url = action()
                with self.lock:
                    job['url'] = url
            except (ValueError, OSError) as exc:
                with self.lock:
                    job['error'] = str(exc)
            except Exception:
                with self.lock:
                    job['error'] = 'No pude completar el trabajo de Claude. Intenta de nuevo.'
            finally:
                with self.lock:
                    job['running'] = False
                    job['done'].set()

        try:
            threading.Thread(target=work, daemon=True).start()
        except RuntimeError:
            h.sess.pop('llm_job', None)
            raise ValueError('No pude iniciar el trabajo de Claude. Intenta de nuevo.') from None

    def show(self, h):
        job = h.sess.get('llm_job')
        if not job:
            return h._redirect('/')
        if not job['running']:
            h.sess.pop('llm_job', None)
            if job.get('error'):
                h._flash('err', job['error'])
            return h._redirect(job.get('url') or job['back'])
        h.page('/en-curso', 'Claude',
               f'<h1 role=status>{ui.e(job["label"])}</h1>'
               '<p>Puedes seguir usando la app. Esta página se actualiza sola.</p>'
               '<p><a href=/claude>Actualizar estado</a> · <a href=/>Ir al inicio</a></p>'
               f'<script nonce="{h.nonce}">setTimeout(() => location.reload(), 1500);</script>')
