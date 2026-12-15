"""What was bought and is left over after a change (#80), as pure functions."""

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid4, uuid5

from app.repositories.protocols import StoredShoppingItem
from app.services.shopping_leftovers import Standing, plan_carry, surplus, unused_bought, unused_ingredients

TODAY = date(2026, 12, 15)
BIG, WEEK2, WEEK3 = uuid4(), uuid4(), uuid4()
DAYS = {BIG: TODAY, WEEK2: TODAY + timedelta(days=7), WEEK3: TODAY + timedelta(days=14)}
SPINACH, PASTA = UUID(int=1), UUID(int=2)
NAMES = {SPINACH: "Spenat", PASTA: "Pasta"}
RECIPE_A, RECIPE_B = UUID(int=10), UUID(int=11)


def row(list_id, ingredient, *, planned=0, adjust=0, settled=0, bought=0, previously=False, origin="recipe"):
    return StoredShoppingItem(
        id=uuid5(list_id, f"{ingredient}{previously}{origin}"),  # the same row before and after a change
        list_id=list_id,
        ingredient_id=ingredient,
        name=NAMES.get(ingredient, "x"),
        unit="g",
        store_category_id=None,
        planned=Decimal(planned),
        adjust=Decimal(adjust),
        settled=Decimal(settled),
        status="toBuy",
        at_home_amount=None,
        origin=origin,
        bought=Decimal(bought),
        previously_bought=previously,
    )


def dinner(day, recipe, *ingredients):
    return (day, recipe, frozenset(ingredients))


def standing(rows, *dinners, lists=None):
    return Standing(tuple(dinners), DAYS if lists is None else lists, tuple(rows))


def test_only_what_was_bought_counts_and_what_is_found_at_home_is_kept_apart():
    bought = row(BIG, SPINACH, planned=500, settled=500, bought=500)
    home = row(WEEK2, SPINACH, planned=500, settled=500, bought=0)
    assert surplus([bought, home], {(BIG, SPINACH): Decimal(0), (WEEK2, SPINACH): Decimal(0)}) == {
        (BIG, SPINACH): Decimal(500)
    }


def test_a_smaller_need_comes_off_what_is_still_to_buy_first_and_only_the_rest_is_surplus():
    bought = row(BIG, PASTA, planned=1000, settled=600, bought=600)  # 400 still to buy
    assert surplus([bought], {(BIG, PASTA): Decimal(700)}) == {}
    assert surplus([bought], {(BIG, PASTA): Decimal(400)}) == {(BIG, PASTA): Decimal(200)}
    assert surplus([bought], {(BIG, PASTA): Decimal(0)}) == {(BIG, PASTA): Decimal(600)}


def test_a_need_that_arrives_late_leaves_nothing_over():
    bought = row(BIG, PASTA, planned=1000, settled=1000, bought=1000)
    assert surplus([bought], {(BIG, PASTA): Decimal(1500)}) == {}


def test_a_row_with_an_unknown_split_from_before_the_migration_counts_as_nothing_bought():
    assert surplus([row(BIG, SPINACH, planned=500, settled=500, bought=0)], {}) == {}


def test_a_free_text_item_a_plain_side_and_a_carried_row_are_never_surplus():
    rows = [
        row(BIG, None, settled=5, bought=5, origin="extra"),
        row(BIG, SPINACH, settled=1, bought=1, origin="side"),
        row(WEEK2, SPINACH, settled=5, bought=5, previously=True),
    ]
    assert surplus(rows, {}) == {}


def test_fresh_goods_go_onto_the_later_list_that_needs_them_and_never_more_than_it_needs():
    source = row(BIG, SPINACH, planned=300, settled=300, bought=300)
    target = row(WEEK2, SPINACH, planned=200)
    planned = {(WEEK2, SPINACH): Decimal(200)}
    assert plan_carry([source, target], DAYS, planned, {SPINACH}, TODAY) == {(WEEK2, SPINACH): Decimal(200)}
    smaller = {(WEEK2, SPINACH): Decimal(120)}
    assert plan_carry([source, target], DAYS, smaller, {SPINACH}, TODAY) == {(WEEK2, SPINACH): Decimal(120)}


def test_the_surplus_runs_on_through_later_lists_in_date_order():
    source = row(BIG, SPINACH, planned=300, settled=300, bought=300)
    planned = {(WEEK2, SPINACH): Decimal(100), (WEEK3, SPINACH): Decimal(400)}
    assert plan_carry([source], DAYS, planned, {SPINACH}, TODAY) == {
        (WEEK2, SPINACH): Decimal(100),
        (WEEK3, SPINACH): Decimal(200),
    }


def test_dry_and_frozen_goods_are_never_carried_and_nothing_goes_to_an_earlier_list_or_one_that_has_passed():
    source = row(WEEK2, PASTA, planned=300, settled=300, bought=300)
    assert plan_carry([source], DAYS, {(WEEK3, PASTA): Decimal(300)}, {SPINACH}, TODAY) == {}
    fresh = row(WEEK2, SPINACH, planned=300, settled=300, bought=300)
    assert plan_carry([fresh], DAYS, {(BIG, SPINACH): Decimal(300)}, {SPINACH}, TODAY) == {}
    past = {BIG: TODAY - timedelta(days=9), WEEK2: TODAY - timedelta(days=2)}
    old = row(BIG, SPINACH, planned=300, settled=300, bought=300)
    assert plan_carry([old], past, {(WEEK2, SPINACH): Decimal(300)}, {SPINACH}, TODAY) == {}


def test_what_a_later_list_already_bought_or_holds_is_not_carried_again():
    source = row(BIG, SPINACH, planned=300, settled=300, bought=300)
    target = row(WEEK2, SPINACH, planned=200, settled=200, bought=200)
    assert plan_carry([source, target], DAYS, {(WEEK2, SPINACH): Decimal(200)}, {SPINACH}, TODAY) == {}


def test_carrying_twice_gives_the_same_answer():
    source = row(BIG, SPINACH, planned=300, settled=300, bought=300)
    rows = [source, row(WEEK2, SPINACH, planned=200)]
    planned = {(WEEK2, SPINACH): Decimal(200)}
    once = plan_carry(rows, DAYS, planned, {SPINACH}, TODAY)
    assert plan_carry(rows, DAYS, planned, {SPINACH}, TODAY) == once


def test_a_dropped_dinner_lists_everything_bought_for_it_dry_goods_too():
    before = standing(
        [
            row(BIG, SPINACH, planned=300, settled=300, bought=300),
            row(BIG, PASTA, planned=500, settled=500, bought=500),
        ],
        dinner(TODAY + timedelta(days=2), RECIPE_A, SPINACH, PASTA),
    )
    after = standing(
        [row(BIG, SPINACH, planned=0, settled=300, bought=300), row(BIG, PASTA, planned=0, settled=500, bought=500)]
    )
    found = unused_bought(before, after)
    assert found is not None
    assert found["droppedDinners"] == [{"date": TODAY + timedelta(days=2), "recipeId": RECIPE_A}]
    assert {item["name"]: item["amount"] for item in found["items"]} == {"Pasta": 500.0, "Spenat": 300.0}
    assert found["movedDinners"] == [] and found["mayGoStale"] == []


def test_only_what_this_change_left_over_counts_not_what_an_earlier_one_did():
    earlier = row(BIG, PASTA, planned=0, settled=500, bought=500)  # already unused before this change
    before = standing(
        [earlier, row(BIG, SPINACH, planned=300, settled=300, bought=300)], dinner(TODAY, RECIPE_A, SPINACH)
    )
    after = standing([earlier, row(BIG, SPINACH, planned=0, settled=300, bought=300)])
    found = unused_bought(before, after)
    assert found is not None and [item["name"] for item in found["items"]] == ["Spenat"]


def test_a_dropped_dinner_whose_fresh_goods_a_later_dinner_needs_reports_them_as_may_go_stale_not_unused():
    before = standing(
        [row(BIG, SPINACH, planned=300, settled=300, bought=300), row(WEEK2, SPINACH, planned=200)],
        dinner(TODAY + timedelta(days=1), RECIPE_A, SPINACH),
        dinner(TODAY + timedelta(days=8), RECIPE_B, SPINACH),
    )
    after = standing(
        [
            row(BIG, SPINACH, planned=0, settled=300, bought=300),
            row(WEEK2, SPINACH, planned=0),
            row(WEEK2, SPINACH, planned=200, previously=True),
        ],
        dinner(TODAY + timedelta(days=8), RECIPE_B, SPINACH),
    )
    found = unused_bought(before, after)
    assert found is not None
    assert [item["name"] for item in found["mayGoStale"]] == ["Spenat"]
    assert found["mayGoStale"][0]["amount"] == 200.0
    # The rest of the 300 g that the later dinner doesn't take is unused, but the dinner that was dropped used it.
    assert [(item["name"], item["amount"]) for item in found["items"]] == [("Spenat", 100.0)]
    assert found["droppedDinners"] == [{"date": TODAY + timedelta(days=1), "recipeId": RECIPE_A}]


def test_a_moved_dinner_is_not_dropped_and_lists_only_fresh_goods_that_may_go_stale():
    day_a, day_b = TODAY + timedelta(days=1), TODAY + timedelta(days=9)
    before = standing(
        [
            row(BIG, SPINACH, planned=300, settled=300, bought=300),
            row(BIG, PASTA, planned=500, settled=500, bought=500),
        ],
        dinner(day_a, RECIPE_A, SPINACH, PASTA),
    )
    after = standing(
        [
            row(BIG, SPINACH, planned=0, settled=300, bought=300),
            row(BIG, PASTA, planned=500, settled=500, bought=500),  # dry goods are bought for the whole plan
            row(WEEK2, SPINACH, planned=300, previously=True),
        ],
        dinner(day_b, RECIPE_A, SPINACH, PASTA),
    )
    found = unused_bought(before, after)
    assert found is not None
    assert found["droppedDinners"] == [] and found["items"] == []
    assert found["movedDinners"] == [{"recipeId": RECIPE_A, "from": day_a, "to": day_b}]
    assert [item["name"] for item in found["mayGoStale"]] == ["Spenat"]


def test_two_dinners_that_swap_days_are_both_moved_and_nothing_changes_for_dry_goods():
    a, b = TODAY + timedelta(days=1), TODAY + timedelta(days=2)
    before = standing([row(BIG, PASTA, planned=500, settled=500, bought=500)], dinner(a, RECIPE_A), dinner(b, RECIPE_B))
    after = standing([row(BIG, PASTA, planned=500, settled=500, bought=500)], dinner(a, RECIPE_B), dinner(b, RECIPE_A))
    assert unused_bought(before, after) is None


def test_a_change_with_no_bought_goods_left_over_answers_none_never_an_empty_object():
    before = standing([row(BIG, SPINACH, planned=300)], dinner(TODAY, RECIPE_A, SPINACH))
    after = standing([], dinner(TODAY, RECIPE_B, SPINACH))
    assert unused_bought(before, after) is None
    assert unused_bought(before, before) is None


def test_a_dropped_dinner_that_leaves_nothing_bought_does_not_warn():
    before = standing([row(BIG, SPINACH, planned=300, settled=300, bought=0)], dinner(TODAY, RECIPE_A, SPINACH))
    after = standing([row(BIG, SPINACH, planned=0, settled=300, bought=0)])
    assert unused_bought(before, after) is None


def test_clearing_the_plan_leaves_everything_bought_unused_because_its_lists_are_gone():
    first = row(BIG, SPINACH, planned=300, settled=300, bought=300)
    before = standing([first], dinner(TODAY, RECIPE_A, SPINACH))
    after = Standing((), {}, ())
    found = unused_bought(before, after)
    assert found is not None and [(item["name"], item["amount"]) for item in found["items"]] == [("Spenat", 300.0)]


def test_a_late_need_after_shopping_reopens_the_list_and_warns_of_nothing():
    before = standing([row(BIG, PASTA, planned=500, settled=500, bought=500)], dinner(TODAY, RECIPE_A, PASTA))
    after = standing(
        [row(BIG, PASTA, planned=900, settled=500, bought=500)],
        dinner(TODAY, RECIPE_A, PASTA),
        dinner(TODAY + timedelta(days=1), RECIPE_B, PASTA),
    )
    assert unused_bought(before, after) is None


def test_the_ingredients_that_were_bought_and_nothing_needs_are_what_a_reroll_prefers():
    rows = [
        row(BIG, SPINACH, planned=0, settled=300, bought=300),
        row(BIG, PASTA, planned=500, settled=500, bought=500),
    ]
    assert unused_ingredients(standing(rows)) == {SPINACH}
    carried = [*rows, row(WEEK2, SPINACH, planned=300, previously=True)]
    assert unused_ingredients(standing(carried)) == frozenset()
