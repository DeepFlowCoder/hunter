#!/usr/bin/env python3
"""mail_sync.py — `gmail_alerts.py` with the «correo» model reader attached: what the daily step runs.

`gmail_alerts` cannot import `mail_llm` without joining it to the import cycle its lazy imports already form, so this
entry point passes the reader's factory in. With the use off (the default) the run is `gmail_alerts`' own, plus the two modules a receipt needs: the registry of unconfirmed sends it is tied to and the record of the models that wrote the sent CV and note."""
import sys

from tooling import envio_auto, envio_modelo  # noqa: F401 - register what a receipt needs: the unconfirmed sends and the sent models
from tooling import gmail_alerts, mail_llm


def main(argv=None):
    return gmail_alerts.main(argv, model=mail_llm.reader)


if __name__ == "__main__":
    sys.exit(main())
