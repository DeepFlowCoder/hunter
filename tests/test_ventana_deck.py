"""Quitting Hunter's own window while Por decidir still holds decisions: the real Ventana (tests/ventana_harness, a real
WKWebView placed off every display) against the real server on synthetic data.

Intent source: the deck waits 8 s before it sends a decision and sends what waits as its page goes away, but quitting
the window takes no page away; a lab run of the window found that two decisions and Cmd+Q a second later, with the
window open or closed first, reached the server in none of eight runs. Every way out (Cmd+Q, Cmd+Q after closing the
window, a stop signal, the update that stops the server first) must deliver them before the app ends, in the order
chosen, each once.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_app import _db, _key, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_ventana import (  # noqa: F401 (fixtures and helpers)
    HOSTED_MACOS_NO_SCREEN, _remove_harness_plist, harness, run_harness, write_vive)
from tooling import decidir_ui, deck_ui

pytestmark = [pytest.mark.skipif(not (sys.platform == "darwin" and shutil.which("swiftc")), reason="needs macOS and swiftc"),
              HOSTED_MACOS_NO_SCREEN]


@pytest.mark.parametrize("way", ["deck-quit", "deck-close-quit", "deck-signal", "deck-update"])
def test_every_way_out_of_the_window_delivers_the_decks_waiting_decisions_first(harness, running, tmp_path, monkeypatch, way):
    lotes, decided = [], []  # what each deck request carried; each decision the server took, with its wall-clock time
    real_lote, real_once = decidir_ui.Views._lote, decidir_ui.Views._once

    def _lote(text):
        entries = real_lote(text)
        lotes.append([(e.get("r"), e.get("d")) for e in entries or []])
        return entries

    def _once(self, h, form):
        out = real_once(self, h, form)
        decided.append((time.time(), form.get("k"), form.get("d"), out["ok"]))
        return out
    monkeypatch.setattr(decidir_ui.Views, "_lote", staticmethod(_lote))
    monkeypatch.setattr(decidir_ui.Views, "_once", _once)
    link = f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}"
    stopped = tmp_path / "apagado"  # when `servidor --apagar` ran, wall-clock seconds
    servidor = tmp_path / "servidor"
    servidor.write_text(f'#!/bin/sh\n[ "$1" = "--log" ] && {{ echo "{tmp_path / "app.log"}"; exit 0; }}\n'
                        f'[ "$1" = "--canal" ] && exit 0\n'
                        f'[ "$1" = "--apagar" ] && {{ "{sys.executable}" -c "import time; print(time.time())" > "{stopped}"; exit 0; }}\n'
                        f'export HUNTER_LOCK="{tmp_path / "vive.lock"}" HUNTER_STOP="{tmp_path / "parar"}"\n'
                        f'VIVE="{write_vive(tmp_path)}"\necho "{link}"\nexec "$VIVE"\n')
    servidor.chmod(0o755)
    try:
        got, run = run_harness(harness, way, servidor, tmp_path, timeout=120)
    finally:
        subprocess.run(["defaults", "delete", "hunter-harness-" + tmp_path.name], capture_output=True)
        _remove_harness_plist("hunter-harness-" + tmp_path.name)
    assert got["home"] and got["deckLive"], got
    assert got.get("visibleAfterClose", False) is False
    assert got["waiting"].startswith("Descartada: "), got  # the newest decision was still in its 8 s wait at the quit
    marks = {}  # the harness's wall-clock lines: when the way out was asked for, and when the app ended
    for line in run.stdout.splitlines():
        if line.startswith(('{"asked"', '{"ended"')):
            marks.update(json.loads(line))
    first, second = got["chosen"]
    assert first and second and first != second
    a, b = _key(running, first), _key(running, second)
    end = float(stopped.read_text()) if stopped.exists() else marks.get("ended")
    keep = os.environ.get("HUNTER_DECK_QUIT_RECORD")  # the proof run keeps what the server met here, one file per way
    if keep:
        title = {deck_ui.ref(a): first, deck_ui.ref(b): second, a: first, b: second}
        Path(keep, way + ".json").write_text(json.dumps({
            "chosen": got["chosen"], "requests": [[(title.get(r, r), d) for r, d in lote] for lote in lotes],
            "decided": [(round(t - marks["asked"], 3), title.get(k, k), d, ok) for t, k, d, ok in decided],
            "kept": [(title.get(k, k), c) for k, c in _db(running, "SELECT key, choice FROM app_decisions ORDER BY id")],
            "ended_after_asked": end and round(end - marks["asked"], 3), "returncode": run.returncode,
            "server_left_running": run.left}, ensure_ascii=False, indent=1))
    # One request, both decisions in the order chosen; each decided once, and both are kept.
    assert lotes == [[(deck_ui.ref(a), "aplicar"), (deck_ui.ref(b), "descartar")]], (lotes, run.stderr[-2000:])
    assert [(k, d, ok) for _, k, d, ok in decided] == [(a, "aplicar", True), (b, "descartar", True)]
    assert _db(running, "SELECT key, choice FROM app_decisions ORDER BY id") == [(a, "To Apply"), (b, "Skipped")]
    # Before the app ended, or before the server was stopped for the update; and the window went on once the server
    # answered, well before its 5 s deadline.
    assert end is not None and marks["asked"] <= decided[0][0] and decided[-1][0] < end < decided[-1][0] + 2.5, (marks, decided, end)
    assert run.returncode == 0, run.stderr[-2000:]
    if way != "deck-update":
        assert run.left, "quitting the window must leave the server running"
