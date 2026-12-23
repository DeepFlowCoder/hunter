"""Referral map per company: who you know, whom to ask, and how each ask ended.

Contact names live only in memory (Connections.csv plus an optional manual
list in data/contactos.yaml). Every stored ask carries a one-way fingerprint
of name + company, so the map can say "you already asked N days ago" or "they
referred you before" without persisting a single name (outreach.py:1-4,
docs/app.md).
"""
import datetime as dt
import hashlib
import os

try:
    import linkedin_alerts
    import linkedin_connections
    import outreach
    import pipeline_db as db
    import ui_text
except ImportError:  # pragma: no cover
    from tooling import linkedin_alerts, linkedin_connections, outreach, pipeline_db as db, ui_text

MANUAL_PATH = os.environ.get("CONTACTOS_PATH") or os.path.join(db.ROOT, "data", "contactos.yaml")
CSV_MAX_AGE_DAYS = 90
# The screen's groups, in the order the person works through them.
GROUPS = (("pide", "Pide una intro"), ("espera", "Esperando respuesta"), ("confirmada", "Referencia confirmada"),
          ("sin", "Sin contactos"))


def _day(value):
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def fingerprint(name, company):
    """Irreversible, stable id for one person at one company; never a name."""
    base = "\x00".join((" ".join(linkedin_alerts.discover._fold(name or "").split()),
                        linkedin_alerts.norm_company(company or "")))
    return hashlib.sha256(base.encode("utf-8")).hexdigest()[:24]


def load_manual(path=None):
    """Optional data/contactos.yaml: people worth asking who are not in the CSV.

    Each entry needs name and company; position is optional. Invalid entries
    are skipped rather than breaking the map.
    """
    path = path or MANUAL_PATH
    if not os.path.isfile(path):
        return []
    import yaml
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    entries = data if isinstance(data, list) else (data or {}).get("contactos") if isinstance(data, dict) else []
    contacts = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        name, company = str(entry.get("name") or "").strip(), str(entry.get("company") or "").strip()
        if name and company:
            contacts.append({"name": name, "company": company,
                             "position": str(entry.get("position") or "").strip(), "manual": True})
    return contacts


def csv_age_days(path=None, today=None):
    """Days since the Connections.csv snapshot; None when there is no export."""
    try:
        mtime = dt.date.fromtimestamp(os.path.getmtime(path or linkedin_connections.CONNECTIONS_PATH))
    except OSError:
        return None
    return max(0, ((_day(today) or dt.date.today()) - mtime).days)


def _fp_history(records):
    """fingerprint -> {asks: [dates], confirmed: bool}, across every vacancy."""
    hist = {}
    for r in records:
        fp = r.get("contact_fp")
        if r.get("kind") != "referral" or not fp:
            continue
        h = hist.setdefault(fp, {"asks": [], "confirmed": False})
        day = _day(r.get("sent_on"))
        if day:
            h["asks"].append(day)
        h["confirmed"] = h["confirmed"] or r.get("state") == "confirmed"
    return hist


def company_map(rows, connections, records, manual=(), today=None):
    """One entry per company for the given pipeline rows, best first.

    rows: dicts with key/company/title/status/score, already in priority
    order. Contacts are the CSV snapshot ranked by Connections.for_role plus
    manual entries, deduplicated by fingerprint; each carries the memory
    hints "asked_days_ago" and "referred_before" derived from fingerprints.
    """
    today = _day(today) or dt.date.today()
    by_key, reminded = {}, {}
    for r in records:
        if r.get("kind") == "referral":
            by_key.setdefault(r["key"], []).append(r)
        elif r.get("kind") == "referral_followup":
            reminded[r["key"]] = r.get("sent_on")
    manual_by_company = {}
    for c in manual:
        manual_by_company.setdefault(linkedin_alerts.norm_company(c["company"]), []).append(c)
    fps = _fp_history(records)
    companies = {}
    for row in rows:
        norm = linkedin_alerts.norm_company(row.get("company") or "")
        if not norm:
            continue
        entry = companies.setdefault(norm, {"company": row.get("company") or "", "roles": []})
        entry["roles"].append({"key": row["key"], "title": row.get("title") or "",
                               "status": row.get("status") or "", "score": row.get("score"),
                               "asks": by_key.get(row["key"], []), "reminded": reminded.get(row["key"])})
    out = []
    for norm, entry in companies.items():
        title = entry["roles"][0]["title"] if entry["roles"] else ""
        seen, contacts = set(), []
        for c in [*connections.for_role(entry["company"], title), *manual_by_company.get(norm, [])]:
            fp = fingerprint(c["name"], entry["company"])
            if fp in seen:
                continue
            seen.add(fp)
            h = fps.get(fp) or {}
            asks = sorted(h.get("asks") or [])
            contacts.append({"name": c["name"], "company": c["company"],
                             "position": c.get("position") or "", "manual": bool(c.get("manual")),
                             "fp": fp,
                             "asked_days_ago": (today - asks[-1]).days if asks else None,
                             "referred_before": bool(h.get("confirmed"))})
        out.append({**entry, "contacts": contacts, "suggested": contacts[0] if contacts else None})
    return sorted(out, key=lambda e: (-max((r["score"] or 0) for r in e["roles"]), e["company"].casefold()))


def group(entry):
    """Which group of the screen a company belongs to: a confirmed ask first, then one waiting, then who to ask."""
    asks = [a for role in entry["roles"] for a in role["asks"]]
    if any(a["state"] == "confirmed" for a in asks):
        return "confirmada"
    if any(a["state"] == "sent" for a in asks):
        return "espera"
    return "pide" if entry["suggested"] else "sin"


def _waiting_asks(entry):
    """[(day sent, day reminded or None)] of the asks still waiting for an answer, oldest first."""
    return sorted((d, role.get("reminded") or None) for role in entry["roles"] for a in role["asks"]
                  if a["state"] == "sent" and (d := _day(a["sent_on"])))


def _lead(entry):
    """The ask the line speaks of, as the role's page counts it: the oldest not yet reminded, whose reminder falls due
    first; with every one reminded, the latest. None when none is waiting."""
    asks = _waiting_asks(entry)
    return next((x for x in asks if not x[1]), asks[-1] if asks else None)


def sent_on(entry):
    """The day the leading ask was sent, or None."""
    lead = _lead(entry)
    return lead[0] if lead else None


def remind_on(entry):
    """The day the leading ask's reminder falls due (`outreach.answer_by`, the rule the role's page uses), or None
    when none waits or it was already reminded."""
    lead = _lead(entry)
    return outreach.answer_by(lead[0]) if lead and not lead[1] else None


def reminded_on(entry):
    """The day the leading ask was reminded, or None."""
    lead = _lead(entry)
    return _day(lead[1]) if lead else None


def next_step(entry, today=None):
    """One plain next move for the company; no counters, no quotas."""
    asks = [a for role in entry["roles"] for a in role["asks"]]
    if any(a["state"] == "confirmed" for a in asks):
        return "Referencia confirmada: puedes postular con tu razón de una línea."
    waiting = []
    for role in entry["roles"]:
        for a in role["asks"]:
            day = _day(a["sent_on"])
            if a["state"] == "sent" and day:
                waiting.append((day, role.get("reminded") or ""))
    if waiting:
        return _waiting(sorted(waiting), _day(today) or dt.date.today())
    if entry["suggested"]:
        return f"Pide la intro a {entry['suggested']['name']}."
    return "Sin contactos en tu exportación para esta empresa."


def _waiting(asks, today):
    """The line for asks still unanswered, given as (day sent, day reminded or "") oldest first.

    The oldest ask not yet reminded leads, since its reminder falls due first; with every one reminded, the latest.
    Its due day comes from the rule the role's own page uses (outreach.answer_by)."""
    open_ = [day for day, reminded in asks if not reminded]
    if not open_:
        day, reminded = asks[-1]
        return f"Petición enviada el {ui_text.date(day)} y recordada el {ui_text.date(reminded)}."
    sent, due = f"Petición enviada el {ui_text.date(open_[0])}.", outreach.answer_by(open_[0])
    if due > today:
        return f"{sent} Si no responde, toca recordársela el {ui_text.date(due)}."
    if due == today:
        return f"{sent} Si no ha respondido, hoy toca recordársela."
    return f"{sent} Si no ha respondido, ya toca recordársela: el plazo venció el {ui_text.date(due)}."
