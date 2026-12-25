#!/usr/bin/env python3
"""Notes in Spanish for a Hunter release, and the check on the AI price table that gates it.

    python3 tooling/notas_version.py --version 1.0 --salida notas.md

Run by the release workflow after a tag is pushed. It refuses (exit 1) when the version has no «Qué hay de
nuevo» in Spanish at docs/novedades/<version>.md, written for people by whoever prepares the release, or when
`providers.PRICES` has gone stale or lacks a model the app offers, because the app's daily budget trusts that
table: a release must not ship prices nobody has looked at lately. The check reads the «verified YYYY-MM-DD» dates in providers.py's own comment,
so reviewing the table means updating those dates after reading the vendors' pages.
"""
import argparse
import datetime as dt
import re
import sys
from pathlib import Path

MAX_AGE_DAYS = 45
ROOT = Path(__file__).resolve().parent.parent
NOVEDADES = ROOT / "docs" / "novedades"
HEADING = "## Qué hay de nuevo"
# The public page where people land from the repository: the first line of every release's notes. Its buttons
# always give the newest stable version, which is not this release when these are the notes of a test or older one.
DOWNLOAD_PAGE = "https://deepflowcoder.github.io/hunter/download/"
VERIFIED = re.compile(r"^# (Anthropic|DeepSeek): verified (\d{4}-\d{2}-\d{2})", re.M)


def _providers():
    """The price table's module, imported only where it is read: lista_versiones imports this module in the release's
    signing job, which runs on the standard library alone (python3 -E -S), and providers pulls in PyYAML."""
    try:
        import providers
    except ImportError:  # pragma: no cover - exercised when imported as a package
        from tooling import providers
    return providers


def verification_dates(source=None):
    text = source if source is not None else Path(_providers().__file__).read_text(encoding="utf-8")
    return {m.group(1): dt.date.fromisoformat(m.group(2)) for m in VERIFIED.finditer(text)}


def price_problems(today, prices=None, catalog=None, dates=None, max_age=MAX_AGE_DAYS):
    prices = _providers().PRICES if prices is None else prices
    catalog = _providers().PROVIDERS if catalog is None else catalog
    dates = verification_dates() if dates is None else dates
    out = []
    for vendor in ("Anthropic", "DeepSeek"):
        day = dates.get(vendor)
        if day is None:
            out.append(f"La tabla de precios de {vendor} no dice cuándo se verificó.")
        elif (today - day).days > max_age:
            out.append(f"Los precios de {vendor} se verificaron el {day} (hace {(today - day).days} días; "
                       f"el límite son {max_age}). Revísalos en la página del proveedor y actualiza la fecha en providers.py.")
    for key, info in catalog.items():
        if info["keychain"] is None:  # the person's plan has no price per call
            continue
        for model in info["models"]:
            if model not in prices:
                out.append(f"Falta el precio de {model} ({info['short']}).")
    return out


def whats_new(version, folder=None):
    """(text, problems): the version's «Qué hay de nuevo», or why it cannot be published."""
    path = Path(folder or NOVEDADES) / f"{version}.md"
    if not path.is_file():
        return "", [f"Falta la nota «Qué hay de nuevo» de la versión {version}: escríbela en docs/novedades/{version}.md."]
    text = path.read_text(encoding="utf-8").strip()
    body = text.split(HEADING, 1)[1] if HEADING in text else ""
    if not any(line.lstrip().startswith("- ") and len(line.strip()) > 10 for line in body.splitlines()):
        return "", [f"docs/novedades/{version}.md debe tener «{HEADING}» con al menos una viñeta que explique el cambio a una persona."]
    return text, []


def notes(version, novedades, prices=None, dates=None, repo=None):
    prices = _providers().PRICES if prices is None else prices
    dates = verification_dates() if dates is None else dates
    rows = "\n".join(f"| `{m}` | {i:.2f} | {o:.2f} |" for m, (i, o) in prices.items())
    return f"""Descarga la última versión estable de Hunter desde su página: {DOWNLOAD_PAGE}

# Hunter {version}

Descarga la imagen de disco (`.dmg`) que corresponde a tu Mac: **Apple Silicon** (M1 o posterior) o **Intel**.
Si no sabes cuál es, mira Menú Apple → Acerca de esta Mac.

| Mac | Archivo |
| --- | --- |
| Apple Silicon | `Hunter-apple-silicon.dmg` |
| Intel | `Hunter-intel.dmg` |

La suma SHA256 de cada archivo está en `SHA256SUMS`. Para comprobarla, en Terminal:
`shasum -a 256 -c SHA256SUMS --ignore-missing` dentro de la carpeta de descarga.

## Primera apertura (sin firma de Apple)

1. Abre la imagen de disco y arrastra `Hunter` a **Aplicaciones**. Expulsa la imagen y abre Hunter desde Aplicaciones con doble clic; en macOS Sequoia pulsa **Listo**.
2. Ajustes del Sistema → Privacidad y seguridad → baja hasta *Seguridad* → **Abrir igualmente**.
Se hace una sola vez. Requiere macOS 12 o posterior. Más detalle en `docs/compartir.md`.

{novedades}

## Precios de IA que usa el presupuesto

Dólares por millón de tokens. Anthropic verificado el {dates.get('Anthropic')}; DeepSeek, el {dates.get('DeepSeek')}.
Cada persona usa su propia llave y puede cambiar el presupuesto en Ajustes → Claude y gastos.

| Modelo | Entrada | Salida |
| --- | --- | --- |
{rows}
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--novedades", default="", help="carpeta de las notas por versión (docs/novedades)")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--hoy", default="")
    a = ap.parse_args(argv)
    today = dt.date.fromisoformat(a.hoy) if a.hoy else dt.date.today()
    text, problems = whats_new(a.version, a.novedades or None)
    problems += price_problems(today)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    Path(a.salida).write_text(notes(a.version, text), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
