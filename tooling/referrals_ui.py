"""'Contactos' screen: the referral map. Read-only; sending stays with /mensaje.

Names come from the CSV snapshot or the manual list and are only rendered in
this local page; the map's memory ("ya le pediste", "te refirió antes") comes
from one-way fingerprints, never from stored names.
"""
import datetime as dt
import html
import unicodedata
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


try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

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
NOTICE = "La sugerencia sale del puesto de la persona; no confirma que lleve la vacante."


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", str(text or "")) if not unicodedata.combining(c)).casefold()


def _matches(entry, query):
    """A company is kept by its name or by any person known there (name or position)."""
    words = _fold(query).split()
    text = _fold(" ".join([entry["company"], *(f'{c["name"]} {c["position"]}' for c in entry["contacts"])]))
    return all(w in text for w in words)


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


def _vacancy(role):
    return "/vacante?k=" + urllib.parse.quote(role["key"], safe="")


def _best(entry):
    return max(entry["roles"], key=lambda r: -1 if r.get("score") is None else r["score"])


def _row(entry, today):
    """One company as one row: company, its best role, the person to ask, a state chip and the next action."""
    kind = referrals.group(entry)
    best, suggested = _best(entry), entry["suggested"]
    more = len(entry["roles"]) - 1
    role_line = " · ".join(filter(None, (None if best.get("score") is None else e(best["score"]), e(best["title"]),
                                        f"y {more} más" if more else "")))
    who = ""
    if suggested:
        who = f'{e(suggested["name"])}' + (f' · {e(suggested["position"])}' if suggested["position"] else "")
    pending = next((r for r in entry["roles"] if not r["asks"]), None) if suggested else None
    if kind == "pide":
        chip = '<span class=chip>Sin pedir</span>' if pending else '<span class="chip is-warn">No hubo referencia</span>'
        action = (f'<a class="btn t" href="/mensaje?k={urllib.parse.quote(pending["key"], safe="")}&amp;tipo=referral">Pedir intro</a>'
                  if pending else "")
    elif kind == "espera":
        sent, remind = referrals.sent_on(entry), referrals.remind_on(entry)
        chip = f'<span class="chip is-warn">Enviada el {e(ui_text.short_date(sent))}</span>'
        now = referrals._day(today) or dt.date.today()
        if remind is None:
            when = f"recordada el {ui_text.short_date(referrals.reminded_on(entry))}"
        elif remind < now:
            when = f"sin respuesta desde el {ui_text.short_date(sent)}"
        elif remind == now:
            when = "hoy toca recordárselo"
        else:
            when = f"te lo recordamos el {ui_text.short_date(remind)}"
        who += f'<br>{e(when)}'
        waiting = next(r for r in entry["roles"] if any(a["state"] == "sent" for a in r["asks"]))
        action = f'<a class=btn href="{_vacancy(waiting)}">Abrir vacante</a>'
    elif kind == "confirmada":
        chip = '<span class="chip is-ok">Confirmada</span>'
        done = next(r for r in entry["roles"] if any(a["state"] == "confirmed" for a in r["asks"]))
        action = f'<a class=btn href="{_vacancy(done)}">Abrir vacante</a>'
    else:
        chip, action = "", ""
        who = "Sin contactos conocidos aquí"
    contacts = "".join(_contact_line(c) for c in entry["contacts"])
    roles = []
    for role in entry["roles"]:
        score = f' · {e(role["score"])}' if role.get("score") is not None else ""
        asks = "".join(f'<br><span class=hint>{e(_ASK_ES.get(a["state"], a["state"]))}'
                       f'{f" · {e(ui_text.date(when))}" if (when := a.get("confirmed_on") if a["state"] == "confirmed" else a.get("sent_on")) else ""}</span>'
                       for a in role["asks"])
        roles.append(f'<li><a href="{_vacancy(role)}">{e(role["title"])}</a>{score}{asks}</li>')
    more_html = (f'<div class=cx-more><p><b>{e(referrals.next_step(entry, today))}</b></p><h3>Contactos</h3>'
                 + (f"<ul>{contacts}</ul>" if contacts else "<p class=hint>Sin contactos conocidos aquí.</p>")
                 + f'<h3>Roles</h3><ul>{"".join(roles)}</ul></div>')
    return (f'<div class=cx><details><summary><span class=cx-main><b>{e(entry["company"])}</b><span>{role_line}</span></span>'
            f'<span class=cx-who>{who}</span>{chip}</summary>{more_html}</details>'
            f'<div class=cx-act>{action}</div></div>')


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/contactos", self.show),
        ]

    def __init__(self, rows, targets_path, today):
        self.rows, self.targets_path, self.today = rows, targets_path, today

    def show(self, h):
        rows = [r for r in self.rows() if _counts(r)]
        rows.sort(key=lambda r: (-(r.get("score") or 0), (r.get("company") or "").casefold()))
        connections = linkedin_connections.load(targets_path=self.targets_path())
        today = self.today()
        entries = referrals.company_map(rows, connections, outreach.records(), referrals.load_manual(), today)
        out = [head_html('Contactos', 'Quién conoces en cada empresa, a quién pedir una referencia y en qué quedó cada petición.')]
        out.append(f'<p class=hint>{e(NOTICE)}</p>')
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
        query = (h.q.get('q') or '').strip()[:100]
        if entries:
            out.append('<form method=get action=/contactos><label for=buscar>Buscar empresa o persona</label>'
                       f'<div class=row><input id=buscar type=search name=q value="{e(query)}"><button>Buscar</button></div></form>')
        order = [key for key, _ in referrals.GROUPS]
        listed = sorted((x for x in entries if not query or _matches(x, query)), key=lambda x: order.index(referrals.group(x)))
        if query and entries and not listed:
            out.append(f'<p class=hint>Ninguna empresa ni persona coincide con «{e(query)}».</p>')
        n = paging.limit(h.q)
        total = len(listed)
        shown = listed[:n]
        for key, label in referrals.GROUPS:
            members = [(i, x) for i, x in enumerate(shown) if referrals.group(x) == key]
            if not members:
                continue
            rows_html = "".join(paging.marker(i) + _row(x, today) for i, x in members)
            if key == "sin":
                out.append(f'<details class=more><summary>{e(label)} · {len(members)}</summary>{rows_html}</details>')
            else:
                out.append(f'<h2 class=groupline>{e(label)} · {len(members)}</h2>{rows_html}')
        out.append(paging.footer('/contactos', {'q': query} if query else {}, min(n, total), total, n))
        h.page('/contactos', 'Contactos', ''.join(out))
