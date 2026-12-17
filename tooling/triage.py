#!/usr/bin/env python3
"""
triage.py — the deterministic triage gate: score a role before any tailoring.

This turns the central idea of the repo — "make 'no' cheap by scoring every
role against the rubric before any tailoring" — into auditable tooling. The
rules are pure keyword/rule based: no network, no LLM, no randomness. The same
JD and the same profile always produce the same rules verdict, so every
APPLY/CONSIDER/SKIP can be re-derived and audited later.

Second reader (second_reader.py, optional): when a role key is given, a cached
Claude reading may stack one more delta on each profile's rules verdict — at
most ±25, only from reasons whose quote code found verbatim in the JD — before
the best fit is chosen. `score` and every call without a role key stay
rules-only.

Fit by role (role_fit.py, off by default in Mi perfil): with a role key and
the switch on, geography, minimum salary and disqualifiers become pass/fail
`filters`, and each profile that passes and has its lists takes the fit score
(role, strengths, learning) computed from a quote-verified model reading in
place of the rules score. Without that reading the role keeps the current
system (rules plus any cached second reading), and `fit` says why.

Scoring model (docs/rubric.md + tooling/targeting_profile.yaml):
  title (25) + seniority (10) + geography (15) + comp (15) + skills (20) + sector (15) = 100

The 6 dimension fractions are point contributions (not 0..1 ratios): their sum
is the base score. Deltas then stack on top (warm-path bonus, brand gate), the
adjacent lane caps the recommendation at CONSIDER, and hard disqualifiers zero
the whole score instantly.

CLI:
  python3 tooling/triage.py score [--file JD.md | --url URL | stdin] \
      [--company C] [--title T] [--location L] [--warm] \
      [--profile profile.yaml] [--json] [--write]
  python3 tooling/triage.py daily [--profile profile.yaml] [--n 10] [--json] [--report]

`daily` ties the gate into the existing disposition machinery: it scores every
undispositioned row that has a JD.md in its opportunity folder, sets the
recommendation, and surfaces today's decision queue via pipeline_db batch.
Rows without a JD.md are listed as "needs JD" and never guessed at. With
--report it also writes the static HTML decision report (tooling/report.py).

Profiles: --profile PATH scores against that one file. Otherwise every
data/profiles/*.yaml (sorted by filename) is loaded and each role is scored
against ALL of them; the best final score wins and the report names the
winning profile and lane. With no private profiles, the legacy single
data/targeting_profile.yaml is used, else the tracked example
tooling/targeting_profile.yaml. Selection is deterministic (sorted paths,
ties break to the earlier profile), so every verdict stays re-derivable.
"""
import os
import re
import json
import sqlite3
import sys
import argparse
import contextlib
import datetime
import functools
import urllib.request

# Resolve the pipeline_db module the same way it is reachable both as a script
# (python3 tooling/triage.py) and as a package (from tooling import triage).
try:
    import pipeline_db
    import linkedin_connections
    import role_fit
    import second_reader
    import yaml_cache
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import pipeline_db, linkedin_connections, role_fit, second_reader, yaml_cache

ROOT = os.environ.get("PIPELINE_ROOT") or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OPPS_DIR = os.environ.get("OPPORTUNITIES_DIR") or os.path.join(ROOT, "Opportunities")
# The tracked profile is a public example. Your real criteria live in the private,
# gitignored data/targeting_profile.yaml, which wins whenever it exists.
EXAMPLE_PROFILE = os.path.join(ROOT, "tooling", "targeting_profile.yaml")
PRIVATE_PROFILE = os.environ.get("TARGETING_PROFILE") or os.path.join(ROOT, "data", "targeting_profile.yaml")
# Multi-profile: private per-lane profiles (e.g. ai-fde.yaml, program-strategy-ops.yaml).
# When this directory holds any *.yaml, ALL of them are used and the best fit wins.
# Tracked examples live in tooling/profiles/*.example.yaml.
PROFILES_DIR = os.environ.get("PROFILES_DIR") or os.path.join(ROOT, "data", "profiles")
EXAMPLE_PROFILES_DIR = os.path.join(ROOT, "tooling", "profiles")

USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36")

DIMENSIONS = ["title", "seniority", "geography", "comp", "skills", "sector"]
DIM_MAX = {"title": 25.0, "seniority": 10.0, "geography": 15.0,
           "comp": 15.0, "skills": 20.0, "sector": 15.0}

WARM_HINTS = ("referral", "referrer", "referring", "recruiter", "inbound",
              "warm", "introduction", "intro",
              "presentó", "presentaron", "recomendó", "recomendado",
              "reclutador", "reclutadora")
_WARM_RE = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, WARM_HINTS)) + r")(?!\w)")
REMOTE_HINTS = ("remote", "remoto", "anywhere", "worldwide", "work from home", "teletrabajo")

_ALNUM = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")  # the regex class [a-z0-9]


# ---------- pure matching helpers (deterministic) ----------
def _norm(s):
    return (s or "").lower()


def _substr(haystack, term):
    """Plain case-insensitive substring match; score_jd uses _contains on text it lowered once."""
    return _contains(_norm(haystack), term)


def _contains(lowered, term):
    """_substr on a haystack already passed through _norm (score_jd lowers once)."""
    t = _norm(term).strip()
    return bool(t) and t in lowered


def _has_term(lowered, term):
    """Word-boundary match so a keyword like 'ai' does not match 'email'.

    Uses alphanumeric lookarounds instead of \\b so terms with punctuation
    (e.g. 'C++', 'ai-native') still match sensibly. The haystack must already
    be _norm'ed (score_jd lowers each one once).
    """
    t = _norm(term).strip()
    if not t:
        return False
    # Same as re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])"), but
    # only the occurrences str.find reports are checked (overlapping included).
    at = lowered.find(t)
    while at != -1:
        end = at + len(t)
        if ((at == 0 or lowered[at - 1] not in _ALNUM)
                and (end == len(lowered) or lowered[end] not in _ALNUM)):
            return True
        at = lowered.find(t, at + 1)
    return False


def _to_points(v, default=0.0):
    """Coerce a YAML points value ('+8', 5, '15') to a float."""
    if v is None:
        return float(default)
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lstrip("+")
    try:
        return float(s)
    except ValueError:
        return float(default)


# ---------- profile loading ----------
def resolve_profile_path(path=None):
    """Explicit path > private data/targeting_profile.yaml > tracked example."""
    if path:
        return path
    return PRIVATE_PROFILE if os.path.isfile(PRIVATE_PROFILE) else EXAMPLE_PROFILE


def load_profile(path=None):
    """Load the targeting profile (see resolve_profile_path) into a plain dict.

    Missing file or malformed YAML yields {} so optional sections never crash.
    """
    path = resolve_profile_path(path)
    if not path or not os.path.isfile(path):
        return {}
    data = yaml_cache.safe_load_file(path)
    return data if isinstance(data, dict) else {}


def _yaml_files(directory):
    if not os.path.isdir(directory):
        return []
    return sorted(os.path.join(directory, f) for f in os.listdir(directory)
                  if f.endswith((".yaml", ".yml"))
                  and os.path.isfile(os.path.join(directory, f)))


def resolve_profile_paths(path=None):
    """Explicit path > private data/profiles/*.yaml > legacy private
    data/targeting_profile.yaml > tracked example.

    Always a list; sorted filename order makes the profile order (and therefore
    every tie-break) deterministic.
    """
    if path:
        return [path]
    private = _yaml_files(PROFILES_DIR)
    if private:
        return private
    return [PRIVATE_PROFILE if os.path.isfile(PRIVATE_PROFILE) else EXAMPLE_PROFILE]


def _profile_name(profile, path):
    return profile.get("name") or os.path.splitext(os.path.basename(path))[0]


def load_profiles(path=None):
    """Load every selected profile as (name, profile) pairs in sorted-path order."""
    out = []
    for p in resolve_profile_paths(path):
        prof = load_profile(p)
        out.append((_profile_name(prof, p), prof))
    return out


def _as_profiles(profiles):
    """Accept a single profile dict (legacy callers) or (name, profile) pairs."""
    if isinstance(profiles, dict):
        return [(profiles.get("name"), profiles)]
    return list(profiles)


def _dim_maxes(profile):
    dm = ((profile or {}).get("rubric") or {}).get("dimensions_max") or {}
    return {k: float(dm.get(k, DIM_MAX[k])) for k in DIMENSIONS}


def _thresholds(profile):
    th = ((profile or {}).get("rubric") or {}).get("thresholds") or {}
    apply_at = float(th.get("apply", 75))
    consider_floor = float(th.get("consider_floor", 60))
    return apply_at, consider_floor


# ---------- per-dimension scoring ----------
def _score_title(profile, haystack):
    points = ((profile.get("aim") or {}).get("title_points")) or {}
    best, matched = 0.0, []
    for phrase, pts in points.items():
        if _has_term(haystack, phrase):
            p = float(pts or 0)
            matched.append(f"matched '{phrase}' (+{p:g})")
            best = max(best, p)
    return best, matched


def _score_seniority(profile, haystack):
    points = (profile.get("seniority") or {}).get("points") or {}
    best, matched = 0.0, []
    for phrase, pts in points.items():
        if _has_term(haystack, phrase):
            p = float(pts or 0)
            matched.append(f"matched '{phrase}' (+{p:g})")
            best = max(best, p)
    return best, matched


def _score_geography(profile, location, jd_text):
    g = profile.get("geography") or {}
    tier1 = g.get("tier1") or []
    tier2 = g.get("tier2") or []
    relo = g.get("relocation_ok") or []
    p1 = float(g.get("tier1_points", 15))
    p2 = float(g.get("tier2_points", 13))
    pr = float(g.get("relocation_points", p2))
    # location is the strongest signal; fall back to JD text. Tier precedence:
    # tier1 > tier2 > relocation.
    for haystack in (location, jd_text):
        for loc in tier1:
            if _contains(haystack, loc):
                return p1, [f"matched tier1 '{loc}' (+{p1:g})"]
    for haystack in (location, jd_text):
        for loc in tier2:
            if _contains(haystack, loc):
                return p2, [f"matched tier2 '{loc}' (+{p2:g})"]
    for haystack in (location, jd_text):
        for loc in relo:
            if _contains(haystack, loc):
                return pr, [f"matched relocation '{loc}' (+{pr:g})"]
    return 0.0, []


def _extract_comp(text):
    """Extract numeric salary amounts (annualized) from free text, or None.

    Rule-based only: currency-prefixed and currency-suffixed numbers, 'k'
    thousands, comma thousands, and a rough hourly -> annual (x2080) rule for
    small amounts. Amounts stay in their published currency; `_score_comp`
    compares a lone minimum only when the posting names the profile's currency.
    """
    return list(_comp_amounts(text or "")) or None


_HOURLY_RE = re.compile(r"(?i)(per\s*hour|/hr|hourly)")
_ANNUAL_RE = re.compile(r"(?i)(per\s*(year|annum)|/\s*(yr|year)|a\s+year|al\s+a[\u00f1n]o|por\s+a[\u00f1n]o)")
_MONTHLY_RE = re.compile(r"(?i)(per\s*month|/\s*mo(?:nth)?\b|monthly|al\s+mes|por\s+mes|mensual)")


@functools.lru_cache(maxsize=64)
def _comp_currency(t):
    """The posting's one explicit ISO currency, or None when absent or ambiguous."""
    found = {code.upper() for code in re.findall(r"(?i)(?<![A-Z])(USD|EUR|MXN)(?![A-Z])", t)}
    if "\u20ac" in t:
        found.add("EUR")
    return found.pop() if len(found) == 1 else None


@functools.lru_cache(maxsize=64)
def _comp_amounts(t):
    """_extract_comp's work, once per JD text (each profile asks again); a tuple, so shared safely."""
    folded = t.casefold()  # (?i) matching implies a casefolded currency token is present
    if not any(c in folded for c in ("$", "\u20ac", "usd", "eur", "mxn")):
        return ()
    amounts = []
    for m in re.finditer(r"(?i)(\$|\u20ac|USD|EUR|MXN)\s*"
                         r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*([kK]?)\b", t):
        num = m.group(2).replace(",", "")
        amounts.append(float(num) * (1000 if m.group(3) else 1))
    for m in re.finditer(r"(?i)(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*"
                         r"([kK]?)\s*(USD|EUR|MXN)\b", t):
        num = m.group(1).replace(",", "")
        amounts.append(float(num) * (1000 if m.group(2) else 1))
    if _HOURLY_RE.search(t):
        amounts = [a * 2080 if a < 2000 else a for a in amounts]
    uniq = []
    for a in amounts:
        if a not in uniq:
            uniq.append(a)
    return tuple(uniq)


def _comparable_amounts(profile, jd_text):
    """The posted amounts to compare with the profile's salary figures, or None when they are not comparable.

    Hunter has no exchange-rate source, so a lone minimum (no configured band) is compared only with a posting
    that names the profile's currency and states an annual or hourly rate, never a monthly one. A configured band
    keeps the amounts as published.
    """
    amounts = _extract_comp(jd_text)
    c = (profile or {}).get("comp") or {}
    if not amounts or float(c.get("band_min", 0) or 0) or float(c.get("band_max", 0) or 0):
        return amounts
    profile_currency = str(c.get("currency") or "").upper()
    if not profile_currency or _comp_currency(jd_text) != profile_currency or _MONTHLY_RE.search(jd_text):
        return None
    if not (_HOURLY_RE.search(jd_text) or _ANNUAL_RE.search(jd_text)):
        return None
    return amounts


def _score_comp(profile, jd_text):
    c = profile.get("comp") or {}
    points = c.get("points") or {}
    band_min = float(c.get("band_min", 0) or 0)
    band_max = float(c.get("band_max", 0) or 0)
    hard_floor = float(c.get("hard_floor", 0) or 0)
    not_disclosed = float(points.get("not_disclosed", 10))
    amounts = _extract_comp(jd_text)
    if not amounts:
        return not_disclosed, [f"no salary disclosed (+{not_disclosed:g})"]
    rep = (min(amounts) + max(amounts)) / 2.0
    if band_min == 0 and band_max == 0:
        if hard_floor == 0:
            return not_disclosed, [f"salary {amounts} disclosed but band unconfigured "
                                   f"-> not_disclosed (+{not_disclosed:g})"]
        if _comparable_amounts(profile, jd_text) is None:
            return not_disclosed, [f"salary {amounts} not comparable with the minimum "
                                   f"-> not_disclosed (+{not_disclosed:g})"]
        if rep < hard_floor:
            pts = float(points.get("below_floor", 0))
            return pts, [f"salary {amounts} (mid {rep:g}) -> below_floor (+{pts:g})"]
        pts = float(points.get("in_band", 15))
        return pts, [f"salary {amounts} (mid {rep:g}) -> at_or_above_floor (+{pts:g})"]
    if rep < hard_floor:
        pts, label = float(points.get("below_floor", 0)), "below_floor"
    elif rep < band_min:
        pts, label = float(points.get("below_band_above_floor", 6)), "below_band_above_floor"
    elif rep <= band_max:
        pts, label = float(points.get("in_band", 15)), "in_band"
    else:
        pts, label = float(points.get("above_band", 12)), "above_band"
    return pts, [f"salary {amounts} (mid {rep:g}) -> {label} (+{pts:g})"]


def _score_skills(profile, haystack):
    sk = profile.get("skills") or {}
    maxp = float(sk.get("max_points", 20))
    groups = sk.get("groups") or {}
    if groups:
        # Grouped vocabulary: max_points is split evenly across groups, so a
        # role blending several skill families (e.g. consulting + marketplace +
        # AI building) can reach full marks while a single-family role earns
        # only its own family's share. Group order = mapping order (deterministic).
        share = maxp / len(groups)
        total, evidence = 0.0, []
        for gname, kws in groups.items():
            kws = kws or []
            if not kws:
                continue
            matched = [kw for kw in kws if _has_term(haystack, kw)]
            gp = round(share * len(matched) / len(kws), 2)
            total += gp
            evidence.append(f"group '{gname}': {len(matched)}/{len(kws)} keywords (+{gp:g})")
            evidence += [f"  '{kw}'" for kw in matched]
        return round(min(total, maxp), 2), evidence
    keywords = sk.get("keywords") or []
    if not keywords:
        return 0.0, []
    matched = [kw for kw in keywords if _has_term(haystack, kw)]
    pts = round(maxp * len(matched) / len(keywords), 2)
    evidence = [f"matched {len(matched)}/{len(keywords)} keywords (+{pts:g})"]
    evidence += [f"  '{kw}'" for kw in matched]
    return pts, evidence


def _score_sector(profile, haystack):
    points = (profile.get("sector") or {}).get("points") or {}
    best, matched = 0.0, []
    for phrase, pts in points.items():
        if _has_term(haystack, phrase):
            p = float(pts or 0)
            matched.append(f"matched '{phrase}' (+{p:g})")
            best = max(best, p)
    return best, matched


# ---------- disqualifiers / lanes ----------
def _hit_disqualifiers(profile, haystack):
    dqs = profile.get("disqualifiers") or []
    return [d for d in dqs if _contains(haystack, d)]


def _skip_lane(profile):
    lanes = profile.get("lanes") or {}
    names = list(lanes.get("priority_order") or [])
    for k in (lanes.get("definitions") or {}):
        if k not in names:
            names.append(k)
    for name in names:
        if "skip" in _norm(name):
            return name
    return "skip"


def _assign_lane(profile, haystack):
    lanes = profile.get("lanes") or {}
    priority = list(lanes.get("priority_order") or [])
    definitions = lanes.get("definitions") or {}
    names = list(priority)
    for k in definitions:
        if k not in names:
            names.append(k)
    if not names:
        return None, []
    counts = {}
    for name in names:
        kws = (definitions.get(name) or {}).get("keywords") or []
        counts[name] = sum(1 for kw in kws if _has_term(haystack, kw))
    best_name, best_count = None, -1
    for name in names:  # priority order is tie-break: spine (first) wins ties
        if counts[name] > best_count:
            best_name, best_count = name, counts[name]
    evidence = [f"lane '{best_name}' ({best_count} keyword matches; tiebreak=priority order)"]
    for name in names:
        evidence.append(f"  '{name}': {counts[name]} match(es)")
    return best_name, evidence


def _is_adjacent(profile, lane):
    return bool(lane) and "adjacent" in _norm(lane)


def _rule_deltas(profile, base, warm, company):
    """Warm-path bonus and brand gate on top of a base score -> (deltas, score)."""
    deltas_cfg = profile.get("deltas") or {}
    score = base
    deltas = []

    if warm:
        warm_pts = _to_points(deltas_cfg.get("warm_path_bonus"), 5)
        if base >= 60:  # guard: a bonus never resurrects a SKIP
            deltas.append({"name": "warm_path_bonus", "points": warm_pts,
                           "reason": f"warm path, base {base:g} >= 60"})
            score += warm_pts
        else:
            deltas.append({"name": "warm_path_bonus", "points": 0.0,
                           "reason": f"warm path, base {base:g} < 60 (guard: no bonus)"})

    brands = deltas_cfg.get("brands") or []
    if brands and company:
        if any(_substr(company, b) for b in brands):
            brand_pts = _to_points(deltas_cfg.get("brand_gate"), 8)
            deltas.append({"name": "brand_gate", "points": brand_pts,
                           "reason": f"company '{company}' matches brand list"})
            score += brand_pts
    return deltas, score


# ---------- filters (fit by role: pass / fail, never points) ----------
def _check(name, state, detail):
    return {"name": name, "state": state, "detail": detail}


def _geography_filter(profile, location, jd_text):
    g = profile.get("geography") or {}
    places = (g.get("tier1") or []) + (g.get("tier2") or []) + (g.get("relocation_ok") or [])
    if not places:
        return _check("geography", "inactive", "no places in the profile")
    for haystack in (location, jd_text):
        for place in places:
            if _substr(haystack, place):
                return _check("geography", "pass", f"matched '{place}'")
    where = (location or "").strip()
    if not where:
        return _check("geography", "unknown", "the posting publishes no location")
    if any(h in _norm(where) for h in REMOTE_HINTS):
        return _check("geography", "unknown", f"remote ('{where}') without a place from the profile")
    return _check("geography", "fail", f"'{where}' is not in the profile's places")


def _salary_filter(profile, jd_text):
    floor = float((profile.get("comp") or {}).get("hard_floor", 0) or 0)
    if not floor:
        return _check("salary", "inactive", "no minimum salary in the profile")
    amounts = _extract_comp(jd_text)
    if not amounts:
        return _check("salary", "unknown", "no salary published")
    amounts = _comparable_amounts(profile, jd_text)
    if amounts is None:
        return _check("salary", "unknown", "salary not comparable with the minimum (currency or period not explicit)")
    mid = (min(amounts) + max(amounts)) / 2.0
    if mid < floor:
        return _check("salary", "fail", f"salary {amounts} (mid {mid:g}) below the minimum {floor:g}")
    return _check("salary", "pass", f"salary {amounts} (mid {mid:g}) at or above the minimum {floor:g}")


def filters(profile, *, company="", title="", location="", jd_text=""):
    """Geography, minimum salary and disqualifiers as pass/fail checks; only "fail" stops a role.

    "unknown" (nothing published to check) and "inactive" (nothing configured)
    let the role through, so missing data never discards it.
    """
    hits = _hit_disqualifiers(profile, " ".join([title, company, location, jd_text or ""]))
    return [_geography_filter(profile, location, jd_text or ""), _salary_filter(profile, jd_text or ""),
            _check("disqualifiers", "fail", ", ".join(hits)) if hits else
            _check("disqualifiers", "pass" if profile.get("disqualifiers") else "inactive", "")]


# ---------- the scorer ----------
def score_jd(jd_text, *, company="", title="", location="", warm=False, profile=None):
    """Score a job description against the profile. Pure and deterministic.

    Returns a dict with the 6 dimension fractions, base score, deltas applied,
    final score, recommendation, lane, disqualifier hits, and matched-evidence
    strings for every dimension.
    """
    profile = profile if profile is not None else load_profile()
    jd = jd_text or ""
    # Lowered once here; the per-dimension helpers take _norm'ed haystacks.
    title_haystack = _norm(" ".join([title, jd]))
    sector_haystack = _norm(" ".join([company, title, jd]))
    full_haystack = _norm(" ".join([title, company, location, jd]))

    ft, et = _score_title(profile, title_haystack)
    fs, es = _score_seniority(profile, title_haystack)
    fg, eg = _score_geography(profile, _norm(location), _norm(jd))
    fc, ec = _score_comp(profile, jd)
    fk, ek = _score_skills(profile, title_haystack)
    fx, ex = _score_sector(profile, sector_haystack)

    fractions = {"title": ft, "seniority": fs, "geography": fg,
                 "comp": fc, "skills": fk, "sector": fx}
    evidence = {"title": et, "seniority": es, "geography": eg,
                "comp": ec, "skills": ek, "sector": ex}

    dqs = _hit_disqualifiers(profile, full_haystack)
    if dqs:
        return {
            "fractions": {k: 0.0 for k in DIMENSIONS},
            "base_score": 0.0,
            "deltas": [],
            "final_score": 0.0,
            "recommendation": "SKIP",
            "lane": _skip_lane(profile),
            "disqualifiers": dqs,
            "evidence": {k: [] for k in DIMENSIONS},
            "dim_max": _dim_maxes(profile),
        }

    lane, lane_evidence = _assign_lane(profile, title_haystack)

    base = round(sum(fractions.values()), 2)
    deltas, score = _rule_deltas(profile, base, warm, company)
    score = max(0.0, min(100.0, round(score, 2)))
    apply_at, consider_floor = _thresholds(profile)
    rec = "APPLY" if score >= apply_at else "CONSIDER" if score >= consider_floor else "SKIP"

    if _is_adjacent(profile, lane) and rec == "APPLY":
        rec = "CONSIDER"
        deltas.append({"name": "adjacent_lane_cap", "points": 0.0,
                       "reason": f"adjacent lane '{lane}' caps at CONSIDER"})

    return {
        "fractions": fractions,
        "base_score": base,
        "deltas": deltas,
        "final_score": score,
        "recommendation": rec,
        "lane": lane,
        "disqualifiers": [],
        "evidence": evidence,
        "dim_max": _dim_maxes(profile),
    }


def apply_second_reading(result, profile, reading, provider=None):
    """Stack one profile's verified second-reader adjustment on its rules verdict.

    The rules verdict stays in `rules_score` / `rules_recommendation`; the
    thresholds and the adjacent-lane cap are re-applied to the adjusted score.
    """
    rules = result["final_score"]
    score = max(0.0, min(100.0, round(rules + reading["adjustment"], 2)))
    apply_at, consider_floor = _thresholds(profile)
    rec = "APPLY" if score >= apply_at else "CONSIDER" if score >= consider_floor else "SKIP"
    kept, dropped = len(reading["reasons"]), len(reading["dropped"])
    why = f"{second_reader.providers.credit(provider)}, {kept} reason(s) quoted from the JD" + (f", {dropped} dropped (quote not found)" if dropped else "")
    deltas = [d for d in result["deltas"] if d["name"] != "adjacent_lane_cap"]
    deltas.append({"name": "second_reader", "points": float(reading["adjustment"]), "reason": why})
    if _is_adjacent(profile, result["lane"]) and rec == "APPLY":
        rec = "CONSIDER"
        deltas.append({"name": "adjacent_lane_cap", "points": 0.0,
                       "reason": f"adjacent lane '{result['lane']}' caps at CONSIDER"})
    return {**result, "rules_score": rules, "rules_recommendation": result["recommendation"],
            "final_score": score, "recommendation": rec, "deltas": deltas}


def _label(name):
    return name or "perfil"  # a legacy single profile may have no name


def _second_reading(results, profiles, role_key, jd_text, company, title, location, caller):
    """Ask second_reader for the profiles a bounded adjustment could still move."""
    candidates = [{"profile": _label(r["profile"]), "data": prof,
                   "rules": {"base": r["base_score"], "fractions": r["fractions"], "dim_max": r["dim_max"],
                             "evidence": r["evidence"]}}
                  for r, (_, prof) in zip(results, profiles)
                  if not r["disqualifiers"]
                  and r["final_score"] + second_reader.MAX_ADJUST >= _thresholds(prof)[1]]
    return second_reader.read(role_key, company=company, title=title, location=location, jd_text=jd_text,
                              profiles=profiles, candidates=candidates, caller=caller)


def apply_fit(result, profile, checks, verified, prefs, *, status, warm=False, company=""):
    """Replace one profile's verdict with its fit verdict, or say why it keeps the current one.

    The current verdict (rules plus any second reading) stays in `current`;
    `rules_score`/`rules_recommendation` keep the rules for the scores table.
    A failed filter is a SKIP at 0 with no reading needed.
    """
    current = {"score": result["final_score"], "recommendation": result["recommendation"],
               "deltas": result["deltas"]}
    out = {**result, "current": current,
           "rules_score": result.get("rules_score", result["final_score"]),
           "rules_recommendation": result.get("rules_recommendation", result["recommendation"])}
    if any(c["state"] == "fail" for c in checks):
        return {**out, "final_score": 0.0, "recommendation": "SKIP", "deltas": [],
                "fit": {"status": "filtered", "filters": checks}}
    fit = role_fit.score(verified, prefs) if status == "ok" else None
    if fit is None:
        return {**out, "fit": {"status": "no_evidence" if status == "ok" else status, "filters": checks,
                               **(verified or {})}}
    deltas, score = _rule_deltas(profile, fit["score"], warm, company)
    score = max(0.0, min(100.0, round(score, 2)))
    apply_at, consider_floor = _thresholds(profile)
    rec = "APPLY" if score >= apply_at else "CONSIDER" if score >= consider_floor else "SKIP"
    return {**out, "final_score": score, "recommendation": rec, "deltas": deltas,
            "fit": {"status": "ok", **fit, "filters": checks, **verified,
                    "weights": prefs["weights"], "ideal_new": prefs["ideal_new"]}}


def _fit_reading(results, profiles, role_key, jd_text, company, title, location, warm, caller):
    """Filters for every profile; one reading for those that pass and have lists."""
    checks = [filters(prof, company=company, title=title, location=location, jd_text=jd_text)
              for _, prof in profiles]
    prefs = [role_fit.prefs(prof) for _, prof in profiles]
    candidates = [(_label(r["profile"]), p) for r, p, c in zip(results, prefs, checks)
                  if role_fit.ready(p) and not any(x["state"] == "fail" for x in c)]
    reading = role_fit.read(role_key, company=company, title=title, location=location, jd_text=jd_text,
                            candidates=candidates, caller=caller)
    out = []
    for r, (_, prof), p, c in zip(results, profiles, prefs, checks):
        verified = reading["profiles"].get(_label(r["profile"]))
        status = (reading["status"] if verified is None and role_fit.ready(p) else
                  "ok" if verified is not None else "no_lists")
        out.append(apply_fit(r, prof, c, verified, p, status=status, warm=warm, company=company))
    return out, reading


def score_jd_multi(jd_text, *, company="", title="", location="", warm=False, profiles,
                   role_key=None, caller=None, fit_mode=None):
    """Score one JD against every profile; the best final score wins.

    `profiles` is a list of (name, profile) pairs in deterministic order
    (load_profiles sorts by path). Ties break to the earlier profile, so the
    winner is re-derivable. Returns the winning score_jd result augmented with
    `profile` (winner name) and `profile_scores` (every profile's verdict, for
    audit). A disqualifier in one profile only zeroes that profile's verdict;
    another profile can still claim the role.

    With `role_key`, each profile's verdict first takes its second-reader
    adjustment (apply_second_reading), and `second_reader` holds the reading:
    from the cache only, unless a second_reader.Caller (which may spend money
    on a provider call) is given.

    With `role_key` and fit by role on (`fit_mode`, default the Mi perfil
    switch), the caller buys the fit reading instead of a second reading, each
    profile goes through apply_fit, and `fit_reading` holds the reading. When any
    profile has a fit score, only fit-scored profiles compete, so scores on
    the two scales are never compared.
    """
    results = []
    for name, prof in profiles:
        r = score_jd(jd_text, company=company, title=title, location=location,
                     warm=warm, profile=prof)
        r["profile"] = name
        r["cv_variant"] = pipeline_db.classify_variant(title, r["lane"], profile={**prof, "name": name})
        results.append(r)
    reading = fit_reading = None
    fit_on = bool(role_key) and (role_fit.enabled() if fit_mode is None else fit_mode)
    if role_key:
        reading = _second_reading(results, profiles, role_key, jd_text, company, title, location,
                                  None if fit_on else caller)
        results = [apply_second_reading(r, prof, reading["profiles"][_label(r["profile"])], reading.get("provider"))
                   if _label(r["profile"]) in reading["profiles"] else r
                   for r, (_, prof) in zip(results, profiles)]
    if fit_on:
        results, fit_reading = _fit_reading(results, profiles, role_key, jd_text, company, title, location,
                                            warm, caller)
    pool = results
    if any(r["fit"]["status"] == "ok" for r in results if r.get("fit")):
        pool = [r for r in results if r["fit"]["status"] in ("ok", "filtered")]
    best = pool[0]
    for r in pool[1:]:
        if r["final_score"] > best["final_score"]:
            best = r
    best["profile_scores"] = [{"profile": r["profile"], "final_score": r["final_score"],
                               "recommendation": r["recommendation"], "lane": r["lane"]}
                              for r in results]
    if reading is not None:
        best["second_reader"] = reading
    if fit_reading is not None:
        best["fit_reading"] = fit_reading
    return best


# ---------- DB write path (reuses pipeline_db copy-through-tmp) ----------
def _insert_score(con, result, url, company, title):
    fr = result["fractions"]
    key = url or f"nourl::{pipeline_db.slugkey(company, title)}::{0}"
    con.execute("""INSERT OR REPLACE INTO scores
        (url, company, role, lane, rec, status, orig_score,
         f_title, f_seniority, f_geography, f_comp, f_skills, f_sector)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (key, company, title, result["lane"], result.get("rules_recommendation", result["recommendation"]), "",
         int(round(result.get("rules_score", result["final_score"]))),
         fr["title"], fr["seniority"], fr["geography"], fr["comp"], fr["skills"], fr["sector"]))


def _write_db(result, *, url, company, title, location):
    con = pipeline_db.connect()
    now = datetime.datetime.now().isoformat(timespec="seconds")
    _insert_score(con, result, url, company, title)
    if url:
        con.execute("""UPDATE opportunities
                       SET rec=?, score=?, lane=?, updated_at=?,
                           cv_variant=CASE WHEN cv_variant_manual=1 THEN cv_variant ELSE ? END WHERE url=?""",
                    (result["recommendation"], int(round(result["final_score"])),
                     result["lane"], now, result.get("cv_variant") or pipeline_db.classify_variant(title, result["lane"]), url))
    pipeline_db.commit_back(con)


# ---------- daily loop ----------
def _detect_warm(notes):
    # Whole words only: "introducción" or "warmly" must not fake the bonus. \w is
    # Unicode-aware, so accented Spanish letters count as part of a word.
    return bool(_WARM_RE.search(_norm(notes)))


def _read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def run_daily(profiles, n=10, targets_path=None, caller=None, lock=None):
    """Score every undispositioned row with a JD.md; list the rest as needs-JD.

    `profiles` is a single profile dict (legacy) or a list of (name, profile)
    pairs; with several, each row is scored against all of them and the best
    fit wins (see score_jd_multi). Idempotent: INSERT OR REPLACE means
    re-running never duplicates score rows, and rows without a JD.md are never
    guessed at. Rows whose rec is a human override ("... (overridden)") keep
    their override. Cached second readings always apply; with a
    second_reader.Caller, roles without one are read now (the daily spend).
    The scores table keeps the rules verdict; opportunities get the final one.
    """
    # No copy-through-WORK connection survives across network calls. Reopen
    # under the shared lock so decisions/captures made meanwhile cannot be lost.
    lock = lock if lock is not None else contextlib.nullcontext()
    if caller is not None:
        caller.lock = lock
        caller.automatic = True
    prof_list = _as_profiles(profiles)
    with lock:
        connections = linkedin_connections.load(targets_path=targets_path)
        con = pipeline_db.connect()
        rows = con.execute("""SELECT key FROM opportunities
                              WHERE (status IS NULL OR status='') ORDER BY rowid""").fetchall()
        pipeline_db.commit_back(con)
    scored, needs_jd = [], []
    for (key,) in rows:
        with lock:
            snapshot = _daily_row(key)
        if snapshot is None:
            continue
        row, jd_path, jd = snapshot
        if jd is None:
            needs_jd.append({k: row[k] for k in ("key", "url", "company", "title")})
            continue
        # Only this step may call the LLM. It owns no app lock or DB connection.
        _daily_score(row, jd, prof_list, connections, caller)
        with lock:
            current = _daily_row(key)
            if current is None or current[2] is None:
                continue
            row, jd_path, jd = current
            # Cache only, with the CURRENT JD, notes, decision and metadata.
            result = _daily_score(row, jd, prof_list, connections)
            con = pipeline_db.connect()
            _insert_score(con, result, row["url"], row["company"], row["title"])
            if not (row["rec"] or "").lower().endswith(("overridden", "overridden)")):
                con.execute("UPDATE opportunities SET rec=?, score=?, lane=?, updated_at=?, "
                            "cv_variant=CASE WHEN cv_variant_manual=1 THEN cv_variant ELSE ? END WHERE key=?",
                            (result["recommendation"], int(round(result["final_score"])), result["lane"],
                             datetime.datetime.now().isoformat(timespec="seconds"), result["cv_variant"], key))
            pipeline_db.commit_back(con)
            scored.append({**{k: row[k] for k in ("key", "url", "company", "title", "location", "date_added")},
                           "folder": os.path.dirname(jd_path),
                           "score": result["final_score"], "rec": result["recommendation"],
                           "lane": result["lane"], "profile": result["profile"], "result": result})
    with lock:
        if caller is not None:
            second_reader.retain_pending(row['key'] for row in scored)
        surfaced = pipeline_db.op_batch(n=n)
    return {"connections_error": connections.error,
            "undispositioned": len(rows), "scored": scored,
            "needs_jd": needs_jd, "surfaced": surfaced,
            "second_reader": caller.summary() if caller else None}


def _daily_row(key):
    """Snapshot private inputs under the lock, closing WORK before returning."""
    con = pipeline_db.connect()
    con.row_factory = sqlite3.Row
    try:
        row = con.execute("SELECT * FROM opportunities WHERE key=? AND (status IS NULL OR status='')",
                          (key,)).fetchone()
        if row is None:
            return None
        row = dict(row)
    finally:
        con.close()
    folder = (pipeline_db.load_fmap() or {}).get(row["slug"], "")
    path = os.path.join(OPPS_DIR, folder, "JD.md") if folder else ""
    return row, path, _read_text(path) if path and os.path.isfile(path) else None


def _daily_score(row, jd, profiles, connections, caller=None):
    return score_jd_multi(jd, company=row["company"] or "", title=row["title"] or "",
                          location=row["location"] or "",
                          warm=_detect_warm(row["notes_raw"]) or bool(connections.for_role(row["company"], row["title"])),
                          profiles=profiles, role_key=row["key"], caller=caller)


# ---------- CLI ----------
def fetch_url(url, timeout=30):
    """Plain-text fetch: real User-Agent, no cookies, no browser rendering."""
    try:
        import discover
    except ImportError:  # pragma: no cover - exercised when imported as a package
        from tooling import discover
    if discover.is_never_fetch(url):
        raise SystemExit("score: linkedin.com is never fetched; paste the JD (stdin or --file) instead")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    text = data.decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _read_jd(args):
    if args.file and args.url:
        raise SystemExit("score: pass only one of --file / --url (or neither for stdin)")
    if args.file:
        return _read_text(args.file), f"file:{args.file}"
    if args.url:
        return fetch_url(args.url), args.url
    return sys.stdin.read(), "stdin"


def _print_report(result, meta, dim_max):
    fr = result["fractions"]
    print(f"Company: {meta['company'] or '(none)'} | Title: {meta['title'] or '(none)'} "
          f"| Location: {meta['location'] or '(none)'}")
    print(f"Source: {meta['source']}")
    if result.get("profile"):
        print(f"Winning profile: {result['profile']}")
    print()
    print(f"SCORE: {result['final_score']:g} -> {result['recommendation']}  "
          f"(lane: {result['lane']})")
    print()
    for name in DIMENSIONS:
        ev = "; ".join(result["evidence"].get(name, []))
        print(f"  {name:11} {fr[name]:>5g}/{dim_max[name]:g}   {ev}")
    print(f"  {'base':11} {result['base_score']:>5g}")
    for d in result["deltas"]:
        sign = "+" if d["points"] > 0 else ""
        print(f"  {'delta':11} {sign}{d['points']:g}  {d['name']} — {d['reason']}")
    print(f"  {'final':11} {result['final_score']:>5g}")
    if result.get("profile_scores") and len(result["profile_scores"]) > 1:
        print("\nProfiles:")
        for ps in result["profile_scores"]:
            won = "  <- best fit" if ps["profile"] == result.get("profile") else ""
            print(f"  {ps['profile'] or '(unnamed)':24} {ps['final_score']:>5g} "
                  f"{ps['recommendation']} (lane {ps['lane']}){won}")
    if result["disqualifiers"]:
        print(f"\nDisqualifiers: {', '.join(result['disqualifiers'])}")


def _print_daily(summary):
    if summary.get("connections_error"):
        print(f"WARNING: {summary['connections_error']}")
    print(f"daily triage: {summary['undispositioned']} undispositioned, "
          f"{len(summary['scored'])} scored, {len(summary['needs_jd'])} need JD, "
          f"{summary['surfaced']} surfaced")
    for r in summary["scored"]:
        prof = f", profile {r['profile']}" if r.get("profile") else ""
        print(f"  SCORED  {r['company'] or '(none)'} — {r['title'] or '(none)'} "
              f"-> {r['rec']} ({r['score']:g}, lane {r['lane']}{prof})")
    for r in summary["needs_jd"]:
        print(f"  NEED JD {r['company'] or '(none)'} — {r['title'] or '(none)'} "
              f"({r['url'] or r['key']})")
    sr = summary.get("second_reader")
    if sr and sr["key"]:
        print(f"second reader: {sr['calls']} new reading(s), {sr['failed']} invalid answer(s) saved nothing"
              if sr["key"] == "ok" else
              {"missing": f"second reader: no {second_reader.recipient('calificacion')} key in the Keychain; rules only",
               "error": f"second reader: could not read the {second_reader.recipient('calificacion')} key; rules only"}[sr["key"]])


def cmd_score(args):
    profiles = load_profiles(args.profile)
    jd, source = _read_jd(args)
    url = args.attach_url or args.url or None
    company = args.company or ""
    title = args.title or ""
    location = args.location or ""
    result = score_jd_multi(jd, company=company, title=title, location=location,
                            warm=args.warm, profiles=profiles)
    if args.write:
        _write_db(result, url=url, company=company, title=title, location=location)
    meta = {"company": company, "title": title, "location": location,
            "url": url, "warm": args.warm, "source": source}
    if args.json:
        payload = dict(meta)
        payload.update(result)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_report(result, meta, result.get("dim_max") or _dim_maxes(profiles[0][1]))
    return result


def cmd_daily(args):
    try:
        from process_lock import ProcessLock
    except ImportError:
        from tooling.process_lock import ProcessLock
    profile_paths = resolve_profile_paths(args.profile)
    profiles = load_profiles(args.profile)
    summary = run_daily(profiles, n=args.n, caller=second_reader.Caller(),
                        lock=ProcessLock(pipeline_db.DB + ".app.lock"))
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
    else:
        _print_daily(summary)
    if args.report:
        try:
            import report
        except ImportError:  # pragma: no cover - exercised when imported as a package
            from tooling import report
        out = sys.stderr if args.json else sys.stdout  # keep --json stdout parseable
        print(file=out)
        report.publish(summary, profile=profiles, profile_path=profile_paths, out=out)
    return summary


def build_parser():
    ap = argparse.ArgumentParser(prog="triage.py",
                                 description="Deterministic rubric scorer for the job-search gate.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sc = sub.add_parser("score", help="score one JD from a file, URL, or stdin")
    sc.add_argument("--file", help="path to a JD file")
    sc.add_argument("--url", help="URL to fetch the JD from (also the opportunity URL for --write)")
    sc.add_argument("--attach-url", help="opportunity URL to attach the score to when reading the JD from --file/stdin")
    sc.add_argument("--company")
    sc.add_argument("--title")
    sc.add_argument("--location")
    sc.add_argument("--warm", action="store_true", help="warm path (referral / recruiter inbound / prior history)")
    sc.add_argument("--profile", help="path to one targeting profile (default: every data/profiles/*.yaml, "
                    "else data/targeting_profile.yaml if present, else the tracked example "
                    "tooling/targeting_profile.yaml)")
    sc.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    sc.add_argument("--write", action="store_true", help="record the score into pipeline_db (scores table + opportunity rec)")

    dl = sub.add_parser("daily", help="score today's undispositioned rows that have a JD.md, then surface the queue")
    dl.add_argument("--profile", help="path to targeting_profile.yaml")
    dl.add_argument("--n", type=int, default=10, help="rows to surface via pipeline_db batch")
    dl.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    dl.add_argument("--report", action="store_true",
                    help="also write data/reports/<date>.html and print today's APPLY/CONSIDER summary")
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "score":
        cmd_score(args)
    elif args.cmd == "daily":
        cmd_daily(args)


if __name__ == "__main__":
    main()
