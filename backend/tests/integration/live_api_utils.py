"""Helpers for live API integration tests: requests whose responses are checked against openapi/peach.yaml."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import asyncpg
import httpx
from openapi_core import Config, OpenAPI
from openapi_core.datatypes import Headers
from openapi_core.validation.request.datatypes import RequestParameters
from ruamel.yaml import YAML

SPEC_PATH = Path(__file__).resolve().parents[2] / "openapi" / "peach.yaml"


def base_url() -> str:
    return os.environ.get("LIVE_API_BASE_URL", "http://localhost:8000")


@contextmanager
def stash_worker_held(org_id: str) -> Iterator[None]:
    """Keep the stack's stash worker away from this household while the block runs, so a test can look at a state the
    worker's next pass changes. It holds the lock every pass and every plan or event change takes first, so a request
    that makes such a change would wait too: only read, change packs, or write to the database in the block. A pass
    that waited runs right after it."""
    with asyncio.Runner() as runner:
        connection = runner.run(asyncpg.connect(os.environ["LIVE_DATABASE_URL"]))
        try:
            runner.run(connection.execute("BEGIN"))
            locked = runner.run(
                connection.fetchval("SELECT id FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            )
            assert locked == org_id, "no such household yet, so there is nothing to hold"
            yield
        finally:
            runner.run(connection.close())


@lru_cache(maxsize=1)
def _spec_dict() -> dict[str, Any]:
    with SPEC_PATH.open("r", encoding="utf-8") as handle:
        return YAML(typ="safe").load(handle)


@lru_cache(maxsize=1)
def _openapi() -> OpenAPI:
    # openapi-core only parses `application/json` by default; the contract's errors are `application/problem+json`.
    config = Config(extra_media_type_deserializers={"application/problem+json": json.loads})
    return OpenAPI.from_dict(_spec_dict(), config=config)


def _contract_origin() -> str:
    """The contract's server origin. Requests are matched against it whatever LIVE_API_BASE_URL is."""
    return _spec_dict()["servers"][0]["url"]


class HttpxOpenAPIRequest:
    def __init__(self, request: httpx.Request) -> None:
        self.request = request
        self._parsed_url = urlparse(str(request.url))
        self.parameters = RequestParameters(
            query=dict(request.url.params),
            header=Headers(dict(request.headers)),
            cookie={},
        )

    @property
    def host_url(self) -> str:
        return _contract_origin()

    @property
    def path(self) -> str:
        return self._parsed_url.path

    @property
    def method(self) -> str:
        return self.request.method.lower()

    @property
    def body(self) -> bytes | None:
        return self.request.content or None

    @property
    def content_type(self) -> str:
        return str(self.request.headers.get("content-type") or "").lower()


class HttpxOpenAPIResponse:
    def __init__(self, response: httpx.Response) -> None:
        self.response = response

    @property
    def status_code(self) -> int:
        return self.response.status_code

    @property
    def headers(self) -> Headers:
        return Headers(dict(self.response.headers))

    @property
    def content_type(self) -> str:
        return str(self.response.headers.get("content-type") or "").lower()

    @property
    def data(self) -> bytes | None:
        return self.response.content or None


def validate_against_contract(response: httpx.Response) -> None:
    """Raise if the response doesn't match the operation, status and media type in openapi/peach.yaml."""
    _openapi().validate_response(HttpxOpenAPIRequest(response.request), HttpxOpenAPIResponse(response))


def request(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    content: bytes | None = None,
) -> httpx.Response:
    """Send a request and check the response against the contract, whatever its status. `content` sends raw bytes."""
    resp = client.request(method, url, headers=headers, json=json, params=params, content=content)
    validate_against_contract(resp)
    return resp
