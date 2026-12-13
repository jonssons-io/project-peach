"""POST /api/v1/recipes/import through the router, with real auth and a fake page fetcher (no network)."""

from pathlib import Path

import pytest

from app.page_fetcher import LinkNotAllowed, PageNotReadable

PAGES = Path(__file__).resolve().parents[2] / "fixtures" / "recipe_pages"
URL = "https://www.ica.se/recept/korvstroganoff-med-ris-533512/"


def _page(name: str) -> str:
    return (PAGES / f"{name}.html").read_text(encoding="utf-8")


def test_import_needs_a_token(client):
    assert client.post("/api/v1/recipes/import", json={"url": URL}).status_code == 401


def test_import_answers_a_draft_and_fetches_the_link_as_sent(client, local_auth_header, fake_page_fetcher):
    fake_page_fetcher.fetch.return_value = _page("ica")

    resp = client.post("/api/v1/recipes/import", json={"url": f"  {URL}  "}, headers=local_auth_header)

    assert resp.status_code == 200
    fake_page_fetcher.fetch.assert_awaited_once_with(URL)
    draft = resp.json()
    assert draft["name"] == "Korvstroganoff med ris"
    assert draft["servings"] == 4
    assert draft["pageServings"] == 4
    assert draft["cookingMinutes"] == 30
    assert draft["sourceUrl"] == URL
    assert draft["instructions"].count("\n") == 2
    assert draft["lines"][0] == {
        "text": "500 g falukorv",
        "heading": False,
        "name": None,
        "quantity": None,
        "unit": None,
        "approximate": False,
        "measured": None,
        "ingredientId": None,
        "amount": None,
        "flagged": True,
    }


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (LinkNotAllowed("Only public links."), "linkNotAllowed"),
        (PageNotReadable("The page answered 403, so it can't be read."), "pageNotReadable"),
    ],
)
def test_import_turns_a_fetch_error_into_422_with_its_code(client, local_auth_header, fake_page_fetcher, error, code):
    fake_page_fetcher.fetch.side_effect = error

    resp = client.post("/api/v1/recipes/import", json={"url": URL}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.headers["content-type"].startswith("application/problem+json")
    assert resp.json() == {"status": 422, "title": "Unprocessable Entity", "detail": error.detail, "code": code}


def test_import_of_a_page_with_no_recipe_is_422_no_recipe_on_page(client, local_auth_header, fake_page_fetcher):
    fake_page_fetcher.fetch.return_value = _page("coop")

    resp = client.post(
        "/api/v1/recipes/import", json={"url": "https://www.coop.se/recept/x/"}, headers=local_auth_header
    )

    assert resp.status_code == 422
    assert resp.json()["code"] == "noRecipeOnPage"


def test_import_without_a_url_is_422_without_a_code(client, local_auth_header):
    resp = client.post("/api/v1/recipes/import", json={}, headers=local_auth_header)

    assert resp.status_code == 422
    assert "code" not in resp.json()


def test_a_page_with_more_servings_than_a_recipe_holds_keeps_the_pages_number(
    client, local_auth_header, fake_page_fetcher
):
    fake_page_fetcher.fetch.return_value = (
        (PAGES / "ica.html").read_text(encoding="utf-8").replace('"recipeYield":"4"', '"recipeYield":"24 portioner"')
    )

    draft = client.post("/api/v1/recipes/import", json={"url": URL}, headers=local_auth_header).json()

    assert draft["servings"] is None
    assert draft["pageServings"] == 24


def test_reading_that_takes_too_long_is_page_not_readable(client, local_auth_header, fake_page_fetcher, monkeypatch):
    import time

    monkeypatch.setattr("app.services.recipe_import.READ_SECONDS", 0.05)
    monkeypatch.setattr("app.services.recipe_import.read_recipe", lambda html, url: time.sleep(0.5))
    fake_page_fetcher.fetch.return_value = "<html></html>"

    resp = client.post("/api/v1/recipes/import", json={"url": URL}, headers=local_auth_header)

    assert resp.status_code == 422
    assert resp.json()["code"] == "pageNotReadable"
