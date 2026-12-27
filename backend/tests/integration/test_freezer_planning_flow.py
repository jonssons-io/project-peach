"""
Freezer-aware planning end to end, against the database of the local compose stack (#68): the packs each dinner uses,
the empty-slot picker's coverage and its `unclaimed` filter, a re-roll that prefers coverage, the plan length
suggestion without the packs the active plan claims, and two members placing dinners at once. Every response is
checked against openapi/peach.yaml. Every test uses its own household.
"""

import asyncio
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import asyncpg
import httpx
import pytest

from tests.conftest import mint_local_token
from tests.integration.live_api_utils import base_url, request, stash_worker_held
from tests.integration.test_plans_flow import _active_plan, _put_settings, _query, _serve
from tests.integration.test_slot_picker_flow import _candidates_path, _dinner_path, _waiting_on_a_lock

CURRENT = "/api/v1/plans/current"
SUGGESTION = "/api/v1/plans/length-suggestion"


@pytest.fixture
def client():
    with httpx.Client(base_url=base_url(), timeout=30.0) as http_client:
        yield http_client


@pytest.fixture
def household(local_jwt_secret) -> tuple[str, dict[str, str]]:
    """A new household, and the auth header of a member."""
    org_id = f"org_it_{uuid.uuid4().hex}"
    return org_id, {"Authorization": f"Bearer {mint_local_token(local_jwt_secret, 'user_it_freezer', org_id)}"}


@pytest.fixture(scope="module")
def today() -> date:
    return _query("SELECT (now() AT TIME ZONE 'Europe/Stockholm')::date")[0][0]


class Freezer:
    """A household's ingredients, recipes and packs, made through the API. Fläskfilé is a protein thawed whole,
    tortillas and peas are taken loose, salt can't be frozen."""

    def __init__(self, client: httpx.Client, headers: dict[str, str]) -> None:
        self.client, self.headers = client, headers
        self.ingredients: dict[str, str] = {}
        self.recipes: dict[str, str] = {}
        self.packs: dict[str, str] = {}
        self.category = self._post("/api/v1/store-categories", {"name": "Frys"})["id"]
        family = self._post("/api/v1/protein-families", {"name": "Fläsk", "emoji": "🐷"})["id"]
        self._ingredient("Fläskfilé", mode="wholePack", family=family)
        self._ingredient("Tortilla", mode="loose", unit="pieces")
        self._ingredient("Ärtor", mode="loose")
        self._ingredient("Salt")
        _put_settings(client, headers, proteinGapDays=0, proteinFamilyGapDays=0, recipeGapDays=0)

    def _post(self, path: str, body: dict) -> dict:
        resp = request(self.client, "POST", path, headers=self.headers, json=body)
        assert resp.status_code == 201, resp.text
        return resp.json()

    def _ingredient(self, name: str, *, mode: str | None = None, unit: str = "g", family: str | None = None) -> None:
        self.ingredients[name] = self._post(
            "/api/v1/ingredients",
            {
                "name": name,
                "storeCategoryId": self.category,
                "baseUnit": unit,
                "fresh": False,
                "canBeFrozen": mode is not None,
                "freezerMode": mode,
                "thawDaysAhead": None if mode is None else 1,
                "isProtein": family is not None,
                "proteinFamilyId": family,
            },
        )["id"]

    def recipe(
        self,
        name: str,
        lines: dict[str, int],
        *,
        servings: int = 4,
        side: str | None = None,
        is_side=False,
        freezable: bool = False,
    ):
        body = {
            "name": name,
            "servings": servings,
            "cookingMinutes": 30,
            "lines": [{"ingredientId": self.ingredients[i], "amount": a} for i, a in lines.items()],
            "instructions": None,
            "sourceUrl": None,
            "leftoverFriendly": False,
            "freezable": freezable,
            "specialTags": [],
            "mainProteinIngredientId": self.ingredients["Fläskfilé"] if "Fläskfilé" in lines else None,
            "emoji": None,
            "isSide": is_side,
            "sides": [] if side is None else [{"kind": "recipe", "recipeId": self.recipes[side], "always": False}],
        }
        self.recipes[name] = self._post("/api/v1/recipes", body)["id"]

    def pack(self, name: str, ingredient: str, size: int) -> str:
        self.packs[name] = self._post(
            "/api/v1/freezer-packs", {"ingredientId": self.ingredients[ingredient], "size": size}
        )["id"]
        return self.packs[name]


@pytest.fixture
def freezer(client, household) -> Freezer:
    """Mains: Filégryta, Filépanna and Zfilé (600 g Fläskfilé for 4), Tacos (8 tortillas for 4), Annan (salt only),
    and Filé med ärtor, whose side recipe Ärtor (200 g peas for 2) is also frozen."""
    _, headers = household
    freezer = Freezer(client, headers)
    freezer.recipe("Ärtsallad", {"Ärtor": 200}, servings=2, is_side=True)
    freezer.recipe("Filégryta", {"Fläskfilé": 600, "Salt": 5})
    freezer.recipe("Filépanna", {"Fläskfilé": 600})
    freezer.recipe("Zfilé", {"Fläskfilé": 600})
    freezer.recipe("Tacos", {"Tortilla": 8, "Salt": 5})
    freezer.recipe("Annan", {"Salt": 5})
    freezer.recipe("Filé med ärtor", {"Fläskfilé": 600}, side="Ärtsallad")
    return freezer


def _plan(org_id: str, freezer: Freezer, days: dict[date, str | None]) -> uuid.UUID:
    return _active_plan(org_id, {day: None if name is None else freezer.recipes[name] for day, name in days.items()})


def _days(client, headers) -> dict[str, dict]:
    resp = request(client, "GET", CURRENT, headers=headers)
    assert resp.status_code == 200, resp.text
    return {day["date"]: day for day in resp.json()["active"]["days"]}


def _packs(days: dict[str, dict], day: date) -> list[tuple[str, int, int]]:
    return [(pack["packId"], pack["size"], pack["amount"]) for pack in days[day.isoformat()]["dinner"]["packs"]]


# ───────── The packs each dinner uses ─────────


def test_each_dinner_lists_its_packs_and_a_pack_is_claimed_once_in_date_order(client, household, freezer, today):
    org_id, headers = household
    old, new = freezer.pack("old", "Fläskfilé", 600), freezer.pack("new", "Fläskfilé", 600)
    plan_id = _plan(
        org_id,
        freezer,
        {
            today - timedelta(days=1): "Filégryta",
            today: "Filégryta",
            today + timedelta(days=1): "Filépanna",
            today + timedelta(days=2): "Annan",
            today + timedelta(days=3): "Zfilé",
        },
    )

    days = _days(client, headers)

    assert plan_id
    # Yesterday claims nothing, and today and tomorrow take the older pack first.
    assert days[(today - timedelta(days=1)).isoformat()]["dinner"]["packs"] == []
    assert _packs(days, today) == [(old, 600, 600)]
    assert _packs(days, today + timedelta(days=1)) == [(new, 600, 600)]
    assert _packs(days, today + timedelta(days=2)) == []
    # Nothing is left for the fourth dinner.
    assert _packs(days, today + timedelta(days=3)) == []


def test_the_largest_need_is_assigned_first_so_a_day_with_more_servings_gets_the_large_pack(
    client, household, freezer, today
):
    org_id, headers = household
    small, large = freezer.pack("small", "Fläskfilé", 600), freezer.pack("large", "Fläskfilé", 1200)
    plan_id = _plan(org_id, freezer, {today: "Filégryta", today + timedelta(days=1): "Filépanna"})
    _query("UPDATE plan_days SET servings = 8 WHERE plan_id = $1 AND day = $2", plan_id, today + timedelta(days=1))

    days = _days(client, headers)

    assert _packs(days, today + timedelta(days=1)) == [(large, 1200, 1200)]
    assert _packs(days, today) == [(small, 600, 600)]


def test_a_loose_ingredient_takes_part_of_a_pack_and_a_side_recipe_claims_too(client, household, freezer, today):
    org_id, headers = household
    tortillas = freezer.pack("tortillas", "Tortilla", 8)
    peas = freezer.pack("peas", "Ärtor", 1000)
    plan_id = _plan(
        org_id,
        freezer,
        {today: "Tacos", today + timedelta(days=1): "Filé med ärtor", today + timedelta(days=2): "Tacos"},
    )
    # The dinner's side is the peas recipe, for 4 servings: 400 g of the 1 000 g pack.
    _serve(plan_id, today + timedelta(days=1), {"kind": "recipe", "recipeId": freezer.recipes["Ärtsallad"]})
    freezer.pack("filé", "Fläskfilé", 600)

    days = _days(client, headers)

    assert _packs(days, today) == [(tortillas, 8, 8)]
    # Tortillas are all gone for the second Tacos: it takes nothing.
    assert _packs(days, today + timedelta(days=2)) == []
    by_ingredient = {
        pack["ingredientId"]: pack for pack in days[(today + timedelta(days=1)).isoformat()]["dinner"]["packs"]
    }
    assert by_ingredient[freezer.ingredients["Ärtor"]]["packId"] == peas
    assert by_ingredient[freezer.ingredients["Ärtor"]]["amount"] == 400
    assert by_ingredient[freezer.ingredients["Ärtor"]]["size"] == 1000
    assert by_ingredient[freezer.ingredients["Fläskfilé"]]["amount"] == 600


def test_a_changed_pack_shows_at_once_and_a_deleted_one_is_left_out(client, household, freezer, today):
    org_id, headers = household
    pack_id = freezer.pack("only", "Fläskfilé", 600)
    # The plan claims the pack on read; the stash worker would take it out of the freezer.
    with stash_worker_held(org_id):
        _plan(org_id, freezer, {today: "Filégryta"})
        assert _packs(_days(client, headers), today) == [(pack_id, 600, 600)]

        resp = request(
            client,
            "PUT",
            f"/api/v1/freezer-packs/{pack_id}",
            headers=headers,
            json={"ingredientId": freezer.ingredients["Fläskfilé"], "size": 700},
        )
        assert resp.status_code == 200, resp.text
        assert _packs(_days(client, headers), today) == [(pack_id, 700, 700)]

        assert request(client, "DELETE", f"/api/v1/freezer-packs/{pack_id}", headers=headers).status_code == 204
        assert _packs(_days(client, headers), today) == []


# ───────── The picker ─────────


def _candidates(client, headers, plan_id, day: date, **params) -> list[dict]:
    resp = request(client, "GET", _candidates_path(plan_id, day), headers=headers, params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _by_name(freezer: Freezer, candidates: list[dict]) -> list[tuple[str, str]]:
    names = {recipe_id: name for name, recipe_id in freezer.recipes.items()}
    return [(names[c["recipeId"]], c["coverage"]) for c in candidates]


def test_the_picker_gives_coverage_and_packs_and_sorts_better_coverage_before_a_to_o(client, household, freezer, today):
    org_id, headers = household
    filet = freezer.pack("filet", "Fläskfilé", 600)
    tortillas = freezer.pack("tortillas", "Tortilla", 5)
    plan_id = _plan(org_id, freezer, {today: None})

    candidates = _candidates(client, headers, plan_id, today)

    # No rule is broken, so the order is coverage, then A–Ö: the Fläskfilé mains are full, Tacos only partial (5 of 8).
    assert (
        _by_name(freezer, candidates)
        == [
            ("Filé med ärtor", "full"),
            ("Filégryta", "full"),
            ("Filépanna", "full"),
            ("Zfilé", "full"),
            ("Tacos", "partial"),
            ("Annan", "none"),
            ("Ärtsallad", "none"),
        ][:6]
    )
    by_name = dict(zip((name for name, _ in _by_name(freezer, candidates)), candidates, strict=True))
    assert by_name["Zfilé"]["packs"] == [
        {
            "packId": filet,
            "ingredientId": freezer.ingredients["Fläskfilé"],
            "size": 600,
            "deducted": False,
            "amount": 600,
        }
    ]
    assert by_name["Tacos"]["packs"] == [
        {
            "packId": tortillas,
            "ingredientId": freezer.ingredients["Tortilla"],
            "size": 5,
            "deducted": False,
            "amount": 5,
        }
    ]
    assert by_name["Annan"]["packs"] == []


def test_the_stock_other_days_leave_is_what_the_picker_covers_and_the_days_own_dinner_gives_its_packs_back(
    client, household, freezer, today
):
    org_id, headers = household
    freezer.pack("filet", "Fläskfilé", 600)
    plan_id = _plan(org_id, freezer, {today: "Filégryta", today + timedelta(days=1): None})

    # Tomorrow: today's dinner has the only pack.
    tomorrow = _candidates(client, headers, plan_id, today + timedelta(days=1))
    assert dict(_by_name(freezer, tomorrow))["Zfilé"] == "none"
    # Today: its own dinner gives the pack back.
    own = _candidates(client, headers, plan_id, today)
    assert dict(_by_name(freezer, own))["Zfilé"] == "full"


def test_the_unclaimed_filter_keeps_recipes_whose_main_protein_has_a_pack_left(client, household, freezer, today):
    org_id, headers = household
    freezer.pack("filet", "Fläskfilé", 600)
    plan_id = _plan(org_id, freezer, {today: "Filégryta", today + timedelta(days=1): None})

    tomorrow = _candidates(client, headers, plan_id, today + timedelta(days=1), protein="unclaimed")
    assert tomorrow == []
    # Today the dinner gives its pack back, so every recipe with the protein as its main one is left, and only those.
    own = _candidates(client, headers, plan_id, today, protein="unclaimed")
    assert sorted(name for name, _ in _by_name(freezer, own)) == ["Filé med ärtor", "Filégryta", "Filépanna", "Zfilé"]


# ───────── Re-roll ─────────


def test_a_reroll_picks_among_the_recipes_the_freezer_covers_best(client, household, freezer, today):
    org_id, headers = household
    freezer.pack("tortillas", "Tortilla", 8)
    plan_id = _plan(org_id, freezer, {today: None})

    resp = request(client, "POST", f"/api/v1/plans/{plan_id}/days/{today.isoformat()}/reroll", headers=headers)

    assert resp.status_code == 200, resp.text
    dinner = resp.json()["days"][0]["dinner"]
    # Only Tacos is covered (fully); every other main passes the rules too, and none is covered.
    assert dinner["recipeName"] == "Tacos"
    assert [pack["amount"] for pack in dinner["packs"]] == [8]


# ───────── The plan length suggestion ─────────


def test_the_suggestion_leaves_out_the_packs_the_active_plan_claims(client, household, freezer, today):
    org_id, headers = household
    for _ in range(3):
        freezer.pack("filet", "Fläskfilé", 600)
    # A dinner of 4 servings needs 600 g, so 1 800 g covers 3 dinners.
    assert request(client, "GET", SUGGESTION, headers=headers).json() == {"days": 3, "freezerDinners": 3}

    _plan(org_id, freezer, {today: "Filégryta", today + timedelta(days=1): "Filépanna"})

    # The active plan's two dinners take two of the packs: 600 g are left.
    assert request(client, "GET", SUGGESTION, headers=headers).json() == {"days": 1, "freezerDinners": 1}


def test_a_day_before_today_claims_nothing_for_the_suggestion(client, household, freezer, today):
    org_id, headers = household
    freezer.pack("filet", "Fläskfilé", 600)
    _plan(org_id, freezer, {today - timedelta(days=1): "Filégryta", today: None})

    assert request(client, "GET", SUGGESTION, headers=headers).json() == {"days": 1, "freezerDinners": 1}


# ───────── The planner ─────────


def test_the_planner_prefers_recipes_the_freezer_covers_and_claims_for_the_days_after(
    client, household, freezer, today
):
    _, headers = household
    freezer.pack("filet", "Fläskfilé", 600)
    freezer.pack("tortillas", "Tortilla", 8)
    # Only the days' own recipe gap is off, so every main can be picked on every day.
    for _ in range(5):
        resp = request(
            client,
            "POST",
            "/api/v1/plans",
            headers=headers,
            json={"firstDay": today.isoformat(), "lastDay": (today + timedelta(days=1)).isoformat()},
        )
        assert resp.status_code == 201, resp.text
        days = resp.json()["days"]
        # Full coverage first: the first day takes a recipe covered by the freezer, and the second the other one,
        # since the first one's pack is claimed.
        names = [day["dinner"]["recipeName"] for day in days]
        assert names[0] in {"Filé med ärtor", "Filégryta", "Filépanna", "Zfilé", "Tacos"}
        assert names[1] in {"Filé med ärtor", "Filégryta", "Filépanna", "Zfilé", "Tacos"}
        assert ("Tacos" in names) and any(name != "Tacos" for name in names)
        assert all(len(day["dinner"]["packs"]) >= 1 for day in days)


# ───────── Two members at once ─────────


def _own_place(headers, plan_id, day: date, recipe_id: str) -> httpx.Response:
    with httpx.Client(base_url=base_url(), timeout=30.0) as own:
        return request(own, "PUT", _dinner_path(plan_id, day), headers=headers, json={"recipeId": recipe_id})


def test_two_members_placing_dinners_at_once_cannot_claim_one_pack_twice(client, household, freezer, today):
    """Both requests wait for the household's plans, held here as a plan change holds them. They then run one after
    the other, and each answer, and the plan afterwards, give the only pack to exactly one of the two days."""
    org_id, headers = household
    freezer.pack("filet", "Fläskfilé", 600)
    plan_id = _plan(org_id, freezer, {today: None, today + timedelta(days=1): None})
    first, second = today, today + timedelta(days=1)

    async def run() -> list[httpx.Response]:
        connection = await asyncpg.connect(os.environ["LIVE_DATABASE_URL"])
        try:
            transaction = connection.transaction()
            await transaction.start()
            await connection.execute("SELECT 1 FROM households WHERE id = $1 FOR NO KEY UPDATE", org_id)
            with ThreadPoolExecutor(max_workers=2) as pool:
                pending = [
                    asyncio.wrap_future(pool.submit(_own_place, headers, plan_id, day, freezer.recipes["Zfilé"]))
                    for day in (first, second)
                ]
                await _waiting_on_a_lock(connection, count=2)
                assert not any(request.done() for request in pending)
                await transaction.rollback()
                return list(await asyncio.gather(*pending))
        finally:
            await connection.close()

    responses = asyncio.run(run())

    assert [resp.status_code for resp in responses] == [200, 200], [resp.text for resp in responses]
    days = _days(client, headers)
    # The day placed first holds the pack (deducted, #20), whichever date it has: the other day finds none.
    claimed = [day for day in (first, second) if days[day.isoformat()]["dinner"]["packs"]]
    assert len(claimed) == 1
    assert _packs(days, claimed[0]) == [(freezer.packs["filet"], 600, 600)]
    assert days[claimed[0].isoformat()]["dinner"]["packs"][0]["deducted"] is True
    other = second if claimed[0] == first else first
    assert days[other.isoformat()]["dinner"]["packs"] == []


def _draft_of_one_day(client, headers, day: date, recipe_id: str, **body) -> dict:
    """A draft for one day that overlaps the active plan, with this dinner placed on it."""
    resp = request(
        client,
        "POST",
        "/api/v1/plans",
        headers=headers,
        json={"firstDay": day.isoformat(), "lastDay": day.isoformat()} | body,
    )
    assert resp.status_code == 201, resp.text
    placed = request(
        client,
        "PUT",
        f"/api/v1/plans/{resp.json()['id']}/days/{day.isoformat()}/dinner",
        headers=headers,
        json={"recipeId": recipe_id},
    )
    assert placed.status_code == 200, placed.text
    return placed.json()


@pytest.mark.parametrize("keep", [True, False])
def test_a_draft_over_the_active_plan_takes_the_packs_of_the_days_it_replaces(client, household, freezer, today, keep):
    """#84: the draft's day claims, the active day it replaces doesn't, and the active days after it keep claiming only
    when the draft keeps later dinners."""
    org_id, headers = household
    for name in ("a", "b", "c"):
        freezer.pack(name, "Fläskfilé", 600)
    _plan(
        org_id,
        freezer,
        {today: "Filégryta", today + timedelta(days=1): "Filépanna", today + timedelta(days=2): "Zfilé"},
    )
    draft = _draft_of_one_day(
        client, headers, today + timedelta(days=1), freezer.recipes["Filé med ärtor"], keepLaterDinners=keep
    )

    current = request(client, "GET", CURRENT, headers=headers).json()
    active = {day["date"]: day for day in current["active"]["days"]}

    assert len(draft["days"][0]["dinner"]["packs"]) == 1
    assert len(active[today.isoformat()]["dinner"]["packs"]) == 1
    assert active[(today + timedelta(days=1)).isoformat()]["dinner"]["packs"] == []
    assert len(active[(today + timedelta(days=2)).isoformat()]["dinner"]["packs"]) == (1 if keep else 0)
