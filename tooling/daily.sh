#!/usr/bin/env bash
# daily.sh — the one daily command: discover new roles, then score them.
#
#   tooling/daily.sh   # discover.py run; LinkedIn alerts (Gmail + inbox); retry pending JDs; posting checks; triage.py daily --report
#
# Discovery failing (e.g. no network) does not skip triage: yesterday's queue
# still deserves a report. The exit code is non-zero if any step failed.
# Each step takes the app's lock itself, only around its database, state and
# cache reads and writes (pipeline_db.lock), never around the network: this runs
# beside the app, whose screens keep answering meanwhile.
set -uo pipefail

cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"

"$PY" -m tooling.discover run
discover_rc=$?

# LinkedIn alert emails, read-only from Gmail when connected (docs/gmail.md) and
# from any saved to data/linkedin/inbox/. Never fetches linkedin.com. --replies
# also detects replies/rejections/invites from pipeline companies and ATS
# senders (D3; tooling/mail_replies.py) and stores only the resulting state.
"$PY" -m tooling.mail_sync sync --if-connected --replies
gmail_rc=$?
"$PY" -m tooling.capture_mail
capture_rc=$?
"$PY" -m tooling.linkedin_alerts run --inbox
linkedin_rc=$?
[ "$gmail_rc" -eq 0 ] || linkedin_rc=$gmail_rc
[ "$capture_rc" -eq 0 ] || linkedin_rc=$capture_rc

# Retry the JD of roles still in "needs JD" against the company boards (the
# posting may have gone up after the alert, or the board may have been down).
"$PY" -m tooling.linkedin_alerts resolve
resolve_rc=$?

# Ask each open role's own site whether it still publishes it; an undecided one it no longer lists becomes
# «Caducada» before triage (tooling/expiry.py). A site that does not answer changes nothing.
"$PY" -m tooling.expiry check
expiry_rc=$?

"$PY" -m tooling.triage daily --report
triage_rc=$?

# The daily notice (one per day, never on weekends) is a nicety: its failure
# must not mark the day's search as failed.
"$PY" -m tooling.daily_notice send || true

if [ "$discover_rc" -ne 0 ] || [ "$linkedin_rc" -ne 0 ] || [ "$resolve_rc" -ne 0 ] || [ "$expiry_rc" -ne 0 ] || [ "$triage_rc" -ne 0 ]; then
  echo "daily: discover exit $discover_rc, linkedin exit $linkedin_rc, resolve exit $resolve_rc, expiry exit $expiry_rc, triage exit $triage_rc" >&2
  exit 1
fi
