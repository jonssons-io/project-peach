#!/usr/bin/env python3
"""Smoke checks for a running peach API, as the smoke-test user.

Usage:
    python3 scripts/smoke_prod.py [--base-url URL] [--token-file PATH]

    --base-url    the API origin, https://peach-api.jonssons.io by default (or PEACH_API_BASE_URL)
    --token-file  a file holding the smoke user's session token, ~/.config/peach/smoke-token by default

Prints one line per check, PASS or FAIL, and exits 1 if any check fails (2 for a usage or token problem).
Standard library only, so it runs with any Python 3.11+ and needs no uv or project install.

The token is never printed: not in a check line, not in an error, and the script has no debug output that could show
a header. Every write is undone before the script ends: what it creates has a unique `smoke-<timestamp>-` name and is
deleted again, and the household is the one the token names, so only the smoke user's household is ever touched.

Adding a check for a new resource: add its list path to READ_PATHS for a read, or write a function like
check_duplicate_ingredient for a create, check and delete. See "Production smoke checks" in backend/README.md.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import stat
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

DEFAULT_BASE_URL = "https://peach-api.jonssons.io"
DEFAULT_TOKEN_FILE = Path.home() / ".config" / "peach" / "smoke-token"
TIMEOUT_SECONDS = 15
# Cloudflare refuses urllib's default User-Agent, so the script names itself.
USER_AGENT = "peach-smoke/1"

# Each live resource's list, read as the smoke household. A new resource gets its list path added here.
READ_PATHS = [
    "/api/v1/settings",
    "/api/v1/store-categories",
    "/api/v1/ingredients",
    "/api/v1/protein-families",
    "/api/v1/recipes",
    "/api/v1/freezer-packs",
]

# The one row the checks keep: store categories have no delete, and an ingredient needs one. It is found by name and
# reused, so there is never more than one.
SMOKE_STORE_CATEGORY = "smoke"
SMOKE_PREFIX = "smoke-"


class TokenError(Exception):
    """The token file can't be used. The message never contains the token."""


@dataclass
class Response:
    status: int
    body: object = None

    @property
    def code(self) -> str | None:
        return self.body.get("code") if isinstance(self.body, dict) else None

    @property
    def detail(self) -> str:
        """The Problem JSON detail, or the status alone. Never the request, so never the token."""
        if isinstance(self.body, dict) and isinstance(self.body.get("detail"), str):
            return f"{self.status} {self.body['detail']}"
        return str(self.status)


@dataclass
class Api:
    base_url: str
    token: str = field(repr=False)

    def request(self, method: str, path: str, body: object = None, *, token: str | None = None) -> Response:
        """
        Send one request. `token` overrides the smoke token: "" sends no Authorization header at all.
        Network errors become status 0 with the error's class name, so no URL or header ends up in the output.
        """
        bearer = self.token if token is None else token
        headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
        if bearer:
            headers["Authorization"] = f"Bearer {bearer}"
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:
                return Response(resp.status, _json(resp.read()))
        except urllib.error.HTTPError as e:
            return Response(e.code, _json(e.read()))
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            reason = getattr(e, "reason", e)
            return Response(0, {"detail": f"no answer ({type(reason).__name__})"})


def _json(raw: bytes) -> object:
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


class Report:
    def __init__(self) -> None:
        self.failed = 0

    def skip(self, name: str, reason: str) -> None:
        print(f"SKIP  {name}  ({reason})", flush=True)

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        if not ok:
            self.failed += 1
        line = f"{'PASS' if ok else 'FAIL'}  {name}"
        print(f"{line}  ({detail})" if detail else line, flush=True)
        return ok

    def expect(self, name: str, resp: Response, status: int) -> bool:
        return self.check(name, resp.status == status, "" if resp.status == status else f"got {resp.detail}")


def read_token(path: Path) -> str:
    try:
        mode = path.stat().st_mode
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise TokenError(f"no token file at {path}; mint one (backend/README.md, Production smoke checks)") from None
    except OSError as e:
        raise TokenError(f"can't read {path} ({type(e).__name__})") from None
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        print(f"warning: {path} can be read by other users; run chmod 600 on it", file=sys.stderr)
    token = raw.strip().removeprefix("Bearer ").strip()
    if token.count(".") != 2:
        raise TokenError(f"{path} doesn't hold a JWT")
    return token


def _b64decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _segment(token: str, index: int) -> dict:
    """A JWT header (0) or payload (1), read without checking the signature (the API checks it)."""
    try:
        value = json.loads(_b64decode(token.split(".")[index]))
    except (ValueError, IndexError):
        return {}
    return value if isinstance(value, dict) else {}


def token_expiry(token: str) -> datetime | None:
    """The token's `exp`, or None when it can't be read."""
    try:
        return datetime.fromtimestamp(int(_segment(token, 1)["exp"]), UTC)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def forged(token: str) -> str:
    """The token with its signature replaced by zero bytes of the same length: right shape, wrong signature."""
    header, payload, signature = token.split(".")
    try:
        length = len(_b64decode(signature))
    except ValueError:
        length = 256
    return f"{header}.{payload}.{base64.urlsafe_b64encode(bytes(length)).rstrip(b'=').decode()}"


# ─── Checks ───────────────────────────────────────────────────────────────────────────────────────────────────


def check_api_answers(api: Api, report: Report) -> bool:
    """`/health` is 200. When the API doesn't answer at all, the other checks are skipped."""
    resp = api.request("GET", "/health", token="")
    report.expect("GET /health is 200", resp, 200)
    return resp.status != 0


def check_open_endpoints(api: Api, report: Report) -> None:
    report.expect("GET /api/v1/settings without a token is 401", api.request("GET", "/api/v1/settings", token=""), 401)
    report.expect(
        "GET /api/v1/settings with an invalid token is 401",
        api.request("GET", "/api/v1/settings", token="smoke.invalid.token"),
        401,
    )
    # Unsigned, so it's refused before anything is read. A valid signature is never sent.
    report.expect(
        "POST /webhooks/clerk without a signature is 400",
        api.request("POST", "/webhooks/clerk", {"type": "smoke.check"}, token=""),
        400,
    )


def check_forged_signature(api: Api, report: Report) -> None:
    """The smoke token with a wrong signature is 401: the API checks Clerk's signature, not just the claims."""
    name = "GET /api/v1/settings with a forged signature is 401"
    if _segment(api.token, 0).get("alg") != "RS256":
        report.skip(name, "not a Clerk token; local HS256 tokens aren't checked against Clerk's keys")
        return
    report.expect(name, api.request("GET", "/api/v1/settings", token=forged(api.token)), 401)


def check_token_accepted(api: Api, report: Report) -> bool:
    """The token works and its household exists. Stops the run with one clear line when it doesn't."""
    resp = api.request("GET", "/api/v1/settings")
    if resp.status == 401 and "expired" in resp.detail.lower():
        report.check("smoke token accepted", False, "token expired, mint a new one")
        return False
    if resp.status == 403:
        report.check("smoke token accepted", False, "the token has no active household; mint it with one active")
        return False
    return report.expect("GET /api/v1/settings with the smoke token is 200", resp, 200)


def check_reads(api: Api, report: Report) -> None:
    for path in READ_PATHS[1:]:  # settings is read by check_token_accepted
        resp = api.request("GET", path)
        ok = resp.status == 200 and isinstance(resp.body, list)
        report.check(f"GET {path} is 200", ok, "" if ok else f"got {resp.detail}")


def smoke_store_category_id(api: Api, report: Report) -> str | None:
    """The smoke household's `smoke` store category, created on the first run and reused after that."""
    resp = api.request("GET", "/api/v1/store-categories")
    if resp.status == 200 and isinstance(resp.body, list):
        for category in resp.body:
            if category.get("name", "").casefold() == SMOKE_STORE_CATEGORY:
                return category["id"]
    resp = api.request("POST", "/api/v1/store-categories", {"name": SMOKE_STORE_CATEGORY})
    if report.expect(f"POST /api/v1/store-categories creates the '{SMOKE_STORE_CATEGORY}' category", resp, 201):
        return resp.body["id"]
    return None


def check_duplicate_ingredient(api: Api, report: Report, run_id: str, cleanup: list[Callable[[], None]]) -> None:
    """A uniquely named ingredient, posted twice: 201, then 409 duplicateName. Deleted again afterwards."""
    category_id = smoke_store_category_id(api, report)
    if category_id is None:
        return
    body = {
        "name": f"{run_id}ingredient",
        "storeCategoryId": category_id,
        "baseUnit": "pieces",
        "fresh": False,
        "canBeFrozen": False,
        "freezerMode": None,
        "thawDaysAhead": None,
        "isProtein": False,
        "proteinFamilyId": None,
    }
    created = api.request("POST", "/api/v1/ingredients", body)
    if not report.expect("POST /api/v1/ingredients is 201", created, 201):
        return
    ingredient_id = created.body["id"]

    def delete() -> None:
        resp = api.request("DELETE", f"/api/v1/ingredients/{ingredient_id}")
        report.expect("DELETE /api/v1/ingredients/{id} is 204", resp, 204)

    cleanup.append(delete)

    duplicate = api.request("POST", "/api/v1/ingredients", body)
    ok = duplicate.status == 409 and duplicate.code == "duplicateName"
    report.check(
        "POST /api/v1/ingredients with the same name is 409 duplicateName",
        ok,
        "" if ok else f"got {duplicate.detail}, code {duplicate.code}",
    )


def check_nothing_left(api: Api, report: Report) -> None:
    """No `smoke-` ingredient is left, this run's or an earlier interrupted one's. Leftovers are deleted."""
    resp = api.request("GET", "/api/v1/ingredients")
    if resp.status != 200 or not isinstance(resp.body, list):
        report.check("no smoke- ingredients left behind", False, f"couldn't list them: {resp.detail}")
        return
    leftovers = [i for i in resp.body if str(i.get("name", "")).startswith(SMOKE_PREFIX)]
    removed = sum(api.request("DELETE", f"/api/v1/ingredients/{i['id']}").status == 204 for i in leftovers)
    if removed < len(leftovers):
        report.check("no smoke- ingredients left behind", False, f"{len(leftovers) - removed} can't be deleted")
    elif leftovers:
        report.check("no smoke- ingredients left behind", True, f"deleted {removed} left behind earlier")
    else:
        report.check("no smoke- ingredients left behind", True)


# ─── Main ─────────────────────────────────────────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Smoke checks for a running peach API, as the smoke-test user.")
    parser.add_argument("--base-url", default=os.environ.get("PEACH_API_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--token-file", type=Path, default=DEFAULT_TOKEN_FILE)
    args = parser.parse_args(argv)

    base_url = args.base_url.rstrip("/")
    print(f"Smoke checks against {base_url}", flush=True)
    try:
        token = read_token(args.token_file.expanduser())
    except TokenError as e:
        print(f"FAIL  smoke token: {e}", flush=True)
        return 2

    api = Api(base_url, token)
    report = Report()
    expiry = token_expiry(token)
    if not check_api_answers(api, report):
        print("The API doesn't answer; nothing else was checked.", flush=True)
        return 1
    check_open_endpoints(api, report)
    check_forged_signature(api, report)

    if expiry is not None and expiry <= datetime.now(UTC):
        report.check("smoke token accepted", False, f"token expired at {expiry:%Y-%m-%d %H:%M} UTC, mint a new one")
    elif check_token_accepted(api, report):
        if expiry is not None:
            print(f"      (token expires {expiry:%Y-%m-%d %H:%M} UTC)", flush=True)
        check_reads(api, report)
        run_id = f"{SMOKE_PREFIX}{int(time.time())}-"
        cleanup: list[Callable[[], None]] = []
        try:
            check_duplicate_ingredient(api, report, run_id, cleanup)
        finally:
            for undo in reversed(cleanup):
                undo()
        check_nothing_left(api, report)

    print("All checks passed." if report.failed == 0 else f"{report.failed} check(s) failed.", flush=True)
    return 0 if report.failed == 0 else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Interrupted. Run it again: it deletes any smoke- ingredients left behind.", file=sys.stderr)
        sys.exit(130)
