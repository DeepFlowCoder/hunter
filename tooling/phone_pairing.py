"""phone_pairing.py — the server-side memory of a phone pairing: its QR token and typed code, and device lookup.

Mixed into `app.App`. Nothing here is persisted: like the desktop entry link, a pairing lives only in the
running server, single-use and short-lived. The paired devices themselves live in tooling/phone.py.
"""
import datetime
import re
import secrets

try:
    import phone
    from app_core import PAIR_CODE_DIGITS, PAIR_CODE_TRIES, PAIR_TTL
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import phone
    from tooling.app_core import PAIR_CODE_DIGITS, PAIR_CODE_TRIES, PAIR_TTL


def tokens_match(a, b):
    """Constant-time token comparison; both sides encoded so a non-ASCII value is a mismatch, not a TypeError."""
    return secrets.compare_digest(a.encode("utf-8", "surrogatepass"), b.encode("utf-8", "surrogatepass"))


class PairingMixin:
    sessions: dict
    device_cookie: str
    pairing: tuple | None
    pairing_code: list | None

    def phone_cfg(self) -> dict:
        raise NotImplementedError  # App owns it: the phone state file's shown() reading

    def mint_pairing(self):
        """One pairing, two ways in: the QR link's token and an 8-digit code, which the iPhone home-screen app needs
        because it keeps its own cookies apart from Safari's. Redeeming either spends both."""
        token = secrets.token_urlsafe(24)
        expires = datetime.datetime.now().timestamp() + PAIR_TTL
        self.pairing = (token, expires)
        self.pairing_code = [f"{secrets.randbelow(10 ** PAIR_CODE_DIGITS):0{PAIR_CODE_DIGITS}d}", expires, 0]
        return token

    def take_pairing(self, token):
        """Single use: any attempt spends the current pairing link."""
        cur, self.pairing, self.pairing_code = self.pairing, None, None
        return bool(cur and token and tokens_match(cur[0], token)
                    and datetime.datetime.now().timestamp() < cur[1])

    def take_code(self, typed):
        """A typed code may be mistyped, so a wrong one costs one of PAIR_CODE_TRIES; the last spends the pairing."""
        cur = self.pairing_code
        if not cur or datetime.datetime.now().timestamp() >= cur[1]:
            self.pairing = self.pairing_code = None
            return False
        digits = re.sub(r"\D", "", typed or "")
        if digits and tokens_match(cur[0], digits):
            self.pairing = self.pairing_code = None
            return True
        cur[2] += 1
        if cur[2] >= PAIR_CODE_TRIES:
            self.pairing = self.pairing_code = None
        return False

    def drop_pairing(self):
        """Forgets the QR token and the typed code together."""
        self.pairing = self.pairing_code = None

    def live_pairing(self):
        if self.pairing and datetime.datetime.now().timestamp() < self.pairing[1]:
            return self.pairing[0]
        return None

    def live_code(self):
        if self.pairing_code and datetime.datetime.now().timestamp() < self.pairing_code[1]:
            code = self.pairing_code[0]
            return f"{code[:len(code) // 2]} {code[len(code) // 2:]}"
        return None

    def drop_phone_sessions(self, device_id=None):
        """All phone sessions, or only those of one device."""
        for sid in [s for s, v in self.sessions.items()
                    if v.get("via") == "phone" and (device_id is None or v.get("device") == device_id)]:
            del self.sessions[sid]

    def device_for(self, credential):
        """The live paired device a cookie value belongs to, or None. Only the SHA-256 is stored and compared."""
        if not credential:
            return None
        cfg = self.phone_cfg()
        if not (cfg.get("enabled") and cfg.get("host")):
            return None
        wanted = phone.digest(credential)
        found = None
        for device in phone.devices(cfg):  # no early exit: the comparison time does not tell which device matched
            if tokens_match(device["hash"], wanted):
                found = device
        return found

    def device_cookie_header(self, credential):
        return (f"{self.device_cookie}={credential}; HttpOnly; Secure; SameSite=Strict; Path=/; "
                f"Max-Age={phone.DEVICE_MAX_AGE}")
