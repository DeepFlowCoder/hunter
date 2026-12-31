"""One owner for pointing every private-data path at a scratch folder.

Shared by tests/conftest.py (before any tooling import) and tests/bench_screens.py.
The names mirror tooling/daily_schedule.DATA_ENV plus the four settings read
outside it; tests/test_private_paths.py checks that the list stays complete.
"""
import os
from pathlib import Path
import subprocess
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Captured before any redirect so the guard can name the live app's default work file.
DEFAULT_WORK_FILE = os.path.join(tempfile.gettempdir(), "pipeline_work.db")

# daily_schedule.DATA_ENV plus PIPELINE_ROOT, PIPELINE_BACKUP_DIR, PIPELINE_SNAPSHOT_DIR, HUNTER_DATOS.
# BUSQUEDA_VENTANA is not data (the window program) and is pointed at a missing file under the scratch root too.
PRIVATE_ENV = (
    "PIPELINE_DB", "PIPELINE_XLSX", "PIPELINE_JS", "PIPELINE_SQL", "PIPELINE_FMAP",
    "PIPELINE_JH_TASKS", "OPPORTUNITIES_DIR", "DISCOVER_TARGETS", "REPORTS_DIR",
    "GMAIL_STATE", "LINKEDIN_INBOX", "LINKEDIN_CONNECTIONS", "BOARD_DISCOVERY_CACHE", "PROFILES_DIR",
    "CV_VARIANTS_DIR", "CV_LEGACY_VARIANTS_DIR", "RECORDINGS_DIR", "EVALUATIONS_DIR",
    "PHONE_STATE", "APNS_STATE", "MAIL_EVENTS", "DAILY_NOTICE_STATE", "SECOND_READER_DIR",
    "PREFILL_DATA", "PREFILL_DIR", "SAME_COMPANY_STATE", "CV_DIR", "BANK_DIR", "SURVEY_PATH", "MEMORIA_PATH",
    "CONTACTOS_PATH", "TARGETING_PROFILE", "INTERVIEW_DATA_DIR", "BUSQUEDA_VENTANA",
    "PIPELINE_ROOT", "PIPELINE_BACKUP_DIR", "PIPELINE_SNAPSHOT_DIR", "HUNTER_DATOS",
)
PRIVATE_FOLDERS = ("data", "Opportunities", "recordings")


def env_paths(root):
    """Every private-path environment setting mapped inside root."""
    root = os.path.abspath(root)

    def under(*parts):
        return os.path.join(root, *parts)

    return {
        "HUNTER_DATOS": root,
        "PIPELINE_ROOT": root,
        "PIPELINE_DB": under("data", "pipeline.sqlite"),
        "PIPELINE_XLSX": under("data", "pipeline.xlsx"),
        "PIPELINE_JS": under("data", "pipeline_data.js"),
        "PIPELINE_SQL": under("data", "pipeline.sql"),
        "PIPELINE_FMAP": under("data", "opp_folder_map.json"),
        "PIPELINE_JH_TASKS": under("data", "jh_tasks.json"),
        "PIPELINE_BACKUP_DIR": under("data", "respaldos"),
        "PIPELINE_SNAPSHOT_DIR": under("data", "snapshots"),
        "OPPORTUNITIES_DIR": under("Opportunities"),
        "DISCOVER_TARGETS": under("data", "targets.yaml"),
        "REPORTS_DIR": under("data", "reports"),
        "GMAIL_STATE": under("data", "gmail_state.json"),
        "LINKEDIN_INBOX": under("data", "linkedin", "inbox"),
        "LINKEDIN_CONNECTIONS": under("data", "linkedin", "Connections.csv"),
        "BOARD_DISCOVERY_CACHE": under("data", "board_discovery.sqlite"),
        "PROFILES_DIR": under("data", "profiles"),
        "CV_VARIANTS_DIR": under("data", "cv", "variantes"),
        "CV_LEGACY_VARIANTS_DIR": under("data", "cv-variants"),
        "RECORDINGS_DIR": under("recordings"),
        "EVALUATIONS_DIR": under("data", "evaluations"),
        "PHONE_STATE": under("data", "phone.json"),
        "APNS_STATE": under("data", "apns.json"),
        "MAIL_EVENTS": under("data", "mail_events.json"),
        "DAILY_NOTICE_STATE": under("data", "daily_notice.json"),
        "SECOND_READER_DIR": under("data", "segundo_lector"),
        "PREFILL_DATA": under("data", "postular.yaml"),
        "PREFILL_DIR": under("data", "prellenado"),
        "SAME_COMPANY_STATE": under("data", "misma_empresa.json"),
        "CV_DIR": under("data", "cv"),
        "BANK_DIR": under("data", "banco"),
        "SURVEY_PATH": under("data", "encuesta.json"),
        "MEMORIA_PATH": under("data", "memoria", "perfil.json"),
        "CONTACTOS_PATH": under("data", "contactos.yaml"),
        "TARGETING_PROFILE": under("data", "targeting_profile.yaml"),
        "INTERVIEW_DATA_DIR": under("data"),
        "BUSQUEDA_VENTANA": under("t", "busqueda"),
    }


def point_private_paths(root):
    """Point every private setting and tempfile.tempdir at one scratch folder."""
    root = os.path.abspath(root)
    paths = env_paths(root)
    scratch = os.path.join(root, "t")
    os.makedirs(scratch, exist_ok=True, mode=0o700)
    os.environ.update(paths)
    os.environ["TMPDIR"] = scratch
    tempfile.tempdir = scratch
    os.makedirs(os.path.join(root, "data"), exist_ok=True, mode=0o700)
    os.makedirs(os.path.join(root, "data", "profiles"), exist_ok=True, mode=0o700)
    os.makedirs(os.path.join(root, "data", "linkedin"), exist_ok=True, mode=0o700)
    os.makedirs(os.path.join(root, "data", "reports"), exist_ok=True, mode=0o700)
    return paths


def checkout_roots():
    """The checkout holding the tests and, in a worktree, the main checkout whose data/ is the person's."""
    roots = {os.path.realpath(REPO_ROOT)}
    try:
        done = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                              cwd=REPO_ROOT, check=True, capture_output=True, text=True)
        common = done.stdout.strip()
        if common:
            roots.add(os.path.realpath(os.path.dirname(common)))
    except (OSError, subprocess.CalledProcessError):
        pass
    return sorted(roots)


CHECKOUT_ROOTS = checkout_roots()


def protected_folders(roots=None):
    """The data/, Opportunities/ and recordings/ folders a test must never read or write."""
    out = []
    for root in roots if roots is not None else CHECKOUT_ROOTS:
        root = os.path.realpath(str(root))
        for name in PRIVATE_FOLDERS:
            out.append((root, os.path.realpath(os.path.join(root, name))))
    return out


# Kept for the session because every test pays the scan below: resolving the same texts again, and the ABC check
# behind isinstance(value, os.PathLike) for each module attribute, cost about 5 ms of each test. A text resolves
# elsewhere later only if a test makes a symlink on its path; the CI job's audit of seeded private files
# (seeded_private_folders.py) resolves each access anew and catches a read that reaches real data that way.
_REALPATHS = {}
_NOT_PATHS = set()


def private_constants(modules, checkout_folders, session_folders):
    """(module, attribute, place below a test's tmp_path) for each str or os.PathLike constant of `modules` that
    resolves under a protected folder: a checkout's keeps its place below the checkout, a session's below its data/.

    The folders are protected_folders() pairs."""
    found = []
    for module in modules:
        for attr, value in list(vars(module).items()):  # a thread's import may add a package attribute meanwhile
            if type(value) in _NOT_PATHS or attr.startswith("__"):
                continue
            if isinstance(value, str):
                text = value
            elif isinstance(value, os.PathLike):
                text = os.fspath(value)
            else:
                _NOT_PATHS.add(type(value))
                continue
            if not os.path.isabs(text):
                continue
            real = _REALPATHS.get(text)
            if real is None:
                real = _REALPATHS[text] = os.path.realpath(text)
            relative = _below(real, checkout_folders, session_folders)
            if relative is not None:
                found.append((module, attr, relative))
    return found


def _below(real, checkout_folders, session_folders):
    for root, base in checkout_folders:
        if real == base or real.startswith(base + os.sep):
            return Path(os.path.relpath(real, root))
    for session, base in session_folders:
        if real == base or real.startswith(base + os.sep):
            relative = Path(os.path.relpath(real, session))
            parts = relative.parts
            return Path(*parts[1:]) if parts and parts[0] == "data" else relative
    return None
