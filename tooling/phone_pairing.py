"""phone_pairing.py — the server-side memory of a phone pairing: its QR token and typed code, the browser key's
enrollment and sign-in challenges, the iPhone app's key store, and the phone sessions.

Mixed into `app.App`. Nothing here is persisted: like the desktop entry link, a pairing, an enrollment and a
challenge live only in the running server, single-use and short-lived, so stopping Hunter voids every one of them.
The paired devices themselves live in tooling/phone.py, and the iPhone app's keys in the Keychain
(tooling/phone_keys.py).
"""
import datetime
import re
import secrets
import threading

try:
    import phone
    import phone_keys
    from app_core import PAIR_CODE_DIGITS, PAIR_CODE_TRIES, PAIR_TTL
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import phone, phone_keys
    from tooling.app_core import PAIR_CODE_DIGITS, PAIR_CODE_TRIES, PAIR_TTL


def tokens_match(a, b):
    """Constant-time token comparison; both sides encoded so a non-ASCII value is a mismatch, not a TypeError."""
    return secrets.compare_digest(a.encode("utf-8", "surrogatepass"), b.encode("utf-8", "surrogatepass"))


CHALLENGE_TTL = 120  # seconds a sign-in challenge waits for the phone's signature
# Live challenges at most: anyone who reaches the tailnet Host can ask for one, so the oldest go first.
CHALLENGES_MAX = 64
# Enrollments and challenges are minted on pages that take no app lock; this keeps a mint's rebuild of the table
# from bringing back a challenge another thread just spent.
_TICKETS = threading.Lock()


class PairingMixin:
    sessions: dict
    device_cookie: str
    pairing: tuple | None
    pairing_code: list | None
    enrollments: dict             # token -> (device id, expires_at): a redeemed pairing waiting for the browser's key
    challenges: dict              # challenge -> expires_at: what a browser's key signs to open a session

    def init_pairing(self):
        self.pairing = None           # (token, expires_at) for the phone's single-use QR link
        self.pairing_code = None      # [code, expires_at, wrong_tries]: the same pairing, typed where no camera helps
        self.enrollments, self.challenges = {}, {}  # the browser key's pairing and sign-in tickets
        self.phone_keys = phone_keys.Store()  # the iPhone app's keys (read once, from the Keychain) and its replay memory

    def phone_cfg(self) -> dict:
        raise NotImplementedError  # App owns it: the phone state file's shown() reading

    def mint_pairing(self):
        """One pairing, two ways in: the QR link's token and an 8-digit code, which the iPhone home-screen app needs
        because it keeps its own cookies apart from Safari's. Redeeming either spends both, and so do
        PAIR_CODE_TRIES wrong attempts counted across the two."""
        token = secrets.token_urlsafe(24)
        expires = datetime.datetime.now().timestamp() + PAIR_TTL
        self.pairing = (token, expires)
        self.pairing_code = [f"{secrets.randbelow(10 ** PAIR_CODE_DIGITS):0{PAIR_CODE_DIGITS}d}", expires, 0]
        return token

    def take_pairing(self, token):
        """The QR link's token: the right one spends the pairing; a wrong one costs one of the tries the typed code
        counts too, so whoever sends a wrong token cannot spend the pairing waiting for the person's own phone."""
        cur = self.pairing
        if not cur or datetime.datetime.now().timestamp() >= cur[1]:
            self.pairing = self.pairing_code = None
            return False
        if token and tokens_match(cur[0], token):
            self.pairing = self.pairing_code = None
            return True
        self._wrong_try()
        return False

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
        self._wrong_try()
        return False

    def mint_enrollment(self):
        """After a redeemed QR link or code: (token, device id) for the page that has the browser make its key."""
        now = datetime.datetime.now().timestamp()
        token, device_id = secrets.token_urlsafe(24), phone.new_device_id()
        with _TICKETS:
            self.enrollments = {t: v for t, v in self.enrollments.items() if v[1] > now}
            self.enrollments[token] = (device_id, now + PAIR_TTL)
        return token, device_id

    def take_enrollment(self, token):
        """The device id of a live enrollment, which this spends; None for anything else."""
        with _TICKETS:
            found = self.enrollments.pop(token, None) if isinstance(token, str) else None
        return found[0] if found and datetime.datetime.now().timestamp() < found[1] else None

    def mint_challenge(self):
        now = datetime.datetime.now().timestamp()
        challenge = secrets.token_urlsafe(32)
        with _TICKETS:
            live = sorted((exp, c) for c, exp in self.challenges.items() if exp > now)[-(CHALLENGES_MAX - 1):]
            self.challenges = {c: exp for exp, c in live}
            self.challenges[challenge] = now + CHALLENGE_TTL
        return challenge

    def take_challenge(self, challenge):
        """Single use: a challenge this run issued and that has not expired, spent by the attempt either way."""
        with _TICKETS:
            exp = self.challenges.pop(challenge, None) if isinstance(challenge, str) else None
        return exp is not None and datetime.datetime.now().timestamp() < exp

    def _wrong_try(self):
        """The QR token and the code share one count: PAIR_CODE_TRIES wrong attempts, either way, spend both."""
        if self.pairing_code is None:
            self.pairing = None
            return
        self.pairing_code[2] += 1
        if self.pairing_code[2] >= PAIR_CODE_TRIES:
            self.pairing = self.pairing_code = None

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

    def forget_device_cookie(self):
        """The Set-Cookie value that deletes a device cookie of the earlier pairing: no device holds one now."""
        return f"{self.device_cookie}=; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=0"
