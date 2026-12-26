#!/usr/bin/env python3
"""mail_sync.py — `gmail_alerts.py` with the «correo» model reader attached: what the daily step runs.

`gmail_alerts` cannot import `mail_llm` without joining it to the import cycle its lazy imports already form, so this
entry point passes the reader's factory in. With the use off (the default) the run is exactly `gmail_alerts`' own."""
import sys

from tooling import gmail_alerts, mail_llm


def main(argv=None):
    return gmail_alerts.main(argv, model=mail_llm.reader)


if __name__ == "__main__":
    sys.exit(main())
