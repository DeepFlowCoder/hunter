"""Helpers and fixtures of test_deck.py that other test files share; imported from here, never from the test file."""
import json
from tooling import deck_ui


JSON = {"Accept": "application/json"}


def _db_write(env, sql):
    import sqlite3
    con = sqlite3.connect(env.db)
    con.execute(sql)
    con.commit()
    con.close()


def _send(env, *entries):
    """The deck's request: its decisions in the order chosen, each naming its role by the card's short ref."""
    b = env.browser
    status, hdrs, text = b.post("/disposicion", {"csrf": b.csrf(), "lote": json.dumps(entries)}, headers=JSON)
    assert status == 200 and hdrs["Content-Type"] == "application/json; charset=utf-8"  # never a redirect
    return json.loads(text)


def _decide(env, key, **form):
    """One decision sent as the deck sends it, and its result."""
    return _send(env, {"r": deck_ui.ref(key), **form})["resultados"][0]


def _card_form(env, title):
    cards = env.browser.get("/?carril=decidir")[2].split("<article")[1:]
    card = next(c for c in cards if f"<h2 class=deck-title>{title}</h2>" in c)
    return card.split("<div class=deck-form>")[1].split("</article>")[0]
