"""One preparation page per interview. Writers need the app lock.

Pulls the bank (stories, questions, cases), the five-tap debriefs, local
recording feedback and the role's score. No model and no network here: the
same inputs always give the same page. The floor is the fixed-theme selection
from bank.preparation; when prep_llm has a reviewed, citation-verified answer
for the round, build() uses its questions and stories instead. Prep files are
created once and never overwritten, so edits made in Finder survive.
"""
import datetime as dt
import json
import math
import re
import zoneinfo

try:
    import applications as a
    import bank
    import documents
    import geography
    import interviews
    import providers
except ImportError:
    from tooling import applications as a, bank, documents, geography, interviews, providers

ROUNDS = {"Phone Screen": "screen", "Technical": "tecnica", "Onsite": "final"}
ROUND_ES = {"Phone Screen": "Primera llamada", "Technical": "Técnica", "Onsite": "Final"}
LABELS = {"liderazgo": "Liderazgo", "conflicto": "Conflicto y desacuerdos", "datos": "Planeación con datos",
          "fracaso": "Aprender de un error", "ambiguedad": "Ambigüedad", "influencia": "Influencia y directivos",
          "cliente": "Trato con clientes", "automatizacion": "Automatización"}
ASK = {"datos": "¿Qué decisión de planeación les cuesta más hoy y con qué datos la toman?",
       "liderazgo": "¿Cómo está formado el equipo y qué esperan de quien lo lidere?",
       "conflicto": "¿Cómo resuelven los desacuerdos entre áreas cuando chocan las prioridades?",
       "fracaso": "¿Qué proyecto reciente no salió como esperaban y qué cambiaron después?",
       "ambiguedad": "¿Qué parte del puesto está menos definida hoy?",
       "influencia": "¿Con qué directivos trabajaría más y cómo se toman las decisiones?",
       "cliente": "¿Cómo miden el éxito con los clientes en este puesto?",
       "automatizacion": "¿Qué procesos quieren automatizar primero y qué lo frena hoy?"}
# Practicar asks each fixed theme as a spoken question, in these fixed words (no model writes them).
SPOKEN = {"liderazgo": "Cuéntame de una vez que lideraste un cambio difícil.",
          "conflicto": "Cuéntame de un desacuerdo serio con una persona o un área y cómo lo resolviste.",
          "datos": "Cuéntame de una decisión que tomaste con datos y qué cambió gracias a ella.",
          "fracaso": "Cuéntame de un error tuyo que tuvo consecuencias y qué aprendiste.",
          "ambiguedad": "Cuéntame de una vez que tuviste que avanzar sin tener claro qué se esperaba de ti.",
          "influencia": "Cuéntame de una vez que convenciste a un directivo que pensaba distinto.",
          "cliente": "Cuéntame de una vez que atendiste a un cliente difícil y cómo terminó.",
          "automatizacion": "Cuéntame de un proceso que automatizaste y qué resultado dio."}
GENERIC_ASK = ("¿Cómo se ve el éxito a los 90 días?", "¿Cuál es el siguiente paso y cuándo esperan decidir?")
# Score dimensions an interview can address; geography and pay are not rehearsed.
PREPARABLE = {"skills": "Habilidades", "title": "Título", "seniority": "Nivel", "sector": "Sector"}
WEEKDAYS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
REVIEW_MINUTES = 120  # the one-screen review offers itself from two hours before (ux2-repaso A)
OPENING_WORDS = 75  # about 30 seconds said aloud
SUMMARY_HEADINGS = ("resumen", "perfil", "summary", "profile", "acerca de mi", "about")


def round_for(row, chosen=""):
    if chosen in ROUNDS:
        return chosen
    status = row.get("status") or ""
    return status if status in ROUNDS else "Phone Screen"


def jd_lines(jd):
    body = (jd or "").split("\n---\n", 1)[-1]
    out = []
    for line in body.splitlines():
        for part in re.split(r"(?<=[.;!?])\s+", line):
            part = re.sub(r"^[\s>*•\-#\d.)]+", "", part).strip()
            if 12 <= len(part) <= 300:
                out.append(part)
    return out


def assess(jd, required):
    """Theme -> the first JD line that asks for it, quoted verbatim."""
    lines = jd_lines(jd)
    out = []
    for theme in required:
        quote = next((line for line in lines if any(w in bank.norm(line) for w in bank.THEMES[theme])), "")
        out.append({"theme": theme, "label": LABELS[theme], "quote": quote})
    return out


def weak_dimension(result):
    if not result or not result.get("fractions"):
        return None
    fractions, maxima = result["fractions"], result.get("dim_max") or {}
    ratios = [(float(fractions.get(d, 0)) / float(maxima.get(d) or 1), d) for d in PREPARABLE if maxima.get(d)]
    if not ratios:
        return None
    ratio, dim = min(ratios)
    if ratio >= 0.6:
        return None
    return {"dimension": dim, "label": PREPARABLE[dim], "value": float(fractions.get(dim, 0)), "max": float(maxima[dim])}


def _agenda_path(row):
    root = documents.role_root(row)
    return a._inside(root / "Prep" / ".agenda.json", root)


def agenda(row):
    try:
        path = _agenda_path(row)
    except ValueError:
        return {}
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def check_agenda(round_name, day, time, zone):
    """Raise ValueError, with what to fix, unless these are a real round, date, time and zone; writes nothing."""
    if round_name not in ROUNDS:
        raise ValueError("Elige la ronda de la entrevista.")
    try:
        dt.date.fromisoformat(day)
        dt.time.fromisoformat(time)
        zoneinfo.ZoneInfo(zone)
    except (ValueError, TypeError, zoneinfo.ZoneInfoNotFoundError):
        raise ValueError("Revisa la fecha, la hora y la zona horaria (por ejemplo Europe/Madrid).") from None
    if zone not in zoneinfo.available_timezones():
        raise ValueError("Esa zona horaria no existe en este Mac.")


def set_agenda(row, round_name, day, time, zone):
    check_agenda(round_name, day, time, zone)
    data = agenda(row)
    data[round_name] = {"date": day, "time": time[:5], "zone": zone}
    bank.private_write(_agenda_path(row), json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


def starts(entry):
    zone = zoneinfo.ZoneInfo(entry["zone"])
    return dt.datetime.combine(dt.date.fromisoformat(entry["date"]), dt.time.fromisoformat(entry["time"]), zone)


def when(entry, local=None):
    """'jue 17 dic, 16:00 Madrid (09:00 tu hora)' from an agenda entry."""
    if not entry:
        return ""
    start, city = starts(entry), geography.zone_name(entry["zone"])
    text = f"{WEEKDAYS[start.weekday()]} {start.day} {MONTHS[start.month - 1]}, {start:%H:%M} {city}"
    mine = start.astimezone(local) if local else start.astimezone()
    if mine.utcoffset() != start.utcoffset():
        same_day = mine.date() == start.date()
        text += f" ({mine:%H:%M} tu hora{'' if same_day else ', ' + WEEKDAYS[mine.weekday()] + ' ' + str(mine.day)})"
    return text


def relative(entry, now):
    """'Mañana · 10:00' on the reader's clock (`now` is aware); a short date beyond yesterday or tomorrow."""
    mine = starts(entry).astimezone(now.tzinfo)
    day = {0: "Hoy", 1: "Mañana", -1: "Ayer"}.get((mine.date() - now.date()).days)
    return f"{day or f'{WEEKDAYS[mine.weekday()]} {mine.day} {MONTHS[mine.month - 1]}'} · {mine:%H:%M}"


def minutes_until(entry, now):
    return math.ceil((starts(entry) - now).total_seconds() / 60)


def countdown(minutes):
    """«En 3 días 19 h» from a day ahead, «En 2 h 5 min» within it. prep_ui.SCRIPT's countdown() ticks the same words."""
    if minutes <= 0:
        return "Ya empezó"
    days, rest = divmod(minutes, 24 * 60)
    hours, rest = divmod(rest, 60)
    if days:
        return f"En {days} {'día' if days == 1 else 'días'}" + (f" {hours} h" if hours else "")
    return f"En {rest} min" if not hours else f"En {hours} h" + (f" {rest} min" if rest else "")


def review_due(entry, now):
    """The review screen offers itself from REVIEW_MINUTES before the start until the start."""
    return bool(entry) and 0 < minutes_until(entry, now) <= REVIEW_MINUTES


def build(row, round_name, jd="", result=None, records=None, debriefs=None, lessons=None, schedule=None, likely=None,
          claude=None):
    """`claude` is prep_llm.review(): with verified questions, they replace the fixed-theme selection."""
    records = bank.library() if records is None else records
    debriefs = interviews.records(row["key"]) if debriefs is None else debriefs
    chosen = bank.preparation(row, jd, records)
    company = bank.norm(row.get("company", ""))
    stories = []
    for story in chosen["stories"]:
        told = [u for u in story.get("uses") or [] if bank.norm(u.get("company", "")) == company]
        stories.append({**story, "covers": [LABELS[t] for t in story.get("themes", []) if t in chosen["themes"]],
                        "told_here": told})
    asked_here = [r for r in records if r["kind"] == "question" and bank.norm(r.get("company", "")) == company]
    rehearse = asked_here + [q for q in chosen["questions"] if q not in asked_here]
    previous = [{"stage": ROUND_ES.get(d["stage"], d["stage"]), "date": d["saved_on"], "mood": d["mood"],
                 "question": d["question"], "lesson": interviews.LESSONS.get(d["weakness"], d["weakness"])}
                for d in debriefs]
    ask = [ASK[t] for t in chosen["themes"] if t in ASK][:2]
    ask += list(GENERIC_ASK)[:3 - len(ask)]
    out = {"key": row["key"], "company": row.get("company") or "", "title": row.get("title") or "",
           "round": round_name, "round_label": ROUND_ES[round_name], "schedule": schedule or {},
           "assess": assess(jd, chosen["themes"]), "stories": stories, "gaps": [LABELS[t] for t in chosen["gaps"]],
           "weak": weak_dimension(result), "previous": previous, "lessons": list(lessons or []),
           "rehearse": rehearse[:8], "asked_here": len(asked_here), "cases": chosen["cases"], "ask": ask,
           "likely": list(likely or []), "unanswered": [], "claude": None}
    if claude and claude.get("questions"):
        out.update(_claude(claude, company, asked_here))
    return out


def _claude(review, company, asked_here):
    """The page parts that come from the model's verified answer instead of the fixed themes."""
    pairs, cited = review["questions"], {}
    for q in pairs:
        record = q["story_record"]
        if record:
            cited.setdefault(record["id"], {**record, "answers": []})["answers"].append(q["question"])
    stories = [{**r, "told_here": [u for u in r.get("uses") or [] if bank.norm(u.get("company", "")) == company]}
               for r in cited.values() if r["kind"] == "story"]
    saved = review["result"]
    return {"assess": [{"theme": "", "label": "", "quote": quote}
                       for quote in dict.fromkeys(q["jd_quote"] for q in pairs if q["source"] == "vacante")],
            "stories": stories, "cases": [r for r in cited.values() if r["kind"] == "case"], "gaps": [],
            "unanswered": [q["question"] for q in pairs if q["status"] == "none"],
            "rehearse": asked_here[:8], "likely": [],
            "claude": {"pairs": pairs, "model": saved.get("model", ""), "created": saved.get("created", ""),
                       "company": providers.PROVIDERS.get(saved.get("provider"), {}).get("company", ""),
                       "by": providers.PROVIDERS.get(saved.get("provider"), {}).get("label", "").split(" · ")[-1],
                       "stale": review["stale"], "dropped": len(review["dropped"])}}


def plan(prep):
    """One list, question -> story, shared by the Plan, Practicar and Repaso views.

    With a verified Claude answer it is that answer's pairs, most likely first.
    Otherwise it is what the posting assesses (each fixed theme with its JD line
    and the first chosen story that covers it), then the bank questions to
    rehearse and the traced draft questions, each with the first chosen story
    that shares a theme. `status`: ok | none (no story fits) | dropped. `say` is the question as it is asked aloud in
    Practicar: a fixed theme's spoken wording (SPOKEN), otherwise the question itself.
    """
    company = bank.norm(prep["company"])

    def item(ask, quote="", story=None, title="", **extra):
        told = [u.get("date", "") for u in (story or {}).get("uses") or [] if bank.norm(u.get("company", "")) == company]
        return {"ask": ask, "quote": quote, "story": story, "title": title or (story or {}).get("title", ""),
                "status": "ok" if story or title else "none", "story_quote": "", "problem": "", "bank": "",
                "source": "vacante", "url": "", "say": ask,
                "theme": False, "asked_here": False, "told": max(told, default=""), **extra}
    c = prep["claude"]
    if c:
        return [{**item(q["question"], q["jd_quote"], q["story_record"] if q["status"] == "ok" else None),
                 "status": q["status"], "story_quote": q.get("story_quote", "") if q["status"] == "ok" else "",
                 "problem": q.get("problem", ""), "bank": (q["bank_record"] or {}).get("title", ""),
                 "source": q["source"], "url": q.get("url", "")}
                for q in c["pairs"]]
    stories, used = prep["stories"], set()

    def pick(fits):
        """The first fitting story not yet in the list, so the plan rehearses several; else the first fitting one."""
        fitting = [s for s in stories if fits(s)]
        story = next((s for s in fitting if s["id"] not in used), fitting[0] if fitting else None)
        used.update([story["id"]] if story else [])
        return story
    out = [item(x["label"], x["quote"], pick(lambda s: x["label"] in s["covers"]), theme=True,
                 say=SPOKEN.get(x["theme"], x["label"])) for x in prep["assess"]]
    out += [item(q["title"], story=pick(lambda s: set(s.get("themes", [])) & set(q.get("themes", []))),
                 asked_here=i < prep["asked_here"]) for i, q in enumerate(prep["rehearse"])]
    out += [item(q["question"], q.get("jd_quote", ""), title=q.get("story_title", "")) for q in prep["likely"]]
    return out


def figure(story):
    """The line to close a story with: its result, preferring one with a number; '' when it has neither."""
    body = (story or {}).get("body") or ""
    sentences = [re.sub(r"^[-*•\s]*(?:[^\W\d_]{2,14}\s?)?:\s*", "", part).strip(" *")
                 for line in body.splitlines() for part in re.split(r"(?<=[.;!?])\s+", line.strip()) if part.strip()]
    results = [re.sub(r"^[-*•\s]*(?:result(?:ado)?s?|outcome)\s*:\s*", "", line.strip(), flags=re.I).strip(" *")
               for line in body.splitlines() if re.match(r"^[-*•\s]*(?:result(?:ado)?s?|outcome)\s*:", line.strip(), re.I)]
    numbered = [x for x in results + sentences if re.search(r"\d", x)]
    found = (numbered or results or [""])[0]
    found = found[:1].upper() + found[1:]
    return found if len(found) <= 160 else found[:159].rsplit(" ", 1)[0] + "…"


def opening(markdown_text):
    """About 30 spoken seconds from a CV's summary paragraph; '' when it has none.

    Prefers the first paragraph under a summary heading (Resumen, Perfil, Summary...),
    else the first prose paragraph that is not a heading, list, table or contact line.
    """
    blocks, heading = [], ""
    for block in re.split(r"\n\s*\n", markdown_text or ""):
        block = block.strip()
        if block.startswith("#"):
            heading, block = block.splitlines()[0].lstrip("#").strip(), "\n".join(block.splitlines()[1:]).strip()
        if block and not re.match(r"^([-*+|>]|\d+[.)])", block) and not re.search(r"@|https?://|\|", block):
            blocks.append((heading, re.sub(r"[*_`]+", "", " ".join(block.split()))))
    chosen = next((text for head, text in blocks if any(bank.norm(head).startswith(h) for h in SUMMARY_HEADINGS)), None)
    chosen = chosen or next((text for _, text in blocks if len(text.split()) >= 12), "")
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+", chosen):
        if out and len(" ".join(out + [sentence]).split()) > OPENING_WORDS:
            break
        out.append(sentence)
    words = " ".join(out).split()
    return " ".join(words) if len(words) <= OPENING_WORDS else " ".join(words[:OPENING_WORDS]) + "…"


def master_opening():
    try:
        return opening(a._inside(documents.CV_ROOT / "maestro.md", documents.CV_ROOT).read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return ""


def review(prep, plan_items, opener=""):
    """The one-hour-before screen, built only from what is already prepared: no model, no network."""
    seen, stories = set(), []
    planned = [(x["story"], x["title"]) for x in plan_items if x["status"] == "ok"]
    for story, title in planned + [(s, s["title"]) for s in prep["stories"]]:
        key = (story or {}).get("id") or title
        if key and key not in seen:
            seen.add(key)
            stories.append({"title": title, "figure": figure(story), "verified": bool((story or {}).get("numbers_verified"))})
    lesson = prep["previous"][-1]["lesson"] if prep["previous"] else (prep["lessons"] or [""])[0]
    return {"opening": opener, "stories": stories[:3], "lesson": lesson, "ask": prep["ask"],
            "lesson_from": "previous" if prep["previous"] else "recording" if lesson else ""}


NO_STORY = "sin historia que encaje: considera preparar una."


def answer(q):
    """How one verified question is answered: the cited story, an abstention, or a discarded citation."""
    if q["status"] == "ok":
        return f"{q['story_record']['title']} · «{q['story_quote']}»"
    return NO_STORY[0].upper() + NO_STORY[1:] if q["status"] == "none" else q["problem"]


def cited_from(q):
    """Where a verified question's quote comes from, as the study copy names it: «vacante», «lo que pegaste» or
    «página de la empresa (address)»."""
    if q.get("source") == "consejos":
        return "lo que pegaste"
    return f"página de la empresa ({q['url']})" if q.get("source") == "empresa" else "vacante"


def source_note(prep):
    c = prep["claude"]
    if not c:
        return "Selección por temas fijos del texto de la vacante, sin modelo de lenguaje; revisa el ajuste antes de ensayar."
    return (f"Preguntas e historias elegidas por {c['model']} ({c['company']}) entre todo tu banco el {c['created']}; "
            "la app verificó cada cita contra tu banco y la vacante. Revisa el ajuste antes de ensayar.")


def markdown(prep, local=None):
    lines = [f"# Preparación · {prep['company']} · {prep['round_label']}", "", f"Puesto: {prep['title']}"]
    if prep["schedule"]:
        lines.append(f"Cuándo: {when(prep['schedule'], local)}")
    lines += ["", "## Lo que van a evaluar"]
    lines += ["- " + " · ".join(filter(None, (x["label"], x["quote"] and f"«{x['quote']}»"))) for x in prep["assess"]]
    lines += ["", "## Prepara esto"]
    if prep["weak"]:
        w = prep["weak"]
        lines.append(f"- Tu puntaje marcó {w['label']} ({w['value']:g}/{w['max']:g}): lleva un ejemplo concreto.")
    lines += [f"- Falta una historia de {gap}." for gap in prep["gaps"]]
    lines += [f"- «{q}»: {NO_STORY}" for q in prep["unanswered"]]
    if prep["previous"]:
        last = prep["previous"][-1]
        lines.append(f"- De tu {last['stage'].lower()} ({last['date']}): {last['lesson']}")
    lines += [f"- {point}" for point in prep["lessons"]]
    if prep["claude"]:
        lines += ["", f"## Preguntas probables · {prep['round_label']}"]
        for q in prep["claude"]["pairs"]:
            lines += [f"- {q['question']}", f"  ← {cited_from(q)}: «{q['jd_quote']}»", f"  → {answer(q)}"]
    lines += ["", "## Tus historias"]
    for story in prep["stories"]:
        covers = ("responde: " + "; ".join(f"«{q}»" for q in story["answers"]) if prep["claude"]
                  else "cubre: " + (", ".join(story["covers"]) or "tema afín"))
        lines.append(f"- {story['title']} · {covers}" + ("" if story.get("numbers_verified") else " · cifras por verificar"))
    if prep["rehearse"] or not prep["claude"]:
        lines += ["", "## Preguntas para ensayar"] + [f"- {q['title']}" for q in prep["rehearse"]]
    if prep["likely"]:
        lines += ["", "## Preguntas probables (borrador verificado)"]
        lines += [f"- {q['question']}" + (f" · «{q['jd_quote']}»" if q.get("jd_quote") else "") for q in prep["likely"]]
    lines += ["", "## Pregúntales"] + [f"- {q}" for q in prep["ask"]]
    lines += ["", source_note(prep)]
    return "\n".join(lines) + "\n"


def save(row, prep, today, local=None):
    """Create Prep/<date>_<round>.md once, with its PDF; an existing file is never replaced."""
    root = documents.role_root(row)
    day = (prep["schedule"] or {}).get("date") or today
    relative = f"Prep/{day}_{ROUNDS[prep['round']]}.md"
    target = a._inside(root / relative, root)
    created = documents._new(target, markdown(prep, local).encode())
    documents.ensure_pdfs(root, only=[target])
    return relative, created
