"""User-controlled launchd job. Constructing or reading this never installs it."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys


LABEL = "com.example.jobsearch.daily"

# Environment keys that point every private-data path at the right place. A
# bundled app (tooling/empaquetar.sh) sets them to the person's own
# ~/Library/Application Support folder, and the launchd plist must carry them:
# the scheduled run does not inherit the launcher's environment.
DATA_ENV = ("PIPELINE_DB", "PIPELINE_XLSX", "PIPELINE_JS", "PIPELINE_SQL", "PIPELINE_FMAP",
            "PIPELINE_JH_TASKS", "OPPORTUNITIES_DIR", "DISCOVER_TARGETS", "REPORTS_DIR",
            "GMAIL_STATE", "LINKEDIN_INBOX", "LINKEDIN_CONNECTIONS", "BOARD_DISCOVERY_CACHE", "PROFILES_DIR",
            "CV_VARIANTS_DIR", "CV_LEGACY_VARIANTS_DIR", "RECORDINGS_DIR", "EVALUATIONS_DIR",
            "PHONE_STATE", "MAIL_EVENTS", "DAILY_NOTICE_STATE", "SECOND_READER_DIR",
            "PREFILL_DATA", "PREFILL_DIR", "SAME_COMPANY_STATE")


class Schedule:
    def __init__(self, root, directory=None, runner=None):
        self.root = Path(root).resolve()
        self.directory = Path(directory) if directory is not None else Path.home() / "Library" / "LaunchAgents"
        self.path = self.directory / (LABEL + ".plist")
        self.runner = runner or subprocess.run
        self.domain = f"gui/{os.getuid()}"
        self.target = self.domain + "/" + LABEL

    def _call(self, *args):
        try:
            return self.runner(["/bin/launchctl", *args], capture_output=True, text=True, check=False)
        except OSError as e:
            raise ValueError("No pude consultar launchd; la búsqueda diaria requiere macOS.") from e

    def _owned(self):
        if not self.path.exists():
            return False
        try:
            data = plistlib.loads(self.path.read_bytes())
        except (OSError, ValueError, plistlib.InvalidFileException) as e:
            raise ValueError("El horario guardado no se puede leer; no lo modifiqué.") from e
        if data.get("WorkingDirectory") != str(self.root) or data.get("Label") != LABEL:
            raise ValueError("Ya hay un horario de otra instalación; no lo modifiqué.")
        return True

    def status(self):
        if not self._owned():
            return "off"
        return "on" if self._call("print", self.target).returncode == 0 else "unloaded"

    def _plist(self):
        log = os.path.join(os.environ.get("REPORTS_DIR") or str(self.root / "data" / "reports"),
                           "daily.log")
        env = {"PYTHON": sys.executable, "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"}
        env.update({k: os.environ[k] for k in DATA_ENV if k in os.environ})
        reports = os.path.dirname(log)
        return plistlib.dumps({
            "Label": LABEL,
            "ProgramArguments": [sys.executable, str(self.root / "tooling" / "scheduled_daily.py")],
            "WorkingDirectory": str(self.root),
            "EnvironmentVariables": env,
            "StartCalendarInterval": {"Hour": 6, "Minute": 30},
            "StandardOutPath": log, "StandardErrorPath": log,
        }), reports

    def set_enabled(self, enabled):
        owned = self._owned()
        loaded = self._call("print", self.target).returncode == 0
        if loaded and not owned:
            raise ValueError("launchd ya tiene otro horario con ese nombre; no lo modifiqué.")
        if enabled:
            if loaded:
                return
            previous = self.path.read_bytes() if owned else None
            self.directory.mkdir(parents=True, exist_ok=True)
            plist, reports = self._plist()
            Path(reports).mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".plist.tmp")
            try:
                with open(tmp, "wb") as f:
                    os.chmod(tmp, 0o600)
                    f.write(plist)
                os.replace(tmp, self.path)
                if self._call("bootstrap", self.domain, str(self.path)).returncode != 0:
                    raise ValueError("launchd no pudo activar la búsqueda diaria.")
            except (OSError, ValueError):
                if previous is not None:
                    self.path.write_bytes(previous)
                else:
                    self.path.unlink(missing_ok=True)
                tmp.unlink(missing_ok=True)
                raise
        else:
            if loaded and self._call("bootout", self.target).returncode != 0:
                raise ValueError("No pude desactivar el horario; sigue guardado. Inténtalo de nuevo.")
            self.path.unlink(missing_ok=True)
