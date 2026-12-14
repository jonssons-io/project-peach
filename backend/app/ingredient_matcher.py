"""Roughly matching a line's name (`gula lökar`) to the household's ingredients (`Lök`). Pure: no database.

Rules, best first. Case, punctuation and accents (é, ü, …) never matter, and å, ä and ö count as letters until the
last resort. Every word is cut down to a stem first, so plurals and definite forms agree (`tomater`, `tomaten` and
`tomat` are one stem; `gula` and `gul`; `lökar` and `lök`).

  1. same words (`gul lök` and `Gul lök`), or the same letters with the spaces left out (`svartpeppar`, `Svart peppar`)
  2. the same, with å, ä and ö read as a and o (`Grona artor`)
  3. the ingredient's words are all in the name, side by side (`Lök` in `gul lök`, `Ost` in `riven ost gratäng`); the
     ingredient with most words wins, then the one that ends where the name ends (the last word is the noun)

An ingredient whose name is longer than the line's (`Krossade tomater` for `tomater`) never matches, and nothing is
matched on part of a word (`Lök` is not in `vitlök`, `Smör` is not in `jordnötssmör`). No match is a plain None: the
user picks, or adds the ingredient. Nothing is ever created here.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Generic, TypeVar

Key = TypeVar("Key")

# Plural and definite endings, tried longest first and repeatedly, as long as three letters are left.
_SUFFIXES = ("arna", "erna", "orna", "ar", "er", "or", "en", "na", "a", "e", "n", "r", "t")
_MIN_STEM = 3
# Plurals that change their stem's vowel.
_IRREGULAR = {"morötter": "morot", "morötterna": "morot", "äpplen": "äpple", "äpplena": "äpple"}
_SWEDISH_LETTERS = str.maketrans({"å": "\x01", "ä": "\x02", "ö": "\x03"})
_BACK = str.maketrans({"\x01": "å", "\x02": "ä", "\x03": "ö"})
_LAST_RESORT = str.maketrans({"å": "a", "ä": "a", "ö": "o"})


def _words(name: str) -> list[str]:
    """The name's words in lower case, without punctuation and without accents other than å, ä and ö."""
    text = name.lower().translate(_SWEDISH_LETTERS)
    text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", text.translate(_BACK))


def _stem(word: str) -> str:
    word = _IRREGULAR.get(word, word)
    while True:
        for suffix in _SUFFIXES:
            if word.endswith(suffix) and len(word) - len(suffix) >= _MIN_STEM:
                word = word[: -len(suffix)]
                break
        else:
            return word


def _stems(name: str) -> tuple[str, ...]:
    return tuple(_stem(word) for word in _words(name))


def _joined(name: str) -> str:
    """The name's words written as one (`svart peppar` is `svartpeppar`), cut to a stem."""
    return _stem("".join(_words(name)))


def _fold(stems: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(stem.translate(_LAST_RESORT) for stem in stems)


def _contained(needle: tuple[str, ...], haystack: tuple[str, ...]) -> int | None:
    """Where `needle` sits among `haystack`'s words, side by side (the last such place), or None."""
    for start in range(len(haystack) - len(needle), -1, -1):
        if haystack[start : start + len(needle)] == needle:
            return start
    return None


@dataclass(frozen=True)
class _Candidate(Generic[Key]):
    key: Key
    stems: tuple[str, ...]
    folded: tuple[str, ...]
    joined: str


class IngredientMatcher(Generic[Key]):
    """Matches names against `(key, name)` pairs given in the order a tie goes to (the household's list order)."""

    def __init__(self, ingredients: Iterable[tuple[Key, str]]) -> None:
        candidates = [
            _Candidate(key, stems, _fold(stems), _joined(name)) for key, name in ingredients if (stems := _stems(name))
        ]
        self._candidates = candidates

    def match(self, name: str) -> Key | None:
        """The key of the ingredient that best fits `name`, or None."""
        stems = _stems(name)
        if not stems:
            return None
        folded = _fold(stems)
        joined = _joined(name)
        joined_folded = joined.translate(_LAST_RESORT)

        for candidate in self._candidates:
            if candidate.stems == stems or candidate.joined == joined:
                return candidate.key
        for candidate in self._candidates:
            if candidate.folded == folded or candidate.joined.translate(_LAST_RESORT) == joined_folded:
                return candidate.key

        best: tuple[int, int, int] | None = None
        best_key: Key | None = None
        for candidate in self._candidates:
            for own, line in ((candidate.stems, stems), (candidate.folded, folded)):
                start = _contained(own, line)
                if start is None:
                    continue
                ends_last = int(start + len(own) == len(line))
                score = (len(own), ends_last, 1 if own is candidate.stems else 0)
                if best is None or score > best:
                    best, best_key = score, candidate.key
                break
        return best_key
