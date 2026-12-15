#!/usr/bin/env python3
"""Writes the newest stable release's version, date and dmg sizes into the two download pages.

    gh release view --json tagName,publishedAt,assets > release.json   # the latest stable release
    python3 tooling/pagina_datos.py release.json

Run by .github/workflows/pagina.yml before the site is published. The pages carry their values between comment
markers (<!--stable-->…<!--/stable-->, <!--fecha-->, <!--tam-apple-->, <!--tam-intel-->), so they read well when
nobody has run this. Nothing is written unless every marker of every page was found and every value could be
read, and a write that fails puts the first page back: a half-updated page, or a failure here, must never be the
reason the update lists under sitio/actualizaciones/ stay unpublished. The workflow treats a non-zero exit as
«keep the pages as committed».
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

SITIO = Path(__file__).resolve().parent.parent / "sitio"
PAGES = {"es": SITIO / "download" / "index.html", "en": SITIO / "en" / "download" / "index.html"}
ASSETS = {"tam-apple": "Hunter-apple-silicon.dmg", "tam-intel": "Hunter-intel.dmg"}
MONTHS = {
    "es": ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"),
    "en": ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
}


def day_text(day, lang):
    month = MONTHS[lang][day.month - 1]
    return f"{day.day} {month} {day.year}" if lang == "es" else f"{month} {day.day}, {day.year}"


def size_text(size):
    """Decimal megabytes, as GitHub and macOS show file sizes."""
    return f"{round(size / 1_000_000)} MB"


def values(release, lang):
    """marker -> text for one language, or a ValueError naming what the release lacks."""
    tag = release["tagName"]
    if not re.fullmatch(r"v\d+(\.\d+)*", tag):
        raise ValueError(f"not a stable tag: {tag}")
    day = dt.datetime.fromisoformat(release["publishedAt"].replace("Z", "+00:00")).date()
    sizes = {a["name"]: a["size"] for a in release["assets"]}
    out = {"stable": tag[1:], "fecha": day_text(day, lang)}
    for marker, name in ASSETS.items():
        if name not in sizes:
            raise ValueError(f"the release has no {name}")
        out[marker] = size_text(sizes[name])
    return out


def fill(page, new):
    for marker, text in new.items():
        page, n = re.subn(rf"<!--{marker}-->.*?<!--/{marker}-->", lambda _: f"<!--{marker}-->{text}<!--/{marker}-->", page)
        if n != 1:
            raise ValueError(f"marker {marker} appears {n} times")
    return page


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        release = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
        written = {}
        for lang, path in PAGES.items():
            written[path] = fill(path.read_text(encoding="utf-8"), values(release, lang))
    except (IndexError, OSError, KeyError, ValueError) as e:
        print(f"The download pages keep their committed values: {e!r}", file=sys.stderr)
        return 1
    done = {}
    try:
        for path, text in written.items():
            done[path] = path.read_text(encoding="utf-8")
            path.write_text(text, encoding="utf-8")
    except OSError as e:
        for path, original in done.items():
            path.write_text(original, encoding="utf-8")
        print(f"The download pages keep their committed values: {e!r}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
