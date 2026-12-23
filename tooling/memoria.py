"""Hunter's memory of the person's profile: what they said, topic by topic, and the notes they confirmed.

The private file `data/memoria/perfil.json` holds, per topic, the person's own messages with their dates and the notes
they confirmed (the text and the exact words it quotes). Hunter's lines are never stored: they come from the topic.
Everything here is local code and no model reads anything: the numbers (minimum salary, how new a role must be) are
read from the person's words by `evaluate`, never by a model. A message is written before anything is answered,
so a refused number loses nothing; callers hold the app lock around each read-change-write.
"""
import json
import os
import re

try:
    import discover
    import state_file
    import survey
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, state_file, survey

PATH = os.environ.get("MEMORIA_PATH") or os.path.join(discover.ROOT, "data", "memoria", "perfil.json")
TOPICS = ("do", "avoid", "strengths", "learn", "level", "salary", "places", "public")
TOPIC_ES = {"do": "Lo que quieres hacer", "avoid": "Lo que quieres evitar", "strengths": "En qué eres fuerte",
            "learn": "Lo que quieres aprender", "level": "Nivel y títulos", "salary": "Sueldo mínimo",
            "places": "Modalidad y lugares", "public": "Cómo presentarte"}
STEPS = {"learn": ("text", "new"), "salary": ("salary",)}  # every other topic is one «text» step
QUESTIONS = {
    ("do", "text"): "¿Qué quieres hacer en tu próximo trabajo? Cuéntamelo con tus palabras.",
    ("avoid", "text"): "¿Qué quieres evitar?",
    ("strengths", "text"): "¿En qué eres fuerte?",
    ("learn", "text"): "¿Qué quieres aprender?",
    ("learn", "new"): "¿Cuánto de un puesto quieres que sea nuevo para ti?",
    ("level", "text"): "¿Qué nivel y títulos aceptarías? Por ejemplo «senior» o «lead».",
    ("salary", "salary"): "¿Cuál es el sueldo mínimo con el que aceptarías? Dime el monto, si es al mes o al año, y la moneda.",
    ("places", "text"): "¿Cómo quieres trabajar y dónde? Remoto, híbrido o presencial, y las ciudades.",
    ("public", "text"): "¿Cómo quieres presentarte en público? Dime en una o dos frases lo que quieres que sepan de ti.",
}
SALARY_RULE = ("Dime un solo monto y si es al mes o al año, por ejemplo «45 mil al mes». Sin moneda cuento pesos; "
               "para dólares escribe «dólares» o «USD». Va de 1 a 100 millones al año.")
# The three answers offered to the novelty question and the percentage each one stands for. Only code maps them: the
# person picks a word and the note keeps that percentage, read as any typed number is (`parse_new`).
NEW_CHOICES = (("conocido", "Casi todo conocido", 20), ("mitad", "Mitad y mitad", 50), ("nuevo", "Mucho nuevo", 80))
NEW_RULE = "Dime un solo número entre 5 y 95: el porcentaje de un puesto que debe ser nuevo para ti."
MAX_YEARLY = 100_000_000
MODE_WORDS = {"remoto": "remoto", "remota": "remoto", "híbrido": "hibrido", "hibrido": "hibrido",
              "híbrida": "hibrido", "presencial": "presencial"}

_NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)\s*(millones|mill[oó]n|mil|k)?\b", re.I)
_MONTHLY = re.compile(r"\b(al mes|mensual(?:es)?|por mes|monthly)\b")
_YEARLY = re.compile(r"\b(al año|anual(?:es)?|por año|yearly)\b")
_USD = re.compile(r"\b(usd|dólares|dolares|dlls|dls)\b|us\$")
_MXN = re.compile(r"\b(mxn|pesos|mx)\b")
_NO_MINIMUM = re.compile(r"\b(sin mínimo|sin minimo|no importa|ninguno|ninguna|no tengo)\b")
# The rules look for each level and place item, as written, inside a posting, so «Senior o lead» is two items. A level
# keeps «y»: it joins the words of one title («Analista de compras y abastecimiento»), and a split-off «abastecimiento»
# would score every title holding it; a place list fails a posting that holds none of its items, so it splits there too.
_SPLIT = {"level": re.compile(r"[\n,;/]+|\s+[ou]\s+", re.I), "places": re.compile(r"[\n,;/]+|\s+[oyue]\s+", re.I)}
# «Híbrido en CDMX»: how they want to work and the word tying it to the place come before the place, never in it.
_PLACE_LEAD = re.compile(r"^(?:(?:" + "|".join(MODE_WORDS) + r"|en|desde)\s+)+", re.I)
SUFFIX = {"mil": 1_000, "k": 1_000, "millón": 1_000_000, "millon": 1_000_000, "millones": 1_000_000}


class Rule(ValueError):
    """A number Hunter could not read: the message is the rule, said to the person."""


def steps(topic):
    return STEPS.get(topic, ("text",))


def _numbers(text):
    """[(value, had_suffix)] for each figure in `text`; «45 mil» and «540,000» are single figures."""
    found = []
    for m in _NUMBER.finditer(text):
        raw, suffix = m.group(1), (m.group(2) or "").lower()
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
            value = float(re.sub(r"[.,]", "", raw))
        else:
            value = float(raw.replace(",", "."))
        found.append((value * SUFFIX.get(suffix, 1), bool(suffix)))
    return found


def parse_salary(text):
    """-> {"yearly": amount, "currency": "MXN"|"USD"} from words like «45 mil al mes»; Rule when unreadable."""
    low = text.lower()
    if _NO_MINIMUM.search(low):
        return {"yearly": 0, "currency": survey.CURRENCIES[0]}
    figures = _numbers(low)
    monthly, yearly = bool(_MONTHLY.search(low)), bool(_YEARLY.search(low))
    usd, mxn = bool(_USD.search(low)), bool(_MXN.search(low))
    if len(figures) != 1 or monthly == yearly or (usd and mxn):
        raise Rule(SALARY_RULE)
    amount = figures[0][0] * (12 if monthly else 1)
    if not 1 <= amount <= MAX_YEARLY:
        raise Rule(SALARY_RULE)
    return {"yearly": int(amount) if float(amount).is_integer() else round(amount, 2),
            "currency": "USD" if usd else survey.CURRENCIES[0]}


def parse_new(text):
    """-> {"new": 5..95}; Rule when there is no single figure in range."""
    figures = _numbers(text.lower())
    if len(figures) != 1 or figures[0][1] or not 5 <= figures[0][0] <= 95:
        raise Rule(NEW_RULE)
    value = figures[0][0]
    return {"new": int(value) if value.is_integer() else value}


def choice_text(key):
    """The percentage a novelty option stands for, as the words that `parse_new` reads; ValueError for an unknown option."""
    for name, _, percent in NEW_CHOICES:
        if name == key:
            return str(percent)
    raise ValueError("Elige una de las tres opciones o escribe otro número.")


def parse_mode(text):
    """-> {"mode": ...} when the words name exactly one way of working, else {}."""
    modes = {MODE_WORDS[w] for w in re.findall(r"[\wáéíóú]+", text.lower()) if w in MODE_WORDS}
    return {"mode": modes.pop()} if len(modes) == 1 else {}


def evaluate(topic, step, text):
    """The value code reads from the person's words at this step (None for plain text). Raises Rule."""
    if not text.strip():
        raise Rule("Escríbeme algo, aunque sea corto.")
    if step == "salary":
        return parse_salary(text)
    if step == "new":
        return parse_new(text)
    if topic == "places":
        return parse_mode(text) or None
    return None


def _empty():
    return {"version": 1, "next": 1, "imported": None,
            "topics": {t: {"messages": [], "notes": []} for t in TOPICS}}


def _from_saved(saved):
    mem = _empty()
    for key in ("next", "imported"):
        mem[key] = saved.get(key, mem[key])
    for topic in TOPICS:
        got = (saved.get("topics") or {}).get(topic) or {}
        for part in ("messages", "notes"):
            mem["topics"][topic][part] = [x for x in got.get(part) or [] if isinstance(x, dict)]
    return mem


def load():
    """The memory, with every topic present. A missing file is empty; an existing file that
    cannot be read or parsed raises state_file.Unreadable, never an empty memory to write back."""
    return _from_saved(state_file.read(PATH, {}))


def load_for_write():
    """The memory for a write path: a file that fails to parse is moved aside and an empty memory starts."""
    return _from_saved(state_file.read_for_write(PATH, {}))


def save(mem):
    state_file.write(PATH, json.dumps(mem, ensure_ascii=False, indent=2))


def shown():
    """The memory for a read-only page: an unreadable file shows as empty, and no page writes it."""
    try:
        return load()
    except state_file.Unreadable:
        return _empty()


def shown_open(today):
    """open_memory for a read-only page: an unreadable file shows as empty without importing or saving."""
    try:
        return open_memory(today)
    except state_file.Unreadable:
        return _empty(), False


def _new_id(mem, prefix):
    n = mem["next"] if isinstance(mem["next"], int) else 1
    mem["next"] = n + 1
    return f"{prefix}{n}"


def _import_survey(mem, today):
    """The old survey, once: each answer becomes a message and the note that confirms it, saying where it came from."""
    old = survey.load()
    count = 0

    def add(topic, step, text, value=None):
        nonlocal count
        mid = _new_id(mem, "m")
        mem["topics"][topic]["messages"].append({"id": mid, "step": step, "at": today, "text": text, "source": "encuesta"})
        mem["topics"][topic]["notes"].append({"id": _new_id(mem, "n"), "kind": step, "from": mid, "at": today,
                                              "text": text, "quote": text, "value": value})
        count += 1
    for topic in ("do", "avoid", "strengths", "learn", "level"):
        if old.get(topic):
            add(topic, "text", old[topic])
    if old.get("new") is not None:
        add("learn", "new", f"{old['new']}", {"new": old["new"]})
    if old.get("salary"):
        add("salary", "salary", f"{old['salary']:,.0f} {old.get('currency') or survey.CURRENCIES[0]} al año",
            {"yearly": old["salary"], "currency": old.get("currency") or survey.CURRENCIES[0]})
    if old.get("places") or old.get("mode"):
        add("places", "text", old.get("places") or old["mode"], {"mode": old["mode"]} if old.get("mode") else None)
    mem["imported"] = {"at": today, "notes": count}


def open_memory(today, for_write=False):
    """-> (memory, imported_now): the memory with the old survey brought in once; saved only when it brought something."""
    mem = load_for_write() if for_write else load()
    if mem["imported"] is not None:
        return mem, False
    if not survey.load():
        return mem, False
    _import_survey(mem, today)
    save(mem)
    return mem, True


def add_message(topic, step, text, today):
    """Write what the person said before anything is answered. -> the message id."""
    if topic not in TOPICS or step not in steps(topic):
        raise ValueError("Ese tema no existe.")
    mem, _ = open_memory(today, for_write=True)
    if mem["imported"] is None:
        mem["imported"] = {"at": today, "notes": 0}
    mid = _new_id(mem, "m")
    mem["topics"][topic]["messages"].append({"id": mid, "step": step, "at": today, "text": text.strip()})
    save(mem)
    return mid


def _note_of(mem, topic, step):
    return next((n for n in mem["topics"][topic]["notes"] if n.get("kind") == step), None)


def unconfirmed(mem, topic, step):
    """The person's latest message at this step that no note came from, or None."""
    if _note_of(mem, topic, step):
        return None
    said = [m for m in mem["topics"][topic]["messages"] if m.get("step") == step]
    return said[-1] if said else None


def confirm(mem, topic, message_id):
    """Turn the message into a note: the person's words as written, and the value code reads from them."""
    message = next((m for m in mem["topics"].get(topic, {"messages": []})["messages"] if m.get("id") == message_id), None)
    if message is None or _note_of(mem, topic, message["step"]):
        raise ValueError("No encuentro lo que dijiste; escríbelo otra vez.")
    value = evaluate(topic, message["step"], message["text"])
    mem["topics"][topic]["notes"].append({"id": _new_id(mem, "n"), "kind": message["step"], "from": message["id"],
                                          "at": message["at"], "text": message["text"], "quote": message["text"],
                                          "value": value})
    save(mem)


def confirm_proposed(mem, topic, text, quote):
    """Save a note Hunter proposed through a model: `text` is his short wording and `quote` the person's own words.

    The quote must be a piece of something the person wrote for this topic, exactly as written; a note whose quote is
    not there is refused, so the memory never holds words nobody said. Only free-text steps take proposed notes."""
    message = next((m for m in reversed(mem["topics"].get(topic, {"messages": []})["messages"])
                    if quote and quote in m["text"] and m.get("step") == "text"), None)
    clean = " ".join(str(text).split())
    if message is None or not clean or any(n["text"] == clean for n in mem["topics"][topic]["notes"]):
        raise ValueError("No encuentro esas palabras en lo que dijiste; no anoté nada.")
    mem["topics"][topic]["notes"].append({"id": _new_id(mem, "n"), "kind": "text", "from": message["id"],
                                          "at": message["at"], "text": clean, "quote": quote, "value": None})
    save(mem)


def is_done(mem, topic):
    return all(_note_of(mem, topic, s) for s in steps(topic))


def pending(mem):
    return [t for t in TOPICS if not is_done(mem, t)]


def current(mem, skipped=()):
    """(topic, step) Hunter asks next: the first pending topic the person has not skipped this visit, else None."""
    for topic in pending(mem):
        if topic not in skipped:
            return topic, next(s for s in steps(topic) if not _note_of(mem, topic, s))
    return None


def covered(mem):
    return sum(1 for t in TOPICS if mem["topics"][t]["notes"])


def notes(mem):
    """[(topic, note)] in topic order."""
    return [(t, n) for t in TOPICS for n in mem["topics"][t]["notes"]]


def correct_note(mem, note_id, text, today):
    """Replace a note's words with what the person writes now, kept as a new message too."""
    for topic in TOPICS:
        for n in mem["topics"][topic]["notes"]:
            if n.get("id") == note_id:
                value = evaluate(topic, n["kind"], text)
                mid = _new_id(mem, "m")
                mem["topics"][topic]["messages"] = [m for m in mem["topics"][topic]["messages"] if m.get("id") != n.get("from")]
                mem["topics"][topic]["messages"].append({"id": mid, "step": n["kind"], "at": today, "text": text.strip()})
                n.update({"from": mid, "at": today, "text": text.strip(), "quote": text.strip(), "value": value})
                save(mem)
                return
    raise ValueError("No encuentro esa nota.")


def erase_note(mem, note_id):
    for topic in TOPICS:
        t = mem["topics"][topic]
        gone = [n for n in t["notes"] if n.get("id") == note_id]
        if gone:
            t["notes"] = [n for n in t["notes"] if n.get("id") != note_id]
            t["messages"] = [m for m in t["messages"] if m.get("id") != gone[0].get("from")]
            save(mem)
            return
    raise ValueError("No encuentro esa nota.")


def erase_message(mem, topic, message_id):
    """Forget something the person said that no note came from."""
    t = mem["topics"].get(topic)
    if t is None or any(n.get("from") == message_id for n in t["notes"]):
        raise ValueError("No encuentro ese mensaje.")
    t["messages"] = [m for m in t["messages"] if m.get("id") != message_id]
    save(mem)


def public_path():
    """The public profile's private file, beside the memory so one move or erase covers both."""
    return os.path.join(os.path.dirname(PATH), "perfil_publico.json")


def erase_all():
    """Delete the memory, the public profile drafted from it and the old survey it brought in, so nothing the person said stays behind."""
    for path in (PATH, public_path(), survey.PATH):
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def _items(text, topic):
    split = topic in _SPLIT
    out, seen = [], set()
    for raw in _SPLIT.get(topic, re.compile(r"\n+")).split(text):
        item = raw.strip()
        if topic == "places":
            item = _PLACE_LEAD.sub("", item)
        if split and item.lower() in MODE_WORDS:
            continue
        if item and item.lower() not in seen:
            seen.add(item.lower())
            out.append(item)
    return out


def answers(mem):
    """The survey answers the confirmed notes make, as `survey.clean` would give them; None with no notes."""
    if not notes(mem):
        return None
    out = {}
    for name in survey.TEXT_FIELDS:
        # Level and places become one title, level or place per line, as the profile's lists hold them: pieces of the
        # person's own words, never Hunter's wording.
        field = "quote" if name in ("level", "places") else "text"
        texts = [n.get(field) or n["text"] for n in mem["topics"][name]["notes"] if n["kind"] == "text"]
        out[name] = "\n".join(i for t in texts for i in _items(t, name))
    values = [n["value"] or {} for t, n in notes(mem)]
    out["new"] = next((v["new"] for v in reversed(values) if "new" in v), None)
    out["salary"] = next((v["yearly"] for v in reversed(values) if "yearly" in v), 0)
    out["currency"] = next((v["currency"] for v in reversed(values) if "currency" in v), survey.CURRENCIES[0])
    out["mode"] = next((v["mode"] for v in reversed(values) if "mode" in v), "")
    return out
