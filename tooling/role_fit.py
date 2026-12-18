"""The person's lists for the evaluation: what they want to do, avoid, are strong at and want to learn.

The evaluator (evaluator.py) sends these lists and the profile's weights with each posting; this module keeps
what is left of the earlier fit formula that the lists form, Ajustes and the map still read: `prefs`, `ready`,
the weights and the evaluation's switch. A list item starting with "*" is a top item.
"""
import json

try:
    import bank
    import second_reader
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import bank, second_reader

LISTS = ("do", "avoid", "strengths", "learn")
PARTS = ("role", "strengths", "learning")
DEFAULT_WEIGHTS = {"role": 30, "strengths": 25, "learning": 15}  # the evaluator's own maxima (evaluator.POINTS)
DEFAULT_IDEAL = 50  # percent of the work that is new


# ---------- the switch (on by default) ----------
def enabled():
    """The evaluation's one switch (Ajustes → Claude y gastos); screens that read fit readings follow it."""
    return second_reader.enabled()


def set_enabled(on):
    second_reader.set_enabled(on)


# ---------- the person's lists (`fit:` in each private profile) ----------
def _entry(text):
    text = str(text or "").strip()
    return text.lstrip("*").strip(), text.startswith("*")


def prefs(profile):
    """{list: [(name, top)], "weights": {part: weight}, "ideal_new": 5..95} from one profile's `fit:`."""
    raw = (profile or {}).get("fit") or {}
    out = {}
    for name in LISTS:
        entries, seen = [], set()
        for item in raw.get(name) or []:
            text, top = _entry(item)
            if text and bank.norm(text) not in seen:
                seen.add(bank.norm(text))
                entries.append((text, top))
        out[name] = entries
    weights = raw.get("weights") or {}
    out["weights"] = {}
    for part in PARTS:
        try:
            out["weights"][part] = max(0.0, float(weights.get(part, DEFAULT_WEIGHTS[part])))
        except (TypeError, ValueError):
            out["weights"][part] = float(DEFAULT_WEIGHTS[part])
    if not sum(out["weights"].values()):
        out["weights"] = {part: float(w) for part, w in DEFAULT_WEIGHTS.items()}
    try:
        out["ideal_new"] = min(95.0, max(5.0, float(raw.get("ideal_new", DEFAULT_IDEAL))))
    except (TypeError, ValueError):
        out["ideal_new"] = float(DEFAULT_IDEAL)
    return out


def ready(p):
    """A profile can be read only with something to do and some strengths to compare against."""
    return bool(p["do"] and p["strengths"])


# ---------- a comparison's recorded answers ----------
class Recorded:
    """A stand-in Caller for comparisons and tests: a recorded or simulated raw answer; no network,
    no key, no budget, and nothing stored in the cache."""
    persist = False

    def __init__(self, raw):
        self.raw, self.lock, self.budget_reason = raw, None, None

    def ask(self, text, names, *, validate, **_):
        if self.raw is None:
            return None
        try:
            return validate(self.raw if isinstance(self.raw, str) else json.dumps(self.raw), names)
        except (ValueError, KeyError, TypeError):
            return None
