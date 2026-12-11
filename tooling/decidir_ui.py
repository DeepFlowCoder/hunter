"""Decidir and the disposition POST (apply, hold, skip). `Views` is built and routed in app.make_handler."""
import urllib.parse
try:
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
    from cards_html import _signals, applied_companies, card_html, case_html, same_company
    from flow_html import _n, _paste_box
    from ui_base import DISPOSITIONS, NEW_CHIP, _e, is_new
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import workflow, applications, outreach, grouping, quadrant, paging, role_fit, ui_text
    from tooling import app_core as core
    from tooling.app_core import set_disposition
    from tooling.cards_html import _signals, applied_companies, card_html, case_html, same_company
    from tooling.flow_html import _n, _paste_box
    from tooling.ui_base import DISPOSITIONS, NEW_CHIP, _e, is_new


class Views:
    def __init__(self, app):
        self.app = app

    def decidir(self, h):
        today_rows, needs = core.queues(h._profiles(), self.app.targets_path, self.app.scores, h.pending)
        today = core._today()
        fresh = [r for r in today_rows if is_new(r, today)]
        h.counts = {"/decidir": len(fresh)}
        fit_on = role_fit.enabled()
        # The map reads fit readings, so its tab and page exist only while fit by role is on.
        vista = h.q.get("vista") if h.q.get("vista") in ("todas", "sin-descripcion") + (("mapa",) if fit_on else ()) else "nuevas"
        tabs = (("nuevas", "Nuevas", len(fresh)), ("todas", "Todas", len(today_rows)), ("mapa", "Mapa", None),
                ("sin-descripcion", "Sin descripción", len(needs)))
        if not fit_on:
            tabs = tuple(t for t in tabs if t[0] != "mapa")
        seg = ('<nav class=seg aria-label="Vistas de Decidir">' + "".join(
            f'<a class={"on" if v == vista else "x"}{" aria-current=page" if v == vista else ""} '
            f'href="/decidir?vista={v}">{label}{"" if n is None else f" · {n}"}</a>' for v, label, n in tabs)
               + "</nav>")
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
        body = ["<h1>Decidir</h1>", seg, h._example_warning(), status]
        back = f"/decidir?vista={vista}"
        if vista == "sin-descripcion":
            body.append("<p class=sub>Llegaron sin descripción (casi siempre de tus alertas de LinkedIn). "
                        "La app nunca abre LinkedIn por su cuenta.</p>")
            if not needs:
                body.append("<div class=box>Nada pendiente.</div>")
            n = paging.limit(h.q)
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
        back = f"/decidir?vista={vista}"
        if vista == "mapa":
            figure = quadrant.html_map(today_rows, done, grouping.company_key, quadrant.case_link("mapa"))
            cards = [figure]
        else:
            cards = self._decidir_list(h, fresh if vista == "nuevas" else today_rows, vista, today)
        chosen = next((r for r in today_rows if r["key"] == h.q.get("caso")), None)
        case = case_html(chosen, h.sess["csrf"], today, back) if chosen else ""
        body.append(f"<div class=\"decide{' open' if case else ''}\">{case}<div class=list>{''.join(cards)}</div></div>")
        h.page("/decidir", chosen.get("title") if chosen else "Decidir", "".join(body))

    def _decidir_list(self, h, shown, vista, today):
        """Nuevas: a stream with no company twice in a row. Todas: grouped by one attribute, company first.

        Companies where the person already applied (grouping.applied) wait in
        their own folded group; roles that you sent and fail the gate stay last.
        """
        csrf = h.sess["csrf"]
        passing = [r for r in shown if r["result"]["recommendation"] in ("APPLY", "CONSIDER")]
        main = [r for r in passing if not r.get("same")]
        same = [r for r in passing if r.get("same")]
        own = [r for r in shown if r not in passing]
        by = h.q.get("agrupar") if h.q.get("agrupar") in dict(grouping.BY) else "empresa"
        cards = []
        n = paging.limit(h.q)
        total, used = len(main), 0
        if vista == "nuevas":
            cards.append("<p class=sub>Llegaron desde ayer, de mayor a menor puntaje, sin dos de la misma empresa "
                         "seguidas. Toca el título para ver el caso completo.</p>")
            items, used = paging.take(grouping.interleave(main), n,
                                      lambda item: 1 if item[0] == "card" else len(item[2]),
                                      lambda item, room: (item[0], item[1], item[2][:room]))
            cards += self._stream(h, items, today, vista)
        else:
            cards.append("<p class=sub>Todas las que pasan tu compuerta, de mayor a menor puntaje. "
                         "Toca el título para ver el caso completo.</p>")
            cards.append('<nav class=groupby aria-label="Agrupar por"><span class=hint>Agrupar por</span>' + "".join(
                f'<a class={"on" if k == by else "x"}{" aria-current=true" if k == by else ""} '
                f'href="/decidir?vista=todas&amp;agrupar={k}">{_e(label)}</a>' for k, label in grouping.BY)
                + "</nav>")
            groups, used = paging.take(grouping.grouped(main, by), n, lambda g: len(g[1]),
                                       lambda g, room: (g[0], g[1][:room]))
            seen = 0
            for label, rows in groups:
                cards.append(paging.marker(seen, len(rows)))
                if by == "empresa":
                    cards.append(self._company(h, label, rows, today, vista))
                else:
                    cards.append(f"<h2 class=group>{_e(label)} · {len(rows)}</h2>")
                    cards += self._stream(h, grouping.interleave(rows), today, vista, seen, markers=False)
                seen += len(rows)
        # The count is the tab's: after the main list come the folded same-company roles, then the ones you sent.
        same, own = same[:max(n - used, 0)], own[:max(n - used - len(same), 0)]
        used += len(same) + len(own)
        total = len(shown)
        if same:
            inner = "".join(self._company(h, label, rows, today, vista, fold=False)
                            for label, rows in grouping.grouped(same, "empresa"))
            cards.append(f"<details class=\"box samebox\"><summary>Misma empresa donde ya postulaste · {len(same)}"
                         f"</summary><p class=hint>Sus otras vacantes esperan aquí para no competir con las nuevas. "
                         f"Aviso de los últimos {grouping.window_days()} días; cámbialo en "
                         f"<a href=/ajustes>Ajustes</a>.</p>{inner}</details>")
        if own:
            cards.append("<h2 class=group>Las mandaste tú y no pasan</h2>")
            cards += [card_html(r, csrf, today, vista) for r in own]
        params = {"vista": vista, **({"agrupar": by} if vista == "todas" else {})}
        cards.append(paging.footer("/decidir", params, used, total, n))
        if used < total:
            return cards
        if vista == "nuevas":
            end = (f"Viste {'la nueva' if len(shown) == 1 else f'las {len(shown)} nuevas'}. Lo demás puede esperar."
                   if shown else "No hay nuevas desde ayer. Lo demás puede esperar.")
        else:
            end = ("Llegaste al final. Por hoy, deja que avance." if shown else
                   "No hay vacantes pendientes que pasen la compuerta.")
        cards.append(f"<p class=done><span aria-hidden=true>✓</span> {end}</p>")
        return cards

    def _stream(self, h, items, today, vista, start=0, markers=True):
        out, seen = [], start
        for item in items:
            size = 1 if item[0] == "card" else len(item[2])
            out.append(paging.marker(seen, size) if markers else "")
            seen += size
            if item[0] == "card":
                out.append(card_html(item[1], h.sess["csrf"], today, vista))
            else:
                out.append(f"<details class=more><summary>Más de {_e(item[1])} · {len(item[2])}</summary>"
                           + "".join(card_html(r, h.sess["csrf"], today, vista) for r in item[2]) + "</details>")
        return out

    def _company(self, h, label, rows, today, vista, fold=True):
        """One company: its best role's card on top, the rest one tap away."""
        csrf = h.sess["csrf"]
        if len(rows) == 1 and fold:
            return card_html(rows[0], csrf, today, vista)
        head = (f"<h2 class=cohead>{_e(label)} · {_n(len(rows), 'vacante', 'vacantes')}"
                + (f" <span class=hint>· la mejor: {_e(rows[0].get('title') or '(sin título)')}</span>"
                   if len(rows) > 1 else "") + "</h2>")
        rest = ""
        if len(rows) > 1:
            rest = (f"<details class=more><summary>Ver {_n(len(rows) - 1, 'otra', 'otras')} de {_e(label)}</summary>"
                    + "".join(card_html(r, csrf, today, vista) for r in rows[1:]) + "</details>")
        return f"<section class=company>{head}{card_html(rows[0], csrf, today, vista)}{rest}</section>"

    def disposicion(self, h, form):
        code = form.get("d")
        if code not in DISPOSITIONS:
            h._flash("err", "No encontré esa vacante.")
            return h._redirect(h._back(form))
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
                            raise ValueError("Entre 60 y 74 puntos solo puedes postular con una referencia "
                                             "confirmada. Pídela desde la vacante.")
                        motivo = form.get("motivo", "")
                        if not motivo.strip():
                            raise ValueError("Escribe la razón de una línea para postular bajo el umbral; "
                                             "saldrá en la carta del domingo.")
                same = same_company(r, core._today()) if code == "aplicar" else None
                if same and form.get("misma_empresa") != "1":
                    raise ValueError(grouping.warning(same) + " Marca «Sí, postular también a esta» para seguir.")
                back_on = form.get("vuelve", "") if code == "despues" else ""
                label = set_disposition(r, code, reason=form.get("razon", ""), referral_reason=motivo, return_on=back_on)
                if back_on:
                    label = f"Vuelve el {ui_text.date(back_on)}"
                if res is not None:
                    applications.prepare(r, res, core._today())
            h._flash("ok", f"{label}: {r.get('company')} — {r.get('title')}")
        except (OSError, ValueError) as e:
            h._flash("err", str(e))
        back = h._back(form)
        if code == "aplicar" and r is not None and r.get("status") in (None, ""):
            return h._redirect("/vacante?k=" + urllib.parse.quote(r["key"], safe=""))
        if back.startswith("/vacante") and code != "despues":
            back = "/"
        h._redirect(back)
