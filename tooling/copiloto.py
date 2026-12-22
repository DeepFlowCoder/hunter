"""The data of the cards: the situation they are drawn from, the label map of a visit and the check of an answer.

`situation` gathers what the app's own rules already know (the apply threshold, En curso's deadlines, booked
interviews with the stories prep chose, confirmed referrals); `decision_cards` turns it into cards with no model.
For a model's answer, `Labels` gives each role a label («vacante A») and each contact «persona 1», so no name of a
person leaves, and `verify_free` drops any sentence with a figure or a label that was not sent (Hunter's voice uses
its figure check too). Labels become company and title only when the screen is drawn. `USE` («asistente») stays
priced and budgeted with no screen since the Tu copiloto tab was retired.
"""
import os
import re

try:
    import flow_html
    import workflow
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import flow_html, workflow

USE = "asistente"
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
SUGGESTED = ("¿Con cuál vacante empiezo hoy?", "¿Qué se me está enfriando?",
             "¿Qué debo repasar antes de mi próxima entrevista?")

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_VACANCY_LABEL = re.compile(r"[Vv]acante [A-Z]{1,2}\b")  # the labels the assigner can produce (A … ZZ)
_VACANCY_REF = re.compile(r"[Vv]acante [A-Z]+\b")  # anything the text names as one, so an invented «vacante AAA» is caught
_PERSON_LABEL = re.compile(r"[Pp]ersona \d+")
_LINK = re.compile(r"https?:|www\.|@|<|>")


def _day_word(n, one, many):
    return f"{n} {one if n == 1 else many}"


_REPORT = re.compile(r"(\d{4}-\d{2}-\d{2})-discovery\.json$")


def last_search(reports_dir):
    """Date (ISO) of the newest finished search report discover.py run wrote, or None. Reads names only."""
    try:
        days = [m.group(1) for name in os.listdir(reports_dir) if (m := _REPORT.match(name))]
    except OSError:
        return None
    return max(days, default=None)


def situation(candidates, rows, hist, today, stories_for=lambda row: [], search=None):
    """What the Conversación's cards (decision_cards) and the envelope are both drawn from.

    `candidates` are core.queues' scored undecided roles, `rows` every role in the pipeline and
    `stories_for(row)` the titles of the stories prep chose for its next interview. `search` is
    {"last": ISO date or None, "daily": daily_schedule status}; without it no search card is drawn.
    """
    day = workflow.date(today)
    apply_ = [c for c in candidates if c["result"]["recommendation"] == "APPLY"]
    referral = [c for c in candidates
                if c["result"]["recommendation"] == "CONSIDER" and c.get("ref_state") == "confirmed"]
    stuck = []
    for r in rows:
        if (r.get("status") or "") not in workflow.STAGES:
            continue
        c = workflow.clock(r, hist, today)
        if c["state"] == "stuck":
            stuck.append((r, c, (day - workflow.date(c["due"])).days))
    stuck.sort(key=lambda x: -x[2])
    interviews = []
    for r in rows:
        if r.get("status") not in workflow.INTERVIEWS:
            continue
        c = workflow.clock(r, hist, today)
        if not c["booking"]:
            continue
        when, ahead = flow_html.interview_when(c["booking"], today)
        days = (workflow.date(c["booking"]["date"]) - day).days
        if ahead and days <= 7:
            interviews.append((flow_html.interview_sort(c["booking"]), r, c, when, days))
    interviews.sort(key=lambda x: x[0])
    return {"today": day.isoformat(), "apply": apply_, "referral": referral, "stuck": stuck,
            "interviews": [(r, c, when, days, list(stories_for(r))) for _, r, c, when, days in interviews],
            "search": search and {"daily": search["daily"], "last": search["last"],
                                  "age": (day - workflow.date(search["last"])).days if search["last"] else None}}


def _role(row):
    return f"{row.get('company') or 'la empresa'} · {row.get('title') or 'sin título'}"


def _letters(n):
    """A, B … Z, AA, AB … ZZ: a visit can see 702 distinct roles, each with its own label."""
    return LETTERS[n] if n < len(LETTERS) else LETTERS[n // len(LETTERS) - 1] + LETTERS[n % len(LETTERS)]


class Labels:
    """«vacante A»… in order of first appearance; the only map back to the real names lives here, on screen."""

    def __init__(self):
        self.vacancies, self.people, self.known_people = {}, {}, {}

    def vacancy(self, row):
        if row["key"] not in self.vacancies and len(self.vacancies) < len(LETTERS) * (len(LETTERS) + 1):
            self.vacancies[row["key"]] = {"label": f"vacante {_letters(len(self.vacancies))}",
                                          "name": _role(row), "row": row}
        return self.vacancies.get(row["key"])

    def fork(self):
        """A copy a lookup labels through until its result is delivered; `adopt` takes it over then."""
        copy = Labels()
        copy.vacancies, copy.people, copy.known_people = dict(self.vacancies), dict(self.people), dict(self.known_people)
        return copy

    def prune(self, shown, base):
        """Forget the labels given since `base` whose own row was not delivered whole. `shown` is ({vacancy keys},
        {person labels}): what a quoted title or a note says about «vacante B» proves nothing about row B."""
        vacancies, people = shown
        for mine, before, keep in ((self.vacancies, base.vacancies, vacancies), (self.people, base.people, people)):
            for key in [k for k in mine if k not in before and k not in keep]:
                del mine[key]
        self.known_people = {k: v for k, v in self.known_people.items() if v in self.people or v in base.people}

    def adopt(self, other):
        for mine, theirs in ((self.vacancies, other.vacancies), (self.people, other.people),
                             (self.known_people, other.known_people)):
            mine.clear()
            mine.update(theirs)

    def known(self):
        """Every label this visit gave out: an answer may name only these, whatever the text sent says."""
        return {v["label"] for v in self.vacancies.values()} | set(self.people)

    def person_for(self, company, n):
        """The same label for the n-th contact of a company every time it is looked up in a visit."""
        key = (company or "").casefold(), n
        if key not in self.known_people:
            label = f"persona {len(self.people) + 1}"
            self.people[label] = f"tu contacto en {company or 'la empresa'}"
            self.known_people[key] = label
        return self.known_people[key]

    def person(self, row):
        label = f"persona {len(self.people) + 1}"
        self.people[label] = f"tu contacto en {row.get('company') or 'la empresa'}"
        return label


def labels_in(text):
    """The «vacante X» and «persona N» labels in `text`, capital first letter folded so «Vacante Z» is one too."""
    return {m[0].lower() + m[1:] for m in _VACANCY_REF.findall(text) + _PERSON_LABEL.findall(text)}


def _numbers(text):
    return {n.replace(",", ".") for n in _NUMBER.findall(text)}


def _allowed_labels(sent, known):
    """The labels the text sent names, and, when the visit's own map is given, only those it really assigned: a label
    that only the person's question mentioned («¿existe la vacante AAA?») is not one."""
    found = labels_in(sent)
    return found if known is None else found & known


_SENTENCE = re.compile(r"(?<=[.!?…])\s+")
_LIST_MARK = re.compile(r"^\s*(?:[-•*]|\d+[.)])\s+")


def verify_free(answer, sent, known=None):
    """-> (paragraphs kept, dropped count) for an answer in free text, as `verify` does for the fixed shape.

    A sentence stays only if every figure, «vacante X» and «persona N» in it appears in `sent` (the question, the
    earlier turns and every text a lookup returned); one with a link or markup is dropped too. A list number or
    bullet is not a figure of the answer. Markdown marks are removed, not trusted."""
    allowed_numbers, allowed_labels = _numbers(sent), _allowed_labels(sent, known)
    paragraphs, dropped = [], 0
    for line in re.sub(r"[*#`_]{1,3}", "", answer or "").splitlines():
        line = _LIST_MARK.sub("", line).strip()
        kept = []
        for sentence in _SENTENCE.split(line):
            sentence = " ".join(sentence.split())
            if not sentence:
                continue
            if (_LINK.search(sentence) or not _numbers(sentence) <= allowed_numbers
                    or not labels_in(sentence) <= allowed_labels):
                dropped += 1
            else:
                kept.append(sentence)
        if kept:
            paragraphs.append(" ".join(kept))
    return paragraphs, dropped
