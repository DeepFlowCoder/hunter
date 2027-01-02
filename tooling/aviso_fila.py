"""The Mac notice for when Hunter stops filling: the fill run (tooling/adelanto.py) has no work it can do alone, or a
«Preparar N» batch ended, and the person is not looking at Preparando.

One notice per stop, counts only, never a company or a role: «Hunter terminó de llenar: 4 esperan tu Submit, 1 tiene
preguntas.». It goes through the window program like the daily notice (`busqueda --aviso <text> --ir preparando`, so a tap
opens Preparando), with no AppleScript fallback, and only while Ajustes' switch is on. Nothing goes to the iPhone. «Looking»
means a poll of Preparando's groups from a focused page arrived in the last `LOOKING` seconds.
"""
import subprocess
import threading
import time

from tooling import documents, vistas

LOOKING = 10  # seconds a focused poll of Preparando keeps the person «looking»


def run_text(stop):
    """The sentence of a stop of the fill run, from `Adelanto.stopped`."""
    if stop["waiting"]:
        return f'Hunter llenó {stop["held"]} y espera: cierra una ventana para seguir la fila.'
    parts = []
    if stop["revision"]:
        parts.append(f'{stop["revision"]} {"espera" if stop["revision"] == 1 else "esperan"} tu Submit')
    if stop["preguntas"]:
        parts.append(f'{stop["preguntas"]} {"tiene" if stop["preguntas"] == 1 else "tienen"} preguntas')
    return "Hunter terminó de llenar" + (": " + ", ".join(parts) + "." if parts else ".")


def batch_text(n):
    return (f'Hunter terminó de escribir {n} {"borrador" if n == 1 else "borradores"}.' if n
            else "Hunter terminó de escribir, pero ningún borrador quedó listo.")


class Avisos:
    def __init__(self, clock=time.monotonic, runner=None, enabled=None, program=None, background=True):
        self.background = background  # the window program may wait on a permission prompt: never on a request's thread
        self.clock, self.runner = clock, runner or subprocess.run
        self.enabled, self.program = enabled or vistas.aviso_fila, program or documents._ventana
        self.seen, self.lock = None, threading.Lock()

    def looking(self):
        """A focused page polled Preparando just now."""
        with self.lock:
            self.seen = self.clock()

    def _post(self, text):
        """-> whether a notice went out. Nothing goes while the switch is off, while the person looks at Preparando, or
        when the window program is unknown or fails."""
        with self.lock:
            watched = self.seen is not None and self.clock() - self.seen < LOOKING
        program = self.program()
        if watched or not program or not self.enabled():
            return False
        try:
            return self.runner([program, "--aviso", text, "--ir", "preparando"], capture_output=True, text=True,
                               check=False, timeout=30).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def _send(self, text):
        if self.background:
            threading.Thread(target=self._post, args=(text,), daemon=True).start()
            return True
        return self._post(text)

    def run_stopped(self, run):
        """Call after a window's word: one notice when the run has just stopped (the stop is used up even if none is posted)."""
        stop = run.stopped()
        return bool(stop) and self._send(run_text(stop))

    def batch_ended(self, n):
        """A «Preparar N» batch ended with `n` drafts written."""
        return self._send(batch_text(n))
