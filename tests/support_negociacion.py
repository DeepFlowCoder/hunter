"""Helpers and fixtures of test_negociacion.py that other test files share; imported from here, never from the test file."""
import html
import re
import threading
from tooling import oferta_ui
from tests.support_ofertas import EVENT


def good_form(**over):
    return {'base_amount': '78,000', 'base_currency': 'MXN', 'base_period': 'month', 'bonus_pct': '10', 'aguinaldo_days': '15',
            'vacation_days': '12', 'reply_by': '2026-12-04', **over}


def turn_on_fields(page):
    """What the role page's «Encender» form posts, the provider and model it names included."""
    form = re.search(r'action="/oferta/redaccion/encender">(.*?)</form>', page, re.S).group(1)
    return {name: html.unescape(value) for name, value in re.findall(r'name=(\w+) value="([^"]*)"', form)}


def make_views(row, prep_keychain, monkeypatch):
    monkeypatch.setattr(oferta_ui.mail_replies, 'load_events', lambda path=None: [{**EVENT, 'key': row['key']}])
    monkeypatch.setattr(oferta_ui.core, 'find_row', lambda key, targets=None: row if key == row['key'] else None)
    app = type('A', (), {'lock': threading.RLock(), 'keychain': object(), 'targets_path': None})()
    views = oferta_ui.Views(app)
    monkeypatch.setattr(views, 'keychain', lambda: prep_keychain)
    monkeypatch.setattr(oferta_ui.core, 'score_row', lambda r, profiles, memo=None: ('', {'profile': 'p'}))
    monkeypatch.setattr(oferta_ui.core, 'undispositioned', lambda targets: [])
    monkeypatch.setattr(oferta_ui.memoria, 'load', lambda: {})
    monkeypatch.setattr(oferta_ui.memoria, 'answers', lambda mem: {'salary': 1000000, 'currency': 'MXN'})
    return views
