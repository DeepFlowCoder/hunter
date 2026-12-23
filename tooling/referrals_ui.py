"""'Contactos' screen: the referral map. Read-only; sending stays with /mensaje.

Names come from the CSV snapshot or the manual list and are only rendered in
this local page; the map's memory ("ya le pediste", "te refirió antes") comes
from one-way fingerprints, never from stored names.
"""
import html
import urllib.parse

try:
    import linkedin_connections
    import outreach
    import paging
    import pipeline_db
    import referrals
    import ui_text
    import uploads
    from ui_base import empty_html, head_html
except ImportError:  # pragma: no cover
    from tooling import linkedin_connections, outreach, paging, pipeline_db, referrals, ui_text, uploads
    from tooling.ui_base import empty_html, head_html


def e(value):
    return html.escape(str(value if value is not None else ''), quote=True)


def _counts(row):
    """A company enters the map with an open role that is not a recorded SKIP.

    Discovery leaves rec empty until scoring runs, so an empty rec still
    counts; the score gate itself governs applying, not the map.
    """
    if row.get("status"):
        return row["status"] in pipeline_db.ACTIVE
    return (row.get("rec") or "") != "SKIP"


_ASK_ES = {"sent": "Petición enviada; referencia aún no confirmada",
           "confirmed": "Referencia confirmada", "declined": "No hubo referencia"}


def _contact_line(c):
    hints = []
    if c["referred_before"]:
        hints.append("te refirió antes")
    if c["asked_days_ago"] is not None:
        n = c["asked_days_ago"]
        hints.append("ya le pediste hoy" if n == 0 else f"ya le pediste hace {n} {'día' if n == 1 else 'días'}")
    if c["manual"]:
        hints.append("de tu lista manual")
    hint = f' <span class=hint>· {e(", ".join(hints))}</span>' if hints else ""
    return f"<li>{e(c['name'])} · {e(c['position'] or 'puesto no indicado')}{hint}</li>"


class Views:
    def __init__(self, rows, targets_path, today):
        self.rows, self.targets_path, self.today = rows, targets_path, today

    def show(self, h):
        rows = [r for r in self.rows() if _counts(r)]
        rows.sort(key=lambda r: (-(r.get("score") or 0), (r.get("company") or "").casefold()))
        connections = linkedin_connections.load(targets_path=self.targets_path())
        today = self.today()
        entries = referrals.company_map(rows, connections, outreach.records(), referrals.load_manual(), today)
        out = [head_html('Contactos', 'Quién conoces en cada empresa, a quién pedir una referencia y en qué quedó cada petición.')]
        if connections.error:
            out.append(f'<p class=warn>{e(connections.error)}</p>')
        age = referrals.csv_age_days(today=today)
        if age is None:
            steps = ('<ol><li>En LinkedIn abre Configuración → Privacidad de datos → Obtener una copia de tus datos → Conexiones.</li>'
                     '<li>Descarga el archivo Connections.csv cuando llegue el correo.</li>'
                     '<li>Elige aquí tu Connections.csv.</li></ol>'
                     + uploads.zone(h.sess['csrf'], '/fuentes/conexiones', 'Elegir Connections.csv…', 'o arrástralo aquí.', '.csv',
                                    primary=True))
            out.append(empty_html('/contactos', 'Aún no hay contactos',
                                  'Cuando elijas tu Connections.csv, aquí verás a quién conoces en cada empresa.', steps))
        elif age > referrals.CSV_MAX_AGE_DAYS:
            out.append(f'<p class=warn>Tu exportación de conexiones tiene {age} días; '
                       'vuelve a exportarla para que el mapa refleje cambios de empleo.</p>')
        if not entries and age is not None:
            out.append(empty_html('/contactos', 'Aún sin coincidencias',
                                  'Cuando una vacante pase tu puntaje mínimo en una empresa donde conoces a alguien, aparecerá aquí.'))
        n = paging.limit(h.q)
        total = len(entries)
        for i, entry in enumerate(entries[:n]):
            out.append(paging.marker(i))
            roles = []
            ask_lines = []
            pending = None
            for role in entry["roles"]:
                k = urllib.parse.quote(role["key"], safe="")
                score = f' · {e(role["score"])}' if role.get("score") is not None else ""
                roles.append(f'<a href="/vacante?k={k}">{e(role["title"])}</a>{score}')
                for ask in role["asks"]:
                    when = ask.get("confirmed_on") if ask["state"] == "confirmed" else ask.get("sent_on")
                    ask_lines.append(f'{e(role["title"])}: {e(_ASK_ES.get(ask["state"], ask["state"]))}'
                                     + (f' · {e(ui_text.date(when))}' if when else ''))
                if pending is None and not role["asks"] and entry["suggested"]:
                    pending = role
            contacts = "".join(_contact_line(c) for c in entry["contacts"])
            suggested = entry["suggested"]
            ask_block = (f'<p class=hint>{"<br>".join(ask_lines)}</p>' if ask_lines else "")
            ask_btn = (f'<p><a class=btn href="/mensaje?k={urllib.parse.quote(pending["key"], safe="")}'
                       '&amp;tipo=referral">Pedir intro</a></p>' if pending else "")
            suggestion = (f'<p>Podrías pedir apoyo a <b>{e(suggested["name"])}</b>: su puesto orienta la '
                          'sugerencia; no confirma que lleve esta vacante.</p>' if suggested else "")
            out.append(f'<div class=box><h3>{e(entry["company"])}</h3>'
                       f'<p>{" · ".join(roles)}</p>'
                       f'<p><b>{e(referrals.next_step(entry, today))}</b></p>'
                       f'{suggestion}{ask_btn}'
                       f'{f"<ul>{contacts}</ul>" if contacts else "<p class=hint>Sin contactos conocidos aquí.</p>"}'
                       f'{ask_block}</div>')
        out.append(paging.footer('/contactos', {}, min(n, total), total, n))
        h.page('/contactos', 'Contactos', ''.join(out))
