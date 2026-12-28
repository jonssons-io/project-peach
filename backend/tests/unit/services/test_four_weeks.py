"""Whole four-week plans, for many made-up households (#428, #442, #457): how many servings every day gets when the
packs run out along the way, are far too big or far too small, and belong to ingredients in g, ml and pieces, and when
events take leftovers from some of the days.

What each day should get is worked out here from the tickets' rules, day by day and with a freezer of its own, without
`pack_offer`, `settle` or `take`. The planner only decides which recipe a day gets.
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from itertools import combinations
from math import ceil, floor
from random import Random

import pytest

from app.generated.models import FreezerMode
from app.repositories.protocols import RecipeLineFields, StoredEvent, StoredFreezerPack, StoredPlan, StoredRecipe
from app.services.leftovers import days_events_eat, eating_days, planner_eaters
from app.services.packs import RunningStock, stock_of
from app.services.planner import History, Rules, SideRecipes, days_of, event_rules, propose
from app.services.plans import _candidate, _claims_of, _event_eaters, _Freezer
from app.weekdays import WEEKDAYS

WHOLE, LOOSE = FreezerMode.WHOLE_PACK, FreezerMode.LOOSE
FIRST = date(2027, 1, 4)
DAYS = days_of(FIRST, FIRST + timedelta(days=27))
WINDOW = 2

# Each ingredient's freezer mode (None: can't be frozen), whether it is a protein, and what one serving can need, in g,
# ml or pieces.
INGREDIENTS = {
    "mince": (WHOLE, True, (100, 150, 175)),
    "chicken": (WHOLE, True, (120, 200)),
    "fillets": (WHOLE, True, (1, 2)),  # pieces: the smallest number of all, for the most important ingredient
    "sausage": (LOOSE, True, (1, 2)),
    "tofu": (None, True, (90,)),
    "butter": (WHOLE, False, (3, 5)),
    "cream": (WHOLE, False, (50, 100)),  # ml, a larger number than the fillets
    "stock": (WHOLE, False, (2,)),
    "bread": (LOOSE, False, (1, 2)),
    "pasta": (None, False, (80,)),
}
IDS = {name: uuid.UUID(int=number) for number, name in enumerate(INGREDIENTS, 1)}
NAMES = {ingredient_id: name for name, ingredient_id in IDS.items()}
MODES = {IDS[name]: mode for name, (mode, _, _) in INGREDIENTS.items() if mode is not None}
PROTEINS = [name for name, (_, protein, _) in INGREDIENTS.items() if protein]
OTHERS = [name for name, (_, protein, _) in INGREDIENTS.items() if not protein]


@dataclass
class Home:
    """A made-up household: its settings, recipes, packs (oldest first) and events."""

    standard: int
    tolerance: int
    always: bool
    recipes: dict[uuid.UUID, StoredRecipe]
    packs: list[StoredFreezerPack]
    more: dict[date, int]
    no_cooking: set[date]
    leftovers: dict[date, date]  # the day of a needLeftovers event, and the day it eats from
    random: Random = field(repr=False)

    @property
    def events(self) -> list[StoredEvent]:
        more = [
            StoredEvent(id=uuid.uuid4(), day=day, kind="moreServings", note=None, servings=servings)
            for day, servings in self.more.items()
        ]
        more += [StoredEvent(id=uuid.uuid4(), day=day, kind="noCooking", note=None) for day in self.no_cooking]
        return more + [
            StoredEvent(id=uuid.uuid4(), day=day, kind="needLeftovers", note=None, source_day=source)
            for day, source in self.leftovers.items()
        ]


def _recipe(random: Random, number: int) -> StoredRecipe:
    proteins = random.sample(PROTEINS, random.choice([0, 1, 1, 1, 1, 1, 2]))
    names = proteins + random.sample(OTHERS, random.randint(1, 4))
    random.shuffle(names)
    base = random.choice([2, 3, 4])
    in_order = tuple(IDS[name] for name in names if name in proteins)
    return StoredRecipe(
        id=uuid.UUID(int=1000 + number),
        name=f"Recipe {number}",
        servings=base,
        cooking_minutes=30,
        lines=tuple(RecipeLineFields(IDS[name], Decimal(random.choice(INGREDIENTS[name][2]) * base)) for name in names),
        instructions=None,
        source_url=None,
        leftover_friendly=random.random() < 0.7,
        freezable=random.random() < 0.5,
        special_tags=(),
        # Not always stored: the API then shows the first protein line.
        main_protein_ingredient_id=random.choice([None, *in_order]) if in_order else None,
        emoji=None,
        favourite=False,
        is_side=False,
        sides=(),
        protein_ingredient_ids=in_order,
    )


def _leftovers(random: Random, no_cooking: set[date]) -> dict[date, date]:
    """Days with a needLeftovers event from 1 or 2 days before, also one after the plan's last day. The day they
    eat from has none of the events that the API refuses there."""
    leftovers: dict[date, date] = {}
    for day in [*random.sample(DAYS[1:], 3), DAYS[-1] + timedelta(days=random.choice([1, 2]))]:
        source = day - timedelta(days=random.choice([1, 2]))
        if source >= FIRST and source not in no_cooking and source not in leftovers and day not in leftovers.values():
            if source <= DAYS[-1]:
                leftovers[day] = source
    return leftovers


def _home(seed: int, always: bool) -> Home:
    random = Random(seed)
    standard = random.choice([2, 3, 3, 4, 5])
    packs = [StoredFreezerPack(id=uuid.uuid4(), ingredient_id=IDS["butter"], size=500, added_on=FIRST)]
    for name, (mode, protein, amounts) in INGREDIENTS.items():
        if mode is None:
            continue
        # Far too few for four weeks, from a third of a serving to fifty dinners, and most of them near one or two.
        for _ in range(random.randint(0, 4 if protein else 2)):
            dinners = random.choice([0.1, 0.4, 0.7, 1, 1, 1.3, 1.7, 2, 2, 2.3, 2.7, 3, 4, 50])
            size = max(1, round(random.choice(amounts) * standard * dinners))
            packs.append(StoredFreezerPack(id=uuid.uuid4(), ingredient_id=IDS[name], size=size, added_on=FIRST))
    picked = random.sample(DAYS, 7)
    return Home(
        standard=standard,
        tolerance=random.choice([0, 10, 20, 20, 50]),
        always=always,
        recipes={recipe.id: recipe for recipe in (_recipe(random, number) for number in range(14))},
        packs=packs,
        more={day: random.choice([1, 1, 2, 5, 6, 8, 10]) for day in picked[:5]},
        no_cooking=set(picked[4:]),  # one of them has more servings too
        leftovers=_leftovers(Random(seed), set(picked[4:])),
        random=random,
    )


def _plan(home: Home) -> StoredPlan:
    """The plan the app proposes, as `PlanService.create` asks for it."""
    freezer = _freezer(home)
    rules = Rules(
        max_cooking_minutes=dict.fromkeys(WEEKDAYS),
        protein_gap_days=0,
        protein_family_gap_days=0,
        recipe_gap_days=1,
        favourite_recipe_gap_days=1,
        always_make_leftovers=home.always,
    )
    days = propose(
        event_rules(DAYS, rules, home.events),
        [_candidate(recipe, {}) for recipe in home.recipes.values()],
        rules=rules,
        history=History(),
        servings=home.standard,
        random=home.random,
        freezer=RunningStock(freezer.stock, freezer.needs),
        side_recipes=SideRecipes.of(home.recipes.values()),
        sources=days_events_eat(home.events),
    )
    return StoredPlan(id=uuid.uuid4(), status="draft", first_day=DAYS[0], last_day=DAYS[-1], days=tuple(days))


def _freezer(home: Home) -> _Freezer:
    return _Freezer(modes=MODES, stock=stock_of(home.packs), recipes=home.recipes, tolerance=home.tolerance)


# ───────── What the tickets say ─────────


def _per_serving(recipe: StoredRecipe) -> dict[str, Fraction]:
    return {NAMES[line.ingredient_id]: Fraction(line.amount) / recipe.servings for line in recipe.lines}


def _main_protein(recipe: StoredRecipe) -> str | None:
    if recipe.main_protein_ingredient_id is not None:
        return NAMES[recipe.main_protein_ingredient_id]
    return next((NAMES[line.ingredient_id] for line in recipe.lines if NAMES[line.ingredient_id] in PROTEINS), None)


def _portions(total: int, per: Fraction) -> int:
    return floor(total / per + Fraction(1, 2))


def _outside_tolerance(home: Home, total: int, per: Fraction, servings: int) -> bool:
    need = ceil(per * servings)
    return abs(total - need) > Fraction(home.tolerance, 100) * need


def _too_big(home: Home, total: int, per: Fraction, servings: int) -> bool:
    return (
        total > ceil(per * servings)
        and _outside_tolerance(home, total, per, servings)
        and _portions(total, per) > servings
    )


def _closest(sizes: list[int], need: int) -> tuple[int, ...] | None:
    """One pack or two, the closest to the need; one before two, and the older before the newer."""
    choices = [*combinations(range(len(sizes)), 1), *combinations(range(len(sizes)), 2)]
    return min(choices, key=lambda choice: (abs(sum(sizes[i] for i in choice) - need), len(choice)), default=None)


def _expected(home: Home, plan: StoredPlan, seen: Counter) -> dict[date, tuple]:
    """Each day's servings: ("cook", own, for a leftovers day, for the freezer) or ("eat", servings, from)."""
    left: dict[str, list[int]] = defaultdict(list)
    for pack in home.packs:
        left[NAMES[pack.ingredient_id]].append(pack.size)
    has_event = set(home.more) | home.no_cooking | set(home.leftovers)
    must_cook = set(home.leftovers.values())
    expected: dict[date, tuple] = {}
    for day in plan.days:
        if day.day in expected:
            continue
        if day.day in home.leftovers:
            expected[day.day] = ("eat", home.more.get(day.day, home.standard), None)
            continue
        if day.dinner is None:
            assert day.day in home.no_cooking and day.leftovers_servings is None
            continue
        recipe = home.recipes[day.dinner.recipe_id]
        own = home.more.get(day.day, home.standard)
        # What events take from the day decides it: it gets no extra, whatever the pack.
        eaters = [other for other, source in home.leftovers.items() if source == day.day and other in DAYS]
        fixed = sum(home.more.get(other, home.standard) for other in eaters)
        seen["an event's leftovers"] += bool(eaters)
        window = [day.day + timedelta(days=offset) for offset in range(1, WINDOW + 1)]
        window = [other for other in window if other in DAYS and other not in expected]
        hungry = next((other for other in window if other in home.no_cooking - set(home.leftovers)), None)
        free = next((other for other in window if other not in has_event | must_cook), None)
        seen["the next day must cook"] += bool(window) and window[0] in must_cook - has_event

        # The proposal.
        fed, box, eater = 0, 0, None
        if recipe.leftover_friendly and not fixed:
            if hungry is not None:
                fed, eater = home.more.get(hungry, home.standard), hungry
            elif home.always and recipe.freezable:
                box = own
            elif home.always and free is not None:
                fed, eater = home.standard, free

        # Only the main protein's pack can change it, and never a leftovers day's servings.
        protein, per = _main_protein(recipe), _per_serving(recipe)
        others = [name for name in per if name != protein and MODES.get(IDS[name]) == WHOLE and left[name]]
        if protein is None or MODES.get(IDS[protein]) != WHOLE or not left[protein]:
            seen["only another ingredient has a pack"] += bool(others)
        elif not fixed:
            each = per[protein]
            sizes = [left[protein][i] for i in _closest(left[protein], ceil(each * (own + fed + box)))]
            total = sum(sizes)
            spare = _portions(total, each) - own - fed - box
            if not _outside_tolerance(home, total, each, own + fed + box):
                pass
            elif spare < 0:
                seen["leftovers day kept, small pack"] += bool(fed)
                seen["box shrunk"] += bool(box)
                box = max(0, box + spare)
            elif spare > 0 and recipe.leftover_friendly:
                # Every way to save something: with or without a new leftovers day, and a box of any size up to one
                # extra dinner. The one that counts is the first whole leftovers day the pack is enough for, then the
                # biggest box, and only if the pack fits what the dinner then has.
                new_day = home.standard if not fed and not box and free is not None and spare >= home.standard else 0
                rest = spare - new_day
                bigger = box
                if recipe.freezable and _too_big(home, total, each, own + fed + new_day + box):
                    bigger = max(box, min(box + rest, home.standard))
                fits = not _too_big(home, total, each, own + fed + new_day + bigger)
                if fits:
                    seen["pack made a leftovers day"] += bool(new_day)
                    seen["pack made both"] += bool(new_day and bigger)
                    seen["pack made a box next to a leftovers day"] += bool(fed and bigger)
                    seen["box grown"] += bool(box and bigger > box)
                    seen["pack made a box"] += bool(not fed and not new_day and not box and bigger)
                    seen["more than one extra dinner, within the tolerance"] += rest > bigger - box > 0
                    if new_day:
                        fed, eater = new_day, free
                    box = bigger
                else:
                    kind = "leftovers day kept, big pack" if fed else "box not grown" if box else "pack stays"
                    seen[kind] += 1

        expected[day.day] = ("cook", own, fed, box)
        if eater is not None:
            expected[eater] = ("eat", fed, day.day)
        for name, each in per.items():
            if MODES.get(IDS[name]) == WHOLE:
                fitting = [size for size in left[name]]
                best = _closest_fitting(home, fitting, each, own + fixed + fed + box)
                left[name] = [size for i, size in enumerate(fitting) if i not in best]
    return expected


def _closest_fitting(home: Home, sizes: list[int], per: Fraction, servings: int) -> tuple[int, ...]:
    """The packs a dinner takes: the closest one or two that aren't too big for it."""
    choices = [*combinations(range(len(sizes)), 1), *combinations(range(len(sizes)), 2)]
    choices = [choice for choice in choices if not _too_big(home, sum(sizes[i] for i in choice), per, servings)]
    need = ceil(per * servings)
    return min(choices, key=lambda choice: (abs(sum(sizes[i] for i in choice) - need), len(choice)), default=())


def _planned(plan: StoredPlan) -> dict[date, tuple]:
    eaters = {day.leftovers_of: day for day in plan.days if day.leftovers_of is not None}
    shown: dict[date, tuple] = {}
    for day in plan.days:
        if day.dinner is not None:
            eater = eaters.get(day.day)
            fed = eater.leftovers_servings if eater else 0
            shown[day.day] = ("cook", day.dinner.servings, fed, day.dinner.extra_freezer_servings or 0)
        elif day.leftovers_servings is not None:
            shown[day.day] = ("eat", day.leftovers_servings, day.leftovers_of)
    return shown


SEEDS = range(300)


@pytest.mark.parametrize("always", [False, True])
def test_every_day_of_a_four_week_plan_gets_the_servings_the_rules_give(always):
    seen: Counter = Counter()
    for seed in SEEDS:
        home = _home(seed, always)
        plan = _plan(home)
        expected = _expected(home, plan, seen)
        assert _planned(plan) == expected, f"seed {seed}"
        both = any(kind == "cook" and all(extra) for kind, _, *extra in expected.values())
        seen["an event's leftovers and a dinner with both, in one plan"] += both and any(
            day in DAYS for day in home.leftovers
        )

        # The limits on their own, whatever led to them.
        eating = eating_days(plan.days, home.events)
        for day, source in home.leftovers.items():
            if day in DAYS:
                assert eating[day].cooking_day.day == source, (seed, day)
        assert not {day.day for day in plan.days if day.leftovers_of} & set(home.leftovers.values()), seed
        for day, (kind, servings, *rest) in expected.items():
            asked = home.more.get(day, home.standard)
            assert servings == asked, (seed, day)
            if kind == "cook":
                fed, box = rest
                assert box <= (home.standard if fed or not always else max(home.standard, asked)), (seed, day)
    # The households do meet the cases the rules are about.
    met = {"only another ingredient has a pack", "an event's leftovers", "the next day must cook"}
    met |= {"an event's leftovers and a dinner with both, in one plan"}
    if always:
        met |= {"leftovers day kept, small pack", "leftovers day kept, big pack"}
        met |= {"box shrunk", "box grown", "box not grown", "pack made a box next to a leftovers day"}
    else:
        met |= {"pack made a leftovers day", "pack made a box", "pack made both", "pack stays"}
        met |= {"more than one extra dinner, within the tolerance"}
    assert {case for case, times in seen.items() if times >= 5} >= met, seen


@pytest.mark.parametrize("always", [False, True])
def test_every_dinner_of_a_four_week_plan_takes_only_packs_that_fit_it(always):
    """What the plan shows when it is read, for all its dinners at once: no pack twice, none that is too big for the
    servings, and a dinner that is alone with the freezer keeps the pack that its extra was made for."""
    for seed in SEEDS:
        home = _home(seed, always)
        plan = _plan(home)
        freezer = _freezer(home)
        eaten = {
            source: sum(day.leftovers_servings for day in days)
            for source, days in planner_eaters(plan.days, home.events).items()
        }
        fixed = _event_eaters(plan.days, home.events)
        for source, servings in fixed.items():
            eaten[source] = eaten.get(source, 0) + servings
        claims = _claims_of(
            plan, plan.days, home.events, eaten, eating_days(plan.days, home.events), {}, today=plan.first_day
        )
        claims = [claim for claim in claims if claim.servings]
        # What is cooked: the dinner's own servings, those of its leftovers days and its box.
        planned = _planned(plan)
        cooked = {
            day: own + fixed.get(day, 0) + sum(extra) for day, (kind, own, *extra) in planned.items() if kind == "cook"
        }
        assert {claim.day: claim.servings for claim in claims} == cooked, seed
        assigned, _ = freezer.assign(claims)
        used: Counter = Counter()
        for claim in claims:
            per = _per_serving(home.recipes[claim.recipe_id])
            totals: Counter = Counter()
            for pack in assigned.get((plan.id, claim.day), []):
                used[pack.pack_id] += pack.amount
                totals[NAMES[pack.ingredient_id]] += pack.amount
            for name, total in totals.items():
                if MODES[IDS[name]] == WHOLE:
                    assert not _too_big(home, total, per[name], claim.servings), (seed, claim.day, name)
        sizes = {pack.id: pack.size for pack in home.packs}
        assert all(amount <= sizes[pack_id] for pack_id, amount in used.items()), seed
