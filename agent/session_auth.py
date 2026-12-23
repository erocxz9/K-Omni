"""Browser-session authentication for the OMNI UI (SEC-02).

The backend token (OMNI_API_TOKEN) proves a request came through one of OMNI's own proxies, but the proxies
answer any loopback program. This module adds a second credential that only the launcher's own window holds:

1. The launcher creates a single-use launch code and puts it only in the URL it opens in the app window
   (exe: in-process; source run: scripts/start.py passes it to the backend in OMNI_LAUNCH_CODE).
2. The page posts the code to /api/session/start and receives a session cookie: HttpOnly (page scripts and other
   programs' requests cannot read it), SameSite=Strict (other sites never send it), Path=/api, no expiry
   (it ends with the window). The code is consumed.
3. Every other API request needs that cookie; state-changing requests also need the X-OMNI-Request header.

Sessions live only in this process's memory: a restart ends them. They also end after IDLE_SECONDS without use
or ABSOLUTE_SECONDS after creation. Only SHA-256 hashes of codes and session ids are kept.
"""
import hashlib
import hmac
import os
import secrets
import threading
import time

COOKIE = "omni_session"
REQUEST_HEADER = "x-omni-request"
CODE_SECONDS = 600              # a launch code must be redeemed within 10 minutes of launch
IDLE_SECONDS = 12 * 3600        # a session unused for 12 hours ends
ABSOLUTE_SECONDS = 7 * 24 * 3600
WINDOW_GONE_SECONDS = 120       # an open window calls at least every 30 s; hidden ones are slowed to about once a minute


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._codes: dict[str, float] = {}               # hash(code) -> issued at
        self._sessions: dict[str, tuple[float, float]] = {}  # hash(id) -> (created, last used)
        self._attach = ""   # hash of the core's per-user attach key (R3); "" = attaching is off

    def set_attach_key(self, key: str) -> None:
        self._attach = _digest(key) if len(key) >= 32 else ""

    def attach(self, key: str) -> str | None:
        """A new app window proves it can read the user's core.key file and gets a fresh launch code (R3, owner
        decision 2026-12-11: any program running as this user could do the same)."""
        if not (self._attach and key and hmac.compare_digest(_digest(key), self._attach)):
            return None
        return self.issue_launch_code()

    @classmethod
    def from_environment(cls) -> "SessionStore":
        """Source run: scripts/start.py generated the launch code and gave it to this backend process only."""
        store = cls()
        code = os.environ.get("OMNI_LAUNCH_CODE", "")
        if len(code) >= 32:
            store.add_launch_code(code)
        return store

    def issue_launch_code(self) -> str:
        code = secrets.token_urlsafe(32)
        self.add_launch_code(code)
        return code

    def add_launch_code(self, code: str) -> None:
        with self._lock:
            self._codes[_digest(code)] = time.time()

    def redeem(self, code: str) -> str | None:
        """Single use: a valid, unexpired code becomes a new session id; anything else returns None."""
        if not code:
            return None
        key, now = _digest(code), time.time()
        with self._lock:
            match = next((k for k in self._codes if hmac.compare_digest(k, key)), None)
            if match is None:
                return None
            issued = self._codes.pop(match)
            if now - issued > CODE_SECONDS:
                return None
            sid = secrets.token_urlsafe(32)
            self._sessions[_digest(sid)] = (now, now)
            return sid

    def check(self, sid: str | None) -> bool:
        if not sid:
            return False
        key, now = _digest(sid), time.time()
        with self._lock:
            entry = self._sessions.get(key)
            if entry is None:
                return False
            created, used = entry
            if now - used > IDLE_SECONDS or now - created > ABSOLUTE_SECONDS:
                del self._sessions[key]
                return False
            self._sessions[key] = (created, now)
            return True

    def owner(self, sid: str | None) -> str:
        """A name for this signed-in window that is safe to keep: the hash of its session id."""
        return _digest(sid) if sid else ""

    def owner_is_open(self, owner: str) -> bool:
        with self._lock:
            entry = self._sessions.get(owner)
        return entry is not None and time.time() - entry[1] < WINDOW_GONE_SECONDS

    def end(self, sid: str | None) -> None:
        if sid:
            with self._lock:
                self._sessions.pop(_digest(sid), None)


sessions = SessionStore.from_environment()


def cookie_header(sid: str) -> str:
    return f"{COOKIE}={sid}; HttpOnly; SameSite=Strict; Path=/api"


def clear_cookie_header() -> str:
    return f"{COOKIE}=; HttpOnly; SameSite=Strict; Path=/api; Max-Age=0"
