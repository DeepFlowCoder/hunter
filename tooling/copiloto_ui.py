"""Tu copiloto: the data the tab's lookups read from the person's own search (`stories_for`, `situation`).

`Views` is built in app.make_handler and handed to `agente_ui.Views`; it has no routes. The questions live in the tab
(agente_ui.py), with any engine.
"""
import yaml

try:
    import app_core as core
    import copiloto
    import discover
    import prep
    import workflow
    from app_core import db_rows
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import app_core as core, copiloto, discover, prep, workflow
    from tooling.app_core import db_rows


class Views:
    def __init__(self, app, prep_views):
        self.app, self.prep_views = app, prep_views

    def stories_for(self, row):
        """Titles of the stories prep chose for the role's next interview; none when its files cannot be read."""
        try:
            full = core.find_row(row["key"], self.app.targets_path)
            built = self.prep_views.assemble(full, prep.round_for(full)) if full else {"stories": []}
            return [s["title"] for s in built["stories"]]
        except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
            return []  # the story count is optional: a hand-edited bank must never stop the Conversación

    def situation(self, h, candidates=None, rows=None, hist=None):
        with self.app.lock:
            if candidates is None:
                candidates, _ = core.queues(h._profiles(), self.app.targets_path, self.app.scores)
            return copiloto.situation(candidates, db_rows("SELECT * FROM opportunities") if rows is None else rows,
                                      workflow.history() if hist is None else hist,
                                      core._today(), self.stories_for,
                                      search={"last": copiloto.last_search(discover.REPORTS_DIR),
                                              "daily": h._schedule_status()[0]})
