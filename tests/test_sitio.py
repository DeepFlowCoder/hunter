"""The public pages: a front page and a download page, in Spanish at the root and in English under en/.

Intent sources: the approved plan's page part (a landing page and a download page, the app's screens named as
Spanish; static HTML and CSS with no scripts or outside resources; test screenshots only; the update lists under
sitio/actualizaciones/ stay served from the same site), the approved design plan's colour answer (the page wears
the app's paper and forest green in its light and its dark theme, with the app's pictures in each), and the
download-page plan: Spanish and English with a language switch, the stable version with its date and
the dmg sizes written by the workflow, share tags with a 1200x630 picture. Offline: pages are parsed, never fetched.
"""
import html
import json
import os
import re
import shutil
import struct
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import yaml

from tooling import pagina_datos, ui_base, version
from tests.support_app import _contrast
from tests.support_ventana import _palettes

SITIO = Path(__file__).resolve().parent.parent / "sitio"
WORKFLOW = SITIO.parent / ".github" / "workflows" / "pagina.yml"
REPO_URL = f"https://github.com/{version.REPO}"
SITE_URL = "https://deepflowcoder.github.io/hunter"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs, self.imgs, self.ids, self.scripts, self.hrefs = [], [], set(), 0, []
        self.lang = self.title = None
        self._in_title = False
        self.videos, self.meta, self.alternates, self.canonical = [], {}, {}, None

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
        if tag == "meta" and ("property" in a or "name" in a):
            self.meta[a.get("property") or a["name"]] = a.get("content", "")
        if tag == "link" and a.get("rel") == "alternate":
            self.alternates[a["hreflang"]] = a["href"]
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical = a["href"]
        elif tag == "link" and "href" in a:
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


LANG = {"index.html": "es", "download/index.html": "es", "en/index.html": "en", "en/download/index.html": "en"}
PAGES = tuple(LANG)
DOWNLOADS = ("download/index.html", "en/download/index.html")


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


def test_pages_declare_their_language_are_static_and_load_nothing_from_outside():
    for name in PAGES:
        p = parse(name)
        assert p.lang == LANG[name] and p.title
        assert p.scripts == 0
        # A screenshot is an image from sitio/img, wherever the page sits; the icons are decorative.
        shots = [i for i in p.imgs if (SITIO / name).parent.joinpath(i["src"]).resolve().parent == SITIO / "img"]
        assert len(shots) == (2 if name.endswith("index.html") and "download" not in name else 0), name
        assert p.imgs and all(i.get("alt", "").strip() for i in shots), name
        assert all(v.get("poster") for v in p.videos)
        # Links may leave the site; subresources never do.
        assert all(not r.startswith(("http:", "https:", "//")) for r in p.refs), name
    assert "url(http" not in read("style.css") and "@import" not in read("style.css")


def test_english_pages_tell_the_app_screens_are_spanish():
    assert "screens are in Spanish" in read("en/index.html")
    assert "screens are in Spanish" in read("en/download/index.html")


def test_front_pages_have_the_download_and_github_actions_and_the_never_sends_promise():
    words = {
        "index.html": ("Descarga Hunter", "Ver en GitHub", "Nunca envía sin tu permiso", "Sin cuentas, sin nube",
                       "Tu llave de IA, opcional", "Antes de instalar", "hunter.io", "licencia MIT", "Gratis y de código abierto."),
        "en/index.html": ("Download Hunter", "View on GitHub", "Never sends without your permission", "No accounts, no cloud",
                          "Your AI key, optional", "Before you install", "hunter.io", "MIT license", "Free and open source."),
    }
    for name, needles in words.items():
        p = parse(name)
        assert "download/" in p.hrefs, name
        # the hero's second button, not only the footer link, goes to the repository
        assert re.search(rf'<a class="b o" href="{re.escape(REPO_URL)}">(Ver en|View on) GitHub</a>', read(name)), name
        text = read(name)
        for needle in needles:
            assert needle in text, (name, needle)


def test_download_buttons_and_the_checksum_go_to_the_latest_release_assets_of_the_repository_the_app_checks():
    base = f"{REPO_URL}/releases/latest"
    for name in DOWNLOADS:
        p = parse(name)
        assert f"{base}/download/Hunter-apple-silicon.dmg" in p.hrefs, name
        assert f"{base}/download/Hunter-intel.dmg" in p.hrefs, name
        assert f"{base}/download/SHA256SUMS" in p.hrefs, name
        assert "shasum -a 256 -c SHA256SUMS" in read(name)


def test_download_pages_draw_the_three_first_open_steps_in_the_words_of_each_language():
    needles = {
        "download/index.html": ("Aplicaciones", "Listo", "Trasladar a la papelera", "Ajustes del Sistema",
                                "Privacidad y seguridad", "Abrir igualmente", "contraseña", "Aceptar", "una hora",
                                "clic derecho", "Buscar versión nueva"),
        "en/download/index.html": ("Applications", "Done", "Move to Trash", "System Settings",
                                   "Privacy &amp; Security", "Open Anyway", "password", "OK", "about an hour",
                                   "right-click", "Buscar versión nueva"),
    }
    for name, words in needles.items():
        text = read(name)
        assert text.count('class="mac"') == 3, name
        for word in words:
            assert word in text, (name, word)
        # Only the Apple chip card is highlighted.
        assert text.count('class="chip-card main"') == 1 and text.count('class="chip-card"') == 1, name


def test_every_page_links_to_its_twin_in_the_other_language_and_declares_both_to_search_engines():
    twins = {"index.html": "en/index.html", "download/index.html": "en/download/index.html"}
    twins.update({v: k for k, v in list(twins.items())})
    for name, twin in twins.items():
        p = parse(name)
        assert any((SITIO / name).parent.joinpath(h).resolve() in {(SITIO / twin).resolve(), (SITIO / twin).parent.resolve()}
                   for h in p.hrefs if not h.startswith("https://")), name
        url = {page: f"{SITE_URL}/" + page.removesuffix("index.html") for page in (name, twin)}
        assert p.alternates == {LANG[name]: url[name], LANG[twin]: url[twin]}, name
        assert p.canonical == url[name], name


def test_pages_carry_share_tags_with_a_1200_by_630_picture_of_the_download_page():
    picture = (SITIO / "img" / "compartir.png").read_bytes()
    assert picture[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", picture[16:24]) == (1200, 630)
    for name in PAGES:
        m = parse(name).meta
        assert m["og:image"] == f"{SITE_URL}/img/compartir.png", name
        assert (m["og:image:width"], m["og:image:height"]) == ("1200", "630"), name
        assert m["twitter:card"] == "summary_large_image", name
        assert m["og:image:alt"].strip() and m["og:title"].strip() and m["og:description"].strip(), name
        assert m["og:url"] == parse(name).canonical, name
        assert m["og:locale"] == {"es": "es_MX", "en": "en_US"}[LANG[name]], name


def test_update_lists_stay_served_and_the_workflow_still_copies_them():
    flow = WORKFLOW.read_text(encoding="utf-8")
    assert "--pattern 'lista-*.xml' --dir sitio/actualizaciones" in flow
    # The app's updater reads its lists from this page folder.
    swift = (SITIO.parent / "tooling" / "ventana" / "Actualizador.swift").read_text(encoding="utf-8")
    assert "https://deepflowcoder.github.io/hunter/actualizaciones/" in swift


# What `gh release view v1.4 --json tagName,publishedAt,assets` answers for the published 1.4 release (assets trimmed
# to the fields the script reads).
RELEASE_1_4 = {
    "tagName": "v1.4", "publishedAt": "2026-12-15T05:40:11Z",
    "assets": [{"name": "Hunter-apple-silicon.dmg", "size": 22773255}, {"name": "Hunter-intel.dmg", "size": 22896392},
               {"name": "lista-apple-silicon.xml", "size": 3826}, {"name": "SHA256SUMS", "size": 174}],
}


def _site_copy(tmp_path, monkeypatch):
    pages = {}
    for lang, original in pagina_datos.PAGES.items():
        pages[lang] = tmp_path / lang / "index.html"
        pages[lang].parent.mkdir()
        pages[lang].write_text(original.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(pagina_datos, "PAGES", pages)
    return pages


def _run(tmp_path, release):
    f = tmp_path / "release.json"
    f.write_text(json.dumps(release), encoding="utf-8")
    return pagina_datos.main([str(f)])


def _card(page, chip):
    return re.search(rf'<section class="chip-card[^"]*" aria-labelledby="c-{chip}">.*?</section>', read(page), re.S).group(0)


def test_release_data_lands_between_the_markers_of_both_download_pages_in_each_language(tmp_path, monkeypatch):
    pages = _site_copy(tmp_path, monkeypatch)
    # sizes unlike each other and unlike the committed ones, so a swapped or skipped update shows
    release = dict(RELEASE_1_4, tagName="v1.5", publishedAt="2027-01-03T23:59:59Z",
                   assets=[{"name": "Hunter-apple-silicon.dmg", "size": 31_400_000}, {"name": "Hunter-intel.dmg", "size": 27_100_000}])
    assert _run(tmp_path, release) == 0
    es, en = (pages[k].read_text(encoding="utf-8") for k in ("es", "en"))
    assert "<!--stable-->1.5<!--/stable-->" in es and "<!--stable-->1.5<!--/stable-->" in en
    assert "<!--fecha-->3 ene 2027<!--/fecha-->" in es and "<!--fecha-->Jan 3, 2027<!--/fecha-->" in en
    for page in (es, en):
        apple = re.search(r'c-apple">.*?</section>', page, re.S).group(0)
        intel = re.search(r'c-intel">.*?</section>', page, re.S).group(0)
        assert "Hunter-apple-silicon.dmg · <!--tam-apple-->31 MB<!--/tam-apple-->" in apple
        assert "Hunter-intel.dmg · <!--tam-intel-->27 MB<!--/tam-intel-->" in intel


def test_the_committed_chip_cards_name_each_file_with_its_own_marker():
    for page in DOWNLOADS:
        for marker in ("stable", "fecha", "tam-apple", "tam-intel"):
            assert len(re.findall(rf"<!--{marker}-->[^<]+<!--/{marker}-->", read(page))) == 1, (page, marker)
        assert "Hunter-apple-silicon.dmg · <!--tam-apple-->" in _card(page, "apple"), page
        assert "Hunter-intel.dmg · <!--tam-intel-->" in _card(page, "intel"), page


def test_committed_pages_already_show_the_values_of_the_newest_release(tmp_path, monkeypatch):
    pages = _site_copy(tmp_path, monkeypatch)
    before = {k: v.read_text(encoding="utf-8") for k, v in pages.items()}
    assert _run(tmp_path, RELEASE_1_4) == 0
    assert {k: v.read_text(encoding="utf-8") for k, v in pages.items()} == before


def test_a_release_the_script_cannot_read_leaves_both_pages_untouched_and_does_not_raise(tmp_path, monkeypatch):
    pages = _site_copy(tmp_path, monkeypatch)
    before = {k: v.read_bytes() for k, v in pages.items()}
    no_intel = dict(RELEASE_1_4, assets=RELEASE_1_4["assets"][:1])
    test_tag = dict(RELEASE_1_4, tagName="v1.5-prueba.1")
    for release in (no_intel, test_tag, {}):
        assert _run(tmp_path, release) == 1
    assert pagina_datos.main([str(tmp_path / "missing.json")]) == 1
    # a page that lost a marker blocks the English page too: nothing is half updated
    pages["en"].write_text(before["en"].decode().replace("<!--/tam-intel-->", ""), encoding="utf-8")
    broken = pages["en"].read_bytes()
    assert _run(tmp_path, dict(RELEASE_1_4, tagName="v1.5")) == 1
    assert pages["es"].read_bytes() == before["es"] and pages["en"].read_bytes() == broken


def _workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _steps():
    return _workflow()["jobs"]["construir"]["steps"]


def _data_step():
    return next(s for s in _steps() if s.get("id") == "datos")


def test_workflow_prepares_the_release_data_on_a_copy_and_uploads_it_only_when_that_worked():
    wf, steps = _workflow(), _steps()
    lists = next(i for i, s in enumerate(steps) if "lista-*.xml" in s.get("run", ""))
    data = steps.index(_data_step())
    upload = next(i for i, s in enumerate(steps) if s.get("uses", "").startswith("actions/upload-pages-artifact"))
    assert lists < data < upload
    # the data step cannot stop the update lists from publishing, and nothing after it needs to undo it
    assert steps[data]["continue-on-error"] is True
    assert upload == data + 1 and "if" not in steps[upload]
    assert steps[upload]["with"]["path"] == "${{ steps.datos.outputs.sitio || 'sitio' }}"
    assert "tooling/pagina_datos.py" in wf[True]["push"]["paths"]


# An update list as the workflow's earlier step leaves it in sitio/actualizaciones/ (bytes the app's updater reads).
FEED = b'<?xml version="1.0"?><rss version="2.0"><channel><title>Hunter</title></channel></rss>\n'


def _published_feed(root, output):
    """The list as found in the folder the workflow would upload: the copy the step named, else sitio/."""
    folder = Path(output.strip().split("=", 1)[1]) if output else root / "sitio"
    return (folder / "actualizaciones" / "lista-intel.xml").read_bytes()


def _run_data_step(tmp_path, release):
    """Runs the workflow's data step with a stand-in `gh` over a copy of the generator and the site's pages."""
    root = tmp_path / "repo"
    (root / "tooling").mkdir(parents=True)
    shutil.copy(SITIO.parent / "tooling" / "pagina_datos.py", root / "tooling")
    for rel in ("download", "en/download"):
        (root / "sitio" / rel).mkdir(parents=True)
        shutil.copy(SITIO / rel / "index.html", root / "sitio" / rel)
    (root / "sitio" / "actualizaciones").mkdir()
    (root / "sitio" / "actualizaciones" / "lista-intel.xml").write_bytes(FEED)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text('#!/bin/sh\necho "$@" >> "$CALLS"\n[ -f "$RELEASE" ] && cat "$RELEASE"\n', encoding="utf-8")
    gh.chmod(0o755)
    release_file = tmp_path / "gh-answer.json"
    if release is not None:
        release_file.write_text(json.dumps(release), encoding="utf-8")
    temp = tmp_path / "runner"
    temp.mkdir()
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", GITHUB_REPOSITORY=version.REPO, RUNNER_TEMP=str(temp),
               CALLS=str(tmp_path / "calls"), RELEASE=str(release_file), GH_TOKEN="x", GITHUB_OUTPUT=str(tmp_path / "output"))
    (tmp_path / "output").touch()
    done = subprocess.run(["bash", "-e", "-c", _data_step()["run"]], cwd=root, env=env, capture_output=True, text=True)
    calls = (tmp_path / "calls").read_text().splitlines() if (tmp_path / "calls").exists() else []
    return done, root, temp, calls, (tmp_path / "output").read_text()


def _committed_pages_untouched(root):
    for rel in ("download", "en/download"):
        assert (root / "sitio" / rel / "index.html").read_bytes() == (SITIO / rel / "index.html").read_bytes(), rel


def test_the_data_step_asks_for_the_latest_release_once_and_publishes_a_filled_copy(tmp_path):
    done, root, temp, calls, output = _run_data_step(tmp_path, dict(RELEASE_1_4, tagName="v1.5"))
    assert done.returncode == 0, done.stderr
    assert calls == [f"release view --repo {version.REPO} --json tagName,publishedAt,assets"]
    assert output == f"sitio={temp}/sitio\n"
    for rel in ("download", "en/download"):
        assert "<!--stable-->1.5<!--/stable-->" in (temp / "sitio" / rel / "index.html").read_text(encoding="utf-8")
    assert _published_feed(root, output) == FEED
    _committed_pages_untouched(root)


def test_the_data_step_without_a_stable_release_publishes_the_committed_site_and_succeeds(tmp_path):
    done, root, temp, calls, output = _run_data_step(tmp_path, None)
    assert done.returncode == 0, done.stderr
    assert len(calls) == 1 and output == "" and not (temp / "sitio").exists()
    assert _published_feed(root, output) == FEED
    _committed_pages_untouched(root)


def test_the_data_step_on_an_unreadable_release_fails_without_choosing_the_copy(tmp_path):
    # the step failing is what lets the workflow carry on with the site as committed
    done, root, temp, _, output = _run_data_step(tmp_path, dict(RELEASE_1_4, assets=[]))
    assert done.returncode != 0 and output == ""
    assert _published_feed(root, output) == FEED
    _committed_pages_untouched(root)


def test_pages_state_no_figures_about_a_real_search():
    # Real counts, percentages or money would be a person's own search; the only numbers allowed are versions,
    # the macOS releases, step numbers, the shasum bit length and the ten-second tour.
    found = set()
    for name in PAGES:
        # the version, date and sizes between markers come from the newest release, not from a search
        page = re.sub(r"<!--(\S+?)-->.*?<!--/\1-->", "", read(name))
        text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<!--.*?-->", "", page, flags=re.S)))
        found |= set(re.findall(r"\b\d+\b", text))
    assert found - {"1", "2", "3", "4", "10", "12", "14", "256"} == set(), found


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
