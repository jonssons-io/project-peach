"""IngredientLineService: lines read, matched to the household's ingredients and converted to their base unit."""

import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.generated.models import BaseUnit
from app.recipe_reader import ReadLine
from app.repositories.protocols import StoredIngredient
from app.services.ingredient_lines import IngredientLineService

HOUSEHOLD = "org_1"


def _ingredient(name: str, base_unit: BaseUnit) -> StoredIngredient:
    return StoredIngredient(
        id=uuid.uuid4(),
        name=name,
        store_category_id=uuid.uuid4(),
        base_unit=base_unit,
        fresh=True,
        can_be_frozen=False,
        freezer_mode=None,
        thaw_days_ahead=None,
        is_protein=False,
        protein_family_id=None,
    )


FALUKORV = _ingredient("Falukorv", BaseUnit.G)
GRADDE = _ingredient("Matlagningsgrädde", BaseUnit.ML)
LOK = _ingredient("Lök", BaseUnit.PIECES)
KRUSSADE = _ingredient("Krossade tomater", BaseUnit.G)
SALT = _ingredient("Salt", BaseUnit.G)
MAJS = _ingredient("Majs", BaseUnit.PIECES)
EGG = _ingredient("Ägg", BaseUnit.PIECES)
PEPPAR = _ingredient("Peppar", BaseUnit.G)


@pytest.fixture
def repo():
    repo = MagicMock()
    repo.list_for_household = AsyncMock(return_value=[FALUKORV, GRADDE, LOK, KRUSSADE, SALT, MAJS, EGG, PEPPAR])
    return repo


@pytest.fixture
def service(repo):
    return IngredientLineService(repo)


async def _one(service, text: str, *, heading: bool = False):
    return (await service.draft_lines(HOUSEHOLD, [ReadLine(text, heading)]))[0]


async def test_a_matched_line_in_the_same_kind_of_unit_has_an_amount(service, repo):
    line = await _one(service, "500 g falukorv")

    assert line.ingredient_id == FALUKORV.id
    assert line.name == "falukorv"
    assert line.measured.amount == 500 and line.measured.unit == BaseUnit.G
    assert line.amount == 500
    assert line.flagged is False
    repo.list_for_household.assert_awaited_once_with(HOUSEHOLD)


async def test_volume_units_convert_to_millilitres(service):
    line = await _one(service, "2½ dl matlagningsgrädde")

    assert line.ingredient_id == GRADDE.id and line.amount == 250 and line.flagged is False


async def test_weight_units_convert_to_grams(service):
    assert (await _one(service, "1 kg falukorv")).amount == 1000


async def test_a_count_with_no_unit_is_pieces_for_a_pieces_ingredient(service):
    line = await _one(service, "2 gula lökar, finhackade")

    assert line.ingredient_id == LOK.id and line.amount == 2 and line.unit == "pieces"


async def test_another_kind_of_unit_leaves_the_amount_empty_and_flags_the_line(service):
    line = await _one(service, "200 g matlagningsgrädde")  # grams of an ingredient kept in millilitres

    assert line.ingredient_id == GRADDE.id
    assert line.measured.amount == 200 and line.measured.unit == BaseUnit.G
    assert line.amount is None and line.flagged is True


@pytest.mark.parametrize("text", ["2 dl falukorv", "2 st falukorv", "2 msk ägg", "100 g ägg"])
async def test_nothing_is_converted_between_kinds(service, text):
    line = await _one(service, text)

    assert line.ingredient_id is not None
    assert line.amount is None and line.flagged is True


async def test_a_pack_with_a_size_gives_grams(service):
    line = await _one(service, "2 förp krossade tomater (à 400 g)")

    assert line.ingredient_id == KRUSSADE.id
    assert line.measured.amount == 800 and line.measured.unit == BaseUnit.G
    assert line.amount == 800


async def test_a_pack_size_never_becomes_pieces(service):
    line = await _one(service, "2 burkar majs")  # no size, and majs is counted in pieces

    assert line.ingredient_id == MAJS.id
    assert line.measured is None and line.amount is None and line.flagged is True


async def test_a_pack_with_a_size_of_another_kind_than_the_ingredient_is_flagged(service):
    line = await _one(service, "2 burkar majs (à 300 g)")

    assert line.measured.amount == 600 and line.amount is None and line.flagged is True


async def test_a_line_with_no_quantity_is_matched_but_flagged(service):
    line = await _one(service, "salt")

    assert line.ingredient_id == SALT.id
    assert line.quantity is None and line.unit is None and line.measured is None
    assert line.amount is None and line.flagged is True


async def test_an_unknown_ingredient_has_no_match_and_creates_nothing(service, repo):
    line = await _one(service, "1 dl hackad körvel")

    assert line.ingredient_id is None and line.amount is None and line.flagged is True
    assert line.name == "hackad körvel"
    repo.create.assert_not_called()


async def test_the_original_text_is_kept(service):
    text = "2 dl Arla Köket® Matlagningsgrädde (ekologisk), kall"

    line = await _one(service, text)

    assert line.text == text
    assert line.name == "Matlagningsgrädde"
    assert line.ingredient_id == GRADDE.id


async def test_a_heading_has_nothing_but_its_text_and_is_not_flagged(service):
    line = await _one(service, "Servering", heading=True)

    assert line.model_dump() == {
        "text": "Servering",
        "heading": True,
        "name": None,
        "quantity": None,
        "unit": None,
        "approximate": False,
        "measured": None,
        "ingredient_id": None,
        "amount": None,
        "flagged": False,
    }


async def test_a_household_with_no_ingredients_matches_nothing(service, repo):
    repo.list_for_household.return_value = []

    line = await _one(service, "500 g falukorv")

    assert line.ingredient_id is None and line.amount is None and line.flagged is True
    assert line.measured.amount == 500  # the client converts it when the user picks or adds an ingredient


async def test_the_ingredients_are_read_once_for_all_lines(service, repo):
    lines = [ReadLine("500 g falukorv", False), ReadLine("salt", False), ReadLine("Sås", True)]

    drafts = await service.draft_lines(HOUSEHOLD, lines)

    assert [d.text for d in drafts] == ["500 g falukorv", "salt", "Sås"]
    repo.list_for_household.assert_awaited_once()


async def test_pasted_text_is_one_draft_per_non_blank_line_in_order(service):
    text = "  500 g   falukorv \n\n  \r\nSås:\n2 dl matlagningsgrädde\n"

    drafts = await service.parse_text(HOUSEHOLD, text)

    assert [d.text for d in drafts] == ["500 g falukorv", "Sås", "2 dl matlagningsgrädde"]
    assert [d.heading for d in drafts] == [False, True, False]
    assert drafts[0].amount == 500 and drafts[2].amount == 200


async def test_a_pasted_line_with_no_quantity_ending_in_a_colon_or_a_heading_word_is_a_heading(service):
    drafts = await service.parse_text(HOUSEHOLD, "Till servering\nTill såsen:\n1 dl grädde")

    assert [d.heading for d in drafts] == [True, True, False]
    assert drafts[1].text == "Till såsen"


async def test_pasted_lines_longer_than_the_contract_allows_are_cut(service):
    drafts = await service.parse_text(HOUSEHOLD, "1 dl " + "a" * 600)

    assert len(drafts[0].text) == 500


@pytest.mark.parametrize("text", ["", "   ", "\n\n \n"])
async def test_no_line_at_all_is_422(service, text):
    with pytest.raises(HTTPException) as caught:
        await service.parse_text(HOUSEHOLD, text)

    assert caught.value.status_code == 422


async def test_more_than_a_hundred_lines_is_422_and_a_hundred_is_fine(service):
    assert len(await service.parse_text(HOUSEHOLD, "\n".join(["salt"] * 100))) == 100

    with pytest.raises(HTTPException) as caught:
        await service.parse_text(HOUSEHOLD, "\n".join(["salt"] * 101))

    assert caught.value.status_code == 422


@pytest.mark.parametrize("text", ["salt och peppar", "Salt och svartpeppar", "salt, peppar", "1 tsk salt samt peppar"])
async def test_a_line_naming_several_ingredients_gets_no_suggestion_and_keeps_all_in_the_name(service, text):
    line = await _one(service, text)

    assert line.ingredient_id is None and line.amount is None and line.flagged is True
    assert "peppar" in line.name.lower() and "salt" in line.name.lower()
    assert line.text == text


async def test_a_note_after_a_comma_still_matches(service):
    line = await _one(service, "500 g falukorv, skivad")

    assert line.ingredient_id == FALUKORV.id and line.amount == 500


async def test_a_pack_size_after_the_name_gives_the_amount(service):
    line = await _one(service, "1 burk krossade tomater 400 g")

    assert line.ingredient_id == KRUSSADE.id and line.amount == 400 and line.name == "krossade tomater"
