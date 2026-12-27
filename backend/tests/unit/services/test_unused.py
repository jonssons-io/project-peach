"""What the planner never uses (#391), from what each recipe has in it."""

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.repositories.protocols import RecipeContents
from app.services.unused import Unused, find_unused

CABBAGE, POTATO, SAUSAGE = (uuid.uuid4() for _ in range(3))


def _main(name: str, *ingredients: uuid.UUID, sides: tuple[RecipeContents, ...] = ()) -> RecipeContents:
    return RecipeContents(
        id=uuid.uuid4(),
        name=name,
        is_side=False,
        ingredient_ids=frozenset(ingredients),
        side_recipe_ids=frozenset(side.id for side in sides),
    )


def _side(name: str, *ingredients: uuid.UUID) -> RecipeContents:
    return RecipeContents(
        id=uuid.uuid4(),
        name=name,
        is_side=True,
        ingredient_ids=frozenset(ingredients),
        side_recipe_ids=frozenset(),
    )


def _sides(unused: Unused, ingredient_id: uuid.UUID) -> list[tuple[uuid.UUID, str]] | None:
    found = unused.ingredient(ingredient_id)
    return None if found is None else [(side.recipe_id, side.name) for side in found.sides]


def test_with_no_recipes_an_ingredient_is_in_no_recipe():
    assert _sides(Unused([]), CABBAGE) == []


def test_a_main_is_never_unused_and_neither_is_what_it_has():
    main = _main("Korv", SAUSAGE)
    unused = Unused([main])

    assert unused.recipe(main.id) is False
    assert _sides(unused, SAUSAGE) is None
    assert _sides(unused, CABBAGE) == []


def test_a_side_no_main_has_is_unused_and_named_for_what_only_it_has():
    coleslaw = _side("Coleslaw", CABBAGE, SAUSAGE)
    unused = Unused([coleslaw, _main("Korv", SAUSAGE)])

    assert unused.recipe(coleslaw.id) is True
    assert _sides(unused, CABBAGE) == [(coleslaw.id, "Coleslaw")]
    assert _sides(unused, SAUSAGE) is None


def test_a_side_a_main_has_is_used_and_so_is_what_is_in_it():
    mash = _side("Mos", POTATO)
    unused = Unused([_main("Korv", SAUSAGE, sides=(mash,)), mash])

    assert unused.recipe(mash.id) is False
    assert _sides(unused, POTATO) is None


@pytest.mark.parametrize("used_first", [True, False])
def test_an_ingredient_in_a_used_and_an_unused_side_is_used(used_first):
    used, unused_side = _side("Mos", POTATO), _side("Potatissallad", POTATO)
    sides = [used, unused_side] if used_first else [unused_side, used]
    unused = Unused([*sides, _main("Korv", SAUSAGE, sides=(used,))])

    assert unused.recipe(unused_side.id) is True
    assert _sides(unused, POTATO) is None


def test_several_unused_sides_are_named_in_the_repositorys_order():
    # The repository sorts by name A–Ö.
    sides = [_side(name, CABBAGE) for name in ("Zucchinisallad", "Ärtpuré", "Örtsås")]

    assert _sides(Unused(sides), CABBAGE) == [(side.id, side.name) for side in sides]


def test_find_unused_reads_the_households_recipes_once():
    coleslaw = _side("Coleslaw", CABBAGE)
    repo = MagicMock()
    repo.list_contents = AsyncMock(return_value=[coleslaw])

    unused = asyncio.run(find_unused(repo, "org_1"))

    assert unused.recipe(coleslaw.id) is True
    repo.list_contents.assert_awaited_once_with("org_1")
