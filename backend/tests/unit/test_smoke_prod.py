"""scripts/smoke_prod.py against a small fake API: its checks, its cleanup, and that it never prints the token."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "smoke_prod.py"
SIGNATURE = "c2VjcmV0LXNpZ25hdHVyZS1kby1ub3QtcHJpbnQ"


def _b64(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def make_token(*, alg: str = "RS256", exp_in: int = 3600) -> str:
    now = int(time.time())
    payload = {"sub": "user_smoke", "iat": now, "exp": now + exp_in, "v": 2, "o": {"id": "org_smoke"}}
    return f"{_b64({'alg': alg, 'typ': 'JWT'})}.{_b64(payload)}.{SIGNATURE}"


@dataclass
class FakeApi:
    """Enough of the API for the smoke checks. `token` is the one it accepts; anything else is 401."""

    token: str
    fail_with_500: bool = False
    duplicate_allowed: bool = False
    categories: list[dict] = field(default_factory=list)
    ingredients: dict[str, dict] = field(default_factory=dict)
    seen: list[tuple[str, str]] = field(default_factory=list)

    def handle(self, method: str, path: str, auth: str | None, body: dict | None) -> tuple[int, object]:
        self.seen.append((method, path))
        if path == "/health":
            return 200, {"status": "ok"}
        if path == "/webhooks/clerk":
            return 400, {"status": 400, "title": "Bad Request", "detail": "Missing headers."}
        if auth != f"Bearer {self.token}":
            return 401, {"status": 401, "title": "Unauthorized", "detail": "Invalid authentication token."}
        if self.fail_with_500:
            return 500, {"status": 500, "title": "Internal Server Error", "detail": "boom"}
        if method == "GET" and path == "/api/v1/settings":
            return 200, {"weekStartsOn": "monday"}
        if method == "GET" and path == "/api/v1/store-categories":
            return 200, self.categories
        if method == "POST" and path == "/api/v1/store-categories":
            category = {"id": str(uuid.uuid4()), "name": body["name"]}
            self.categories.append(category)
            return 201, category
        if method == "GET" and path == "/api/v1/ingredients":
            return 200, list(self.ingredients.values())
        if method == "POST" and path == "/api/v1/ingredients":
            names = {i["name"].casefold() for i in self.ingredients.values()}
            if body["name"].casefold() in names and not self.duplicate_allowed:
                return 409, {"status": 409, "title": "Conflict", "detail": "Taken.", "code": "duplicateName"}
            ingredient = {**body, "id": str(uuid.uuid4())}
            self.ingredients[ingredient["id"]] = ingredient
            return 201, ingredient
        if method == "DELETE" and path.startswith("/api/v1/ingredients/"):
            return (204, None) if self.ingredients.pop(path.rsplit("/", 1)[1], None) else (404, None)
        if method == "GET":
            return 200, []
        return 404, None


@pytest.fixture
def serve() -> Iterator:
    servers: list[ThreadingHTTPServer] = []

    def start(api: FakeApi) -> str:
        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                status, payload = api.handle(self.command, self.path, self.headers.get("Authorization"), body)
                data = b"" if payload is None else json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_DELETE = _answer

            def log_message(self, *args: object) -> None:
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()


def run(base_url: str, token_file: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--base-url", base_url, "--token-file", str(token_file)],
        capture_output=True,
        text=True,
        timeout=60,
    )


def write_token(tmp_path: Path, token: str) -> Path:
    path = tmp_path / "smoke-token"
    path.write_text(token + "\n")
    path.chmod(0o600)
    return path


def assert_token_not_printed(result: subprocess.CompletedProcess[str], token: str) -> None:
    for text in (result.stdout, result.stderr):
        assert token not in text
        assert SIGNATURE not in text


def test_all_checks_pass_and_nothing_is_left(tmp_path: Path, serve) -> None:
    token = make_token()
    api = FakeApi(token)
    result = run(serve(api), write_token(tmp_path, token))

    assert result.returncode == 0, result.stdout
    assert "FAIL" not in result.stdout
    assert "PASS  GET /api/v1/settings with a forged signature is 401" in result.stdout
    assert "PASS  POST /api/v1/ingredients with the same name is 409 duplicateName" in result.stdout
    assert api.ingredients == {}
    assert [c["name"] for c in api.categories] == ["smoke"]
    assert_token_not_printed(result, token)


def test_the_smoke_category_is_reused(tmp_path: Path, serve) -> None:
    token = make_token()
    api = FakeApi(token, categories=[{"id": str(uuid.uuid4()), "name": "Smoke"}])
    result = run(serve(api), write_token(tmp_path, token))

    assert result.returncode == 0, result.stdout
    assert ("POST", "/api/v1/store-categories") not in api.seen


def test_a_wrong_answer_fails_and_still_cleans_up(tmp_path: Path, serve) -> None:
    token = make_token()
    api = FakeApi(token, duplicate_allowed=True)
    result = run(serve(api), write_token(tmp_path, token))

    assert result.returncode == 1
    assert "FAIL  POST /api/v1/ingredients with the same name is 409 duplicateName" in result.stdout
    # The duplicate's own row is found by the leftover sweep, so both are gone.
    assert api.ingredients == {}
    assert_token_not_printed(result, token)


def test_leftovers_from_an_earlier_run_are_deleted(tmp_path: Path, serve) -> None:
    token = make_token()
    leftover = {"id": str(uuid.uuid4()), "name": "smoke-1-ingredient"}
    kept = {"id": str(uuid.uuid4()), "name": "Smör"}
    api = FakeApi(token, ingredients={leftover["id"]: leftover, kept["id"]: kept})
    result = run(serve(api), write_token(tmp_path, token))

    assert result.returncode == 0, result.stdout
    assert "deleted 1 left behind earlier" in result.stdout
    assert list(api.ingredients) == [kept["id"]]


def test_server_errors_fail_without_printing_the_token(tmp_path: Path, serve) -> None:
    token = make_token()
    result = run(serve(FakeApi(token, fail_with_500=True)), write_token(tmp_path, token))

    assert result.returncode == 1
    assert "got 500 boom" in result.stdout
    assert_token_not_printed(result, token)


def test_an_expired_token_says_so_once(tmp_path: Path, serve) -> None:
    token = make_token(exp_in=-60)
    api = FakeApi(token)
    result = run(serve(api), write_token(tmp_path, token))

    assert result.returncode == 1
    assert "token expired" in result.stdout and "mint a new one" in result.stdout
    assert result.stdout.count("FAIL") == 1
    assert ("GET", "/api/v1/ingredients") not in api.seen
    assert_token_not_printed(result, token)


def test_a_rejected_token_fails_without_printing_it(tmp_path: Path, serve) -> None:
    token = make_token()
    result = run(serve(FakeApi("another.token.entirely")), write_token(tmp_path, token))

    assert result.returncode == 1
    assert "FAIL  GET /api/v1/settings with the smoke token is 200" in result.stdout
    assert_token_not_printed(result, token)


def test_a_local_token_skips_the_forged_signature_check(tmp_path: Path, serve) -> None:
    token = make_token(alg="HS256")
    result = run(serve(FakeApi(token)), write_token(tmp_path, token))

    assert result.returncode == 0, result.stdout
    assert "SKIP  GET /api/v1/settings with a forged signature is 401" in result.stdout


def test_a_missing_token_file_exits_2(tmp_path: Path, serve) -> None:
    result = run(serve(FakeApi(make_token())), tmp_path / "missing")

    assert result.returncode == 2
    assert "no token file" in result.stdout


def test_an_api_that_does_not_answer_stops_after_one_check(tmp_path: Path) -> None:
    token = make_token()
    result = run("http://127.0.0.1:9", write_token(tmp_path, token))

    assert result.returncode == 1
    assert result.stdout.count("FAIL") == 1
    assert "nothing else was checked" in result.stdout
