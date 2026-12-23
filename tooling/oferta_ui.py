"""«Oferta» of one role: keep a flagged offer mail encrypted on this Mac and (later parts) coach the negotiation."""
import urllib.parse

try:
    import app_core as core
    import gmail_alerts
    import mail_replies
    import ofertas
    import ui_text
    from ui_base import _e
except ImportError:
    from tooling import app_core as core, gmail_alerts, mail_replies, ofertas, ui_text
    from tooling.ui_base import _e

PATH = '/oferta'


def url(row):
    return PATH + '?k=' + urllib.parse.quote(row['key'], safe='')


class Views:
    def __init__(self, app):
        self.app = app
        self.swept = ''

    def keychain(self):
        return gmail_alerts.Keychain(service=ofertas.SERVICE)

    def sweep(self):
        """At most once a day, under the app lock: kept offers whose role left Oferta 30 days ago are deleted."""
        today = core._today()
        if self.swept == today:
            return
        self.swept = today
        ofertas.sweep(today, {r['key']: r.get('status') or '' for r in core.db_rows('SELECT key, status FROM opportunities')})

    def _row(self, key):
        row = core.find_row(key, self.app.targets_path)
        if row is None:
            raise ValueError('No encuentro esa vacante.')
        return row

    def page(self, h, row):
        back = (url(row), 'Oferta')
        events = [e for e in mail_replies.load_events() if e.get('key') == row['key']]
        csrf = h.sess['csrf']

        def form(action, mail_id, label, cls='btn'):
            return (f'<form method=post action="{PATH}/{action}" class=inline><input type=hidden name=csrf value="{_e(csrf)}">'
                    f'<input type=hidden name=k value="{_e(row["key"])}"><input type=hidden name=id value="{_e(mail_id)}">'
                    f'<button class="{cls}">{label}</button></form>')
        out = [f'<h1>Oferta · {_e(row.get("company") or "")}</h1><p class=sub>{_e(row.get("title") or "")}</p>']
        for e in ofertas.pending(events):
            out.append(f'<section class=box><h2>Este correo parece una oferta</h2>'
                       f'<p>Es del {_e(ui_text.date(e.get("at")))}. Si quieres, Hunter lo lee una vez en tu Gmail y lo guarda '
                       'cifrado en este Mac, con una llave de tu Llavero. Se borra 30 días después de que la vacante salga de Oferta. '
                       'Nada sale de tu Mac.</p>' + form('guardar', e['id'], 'Guardar cifrada', 'btn p')
                       + form('descartar', e['id'], 'No es una oferta') + '</section>')
        for kept in ofertas.kept(row['key']):
            out.append(f'<section class=box data-offer="{_e(kept["id"])}"><h2>Oferta guardada</h2>'
                       f'<p>Guardada el {_e(ui_text.date(kept["saved_on"]))}, cifrada en este Mac.</p>'
                       + form('borrar', kept['id'], 'Borrar ahora') + '</section>')
        if len(out) == 1:
            out.append('<p class=hint>Todavía no hay una oferta en tu correo para esta vacante.</p>')
        return ''.join(out), back

    def show(self, h):
        try:
            row = self._row(h.q.get('k', ''))
            self.sweep()
        except (ValueError, OSError) as exc:
            return h._plain(404, str(exc))
        body, _ = self.page(h, row)
        h.page('/en-curso', 'Oferta', body, parent=('/vacante?k=' + urllib.parse.quote(row['key'], safe=''), 'Vacante'))

    def _event(self, row, mail_id):
        found = next((e for e in mail_replies.load_events() if e.get('id') == mail_id and e.get('key') == row['key'] and e.get('offer')), None)
        if found is None:
            raise ValueError('No encuentro ese correo; recarga la página.')
        return found

    def keep(self, h, form):
        """Network and Keychain outside the app lock; the sealed write and the index inside it."""
        row = None
        try:
            row = self._row(form.get('k', ''))
            event = self._event(row, form.get('id', ''))
            if event['id'] in ofertas.index():
                raise ValueError('Esa oferta ya está guardada o descartada.')
            raw = gmail_alerts.fetch_message(self.app.keychain, event['id'])
            keychain = self.keychain()
            ofertas.mac_key(keychain)
            with self.app.lock:
                ofertas.keep(event, keychain, core._today(), fetch=lambda _id: raw)
            h._flash('ok', 'Guardé la oferta cifrada en este Mac.')
        except (ValueError, OSError, gmail_alerts.GmailError) as exc:
            h._flash('err', str(exc))
        h._redirect(url(row) if row else PATH)

    def dismiss(self, h, form):
        try:
            row = self._row(form.get('k', ''))
            event = self._event(row, form.get('id', ''))
            with self.app.lock:
                ofertas.dismiss(event['id'])
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect(PATH)
        h._redirect(url(row))

    def delete(self, h, form):
        try:
            row = self._row(form.get('k', ''))
            mail_id = form.get('id', '')
            if (ofertas.index().get(mail_id) or {}).get('key') != row['key']:
                raise ValueError('Esa oferta no es de esta vacante.')
            with self.app.lock:
                ofertas.forget(mail_id)
            h._flash('ok', 'Borré la oferta guardada.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect(PATH)
        h._redirect(url(row))
