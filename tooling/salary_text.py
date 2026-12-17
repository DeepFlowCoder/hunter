"""Salary text reading shared by the triage score, the fit filter and the quadrant: amounts, currency and period of a posting."""
import functools
import re


def extract_comp(text):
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


READ_CURRENCIES = ("USD", "EUR", "MXN")  # read by `_comp_currency`, `minimum_currency` and both salary hints; `_comp_amounts` still spells its own tokens


@functools.lru_cache(maxsize=64)
def _comp_currency(t):
    """The posting's one explicit ISO currency, or None when absent or ambiguous."""
    found = {code.upper() for code in re.findall(r"(?i)(?<![A-Z])(" + "|".join(READ_CURRENCIES) + r")(?![A-Z])", t)}
    if "\u20ac" in t:
        found.add("EUR")
    return found.pop() if len(found) == 1 else None


@functools.lru_cache(maxsize=64)
def _comp_amounts(t):
    """extract_comp's work, once per JD text (each profile asks again); a tuple, so shared safely."""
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


def minimum_currency(profile):
    """The profile's currency when it is one a posting's salary is read in, else None: a lone minimum is compared only
    in it."""
    code = str(((profile or {}).get("comp") or {}).get("currency") or "").upper()
    return code if code in READ_CURRENCIES else None


def comparable_amounts(profile, jd_text):
    """The posted amounts to compare with the profile's salary figures, or None when they are not comparable.

    Hunter has no exchange-rate source, so a lone minimum (no configured band) is compared only with a posting
    that names the profile's currency and states an annual or hourly rate, never a monthly one. A configured band
    keeps the amounts as published.
    """
    amounts = extract_comp(jd_text)
    c = (profile or {}).get("comp") or {}
    if not amounts or float(c.get("band_min", 0) or 0) or float(c.get("band_max", 0) or 0):
        return amounts
    currency = minimum_currency(profile)
    if currency is None or _comp_currency(jd_text) != currency or _MONTHLY_RE.search(jd_text):
        return None
    if not (_HOURLY_RE.search(jd_text) or _ANNUAL_RE.search(jd_text)):
        return None
    return amounts
