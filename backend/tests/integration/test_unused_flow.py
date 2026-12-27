"""
What no recipe uses (#391), as the recipe, ingredient and freezer answers say it, against the database of the local
compose stack. Every response is checked against openapi/peach.yaml. Every test uses its own household.
"""

import uuid

import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request
from tests.integration.test_plans_flow import _query

IN_NO_RECIPE = {"sides": []}


class Kitchen:
    """A new household whose ingredients each have a pack in the freezer."""

    def __init__(self, client: httpx.Client, secret: str) -> None:
        self._client = client
        org_id = f"org_it_{uuid.uuid4().hex}"
        self._headers = {"Authorization": f"Bearer {mint_local_token(secret, 'user_it_unused', org_id)}"}
        self._category = self.send("POST", "store-categories", {"name": "Frys"}, 201)["id"]
        self.ingredients: dict[str, str] = {}

    def send(self, method: str, path: str, body: dict | None = None, status: int = 200):
        resp = request(self._client, method, f"/api/v1/{path}", headers=self._headers, json=body)
        assert resp.status_code == status, resp.text
        return resp.json() if resp.content else None

    def ingredient_body(self, name: str) -> dict:
        return {
            "name": name,
            "storeCategoryId": self._category,
            "baseUnit": "g",
            "fresh": False,
            "canBeFrozen": True,
            "freezerMode": "wholePack",
            "thawDaysAhead": 1,
            "isProtein": False,
            "proteinFamilyId": None,
        }

    def ingredient(self, name: str) -> dict:
        created = self.send("POST", "ingredients", self.ingredient_body(name), 201)
        self.ingredients[name] = created["id"]
        self.send("POST", "freezer-packs", {"ingredientId": created["id"], "size": 500}, 201)
        return created

    def recipe_body(self, name: str, *lines: str, sides: tuple[dict, ...] = (), is_side: bool = False) -> dict:
        return {
            "name": name,
            "servings": 4,
            "cookingMinutes": 30,
            "lines": [{"ingredientId": self.ingredients[line], "amount": 400} for line in lines],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": False,
            "specialTags": [],
            "mainProteinIngredientId": None,
            "emoji": None,
            "isSide": is_side,
            "sides": list(sides),
        }

    def main(self, name: str, *lines: str, sides: tuple[dict, ...] = ()) -> dict:
        return self.send("POST", "recipes", self.recipe_body(name, *lines, sides=sides), 201)

    def side(self, name: str, *lines: str) -> dict:
        return self.send("POST", "recipes", self.recipe_body(name, *lines, is_side=True), 201)

    def plain(self, name: str, **fields) -> dict:
        return {"kind": "ingredient", "ingredientId": self.ingredients[name], **fields}

    def unused_recipes(self) -> list[str]:
        """The names of the unused recipes, after checking that every recipe says it, in the list and on its own."""
        listed = self.send("GET", "recipes")
        for recipe in listed:
            assert isinstance(recipe["unused"], bool)
            assert self.send("GET", f"recipes/{recipe['id']}") == recipe
        return [recipe["name"] for recipe in listed if recipe["unused"]]

    def unused(self) -> dict[str, dict | None]:
        """`unused` per ingredient name, after checking that the freezer says the same."""
        listed = {ingredient["name"]: ingredient["unused"] for ingredient in self.send("GET", "ingredients")}
        groups = {group["ingredientId"]: group["unused"] for group in self.send("GET", "freezer-packs")}
        assert groups == {ingredient_id: listed[name] for name, ingredient_id in self.ingredients.items()}
        return listed


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def kitchen(client, local_jwt_secret) -> Kitchen:
    return Kitchen(client, local_jwt_secret)


def _as_side(recipe: dict, *, always: bool = False) -> dict:
    return {"kind": "recipe", "recipeId": recipe["id"], "always": always, "servings": None}


def _only_in(*sides: dict) -> dict:
    return {"sides": [{"recipeId": side["id"], "name": side["name"]} for side in sides]}


def test_every_way_an_ingredient_is_used_or_not(kitchen):
    for name in ("Korv", "Broccoli", "Ris", "Bröd", "Potatis", "Morot", "Vitkål", "Lax"):
        assert kitchen.ingredient(name)["unused"] == IN_NO_RECIPE
    always, varied = kitchen.side("Mos", "Potatis"), kitchen.side("Rårivna morötter", "Morot")
    # Saved by nobody's main yet, so the answers to create say so.
    assert (always["unused"], varied["unused"]) == (True, True)
    coleslaw = kitchen.side("Coleslaw", "Vitkål", "Korv")
    main = kitchen.main(
        "Korv med mos",
        "Korv",
        sides=(
            _as_side(always, always=True),
            _as_side(varied),
            kitchen.plain("Broccoli", always=True, amount=400),
            kitchen.plain("Ris", always=False, amount=300),
            kitchen.plain("Bröd", always=False, amount=100),
        ),
    )
    # Stored without an amount, as sides from before they had one can be. No save can leave it out any more.
    _query(
        "UPDATE recipe_sides SET amount = NULL WHERE recipe_id = $1 AND ingredient_id = $2",
        uuid.UUID(main["id"]),
        uuid.UUID(kitchen.ingredients["Bröd"]),
    )

    assert main["unused"] is False
    assert kitchen.unused_recipes() == ["Coleslaw"]
    assert kitchen.unused() == {
        "Korv": None,  # in a main's lines, and in an unused side too
        "Broccoli": None,
        "Ris": None,
        "Bröd": None,
        "Potatis": None,
        "Morot": None,
        "Vitkål": _only_in(coleslaw),
        "Lax": IN_NO_RECIPE,
    }


def test_the_unused_sides_are_named_in_swedish_order(kitchen):
    kitchen.ingredient("Vitlök")
    created = {name: kitchen.side(name, "Vitlök") for name in ("Örtsås", "Aioli", "Ärtpuré", "Zucchinisallad", "Åsås")}

    assert kitchen.unused()["Vitlök"] == _only_in(
        *(created[name] for name in ("Aioli", "Zucchinisallad", "Åsås", "Ärtpuré", "Örtsås"))
    )


def test_the_fields_follow_the_recipes(kitchen):
    kitchen.ingredient("Korv")
    kitchen.ingredient("Vitkål")
    coleslaw = kitchen.side("Coleslaw", "Vitkål")
    unused = _only_in(coleslaw)
    assert (kitchen.unused_recipes(), kitchen.unused()) == (["Coleslaw"], {"Korv": IN_NO_RECIPE, "Vitkål": unused})

    # A main is added with the side.
    main = kitchen.main("Korv med coleslaw", "Korv", sides=(_as_side(coleslaw),))
    assert (kitchen.unused_recipes(), kitchen.unused()) == ([], {"Korv": None, "Vitkål": None})
    # The answer to saving a side that a main has.
    renamed = kitchen.recipe_body("Kålsallad", "Vitkål", is_side=True)
    assert kitchen.send("PUT", f"recipes/{coleslaw['id']}", renamed)["unused"] is False

    # The main loses the side.
    kitchen.send("PUT", f"recipes/{main['id']}", kitchen.recipe_body("Korv", "Korv"))
    unused = {"sides": [{"recipeId": coleslaw["id"], "name": "Kålsallad"}]}
    assert (kitchen.unused_recipes(), kitchen.unused()) == (["Kålsallad"], {"Korv": None, "Vitkål": unused})

    # The side loses the ingredient, and gets it back.
    saved = kitchen.send("PUT", f"recipes/{coleslaw['id']}", kitchen.recipe_body("Kålsallad", "Korv", is_side=True))
    assert saved["unused"] is True
    assert kitchen.unused() == {"Korv": None, "Vitkål": IN_NO_RECIPE}
    kitchen.send("PUT", f"recipes/{coleslaw['id']}", renamed)
    assert kitchen.unused() == {"Korv": None, "Vitkål": unused}

    # The side becomes a main, and a side again.
    saved = kitchen.send("PUT", f"recipes/{coleslaw['id']}", kitchen.recipe_body("Kålsallad", "Vitkål"))
    assert saved["unused"] is False
    assert (kitchen.unused_recipes(), kitchen.unused()) == ([], {"Korv": None, "Vitkål": None})
    kitchen.send("PUT", f"recipes/{coleslaw['id']}", renamed)
    assert (kitchen.unused_recipes(), kitchen.unused()) == (["Kålsallad"], {"Korv": None, "Vitkål": unused})

    # Recipes are deleted.
    kitchen.send("DELETE", f"recipes/{coleslaw['id']}", status=204)
    assert (kitchen.unused_recipes(), kitchen.unused()) == ([], {"Korv": None, "Vitkål": IN_NO_RECIPE})
    kitchen.send("DELETE", f"recipes/{main['id']}", status=204)
    assert kitchen.unused() == {"Korv": IN_NO_RECIPE, "Vitkål": IN_NO_RECIPE}


def test_a_side_whose_only_main_is_deleted_or_becomes_a_side_is_unused(kitchen):
    kitchen.ingredient("Korv")
    kitchen.ingredient("Potatis")
    mash = kitchen.side("Mos", "Potatis")
    main = kitchen.main("Korv med mos", "Korv", sides=(_as_side(mash, always=True),))
    assert kitchen.unused_recipes() == []

    saved = kitchen.send("PUT", f"recipes/{main['id']}", kitchen.recipe_body("Korv med mos", "Korv", is_side=True))
    assert saved["unused"] is True
    assert kitchen.unused_recipes() == ["Korv med mos", "Mos"]
    assert kitchen.unused() == {"Korv": _only_in(main), "Potatis": _only_in(mash)}

    kitchen.send("DELETE", f"recipes/{main['id']}", status=204)
    assert kitchen.unused() == {"Korv": IN_NO_RECIPE, "Potatis": _only_in(mash)}


def test_the_answer_to_an_ingredients_update_has_it_and_a_sent_value_is_ignored(kitchen):
    kitchen.ingredient("Korv")
    kitchen.ingredient("Lax")
    path = f"ingredients/{kitchen.ingredients['Korv']}"
    body = {**kitchen.ingredient_body("Korv"), "thawDaysAhead": 2}

    assert kitchen.send("PUT", path, {**body, "unused": None})["unused"] == IN_NO_RECIPE
    main = kitchen.send("POST", "recipes", {**kitchen.recipe_body("Korv", "Korv"), "unused": True}, 201)
    assert main["unused"] is False
    assert kitchen.send("PUT", path, {**body, "unused": IN_NO_RECIPE})["unused"] is None
    side = {**kitchen.recipe_body("Laxsallad", "Lax", is_side=True), "unused": False}
    assert kitchen.send("POST", "recipes", side, 201)["unused"] is True


def test_another_households_recipes_never_count(client, local_jwt_secret, kitchen):
    kitchen.ingredient("Korv")
    kitchen.ingredient("Vitkål")
    coleslaw = kitchen.side("Coleslaw", "Vitkål")

    # The same names in a household whose main uses both.
    other = Kitchen(client, local_jwt_secret)
    other.ingredient("Korv")
    other.ingredient("Vitkål")
    other.main("Korv med coleslaw", "Korv", sides=(_as_side(other.side("Coleslaw", "Vitkål")),))

    assert (other.unused_recipes(), other.unused()) == ([], {"Korv": None, "Vitkål": None})
    assert kitchen.unused_recipes() == ["Coleslaw"]
    assert kitchen.unused() == {"Korv": IN_NO_RECIPE, "Vitkål": _only_in(coleslaw)}
