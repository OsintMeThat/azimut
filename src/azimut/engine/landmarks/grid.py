"""The shared vocabulary of Landmarks: the ground laid flat, a clue, and the map read over an area.

**Angles.** A *heading* is where the photo's centre line points, in compass degrees (0 north, 90 east).
A clue's *bearing* is relative to that line, in degrees, positive to the right, as a click on the photo
gives it through the lens. The thing then lies at compass azimuth ``heading + bearing``.

**The ground.** A `Grid` is a raster laid flat about a point (`lat0`, `lon0`), the projection Find uses
(engine/finder.py `_local`): x metres east, y metres north, row 0 on the north edge. Over the few tens
of kilometres a search covers, flat is metres off at most, well inside what the analyst can say.

**The plan.** A shape drawn under the photo is in the eye's own frame: the eye at (0, 0), +y straight
ahead along the photo's centre line, +x to the right. `to_world` turns it to a heading.

**The analyst is often wrong about distances.** A said band is searched `BAND_SLACK` times wider each
way, a measured distance `MEASURED_SLACK` times: the Half Dome looks close and stands 4 km away
(docs/FIND.md). Only the bearing, read off the photo, is held tight.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np

from .. import terrain

#: What a clue can be. Eight on purpose: a longer list asks the analyst to choose rather than look.
KINDS: tuple[str, ...] = ("road", "rail", "water", "buildings", "trees", "field", "worship", "tower")
Kind = Literal["road", "rail", "water", "buildings", "trees", "field", "worship", "tower"]

#: Kinds the map gives as points, which the angle between two of them can place (`score`).
POINT_KINDS: frozenset[str] = frozenset({"worship", "tower"})
#: Kinds whose map is near complete, the only ones a clue said *sure* may rule a place out on.
COMPLETE_KINDS: frozenset[str] = frozenset({"water"})

#: Distance bands, metres from the eye, as the analyst picks them.
BANDS: dict[str, tuple[float, float]] = {"near": (0.0, 300.0), "mid": (300.0, 2000.0), "far": (2000.0, 8000.0)}
#: "any" is a thing seen with no idea how far: looked for all along its ray, from just past the eye's own
#: ground (`ANY_NEAR_M`) to `REACH_MAX_M`, still the first of its kind that way.
Band = Literal["near", "mid", "far", "any"]
ANY_NEAR_M = 30.0
#: A said band is searched this many times wider each way.
BAND_SLACK = 2.0
#: A measured distance is searched this many times wider each way.
MEASURED_SLACK = 1.33
#: No clue is looked for farther than this.
REACH_MAX_M = 15_000.0
BANDS["any"] = (ANY_NEAR_M, REACH_MAX_M)

#: The wedge a thing off the frame stands in, relative to the centre line, degrees (start, end), clockwise.
SIDES: dict[str, tuple[float, float]] = {"left": (-135.0, -45.0), "right": (45.0, 135.0), "behind": (135.0, 225.0)}
Side = Literal["left", "right", "behind"]


@dataclass(frozen=True)
class Shape:
    """An outline or a line drawn under the photo, in the eye's frame: metres, +y ahead, +x right."""

    kind: Literal["polygon", "line"]
    points: tuple[tuple[float, float], ...]


#: How a clue was given: a click on the photo (V1: a bearing and a band), a shape drawn on the photo and
#: laid on the ground through the horizon, or a shape drawn straight on the plan (anywhere, behind included).
How = Literal["click", "photo", "plan"]
#: Whether the map is trusted to hold the clue's kind: `auto` reads the map's completeness there (`known`),
#: `maybe` never counts a miss against a place (it may simply not be mapped), `surely` always does.
Mapped = Literal["auto", "maybe", "surely"]


@dataclass(frozen=True)
class Give:
    """How loosely a drawn clue is held, which the analyst can widen or tighten by hand.

    `distance` widens every distance by that factor each way; `angle` is the ± degrees a drawn point may
    turn about the eye; `metres` is a floor on the sideways slack, so a thing drawn near the eye keeps room.
    """

    distance: float = BAND_SLACK
    angle: float = 8.0
    metres: float = 15.0


@dataclass(frozen=True)
class Check:
    """The analyst's own look at the imagery where a clue should stand from a place: `yes` or `no`."""

    lat: float
    lon: float
    clue: str
    verdict: Literal["yes", "no"]


@dataclass(frozen=True)
class Clue:
    """One thing the photo shows, as the analyst said it.

    `bearing` and `slack` come from the click and the lens (the slack widens with an unsure lens); a thing
    off the frame gives a `side` instead. `distance_m` is set only when it was measured (a known size, the
    dip under the horizon), and then replaces the band. `seen` False says there is none of `kind` that
    way, which counts against a place only where the map is complete enough to say so. `sure` lets the
    clue rule places out, and only on `COMPLETE_KINDS`.

    A clue drawn rather than clicked (`how` "photo" or "plan") holds its `shape` where it stands, behind the
    eye included, loosened by its `give`; `on_eye` says the eye stands on it (a road under the feet).
    `mapped` says whether a miss on the map may count against a place.

    `tag` names what it is more closely than its kind (`tags.py`: a mosque, a water tower, an unpaved road):
    it is then scored on that tag alone, read as `kind`.
    """

    id: str
    kind: str
    bearing: float | None = None
    slack: float = 3.0
    side: Side | None = None
    band: Band = "mid"
    distance_m: float | None = None
    seen: bool = True
    sure: bool = False
    shape: Shape | None = None
    how: How = "click"
    give: Give = field(default_factory=Give)
    on_eye: bool = False
    mapped: Mapped = "auto"
    tag: str | None = None
    #: A building's storeys counted on the photo, and its height, each a (least, most) range when said: only
    #: footprints whose storeys or height fit are found (`score._storeys_view`).
    floors: tuple[int, int] | None = None
    height_m: tuple[float, float] | None = None

    def span(self) -> tuple[float, float]:
        """The relative bearings the thing may stand at, degrees (start, end), clockwise from start."""
        if self.side is not None:
            return SIDES[self.side]
        bearing = 0.0 if self.bearing is None else self.bearing
        return bearing - self.slack, bearing + self.slack

    def reach(self) -> tuple[float, float]:
        """The distances it is looked for at, metres, with the slack the analyst's estimate deserves."""
        if self.distance_m is not None:
            near, far = self.distance_m / MEASURED_SLACK, self.distance_m * MEASURED_SLACK
        elif self.band == "any":
            near, far = BANDS["any"]
        else:
            low, high = BANDS[self.band]
            near, far = low / BAND_SLACK, high * BAND_SLACK
        return near, min(far, REACH_MAX_M)

    def mirrored(self) -> Clue:
        """The same clue seen in a mirror: the decoy run that tells whether a set of clues tells places apart."""
        side: Side | None = self.side
        if side == "left":
            side = "right"
        elif side == "right":
            side = "left"
        shape = None
        if self.shape is not None:
            shape = Shape(self.shape.kind, tuple((-x, y) for x, y in self.shape.points))
        bearing = None if self.bearing is None else -self.bearing
        return replace(self, bearing=bearing, side=side, shape=shape)


def to_world(points: np.ndarray, heading: float) -> np.ndarray:
    """Points in the eye's frame (N×2, +y ahead) turned to `heading`: metres east and north of the eye."""
    h = math.radians(heading)
    c, s = math.cos(h), math.sin(h)
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    x, y = pts[:, 0], pts[:, 1]
    return np.stack([x * c + y * s, -x * s + y * c], axis=1)


def azimuth(dx: np.ndarray, dy: np.ndarray) -> np.ndarray:
    """Compass degrees, 0 to 360, of a step `dx` metres east and `dy` north."""
    return np.degrees(np.arctan2(dx, dy)) % 360.0


@dataclass(frozen=True)
class Grid:
    """A raster laid flat on the ground about (`lat0`, `lon0`): square cells `res_m` wide, row 0 north.

    `x0` and `y0` are the west and south edges, metres east and north of the centre point.
    """

    lat0: float
    lon0: float
    res_m: float
    x0: float
    y0: float
    width: int
    height: int

    @classmethod
    def around(cls, area: Sequence[tuple[float, float]], res_m: float, margin_m: float = 0.0) -> Grid:
        """The grid over a polygon of (lat, lon) corners, widened by `margin_m` on every side."""
        lats = np.array([p[0] for p in area], dtype=np.float64)
        lons = np.array([p[1] for p in area], dtype=np.float64)
        lat0 = float((lats.min() + lats.max()) / 2)
        lon0 = float((lons.min() + lons.max()) / 2)
        x, y = local(lat0, lon0, lats, lons)
        x0 = float(x.min()) - margin_m
        y0 = float(y.min()) - margin_m
        width = max(1, math.ceil((float(x.max()) + margin_m - x0) / res_m))
        height = max(1, math.ceil((float(y.max()) + margin_m - y0) / res_m))
        return cls(lat0, lon0, res_m, x0, y0, width, height)

    @property
    def shape(self) -> tuple[int, int]:
        return self.height, self.width

    @property
    def top(self) -> float:
        """The north edge, metres north of the centre point."""
        return self.y0 + self.height * self.res_m

    def xy(self, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Metres east and north of the centre point."""
        return local(self.lat0, self.lon0, lat, lon)

    def latlon(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return from_local(self.lat0, self.lon0, x, y)

    def cell(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Fractional (column, row) of points in metres; cell (c, r) spans [c, c + 1) × [r, r + 1)."""
        return (np.asarray(x) - self.x0) / self.res_m, (self.top - np.asarray(y)) / self.res_m

    def centres(self) -> tuple[np.ndarray, np.ndarray]:
        """Metres east and north of every cell's centre, each `shape`."""
        xs = self.x0 + (np.arange(self.width) + 0.5) * self.res_m
        ys = self.top - (np.arange(self.height) + 0.5) * self.res_m
        return np.meshgrid(xs, ys)

    def bounds(self) -> tuple[float, float, float, float]:
        """(south, west, north, east) in degrees."""
        south, west = self.latlon(np.array(self.x0), np.array(self.y0))
        north, east = self.latlon(np.array(self.x0 + self.width * self.res_m), np.array(self.top))
        return float(south), float(west), float(north), float(east)

    def coarser(self, factor: int) -> Grid:
        """The same ground in cells `factor` times wider (the far bands are read on these)."""
        return Grid(
            self.lat0, self.lon0, self.res_m * factor, self.x0, self.y0,
            max(1, math.ceil(self.width / factor)), max(1, math.ceil(self.height / factor)),
        )


def local(lat0: float, lon0: float, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Metres east and north of (lat0, lon0), laid flat as Find lays its grid."""
    k = math.radians(1) * terrain.EARTH_RADIUS
    return (np.asarray(lon) - lon0) * k * math.cos(math.radians(lat0)), (np.asarray(lat) - lat0) * k


def from_local(lat0: float, lon0: float, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    k = math.radians(1) * terrain.EARTH_RADIUS
    return lat0 + np.asarray(y) / k, lon0 + np.asarray(x) / (k * math.cos(math.radians(lat0)))


#: Where a feature on the map came from, as `MapStack.origin` codes it (0 is nothing there). "Meta" and
#: "Microsoft" are roads their detectors saw from space and OpenStreetMap lacks (`mlroads.py`).
ORIGINS: tuple[str, ...] = ("", "OpenStreetMap", "Overture", "ESA WorldCover", "Meta", "Microsoft")


@dataclass
class MapStack:
    """What the map holds over a `Grid`, kind by kind, read once per area and kept while clues change.

    - `presence[kind]`: float32 `grid.shape`, the share of each cell the kind covers, 0 to 1 (a road or a
      stream is drawn a few metres wide, so a cell it crosses holds a small share, never 0).
    - `known[kind]`: float32 `grid.shape`, how far the map can be trusted to have that kind there, 0 to 1:
      1 where it is near complete, low where the map is thin (`coverage`). A miss scores nothing where it
      is low, and a `seen` False clue counts against a place only where it is high.
    - `origin[kind]`: uint8 `grid.shape`, the `ORIGINS` index of what filled the cell.
    - `points[kind]`: (N, 2) metres east and north, for `POINT_KINDS`.
    - `footprints`: building outlines, each (N, 2) metres, for a drawn building shape.
    - `parcels`: field and farmland outlines, each (N, 2) metres, for a drawn field shape.
    - `lines[kind]`: the centrelines of a line kind (road, rail, water) as the detail tiles draw them, each
      (N, 2) metres, cut at the tiles' edges: where they meet, the map's junctions stand (`score._crossings`).
    - `credits`: the line each source asks for, in the order they were read.
    - `missing`: the sources that could not be read, said to the analyst (the search runs without them).
    - `dropped`: the kinds a big area's coarser detail leaves out in its detail ring (`data.LOST_AT`), their
      `known` 0 there.
    - `footprint_height_m`, `footprint_min_height_m`, `footprint_floors`: float32, one each per footprint
      (parallel to `footprints`): its height and the level it starts at, metres, and its floors; NaN where
      the source does not say (Overture's `height`, `min_height`, `num_floors`; the tiles' `render_height`,
      `render_min_height`, and no floors).
    - `detected[kind]`: the roads Meta's and Microsoft's detectors saw that OpenStreetMap lacks (key "road"),
      each (N, 2) float32 metres like `lines`, ends laid on the mapped roads they meet (`conflate.py`);
      `detected_origin[kind]` says who saw each ("Meta", "Microsoft" or "both"), `detected_track[kind]`
      whether Meta calls it a track. They are drawn in `presence` too, under what OpenStreetMap draws.
    - `mapped[kind]`: the kind's `presence` as the map drew it, before the detected roads joined it; only
      for a kind they joined. Read where a thing would count against a place.
    """

    grid: Grid
    presence: dict[str, np.ndarray] = field(default_factory=dict)
    known: dict[str, np.ndarray] = field(default_factory=dict)
    origin: dict[str, np.ndarray] = field(default_factory=dict)
    points: dict[str, np.ndarray] = field(default_factory=dict)
    footprints: list[np.ndarray] = field(default_factory=list)
    parcels: list[np.ndarray] = field(default_factory=list)
    lines: dict[str, list[np.ndarray]] = field(default_factory=dict)
    credits: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    dropped: frozenset[str] = field(default_factory=frozenset)
    footprint_height_m: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.float32))
    footprint_min_height_m: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.float32))
    footprint_floors: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.float32))
    detected: dict[str, list[np.ndarray]] = field(default_factory=dict)
    detected_origin: dict[str, list[str]] = field(default_factory=dict)
    detected_track: dict[str, list[bool]] = field(default_factory=dict)
    mapped: dict[str, np.ndarray] = field(default_factory=dict)
