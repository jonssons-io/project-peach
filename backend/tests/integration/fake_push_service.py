"""
A fake push service for the local compose stack, so the integration tests can send pushes without the internet.

Standard library only: it runs in a plain python image (docker-compose.yml, service `fake-push`). The API may send to
it because local compose lists its origin in LOCAL_PUSH_SERVICE_ORIGINS.

POST /push/<kind>-<anything> answers like a push service:
- `gone-…` → 410 and `missing-…` → 404: the subscription no longer exists.
- `broken-…` → 500.
- anything else → 201, but only if the request is a real web push: `Content-Encoding: aes128gcm`, a TTL, an
  encrypted body, and a VAPID `Authorization` header with our public key whose token names this service as its
  audience and has a subject. Otherwise 400, which the API counts as failed. The token's signature isn't checked here
  (no crypto library); the unit tests check it against pywebpush's real output.
"""

from __future__ import annotations

import base64
import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ORIGIN = os.environ["FAKE_PUSH_ORIGIN"]
VAPID_PUBLIC_KEY = os.environ["VAPID_PUBLIC_KEY"].rstrip("=")
PORT = int(os.environ.get("FAKE_PUSH_PORT", "8080"))


def _b64url_json(segment: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))


def check_web_push(headers, body: bytes) -> str | None:
    """None if the request looks like a real web push to this service, otherwise what is wrong with it."""
    if headers.get("Content-Encoding") != "aes128gcm":
        return "Content-Encoding is not aes128gcm"
    if not headers.get("TTL", "").isdigit():
        return "no TTL"
    if len(body) < 86:  # aes128gcm header (86 bytes with a 65-byte key) plus at least an empty record
        return "body is not an aes128gcm message"
    authorization = headers.get("Authorization", "")
    if not authorization.startswith("vapid "):
        return "Authorization is not vapid"
    params = dict(part.strip().split("=", 1) for part in authorization[len("vapid ") :].split(","))
    if params.get("k", "").rstrip("=") != VAPID_PUBLIC_KEY:
        return "k is not the API's VAPID public key"
    try:
        claims = _b64url_json(params["t"].split(".")[1])
    except (KeyError, IndexError, ValueError):
        return "t is not a JWT"
    if claims.get("aud") != ORIGIN:
        return f"aud is {claims.get('aud')!r}, not {ORIGIN!r}"
    if not str(claims.get("sub", "")).startswith(("https://", "mailto:")):
        return "no sub"
    if not isinstance(claims.get("exp"), int) or claims["exp"] <= time.time():
        return "exp is missing or past"
    return None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        self._answer(200 if self.path == "/health" else 404)

    def do_POST(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        name = self.path.removeprefix("/push/")
        if not self.path.startswith("/push/"):
            self._answer(404)
        elif name.startswith("gone-"):
            self._answer(410)
        elif name.startswith("missing-"):
            self._answer(404)
        elif name.startswith("broken-"):
            self._answer(500)
        else:
            problem = check_web_push(self.headers, body)
            if problem:
                self._answer(400, problem)
            else:
                self._answer(201)

    def _answer(self, status: int, text: str = "") -> None:
        data = text.encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    print(f"Fake push service on :{PORT} as {ORIGIN}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
