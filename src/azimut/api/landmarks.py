"""Landmarks: where a photo was taken, from the things it shows (`engine/landmarks`).

The analyst draws an area, is told how much map data it needs (`estimate`, no network), loads
it on a press (`prepare`, in the background, followed and stopped here), and scores the photo's
clues over it (`score`), again each time a clue changes. The map read for an area stays in
memory under an opaque id; a score names it and the area it was read for, and is refused when
either is not the one loaded. A search is kept in the case by name (`engine/landmarks/searches`).

Everything a request carries is bounded here: corners, clues, outlines, distances, angles, the
give a drawn clue is held with, the analyst's checks, the camera a search keeps. A clue is clicked
(V1: a bearing or a side) or drawn (`how` photo or plan: a shape in the eye's frame).
"""

from __future__ import annotations

import json
import math
import threading
from collections import OrderedDict
from typing import Annotated, Any, Literal, get_args

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
import numpy as np
from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, field_validator, model_validator

from .. import layout
from ..engine import artifacts as artifact_engine
from ..engine import renames as rename_engine
from ..engine import terrain
from ..engine.landmarks import coverage, data, grid, score, searches
from ..workspace import Case, CaseError
from .cases import delete_by_path, get_case
from .naming import case_only, existing_stem, holders, slugify

router = APIRouter(prefix="/api", tags=["landmarks"])

#: An area's corners.
AREA_CORNERS = (3, 100)
#: The least ground worth searching, square metres.
AREA_MIN_M2 = 1e4
#: The widest an area reaches north to south or east to west, metres. What it costs to load is
#: the data's to say (`estimate`); this only keeps a request from asking for a continent.
AREA_SPAN_MAX_M = 60_000.0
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
#: elements of 200 points fit in about a third of it.
ABOVE_MAX_CHARS = 1_000_000
#: The words the lens is kept in, as the photo pane writes them (characters of JSON).
LENS_MAX_CHARS = 4000
#: A search's save, read by `server.BulkBodyLimit` before it is parsed: the widest search the
#: fields allow (30 drawn clues of 200 points with their strokes, 200 checks, 100 corners, 100 places,
#: a pattern from above of 60 elements of 200 points) is about two thirds of it.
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


def _every_kind() -> list[grid.Kind]:
    return list(get_args(grid.Kind))


class AreaIn(BaseModel):
    area: Area

    def corners(self) -> list[tuple[float, float]]:
        return [(p.lat, p.lon) for p in self.area]


class LoadIn(AreaIn):
    """What an area's map data is read for: the area, and the kinds of things the clues name."""

    kinds: Annotated[list[grid.Kind], AfterValidator(_once)] = Field(
        default_factory=_every_kind, min_length=1, max_length=len(grid.KINDS),
    )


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
        return self

    def to_clue(self) -> grid.Clue:
        give = self.give.to_give()
        if self.shape is not None and self.shape.kind == "line" and self.shape.width is not None:
            # a wide road is looked for at least half its width aside
            give = grid.Give(give.distance, give.angle, max(give.metres, self.shape.width / 2))
        return grid.Clue(
            self.id, self.kind, self.bearing, self.slack, self.side, self.band, self.distance_m,
            self.seen, self.sure, None if self.shape is None else self.shape.to_shape(),
            how=self.how, give=give, on_eye=self.on_eye, mapped=self.mapped,
        )


def _one_each(clues: list[ClueIn]) -> list[ClueIn]:
    if len({clue.id for clue in clues}) != len(clues):
        raise ValueError("two clues share an id")
    return clues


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


class ScoreIn(AreaIn):
    """A score asked of a loaded area: its id, the area it was loaded for, the clues, the facing, and the
    analyst's checks (a check naming no clue of the score is left alone)."""

    prepared: str = Field(pattern=PREPARED_ID)
    clues: Clues = Field(min_length=1, max_length=CLUES_MAX)
    #: The compass directions the photo may face, none for any.
    facing: Annotated[list[Direction], AfterValidator(_once)] = Field(default_factory=list, max_length=8)
    checks: Checks = Field(default_factory=list)


# -- the map data for an area ------------------------------------------------------------


@router.post("/landmarks/estimate")
def estimate_area(body: LoadIn) -> dict[str, Any]:
    """What loading the area's map data would take, said before it is asked: no network."""
    try:
        return dict(data.estimate(body.corners(), body.kinds))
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
        prepared = data.prepare(body.corners(), body.kinds)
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


@router.post("/landmarks/score")
def score_clues(body: ScoreIn) -> dict[str, Any]:
    """The places in the area ranked by how many clues the map holds where the photo puts them.

    Synchronous, run off the event loop as every plain route is; one at a time.
    """
    stack = _release(body.prepared)
    if stack is None:
        raise HTTPException(status_code=409, detail="This area's map data is not loaded yet: load it first.")
    corners = body.corners()
    if not _same_area(corners, data.area_of(body.prepared)):
        raise HTTPException(status_code=409, detail="The area changed since its map data was loaded: load it again.")
    clues = [clue.to_clue() for clue in body.clues]
    with _SCORING:
        try:
            result = dict(score.score(stack, corners, clues, facing=body.facing or None, cache=_cache(body.prepared),
                                      checks=[check.to_check() for check in body.checks]))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    result["thin"] = coverage.thin_lines(stack)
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
    #: Searched from the ground (the photo's clues) or from above (a frame's traced pattern).
    mode: Literal["ground", "above"] = "ground"
    above: Annotated[dict[str, Any] | None, BeforeValidator(_pattern)] = None

    @model_validator(mode="after")
    def _counted(self) -> SearchIn:
        """A summary counts no more than its mode can: clues from the ground, traced elements from above."""
        if self.summary is None:
            return self
        if self.mode == "ground":
            most = CLUES_MAX
        else:
            from .landmarks_above import ELEMENTS_MAX  # it reads this module: imported when first asked

            most = ELEMENTS_MAX
        counts = [self.summary.of, *(n for spot in self.summary.spots for n in (spot.of, spot.matched, spot.against or 0))]
        if max(counts) > most:
            raise ValueError(f"a search {'from the ground' if self.mode == 'ground' else 'from above'} counts "
                             f"{most} at most")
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
