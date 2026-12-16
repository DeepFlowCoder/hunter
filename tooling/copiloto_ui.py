"""Tu copiloto: la revisión y la respuesta de una pregunta (las tarjetas las dibuja conversacion_ui, sin modelo). `Views` is built and routed in app.make_handler.

Every button is a link to a screen that already exists, with its own gate; the copilot never sends anything.
A question first shows the exact text that would leave and the company that receives it (`/copiloto/revisar`);
only the confirmation (`/copiloto/preguntar`) reads the key. The answer is drawn once and kept nowhere.
"""
import re
import secrets
import urllib.parse

import yaml

try:
    import app_core as core
    import copiloto
    import discover
    import prep
    import providers
    import workflow
    from app_core import db_rows
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import app_core as core, copiloto, discover, prep, providers, workflow
    from tooling.app_core import db_rows
    from tooling.ui_base import _e, _hidden

_LABEL = re.compile(r"[Vv]acante [A-Z]{1,2}\b|[Pp]ersona \d+")


class Views:
    def __init__(self, app, prep_views):
        self.app, self.prep_views = app, prep_views

    def stories_for(self, row):
        """Titles of the stories prep chose for the role's next interview; none when its files cannot be read."""
        try:
            full = core.find_row(row["key"], self.app.targets_path)
            built = self.prep_views.assemble(full, prep.round_for(full)) if full else {"stories": []}
            return [s["title"] for s in built["stories"]]
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
            return []  # the story count is optional: a hand-edited bank must never stop the Conversación

    def situation(self, h, candidates=None, rows=None, hist=None):
        with self.app.lock:
            if candidates is None:
                candidates, _ = core.queues(h._profiles(), self.app.targets_path, self.app.scores)
            return copiloto.situation(candidates, db_rows("SELECT * FROM opportunities") if rows is None else rows,
                                      workflow.history() if hist is None else hist,
                                      core._today(), self.stories_for,
                                      search={"last": copiloto.last_search(discover.REPORTS_DIR),
                                              "daily": h._schedule_status()[0]})

    def revisar(self, h, form):
        suggested = form.get("sugerida", "")
        question = (copiloto.SUGGESTED[int(suggested)] if suggested.isdigit() and int(suggested) < len(copiloto.SUGGESTED)
                    else form.get("pregunta", ""))
        sit = self.situation(h)
        try:
            snapshot = copiloto.preview(sit, question)
        except copiloto.Unavailable as e:
            h._flash("err", str(e))
            return h._redirect("/")
        token = secrets.token_urlsafe(18)
        h.sess["copiloto_preview"] = (token, snapshot)
        company = providers.PROVIDERS[snapshot["provider"]]
        body = (f"<h1>Revisar antes de enviar</h1><p class=sub>{_e(company['company'])} · {_e(snapshot['model'])} · "
                f"costo máximo ≈ US${snapshot['estimate']:.4f}</p>"
                f"<div class=box><p>Solo este texto saldrá a {_e(company['company'])} con tu clave del Llavero. "
                f"Tus notas, CV, correos y sueldo no salen. Los nombres de las empresas de tus vacantes sí van, con su etapa, días y puntaje, "
                f"como ya van en la calificación y los borradores; tus contactos van como «persona 1». Tu pregunta sale "
                f"como la escribiste: revisa que no lleve nombres de personas.</p>"
                f"<p class=hint>{_e(company['policy'])} La clave se lee solo al confirmar. El proveedor se elige en "
                f"Ajustes → Claude y gastos.</p>"
                f"<details open><summary>El texto completo</summary><pre style=\"white-space:pre-wrap\">{_e(snapshot['text'])}</pre></details></div>"
                f"<form class=box method=post action=/copiloto/preguntar>{_hidden(h.sess['csrf'])}"
                f"<input type=hidden name=revision value=\"{_e(token)}\">"
                f"<label><input style=\"width:auto\" type=checkbox name=confirmo value=si required> Revisé lo que se enviará.</label>"
                f"<div class=row><button class=p>Enviar a {_e(company['short'])} y preguntar</button>"
                f"<a class=btn href=/>Mejor no</a></div>"
                f"<p class=hint>La respuesta no se guarda y el copiloto no envía nada por ti.</p></form>")
        h.page("/", "Revisar antes de enviar", body)

    def preguntar(self, h, form):
        preview = h.sess.get("copiloto_preview")
        if not preview or preview[0] != form.get("revision"):
            h._flash("err", "La revisión venció; vuelve a revisar lo que se enviará.")
            return h._redirect("/")
        h.sess.pop("copiloto_preview", None)
        try:
            result = copiloto.ask(self.situation(h), preview[1], form.get("confirmo") == "si", lock=self.app.lock)
        except copiloto.Unavailable as e:
            h._flash("err", str(e))
            return h._redirect("/")
        h.page("/", "Tu copiloto", self.answer(result, preview[1]))

    @staticmethod
    def answer(result, snapshot):
        """The verified sentences with the real names put back; nothing here is stored."""
        labels = result["labels"]
        names = {v["label"]: v for v in labels.vacancies.values()}

        def real(match):
            label = match.group(0)
            label = label[0].lower() + label[1:]
            if label in names:
                key = urllib.parse.quote(names[label]["row"]["key"], safe="")
                return f"<a href=\"/vacante?k={key}\"><b>{_e(names[label]['name'])}</b></a>"
            return f"<b>{_e(labels.people.get(label, label))}</b>"
        sentences = "".join(f"<p>{_LABEL.sub(real, _e(s))}</p>" for s in result["sentences"])
        sentences = sentences or "<p>Con lo que le envié no alcanza para responder eso. Prueba con una pregunta sobre tus tarjetas.</p>"
        doors = "".join(f"<li><a href=\"/vacante?k={urllib.parse.quote(names[v]['row']['key'], safe='')}\">"
                        f"{_e(names[v]['name'])}</a></li>" for v in result["vacancies"] if v in names)
        dropped = (f"<p class=hint>Descarté {result['dropped']} {'oración' if result['dropped'] == 1 else 'oraciones'} "
                   "con una cifra o una etiqueta que no estaba en lo que envié.</p>" if result["dropped"] else "")
        return (f"<h1>Tu copiloto</h1><p class=sub>Preguntaste: {_e(snapshot['question'] or '¿Qué hago hoy?')}</p>"
                f"<div class=box>{sentences}{('<ul>' + doors + '</ul>') if doors else ''}{dropped}"
                f"<p class=hint>Respondió {_e(result['company'])}. Esta respuesta no se guarda; tú decides y envías.</p></div>"
                "<p><a class=\"btn t\" href=/>Volver a la Conversación</a></p>")
