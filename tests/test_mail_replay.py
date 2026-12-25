"""The private replay tool and the sync paths that must write nothing or read past the old cap.

Source: the task's words (a private replay tool that writes nothing and prints verdicts only, compared with a
private file of expected ids; sync --dry-run writes nothing; after an update or a Gmail reconnect re-check every
stored event by id and re-read since the last good sync, paginated past the 200 cap, keeping handled and offer
marks and a dated copy of the old file)."""
import datetime
import hashlib
import io
import json
import os

from tooling import gmail_alerts as gm
from tooling import mail_replay as rp
from tooling import mail_replies as mr
from tests.support_discover import TODAY, fake_client
from tests.support_gmail_alerts import _connected
from tests.support_mail_process import EXPECTED, NOISE, PROCESS, MailboxGoogle, mail

FILLER = {f"f{i:03d}": ("friend@unrelated.test", mail("friend@unrelated.test", "Lunch", "Tuesday?", "Tue, 15 Dec"))
          for i in range(230)}  # more than MAX_MESSAGES, so the process is read only by a listing with no such cap


def _digest(*paths):
    return [hashlib.sha256(open(p, "rb").read()).hexdigest() if os.path.exists(p) else None for p in paths]


def _expected_file(tmp_path, env, **changes):
    want = {i: {**v, "key": env.role_key} for i, v in EXPECTED.items()}
    want["p10"]["date"] = "2027-01-04"
    want.update(changes)
    path = tmp_path / "mail_expected.json"
    path.write_text(json.dumps(want))
    return str(path)


def _replay(process_env, tmp_path, stub_credential_store, expected):
    google = MailboxGoogle({**FILLER, **NOISE, **PROCESS})
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    out = io.StringIO()
    code = rp.main(["--expected", expected], http=gm.Http(google), keychain=kc, out=out)
    return code, out.getvalue(), google


def test_the_replay_reads_eleven_of_eleven_on_the_right_role_prints_no_text_and_writes_nothing(
        process_env, stub_credential_store, tmp_path):
    code, out, _ = _replay(process_env, tmp_path, stub_credential_store, _expected_file(tmp_path, process_env))
    assert code == 0
    lines = out.splitlines()
    assert lines[-1] == "11 of 11 expected read right; extra 0, wrong 0, missing 0"
    rows = [line.split("\t") for line in lines[:-1]]
    assert sorted(r[0] for r in rows) == sorted(PROCESS)
    assert {r[5] for r in rows} == {"ok"} and {r[1] for r in rows} == {"exampleco.jobs", "exampleco.com.mx"}
    assert [r[4] for r in rows if r[0] == "p10"] == ["2027-01-04 14:00 America/Monterrey"]
    for word in ("assessment", "interview", "Backend", "recruiter", "Lunch", "maria", "Phone"):
        assert word not in out  # ids, domains, kinds, role keys and dates only
    assert not process_env.events.exists()


def test_the_replay_leaves_the_pipeline_the_events_and_the_state_as_they_were(process_env, stub_credential_store, tmp_path):
    google = MailboxGoogle({**NOISE, **PROCESS})
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    seen = _digest(process_env.db, str(process_env.events), state)
    rp.main(["--expected", _expected_file(tmp_path, process_env)], http=gm.Http(google), keychain=kc, out=io.StringIO())
    assert _digest(process_env.db, str(process_env.events), state) == seen


def test_the_replay_names_what_is_missing_wrong_or_extra(process_env, stub_credential_store, tmp_path):
    want = _expected_file(tmp_path, process_env, ghost={}, p11={"kind": "reply"})
    del_key = json.loads(open(want).read())
    del del_key["p01"]
    open(want, "w").write(json.dumps(del_key))
    code, out, _ = _replay(process_env, tmp_path, stub_credential_store, want)
    verdict = {line.split("\t")[0]: line.split("\t")[-1] for line in out.splitlines()[:-1]}
    assert (verdict["ghost"], verdict["p11"], verdict["p01"], verdict["p02"]) == ("missing", "wrong", "extra", "ok")
    assert code == 1


def test_a_listing_goes_past_the_two_hundred_message_cap_with_a_cursor(process_env, stub_credential_store, tmp_path):
    _, _, google = _replay(process_env, tmp_path, stub_credential_store, _expected_file(tmp_path, process_env))
    listed = [c for c in google.calls if c[1] == "/messages" and not c[2].get("q", "").startswith("from:")]
    assert len(listed) == 3 and listed[-1][2]["pageToken"] == "200"  # 245 messages, 100 a page


def _stored(env):
    """Events as an older version left them: noise kept, one mail of the process on the wrong role with the person's
    marks, one an offer, one whose message Gmail no longer has, and the offer's own reply-by date."""
    return [
        {"id": "n01", "company": "Example Co", "kind": "reply", "at": "2026-12-15", "key": env.advanced_key},
        {"id": "p10", "company": "Example Co", "kind": "invite", "at": "2026-12-22", "key": env.advanced_key,
         "handled": "2026-12-23", "how": "answered"},
        {"id": "p08", "company": "Example Co", "kind": "invite", "at": "2026-12-21", "key": env.advanced_key, "offer": True},
        {"id": "gone01", "company": "Example Co", "kind": "reply", "at": "2026-12-01", "key": env.advanced_key},
        {"id": "fecha-oferta:k", "key": env.advanced_key, "company": "Example Co", "at": "2026-12-24", "on": "deadline",
         "date": "2027-01-10", "time": ""},
    ]


def _fetch(google):
    return lambda mid: google.messages[mid][1] if mid in google.messages else None


def test_the_recheck_moves_cleans_and_keeps_marks_and_a_dated_copy(process_env, tmp_path):
    google = MailboxGoogle({**NOISE, **PROCESS})
    mr.save_events(_stored(process_env), str(process_env.events))
    old = process_env.events.read_bytes()
    counts = mr.recheck_events(_fetch(google), events_path=str(process_env.events), today="2026-12-25")
    by_id = {e["id"]: e for e in mr.load_events(str(process_env.events))}
    assert sorted(by_id) == ["fecha-oferta:k", "gone01", "p08", "p10"]  # the order receipt is noise now
    assert counts == {"checked": 4, "dropped": 1, "moved": 2, "unlinked": 0, "unchanged": 2}
    assert by_id["p10"]["key"] == process_env.role_key
    assert (by_id["p10"]["handled"], by_id["p10"]["how"], by_id["p10"]["date"]) == ("2026-12-23", "answered", "2027-01-04")
    assert by_id["p08"]["offer"] is True and by_id["p08"]["key"] == process_env.role_key
    assert by_id["gone01"]["key"] == process_env.advanced_key  # Gmail no longer has it: it stays as it was
    assert by_id["fecha-oferta:k"]["date"] == "2027-01-10"
    assert open(f"{process_env.events}.antes-2026-12-25", "rb").read() == old


def test_a_dry_recheck_writes_no_file_and_no_copy(process_env, tmp_path):
    google = MailboxGoogle({**NOISE, **PROCESS})
    mr.save_events(_stored(process_env), str(process_env.events))
    seen = process_env.events.read_bytes()
    counts = mr.recheck_events(_fetch(google), events_path=str(process_env.events), today="2026-12-25", dry_run=True)
    assert counts["dropped"] == 1 and counts["moved"] == 2
    assert process_env.events.read_bytes() == seen
    assert sorted(os.listdir(tmp_path)).count("mail_events.json.antes-2026-12-25") == 0


def test_a_dry_run_sync_writes_no_event_no_state_and_no_pipeline_change(process_env, stub_credential_store, tmp_path):
    google = MailboxGoogle({**FILLER, **NOISE, **PROCESS})
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    mr.save_events(_stored(process_env), str(process_env.events))
    seen = _digest(state, str(process_env.events), process_env.db)
    summary = gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY, dry_run=True,
                      targets_path=str(tmp_path / "absent.yaml"), state_path=state,
                      on_other=mr.handler(dry_run=True), recheck=mr.Recheck())
    assert sorted(e["id"] for e in summary["mail_events"]) == sorted(set(PROCESS) - {"p08", "p10"})  # these two are stored already
    assert summary["rechecked"]["dropped"] == 1
    assert _digest(state, str(process_env.events), process_env.db) == seen


def test_a_sync_after_a_reconnect_rereads_since_the_last_good_one_and_judges_the_stored_events_once(
        process_env, stub_credential_store, tmp_path):
    google = MailboxGoogle({**FILLER, **NOISE, **PROCESS})
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)  # a fresh grant: no history id, a recheck due
    last = (datetime.datetime.now() - datetime.timedelta(days=30)).isoformat(timespec="seconds")
    saved = json.load(open(state))
    json.dump({**saved, "last_sync": last}, open(state, "w"))
    mr.save_events(_stored(process_env), str(process_env.events))
    first = gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY, targets_path=str(tmp_path / "absent.yaml"),
                    state_path=state, on_other=mr.handler(), recheck=mr.Recheck())
    queries = [c[2]["q"] for c in google.calls if c[1] == "/messages" and not c[2].get("q", "").startswith("from:")]
    assert queries and queries[0].startswith("after:") and int(queries[0][6:]) < datetime.datetime.now().timestamp() - 30 * 86400
    assert len(first["mail_events"]) == len(PROCESS) - 2 and first["rechecked"]["dropped"] == 1
    assert "recheck" not in json.load(open(state)) and json.load(open(state))["mail_rules"] == mr.RULES_VERSION
    google.history_expired = True
    second = gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY, targets_path=str(tmp_path / "absent.yaml"),
                     state_path=state, on_other=mr.handler(), recheck=mr.Recheck())
    assert "rechecked" not in second


def test_the_recheck_runs_before_new_mail_is_linked(process_env, stub_credential_store, tmp_path):
    anonymous = ("no-reply@exampleco.jobs", mail("no-reply@exampleco.jobs", "Update on your application",
                                                  "Thank you for your application.", "Mon, 21 Dec"))
    google = MailboxGoogle({"a01": anonymous, "p10": PROCESS["p10"]})
    state = str(tmp_path / "gmail.json")
    kc = _connected(google, state)
    mr.save_events([{"id": "p10", "company": "Example Co", "kind": "invite", "at": "2026-12-22", "key": process_env.advanced_key}],
                   str(process_env.events))
    summary = gm.sync(kc, http=gm.Http(google), client=fake_client(), today=TODAY, targets_path=str(tmp_path / "absent.yaml"),
                      state_path=state, on_other=mr.handler(), recheck=mr.Recheck())
    assert [e["key"] for e in summary["mail_events"]] == [process_env.role_key]  # not the role the old rules filed p10 on
    assert {e["id"]: e["key"] for e in mr.load_events(str(process_env.events))} == {
        "p10": process_env.role_key, "a01": process_env.role_key}


def test_an_event_kept_as_it_was_still_takes_the_role_the_others_agree_on(process_env):
    google = MailboxGoogle(PROCESS)
    mr.save_events([{"id": "p10", "company": "Example Co", "kind": "invite", "at": "2026-12-22", "key": process_env.role_key},
                    {"id": "gone01", "company": "Example Co", "kind": "reply", "at": "2026-12-01", "key": ""}],
                   str(process_env.events))
    mr.recheck_events(_fetch(google), events_path=str(process_env.events), today="2026-12-25")
    assert {e["id"]: e["key"] for e in mr.load_events(str(process_env.events))}["gone01"] == process_env.role_key
