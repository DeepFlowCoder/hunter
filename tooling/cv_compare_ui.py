"""«Comparar modelos»: which model writes the person's CV and note best, measured on their own roles.

Beside /comparar and under second_reader.laboratory. A view reads no key and calls no model; only the confirmation
(company, models, what is read, maximum spend) starts the run in a background thread, and the packages it writes are
shown unnamed and in random order so the person (or, when they chose it, a judge model) picks blind. The logic, the
rule that turns the count into a proposal and the private file are tooling/cv_compare.py.
"""
import threading

from tooling import app_core as core, caso, cv_compare as cc, failures, providers, second_reader, state_file, triage, ui_text
from tooling.ui_base import _e, _hidden

from tooling import rutas

PAGE = "/comparar/modelos"
EFFORT_ES = {"high": "alto"}
NAMES = {"base": "Lo de hoy", "A": "Reto A", "B": "Reto B"}
JUDGE_ES = {"persona": "Tú, a ciegas: eliges un paquete por vacante o «sin diferencia».",
            "modelo": f"Un modelo ({providers.model_name(cc.JUDGE_MODEL)}) elige, dos veces por vacante con el orden "
                      "cambiado; tú revisas el recuento."}
READS = ("tu CV maestro (sin tu nombre completo ni tus datos de contacto), tus historias del banco y la descripción de "
         "cada vacante, como cuando Hunter redacta un CV o una nota; nunca contactos, notas ni grabaciones")


def _models(cfgs):
    out = []
    for name in cc.CONFIGS:
        parts = list(dict.fromkeys(
            providers.model_name(cfgs[name][use]["model"]) + (f" con esfuerzo {EFFORT_ES.get(cfgs[name][use]['effort'], cfgs[name][use]['effort'])}"
                                                              if cfgs[name][use].get("effort") else "") for use in cc.USES))
        out.append(f"<li><b>{_e(NAMES[name])}</b>: {_e(' y '.join(parts))}</li>")
    return "<ul>" + "".join(out) + "</ul>"


class Views:
    def routes(self):
        return [
            rutas.Route("GET", PAGE, self.show),
            rutas.Route("POST", PAGE + "/empezar", self.start),
            rutas.Route("POST", PAGE + "/elegir", self.choose),
            rutas.Route("POST", PAGE + "/guardar", self.save),
        ]

    def __init__(self, app):
        self.app = app
        self.thread = None

    # ---------- what a view needs ----------
    def _proposal(self, judge):
        profiles = triage.load_profiles()
        items = cc.choose(cc.candidates(profiles))
        return items, cc.plan(items, cc.configs(), judge)

    def _running(self):
        return bool(self.thread and self.thread.is_alive())

    def _run(self):
        run = cc.load()
        if run and run["status"] == "running" and not self._running():
            run["status"], run["error"] = "failed", "Se interrumpió antes de terminar; lo escrito hasta ahora se guardó."
            cc.save(run)
        return run

    # ---------- the page ----------
    def show(self, h):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        try:
            run = self._run()
        except state_file.Unreadable:
            return h.page(PAGE, "Comparar modelos", "<h1>Comparar modelos</h1><p class=warn>No pude leer la comparación "
                          "guardada; no la toco.</p>", parent=("/comparar", "Comparar con mis decisiones"))
        head = ("<h1>Comparar modelos</h1><p class=sub>Mide con tus propias vacantes qué modelo escribe mejor tu CV y tu "
                "nota. Tu elección solo cambia si un reto gana, y la cambias tú con un botón.</p>")
        if run and not h.q.get("nueva"):
            body = self._run_html(h, run)
        else:
            body = self._proposal_html(h)
        h.page(PAGE, "Comparar modelos", head + body, parent=("/comparar", "Comparar con mis decisiones"))

    def _proposal_html(self, h):
        try:
            items, proposal = self._proposal("persona")
            caps = {"persona": proposal["cap"], "modelo": self._proposal("modelo")[1]["cap"]}
        except ValueError as exc:
            return f"<div class=box><p class=warn>{_e(str(exc))}</p></div>"
        if not proposal["roles"]:
            return ("<div class=box><p>No hay vacantes sin postular con descripción que comparar, o un modelo elegido "
                    "no tiene precio conocido.</p></div>")
        companies = sorted({providers.PROVIDERS[cfg[use]["provider"]]["company"] for cfg in proposal["configs"].values()
                            for use in cc.USES})
        rows = "".join(f"<tr><td>{_e(r['company'])}</td><td>{_e(r['title'])}</td><td>{_e(r['profile'])}</td>"
                       f"<td>{round(r['score'])}</td></tr>" for r in proposal["roles"])
        judges = "".join(
            f'<label class=row><input type=radio name=juez value={j}{" checked" if j == "persona" else ""} style="width:auto"> '
            f"<span>{_e(JUDGE_ES[j])} Gasto máximo: <b>{_e(ui_text.money(caps[j]))}</b>.</span></label>" for j in JUDGE_ES)
        return (f"<div class=box><h2>Las {len(proposal['roles'])} vacantes propuestas</h2><p class=hint>Las de mayor puntaje "
                "que aún no postulaste y tienen descripción, tres por perfil como máximo.</p>"
                "<table class=review-table><caption>Vacantes a comparar</caption><thead><tr><th>Empresa</th><th>Puesto</th>"
                f"<th>Perfil</th><th>Puntaje</th></tr></thead><tbody>{rows}</tbody></table></div>"
                f"<form method=post action={PAGE}/empezar class=box>{_hidden(h.sess['csrf'], confirma=proposal['confirm'])}"
                f"<h2>Confirma antes de gastar</h2><p>Hunter lee tu clave del Llavero y escribe tres paquetes (CV y nota) por "
                f"vacante con estos modelos, y <b>{_e(' y '.join(companies))}</b> recibe {_e(READS)}.</p>{_models(proposal['configs'])}"
                f"<fieldset><legend><b>Quién elige</b></legend>{judges}</fieldset>"
                "<p>Hunter reserva el gasto máximo de tu elección entero antes de leer la "
                "clave, no sale de tu presupuesto diario y no gastará más. Lo que escriba queda en tu Mac, sin nombres de "
                "modelo en las pantallas de elección.</p>"
                "<div class=row><button class=p>Escribir y comparar</button></div></form>")

    def _run_html(self, h, run):
        counts = cc.tally(run)
        out = [f"<div class=box><p>Gasto hasta ahora: {_e(ui_text.money(run['spent_usd']))} de un máximo de "
               f"{_e(ui_text.money(run['reserved_usd']))}.</p>"
               f"{_models(run['configs']) if counts['judged'] == counts['total'] else ''}</div>"]
        written = sum(bool(r["order"]) for r in run["roles"])
        if run["status"] == "running":
            out.append(f"<div class=box><p>Escribiendo los paquetes… {written} de {len(run['roles'])} vacantes. "
                       "Recarga la página para ver el avance.</p></div>")
        if run["error"]:
            out.append(f"<div class=box><p class=warn>{_e(run['error'])}</p></div>")
        if run["judge"] == "persona" and counts["judged"] < counts["total"]:
            out.append(self._blind_html(h, run))
        if counts["judged"] == counts["total"] and run["status"] != "running":
            out.append(self._result_html(h, run, counts))
        out.append(f"<p><a class=btn href={PAGE}?nueva=1>Proponer otra comparación</a></p>")
        return "".join(out)

    def _blind_html(self, h, run):
        role = next((r for r in run["roles"] if r["order"] and not r["pick"]), None)
        if role is None:
            return ""
        done = sum(bool(r["pick"]) for r in run["roles"])
        packages = "".join(
            f"<div class=box><h3>Paquete {n}</h3><pre>{_e(cc.package_text(role, name))}</pre>"
            f"<label class=row><input type=radio name=paquete value={n} style=\"width:auto\" required> "
            f"<span>Este es el mejor</span></label></div>" for n, name in enumerate(role["order"], 1))
        return (f"<form method=post action={PAGE}/elegir class=box>{_hidden(h.sess['csrf'], k=role['key'])}"
                f"<h2>Vacante {done + 1} de {len(run['roles'])}: {_e(role['title'] or 'Sin título')} · {_e(role['company'])}</h2>"
                "<p class=hint>Lee los tres sin saber qué modelo escribió cada uno. Tu elección queda como tu borrador de "
                f"esta vacante, con su revisión normal.</p>{packages}"
                "<label class=row><input type=radio name=paquete value=none style=\"width:auto\"> "
                "<span>Sin diferencia: ninguno es mejor</span></label>"
                "<div class=row><button class=p>Guardar mi elección</button></div></form>")

    def _result_html(self, h, run, counts):
        total = counts["total"]
        rows = "".join(f"<tr><td>{_e(NAMES[n])}</td><td>{counts[n]} de {total}</td></tr>" for n in cc.CONFIGS)
        choice = cc.recommend(counts)
        if choice:
            models = " y ".join(providers.model_name(run["configs"][choice][u]["model"]) for u in cc.USES)
            verdict = (f"<p><b>Propuesta: {_e(NAMES[choice])}</b> ({_e(models)} con esfuerzo "
                       f"{_e(run['configs'][choice]['cv'].get('effort') or 'de fábrica')}).</p>")
            if run["applied"]:
                verdict += "<p>Ya quedó guardada como tu elección para el CV y los borradores.</p>"
            else:
                verdict += (f"<form method=post action={PAGE}/guardar class=row>{_hidden(h.sess['csrf'])}"
                            "<button class=p>Usar esta elección</button><span class=hint>Cambia el modelo del CV completo y de "
                            "los borradores en Claude y gastos; lo cambias de vuelta cuando quieras.</span></form>")
        else:
            verdict = "<p><b>Nada cambia:</b> ningún reto ganó lo bastante para proponer otro modelo.</p>"
        readings = "" if run["judge"] == "persona" else (
            "<p class=hint>Un modelo juez eligió estos paquetes; una vacante cuenta solo si sus dos lecturas coinciden.</p>")
        return ("<div class=box><h2>Cuál ganó</h2><table class=review-table><caption>Vacantes ganadas por cada "
                f"configuración</caption><thead><tr><th>Configuración</th><th>Ganó</th></tr></thead><tbody>{rows}"
                f"<tr><td>Sin diferencia</td><td>{counts['none']} de {total}</td></tr></tbody></table>{readings}{verdict}</div>")

    # ---------- the presses ----------
    def start(self, h, form):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        try:
            current = self._run()
            if current and current["status"] == "running":
                raise ValueError("Ya hay una comparación en curso.")
            judge = form.get("juez") if form.get("juez") in JUDGE_ES else "persona"
            items, proposal = self._proposal(judge)
            if not proposal["roles"] or form.get("confirma") != proposal["confirm"]:
                raise ValueError("Las vacantes o el gasto cambiaron desde que abriste la pantalla; revísalos y confirma otra vez.")
            rows = {i["key"]: (i["row"], i["result"]) for i in items}
            run = cc.begin(proposal)  # the maximum is in the file before any key is read
        except (ValueError, OSError) as exc:
            h._flash("err", str(exc))
            return h._redirect(PAGE)
        self.thread = threading.Thread(target=self._work, args=(run, rows), daemon=True)
        self.thread.start()
        h._flash("ok", "Escribiendo los paquetes; recarga la página para ver el avance.")
        h._redirect(PAGE)

    def _work(self, run, rows):
        try:
            cc.generate(run, rows, core._today(), keys=caso.Keys(), lock=self.app.lock)
        except Exception as error:  # generate recorded it on the run; the log keeps the traceback
            failures.record("worker model comparison", error)

    def choose(self, h, form):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        try:
            run = cc.load()
            role = next((r for r in (run or {"roles": []})["roles"] if r["key"] == form.get("k")), None)
            row = core.find_row(form.get("k", ""))
            if run is None or role is None or row is None or run["judge"] != "persona":
                raise ValueError("No encuentro esa vacante en la comparación.")
            n = form.get("paquete", "")
            if n not in ("1", "2", "3", "none") or not role["order"]:
                raise ValueError("Elige un paquete o «sin diferencia».")
            cc.pick(run, role["key"], "none" if n == "none" else role["order"][int(n) - 1], row)
            h._flash("ok", "Guardé tu elección.")
        except (ValueError, OSError) as exc:
            h._flash("err", str(exc))
        h._redirect(PAGE)

    def save(self, h, form):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        try:
            run = cc.load()
            if not run or run["status"] == "running":
                raise ValueError("No hay una comparación terminada.")
            cc.apply(run)
            h._flash("ok", "Guardé la elección para el CV completo y los borradores.")
        except (ValueError, OSError) as exc:
            h._flash("err", str(exc))
        h._redirect(PAGE)
