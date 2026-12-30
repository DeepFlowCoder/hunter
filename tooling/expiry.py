"""When a role's posting expires: how long it has been up, and whether its own site still publishes it.

Time. A role's age counts from the day its source says the posting went up (`discovered.posted_at`), else from the
day Hunter found it (`date_added`). From LIKELY_DAYS on, unless its site said in the last RECENT_DAYS that it still
lists it, its cards say it may be closed (`status`).

Site. `run` (the daily command and «Buscar ahora», after discovery) asks once a day, for each role that waits for a
decision or is being prepared, the place it was published:
- Greenhouse and Lever: the posting's own address in their public job-board API, which answers 404 once it is gone;
- Ashby: the board's public list, read once per board and run, which stops listing it;
- any other web page (a company's own site, a link the person sent): the page answers 404 or 410, or its schema.org
  JobPosting gives a `validThrough` day already past.
Get on Board is left to discovery's complete daily read (`getonboard.retire`), linkedin.com is never requested, and a
role with no address is measured by time alone. A role found today is not asked: its site just showed it. Anything
else (no network, a 5xx, a page that does not say) reads "unknown" and changes nothing, and a host that failed is not
asked again in the same run.

A role waiting for a decision whose site says it is gone closes itself as «Caducada» (status Expired) with a line in
its folder's decision log, as Get on Board's do; one being prepared keeps its stage, and its case asks the person
(`decision_cards`, kind "gone"). The newest reading of each role is its row in the pipeline DB's `posting_checks`.

CLI:
  python3 -m tooling.expiry check
"""
import argparse
import contextlib
import datetime as dt
import os
import sqlite3
import sys
import time
import urllib.parse

from tooling import capture, discover, grouping, pipeline_db, ui_text, workflow

LIKELY_DAYS = 30   # a month: past it a posting has often been filled, even while its page stays up
RECENT_DAYS = 3    # how long a reading that the site still lists the role keeps the age warning away
MAX_CHECKS = 100   # roles asked per run, those being prepared first, then the longest unasked
RUN_SECONDS = 300  # no new request starts after this; the roles left wait for the next run
WATCHED = ("",) + tuple(sorted(grouping.PREPARING))  # undecided, and every stage of preparing
GONE = {404, 410}  # what a site answers once nothing is there
OP = "app-posting-gone"


def age(row, today):
    """(days the posting has been up, whether they count from its published day), or None without any date.

    A published day after today (a clock set back, a board's typo) counts from the day Hunter found it instead."""
    posted, found = workflow.date(row.get("posted_at")), workflow.date(row.get("date_added"))
    if posted and posted <= today:
        return (today - posted).days, True
    if found:
        return max(0, (today - found).days), False
    return None


def _ago(days, published):
    when = {0: "hoy", 1: "ayer"}.get(days, f"hace {days} días")
    return f"{'Publicada' if published else 'Encontrada'} {when}"


def status(row, today):
    """What a role's cards say about its posting, {"text", "warn"}, or None when there is nothing to say.

    Only a role that waits for a decision or is being prepared has one: once sent, a posting that closes is the
    process moving on. A role with no published day that Hunter found today or yesterday says nothing here; its
    «Nueva» already does. `row` carries `posted_at` and `check` (its posting_checks row) as `app_core` adds them."""
    if (row.get("status") or "") not in WATCHED:
        return None
    today = workflow.date(today) or dt.date.today()
    check = row.get("check") or {}
    if check.get("state") == "closed":
        return {"text": "Su sitio ya no la publica", "warn": True}
    measured = age(row, today)
    ago = _ago(*measured) if measured else ""
    until = workflow.date(check.get("until"))
    if check.get("state") == "open" and until and until >= today:
        closes = f"cierra el {ui_text.date(until)}"
        return {"text": f"{ago}, {closes}" if ago else closes.capitalize(), "warn": False}
    if measured is None:
        return None
    days, published = measured
    if days >= LIKELY_DAYS:
        checked = workflow.date(check.get("checked_on"))
        if check.get("state") == "open" and checked and (today - checked).days < RECENT_DAYS:
            return {"text": f"{ago}, sigue en su sitio", "warn": False}
        return {"text": f"Puede estar cerrada: {ago[0].lower()}{ago[1:]}", "warn": True}
    if not published and days <= 1:
        return None
    return {"text": ago, "warn": False}


def lever_posting_url(board, posting_id, hosted=""):
    """Lever's public address for one posting; a board published on jobs.eu.lever.co answers on the EU API host."""
    host = "api.eu.lever.co" if urllib.parse.urlsplit(hosted or "").hostname == "jobs.eu.lever.co" else "api.lever.co"
    return f"https://{host}/v0/postings/{board}/{posting_id}"


def address(row):
    """(the address to ask, how to read its answer: "posting", "board" or "page"), or None when nothing may be asked."""
    source, board, ident, url = (str(row.get(k) or "") for k in ("source", "board", "external_id", "url"))
    if source == "greenhouse" and board and ident:
        return discover.greenhouse_job_url(board, ident), "posting"
    if source == "lever" and board and ident:
        return lever_posting_url(board, ident, url), "posting"
    if source == "ashby" and board and ident:
        return discover.ashby_url(board), "board"
    if source in ("getonboard", "linkedin") or not url.lower().startswith(("https://", "http://")):
        return None
    return None if discover.is_never_fetch(url) else (url, "page")


def valid_through(html):
    """The day the page's own JobPosting says it stops being valid; None when it says none, or its postings differ."""
    days = {workflow.date(job.get("validThrough")) for job in capture.postings(html)} - {None}
    return days.pop() if len(days) == 1 else None


def _board(client, url, board, boards):
    """The ids an Ashby board lists, read once per run (`boards`), or None once the board itself is gone."""
    if url not in boards:
        try:
            boards[url] = {r.external_id for r in discover.parse_ashby(client.get_json(url), "", board)}
        except discover.FetchError as exc:
            if exc.status not in GONE:
                raise
            boards[url] = None
    return boards[url]


def read(row, client, page, boards, today):
    """-> (state, detail, until) of one role's posting: "open" when its site lists it, "closed" when the site says it
    is gone, "unknown" when the answer says neither. Raises the FetchError of a request that got no answer.

    `client` asks the job-board APIs (no redirects); `page` reads a posting page, following its redirects when it has
    capture's `page`."""
    url, how = address(row) or ("", "")
    ident = str(row.get("external_id") or "")
    try:
        if how == "posting":
            answer = client.get_json(url)
            same = isinstance(answer, dict) and str(answer.get("id")) == ident
            return ("open", "listed", "") if same else ("unknown", "answered another posting", "")
        if how == "board":
            listed = _board(client, url, str(row.get("board") or ""), boards)
            if listed is None:
                return "closed", "board gone", ""
            if not listed:  # more likely an outage than every posting gone at once
                return "unknown", "empty board", ""
            return ("open", "listed", "") if ident in listed else ("closed", "not on its board", "")
        html = page.page(url) if hasattr(page, "page") else page.get_text(url)
    except discover.FetchError as exc:
        if exc.status in GONE:
            return "closed", f"HTTP {exc.status}", ""
        raise
    until = valid_through(html)
    if until and until < today:
        return "closed", "validThrough", until.isoformat()
    return ("open", "validThrough", until.isoformat()) if until else ("unknown", "page answered", "")


def _due(today):
    """The roles to ask today: waiting for a decision or being prepared, with a place to ask, neither asked nor found
    today; those being prepared first, then the longest unasked, at most MAX_CHECKS."""
    con = pipeline_db.connect()
    try:
        con.row_factory = sqlite3.Row
        rows = [dict(r) for r in con.execute(
            f"""SELECT o.key, o.status, o.url, o.date_added, d.source, d.board, d.external_id, d.first_seen,
                       c.checked_on
                FROM opportunities o
                LEFT JOIN discovered d ON d.rowid = (SELECT MIN(rowid) FROM discovered WHERE key = o.key)
                LEFT JOIN posting_checks c ON c.key = o.key
                WHERE COALESCE(o.status, '') IN ({','.join('?' * len(WATCHED))})
                ORDER BY o.rowid""", WATCHED)]
    finally:
        con.close()
    day = today.isoformat()
    due = [r for r in rows if day not in (r["checked_on"], r["first_seen"], (r["date_added"] or "")[:10]) and address(r)]
    due.sort(key=lambda r: ((r["status"] or "") not in grouping.PREPARING, r["checked_on"] or ""))
    return due[:MAX_CHECKS]


def _save(readings, today):
    """Store the readings, then close as Expired the roles still undecided whose site says they are gone. -> those."""
    con = pipeline_db.connect()
    try:
        con.row_factory = sqlite3.Row
        con.executemany("INSERT OR REPLACE INTO posting_checks(key, checked_on, state, detail, until) VALUES(?,?,?,?,?)",
                        [(key, today.isoformat(), *reading) for key, reading in readings.items()])
        keys = [key for key, (state, _, _) in readings.items() if state == "closed"]
        gone = [dict(r) for r in con.execute(
            f"SELECT * FROM opportunities WHERE key IN ({','.join('?' * len(keys))}) AND COALESCE(status, '') = ''",
            keys)] if keys else []
        pipeline_db.commit_back(con)
        con = None
    finally:
        if con is not None:
            con.close()
    fmap = pipeline_db.load_fmap()
    for r in gone:
        folder = fmap.get(r.get("slug") or "")
        if folder:
            discover.append_decision(os.path.join(discover.OPPS_DIR, folder),
                                     f"{today.isoformat()} — Expired — su sitio ya no la publica")
    workflow.expire(gone, today, OP)
    return gone


def run(client=None, page=None, today=None, lock=None, clock=time.monotonic, log=sys.stderr):
    """Ask each due role's site, save the readings and close the undecided roles whose site says they are gone.

    The requests run outside `lock` (the app's, or pipeline_db.lock() from the command line); reading the roles and
    saving happen inside it. -> {"checked", "closed": [{company, title}], "unknown"}."""
    today = workflow.date(today) or dt.date.today()
    summary = {"checked": 0, "closed": [], "unknown": 0}
    if not os.path.isfile(pipeline_db.DB):
        return summary
    with lock or contextlib.nullcontext():
        due = _due(today)
    if not due:
        return summary
    client = client or discover.PoliteClient()
    page = page or capture.client()
    readings, boards, failed, ends = {}, {}, set(), clock() + RUN_SECONDS
    for row in due:
        host = urllib.parse.urlsplit((address(row) or ("", ""))[0]).hostname or ""
        if host in failed:
            continue
        if clock() > ends:
            break
        try:
            readings[row["key"]] = read(row, client, page, boards, today)
        except discover.FetchError as exc:
            failed.add(host)
            readings[row["key"]] = ("unknown", f"HTTP {exc.status}" if exc.status else "no answer", "")
        except (ValueError, TypeError, KeyError, AttributeError) as exc:  # a changed answer, or an address refused
            readings[row["key"]] = ("unknown", type(exc).__name__, "")
    with lock or contextlib.nullcontext():
        gone = _save(readings, today)
    summary.update(checked=len(readings), closed=[{"company": r.get("company") or "", "title": r.get("title") or ""}
                                                  for r in gone],
                   unknown=sum(state == "unknown" for state, _, _ in readings.values()))
    print(f"expiry: {summary['checked']} checked, {len(gone)} closed, {summary['unknown']} unknown", file=log)
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="expiry.py", description="Ask each open role's own site whether it still publishes it.")
    ap.add_argument("cmd", choices=["check"])
    ap.parse_args(argv)
    run(lock=pipeline_db.lock())  # beside the app: only its reads and saves wait
    return 0


if __name__ == "__main__":
    sys.exit(main())
