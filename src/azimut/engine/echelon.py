"""What size a unit is, and what it does, read from words somebody typed.

A case keeps both as they were written (``Bde``, ``bn.``, ``brigada``, ``41-а бригада``): every
army has its own. What needs one word for all of them, a table brought in or a unit sent out,
reads them to a key here. Anything it does not know is no size at all, and the words stay as typed.

``echelon_words.json`` holds the words in some twenty languages. ``frontend/src/lib/wall/echelon.js``
reads the same file (``echelonWords.json``, byte for byte) by the same rules, and
``echelon.fixture.json`` beside it holds the two to one answer.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

WORDS_FILE = Path(__file__).with_name("echelon_words.json")

_BREAKS = re.compile(r"[\W_]+")


def fold(text: Any) -> str:
    """Words as both readers compare them: no accents, no case, no punctuation."""
    marked = unicodedata.normalize("NFKD", str(text if text is not None else ""))
    bare = "".join(char for char in marked if unicodedata.category(char) != "Mn")
    return _BREAKS.sub(" ", bare.lower()).strip()


Phrases = tuple[tuple[str, str], ...]


def _table(words: Mapping[str, Iterable[str]]) -> Phrases:
    return tuple((fold(word), key) for key, listed in words.items() for word in listed)


@lru_cache(maxsize=1)
def _words() -> tuple[tuple[str, ...], Phrases, dict[str, str], Phrases, tuple[str, ...]]:
    held = json.loads(WORDS_FILE.read_text(encoding="utf-8"))
    sizes, arms = held["echelons"], held["arms"]["words"]
    return (tuple(held["order"]), (*_table(sizes["words"]), *_table({"": sizes["nothing"]})),
            dict(_table(sizes["whole"])), _table(arms), tuple(arms))


def _held(text: str, phrases: Phrases) -> set[str]:
    """The keys whose phrase the text holds, only the longest phrases kept."""
    padded, longest, found = f" {text} ", 0, set[str]()
    for phrase, key in phrases:
        if f" {phrase} " not in padded:
            continue
        words = phrase.count(" ") + 1
        if words > longest:
            longest, found = words, set()
        if words == longest:
            found.add(key)
    return found


def read_echelon(text: Any) -> str | None:
    """The size a text names, or None: ``Bde`` is a brigade, ``Bn of the 4th Bde`` is neither."""
    words = fold(text)
    if not words:
        return None
    _, sizes, whole, _, _ = _words()
    if words in whole:
        return whole[words]
    found = _held(words, sizes)
    return (found.pop() or None) if len(found) == 1 else None


def read_arm(text: Any) -> str | None:
    """What a unit does, as an ``arm`` key: the most particular kind the text names, or None."""
    _, _, _, kinds, order = _words()
    return max(_held(fold(text), kinds), key=order.index, default=None)


def rank_of(text: Any) -> int | None:
    """How high a size stands, 0 for a section to 8 for an army, from its key or its words."""
    order = _words()[0]
    key = text if text in order else read_echelon(text)
    return order.index(key) if key else None
