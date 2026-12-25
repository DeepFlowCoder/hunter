"""The Mac's side of the iPhone app's keys (tooling/phone_keys.py).

Intent (the phone plan's part on credentials that cannot be repeated): the Mac proves it holds the pairing's key
and checks signed requests with texts the iPhone builds the same way, so both sides are pinned to the vectors in
ios/HunterCore/Tests/HunterCoreTests/Fixtures/signing.json, computed with openssl apart from either side;
HunterCore's SigningTests read the same file.
"""
import base64
import json
import os

from tooling import gmail_alerts, phone_keys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VECTORS = os.path.join(ROOT, "ios", "HunterCore", "Tests", "HunterCoreTests", "Fixtures", "signing.json")
ITEM = f"{phone_keys.SERVICE}|{phone_keys.ACCOUNT}"


def vectors():
    with open(VECTORS, encoding="utf-8") as f:
        return json.load(f)


def test_the_proof_and_the_request_texts_and_signatures_match_the_shared_vectors():
    v = vectors()
    p = v["proof"]
    text = phone_keys.proof_text(p["purpose"], p["device"], p["nonce"], p["server"], p["time"])
    assert text == p["text"]
    assert phone_keys.sign(phone_keys.unb64url(p["key"]), text) == p["signature"]
    r = v["request"]
    text = phone_keys.request_text(r["purpose"], r["device"], r["method"], r["target"], r["time"], r["nonce"], r["server"])
    assert text == r["text"]
    assert phone_keys.sign(phone_keys.unb64url(r["key"]), text) == r["signature"]
    assert phone_keys.parse_header(r["header"]) == {"device": r["device"], "time": r["time"], "nonce": r["nonce"],
                                                    "server": r["server"], "signature": r["signature"]}


def test_a_header_that_is_not_exactly_the_signed_form_is_not_read():
    header = vectors()["request"]["header"]
    for bad in ("", "Bearer x", header.replace("Hunter ", "hunter "), header + " ", header.replace(", ", ","),
                header.replace("hora=1798160042", "hora=-1"), header[:-1]):
        assert phone_keys.parse_header(bad) is None


def test_the_store_verifies_the_shared_request_vector_once_on_its_own_server_run():
    r = vectors()["request"]

    class Keychain:
        value = base64.b64encode(json.dumps({"v": 1, "dispositivos": {r["device"]: {
            "app": r["key"], "extensiones": r["key"]}}}).encode()).decode()

        def get(self, account):
            return self.value if account == phone_keys.ACCOUNT else None

    store = phone_keys.Store(keychain=Keychain(), clock=lambda: r["time"] + 30)
    store.server = r["server"]
    signed = phone_keys.parse_header(r["header"])
    assert store.verify(signed, r["purpose"], r["method"], r["target"]) is True
    assert store.verify(signed, r["purpose"], r["method"], r["target"]) is False  # the same nonce again


def test_minting_keeps_only_the_devices_still_paired_and_the_last_one_out_deletes_the_item(stub_credential_store):
    store = phone_keys.Store()
    first = store.mint("primero1", keep=[])
    store.mint("segundo2", keep=["primero1"])
    store.mint("tercero3", keep=["segundo2"])  # primero1 was unlinked meanwhile
    saved = json.loads(base64.b64decode(stub_credential_store.items()[ITEM]))["dispositivos"]
    assert set(saved) == {"segundo2", "tercero3"} and first[0] not in json.dumps(saved)
    store.keep_only(["tercero3"])
    assert set(json.loads(base64.b64decode(stub_credential_store.items()[ITEM]))["dispositivos"]) == {"tercero3"}
    store.keep_only([])
    assert ITEM not in stub_credential_store.items()


def test_a_new_server_run_reads_the_keys_back_and_an_unparsable_item_counts_as_none(stub_credential_store):
    app_key, _ = phone_keys.Store().mint("primero1", keep=[])
    again = phone_keys.Store()
    answer = again.proof("primero1", "app", "n" * 24)
    assert answer["firma"] == phone_keys.sign(phone_keys.unb64url(app_key), phone_keys.proof_text(
        "app", "primero1", "n" * 24, again.server, answer["hora"]))
    gmail_alerts.Keychain(service=phone_keys.SERVICE).set(phone_keys.ACCOUNT, "bm90LWpzb24=")  # "not-json"
    assert phone_keys.Store().proof("primero1", "app", "n" * 24) is None
