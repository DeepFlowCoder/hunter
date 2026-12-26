#!/usr/bin/env python3
"""Replay the mail reader on the person's own recent Gmail and compare it with what they expect.

Reads the last days of mail over the same read-only Gmail grant, judges each message with today's rules
(`mail_replies.judge` and `mail_recruiters.judge`) in memory, and prints one verdict line per message the reader
keeps: its id, the sender's domain, the kind, the role it links to and the date it reads. Never a subject, a
sender's name or any text of a mail. Writes nothing: not the events, not the Gmail state, not the pipeline (with
`--modelo`, only the model's own usage record and its last-read summary).

`--seguir ID` simulates the person pressing «Seguir» on a recruiter-message id without writing: the company hint
prefilled from its subject (or `--empresa NAME`) becomes a followed company whose future process mail is linked to
that message's captured-opportunity key, which is how the invitation after a recruiter message is shown linked.

The person's expected result is a private file under data/ (MAIL_EXPECTED, default data/mail_expected.json):
either a list of message ids, or an object from each id to what it should read, any of {"key", "kind", "date", "company"}
(the company only of a recruiter proposal, which prints it as `company=NAME`, followed by `modelo` when the model read it).
Every kept message is then `ok`, `wrong` (expected, but read differently), or `extra` (not expected: noise); an
expected id the reader does not keep is `missing`.

`--modelo` reads each kept mail with the model of the «correo» use too (it must be turned on in Fuentes), exactly as a
Gmail read would: scrubbed excerpt out, quotes checked in code. It sends mail to the chosen company and spends from the
daily budget; it still writes nothing of the person's. After the verdicts it prints how many reads the model did, how many
the rules did instead and why, the tokens and the cost of the run, and the cost of a month at the same rate. Run the
replay once without and once with `--modelo` over the same days to compare the two summaries.

CLI:
  python3 -m tooling.mail_replay [--days 45] [--expected PATH] [--seguir ID]... [--empresa NAME] [--modelo]
"""
import argparse
import json
import os
import sys

from tooling import discover, mail_llm, mail_recruiters, mail_replies, pipeline_db, providers
from tooling import second_reader as sr
from tooling import gmail_alerts as gm

EXPECTED = os.environ.get("MAIL_EXPECTED") or os.path.join(discover.ROOT, "data", "mail_expected.json")
DEFAULT_DAYS = 45


def load_expected(path):
    """{id: {key?, kind?, date?}} from the private file, or None when there is none."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError:
        return None
    if isinstance(data, dict):
        return {str(k): v if isinstance(v, dict) else {} for k, v in data.items()}
    return {str(i): {} for i in data}


def replay(http, token, *, days=DEFAULT_DAYS, companies=None, follow=(), company_override="", reader=None):
    """-> the events the reader keeps for the last `days` days of mail, oldest first, as `judge` makes them.

    A recruiter message is kept as kind "opportunity" with its date and company hint (never its body). With its
    id in `follow`, it is shown followed and its company's later mail links to the key a capture would create.
    """
    base = dict(companies if companies is not None else mail_replies.pipeline_companies())
    meta = []
    for msg_id in gm._list_query(http, token, f"newer_than:{int(days)}d", None, gm.MAX_REREAD):
        sender = gm._from_of(http, token, msg_id)
        if not sender or sender == gm.SENDER:
            continue
        meta.append((msg_id, sender))
    proposals = []
    for msg_id, sender in meta:
        if not mail_recruiters.is_recruiter(sender):
            continue
        event = mail_recruiters.judge(msg_id, sender, lambda m=msg_id: gm._meta_of(http, token, m))
        if event:
            if reader is not None:
                event = mail_recruiters.with_reading(event, reader.read(gm._raw(http, token, msg_id), event["at"], ("company", "title")))
            event["domain"] = sender.rsplit("@", 1)[-1]
            event.setdefault("key", "")
            proposals.append(event)
    followed = {}
    for msg_id in follow:
        found = next((p for p in proposals if p["id"] == msg_id), None)
        if found is None:
            continue
        company = (company_override or found.get("company") or "").strip()
        token_company = mail_replies._token(company)
        if not token_company:
            continue
        title = (found.get("title") or "").strip() or f"Oportunidad de {company}"
        key = f"nourl::{pipeline_db.slugkey(company, title)}::0"
        found["state"] = "seguida"
        found["key"] = key
        if len(token_company) >= 4:
            if token_company in followed:
                company, keys = followed[token_company]
                if key not in keys:
                    keys.append(key)
            else:
                followed[token_company] = (company, [key])
    all_companies = {**base, **{tok: company for tok, (company, _) in followed.items()}}
    followed_keys = {tok: tuple(keys) for tok, (_, keys) in followed.items()}
    kept = []
    for msg_id, sender in meta:
        if mail_recruiters.is_recruiter(sender):
            continue
        event = mail_replies.judge(msg_id, sender, lambda m=msg_id: gm._raw(http, token, m),
                                   companies=all_companies, prior=kept, followed=followed_keys, reader=reader)
        if event:
            event["domain"] = sender.rsplit("@", 1)[-1]
            kept.append(event)
    linked = [e for e in kept if e["key"]]
    for event in kept:
        if not event["key"]:
            event["key"] = mail_replies._single(event["company"], linked)
    kept.extend(proposals)
    kept.sort(key=lambda e: str(e.get("at") or ""))
    return kept


def verdicts(events, expected):
    """-> [(event, verdict)] and the expected ids nobody kept."""
    out = []
    for e in events:
        if expected is None:
            out.append((e, ""))
        elif e["id"] not in expected:
            out.append((e, "extra"))
        else:
            want = expected[e["id"]]
            same = all(str(e.get(k) or "") == str(want[k]) for k in ("key", "kind", "date", "company") if k in want)
            out.append((e, "ok" if same else "wrong"))
    missing = [] if expected is None else sorted(set(expected) - {e["id"] for e in events})
    return out, missing


def _model_line(model, used, days):
    """What the run's model reads did and cost: counts, tokens and dollars, never a mail, a quote or a reason with text."""
    mine = [e for e in used if e.get("via") == mail_llm.USE]
    usd = sum(providers.cost(e["model"], e) or 0 for e in mine)
    tokens = (sum(e["input_tokens"] for e in mine), sum(e["output_tokens"] for e in mine))
    return (f"model {model.counts['model']} read, rules {model.counts['rules']} instead ({model.reason or 'no reason'}); "
            f"{len(mine)} sends, {tokens[0]} tokens in, {tokens[1]} out; US${usd:.4f} for {days} days, "
            f"about US${usd * 30 / max(days, 1):.2f} a month")


def main(argv=None, *, http=None, keychain=None, out=None, model_keychain=None, model_api=None):
    ap = argparse.ArgumentParser(prog="mail_replay.py", description="Replay the mail reader on your recent Gmail; prints verdicts, writes nothing.")
    ap.add_argument("--days", type=int, default=DEFAULT_DAYS)
    ap.add_argument("--expected", default=EXPECTED, help="private file of expected message ids (default: data/)")
    ap.add_argument("--seguir", action="append", default=[], metavar="ID",
                    help="simulate pressing Seguir on this recruiter-message id; writes nothing")
    ap.add_argument("--empresa", default="", help="company to follow with --seguir (default: from the subject)")
    ap.add_argument("--modelo", action="store_true", help="also read each mail with the «correo» model (must be on); sends scrubbed text")
    a = ap.parse_args(argv)
    out = out or sys.stdout
    http = http or gm.Http()
    model = None
    if a.modelo:
        model = mail_llm.reader(keychain=model_keychain, api=model_api)
        if model is None:
            print(f"modelo: {mail_llm.summary().get('reason') or 'La lectura del correo con un modelo está apagada; enciéndela en Fuentes → Gmail.'}",
                  file=sys.stderr)
            return 1
    spent = len(list(sr._usage_entries())) if a.modelo else 0
    try:
        token = gm.access_token(keychain or gm.Keychain(), http)
        events = replay(http, token, days=a.days, follow=a.seguir, company_override=a.empresa, reader=model)
    except gm.GmailError as e:
        print(f"gmail: {e}", file=sys.stderr)
        return 1
    expected = load_expected(a.expected)
    rows, missing = verdicts(events, expected)
    for e, verdict in rows:
        named = [f"company={e.get('company') or '-'}" + (" modelo" if e.get("lectura") else "")] if e["kind"] == "opportunity" else []
        print("\t".join([e["id"], e["domain"], e["kind"], (e["key"] or "unlinked")[-48:],
                         " ".join(x for x in (e.get("date", ""), e.get("time", "")) if x) or "-", *named,
                         verdict]).rstrip(), file=out)
    for msg_id in missing:
        print(f"{msg_id}\t-\t-\t-\t-\tmissing", file=out)
    if expected is not None:
        ok = sum(v == "ok" for _, v in rows)
        print(f"{ok} of {len(expected)} expected read right; extra {sum(v == 'extra' for _, v in rows)}, "
              f"wrong {sum(v == 'wrong' for _, v in rows)}, missing {len(missing)}", file=out)
    if model is not None:
        print(_model_line(model, list(sr._usage_entries())[spent:], a.days), file=out)
    if expected is not None:
        return 0 if ok == len(expected) and not any(v in ("extra", "wrong") for _, v in rows) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
