#!/usr/bin/env python3
"""daily_notice.py — the one daily notice: a single line about today, at most once a day.

«Va bien · 2 decisiones · 1 respuesta · Entrevista: Kiln» — health first
(stuck roles), then today's decision count, replies detected by the mail
reader (item 13's data/mail_events.json; absent file = no replies), open
interviews, and the interviews and deadlines the mail named for the coming
week («Kiln: entrevista el jue 3 dic, 10:00»). Never on Saturday or Sunday. Sent as a macOS notification by the
scheduled daily run (through the window program, so it carries Hunter's name and icon and opens Decidir;
the AppleScript notice is the fallback), and as a push to each paired iPhone that allowed notices (tooling/apns.py;
the push never holds the sentence).

  python3 tooling/daily_notice.py summary        # print today's line
  python3 tooling/daily_notice.py send [--force] # notify once per day (weekdays)
"""
import contextlib
import datetime
import json
import os
import sqlite3
import subprocess
import sys

try:
    import apns
    import discover
    import mail_replies
    import pipeline_db as db
    import state_file
    import ui_text
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import apns, discover, mail_replies
    from tooling import pipeline_db as db
    from tooling import state_file, ui_text, workflow

STATE_PATH = os.environ.get("DAILY_NOTICE_STATE") or os.path.join(discover.ROOT, "data", "daily_notice.json")
EVENTS_PATH = os.environ.get("MAIL_EVENTS") or os.path.join(discover.ROOT, "data", "mail_events.json")
TITLE = "Hunter"

_APPLESCRIPT = """on run argv
  display notification (item 1 of argv) with title (item 2 of argv)
end run
"""


def mail_events(path=None):
    """Recent mail states recorded by tooling/mail_replies.py; [] when there are none."""
    try:
        with open(path or EVENTS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return [e for e in (data if isinstance(data, list) else []) if isinstance(e, dict)]
    except (OSError, ValueError):
        return []


def summary(today=None, events_path=None):
    """The one line. Read-only; '' when there is no pipeline yet."""
    today = workflow.date(today) or datetime.date.today()
    if not os.path.isfile(db.DB):
        return ""
    hist = workflow.history()
    con = sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in con.execute("SELECT * FROM opportunities")]
    finally:
        con.close()
    open_rows = [r for r in rows if (r.get("status") or "") not in workflow.CLOSED]
    stuck = sum(1 for r in open_rows if r.get("status") and workflow.clock(r, hist, today)["state"] == "stuck")
    pending = sum(1 for r in rows if not (r.get("status") or "")
                  and (r.get("rec") or "").split(" ")[0] in ("APPLY", "CONSIDER"))
    since = (today - datetime.timedelta(days=1)).isoformat()
    recent = [e for e in mail_events(events_path) if str(e.get("at", ""))[:10] >= since]
    replies = sum(1 for e in recent if e.get("kind") == "reply")
    invites = [e for e in recent if e.get("kind") == "invite"]
    interviews = [r for r in open_rows if r.get("status") in ("Phone Screen", "Technical", "Onsite")]

    parts = [f"{stuck} se atoraron" if stuck else "Va bien"]
    parts.append(f"{pending} decisión" if pending == 1 else f"{pending} decisiones")
    if replies:
        parts.append(f"{replies} respondió" if replies == 1 else f"{replies} respondieron")
    for e in invites:
        parts.append(f"invitación de {e.get('company') or 'tu embudo'}")
    if interviews:
        parts.append("Entrevista: " + ", ".join(r.get("company") or "?" for r in interviews[:2]))
    week = (today + datetime.timedelta(days=7)).isoformat()
    soon = [e for e in mail_replies.upcoming(today, events_path or EVENTS_PATH) if e["date"] <= week]
    parts += [f"{e['company'] or 'tu embudo'}: {ui_text.mail_date(e)}" for e in soon[:2]]
    return " · ".join(parts)


def _from_window(text, runner):
    """Posts the notice through Hunter's window program (`busqueda --aviso`): Hunter's name and icon, and a tap
    opens Decidir. False when that program is not known (it came from the launcher: BUSQUEDA_VENTANA) or fails."""
    program = os.environ.get("BUSQUEDA_VENTANA")
    if not program or not os.access(program, os.X_OK):
        return False
    try:
        return runner([program, "--aviso", text], capture_output=True, text=True, check=False,
                      timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _notify(text, runner=None):
    runner = runner or subprocess.run
    if _from_window(text, runner):
        return True
    return runner(["osascript", "-", text, TITLE], input=_APPLESCRIPT,
                  capture_output=True, text=True, check=False).returncode == 0


def today_sentence(today=None, state_path=None):
    """The sentence of today's notice and when it was made, from what `send` recorded; None until it went out today.
    `hecha` is None for a notice recorded before the time was kept."""
    today = workflow.date(today) or datetime.date.today()
    try:
        with open(state_path or STATE_PATH, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(state, dict) or state.get("last_sent") != today.isoformat() or not state.get("last_text"):
        return None
    return {"frase": state["last_text"], "hecha": state.get("last_at")}


def send(today=None, *, runner=None, push_runner=None, state_path=None, events_path=None, force=False, out=sys.stdout,
         now=None, lock=None):
    """At most one notice a day, never on weekends. -> True when a notice went out, on this Mac or on a paired iPhone.
    `lock` (the daily step's own) covers the reads and the state writes; the notice and the push go out without it.

    An unreadable state file raises `state_file.Unreadable` before anything is shown: without it Hunter cannot
    tell whether today's notice already went out, and the file is never replaced. A corrupt one is set aside."""
    today = workflow.date(today) or datetime.date.today()
    state_path = state_path or STATE_PATH
    lock = lock or contextlib.nullcontext()
    with lock:
        state = state_file.read_for_write(state_path, {})
        if not force:
            if today.weekday() >= 5:
                print("aviso: fin de semana, no se avisa", file=out)
                return False
            if state.get("last_sent") == today.isoformat():
                print("aviso: el de hoy ya salió", file=out)
                return False
        text = summary(today, events_path)
        devices = apns.targets() if text else []
    if not text:
        print("aviso: sin pipeline todavía", file=out)
        return False
    shown = _notify(text, runner=runner)
    if not shown and not devices:
        print(f"aviso: no pude mostrar la notificación: {text}", file=out)
        return False
    # The sentence is recorded before the push leaves: the phone's extension asks for it the moment it arrives.
    with lock:
        state_file.write(state_path, json.dumps({**state, "last_sent": today.isoformat(),
                                                 "last_text": text,
                                                 "last_at": (now or datetime.datetime.now().astimezone()).isoformat(timespec="seconds")},
                                                ensure_ascii=False, indent=2))
    if devices:
        took, reasons = apns.send_to(devices, runner=push_runner, lock=lock)
        if took == 0:
            print(f"aviso: Apple no aceptó el aviso al iPhone ({', '.join(reasons) or 'sin respuesta'})", file=out)
            if not shown:
                with lock:
                    state_file.write(state_path, json.dumps(state, ensure_ascii=False, indent=2))
                return False
    print(f"aviso: {text}", file=out)
    return True


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="daily_notice.py", description="El aviso diario (uno al día, entre semana).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("summary", help="print today's line")
    s = sub.add_parser("send", help="send today's macOS notification (once per weekday)")
    s.add_argument("--force", action="store_true", help="send even if today's already went out / it's a weekend")
    a = ap.parse_args(argv)
    if a.cmd == "summary":
        print(summary())
        return 0
    try:
        send(force=a.force, lock=db.lock())  # beside the app: it waits only for the reads and the state writes
    except state_file.Unreadable as exc:
        print(f"aviso: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
