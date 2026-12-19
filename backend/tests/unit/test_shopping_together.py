"""Shopping together (#167): who is still shopping a list, and finish with a body. The service on an in-memory
repository, counting the writes and what the live channel is told."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from uuid import UUID, uuid4

from app.clerk import ClerkError
from app.generated.models import ShoppingFinishInput, ShoppingItemStatus
from app.repositories.protocols import StoredShoppingItem, StoredShoppingList
from app.services.household import Household
from app.services.member_names import MemberNames
from app.services.shopping import ShoppingService
from tests.clerk_helpers import FakeClerk
from tests.unit.test_shopping import FIRST, FakeRepo, Listener

ORG = "org_together"
ANNA = Household(id=ORG, user_id="user_anna")
BO = Household(id=ORG, user_id="user_bo")
LIST = UUID(int=1)
BASKET = ShoppingItemStatus.IN_BASKET
TO_BUY = ShoppingItemStatus.TO_BUY


class _Lists(list):
    """FakeRepo keeps its lists in an attribute named like the repository's `lists` method: this is both."""

    async def __call__(self, household_id, list_ids=None):
        return [s for s in self if list_ids is None or s.id in list_ids]


def _setup(*names: str):
    repo, listener, clerk = FakeRepo(), Listener(), FakeClerk()
    repo.lists = _Lists()
    clerk.members |= {(ORG, "user_anna"), (ORG, "user_bo")}
    clerk.first_names |= {"user_anna": "Anna", "user_bo": "Bo"}
    repo.lists.append(StoredShoppingList(LIST, None, "big", FIRST, FIRST, FIRST))
    for number, name in enumerate(names, start=10):
        repo.rows.append(
            StoredShoppingItem(
                UUID(int=number),
                LIST,
                None,
                name,
                "g",
                None,
                Decimal(100),
                Decimal(0),
                Decimal(0),
                "toBuy",
                None,
                "extra",
            )
        )
    service = ShoppingService(repo, listener, MemberNames(clerk))
    return service, repo, listener, clerk


def _id(repo: FakeRepo, name: str) -> UUID:
    return next(r.id for r in repo.rows if r.name == name)


def _tick(service, who, repo, name, status=BASKET):
    return asyncio.run(service.set_status(who, LIST, _id(repo, name), status))


def _finish(service, who, in_basket=(), everyone=False, body=True):
    payload = (
        ShoppingFinishInput.model_validate({"inBasket": list(in_basket), "forEveryone": everyone}) if body else None
    )
    return asyncio.run(service.finish(who, LIST, payload))


def _still(shopping_list) -> list[tuple[str, str]]:
    return [(s.member_id, s.name) for s in shopping_list.still_shopping]


def _list(service, who=ANNA):
    return asyncio.run(service.list(who))[0]


def test_setting_a_status_makes_the_caller_a_shopper_with_their_first_name_in_the_order_they_started():
    service, repo, listener, _ = _setup("Mjölk", "Ost")
    _tick(service, ANNA, repo, "Mjölk")
    _tick(service, BO, repo, "Ost")
    assert _still(_list(service)) == [("user_anna", "Anna"), ("user_bo", "Bo")]
    assert listener.heard == 2


def test_a_replayed_status_changes_nothing_and_tells_nobody_and_asks_clerk_once():
    service, repo, listener, clerk = _setup("Mjölk")
    _tick(service, ANNA, repo, "Mjölk")
    writes, heard = repo.writes, listener.heard
    _tick(service, ANNA, repo, "Mjölk")
    assert (repo.writes, listener.heard) == (writes, heard)
    assert clerk.first_name_calls == 1


def test_a_clerk_failure_does_not_fail_the_tick_and_leaves_the_name_empty():
    service, repo, _, clerk = _setup("Mjölk")
    clerk.down = True
    item = _tick(service, ANNA, repo, "Mjölk")
    assert item.status == BASKET
    assert _still(_list(service)) == [("user_anna", "")]


def test_finish_for_one_of_two_shoppers_keeps_the_basket_and_leaves_the_other_still_shopping():
    service, repo, listener, _ = _setup("Mjölk", "Ost")
    _tick(service, ANNA, repo, "Mjölk")
    _tick(service, BO, repo, "Ost")
    heard = listener.heard
    result = _finish(service, ANNA, [_id(repo, "Mjölk")])
    assert _still(result) == [("user_bo", "Bo")]
    assert [i.name for i in result.items] == ["Mjölk", "Ost"]  # nothing bought
    assert {r.name: (r.status, r.settled, r.bought) for r in repo.rows} == {
        "Mjölk": ("inBasket", 0, 0),
        "Ost": ("inBasket", 0, 0),
    }
    assert listener.heard == heard + 1


def test_the_last_shopper_to_finish_settles_the_whole_shared_basket_and_it_is_recorded_once():
    service, repo, listener, _ = _setup("Mjölk", "Ost", "Bröd")
    _tick(service, ANNA, repo, "Mjölk")
    _tick(service, BO, repo, "Ost")
    _tick(service, BO, repo, "Bröd", ShoppingItemStatus.NEXT_TIME)
    _finish(service, ANNA)
    result = _finish(service, BO)
    assert _still(result) == [] and repo.shopper_rows == []
    assert {r.name: (r.status, r.settled, r.bought) for r in repo.rows} == {
        "Mjölk": ("toBuy", 100, 100),
        "Ost": ("toBuy", 100, 100),
        "Bröd": ("toBuy", 0, 0),
    }
    assert [i.name for i in result.items] == ["Bröd"]
    # A replay of the finish adds nothing, writes nothing and tells nobody.
    writes, heard = repo.writes, listener.heard
    _finish(service, BO)
    _finish(service, BO, [_id(repo, "Mjölk")])
    assert (repo.writes, listener.heard) == (writes, heard)
    assert {r.name: r.bought for r in repo.rows}["Mjölk"] == 100


def test_for_everyone_settles_while_others_are_still_shopping_and_empties_stillshopping():
    service, repo, _, _ = _setup("Mjölk", "Ost")
    _tick(service, ANNA, repo, "Mjölk")
    _tick(service, BO, repo, "Ost")
    result = _finish(service, ANNA, everyone=True)
    assert _still(result) == [] and repo.shopper_rows == []
    assert all(r.settled == 100 for r in repo.rows)


def test_no_body_is_what_finish_did_before_settle_now():
    service, repo, _, _ = _setup("Mjölk")
    _tick(service, ANNA, repo, "Mjölk")
    result = _finish(service, BO, body=False)
    assert _still(result) == [] and result.items == [] and result.finished is True


def test_a_tick_after_being_done_makes_the_caller_a_shopper_again_and_a_late_tick_after_settling_is_404():
    service, repo, listener, _ = _setup("Mjölk", "Ost")
    _tick(service, ANNA, repo, "Mjölk")
    _tick(service, BO, repo, "Ost")
    _finish(service, ANNA)
    assert _still(_list(service)) == [("user_bo", "Bo")]
    heard = listener.heard
    _tick(service, ANNA, repo, "Mjölk", BASKET)  # basket work again
    assert _still(_list(service)) == [("user_anna", "Anna"), ("user_bo", "Bo")]  # she keeps her place
    assert listener.heard > heard
    _finish(service, ANNA, everyone=True)
    try:
        _tick(service, ANNA, repo, "Ost")
    except Exception as exc:  # the row was bought and is hidden
        assert getattr(exc, "status_code", None) == 404
    else:
        raise AssertionError("expected 404")


def test_unknown_hidden_and_repeated_ids_in_the_body_are_ignored():
    service, repo, _, _ = _setup("Mjölk", "Ost")
    _tick(service, ANNA, repo, "Mjölk")
    _tick(service, BO, repo, "Ost")
    _finish(service, ANNA, everyone=True)  # both bought, hidden
    writes = repo.writes
    result = _finish(service, ANNA, [_id(repo, "Mjölk"), _id(repo, "Mjölk"), uuid4()])
    assert repo.writes == writes
    assert result.items == []


def test_the_body_adds_to_the_basket_but_never_takes_an_item_out():
    service, repo, _, _ = _setup("Mjölk", "Ost")
    _tick(service, BO, repo, "Ost")
    result = _finish(service, ANNA, [_id(repo, "Mjölk")])  # Bo is still shopping, so nothing is bought
    assert {r.name: r.status for r in repo.rows} == {"Mjölk": "inBasket", "Ost": "inBasket"}
    assert _still(result) == [("user_bo", "Bo")]


def test_a_finish_by_a_non_shopper_while_others_shop_changes_only_the_basket():
    service, repo, listener, _ = _setup("Mjölk", "Ost")
    _tick(service, BO, repo, "Ost")
    heard = listener.heard
    _finish(service, ANNA)  # no tick, no ids: nothing changed
    assert listener.heard == heard and repo.shopper_rows[0].member_id == "user_bo"


def test_the_member_name_is_remembered_and_a_missing_one_is_asked_again_only_after_a_minute():
    clerk, now = FakeClerk(), [0.0]
    clerk.members.add((ORG, "user_cy"))
    names = MemberNames(clerk, clock=lambda: now[0])

    async def ask() -> str:
        return await names.first_name(ORG, "user_cy")

    assert asyncio.run(ask()) == "" and asyncio.run(ask()) == "" and clerk.first_name_calls == 1
    now[0] = 61
    clerk.first_names["user_cy"] = "Cy"
    assert asyncio.run(ask()) == "Cy" and asyncio.run(ask()) == "Cy" and clerk.first_name_calls == 2
    now[0] = 61 + 3601
    assert asyncio.run(ask()) == "Cy" and clerk.first_name_calls == 3
    clerk.down = True
    now[0] += 4000
    assert asyncio.run(ask()) == ""  # a Clerk failure is an empty name, never an error
    assert issubclass(ClerkError, Exception)


def test_inventory_work_never_makes_a_shopper_and_does_not_end_being_one():
    service, repo, listener, clerk = _setup("Mjölk", "Ost")
    _tick(service, ANNA, repo, "Mjölk", ShoppingItemStatus.HAVE_AT_HOME)
    _tick(service, ANNA, repo, "Ost", ShoppingItemStatus.HAVE_AT_HOME)
    _tick(service, ANNA, repo, "Ost", TO_BUY)
    assert _still(_list(service)) == [] and repo.shopper_rows == [] and clerk.first_name_calls == 0
    heard = listener.heard
    _tick(service, ANNA, repo, "Mjölk", BASKET)  # basket work: a shopper
    assert _still(_list(service)) == [("user_anna", "Anna")]
    _tick(service, ANNA, repo, "Mjölk", ShoppingItemStatus.HAVE_AT_HOME)  # she stays one
    assert _still(_list(service)) == [("user_anna", "Anna")] and listener.heard == heard + 2
    _tick(service, BO, repo, "Ost", BASKET)
    _finish(service, ANNA)
    _tick(service, ANNA, repo, "Ost", TO_BUY)  # inventory work does not bring a done shopper back
    assert _still(_list(service)) == [("user_bo", "Bo")]
    _tick(service, ANNA, repo, "Ost", ShoppingItemStatus.NEXT_TIME)  # next time is shopping
    assert _still(_list(service)) == [("user_anna", "Anna"), ("user_bo", "Bo")]  # she keeps her place
