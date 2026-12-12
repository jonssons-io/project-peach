"""SQLAlchemy ORM models. The schema itself is owned by Liquibase (liquibase/changelog/)."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    Uuid,
    func,
)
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
    big_shopping_day: Mapped[str] = mapped_column(Text, nullable=False)
    weekly_shopping_day: Mapped[str] = mapped_column(Text, nullable=False)
    always_make_leftovers: Mapped[bool] = mapped_column(Boolean, nullable=False)
    pack_tolerance_percent: Mapped[int] = mapped_column(Integer, nullable=False)
    default_servings: Mapped[int] = mapped_column(Integer, nullable=False)
    dinner_calendar_id: Mapped[str | None] = mapped_column(Text)
    dinner_calendar_name: Mapped[str | None] = mapped_column(Text)
    dinner_calendar_color_id: Mapped[str | None] = mapped_column(Text)
    dinner_calendar_connected_by: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class StoreCategory(Base):
    """A household's store category, such as Chark (005-ingredients). Names are unique per household (swedish_ci)."""

    __tablename__ = "store_categories"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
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
    """An ingredient on a household's list (005-ingredients, 006-protein-families). Names are unique per household."""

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


class Plan(Base):
    """A household's dinner plan for a period, a draft or active (010-plans). At most one draft per household."""

    __tablename__ = "plans"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.gen_random_uuid())
    household_id: Mapped[str] = mapped_column(Text, ForeignKey("households.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    first_day: Mapped[date] = mapped_column(Date, nullable=False)
    last_day: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PlanDay(Base):
    """
    One day of a plan (010-plans). Its dinner is recipe_id, recipe_name and servings, or all null for no dinner.
    recipe_id alone is null on a past day whose recipe was deleted (ON DELETE SET NULL (recipe_id)).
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
    servings: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
