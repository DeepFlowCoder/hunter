"""An application receipt in the mail and the role it may belong to, decided by rules with no model.

A receipt (subject of `mail_replies._CONFIRMATION`) moves a role to Postulada only when it is linked to a role whose send
the person's own click left unconfirmed (`envio_auto.registro`, installed as `UNCONFIRMED`), that role is the company's only
one in that state, and the mail is not older than the click. It never marks the send confirmed and never counts toward
`envio_auto.unlock_progress`: the unconfirmed send is a protection, and the person's answer to «¿La enviaste?» stays theirs.
A receipt for a role with an unconfirmed send that does not meet every condition is `DOUBTFUL`: the mail is noted and the
role's case asks. One for any other role is no verdict.
"""
import datetime as dt

LINKED, DOUBTFUL = "ligado", "dudoso"
PREPARING = frozenset({"To Apply", "Ready to Apply", "Staged"})  # the stages of a role not yet sent (workflow.PREPARING)
# {role key: its entry in the send registry} of the sends the person's click left unconfirmed; `envio_auto` installs it
# (this module cannot import it without a cycle), so a process that never loaded it links nothing.
UNCONFIRMED = dict


def settle(event, roles):
    """-> LINKED, DOUBTFUL or "" for a receipt. `roles` are the company's roles ({"key", "status"}), found the way the mail
    found its company (`mail_replies._roles`, by the folded name), so «Example Co» and «Example Co.» are one company."""
    key = event.get("key")
    if not event.get("ack") or not key:
        return ""
    status = next((r["status"] for r in roles if r["key"] == key), "")
    if status not in PREPARING:
        return ""
    try:
        waiting = UNCONFIRMED()
    except Exception as exc:  # noqa: BLE001 - an unreadable registry never stops the rest of the mail from being read
        from tooling import failures
        failures.record("Acuse de recibo", exc)
        return DOUBTFUL
    if key not in waiting:
        return ""
    click = dt.datetime.fromtimestamp(waiting[key]["at"]).date()
    try:
        arrived = dt.date.fromisoformat(str(event.get("at"))[:10])
    except ValueError:
        arrived = None
    only = not any(r["key"] in waiting and r["key"] != key for r in roles)
    return LINKED if only and arrived is not None and arrived >= click else DOUBTFUL
