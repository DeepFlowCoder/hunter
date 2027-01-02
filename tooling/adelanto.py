"""«Adelantar sin ti hasta Revisión»: the roles a second form window of Hunter's prepares while the person works on another one.

A Workday role whose first step `paso_workday.first_step` names joins, and so does a role whose verified page is a form of one
of `SINGLE_PAGE` (`start_page`): its window fills the whole form behind and reports «lista» once the fill finished and no
question is left. A page that expired while it waited is not detected: «Ver su ventana» only brings the open window forward, so the
person closes it and opens the role again from its row. Other systems
fill only when the person opens them. The window opens one role
at a time behind the windows the person works in, and does there exactly what «Llenar en Hunter» does: it signs in with a
portal saved in Mis portales (after Touch ID), fills each step and presses its «Save and Continue», and stops on Review.
Submit stays the person's. The run lives in memory only, as the windows do: each window reports one word of how far it got
(`WORDS`), never the page, and the walk on /por-enviar/recorrido shows it.

At most `MAX` windows stay open at once, each signed in to its company and waiting for the person's Submit: `next` answers
"" while they hold that many, and the page asks again (`waiting`) once one is closed or sent. `summary` is what Preparando's
«Abiertas» says while the run goes: how many roles are done, which one is filling, how many wait and how long a fill took.
Nothing here presses Submit or reads a page.
"""
import threading
import time

from tooling import paso_workday, prefill

# The single-page systems whose form survives waiting behind a window and whose fill the window reads as finished; each
# joins only with its own fixture page and test (tests/test_adelanto_puente.py) and once a real page of it has been seen filled
# behind. Greenhouse joined on that: a real page filled behind, its 30-minute wait still unmeasured. Lever and Ashby have fixtures and
# tests but no real page seen at all, so they keep «En fila: se llena cuando la abras».
SINGLE_PAGE = ("greenhouse",)
MAX = 5              # windows open at once: each is a window of its own, signed in to its company
QUIET = 15 * 60      # seconds a window may work without a word before the walk says it has none
# What a window reports: on Review (Workday) or filled with no question left («lista», a single-page form); stopped at a sign-in, at questions left to the person or anywhere else; the person took it;
# its window closed; or it never opened.
WORDS = ("revision", "lista", "entrar", "preguntas", "detenida", "tuya", "cerrada", "no_abrio")
GONE = {"cerrada", "no_abrio"}  # no window holds the role any more: the walk offers it again


class Adelanto:
    def __init__(self, clock=time.monotonic):
        self.lock, self.clock = threading.Lock(), clock
        self.states = {}  # role -> {"word", "n", "at"}, in the order the roles are opened; "cola" waits, "trabajando" is open
        self.owner = ""   # the visit of Hunter that pressed, which reads the form agent's receipts of these windows
        self.batch = []   # the roles of the press now going (or the last that went), in the order pressed
        self.batch_id = 0
        self.told = set()  # (batch_id, visit) pairs already told that the batch ended
        self.epoch, self.noticed = 0, 0  # a stretch of work starts at each epoch; `stopped` answers once per stretch

    def start(self, keys, owner):
        """The walk's chosen roles join in its order; one whose window is still open keeps its state. -> how many joined."""
        with self.lock:
            added = 0
            if not any(s["word"] in ("cola", "trabajando") for s in self.states.values()):
                self.batch, self.batch_id = [], self.batch_id + 1
            for key in keys:
                state = self.states.get(key)
                if state is not None and state["word"] not in GONE:
                    continue
                self.states.pop(key, None)
                self.states[key] = {"word": "cola", "n": 0, "at": self.clock(), "started": None, "took": None}
                if key not in self.batch:
                    self.batch.append(key)
                added += 1
            if added:
                self.owner = owner
                self.epoch += 1
            return added

    def next(self, valid):
        """The role the window opens now, marked as being worked on, or "" when none waits or `MAX` windows stay open. A role
        `valid` no longer takes (it left Por enviar, or its Workday step) leaves the run and holds no window. Only a window
        with no role open asks, so a role still marked open lost its window (Hunter's window closed or started again)."""
        with self.lock:
            for state in self.states.values():
                if state["word"] == "trabajando":
                    state.update(word="cerrada", at=self.clock())
            if sum(s["word"] != "cola" and s["word"] not in GONE and valid(k) for k, s in self.states.items()) >= MAX:
                return ""
            for key in [k for k, s in self.states.items() if s["word"] == "cola"]:
                if valid(key):
                    self.states[key].update(word="trabajando", at=self.clock(), started=self.clock())
                    self.epoch += 1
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
            if state["took"] is None and state["started"] is not None:
                state["took"] = self.clock() - state["started"]
            state.update(word=word, n=n, at=self.clock())
            return True

    def stop(self):
        """«Detener la fila»: the roles still waiting leave the run; open windows stay as they are. -> how many left."""
        with self.lock:
            gone = [k for k, s in self.states.items() if s["word"] == "cola"]
            for key in gone:
                del self.states[key]
            self.batch = [k for k in self.batch if k in self.states]
            return len(gone)

    def close(self, key):
        """The person closed the role's window: it is no longer open. -> whether the run knew it."""
        with self.lock:
            state = self.states.get(key)
            if state is None or state["word"] == "cola":
                return False
            state.update(word="cerrada", at=self.clock())
            return True

    def age(self, key):
        """(seconds filling, seconds since its last word) for a role of the run, else None."""
        with self.lock:
            state = self.states.get(key)
            if state is None:
                return None
            now = self.clock()
            return (now - state["started"] if state["started"] is not None else 0.0), now - state["at"]

    def summary(self):
        """The press now going, in numbers: {"total", "done", "working", "queued", "took"}, or None when no role is in it.
        A role is done once its window gave its first word; `took` is the median seconds those fills needed to do so."""
        with self.lock:
            rows = [self.states[k] for k in self.batch if k in self.states]
            if not rows:
                return None
            took = sorted(s["took"] for s in rows if s["took"] is not None)
            mid = (took[(len(took) - 1) // 2] + took[len(took) // 2]) / 2 if took else None
            return {"total": len(rows), "done": len(took), "queued": sum(s["word"] == "cola" for s in rows), "took": mid,
                    "working": next((k for k in self.batch if self.states.get(k, {}).get("word") == "trabajando"), ""),
                    "id": self.batch_id}

    def ending(self, visit):
        """Once per visit and press: the words of the finished press, {"revision", "preguntas"}, else None."""
        with self.lock:
            rows = [self.states[k] for k in self.batch if k in self.states]
            if (not rows or any(s["word"] in ("cola", "trabajando") for s in rows) or (self.batch_id, visit) in self.told
                    or all(s["took"] is None for s in rows)):
                return None
            self.told.add((self.batch_id, visit))
            return {"revision": sum(s["word"] in ("revision", "lista") for s in rows), "preguntas": sum(s["word"] == "preguntas" for s in rows)}

    def stopped(self):
        """Once per stretch of work: the run stopped having work it can do alone, as counts only,
        {"revision", "preguntas", "held", "waiting"}, else None. It stopped when no window is filling and either nothing waits
        in the queue or `MAX` windows stay open with roles still waiting («waiting» > 0). A run in which no window ever
        gave a word has not stopped, it has not run."""
        with self.lock:
            rows = [self.states[k] for k in self.batch if k in self.states]
            if not rows or self.noticed == self.epoch or any(s["word"] == "trabajando" for s in rows):
                return None
            waiting = sum(s["word"] == "cola" for s in rows)
            held = sum(s["word"] != "cola" and s["word"] not in GONE for s in self.states.values())
            if (waiting and held < MAX) or all(s["took"] is None for s in rows):
                return None
            self.noticed = self.epoch
            return {"revision": sum(s["word"] in ("revision", "lista") for s in rows), "preguntas": sum(s["word"] == "preguntas" for s in rows),
                    "held": held, "waiting": waiting}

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


def start_page(row):
    """The page a window working ahead opens for this role: its Workday first step, or the verified form page of a `SINGLE_PAGE`
    system. None for anything else (no verified page, another system)."""
    try:
        url = prefill.apply_url(row)
        system = prefill.route(url)[0] if url else ""
    except (ValueError, OSError):
        return None
    return paso_workday.first_step(row) if system == "workday" else url if system in SINGLE_PAGE else None


def takes(row):
    """Whether the run takes this role: still in Preparando and with a start page (`start_page`). The window's `siguiente` and
    Preparando's «Abrir y llenar» share this."""
    return row is not None and row.get("status") in prefill.PREPARING and start_page(row) is not None
