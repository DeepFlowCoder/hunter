#!/usr/bin/env bash
# daily.sh — the one daily command: discover new roles, then score them.
#
#   tooling/daily.sh   # discover.py run; LinkedIn alerts (Gmail + inbox); retry pending JDs; triage.py daily --report
#
# Discovery failing (e.g. no network) does not skip triage: yesterday's queue
# still deserves a report. The exit code is non-zero if any step failed.
set -uo pipefail

cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"

"$PY" tooling/discover.py run
discover_rc=$?

# LinkedIn alert emails, read-only from Gmail when connected (docs/gmail.md) and
# from any saved to data/linkedin/inbox/. Never fetches linkedin.com. --replies
# also detects replies/rejections/invites from pipeline companies and ATS
# senders (D3; tooling/mail_replies.py) and stores only the resulting state.
"$PY" tooling/gmail_alerts.py sync --if-connected --replies
gmail_rc=$?
"$PY" tooling/capture_mail.py
capture_rc=$?
"$PY" tooling/linkedin_alerts.py run --inbox
linkedin_rc=$?
[ "$gmail_rc" -eq 0 ] || linkedin_rc=$gmail_rc
[ "$capture_rc" -eq 0 ] || linkedin_rc=$capture_rc

# Retry the JD of roles still in "needs JD" against the company boards (the
# posting may have gone up after the alert, or the board may have been down).
"$PY" tooling/linkedin_alerts.py resolve
resolve_rc=$?

# The scheduler releases the app lock before invoking triage separately.
if [ "${DAILY_DEFER_TRIAGE:-}" = 1 ]; then
  if [ "$discover_rc" -ne 0 ] || [ "$linkedin_rc" -ne 0 ] || [ "$resolve_rc" -ne 0 ]; then
    exit 1
  fi
  exit 0
fi

"$PY" tooling/triage.py daily --report
triage_rc=$?

# The daily notice (one per day, never on weekends) is a nicety: its failure
# must not mark the day's search as failed.
"$PY" tooling/daily_notice.py send || true

if [ "$discover_rc" -ne 0 ] || [ "$linkedin_rc" -ne 0 ] || [ "$resolve_rc" -ne 0 ] || [ "$triage_rc" -ne 0 ]; then
  echo "daily: discover exit $discover_rc, linkedin exit $linkedin_rc, resolve exit $resolve_rc, triage exit $triage_rc" >&2
  exit 1
fi
