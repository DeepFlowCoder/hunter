"""The one gate of a decision, for every door: Decidir and its deck, the Chrome extension's Postular and Por enviar's batch.

Decidir (`decidir_ui`), the extension (`prefill_ui`) and the batch (`por_enviar_ui`) all call `decide`, so the
same-company confirmation, the referral rule for CONSIDER, the stop for SKIP and the person's way past both
(«Postular de todos modos») are written once.
"""
try:
    import app_core as core
    import applications
    import failures
    import grouping
    import outreach
    import ui_text
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import app_core as core, applications, failures, grouping, outreach, ui_text, workflow


def applied_companies(today):
    """grouping.applied over the whole pipeline: the companies where the person already applied, or chose to."""
    return grouping.applied(core.db_rows("SELECT key, company, title, status, date_added FROM opportunities "
                                         "WHERE status IS NOT NULL AND status != ''"), workflow.history(), today)


def same_company(row, today):
    entry = applied_companies(today).get(grouping.company_key(row.get("company")))
    return entry if entry and entry["key"] != row["key"] else None


def _prepare_case(app, code, row):
    """A saved Postular, whichever door and whether or not a referral allowed it, hands the role to the case worker
    (caso_auto), which does nothing unless the person activated «al postular»."""
    runner = getattr(app, "caso_auto", None)
    if code == "aplicar" and runner is not None:
        runner.after_postular(row["key"])


def decide(app, profiles, form, source="decision"):
    """Every gate of a decision, for every door (Decidir, its deck, the extension's Postular, Por enviar's batch):
    (ok, the sentence, the role or None, aviso). `source` names the request in the private failure log.

    `contra=1` with Postular is the person applying on purpose against a SKIP verdict, or a CONSIDER one without a
    confirmed referral: it needs the one-line reason and is saved as going against that verdict. Only Decidir's
    form sends it; the extension and the batch build their own forms without it."""
    code = form.get("d")
    if code not in core.DISPOSITIONS:
        return False, "No encontré esa vacante.", None, False
    r = None
    try:
        with app.lock:
            r = core.find_row(form.get("k", ""), app.targets_path)
            if r is None:
                raise ValueError("No encontré esa vacante.")
            res = None
            motivo = against = ""
            if code == "aplicar":
                if not r.get("jd_path"):
                    raise ValueError("Pega la descripción antes de preparar la postulación.")
                _, res = core.score_row(r, profiles)
                verdict = res["recommendation"]
                referred = False
                if verdict == "CONSIDER":
                    ask = outreach.receipt(r, "referral", workflow.history())
                    referred = bool(ask) and ask["state"] == "confirmed"
                if verdict in ("SKIP", "CONSIDER") and not referred and form.get("contra") == "1":
                    motivo, against = form.get("motivo", ""), verdict
                    if not motivo.strip():
                        raise ValueError("Escribe una razón de una línea para postular de todos modos; "
                                         "sale en la carta del domingo.")
                elif verdict == "SKIP":
                    raise ValueError("No pasa tu puntaje mínimo: ajusta tu perfil, o usa «Postular de todos modos» "
                                     "con una razón de una línea.")
                elif verdict == "CONSIDER" and not referred:
                    raise ValueError(ui_text.referral_requirement(res) + " Pídela desde la página de la vacante, "
                                     "o usa «Postular de todos modos» con una razón de una línea.")
                elif verdict == "CONSIDER":
                    motivo = form.get("motivo", "")
                    if not motivo.strip():
                        raise ValueError("Escribe una razón de una línea para postular con tu referencia; "
                                         "sale en la carta del domingo.")
            same = same_company(r, core._today()) if code == "aplicar" else None
            if same and form.get("misma_empresa") != "1":
                raise ValueError(grouping.warning(same) + " Marca «Sí, postular también a esta» para seguir.")
            back_on = form.get("vuelve", "") if code == "despues" else ""
            label = core.set_disposition(r, code, reason=form.get("razon", ""), referral_reason=motivo, return_on=back_on,
                                         against=against)
            if back_on:
                label = f"Vuelve el {ui_text.date(back_on)}"
            if res is not None:
                applications.prepare(r, res, core._today())
    except (OSError, ValueError) as e:
        if r is not None and not r.get("status"):
            with app.lock:
                stored = core.find_row(r["key"], app.targets_path)
            if stored and stored.get("status"):
                # The decision is saved: a later step (the decision log, the folder) failed. Saying it was not
                # registered would offer the role again and the second try would be refused. An OSError carries
                # paths and internals: it goes to the private log and the screen gets plain words naming the role.
                # A ValueError (such as a CV variant that no longer fits) is already a plain instruction to the
                # person, so its own words follow «Postulación guardada» without a failure-log entry.
                who = f"{r.get('company')} — {r.get('title')}"
                if isinstance(e, OSError):
                    failures.record(source, e)
                    plain = (f"Postulación guardada: {who}. No pude preparar la carpeta; ábrela para intentarlo otra vez."
                             if code == "aplicar" else
                             f"Decisión guardada: {who}. Un paso posterior falló; recarga la página para ver cómo quedó.")
                else:
                    plain = (f"Postulación guardada: {who}. {e}" if code == "aplicar"
                             else f"Decisión guardada: {who}. {e}")
                _prepare_case(app, code, r)
                return True, plain, r, True
        if isinstance(e, OSError):
            failures.record(source, e)
            return False, "No pude guardar la decisión. Inténtalo otra vez.", r, False
        return False, str(e), r, False
    _prepare_case(app, code, r)
    return True, f"{label}: {r.get('company')} — {r.get('title')}", r, False
