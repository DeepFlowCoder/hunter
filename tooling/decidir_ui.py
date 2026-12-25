"""Todas (rows beside the chosen role's case, by company or on the map, and the roles without a description) and
the disposition POST every decision goes through. Por decidir, the deck, is the home's first lane (`inicio_ui`).

`Views` is built and routed in app.make_handler.
"""
import json
import urllib.parse
try:
    import deck_ui
    import agente_tarjeta_ui
    import failures
    from decision import applied_companies, decide
    import workflow
    import grouping
    import quadrant
    import paging
    import role_fit
    import app_core as core
    import caso_ui
    from cards_html import _signals, case_html, row_html
    from decision_cards_html import search_when
    from flow_html import _n, _paste_box, outreach_html
    from ui_base import NEW_CHIP, _e, _safe_href, empty_html, head_html, is_new, segmented_html, tabs_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling.decision import applied_companies, decide
    from tooling import agente_tarjeta_ui, caso_ui, deck_ui, failures, workflow, grouping, quadrant, paging, role_fit
    from tooling import app_core as core
    from tooling.cards_html import _signals, case_html, row_html
    from tooling.decision_cards_html import search_when
    from tooling.flow_html import _n, _paste_box, outreach_html
    from tooling.ui_base import NEW_CHIP, _e, _safe_href, empty_html, head_html, is_new, segmented_html, tabs_html

# What one decision of the deck's `lote` may hold: the role's short ref, the choice, the send's id and what is saved.
try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

LOTE_FIELDS = {"r", "d", "envio", "razon", "motivo", "misma_empresa", "contra", "vuelve"}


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
    def routes(self):
        return [
            rutas.Route("GET", "/decidir", self.decidir),
            rutas.Route("GET", "/por-completar", lambda h: h._redirect("/decidir?vista=sin-descripcion")),
            rutas.Route("POST", "/disposicion", self.disposicion),
        ]

    def __init__(self, app):
        self.app = app
        self.sent = {}  # (session, `envio`) of each deck decision answered -> (its `_signature`, answer), the last 200

    def decidir(self, h):
        if h.q.get("vista") == "nuevas":  # Nuevas became the home's Por decidir, an earlier link included
            return h._redirect("/?carril=decidir" + ("&k=" + urllib.parse.quote(h.q["k"], safe="") if h.q.get("k") else ""))
        profiles = h._profiles()
        today_rows, needs = core.queues(profiles, self.app.targets_path, self.app.scores, h.pending)
        today = core._today()
        fit_on = role_fit.enabled()
        # The map reads the evaluation, so its tab and page exist only while the evaluation is on.
        vista = h.q.get("vista") if h.q.get("vista") in ("sin-descripcion",) + (("mapa",) if fit_on else ()) else "todas"
        tabs = (("todas", "Todas", len(today_rows)), ("mapa", "Mapa", None), ("sin-descripcion", "Sin descripción", len(needs)))
        if not fit_on:
            tabs = tuple(t for t in tabs if t[0] != "mapa")
        seg = tabs_html("Vistas de Decidir", [(f"/decidir?vista={v}", label, n) for v, label, n in tabs],
                        f"/decidir?vista={vista}")
        done = applied_companies(today)
        for r in today_rows:
            r["same"] = done.get(grouping.company_key(r.get("company")))
        st = self.app.search.status
        st = st if st["running"] else self.app.search.last()
        status = ""
        if st and (st["running"] or st["lines"]):
            items = "".join(f"<li class={'ev' if ok else 'x'}>{_e(label)}: {_e(text)}"
                            f"{'' if ok else ' ⚠'}</li>" for label, text, ok in st["lines"])
            head = (f"Buscando… (desde {st['started']}; esta página se actualiza sola)" if st["running"]
                    else f"Búsqueda {search_when(st['finished_on'], st['finished'], today)}")
            status = f"<div class=box><b>{_e(head)}</b><ul>{items}</ul></div>"
        say = {"todas": "Todas, de la mejor a la peor. Elige una para ver por qué.",
               "sin-descripcion": "Llegaron sin descripción (casi siempre de tus alertas de LinkedIn). "
                                  "La app nunca abre LinkedIn por su cuenta."}.get(vista, "")
        body = [head_html("Decidir", say, cls="decide-head"), seg, h._example_warning(), status]
        by = h.q.get("agrupar") if vista == "todas" and h.q.get("agrupar") in dict(grouping.BY) else "empresa"
        n = paging.limit(h.q)
        # Where a decision or a closed case comes back to: the same list, grouped and as long as it was.
        back = "/decidir?" + urllib.parse.urlencode({"vista": vista, **({"agrupar": by} if by != "empresa" else {}),
                                                     **({"n": n} if n > paging.STEP else {})})
        if vista == "sin-descripcion":
            return h.page("/decidir", "Decidir", "".join(body) + self._without_description(h, needs, today, n, back))
        chosen = next((r for r in today_rows if r["key"] == h.q.get("caso")), None)
        mix = any(is_new(r, today) for r in today_rows) and any(not is_new(r, today) for r in today_rows)
        rows = _Rows(today, back, chosen, new=mix)
        if vista == "mapa":
            decided = core.decided(profiles, self.app.targets_path, self.app.scores)
            cards = [quadrant.html_map(today_rows, done, grouping.company_key, quadrant.case_link("mapa"),
                                       decided=decided, selected=h.q.get("cuadrante"),
                                       quad_href=quadrant.quad_link("mapa"))]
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
                             follow=follow, close=bool(chosen), new=rows.new,
                             extra=agente_tarjeta_ui.box_html(h, shown, "todas"),
                             prepared=caso_ui.block(shown, shown["result"], h.sess["csrf"], h.nonce, back,
                                                    h.sess.get("via") != "phone"))
        state = (" has-case" if case else "") + (" open" if chosen else "")
        body.append(f"<div class=\"decide{state}\"><div class=list>{''.join(cards)}</div>{case}</div>")
        h.page("/decidir", chosen.get("title") if chosen else "Decidir", "".join(body),
               script=deck_ui.CASE_SCRIPT + (quadrant.SCRIPT if vista == "mapa" else ""))

    def _without_description(self, h, needs, today, n, here):
        """The roles that came without a description, one compact row each: title, company, source and «Abrir ↗». The
        row picked (`?caso=`, else the first) opens its paste sheet right under it; after a role is qualified or
        discarded the screen moves on to the next row."""
        if not needs:
            return empty_html("/", "Nada pendiente", "Las vacantes que lleguen sin descripción aparecerán aquí para que pegues la suya.")
        shown, _ = paging.take(needs, n)
        pick = next((i for i, r in enumerate(shown) if r["key"] == h.q.get("caso")), 0)
        mix = any(is_new(r, today) for r in needs) and any(not is_new(r, today) for r in needs)
        rows = ["<p class=hint>Elige una vacante, ábrela en tu navegador, copia la descripción completa y pégala en su hoja: "
                "se califica al instante.</p>"]
        for i, r in enumerate(shown):
            rows.append(paging.marker(i))
            k = urllib.parse.quote(r["key"], safe="")
            li = r.get("li") or {}
            href = _safe_href(li.get("url") or r.get("url") or "")
            opener = (f'<a class=btn href="{_e(href)}" target=_blank rel="noopener noreferrer">Abrir ↗</a>' if href else "")
            where = " · ".join(x for x in (r.get("company"), r.get("location")) if x)
            on = i == pick
            rows.append(f'<div class="pd-row{" on" if on else ""}"><a class=pd-pick href="{_e(here)}&amp;caso={k}"'
                        f'{" aria-current=true" if on else ""}><b>{_e(r.get("title") or "(sin título)")}</b>'
                        f'<span>{_e(where)} · {_e(r["source_es"])} <span class=chip>Puntaje por reglas</span>{NEW_CHIP if mix and is_new(r, today) else ""}</span></a>{opener}</div>')
            if on:
                after = shown[i + 1] if i + 1 < len(shown) else (shown[i - 1] if i else None)
                follow = f"{here}&caso={urllib.parse.quote(after['key'], safe='')}" if after else here
                current = f"{here}&caso={k}"
                rows.append(f'<div class=paste>{_signals(li)}{_paste_box(r, h.sess["csrf"], current, primary=False, sheet=True, siguiente=follow)}</div>')
        rows.append(paging.footer("/decidir", {"vista": "sin-descripcion"}, len(shown), len(needs), n))
        return "".join(rows)

    def _decidir_list(self, shown, by, n, rows):
        """Todas: grouped by one attribute, company first.

        Companies where the person already applied (grouping.applied) wait in
        their own folded group; roles that you sent and fail the gate stay last.
        """
        passing = [r for r in shown if r["result"]["recommendation"] in ("APPLY", "CONSIDER")]
        main = [r for r in passing if not r.get("same")]
        same = [r for r in passing if r.get("same")]
        own = [r for r in shown if r not in passing]
        folded = ""
        for k, label in grouping.BY:
            href = _e(f"/decidir?vista=todas&agrupar={k}")
            folded += f'<a href="{href}"' + (" aria-current=page" if k == by else "") + f'>{_e(label)}</a>'
        cards = [segmented_html("Agrupar por", [(f"/decidir?vista=todas&agrupar={k}", label) for k, label in grouping.BY],
                                f"/decidir?vista=todas&agrupar={by}", cls="segmented groupby"),
                 f'<details class=groupby-phone><summary>Agrupar: {_e(dict(grouping.BY)[by])} ▾</summary>'
                 f'<div class=groupby-list>{folded}</div></details>']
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
               "No hay vacantes pendientes que pasen tu puntaje mínimo.")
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
        head = f"<h2 class=cohead>{_e(label)} · {_n(len(group), 'vacante', 'vacantes')}</h2>"
        rest = ""
        if len(group) > 1:
            rest = (f"<details class=more{rows.open(group[1:])}><summary>Ver {_n(len(group) - 1, 'otra', 'otras')} de "
                    f"{_e(label)}</summary>" + "".join(rows.html(r, folded=True) for r in group[1:]) + "</details>")
        return f"<section class=company>{head}{rows.html(group[0], folded)}{rest}</section>"

    def disposicion(self, h, form):
        """Sets a role aside, in the queue or as applied. A plain form gets the flash and redirect.

        The deck, Todas' case and the role page (Accept: application/json) send a `lote`: their decisions in the
        order they were chosen, each naming its role by the short ref (`deck_ui.ref`). They are decided one after
        the other under the app lock, so the first chosen meets the gates first (of two roles of one company, the
        first is the one prepared), and the answer is one short result per decision, never a redirect."""
        if "application/json" not in h.headers.get("Accept", ""):
            ok, text, r, _ = self._decide(h, form)
            return self._redirect(h, form, ok, text, r)
        entries = self._lote(form.get("lote", ""))
        if entries is None:
            return h._plain(400, "No entendí esas decisiones; recarga la página.")
        with self.app.lock:
            keys = self._ref_keys()
            results = [self._once(h, {**e, "k": keys.get(e.get("r", ""), "")}) for e in entries]
        return h._send(200, json.dumps({"resultados": results}), "application/json; charset=utf-8")

    @staticmethod
    def _lote(text):
        """The decisions a page sends, or None for anything else: a JSON list of at most one per card a deck holds,
        each made only of the fields the page sends, all text."""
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
        return decide(self.app, h._profiles(), form, source=failures.route(h))

    @staticmethod
    def _signature(form):
        """What makes two sends the same decision: the role, the choice and each field that is saved with it."""
        return tuple(form.get(x) or "" for x in ("k", "d", "razon", "motivo", "misma_empresa", "vuelve", "contra"))

    def _redirect(self, h, form, ok, text, r):
        h._flash("ok" if ok else "err", text)
        code, back = form.get("d"), h._back(form)
        if ok and form.get("siguiente"):  # «Sin descripción» moves on to its next row after a discard
            back = h._back({"volver": form["siguiente"]}, back)
        if code == "aplicar" and r is not None and r.get("status") in (None, ""):
            return h._redirect("/vacante?k=" + urllib.parse.quote(r["key"], safe=""))
        if back.startswith("/vacante") and code != "despues":
            back = "/"
        h._redirect(back)
