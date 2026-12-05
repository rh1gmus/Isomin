"""Isomin cassettes: replay (and, deliberately, record) HTTP calls so code that talks to an API can be validated.

Layer: `http.client.HTTPConnection` / `HTTPSConnection`, which `urllib.request` uses directly. `requests` and `urllib3`
sit on the same classes and should work, but are NOT tested here. `httpx`, `aiohttp`, sockets and async clients are not
covered: in a validate run their traffic is stopped by the network guard (loud ConnectionRefusedError), never sent.

Use in a harness (the `cassette` fixture from iso_pytest_plugin gives you the factory):

    def test_fetch(observe, cassette):
        with cassette("fetch_items"):          # cassettes/fetch_items.json next to the test file
            observe("items", fetch_items("https://api.example/v1/items?page=1"))

Modes (ISOMIN_CASSETTE_MODE): `replay` (default, and the ONLY mode validate/mutants/triage/diffcheck ever run) or `record`.
Replay never opens a socket: a request with no matching recorded interaction is a miss, and leaving the `with` block
with any miss raises CassetteMiss (an AssertionError) even if the code under test swallowed the error. Matching key:
method, host:port, request target (path + query, with secret-looking query values redacted) and a hash of the body.
Identical requests replay in recorded order. Request headers are never stored.

Recording is a deliberate, separate act (record_fixtures.py): it calls the real system. Do not record against production
or anything you may not call. Response headers that carry credentials (Set-Cookie, ...) are dropped; the body, headers
and target are scanned for secret patterns and the cassette is NOT written if any match (ISOMIN_CASSETTE_ALLOW_SECRETS=1 to
override after reviewing). Response bodies can still hold personal data: review before committing a cassette.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import io
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qsl, quote

SENSITIVE_QUERY = {"token", "key", "api_key", "apikey", "access_token", "auth", "secret", "password", "passwd", "signature", "sig", "session", "code"}
DROP_RESPONSE_HEADERS = {"set-cookie", "set-cookie2", "authorization", "proxy-authorization", "x-api-key", "transfer-encoding"}


class CassetteMiss(AssertionError):
    pass


def norm_target(target: str) -> str:
    path, sep, query = target.partition("?")
    if not sep:
        return target
    parts = []
    for k, v in parse_qsl(query, keep_blank_values=True):
        parts.append(f"{quote(k)}={'REDACTED' if k.lower() in SENSITIVE_QUERY else quote(v)}")
    return path + "?" + "&".join(parts)


def _split_request(buf: bytes) -> tuple[str, str, str, bytes]:
    head, _, body = buf.partition(b"\r\n\r\n")
    lines = head.decode("iso-8859-1").split("\r\n")
    method, target = (lines[0].split(" ") + ["", ""])[:2]
    host = ""
    for ln in lines[1:]:
        if ln.lower().startswith("host:"):
            host = ln.split(":", 1)[1].strip()
    return method, host, target, body


def _key(buf: bytes) -> dict:
    method, host, target, body = _split_request(buf)
    return {"method": method, "host": host, "target": norm_target(target), "body_sha256": hashlib.sha256(body).hexdigest()}


class _FakeSock:
    def __init__(self, raw: bytes):
        self.raw = raw

    def makefile(self, *a, **k):
        return io.BytesIO(self.raw)

    def close(self):
        pass


class _NullSock:
    """Stands in for a connected socket: http.client never gets to write anywhere."""

    def sendall(self, data):
        pass

    def close(self):
        pass

    def settimeout(self, t):
        pass

    def setsockopt(self, *a):
        pass

    def getpeername(self):
        return ("127.0.0.1", 0)


def _response(status: int, reason: str, headers: list, body: bytes, method: str) -> http.client.HTTPResponse:
    hdrs = [(k, v) for k, v in headers if k.lower() not in ("content-length", "transfer-encoding")] + [("Content-Length", str(len(body)))]
    raw = (f"HTTP/1.1 {status} {reason}\r\n" + "".join(f"{k}: {v}\r\n" for k, v in hdrs) + "\r\n").encode("iso-8859-1") + body
    r = http.client.HTTPResponse(_FakeSock(raw), method=method)
    r.begin()
    return r


def _secret_kinds(texts: list[str]) -> list[str]:
    try:
        from iso_common import SECRET_PATTERNS
    except Exception:
        return []
    kinds = set()
    for t in texts:
        for kind, rx in SECRET_PATTERNS.items():
            if rx.search(t):
                kinds.add(kind)
    return sorted(kinds)


class Cassette:
    def __init__(self, path, mode: str | None = None):
        self.path = Path(path)
        self.mode = mode or os.environ.get("ISOMIN_CASSETTE_MODE", "replay")
        if self.mode not in ("replay", "record"):
            raise ValueError(f"ISOMIN_CASSETTE_MODE must be replay or record, got {self.mode!r}")
        self.calls: list[dict] = []
        self.misses: list[dict] = []
        self.recorded: list[dict] = []
        self.interactions: list[dict] = []
        self._used: set[int] = set()
        self._saved = None

    # ---- context manager
    def __enter__(self):
        if self.mode == "replay":
            if not self.path.exists():
                raise CassetteMiss(f"no cassette at {self.path.name}: record one (record_fixtures.py) or write it with make_cassette()")
            self.interactions = json.loads(self.path.read_text())["interactions"]
        self._install()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._uninstall()
        if self.mode == "record":
            if exc_type is None:
                self._write()
            return False
        if exc_type is None and self.misses:
            raise CassetteMiss(f"{len(self.misses)} request(s) with no recorded response: " + "; ".join(f"{m['method']} {m['host']}{m['target']}" for m in self.misses[:5]))
        return False

    @property
    def unused(self) -> int:
        return len(self.interactions) - len(self._used)

    # ---- patching
    def _real(self, conn, name):
        C, S = http.client.HTTPConnection, http.client.HTTPSConnection
        return self._orig[(S if isinstance(conn, S) else C, name)]

    def _install(self):
        C, S = http.client.HTTPConnection, http.client.HTTPSConnection
        names = ("connect", "send", "getresponse")
        self._orig = {(c, n): getattr(c, n) for c in (C, S) for n in names}   # what a call resolves to now (inherited or own)
        self._saved = {(c, n): c.__dict__.get(n) for c in (C, S) for n in names}  # what each class defines itself, to restore exactly
        me = self

        def send(conn, data):
            buf = getattr(conn, "_sc_buf", b"")
            if hasattr(data, "read"):
                chunk = data.read(8192)
                while chunk:
                    buf += chunk if isinstance(chunk, bytes) else chunk.encode()
                    chunk = data.read(8192)
            else:
                try:
                    buf += bytes(data)
                except TypeError:
                    for d in data:
                        buf += d if isinstance(d, bytes) else d.encode()
            conn._sc_buf = buf
            if me.mode == "record":
                me._real(conn, "send")(conn, data)

        def connect(conn):
            if me.mode == "record":
                me._real(conn, "connect")(conn)
            else:
                conn.sock = _NullSock()

        def getresponse(conn):
            buf, conn._sc_buf = getattr(conn, "_sc_buf", b""), b""
            key = _key(buf)
            me.calls.append({"method": key["method"], "host": key["host"], "target": key["target"]})
            if me.mode == "record":
                real = me._real(conn, "getresponse")(conn)
                body = real.read()
                headers = [(k, v) for k, v in real.getheaders() if k.lower() not in DROP_RESPONSE_HEADERS]
                me.recorded.append({"key": key, "response": {"status": real.status, "reason": real.reason, "headers": headers,
                                                              "body_b64": base64.b64encode(body).decode()}})
                return _response(real.status, real.reason, headers, body, key["method"])
            for i, it in enumerate(me.interactions):
                if i not in me._used and it["key"] == key:
                    me._used.add(i)
                    r = it["response"]
                    return _response(r["status"], r["reason"], r["headers"], base64.b64decode(r["body_b64"]), key["method"])
            me.misses.append(key)
            raise CassetteMiss(f"no recorded response for {key['method']} {key['host']}{key['target']}")

        for c in (C, S):
            c.send, c.getresponse, c.connect = send, getresponse, connect

    def _uninstall(self):
        for (c, n), v in (self._saved or {}).items():
            if v is None:
                if n in c.__dict__:
                    delattr(c, n)
            else:
                setattr(c, n, v)
        self._saved = None

    # ---- recording
    def _write(self):
        blob = json.dumps({"version": 1, "interactions": self.recorded}, indent=1, sort_keys=True)
        texts = [blob] + [base64.b64decode(r["response"]["body_b64"]).decode("utf-8", "replace") for r in self.recorded]
        kinds = _secret_kinds(texts)
        if kinds and os.environ.get("ISOMIN_CASSETTE_ALLOW_SECRETS") != "1":
            raise RuntimeError(f"refusing to write {self.path.name}: possible secrets in the recorded traffic (kinds: {', '.join(kinds)}). "
                               "Review it, then set ISOMIN_CASSETTE_ALLOW_SECRETS=1 to keep it. Nothing was written.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(blob)


def make_cassette(path, interactions: list[dict]) -> None:
    """Write a cassette by hand. Each interaction: {"method", "url", "body": bytes|None, "status", "reason", "headers": [(k, v)], "response_body": bytes}."""
    out = []
    for it in interactions:
        from urllib.parse import urlsplit
        u = urlsplit(it["url"])
        target = (u.path or "/") + (("?" + u.query) if u.query else "")
        out.append({"key": {"method": it.get("method", "GET"), "host": u.netloc, "target": norm_target(target),
                            "body_sha256": hashlib.sha256(it.get("body") or b"").hexdigest()},
                    "response": {"status": it.get("status", 200), "reason": it.get("reason", "OK"), "headers": [list(h) for h in it.get("headers", [])],
                                 "body_b64": base64.b64encode(it.get("response_body", b"")).decode()}})
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps({"version": 1, "interactions": out}, indent=1, sort_keys=True))
