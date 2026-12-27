"""SQLAlchemy ORM models. The schema itself is owned by Liquibase (liquibase/changelog/)."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    Numeric,
    SmallInteger,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for all models."""


class AppStatus(Base):
    """Walking-skeleton status row, seeded by changeset 001-app-status."""

    __tablename__ = "app_status"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)


class Household(Base):
    """
    A household, keyed by its Clerk organization id. Created by the API on its first request (002-households), and
    deleted with everything it owns when Clerk reports its organization deleted (009-delete-household-cascade).
    """

    __tablename__ = "households"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PushSubscription(Base):
    """A device's web push subscription (003-push-subscriptions). Unique on `endpoint`."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[str] = mapped_column(Text, nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    p256dh: Mapped[str] = mapped_column(Text, nullable=False)
    auth: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class HouseholdSettings(Base):
    """A household's global settings (004-global-settings). One row per household, written whole by the API."""

    __tablename__ = "household_settings"

    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), primary_key=True)
    max_cooking_minutes_monday: Mapped[int | None] = mapped_column(Integer)
    max_cooking_minutes_tuesday: Mapped[int | None] = mapped_column(Integer)
    max_cooking_minutes_wednesday: Mapped[int | None] = mapped_column(Integer)
    max_cooking_minutes_thursday: Mapped[int | None] = mapped_column(Integer)
    max_cooking_minutes_friday: Mapped[int | None] = mapped_column(Integer)
    max_cooking_minutes_saturday: Mapped[int | None] = mapped_column(Integer)
    max_cooking_minutes_sunday: Mapped[int | None] = mapped_column(Integer)
    protein_gap_days: Mapped[int] = mapped_column(Integer, nullable=False)
    protein_family_gap_days: Mapped[int] = mapped_column(Integer, nullable=False)
    recipe_gap_days: Mapped[int] = mapped_column(Integer, nullable=False)
    favourite_recipe_gap_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("14"))
    big_shopping_day: Mapped[str] = mapped_column(Text, nullable=False)
    weekly_shopping_day: Mapped[str] = mapped_column(Text, nullable=False)
    always_make_leftovers: Mapped[bool] = mapped_column(Boolean, nullable=False)
    pack_tolerance_percent: Mapped[int] = mapped_column(Integer, nullable=False)
    default_servings: Mapped[int] = mapped_column(Integer, nullable=False)
    dinner_calendar_id: Mapped[str | None] = mapped_column(Text)
    dinner_calendar_name: Mapped[str | None] = mapped_column(Text)
    dinner_calendar_color_id: Mapped[str | None] = mapped_column(Text)
    dinner_calendar_connected_by: Mapped[str | None] = mapped_column(Text)
    dinner_calendar_problem: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class StoreCategory(Base):
    """A household's store category, such as Chark (005-ingredients). Names are unique per household (swedish_ci).

    position is its place in the household's store order, 1..n (015-store-category-order).
    """

    __tablename__ = "store_categories"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class UsualItem(Base):
    """A household's usual item (026-usual-items). The id is the client's, so the key includes the household."""

    __tablename__ = "usual_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["store_category_id", "household_id"],
            ["store_categories.id", "store_categories.household_id"],
            name="usual_items_store_category_fkey",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    store_category_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    unit: Mapped[str | None] = mapped_column(Text, nullable=True)  # 028-usual-item-unit: g, ml, pieces or NULL
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ProteinFamily(Base):
    """A household's protein family, such as Fläsk (006-protein-families). Names are unique per household."""

    __tablename__ = "protein_families"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    emoji: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Ingredient(Base):
    """An ingredient on a household's list (005-ingredients, 006-protein-families). Names are unique per household.

    fresh and can_be_frozen are never both true (018-ingredient-fresh-or-freezable).
    """

    __tablename__ = "ingredients"
    __table_args__ = (
        ForeignKeyConstraint(
            ["store_category_id", "household_id"], ["store_categories.id", "store_categories.household_id"]
        ),
        ForeignKeyConstraint(
            ["protein_family_id", "household_id"],
            ["protein_families.id", "protein_families.household_id"],
            name="ingredients_protein_family_fkey",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    store_category_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    base_unit: Mapped[str] = mapped_column(Text, nullable=False)
    fresh: Mapped[bool] = mapped_column(Boolean, nullable=False)
    can_be_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False)
    freezer_mode: Mapped[str | None] = mapped_column(Text, nullable=True)
    thaw_days_ahead: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    is_protein: Mapped[bool] = mapped_column(Boolean, nullable=False)
    protein_family_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class FreezerPack(Base):
    """A pack in a household's freezer (008-freezer-packs). Its ingredient is in the same household."""

    __tablename__ = "freezer_packs"
    __table_args__ = (
        ForeignKeyConstraint(["ingredient_id", "household_id"], ["ingredients.id", "ingredients.household_id"]),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    ingredient_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    # The day in Europe/Stockholm, set by the database's default.
    added_on: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    # How much of the size the shopping lists have compared with what was bought; 040-shopping-used-up.
    counted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class FreezerPackDeduction(Base):
    """What a day of the active plan took of a freezer pack (031-stash-deduction). The pack's size is what it was when
    added; what is left of it is the size minus its rows."""

    __tablename__ = "freezer_pack_deductions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plan_id", "household_id"],
            ["plans.id", "plans.household_id"],
            name="freezer_pack_deductions_plan_fkey",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["pack_id", "household_id"],
            ["freezer_packs.id", "freezer_packs.household_id"],
            name="freezer_pack_deductions_pack_fkey",
            ondelete="CASCADE",
        ),
    )

    plan_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    pack_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    # The dinner the rows were taken for (recipe, servings and side): a day whose dinner changed puts them back.
    signature: Mapped[str] = mapped_column(Text, nullable=False)


class ShoppingList(Base):
    """One shopping day's list of the household's active plan (032-shopping-lists)."""

    __tablename__ = "shopping_lists"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plan_id", "household_id"],
            ["plans.id", "plans.household_id"],
            name="shopping_lists_plan_fkey",
            ondelete="SET NULL",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), primary_key=True)
    plan_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)  # NULL: not the plan's own (hand-added dinners)
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # big or perishables
    shopping_day: Mapped[date] = mapped_column(Date, nullable=False)
    first_day: Mapped[date] = mapped_column(Date, nullable=False)  # the first dinner day the list buys for
    last_day: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    # What each day needed at the last rebuild; NULL for a list from before 040-shopping-used-up.
    needs: Mapped[dict[str, dict[str, str]] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)


class ShoppingItem(Base):
    """A row of a shopping list (032-shopping-lists). What it shows is planned + adjust + used - settled."""

    __tablename__ = "shopping_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["list_id", "household_id"],
            ["shopping_lists.id", "shopping_lists.household_id"],
            name="shopping_items_list_fkey",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["ingredient_id", "household_id"],
            ["ingredients.id", "ingredients.household_id"],
            name="shopping_items_ingredient_fkey",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), primary_key=True)
    list_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    ingredient_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str | None] = mapped_column(Text, nullable=True)
    store_category_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    planned: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, server_default=text("0"))
    adjust: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, server_default=text("0"))
    settled: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, server_default=text("0"))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="toBuy")
    at_home_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    origin: Mapped[str] = mapped_column(Text, nullable=False, server_default="recipe")
    # The part of `settled` that was bought (basket at finish), not found at home; 033-changes-after-shopping.
    bought: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, server_default=text("0"))
    previously_bought: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # What is gone of it: eaten, or in the freezer as a pack; 040-shopping-used-up.
    used: Mapped[Decimal] = mapped_column(Numeric(14, 4), nullable=False, server_default=text("0"))


class ShoppingShopper(Base):
    """A member who is shopping a list since it was last settled (034-shopping-shoppers)."""

    __tablename__ = "shopping_shoppers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["list_id", "household_id"],
            ["shopping_lists.id", "shopping_lists.household_id"],
            name="shopping_shoppers_list_fkey",
            ondelete="CASCADE",
        ),
    )

    list_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    member_id: Mapped[str] = mapped_column(Text, primary_key=True)  # the Clerk user id
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    done: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("clock_timestamp()")
    )


class Recipe(Base):
    """A household's recipe (007-recipes). Names are unique per household (swedish_ci)."""

    __tablename__ = "recipes"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    servings: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    cooking_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    leftover_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    freezable: Mapped[bool] = mapped_column(Boolean, nullable=False)
    emoji: Mapped[str | None] = mapped_column(Text, nullable=True)
    favourite: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    is_side: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class RecipeLine(Base):
    """One ingredient of a recipe and its total amount for the base servings (007-recipes), in typed order."""

    __tablename__ = "recipe_lines"
    __table_args__ = (
        ForeignKeyConstraint(
            ["recipe_id", "household_id"],
            ["recipes.id", "recipes.household_id"],
            name="recipe_lines_recipe_fkey",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["ingredient_id", "household_id"],
            ["ingredients.id", "ingredients.household_id"],
            name="recipe_lines_ingredient_fkey",
        ),
    )

    recipe_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    ingredient_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    # The household's chosen main protein (010-recipe-tags-and-main-protein): at most one line per recipe.
    is_main_protein: Mapped[bool] = mapped_column(Boolean, nullable=False)


class RecipeSpecialTag(Base):
    """One of a recipe's special tags, in typed order (010). Unique within the recipe (swedish_ci)."""

    __tablename__ = "recipe_special_tags"
    __table_args__ = (
        ForeignKeyConstraint(
            ["recipe_id", "household_id"],
            ["recipes.id", "recipes.household_id"],
            name="recipe_special_tags_recipe_fkey",
            ondelete="CASCADE",
        ),
    )

    recipe_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    tag: Mapped[str] = mapped_column(Text, nullable=False)


class RecipeSide(Base):
    """One side of a main: an ingredient or a side recipe (011-recipe-sides), in the order sent. It is always served,
    or one of those the planner varies between, with an amount (an ingredient) or servings (a side recipe) for the
    main's base servings (036-several-sides).

    recipe_is_side and side_is_side are constants that take part in the composite foreign keys to recipes, so the
    main is always a main and a side recipe always a side. The database fills them in.
    """

    __tablename__ = "recipe_sides"
    __table_args__ = (
        ForeignKeyConstraint(
            ["recipe_id", "household_id", "recipe_is_side"],
            ["recipes.id", "recipes.household_id", "recipes.is_side"],
            name="recipe_sides_recipe_fkey",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["ingredient_id", "household_id"],
            ["ingredients.id", "ingredients.household_id"],
            name="recipe_sides_ingredient_fkey",
        ),
        ForeignKeyConstraint(
            ["side_recipe_id", "household_id", "side_is_side"],
            ["recipes.id", "recipes.household_id", "recipes.is_side"],
            name="recipe_sides_side_recipe_fkey",
            ondelete="CASCADE",
        ),
    )

    recipe_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    recipe_is_side: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    ingredient_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    side_recipe_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    side_is_side: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    always: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # Null for as many servings as the main's.
    servings: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    # Null only for an ingredient saved before sides had amounts.
    amount: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)


class FreezerMeal(Base):
    """A ready-made meal (one box) in a household's freezer (012-freezer-meals). Its recipe is in the same household."""

    __tablename__ = "freezer_meals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["recipe_id", "household_id"], ["recipes.id", "recipes.household_id"], name="freezer_meals_recipe_fkey"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    recipe_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    servings: Mapped[int] = mapped_column(Integer, nullable=False)
    # The day in Europe/Stockholm, set by the database's default.
    added_on: Mapped[date] = mapped_column(Date, nullable=False)
    # A planned box: the plan day that cooks and freezes it, which is also its added_on (024-leftover-days).
    planned_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The day the box was eaten (031-stash-deduction): the row stays so the day that ate it keeps its meals.
    eaten_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class JoinLink(Base):
    """
    A household's join link (013-join-links): at most one per household. Only the SHA-256 of its token is stored. It
    works until `expires_at`, and only until it is used (`used_at` and `used_by_user_id`, set together).
    """

    __tablename__ = "join_links"
    __table_args__ = (
        CheckConstraint("octet_length(token_hash) = 32", name="join_links_token_hash_check"),
        CheckConstraint("expires_at > created_at", name="join_links_expires_after_created"),
        CheckConstraint("(used_at IS NULL) = (used_by_user_id IS NULL)", name="join_links_used_together"),
    )

    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), primary_key=True)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, unique=True)
    created_by_user_id: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    used_by_user_id: Mapped[str | None] = mapped_column(Text, nullable=True)


class Plan(Base):
    """A household's dinner plan for a period, a draft or active (014-plans). At most one draft per household."""

    __tablename__ = "plans"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    first_day: Mapped[date] = mapped_column(Date, nullable=False)
    last_day: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # A draft's choice for the active plan's days after its last day (023): kept (true) or deleted at confirm.
    keep_later_dinners: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    # A draft's choice for the hand-added dinners in its period (030): kept (true) or replaced at confirm.
    keep_hand_added_dinners: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))


class PlanDay(Base):
    """
    One day of a plan (014-plans). Its dinner is recipe_id, recipe_name and servings, or all null for no dinner. A
    leftovers day from an earlier day has servings only: its own, which the day it eats from is cooked bigger by.
    recipe_id alone is null on a past day whose recipe was deleted (ON DELETE SET NULL (recipe_id)). Its sides are
    PlanDaySide rows.
    """

    __tablename__ = "plan_days"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plan_id", "household_id"],
            ["plans.id", "plans.household_id"],
            name="plan_days_plan_fkey",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["recipe_id", "household_id"],
            ["recipes.id", "recipes.household_id"],
            name="plan_days_recipe_fkey",
        ),
    )

    plan_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    recipe_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    recipe_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    servings: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The planner's No suitable option flag (017): the API's SlotRule objects, or null when the day isn't flagged.
    no_suitable_reasons: Mapped[list[dict[str, object]] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    # Emptied by hand (021): stays empty when proposed again, until a dinner is placed there by hand.
    emptied_by_hand: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # A draft's day copied from a hand-added day when it was started (030).
    from_hand: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    copy_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # A leftovers day the planner made eats from this earlier day, and stores only its own servings (024-leftover-days).
    leftovers_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    # A cooking day's extra servings that go to the freezer (024-leftover-days).
    extra_freezer_servings: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The recipe a leftovers day's or a freezer day's sides were picked for (037-leftovers-per-side). The sides count
    # only while the day eats that recipe. Null on every other day, and until they are picked.
    sides_recipe_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    # A dinner planned before 037 makes its sides for the extra that goes to the freezer too, until that extra changes.
    sides_for_freezer: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class PlanDaySide(Base):
    """One side of a planned dinner (036-several-sides), or of a leftovers day or a freezer day (037): an ingredient or
    a side recipe. Shown only while it is one of the sides (RecipeSide) of the recipe the day cooks or eats, which also
    has its amount and its place in the order. The row goes with its day, and follows it into another plan."""

    __tablename__ = "plan_day_sides"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plan_id", "day", "household_id"],
            ["plan_days.plan_id", "plan_days.day", "plan_days.household_id"],
            name="plan_day_sides_day_fkey",
            ondelete="CASCADE",
            onupdate="CASCADE",
        ),
        ForeignKeyConstraint(
            ["ingredient_id", "household_id"],
            ["ingredients.id", "ingredients.household_id"],
            name="plan_day_sides_ingredient_fkey",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["side_recipe_id", "household_id"],
            ["recipes.id", "recipes.household_id"],
            name="plan_day_sides_side_recipe_fkey",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    plan_id: Mapped[UUID] = mapped_column(Uuid, nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    ingredient_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    side_recipe_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    # The day eats the side as leftovers from its cooking day (037-leftovers-per-side). False when the day makes it.
    leftovers: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class Event(Base):
    """An event on a household's day, which the planner follows (019-events). Only its kind's column is set."""

    __tablename__ = "events"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    servings: Mapped[int | None] = mapped_column(Integer, nullable=True)
    max_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tag: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_day: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class EventFreezerMeal(Base):
    """A ready-made meal reserved by a needLeftovers event, in the event's order (019-events)."""

    __tablename__ = "event_freezer_meals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["event_id", "household_id"],
            ["events.id", "events.household_id"],
            name="event_freezer_meals_event_fkey",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["freezer_meal_id", "household_id"],
            ["freezer_meals.id", "freezer_meals.household_id"],
            name="event_freezer_meals_meal_fkey",
            ondelete="CASCADE",
        ),
    )

    event_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    freezer_meal_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, unique=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)


class PlanDayFreezerMeal(Base):
    """A ready-made meal a plan day reserves because the planner gave it ready-made meals (027-planner-freezer-days).
    There is no foreign key to the day: the repository keeps the rows in step with the days it writes."""

    __tablename__ = "plan_day_freezer_meals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["plan_id", "household_id"],
            ["plans.id", "plans.household_id"],
            name="plan_day_freezer_meals_plan_fkey",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["freezer_meal_id", "household_id"],
            ["freezer_meals.id", "freezer_meals.household_id"],
            name="plan_day_freezer_meals_meal_fkey",
            ondelete="CASCADE",
        ),
    )

    plan_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    freezer_meal_id: Mapped[UUID] = mapped_column(Uuid, nullable=False, unique=True)
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)


class CalendarEntry(Base):
    """An entry the backend wrote to a Google calendar (022-calendar-entries): one per household, calendar and day."""

    __tablename__ = "calendar_entries"

    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), primary_key=True)
    calendar_id: Mapped[str] = mapped_column(Text, primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    event_id: Mapped[str] = mapped_column(Text, nullable=False)
    written_by: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ThawReminderPreference(Base):
    """Whether a user gets thaw reminder pushes (025-thaw-reminders). No row means on."""

    __tablename__ = "thaw_reminder_preferences"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ThawReminder(Base):
    """A thaw reminder moment armed for a household (025-thaw-reminders). `sent_at` is set by whoever sends it."""

    __tablename__ = "thaw_reminders"

    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), primary_key=True)
    moment: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class FreezerReminderPreference(Base):
    """Whether a user gets the monthly freezer reminder (041-freezer-reminders). No row means on."""

    __tablename__ = "freezer_reminder_preferences"

    user_id: Mapped[str] = mapped_column(Text, primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class FreezerReminder(Base):
    """A month a household's freezer reminder is taken care of (041-freezer-reminders). Whoever inserts it sends it."""

    __tablename__ = "freezer_reminders"

    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), primary_key=True)
    month: Mapped[date] = mapped_column(Date, primary_key=True)  # its first day
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
