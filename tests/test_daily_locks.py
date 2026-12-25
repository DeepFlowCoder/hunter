"""Short locks for the scheduled daily run (tooling/scheduled_daily.py, tooling/daily.sh and each step it runs).

Intent (the request for short locks): las pantallas siguen respondiendo durante la búsqueda programada; el candado
cubre solo las lecturas y escrituras de la base y cachés, como ya hace run_daily(lock=); pruebas que fallan si una
petición espera al candado mientras corre la red, y que dos escritores no corrompen pipeline.sqlite. The Gmail tests
also keep what the person changes in Fuentes while a read is in its network part, which a lock that no longer spans
the read would otherwise undo. Recorded fixtures and synthetic data; no network.
"""
import concurrent.futures
import datetime
import fcntl
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time

import pytest

from tests import private_env
from tests.support_capture_mail import MailGoogle, message
from tests.support_discover import FIXTURES, URLS, fake_client
from tests.support_gmail_alerts import FakeGoogle, _connected
from tooling import apns, capture, capture_mail, daily_notice, discover, gmail_alerts as gm, pipeline_db, state_file, triage
from tooling import linkedin_alerts as li

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STANDIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "daily_standin")
TOKEN = "ab" * 32


def held():
    """Whether anyone holds the app's lock now: a new descriptor's flock fails while any holder has it."""
    with open(pipeline_db.DB + ".app.lock", "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(f, fcntl.LOCK_UN)
    return False


@pytest.fixture
def db_uses(monkeypatch):
    """("open" | "save", whether the lock was held) at each open and each save of pipeline.sqlite."""
    seen = []
    connect, commit_back = pipeline_db.connect, pipeline_db.commit_back

    def opened(*args, **kwargs):
        seen.append(("open", held()))
        return connect(*args, **kwargs)

    def saved(con, *args, **kwargs):
        seen.append(("save", held()))
        return commit_back(con, *args, **kwargs)

    monkeypatch.setattr(pipeline_db, "connect", opened)
    monkeypatch.setattr(pipeline_db, "commit_back", saved)
    return seen


def boards(monkeypatch, module=discover, name="PoliteClient", overrides=None):
    """Every board read the step makes, with whether the lock was held during it."""
    reads = []
    c = fake_client(overrides=overrides)  # before the patch: fake_client builds its client through discover.PoliteClient
    opener = c.opener

    def read(url, timeout, **kwargs):
        reads.append((url, held()))
        return opener(url, timeout, **kwargs)

    c.opener = read
    monkeypatch.setattr(module, name, lambda: c)
    return reads


class Held:
    """Notes, at each Gmail request, whether the app's lock was held."""

    def __init__(self, *args, **kwargs):
        self.held = []
        super().__init__(*args, **kwargs)

    def __call__(self, *args):
        self.held.append(held())
        return super().__call__(*args)


class HeldGoogle(Held, FakeGoogle):
    pass


class HeldMailGoogle(Held, MailGoogle):
    pass


def gmail(google, tmp_path, monkeypatch):
    state = str(tmp_path / "gmail_state.json")
    _connected(google, state)
    google.held.clear()
    monkeypatch.setattr(gm, "STATE_PATH", state)
    real = gm.Http
    monkeypatch.setattr(gm, "Http", lambda: real(google))
    return state


def test_the_board_step_reads_boards_with_the_lock_free_and_saves_under_it(env, db_uses, monkeypatch):
    reads = boards(monkeypatch)
    assert discover.main(["run", "--targets", env.targets]) == 0
    assert {url for url, _ in reads} == set(URLS)
    assert not [url for url, was_held in reads if was_held]
    assert ("save", True) in db_uses and all(was_held for _, was_held in db_uses)


def test_the_gmail_step_reads_mail_and_boards_with_the_lock_free_and_saves_under_it(env, db_uses, tmp_path, monkeypatch):
    google = HeldGoogle()
    gmail(google, tmp_path, monkeypatch)
    reads = boards(monkeypatch)
    assert gm.main(["sync", "--if-connected", "--replies", "--targets", env.targets]) == 0
    assert google.held and not any(google.held)
    assert reads and not [url for url, was_held in reads if was_held]
    assert ("save", True) in db_uses and all(was_held for _, was_held in db_uses)


def test_capture_by_mail_reads_gmail_and_the_posting_with_the_lock_free_and_saves_under_it(env, db_uses, tmp_path,
                                                                                            monkeypatch, capsys):
    google = HeldMailGoogle({"good": message()})
    gmail(google, tmp_path, monkeypatch)
    reads = boards(monkeypatch, capture, "client")
    monkeypatch.setattr(capture.discover, "TARGETS_PATH", env.targets)
    assert capture_mail.main() == 0
    assert "Captura por correo: 1 vacante(s)" in capsys.readouterr().out
    assert google.held and not any(google.held)
    assert reads and not [url for url, was_held in reads if was_held]
    assert ("save", True) in db_uses and all(was_held for _, was_held in db_uses)


@pytest.mark.parametrize("command", ["run", "resolve"])
def test_the_linkedin_steps_read_boards_with_the_lock_free_and_use_the_database_under_it(env, db_uses, tmp_path,
                                                                                         monkeypatch, command):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    shutil.copyfile(os.path.join(FIXTURES, "linkedin_alert.eml"), inbox / "alerta.eml")
    if command == "resolve":  # the alert's roles first, so some wait for a description
        li.run(li.read_inputs(inbox=str(inbox)), targets_path=env.targets, client=fake_client())
        db_uses.clear()
    reads = boards(monkeypatch)
    argv = ["run", "--inbox", str(inbox)] if command == "run" else ["resolve"]
    assert li.main([*argv, "--targets", env.targets]) == 0
    assert reads and not [url for url, was_held in reads if was_held]
    assert db_uses and all(was_held for _, was_held in db_uses)


@pytest.mark.parametrize("shown", [True, False])
def test_the_notice_goes_out_with_the_lock_free_and_is_recorded_under_it(env, tmp_path, monkeypatch, shown):
    discover.run(env.targets, client=fake_client())  # a pipeline for the sentence to sum up
    state = str(tmp_path / "daily_notice.json")
    monkeypatch.setattr(daily_notice, "STATE_PATH", state)
    seen = {"records": []}

    def notify(text, runner=None):
        seen["notice"] = held()
        return shown

    def deliver(tokens, runner=None, path=None):
        seen["push"] = held()
        return [{"token": TOKEN, "status": 410, "reason": "Unregistered"}]

    def drop_token(device_id, token, path=None):
        seen["drop"] = held()

    write = state_file.write

    def record(path, text):
        if path == state:
            seen["records"].append(held())
        write(path, text)

    monkeypatch.setattr(daily_notice, "_notify", notify)
    monkeypatch.setattr(apns, "targets", lambda: [("iphone", TOKEN)])
    monkeypatch.setattr(apns, "deliver", deliver)
    monkeypatch.setattr(apns.phone, "drop_token", drop_token)
    monkeypatch.setattr(state_file, "write", record)
    assert daily_notice.main(["send", "--force"]) == 0
    # Apple refused the only phone: without the Mac's notice the day's record is taken back.
    assert seen == {"notice": False, "push": False, "drop": True, "records": [True] if shown else [True, True]}


@pytest.mark.parametrize("change, form, kept", [
    ("/gmail/empresas", {"estado": "off"}, {"company_mail": False, "connected": True, "history_id": "1000"}),
    ("/gmail/etiqueta", {"label": "Empleos"}, {"label": "Empleos", "connected": True, "history_id": ""}),
    ("/gmail/desconectar", {}, {"connected": False, "history_id": ""}),
    (None, {}, {"connected": True, "history_id": "1000"}),
])
def test_a_change_made_in_fuentes_while_gmail_is_read_is_kept(running, change, form, kept):
    a, b = running.app, running.browser
    csrf = b.csrf("/fuentes")

    class ChangedMidRead(FakeGoogle):
        def __call__(self, method, url, headers, body, timeout):
            if change and url.split("?")[0].endswith("/messages") and not self.changed:
                self.changed = True  # the person presses the switch while the alerts are listed
                assert b.post(change, {"csrf": csrf, **form})[0] == 303
            return super().__call__(method, url, headers, body, timeout)

    google = ChangedMidRead()
    google.changed = False
    keychain = _connected(google, a.gmail_state)
    gm.sync(keychain, http=gm.Http(google), client=fake_client(), state_path=a.gmail_state, lock=a.lock)
    state = gm.load_state(a.gmail_state)
    assert {k: state.get(k) for k in kept} == kept
    assert state["last_sync"]


def fresh_board(env, tmp_path):
    """Example Co's recorded board under another name, as a new target: roles no run has seen. -> its file."""
    fresh = tmp_path / "freshco.json"
    with open(os.path.join(FIXTURES, "greenhouse_jobs.json"), encoding="utf-8") as f:
        fresh.write_text(f.read().replace("exampleco", "freshco").replace("Example Co", "Fresh Co")
                         .replace("400100", "500100"), encoding="utf-8")
    with open(env.targets, "a", encoding="utf-8") as f:
        f.write('- {company: "Fresh Co", bucket: global, ats: greenhouse, token: "freshco", geos: ["Remote"], '
                'why: "test board"}\n')
    return fresh


def found_per_board():
    con = sqlite3.connect(pipeline_db.DB)
    try:
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        return dict(con.execute("SELECT board, COUNT(*) FROM discovered GROUP BY board"))
    finally:
        con.close()


def undecided():
    con = sqlite3.connect(pipeline_db.DB)
    try:
        return [k for (k,) in con.execute("SELECT key FROM opportunities WHERE COALESCE(status,'')='' ORDER BY key")]
    finally:
        con.close()


def status(key):
    con = sqlite3.connect(pipeline_db.DB)
    try:
        return con.execute("SELECT status FROM opportunities WHERE key=?", (key,)).fetchone()[0]
    finally:
        con.close()


class Watched:
    """The app's lock, noting when a request first asks for it."""

    def __init__(self, lock):
        self.lock, self.asked = lock, threading.Event()

    def __enter__(self):
        self.asked.set()
        return self.lock.__enter__()

    def __exit__(self, *exc):
        return self.lock.__exit__(*exc)

    def __getattr__(self, name):
        return getattr(self.lock, name)


def test_a_decision_made_while_a_step_saves_waits_for_that_save_and_both_writes_stay(running, tmp_path, monkeypatch):
    # Two writers of pipeline.sqlite: the app, and a daily step with a lock of its own as in its own process. A save
    # copies the whole file back, so a decision saved inside the step's open-to-save window would be lost.
    b = running.browser
    fresh = fresh_board(running, tmp_path)
    boards(monkeypatch, overrides={discover.greenhouse_url("freshco"): (200, {}, fresh.read_bytes())})
    key = undecided()[0]
    csrf = b.csrf()
    saving, go = threading.Event(), threading.Event()
    commit_back = pipeline_db.commit_back

    def held_open(con, *args, **kwargs):
        if threading.current_thread() is step:  # the step stops between opening the database and saving it
            saving.set()
            go.wait(30)
        return commit_back(con, *args, **kwargs)

    monkeypatch.setattr(pipeline_db, "commit_back", held_open)
    watched = Watched(running.app.lock)
    monkeypatch.setattr(running.app, "lock", watched)
    step = threading.Thread(target=discover.main, args=(["run", "--targets", running.targets],))
    step.start()
    try:
        assert saving.wait(30)
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            decision = pool.submit(b.post, "/disposicion", {"csrf": csrf, "k": key, "d": "descartar"})
            assert watched.asked.wait(10)
            with pytest.raises(concurrent.futures.TimeoutError):
                decision.result(timeout=2)  # the app waits for the step's save instead of saving under it
            go.set()
            assert decision.result(timeout=30)[0] == 303
    finally:
        go.set()
        step.join(30)
    assert status(key) == "Skipped"
    found = found_per_board()
    assert found["freshco"] == found["exampleco"] > 0  # the same recorded board, the same filters


def test_screens_answer_while_the_scheduled_run_reads_a_board(running, tmp_path):
    b = running.browser
    fresh = fresh_board(running, tmp_path)
    child = tmp_path / "scheduled"
    conf = {"boards": {**{url: os.path.join(FIXTURES, name) for url, name in URLS.items()},
                       discover.greenhouse_url("freshco"): str(fresh)},
            "reached": str(tmp_path / "reached"), "gate": str(tmp_path / "gate"), "log": str(tmp_path / "reads.log"),
            "lock": pipeline_db.DB + ".app.lock"}
    paths = private_env.env_paths(child)
    os.makedirs(os.path.dirname(paths["DAILY_NOTICE_STATE"]), exist_ok=True)
    with open(paths["DAILY_NOTICE_STATE"], "w", encoding="utf-8") as f:  # today's notice already went out
        json.dump({"last_sent": datetime.date.today().isoformat()}, f)
    environment = {**os.environ, **paths,
                   "PIPELINE_DB": pipeline_db.DB, "PIPELINE_FMAP": pipeline_db.FMAP_PATH, "PIPELINE_XLSX": pipeline_db.XLSX,
                   "PIPELINE_JS": pipeline_db.JS, "PIPELINE_SQL": pipeline_db.SQL_DUMP,
                   "PIPELINE_JH_TASKS": pipeline_db.JH_TASKS, "PIPELINE_BACKUP_DIR": pipeline_db.BACKUP_DIR,
                   "OPPORTUNITIES_DIR": discover.OPPS_DIR, "DISCOVER_TARGETS": running.targets,
                   "PROFILES_DIR": triage.PROFILES_DIR, "TARGETING_PROFILE": triage.PRIVATE_PROFILE,
                   "PYTHONPATH": STANDIN, "DAILY_STANDIN": json.dumps(conf)}
    waiting = undecided()
    csrf = b.csrf()
    decided = []
    run = subprocess.Popen([sys.executable, os.path.join(ROOT, "tooling", "scheduled_daily.py")], cwd=ROOT,
                           env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            deadline = time.monotonic() + 60
            while not os.path.exists(conf["reached"]) and run.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
            assert os.path.exists(conf["reached"]), "the scheduled run never read a board"
            # The first board read is still open: Oportunidades and a decision answer meanwhile.
            assert pool.submit(b.get, "/").result(timeout=5)[0] == 200
            assert pool.submit(b.post, "/disposicion", {"csrf": csrf, "k": waiting[0], "d": "descartar"}
                               ).result(timeout=5)[0] == 303
            decided.append(waiting[0])
            open(conf["gate"], "w").close()
            for key in waiting[1:]:  # the app keeps deciding while the run ingests and scores
                if run.poll() is not None:
                    break
                assert b.post("/disposicion", {"csrf": csrf, "k": key, "d": "descartar"})[0] == 303
                decided.append(key)
    finally:
        open(conf["gate"], "w").close()
        output = run.communicate(timeout=120)[0].decode("utf-8", "replace")
    assert run.returncode == 0, output
    with open(conf["log"], encoding="utf-8") as f:
        reads = [json.loads(line) for line in f]
    assert set(conf["boards"]) <= {r["url"] for r in reads}
    assert not [r["url"] for r in reads if r["held"]]
    assert {k: status(k) for k in decided} == {k: "Skipped" for k in decided}
    found = found_per_board()
    assert found["freshco"] == found["exampleco"] > 0  # the same recorded board, the same filters
    assert os.path.isfile(os.path.join(paths["REPORTS_DIR"], f"{datetime.date.today().isoformat()}.html"))
