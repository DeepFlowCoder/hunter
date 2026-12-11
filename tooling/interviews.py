"""Five-choice debriefs. Private DB only; writers need the shared app lock."""
import datetime as dt
import os
import sqlite3

try:
    import pipeline_db as db
    import workflow
except ImportError:
    from tooling import pipeline_db as db, workflow

STAGES = {"Phone Screen", "Technical", "Onsite"}
MOODS = ("Difícil", "Regular", "Neutral", "Bien", "Muy bien")
QUESTIONS = ("Trayectoria", "Datos y planeación", "Caso práctico", "Liderazgo", "Automatización", "Otro tema")
WEAKNESSES = ("Nada por ahora", "Me faltaron cifras", "Respuesta muy larga", "SQL en vivo", "Explicar mi impacto", "Otra cosa")
LESSONS = {"Nada por ahora": "Conserva lo que funcionó en esta ronda.",
           "Me faltaron cifras": "Lleva cifras verificables para cerrar cada historia.",
           "Respuesta muy larga": "Practica respuestas de dos minutos y deja espacio para preguntas.",
           "SQL en vivo": "Practica SQL en vivo antes de la siguiente ronda.",
           "Explicar mi impacto": "Separa tu acción del resultado del equipo en cada historia.",
           "Otra cosa": "Revisa esta ronda y elige un punto concreto para practicar."}


def records(key=None):
    if not os.path.isfile(db.DB):
        return []
    with sqlite3.connect(f"file:{db.DB}?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in con.execute(
                "SELECT * FROM interview_debriefs" + (" WHERE key=?" if key else "") + " ORDER BY id",
                (key,) if key else ())]
        except sqlite3.OperationalError:
            return []


def save(key, stage, since, mood, question, weakness, next_step, days, today=None):
    today = workflow.date(today) or dt.date.today()
    if stage not in STAGES or mood not in MOODS or question not in QUESTIONS or weakness not in WEAKNESSES:
        raise ValueError("Completa las cinco respuestas del resumen.")
    target = {"wait": stage, "next": workflow.NEXT[stage], "rejected": "Rejected", "close": "Withdrawn"}.get(next_step)
    if target is None or str(days) not in {"3", "5", "7"}:
        raise ValueError("Elige el siguiente paso y cuándo esperas respuesta.")
    due = workflow.deadline(today, int(days)).isoformat() if next_step in {"wait", "next"} else None
    hist = workflow.history()
    con = db.connect()
    con.row_factory = sqlite3.Row
    try:
        raw = con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone()
        if raw is None:
            raise ValueError("No encuentro esa vacante.")
        old = con.execute("SELECT id FROM interview_debriefs WHERE key=? AND stage=? AND since=?",
                          (key, stage, since)).fetchone()
        if old:
            return False  # retries cannot replace a reflection or move stages twice
        row = dict(raw)
        if row["status"] != stage or workflow.clock(row, hist, today)["since"] != since:
            raise ValueError("La etapa ya cambió; recarga el resumen.")
        con.execute("INSERT INTO interview_debriefs(key,stage,since,saved_on,mood,question,weakness,next_step,due_on) "
                    "VALUES(?,?,?,?,?,?,?,?,?)", (key, stage, since, today.isoformat(), mood, question, weakness, next_step, due))
        run_id = db._new_run(con, "app-debrief")
        workflow._change(con, row, target, today.isoformat(), run_id, due)
        db._finish_run(con, run_id, 1)
        db.commit_back(con)
        con = None
        return True
    finally:
        if con is not None:
            con.close()
