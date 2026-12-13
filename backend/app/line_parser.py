"""Reading one Swedish ingredient line (`2½ dl Arla Köket® matlagningsgrädde, kall`) into quantity, unit and name.

Pure rules, no AI and no database. The line's quantity, unit, pack size, `ca`/`ev` and name come out; matching the name
to the household's ingredients is app/ingredient_matcher.py, and turning the result into the contract's
`IngredientLineDraft` is app/services/ingredient_lines.py.

What a line looks like (from the saved pages of ICA, Köket and Arla, and pasted lists):
  quantity  `2`, `0,5`, `1/2`, `2 1/2`, `½`, `2½`, a range `700-900` (its upper value, so a recipe never comes up short)
  unit      `g kg ml cl dl l krm tsk msk st förp burk klyfta kruka tärning port` and their plural and long forms
  pack size `(à 400 g)`, `[à 400 g]`, `à 400 g` or, after a pack or can, `(400 g)`
  noise     `ca`/`ev` first (approximate), `®`/`™` brands, `(notes)`, `, notes`, `X eller Y` (keeps X), `till stekning`
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

from app.generated.models import BaseUnit, ReadUnit

MAX_AMOUNT = 100000.0

_FRACTIONS = {
    "¼": Fraction(1, 4),
    "½": Fraction(1, 2),
    "¾": Fraction(3, 4),
    "⅓": Fraction(1, 3),
    "⅔": Fraction(2, 3),
    "⅛": Fraction(1, 8),
}
_VULGAR = "".join(_FRACTIONS)

# One number: `2 1/2`, `2½`, `1/2`, `½`, `0,5`, `0.5`, `2`. Longest forms first.
_NUMBER = rf"(?:\d{{1,3}}(?: \d{{3}})+(?![\d/])|\d+\s+\d+/\d+|\d+\s?[{_VULGAR}]|\d+/\d+|[{_VULGAR}]|\d+(?:[.,]\d+)?)"
_DASH = r"\s*[-–—]\s*"
_QUANTITY = re.compile(rf"^(?P<first>{_NUMBER})(?:{_DASH}(?P<last>{_NUMBER}))?(?![\d/,.]\d)")
_APPROX = re.compile(r"^(?:ca|cirka|ev|evt|eventuellt)\.?(?=\s|\d|$)", re.IGNORECASE)

# What a unit word reads as. A word that is not here is not a unit, and is part of the name.
_UNITS: dict[str, ReadUnit] = {
    **dict.fromkeys(("g", "gr", "gram"), ReadUnit.G),
    **dict.fromkeys(("kg", "kilo"), ReadUnit.KG),
    **dict.fromkeys(("ml", "milliliter"), ReadUnit.ML),
    **dict.fromkeys(("cl", "centiliter"), ReadUnit.ML),  # read as ml, see _CENTILITRE
    **dict.fromkeys(("dl", "deciliter"), ReadUnit.DL),
    **dict.fromkeys(("l", "liter"), ReadUnit.L),
    **dict.fromkeys(("krm", "kryddmått"), ReadUnit.KRM),
    **dict.fromkeys(("tsk", "tesked", "teskedar"), ReadUnit.TSK),
    **dict.fromkeys(("msk", "matsked", "matskedar"), ReadUnit.MSK),
    **dict.fromkeys(("st", "styck", "stycken"), ReadUnit.PIECES),
    **dict.fromkeys(("förp", "förpackning", "förpackningar", "paket", "pkt", "påse", "påsar"), ReadUnit.PACK),
    **dict.fromkeys(("burk", "burkar", "konserv", "konserver"), ReadUnit.CAN),
    **dict.fromkeys(("klyfta", "klyftor"), ReadUnit.CLOVE),
    **dict.fromkeys(("kruka", "krukor"), ReadUnit.POT),
    **dict.fromkeys(("tärning", "tärningar"), ReadUnit.CUBE),
    **dict.fromkeys(("port", "portion", "portioner"), ReadUnit.PORTION),
}
_CENTILITRE = frozenset({"cl", "centiliter"})

# Count words that are not units the contract knows (`1 knippe persilja`). They are not part of the ingredient's name,
# but the line has no amount in a base unit: its `measured` is null, so the user fills it in.
_COUNT_WORDS = frozenset(
    {
        "knippe", "knippen", "näve", "nävar", "nypa", "nypor", "skiva", "skivor", "kvist", "kvistar", "stjälk",
        "stjälkar", "blad", "bit", "bitar", "flaska", "flaskor", "kopp", "koppar", "lite", "litet", "liten",
    }
)  # fmt: skip

# Millilitres in a unit that is a volume, and grams in one that is a weight.
_ML = {
    ReadUnit.ML: 1.0,
    ReadUnit.DL: 100.0,
    ReadUnit.L: 1000.0,
    ReadUnit.MSK: 15.0,
    ReadUnit.TSK: 5.0,
    ReadUnit.KRM: 1.0,
}
_GRAMS = {ReadUnit.G: 1.0, ReadUnit.KG: 1000.0}
_PIECES = frozenset({ReadUnit.PIECES, ReadUnit.CLOVE, ReadUnit.POT, ReadUnit.CUBE, ReadUnit.PORTION})
_PACKS = frozenset({ReadUnit.PACK, ReadUnit.CAN})

_SIZE_UNITS = r"(?:kg|g|gr|ml|cl|dl|l)"
_PACK_SIZE = rf"(?P<size>{_NUMBER})\s*(?P<size_unit>{_SIZE_UNITS})(?![a-zåäö])"
# `(à 400 g)`, `[à 400 g]`, `(400 g)`, and `à 400 g` with no brackets.
_BRACKETED_SIZE = re.compile(rf"[(\[]\s*(?:à|á|a)?\s*{_PACK_SIZE}\s*[)\]]", re.IGNORECASE)
_LOOSE_SIZE = re.compile(rf"\bà\s*{_PACK_SIZE}", re.IGNORECASE)

_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_BRAND_FROM = re.compile(r"\s+från\s+[^\s,;]+[®™]", re.IGNORECASE)
# A brand at the start (`Arla Köket® Riven ost`: the capitalised words up to the ®) or a lone word with ® anywhere.
_BRAND_START = re.compile(r"^(?:[A-ZÅÄÖ][^\s,;()®™]*\s+){0,2}[^\s,;()\[\]]*[®™]\s*")
_BRAND_WORD = re.compile(r"[^\s,;()\[\]]*[®™]")
_ALTERNATIVE = re.compile(r"\s+(?:eller|el\.)\s+", re.IGNORECASE)
_TRAILING_NOTE = re.compile(
    r"\s+(?:till\s+\S.*|efter\s+(?:smak|behov)|enligt\s+förpackningen?|vid\s+behov)$", re.IGNORECASE
)
# Words that say only how the ingredient was sold, never what it is.
_NOISE_WORDS = frozenset(
    {"ekologisk", "ekologiska", "ekologiskt", "svensk", "svenskt", "svenska", "kravmärkt", "kravmärkta", "kravmärkt"}
)


@dataclass(frozen=True)
class ParsedLine:
    """What a line says. `unit` is None when it has no quantity; a count with no unit reads as pieces."""

    name: str
    quantity: float | None
    unit: ReadUnit | None
    approximate: bool
    measured_amount: float | None
    measured_unit: BaseUnit | None


def _number(text: str) -> Fraction | None:
    text = text.strip()
    if re.fullmatch(r"\d{1,3}(?: \d{3})+", text):
        text = text.replace(" ", "")
    try:
        if text in _FRACTIONS:
            return _FRACTIONS[text]
        if text[-1] in _FRACTIONS:
            return Fraction(int(text[:-1])) + _FRACTIONS[text[-1]]
        if "/" in text:
            *whole, fraction = text.split()
            top, bottom = fraction.split("/")
            return (Fraction(int(whole[0])) if whole else Fraction(0)) + Fraction(int(top), int(bottom))
        return Fraction(text.replace(",", "."))
    except (ValueError, ZeroDivisionError):
        return None


def _round(value: float) -> float:
    return round(value, 4)


def _size_in_base(size: Fraction, unit: str) -> tuple[float, BaseUnit]:
    unit = unit.lower()
    if unit in ("kg", "g", "gr"):
        return float(size) * (1000 if unit == "kg" else 1), BaseUnit.G
    return float(size) * {"ml": 1, "cl": 10, "dl": 100, "l": 1000}[unit], BaseUnit.ML


def _take_pack_size(text: str) -> tuple[str, tuple[float, BaseUnit] | None]:
    """`text` without its first pack size, and that size in grams or millilitres."""
    for pattern in (_BRACKETED_SIZE, _LOOSE_SIZE):
        match = pattern.search(text)
        if match is None:
            continue
        size = _number(match["size"])
        rest = f"{text[: match.start()]} {text[match.end() :]}"
        return rest, None if size is None or size <= 0 else _size_in_base(size, match["size_unit"])
    return text, None


def _clean_name(text: str) -> str:
    text = _BRAND_FROM.sub("", text)
    if "®" in text or "™" in text:
        text = _BRAND_WORD.sub("", _BRAND_START.sub("", text.strip()))
    text = _BRACKETS.sub(" ", text)
    text = re.split(r",(?!\d)|;", text, maxsplit=1)[0]
    text = _ALTERNATIVE.split(text, maxsplit=1)[0]
    text = _TRAILING_NOTE.sub("", text)
    words = [word for word in text.split() if word.lower().strip(".,") not in _NOISE_WORDS]
    return " ".join(words).strip(" .:-–—/")


def _measure(
    quantity: float, unit: ReadUnit, pack_size: tuple[float, BaseUnit] | None
) -> tuple[float, BaseUnit] | None:
    """The quantity in grams, millilitres or pieces, or None when the unit has no such amount."""
    if unit in _GRAMS:
        amount, kind = quantity * _GRAMS[unit], BaseUnit.G
    elif unit in _ML:
        amount, kind = quantity * _ML[unit], BaseUnit.ML
    elif unit in _PIECES:
        amount, kind = quantity, BaseUnit.PIECES
    elif unit in _PACKS and pack_size is not None:
        amount, kind = quantity * pack_size[0], pack_size[1]
    else:
        return None
    amount = _round(amount)
    return (amount, kind) if 0 < amount <= MAX_AMOUNT else None


def parse_line(text: str) -> ParsedLine:
    """Read one non-heading line. Never fails: a line with nothing readable has no quantity and its text as the name."""
    work = " ".join(text.split())
    approximate = False
    match = _APPROX.match(work)
    if match:
        approximate, work = True, work[match.end() :].lstrip()

    quantity_match = _QUANTITY.match(work)
    quantity: float | None = None
    unit: ReadUnit | None = None
    measured: tuple[float, BaseUnit] | None = None
    pack_size: tuple[float, BaseUnit] | None = None
    if quantity_match:
        last = _number(quantity_match["last"]) if quantity_match["last"] else None
        value = last if last is not None else _number(quantity_match["first"])
        if value is not None and value > 0:
            quantity = _round(float(value))
            work = work[quantity_match.end() :].lstrip()
            approximate = approximate or bool(_APPROX.match(work))
            work, pack_size = _take_pack_size(work)
            word_match = re.match(r"^(?P<word>[^\s\d()\[\],;.]+)\.?(?=[\s,;(\[]|$)", work)
            word = word_match["word"].lower() if word_match else ""
            if word in _UNITS:
                unit = _UNITS[word]
                if word in _CENTILITRE:
                    quantity = _round(quantity * 10)  # no centilitre in the contract: 3 cl is 30 ml
                work = work[word_match.end() :].lstrip() if word_match else work
            elif word in _COUNT_WORDS:
                unit = None
                work = work[word_match.end() :].lstrip() if word_match else work
            else:
                unit = ReadUnit.PIECES  # `2 gula lökar`: a count with no unit
            if unit is not None:
                measured = _measure(quantity, unit, pack_size)
        else:
            work = work[quantity_match.end() :].lstrip()
    else:
        work, _ = _take_pack_size(work)

    name = _clean_name(work) or _clean_name(" ".join(text.split())) or " ".join(text.split())
    return ParsedLine(
        name=name,
        quantity=quantity,
        unit=unit,
        approximate=approximate,
        measured_amount=None if measured is None else measured[0],
        measured_unit=None if measured is None else measured[1],
    )
