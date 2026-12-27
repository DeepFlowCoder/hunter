"""«Mis respuestas fijas»: the screen under Mis datos where the person decides once, by type, what Hunter's form window
puts in the questions it always left to them (tooling/respuestas_fijas.py).

`Views` is built and routed in app.make_handler. Nothing here reaches the extension; saving writes only the person's
own `standing` block of data/postular.yaml, and eligibility goes through `prefill.save_answer` with origin «regla», which
only the form window reads.
"""
from tooling import bank_ui as ui, prefill, respuestas_fijas as fijas, rutas

e, hidden = ui.e, ui.hidden
BASE = "/prellenado/respuestas"
# A demographic answer's text is sent only while «Esta respuesta» is chosen: a disabled field is never part of the form, so the
# text typed earlier cannot be refused or dropped when the person switches to another choice.
TEXT_ONLY_WITH_ITS_CHOICE = """for (const s of document.querySelectorAll('select[name^=demo_]')) {
  const t = document.querySelector('input[name="' + s.name + '_text"]');
  const sync = () => { t.disabled = s.value !== 'text'; };
  s.addEventListener('change', sync); sync();
}"""


class Views:
    def routes(self):
        return [
            rutas.Route("GET", BASE, self.show),
            rutas.Route("POST", BASE, self.save),
            rutas.Route("POST", BASE + "/elegibilidad", self.save_eligibility),
            rutas.Route("POST", BASE + "/sueldo/borrar", self.delete_salary),
        ]

    def __init__(self, app, prefill_views):
        self.app, self.prefill = app, prefill_views

    def _roles(self):
        return prefill.preparing_roles(self.prefill.rows())

    def _select(self, name, current, options, ident=""):
        return f'<select name={name}{f" id={ident}" if ident else ""}>' + "".join(
            f'<option value="{e(v)}"{" selected" if v == current else ""}>{e(t)}</option>' for v, t in options) + '</select>'

    def show(self, h):
        try:
            data = prefill.load_data()
            saved = fijas.clean(data.get("standing"))
        except ValueError as exc:  # shown, never written over: saving refuses the same way
            h._flash("err", str(exc))
            data, saved = {"answers": []}, fijas.clean({})
        rows = []
        for key, label in fijas.CONSENTS.items():
            default = fijas.DEFAULTS.get(key)
            current = saved["consents"].get(key, "")
            first = ("", "No (por defecto)") if default else ("", "Sin decidir: lo decido yo cada vez")
            rows.append(f'<label for="c-{key}">{e(label)}</label><div class=row>'
                        + self._select(f"consent_{key}", current, [first, ("yes", "Sí"), ("no", "No")], f"c-{key}") + '</div>')
        demo = []
        for key, label in fijas.DEMOGRAPHICS.items():
            value = saved["demographic"].get(key, "")
            kind = "" if not value else fijas.PREFER_NOT if value == fijas.PREFER_NOT else "text"
            text = value if kind == "text" else ""
            demo.append(f'<label for="d-{key}">{e(label)}</label><div class=row>'
                        + self._select(f"demo_{key}", kind, [
                            ("", "Sin decidir: la decido yo"), (fijas.PREFER_NOT, "Prefiero no decir"), ("text", "Esta respuesta:")],
                            f"d-{key}")
                        + f'<input name=demo_{key}_text value="{e(text)}" maxlength={fijas.MAX_TEXT} placeholder="Solo con «Esta respuesta»" '
                        f'aria-label="Respuesta de {e(label)}"{"" if kind == "text" else " disabled"}></div>')
        roles = self._roles()
        names = {r["key"]: f'{r["company"] or r["key"]} · {r["title"]}' for r in roles}
        salary = "".join(
            f'<form method=post action={BASE}/sueldo/borrar class=row>{hidden(h, k=key)}<span><b>{e(names.get(key, key))}</b>: {e(value)}'
            f'{"" if key in names else " <span class=hint>(ya no está en preparación)</span>"}</span><button>Borrar</button></form>'
            for key, value in saved["salary"].items()) or '<p class=hint>Ninguno guardado.</p>'
        options = [("", "Elige la vacante")] + [(r["key"], f'{r["company"] or "?"} · {r["title"]}') for r in roles]
        out = [
            '<h1>Mis respuestas fijas</h1><p class=sub>Lo que decides una vez para las preguntas que Hunter siempre te dejaba. '
            'Solo la ventana «Llenar en Hunter» las usa, solo en los sistemas conocidos, y solo cuando la página ofrece una opción '
            'igual a tu respuesta: nunca escribe por ti un texto legal. Las marca como «tu regla» para que las revises, y '
            '<b>nunca pulsa Enviar</b>. Se guardan solo en esta Mac.</p>'
            f'<form method=post action={BASE}>{hidden(h)}<div class=box><h3>Consentimientos</h3>'
            '<p class=hint>Los obligatorios y la certificación se marcan si dices Sí. Marketing, SMS y bolsa de talento quedan en No '
            'salvo que digas otra cosa. Arbitraje, antecedentes, no competencia y cualquier consentimiento que no reconozca se quedan para ti.</p>'
            + "".join(rows)
            + '</div><div class=box><h3>Preguntas demográficas</h3><p class=hint>Se llena la opción del formulario que sea igual a tu respuesta; '
            '«Prefiero no decir» elige la opción de rechazo que ofrezca la página. Si no hay una opción igual, queda para ti.</p>'
            + "".join(demo)
            + '</div><div class=box><h3>Sueldo esperado</h3><p class=hint>Solo para una vacante: nunca se reutiliza en otra.</p>'
            + '<div class=row>' + self._select("salary_scope", "", options)
            + f'<input name=salary maxlength={fijas.MAX_TEXT} placeholder="Sueldo esperado" aria-label="Sueldo esperado"></div>'
            '<div class=row><button class=p>Guardar mis respuestas</button></div></div></form>'
            f'<script nonce="{h.nonce}">{TEXT_ONLY_WITH_ITS_CHOICE}</script>'
            '<div class=box><h3>Sueldos guardados</h3>' + salary + '</div>'
            f'<form method=post action={BASE}/elegibilidad class=box>{hidden(h)}<h3>Elegibilidad</h3>'
            '<p class=hint>Una pregunta Sí/No (autorización de trabajo, patrocinio…) con tu respuesta, para todas las vacantes. '
            'Escribe la pregunta tal como la pide el formulario. Solo la ventana «Llenar en Hunter» la usa, y la marca como tu regla; '
            'la extensión de Chrome no la lee. Se ve y se borra en <a href=/prellenado>Mis datos</a>, con las demás respuestas guardadas.</p><div class=row><input name=pregunta maxlength=300 placeholder="Pregunta" '
            'aria-label="Pregunta de elegibilidad"><input name=respuesta maxlength=200 placeholder="Respuesta" '
            'aria-label="Respuesta"><button class=t>Guardar respuesta</button></div></form>',
        ]
        h.page("/prellenado/respuestas", "Mis respuestas fijas", "".join(out), parent=("/prellenado", "Mis datos"))

    def _back(self, h, kind, text):
        h._flash(kind, text)
        h._redirect(BASE)

    def save(self, h, form):
        try:
            current = prefill.load_data()
            data = {**current, "standing": fijas.form_to_standing(form, current.get("standing"), {r["key"] for r in self._roles()})}
            prefill._write_data(data)
            self._back(h, "ok", "Respuestas guardadas en esta Mac. La ventana «Llenar en Hunter» las usará y las marcará como tu regla.")
        except (ValueError, OSError) as exc:
            self._back(h, "err", str(exc))

    def delete_salary(self, h, form):
        try:
            current = prefill.load_data()
            prefill._write_data({**current, "standing": fijas.delete_salary(current.get("standing"), form.get("k", ""))})
            self._back(h, "ok", "Sueldo borrado.")
        except (ValueError, OSError) as exc:
            self._back(h, "err", str(exc))

    def save_eligibility(self, h, form):
        try:
            prefill.save_answer(form.get("pregunta"), form.get("respuesta"), "all", "choice", origin=fijas.ORIGIN)
            self._back(h, "ok", "Respuesta de elegibilidad guardada.")
        except (ValueError, OSError) as exc:
            self._back(h, "err", str(exc))
