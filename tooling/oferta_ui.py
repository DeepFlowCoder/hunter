"""«Oferta» of one role: keep a flagged offer mail encrypted on this Mac and (later parts) coach the negotiation."""
from pathlib import Path
import urllib.parse

try:
    import app_core as core
    import gmail_alerts
    import mail_replies
    import memoria
    import negociacion
    import negociacion_ai
    import ofertas
    import salary_text
    import ui_text
    from ui_base import _e
except ImportError:
    from tooling import app_core as core, gmail_alerts, mail_replies, memoria, negociacion, negociacion_ai, ofertas, salary_text, ui_text
    from tooling.ui_base import _e

PATH = '/oferta'


def _profile_list(h):
    return list(h._profiles())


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
                       + self.coach(h, row, kept) + form('borrar', kept['id'], 'Borrar ahora') + '</section>')
        if len(out) == 1:
            out.append('<p class=hint>Todavía no hay una oferta en tu correo para esta vacante.</p>')
        return ''.join(out), back

    def references(self, h, row):
        """What the person already gave Hunter, as yearly figures: profile minimum, stated minimum, the posting's pay."""
        floor = target = None
        for _, profile in _profile_list(h):
            hard = float(((profile or {}).get('comp') or {}).get('hard_floor', 0) or 0)
            currency = salary_text.minimum_currency(profile)
            if hard and currency:
                floor = {'yearly': hard, 'currency': currency}
                break
        said = memoria.answers(memoria.load()) or {}
        if said.get('salary'):
            target = {'yearly': said['salary'], 'currency': said.get('currency') or 'MXN'}
        posting = None
        try:
            posting = negociacion.posting_pay(Path(row['jd_path']).read_text(encoding='utf-8')) if row.get('jd_path') else None
        except OSError:
            posting = None
        return floor, target, posting

    def others(self, row, keychain):
        out = []
        for other_id, entry in ofertas.index().items():
            if entry.get('saved_on') and entry.get('key') != row['key']:
                try:
                    terms = ofertas.load_terms(other_id, keychain).get('terms')
                except (ValueError, OSError):
                    continue
                if terms:
                    out.append((f'Otra oferta: {entry.get("company") or "otra empresa"}', {'yearly': negociacion.yearly(terms['base']), 'currency': terms['base']['currency']}))
        return out

    def coach(self, h, row, kept):
        """Terms confirmation, then the comparison, the ask and the template message. Code only; a failure says why."""
        keychain, csrf = self.keychain(), h.sess['csrf']
        try:
            text = ofertas.read(kept['id'], keychain)
            saved = ofertas.load_terms(kept['id'], keychain)
        except (ValueError, OSError) as exc:
            return f'<p class=warn>{_e(str(exc))}</p>'
        hidden = (f'<input type=hidden name=csrf value="{_e(csrf)}"><input type=hidden name=k value="{_e(row["key"])}">'
                  f'<input type=hidden name=id value="{_e(kept["id"])}">')
        terms = saved.get('terms')
        if not terms:
            return self.confirm_form(hidden, negociacion.extract_terms(text))
        floor, target, posting = self.references(h, row)
        rows = negociacion.comparison(terms, floor=floor, target=target, posting=posting, others=self.others(row, keychain))
        base = terms['base']
        table = ''.join(f'<tr><td>{_e(r["label"])}</td><td>{_e(negociacion.money(r["yearly"], r["currency"]))} al año</td>'
                        f'<td>{("%+d%%" % r["gap_pct"]) if r["comparable"] else "otra moneda: no la convierto"}</td></tr>' for r in rows)
        quote = f'<p class=hint>La vacante dijo: «{_e(posting["quote"])}»</p>' if posting else ''
        out = [f'<h3>Tus términos confirmados</h3><p>Sueldo base: <b>{_e(negociacion.money(base["amount"], base["currency"]))} {_e(negociacion.PERIODS[base["period"]])}</b>'
               f' · {_e(negociacion.money(negociacion.yearly(base), base["currency"]))} al año.</p>',
               '<table class=ruler><thead><tr><th>Referencia</th><th>Cifra</th><th>La oferta frente a ella</th></tr></thead><tbody>'
               + (table or '<tr><td colspan=3>Aún no hay cifras tuyas con qué comparar.</td></tr>') + '</tbody></table>' + quote]
        ask = saved.get('ask')
        out.append(self.ask_form(hidden, terms, ask))
        if ask:
            for lang, label in (('es', 'Mensaje en español'), ('en', 'Message in English')):
                body = negociacion.message(terms, ask, company=row.get('company') or '', title=row.get('title') or '', lang=lang)
                out.append(f'<details><summary>{label}</summary><div data-inf-copy class=copy><pre>{_e(body)}</pre></div></details>')
            out.append('<p class=hint>Hunter no envía nada: copia el mensaje y mándalo tú.</p>')
            out.append(self.model_box(hidden, saved))
        return ''.join(out)

    def model_box(self, hidden, saved):
        """The optional model wording: off until the person turns it on for the chosen provider and model."""
        try:
            sel = negociacion_ai.selection()
        except (ValueError, OSError) as exc:
            return f'<p class=warn>{_e(str(exc))}</p>'
        cost = negociacion_ai.per_draft(sel['provider'], sel['model'])
        spend = f'unos US${cost:.2f} por borrador' if cost is not None else 'sin precio conocido'
        draft = saved.get('draft')
        shown = ''
        if draft:
            shown = ('<div data-inf-copy class=copy>' + ''.join(f'<p>{_e(p)}</p>' for p in draft['paragraphs']) + '</div>'
                     f'<p class=hint>Redactado por {_e(draft["short"])}; las cifras las puso Hunter'
                     + (f' y descartó {draft["dropped"]} frase(s) con cifras que no eran tuyas' if draft['dropped'] else '') + '.</p>')
        if not negociacion_ai.activated(sel['provider'], sel['model']):
            return (f'<details><summary>Que un modelo redacte el mensaje</summary>{shown}<form method=post action="{PATH}/redaccion/encender">{hidden}'
                    f'<p>Enviaría a {_e(sel["company"])} solo esto: {_e(negociacion_ai.providers.USES[negociacion_ai.USE]["data"])}. Cuesta {_e(spend)} de tu clave.</p>'
                    f'<button class=btn>Encender con {_e(sel["short"])}</button></form></details>')
        return (f'<details open><summary>Redactar con {_e(sel["short"])}</summary>{shown}<form method=post action="{PATH}/redactar">{hidden}'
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
                f'<label>Responder antes de <input name=reply_by placeholder=AAAA-MM-DD value="{val("reply_by")}"></label>'
                '<button class="btn p">Confirmar términos</button></form>')

    def ask_form(self, hidden, terms, ask):
        ask = ask or {}
        kinds = ''.join(f'<option value="{k}"{" selected" if k == ask.get("kind") else ""}>{_e(v)}</option>' for k, v in negociacion.ASKS.items())
        return (f'<form method=post action="{PATH}/pedir"><h3>¿Qué vas a pedir?</h3>{hidden}'
                f'<label>Pedir <select name=ask>{kinds}</select></label>'
                f'<label>Sueldo base que pides, por {"mes" if terms["base"]["period"] == "month" else "año"} <input name=ask_amount inputmode=decimal value="{_e(str(int(ask["amount"])) if ask.get("amount") else "")}"></label>'
                f'<label>Días de vacaciones que pides <input name=ask_days inputmode=numeric value="{_e(str(ask.get("days", "")))}"></label>'
                f'<label>Nueva fecha para responder <input name=ask_until placeholder=AAAA-MM-DD value="{_e(ask.get("until", ""))}"></label>'
                '<button class="btn p">Armar el mensaje</button></form>')

    def _saved(self, h, form, work):
        row = None
        try:
            row = self._row(form.get('k', ''))
            mail_id = form.get('id', '')
            if (ofertas.index().get(mail_id) or {}).get('key') != row['key']:
                raise ValueError('Esa oferta no es de esta vacante.')
            keychain = self.keychain()
            saved = ofertas.load_terms(mail_id, keychain)
            with self.app.lock:
                ofertas.save_terms(mail_id, work(saved), keychain)
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect(url(row) if row else PATH)

    def turn_on(self, h, form):
        row = None
        try:
            row = self._row(form.get('k', ''))
            sel = negociacion_ai.selection()
            with self.app.lock:
                negociacion_ai.activate(sel['provider'], sel['model'], core._today())
            h._flash('ok', f'Encendí la redacción con {sel["short"]}.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect(url(row) if row else PATH)

    def write(self, h, form):
        """The model call runs outside the app lock; only the sealed save is inside it."""
        row = None
        try:
            row = self._row(form.get('k', ''))
            mail_id = form.get('id', '')
            if (ofertas.index().get(mail_id) or {}).get('key') != row['key']:
                raise ValueError('Esa oferta no es de esta vacante.')
            keychain = self.keychain()
            saved = ofertas.load_terms(mail_id, keychain)
            if not saved.get('terms') or not saved.get('ask'):
                raise ValueError('Confirma los términos y elige qué pedir antes de redactar.')
            lang = 'en' if form.get('lang') == 'en' else 'es'
            try:
                result = negociacion_ai.draft(saved['terms'], saved['ask'], lang, company=row.get('company') or '', title=row.get('title') or '',
                                              lock=self.app.lock, today=core._today())
            except negociacion_ai.Unavailable as exc:
                raise ValueError(str(exc)) from None
            with self.app.lock:
                ofertas.save_terms(mail_id, {**saved, 'draft': {k: result[k] for k in ('paragraphs', 'dropped', 'short')}}, keychain)
            h._flash('ok', 'El borrador está listo; revísalo antes de copiarlo.')
        except (ValueError, OSError) as exc:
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
