#!/usr/bin/env python3
"""
report.py — today's decision report from a `triage.py daily` run.

Renders the undispositioned APPLY and CONSIDER roles, ordered by score, as:
  - a static, self-contained HTML page at data/reports/<date>.html (no server,
    no external assets, no scripts), and
  - the same list as a terminal summary.

Each role shows its score breakdown by dimension, deltas, disqualifiers, lane,
a link to the posting and to its opportunity folder. Roles added today are
marked NEW. If discover.py ran today, its summary (new roles, failed boards,
targets without an adapter) is shown too, so a broken board never fails silently.

Called by `triage.py daily --report`; it only formats what triage computed.
"""
import os
import sys
import json
import html
import datetime
import pathlib

try:
    import triage
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import triage

ROOT = os.environ.get("PIPELINE_ROOT") or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPORTS_DIR = os.environ.get("REPORTS_DIR") or os.path.join(ROOT, "data", "reports")

SHOWN = ("APPLY", "CONSIDER")


def todays_roles(summary):
    """APPLY then CONSIDER rows from a run_daily summary, highest score first."""
    rows = [r for r in summary.get("scored") or [] if r.get("rec") in SHOWN]
    return sorted(rows, key=lambda r: (-float(r.get("score") or 0), r.get("company") or "", r.get("title") or ""))


def load_discovery(date, reports_dir=None):
    path = os.path.join(reports_dir or REPORTS_DIR, f"{date}-discovery.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except ValueError:
        return None


def _safe_href(url):
    """Only http(s) postings become links: ATS data is untrusted input."""
    u = (url or "").strip()
    return u if u.lower().startswith(("http://", "https://")) else ""


def _file_href(path):
    return pathlib.Path(path).resolve().as_uri() if path else ""


def _fmt(x):
    return f"{float(x):g}"


def _dims_line(result, dim_max):
    fr = result.get("fractions") or {}
    dm = result.get("dim_max") or dim_max
    return " · ".join(f"{d} {_fmt(fr.get(d, 0))}/{_fmt(dm[d])}" for d in triage.DIMENSIONS)


def _deltas_line(result):
    parts = [f"{d['name']} {'+' if d['points'] > 0 else ''}{_fmt(d['points'])}" for d in result.get("deltas") or []]
    return ", ".join(parts) or "none"


def _as_path_list(profile_path):
    """profile_path may be one path or the list of paths profiles were loaded from."""
    if not profile_path:
        return []
    if isinstance(profile_path, (list, tuple)):
        return list(profile_path)
    return [profile_path]


def _is_example_path(p):
    ap = os.path.abspath(p)
    return (ap == os.path.abspath(triage.EXAMPLE_PROFILE)
            or ap.startswith(os.path.abspath(triage.EXAMPLE_PROFILES_DIR) + os.sep))


def _example_warning(profile_path):
    """Warn only when NO private profile was in play (every loaded path is a tracked example)."""
    paths = _as_path_list(profile_path)
    return bool(paths) and all(_is_example_path(p) for p in paths)


def _profile_label(row):
    return row.get("profile") or (row.get("result") or {}).get("profile")


# ---------- terminal ----------
def render_terminal(summary, *, date, dim_max, profile_path, html_path=None, discovery=None):
    rows = todays_roles(summary)
    n_apply = sum(1 for r in rows if r["rec"] == "APPLY")
    n_new = sum(1 for r in rows if r.get("date_added") == date)
    out = [f"report {date}: {n_apply} APPLY, {len(rows) - n_apply} CONSIDER ({n_new} new today)"
           + (f" -> {html_path}" if html_path else "")]
    if _example_warning(profile_path):
        out.append("  WARNING: scored with the tracked EXAMPLE profile(s); "
                   "put your real ones at data/profiles/*.yaml")
    if discovery:
        out.append(f"  last discovery run: {len(discovery.get('new') or [])} new, "
                   f"{len(discovery.get('failed') or [])} board(s) failed, "
                   f"{len(discovery.get('skipped') or [])} target(s) without adapter")
        for f in discovery.get("failed") or []:
            out.append(f"    FAIL {f['company']} ({f['ats']}/{f['board']}): {f['error']}")
    for r in rows:
        res = r["result"]
        new = "  NEW" if r.get("date_added") == date else ""
        prof = _profile_label(r)
        lane = f"profile {prof} · lane {r.get('lane') or '-'}" if prof else f"lane {r.get('lane') or '-'}"
        out.append(f"  {r['rec']:8} {_fmt(r['score']):>5}  {r['company'] or '(none)'} — "
                   f"{r['title'] or '(none)'}  [{lane}]{new}")
        out.append(f"           {_dims_line(res, dim_max)}")
        out.append(f"           deltas: {_deltas_line(res)}"
                   + (f"; disqualifiers: {', '.join(res['disqualifiers'])}" if res.get("disqualifiers") else ""))
        if r.get("url"):
            out.append(f"           {r['url']}")
        if r.get("folder"):
            out.append(f"           {r['folder']}")
    return "\n".join(out)


# ---------- html ----------
CSS = """
:root{--bg:#fbfaf7;--fg:#1d1d1b;--muted:#6b6a65;--line:#e4e1d9;--card:#fff;
--apply:#1f6f43;--consider:#8a5a00;--bar:#2f5d8a;--track:#ecebe6}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--fg:#ecebe6;--muted:#a3a29c;
--line:#2c2b28;--card:#1c1c1a;--apply:#5cc28a;--consider:#e0a83a;--bar:#7fa9d6;--track:#2c2b28}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:880px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:22px;margin:0 0 4px}.sub{color:var(--muted);margin:0 0 20px}
.warn{border:1px solid var(--consider);color:var(--consider);padding:8px 12px;border-radius:6px;margin:0 0 16px}
.box{border:1px solid var(--line);background:var(--card);border-radius:8px;padding:12px 16px;margin:0 0 16px}
.role{border:1px solid var(--line);background:var(--card);border-radius:8px;padding:16px;margin:0 0 14px}
.head{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap}
.score{font-size:24px;font-weight:700;font-variant-numeric:tabular-nums}
.rec{font-weight:700;font-size:12px;letter-spacing:.06em;padding:2px 8px;border-radius:4px;border:1px solid}
.APPLY{color:var(--apply)}.CONSIDER{color:var(--consider)}
.new{font-size:12px;font-weight:700;color:var(--bar)}
h2{font-size:17px;margin:0;flex:1 1 280px}.meta{color:var(--muted);font-size:13px;margin:4px 0 10px}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}
td{padding:3px 6px;vertical-align:top;border-top:1px solid var(--line)}
td.n{white-space:nowrap;text-align:right;width:70px}td.d{width:90px}
.bar{height:6px;background:var(--track);border-radius:3px;min-width:60px;margin-top:6px}
.bar i{display:block;height:6px;background:var(--bar);border-radius:3px}
.ev{color:var(--muted)}ul{margin:6px 0 0;padding-left:18px}a{color:var(--bar)}
.links{margin-top:10px;font-size:13px;display:flex;gap:14px;flex-wrap:wrap}
"""


def _e(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def dims_table_html(res, dim_max, *, evidence=True):
    """The per-dimension rows (label, bar, points, evidence) plus the base score."""
    fr = res.get("fractions") or {}
    ev = res.get("evidence") or {}
    dm = res.get("dim_max") or dim_max
    rows = []
    for d in triage.DIMENSIONS:
        v, mx = float(fr.get(d, 0)), float(dm[d]) or 1.0
        pct = max(0.0, min(100.0, 100.0 * v / mx))
        ev_cell = (f"<td class=ev>{_e('; '.join(x.strip() for x in ev.get(d) or []) or 'no match')}</td>"
                   if evidence else "")
        rows.append(f"<tr><td class=d>{_e(d)}<div class=bar><i style=\"width:{pct:.0f}%\"></i></div></td>"
                    f"<td class=n>{_e(_fmt(v))} / {_e(_fmt(mx))}</td>{ev_cell}</tr>")
    rows.append(f"<tr><td class=d><b>base</b></td><td class=n><b>{_e(_fmt(res.get('base_score', 0)))}</b></td>"
                + ("<td></td>" if evidence else "") + "</tr>")
    return f"<table>{''.join(rows)}</table>"


def deltas_html(res):
    return "".join(f"<li>{_e(d['name'])} {'+' if d['points'] > 0 else ''}{_e(_fmt(d['points']))} — {_e(d['reason'])}</li>"
                   for d in res.get("deltas") or []) or "<li>none</li>"


def fit_html(res):
    """The evaluation (evaluator.py): Claude's verified points per criterion, or why the rules score counts."""
    fit = res.get("fit") or {}
    if not fit:
        return ""
    rules = _fmt(res.get("rules_score", res["final_score"]))
    if fit["status"] == "filtered":
        failed = "; ".join(f"{c['name']}: {c['detail']}" for c in fit["filters"] if c["state"] == "fail")
        return f"<p><b>Evaluation:</b> zeroed by a quoted no ({_e(failed)}).</p>"
    if fit["status"] != "ok":
        return f"<p><b>Evaluation:</b> unavailable ({_e(fit['status'])}); the rules score {_e(rules)} counts.</p>"
    points = " · ".join(f"{k} {_fmt(c['points'])}/{_fmt(c['max'])}" for k, c in fit["criteria"].items())
    return (f"<p><b>Evaluation:</b> {_e(_fmt(res['final_score']))} ({_e(points)}), "
            f"replacing the rules score {_e(rules)} below.</p>")


def _role_html(r, date, dim_max):
    res = r["result"]
    deltas = deltas_html(res)
    dqs = ""
    if res.get("disqualifiers"):
        dqs = "<p><b>Disqualifiers:</b> " + _e(", ".join(res["disqualifiers"])) + "</p>"
    links = []
    href = _safe_href(r.get("url"))
    if href:
        links.append(f"<a href=\"{_e(href)}\" rel=\"noopener noreferrer\">Posting</a>")
    if r.get("folder"):
        links.append(f"<a href=\"{_e(_file_href(r['folder']))}\">Opportunity folder</a>")
        links.append(f"<a href=\"{_e(_file_href(os.path.join(r['folder'], 'JD.md')))}\">JD.md</a>")
    new = " <span class=new>NEW</span>" if r.get("date_added") == date else ""
    prof = _profile_label(r)
    prof_html = f"profile <b>{_e(prof)}</b> · " if prof else ""
    return (f"<article class=role><div class=head><span class=score>{_e(_fmt(r['score']))}</span>"
            f"<span class=\"rec {_e(r['rec'])}\">{_e(r['rec'])}</span>"
            f"<h2>{_e(r.get('company') or '(none)')} — {_e(r.get('title') or '(none)')}{new}</h2></div>"
            f"<div class=meta>{prof_html}lane <b>{_e(r.get('lane') or '-')}</b> · {_e(r.get('location') or 'location not published')}"
            f" · added {_e(r.get('date_added') or '?')}</div>"
            f"{fit_html(res)}{dims_table_html(res, dim_max)}"
            f"<p style=\"margin:10px 0 0\"><b>Deltas</b></p><ul>{deltas}</ul>{dqs}"
            f"<div class=links>{''.join(links)}</div></article>")


def render_html(summary, *, date, dim_max, profile_path, discovery=None):
    rows = todays_roles(summary)
    n_apply = sum(1 for r in rows if r["rec"] == "APPLY")
    n_new = sum(1 for r in rows if r.get("date_added") == date)
    parts = [f"<!doctype html><html lang=en><head><meta charset=utf-8>"
             f"<meta name=viewport content=\"width=device-width,initial-scale=1\">"
             f"<title>Triage {_e(date)}</title><style>{CSS}</style></head><body><main>",
             f"<h1>Today's roles — {_e(date)}</h1>",
             f"<p class=sub>{n_apply} APPLY · {len(rows) - n_apply} CONSIDER · {n_new} new today · "
             f"{len(summary.get('needs_jd') or [])} need a JD · profile <code>{_e(', '.join(_as_path_list(profile_path)) or profile_path)}</code></p>"]
    if _example_warning(profile_path):
        parts.append("<p class=warn>Scored with the tracked <b>example</b> profile(s). Put your real "
                     "criteria at <code>data/profiles/*.yaml</code>.</p>")
    if discovery:
        fails = "".join(f"<li>{_e(f['company'])} ({_e(f['ats'])}/{_e(f['board'])}): {_e(f['error'])}</li>"
                        for f in discovery.get("failed") or [])
        skipped = ", ".join(s["company"] for s in discovery.get("skipped") or [])
        parts.append(f"<div class=box><b>Last discovery run today:</b> {len(discovery.get('new') or [])} new roles, "
                     f"{len(discovery.get('failed') or [])} board(s) failed, "
                     f"{len(discovery.get('skipped') or [])} target(s) without adapter."
                     + (f"<ul>{fails}</ul>" if fails else "")
                     + (f"<p class=ev style=\"margin:6px 0 0\">Needs own-site adapter: {_e(skipped)}</p>" if skipped else "")
                     + "</div>")
    if not rows:
        parts.append("<div class=box>No APPLY or CONSIDER roles waiting for a decision.</div>")
    parts += [_role_html(r, date, dim_max) for r in rows]
    parts.append("</main></body></html>\n")
    return "".join(parts)


def publish(summary, *, profile, profile_path, date=None, reports_dir=None, out=None):
    """Write data/reports/<date>.html and print the terminal summary. -> html path.

    `profile` is one profile dict or a list of (name, profile) pairs (as loaded
    by triage.load_profiles); `profile_path` likewise one path or a list. Each
    role card uses the dim maxes stored in its own winning result, so profiles
    with different rubric shapes still render correctly.
    """
    date = date or datetime.date.today().isoformat()
    reports_dir = reports_dir or REPORTS_DIR
    first = profile[0][1] if isinstance(profile, list) else profile
    dim_max = triage._dim_maxes(first)
    discovery = load_discovery(date, reports_dir)
    os.makedirs(reports_dir, exist_ok=True)
    path = os.path.join(reports_dir, f"{date}.html")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(render_html(summary, date=date, dim_max=dim_max, profile_path=profile_path, discovery=discovery))
    os.replace(tmp, path)
    print(render_terminal(summary, date=date, dim_max=dim_max, profile_path=profile_path,
                          html_path=path, discovery=discovery), file=out or sys.stdout)
    return path
