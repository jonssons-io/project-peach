"""
The plan length suggestion end to end, against the local compose stack. Every response is checked against
openapi/peach.yaml. Every test uses its own household.
"""

import uuid

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request

SUGGESTION = "/api/v1/plans/length-suggestion"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def headers(local_jwt_secret) -> dict[str, str]:
    """The auth header of a member of a new household."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    return {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_plan_length', org_id)}"}


def _post(client, headers, path: str, body: dict) -> dict:
    resp = request(client, "POST", path, headers=headers, json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _ingredient(client, headers, name: str, *, family_id: str | None, frozen: bool = True) -> str:
    category = _post(client, headers, "/api/v1/store-categories", {"name": f"Frys {name}"})
    return _post(
        client,
        headers,
        "/api/v1/ingredients",
        {
            "name": name,
            "storeCategoryId": category["id"],
            "baseUnit": "g",
            "fresh": False,
            "canBeFrozen": frozen,
            "freezerMode": "wholePack" if frozen else None,
            "thawDaysAhead": 1 if frozen else None,
            "isProtein": family_id is not None,
            "proteinFamilyId": family_id,
        },
    )["id"]


def _recipe(client, headers, name: str, ingredient_id: str, grams: int, servings: int = 4, *, is_side=False) -> None:
    _post(
        client,
        headers,
        "/api/v1/recipes",
        {
            "name": name,
            "servings": servings,
            "cookingMinutes": 30,
            "lines": [{"ingredientId": ingredient_id, "amount": grams}],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": False,
            "specialTags": [],
            "mainProteinIngredientId": None,
            "emoji": None,
            "isSide": is_side,
            "sides": [],
        },
    )


def _pack(client, headers, ingredient_id: str, size: int) -> None:
    _post(client, headers, "/api/v1/freezer-packs", {"ingredientId": ingredient_id, "size": size})


def test_an_empty_freezer_suggests_nothing(client, headers):
    resp = request(client, "GET", SUGGESTION, headers=headers)

    assert resp.status_code == 200, resp.text
    assert resp.json() == {"days": None, "freezerDinners": 0}


def test_the_suggestion_counts_the_dinners_the_freezers_protein_covers(client, headers):
    pork = _post(client, headers, "/api/v1/protein-families", {"name": "Fläsk", "emoji": "🐷"})["id"]
    tenderloin = _ingredient(client, headers, "Fläskfilé", family_id=pork)
    bacon = _ingredient(client, headers, "Bacon", family_id=pork)
    peas = _ingredient(client, headers, "Ärtor", family_id=None)
    # 150 g and 200 g a serving: the median is 175 g, so a dinner of 4 servings needs 700 g.
    _recipe(client, headers, "Fläskfilé med gratäng", tenderloin, 600)
    _recipe(client, headers, "Fläskfilé i ugn", tenderloin, 1200, servings=6)
    # A side never counts, even with the protein.
    _recipe(client, headers, "Fläskfilésallad", tenderloin, 100, is_side=True)
    for size in (1200, 800, 400):
        _pack(client, headers, tenderloin, size)
    # Bacon is no recipe's main protein, and peas aren't a protein: neither covers a dinner.
    _pack(client, headers, bacon, 5000)
    _pack(client, headers, peas, 5000)

    resp = request(client, "GET", SUGGESTION, headers=headers)

    assert resp.status_code == 200, resp.text
    # 2 400 g of tenderloin at 700 g a dinner.
    assert resp.json() == {"days": 3, "freezerDinners": 3}

    settings = request(client, "GET", "/api/v1/settings", headers=headers).json()
    settings["defaultServings"] = 2
    assert request(client, "PUT", "/api/v1/settings", headers=headers, json=settings).status_code == 200

    # At 2 servings a dinner needs 350 g.
    assert request(client, "GET", SUGGESTION, headers=headers).json() == {"days": 6, "freezerDinners": 6}


def test_the_suggestion_is_at_most_42_days(client, headers):
    beef = _post(client, headers, "/api/v1/protein-families", {"name": "Nöt", "emoji": "🐮"})["id"]
    mince = _ingredient(client, headers, "Nötfärs", family_id=beef)
    _recipe(client, headers, "Köttfärssås", mince, 500)
    for _ in range(5):
        _pack(client, headers, mince, 10_000)

    # 50 000 g at 500 g a dinner.
    assert request(client, "GET", SUGGESTION, headers=headers).json() == {"days": 42, "freezerDinners": 100}
