"""
Recipe import (#247) end to end against the compose stack: the API fetches the pages of the fake recipe site
(tests/integration/fake_recipe_site.py, saved pages of ICA, Köket, Arla and Coop), never the internet. Every response is
checked against the contract.
"""

import time
import uuid

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request

# The fake site's origin inside the compose network, as LOCAL_IMPORT_FETCH_ORIGINS lists it.
SITE = "http://fake-recipe-site:8080"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def headers(local_jwt_secret) -> dict[str, str]:
    org_id = f"org_it_{uuid.uuid4().hex}"
    return {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_import', org_id)}"}


def _import(client, headers, url: str) -> httpx.Response:
    return request(client, "POST", "/api/v1/recipes/import", headers=headers, json={"url": url})


def _texts(draft: dict, *, headings: bool) -> list[str]:
    return [line["text"] for line in draft["lines"] if line["heading"] is headings]


def test_import_without_a_token_is_401(client):
    assert client.post("/api/v1/recipes/import", json={"url": f"{SITE}/ica"}).status_code == 401


def test_import_ica_page_gives_a_draft(client, headers):
    resp = _import(client, headers, f"{SITE}/ica")

    assert resp.status_code == 200
    draft = resp.json()
    assert draft["name"] == "Korvstroganoff med ris"
    assert draft["servings"] == 4
    assert draft["pageServings"] == 4
    assert draft["cookingMinutes"] == 30
    assert draft["sourceUrl"] == f"{SITE}/ica"
    assert draft["instructions"].splitlines()[0] == "Koka riset enligt anvisningen på förpackningen."
    assert "1 förp krossade tomater (à 400 g)" in _texts(draft, headings=False)
    assert _texts(draft, headings=True) == []


def test_import_koket_page_flags_the_heading_word(client, headers):
    draft = _import(client, headers, f"{SITE}/koket").json()

    assert draft["servings"] == 8
    assert draft["cookingMinutes"] == 60
    assert _texts(draft, headings=True) == ["Servering"]
    assert "700-900 g blandfärs (ekologisk, från Gårdssällskapet)" in _texts(draft, headings=False)


def test_import_arla_page_through_the_generic_reader(client, headers):
    # The site's own groups (Arla) need the real host name arla.se, so the unit tests cover them; the fake site's host
    # takes the generic schema.org path, which has the same title, time and lines without the groups.
    draft = _import(client, headers, f"{SITE}/arla").json()

    assert draft["name"] == "Falukorv i ugn"
    assert draft["servings"] == 4
    assert draft["cookingMinutes"] == 35
    assert "400 g falukorv" in _texts(draft, headings=False)


def test_a_line_that_is_not_a_heading_is_flagged_until_the_parser_fills_it_in(client, headers):
    # TODO(#248): the parser gives amounts and matches, so this changes then.
    draft = _import(client, headers, f"{SITE}/ica").json()

    line = draft["lines"][0]
    assert line["heading"] is False and line["flagged"] is True
    assert line["amount"] is None and line["ingredientId"] is None


@pytest.mark.parametrize(
    ("path", "code"),
    [
        ("/coop", "noRecipeOnPage"),
        ("/forbidden", "pageNotReadable"),
        ("/missing", "pageNotReadable"),
        ("/json", "pageNotReadable"),
        ("/big", "pageNotReadable"),
        ("/redirect-loop", "pageNotReadable"),
        ("/redirect-to-metadata", "pageNotReadable"),
        ("/redirect-to-localhost", "pageNotReadable"),
    ],
)
def test_a_page_that_cannot_be_read_is_422_with_a_code(client, headers, path, code):
    resp = _import(client, headers, f"{SITE}{path}")

    assert resp.status_code == 422
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json()["code"] == code


def test_a_redirect_to_a_readable_page_is_followed(client, headers):
    assert _import(client, headers, f"{SITE}/redirect").json()["name"] == "Korvstroganoff med ris"


def test_a_slow_page_is_cut_off_after_ten_seconds_not_a_500(client, headers):
    started = time.monotonic()

    resp = _import(client, headers, f"{SITE}/slow")

    assert resp.status_code == 422
    assert resp.json()["code"] == "pageNotReadable"
    assert time.monotonic() - started < 20


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/health",
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/",
        "http://192.168.1.1/",
        "http://172.17.0.1/",
        "http://0x7f.1/",
        "http://2130706433/",
        "http://[::ffff:127.0.0.1]/",
        "http://db:5432/",
        "http://api:8000/health",
        "http://fake-clerk:8080/v1/users",  # a compose service that is not the allowed fake site
        f"{SITE.replace(':8080', ':9999')}/ica",  # the allowed host on another port
        "ftp://example.com/recipe",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://user:pass@example.com/",
        "https://example.com:8443/",
        "not a link",
        "",
    ],
)
def test_a_link_to_a_private_or_odd_address_is_refused_before_anything_is_fetched(client, headers, url):
    resp = _import(client, headers, url)

    assert resp.status_code == 422
    assert resp.json()["code"] == "linkNotAllowed"


def test_import_saves_nothing(client, headers):
    _import(client, headers, f"{SITE}/ica")

    assert request(client, "GET", "/api/v1/recipes", headers=headers).json() == []
