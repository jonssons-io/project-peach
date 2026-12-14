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


def _ingredient(client, headers, name: str, base_unit: str) -> dict:
    category = request(client, "POST", "/api/v1/store-categories", headers=headers, json={"name": f"Hylla {name}"})
    assert category.status_code == 201, category.text
    resp = request(
        client,
        "POST",
        "/api/v1/ingredients",
        headers=headers,
        json={
            "name": name,
            "storeCategoryId": category.json()["id"],
            "baseUnit": base_unit,
            "fresh": True,
            "canBeFrozen": False,
            "freezerMode": None,
            "thawDaysAhead": None,
            "isProtein": False,
            "proteinFamilyId": None,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _line(draft_lines: list[dict], text: str) -> dict:
    return next(line for line in draft_lines if line["text"] == text)


def test_imported_lines_are_read_and_matched_to_the_households_ingredients(client, headers):
    falukorv = _ingredient(client, headers, "Falukorv", "g")
    cream = _ingredient(client, headers, "Matlagningsgrädde", "ml")
    onion = _ingredient(client, headers, "Lök", "pieces")
    tomatoes = _ingredient(client, headers, "Krossade tomater", "g")

    draft = _import(client, headers, f"{SITE}/ica").json()

    lines = draft["lines"]
    sausage = _line(lines, "500 g falukorv")
    assert sausage["ingredientId"] == falukorv["id"] and sausage["amount"] == 500 and sausage["flagged"] is False
    assert (
        sausage["name"] == "falukorv" and sausage["unit"] == "g" and sausage["measured"] == {"amount": 500, "unit": "g"}
    )
    assert _line(lines, "2 dl matlagningsgrädde")["amount"] == 200
    assert _line(lines, "2 dl matlagningsgrädde")["ingredientId"] == cream["id"]
    assert _line(lines, "1 gul lök")["ingredientId"] == onion["id"]
    assert _line(lines, "1 gul lök")["amount"] == 1
    packed = _line(lines, "1 förp krossade tomater (à 400 g)")
    assert packed["ingredientId"] == tomatoes["id"] and packed["amount"] == 400
    # Not in the household: no suggestion, an empty amount and the line flagged, with the name for a quick-add.
    potatoes = _line(lines, "ca 600 - 700 g potatis")
    assert potatoes["ingredientId"] is None and potatoes["amount"] is None and potatoes["flagged"] is True
    assert potatoes["name"] == "potatis" and potatoes["approximate"] is True and potatoes["quantity"] == 700


def test_an_imported_line_in_another_kind_of_unit_than_its_ingredient_is_flagged(client, headers):
    _ingredient(client, headers, "Matlagningsgrädde", "g")  # kept in grams, the page gives dl

    line = _line(_import(client, headers, f"{SITE}/ica").json()["lines"], "2 dl matlagningsgrädde")

    assert line["ingredientId"] is not None
    assert line["measured"] == {"amount": 200, "unit": "ml"}
    assert line["amount"] is None and line["flagged"] is True


def test_imported_koket_lines_are_cleaned_and_headings_stay_headings(client, headers):
    lines = _import(client, headers, f"{SITE}/koket").json()["lines"]

    mince = _line(lines, "700-900 g blandfärs (ekologisk, från Gårdssällskapet)")
    assert mince["name"] == "blandfärs" and mince["quantity"] == 900
    garlic = _line(lines, "4 klyftor vitlök, pressade eller finhackade")
    assert (
        garlic["name"] == "vitlök"
        and garlic["unit"] == "clove"
        and garlic["measured"] == {"amount": 4, "unit": "pieces"}
    )
    cans = _line(lines, "3 burkar tomatsås")
    assert cans["measured"] is None and cans["flagged"] is True  # a can with no size is not turned into pieces
    heading = _line(lines, "Servering")
    assert heading["heading"] is True and heading["name"] is None and heading["flagged"] is False


def test_parse_lines_without_a_token_is_401(client):
    assert client.post("/api/v1/recipes/parse-lines", json={"text": "salt"}).status_code == 401


def test_parse_lines_gives_the_import_shape_for_pasted_text(client, headers):
    falukorv = _ingredient(client, headers, "Falukorv", "g")
    text = "500 g falukorv\n\n  1 förp krossade tomater (à 400 g)\nSås:\n2½ dl Arla Ko® Standardmjölk\nsalt\n"

    resp = request(client, "POST", "/api/v1/recipes/parse-lines", headers=headers, json={"text": text})

    assert resp.status_code == 200, resp.text
    lines = resp.json()
    assert [line["text"] for line in lines] == [
        "500 g falukorv",
        "1 förp krossade tomater (à 400 g)",
        "Sås",
        "2½ dl Arla Ko® Standardmjölk",
        "salt",
    ]
    assert lines[0]["ingredientId"] == falukorv["id"] and lines[0]["amount"] == 500
    assert lines[1]["measured"] == {"amount": 400, "unit": "g"} and lines[1]["ingredientId"] is None
    assert lines[2]["heading"] is True and lines[2]["flagged"] is False
    assert lines[3]["name"] == "Standardmjölk" and lines[3]["measured"] == {"amount": 250, "unit": "ml"}
    assert lines[4]["quantity"] is None and lines[4]["flagged"] is True


@pytest.mark.parametrize("text", ["", " \n \n", "\n".join(["salt"] * 101)])
def test_parse_lines_with_no_line_or_too_many_is_422_without_a_code(client, headers, text):
    resp = request(client, "POST", "/api/v1/recipes/parse-lines", headers=headers, json={"text": text})

    assert resp.status_code == 422
    assert "code" not in resp.json()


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
