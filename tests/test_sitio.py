"""The public page (sitio/index.html).

Intent sources: the approved plan's page part ("página estática en español ... qué hace, qué nunca hace, qué sale
de la Mac, capturas con datos de prueba, un video corto, descarga de la última versión, instalación en Sequoia y
licencia; sin cifras ni nombres reales"). Offline: the page is parsed, never fetched.
"""
import re
from html.parser import HTMLParser
from pathlib import Path

from tooling import version

SITIO = Path(__file__).resolve().parent.parent / "sitio"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.imgs, self.ids, self.scripts, self.hrefs = [], [], set(), 0, []
        self.lang = self.title = None
        self._in_title = False
        self.videos = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang")
        if tag == "title":
            self._in_title, self.title = True, ""
        if tag == "script":
            self.scripts += 1
        if "id" in a:
            self.ids.add(a["id"])
        if tag == "img":
            self.imgs.append(a)
            self.refs.append(a["src"])
        if tag == "video":
            self.videos.append(a)
            self.refs.append(a.get("poster", ""))
        if tag == "source":
            self.refs.append(a["src"])
        if tag == "a":
            self.hrefs.append(a["href"])

    def handle_data(self, data):
        if self._in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False


def page():
    p = Page()
    p.feed((SITIO / "index.html").read_text(encoding="utf-8"))
    return p


def test_every_local_file_and_in_page_anchor_the_page_names_exists():
    p = page()
    css = re.findall(r"url\(([^)]+)\)", (SITIO / "index.html").read_text(encoding="utf-8"))
    for ref in p.refs + css:
        assert (SITIO / ref).is_file(), ref
    for href in p.hrefs:
        if href.startswith("#"):
            assert href[1:] in p.ids, href


def test_page_is_spanish_with_alt_text_and_a_poster_and_no_scripts():
    p = page()
    assert p.lang == "es" and p.title
    assert p.imgs and all(i.get("alt", "").strip() for i in p.imgs)
    assert p.videos and all(v.get("poster") for v in p.videos)
    assert p.scripts == 0


def test_download_goes_to_the_latest_release_of_the_repository_the_app_checks():
    assert f"https://github.com/{version.REPO}/releases/latest" in page().hrefs


def test_page_answers_what_it_does_never_does_what_leaves_the_mac_how_to_install_and_license():
    text = (SITIO / "index.html").read_text(encoding="utf-8")
    for needle in ("Qué hace", "Nunca envía nada por ti", "Lo único que puede salir de tu Mac", "Sequoia",
                   "Abrir igualmente", "licencia MIT", "Apple Silicon", "Intel", "SHA256SUMS"):
        assert needle in text, needle


def test_page_states_no_figures_about_a_real_search():
    # Real counts, percentages or money would be a person's own search; the only numbers allowed are versions,
    # the macOS releases and step numbers the install steps name, and the ten-second tour.
    body = re.sub(r"<style.*?</style>", "", (SITIO / "index.html").read_text(encoding="utf-8"), flags=re.S)
    text = re.sub(r"<[^>]+>", " ", body)
    allowed = {"1", "2", "10", "12", "14", "15"}
    found = set(re.findall(r"\b\d+\b", text)) - allowed
    assert found == set(), found
