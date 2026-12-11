#!/usr/bin/env python3
"""The signed list of versions one chip's Hunter reads when «Buscar versión nueva» is pressed.

    python3 tooling/lista_versiones.py --sign-update <sign_update> --key-file <llave> --version 1.1 \\
        --dmg Hunter-apple-silicon.dmg --url <descarga> --notas docs/novedades/1.1.md --salida lista-apple-silicon.xml \\
        [--previa lista-de-la-versión-anterior.xml]

Run by the release workflow once per chip, on a Mac runner, because it needs Sparkle's own `sign_update` (pinned in
tooling/sparkle/SHA256SUMS). The disk image gets an Ed25519 signature and the list itself is signed as a whole
(Hunter asks for a signed list: SURequireSignedFeed), both with Hunter's update key, whose public half is
`actualizaciones.CLAVE_PUBLICA`. The private half is read from the file given and is never printed. The list holds
the newest stable version (an item with no channel) and, only when it is newer than that, the newest test version
(`<sparkle:channel>prueba</sparkle:channel>`), each with the «Qué hay de nuevo» of its notes shown in the update
dialog. A release carries over the other channel's item from `--previa`, the list of the release before it, so a test
version never leaves Estable with a list that has nothing for it and a stable one never hides a newer test version.
"""
import argparse
import email.utils
import html
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import notas_version
    from info_plist import MIN_MACOS
    from version import es_prueba, order_key, sparkle_version
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import notas_version
    from tooling.info_plist import MIN_MACOS
    from tooling.version import es_prueba, order_key, sparkle_version

CANAL_PRUEBA = "prueba"
SPARKLE_NS = "http://www.andymatuschak.org/xml-namespaces/sparkle"

SIGNATURE = re.compile(r'sparkle:edSignature="([A-Za-z0-9+/=]+)"\s+(?:sparkle:)?length="(\d+)"')


def notes_html(text):
    """The bullets of «Qué hay de nuevo» as the dialog's HTML; everything the notes say is escaped first."""
    body = text.split(notas_version.HEADING, 1)[1]
    items = []
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("- "):
            item = html.escape(line[2:].strip(), quote=False)
            item = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", item)
            item = re.sub(r"`(.+?)`", r"<code>\1</code>", item)
            items.append(f"<li>{item}</li>")
    return "<h2>Qué hay de nuevo</h2><ul>" + "".join(items) + "</ul>"


def sign_file(sign_update, key_file, path):
    """(edSignature, length) of a file, from sign_update's own line."""
    out = subprocess.run([sign_update, "--ed-key-file", str(key_file), str(path)], capture_output=True, text=True)
    m = SIGNATURE.search(out.stdout)
    if out.returncode != 0 or not m:
        raise SystemExit(f"sign_update no firmó {path}: {out.stderr.strip() or out.stdout.strip()}")
    return m.group(1), m.group(2)


def item_xml(item):
    channel = f"\n      <sparkle:channel>{CANAL_PRUEBA}</sparkle:channel>" if item["channel"] else ""
    # The CDATA holds the notes' HTML; "]]>" cannot appear in it because notes_html escapes every ">".
    return f'''    <item>
      <title>Hunter {html.escape(item["short"])}</title>
      <sparkle:version>{html.escape(sparkle_version(item["short"]))}</sparkle:version>
      <sparkle:shortVersionString>{html.escape(item["short"])}</sparkle:shortVersionString>{channel}
      <sparkle:minimumSystemVersion>{MIN_MACOS}</sparkle:minimumSystemVersion>
      <pubDate>{html.escape(item["date"])}</pubDate>
      <description><![CDATA[{item["notes"]}]]></description>
      <enclosure url="{html.escape(item["url"])}" length="{item["length"]}" type="application/x-apple-diskimage" sparkle:edSignature="{item["signature"]}"/>
    </item>
'''


def feed_xml(items):
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">\n'
            "  <channel>\n    <title>Hunter</title>\n" + "".join(item_xml(i) for i in items) + "  </channel>\n</rss>\n")


def items_of(text):
    """The items of a list this script wrote, as the dicts `item_xml` draws."""
    ns = {"s": SPARKLE_NS}
    out = []
    for node in ET.fromstring(text).iter("item"):
        enclosure = node.find("enclosure")
        if enclosure is None:
            raise SystemExit("la lista anterior no tiene la forma que Hunter publica")
        item = {"short": node.findtext("s:shortVersionString", namespaces=ns),
                "channel": node.findtext("s:channel", namespaces=ns),
                "date": node.findtext("pubDate"), "notes": node.findtext("description"),
                "url": enclosure.get("url"), "length": enclosure.get("length"),
                "signature": enclosure.get(f"{{{SPARKLE_NS}}}edSignature")}
        complete = all(v for k, v in item.items() if k != "channel")
        if not complete or order_key(item["short"]) is None or "]]>" in item["notes"] \
                or item["channel"] not in (None, CANAL_PRUEBA):
            raise SystemExit("la lista anterior no tiene la forma que Hunter publica")
        out.append(item)
    return out


def merge(new, previous):
    """The items of the next list: the newest stable one and, if newer than it, the newest test one."""
    stable = [i for i in [new, *previous] if not i["channel"]]
    testing = [i for i in [new, *previous] if i["channel"]]
    newest = lambda items: max(items, key=lambda i: order_key(i["short"]), default=None)  # noqa: E731
    stable, testing = newest(stable), newest(testing)
    if stable is None:
        raise SystemExit("la lista no tendría ninguna versión estable: publica primero una estable")
    return [stable] + ([testing] if testing and order_key(testing["short"]) > order_key(stable["short"]) else [])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sign-update", required=True)
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--dmg", required=True)
    ap.add_argument("--url", required=True)
    ap.add_argument("--notas", required=True, help="docs/novedades/<versión>.md")
    ap.add_argument("--previa", help="la lista de la versión publicada antes de esta, de este mismo chip")
    ap.add_argument("--salida", required=True)
    a = ap.parse_args(argv)
    path = Path(a.notas)
    text, problems = notas_version.whats_new(a.version, path.parent)
    if problems or path.name != f"{a.version}.md":
        print("\n".join(problems) or f"{path.name} no es la nota de la versión {a.version}", file=sys.stderr)
        return 1
    import datetime
    if order_key(a.version) is None:
        print(f"{a.version} no es una versión de Hunter (X.Y, X.Y.Z o X.Y-prueba.N)", file=sys.stderr)
        return 1
    signature, length = sign_file(a.sign_update, a.key_file, a.dmg)
    new = {"short": a.version, "channel": CANAL_PRUEBA if es_prueba(a.version) else None,
           "date": email.utils.format_datetime(datetime.datetime.now(datetime.timezone.utc)),
           "notes": notes_html(text), "url": a.url, "length": length, "signature": signature}
    previous = items_of(Path(a.previa).read_text(encoding="utf-8")) if a.previa else []
    Path(a.salida).write_text(feed_xml(merge(new, previous)), encoding="utf-8")
    # Signs the list in place: sign_update embeds the signature of the whole file inside it.
    out = subprocess.run([a.sign_update, "--ed-key-file", a.key_file, a.salida], capture_output=True, text=True)
    if out.returncode != 0:
        print(f"sign_update no firmó la lista: {out.stderr.strip() or out.stdout.strip()}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
