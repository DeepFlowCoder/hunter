#!/usr/bin/env python3
"""
linkedin_alerts.py — LinkedIn as a discovery source, from the job-alert emails
LinkedIn already sends you. Nothing here ever requests a linkedin.com URL.

Why email and not the site: LinkedIn's robots.txt and User Agreement forbid
automated access, and every "View job" link in an alert carries one-click login
tokens (otpToken, midToken, midSig...). Following one would be a logged-in
visit made by a script. So:

  - input is an alert email: a .eml file, the raw message pasted from Gmail's
    "Show original", or its plain-text body (tooling/gmail_alerts.py feeds the
    same parser straight from the Gmail API);
  - each job keeps only its numeric id and the canonical, token-free URL
    https://www.linkedin.com/jobs/view/<id>/ (the tokenized link is never
    stored, printed or requested);
  - the full JD comes from the company's known or newly discovered official
    ATS board when the same title is posted there; otherwise the role is written
    WITHOUT a JD.md, so triage lists it as "needs JD" and you paste it in the app.

`resolve` retries that JD resolution for roles already sitting in "needs JD"
(the company became a target later, its board was down, or the posting went up
after the alert arrived): same conservative match as at ingest, never a guess.
It first re-reads roles saved while an alert's header line was still taken for
the title (`repair_misread`).

Cards become Role(source="linkedin", board="alert", external_id=<job id>) and go
through discover.ingest, so the usual dedup applies: a job the ATS discovery
already brought in is dropped as a duplicate (same URL or company+title).

Filters: the `linkedin:` mapping in data/targets.yaml (title_include,
title_exclude, location_include), falling back to its `defaults:`.

CLI:
  python3 tooling/linkedin_alerts.py parse FILE...            # show the cards, write nothing
  python3 tooling/linkedin_alerts.py run [FILE...] [--stdin] [--inbox DIR]
                                     [--targets PATH] [--dry-run] [--json]
  python3 tooling/linkedin_alerts.py resolve [--targets PATH] [--dry-run] [--json]
"""
import os
import re
import sys
import json
import email
import email.policy
import argparse
import datetime
import contextlib

try:
    import board_discovery
    import discover
    import pipeline_db
    import state_file
    import yaml_cache
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import board_discovery
    from tooling import discover
    from tooling import pipeline_db
    from tooling import state_file
    from tooling import yaml_cache

INBOX_DIR = os.environ.get("LINKEDIN_INBOX") or os.path.join(discover.ROOT, "data", "linkedin", "inbox")
SENDER = "jobalerts-noreply@linkedin.com"
SOURCE, BOARD = "linkedin", "alert"

_SEPARATOR = re.compile(r"^\s*-{3,}\s*$")
_VIEW_JOB = re.compile(r"^\s*View job:\s*(\S+)", re.I)
_JOB_ID = (re.compile(r"/jobs/view/(?:[^/?#]*-)?(\d{6,})(?:[/?#]|$)"),
           re.compile(r"[?&]currentJobId=(\d{6,})"),
           re.compile(r"jobid_(\d{6,})", re.I))
_ALERT = re.compile(r"(?i)\b(?:your latest updates for|your job alert for)\b:?\s*(.+)")
_ALERT_HEAD = re.compile(r"(?i)^(?:[^,]{1,80},\s+)?your (?:latest updates|job alert)\b")
_WORKPLACE = re.compile(r"\s*\((remote|hybrid|on-?site)\)\s*$", re.I)
_SIGNAL = re.compile(r"(?i)^\d+\s+(?:company|school)\s+alumn|^\d+\s+connections?\b")
_HEADER = re.compile(r"^(?:Delivered-To|Received|Return-Path|From|MIME-Version|Message-ID|Date|Subject|To):", re.M)


# ---------- parse ----------
def canonical_url(job_id):
    return f"https://www.linkedin.com/jobs/view/{job_id}/"


def job_id_from_url(url):
    """The numeric job id, from the path or the tracking parameters. None if absent."""
    for rx in _JOB_ID:
        m = rx.search(url or "")
        if m:
            return m.group(1)
    return None


def body_text(raw):
    """Plain-text body of an alert. `raw` is a .eml (bytes or str) or already a body.

    Only the text/plain part is read: that is where LinkedIn puts one
    "View job:" line per card. A message without one yields "".
    """
    if isinstance(raw, bytes):
        msg = email.message_from_bytes(raw, policy=email.policy.default)
    elif _HEADER.search(raw[:4000]) and re.search(r"\n\s*\n", raw):
        msg = email.message_from_string(raw, policy=email.policy.default)
    else:
        return raw
    part = msg.get_body(preferencelist=("plain",))
    if part is None:
        return ""
    return part.get_content()


def card_from_lines(job_id, info, alert):
    """One card from the lines a block shows above its "View job:" line, or None without a title and company.

    Leading alert/update header lines ("Your job alert ...", "<Name>, your latest updates ...") are dropped
    before the title is read, so they are never taken for the vacancy itself.
    """
    while info and _ALERT_HEAD.match(info[0]):
        info = info[1:]
    if len(info) < 2:
        return None
    title, company = info[0], info[1]
    location = info[2] if len(info) > 2 else ""
    workplace = ""
    wm = _WORKPLACE.search(location)
    if wm:
        workplace = discover._workplace(wm.group(1))
        location = location[:wm.start()].strip()
    badges = info[3:]
    return {"job_id": job_id, "url": canonical_url(job_id), "title": title,
            "company": company, "location": location, "workplace": workplace,
            "badges": badges, "signals": [b for b in badges if _SIGNAL.match(b)],
            "alert": alert}


def parse_text(text):
    """Alert body -> (cards, skipped). Pure: no I/O, no network.

    Cards are dicts: job_id, url (canonical, token-free), title, company,
    location, workplace, badges (as shown), signals (alumni/connections
    badges only), alert (the alert's name), read by `card_from_lines`.
    `skipped` counts blocks that had a "View job:" line but no job id or no
    title/company: they are dropped rather than guessed at. Blocks without a
    "View job:" line (header, footer, "See all jobs") are not jobs and are ignored.
    """
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    m = _ALERT.search(text)
    alert = m.group(1).strip() if m else ""
    blocks, cur = [], []
    for line in text.split("\n"):
        if _SEPARATOR.match(line):
            blocks.append(cur)
            cur = []
        else:
            cur.append(line)
    blocks.append(cur)
    cards, skipped, seen = [], 0, set()
    for block in blocks:
        lines = [ln.strip() for ln in block if ln.strip()]
        view = next((i for i, ln in enumerate(lines) if _VIEW_JOB.match(ln)), None)
        if view is None:
            continue
        job_id = job_id_from_url(_VIEW_JOB.match(lines[view]).group(1))
        card = card_from_lines(job_id, lines[:view], alert) if job_id else None
        if card is None:
            skipped += 1
            continue
        if job_id in seen:
            continue
        seen.add(job_id)
        cards.append(card)
    return cards, skipped


def parse(raw):
    """.eml bytes/str, pasted raw message or plain body -> (cards, skipped)."""
    return parse_text(body_text(raw))


# ---------- company -> target ----------
_LEGAL = re.compile(r"\b(?:inc|incorporated|llc|ltd|limited|corp|corporation|co|company|gmbh|plc|ag|bv|sas"
                    r"|s\.?\s?a\.?(?:\s?[bp]\.?(?:\s?i\.?)?)?(?:\s?de\s?c\.?\s?v\.?)?|s\.?\s?l\.?|s\.?\s?de\s?r\.?\s?l\.?)\.?$")


def norm_company(name):
    """Fold accents/case, '&' -> 'and', drop trailing legal forms ("S.A. de C.V.", "Inc.")."""
    s = discover._fold(name or "").replace("&", " and ")
    s = re.sub(r"[,]", " ", s).strip()
    prev = None
    while prev != s:
        prev = s
        s = _LEGAL.sub("", s).strip(" .,")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def read_config(path=None):
    """(entries, linkedin) from the targets file, tolerating its absence.

    entries: [{company, aliases}] for EVERY entry (also own-site ones without an
    adapter, so their aliases still canonicalize the company for dedup).
    linkedin: the filters for alert cards (`linkedin:` block, else `defaults:`).
    """
    path = path or discover.TARGETS_PATH
    if not os.path.isfile(path):
        return [], {}
    data = yaml_cache.safe_load_file(path)
    linkedin = {}
    if isinstance(data, dict):
        linkedin = data.get("linkedin") or data.get("defaults") or {}
        data = data.get("targets")
    entries = []
    for e in data if isinstance(data, list) else []:
        if isinstance(e, dict) and str(e.get("company") or "").strip():
            entries.append({"company": str(e["company"]).strip(),
                            "aliases": discover._as_list(e.get("aliases"))})
    filters = {k: discover._as_list((linkedin if isinstance(linkedin, dict) else {}).get(k))
               for k in ("title_include", "title_exclude", "location_include")}
    return entries, filters


def match_company(name, entries):
    """The target display name a LinkedIn company refers to, or None."""
    n = norm_company(name)
    if not n:
        return None
    for e in entries:
        if n in {norm_company(x) for x in [e["company"]] + e["aliases"]}:
            return e["company"]
    return None


# ---------- resolve the JD from an official board ----------
def _same_place(a, b):
    """Do two location strings share a word (city/country)? Empty never matches."""
    words = lambda s: set(re.findall(r"[a-z]{3,}", discover._fold(s or ""))) - {"remote", "hybrid", "site"}
    return bool(words(a) & words(b))


def find_posting(card, roles):
    """The single board posting with this card's title, or None (never a guess).

    Several postings with the same normalized title are narrowed by location;
    if more than one is still left, the card stays "needs JD".
    """
    title = discover.norm_title(card["title"])
    hits = [r for r in roles if discover.norm_title(r.title) == title and r.description]
    if len(hits) > 1:
        hits = [r for r in hits if _same_place(r.location, card["location"])]
    return hits[0] if len(hits) == 1 else None


class Resolver:
    """Known boards first, otherwise verified discovery; once per company/run."""

    def __init__(self, targets, client, *, today=None, dry_run=False):
        self.targets = {t["company"]: t for t in targets}
        self.client = client
        self.boards, self.failed = {}, []
        self.discovery = board_discovery.BoardDiscovery(
            client, norm_company, today=today, write_cache=not dry_run)
        self.discovery.failed = self.failed

    def roles_for(self, company):
        t = self.targets.get(company)
        if t is None:
            return self.discovery.roles_for(company)
        if company not in self.boards:
            try:
                self.boards[company] = discover.fetch_target(self.client, t)
            except discover.FetchError as e:
                self.boards[company] = None
                self.failed.append({"company": company, "ats": t["ats"], "board": t["board"],
                                    "error": e.reason})
        return self.boards[company]


def card_role(card, company, posting=None):
    """A Role(source="linkedin") for a card, with the board's JD when resolved."""
    li = {"job_id": card["job_id"], "url": card["url"], "alert": card["alert"],
          "company_as_posted": card["company"], "title_as_posted": card["title"],
          "location_as_posted": card["location"], "badges": card["badges"],
          "signals": card["signals"]}
    if posting is not None:
        li["resolved_from"] = f"{posting.source} board {posting.board}, id {posting.external_id}"
        return discover.Role(SOURCE, company, BOARD, card["job_id"], posting.title,
                             location=posting.location, remote=posting.remote,
                             workplace=posting.workplace, comp=posting.comp,
                             url=posting.url or card["url"], posted_at=posting.posted_at,
                             description=posting.description, meta={"linkedin": li})
    return discover.Role(SOURCE, company, BOARD, card["job_id"], card["title"],
                         location=card["location"],
                         remote=True if card["workplace"] == "remote" else None,
                         workplace=card["workplace"], url=card["url"],
                         meta={"linkedin": li, "needs_jd": True})


def roles_from_cards(cards, *, targets_path=None, client=None, known=None, today=None, dry_run=False):
    """Filter, canonicalize and resolve cards. -> (roles, stats).

    Only the private board cache can be written here (unless dry_run).

    Cards the pipeline already knows are dropped BEFORE any board is fetched,
    so a job repeated across daily alerts costs no request.
    """
    entries, filters = read_config(targets_path)
    try:
        targets, _ = discover.load_targets(targets_path) if entries else ([], [])
    except SystemExit:
        targets = []
    target = {"title_include": filters.get("title_include") or [],
              "title_exclude": filters.get("title_exclude") or [],
              "location_include": filters.get("location_include") or []}
    resolver = Resolver(targets, client or discover.PoliteClient(), today=today, dry_run=dry_run)
    known = known if known is not None else discover.Known.load()
    roles, stats = [], {"cards": len(cards), "filtered": 0, "known": 0,
                        "resolved": 0, "needs_jd": 0}
    for card in cards:
        company = match_company(card["company"], entries) or card["company"]
        probe = card_role(card, company)
        if not discover.keep_role(probe, target):
            stats["filtered"] += 1
            continue
        if known.reason(probe):
            stats["known"] += 1
            continue
        board_roles = resolver.roles_for(company)
        posting = find_posting(card, board_roles) if board_roles else None
        role = card_role(card, company, posting)
        stats["resolved" if posting else "needs_jd"] += 1
        roles.append(role)
    stats["board_failed"] = resolver.failed
    return roles, stats


# ---------- re-read roles saved while an alert header was taken for the title ----------
_REREAD = "company, title and location re-read from the LinkedIn alert"


def _stored_lines(li):
    """The lines of a card, in the order linkedin.json keeps them; None when one is not text."""
    badges = li.get("badges") or []
    lines = [li.get("title_as_posted"), li.get("company_as_posted"), li.get("location_as_posted"),
             *(badges if isinstance(badges, list) else [None])]
    if not all(x is None or isinstance(x, str) for x in lines):
        return None
    return [x.strip() for x in lines if x and x.strip()]


def _read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _retitle(path, swap, *, above=None):
    """Replace whole generated lines of a role file, only above its first `above` line when given."""
    text = _read_text(path)
    if text is None:
        return
    head, sep, rest = text.partition(above) if above else (text, "", "")
    new = "\n".join(swap.get(ln, ln) for ln in head.split("\n")) + sep + rest
    if new != text:
        state_file.write(path, new)


def repair_misread(*, targets_path=None, today=None, dry_run=False, lock=None):
    """Re-read LinkedIn roles saved before alert header lines were dropped. -> [{key, company, title}].

    Such a role's saved title is a header line ("<Name>, your latest updates for: ...") and every line of its
    card sits in linkedin.json one field off: the header as the title, its real title as the company, its
    company as the location and its location as the first badge. `card_from_lines` reads them again as
    the alert showed them. Only what the alert said changes: company, title, location and workplace in the
    pipeline, linkedin.json, and the generated headings of README.md and JD.md (a pasted posting stays as it
    is). Key, slug (the row's link to its folder), status, score and documents stay, and the decision log
    says what was re-read.

    The files are saved before the pipeline: the saved title stays a header line until the very end,
    so a run cut short is finished by the next one. Local reads and writes only, all under `lock`.
    """
    today = today or datetime.date.today().isoformat()
    lock = lock or contextlib.nullcontext()
    entries, _ = read_config(targets_path)
    repaired = []
    with lock:
        con = pipeline_db.connect()
        try:
            rows = con.execute("""SELECT o.key, o.slug, o.company, o.title, o.location, o.type
                                  FROM opportunities o
                                  WHERE EXISTS(SELECT 1 FROM discovered d WHERE d.key=o.key AND d.source=?)""",
                               (SOURCE,)).fetchall()
            rows = [r for r in rows if _ALERT_HEAD.match(r[3] or "")]
            fmap = pipeline_db.load_fmap() if rows else {}
            for key, slug, company, title, location, workplace in rows:
                folder = fmap.get(slug or "", "")
                base = os.path.join(discover.OPPS_DIR, folder) if folder else ""
                meta_path = os.path.join(base, "linkedin.json")
                try:
                    li = state_file.read(meta_path, {}) if base else {}
                except state_file.Unreadable:
                    continue
                lines = _stored_lines(li)
                card = card_from_lines(li.get("job_id") or "", lines, li.get("alert") or "") if lines else None
                if card is None:
                    continue
                fixed = {"company": match_company(card["company"], entries) or card["company"],
                         "title": card["title"], "location": card["location"],
                         "workplace": card["workplace"] or workplace or ""}
                repaired.append({"key": key, "company": fixed["company"], "title": fixed["title"]})
                if dry_run:
                    continue
                state_file.write(meta_path, json.dumps(
                    {**li, "title_as_posted": card["title"], "company_as_posted": card["company"],
                     "location_as_posted": card["location"], "badges": card["badges"],
                     "signals": card["signals"]}, ensure_ascii=False, indent=2, sort_keys=True))
                readme = os.path.join(base, "README.md")
                _retitle(readme, {f"# {company} — {title}": f"# {fixed['company']} — {fixed['title']}"})
                # render_jd's heading and location lines; the posting below the rule is the person's paste
                _retitle(os.path.join(base, "JD.md"),
                         {f"# {title} — {company}": f"# {fixed['title']} — {fixed['company']}",
                          f"- **Location:** {location or 'not published'}":
                              f"- **Location:** {fixed['location'] or 'not published'}"}, above="\n---\n")
                if _REREAD not in (_read_text(readme) or _REREAD):  # once, also when an earlier run was cut short
                    discover.append_decision(base, f"{today} — {_REREAD}; its header line had been taken for the title")
                con.execute("UPDATE opportunities SET company=?, title=?, location=?, type=?, updated_at=? WHERE key=?",
                            (fixed["company"], fixed["title"], fixed["location"], fixed["workplace"],
                             datetime.datetime.now().isoformat(timespec="seconds"), key))
                con.execute("UPDATE discovered SET company=?, title=? WHERE key=? AND source=?",
                            (fixed["company"], fixed["title"], key, SOURCE))
            if repaired and not dry_run:
                pipeline_db.commit_back(con)
        finally:
            con.close()
    return repaired


# ---------- retry JD resolution for roles already in "needs JD" ----------
def _read_li_meta(folder):
    try:
        with open(os.path.join(folder, "linkedin.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _pending_rows():
    """Undispositioned rows from any source whose folder still has no JD.md."""
    con = pipeline_db.connect()
    try:
        rows = con.execute("""SELECT o.key, o.slug, o.company, o.title, o.location, o.url,
                              EXISTS(SELECT 1 FROM discovered d WHERE d.key=o.key AND d.source=?)
                              FROM opportunities o
                              WHERE (o.status IS NULL OR o.status='')
                              ORDER BY o.rowid""", (SOURCE,)).fetchall()
    finally:
        con.close()
    fmap = pipeline_db.load_fmap()
    pending = []
    for key, slug, company, title, location, url, from_linkedin in rows:
        folder = (fmap or {}).get(slug or "", "")
        base = os.path.join(discover.OPPS_DIR, folder) if folder else ""
        if not base or os.path.isfile(os.path.join(base, "JD.md")):
            continue
        li = _read_li_meta(base)
        card = {"job_id": li.get("job_id") or (job_id_from_url(url) or ""),
                "url": li.get("url") or url or "",
                "title": li.get("title_as_posted") or title or "",
                "company": li.get("company_as_posted") or company or "",
                "location": li.get("location_as_posted") or location or "",
                "alert": li.get("alert") or "",
                "badges": li.get("badges") or [], "signals": li.get("signals") or []}
        pending.append({"key": key, "company": company, "title": title, "url": url,
                        "folder": base, "card": card,
                        "from_linkedin": bool(from_linkedin or li or discover.is_never_fetch(url))})
    return pending


def _resolved_from(posting):
    return f"{posting.source} board {posting.board}, id {posting.external_id}"


def resolve_pending(*, targets_path=None, client=None, today=None, dry_run=False, lock=None):
    """Attach JDs to pending rows whose company board now has the role.

    A role lands in "needs JD" when at ingest time its company was not a target,
    the board was down, or the posting was not up yet; this pass retries those
    rows against known boards or verified public-board discovery. The match is
    the same conservative one as at ingest (company by name/alias plus title, narrowed by
    location): without exactly one confident posting the row stays "needs JD".
    Boards are fetched at most once per company, outside `lock`; the JD.md,
    linkedin.json and decision-log writes happen under it, and only for rows
    still undispositioned at write time. Scoring is left to the triage pass
    that follows in the daily flow. Roles saved with an alert header as their
    title are re-read first (`repair_misread`), so their board match uses the
    real title.
    """
    today = today or datetime.date.today().isoformat()
    lock = lock or contextlib.nullcontext()
    entries, _ = read_config(targets_path)
    try:
        targets, _ = discover.load_targets(targets_path) if entries else ([], [])
    except SystemExit:
        targets = []
    resolver = Resolver(targets, client or discover.PoliteClient(), today=today, dry_run=dry_run)
    repaired = repair_misread(targets_path=targets_path, today=today, dry_run=dry_run, lock=lock)
    with lock:
        pending = _pending_rows()
    matched = []
    for p in pending:
        company = (match_company(p["card"]["company"], entries)
                   or match_company(p["company"], entries) or p["company"] or p["card"]["company"])
        board_roles = resolver.roles_for(company)
        posting = find_posting(p["card"], board_roles) if board_roles else None
        if posting is not None:
            matched.append({**p, "target": company, "posting": posting})
    summary = {"date": today, "dry_run": dry_run, "pending": len(pending), "repaired": repaired,
               "resolved": [{"company": p["company"], "title": p["title"], "url": p["url"],
                             "resolved_from": _resolved_from(p["posting"])} for p in matched],
               "board_failed": resolver.failed}
    summary["still_needs_jd"] = len(pending) - len(summary["resolved"])
    if dry_run:
        return summary
    with lock:
        con = pipeline_db.connect()
        try:
            open_keys = {r[0] for r in con.execute(
                "SELECT key FROM opportunities WHERE (status IS NULL OR status='')")}
        finally:
            con.close()
        written = set()
        for p in matched:
            if p["key"] not in open_keys or os.path.isfile(os.path.join(p["folder"], "JD.md")):
                continue
            meta_path = os.path.join(p["folder"], "linkedin.json")
            try:  # before JD.md: a role whose alert facts cannot be read stays pending, its file untouched
                old = state_file.read_for_write(meta_path, {}) if p["from_linkedin"] else {}
            except state_file.Unreadable:
                continue
            role = (card_role(p["card"], p["target"], p["posting"])
                    if p["from_linkedin"] else p["posting"])
            state_file.write(os.path.join(p["folder"], "JD.md"), discover.render_jd(role, today))
            if p["from_linkedin"]:
                li = {**old, **role.meta["linkedin"]}
                state_file.write(meta_path, json.dumps(li, ensure_ascii=False, indent=2, sort_keys=True))
            discover.append_decision(p["folder"],
                                     f"{today} — JD resolved from {_resolved_from(p['posting'])}")
            written.add(p["key"])
        summary["resolved"] = [r for r, p in zip(summary["resolved"], matched) if p["key"] in written]
        summary["still_needs_jd"] = len(pending) - len(summary["resolved"])
    return summary


def print_resolve_summary(s, out=sys.stdout):
    tag = " (dry run: nothing written)" if s["dry_run"] else ""
    print(f"linkedin resolve {s['date']}{tag}: {s['pending']} pending, "
          f"{len(s['resolved'])} resolved from a board, {s['still_needs_jd']} still need JD", file=out)
    for r in s["repaired"]:
        print(f"  RE-READ  {r['company']} — {r['title']}  (its alert header had been read as the title)", file=out)
    for r in s["resolved"]:
        print(f"  RESOLVED {r['company']} — {r['title']}  (from {r['resolved_from']})", file=out)
    for f in s["board_failed"]:
        print(f"  FAIL {f['company']} ({f['ats']}/{f['board']}): {f['error']}", file=out)


# ---------- inputs ----------
def read_inputs(files=(), stdin=None, inbox=None):
    """Raw messages from files, stdin text and an inbox folder of *.eml / *.txt."""
    raws = []
    paths = list(files)
    if inbox and os.path.isdir(inbox):
        paths += sorted(os.path.join(inbox, f) for f in os.listdir(inbox)
                        if f.lower().endswith((".eml", ".txt")))
    for p in paths:
        with open(p, "rb") as f:
            data = f.read()
        raws.append(data if p.lower().endswith(".eml") else data.decode("utf-8", errors="replace"))
    if stdin:
        raws.append(stdin)
    return raws


def cards_from_raws(raws):
    cards, skipped, seen = [], 0, set()
    for raw in raws:
        found, bad = parse(raw)
        skipped += bad
        for c in found:
            if c["job_id"] not in seen:
                seen.add(c["job_id"])
                cards.append(c)
    return cards, skipped


def run(raws, *, targets_path=None, client=None, today=None, dry_run=False, lock=None):
    """Parse alert messages and ingest their jobs. -> summary dict.

    `lock` guards the DB reads/writes only; boards are fetched without it.
    """
    today = today or datetime.date.today().isoformat()
    lock = lock or contextlib.nullcontext()
    cards, skipped = cards_from_raws(raws)
    with lock:
        known = discover.Known.load()
    roles, stats = roles_from_cards(cards, targets_path=targets_path, client=client, known=known,
                                   today=today, dry_run=dry_run)
    with lock:
        ing = discover.ingest(roles, today=today, dry_run=dry_run)
    summary = {"date": today, "dry_run": dry_run, "messages": len(raws), "unparsed": skipped,
               **stats, "new": ing["new"],
               "dup": ing["dup_id"] + ing["dup_url"] + ing["dup_title"]}
    if not dry_run and raws:
        state_file.write(os.path.join(discover.REPORTS_DIR, f"{today}-linkedin.json"),
                         json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def print_summary(s, out=sys.stdout):
    tag = " (dry run: nothing written)" if s["dry_run"] else ""
    print(f"linkedin {s['date']}{tag}: {s['messages']} message(s), {s['cards']} job(s); "
          f"{len(s['new'])} new ({s['resolved']} with JD from a board, {s['needs_jd']} need JD), "
          f"{s['known'] + s['dup']} already known, {s['filtered']} filtered out"
          + (f", {s['unparsed']} unreadable card(s)" if s["unparsed"] else ""), file=out)
    for r in s["new"]:
        flag = "NEED JD" if r.get("needs_jd") else "NEW    "
        print(f"  {flag} {r['company']} — {r['title']}  -> Opportunities/{r['folder']}/", file=out)
    for f in s["board_failed"]:
        print(f"  FAIL {f['company']} ({f['ats']}/{f['board']}): {f['error']}", file=out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="linkedin_alerts.py",
                                 description="LinkedIn job-alert emails -> discovery (never fetches linkedin.com).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("parse", help="print the cards found in alert files; writes nothing")
    p.add_argument("files", nargs="+")
    r = sub.add_parser("run", help="ingest the jobs of alert emails as opportunity folders")
    r.add_argument("files", nargs="*", help=".eml files or saved plain-text bodies")
    r.add_argument("--stdin", action="store_true", help="also read one pasted message from stdin")
    r.add_argument("--inbox", nargs="?", const=INBOX_DIR,
                   help=f"also read every *.eml/*.txt in this folder (default {INBOX_DIR})")
    r.add_argument("--targets", help="targets YAML (default: data/targets.yaml or $DISCOVER_TARGETS)")
    r.add_argument("--dry-run", action="store_true", help="parse, filter and resolve, but write nothing")
    r.add_argument("--json", action="store_true", help="emit the summary as JSON")
    res = sub.add_parser("resolve", help="retry JD resolution for 'needs JD' LinkedIn rows against the boards")
    res.add_argument("--targets", help="targets YAML (default: data/targets.yaml or $DISCOVER_TARGETS)")
    res.add_argument("--dry-run", action="store_true", help="match against the boards, but write nothing")
    res.add_argument("--json", action="store_true", help="emit the summary as JSON")
    a = ap.parse_args(argv)
    if a.cmd == "parse":
        cards, skipped = cards_from_raws(read_inputs(a.files))
        for c in cards:
            extra = f"  [{', '.join(c['badges'])}]" if c["badges"] else ""
            print(f"{c['job_id']}  {c['company']} — {c['title']} · {c['location'] or '?'}{extra}\n"
                  f"          {c['url']}")
        print(f"{len(cards)} job(s)" + (f", {skipped} unreadable" if skipped else ""))
        return 0
    lock = pipeline_db.lock()  # the daily step runs beside the app: its reads and saves wait for each other
    if a.cmd == "resolve":
        s = resolve_pending(targets_path=a.targets, dry_run=a.dry_run, lock=lock)
        if a.json:
            print(json.dumps(s, ensure_ascii=False, indent=2))
        else:
            print_resolve_summary(s)
        return 0
    raws = read_inputs(a.files, sys.stdin.read() if a.stdin else None, a.inbox)
    s = run(raws, targets_path=a.targets, dry_run=a.dry_run, lock=lock)
    if a.json:
        print(json.dumps(s, ensure_ascii=False, indent=2))
    else:
        print_summary(s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
