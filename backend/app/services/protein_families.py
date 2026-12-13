"""Protein family service — the household's own protein families, such as Fläsk."""

from __future__ import annotations

from uuid import UUID

import regex

from app.generated.models import ProblemCode, ProteinFamily, ProteinFamilyInput
from app.repositories.protocols import (
    InUseError,
    ProteinFamilyFields,
    ProteinFamilyRepositoryProtocol,
    StoredProteinFamily,
)
from app.services.calendar_trigger import CalendarSyncTriggerProtocol, NoCalendarSync
from app.services.errors import conflict, not_found, save_named, unprocessable
from app.services.household import Household

NOT_FOUND = "Protein family not found."
IN_USE = "Ingredients are in this protein family. Move them to another family first."

# One user-perceived character (an extended grapheme cluster) that is an emoji, the frontend's isSingleEmoji rule.
_GRAPHEME = regex.compile(r"\X")
_PICTOGRAPHIC = regex.compile(r"\p{Extended_Pictographic}")


def is_single_emoji(value: str) -> bool:
    """True for exactly one emoji, including one joined from several code points (🧑‍🍳) or with a skin tone.

    Flags made of regional indicators (🇸🇪) and keycaps (1️⃣) aren't pictographic, so they are refused, as the frontend
    refuses them.
    """
    return _GRAPHEME.fullmatch(value) is not None and _PICTOGRAPHIC.search(value) is not None


def _model(stored: StoredProteinFamily) -> ProteinFamily:
    return ProteinFamily(id=stored.id, name=stored.name, emoji=stored.emoji)


def _duplicate(name: str) -> str:
    return f"A protein family named {name} already exists."


def _fields(body: ProteinFamilyInput) -> ProteinFamilyFields:
    if not is_single_emoji(body.emoji):
        raise unprocessable("emoji must be exactly one emoji.")
    return ProteinFamilyFields(name=body.name, emoji=body.emoji)


class ProteinFamilyService:
    def __init__(
        self, repo: ProteinFamilyRepositoryProtocol, *, calendar_sync: CalendarSyncTriggerProtocol | None = None
    ) -> None:
        self._repo = repo
        self._calendar_sync = calendar_sync or NoCalendarSync()

    async def list(self, household: Household) -> list[ProteinFamily]:
        return [_model(stored) for stored in await self._repo.list_for_household(household.id)]

    async def create(self, household: Household, body: ProteinFamilyInput) -> ProteinFamily:
        fields = _fields(body)
        stored = await save_named(self._repo.create(household.id, fields), duplicate=_duplicate(fields.name))
        return _model(stored)

    async def update(self, household: Household, protein_family_id: UUID, body: ProteinFamilyInput) -> ProteinFamily:
        fields = _fields(body)
        stored = await save_named(
            self._repo.update(household.id, protein_family_id, fields),
            duplicate=_duplicate(fields.name),
            missing=NOT_FOUND,
        )
        # Its emoji is the default emoji of its recipes' calendar entries.
        self._calendar_sync.wake(household.id)
        return _model(stored)

    async def delete(self, household: Household, protein_family_id: UUID) -> None:
        try:
            deleted = await self._repo.delete(household.id, protein_family_id)
        except InUseError:
            raise conflict(IN_USE, code=ProblemCode.IN_USE) from None
        if not deleted:
            raise not_found(NOT_FOUND)
