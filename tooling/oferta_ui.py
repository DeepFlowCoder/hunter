"""«Oferta» of one role: keep a flagged offer mail encrypted on this Mac and (later parts) coach the negotiation."""
import hashlib
from pathlib import Path
import urllib.parse

try:
    import app_core as core
    from app_core import append_decision
    import failures
    import gmail_alerts
    import mail_replies
    import memoria
    import negociacion
    import negociacion_ai
    import ofertas
    import salary_text
    import workflow
    import state_file
    import ui_text
    import ui_base
    from ui_base import _e
except ImportError:
    from tooling import app_core as core, failures, gmail_alerts, mail_replies, memoria, negociacion, negociacion_ai, ofertas, salary_text, state_file, ui_text, workflow
    from tooling.app_core import append_decision
    from tooling import ui_base
    from tooling.ui_base import _e

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

PATH = '/oferta'
# The app's script-src takes only the page's nonce, which blocks inline ondrop/ondragover attributes: the drop is wired here.
DROP_SCRIPT = (
    "(function(){var t=document.getElementById('oferta-texto');if(!t)return;"
    "t.addEventListener('dragover',function(e){e.preventDefault()});"
    "t.addEventListener('drop',function(e){e.preventDefault();var f=e.dataTransfer.files[0];"
    "if(f)f.text().then(function(x){t.value=x})})})();"
    # Without a script the ask form keeps its three fields; with one it shows only the chosen ask's, and the line under it
    # compares what is typed with the offer (the same sentence negociacion.ask_line writes for the saved ask).
    "(function(){var f=document.getElementById('oferta-pedir');if(!f)return;var s=f.elements.ask,l=f.querySelector('.ask-line');"
    "function n(x){return parseFloat(String(x).replace(/,/g,''))}"
    "function line(){var o=n(f.dataset.yearly),k=s.value,v;"
    "if(k==='base'){v=n(f.elements.ask_amount.value)*n(f.dataset.mult);"
    "return v>o?v.toLocaleString('en-US',{maximumFractionDigits:0})+' al año, '+(100*(v-o)/o).toFixed(1)+' % sobre la oferta':''}"
    "if(k==='vacation'){var w;v=parseInt(f.elements.ask_days.value,10);w=parseInt(f.dataset.vacation,10);"
    "return v>0?v+' días'+(w>=0&&v>w?', '+(v-w)+' más que la oferta':''):''}"
    "return k===l.dataset.kind?l.dataset.saved:''}"
    "function show(){f.querySelectorAll('[data-ask]').forEach(function(e){e.hidden=e.getAttribute('data-ask')!==s.value});l.textContent=line()}"
    "s.addEventListener('change',show);f.addEventListener('input',show);show()})();")
# What a Keychain, the window program, Gmail or a private file can refuse: shown as one sentence, never a 500 page.
_ERRORS = (ValueError, OSError, gmail_alerts.GmailError, state_file.Unreadable)


def url(row):
    return PATH + '?k=' + urllib.parse.quote(row['key'], safe='')


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/oferta", self.show, lock="own"),
            rutas.Route("POST", "/oferta/guardar", self.keep, lock="own"),
            rutas.Route("POST", "/oferta/terminos", self.confirm, lock="own"),
            rutas.Route("POST", "/oferta/pedir", self.choose, lock="own"),
            rutas.Route("POST", "/oferta/redaccion/encender", self.turn_on),
            rutas.Route("POST", "/oferta/redactar", self.write, lock="own"),
            rutas.Route("POST", "/oferta/pegar", self.paste, lock="own"),
            rutas.Route("POST", "/oferta/descartar", self.dismiss),
            rutas.Route("POST", "/oferta/borrar", self.delete),
        ]

    def __init__(self, app):
        self.app = app
        self.swept = ''

    def keychain(self):
        return gmail_alerts.Keychain(service=ofertas.SERVICE)

    def sweep(self):
        """At most once a day, under the app lock: kept offers whose role left Oferta 30 days ago are deleted.
        A failure is recorded and the page goes on; the next day tries again."""
        today = core._today()
        if self.swept == today:
            return
        self.swept = today
        try:
            self._sweep(today)
        except Exception as exc:  # noqa: BLE001 - daily housekeeping must never turn a page into a 500
            failures.record('oferta barrido', exc)

    def _sweep(self, today):
        ofertas.sweep(today, {r['key']: r.get('status') or '' for r in core.db_rows('SELECT key, status FROM opportunities')})

    def _row(self, key):
        with self.app.lock:
            row = core.find_row(key, self.app.targets_path)
        if row is None:
            raise ValueError('No encuentro esa vacante.')
        return row

    def page(self, h, row):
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
                       'cifrado en este Mac, con una llave de tu Llavero. Al guardarla, la vacante pasa a Oferta. Se borra 30 días después de que la vacante salga de Oferta. '
                       'Nada sale de tu Mac.</p>' + form('guardar', e['id'], 'Guardar cifrada', 'btn p')
                       + form('descartar', e['id'], 'No es una oferta') + '</section>')
        for kept in ofertas.kept(row['key']):
            out.append(f'<section class=box data-offer="{_e(kept["id"])}"><h2>Oferta guardada</h2>'
                       f'<p>Guardada el {_e(ui_text.date(kept["saved_on"]))}, cifrada en este Mac.</p>'
                       + self.coach(h, row, kept) + form('borrar', kept['id'], 'Borrar ahora')
                       + '<p class=hint>Borra el texto cifrado de la oferta; los términos que confirmaste se quedan.</p></section>')
        shown = {k['id'] for k in ofertas.kept(row['key'])}
        for mail_id, saved in ofertas.terms_for(row['key']).items():
            if mail_id not in shown and saved.get('terms'):
                hidden = (f'<input type=hidden name=csrf value="{_e(csrf)}"><input type=hidden name=k value="{_e(row["key"])}">'
                          f'<input type=hidden name=id value="{_e(mail_id)}">')
                out.append('<section class=box><h2>Términos de una oferta</h2><p class=hint>El texto de esa oferta no está en este Mac '
                           '(llegó con tus datos o ya se borró); los términos que confirmaste siguen aquí.</p>'
                           + self.negotiation(h, row, hidden, saved) + '</section>')
        empty = len(out) == 1
        if empty:
            out.append(self.empty_note())
        out.append(self.paste_form(csrf, row, folded=not empty))
        return ''.join(out)

    def empty_note(self):
        """No offer yet. With Gmail not connected no mail can arrive, so say so and point at Fuentes."""
        gmail = gmail_alerts.shown_state()
        if gmail.get('connected'):
            return '<p class=hint>Todavía no hay una oferta en tu correo para esta vacante.</p>'
        why = 'Hunter perdió el acceso a tu Gmail' if gmail.get('needs_reconnect') else 'Gmail no está conectado'
        return (f'<p class=hint>{why}, así que ninguna oferta puede llegar de tu correo. '
                '<a href="/fuentes?fuente=gmail">Conéctalo en Fuentes</a>, o pega la oferta aquí abajo.</p>')

    def paste_form(self, csrf, row, folded=True):
        """An offer that came by another road: pasted or dropped as text, sealed exactly like a mail. On a page with
        nothing else it is the one thing to do there, so it stands open instead of folded."""
        title = 'Me llegó la oferta por otro lado'
        form = (f'<form method=post action="{PATH}/pegar"><input type=hidden name=csrf value="{_e(csrf)}">'
                f'<input type=hidden name=k value="{_e(row["key"])}">'
                '<p class=hint>Pega el texto de la oferta o suelta aquí un archivo de texto. Hunter lo guarda cifrado en este Mac, '
                'igual que un correo, y no lo envía a ningún lado.</p>'
                '<label for=oferta-texto>Texto de la oferta</label><textarea id=oferta-texto name=text rows=8 required></textarea>'
                f'<p><button class="btn{"" if folded else " p"}">Guardar cifrada</button></p></form>')
        if folded:
            return f'<details class=fold><summary>{title}</summary>{form}</details>'
        return f'<section class=box><h2>{title}</h2>{form}</section>'

    def references(self, h, row):
        """What the person already gave Hunter, as yearly figures: the minimum of the profile that scored this role, the
        stated target, the posting's pay."""
        floor = target = None
        with self.app.lock:
            profiles = list(h._profiles())
            try:
                _, res = core.score_row(row, profiles, memo=getattr(self.app, 'scores', None))
                scoring = next((p for name, p in profiles if name == res.get('profile')), None)
                said = memoria.answers(memoria.load()) or {}
            except (state_file.Unreadable, OSError, KeyError):
                scoring, said = None, {}
        hard = float((((scoring or {}).get('comp') or {}).get('hard_floor', 0)) or 0)
        currency = salary_text.minimum_currency(scoring) if scoring else None
        if hard and currency:
            floor = {'yearly': hard, 'currency': currency}
        if said.get('salary'):
            target = {'yearly': said['salary'], 'currency': said.get('currency') or 'MXN'}
        posting = None
        try:
            posting = negociacion.posting_pay(Path(row['jd_path']).read_text(encoding='utf-8')) if row.get('jd_path') else None
        except OSError:
            posting = None
        return floor, target, posting

    def others(self, row):
        out = []
        try:
            stored = ofertas.all_terms()
        except state_file.Unreadable:
            return out
        for role_key, offers in stored.items():
            for other in offers.values():
                terms = other.get('terms')
                if role_key != row['key'] and terms:
                    out.append((f'Otra oferta: {other.get("company") or "otra empresa"}',
                                {'yearly': negociacion.yearly(terms['base']), 'currency': terms['base']['currency']}))
        return out

    def coach(self, h, row, kept):
        """Terms confirmation, then the comparison, the ask and the template message. Code only; a failure says why."""
        keychain, csrf = self.keychain(), h.sess['csrf']
        try:
            text = ofertas.read(kept['id'], keychain)
            saved = ofertas.load_terms(row['key'], kept['id'])
        except _ERRORS as exc:
            return f'<p class=warn>{_e(str(exc))}</p>'
        hidden = (f'<input type=hidden name=csrf value="{_e(csrf)}"><input type=hidden name=k value="{_e(row["key"])}">'
                  f'<input type=hidden name=id value="{_e(kept["id"])}">')
        if not saved.get('terms'):
            return self.confirm_form(hidden, negociacion.extract_terms(text))
        return self.negotiation(h, row, hidden, saved)

    def negotiation(self, h, row, hidden, saved):
        """The comparison, the ask, the messages and the model box, from the terms the person confirmed: no sealed text needed."""
        terms = saved['terms']
        floor, target, posting = self.references(h, row)
        rows = negociacion.comparison(terms, floor=floor, target=target, posting=posting, others=self.others(row))
        base = terms['base']
        table = ''.join(f'<tr><td>{_e(r["label"])}</td><td>{_e(negociacion.money(r["yearly"], r["currency"]))} al año</td>'
                        f'<td>{("%+d%%" % r["gap_pct"]) if r["comparable"] else "otra moneda: no la convierto"}</td></tr>' for r in rows)
        quote = f'<p class=hint>La vacante dijo: «{_e(posting["quote"])}»</p>' if posting else ''
        left = negociacion.days_to_reply(terms, core._today())
        datum = '' if left is None else '<div class=offer-reply>' + ui_base.datum_html(
            'Para responder', 'Hoy' if left == 0 else f'{left} día{"" if left == 1 else "s"}' if left > 0 else f'Venció hace {-left} día{"" if left == -1 else "s"}',
            'La fecha que confirmaste del correo de la oferta', big=True) + '</div>'
        shown = ''.join(
            f'<tr><td>{_e(t["label"])}</td><td>{_e(t["offer"])}</td>'
            f'<td>{_e(negociacion.money(t["yearly"], base["currency"])) if t["yearly"] is not None else "—"}</td></tr>'
            for t in negociacion.term_rows(terms, date=ui_text.date))
        out = [datum + '<h3>Tus términos confirmados</h3>'
               '<table class=terms><thead><tr><th>Término</th><th>La oferta</th><th>Por año</th></tr></thead>'
               f'<tbody>{shown}</tbody></table>'
               f'<p class=hint>Por año va en {_e(base["currency"])}, la moneda de la oferta, sin convertir. El aguinaldo cuenta los días de sueldo diario del base.</p>',
               '<table class=ruler><thead><tr><th>Referencia</th><th>Cifra</th><th>La oferta frente a ella</th></tr></thead><tbody>'
               + (table or '<tr><td colspan=3>Aún no hay cifras tuyas con qué comparar.</td></tr>') + '</tbody></table>' + quote]
        ask = saved.get('ask')
        out.append(self.ask_form(hidden, terms, ask))
        if ask:
            for lang, label in (('es', 'Mensaje en español'), ('en', 'Message in English')):
                body = negociacion.message(terms, ask, company=row.get('company') or '', title=row.get('title') or '', lang=lang)
                out.append(f'<details><summary>{label}</summary><div data-inf-copy class=copy><pre>{_e(body)}</pre></div></details>')
            out.append('<details><summary>Guion de llamada</summary>' + ''.join(
                f'<div data-inf-copy class=copy><pre>{_e(negociacion.call_script(terms, ask, company=row.get("company") or "la empresa", lang=lang))}</pre></div>'
                for lang in ('es', 'en')) + '</details>')
            out.append('<p class=hint>Hunter no envía nada: copia el mensaje y mándalo tú.</p>')
            out.append(self.model_box(hidden, saved))
        return ''.join(out)

    def model_box(self, hidden, saved):
        """The optional model wording: off until the person turns it on for the chosen provider and model."""
        try:
            sel = negociacion_ai.selection()
        except _ERRORS as exc:
            return f'<p class=warn>{_e(str(exc))}</p>'
        model = negociacion_ai.providers.model_name(sel['model'])
        cost = negociacion_ai.per_draft(sel['provider'], sel['model'])
        spend = f'unos US${cost:.2f} por borrador' if cost is not None else 'sin precio conocido'
        draft = saved.get('draft')
        shown = ''
        if draft:
            shown = ('<div data-inf-copy class=copy>' + ''.join(f'<p>{_e(p)}</p>' for p in draft['paragraphs']) + '</div>'
                     f'<p class=hint>Redactado por {_e(draft["short"])}; las cifras las puso Hunter'
                     + (f' y descartó {draft["dropped"]} frase(s) con cifras que no eran tuyas' if draft['dropped'] else '') + '.</p>'
                     + (f'<details><summary>Ver lo que recibió el modelo</summary><pre>{_e(draft["sent"])}</pre></details>' if draft.get('sent') else ''))
        if not negociacion_ai.activated(sel['provider'], sel['model']):
            # The provider and model this text names ride with the form: turning on checks them against the choice now.
            hidden += (f'<input type=hidden name=proveedor value="{_e(sel["provider"])}">'
                       f'<input type=hidden name=modelo value="{_e(sel["model"])}">')
            return (f'<details><summary>Que un modelo redacte el mensaje</summary>{shown}<form method=post action="{PATH}/redaccion/encender">{hidden}'
                    f'<p>Enviaría a {_e(sel["company"])}, al modelo {_e(model)}, solo esto: {_e(negociacion_ai.providers.USES[negociacion_ai.USE]["data"])}. Cuesta {_e(spend)} de tu clave y cuenta en tu presupuesto diario. Lo apagas en Ajustes → Claude y gastos.</p>'
                    f'<button class=btn>Encender con {_e(sel["short"])}</button></form></details>')
        return (f'<details open><summary>Redactar con {_e(sel["short"])} ({_e(model)})</summary>{shown}<form method=post action="{PATH}/redactar">{hidden}'
                f'<p>Envía solo tus términos confirmados y lo que pides ({_e(spend)}).</p>'
                '<label><input type=radio name=lang value=es checked> Español</label> <label><input type=radio name=lang value=en> English</label> '
                '<button class="btn p">Redactar</button></form></details>')

    def confirm_form(self, hidden, found):
        def val(field, default=''):
            return _e(str((found.get(field) or {}).get('value', default)))
        base = (found.get('base') or {}).get('value') or {}
        quotes = ''.join(f'<li>{_e(x["quote"])}</li>' for x in {v['quote']: v for v in found.values()}.values())
        options = lambda items, chosen: ''.join(f'<option value="{k}"{" selected" if k == chosen else ""}>{_e(v)}</option>' for k, v in items)  # noqa: E731
        return (f'<form method=post action="{PATH}/terminos"><h3>Confirma los términos de la oferta</h3>'
                '<p>Hunter los leyó con reglas, no con un modelo. Revisa cada uno y corrígelo si hace falta.</p>'
                + (f'<ul class=ev>{quotes}</ul>' if quotes else '<p class=hint>No encontré cifras; escríbelas tú.</p>') + hidden
                + f'<label>Sueldo base <input name=base_amount inputmode=decimal required value="{_e(str(int(base["amount"])) if base.get("amount") else "")}"></label>'
                f'<label>Moneda <select name=base_currency>{options([(c, c) for c in negociacion.CURRENCIES], base.get("currency", "MXN"))}</select></label>'
                f'<label>Periodo <select name=base_period>{options(negociacion.PERIODS.items(), base.get("period") or "month")}</select></label>'
                f'<label>Bono (%) <input name=bonus_pct inputmode=numeric value="{val("bonus_pct")}"></label>'
                f'<label>Aguinaldo (días) <input name=aguinaldo_days inputmode=numeric value="{val("aguinaldo_days")}"></label>'
                f'<label>Vacaciones (días) <input name=vacation_days inputmode=numeric value="{val("vacation_days")}"></label>'
                f'<label>Acciones u opciones <input name=equity value="{val("equity")}"></label>'
                f'<label>Fecha de inicio <input name=start_date placeholder=AAAA-MM-DD value="{val("start_date")}"></label>'
                f'<label>Responder antes de <input name=reply_by placeholder=AAAA-MM-DD value="{val("reply_by")}"></label>'
                '<button class="btn p">Confirmar términos</button></form>')

    def ask_form(self, hidden, terms, ask):
        """Without a script all three fields show; the page's script keeps only the chosen kind's (see DROP_SCRIPT)."""
        ask = ask or {}
        base = terms['base']
        kinds = ''.join(f'<option value="{k}"{" selected" if k == ask.get("kind") else ""}>{_e(v)}</option>' for k, v in negociacion.ASKS.items())
        saved = negociacion.ask_line(terms, ask, date=ui_text.date) if ask else ''
        return (f'<form method=post action="{PATH}/pedir" id=oferta-pedir data-yearly="{negociacion.yearly(base):.0f}" '
                f'data-mult="{12 if base["period"] == "month" else 1}" data-vacation="{terms.get("vacation_days", -1)}">'
                f'<h3>¿Qué vas a pedir?</h3>{hidden}'
                f'<label>Pedir <select name=ask>{kinds}</select></label>'
                f'<label data-ask=base>Sueldo base que pides, por {"mes" if base["period"] == "month" else "año"} <input name=ask_amount inputmode=decimal value="{_e(str(int(ask["amount"])) if ask.get("amount") else "")}"></label>'
                f'<label data-ask=vacation>Días de vacaciones que pides <input name=ask_days inputmode=numeric value="{_e(str(ask.get("days", "")))}"></label>'
                f'<label data-ask=time>Nueva fecha para responder <input name=ask_until placeholder=AAAA-MM-DD value="{_e(ask.get("until", ""))}"></label>'
                f'<p class=ask-line aria-live=polite data-kind="{_e(ask.get("kind", ""))}" data-saved="{_e(saved)}">{_e(saved)}</p>'
                f'<button class="btn{"" if ask else " p"}">Armar el mensaje</button></form>')

    def _owned(self, row, form):
        """-> the id of an offer kept for this role; ValueError otherwise."""
        mail_id = form.get('id', '')
        if (ofertas.index().get(mail_id) or {}).get('key') != row['key'] and mail_id not in ofertas.terms_for(row['key']):
            raise ValueError('Esa oferta no es de esta vacante.')
        return mail_id

    def _saved(self, h, form, work):
        row = None
        try:
            row = self._row(form.get('k', ''))
            mail_id = self._owned(row, form)
            value = work(ofertas.load_terms(row['key'], mail_id))
            with self.app.lock:
                ofertas.save_terms(row['key'], mail_id, value, row.get('company') or '')
                if value.get('terms', {}).get('reply_by'):
                    self._date(row, value['terms']['reply_by'])
        except _ERRORS as exc:
            h._flash('err', str(exc))
        h._redirect(url(row) if row else PATH)

    def _date(self, row, reply_by):
        """The offer's reply-by date becomes the role's date, the one Hunter's clocks and cards already read."""
        mail_replies.set_offer_deadline(row['key'], row.get('company') or '', reply_by, core._today())

    def turn_on(self, h, form):
        row = None
        try:
            row = self._row(form.get('k', ''))
            sel = negociacion_ai.selection()
            if (form.get('proveedor'), form.get('modelo')) != (sel['provider'], sel['model']):
                raise ValueError('Cambió el modelo de la redacción desde que abriste esta página. Revisa a quién se '
                                 'enviaría y vuelve a encenderla.')
            negociacion_ai.activate(sel['provider'], sel['model'], core._today())
            h._flash('ok', f'Encendí la redacción con {sel["short"]}.')
        except _ERRORS as exc:
            h._flash('err', str(exc))
        h._redirect(url(row) if row else PATH)

    def write(self, h, form):
        """The model call runs outside the app lock; only the save is inside it."""
        row = None
        try:
            row = self._row(form.get('k', ''))
            mail_id = self._owned(row, form)
            saved = ofertas.load_terms(row['key'], mail_id)
            if not saved.get('terms') or not saved.get('ask'):
                raise ValueError('Confirma los términos y elige qué pedir antes de redactar.')
            lang = 'en' if form.get('lang') == 'en' else 'es'
            try:
                result = negociacion_ai.draft(saved['terms'], saved['ask'], lang, company=row.get('company') or '', title=row.get('title') or '',
                                              lock=self.app.lock, today=core._today())
            except negociacion_ai.Unavailable as exc:
                raise ValueError(str(exc)) from None
            with self.app.lock:
                ofertas.save_terms(row['key'], mail_id, {**saved, 'draft': {k: result[k] for k in ('paragraphs', 'dropped', 'short', 'model', 'sent')}},
                                    row.get('company') or '')
            h._flash('ok', 'El borrador está listo; revísalo antes de copiarlo.')
        except _ERRORS as exc:
            h._flash('err', str(exc))
        h._redirect(url(row) if row else PATH)

    def confirm(self, h, form):
        self._saved(h, form, lambda saved: {'terms': negociacion.confirm(form)})

    def choose(self, h, form):
        def work(saved):
            if not saved.get('terms'):
                raise ValueError('Confirma primero los términos de la oferta.')
            return {'terms': saved['terms'], 'ask': negociacion.ask_from(form, saved['terms'])}
        self._saved(h, form, work)

    def show(self, h):
        """Unlocked in the dispatcher: decrypting offers waits on the Keychain and the window program. The role, the
        daily sweep and the shell are read under the lock; the sealed text is opened outside it."""
        try:
            with self.app.lock:
                row = self._row(h.q.get('k', ''))
                self.sweep()
        except _ERRORS as exc:
            return h._plain(404, str(exc))
        try:
            body = self.page(h, row)
        except _ERRORS as exc:
            body = f'<h1>Oferta · {_e(row.get("company") or "")}</h1><p class=warn>{_e(str(exc))}</p>'
        with self.app.lock:
            h.pending = core.undispositioned(self.app.targets_path)
            h.page('/en-curso', 'Oferta', body, script=DROP_SCRIPT, parent=('/vacante?k=' + urllib.parse.quote(row['key'], safe=''), 'Vacante'))

    def _event(self, row, mail_id):
        found = next((e for e in mail_replies.load_events() if e.get('id') == mail_id and e.get('key') == row['key'] and e.get('offer')), None)
        if found is None:
            raise ValueError('No encuentro ese correo; recarga la página.')
        return found

    def _moved_to_offer(self, row):
        """Keeping an offer moves the role to Oferta (the person's yes is the move), with its line in the role's log; the
        sentence it returns is appended to the confirmation."""
        with self.app.lock:
            if not workflow.offer_received(row['key'], core._today()):
                return ''
            if row.get('folder'):
                append_decision(row['folder'], f"{core._today()} — {row.get('status')} — Oferta guardada: la vacante pasa a Oferta")
        return ' La vacante pasó a Oferta.'

    def keep(self, h, form):
        """Unlocked in the dispatcher: Gmail, the Keychain and the window program run outside the app lock; `ofertas.keep`
        takes it only to write the file and the index."""
        row = None
        try:
            row = self._row(form.get('k', ''))
            event = self._event(row, form.get('id', ''))
            raw = gmail_alerts.fetch_message(self.app.keychain, event['id'])
            ofertas.keep(event, raw, self.keychain(), core._today(), lock=self.app.lock)
            h._flash('ok', 'Guardé la oferta cifrada en este Mac.' + self._moved_to_offer(row))
        except _ERRORS as exc:
            h._flash('err', str(exc))
        h._redirect(url(row) if row else PATH)

    def paste(self, h, form):
        """An offer that did not come by Gmail: its text, pasted or dropped, is sealed the same way."""
        row = None
        try:
            row = self._row(form.get('k', ''))
            text = (form.get('text') or '').strip()
            if not text:
                raise ValueError('Pega el texto de la oferta.')
            event = {'id': 'pegada-' + hashlib.sha256((row['key'] + text).encode()).hexdigest()[:16], 'key': row['key'],
                     'company': row.get('company') or ''}
            ofertas.keep(event, text, self.keychain(), core._today(), lock=self.app.lock)
            h._flash('ok', 'Guardé la oferta cifrada en este Mac.' + self._moved_to_offer(row))
        except _ERRORS as exc:
            h._flash('err', str(exc))
        h._redirect(url(row) if row else PATH)

    def dismiss(self, h, form):
        try:
            row = self._row(form.get('k', ''))
            event = self._event(row, form.get('id', ''))
            ofertas.dismiss(event['id'])
        except _ERRORS as exc:
            h._flash('err', str(exc))
            return h._redirect(PATH)
        h._redirect(url(row))

    def delete(self, h, form):
        try:
            row = self._row(form.get('k', ''))
            mail_id = self._owned(row, form)
            ofertas.forget(mail_id)
            h._flash('ok', 'Borré la oferta guardada.')
        except _ERRORS as exc:
            h._flash('err', str(exc))
            return h._redirect(PATH)
        h._redirect(url(row))
