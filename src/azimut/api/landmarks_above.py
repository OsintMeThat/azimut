"""Landmarks from above: a frame seen from a drone or an aircraft, found on the map as a map
(`engine/landmarks/above.py`).

The analyst traces the frame's layout (roads, houses, fields) on the frame itself, in shares of its
width and height, and the search lays it over the loaded area at every turn and scale. An element may be
named more closely than its kind, by a tag, an Overpass filter or a query, as a ground clue is: it is then
matched against what that names alone, read over the area as a score reads it (`tags.view`; a query is
stopped by `/landmarks/overpass/cancel`, and one cut at its caps is said in `said`). The area's map is the
one `/landmarks/prepare` loaded, named by its id and the area it was loaded for, as a score names it. A DJI
original's metadata (`/landmarks/above/meta`) can say the tilt, turn and height first. A click on the
results' heat reads the frame at that one place (`/landmarks/above/at`), as one spot.

Everything a request carries is bounded here: corners, elements, points, sizes, ranges.
"""

from __future__ import annotations

import threading
from typing import Annotated, Any, Literal

import numpy as np
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, BeforeValidator, Field, model_validator

from ..engine import finder, terrain
from ..engine import media as media_engine
from ..engine.landmarks import above, coverage, data, filters, qlrun, tags
from ..engine.landmarks import grid as g
from ..workspace import CaseError
from .cases import get_case
from .landmarks import NOT_LOADED, PREPARED_ID, AreaIn, Checks, _release, _same_area, _SCORING, named_by

router = APIRouter(prefix="/api", tags=["landmarks"])

ELEMENTS_MAX = 60
#: The most words on junctions a pattern carries: as many as the frontend keeps (lib/landmarks/above/junctions.js
#: `SAID_MAX`), more than the elements since a meeting of three lines is said of each of its pairs.
JUNCTIONS_MAX = 100
POINTS_MAX = 200
#: A frame's sides, pixels.
FRAME_PX = (16, 20_000)
#: A traced point stays on the frame, a hair past its edges at most.
UV_SPAN = (-0.05, 1.05)
#: A line's width as traced, a share of the frame's width, and as said on the ground, metres.
WIDTH_SHARE_MAX = 0.5
WIDTH_M = (0.5, 200.0)
#: A single width said on the ground is held this much either way.
WIDTH_GIVE = 1.25
HEIGHT_M = (1.0, 20_000.0)
HFOV_DEG = (5.0, 150.0)
FOCAL35_MM = (5.0, 2400.0)
#: The horizon's height on the frame (it may run above the frame's top) and its roll, degrees.
HORIZON_V = (-3.0, 0.5)
ROLL_MAX = 45.0


def _finite_pairs(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    low, high = UV_SPAN
    for u, v in points:
        if not (low <= u <= high and low <= v <= high):  # NaN fails both
            raise ValueError("a traced point stays on the frame")
    return points


class FrameIn(BaseModel):
    width: int = Field(ge=FRAME_PX[0], le=FRAME_PX[1])
    height: int = Field(ge=FRAME_PX[0], le=FRAME_PX[1])


class LensIn(BaseModel):
    """How wide the camera saw: a horizontal field of view or a 35 mm equivalent focal length."""

    hfov_deg: float | None = Field(default=None, ge=HFOV_DEG[0], le=HFOV_DEG[1], allow_inf_nan=False)
    focal35_mm: float | None = Field(default=None, ge=FOCAL35_MM[0], le=FOCAL35_MM[1], allow_inf_nan=False)

    @model_validator(mode="after")
    def _one(self) -> LensIn:
        if (self.hfov_deg is None) == (self.focal35_mm is None):
            raise ValueError("a lens is a field of view or a 35 mm focal length, one of them")
        return self


class HorizonIn(BaseModel):
    """The horizon on the frame: its height at the frame's middle (a share of the height, above the top
    when negative) and its roll, degrees, positive when it rises to the right (as the sketch's horizon)."""

    v: float = Field(ge=HORIZON_V[0], le=HORIZON_V[1], allow_inf_nan=False)
    roll: float = Field(default=0.0, ge=-ROLL_MAX, le=ROLL_MAX, allow_inf_nan=False)


class ShapeIn(BaseModel):
    kind: Literal["line", "polygon"]
    points: list[tuple[float, float]] = Field(min_length=2, max_length=POINTS_MAX)

    @model_validator(mode="after")
    def _sane(self) -> ShapeIn:
        _finite_pairs(self.points)
        if self.kind == "polygon" and len(self.points) < 3:
            raise ValueError("an outline needs three points at least")
        return self


def _range(value: Any) -> Any:
    """A width said as one number, held `WIDTH_GIVE` either way, or as a range."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return (value / WIDTH_GIVE, value * WIDTH_GIVE)
    return value


def _ordered(low: float, high: float, bounds: tuple[float, float], what: str) -> None:
    if not (bounds[0] <= low <= high <= bounds[1]):
        raise ValueError(f"{what} runs from {bounds[0]:g} to {bounds[1]:g}, its low end first")


class ElementIn(BaseModel):
    """One thing traced on the frame: roads and rail are lines, buildings, fields and trees outlines,
    water either, a vehicle an outline that gives the scale alone, and an empty one (`above.EMPTY`) an
    outline where the frame shows no building, no road, or neither (`none`). Its kind gives its form; a tag,
    a filter or a query (one of them, as a ground clue's) names what it is matched against more closely."""

    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    kind: Literal["road", "rail", "water", "buildings", "field", "trees", "vehicle", "empty"]
    shape: ShapeIn
    #: A line's width as traced, a share of the frame's width.
    width: float | None = Field(default=None, gt=0, le=WIDTH_SHARE_MAX, allow_inf_nan=False)
    #: What it measures across on the ground, metres: one number or a range.
    width_m: Annotated[tuple[float, float] | None, BeforeValidator(_range)] = None
    #: Switched off by the analyst: kept with the search, left out of the search from above.
    off: bool = False
    #: What it is more closely (`engine/landmarks/tags`): `key=value`, or `key=*` for any value.
    tag: str | None = Field(default=None, max_length=200, pattern=tags.TAG_PATTERN)
    #: Or an Overpass tag filter (`engine/landmarks/filters`).
    filter: str | None = Field(default=None, min_length=1, max_length=filters.TEXT_MAX)
    #: Or an Overpass query (`engine/landmarks/qlrun`), run over the loaded area.
    query: str | None = Field(default=None, min_length=1, max_length=qlrun.THING_TEXT_MAX)
    #: Whether a miss on the map may count against a place: auto (where the map is trusted), maybe (never).
    mapped: Literal["auto", "maybe"] = "auto"
    #: What an empty outline rules out: buildings, roads, or both. Said of an empty outline only.
    none: Literal["buildings", "roads", "both"] | None = None

    def named(self) -> str | None:
        """What the engine matches it against more closely than its kind: its tag, its filter or its query
        (`landmarks.named_by`)."""
        return named_by(self.tag, self.filter, self.query)

    @model_validator(mode="after")
    def _fits(self) -> ElementIn:
        if self.kind in above.LINE_ONLY and self.shape.kind != "line":
            raise ValueError(f"a {self.kind} is traced as a line")
        if self.kind in above.AREA_ONLY and self.shape.kind != "polygon":
            raise ValueError("a vehicle is traced as an outline" if self.kind in above.SCALE_ONLY
                             else "nothing here is traced as an outline" if self.kind == above.EMPTY
                             else f"{self.kind} are traced as an outline")
        if self.none is not None and self.kind != above.EMPTY:
            raise ValueError("only an empty outline says what is not there")
        if (self.width is not None or self.width_m is not None) and self.shape.kind != "line":
            raise ValueError("only a line has a width")
        if self.width_m is not None:
            _ordered(*self.width_m, WIDTH_M, "a width")
        named = self.named()
        if named is not None and self.kind in above.SCALE_ONLY:
            raise ValueError("a vehicle gives the scale alone: it is never looked for on the map, so it names nothing")
        if named is not None and self.kind == above.EMPTY:
            raise ValueError("an empty outline rules out buildings or roads: it names nothing")
        entry = tags.get(named) if named is not None else None
        if entry is not None and self.shape.kind == "line" and entry.reads_as in g.POINT_KINDS:
            raise ValueError(f"{named} {above.POINTS_ON_A_LINE}")
        return self

    def to_element(self) -> above.Element:
        return above.Element(
            self.id, self.kind, self.shape.kind, tuple((float(u), float(v)) for u, v in self.shape.points),
            self.width, None if self.width_m is None else (float(self.width_m[0]), float(self.width_m[1])),
            named=self.named(), mapped=self.mapped, none=self.none or "buildings",
        )

    def kinds_read(self) -> list[str]:
        """The map kinds a load reads for it: its own, what an empty outline rules out, none for a vehicle."""
        if self.kind in above.SCALE_ONLY:
            return []
        if self.kind == above.EMPTY:
            return list(above.NONE_OF[self.none or "buildings"])
        return [self.kind]


class ScaleIn(BaseModel):
    """Metres per pixel at the frame's centre, a range."""

    metres_per_px_min: float = Field(allow_inf_nan=False)
    metres_per_px_max: float = Field(allow_inf_nan=False)

    @model_validator(mode="after")
    def _sane(self) -> ScaleIn:
        _ordered(self.metres_per_px_min, self.metres_per_px_max, above.SCALE_MPP, "metres per pixel")
        return self


class TurnIn(BaseModel):
    """The compass azimuth the frame's top faces, and how far either way it may be off."""

    deg: float = Field(ge=-360, le=720, allow_inf_nan=False)
    give_deg: float = Field(default=above.YAW_GIVE_DEG, ge=0, le=180, allow_inf_nan=False)


def _unique(elements: list[ElementIn]) -> list[ElementIn]:
    if len({e.id for e in elements}) != len(elements):
        raise ValueError("two elements share an id")
    return elements


class JunctionIn(BaseModel):
    """Two traced lines (their ids) and whether they meet or only pass."""

    a: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    b: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    said: Literal["meet", "pass"]


class PatternIn(BaseModel):
    """The frame and what was traced on it (`engine/landmarks/above.Pattern`)."""

    view: above.View = "nadir"
    frame: FrameIn
    tilt_deg: float | None = Field(default=None, ge=0, le=above.TILT_MAX_DEG, allow_inf_nan=False)
    horizon: HorizonIn | None = None
    lens: LensIn | None = None
    elements: list[ElementIn] = Field(min_length=1, max_length=ELEMENTS_MAX)
    scale: ScaleIn | None = None
    height_m: tuple[float, float] | None = None
    turn: TurnIn | None = None
    #: Every road and house the frame shows is traced: what the map draws under it untraced counts against.
    complete: bool = False
    #: The analyst's word on pairs of traced lines: they meet, or they only pass (a bridge).
    junctions: list[JunctionIn] = Field(default=[], max_length=JUNCTIONS_MAX)

    @model_validator(mode="after")
    def _sane(self) -> PatternIn:
        _unique(self.elements)
        if self.view == "oblique" and self.tilt_deg is None and self.horizon is None:
            raise ValueError("an oblique frame needs its tilt or its horizon")
        if self.height_m is not None:
            _ordered(*self.height_m, HEIGHT_M, "a height")
        return self

    def to_pattern(self) -> above.Pattern:
        """The pattern the search reads: the elements switched off are left out (ValueError when all are)."""
        lens = None if self.lens is None else above.Lens(self.lens.hfov_deg, self.lens.focal35_mm)
        elements = tuple(e.to_element() for e in self.elements if not e.off)
        if not elements:
            raise ValueError("Every traced element is switched off: switch one on to search.")
        return above.Pattern(
            self.frame.width, self.frame.height, elements, view=self.view,
            tilt_deg=self.tilt_deg, horizon=None if self.horizon is None else (self.horizon.v, self.horizon.roll),
            lens=lens,
            scale=None if self.scale is None else (self.scale.metres_per_px_min, self.scale.metres_per_px_max),
            height_m=None if self.height_m is None else (float(self.height_m[0]), float(self.height_m[1])),
            turn=None if self.turn is None else (self.turn.deg % 360.0, self.turn.give_deg),
            complete=self.complete,
            junctions=tuple((j.a, j.b, j.said) for j in self.junctions),
        )


class AboveIn(AreaIn):
    """A search from above asked of a loaded area: its id, the area it was loaded for, the pattern, and
    the analyst's looks at the imagery (a check naming `above.FRAME_CLUE` is read, any other left alone)."""

    prepared: str = Field(pattern=PREPARED_ID)
    pattern: PatternIn
    checks: Checks = Field(default_factory=list)


#: The last area searched from above and what was read off its map, up to `above.CACHE_BYTES`. One at
#: a time: a new area lets the last one's go, and so does the data module letting its map go (`_gone`;
#: the cache holds the map only weakly and empties when it is freed).
_held: tuple[str, above.Cache] | None = None
_held_lock = threading.Lock()


def _cache(prepared: str) -> above.Cache:
    global _held
    with _held_lock:
        if _held is None or _held[0] != prepared:
            _held = (prepared, above.Cache())
        return _held[1]


def _gone(subject: str) -> None:
    """Let the held cache go when the data module no longer keeps its map, as the score's caches go
    (`landmarks._release`): asked before the subject's own map, so the subject stays the one used last."""
    global _held
    with _held_lock:
        if _held is not None and _held[0] != subject and data.stack(_held[0]) is None:
            _held = None


def _let_go(prepared: str) -> None:
    global _held
    with _held_lock:
        if _held is not None and _held[0] == prepared:
            _held = None


def _opened(body: AboveIn) -> tuple[Any, list[tuple[float, float]], above.Pattern]:
    """The loaded map a search from above reads, its area's corners and the pattern: 409 when the area's
    map is not loaded or was loaded for another area, 422 for a pattern the search cannot read."""
    _gone(body.prepared)
    stack = _release(body.prepared)
    if stack is None:
        _let_go(body.prepared)
        raise HTTPException(status_code=409, detail=NOT_LOADED)
    corners = body.corners()
    if not _same_area(corners, data.area_of(body.prepared)):
        raise HTTPException(status_code=409, detail="The area changed since its map data was loaded: load it again.")
    try:
        pattern = body.pattern.to_pattern()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return stack, corners, pattern


def _views(prepared: str, stack: Any, pattern: above.Pattern) -> above.Views:
    """What each element named more closely reads over the area (`tags.view`): 409 when it cannot be read."""
    try:
        return {(e.named, above.view_kind(e)): tags.view(prepared, stack, e.named, above.view_kind(e))
                for e in pattern.elements if e.named is not None}
    except tags.NotRead as exc:
        raise HTTPException(status_code=409, detail=NOT_LOADED) from exc


@router.post("/landmarks/above")
def search_above(body: AboveIn) -> dict[str, Any]:
    """Where in the area the traced frame lies on the map, its turn and scale, and each traced thing
    found, against or unknown there; a place the analyst saw the frame lie at (or not) on the imagery
    settled so. An element named more closely reads what its tag, filter or query holds here, as a score's
    clue does (`unmatched` says one that holds nothing, `said` one whose query was cut). `tied` says when
    places fit as well as the best, at least how many. Synchronous, one heavy search at a time (shared with
    the score)."""
    stack, corners, pattern = _opened(body)
    with _SCORING:
        views = _views(body.prepared, stack, pattern)
        try:
            result = above.search(stack, corners, pattern, cache=_cache(body.prepared),
                                  checks=[check.to_check() for check in body.checks], views=views)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["thin"] = coverage.thin_lines(stack)
    result["said"] = sorted({view.says for view in views.values() if view.says})  # a query cut, say
    # a country pack still read for the area: the screen searches again once it is in
    result["reading"] = any(view.version == "reading" for view in views.values())
    return result


class AboveAtIn(AboveIn):
    """A search from above read at one place: the search's own body, and the point the analyst clicked on
    its heat, inside the area."""

    lat: float = Field(ge=-terrain.MAX_LAT, le=terrain.MAX_LAT, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)


@router.post("/landmarks/above/at")
def read_above_at(body: AboveAtIn) -> dict[str, Any]:
    """The traced frame read where the analyst clicked on the heat (`above.read_at`): one spot shaped as
    the search's, its pattern centre within about a heat cell of the point, at the best turn and scale
    there, `here` the point clicked. 422 for a point outside the area, 409 as the search says. Bounded as
    the search is: one heavy read at a time, on the search's own cells and fields (the held cache)."""
    stack, corners, pattern = _opened(body)
    if not finder.inside(corners, np.array([body.lat]), np.array([body.lon]))[0]:
        raise HTTPException(status_code=422, detail="The place clicked lies outside the area searched.")
    with _SCORING:
        views = _views(body.prepared, stack, pattern)
        try:
            return above.read_at(stack, corners, pattern, body.lat, body.lon, cache=_cache(body.prepared),
                                 checks=[check.to_check() for check in body.checks], views=views)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/landmarks/above/meta")
def picture_meta(case: str = Query(min_length=1, max_length=200),
                 picture: str = Query(min_length=1, max_length=1000)) -> dict[str, Any]:
    """What a case's picture says for a search from above: a DJI original's gimbal, flight, altitude and
    place, its lens and size, and the view, tilt, turn and height they suggest. `{}` when it says
    nothing of use (a video, a photo without metadata). Reads the file's head only, never the network."""
    owner = get_case(case)
    try:
        file = owner.resolve_inside(picture)
    except CaseError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not file.is_file():
        raise HTTPException(status_code=404, detail="no such file in the case")
    if media_engine.media_kind(file.name) != "image":
        return {}
    return above.picture_meta(file)
