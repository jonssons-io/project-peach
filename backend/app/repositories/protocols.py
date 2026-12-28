"""Repository protocols (interfaces) for mockable data access."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.generated.models import BaseUnit, FreezerMode


class StatusRepositoryProtocol(Protocol):
    """Protocol for status data access — implement or mock in tests."""

    async def get_value(self) -> str | None:
        """Return the status value, or None if the row is missing."""
        ...


class HouseholdRepositoryProtocol(Protocol):
    """Protocol for household data access — implement or mock in tests."""

    async def ensure(self, household_id: str) -> None:
        """Create the household row for this Clerk organization id unless it already exists."""
        ...

    async def delete(self, household_id: str) -> bool:
        """Delete the household and everything it owns. False if there was no such household."""
        ...


@dataclass(frozen=True)
class StoredJoinLink:
    """A household's join link as stored: never the token, only its SHA-256."""

    household_id: str
    token_hash: bytes
    expires_at: datetime


class JoinLinkRepositoryProtocol(Protocol):
    """Protocol for join link data access — implement or mock in tests. Every lookup counts only working links: not
    expired (by the database's clock) and not used."""

    async def replace(self, *, household_id: str, user_id: str, token_hash: bytes) -> datetime:
        """Make the household's link, overwriting any it had, used or not. Returns when it expires (7 days)."""
        ...

    async def get_working_for_household(self, household_id: str) -> StoredJoinLink | None:
        """The household's link if it works."""
        ...

    async def get_working(self, token_hash: bytes, *, lock: bool) -> StoredJoinLink | None:
        """The working link with this token hash. With lock, its row stays locked FOR UPDATE until the transaction
        ends, so a concurrent accept, replace or delete waits."""
        ...

    async def mark_used(self, *, household_id: str, user_id: str) -> None:
        """Use the household's link up. Call with its row locked by get_working(lock=True)."""
        ...

    async def delete(self, household_id: str) -> None:
        """Turn the household's link off. A household without one is left as is."""
        ...


@dataclass(frozen=True)
class StoredPushSubscription:
    """A stored push subscription: where to send, and the device's keys to encrypt with."""

    id: int
    endpoint: str
    p256dh: str
    auth: str


class PushSubscriptionRepositoryProtocol(Protocol):
    """Protocol for push subscription data access — implement or mock in tests."""

    async def upsert(self, *, household_id: str, user_id: str, endpoint: str, p256dh: str, auth: str) -> None:
        """Store a subscription. An existing row with the same endpoint gets the new household, user and keys."""
        ...

    async def list_for_household(self, household_id: str) -> list[StoredPushSubscription]:
        """Every subscription in the household, oldest first."""
        ...

    async def list_by_user(self, household_id: str) -> dict[str, list[StoredPushSubscription]]:
        """The household's subscriptions by the user who subscribed the device, each user's oldest first."""
        ...

    async def delete(self, ids: Sequence[int]) -> None:
        """Delete these subscriptions. Ids that no longer exist are ignored."""
        ...


class ReminderPreferenceRepositoryProtocol(Protocol):
    """Each user's switch for one kind of reminder."""

    async def get_preference(self, user_id: str) -> bool | None:
        """The user's saved preference, or None if they never saved one."""
        ...

    async def save_preference(self, user_id: str, enabled: bool) -> None: ...

    async def preferences(self, user_ids: Sequence[str]) -> dict[str, bool]:
        """The saved preference of each of these users who has one."""
        ...


class FreezerReminderRepositoryProtocol(ReminderPreferenceRepositoryProtocol, Protocol):
    """Protocol for freezer reminder data access — implement or mock in tests. A month is its first day."""

    async def households_left(self, month: date) -> list[str]:
        """Every household whose reminder for the month isn't claimed."""
        ...

    async def claim(self, household_id: str, month: date) -> bool:
        """Take care of the household's reminder for the month. True for the one caller that got it. Another caller at
        the same time waits until this one commits or rolls back."""
        ...


class ThawReminderRepositoryProtocol(ReminderPreferenceRepositoryProtocol, Protocol):
    """Protocol for thaw reminder data access — implement or mock in tests. Moments are timezone-aware datetimes."""

    async def now(self) -> datetime:
        """The database's clock."""
        ...

    async def households_to_check(self, today: date) -> list[str]:
        """Households with an active plan that runs to today or later, or with a reminder armed and not yet sent."""
        ...

    async def arm(self, household_id: str, moments: Sequence[datetime]) -> None:
        """Arm these moments. One already armed, or already sent, is left as it is."""
        ...

    async def cancel_unsent_except(self, household_id: str, keep: Sequence[datetime]) -> None:
        """Delete the household's reminders that are not sent yet and whose moment is not in `keep`."""
        ...

    async def forget_before(self, household_id: str, moment: datetime) -> None:
        """Delete the household's reminders, sent or not, with a moment before this one."""
        ...

    async def unsent_between(self, household_id: str, since: datetime, until: datetime) -> list[datetime]:
        """The moments of the household's unsent reminders from `since` to `until`, earliest first."""
        ...

    async def claim(self, household_id: str, moment: datetime) -> bool:
        """Mark the reminder sent, if it is armed and not sent yet. True for the one caller that got it."""
        ...


@dataclass(frozen=True)
class StoredDinnerCalendar:
    """The Google calendar a household's dinners are written to."""

    calendar_id: str
    calendar_name: str
    color_id: str
    connected_by_user_id: str
    # Why the sync can't write now (the API's DinnerCalendarProblem values), or None when it works.
    problem: str | None = None


@dataclass(frozen=True)
class StoredSettings:
    """A household's global settings as stored. `max_cooking_minutes` has every weekday in app.weekdays."""

    max_cooking_minutes: dict[str, int | None]
    protein_gap_days: int
    protein_family_gap_days: int
    recipe_gap_days: int
    # The recipe gap of a favourite, instead of recipe_gap_days.
    favourite_recipe_gap_days: int
    big_shopping_day: str
    weekly_shopping_day: str
    always_make_leftovers: bool
    pack_tolerance_percent: int
    default_servings: int
    dinner_calendar: StoredDinnerCalendar | None


class SettingsRepositoryProtocol(Protocol):
    """Protocol for household settings data access — implement or mock in tests."""

    async def get(self, household_id: str) -> StoredSettings | None:
        """The household's saved settings, or None if it has never saved any."""
        ...

    async def save(self, household_id: str, settings: StoredSettings) -> None:
        """Store the household's settings, replacing any saved before."""
        ...


class DuplicateNameError(Exception):
    """The household already has a row with this name, compared ignoring case with Swedish rules (swedish_ci)."""


class InUseError(Exception):
    """The row can't be deleted, because another of the household's rows refers to it."""


class UnknownProteinFamilyError(Exception):
    """The ingredient names a protein family the household doesn't have (any more)."""


class UnknownStoreCategoryError(Exception):
    """A usual item names a store category the household doesn't have."""


@dataclass(frozen=True)
class StoredUsualItem:
    id: UUID
    name: str
    store_category_id: UUID | None
    unit: BaseUnit | None


class UsualItemRepositoryProtocol(Protocol):
    """Protocol for usual item data access — implement or mock in tests. Every call is scoped to one household."""

    async def list_for_household(self, household_id: str) -> list[StoredUsualItem]:
        """Every usual item in the household, sorted by name A–Ö."""
        ...

    async def get(self, household_id: str, item_id: UUID) -> StoredUsualItem | None:
        """The household's usual item with this id, or None."""
        ...

    async def create(
        self, household_id: str, item_id: UUID, name: str, store_category_id: UUID | None, unit: BaseUnit | None
    ) -> StoredUsualItem | None:
        """Add the usual item, or return None, changing nothing, if the household already has one with this id.

        Raises DuplicateNameError if another item has the same name, and UnknownStoreCategoryError if the household
        has no such store category.
        """
        ...

    async def update(
        self, household_id: str, item_id: UUID, name: str, store_category_id: UUID | None, unit: BaseUnit | None
    ) -> StoredUsualItem | None:
        """Replace the item's name, store category and unit, or return None if the household has no item with this id.

        Raises DuplicateNameError and UnknownStoreCategoryError as create does.
        """
        ...

    async def delete(self, household_id: str, item_id: UUID) -> bool:
        """Remove the item. False if the household has none with this id."""
        ...


@dataclass(frozen=True)
class StoredStoreCategory:
    id: UUID
    name: str


class StoreCategoryRepositoryProtocol(Protocol):
    """Protocol for store category data access — implement or mock in tests. Every call is scoped to one household."""

    async def lock_order(self, household_id: str) -> None:
        """Lock the household's store order until the transaction ends: its households row, FOR NO KEY UPDATE. Every
        write that reads or sets positions takes it first, so they take turns. Foreign key checks (FOR KEY SHARE)
        don't wait for it."""
        ...

    async def list_for_household(self, household_id: str) -> list[StoredStoreCategory]:
        """Every store category in the household, in its store order."""
        ...

    async def exists(self, household_id: str, store_category_id: UUID) -> bool:
        """Whether the household has this store category."""
        ...

    async def create(self, household_id: str, name: str) -> StoredStoreCategory:
        """Add a store category last in the store order. Call lock_order first.

        Raises DuplicateNameError if the household has one with the same name.
        """
        ...

    async def set_order(self, household_id: str, ids: Sequence[UUID]) -> None:
        """Put the household's store categories in the order of ids, which must be every one of them once. Call
        lock_order first."""
        ...

    async def rename(self, household_id: str, store_category_id: UUID, name: str) -> StoredStoreCategory | None:
        """Rename a store category, or return None if the household has none with this id.

        Raises DuplicateNameError if another of the household's store categories has the same name.
        """
        ...


@dataclass(frozen=True)
class IngredientFields:
    """Everything about an ingredient except its id. The table stores the enums' values (`pieces`, `wholePack`)."""

    name: str
    store_category_id: UUID
    base_unit: BaseUnit
    fresh: bool
    can_be_frozen: bool
    freezer_mode: FreezerMode | None
    thaw_days_ahead: int | None
    is_protein: bool
    protein_family_id: UUID | None


@dataclass(frozen=True)
class StoredIngredient(IngredientFields):
    id: UUID


class IngredientRepositoryProtocol(Protocol):
    """Protocol for ingredient data access — implement or mock in tests. Every call is scoped to one household."""

    async def list_for_household(self, household_id: str) -> list[StoredIngredient]:
        """Every ingredient in the household, sorted by name A–Ö."""
        ...

    async def protein_families(self, household_id: str) -> dict[UUID, UUID]:
        """Each of the household's protein ingredients, by id, with its protein family's id."""
        ...

    async def create(self, household_id: str, fields: IngredientFields) -> StoredIngredient:
        """Add an ingredient. Raises DuplicateNameError if the household has one with the same name.

        Raises UnknownProteinFamilyError if its protein family isn't the household's, such as one just deleted.
        """
        ...

    async def update(self, household_id: str, ingredient_id: UUID, fields: IngredientFields) -> StoredIngredient | None:
        """Replace an ingredient's fields, or return None if the household has none with this id.

        Raises DuplicateNameError if another of the household's ingredients has the same name, and
        UnknownProteinFamilyError if its protein family isn't the household's.
        """
        ...

    async def get_locked(self, household_id: str, ingredient_id: UUID, *, for_change: bool) -> StoredIngredient | None:
        """The ingredient, with its row locked until the transaction ends, or None if the household has none.

        `for_change=True` (FOR UPDATE) before changing or deleting it. `for_change=False` (FOR SHARE) before saving
        something that uses it, so it can't change under the save. Either way, the other kind waits for this one, so
        a check of what uses an ingredient can't race with adding a use.
        """
        ...

    async def delete(self, household_id: str, ingredient_id: UUID) -> bool:
        """Delete an ingredient. False if the household has none with this id.

        Raises InUseError if anything of the household's still refers to it, such as a recipe line or a freezer pack.
        """
        ...


class UnknownIngredientError(Exception):
    """A recipe line names an ingredient the household doesn't have (any longer)."""


class DuplicateTagError(Exception):
    """Two of a recipe's special tags are the same tag by the database's Swedish comparison (swedish_ci)."""


@dataclass(frozen=True)
class RecipeLineFields:
    """One ingredient of a recipe, with the total amount for the recipe's base servings."""

    ingredient_id: UUID
    amount: Decimal


class UnknownSideError(Exception):
    """A preferred side names an ingredient the household doesn't have, or a recipe that isn't one of its sides
    (any longer)."""


@dataclass(frozen=True)
class IngredientSideFields:
    """Names a plain ingredient served as a side."""

    ingredient_id: UUID


@dataclass(frozen=True)
class RecipeSideFields:
    """Names a side recipe served as a side."""

    recipe_id: UUID


# Which side it is, without how it is served: what a planned dinner stores of its sides.
type PreferredSideFields = IngredientSideFields | RecipeSideFields


@dataclass(frozen=True)
class DaySide:
    """A side of a leftovers day or a freezer day: eaten as leftovers from the cooking day, or made that day."""

    side: PreferredSideFields
    leftovers: bool = False


@dataclass(frozen=True)
class MainSide:
    """One of a main's sides, as the recipe has it: always served, or one of those the planner varies between.

    `servings` (a side recipe's, None for as many as the main's) and `amount` (a plain ingredient's) are for the main's
    base servings. `amount` is None only for an ingredient saved before sides had amounts.
    """

    side: PreferredSideFields
    always: bool = False
    servings: int | None = None
    amount: Decimal | None = None


@dataclass(frozen=True)
class RecipeFields:
    """Everything about a recipe except its id. `lines` are in the order they are shown, `sides` in the order sent.

    A side (`is_side`) has no sides.
    """

    name: str
    servings: int
    cooking_minutes: int
    lines: tuple[RecipeLineFields, ...]
    instructions: str | None
    source_url: str | None
    leftover_friendly: bool
    freezable: bool
    special_tags: tuple[str, ...]
    # The household's chosen main protein: one of the lines' ingredients, or None.
    main_protein_ingredient_id: UUID | None
    emoji: str | None
    favourite: bool
    is_side: bool
    sides: tuple[MainSide, ...]


@dataclass(frozen=True)
class StoredRecipe(RecipeFields):
    id: UUID
    # The lines' ingredients that are proteins now, in line order. The chosen main protein may no longer be one.
    protein_ingredient_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class LockedRecipe:
    """What a save needs to know about a recipe it has locked."""

    id: UUID
    name: str
    is_side: bool
    freezable: bool
    favourite: bool = False


@dataclass(frozen=True)
class RecipeContents:
    """Which ingredients and side recipes a recipe has, without amounts."""

    id: UUID
    name: str
    is_side: bool
    # In its lines or, for a main, among its sides as a plain ingredient. Always served and varied sides alike.
    ingredient_ids: frozenset[UUID]
    # The side recipes among a main's sides. Empty for a side.
    side_recipe_ids: frozenset[UUID]


class RecipeRepositoryProtocol(Protocol):
    """Protocol for recipe data access — implement or mock in tests. Every call is scoped to one household."""

    async def list_for_household(self, household_id: str) -> list[StoredRecipe]:
        """Every recipe in the household with its lines, sorted by name A–Ö."""
        ...

    async def get(self, household_id: str, recipe_id: UUID) -> StoredRecipe | None:
        """One of the household's recipes with its lines, or None if it has none with this id."""
        ...

    async def get_locked(self, household_id: str, recipe_id: UUID, *, for_change: bool) -> LockedRecipe | None:
        """Lock one of the household's recipes until the request ends, or return None if it has none with this id.

        `for_change` locks it FOR UPDATE, before the recipe itself is changed. Otherwise it is locked FOR SHARE, so a
        main that adds it as a side knows it stays a side until the main is saved, and a ready-made meal knows it
        isn't deleted (or untagged freezable) before the meal is saved.
        """
        ...

    async def create(self, household_id: str, fields: RecipeFields) -> StoredRecipe:
        """Add a recipe with its lines, tags and sides.

        Raises DuplicateNameError if the household has a recipe with the same name, UnknownIngredientError if a
        line's ingredient is gone, DuplicateTagError if two of its special tags are the same with swedish_ci, and
        UnknownSideError if a side's ingredient or recipe is gone or no longer a side.
        """
        ...

    async def update(self, household_id: str, recipe_id: UUID, fields: RecipeFields) -> StoredRecipe | None:
        """Replace a recipe with all its lines, tags and sides, or return None if the household has none with this id.

        A recipe saved as a main is taken off every main's sides first. Raises DuplicateNameError,
        UnknownIngredientError, DuplicateTagError and UnknownSideError as create does.
        """
        ...

    async def delete(self, household_id: str, recipe_id: UUID) -> bool:
        """Delete a recipe with its lines, tags and sides, and take it off every main's sides. False if the household
        has none with this id.

        Raises InUseError if anything of the household's still refers to it, such as a ready-made meal.
        """
        ...

    async def list_for_planning(self, household_id: str) -> list[StoredRecipe]:
        """Every main the planner may propose (never a side), whole, sorted by id.

        Each row is locked FOR KEY SHARE until the transaction ends, so a recipe can't be deleted while a plan that
        uses it is being saved: the delete's `get_locked(..., for_change=True)` waits for it. A recipe being deleted
        right then is waited for and left out.
        """
        ...

    async def list_sides_for_planning(self, household_id: str) -> list[StoredRecipe]:
        """Every side recipe, whole, sorted by id, for the planner to pick sides from.

        Each row is locked FOR KEY SHARE until the transaction ends, as `list_for_planning` does, so a side recipe
        can't be deleted while a plan that has it as a side is being saved.
        """

    async def has_special_tag(self, household_id: str, tag: str) -> bool:
        """Whether any of the household's recipes has this special tag, compared with swedish_ci."""
        ...

    async def list_contents(self, household_id: str) -> list[RecipeContents]:
        """What every recipe in the household has in it, sorted by name A–Ö. One query."""
        ...

    async def names_using_ingredient(self, household_id: str, ingredient_id: UUID) -> list[str]:
        """The names of the household's recipes that have this ingredient in a line, sorted A–Ö."""
        ...

    async def names_with_ingredient_side(
        self, household_id: str, ingredient_id: UUID, *, with_amount: bool = False
    ) -> list[str]:
        """The names of the household's mains that have this ingredient as a side, sorted A–Ö. With `with_amount`, only
        those where the side has an amount."""
        ...


@dataclass(frozen=True)
class ProteinFamilyFields:
    """Everything about a protein family except its id."""

    name: str
    emoji: str


@dataclass(frozen=True)
class StoredProteinFamily(ProteinFamilyFields):
    id: UUID


class ProteinFamilyRepositoryProtocol(Protocol):
    """Protocol for protein family data access — implement or mock in tests. Every call is scoped to one household."""

    async def list_for_household(self, household_id: str) -> list[StoredProteinFamily]:
        """Every protein family in the household, sorted by name A–Ö."""
        ...

    async def exists(self, household_id: str, protein_family_id: UUID) -> bool:
        """Whether the household has this protein family."""
        ...

    async def create(self, household_id: str, fields: ProteinFamilyFields) -> StoredProteinFamily:
        """Add a protein family. Raises DuplicateNameError if the household has one with the same name."""
        ...

    async def update(
        self, household_id: str, protein_family_id: UUID, fields: ProteinFamilyFields
    ) -> StoredProteinFamily | None:
        """Replace a protein family's name and emoji, or return None if the household has none with this id.

        Raises DuplicateNameError if another of the household's protein families has the same name.
        """
        ...

    async def delete(self, household_id: str, protein_family_id: UUID) -> bool:
        """Delete a protein family. False if the household has none with this id.

        Raises InUseError if any of the household's ingredients is in it.
        """
        ...


@dataclass(frozen=True)
class FreezerPackFields:
    """What the household sets on a pack. The day it was added is set by the database."""

    ingredient_id: UUID
    size: int


@dataclass(frozen=True)
class StoredFreezerPack(FreezerPackFields):
    """A pack. `size` is what it held when it was added, `taken` what the active plan's days have deducted of it
    (031-stash-deduction); what is left is `size - taken`."""

    id: UUID
    added_on: date
    taken: int = 0
    # How much of `size` has been compared with what was bought (040): a rebuild of the shopping lists counts the rest.
    counted: int = 0

    @property
    def left(self) -> int:
        return self.size - self.taken


@dataclass(frozen=True)
class StoredDeduction:
    """What one day of the active plan took of one pack, for the dinner `signature` names."""

    plan_id: UUID
    day: date
    pack_id: UUID
    amount: int
    signature: str


class PackTooBigError(Exception):
    """The size to save, plus what the active plan has taken of the pack, is more than a pack can hold."""


class FreezerPackRepositoryProtocol(Protocol):
    """Protocol for freezer pack data access — implement or mock in tests. Every call is scoped to one household."""

    async def list_for_household(self, household_id: str) -> list[StoredFreezerPack]:
        """Every pack in the household, by ingredient name A–Ö, then oldest first (added_on, then when created), with
        what the active plan has deducted of each (`taken`)."""
        ...

    async def count_for_ingredient(self, household_id: str, ingredient_id: UUID) -> int:
        """How many packs of this ingredient the household has, the ones the active plan has taken all of included."""
        ...

    async def protein_totals(self, household_id: str) -> dict[UUID, int]:
        """What is left of the household's packs per ingredient that is a protein now, in its base unit. Proteins
        without packs are left out."""
        ...

    async def lock_all(self, household_id: str) -> list[StoredFreezerPack]:
        """Lock every pack FOR UPDATE until the transaction ends (in id order, after the household's plans lock), and
        return them as `list_for_household` does."""
        ...

    async def deductions(self, household_id: str) -> list[StoredDeduction]:
        """Every row of what the active plan's days took."""
        ...

    async def write_deductions(
        self, household_id: str, remove: Collection[tuple[UUID, date]], add: Sequence[StoredDeduction]
    ) -> None:
        """Delete the rows of these days (plan and date), then insert `add`."""
        ...

    async def settle_past(self, household_id: str, today: date) -> None:
        """Make the rows of days before `today` real: each pack shrinks by them (and goes when nothing is left), and the
        rows are deleted. The caller has locked the packs."""
        ...

    async def set_counted(self, household_id: str, sizes: Mapping[UUID, int]) -> None:
        """Mark packs as compared with what was bought, up to these sizes (040)."""
        ...

    async def households_to_settle(self, today: date) -> list[str]:
        """The households that may have something to settle: rows, an active plan and packs, or eaten boxes."""
        ...

    async def create(self, household_id: str, fields: FreezerPackFields) -> StoredFreezerPack:
        """Add a pack, dated today in Europe/Stockholm."""
        ...

    async def update(self, household_id: str, pack_id: UUID, fields: FreezerPackFields) -> StoredFreezerPack | None:
        """Replace a pack's ingredient and what is left of it (`fields.size`), keeping its date, or return None if the
        household has none. What the active plan took stays, unless the ingredient changes: then its rows go.
        PackTooBigError when the size and what stays add up to more than a pack holds (100 000)."""
        ...

    async def delete(self, household_id: str, pack_id: UUID) -> bool:
        """Delete a pack. False if the household has none with this id."""
        ...


@dataclass(frozen=True)
class FreezerMealFields:
    """What the household sets on a ready-made meal. The day it was added is set by the database."""

    recipe_id: UUID
    servings: int


@dataclass(frozen=True)
class StoredFreezerMeal(FreezerMealFields):
    id: UUID
    added_on: date
    # A planned box (#70): the plan day that cooks and freezes it. None for a box in the freezer.
    planned_from: date | None = None


@dataclass(frozen=True)
class ReadyMeal:
    """A box the planner may give a day (#239): in the freezer, reserved by no day, and cooked."""

    id: UUID
    recipe_id: UUID
    recipe_name: str
    servings: int
    added_on: date


@dataclass(frozen=True)
class PlannedBoxFields:
    """A box a plan will freeze: the dinner's recipe and the extra servings."""

    recipe_id: UUID
    servings: int


class FreezerMealRepositoryProtocol(Protocol):
    """Protocol for ready-made meal data access — implement or mock in tests. Every call is scoped to one household."""

    async def list_for_household(self, household_id: str) -> list[StoredFreezerMeal]:
        """Every meal in the household, by recipe name A–Ö, then oldest first (added_on, then when created)."""
        ...

    async def get_locked(self, household_id: str, meal_id: UUID) -> StoredFreezerMeal | None:
        """The meal, with its row locked FOR UPDATE until the transaction ends, or None if the household has none."""
        ...

    async def lock_for_reserving(self, household_id: str, meal_ids: Sequence[UUID]) -> set[UUID]:
        """Lock the household's meals among `meal_ids` FOR SHARE until the transaction ends, so they can't be deleted
        before an event reserves them, and return the ids it has."""
        ...

    async def available(
        self,
        household_id: str,
        today: date,
        released: Collection[tuple[UUID, date]] = (),
        *,
        replacing_draft: bool = False,
    ) -> list[ReadyMeal]:
        """The boxes the planner may give a day, oldest first (added_on, then when created), locked FOR SHARE until
        the transaction ends so none can be changed or deleted before it is reserved: boxes that no event and no plan
        day reserves, and that are in the freezer: no planned box (`planned_from`) from today on. The plan days in
        `released` (plan id and day) count as not reserving, since the caller writes them again, and so do the days of
        every draft when `replacing_draft`, which the caller deletes. The caller holds the
        household's plans lock."""
        ...

    async def reserved_days(self, household_id: str, meal_ids: Sequence[UUID] | None = None) -> dict[UUID, date]:
        """The day that reserves each of these meals, by an event or by the planner (every reserved meal when
        `meal_ids` is None), by meal id."""
        ...

    async def planner_reserved(
        self, household_id: str, meal_ids: Sequence[UUID], *, except_day: date | None = None
    ) -> set[UUID]:
        """The meals among `meal_ids` that a plan day has reserved, not an event, leaving out the ones reserved for
        `except_day`."""
        ...

    async def count_for_recipe(self, household_id: str, recipe_id: UUID) -> int:
        """How many meals of this recipe the household has. A planned box on a day from today on isn't counted:
        deleting the recipe empties that day and drops the box."""
        ...

    async def planned_from_of(self, household_id: str, meal_ids: Sequence[UUID]) -> dict[UUID, date]:
        """The planned boxes among `meal_ids`, each with the day that cooks it."""
        ...

    async def planned_box(self, household_id: str, day: date) -> UUID | None:
        """The id of the planned box that `day` cooks, or None."""
        ...

    async def eat_past(self, household_id: str, today: date) -> bool:
        """The boxes reserved for a day before `today`, by an event or by a day of the active plan, have been eaten:
        mark them (`eaten_on`), and keep their reservations so the day keeps its meals. A planned box made on a day
        before `today` becomes an ordinary box (`planned_from` null). True when a box was marked. The caller holds
        the household's plans lock."""
        ...

    async def delete_eaten_for_recipe(self, household_id: str, recipe_id: UUID) -> None:
        """Delete the recipe's eaten boxes (with their reservations), so the recipe can be deleted."""
        ...

    async def sync_planned(
        self,
        household_id: str,
        wanted: Mapping[date, PlannedBoxFields],
        *,
        from_day: date,
        dropped: Collection[date] = (),
    ) -> None:
        """Make the household's planned boxes from `from_day` on exactly `wanted`, by cooking day. A box on a day in
        `dropped` is deleted first, so it comes back as a new box with a new id, without its reservations. Any other
        box on a wanted day keeps its id and its reservations, and takes the wanted recipe and servings."""
        ...

    async def create(self, household_id: str, fields: FreezerMealFields) -> StoredFreezerMeal:
        """Add a meal, dated today in Europe/Stockholm."""
        ...

    async def update(self, household_id: str, meal_id: UUID, fields: FreezerMealFields) -> StoredFreezerMeal | None:
        """Replace a meal's recipe and servings, keeping its date, or return None if the household has none."""
        ...

    async def delete(self, household_id: str, meal_id: UUID) -> bool:
        """Delete a meal. False if the household has none with this id."""
        ...


@dataclass(frozen=True)
class PlanDinnerFields:
    """A planned dinner. `recipe_id` is None only on a past day whose recipe has been deleted.

    `sides` are the recipe's sides served with it: the always served ones first, then the varied one, each in the
    recipe's order. Read from the database, a stored side that is no longer one of the recipe's sides is left out.
    """

    recipe_id: UUID | None
    recipe_name: str
    servings: int
    sides: tuple[PreferredSideFields, ...] = ()
    # The extra servings that go to the freezer, as a planned box (#70). They are in `servings`' sense extra: the
    # API adds them to the dinner's servings.
    extra_freezer_servings: int | None = None
    # The sides are made for that extra too: only on a dinner planned before each side had its own leftovers (#340).
    sides_for_freezer: bool = False


@dataclass(frozen=True)
class LimitedTimeReason:
    """The day's limited-time event ruled recipes out."""

    max_minutes: int


@dataclass(frozen=True)
class WeekdayTimeReason:
    """The weekday's longest cooking time ruled recipes out."""

    max_minutes: int


@dataclass(frozen=True)
class NoCookingReason:
    """The day has a noCooking event (#343). On an empty day, nothing could be eaten without cooking, and both fields
    are empty. On a day with a dinner they say what it makes that needs cooking: the main's minutes when the day cooks
    it, and each side recipe with its minutes. Only the rule itself is stored."""

    main_minutes: int | None = None
    sides: tuple[tuple[UUID, int], ...] = ()


@dataclass(frozen=True)
class SpecialReason:
    """The day is special, and no main recipe has its tag."""

    tag: str


@dataclass(frozen=True)
class ProteinGapReason:
    """The exact-protein gap ruled out recipes with these main proteins."""

    ingredient_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class ProteinFamilyGapReason:
    """The protein-family gap ruled out recipes whose main proteins have these families."""

    protein_family_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class RecipeGapReason:
    """The recipe gap ruled recipes out."""


# A rule that ruled out some of a day's candidates, the API's SlotRule.
SlotReason = (
    LimitedTimeReason
    | WeekdayTimeReason
    | NoCookingReason
    | SpecialReason
    | ProteinGapReason
    | ProteinFamilyGapReason
    | RecipeGapReason
)


@dataclass(frozen=True)
class PlanDayFields:
    """A day of a plan as stored. `dinner` is the day's own recipe. `no_suitable_option` is the planner's flag, set only
    on a day it couldn't fill: the rules that ruled the candidates out, in the API's order, or empty when there were
    none. A leftovers day from an earlier day has no dinner of its own, and `leftovers_servings` holds its servings,
    which the day it eats from is cooked bigger by. `emptied_by_hand` marks a day the household emptied (its dinner
    taken away or moved to another day): it has no dinner and no flag, and stays empty when proposed again, until a
    dinner is placed there by hand."""

    day: date
    dinner: PlanDinnerFields | None
    no_suitable_option: tuple[SlotReason, ...] | None = None
    leftovers_servings: int | None = None
    emptied_by_hand: bool = False
    # A leftovers day the planner made (#70) eats from this earlier day, and `leftovers_servings` are its own.
    leftovers_of: date | None = None
    # The ready-made meals the planner gave the day when no recipe fit it (#239), in the order they are shown: a freezer
    # day with no event, which has no dinner of its own. Saving the day writes exactly these as its reservations.
    meals: tuple[EventMeal, ...] = ()
    # A draft's day copied from a hand-added day when the draft was started (#135); see 030-keep-hand-added-dinners.
    from_hand: bool = False
    # A copy that a draft operation changed since the draft started: at confirm the draft's day wins (#135).
    copy_edited: bool = False
    # The sides of a leftovers day or a freezer day (#340), and the recipe they were picked for. They count only while
    # the day eats that recipe, and None means that none were picked yet. A cooking day's sides are its dinner's.
    sides: tuple[DaySide, ...] = ()
    sides_recipe_id: UUID | None = None


# The plan statuses, as stored. The hand-added days (#135) are a plan with status `hand`; everything that reads "the
# confirmed days" must read CONFIRMED_STATUSES, and everything that counts every day a plan can hold PLAN_STATUSES.
# Never write `active` alone where a hand-added dinner must count too (claims, reminders, calendar entries, gaps,
# shopping lists #76, stash deduction #20).
DRAFT_STATUS = "draft"
ACTIVE_STATUS = "active"
HAND_STATUS = "hand"
CONFIRMED_STATUSES = (ACTIVE_STATUS, HAND_STATUS)
PLAN_STATUSES = (DRAFT_STATUS, ACTIVE_STATUS, HAND_STATUS)


@dataclass(frozen=True)
class StoredPlan:
    """A plan with every day of its period, in date order. `status` is the API's value, `draft` or `active`, or `hand`
    for the household's hand-added days (#135), which has a day only where there is a dinner."""

    id: UUID
    status: str
    first_day: date
    last_day: date
    days: tuple[PlanDayFields, ...]
    # A draft's choice for the active plan's days after its last day: kept, or deleted when it is confirmed (#84).
    keep_later_dinners: bool = True
    # A draft's choice for the hand-added dinners in its period: kept, or replaced when it is confirmed (#135).
    keep_hand_added_dinners: bool = True


class PlanRepositoryProtocol(Protocol):
    """Protocol for plan data access — implement or mock in tests. Every call is scoped to one household."""

    async def today(self) -> date:
        """Today's date in Swedish time (Europe/Stockholm), from the database's clock."""
        ...

    async def now(self) -> datetime:
        """The database's clock."""
        ...

    async def lock_plans(self, household_id: str) -> None:
        """Hold the household's plans for a change until the transaction ends. Other plan changes wait for it."""
        ...

    async def get(self, household_id: str, plan_id: UUID) -> StoredPlan | None:
        """One of the household's draft or active plans, or None if it has none with this id (the hand-added days are
        `get_hand`)."""
        ...

    async def find_current(self, household_id: str, status: str, today: date) -> StoredPlan | None:
        """The household's plan with this status whose last day is today or later, or None."""
        ...

    async def get_hand(self, household_id: str) -> StoredPlan | None:
        """The household's hand-added days (#135) as a plan with status `hand`, or None when it has none. It is not
        contiguous: it has a row only for each day with a dinner, and its period is the earliest to the latest."""
        ...

    async def planned_days_between(self, household_id: str, since: date, until: date) -> list[StoredPlan]:
        """The household's confirmed plans, expired ones too, and its hand-added days, that have a day from `since`
        to `until`: each whole, earliest first."""
        ...

    async def save_hand_day(self, household_id: str, day: PlanDayFields) -> UUID:
        """Save a hand-added day with a dinner, making the hand plan with it when there is none, and widening its
        period. Returns the hand plan's id."""
        ...

    async def delete_hand_day(self, household_id: str, day: date) -> bool:
        """Delete a hand-added day (the hand plan goes with its last day). False when there is none on that date."""
        ...

    async def last_planned(self, household_id: str, since: date, before: date) -> dict[UUID, date]:
        """The latest day from `since` up to (not including) `before` that each recipe is planned, in active plans."""
        ...

    async def replace_draft(
        self,
        household_id: str,
        first_day: date,
        last_day: date,
        days: Sequence[PlanDayFields],
        keep_later_dinners: bool = True,
        keep_hand_added_dinners: bool = True,
    ) -> StoredPlan:
        """Delete the household's draft, if any, and save a new one with these days."""
        ...

    async def merge_draft(
        self,
        household_id: str,
        active_id: UUID,
        draft_id: UUID,
        *,
        start: date,
        dropped: Collection[date],
        hand_dropped: Collection[date],
        gaps: Sequence[PlanDayFields],
        first_day: date,
        last_day: date,
    ) -> StoredPlan:
        """Merge the draft into the active plan, which keeps its id: delete the active plan's `dropped` days,
        move the draft's days from `start` on into it, add the empty `gaps`, delete the draft and give the active plan
        its new period. The hand-added days in the draft's period from `start` on replace the draft's days, apart from
        the `hand_dropped` ones, which are deleted. Returns the merged plan."""
        ...

    async def activate(
        self, household_id: str, plan_id: UUID, *, start: date, hand_dropped: Collection[date]
    ) -> StoredPlan:
        """Make the household's draft with this id active. The hand-added days in its period are settled as in
        `merge_draft`."""
        ...

    async def clear_days(self, household_id: str, plan_id: UUID, days: Collection[date]) -> bool:
        """Remove the last `days` of a plan, with the freezer meals they reserve. The plan keeps its id and ends the day
        before them, or is deleted when it has no day left. Returns whether it is kept."""
        ...

    async def delete(self, household_id: str, plan_id: UUID) -> bool:
        """Delete a plan and its days. False if the household has none with this id."""
        ...

    async def release_recipe(self, household_id: str, recipe_id: UUID, today: date) -> None:
        """Before a recipe is deleted: empty the plan days from `today` on that have it, and copy its current name
        onto the earlier days, which keep it once the recipe is gone."""
        ...

    async def set_sides(
        self, household_id: str, plan_id: UUID, day: date, sides: Sequence[PreferredSideFields]
    ) -> None:
        """Replace a day's sides. The day must have a dinner."""
        ...

    async def set_day_sides(
        self, household_id: str, plan_id: UUID, day: date, recipe_id: UUID | None, sides: Sequence[DaySide]
    ) -> None:
        """Replace the sides of a leftovers day or a freezer day, picked for the recipe it eats (`recipe_id`). None and
        no sides for a day that eats nothing any more."""
        ...

    async def save_days(self, household_id: str, plan_id: UUID, days: Sequence[PlanDayFields]) -> None:
        """Replace these days of one of the household's plans. Every day must be in the plan's period."""
        ...

    async def cooking_days_around(
        self, household_id: str, plan: StoredPlan, since: date, until: date
    ) -> list[tuple[date, UUID]]:
        """The days from `since` to `until`, both included, that cook a recipe of their own, each with its recipe: the
        plan's own days, and the active plans' (the ended ones too) and hand-added days outside the plan's period. In
        date order, each date once: a day that another plan replaced isn't among them. Neither are leftovers and freezer
        days, which store no recipe."""
        ...


EVENT_KINDS = ("moreServings", "limitedTime", "needLeftovers", "special", "noDinner", "noCooking")


@dataclass(frozen=True)
class EventFields:
    """An event as the household sets it. Only the field of its kind is set. A needLeftovers event has either
    `source_day` or `meal_ids` (from the freezer, in the order given)."""

    day: date
    kind: str
    note: str | None
    servings: int | None = None
    max_minutes: int | None = None
    tag: str | None = None
    source_day: date | None = None
    meal_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True)
class EventMeal:
    """A ready-made meal an event has reserved, as the plan shows it."""

    id: UUID
    recipe_id: UUID
    recipe_name: str
    servings: int


@dataclass(frozen=True)
class StoredEvent(EventFields):
    """An event with its id. `meal_ids` are the reserved meals still in the freezer, and `meals` the same meals."""

    id: UUID = field(kw_only=True)
    meals: tuple[EventMeal, ...] = field(default=(), kw_only=True)

    @property
    def from_freezer(self) -> bool:
        return self.kind == "needLeftovers" and self.source_day is None


class EventRepositoryProtocol(Protocol):
    """Protocol for event data access — implement or mock in tests. Every call is scoped to one household."""

    async def list_between(self, household_id: str, first_day: date, last_day: date) -> list[StoredEvent]:
        """The household's events from `first_day` to `last_day`, both included, by day and then in the order added."""
        ...

    async def get(self, household_id: str, event_id: UUID) -> StoredEvent | None:
        """One of the household's events, or None if it has none with this id."""
        ...

    async def reserved(self, household_id: str, meal_ids: Sequence[UUID] | None = None) -> dict[UUID, StoredEvent]:
        """The event that reserves each of these meals (every reserved meal when `meal_ids` is None), by meal id."""
        ...

    async def create(self, household_id: str, fields: EventFields) -> StoredEvent:
        """Add an event and reserve its meals."""
        ...

    async def update(self, household_id: str, event_id: UUID, fields: EventFields) -> StoredEvent | None:
        """Replace an event and its reserved meals, or return None if the household has none with this id."""
        ...

    async def delete(self, household_id: str, event_id: UUID) -> bool:
        """Delete an event, which frees its meals. False if the household has none with this id."""
        ...

    async def delete_without_meals(self, household_id: str) -> list[date]:
        """Delete the household's freezer events that have no meal left (their planned boxes were dropped), and
        return their days."""
        ...


# ── Calendar entries ─────────────────────────────────────


@dataclass(frozen=True)
class StoredCalendarEntry:
    """An entry the backend wrote to a Google calendar."""

    calendar_id: str
    day: date
    event_id: str
    written_by: str
    content_hash: str


@dataclass(frozen=True)
class PlannedDinner:
    """A dinner of the active plan, for its calendar entry, with its sides' names in the order the plan shows them."""

    day: date
    recipe_id: UUID | None
    recipe_name: str
    side_names: tuple[str, ...] = ()


class CalendarRepositoryProtocol(Protocol):
    """Protocol for the calendar sync's data access — implement or mock in tests. Scoped to one household per call,
    except `households_to_sync`."""

    async def today(self) -> date:
        """Today in Sweden."""
        ...

    async def households_to_sync(self, today: date) -> list[str]:
        """Households with a working dinner calendar, or with entries from today on that may need deleting."""
        ...

    async def planned_dinners(self, household_id: str, since: date) -> list[PlannedDinner]:
        """The active plan's days from `since` on that have a dinner, one per day, in date order."""
        ...

    async def entries(self, household_id: str, since: date) -> list[StoredCalendarEntry]:
        """The entries written for days from `since` on, in every calendar."""
        ...

    async def forget_before(self, household_id: str, day: date) -> None:
        """Forget the entries of days before `day`. They stay in Google, and are never changed again."""
        ...

    async def save_entry(self, household_id: str, entry: StoredCalendarEntry) -> None:
        """Store an entry as written, replacing the row for its calendar and day."""
        ...

    async def forget_entry(self, household_id: str, calendar_id: str, day: date) -> None:
        """Forget an entry: it was deleted from Google, or can't be."""
        ...

    async def set_problem(self, household_id: str, calendar: StoredDinnerCalendar, problem: str) -> None:
        """Mark the household's dinner calendar with a problem, but only while it is still this calendar with this
        writer and no problem: a calendar saved meanwhile is left alone."""
        ...


@dataclass(frozen=True)
class StoredShoppingList:
    """A shopping day's list as stored (032-shopping-lists). `kind` is `big` or `perishables`; `plan_id` is the active
    plan the list belongs to, None for a list made for hand-added dinners."""

    id: UUID
    plan_id: UUID | None
    kind: str
    shopping_day: date
    first_day: date
    last_day: date
    # What each day needed at the last rebuild (040), as `shopping_used.dump_needs` writes it; None before the first.
    needs: Mapping[str, Mapping[str, str]] | None = None


@dataclass(frozen=True)
class StoredShoppingItem:
    """A row of a shopping list. What it shows is `amount` (planned + adjust + used - settled) when that is above 0; a
    row with nothing left is kept, so a rebuild never brings back what was bought. `status` is the API's value. `origin`
    is `recipe`, `side` (a plain ingredient side: no amount, stored as 1 per dinner so that it is bought like any row)
    or `extra`."""

    id: UUID
    list_id: UUID
    ingredient_id: UUID | None
    name: str
    unit: str | None
    store_category_id: UUID | None
    planned: Decimal
    adjust: Decimal
    settled: Decimal
    status: str
    at_home_amount: Decimal | None
    origin: str
    # The part of `settled` that was bought (033): the rest of it was found at home. 0 for rows settled before 033.
    bought: Decimal = Decimal(0)
    # Fresh goods carried from an earlier shop onto this list (#80): its own row, never merged.
    previously_bought: bool = False
    # What is gone of what was bought, found at home or moved to another list (040): eaten, or in the freezer as a pack.
    used: Decimal = Decimal(0)

    @property
    def amount(self) -> Decimal:
        return self.planned + self.adjust + self.used - self.settled


@dataclass(frozen=True)
class StoredShopper:
    """A member shopping a list since it was last settled (034). `done` once they finished it while others were
    still shopping; `name` is their first name (maybe empty)."""

    list_id: UUID
    member_id: str
    name: str
    done: bool


class ShoppingRepositoryProtocol(Protocol):
    """Protocol for shopping list data access — implement or mock in tests. Every call is scoped to one household.

    Lock order: `lock_lists` takes the list rows FOR UPDATE in id order, so a rebuild (which holds the plans lock first)
    and an item write (which takes only list locks) never wait for each other in a circle. Rows are read after the
    locks are taken."""

    async def lock_lists(self, household_id: str, list_ids: Collection[UUID] | None = None) -> list[StoredShoppingList]:
        """The household's lists (all, or the ones in `list_ids` that exist) locked FOR UPDATE, in id order, then
        returned in shopping-day order."""
        ...

    async def lists(self, household_id: str, list_ids: Collection[UUID] | None = None) -> list[StoredShoppingList]:
        """The household's lists (or the ones in `list_ids` that exist) in shopping-day order, without locking."""
        ...

    async def items(self, household_id: str, list_ids: Collection[UUID] | None = None) -> list[StoredShoppingItem]:
        """The rows of the household's lists (or of `list_ids`), shown or not, by name A-Z."""
        ...

    async def create_lists(
        self, household_id: str, lists: Sequence[tuple[UUID, UUID | None, str, date, date, date]]
    ) -> None:
        """Add lists, each (id, plan_id, kind, shopping_day, first_day, last_day)."""
        ...

    async def update_list(
        self,
        household_id: str,
        list_id: UUID,
        plan_id: UUID | None,
        shopping_day: date,
        first_day: date,
        last_day: date,
    ) -> None:
        """Give a list its plan and days (the big list's day moves, its id stays)."""
        ...

    async def set_needs(self, household_id: str, list_id: UUID, needs: Mapping[str, Mapping[str, str]]) -> None:
        """Store what each day needs of the list (040)."""
        ...

    async def delete_lists(self, household_id: str, list_ids: Collection[UUID]) -> None:
        """Delete lists, their rows with them."""
        ...

    async def insert_items(self, household_id: str, items: Sequence[StoredShoppingItem]) -> None:
        """Add rows."""
        ...

    async def add_extra(self, household_id: str, item: StoredShoppingItem) -> bool:
        """Add an extra row unless the household already has a row with that id (on any list): False then, and
        nothing is written."""
        ...

    async def has_store_category(self, household_id: str, category_id: UUID) -> bool:
        """Whether the household has the store category."""
        ...

    async def update_item(self, household_id: str, item_id: UUID, **fields: object) -> None:
        """Set the given columns of a row (planned, adjust, settled, used, status, at_home_amount, list_id, name, unit,
        store_category_id)."""
        ...

    async def delete_items(self, household_id: str, item_ids: Collection[UUID]) -> None:
        """Delete rows."""
        ...

    async def shoppers(self, household_id: str, list_ids: Collection[UUID] | None = None) -> list[StoredShopper]:
        """The shoppers of the household's lists (or of `list_ids`), in the order they started."""
        ...

    async def add_shopper(self, household_id: str, list_id: UUID, member_id: str, name: str) -> None:
        """Add the member as a shopper who is still shopping. The caller holds the list's lock and has seen no row."""
        ...

    async def set_shopper_done(self, household_id: str, list_id: UUID, member_id: str, done: bool) -> None:
        """Mark a shopper done or still shopping."""
        ...

    async def delete_shoppers(self, household_id: str, list_id: UUID) -> None:
        """Remove every shopper of the list (it was settled)."""
        ...

    async def households_to_rebuild(self, today: date) -> list[str]:
        """Households whose lists may need a rebuild: those with an active plan from today on, or lists."""
        ...
