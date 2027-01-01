"""«Adelantar sin ti hasta Revisión»: the roles a second form window of Hunter's prepares while the person works on another one.

Only Workday keeps an application's progress in the person's account between its steps, so only a Workday role whose first
step `paso_workday.first_step` names joins; a single-page form fills only when the person opens it. The window opens one role
at a time behind the windows the person works in, and does there exactly what «Llenar en Hunter» does: it signs in with a
portal saved in Mis portales (after Touch ID), fills each step and presses its «Save and Continue», and stops on Review.
Submit stays the person's. The run lives in memory only, as the windows do: each window reports one word of how far it got
(`WORDS`), never the page, and the walk on /por-enviar/recorrido shows it.
"""
import threading
import time

MAX = 5              # roles one walk sends ahead: each is a window of its own, signed in to its company
QUIET = 15 * 60      # seconds a window may work without a word before the walk says it has none
# What a window reports: on Review; stopped at a sign-in, at questions left to the person or anywhere else; the person took it;
# its window closed; or it never opened.
WORDS = ("revision", "entrar", "preguntas", "detenida", "tuya", "cerrada", "no_abrio")
GONE = {"cerrada", "no_abrio"}  # no window holds the role any more: the walk offers it again


class Adelanto:
    def __init__(self, clock=time.monotonic):
        self.lock, self.clock = threading.Lock(), clock
        self.states = {}  # role -> {"word", "n", "at"}, in the order the roles are opened; "cola" waits, "trabajando" is open
        self.owner = ""   # the visit of Hunter that pressed, which reads the form agent's receipts of these windows

    def start(self, keys, owner):
        """The walk's chosen roles join in its order; one whose window is still open keeps its state. -> how many joined."""
        with self.lock:
            added = 0
            for key in keys:
                state = self.states.get(key)
                if state is not None and state["word"] not in GONE:
                    continue
                self.states.pop(key, None)
                self.states[key] = {"word": "cola", "n": 0, "at": self.clock()}
                added += 1
            if added:
                self.owner = owner
            return added

    def next(self, valid):
        """The role the window opens now, marked as being worked on, or "" when none waits. A role `valid` no longer takes (it
        left Por enviar, or its Workday step) leaves the run. Only a window with no role open asks, so a role still marked
        open lost its window (Hunter's window closed or started again) and is offered again."""
        with self.lock:
            for state in self.states.values():
                if state["word"] == "trabajando":
                    state.update(word="cerrada", at=self.clock())
            for key in [k for k, s in self.states.items() if s["word"] == "cola"]:
                if valid(key):
                    self.states[key].update(word="trabajando", at=self.clock())
                    return key
                del self.states[key]
            return ""

    def working(self):
        with self.lock:
            return next((k for k, s in self.states.items() if s["word"] == "trabajando"), "")

    def report(self, key, word, n=0):
        """A window's word about its role; only a role it opened is told. -> whether it was recorded."""
        if word not in WORDS:
            raise ValueError(word)
        with self.lock:
            state = self.states.get(key)
            if state is None or state["word"] == "cola":
                return False
            state.update(word=word, n=n, at=self.clock())
            return True

    def state(self, key):
        """(word, n) for a role of the run, else None; a window silent for QUIET seconds reads "sin_noticias"."""
        with self.lock:
            state = self.states.get(key)
            if state is None:
                return None
            if state["word"] == "trabajando" and self.clock() - state["at"] > QUIET:
                return "sin_noticias", 0
            return state["word"], state["n"]

    def waiting(self):
        with self.lock:
            return any(s["word"] == "cola" for s in self.states.values())
