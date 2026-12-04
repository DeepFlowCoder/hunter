#!/usr/bin/env python3
"""Notes in Spanish for a Hunter release, and the check on the AI price table that gates it.

    python3 tooling/notas_version.py --version 1.0 --desde v0.9 --salida notas.md

Run by the release workflow after a tag is pushed. It refuses (exit 1) when `providers.PRICES` has gone stale
or lacks a model the app offers, because the app's daily budget trusts that table: a release must not ship prices
nobody has looked at lately. The check reads the «verified YYYY-MM-DD» dates in providers.py's own comment,
so reviewing the table means updating those dates after reading the vendors' pages.
"""
import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

try:
    import providers
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import providers

MAX_AGE_DAYS = 45
ROOT = Path(__file__).resolve().parent.parent
VERIFIED = re.compile(r"^# (Anthropic|DeepSeek): verified (\d{4}-\d{2}-\d{2})", re.M)


def verification_dates(source=None):
    text = source if source is not None else Path(providers.__file__).read_text(encoding="utf-8")
    return {m.group(1): dt.date.fromisoformat(m.group(2)) for m in VERIFIED.finditer(text)}


def price_problems(today, prices=None, catalog=None, dates=None, max_age=MAX_AGE_DAYS):
    prices = providers.PRICES if prices is None else prices
    catalog = providers.PROVIDERS if catalog is None else catalog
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
        for model in info["models"]:
            if model not in prices:
                out.append(f"Falta el precio de {model} ({info['short']}).")
    return out


def notes(version, subjects, prices=None, dates=None, repo=None):
    prices = providers.PRICES if prices is None else prices
    dates = verification_dates() if dates is None else dates
    rows = "\n".join(f"| `{m}` | {i:.2f} | {o:.2f} |" for m, (i, o) in prices.items())
    changes = "\n".join(f"- {s}" for s in subjects) or "- Primera versión pública."
    return f"""# Hunter {version}

Descarga el `.zip` que corresponde a tu Mac: **Apple Silicon** (M1 o posterior) o **Intel**.
Si no sabes cuál es, mira Menú Apple → Acerca de esta Mac.

| Mac | Archivo |
| --- | --- |
| Apple Silicon | `Hunter-{version}-apple-silicon.zip` |
| Intel | `Hunter-{version}-intel.zip` |

La suma SHA256 de cada archivo está en `SHA256SUMS`. Para comprobarla, en Terminal:
`shasum -a 256 -c SHA256SUMS --ignore-missing` dentro de la carpeta de descarga.

## Primera apertura (sin firma de Apple)

1. Descomprime y mueve `Hunter.app` a Aplicaciones. Ábrela con doble clic y pulsa **Listo** (macOS Sequoia).
2. Ajustes del Sistema → Privacidad y seguridad → baja hasta *Seguridad* → **Abrir igualmente**.
Se hace una sola vez. Requiere macOS 12 o posterior. Más detalle en `docs/compartir.md`.

## Cambios

{changes}

## Precios de IA que usa el presupuesto

Dólares por millón de tokens. Anthropic verificado el {dates.get('Anthropic')}; DeepSeek, el {dates.get('DeepSeek')}.
Cada persona usa su propia llave y puede cambiar el presupuesto en Ajustes → Claude y gastos.

| Modelo | Entrada | Salida |
| --- | --- | --- |
{rows}
"""


def _subjects(since):
    rng = f"{since}..HEAD" if since else "HEAD"
    out = subprocess.run(["git", "log", "--no-merges", "--pretty=%s", rng], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout
    return [s for s in out.splitlines() if re.match(r"(feat|fix|perf)(\(.+\))?!?:", s)]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--desde", default="")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--hoy", default="")
    a = ap.parse_args(argv)
    today = dt.date.fromisoformat(a.hoy) if a.hoy else dt.date.today()
    problems = price_problems(today)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    Path(a.salida).write_text(notes(a.version, _subjects(a.desde)), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
