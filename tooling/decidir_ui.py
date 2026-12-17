"""Decidir (Nuevas as a swipeable deck, Todas as rows beside the chosen role's case) and the disposition POST.

`Views` is built and routed in app.make_handler.
"""
import json
import urllib.parse
try:
    import deck_ui
    import workflow
    import applications
    import outreach
    import grouping
    import quadrant
    import paging
    import role_fit
    import ui_text
    import app_core as core
    from app_core import set_disposition
    from cards_html import _signals, applied_companies, case_html, row_html, same_company
    from flow_html import _n, _paste_box, outreach_html
    from ui_base import DISPOSITIONS, NEW_CHIP, _e, is_new, tabs_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import deck_ui, workflow, applications, outreach, grouping, quadrant, paging, role_fit, ui_text
    from tooling import app_core as core
    from tooling.app_core import set_disposition
    from tooling.cards_html import _signals, applied_companies, case_html, row_html, same_company
    from tooling.flow_html import _n, _paste_box, outreach_html
    from tooling.ui_base import DISPOSITIONS, NEW_CHIP, _e, is_new, tabs_html

# What one decision of the deck's `lote` may hold: the role's short ref, the choice, the send's id and what is saved.
LOTE_FIELDS = {"r", "d", "envio", "razon", "motivo", "misma_empresa"}


def _posting(row):
    """The role's saved description, without its header. The row was scored from this file a moment ago; if it is
    gone since, the case is drawn without its description rather than failing the whole list."""
    try:
        with open(row["jd_path"], encoding="utf-8", errors="replace") as f:
            return f.read().split("\n---\n", 1)[-1].strip()
    except OSError:
        return ""


class _Rows:
    """Draws the list's rows and remembers which one the case beside them belongs to."""

    def __init__(self, today, back, chosen, new):
        self.today, self.back, self.chosen, self.new = today, back, chosen, new
        self.first = None

    def html(self, r, folded=False):
        """One row. `folded` says it sits inside a group that starts closed, so it cannot be the one shown first."""
        mark = ""
        if self.chosen is not None:
            mark = "current" if r is self.chosen else ""
        elif self.first is None and not folded:
            self.first, mark = r, "default"
        href = _e(f"{self.back}&caso={urllib.parse.quote(r['key'], safe='')}") + "#caso"
        return row_html(r, self.today, href, mark, self.new)

    def open(self, group):
        """A folded group opens when it holds the chosen role, so its row is in sight beside its case."""
        return " open" if any(r is self.chosen for r in group) else ""


class Views:
    def __init__(self, app):
        self.app = app
        self.sent = {}  # (session, `envio`) of each deck decision answered -> (its `_signature`, answer), the last 200

    def decidir(self, h):
        profiles = h._profiles()
        today_rows, needs = core.queues(profiles, self.app.targets_path, self.app.scores, h.pending)
        today = core._today()
        fresh = [r for r in today_rows if is_new(r, today)]
        h.counts = {"/decidir": len(today_rows)}
        fit_on = role_fit.enabled()
        # The map reads fit readings, so its tab and page exist only while fit by role is on.
        vista = h.q.get("vista") if h.q.get("vista") in ("todas", "sin-descripcion") + (("mapa",) if fit_on else ()) else "nuevas"
        if vista == "nuevas" and any(r["key"] == h.q.get("caso") for r in today_rows):
            vista = "todas"  # a link to one role's case (an earlier page, a card's «Abrir») keeps showing that role
        tabs = (("nuevas", "Nuevas", len(fresh)), ("todas", "Todas", len(today_rows)), ("mapa", "Mapa", None),
                ("sin-descripcion", "Sin descripción", len(needs)))
        if not fit_on:
            tabs = tuple(t for t in tabs if t[0] != "mapa")
        seg = tabs_html("Vistas de Decidir", [(f"/decidir?vista={v}", label, n) for v, label, n in tabs],
                        f"/decidir?vista={vista}")
        done = applied_companies(today)
        for r in today_rows:
            r["same"] = done.get(grouping.company_key(r.get("company")))
        st = self.app.search.status
        status = ""
        if st["running"] or st["lines"]:
            items = "".join(f"<li class={'ev' if ok else 'x'}>{_e(label)}: {_e(text)}"
                            f"{'' if ok else ' ⚠'}</li>" for label, text, ok in st["lines"])
            head = (f"Buscando… (desde {st['started']}; esta página se actualiza sola)" if st["running"]
                    else f"Búsqueda de las {st['finished']}")
            status = f"<div class=box><b>{_e(head)}</b><ul>{items}</ul></div>"
        say = {"nuevas": "Llegaron desde ayer, de mayor a menor puntaje, sin dos de la misma empresa seguidas. "
                         "Desliza la tarjeta o usa los botones.",
               "todas": "Todas las que pasan tu compuerta, de mayor a menor puntaje. Toca una fila para ver su caso.",
               "sin-descripcion": "Llegaron sin descripción (casi siempre de tus alertas de LinkedIn). "
                                  "La app nunca abre LinkedIn por su cuenta."}.get(vista, "")
        body = ["<div class=head><div><p class=eyebrow>Proceso</p><h1>Decidir</h1></div>"
                + (f"<p class=hint>{say}</p>" if say else "") + "</div>", seg, h._example_warning(), status]
        by = h.q.get("agrupar") if vista == "todas" and h.q.get("agrupar") in dict(grouping.BY) else "empresa"
        n = paging.limit(h.q)
        # Where a decision or a closed case comes back to: the same list, grouped and as long as it was.
        back = "/decidir?" + urllib.parse.urlencode({"vista": vista, **({"agrupar": by} if by != "empresa" else {}),
                                                     **({"n": n} if n > paging.STEP else {})})
        if vista == "sin-descripcion":
            if not needs:
                body.append("<div class=box>Nada pendiente.</div>")
            shown, _ = paging.take(needs, n)
            for i, r in enumerate(shown):
                body.append(paging.marker(i))
                k = urllib.parse.quote(r["key"], safe="")
                where = " · ".join(x for x in (r.get("company"), r.get("location")) if x)
                body.append(f"<div class=box><h3><a class=ttl href=\"/vacante?k={k}\">{_e(r.get('title'))}</a>"
                            f" <span class=co>· {_e(where)}</span></h3>"
                            f"<div class=chips><span class=chip>{_e(r['source_es'])}</span>"
                            "<span class=chip>Solo reglas · sin descripción</span>"
                            f"{NEW_CHIP if is_new(r, today) else ''}"
                            f"</div>{_signals(r.get('li') or {})}"
                            f"{_paste_box(r, h.sess['csrf'], back, primary=False)}</div>")
            body.append(paging.footer("/decidir", {"vista": vista}, len(shown), len(needs), n))
            return h.page("/decidir", "Decidir", "".join(body))
        if vista == "nuevas":
            # `k` asks for one role's card as Nuevas deals it now (the deck's re-read after a refusal), wherever it
            # would sit in the order; an empty deck means that role is no longer listed.
            roles = [r for r in fresh if r["key"] == h.q["k"]] if h.q.get("k") else deck_ui.order(fresh)
            body.append(deck_ui.deck_html(roles, h.sess["csrf"], back, profiles, h.nonce))
            return h.page("/decidir", "Decidir", "".join(body))
        chosen = next((r for r in today_rows if r["key"] == h.q.get("caso")), None)
        rows = _Rows(today, back, chosen, new=True)
        if vista == "mapa":
            decided = core.decided(profiles, self.app.targets_path, self.app.scores)
            cards = [quadrant.html_map(today_rows, done, grouping.company_key, quadrant.case_link("mapa"),
                                       decided=decided)]
        else:
            cards = self._decidir_list(today_rows, by, n, rows)
        # Without a choice the first row in sight shows its case, so the pane beside the list is never empty.
        shown = chosen or rows.first
        case = ""
        if shown:
            # Under the threshold the gate's own button is the referral ask, so the fold does not offer it again.
            follow = outreach_html(shown, h.sess["csrf"], workflow.history(), today,
                                   referral=shown["result"]["recommendation"] != "CONSIDER")
            case = case_html(shown, h.sess["csrf"], today, back, profiles=profiles, jd=_posting(shown),
                             follow=follow, close=bool(chosen), new=rows.new)
        state = (" has-case" if case else "") + (" open" if chosen else "")
        body.append(f"<div class=\"decide{state}\"><div class=list>{''.join(cards)}</div>{case}</div>")
        h.page("/decidir", chosen.get("title") if chosen else "Decidir", "".join(body))

    def _decidir_list(self, shown, by, n, rows):
        """Todas: grouped by one attribute, company first.

        Companies where the person already applied (grouping.applied) wait in
        their own folded group; roles that you sent and fail the gate stay last.
        """
        passing = [r for r in shown if r["result"]["recommendation"] in ("APPLY", "CONSIDER")]
        main = [r for r in passing if not r.get("same")]
        same = [r for r in passing if r.get("same")]
        own = [r for r in shown if r not in passing]
        cards = ['<nav class=groupby aria-label="Agrupar por"><span class=hint>Agrupar por</span>' + "".join(
            f'<a class={"on" if k == by else "x"}{" aria-current=true" if k == by else ""} '
            f'href="/decidir?vista=todas&amp;agrupar={k}">{_e(label)}</a>' for k, label in grouping.BY)
            + "</nav>"]
        groups, used = paging.take(grouping.grouped(main, by), n, lambda g: len(g[1]),
                                   lambda g, room: (g[0], g[1][:room]))
        seen = 0
        for label, group in groups:
            cards.append(paging.marker(seen, len(group)))
            if by == "empresa":
                cards.append(self._company(label, group, rows))
            else:
                cards.append(f"<h2 class=cohead>{_e(label)} · {len(group)}</h2>")
                cards += self._stream(grouping.interleave(group), rows, seen, markers=False)
            seen += len(group)
        # The count is the tab's: after the main list come the folded same-company roles, then the ones you sent.
        same, own = same[:max(n - used, 0)], own[:max(n - used - len(same), 0)]
        used += len(same) + len(own)
        total = len(shown)
        if same:
            inner = "".join(self._company(label, group, rows, fold=False, folded=True)
                            for label, group in grouping.grouped(same, "empresa"))
            cards.append(f"<details class=\"box samebox\"{rows.open(same)}><summary>Misma empresa donde ya postulaste · "
                         f"{len(same)}</summary><p class=hint>Sus otras vacantes esperan aquí para no competir con las "
                         f"nuevas. Aviso de los últimos {grouping.window_days()} días; cámbialo en "
                         f"<a href=/ajustes>Ajustes</a>.</p>{inner}</details>")
        if own:
            cards.append("<h2 class=cohead>Las mandaste tú y no pasan</h2>")
            cards += [rows.html(r) for r in own]
        cards.append(paging.footer("/decidir", {"vista": "todas", "agrupar": by},
                                   used, total, n))
        if used < total:
            return cards
        end = ("Llegaste al final. Por hoy, deja que avance." if shown else
               "No hay vacantes pendientes que pasen la compuerta.")
        cards.append(f"<p class=done><span aria-hidden=true>✓</span> {end}</p>")
        return cards

    def _stream(self, items, rows, start=0, markers=True):
        out, seen = [], start
        for item in items:
            size = 1 if item[0] == "card" else len(item[2])
            out.append(paging.marker(seen, size) if markers else "")
            seen += size
            if item[0] == "card":
                out.append(rows.html(item[1]))
            else:
                out.append(f"<details class=more{rows.open(item[2])}><summary>Más de {_e(item[1])} · {len(item[2])}"
                           "</summary>" + "".join(rows.html(r, folded=True) for r in item[2]) + "</details>")
        return out

    def _company(self, label, group, rows, fold=True, folded=False):
        """One company: its best role's row on top, the rest one tap away."""
        if len(group) == 1 and fold:
            return rows.html(group[0], folded)
        head = (f"<h2 class=cohead>{_e(label)} · {_n(len(group), 'vacante', 'vacantes')}"
                + (f" <span class=hint>· la mejor: {_e(group[0].get('title') or '(sin título)')}</span>"
                   if len(group) > 1 else "") + "</h2>")
        rest = ""
        if len(group) > 1:
            rest = (f"<details class=more{rows.open(group[1:])}><summary>Ver {_n(len(group) - 1, 'otra', 'otras')} de "
                    f"{_e(label)}</summary>" + "".join(rows.html(r, folded=True) for r in group[1:]) + "</details>")
        return f"<section class=company>{head}{rows.html(group[0], folded)}{rest}</section>"

    def disposicion(self, h, form):
        """Sets a role aside, in the queue or as applied. A plain form gets the flash and redirect.

        The deck (Accept: application/json) sends a `lote`: its decisions in the order they were chosen, each naming
        its role by the card's short ref (`deck_ui.ref`). They are decided one after the other under the app lock, so
        the first chosen meets the gates first (of two roles of one company, the first is the one prepared), and the
        answer is one short result per decision plus the frame's En marcha count, never a redirect."""
        if "application/json" not in h.headers.get("Accept", ""):
            ok, text, r, _ = self._decide(h, form)
            return self._redirect(h, form, ok, text, r)
        entries = self._lote(form.get("lote", ""))
        if entries is None:
            return h._plain(400, "No entendí esas decisiones; recarga la página.")
        with self.app.lock:
            keys = self._ref_keys()
            results = [self._once(h, {**e, "k": keys.get(e.get("r", ""), "")}) for e in entries]
            en_marcha = core.en_marcha_count()
        return h._send(200, json.dumps({"resultados": results, "en_marcha": en_marcha}), "application/json; charset=utf-8")

    @staticmethod
    def _lote(text):
        """The deck's decisions, or None for anything else: a JSON list of at most one per card a deck holds, each
        made only of the fields the deck sends, all text."""
        try:
            entries = json.loads(text)
        except (ValueError, RecursionError):
            return None
        if not isinstance(entries, list) or not 0 < len(entries) <= deck_ui.MAX_CARDS:
            return None
        if all(isinstance(e, dict) and set(e) <= LOTE_FIELDS and all(isinstance(v, str) for v in e.values())
               for e in entries):
            return entries
        return None

    @staticmethod
    def _ref_keys():
        return {deck_ui.ref(r["key"]): r["key"] for r in core.db_rows("SELECT key FROM opportunities")}

    def _once(self, h, form):
        """One of the deck's decisions, decided at most once. A send met again (its `envio`: the page sent it again
        after a lost answer, or at close while it was still on its way) gets the answer the first one got; the same
        id for another session or for a different decision is not that send."""
        sent = (h.sess["csrf"], form.get("envio", ""))
        if form.get("envio") and sent in self.sent:
            signature, short = self.sent[sent]
            if signature == self._signature(form):
                return short
            return {"ok": False, "mensaje": "Ese envío ya se usó para otra decisión.", "aviso": False}
        ok, text, _, aviso = self._decide(h, form)
        short = {"ok": ok, "mensaje": text, "aviso": aviso}
        if form.get("envio"):
            self.sent[sent] = (self._signature(form), short)
            while len(self.sent) > 200:
                del self.sent[next(iter(self.sent))]
        return short

    def _decide(self, h, form):
        """Every gate of a decision, for both doors: (ok, the sentence, the role or None, aviso)."""
        code = form.get("d")
        if code not in DISPOSITIONS:
            return False, "No encontré esa vacante.", None, False
        r = None
        try:
            with self.app.lock:
                r = core.find_row(form.get("k", ""), self.app.targets_path)
                if r is None:
                    raise ValueError("No encontré esa vacante.")
                res = None
                motivo = ""
                if code == "aplicar":
                    if not r.get("jd_path"):
                        raise ValueError("Pega la descripción antes de preparar la postulación.")
                    _, res = core.score_row(r, h._profiles())
                    if res["recommendation"] == "SKIP":
                        raise ValueError("No pasa tu compuerta; ajusta tu perfil antes de postular. "
                                         "Una referencia confirmada no salta los descalificadores duros.")
                    if res["recommendation"] == "CONSIDER":
                        ask = outreach.receipt(r, "referral", workflow.history())
                        if not ask or ask["state"] != "confirmed":
                            raise ValueError(ui_text.referral_requirement(res) + " Pídela desde la página de la vacante.")
                        motivo = form.get("motivo", "")
                        if not motivo.strip():
                            raise ValueError("Escribe una razón de una línea para postular con tu referencia; "
                                             "sale en la carta del domingo.")
                same = same_company(r, core._today()) if code == "aplicar" else None
                if same and form.get("misma_empresa") != "1":
                    raise ValueError(grouping.warning(same) + " Marca «Sí, postular también a esta» para seguir.")
                back_on = form.get("vuelve", "") if code == "despues" else ""
                label = set_disposition(r, code, reason=form.get("razon", ""), referral_reason=motivo, return_on=back_on)
                if back_on:
                    label = f"Vuelve el {ui_text.date(back_on)}"
                if res is not None:
                    applications.prepare(r, res, core._today())
        except (OSError, ValueError) as e:
            if r is not None and not r.get("status") and self._stored(r["key"]):
                # The decision is saved: a later step (the decision log, the CV variant) failed. Saying it was not
                # registered would offer the role again and the second try would be refused.
                return (True, f"Decisión guardada: {r.get('company')} — {r.get('title')}. "
                        f"Un paso posterior falló ({e}); ábrela para retomar la preparación.", r, True)
            return False, str(e), r, False
        return True, f"{label}: {r.get('company')} — {r.get('title')}", r, False

    def _stored(self, key):
        with self.app.lock:
            row = core.find_row(key, self.app.targets_path)
        return bool(row and row.get("status"))

    @staticmethod
    def _signature(form):
        """What makes two sends the same decision: the role, the choice and each field that is saved with it."""
        return tuple(form.get(x) or "" for x in ("k", "d", "razon", "motivo", "misma_empresa", "vuelve"))

    def _redirect(self, h, form, ok, text, r):
        h._flash("ok" if ok else "err", text)
        code, back = form.get("d"), h._back(form)
        if code == "aplicar" and r is not None and r.get("status") in (None, ""):
            return h._redirect("/vacante?k=" + urllib.parse.quote(r["key"], safe=""))
        if back.startswith("/vacante") and code != "despues":
            back = "/"
        h._redirect(back)
