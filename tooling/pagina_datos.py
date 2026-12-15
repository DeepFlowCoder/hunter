#!/usr/bin/env python3
"""Writes the newest stable release's version, date and dmg sizes into the two download pages.

    gh release view --json tagName,publishedAt,assets > release.json   # the latest stable release
    python3 tooling/pagina_datos.py release.json [site-folder]

The site folder defaults to sitio/; the workflow passes a copy, so the pages that stay committed are never edited.

Run by .github/workflows/pagina.yml before the site is published. The pages carry their values between comment
markers (<!--stable-->…<!--/stable-->, <!--fecha-->, <!--tam-apple-->, <!--tam-intel-->), so they read well when
nobody has run this. Nothing is written unless every marker of every page was found and every value could be
read, and the workflow runs this on a copy of the site, publishing the copy only when it succeeds: a half-updated
page, or a failure here, must never be the reason the update lists under sitio/actualizaciones/ stay unpublished.
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

SITIO = Path(__file__).resolve().parent.parent / "sitio"


def pages(root):
    return {"es": root / "download" / "index.html", "en": root / "en" / "download" / "index.html"}


PAGES = pages(SITIO)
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
        targets = pages(Path(argv[1])) if len(argv) > 1 else PAGES
        written = {}
        for lang, path in targets.items():
            written[path] = fill(path.read_text(encoding="utf-8"), values(release, lang))
        for path, text in written.items():
            path.write_text(text, encoding="utf-8")
    except (IndexError, OSError, KeyError, ValueError) as e:
        print(f"The release data was not written to the download pages: {e!r}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
