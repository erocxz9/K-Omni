"""The window's connection to the core: JSON requests and event streams over this computer's loopback, signed in with the
one-time launch code (agent/session_auth.py). No Qt in here. Every call blocks: the window makes them on worker threads."""
from __future__ import annotations

import http.client
import json
import socket
import threading
from typing import Any, Callable, Iterator
from urllib.parse import parse_qs, quote, urlencode, urlsplit

HEADERS = {"X-OMNI-Request": "1", "Content-Type": "application/json"}


class CoreError(Exception):
    """The core refused a request, or could not be reached (status 0). The text is meant for the user."""

    def __init__(self, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.status = status


class Stream:
    """An open event stream. close() ends it from another thread, also while it waits for data."""

    def __init__(self) -> None:
        self._lock, self._sock, self.closed = threading.Lock(), None, False

    def opened(self, sock: socket.socket | None) -> None:
        with self._lock:
            self._sock = sock
        if self.closed:
            self.close()

    def close(self) -> None:
        with self._lock:
            self.closed = True
            if self._sock is not None:
                try:
                    self._sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


class Client:
    def __init__(self, launch_url: str) -> None:
        """`launch_url`: http://127.0.0.1:<port>/?launch=<code>, from omni_desktop.core_url()."""
        url = urlsplit(launch_url)
        if url.hostname != "127.0.0.1" or not url.port:
            raise CoreError("OMNI's window connects only to the core on this computer")
        self.port, self._cookie = url.port, ""
        conn, res = self._send("POST", "session/start", {"code": parse_qs(url.query).get("launch", [""])[0]}, 20)
        self._cookie = (res.getheader("set-cookie") or "").split(";", 1)[0]
        conn.close()

    def _send(self, method: str, path: str, body: Any, timeout: float) -> tuple[http.client.HTTPConnection, http.client.HTTPResponse]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request(method, "/api/" + path, None if body is None else json.dumps(body).encode(),
                         {**HEADERS, **({"Cookie": self._cookie} if self._cookie else {})})
            res = conn.getresponse()
            if res.status >= 400:
                try:
                    detail = json.loads(res.read()).get("detail")
                except (ValueError, AttributeError):
                    detail = None
                raise CoreError(detail if isinstance(detail, str) else f"OMNI answered with error {res.status}", res.status)
            return conn, res
        except (OSError, http.client.HTTPException) as exc:
            conn.close()
            raise CoreError(f"OMNI's core does not answer ({exc or type(exc).__name__})") from None
        except BaseException:
            conn.close()
            raise

    def call(self, method: str, path: str, body: Any = None, timeout: float = 60, **query: Any) -> Any:
        if query:
            path += "?" + urlencode({k: str(v).lower() if isinstance(v, bool) else v for k, v in query.items()})
        conn, res = self._send(method, path, body, timeout)
        try:
            return json.loads(res.read())
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise CoreError(f"OMNI's core did not finish its answer ({exc})") from None
        finally:
            conn.close()

    def get(self, path: str, **query: Any) -> Any:
        return self.call("GET", path, **query)

    def post(self, path: str, body: Any = None, timeout: float = 60, **query: Any) -> Any:
        return self.call("POST", path, {} if body is None else body, timeout, **query)

    def _lines(self, method: str, path: str, body: Any, stream: Stream) -> Iterator[dict[str, Any]]:
        conn, res = self._send(method, path, body, 60)   # the core sends something at least every 15 s
        try:
            stream.opened(conn.sock or getattr(getattr(res.fp, "raw", None), "_sock", None))
            while not stream.closed:
                line = res.readline()
                if not line:
                    return
                if line.startswith(b"data: "):
                    yield json.loads(line[6:])
        except (OSError, http.client.HTTPException, ValueError) as exc:
            if not stream.closed:
                raise CoreError(f"the connection to OMNI's core was lost ({exc})") from None
        finally:
            stream.opened(None)
            conn.close()

    def events(self, sid: str, after: int, stream: Stream) -> Iterator[dict[str, Any]]:
        return self._lines("GET", f"sessions/{sid}/events?after={after}", None, stream)

    def pull(self, name: str, on_progress: Callable[[str, int], None], stream: Stream) -> None:
        """Download a model through Ollama. The name is checked by the core."""
        for item in self._lines("POST", "models/pull", {"name": name}, stream):
            if item.get("error"):
                raise CoreError(str(item["error"]))
            total = item.get("total") or 0
            on_progress(str(item.get("status", "")), int(100 * (item.get("completed") or 0) / total) if total else 0)

    # Chat replies come from a local model and can take many minutes.
    def send_message(self, cid: str, text: str) -> dict[str, Any]:
        return self.post(f"conversations/{cid}/messages", {"text": text}, timeout=3600)

    def model_details(self, name: str) -> dict[str, Any]:
        return self.get(f"models/{quote(name, safe='')}/details")
