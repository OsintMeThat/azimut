"""Landmarks by pattern: the places of a loaded area ranked by how many of the things named stand within a
distance of them, no camera involved (`engine/landmarks/pattern.py`).

The area's map is the one `/landmarks/prepare` loaded, named by its id and the area it was loaded for, as
a score names it. An item is a kind or a tag (`engine/landmarks/tags`), read as the kind the tag reads as.

Everything a request carries is bounded here: items, counts, the radius, pairs, checks.
"""

from __future__ import annotations

import threading
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from ..engine.landmarks import above, coverage, data, filters, grid, pattern, qlrun, tags
from .landmarks import NOT_LOADED, PREPARED_ID, AreaIn, Checks, _release, _same_area, _SCORING, named_by

router = APIRouter(prefix="/api", tags=["landmarks"])

ITEMS_MAX = 30
PAIRS_MAX = 30
#: How far round a place the things are looked for, metres.
RADIUS_M = (20.0, 5_000.0)
#: The most of one thing a place may be asked to hold.
AT_LEAST_MAX = 500
#: How far apart a pair's two things may be said to stand, metres.
PAIR_M = (0.0, 10_000.0)
ID_PATTERN = r"^[A-Za-z0-9_-]+$"
#: What is said when every item is switched off.
ALL_OFF = "Every item is switched off: switch one on to search."


class ItemIn(BaseModel):
    """One thing the place holds round it: a kind, a tag read as its kind (`tags.Tag.reads_as`), or an
    Overpass filter (`filters.py`), read as the kind given, else as its own (`filters.suggest`)."""

    id: str = Field(min_length=1, max_length=40, pattern=ID_PATTERN)
    kind: grid.Kind | None = None
    tag: str | None = Field(default=None, max_length=200, pattern=tags.TAG_PATTERN)
    filter: str | None = Field(default=None, min_length=1, max_length=filters.TEXT_MAX)
    #: Or an Overpass query (`qlrun.py`), read as the kind given.
    query: str | None = Field(default=None, min_length=1, max_length=qlrun.THING_TEXT_MAX)
    #: How many of it at least: things counted one by one only (places of worship, towers, buildings).
    at_least: int = Field(default=1, ge=1, le=AT_LEAST_MAX)
    #: Whether a miss may count against a place: auto (where the map is trusted), maybe (never), surely.
    mapped: grid.Mapped = "auto"
    #: Switched off by the analyst: kept, left out of the search.
    off: bool = False

    @model_validator(mode="after")
    def _named(self) -> ItemIn:
        if self.kind is None and self.tag is None and self.filter is None and self.query is None:
            raise ValueError("an item is a kind, a tag, a filter or a query")
        named = named_by(self.tag, self.filter, self.query)
        entry = tags.get(named) if named is not None else None
        if entry is not None:
            if self.kind is not None and self.kind != entry.reads_as:
                raise ValueError(f"the tag {named} is read as {entry.reads_as}: send that kind with it")
            self.kind = entry.reads_as  # type: ignore[assignment]
        elif self.kind is None and self.filter is not None:
            suggested = filters.reads_as(self.filter)
            if suggested is None:
                raise ValueError("the filter says no kind of its own: say the kind it is read as")
            self.kind = suggested  # type: ignore[assignment]
        elif self.kind is None and self.query is not None:
            raise ValueError("a query says no kind of its own: say the kind it is read as")
        elif self.kind is None:
            raise ValueError(f"the tag {self.tag} is not in the catalogue: say the kind it is read as")
        if self.at_least > 1 and self.kind not in pattern.COUNTED:
            raise ValueError(f"{self.kind} is not counted one by one: leave its count at 1")
        return self

    def to_item(self) -> pattern.Item:
        assert self.kind is not None
        return pattern.Item(self.id, self.kind, named_by(self.tag, self.filter, self.query), self.at_least,
                            self.mapped)


class PairIn(BaseModel):
    """Two items whose things stand within `within_m`, or at least `beyond_m`, of each other round the place."""

    a: str = Field(min_length=1, max_length=40, pattern=ID_PATTERN)
    b: str = Field(min_length=1, max_length=40, pattern=ID_PATTERN)
    within_m: float | None = Field(default=None, gt=PAIR_M[0], le=PAIR_M[1], allow_inf_nan=False)
    beyond_m: float | None = Field(default=None, gt=PAIR_M[0], le=PAIR_M[1], allow_inf_nan=False)

    @model_validator(mode="after")
    def _bounded(self) -> PairIn:
        if self.a == self.b:
            raise ValueError("a pair is two items")
        if self.within_m is None and self.beyond_m is None:
            raise ValueError("a pair says how far apart: within, beyond, or both")
        if self.within_m is not None and self.beyond_m is not None and self.beyond_m >= self.within_m:
            raise ValueError("a pair's least distance comes under its most")
        return self

    def to_pair(self) -> pattern.Pair:
        return pattern.Pair(self.a, self.b, self.within_m, self.beyond_m)


class PatternIn(AreaIn):
    """A pattern searched over a loaded area: its id, the area it was loaded for, the items, the radius,
    the pairs and the analyst's checks (a check naming no item is left alone)."""

    prepared: str = Field(pattern=PREPARED_ID)
    items: list[ItemIn] = Field(min_length=1, max_length=ITEMS_MAX)
    radius_m: float = Field(default=500.0, ge=RADIUS_M[0], le=RADIUS_M[1], allow_inf_nan=False)
    pairs: list[PairIn] = Field(default_factory=list, max_length=PAIRS_MAX)
    checks: Checks = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> PatternIn:
        ids = [item.id for item in self.items]
        if len(set(ids)) != len(ids):
            raise ValueError("two items share an id")
        for pair in self.pairs:
            if pair.a not in ids or pair.b not in ids:
                raise ValueError("a pair names an item that is not in the pattern")
        return self


#: The last area searched by pattern and what was read off its map. One at a time: a new area lets the
#: last one's go, and so does the data module letting its map go (the cache holds it only weakly).
_held: tuple[str, above.Cache] | None = None
_held_lock = threading.Lock()


def _cache(prepared: str) -> above.Cache:
    global _held
    with _held_lock:
        if _held is None or _held[0] != prepared:
            _held = (prepared, above.Cache())
        return _held[1]


def _gone(subject: str) -> None:
    """Let the held cache go when the data module no longer keeps its map; asked before the subject's own
    map, so the subject stays the one used last (as `landmarks._release` asks)."""
    global _held
    with _held_lock:
        if _held is not None and _held[0] != subject and data.stack(_held[0]) is None:
            _held = None


def _let_go(prepared: str) -> None:
    global _held
    with _held_lock:
        if _held is not None and _held[0] == prepared:
            _held = None


@router.post("/landmarks/pattern")
def search_pattern(body: PatternIn) -> dict[str, Any]:
    """The places of the area ranked by how many of the items stand within `radius_m` of them, and how many
    the map holds against them. Synchronous, one heavy search at a time (shared with the score)."""
    on = [item for item in body.items if not item.off]
    if not on:
        raise HTTPException(status_code=422, detail=ALL_OFF)
    kept = {item.id for item in on}
    pairs = [pair.to_pair() for pair in body.pairs if pair.a in kept and pair.b in kept]
    _gone(body.prepared)
    stack = _release(body.prepared)
    if stack is None:
        _let_go(body.prepared)
        raise HTTPException(status_code=409, detail=NOT_LOADED)
    corners = body.corners()
    if not _same_area(corners, data.area_of(body.prepared)):
        raise HTTPException(status_code=409, detail="The area changed since its map data was loaded: load it again.")
    items = [item.to_item() for item in on]
    with _SCORING:
        try:
            views = {(item.tag, item.kind): tags.view(body.prepared, stack, item.tag, item.kind)
                     for item in items if item.tag is not None}
        except tags.NotRead as exc:
            raise HTTPException(status_code=409, detail=NOT_LOADED) from exc
        try:
            result = pattern.search(stack, corners, items, body.radius_m, pairs=pairs,
                                    checks=[check.to_check() for check in body.checks],
                                    cache=_cache(body.prepared), views=views)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["thin"] = coverage.thin_lines(stack)
    result["said"] = sorted({view.says for view in views.values() if view.says})  # a query item cut, say
    # a country pack still read for the area: the screen searches again once it is in
    result["reading"] = any(view.version == "reading" for view in views.values())
    return result
