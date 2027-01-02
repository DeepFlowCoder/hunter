"""Which model wrote the CV and the note that went out, kept when a role becomes Postulada.

`record(key)` runs once per role, at the first move to Applied or Submitted (through `workflow.SENT_HOOKS`: importing this module registers it, as the
screens and `mail_sync` do): it keeps the model and the effort of the approved CV and of the approved note as saved with
their drafts, never their text. A role whose CV or note was not written by a model keeps that step empty. Private file beside
the send registry.
"""
import json
import threading

from tooling import app_core as core
from tooling import cv_gen, drafting, envio_auto, failures, state_file, workflow

LOCK = threading.RLock()
NAME = "modelos_enviados.json"


def _path():
    return envio_auto.DIR / NAME


def load():
    return state_file.read(_path(), {})


def _approved(saved):
    approved = [d for d in saved if d.get("approved")]
    return approved[-1] if approved else None


def _used(draft):
    return None if draft is None else {"model": draft.get("model") or "", "effort": draft.get("effort") or ""}


def _row(key):
    """The role as the screens read it, with its folder: the drafts live there."""
    return core.find_row(key)


def record(key, today):
    """Keep the models of the sent CV and note for `key`; the first send of a role is the fact. -> True when saved."""
    row = _row(key)
    if row is None:
        return False
    try:
        cv = _approved(cv_gen.drafts(row))
        note = _approved(drafting.drafts(row, "application"))
    except (ValueError, OSError):
        cv = note = None
    with LOCK:
        saved = state_file.read_for_write(_path(), {})
        if key in saved:
            return False
        saved[key] = {"on": str(today), "cv": _used(cv), "nota": _used(note)}
        state_file.write(_path(), json.dumps(saved, ensure_ascii=False, indent=2, sort_keys=True))
    return True


def _hook(key, today):
    try:
        record(key, today)
    except Exception as exc:  # noqa: BLE001 - never a reason to fail the person's stage
        failures.record("Registro del modelo enviado", exc)


workflow.SENT_HOOKS.append(_hook)
