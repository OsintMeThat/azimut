"""A unit's size and kind read from words, by the contract both readers answer alike.

`frontend/src/lib/wall/echelon.fixture.json` is that contract; `lib/wall/echelon.test.js` runs
the same rows in the browser.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from azimut.engine import echelon, entities

ROOT = Path(__file__).resolve().parent.parent
BROWSER = ROOT / "frontend" / "src" / "lib" / "wall"
FIXTURE = json.loads((BROWSER / "echelon.fixture.json").read_text(encoding="utf-8"))


def test_both_readers_hold_the_same_words():
    assert echelon.WORDS_FILE.read_bytes() == (BROWSER / "echelonWords.json").read_bytes(), (
        "copy lib/wall/echelonWords.json over engine/echelon_words.json"
    )


@pytest.mark.parametrize(("text", "key"), FIXTURE["echelon"], ids=lambda value: str(value) or "empty")
def test_a_size_reads_as_the_contract_says(text, key):
    assert echelon.read_echelon(text) == key


@pytest.mark.parametrize(("text", "key"), FIXTURE["arm"], ids=lambda value: str(value) or "empty")
def test_a_kind_reads_as_the_contract_says(text, key):
    assert echelon.read_arm(text) == key


def test_the_sizes_stand_in_the_order_the_contract_gives():
    assert {key: echelon.rank_of(key) for key in FIXTURE["rank"]} == FIXTURE["rank"]
    assert echelon.rank_of("Bde") == FIXTURE["rank"]["brigade"]
    assert echelon.rank_of("Night shift") is None


def test_every_kind_it_reads_is_one_the_case_keeps():
    held = json.loads(echelon.WORDS_FILE.read_text(encoding="utf-8"))
    assert set(held["arms"]["words"]) == {key for key, _ in entities.UNIT_ARMS}
