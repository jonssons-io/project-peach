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

# One number: `2 1/2`, `1 / 2`, `2½`, `1/2`, `½`, `0,5`, `0.5`, `2`. Longest forms first.
_NUMBER = (
    rf"(?:\d{{1,3}}(?: \d{{3}})+(?![\d/])|\d+\s+\d+\s?/\s?\d+|\d+\s?[{_VULGAR}]|\d+\s?/\s?\d+"
    rf"|[{_VULGAR}]|\d+(?:[.,]\d+)?)"
)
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
        "stjälkar", "blad", "bit", "bitar", "flaska", "flaskor", "kopp", "koppar", "klick", "klickar", "skvätt",
        "stänk", "droppe", "droppar", "handfull", "handfulla",
    }
)  # fmt: skip

# How big, not how many: `1 liten burk`, `2 stora lökar`. A count with no unit, and the word is not part of the name.
_SIZE_WORDS = frozenset(
    {
        "lite", "litet", "liten", "lilla", "små", "stor", "stort", "stora", "mellanstor", "mellanstort",
        "mellanstora", "medelstor", "medelstort", "medelstora",
    }
)  # fmt: skip
# `en nypa salt`, `ett paket pasta`: en/ett is one, when a unit, count word or size word follows.
_ONE = re.compile(r"^(?:en|ett)\s+(?P<word>[^\s\d()\[\],;.]+)", re.IGNORECASE)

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
    """What a line says. `unit` is None when it has no quantity; a count with no unit reads as pieces. `several` is a
    line naming more than one ingredient (`salt och peppar`): its name is all of them."""

    name: str
    quantity: float | None
    unit: ReadUnit | None
    approximate: bool
    measured_amount: float | None
    measured_unit: BaseUnit | None
    several: bool = False


def _number(text: str) -> Fraction | None:
    text = re.sub(r"\s*/\s*", "/", text.strip())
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


# A word after a comma that says how the ingredient is prepared or served, not what else is on the line.
_NOTE_WORDS = frozenset(
    {
        "gärna", "kall", "kallt", "varm", "varmt", "mjuk", "mjukt", "hel", "hela", "halv", "halva", "färsk", "färska",
        "fryst", "frysta", "extra", "valfri", "valfritt", "mycket", "lite", "till", "utan", "med", "ca", "cirka", "ev",
        "ungefär", "helst", "plus", "max", "minst", "smält", "smälta", "stekt", "stekta", "kokt", "kokta", "grov",
        "grovt", "fin", "fint", "tunt", "tjockt", "ekologisk", "ekologiskt", "osaltat", "saltat", "kruset",
    }
)  # fmt: skip
_NOT_NOTES = frozenset({"sallad", "salad"})  # end like a participle (-ad) and are ingredients
_AND = re.compile(r"\s+(?:och|samt|&|\+)\s+", re.IGNORECASE)
_PERCENT = re.compile(r"\s*\b\d+(?:[.,]\d+)?\s*%")
_TRAILING_SIZE = re.compile(rf"\s+{_PACK_SIZE}$", re.IGNORECASE)


def _is_note(segment: str) -> bool:
    """A comma-separated part that is a note (`finhackad`, `gärna kall`, `ca 5 min`) rather than another ingredient."""
    words = segment.lower().split()
    if not words:
        return True
    word = words[0].strip(".:")
    if word in _NOT_NOTES:
        return False
    return word in _NOTE_WORDS or bool(re.match(rf"[\d{_VULGAR}]", word)) or word.endswith(("ad", "ade", "en"))


def _clean_name(text: str) -> tuple[str, bool]:
    """The ingredient's name in `text`, and whether the line names several ingredients (`salt och peppar`, `salt,
    peppar`), in which case the name keeps all of them."""
    text = _BRAND_FROM.sub("", text)
    if "®" in text or "™" in text:
        text = _BRAND_WORD.sub("", _BRAND_START.sub("", text.strip()))
    text = _BRACKETS.sub(" ", text)
    text = _PERCENT.sub("", text)
    text = _ALTERNATIVE.split(text, maxsplit=1)[0]
    text = _TRAILING_NOTE.sub("", text)
    first, *rest = (part.strip() for part in re.split(r",(?!\d)|;", text))
    kept = [first, *(part for part in rest if part and not _is_note(part))]
    several = len(kept) > 1 or bool(_AND.search(first))
    text = ", ".join(kept) if several else first
    words = [word for word in text.split() if word.lower().strip(".,") not in _NOISE_WORDS | _SIZE_WORDS]
    return " ".join(words).strip(" .:-–—/"), several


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

    value: Fraction | None = None
    quantity_match = _QUANTITY.match(work)
    if quantity_match:
        last = _number(quantity_match["last"]) if quantity_match["last"] else None
        value = last if last is not None else _number(quantity_match["first"])
        work = work[quantity_match.end() :].lstrip()
    elif (one := _ONE.match(work)) and _is_unit_like(one["word"]):
        value, work = Fraction(1), work[one.start("word") :]
    if value is not None and value <= 0:
        value = None

    quantity: float | None = None
    unit: ReadUnit | None = None
    pack_size: tuple[float, BaseUnit] | None = None
    work, pack_size = _take_pack_size(work)
    work = _skip_size_words(work)
    if value is not None:
        quantity = _round(float(value))
        approximate = approximate or bool(_APPROX.match(work))
        word_match = re.match(r"^(?P<word>[^\s\d()\[\],;.]+)\.?(?=[\s,;(\[]|$)", work)
        word = word_match["word"].lower() if word_match else ""
        if word_match and word in _UNITS:
            unit = _UNITS[word]
            if word in _CENTILITRE:
                quantity = _round(quantity * 10)  # no centilitre in the contract: 3 cl is 30 ml
            work = work[word_match.end() :].lstrip()
        elif word_match and word in _COUNT_WORDS:
            work = work[word_match.end() :].lstrip()
        else:
            unit = ReadUnit.PIECES  # `2 gula lökar`: a count with no unit
        work = _skip_size_words(work)  # `1 burk liten ...` is rare, `1 st stor lök` is not

    flat = " ".join(text.split())
    name, several = _clean_name(work)
    # `1 burk kokosmjölk 400 ml`: the size at the end of the name is the pack's, when the line gives none.
    trailing = _TRAILING_SIZE.search(name) if name else None
    if trailing and trailing.start() > 0:
        size = _number(trailing["size"])
        name = name[: trailing.start()].rstrip(" ,")
        if pack_size is None and size is not None and size > 0:
            pack_size = _size_in_base(size, trailing["size_unit"])
    if not name:
        name, several = _clean_name(flat)[0] or flat, False

    measured = None if quantity is None or unit is None else _measure(quantity, unit, pack_size)
    return ParsedLine(
        name=name,
        quantity=quantity,
        unit=unit,
        approximate=approximate,
        measured_amount=None if measured is None else measured[0],
        measured_unit=None if measured is None else measured[1],
        several=several,
    )


def _is_unit_like(word: str) -> bool:
    word = word.lower()
    return word in _UNITS or word in _COUNT_WORDS or word in _SIZE_WORDS


def _skip_size_words(work: str) -> str:
    """`work` without the size words (`liten`, `stora`) at its start."""
    while (match := re.match(r"^(?P<word>[^\s\d()\[\],;.]+)\s*", work)) and match["word"].lower() in _SIZE_WORDS:
        work = work[match.end() :]
    return work
