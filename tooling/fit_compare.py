#!/usr/bin/env python3
"""Compare today's scoring with fit by role against the person's own decisions in Decidir.

The person decides whether fit by role (role_fit.py) replaces the current
system, with this comparison in front of them. Both systems score the roles they
already decided in Decidir (`app_decisions`, latest decision per role):
Postular ("To Apply") against Descartar ("Skipped"); holds are listed apart.
Only roles with a JD.md count: neither system guesses without a description.

Never writes the pipeline. The CLI copies the DB into a private temporary
directory and opens that copy read-only; the app opens its DB read-only.
The current system is the rules plus any cached second reading. The new
system uses, per role, a recorded or simulated answer (--answers, offline) or
the cached fit reading; nothing here calls a model. Only the app's explicit
«Leer con Claude» button buys missing readings, within the daily budget.

CLI:
  python3 tooling/fit_compare.py [--db PATH] [--opportunities DIR] [--folder-map PATH]
      [--profile PATH] [--answers FILE] [--json]
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile

try:
    import pipeline_db
    import role_fit
    import triage
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import pipeline_db, role_fit, triage

CHOICES = {"To Apply": "applied", "Skipped": "skipped", "Hold": "hold"}
PART_ES = {"role": "rol", "strengths": "fortalezas", "learning": "aprendizaje"}
READ = ("ok", "filtered")  # fit statuses that are a verdict of the new system


def decided(db_path, opps_dir, fmap):
    """The latest Decidir decision per role, with its JD text (None without a JD.md). Read-only."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute(
            """SELECT d.key, d.day, d.choice, d.reason, o.company, o.title, o.location, o.notes_raw, o.slug
               FROM app_decisions d JOIN opportunities o ON o.key = d.key
               WHERE d.id IN (SELECT MAX(id) FROM app_decisions GROUP BY key) ORDER BY d.id""")]
    except sqlite3.OperationalError:
        rows = []  # a DB from before Decidir existed
    finally:
        con.close()
    for row in rows:
        folder = fmap.get(row["slug"] or "")
        path = os.path.join(opps_dir, folder, "JD.md") if folder else ""
        row["jd"] = triage._read_text(path) if path and os.path.isfile(path) else None
        row["outcome"] = CHOICES.get(row["choice"], "other")
    return rows


def fit_only(row, profiles, caller=None):
    """The fit score with no filters: every profile with lists is read, the best fit wins.

    Separates what the filters do from what the reading does. Shares the cache
    with the new system whenever every profile passes the filters.
    """
    candidates = [(triage._label(name), role_fit.prefs(prof), prof) for name, prof in profiles]
    candidates = [c for c in candidates if role_fit.ready(c[1])]
    reading = role_fit.read(row["key"], company=row["company"] or "", title=row["title"] or "",
                            location=row["location"] or "", jd_text=row["jd"],
                            candidates=[(name, p) for name, p, _ in candidates], caller=caller)
    best = None
    for name, p, prof in candidates:
        fit = role_fit.score(reading["profiles"][name], p) if name in reading["profiles"] else None
        if fit is not None and (best is None or fit["score"] > best["score"]):
            apply_at, consider_floor = triage._thresholds(prof)
            best = {**fit, "profile": name, "rec": "APPLY" if fit["score"] >= apply_at else
                    "CONSIDER" if fit["score"] >= consider_floor else "SKIP"}
    return best


def score_role(row, profiles, caller=None):
    """Both systems on one decided role; the new one only from `caller` (Recorded or Caller) or the cache."""
    kw = dict(company=row["company"] or "", title=row["title"] or "", location=row["location"] or "",
              warm=triage._detect_warm(row["notes_raw"]), profiles=profiles, role_key=row["key"])
    current = triage.score_jd_multi(row["jd"], fit_mode=False, **kw)
    alone = fit_only(row, profiles, caller)
    new = triage.score_jd_multi(row["jd"], caller=caller, fit_mode=True, **kw)
    fit = new.get("fit") or {"status": "no_lists"}
    return {"key": row["key"], "company": row["company"], "title": row["title"], "outcome": row["outcome"],
            "reason": row["reason"] or "",
            "current": {"score": current["final_score"], "rec": current["recommendation"],
                        "profile": current.get("profile")},
            "new": ({"score": new["final_score"], "rec": new["recommendation"], "profile": new.get("profile"),
                     "parts": fit.get("parts"), "new": fit.get("new"), "wanted": fit.get("wanted")}
                    if fit["status"] in READ else None),
            "fit_only": ({"score": alone["score"], "rec": alone["rec"], "parts": alone["parts"]} if alone else None),
            "status": fit["status"],
            "failed": [f"{c['name']}: {c['detail']}" for c in fit.get("filters") or [] if c["state"] == "fail"]}


def separation(roles, system):
    """How well one system's scores separate Postular from Descartar on these roles."""
    pairs = [(r["outcome"], r[system]["score"], r[system]["rec"]) for r in roles
             if r[system] is not None and r["outcome"] in ("applied", "skipped")]
    applied = [s for o, s, _ in pairs if o == "applied"]
    skipped = [s for o, s, _ in pairs if o == "skipped"]
    auc = (sum(1.0 if a > s else 0.5 if a == s else 0.0 for a in applied for s in skipped)
           / (len(applied) * len(skipped))) if applied and skipped else None
    ordered = sorted((s for _, s, _ in pairs), reverse=True)
    return {"applied": len(applied), "skipped": len(skipped),
            "mean_applied": sum(applied) / len(applied) if applied else None,
            "mean_skipped": sum(skipped) / len(skipped) if skipped else None,
            "auc": auc,
            # the gate agrees when an applied role passes it and a skipped one does not
            "applied_pass": sum(1 for o, _, rec in pairs if o == "applied" and rec != "SKIP"),
            "skipped_stopped": sum(1 for o, _, rec in pairs if o == "skipped" and rec == "SKIP"),
            "applied_ranks": [1 + ordered.index(s) for s in applied], "n": len(pairs)}


def spread(roles):
    """Lowest and highest value of each fit part over the read roles: a part that barely moves
    (for example strengths, when every strength is marked) cannot separate anything."""
    out = {}
    for part in role_fit.PARTS:
        values = [r["fit_only"]["parts"][part] for r in roles if r["fit_only"]]
        out[part] = (min(values), max(values)) if values else None
    return out


def limitations(report):
    out = []
    applied = report["current"]["applied"]
    if not applied:
        out.append("Ninguna postulación con descripción todavía: no hay con qué medir la separación.")
    elif applied == 1:
        out.append("Solo 1 postulación con descripción: no es una medida estadística. El AUC solo dice en qué "
                   "lugar quedó esa vacante; un caso más puede moverlo de 0 a 1.")
    elif applied < 5:
        out.append(f"Solo {applied} postulaciones con descripción: no es una medida estadística; cada caso más "
                   "mueve mucho el AUC.")
    if report["without_jd"]:
        out.append((f"1 decisión sin descripción (JD.md) no cuenta para ningún sistema." if report['without_jd'] == 1 else
                    f"{report['without_jd']} decisiones sin descripción (JD.md) no cuentan para ningún sistema."))
    if report["no_reason"]:
        out.append(f"{report['no_reason']} {'descarte' if report['no_reason'] == 1 else 'descartes'} sin razón: no se puede saber si descartaste por el rol, "
                   "la ubicación, el sueldo o la empresa, que es justo lo que separa filtros de encaje.")
    out.append("Decidiste viendo el puntaje del sistema actual: eso inclina la comparación a su favor.")
    if report["no_verdict"]:
        out.append(f"{report['no_verdict']} {'vacante' if report['no_verdict'] == 1 else 'vacantes'} sin lectura de encaje (sin listas, pendientes o sin "
                   "clave): el sistema nuevo se mide solo donde tiene veredicto; «mismas vacantes» compara ambos "
                   "en ese subconjunto.")
    if report["source"] == "answers":
        out.append("El sistema nuevo usa respuestas grabadas o simuladas, no lecturas del modelo elegido en Mi "
                   "perfil: es una prueba de la mecánica, no del modelo.")
    return out


def evaluate(rows, profiles, *, caller_for=None, source="cache"):
    """The comparison report. `caller_for(key)` gives each role's caller (None: cache only)."""
    caller_for = caller_for or (lambda key: None)
    with_jd = [r for r in rows if r["jd"] is not None]
    roles = [score_role(r, profiles, caller_for(r["key"])) for r in with_jd]
    common = [r for r in roles if r["new"] is not None]
    report = {"decisions": len(rows), "roles_with_jd": len(roles), "without_jd": len(rows) - len(with_jd),
              "no_verdict": sum(1 for r in roles if r["new"] is None),
              "no_reason": sum(1 for r in with_jd if r["outcome"] == "skipped" and not (r["reason"] or "").strip()),
              "roles": roles, "source": source,
              "current": separation(roles, "current"), "new": separation(roles, "new"),
              "fit_only": separation(roles, "fit_only"), "spread": spread(roles),
              "common": {"current": separation(common, "current"), "new": separation(common, "new")},
              "statuses": {s: sum(1 for r in roles if r["status"] == s) for s in sorted({r["status"] for r in roles})}}
    report["limitations"] = limitations(report)
    return report


# ---------- plain-text report (CLI) ----------
def _num(x, fmt="{:.1f}"):
    return "—" if x is None else fmt.format(x)


def _metrics_line(name, m):
    return (f"  {name:<16} postuladas {m['applied']} · descartadas {m['skipped']} · "
            f"media {_num(m['mean_applied'])} vs {_num(m['mean_skipped'])} · AUC {_num(m['auc'], '{:.2f}')} · "
            f"compuerta: {m['applied_pass']}/{m['applied']} postuladas pasan, "
            f"{m['skipped_stopped']}/{m['skipped']} descartadas no pasan · "
            f"lugar de lo postulado {m['applied_ranks'] or '—'} de {m['n']}")


def render_text(report):
    lines = [f"Decisiones en Decidir: {report['decisions']} · con descripción: {report['roles_with_jd']} · "
             f"sin descripción: {report['without_jd']}",
             f"Lecturas de encaje: {', '.join(f'{k} {v}' for k, v in report['statuses'].items()) or 'ninguna'}"
             f" (fuente: {'respuestas grabadas/simuladas' if report['source'] == 'answers' else 'caché'})", "",
             "Separación (AUC 1 = todo lo postulado por encima de todo lo descartado; 0.5 = al azar)",
             _metrics_line("actual", report["current"]), _metrics_line("nuevo", report["new"]),
             _metrics_line("encaje sin filtros", report["fit_only"]),
             "  mismas vacantes:", _metrics_line("actual", report["common"]["current"]),
             _metrics_line("nuevo", report["common"]["new"]), "",
             "Rango de cada parte del encaje (mín–máx; si casi no se mueve, esa lista no discrimina): "
             + " · ".join(f"{PART_ES[k]} " + (f"{v[0]:.0%}–{v[1]:.0%}" if v else "—")
                          for k, v in report["spread"].items()), "", "Vacante por vacante"]
    for r in report["roles"]:
        new = r["new"]
        parts = (" (" + " · ".join(f"{PART_ES[k]} {v:.0%}" for k, v in new["parts"].items()) + ")"
                 if new and new.get("parts") else "")
        lines.append(f"  {r['outcome']:<8} actual {r['current']['score']:>5g} {r['current']['rec']:<8} · nuevo "
                     + (f"{new['score']:>5g} {new['rec']:<8}{parts}" if new else f"sin veredicto ({r['status']})")
                     + (f" · encaje sin filtros {r['fit_only']['score']:g}" if r["fit_only"] else "")
                     + (f" · filtro: {'; '.join(r['failed'])}" if r["failed"] else "")
                     + f" · {r['company'] or '?'} — {(r['title'] or '?')[:60]}")
    lines += ["", "Limitaciones"] + [f"  - {x}" for x in report["limitations"]]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fit_compare.py", description=__doc__.split("\n")[0])
    ap.add_argument("--db", default=pipeline_db.DB, help="pipeline DB (copied, then read-only)")
    ap.add_argument("--opportunities", default=triage.OPPS_DIR, help="Opportunities folder with each JD.md")
    ap.add_argument("--folder-map", default=pipeline_db.FMAP_PATH, help="opp_folder_map.json")
    ap.add_argument("--profile", help="one profile file (default: the private profiles, as triage)")
    ap.add_argument("--answers", help="JSON {role key: recorded or simulated model answer}; never calls a model")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not os.path.isfile(args.db):
        raise SystemExit(f"fit_compare: no DB at {args.db}")
    with open(args.folder_map, encoding="utf-8") as f:
        fmap = json.load(f)
    answers = None
    if args.answers:
        with open(args.answers, encoding="utf-8") as f:
            answers = json.load(f)
    with tempfile.TemporaryDirectory(prefix="fit-compare-") as tmp:
        os.chmod(tmp, 0o700)
        copy = os.path.join(tmp, "pipeline.sqlite")
        shutil.copyfile(args.db, copy)
        rows = decided(copy, args.opportunities, fmap)
    report = evaluate(rows, triage.load_profiles(args.profile),
                      caller_for=(lambda key: role_fit.Recorded(answers.get(key))) if answers is not None else None,
                      source="answers" if answers is not None else "cache")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_text(report))
    return report


if __name__ == "__main__":
    sys.exit(main() and 0)
