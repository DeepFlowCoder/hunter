"""User-controlled launchd job. Constructing or reading this never installs it."""
from contextlib import contextmanager
import fcntl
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
            "PHONE_STATE", "APNS_STATE", "MAIL_EVENTS", "DAILY_NOTICE_STATE", "SECOND_READER_DIR",
            "PREFILL_DATA", "PREFILL_DIR", "SAME_COMPANY_STATE", "CV_DIR", "BANK_DIR", "SURVEY_PATH", "MEMORIA_PATH",
            "CONTACTOS_PATH", "TARGETING_PROFILE", "INTERVIEW_DATA_DIR",
            "BUSQUEDA_VENTANA")  # not data: the window program that posts the daily notice as Hunter
# Carried only for a bundle: its own libraries and compiled-file folder. The scheduled run does not
# inherit them, and without PYTHONPATH it ends with «No module named 'yaml'». A project install keeps
# running with the interpreter's own libraries, never a session's transient ones.
BUNDLE_ENV = ("PYTHONPATH", "PYTHONPYCACHEPREFIX")

# A bundled app's code lives in <Hunter.app>/Contents/Resources/app.
BUNDLE_TAIL = ("Contents", "Resources", "app")


class Schedule:
    def __init__(self, root, directory=None, runner=None):
        self.root = Path(root).resolve()
        self.directory = Path(directory) if directory is not None else Path.home() / "Library" / "LaunchAgents"
        self.path = self.directory / (LABEL + ".plist")
        self.runner = runner or subprocess.run
        self.domain = f"gui/{os.getuid()}"
        self.target = self.domain + "/" + LABEL
        # Read once: a server that outlives a move of the app still knows whose agent it is.
        self._bid = self._read_bundle_id()

    @contextmanager
    def _locked(self, create=True):
        """Serializes the ownership read and the launchd change across processes: the server's switch
        and the launcher's repair both rewrite or remove the same agent."""
        if not create and not self.directory.exists():
            yield
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        with open(self.directory / (LABEL + ".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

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
        moved = (self._bid and not self.root.exists() and Path(data.get("WorkingDirectory", "")).parts[-3:] == BUNDLE_TAIL
                 and self._bid in data.get("AssociatedBundleIdentifiers", []))
        if data.get("Label") != LABEL or (data.get("WorkingDirectory") != str(self.root) and not moved):
            raise ValueError("Ya hay un horario de otra instalación; no lo modifiqué.")
        return True

    def _bundle_id(self):
        return self._bid

    def _read_bundle_id(self):
        """The bundle's identifier, so Ítems de inicio can show the app's name; None outside a bundle."""
        if self.root.parts[-3:] != BUNDLE_TAIL:
            return None
        try:
            info = plistlib.loads((self.root.parent.parent / "Info.plist").read_bytes())
        except (OSError, ValueError, plistlib.InvalidFileException):
            return None
        return info.get("CFBundleIdentifier")

    def repair(self):
        """Brings a bundle's saved agent up to date after the app moved or was replaced in place.

        Only an agent that belongs to a bundle is touched: one whose place is this bundle, or a
        bundle that no longer exists. Another installation's schedule, a project's included, and
        another copy of Hunter that is still there stay untouched. Returns True when it rewrote;
        a failed reload puts the saved agent back and raises.
        """
        if self._bundle_id() is None or not self.path.exists():
            return False
        with self._locked():
            return self._repair_locked()

    def _repair_locked(self):
        if not self.path.exists():  # switched off while waiting for the lock
            return False
        try:
            previous = self.path.read_bytes()
            data = plistlib.loads(previous)
        except (OSError, ValueError, plistlib.InvalidFileException):
            return False
        old = data.get("WorkingDirectory")
        if data.get("Label") != LABEL or not old:
            return False
        if Path(old) != self.root and (tuple(Path(old).parts[-3:]) != BUNDLE_TAIL or Path(old).exists()):
            return False
        if self._plist()[0] == previous:
            return False
        loaded = self._call("print", self.target).returncode == 0
        if loaded and self._call("bootout", self.target).returncode != 0:
            raise ValueError("No pude recargar la búsqueda diaria; sigue como estaba.")
        try:
            self._install(previous)
        except (OSError, ValueError):
            if loaded:
                self._call("bootstrap", self.domain, str(self.path))
            raise
        return True

    def _install(self, previous):
        """Writes the agent and loads it; on failure restores `previous` (or removes the file) and raises."""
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

    def status(self):
        if not self._owned():
            return "off"
        return "on" if self._call("print", self.target).returncode == 0 else "unloaded"

    def _plist(self):
        log = os.path.join(os.environ.get("REPORTS_DIR") or str(self.root / "data" / "reports"),
                           "daily.log")
        env = {"PYTHON": sys.executable, "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"}
        env.update({k: os.environ[k] for k in DATA_ENV + (BUNDLE_ENV if self._bundle_id() else ()) if k in os.environ})
        reports = os.path.dirname(log)
        bundle_id = self._bundle_id()
        extra = {"AssociatedBundleIdentifiers": [bundle_id]} if bundle_id else {}
        return plistlib.dumps({
            **extra,
            "Label": LABEL,
            "ProgramArguments": [sys.executable, str(self.root / "tooling" / "scheduled_daily.py")],
            "WorkingDirectory": str(self.root),
            "EnvironmentVariables": env,
            "StartCalendarInterval": {"Hour": 6, "Minute": 30},
            "StandardOutPath": log, "StandardErrorPath": log,
        }), reports

    def set_enabled(self, enabled):
        with self._locked(create=enabled):
            self._set_enabled(enabled)

    def _set_enabled(self, enabled):
        owned = self._owned()
        if enabled and self._bid and not self.root.exists():
            raise ValueError("Hunter cambió de lugar mientras estaba encendido: usa Ajustes → Apagar Hunter, ábrelo de nuevo y activa la búsqueda diaria.")
        loaded = self._call("print", self.target).returncode == 0
        if loaded and not owned:
            raise ValueError("launchd ya tiene otro horario con ese nombre; no lo modifiqué.")
        if enabled:
            if loaded:
                return
            self._install(self.path.read_bytes() if owned else None)
        else:
            if loaded and self._call("bootout", self.target).returncode != 0:
                raise ValueError("No pude desactivar el horario; sigue guardado. Inténtalo de nuevo.")
            self.path.unlink(missing_ok=True)


if __name__ == "__main__":
    # Run by the bundle's launcher at every open (tooling/empaquetar.sh): a server that is already on
    # is reused without restarting, so the agent's path is reconciled here instead.
    try:
        Schedule(Path(__file__).resolve().parent.parent).repair()
    except (OSError, ValueError) as e:
        print(f"búsqueda diaria: {e}", file=sys.stderr)
        raise SystemExit(1)
