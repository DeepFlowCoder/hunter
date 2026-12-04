"""Private, offline LinkedIn Connections.csv reader. Never follows profile URLs."""
import csv
import io
import os
import re

try:
    import linkedin_alerts
except ImportError:  # pragma: no cover
    from tooling import linkedin_alerts

CONNECTIONS_PATH = os.environ.get("LINKEDIN_CONNECTIONS") or os.path.join(
    linkedin_alerts.discover.ROOT, "data", "linkedin", "Connections.csv")
_REQUIRED = {"First Name", "Last Name", "Company", "Position"}


def parse_connections(text):
    """Skip the official export's notes/preamble; retain only display fields.

    Email addresses and profile URLs are deliberately discarded. A missing
    header is an error, while an export containing just its header is valid.
    """
    rows = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    try:
        for header in rows:
            header = [h.strip() for h in header]
            if _REQUIRED <= set(header):
                break
        else:
            raise ValueError("Connections.csv: falta la cabecera First Name, Last Name, Company, Position.")
        contacts, seen = [], set()
        for values in rows:
            if not any(v.strip() for v in values):
                continue
            if len(values) != len(header):
                raise ValueError("Connections.csv: fila incompleta; vuelve a exportar el archivo.")
            row = dict(zip(header, (v.strip() for v in values)))
            name = " ".join(x for x in (row["First Name"], row["Last Name"]) if x)
            company, position = row["Company"], row["Position"]
            key = (name.casefold(), linkedin_alerts.norm_company(company), position.casefold())
            if name and key[1] and key not in seen:
                contacts.append({"name": name, "company": company, "position": position})
                seen.add(key)
        return contacts
    except csv.Error as exc:
        raise ValueError("Connections.csv: CSV inválido; vuelve a exportar el archivo.") from exc


class Connections:
    """One snapshot per queue/daily run; ambiguous company aliases never match."""

    def __init__(self, contacts=(), entries=(), error=""):
        self.error = error
        self.count = len(contacts)
        self.aliases = {}
        for entry in entries:
            canonical = linkedin_alerts.norm_company(entry["company"])
            for name in [entry["company"], *entry.get("aliases", [])]:
                key = linkedin_alerts.norm_company(name)
                if key:
                    self.aliases.setdefault(key, set()).add(canonical)
        self.by_company = {}
        self._positions = {}  # memo for for_role's ranking
        for contact in contacts:
            key = self._company(contact["company"])
            if key:
                self.by_company.setdefault(key, []).append(contact)

    def _company(self, name):
        key = linkedin_alerts.norm_company(name)
        candidates = self.aliases.get(key, {key})
        return next(iter(candidates)) if len(candidates) == 1 else ""

    def for_role(self, company, title=""):
        """Relevant job-title overlap first, then people who handle hiring.

        This is a suggested person to ask, never an assertion that they manage
        the vacancy or that a referral has already been agreed.
        """
        people = self.by_company.get(self._company(company), [])
        if not people:
            return []
        role_words = _words(title)

        def rank(contact):
            position, position_words, hiring = self._position(contact["position"])
            return (-len(role_words & position_words), -int(hiring),
                    contact["name"].casefold(), position)

        return sorted(people, key=rank)

    def _position(self, raw):
        """(folded position, its words, handles hiring), once per distinct position."""
        if raw not in self._positions:
            position = linkedin_alerts.discover._fold(raw)
            self._positions[raw] = (position, _words(position),
                                    bool(re.search(r"\brecruit\w*\b|talent acquisition|seleccion", position)))
        return self._positions[raw]


def _words(s):
    return set(re.findall(r"[a-z0-9]{3,}", linkedin_alerts.discover._fold(s or ""))) - {
        "the", "and", "senior", "junior", "manager", "director", "head"}


def _read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


_snapshots = {}  # (csv path, targets path) -> (csv bytes, targets bytes, Connections)


def load(path=None, targets_path=None):
    """Absent export is normal; invalid exports report a safe, non-personal error.

    Parsing the export and the targets' aliases is the slow part, and every
    screen asks for the same snapshot: it is rebuilt only when either file's
    bytes change. A Connections' contacts never change after construction.
    """
    path = path or CONNECTIONS_PATH
    targets_path = targets_path or linkedin_alerts.discover.TARGETS_PATH
    try:
        raw, raw_targets = _read_bytes(path), _read_bytes(targets_path)
    except OSError:
        raw = raw_targets = None
    cached = _snapshots.get((path, targets_path))
    if raw is not None and cached and cached[0] == raw and cached[1] == raw_targets:
        return cached[2]
    connections = _load(path, targets_path)
    if raw is not None and not connections.error:
        _snapshots[(path, targets_path)] = (raw, raw_targets, connections)
    return connections


def _load(path, targets_path):
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            contacts = parse_connections(f.read())
    except FileNotFoundError:
        return Connections()
    except (OSError, UnicodeError, ValueError):
        return Connections(error="No pude leer Connections.csv. Revisa que sea la exportación oficial de conexiones.")
    entries, _ = linkedin_alerts.read_config(targets_path)
    return Connections(contacts, entries)
