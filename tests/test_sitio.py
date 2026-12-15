"""The public pages (sitio/index.html and sitio/download/index.html).

Intent sources: the approved plan's page part (a landing page and a download page in English, the
app's screens named as Spanish; static HTML and CSS with no scripts or outside resources; test screenshots only;
the update lists under sitio/actualizaciones/ stay served from the same site), and the approved design plan's
colour answer (the page wears the app's paper and forest green in its light and its dark theme, with the app's
pictures in each). Offline: pages are parsed, never fetched.
"""
import html
import re
from html.parser import HTMLParser
from pathlib import Path

from tooling import ui_base, version
from tests.test_app import _contrast
from tests.test_ventana import _palettes

SITIO = Path(__file__).resolve().parent.parent / "sitio"
WORKFLOW = SITIO.parent / ".github" / "workflows" / "pagina.yml"
REPO_URL = f"https://github.com/{version.REPO}"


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
        if tag in ("source", "script"):
            if "src" in a:
                self.refs.append(a["src"])
            # a <picture>'s source names its files, one per comma, each before its optional size
            self.refs += [candidate.split()[0] for candidate in a.get("srcset", "").split(",") if candidate.strip()]
        if tag == "link" and "href" in a:
            self.refs.append(a["href"])
        if tag == "a":
            self.hrefs.append(a["href"])

    def handle_data(self, data):
        if self._in_title:
            self.title += data

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False


def read(name):
    return (SITIO / name).read_text(encoding="utf-8")


def parse(name):
    p = Page()
    p.feed(read(name))
    return p


PAGES = ("index.html", "download/index.html")


def test_every_local_file_and_in_page_anchor_the_pages_name_exists():
    for name in PAGES:
        p = parse(name)
        folder = (SITIO / name).parent
        for ref in p.refs:
            if not ref.startswith("https://"):
                assert (folder / ref).is_file(), (name, ref)
        for href in p.hrefs:
            if href.startswith("#"):
                assert href[1:] in p.ids, (name, href)
            elif not href.startswith("https://"):
                target = (folder / href).resolve()
                assert (target / "index.html" if target.is_dir() else target).is_file(), (name, href)
    for ref in re.findall(r"url\(([^)]+)\)", read("style.css")):
        assert (SITIO / ref).is_file(), ref


def test_pages_are_english_static_and_load_nothing_from_outside():
    for name in PAGES:
        p = parse(name)
        assert p.lang == "en" and p.title
        assert p.scripts == 0
        assert p.imgs and all(i.get("alt", "").strip() for i in p.imgs if i["src"].startswith("img/"))
        assert all(v.get("poster") for v in p.videos)
        # Links may leave the site; subresources never do.
        assert all(not r.startswith(("http:", "https:", "//")) for r in p.refs), name
    assert "url(http" not in read("style.css") and "@import" not in read("style.css")


def test_front_page_tells_the_app_screens_are_spanish():
    assert "screens are in Spanish" in read("index.html")
    assert "screens are in Spanish" in read("download/index.html")


def test_front_page_has_the_download_and_github_actions_and_the_never_sends_promise():
    p = parse("index.html")
    assert "download/" in p.hrefs and REPO_URL in p.hrefs
    text = read("index.html")
    for needle in ("Download Hunter", "View on GitHub", "Never sends for you", "No accounts, no cloud",
                   "Your AI key, optional", "Before you install", "hunter.io", "MIT license", "Free and open source."):
        assert needle in text, needle


def test_download_buttons_go_to_the_latest_release_assets_of_the_repository_the_app_checks():
    p = parse("download/index.html")
    base = f"{REPO_URL}/releases/latest"
    assert f"{base}/download/Hunter-apple-silicon.dmg" in p.hrefs
    assert f"{base}/download/Hunter-intel.dmg" in p.hrefs
    text = read("download/index.html")
    for needle in ("SHA256SUMS", "Sequoia", "Open Anyway", "Stable", "Test"):
        assert needle in text, needle


def test_update_lists_stay_served_and_the_workflow_still_copies_them():
    flow = WORKFLOW.read_text(encoding="utf-8")
    assert "--pattern 'lista-*.xml' --dir sitio/actualizaciones" in flow
    assert "path: sitio" in flow
    # The app's updater reads its lists from this page folder.
    swift = (SITIO.parent / "tooling" / "ventana" / "Actualizador.swift").read_text(encoding="utf-8")
    assert "https://deepflowcoder.github.io/hunter/actualizaciones/" in swift


def test_workflow_writes_the_newest_stable_version_between_the_markers_of_the_download_page():
    flow = WORKFLOW.read_text(encoding="utf-8")
    assert "--exclude-pre-releases" in flow
    assert re.search(r"<!--stable-->[^<]+<!--/stable-->", read("download/index.html"))


def test_pages_state_no_figures_about_a_real_search():
    # Real counts, percentages or money would be a person's own search; the only numbers allowed are versions,
    # the macOS releases, step numbers and the ten-second tour.
    found = set()
    for name in PAGES:
        text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<!--.*?-->", "", read(name), flags=re.S)))
        found |= set(re.findall(r"\b\d+\b", text))
    assert found - {"1", "2", "3", "4", "10", "12", "14"} == set(), found


# The colour roles the page draws with. Typed, not read from the sheet: a role one theme forgot would then
# leave the comparison, and the dark page would show its light value.
PAGE_ROLES = {"--bg", "--card", "--fg", "--muted", "--line", "--field", "--apply", "--on-apply", "--chip"}


def test_the_page_wears_the_apps_palette_in_both_themes():
    # the page is served without the app, so its sheet repeats the roles it uses
    sheet = read("style.css")
    assert set(re.findall(r"var\((--[\w-]+)", sheet)) - {"--font", "--mono"} == PAGE_ROLES
    for theme, page, app in zip(("light", "dark"), _palettes(sheet), _palettes(ui_base.CSS)):
        assert {role: page.get(role) for role in PAGE_ROLES} == {role: app[role] for role in PAGE_ROLES}, theme


def test_the_pages_own_colour_pairs_keep_aa_contrast():
    # The design language asks AA of text on every surface. tests/test_app.py's contrast test owns the pairs it
    # measures for the app; these two it does not: the accent on the page ground (the eyebrows, the release line,
    # links in notes) and the text colour on a panel (the bar's name, card and box headings).
    for theme, page in zip(("light", "dark"), _palettes(read("style.css"))):
        for ink, fill in (("--apply", "--bg"), ("--fg", "--card")):
            assert _contrast(page[ink], page[fill]) >= 4.5, (theme, ink, fill)
