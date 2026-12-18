#!/usr/bin/env python3
"""
Job-search conversion funnel metrics.

The funnel vocabulary and the math live here and only here: the CLI report
reads Job_Pipeline_Tracker.xlsx, and the app's "Mi embudo" screen passes the
same-shaped rows straight from pipeline_db — both call summarize().

Run:  python3 tooling/funnel_metrics.py
The point: instrument the CONSTRAINT (conversion), not the top of funnel.
"""
import datetime, os
from collections import Counter, defaultdict

TRACKER = os.environ.get("PIPELINE_XLSX") or os.path.join(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "..")), "data", "pipeline.xlsx")

SCREEN_PLUS = {"phone screen", "technical", "onsite", "offer"}
CLOSED_EXACT = {"ghosted", "expired", "withdrawn"}
STAGES = ("applied", "interview", "offer", "closed")

def is_submitted(s):
    s = s.lower()
    return (s in {"applied","submitted","phone screen","technical","onsite","offer","ghosted"}
            or s.startswith("rejected") or s.startswith("re-engagement"))

def reached_screen(s):
    return s.lower() in SCREEN_PLUS

def stage(status):
    """Current funnel stage of a pipeline status, or None before applying.

    A row counts once, where it stands now: an interview-stage row is not also
    "applied". Terminal states (rejected, ghosted, expired, withdrawn) are
    "closed" no matter how far the process got.
    """
    s = (status or "").strip().lower()
    if s == "offer":
        return "offer"
    if s.startswith("rejected") or s in CLOSED_EXACT:
        return "closed"
    if s in SCREEN_PLUS:
        return "interview"
    if is_submitted(s):
        return "applied"
    return None

def band(sc):
    try: sc = float(sc)
    except (TypeError, ValueError): return "no score (manual)"
    if sc >= 75: return "APPLY 75+"
    if sc >= 60: return "CONSIDER 60-74"
    return "SKIP <60"

def summarize(rows, history=()):
    """Funnel metrics from rows: dicts with score, title, company, status, lane."""
    def st(r): return str(r.get("status") or "")
    past_submitted = {h["key"] for h in history if is_submitted(h.get("status") or "")}
    past_screened = {h["key"] for h in history if reached_screen(h.get("status") or "")}
    submitted = [r for r in rows if is_submitted(st(r)) or r.get("key") in past_submitted]
    def screened_row(r):
        return reached_screen(st(r)) or r.get("key") in past_screened
    screened = [r for r in submitted if screened_row(r)]
    by_lane, by_band = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in submitted:
        for agg, k in ((by_lane, r.get("lane")), (by_band, band(r.get("score")))):
            agg[k][0] += 1
            if screened_row(r): agg[k][1] += 1
    stages = {name: 0 for name in STAGES}
    for r in rows:
        s = stage(r.get("status"))
        if s: stages[s] += 1
    notable = [r for r in submitted
               if reached_screen(st(r)) or st(r).lower().startswith("re-engag")]
    return {"discovered": len(rows), "submitted": len(submitted), "screened": len(screened),
            "by_lane": dict(by_lane), "by_band": dict(by_band), "stages": stages,
            "notable": notable}


def _date(value):
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except (ValueError, TypeError):
        return None


def sunday(today=None):
    today = _date(today) or datetime.date.today()
    return today - datetime.timedelta(days=(today.weekday() + 1) % 7)


def screen_by_week(rows, history, today=None, weeks=8):
    """[(monday, submitted, screened)] for the last `weeks` submission weeks, oldest first.

    A role belongs to the week of its first recorded submission and counts as
    screened once it reached a screen at any time. Undated submissions stay
    out, as in weekly(). Recent weeks are still open: their rates can only grow.
    """
    today = _date(today) or datetime.date.today()
    first, screened = {}, {r["key"] for r in rows if reached_screen(str(r.get("status") or ""))}
    for h in history:
        day, status = _date(h.get("snapshot_date")), h.get("status") or ""
        if day and status.lower() in {"applied", "submitted"}:
            first[h["key"]] = min(day, first.get(h["key"], day))
        if reached_screen(status):
            screened.add(h["key"])
    monday = today - datetime.timedelta(days=today.weekday())
    weeks = {monday - datetime.timedelta(weeks=i): [0, 0] for i in reversed(range(weeks))}
    for key, day in first.items():
        week = weeks.get(day - datetime.timedelta(days=day.weekday()))
        if week:
            week[0] += 1
            week[1] += key in screened
    return [(m, n, scr) for m, (n, scr) in weeks.items()]


def weekly(rows, history, receipts=(), decisions=(), as_of=None):
    """Submission cohorts through a Sunday; no discovery-date or current-state guesses.

    Rates are observed by the cutoff, not final outcomes. A closed role retains
    its historical screen. The referral comparison is fixed at submission time:
    later confirmations cannot retroactively turn a cold application warm.
    Missing submission dates stay out of historical rates and are counted apart.
    Lane is the pipeline's recorded lane; legacy rows have no lane history.
    """
    cutoff = sunday(as_of)
    start = cutoff - datetime.timedelta(days=6)
    by_key = defaultdict(list)
    for h in history:
        day = _date(h.get("snapshot_date"))
        if day:
            by_key[h["key"]].append((day, h.get("status") or ""))
    confirmed = {r["key"]: _date(r.get("confirmed_on")) for r in receipts
                 if r.get("kind") == "referral" and r.get("state") == "confirmed" and _date(r.get("confirmed_on"))}
    by_lane = defaultdict(lambda: [0, 0])
    by_referral = {True: [0, 0], False: [0, 0]}
    by_week = defaultdict(lambda: {True: [0, 0], False: [0, 0]})
    undated, applied_this_week = 0, 0
    for row in rows:
        events = by_key[row["key"]]
        dates = [day for day, status in events if status.lower() in {"applied", "submitted"}]
        if not dates:
            if is_submitted(row.get("status") or "") or any(is_submitted(status) for day, status in events if day <= cutoff):
                undated += 1
            continue
        applied = min(dates)
        if applied > cutoff:
            continue
        screened = any(applied <= day <= cutoff and reached_screen(status) for day, status in events)
        warm = bool(confirmed.get(row["key"]) and confirmed[row["key"]] <= applied)
        lane = row.get("lane") or "Sin indicar"
        week = (applied - datetime.timedelta(days=applied.weekday())).isoformat()
        for pair in (by_lane[lane], by_referral[warm], by_week[(week, lane)][warm]):
            pair[0] += 1
            pair[1] += int(screened)
        applied_this_week += int(start <= applied <= cutoff)
    reasons = Counter(d.get("reason") or "Sin indicar" for d in decisions
                      if d.get("choice") == "Skipped" and _date(d.get("day")) and start <= _date(d["day"]) <= cutoff)
    companies = {r["key"]: r.get("company") or "" for r in rows}
    referral_reasons = sorted(
        ({"day": _date(d["day"]).isoformat(), "company": companies.get(d.get("key"), ""),
          "reason": d.get("reason") or ""}
         for d in decisions
         if d.get("choice") == "To Apply" and (d.get("reason") or "").strip()
         and _date(d.get("day")) and start <= _date(d["day"]) <= cutoff),
        key=lambda x: (x["day"], x["company"]))
    suggestion = "Continúa una semana con los mismos criterios y revisa la conversión de estas cohortes el próximo domingo."
    with_ref, without_ref = by_referral[True], by_referral[False]
    eligible = sorted(((pair[1] / pair[0], lane) for lane, pair in by_lane.items() if pair[0] >= 5), reverse=True)
    if min(with_ref[0], without_ref[0]) >= 5 and with_ref[1] / with_ref[0] > without_ref[1] / without_ref[0]:
        suggestion = "Prueba pedir referencia antes de postular en las vacantes donde conozcas a alguien; compara de nuevo la próxima semana."
    elif len(eligible) >= 2 and eligible[0][0] > eligible[-1][0]:
        suggestion = f"Dedica el próximo bloque de búsqueda a los puestos de {eligible[0][1]} y compara su conversión la próxima semana."
    elif reasons and reasons.most_common(1)[0][1] >= 3:
        reason = reasons.most_common(1)[0][0]
        suggestion = ("Registra la razón al descartar la próxima semana para que el siguiente resumen pueda orientar un ajuste."
                      if reason == "Sin indicar" else f"Revisa tu criterio de «{reason}» en Mi perfil antes del próximo bloque de búsqueda.")
    return {"cutoff": cutoff.isoformat(), "start": start.isoformat(), "by_lane": dict(by_lane),
            "by_referral": by_referral, "by_week": dict(by_week), "undated": undated,
            "applied_this_week": applied_this_week, "discard_reasons": dict(reasons),
            "referral_reasons": referral_reasons, "suggestion": suggestion}

def _load_rows(path=None):
    import openpyxl
    wb = openpyxl.load_workbook(path or TRACKER, read_only=True)
    ws = wb["Job Pipeline"]
    rows = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if r[2] is None and r[3] is None: continue
        rows.append({"score": r[0], "title": r[2], "company": r[3],
                     "status": (r[9] or "").strip(), "date": r[11], "lane": r[12]})
    return rows

def main():
    s = summarize(_load_rows())

    print(f"Scored postings (discovery):   {s['discovered']}")
    print(f"Actually submitted:            {s['submitted']}  "
          f"({100*s['submitted']/max(s['discovered'],1):.0f}% of discovery)")
    print(f"Reached a screen+:             {s['screened']}  "
          f"({100*s['screened']/max(s['submitted'],1):.0f}% of submitted)")

    for dim, agg in [("LANE", s["by_lane"]), ("SCORE BAND", s["by_band"])]:
        print(f"\n-- submitted by {dim} (screen rate) --")
        for k, (n, sc) in sorted(agg.items(), key=lambda x: -x[1][0]):
            print(f"   {str(k):18} n={n:3}  screened={sc}  ({100*sc/max(n,1):.0f}%)")

    print("\n-- screened / live (what worked) --")
    for r in s["notable"]:
        print(f"   [{r['status']:<12}] score={r['score']} {r['company']} — {str(r['title'])[:45]}")

if __name__ == "__main__":
    main()
