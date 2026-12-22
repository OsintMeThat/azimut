"""Landmarks: where a photo was taken, from the things it shows (`engine/landmarks`).

The analyst draws an area, is told how much map data it needs (`estimate`, no network), loads
it on a press (`prepare`, in the background, followed and stopped here), and scores the photo's
clues over it (`score`), again each time a clue changes. The map read for an area stays in
memory under an opaque id; a score names it and the area it was read for, and is refused when
either is not the one loaded. A search is kept in the case by name (`engine/landmarks/searches`).

Everything a request carries is bounded here: corners, clues, outlines, distances, angles, the
give a drawn clue is held with, the analyst's checks, the camera a search keeps. A clue is clicked
(V1: a bearing or a side) or drawn (`how` photo or plan: a shape in the eye's frame), and may name a
tag (`engine/landmarks/tags`): a mosque, a water tower, any key=value a country pack holds.

What the area's map holds can be asked too, from the disk alone: the tags it holds and how many
(`/landmarks/tags/{prepared}`), and the things of a kind or a tag as GeoJSON for the map
(`/landmarks/features/{prepared}`), and any Overpass query run on this machine over the area
(`/landmarks/overpass`, `engine/landmarks/qlrun`). An OpenStreetMap country pack is looked up for an
area, and downloaded, only on the analyst's press (`/landmarks/pack`), from Geofabrik (`pack.HOST`).
"""

from __future__ import annotations

import json
import math
import threading
from collections import OrderedDict
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi import Path as PathParam
import numpy as np
from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, field_validator, model_validator

from .. import layout
from ..engine import artifacts as artifact_engine
from ..engine import renames as rename_engine
from ..engine import terrain
from ..engine.landmarks import coverage, data, filters, grid, mlroads, overpassql, pack, planned, ql, qlrun, score, searches, tags
from ..engine.landmarks import features as feature_engine
from ..engine.landmarks.score import Camera
from ..workspace import Case, CaseError
from .cases import delete_by_path, get_case
from .naming import case_only, existing_stem, holders, slugify

router = APIRouter(prefix="/api", tags=["landmarks"])

#: An area's corners.
AREA_CORNERS = (3, 100)
#: The least ground worth searching, square metres.
AREA_MIN_M2 = 1e4
#: The widest an area reaches north to south or east to west, metres. What it costs to load is
#: the data's to say (`estimate`: a big area is laid coarser, and read for its clues alone); this only
#: keeps a request from asking for a continent.
AREA_SPAN_MAX_M = 120_000.0
CLUES_MAX = 30
SHAPE_POINTS_MAX = 200
#: How far from the eye an outline may reach, metres, either way.
SHAPE_REACH_M = 20_000.0
DISTANCE_M = (1.0, 20_000.0)
SLACK_MAX = 45.0
#: How loosely a drawn clue may be held: the factor on its distances, the degrees it may turn about the
#: eye, the metres it may stand aside.
GIVE_DISTANCE = (1.0, 10.0)
GIVE_ANGLE_MAX = 45.0
GIVE_METRES_MAX = 500.0
#: A drawn road's width, metres (a track 4, a road 7, a highway 20), as the drawing pane holds it.
WIDTH_M = (1.0, 100.0)
#: A stroke on the photo, as shares of its width and height: the hand may run a little past its edge.
TRACE_SPAN = (-1.0, 2.0)
#: The analyst's looks at the imagery a score or a search carries.
CHECKS_MAX = 200
#: The eye's height over the ground a search keeps, metres (a drone's is typed).
EYE_HEIGHT_M = (0.0, 1_000.0)
#: The most storeys and the tallest building a clue may say.
FLOORS_MOST = 200
HEIGHT_MOST_M = 1_000.0
#: A drawn horizon's height on the photo, as shares of it from the top: a vanishing point may stand far
#: off the frame, and the drawing pane keeps it within this much of the middle.
HORIZON_OFF = 50.0
#: How far a drawn horizon may be off, a share of the photo's height, and the give the drawing pane gives
#: one drawn by hand (`sketch/ground.js` HORIZON_GIVE), a horizon kept without one read back with it.
HORIZON_GIVE_MAX = 0.25
HORIZON_GIVE = 0.003
#: The most a summary counts: the clues of a search from the ground (`CLUES_MAX`) or the traced elements
#: of one from above (`landmarks_above.ELEMENTS_MAX`). `SearchIn` holds each mode to its own.
COUNT_MAX = 100
#: A search from above keeps its pattern, as the frame pane writes it (characters of JSON): 60 traced
#: elements of 200 points fit in about a third of it, each holding a query of its longest in all of it.
ABOVE_MAX_CHARS = 1_000_000
#: The words the lens is kept in, as the photo pane writes them (characters of JSON).
LENS_MAX_CHARS = 4000
#: A search's save, read by `server.BulkBodyLimit` before it is parsed: the widest search the
#: fields allow (30 drawn clues of 200 points with their strokes, 200 checks, 100 corners, 100 places,
#: a pattern from above of 60 elements of 200 points) is about two thirds of it, and still fits with a
#: query of its longest on every clue and element.
MAX_SEARCH_BODY_BYTES = 2 << 20
#: A prepared area's id, as `data.prepare` makes it: matched whole, never read as a path.
PREPARED_ID = r"^[A-Za-z0-9_-]{1,64}$"

Prepared = Annotated[str, PathParam(pattern=PREPARED_ID)]
#: A compass direction the photo may face, Find's words (engine/finder.py DIRECTIONS).
Direction = Literal["n", "ne", "e", "se", "s", "sw", "w", "nw"]


# -- what a request carries ----------------------------------------------------------


def _finite(*values: float) -> bool:
    return all(math.isfinite(value) for value in values)


class LatLon(BaseModel):
    lat: float = Field(ge=-terrain.MAX_LAT, le=terrain.MAX_LAT, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)


def _corner(value: Any) -> Any:
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return {"lat": value[0], "lon": value[1]}
    return value


def _sized(area: list[LatLon]) -> list[LatLon]:
    """Refuse an area wider than `AREA_SPAN_MAX_M` either way or smaller than `AREA_MIN_M2`,
    measured on the ground laid flat about its middle, as the search lays it."""
    lats = np.array([p.lat for p in area])
    lons = np.array([p.lon for p in area])
    x, y = grid.local(float(lats.min() + lats.max()) / 2, float(lons.min() + lons.max()) / 2, lats, lons)
    if max(float(np.ptp(x)), float(np.ptp(y))) > AREA_SPAN_MAX_M:
        raise ValueError(f"the area is too wide: keep it within {AREA_SPAN_MAX_M / 1000:.0f} km either way")
    if abs(float(np.dot(x, np.roll(y, 1)) - np.dot(np.roll(x, 1), y))) / 2 < AREA_MIN_M2:
        raise ValueError("the area is too small to search")
    return area


def _pairs(value: Any) -> Any:
    """Corners as `{lat, lon}` or as `[lat, lon]` pairs, the way the Result writes `at`."""
    return [_corner(corner) for corner in value] if isinstance(value, list) else value


#: An area drawn on the map, its size checked.
Area = Annotated[
    list[LatLon], Field(min_length=AREA_CORNERS[0], max_length=AREA_CORNERS[1]),
    BeforeValidator(_pairs), AfterValidator(_sized),
]


def _once(value: list[Any]) -> list[Any]:
    return list(dict.fromkeys(value))


class AreaIn(BaseModel):
    area: Area

    def corners(self) -> list[tuple[float, float]]:
        return [(p.lat, p.lon) for p in self.area]


#: The tags a load may name outright, past its clues'.
LOAD_TAGS_MAX = 60


class LoadIn(AreaIn):
    """What an area's map data is read for: the area, and what the clues ask of it, given as the clues
    themselves (`clues`, a pattern's `pattern`, or a frame's traced `elements` from above: the kinds, tags and
    reach are then read off them by the search's own rule) or said outright (`kinds`, `reach_m` in metres,
    `tags`), or both. No kinds and no clues reads every kind. `prepared`, for an estimate, names the area
    loaded already, so it says what that one lacks (`lacks`)."""

    kinds: Annotated[list[grid.Kind], AfterValidator(_once)] = Field(
        default_factory=list, max_length=len(grid.KINDS),
    )
    reach_m: float | None = Field(default=None, ge=0, le=grid.REACH_MAX_M, allow_inf_nan=False)
    tags: Annotated[list[Annotated[str, Field(min_length=1, max_length=200)]], AfterValidator(_once)] = Field(
        default_factory=list, max_length=LOAD_TAGS_MAX,
    )
    clues: list[ClueIn] = Field(default_factory=list, max_length=CLUES_MAX)
    #: How the shapes drawn on the photo were laid, as the score is sent it: the map is read as far as the
    #: lenses and heights it will try lay them (none: as far as any search tries).
    laid_with: LaidWithIn | None = None
    pattern: Annotated[dict[str, Any] | None, AfterValidator(lambda value: _together(value))] = None
    #: A frame's traced elements, as the search from above takes them (`landmarks_above.ElementIn`): their
    #: kinds, and the tags, filters and queries they are named by.
    elements: Annotated[list[dict[str, Any]], AfterValidator(lambda value: _traced(value))] = Field(
        default_factory=list, max_length=COUNT_MAX)
    prepared: str | None = Field(default=None, pattern=PREPARED_ID)

    def needs(self) -> dict[str, Any]:
        """The arguments `data.estimate` and `data.prepare` read what to load from."""
        from .landmarks_pattern import ItemIn, PairIn  # it reads this module

        said: dict[str, Any] = {"kinds": list(self.kinds), "reach_m": self.reach_m, "tags": list(self.tags),
                                "clues": [clue.to_clue() for clue in self.clues if not clue.off],
                                "camera": None if self.laid_with is None else self.laid_with.to_camera()}
        if self.pattern:
            said["items"] = [ItemIn.model_validate(item).to_item() for item in self.pattern["items"]]
            said["pairs"] = [PairIn.model_validate(pair).to_pair() for pair in self.pattern["pairs"]]
            said["radius_m"] = self.pattern["radius_m"]
        if self.elements:
            from .landmarks_above import ElementIn  # it reads this module

            for element in (ElementIn.model_validate(one) for one in self.elements):
                if element.off:
                    continue
                # a vehicle gives the scale alone: nothing of it is read off the map; an empty outline reads
                # what it rules out
                said["kinds"].extend(element.kinds_read())
                named = element.named()
                if named is not None:
                    said["tags"].append(named)
        return said


class ShapeIn(BaseModel):
    """An outline, a line or a point drawn under the photo, in the eye's frame: metres, +y ahead, +x right."""

    kind: Literal["polygon", "line", "point"]
    points: list[tuple[float, float]] = Field(min_length=1, max_length=SHAPE_POINTS_MAX)
    #: A drawn line's width on the ground, metres: it widens the room the line is looked for in.
    width: float | None = Field(default=None, ge=WIDTH_M[0], le=WIDTH_M[1], allow_inf_nan=False)

    @model_validator(mode="after")
    def _sane(self) -> ShapeIn:
        if self.kind == "polygon" and len(self.points) < 3:
            raise ValueError("an outline needs three points at least")
        if self.kind == "line" and len(self.points) < 2:
            raise ValueError("a line needs two points at least")
        if self.kind == "point" and len(self.points) != 1:
            raise ValueError("a point is one point")
        for x, y in self.points:
            if not _finite(x, y) or abs(x) > SHAPE_REACH_M or abs(y) > SHAPE_REACH_M:
                raise ValueError(f"a drawn shape stays within {SHAPE_REACH_M / 1000:.0f} km of the eye")
        return self

    def to_shape(self) -> grid.Shape:
        points = tuple((float(x), float(y)) for x, y in self.points)
        # the engine reads a drawn point as a line of one point: where it stands, nothing of its way
        return grid.Shape("line" if self.kind == "point" else self.kind, points)


class ClickIn(BaseModel):
    """Where the clue was clicked on the photo, as shares of its width and height."""

    u: float = Field(ge=0, le=1, allow_inf_nan=False)
    v: float = Field(ge=0, le=1, allow_inf_nan=False)


class GiveIn(BaseModel):
    """How loosely a drawn clue is held (`engine/landmarks/grid.Give`)."""

    distance: float = Field(default=grid.Give.distance, ge=GIVE_DISTANCE[0], le=GIVE_DISTANCE[1],
                            allow_inf_nan=False)
    angle: float = Field(default=grid.Give.angle, ge=0, le=GIVE_ANGLE_MAX, allow_inf_nan=False)
    metres: float = Field(default=grid.Give.metres, ge=0, le=GIVE_METRES_MAX, allow_inf_nan=False)

    def to_give(self) -> grid.Give:
        return grid.Give(self.distance, self.angle, self.metres)


class TraceIn(BaseModel):
    """A drawn clue's stroke on the photo, and a road's second edge, kept to draw it again; the search
    reads its `shape`."""

    photo: list[tuple[float, float]] = Field(default_factory=list, max_length=SHAPE_POINTS_MAX)
    edge: list[tuple[float, float]] | None = Field(default=None, max_length=SHAPE_POINTS_MAX)

    @field_validator("photo", "edge")
    @classmethod
    def _on_photo(cls, value: list[tuple[float, float]] | None) -> list[tuple[float, float]] | None:
        low, high = TRACE_SPAN
        if any(not _finite(u, v) or not (low <= u <= high and low <= v <= high) for u, v in value or ()):
            raise ValueError("a stroke stays on the photo")
        return value


def named_by(tag: str | None, text: str | None, query: str | None = None) -> str | None:
    """What a clue or a Pattern item is read by: its tag, its filter's name (`filters.name_of`), or its
    query's (`qlrun.name_of`). ValueError for more than one, or a filter or a query that does not read, said
    as their checkers say it."""
    if sum(given is not None for given in (tag, text, query)) > 1:
        raise ValueError("name a tag, a filter or a query, one of them")
    if query is not None:
        try:
            return qlrun.name_of(query)
        except ql.QLError as exc:
            raise ValueError(f"the query does not read at line {exc.line}, column {exc.col}: {exc}") from exc
    if text is None:
        return tag
    try:
        return filters.name_of(text)
    except filters.FilterError as exc:
        raise ValueError(f"the filter does not read: {exc}") from exc


class ClueIn(BaseModel):
    """One thing the photo shows, as the photo pane said it (`engine/landmarks/grid.Clue`)."""

    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    kind: grid.Kind
    bearing: float | None = Field(default=None, ge=-180, le=180, allow_inf_nan=False)
    slack: float = Field(default=3.0, ge=0, le=SLACK_MAX, allow_inf_nan=False)
    side: grid.Side | None = None
    band: grid.Band = "mid"
    distance_m: float | None = Field(default=None, ge=DISTANCE_M[0], le=DISTANCE_M[1], allow_inf_nan=False)
    seen: bool = True
    sure: bool = False
    shape: ShapeIn | None = None
    #: How it was given: clicked (a bearing or a side), or drawn on the photo or on the plan (a shape).
    how: grid.How = "click"
    give: GiveIn = Field(default_factory=GiveIn)
    #: A drawn line the eye stands on (a road under the feet).
    on_eye: bool = False
    #: Whether a miss on the map may count against a place: auto, maybe (never), surely (always).
    mapped: grid.Mapped = "auto"
    #: Kept to draw the clue again; the search reads `bearing` and `slack`, or the drawn `shape`.
    click: ClickIn | None = None
    trace: TraceIn | None = None
    #: Switched off by the analyst: kept with the search, left out of every score and look.
    off: bool = False
    #: What it is more closely than its kind (`engine/landmarks/tags`): `key=value`, or `key=*` for any
    #: value. A tag the map tiles carry is read as its own kind; any other, from a country pack, as `kind`.
    tag: str | None = Field(default=None, max_length=200, pattern=tags.TAG_PATTERN)
    #: Or an Overpass tag filter (`engine/landmarks/filters`): `[shop][name~"^BLA",i]`, read as `kind`.
    filter: str | None = Field(default=None, min_length=1, max_length=filters.TEXT_MAX)
    #: Or an Overpass query (`engine/landmarks/qlrun`): what its `out` statements give, read as `kind`.
    query: str | None = Field(default=None, min_length=1, max_length=qlrun.THING_TEXT_MAX)
    #: A building's storeys counted on the photo, and its height, metres: each [least, most] when said.
    floors: list[Annotated[int, Field(ge=1, le=FLOORS_MOST)]] | None = Field(default=None, min_length=2, max_length=2)
    height_m: list[Annotated[float, Field(gt=0, le=HEIGHT_MOST_M, allow_inf_nan=False)]] | None = Field(
        default=None, min_length=2, max_length=2)

    def named(self) -> str | None:
        """What the engine reads it by: its tag, its filter (the one tag it amounts to, else its text), or
        its query (`qlrun.NAME_PREFIX` and its text)."""
        return named_by(self.tag, self.filter, self.query)

    @model_validator(mode="after")
    def _placed(self) -> ClueIn:
        if self.how == "click":
            if self.bearing is None and self.side is None:
                raise ValueError("a clue is clicked on the photo (a bearing) or put to a side")
            if self.shape is not None and self.shape.kind == "point":
                raise ValueError("a clicked clue's shape is an outline or a line")
        elif self.shape is None:
            raise ValueError("a drawn clue needs its shape")
        if self.on_eye and (self.shape is None or self.shape.kind != "line" or self.how == "click"):
            raise ValueError("only a drawn line passes under the eye")
        for said, what in ((self.floors, "storeys"), (self.height_m, "height")):
            if said is not None and (self.kind != "buildings" or said[0] > said[1]):
                raise ValueError(f"a building's {what} is said as [least, most]")
        named = self.named()
        entry = tags.get(named) if named is not None else None
        if entry is not None and self.kind != entry.reads_as:
            raise ValueError(f"the tag {named} is read as {entry.reads_as}: send that kind with it")
        return self

    def to_clue(self) -> grid.Clue:
        give = self.give.to_give()
        if self.shape is not None and self.shape.kind == "line" and self.shape.width is not None:
            # a wide road is looked for at least half its width aside
            give = grid.Give(give.distance, give.angle, max(give.metres, self.shape.width / 2))
        return grid.Clue(
            self.id, self.kind, self.bearing, self.slack, self.side, self.band, self.distance_m,
            self.seen, self.sure, None if self.shape is None else self.shape.to_shape(),
            how=self.how, give=give, on_eye=self.on_eye, mapped=self.mapped, tag=self.named(),
            floors=None if self.floors is None else (self.floors[0], self.floors[1]),
            height_m=None if self.height_m is None else (self.height_m[0], self.height_m[1]),
        )


def _one_each(clues: list[ClueIn]) -> list[ClueIn]:
    if len({clue.id for clue in clues}) != len(clues):
        raise ValueError("two clues share an id")
    return clues


#: What is said when every clue of a score or a look is switched off.
ALL_OFF = "Every clue is switched off: switch one on to search."


def switched_on(clues: list[ClueIn]) -> list[ClueIn]:
    """The clues the analyst left on; a 422 when none is (a saved search may hold clues switched off)."""
    on = [clue for clue in clues if not clue.off]
    if not on:
        raise HTTPException(status_code=422, detail=ALL_OFF)
    return on


Clues = Annotated[list[ClueIn], AfterValidator(_one_each)]


class CheckIn(BaseModel):
    """The analyst's look at the imagery where a clue should stand from a place: yes or no."""

    lat: float = Field(ge=-terrain.MAX_LAT, le=terrain.MAX_LAT, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    clue: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    verdict: Literal["yes", "no"]

    def to_check(self) -> grid.Check:
        return grid.Check(self.lat, self.lon, self.clue, self.verdict)


Checks = Annotated[list[CheckIn], Field(max_length=CHECKS_MAX)]


class LaidWithIn(BaseModel):
    """How the shapes drawn on the photo were laid on the ground (`score.Camera`): the lens's width across
    the photo they were read through (the middle of the range the pane read them with), its projection, the
    eye's height and what it stood on, and whether the search should try other lenses or heights, the
    analyst having said none."""

    fov_deg: float = Field(gt=0.0, le=360.0, allow_inf_nan=False)
    projection: Literal["camera", "panorama"] = "camera"
    eye_height_m: float = Field(gt=EYE_HEIGHT_M[0], le=EYE_HEIGHT_M[1], allow_inf_nan=False)
    eye: Literal["standing", "vehicle", "roof", "drone"] = "standing"
    search_lens: bool = False
    search_height: bool = False

    def to_camera(self) -> Camera:
        return Camera(self.fov_deg, self.eye_height_m, self.projection, self.eye, self.search_lens,
                      self.search_height)


class SearchedIn(AreaIn):
    """What a search is asked of a loaded area: its id, the area it was loaded for, the clues, the facing
    and the analyst's checks (a check naming no clue of the search is left alone)."""

    prepared: str = Field(pattern=PREPARED_ID)
    clues: Clues = Field(min_length=1, max_length=CLUES_MAX)
    #: The compass directions the photo may face, none for any.
    facing: Annotated[list[Direction], AfterValidator(_once)] = Field(default_factory=list, max_length=8)
    checks: Checks = Field(default_factory=list)


class PlanIn(SearchedIn):
    """A plan drawn from memory, its shapes in the eye's frame (metres, +y the way the photo faces)."""


class ScoreIn(SearchedIn):
    """A score asked of clues, and how the photo's drawn shapes were laid, when the search is to try other
    lenses or eye heights."""

    laid_with: LaidWithIn | None = None


LoadIn.model_rebuild()  # it names the clues, written after it


# -- the map data for an area ------------------------------------------------------------


@router.post("/landmarks/estimate")
def estimate_area(body: LoadIn) -> dict[str, Any]:
    """What loading the area's map data would take, said before it is asked: no network."""
    try:
        return dict(data.estimate(body.corners(), prepared=body.prepared, **body.needs()))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _status(prepared: str) -> dict[str, Any]:
    try:
        return {"id": prepared, **data.status(prepared)}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="no map data is loading or loaded under that id") from exc


@router.post("/landmarks/prepare")
def prepare_area(body: LoadIn) -> dict[str, Any]:
    """Start loading the area's map data in the background, on the analyst's press. The same area
    and kinds give the same id."""
    try:
        prepared = data.prepare(body.corners(), **body.needs())
    except ValueError as exc:  # too big to load, said as `estimate` says it
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _status(prepared)


@router.get("/landmarks/prepare/{prepared}")
def prepare_status(prepared: Prepared) -> dict[str, Any]:
    """How far the loading is: `{id, state, tiles, done, megabytes, missing}`. A load that ends
    makes the data module let an older map go, and its score cache goes here."""
    _release(prepared)
    return _status(prepared)


@router.post("/landmarks/prepare/{prepared}/cancel")
def prepare_cancel(prepared: Prepared) -> dict[str, Any]:
    """Stop loading the area's map data; its score cache goes with it."""
    data.cancel(prepared)
    _let_go(prepared)
    return _status(prepared)


@router.get("/landmarks/coverage/{prepared}")
def area_coverage(prepared: Prepared) -> dict[str, Any]:
    """How complete the map is over the area, tile by tile as it loads, and what that says."""
    _release(prepared)
    try:
        return dict(coverage.tiles(prepared))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="no map data is loading or loaded under that id") from exc


# -- the score -------------------------------------------------------------------------


#: Each loaded area's score cache, the one used last at the end. A cache holds its area's map and
#: what was read off it, up to hundreds of MB, so there are never more of them than maps the data
#: module keeps (`data.STACKS_KEPT`), and one goes as soon as the data module lets its map go.
_HELD: OrderedDict[str, score.Cache] = OrderedDict()
_HELD_LOCK = threading.Lock()
#: One score at a time: each can hold a gigabyte while it runs.
_SCORING = threading.Lock()


def _let_go(prepared: str) -> None:
    with _HELD_LOCK:
        _HELD.pop(prepared, None)


def _release(subject: str) -> grid.MapStack | None:
    """Let go of every cache whose map the data module no longer keeps; the subject's map, or None.

    Asking `data.stack` counts as using a map, so the caches are asked about oldest first and the
    area the request is about last: the data module keeps letting maps go in the order the analyst
    used them. Not asked when a load starts, when the new area has no map to be asked last.
    """
    with _HELD_LOCK:
        for prepared in [held for held in _HELD if held != subject]:
            if data.stack(prepared) is None:
                del _HELD[prepared]
        stack = data.stack(subject)
        if stack is None:
            _HELD.pop(subject, None)
    return stack


def _same_area(a: list[tuple[float, float]], b: list[tuple[float, float]] | None) -> bool:
    return b is not None and len(a) == len(b) and all(
        abs(x[0] - y[0]) < 1e-7 and abs(x[1] - y[1]) < 1e-7 for x, y in zip(a, b)
    )


def _cache(prepared: str) -> score.Cache:
    with _HELD_LOCK:
        cache = _HELD.get(prepared)
        if cache is None:
            cache = _HELD[prepared] = score.Cache()
        _HELD.move_to_end(prepared)
        while len(_HELD) > data.STACKS_KEPT:
            _HELD.popitem(last=False)
    return cache


#: What is said of an area whose map data is not loaded (or no longer kept).
NOT_LOADED = "This area's map data is not loaded yet: load it first."


def _to_search(body: SearchedIn) -> tuple[grid.MapStack, list[tuple[float, float]], list[grid.Clue]]:
    """What a search reads: the area's map, its corners and the clues switched on. An area not loaded, or
    changed since, is refused."""
    stack = _release(body.prepared)
    if stack is None:
        raise HTTPException(status_code=409, detail=NOT_LOADED)
    corners = body.corners()
    if not _same_area(corners, data.area_of(body.prepared)):
        raise HTTPException(status_code=409, detail="The area changed since its map data was loaded: load it again.")
    return stack, corners, [clue.to_clue() for clue in switched_on(body.clues)]


def _views(prepared: str, stack: grid.MapStack, clues: list[grid.Clue]) -> dict[tuple[str, str], tags.View]:
    """What each tag the clues name reads. `_SCORING` is held: they are read one at a time."""
    try:
        return {(clue.tag, clue.kind): tags.view(prepared, stack, clue.tag, clue.kind)
                for clue in clues if clue.tag is not None}
    except tags.NotRead as exc:
        raise HTTPException(status_code=409, detail=NOT_LOADED) from exc


@router.post("/landmarks/plan")
def search_plan(body: PlanIn) -> dict[str, Any]:
    """The places in the area where the plan drawn lies best on the map (`engine/landmarks/planned`): the
    ground a photo shows, drawn from memory as seen from above, its distances rough.

    Synchronous, some seconds to a minute by the area's size, run off the event loop; one search at a time.
    """
    stack, corners, clues = _to_search(body)
    with _SCORING:
        views = _views(body.prepared, stack, clues)
        try:
            result = planned.search(stack, corners, clues, facing=body.facing or None,
                                    checks=[check.to_check() for check in body.checks], tags=views)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["thin"] = coverage.thin_lines(stack)
    result["said"] = sorted({view.says for view in views.values() if view.says})
    result["reading"] = any(view.version == "reading" for view in views.values())
    return result


@router.post("/landmarks/score")
def score_clues(body: ScoreIn) -> dict[str, Any]:
    """The places in the area ranked by how many clues the map holds where the photo puts them.

    Synchronous, run off the event loop as every plain route is; one at a time.
    """
    stack, corners, clues = _to_search(body)
    with _SCORING:
        views = _views(body.prepared, stack, clues)
        try:
            result = dict(score.score(stack, corners, clues, facing=body.facing or None, cache=_cache(body.prepared),
                                      checks=[check.to_check() for check in body.checks], tags=views,
                                      camera=body.laid_with.to_camera() if body.laid_with is not None else None,
                                      window=lambda box, res: data.window(body.prepared, box, res)))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["thin"] = coverage.thin_lines(stack)
    result["said"] = sorted({view.says for view in views.values() if view.says})  # a query thing cut, say
    # a country pack still read for the area: the screen searches again once it is in
    result["reading"] = any(view.version == "reading" for view in views.values())
    return result


# -- searches kept in the case -----------------------------------------------------------


class PictureIn(BaseModel):
    """The picture a search reads: a media of the case, or a still of a video at `time` seconds."""

    path: str = Field(min_length=1, max_length=1000)
    kind: Literal["image", "video"] = "image"
    time: float | None = Field(default=None, ge=0, le=1e7, allow_inf_nan=False)
    title: str = Field(default="", max_length=layout.MAX_TITLE)


class SpotIn(BaseModel):
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    heading: float | None = Field(default=None, ge=-360, le=720, allow_inf_nan=False)
    matched: int = Field(ge=0, le=COUNT_MAX)
    #: The clues the map holds against the place; none in a search saved before it was said.
    against: int | None = Field(default=None, ge=0, le=COUNT_MAX)
    of: int = Field(ge=0, le=COUNT_MAX)


class SummaryIn(BaseModel):
    """What a search keeps of its answer; the places past the first few are dropped."""

    of: int = Field(ge=0, le=COUNT_MAX)
    best: int = Field(ge=0, le=COUNT_MAX)
    spots: list[SpotIn] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _sane(self) -> SummaryIn:
        if self.best > self.of:
            raise ValueError("a place matches at most every clue")
        return self


class LaidIn(BaseModel):
    """The plan laid by hand on the map: where its eye stands and the way it faces."""

    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    heading: float = Field(ge=-360, le=720, allow_inf_nan=False)


class HorizonIn(BaseModel):
    """Where the horizon crosses the photo: `v` its height as a share of the photo's from the top (past
    the frame when it is out of the picture), `roll` its tilt in degrees, `give` how far it may be off (a
    share of the height), which the drawing reads distances through."""

    v: float = Field(ge=0.5 - HORIZON_OFF, le=0.5 + HORIZON_OFF, allow_inf_nan=False)
    roll: float = Field(default=0.0, ge=-45.0, le=45.0, allow_inf_nan=False)
    give: float = Field(default=HORIZON_GIVE, ge=0.0, le=HORIZON_GIVE_MAX, allow_inf_nan=False)


class CameraIn(BaseModel):
    """The camera a search's drawing is laid with: the horizon, and how high the eye stood."""

    horizon: HorizonIn | None = None
    eye_height_m: float = Field(default=1.6, ge=EYE_HEIGHT_M[0], le=EYE_HEIGHT_M[1], allow_inf_nan=False)
    eye: Literal["standing", "vehicle", "roof", "drone"] = "standing"


def _pattern(value: Any) -> Any:
    """A pattern from above as the frame pane keeps it: words and finite numbers, bounded, and once it holds
    a traced element, one the search from above takes (`landmarks_above.PatternIn`). Kept as it came."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("a pattern from above is an object")
    try:
        said = json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("a pattern from above holds words and finite numbers only") from exc
    if len(said) > ABOVE_MAX_CHARS:
        raise ValueError("the pattern from above says too much to keep")
    if value.get("elements"):
        from .landmarks_above import PatternIn  # it reads this module: imported when first asked

        PatternIn.model_validate(value)
    return value


def _traced(value: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A frame's traced elements a load is asked for, each read by the search from above's own model
    (`landmarks_above.ElementIn`); kept as they came."""
    from .landmarks_above import ElementIn  # it reads this module: imported when first asked

    for one in value:
        ElementIn.model_validate(one)
    return value


def _together(value: Any) -> Any:
    """A pattern as the pattern pane keeps it (`{items, radius_m, pairs}`, items switched off included),
    each part read by the pattern route's own models (`landmarks_pattern`); none while it is being made."""
    if value is None:
        return None
    from .landmarks_pattern import ITEMS_MAX, PAIRS_MAX, RADIUS_M, ItemIn, PairIn  # it reads this module

    if not isinstance(value, dict):
        raise ValueError("a pattern is an object")
    items, pairs = value.get("items") or [], value.get("pairs") or []
    if not isinstance(items, list) or not isinstance(pairs, list):
        raise ValueError("a pattern's items and pairs are lists")
    if len(items) > ITEMS_MAX or len(pairs) > PAIRS_MAX:
        raise ValueError(f"a pattern holds {ITEMS_MAX} items and {PAIRS_MAX} pairs at most")
    read = [ItemIn.model_validate(item) for item in items]
    joined = [PairIn.model_validate(pair) for pair in pairs]
    ids = [item.id for item in read]
    if len(set(ids)) != len(ids):
        raise ValueError("two items share an id")
    if any(pair.a not in ids or pair.b not in ids for pair in joined):
        raise ValueError("a pair names an item that is not in the pattern")
    radius = value.get("radius_m", 500.0)
    if isinstance(radius, bool) or not isinstance(radius, (int, float)) or not _finite(radius) \
            or not RADIUS_M[0] <= radius <= RADIUS_M[1]:
        raise ValueError(f"a pattern's radius runs from {RADIUS_M[0]:g} to {RADIUS_M[1]:g} metres")
    return {"items": [item.model_dump(exclude_none=True) for item in read], "radius_m": float(radius),
            "pairs": [pair.model_dump(exclude_none=True) for pair in joined]}


class SearchIn(BaseModel):
    """A search as the tool keeps it. Every part may be missing while it is being made."""

    picture: PictureIn | None = None
    #: The lens the photo was read through, as the photo pane keeps it (Find's words, the range).
    lens: dict[str, Any] | None = None
    clues: Clues = Field(default_factory=list, max_length=CLUES_MAX)
    area: Area | None = None
    laid: LaidIn | None = None
    summary: SummaryIn | None = None
    camera: CameraIn | None = None
    checks: Checks = Field(default_factory=list)
    #: Searched from the ground (the photo's clues), from above (a frame's traced pattern), or by a pattern
    #: of things standing together (no camera).
    mode: Literal["ground", "above", "pattern"] = "ground"
    above: Annotated[dict[str, Any] | None, BeforeValidator(_pattern)] = None
    pattern: Annotated[dict[str, Any] | None, BeforeValidator(_together)] = None

    @model_validator(mode="after")
    def _counted(self) -> SearchIn:
        """A summary counts no more than its mode can: clues from the ground, traced elements from above, a
        pattern's items and pairs."""
        if self.summary is None:
            return self
        # the other routes read this module: imported when first asked
        if self.mode == "ground":
            most, said = CLUES_MAX, "from the ground"
        elif self.mode == "above":
            from .landmarks_above import ELEMENTS_MAX

            most, said = ELEMENTS_MAX, "from above"
        else:
            from .landmarks_pattern import ITEMS_MAX, PAIRS_MAX

            most, said = ITEMS_MAX + PAIRS_MAX, "by pattern"
        counts = [self.summary.of, *(n for spot in self.summary.spots for n in (spot.of, spot.matched, spot.against or 0))]
        if max(counts) > most:
            raise ValueError(f"a search {said} counts {most} at most")
        return self

    @field_validator("picture", mode="before")
    @classmethod
    def _path_alone(cls, value: Any) -> Any:
        return {"path": value} if isinstance(value, str) else value

    @field_validator("lens", mode="before")
    @classmethod
    def _small(cls, value: Any) -> Any:
        """Measured before it is read as a dict, and refused with a number that is not finite."""
        if value is None:
            return None
        try:
            said = json.dumps(value, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("the lens holds words and finite numbers only") from exc
        if len(said) > LENS_MAX_CHARS:
            raise ValueError("the lens says too much to keep")
        return value

    def fields(self) -> dict[str, Any]:
        return {
            "picture": None if self.picture is None else self.picture.model_dump(),
            "lens": self.lens,
            "clues": [clue.model_dump() for clue in self.clues],
            "area": None if self.area is None else [[p.lat, p.lon] for p in self.area],
            "laid": None if self.laid is None else self.laid.model_dump(),
            "summary": None if self.summary is None else self.summary.model_dump(),
            "camera": None if self.camera is None else self.camera.model_dump(),
            "checks": [check.model_dump() for check in self.checks],
            "mode": self.mode,
            "above": self.above,
            "pattern": self.pattern,
        }


class NewSearchIn(SearchIn):
    """A search saved for the first time: named after its title, numbered past the names taken."""

    title: str | None = Field(default=None, max_length=layout.MAX_TITLE)


class SaveIn(SearchIn):
    """A search saved under its name. `old` is the name it was open under, to rename it in place."""

    old: str | None = Field(default=None, min_length=1, max_length=layout.MAX_TITLE)


def _picture_here(case: Case, picture: Any) -> bool | None:
    """Whether the picture a search reads is still in the case; None with no picture."""
    path = picture.get("path") if isinstance(picture, dict) else None
    if not path:
        return None
    try:
        return case.resolve_inside(str(path)).is_file()
    except CaseError:
        return False


def _check_picture(case: Case, body: SearchIn) -> None:
    if body.picture is not None and not _picture_here(case, body.picture.model_dump()):
        raise HTTPException(status_code=422, detail="The picture is not in the case.")


def search_spec(name: str) -> str:
    """The record a search's name stands for, as its delete and its preview read it."""
    return layout.landmark_search_rel(existing_stem(name, searches.FALLBACK))


def _one(case: Case, name: str) -> tuple[str, dict[str, Any]]:
    stem = existing_stem(name, searches.FALLBACK)
    record = searches.read(case, stem)
    if record is None:
        raise HTTPException(status_code=404, detail="No such search in the case.")
    return stem, record


@router.get("/cases/{case_id}/landmarks")
def list_searches(case_id: str) -> list[dict[str, Any]]:
    """The case's searches, newest first."""
    return searches.rows(get_case(case_id))


@router.get("/cases/{case_id}/landmarks/{name}")
def get_search(case_id: str, name: str) -> dict[str, Any]:
    """A search as it was kept, and whether its picture is still in the case."""
    case = get_case(case_id)
    stem, record = _one(case, name)
    return {**record, "name": stem, "picture_here": _picture_here(case, record.get("picture"))}


@router.post("/cases/{case_id}/landmarks")
def new_search(case_id: str, body: NewSearchIn) -> dict[str, Any]:
    """Keep a new search under the next free name its title gives."""
    case = get_case(case_id)
    _check_picture(case, body)
    title = body.title or (f"{body.picture.title} landmarks" if body.picture and body.picture.title else None)
    with case.lock:
        name = layout.free_stem(searches.taken(case), title, searches.FALLBACK)
        record, created = searches.save(case, name, body.fields())
    return {**searches.row(name, record), "created": created}


@router.put("/cases/{case_id}/landmarks/{name}")
def save_search(case_id: str, name: str, body: SaveIn) -> dict[str, Any]:
    """Keep a search under this name: a new one, the same one saved again, or the one open under
    `old` renamed to it first.

    Names answer to Windows and macOS, and to the Trash, as a map plate's do. A rename lands on
    its own, a change of case included: the record moves, its entity keeps its id and its links,
    and whatever names the record follows (`engine/renames.py`). The save then writes onto the
    new name like any other.
    """
    case = get_case(case_id)
    _check_picture(case, body)
    stem = slugify(name, searches.FALLBACK)
    old = existing_stem(body.old, searches.FALLBACK) if body.old is not None else None
    with case.lock:
        folder = case.subdir(layout.LANDMARKS_DIR)
        trashed = case.trashed_stems(layout.LANDMARKS_DIR)
        if old is not None and old != stem:
            if searches.read(case, old) is None:
                raise HTTPException(status_code=404, detail="No such search in the case.")
            if holders(folder, stem, source=old):
                raise HTTPException(status_code=409, detail="Another search already uses that name.")
            if stem.casefold() in trashed and not case_only(old, stem):
                raise HTTPException(status_code=409, detail="A search in the Trash uses that name.")
            rename_engine.rename_record(
                case, searches.TYPE, layout.landmark_search_rel(old), layout.landmark_search_rel(stem),
            )
        else:
            if holders(folder, stem, source=stem):
                raise HTTPException(status_code=409, detail="Another search already uses that name.")
            if searches.read(case, stem) is None and stem.casefold() in trashed:
                raise HTTPException(status_code=409, detail="A search in the Trash uses that name.")
        record, created = searches.save(case, stem, body.fields())
    return {**searches.row(stem, record), "created": created}


@router.delete("/cases/{case_id}/landmarks/{name}")
def delete_search(case_id: str, name: str) -> dict[str, Any]:
    """Delete a search to the Trash. The picture it read stays in the case."""
    case = get_case(case_id)
    with case.lock:
        _one(case, name)
        rel = search_spec(name)  # the same file `_one` read: one stem of one name
        result = delete_by_path(case, rel)
        if not result["deleted"]:
            artifact_engine.delete(case, {"type": searches.TYPE, "attrs": {"spec": rel}})
    return result


# -- what the area's map holds: its tags, and what a kind or a tag shows ------------------------


@router.get("/landmarks/tags/catalogue")
def tag_catalogue() -> dict[str, Any]:
    """Every tag a clue may name from a list: the map tiles' (`source` OpenStreetMap or Overture) and those
    a country pack names. `{groups, tags: [{tag, label, group, kind, reads_as, geometry, synonyms, source,
    osm, trusted}], note}`. Any other `key=value` may be typed."""
    return tags.catalogue()


#: A filter as a query carries it.
FilterQuery = Annotated[str | None, Query(alias="filter", min_length=1, max_length=filters.TEXT_MAX)]
#: The part of the area the map shows, `south,west,north,east` in degrees: a kind too many to draw over the
#: whole area is drawn whole there.
VIEW_PATTERN = r"^-?\d{1,3}(\.\d{1,12})?(,-?\d{1,3}(\.\d{1,12})?){3}$"
ViewQuery = Annotated[str | None, Query(max_length=120, pattern=VIEW_PATTERN)]


def _geojson(found: dict[str, Any]) -> JSONResponse:
    """A FeatureCollection sent as it is: plain lists and numbers already, so FastAPI's encoder, which walks
    each of twenty thousand outlines again, is left out."""
    return JSONResponse(found)


def _view(view: str | None) -> feature_engine.View | None:
    """A view read off the query, 422 when it is no box on the earth."""
    if view is None:
        return None
    south, west, north, east = (float(part) for part in view.split(","))
    if not feature_engine.valid_view((south, west, north, east)):
        raise HTTPException(status_code=422, detail="A view is south, west, north, east, south of north and west of east.")
    return south, west, north, east


@router.get("/landmarks/tags/{prepared}")
def area_tags(prepared: Prepared, filter_text: FilterQuery = None) -> dict[str, Any]:
    """The tags a loaded area holds and how many, from the disk alone: the tiles' tags, and a read country
    pack's (`pack.state` "reading" starts reading a pack on the disk for the area, in the background, with no
    network; ask again). Each entry is the catalogue's with `count`, `km` (a line) and `km2` (an area).

    With a `filter`, how many things it holds there instead: `{filter, count, kind, geometry, needs_pack,
    source, note}`, read as the map's eye reads them (`/landmarks/features`)."""
    stack = _release(prepared)
    if stack is None:
        raise HTTPException(status_code=409, detail=NOT_LOADED)
    if filter_text is not None:
        checked = filters.check(filter_text)
        if not checked["ok"]:
            raise HTTPException(status_code=422, detail=f"The filter does not read: {checked['error']}")
        try:
            shown = feature_engine.features(prepared, stack, filter_text=filter_text)
        except tags.NotRead as exc:
            raise HTTPException(status_code=409, detail=NOT_LOADED) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"filter": checked["filter"], "count": shown["count"], "kind": checked["kind"],
                "geometry": checked["geometry"], "needs_pack": checked["needs_pack"], "source": shown["source"],
                "note": shown["note"]}
    try:
        counted = dict(tags.counts(prepared))
        state = pack.area_state(prepared)
    except tags.NotRead as exc:
        raise HTTPException(status_code=409, detail=NOT_LOADED) from exc
    listed = pack.listing(prepared) if state["state"] == "ready" else []
    counted["tags"] = tags.in_order([*counted["tags"], *listed])
    counted["pack"] = {**state, "offer": pack.offer(data.area_of(prepared)) if state["state"] == "none" else ""}
    return counted


@router.get("/landmarks/features/{prepared}")
def area_features(prepared: Prepared, kind: grid.Kind | None = None,
                  tag: Annotated[str | None, Query(max_length=200, pattern=tags.TAG_PATTERN)] = None,
                  filter_text: FilterQuery = None, view: ViewQuery = None) -> JSONResponse:
    """The things of a kind, holding a tag, or matching a `filter`, in a loaded area, as a GeoJSON
    FeatureCollection the map draws (`engine/landmarks/features`): read from the disk alone, the nearest
    first, capped, with `count`, `truncated`, `source` and a `note` when there is nothing to show; only
    those meeting the `view` the map shows when one is given, with `in_view`."""
    if sum(asked is not None for asked in (kind, tag, filter_text)) != 1:
        raise HTTPException(status_code=422, detail="Ask for a kind, a tag or a filter.")
    box = _view(view)
    stack = _release(prepared)
    if stack is None:
        raise HTTPException(status_code=409, detail=NOT_LOADED)
    try:
        return _geojson(feature_engine.features(prepared, stack, kind=kind, tag=tag, filter_text=filter_text, view=box))
    except tags.NotRead as exc:
        raise HTTPException(status_code=409, detail=NOT_LOADED) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


#: The most roads seen from space the map's layer draws, and their coordinates, the nearest the area's
#: middle first: as the things of a kind are capped (`features.FEATURES_MAX`, `POINTS_MAX`).
SEEN_MAX = feature_engine.FEATURES_MAX
SEEN_POINTS_MAX = feature_engine.POINTS_MAX


@router.get("/landmarks/seen/{prepared}")
def area_seen(prepared: Prepared, view: ViewQuery = None) -> JSONResponse:
    """The roads seen from space that the map lacks over a loaded area (`engine/landmarks/mlroads`), as a
    GeoJSON FeatureCollection the map draws dashed: each with who saw it (`origin`), the nearest first,
    capped, with `count`, `truncated` and the `credits` to show; only those meeting the `view` the map
    shows when one is given, with `in_view`."""
    box = _view(view)
    stack = _release(prepared)
    if stack is None:
        raise HTTPException(status_code=409, detail=NOT_LOADED)
    lines = stack.detected.get("road", [])
    origins = stack.detected_origin.get("road", [])
    order = None if box is None else feature_engine.Near(stack.grid, box).lines
    found = mlroads.geojson(stack.grid, lines, origins, stack.detected_track.get("road", [False] * len(lines)),
                            SEEN_MAX, SEEN_POINTS_MAX, order)
    used = {mlroads.META if origin == mlroads.BOTH else origin for origin in origins}
    if mlroads.BOTH in origins:
        used.add(mlroads.MICROSOFT)
    found["credits"] = [mlroads.CREDITS[who] for who in (mlroads.META, mlroads.MICROSOFT) if who in used]
    return _geojson(found)


class QueryThingIn(BaseModel):
    """A clue's or a Pattern item's query, for its eye on the map: in a body, since a query outgrows a URL."""

    query: str = Field(min_length=1, max_length=qlrun.THING_TEXT_MAX)
    view: str | None = Field(default=None, max_length=120, pattern=VIEW_PATTERN)


@router.post("/landmarks/features/{prepared}")
def area_query_features(prepared: Prepared, body: QueryThingIn) -> JSONResponse:
    """What a query thing gives in a loaded area, as the GeoJSON FeatureCollection `GET` gives for a filter
    (`query` set, `source` where it was read from, `note` when nothing shows and why), capped and kept alike."""
    stack = _release(prepared)
    if stack is None:
        raise HTTPException(status_code=409, detail=NOT_LOADED)
    try:
        return _geojson(feature_engine.features(prepared, stack, query_text=body.query, view=_view(body.view)))
    except tags.NotRead as exc:
        raise HTTPException(status_code=409, detail=NOT_LOADED) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"The query does not read: {exc}") from exc


# -- OpenStreetMap country packs ---------------------------------------------------------------


def _pack_area(area: str) -> list[tuple[float, float]]:
    try:
        corners = pack.pack_area(area)
        _sized([LatLon(lat=lat, lon=lon) for lat, lon in corners])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return corners


@router.get("/landmarks/pack")
def pack_lookup(area: Annotated[str, Query(min_length=11, max_length=4000)], check: bool = False,
                tag: Annotated[str | None, Query(max_length=200, pattern=tags.TAG_PATTERN)] = None) -> dict[str, Any]:
    """Which OpenStreetMap country packs cover an area (`lat,lon,lat,lon,...`): every country it touches,
    each with its smallest extract, size, and whether it is on the disk and how old, the one covering most
    first. From the disk alone; `check=true` is the analyst's press that reads Geofabrik's list and the
    sizes. With a `tag` the map tiles don't carry, `says` why a pack would help."""
    corners = _pack_area(area)
    if check:
        try:
            found = pack.check(corners)
        except pack.Unavailable as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
    else:
        found = pack.lookup(corners)
    found["says"] = pack.wanting(tag, corners) if tag is not None and tags.get(tag) is None else ""
    return found


class PackIn(BaseModel):
    """A pack, by Geofabrik's id ("yemen", "us/california")."""

    id: str = Field(min_length=1, max_length=81, pattern=pack.PACK_ID)

    @field_validator("id")
    @classmethod
    def _plain(cls, value: str) -> str:
        if not pack.valid_id(value):
            raise ValueError("not a pack's id")
        return value


@router.post("/landmarks/pack")
def pack_download(body: PackIn) -> dict[str, Any]:
    """Download a pack, on the analyst's press, its size said first by the lookup. Follow it with
    `GET /landmarks/pack/state`; stop it with `POST /landmarks/pack/cancel`."""
    try:
        return pack.start(body.id)
    except pack.Refused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/landmarks/pack/state")
def pack_progress(id: Annotated[str, Query(min_length=1, max_length=81, pattern=pack.PACK_ID)]) -> dict[str, Any]:
    """How a pack stands: `kept` (with its age), `downloading` (with its progress), `failed` or `none`."""
    if not pack.valid_id(id):
        raise HTTPException(status_code=422, detail="not a pack's id")
    return pack.pack_state(id)


@router.post("/landmarks/pack/cancel")
def pack_cancel(body: PackIn) -> dict[str, Any]:
    """Stop a pack's download; what came in is thrown away."""
    return pack.cancel(body.id)


@router.delete("/landmarks/pack")
def pack_remove(id: Annotated[str, Query(min_length=1, max_length=81, pattern=pack.PACK_ID)]) -> dict[str, Any]:
    """Delete a kept pack and what was read of it, on the analyst's press: its state ("none") with the
    megabytes freed (`freed_mb`). 409 while it downloads."""
    if not pack.valid_id(id):
        raise HTTPException(status_code=422, detail="not a pack's id")
    try:
        return pack.remove(id)
    except pack.Refused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


# -- Overpass filters ----------------------------------------------------------------------------


class FilterIn(BaseModel):
    """A filter as the analyst types it."""

    text: str = Field(min_length=1, max_length=filters.TEXT_MAX)


@router.post("/landmarks/filters/check")
def filter_check(body: FilterIn) -> dict[str, Any]:
    """A filter checked as it is typed (`engine/landmarks/filters.check`): `{ok: true, filter, name, tag,
    kind, geometry, needs_pack, says}`, or `{ok: false, error, at}` (200 either way: the box says why)."""
    return filters.check(body.text)


class QueryIn(BaseModel):
    """A query pasted from Overpass Turbo."""

    text: str = Field(min_length=1, max_length=overpassql.TEXT_MAX)


@router.post("/landmarks/filters/parse")
def filter_query(body: QueryIn) -> dict[str, Any]:
    """A pasted Overpass query mapped to things and pairs (`engine/landmarks/overpassql.parse_query`):
    `{things, pairs, notes, skipped}`, everything it cannot map listed with why."""
    try:
        return overpassql.parse_query(body.text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


RUN_ID = r"^[A-Za-z0-9_-]{1,40}$"


class OverpassIn(BaseModel):
    """An Overpass query to run over a loaded area, under an id its caller may stop it by."""

    prepared: str = Field(pattern=PREPARED_ID)
    query: str = Field(min_length=1, max_length=ql.TEXT_MAX)
    run: str | None = Field(default=None, pattern=RUN_ID)


@router.post("/landmarks/overpass")
def overpass(body: OverpassIn) -> dict[str, Any]:
    """An Overpass query run on this machine over the area (`engine/landmarks/qlrun.run`): `{ok, source,
    elements (GeoJSON features), counts, style, csv, errors: [{line, col, message}], unsupported, needs_pack,
    says, truncated, took_s}`. 200 whether it ran or not: `errors` and `says` tell why."""
    if _release(body.prepared) is None:
        raise HTTPException(status_code=409, detail=NOT_LOADED)
    try:
        return qlrun.run(body.prepared, body.query, run_id=body.run)
    except tags.NotRead as exc:
        raise HTTPException(status_code=409, detail=NOT_LOADED) from exc


class OverpassCheckIn(BaseModel):
    """An Overpass query as the analyst types it."""

    query: str = Field(min_length=1, max_length=ql.TEXT_MAX)


@router.post("/landmarks/overpass/check")
def overpass_check(body: OverpassCheckIn) -> dict[str, Any]:
    """A query read for its syntax as it is typed (`qlrun.check`): `{ok, errors: [{line, col, message}],
    statements, settings, style, tiles, tiles_why}`."""
    return qlrun.check(body.query)


class OverpassStopIn(BaseModel):
    """The id a running query was given."""

    run: str = Field(pattern=RUN_ID)


@router.post("/landmarks/overpass/cancel")
def overpass_cancel(body: OverpassStopIn) -> dict[str, bool]:
    """Stop a running query (`qlrun.cancel`): `{stopped}`, false when none ran under that id. `all` stops
    every one, a query a score or the map reads for a clue included."""
    return {"stopped": qlrun.cancel(body.run)}
