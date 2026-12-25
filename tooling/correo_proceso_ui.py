"""«¿Es tu proceso?» and its companions: what the person answers when mail shows a process Hunter has not in motion.
`Views` is built and routed in app.make_handler; the cards come from `decision_cards.build` (`mail_process.asks`).

Yes goes through the same gate as Postular (`decision.decide`, below the apply threshold the apply-anyway path with the
reason «Postulé fuera de Hunter el …» and the verdict it went against kept), then moves the role to the stage its mail
proves with the mail's own days. Nothing moves without the tap.
"""
import urllib.parse

from tooling import app_core as core, applications, decision, failures, gmail_alerts, mail_follow, mail_process, mail_recruiters, mail_replies, prep, rutas, ui_text, workflow
from tooling.app_core import append_decision

STAGE_WORDS = {"Applied": "Postulada", "Phone Screen": "Primera llamada"}


class Views:
    def routes(self):
        return [
            rutas.Route("POST", "/correo/proceso", self.proceso),
            rutas.Route("POST", "/correo/asignar", self.asignar),
            rutas.Route("POST", "/correo/empresa", self.empresa),
            rutas.Route("POST", "/correo/oportunidad", self.oportunidad),
        ]

    def __init__(self, app):
        self.app = app

    @staticmethod
    def _ids(form):
        return [i for i in form.get("ids", "").split(",") if i]

    def _card(self, key):
        """The question as the mails stand now, so a form of an old page can never ask for more than the mail shows."""
        rows = core.db_rows("SELECT * FROM opportunities")
        return next((c for c in mail_process.asks(mail_replies.load_events(), rows, core._today())
                     if c["kind"] == "process" and c["row"]["key"] == key), None)

    def proceso(self, h, form):
        back = h._back(form)
        if form.get("responde") == "no":
            n = mail_process.decline(self._ids(form))
            h._flash("ok" if n else "err", "Anotado: ese correo no es tuyo; Hunter no vuelve a preguntar por él."
                     if n else "No encuentro ese correo; recarga la página.")
            return h._redirect(back)
        try:
            h._flash("ok", self._yes(h, form))
        except ValueError as e:
            h._flash("err", str(e))
        except OSError as e:
            failures.record(failures.route(h), e)
            h._flash("err", "No pude guardar tu respuesta; inténtalo otra vez.")
        h._redirect(back)

    def _yes(self, h, form):
        key, today = form.get("k", ""), core._today()
        card = self._card(key)
        if card is None or (card["row"].get("status") or "") != form.get("actual", ""):
            raise ValueError("Ese correo ya no pide una decisión o la vacante cambió; recarga la página.")
        row = core.find_row(key, self.app.targets_path) or card["row"]  # the enriched row: it knows its description and folder
        status = row.get("status") or ""
        if status == "Hold":
            workflow.resume_hold(key, today)  # «Decidir ahora»: the gate below then decides it, as for any role
        elif status == "Expired":
            workflow.reopen_expired(key, today)
        if status in ("Hold", "Expired"):
            row, status = core.find_row(key, self.app.targets_path) or row, ""
        if status == "":
            reason = f"Postulé fuera de Hunter el {ui_text.date(card['applied_on'])}; lo prueba su correo."
            if row.get("jd_path"):
                ok, text, _, _ = decision.decide(self.app, h._profiles(), {
                    "d": "aplicar", "k": key, "contra": "1", "misma_empresa": "1", "motivo": reason},
                    source=failures.route(h))
                if not ok:
                    raise ValueError(text)
            else:
                self._record_without_description(row, reason, today)
        self._move(card, today)
        return f"Anotado: tu proceso con {row['company']} está en «{STAGE_WORDS[card['stage']]}»."

    def _record_without_description(self, row, reason, today):
        """The gate of Postular needs the posting's text to score the role again and prepare its packet; a role found
        only in a mail has none. The choice is recorded against the verdict Hunter stored for it, and the role gets its
        folder (where its interview is kept) but no packet: the application went out outside Hunter."""
        against = row.get("rec") if row.get("rec") in workflow.AGAINST else ""
        with self.app.lock:
            core.set_disposition(row, "aplicar", today, referral_reason=reason if against else "", against=against)
            applications.ensure_folder(core.find_row(row["key"], self.app.targets_path), today)

    def _move(self, card, today):
        """To Apply -> Applied on the day its first mail is from, then -> Phone Screen on the day of the invitation, the
        interview's own date and hour in the role's agenda when the mail gave them."""
        key, steps = card["row"]["key"], [("Applied", "To Apply", card["applied_on"])]
        if card["invite"]:
            steps.append(("Phone Screen", "Applied", card["invite"]["at"]))
        with self.app.lock:
            for to, expected, day in steps:
                workflow.transition(key, to, expected, day)
            role = core.find_row(key, self.app.targets_path)
            if role and role.get("folder"):
                append_decision(role["folder"], f"{today} — {card['stage']} — según su correo, postulada fuera de Hunter")
            book = card["interview"] and mail_process.booking(card["interview"])
            if role and book:
                try:
                    prep.set_agenda(role, "Phone Screen", book["date"], book["time"], book["zone"])
                except (OSError, ValueError) as e:
                    failures.record("Correo proceso: agenda", e)

    def oportunidad(self, h, form):
        back = h._back(form)
        mid = form.get("id", "")
        if form.get("responde") == "no":
            done = mail_recruiters.dismiss(mid, lock=self.app.lock)
            h._flash("ok" if done else "err", "Anotado: no te interesa; Hunter no vuelve a preguntar por ese mensaje."
                     if done else "Ese mensaje ya no pide una decisión; recarga la página.")
            return h._redirect(back)
        try:
            key, company, followed = self._seguir(h, form)
            if followed:
                h._flash("ok", f"Anotado: seguí a {company}. La vacante quedó creada; pega su descripción para puntuarla.")
            else:
                h._flash("ok", f"Anotado: la vacante de {company} quedó creada. Su nombre es demasiado corto para "
                               "relacionarlo con un dominio, así que Hunter no seguirá sus correos; pega su descripción "
                               "para puntuarla.")
            return h._redirect("/vacante?k=" + urllib.parse.quote(key, safe=""))
        except ValueError as e:
            h._flash("err", str(e))
        except OSError as e:
            failures.record(failures.route(h), e)
            h._flash("err", "No pude guardar tu respuesta; inténtalo otra vez.")
        h._redirect(back)

    def _seguir(self, h, form):
        mid = form.get("id", "")
        prop = mail_recruiters.find(mid)
        if prop is None:
            raise ValueError("Ese mensaje ya no pide una decisión; recarga la página.")
        company = " ".join((form.get("empresa") or "").split())
        title = (prop.get("title") or "").strip() or f"Oportunidad de {company}"
        key = core.capture_one({"texto": "", "title": title[:120], "company": company, "location": "", "jd": ""},
                               h._profiles(), targets_path=self.app.targets_path, http=self.app.capture_client_factory(),
                               lock=self.app.lock, today=core._today(), read=False, allow_no_description=True)
        try:
            company = mail_follow.add(company)
            followed = True
        except ValueError:
            followed = False  # short names (IBM, EY) keep the opportunity, only domain mail cannot be followed
        if not mail_recruiters.follow(mid, key, lock=self.app.lock):
            raise ValueError("Ese mensaje ya no pide una decisión; recarga la página.")
        state = gmail_alerts.load_state_for_write(self.app.gmail_state)
        if state.get("connected"):
            state["history_id"] = ""  # the next read looks back over the followed company's recent mail
            gmail_alerts.save_state(state, self.app.gmail_state)
        return key, company, followed

    def asignar(self, h, form):
        row = core.find_row(form.get("k", ""), self.app.targets_path)
        n = mail_process.assign(self._ids(form), row, core._today()) if row else 0
        if row and n:
            h._flash("ok", f"Anotado: {n} de esos correos son de {row['title']}.")
        else:
            h._flash("err", "Ese correo ya no está sin vacante o no es de esa empresa; recarga la página.")
        h._redirect(h._back(form))

    def empresa(self, h, form):
        try:
            name = mail_follow.add(form.get("empresa", ""))
        except ValueError as e:
            h._flash("err", str(e))
            return h._redirect("/capturar")
        state = gmail_alerts.load_state_for_write(self.app.gmail_state)
        if state.get("connected"):
            state["history_id"] = ""  # the next read looks back over recent mail, as after a reconnect
            gmail_alerts.save_state(state, self.app.gmail_state)
            h._flash("ok", f"Hunter seguirá el correo de {name}; lo lee en la próxima búsqueda, sin mover ninguna etapa por su cuenta.")
        else:
            h._flash("ok", f"Anotado: {name}. Conecta Gmail en Fuentes y conexiones para que Hunter siga su correo.")
        h._redirect("/capturar")
