#!/usr/bin/env python3
"""Retake the public page's app pictures (sitio/img) from the synthetic export.

    python3 tests/site_pictures.py [--out DIR] [--text FILE]

Serves the app on loopback over the synthetic search of tests/measure_ux.py, built in a temp directory that is
removed at the end, and photographs Decidir, one opening and En curso in headless Chrome at 1280x720, twice as
dense, in the light and in the dark theme. ffmpeg then joins each theme's three pictures into the page's
10-second tour and its poster. Before each picture the fixture's placeholder names (`Synth Target 07`,
`Person3 Synth3`, the number after each title) are rewritten in the drawn page as invented ones, because the
page is public and shows no test jargon; the run stops if a placeholder is left on a screen, or if the tab
shows anything but the screen meant. `--text` keeps what each photographed screen says, to read before
publishing.

Needs Google Chrome and ffmpeg. Never reads real data, the Keychain or the network (the isolation is
tests/bench_screens.py's). Not collected by pytest (no test_ prefix).
"""
import argparse
import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests import chrome_pipe, measure_ux
from tests import bench_screens as bench

WIDTH, HEIGHT, DENSITY = 1280, 720, 2  # the page's width and height attributes are the first two
THEMES = {"light": "", "dark": "-dark"}  # the page's file name suffix for each
# Invented names. The two lists of each pair have coprime lengths, so the first 16 x 13 = 208 placeholders,
# every company with a role in the fixture (47 targets and 160 alert companies), get distinct names.
COMPANY_FIRST = ["Huerta", "Aurora", "Delta", "Brújula", "Faro", "Cumbre", "Lince", "Colibrí", "Río", "Nube",
                 "Puente", "Taller", "Olivo", "Marea", "Trigo", "Cobre"]
COMPANY_LAST = ["Datos", "Logística", "Verde", "Digital", "Analítica", "Sistemas", "Pagos", "Salud", "Móvil",
                "Norte", "Energía", "Estudio", "Redes"]
PERSON_FIRST = ["Lucía", "Mateo", "Sofía", "Diego", "Valeria", "Andrés", "Camila", "Javier", "Elena", "Tomás",
                "Paula", "Hugo"]
PERSON_LAST = ["Rivas", "Ortiz", "Herrera", "Campos", "Nieto", "Salas", "Vega", "Luna", "Prieto", "Mora", "Cano"]
N_TARGETS = bench.N_TARGETS
# What the fixture writes: its company and person names, and a number after a title.
PLACEHOLDER = (r"Synth|Alert Company|Elsewhere \d|Person\d|(?:"
               + "|".join(re.escape(t) for t in sorted(bench.TITLES, key=len, reverse=True)) + r") \d")

RENAME = """(() => {
    const [companyFirst, companyLast, personFirst, personLast, titles, targets] = %s;
    const pair = (first, last, n) => first[n %% first.length] + ' ' + last[n %% last.length];
    const literal = s => s.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&');
    const numbered = new RegExp('(' + titles.map(literal).join('|') + ') \\\\d+', 'g');
    const invented = text => text
        .replace(/Synth Target (\\d+)/g, (_, n) => pair(companyFirst, companyLast, +n))
        .replace(/Alert Company (\\d+)/g, (_, n) => pair(companyFirst, companyLast, targets + +n))
        .replace(/Person(\\d+) Synth\\d+/g, (_, n) => pair(personFirst, personLast, +n))
        .replace(numbered, '$1');
    const drawn = [];
    const nodes = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node; (node = nodes.nextNode());) {
        const text = invented(node.nodeValue);
        if (text !== node.nodeValue) node.nodeValue = text;
        drawn.push(text);
    }
    // A field draws its value and its hint, which are not text nodes.
    for (const field of document.querySelectorAll('input:not([type=hidden]), textarea')) {
        field.value = invented(field.value);
        field.placeholder = invented(field.placeholder);
        drawn.push(field.value, field.placeholder);
    }
    return {said: document.body.innerText, drawn: drawn.join('\\n')};
})()"""


class Tab:
    """One Chrome tab of the page's size, signed in to the app."""

    def __init__(self, chrome, base, entry):
        target = chrome.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        session = chrome.send("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        self.chrome, self.base, self.page = chrome, base, chrome_pipe.Page(chrome, target, session)
        self.send("Emulation.setDeviceMetricsOverride",
                  {"width": WIDTH, "height": HEIGHT, "deviceScaleFactor": DENSITY, "mobile": False})
        self.go("/entrar?t=" + entry, lands="/")

    def send(self, method, params):
        return self.chrome.send(method, params, self.page.session)

    def go(self, path, lands=None):
        # The mark tells the document that was there from the one that arrives, also when both share an address.
        self.page.eval("window.before = true")
        self.send("Page.navigate", {"url": self.base + path})
        self.page.wait("!window.before && document.readyState === 'complete' && "
                       f"location.pathname + location.search === {json.dumps(lands or path)}", timeout=60)
        self.page.eval("document.fonts.ready.then(() => true)", wait=True)

    def photograph(self, path, mark, theme, target):
        """The screen at `path` in that theme, saved as a PNG; returns what the screen says after the renaming."""
        self.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": theme}]})
        self.go(path)
        # An error document also answers at the address, loads whole and holds no fixture name.
        if not self.page.eval(f"document.querySelector({json.dumps(mark)}) !== null"):
            raise SystemExit(f"{path}: not the screen meant, it draws no {mark}")
        names = json.dumps([COMPANY_FIRST, COMPANY_LAST, PERSON_FIRST, PERSON_LAST, bench.TITLES, N_TARGETS])
        text = self.page.eval(RENAME % names)
        left = re.findall(PLACEHOLDER, text["drawn"])
        if left:
            raise SystemExit(f"{path}: fixture names left on the screen: {sorted(set(left))}")
        Path(target).write_bytes(base64.b64decode(self.send("Page.captureScreenshot", {"format": "png"})["data"]))
        return text["said"]


def screens(tab):
    """The three screens of the page by the name of their file, each with its address and a mark that only the
    screen itself draws there: Decidir, the opening its case links to, En curso."""
    tab.go("/decidir?vista=todas")
    opening = tab.page.eval("""(() => {
        const link = document.querySelector('#caso a[href^="/vacante?k="]');
        return link && link.pathname + link.search;
    })()""")
    if not opening:
        raise SystemExit("/decidir?vista=todas: its case links to no opening")
    return {"decidir": ("/decidir?vista=todas", "#caso"), "vacante": (opening, ".verdict"), "en-curso": ("/?carril=curso", "#caso")}


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def still(photograph, target):
    """The photograph in its 256 most used colours: a screen has few, so it looks the same at half the weight."""
    ffmpeg("-i", str(photograph), "-vf", "split[a][b];[a]palettegen=max_colors=256:reserve_transparent=0:"
           "stats_mode=full[p];[b][p]paletteuse=dither=none", str(target))


def tour(stills, video, poster):
    """Decidir, the opening, En curso and Decidir again, each crossfading into the next: 10.4 s at 24 frames."""
    seconds, fade = (3.3, 3.8, 3.8, 1.0), 0.5
    order = [stills["decidir"], stills["vacante"], stills["en-curso"], stills["decidir"]]
    inputs, graph, at, last = [], [], 0.0, "v0"
    for n, (photograph, length) in enumerate(zip(order, seconds)):
        inputs += ["-loop", "1", "-t", str(length), "-i", str(photograph)]
        graph.append(f"[{n}]scale={WIDTH}:{HEIGHT}:flags=lanczos,fps=24[v{n}]")
        if n:
            at += seconds[n - 1] - fade
            graph.append(f"[{last}][v{n}]xfade=transition=fade:duration={fade}:offset={at:.2f}[x{n}]")
            last = f"x{n}"
    # yuv420p is the one pixel format every browser's H.264 decoder plays; the fades would otherwise pick 4:4:4.
    graph.append(f"[{last}]format=yuv420p[out]")
    ffmpeg(*inputs, "-filter_complex", ";".join(graph), "-map", "[out]", "-an", "-c:v", "libx264",
           "-preset", "slow", "-crf", "26", "-tune", "stillimage", "-movflags", "+faststart", str(video))
    ffmpeg("-i", str(stills["decidir"]), "-vf", f"scale={WIDTH}:{HEIGHT}:flags=lanczos", "-q:v", "5", str(poster))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="site_pictures.py")
    ap.add_argument("--out", default=str(ROOT / "sitio" / "img"))
    ap.add_argument("--text")
    a = ap.parse_args(argv)
    if not Path(chrome_pipe.CHROME).is_file() or not shutil.which("ffmpeg"):
        raise SystemExit("site_pictures needs Google Chrome and ffmpeg")
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    home = Path(tempfile.mkdtemp(prefix="site-pictures-")).resolve()
    try:
        app, _, _, server = measure_ux.start(home)
        chrome = chrome_pipe.Chrome(str(home / "chrome"))
        try:
            tab = Tab(chrome, f"http://127.0.0.1:{app.port}", app.mint_entry())
            said, shown = {}, screens(tab)
            for theme, suffix in THEMES.items():
                stills = {}
                for name, (path, mark) in shown.items():
                    stills[name] = home / f"{name}{suffix}.png"
                    said[name + suffix] = tab.photograph(path, mark, theme, stills[name])
                for name in ("vacante", "en-curso") + (("decidir",) if theme == "light" else ()):
                    still(stills[name], out / stills[name].name)
                tour(stills, out / f"recorrido{suffix}.mp4", out / f"recorrido{suffix}.jpg")
        finally:
            chrome.close()
            server.shutdown()
            server.server_close()
        if a.text:
            Path(a.text).write_text(json.dumps(said, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        shutil.rmtree(home, ignore_errors=True)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
