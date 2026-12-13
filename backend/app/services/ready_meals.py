"""The ready-made meals the planner gives a day when no recipe fits it (#239). Plain code with no I/O."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from uuid import UUID

from app.repositories.protocols import EventMeal, ReadyMeal


def cover(boxes: list[ReadyMeal], servings: int) -> list[ReadyMeal] | None:
    """The fewest of `boxes` (one recipe's, oldest first) that together hold at least `servings`, the oldest ones
    among those; None when all of them don't. Going through the boxes oldest first, a box is taken when the boxes
    still to come can finish the job with it, so the choice is the oldest set of that size."""
    sizes = sorted((box.servings for box in boxes), reverse=True)
    count, total = 0, 0
    for size in sizes:
        if total >= servings:
            break
        count, total = count + 1, total + size
    if total < servings:
        return None
    chosen: list[ReadyMeal] = []
    held = 0
    for index, box in enumerate(boxes):
        slots = count - len(chosen)
        if slots == 0:
            break
        later = sorted((other.servings for other in boxes[index + 1 :]), reverse=True)
        if held + box.servings + sum(later[: slots - 1]) >= servings:
            chosen.append(box)
            held += box.servings
    return chosen


class ReadyStock:
    """The boxes still free for the planner, oldest first, as `FreezerMealRepository.available` gives them. A day that
    takes boxes takes them from the stock, so no other day of the same proposal does."""

    def __init__(self, boxes: Iterable[ReadyMeal], *, avoid: Collection[UUID] = ()) -> None:
        self._boxes = [box for box in boxes if box.id not in avoid]

    def take(self, servings: int, recipes: Collection[UUID]) -> tuple[EventMeal, ...] | None:
        """Boxes of one of `recipes` that together hold at least `servings`: the recipe that needs the fewest boxes,
        then the one with the oldest box, then by id, so a plan repeats. None when no recipe's boxes cover them."""
        by_recipe: dict[UUID, list[ReadyMeal]] = defaultdict(list)
        for box in self._boxes:
            if box.recipe_id in recipes:
                by_recipe[box.recipe_id].append(box)
        covers = [
            (len(chosen), chosen[0].added_on, recipe_id, chosen)
            for recipe_id, boxes in by_recipe.items()
            if (chosen := cover(boxes, servings))
        ]
        if not covers:
            return None
        *_, chosen = min(covers, key=lambda found: found[:3])
        taken = {box.id for box in chosen}
        self._boxes = [box for box in self._boxes if box.id not in taken]
        return tuple(
            EventMeal(id=box.id, recipe_id=box.recipe_id, recipe_name=box.recipe_name, servings=box.servings)
            for box in chosen
        )
