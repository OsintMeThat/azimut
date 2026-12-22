"""Landmarks from above: a frame seen from a drone or an aircraft, found on the map as a map.

Seen from above, a frame **is** a map whose place, turn and scale are unknown (and its tilt, when the
camera does not look straight down). The analyst traces the layout on the frame itself (roads, a junction,
house outlines, fields, trees, water) and the search lays that pattern over the area at every turn and
scale, and says where it lines up with the map best.

**The frame.** A traced point is (u, v), shares of the frame's width and height, (0, 0) its top left. In
pixels (u × width, v × height) about the frame's centre it is (a, b), b down.

**Straight down** (`view` "nadir") the frame is the ground up to a similarity: a pixel is the same size
everywhere. **Oblique** the ground is laid flat through a pinhole camera tilted `tilt` degrees from
straight down toward the frame's top, its roll taken off first. The horizon, when the frame shows it,
gives both: its roll (positive rising to the right), and the tilt from how far above the centre it runs (tan tilt = f / its height in
pixels, f the focal length in pixels). The lens gives f (`lens`: a horizontal field of view or a 35 mm
equivalent focal length, read across the diagonal as the Horizon tab reads it), `DEFAULT_HFOV_DEG` when
unsaid, and said so. Rays less than `HORIZON_MARGIN_DEG` under the horizon are cut: what is traced past
them is dropped.

**ρ, the frame's own unit.** A rectified point is in pixels at the frame's centre: with (a', b') the
pixel turned by the roll, ρ = (a' cos t, -b') × f / (b' sin t + f cos t), x to the right and y toward the
frame's top, the frame's centre at 0. Straight down that is (a, -b). One ρ is `k` metres on the ground,
the scale searched (metres per pixel at the frame's centre); the camera then flies k f cos t metres
above the ground. The same rectification is in the front (lib/landmarks/above/rectify.js), held to this
one by shared cases (rectify.cases.json).

**The scale** comes from what the analyst says, first that holds: a typed range of metres per pixel; the
drone's height (and the lens: unsaid, any of `HFOV_UNSAID`, zoomed lenses included, narrowed by the
buildings and vehicles traced when they agree, `BUILDING_ACROSS_M`); or sizes, the traced houses `HOUSE_ACROSS_M` across (the square root of their
area, their median), the roads given a width on the frame, `ROAD_WIDTH_M` wide unless said, and the
vehicles (`SCALE_ONLY`, traced for their size alone and never looked for on the map) `VEHICLE_LONG_M`
long. Size ranges that disagree are joined rather than crossed, and said so. A range is searched in log
steps, and kept within `SCALE_RATIO_MAX` (`LENS_RATIO_MAX` for a height through the unsaid lenses).

**The search.** On cells lined up with the map's (pooled until the pattern spans at most
`RADIUS_CELLS_MAX` cells from its centre; a small pattern's split down to a third of the map's, its
buildings drawn from their outlines), the pattern is drawn at every turn (`TURN_STEP_DEG`) and scale and
correlated with the map's layers (`cv2.matchTemplate`): a line by how close the map's lines of its kind
lie under it (a truncated chamfer, `closeness`), an outline by how much of it lies on buildings or on its
kind. Each element's share is read as odds: a hit of a layer is worth -ln of that layer's share about the
place (its background, over a disc as wide as the pattern), a miss ln(`MISS_RATE` / (1 - background))
times how far the map is trusted there (`known`). A road where every place has roads tells little, a
traced road the map lacks costs much where the map is complete and nothing where it is thin. Elements are
weighed by `WEIGHTS`. The heat holds, for each place of the pattern's centre, its best odds (the area's
best 254), turn and scale; each place keeps its best two turns at least `TURN_APART_DEG` apart.

**Named more closely.** An element may be named by an OpenStreetMap tag, an Overpass filter or an
Overpass query (`Element.named`, as a ground clue is: `tags.view` reads what it names over the area, its
query's caps and stops included). It is then read against what that names alone, its kind still giving its
form: a line against the named lines (or areas), an outline against the named areas, or their footprints
when they read as buildings, or, when the naming holds points (a mosque, a tower), by its middle against the
nearest of them (`point`). A naming that holds nothing in the area is said (`unmatched`) and left out, as a
kind the map data was not loaded for is. An element the map may lack (`mapped` "maybe") never counts
against a place: its misses cost nothing and it is never against.

**Closer.** The best `SHORTLIST` readings (a place and a turn), spread apart, are looked at closer as
points (`LINE_SAMPLES` along each line, inner points of each outline, an outline read against points by
its middle) on fine cells over the whole search (`_fields`: metres to the map's lines, drawn from the
detail tiles' own centrelines where the map kept them, and to its building outlines): first every scale
of the range, the place within a cell and the turn within a step, on a few points; the best `CLOSER` then
on every point, the turn by the degree. A scale the analyst said (typed, or from the height) is never left
on the way; one read off the sizes traced is given `FINE_SCALE_SLACK`. Each traced element is then
**found** (a line within `LINE_FOUND_M` of the map's on average, an outline whose inner points lie at least
`OUTLINE_FOUND` within `BUILDING_GIVE_M` of a footprint, an area `AREA_FOUND` of its kind, an outline's
middle within `LINE_FOUND_M`, or half its width, of a point), **against** (not found where the map is
trusted to hold its kind, `known` at least `KNOWN_HIGH`) or **unknown** (not found where the map is thin,
never against). The plain traced lines are then read again on the map's own centrelines (above_match):
each place moved to where its lines sit best, each line found by running the map's way within a few metres
once its offset is taken off, its junctions looked for, its fit weighed by how likely it was by chance
there; with the analyst's word that everything is traced, what the map draws untraced under the frame
counts against. Places rank by fewest against, then that evidence, then how closely every point fits,
then the odds. Fits are read with a give in proportion to the scale, and of poses that fit alike the one
nearest the reading looked at is kept (`_best_near`), so a dense map never pulls every place to the
smallest scale asked. A kind the map data was not loaded for is said, unread.

**How high.** A place's scale gives the camera's height through the lens: one height when the lens is
said; else the heights the lenses `HFOV_UNSAID` give at that scale, within the height said, and the lenses
that height implies (`heights`). Never a single height through the lens assumed.

**The analyst's checks.** Looking at the imagery where a place lays the frame, the analyst says yes (it
lies there) or no; a check naming `FRAME_CLUE` within `score.CHECK_M` of a place (its pattern centre or
its frame centre) settles it: yes ranks it first, every element checked; no puts it last, every element
against. A yes where no place was read is read there first, at every turn (`FORCED_MAX` at most).

**Read here.** A click on the heat names a place of the pattern's centre: `read_at` reads the frame there
as a yes is read, at every turn and scale the search allows, its centre kept within `HERE_CELLS` of the
heat's cells of the click, on the search's own cells and fields, and answers one spot shaped as the
search's.

**Nothing here.** An outline traced where the frame shows no building, no road, or neither (`EMPTY`, its
`none`) is no thing to find: it gives no scale and no junction, is never found, and never moves the
pattern's centre. At each place read closer, what the map holds inside it counts against the place as
what everything said traced leaves untraced does (above_match `Matcher.zones`): past a little slack, one
thing against; holding nothing, a small plus where the map is trusted. A spot says what each holds (`empty`).

**Measured** on the owner's workstation, two threads (/tmp scripts, not the suite): a 16 by 16 km area
(256 km²) at 25 m with 220 roads and 6,400 footprints, a village of 3 roads, 10 houses and a field over a
scale range of 2.3: 22 s, 0.3 GB on top of the map, the frame's centre found within 2 m. Over a real
3 by 3 km area near 13.17 N, 43.80 E (OpenStreetMap roads, 1,600 Overture footprints), frames made from
the map at three villages, straight down and tilted 45°, with roads and houses, houses only, or roads and
four houses: each found first, within 4 m, 4° and 8% of scale, in 2 to 4.5 s.

**The verifier** (`verify`) is separate and optional: given the imagery under a candidate and where the
frame should fall on it, it matches AKAZE features between the two, refines the pose with a RANSAC
homography and says how many matches agree. The search never calls it.

**A DJI original** says much of this in its XMP (`dji_facts`): the gimbal's pitch (the tilt), its yaw (the
turn), the height above the take-off point, sometimes the place. `picture_meta` reads it with the lens and
GPS the EXIF holds, and suggests the view, tilt, turn and height to search.
"""

from __future__ import annotations

import base64
import math
import re
import threading
import time
import weakref
from collections import OrderedDict
from collections.abc import Callable, Hashable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np

from .. import finder
from . import above_match, explain
from . import grid as g
from . import tags as tag_views
from .score import CHECK_M, CHECKED

View = Literal["nadir", "oblique"]
#: How an element is read: a line, the buildings' outlines, another kind's area, or an outline's middle
#: against points.
How = Literal["line", "buildings", "area", "point"]
#: Kinds traced only as lines, and only as outlines; water is either. A vehicle is traced as an outline
#: for its size alone: it gives the scale and is never looked for on the map (`SCALE_ONLY`).
LINE_ONLY = frozenset({"road", "rail"})
AREA_ONLY = frozenset({"buildings", "field", "trees", "vehicle", "empty"})
SCALE_ONLY = frozenset({"vehicle"})
#: An outline traced where the frame shows nothing (`Element.none`: no building, no road, or neither). It is no
#: thing to find: it gives no scale and no junction, is never found, and only what the map holds inside it
#: is read, against a place (above_match.Matcher, as `Pattern.complete` reads the frame).
EMPTY = "empty"
#: What an empty outline rules out, and the map kinds each reads.
NONE_OF = above_match.EMPTY_KINDS
EMPTY_ALONE = "A Nothing here outline only rules places out: trace something the map holds too, a road or a house."
#: The kind a named water outline's naming is read as when it says none of its own (a filter, a query, a
#: pack's tag): an area kind, so its lakes are filled rather than outlined (`view_kind`).
AREA_PROXY = "field"
#: What is said of a line named by something that holds points, and of a frame whose only trace is a vehicle.
POINTS_ON_A_LINE = "marks points, not a line: trace an outline round the thing instead"
VEHICLE_ALONE = "A vehicle only gives the scale: trace something the map holds too, a road or a house."

#: The steepest tilt from straight down searched; past it the frame is a photo from the ground.
TILT_MAX_DEG = 80.0
#: Rays less than this far under the horizon are cut: their ground is too far to trust.
HORIZON_MARGIN_DEG = 3.0
#: The lens when none is said (a drone's usual wide lens), and the lenses a height said with no lens is
#: searched through: from a zoom near its narrowest (strike and surveillance footage is nearly always
#: zoomed) to a drone's wide lens. A height through them spans `LENS_RATIO_MAX` scales at most, the most
#: zoomed let go first.
DEFAULT_HFOV_DEG = 70.0
HFOV_UNSAID = (5.0, 85.0)
LENS_RATIO_MAX = 16.0
#: The 35 mm frame's diagonal, which an equivalent focal length is held to (lib/horizon/camera.js).
FULL_FRAME_DIAGONAL_MM = math.hypot(36.0, 24.0)
#: What a house measures across (the square root of its area), a road's width unless said, and a car's or
#: a pickup's length (along its outline's long axis).
HOUSE_ACROSS_M = (7.0, 16.0)
#: What any building measures across, from a hut to a barn or a block of flats (their median): loose enough
#: to hold in every land, it narrows a height said with no lens.
BUILDING_ACROSS_M = (6.0, 40.0)
ROAD_WIDTH_M = (4.0, 9.0)
VEHICLE_LONG_M = (4.0, 6.0)
#: The widest scale range searched (max over min), and the scales a range is read at.
SCALE_RATIO_MAX = 4.0
SCALE_MPP = (0.005, 50.0)
#: Turns are tried every TURN_STEP_DEG, then by the degree closer.
TURN_STEP_DEG = 5.0
FINE_TURN_DEG = 1.0
#: The pattern spans at most this many cells from its centre at its largest scale (the map is pooled
#: until it does); scales step so its edge moves SCALE_MOVE_CELLS cells at most.
RADIUS_CELLS_MAX = 32
#: A small pattern is searched on the map's cells split this many times a side at most (its buildings
#: drawn from their outlines), as long as the area keeps under ANCHORS_MAX places.
SPLIT_MAX = 3
SCALE_MOVE_CELLS = 1.5
SCALE_STEP_RANGE = (1.03, 1.15)
#: The most places of the pattern's centre tried (cells inside the area): past it the map is pooled.
ANCHORS_MAX = 700_000
#: A line counts the map's lines within this many metres, nearer counting more (truncated chamfer); on the
#: cells the search sweeps first, within COARSE_TAU_M (or a cell and a half): at 40 m most of a village or
#: a mountain of tracks lies near some road, and a frame fitting there perfectly stood out from nothing.
LINE_TAU_M = 40.0
COARSE_TAU_M = 20.0
#: The distance said where the map holds none of a kind.
FAR_M = 1e6
#: Each element's weight in the score, by how it is read.
WEIGHTS: dict[str, float] = {"line": 1.0, "buildings": 0.4, "area": 0.75, "point": 1.0}
#: A traced element at the true place misses the map's layer this often though the map holds its kind
#: (tracing, the map's own offsets): what a miss costs. A layer's background is held within this range.
MISS_RATE = 0.1
BACKGROUND_RANGE = (0.02, 0.98)
#: The best places checked closer, at least this far apart (and PEAK_SHARE of the pattern's radius) or
#: TURN_APART_DEG of turn: each place keeps its best two turns that far apart.
SHORTLIST = 400
PEAK_SHARE = 0.25
#: Of those, the best this many after a first look closer are read closer still.
CLOSER = 80
#: Places laid from the trace's own geometry (above_match.seeds) are read on a few points each, the best
#: SEEDS_LOOKED spread apart weighed by the map's lines (Matcher.best), and the best SEEDS_CLOSER of those
#: read closer beside the shortlist: what cells too coarse for a small frame miss.
SEEDS_LOOKED = 400
SEEDS_CLOSER = 40
#: The places laid by the frame's buildings read closer when its lines were laid too (SEEDS_CLOSER when the
#: frame traces buildings alone): the lines' seeds find most places, the buildings' the rest.
HOUSES_CLOSER = 10
TURN_APART_DEG = 15.0
#: Closer, the pattern is read as points: LINE_SAMPLES along each line, an outline's inner points drawn
#: INNER_SHARE of the way in from its corners and sides (and a grid), POSE_CHUNK poses at a time.
LINE_SAMPLES = 24
INNER_SHARE = 0.6
POSE_CHUNK = 2048
#: The first, widest pass closer reads this many points of each element at most.
FIRST_POINTS = 4
#: Of poses that fit alike, the nearest the reading looked at is kept: each step away (a coarse cell, a turn
#: step, a scale step) lessens a fit this much, too little to outweigh a real difference.
SETTLE_NUDGE = 1e-5
#: Fine cells over the whole search, a whole fraction of the map's, FINE_CELLS_MAX of them at most and
#: never under FINE_RES_MIN_M; distances on them are kept to NEAR_CAP_M. The scale is tried over its
#: whole range widened FINE_SCALE_SLACK, in steps of FINE_SCALE_STEP.
FINE_CELLS_MAX = 16_000_000
FINE_RES_MIN_M = 2.0
FINE_SCALE_SLACK = 1.1
FINE_SCALE_STEP = 1.03
#: A building's inner point fits within BUILDING_TAU_M of a footprint, nearer counting more.
BUILDING_TAU_M = 8.0
NEAR_CAP_M = 63.75
#: An element is found: a line within this mean distance of the map's, an outline whose inner points lie
#: at least this much within BUILDING_GIVE_M of a footprint, an area holding its kind at least this much.
LINE_FOUND_M = 15.0
OUTLINE_FOUND = 0.5
BUILDING_GIVE_M = 4.0
AREA_FOUND = 0.4
#: The map is trusted to hold a kind past this share (coverage.py's `known`).
KNOWN_HIGH = 0.7
#: The analyst's look at the imagery where the frame would lie: a check naming this clue settles the
#: places within score.CHECK_M of it, yes confirmed, no ruled out. A yes where no place was read is read
#: there, at every turn, for FORCED_MAX checks at most.
FRAME_CLUE = "frame"
FORCED_MAX = 5
#: A reading where the analyst clicked on the heat (`read_at`), read as a yes there is, keeps its pattern
#: centre within this many of the heat's cells of the point clicked.
HERE_CELLS = 1.0
#: Places given, at least this far apart (and SPOT_SHARE of the pattern's radius), this many at most; this
#: many or more at the best level are said a tie (`_tied`).
SPOTS_MAX = 20
TIED_MIN = 2
SPOT_APART_M = 60.0
SPOT_SHARE = 0.5
#: Threads the turns are read on.
THREADS = 2
CACHE_BYTES = 256 * 2**20

#: The verifier: AKAZE features, Lowe's ratio, RANSAC's reprojection error in imagery pixels, and the
#: matches that must agree for a frame to fit the imagery.
VERIFY_RATIO = 0.8
VERIFY_REPROJECT_PX = 4.0
VERIFY_MIN_INLIERS = 15
VERIFY_MIN_SHARE = 0.25
VERIFY_SIDE_MAX = 2048

#: A DJI original's XMP sits near the head of the file; at most this much of it is read, the packet at
#: most XMP_MAX bytes.
XMP_HEAD_BYTES = 1 << 20
XMP_MAX = 256 * 1024
#: How far the height above the take-off point is trusted (the ground under the frame may not be the
#: take-off's): this share or this many metres either way, whichever is more.
ALTITUDE_SLACK = (0.15, 15.0)
#: The give on a turn the gimbal's yaw says (its compass can be off).
YAW_GIVE_DEG = 10.0


# -- what one area's searches share ---------------------------------------------------------------


class Cache:
    """What the searches over one map share: its layers read for a pattern's kinds, kept while the
    pattern changes, `budget` bytes at most (the oldest go first).

    The map itself is held weakly: when the data module lets it go, nothing here keeps it alive, and what
    was read off it goes with it.
    """

    def __init__(self, budget: int = CACHE_BYTES) -> None:
        self.budget = budget
        self.lock = threading.Lock()
        self._map: weakref.ref[g.MapStack] | None = None
        self._items: OrderedDict[Hashable, tuple[Any, int]] = OrderedDict()
        self._bytes = 0

    @property
    def nbytes(self) -> int:
        return self._bytes

    def bind(self, stack: g.MapStack) -> None:
        if self._map is None or self._map() is not stack:
            self.clear()
            # the readings go with the map: nothing here outlives it
            self._map = weakref.ref(stack, lambda _gone: self.clear())

    def clear(self) -> None:
        self._items.clear()
        self._bytes = 0

    def get(self, key: Hashable, make: Callable[[], Any]) -> Any:
        found = self._items.get(key)
        if found is not None:
            self._items.move_to_end(key)
            return found[0]
        value = make()
        size = _nbytes(value)
        self._items[key] = (value, size)
        self._bytes += size
        while self._bytes > self.budget and len(self._items) > 1:
            _, (_, dropped) = self._items.popitem(last=False)
            self._bytes -= dropped
        return value


def _nbytes(value: Any) -> int:
    if isinstance(value, np.ndarray):
        return int(value.nbytes)
    if isinstance(value, (tuple, list)):
        return sum(_nbytes(v) for v in value) + 64
    if hasattr(value, "__dataclass_fields__"):
        return sum(_nbytes(getattr(value, name)) for name in value.__dataclass_fields__) + 64
    return 64


# -- the traced pattern ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Lens:
    """How wide the camera saw: a horizontal field of view, or a 35 mm equivalent focal length."""

    hfov_deg: float | None = None
    focal35_mm: float | None = None


@dataclass(frozen=True)
class Element:
    """One thing traced on the frame: a line or an outline in frame shares (u, v), (0, 0) top left.

    `width` is a line's width as traced, a share of the frame's width; `width_m` what it measures on the
    ground as said (low, high). Both feed the scale (`scale_range`), never the search itself. `named` is
    what it is more closely than its kind (a tag, a filter's or a query's name, as `api.landmarks.named_by`
    gives it): it is matched against only what that names (`Reading`). `mapped` "maybe": the map may lack
    it, so a miss never counts against a place. `none`, for an `EMPTY` outline, what the frame shows none of
    there (`NONE_OF`).
    """

    id: str
    kind: str
    shape: Literal["line", "polygon"]
    points: tuple[tuple[float, float], ...]
    width: float | None = None
    width_m: tuple[float, float] | None = None
    named: str | None = None
    mapped: Literal["auto", "maybe"] = "auto"
    none: Literal["buildings", "roads", "both"] = "buildings"


@dataclass(frozen=True)
class Pattern:
    """A frame seen from above and what was traced on it.

    `width`, `height`: the frame in pixels. `tilt_deg` from straight down (oblique), or `horizon` (v at the
    frame's middle, roll degrees, positive when the line rises to the right, as the sketch's horizon reads
    it, lib/landmarks/sketch/ground.js). `scale` a typed range
    of metres per pixel at the frame's centre; `height_m` the camera's height range; `turn` a compass
    azimuth for the frame's top and its give (degrees), from the file's metadata. `complete`: the analyst
    traced every road and house the frame shows, so what the map draws under it untraced counts against a
    place (above_match.Matcher). `junctions` is the analyst's word on pairs of traced lines (their ids,
    "meet" or "pass"): lines said to meet are a junction where the hand left a gap, and one the map holds
    both lines of without their meeting counts against a place; lines said to pass are never one.
    """

    width: int
    height: int
    elements: tuple[Element, ...]
    view: View = "nadir"
    tilt_deg: float | None = None
    horizon: tuple[float, float] | None = None
    lens: Lens | None = None
    scale: tuple[float, float] | None = None
    height_m: tuple[float, float] | None = None
    turn: tuple[float, float] | None = None
    complete: bool = False
    junctions: tuple[tuple[str, str, Literal["meet", "pass"]], ...] = ()


def focal_px(lens: Lens | None, width: int, height: int) -> float | None:
    """The focal length in pixels a lens gives a frame, None when the lens says nothing."""
    if lens is None:
        return None
    if lens.hfov_deg is not None:
        return width / 2 / math.tan(math.radians(lens.hfov_deg) / 2)
    if lens.focal35_mm is not None:
        # equivalent focal lengths hold the diagonal: the frame's diagonal in pixels over the 35 mm's
        return math.hypot(width, height) * lens.focal35_mm / FULL_FRAME_DIAGONAL_MM
    return None


def _focal_for(hfov_deg: float, width: int) -> float:
    return width / 2 / math.tan(math.radians(hfov_deg) / 2)


@dataclass(frozen=True)
class Camera:
    """How a frame lies over the ground: its size, focal length (pixels), tilt and roll (radians).

    `roll` is the horizon's slope on the frame's pixels, y down: positive runs down to the right, the
    opposite sign of the horizon's said roll.
    """

    width: int
    height: int
    f: float
    tilt: float = 0.0
    roll: float = 0.0
    lens_said: bool = True

    def _pixels(self) -> np.ndarray:
        """(u, v, 1) frame shares to (a', b', 1): pixels about the centre, the roll taken off."""
        c, s = math.cos(self.roll), math.sin(self.roll)
        to_px = np.array([[self.width, 0.0, -self.width / 2], [0.0, self.height, -self.height / 2], [0, 0, 1]])
        unroll = np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]])
        return unroll @ to_px

    def homography(self) -> np.ndarray:
        """3×3: frame shares (u, v, 1) to ρ (x right, y toward the frame's top, the centre at 0)."""
        f, c, s = self.f, math.cos(self.tilt), math.sin(self.tilt)
        rect = np.array([[f * c, 0.0, 0.0], [0.0, -f, 0.0], [0.0, s, f * c]])
        return rect @ self._pixels()

    def cut_b(self) -> float:
        """The rolled pixel row (b') above which rays are cut, `HORIZON_MARGIN_DEG` under the horizon."""
        return self.f * math.tan(self.tilt - math.radians(90.0 - HORIZON_MARGIN_DEG))

    def rolled(self, uv: np.ndarray) -> np.ndarray:
        pts = np.asarray(uv, dtype=np.float64).reshape(-1, 2)
        out = np.c_[pts, np.ones(len(pts))] @ self._pixels().T
        return out[:, :2]

    def rectify(self, uv: np.ndarray) -> np.ndarray:
        """(N, 2) frame shares to ρ; NaN where a point lies past the cut (too near the horizon)."""
        pts = np.asarray(uv, dtype=np.float64).reshape(-1, 2)
        homo = np.c_[pts, np.ones(len(pts))] @ self.homography().T
        rolled = self.rolled(pts)
        with np.errstate(divide="ignore", invalid="ignore"):
            out = homo[:, :2] / homo[:, 2:3]
        out[rolled[:, 1] < self.cut_b() - 1e-9] = np.nan
        return out

    def unrectify(self, rho: np.ndarray) -> np.ndarray:
        """(N, 2) ρ back to frame shares; NaN for ground no ray of the frame reaches."""
        pts = np.asarray(rho, dtype=np.float64).reshape(-1, 2)
        inverse = np.linalg.inv(self.homography())
        homo = np.c_[pts, np.ones(len(pts))] @ inverse.T
        with np.errstate(divide="ignore", invalid="ignore"):
            out = homo[:, :2] / homo[:, 2:3]
        # past the horizon (f + ρy sin t <= 0) the projection maps through its other sheet; near it, the cut
        beyond = self.f + pts[:, 1] * math.sin(self.tilt) <= 0
        out[beyond] = np.nan
        out[~beyond & (self.rolled(np.nan_to_num(out))[:, 1] < self.cut_b() - 1e-6)] = np.nan
        return out

    def height_per_rho(self) -> float:
        """Metres of height per metre-per-ρ: the camera flies k × this above the ground at scale k."""
        return self.f * math.cos(self.tilt)

    def nadir_rho(self) -> tuple[float, float]:
        """Where the ground under the camera lies, in ρ."""
        return 0.0, -self.f * math.sin(self.tilt)

    def ground_quad(self) -> tuple[np.ndarray, np.ndarray]:
        """The frame's corners on the ground (TL, TR, BR, BL) in ρ, and their frame shares: a top corner
        past the cut moves down its side to it, or along the bottom edge when the whole side is past it."""
        corners = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
        rolled = self.rolled(corners)
        cut = self.cut_b()
        uv = corners.copy()
        for top, bottom, across in ((0, 3, 2), (1, 2, 3)):
            if rolled[top, 1] >= cut:
                continue
            start, end = (top, bottom) if rolled[bottom, 1] >= cut else (bottom, across)
            t = (cut - rolled[start, 1]) / max(rolled[end, 1] - rolled[start, 1], 1e-12)
            point = corners[start] + min(max(t, 0.0), 1.0) * (corners[end] - corners[start])
            uv[top] = point
            if start == bottom:
                uv[bottom] = point
        rho = self.homography() @ np.c_[uv, np.ones(4)].T
        return (rho[:2] / rho[2]).T, uv


def camera(pattern: Pattern, hfov_deg: float | None = None) -> Camera:
    """The camera a pattern says, its lens assumed `DEFAULT_HFOV_DEG` (or `hfov_deg`) when unsaid.

    Raises ValueError on a tilt past `TILT_MAX_DEG` or a horizon under the frame's centre.
    """
    f = focal_px(pattern.lens, pattern.width, pattern.height)
    said = f is not None
    if f is None:
        f = _focal_for(hfov_deg or DEFAULT_HFOV_DEG, pattern.width)
    if pattern.view == "nadir":
        return Camera(pattern.width, pattern.height, f, 0.0, 0.0, said)
    roll = 0.0
    if pattern.horizon is not None:
        v, roll_deg = pattern.horizon
        roll = -math.radians(roll_deg)
        # the horizon in rolled pixels is the row b' = (v - 1/2) H cos(roll), above the centre
        above = -(v - 0.5) * pattern.height * math.cos(roll)
        if above <= 0:
            raise ValueError("the horizon runs under the frame's centre: this is a photo from the ground")
        tilt = math.atan2(f, above)
    elif pattern.tilt_deg is not None:
        tilt = math.radians(pattern.tilt_deg)
    else:
        raise ValueError("an oblique frame needs its tilt or its horizon")
    if math.degrees(tilt) > TILT_MAX_DEG + 1e-9:
        raise ValueError(f"the frame tilts more than {TILT_MAX_DEG:.0f}° from straight down: "
                         "search it from the ground")
    return Camera(pattern.width, pattern.height, f, tilt, roll, said)


# -- laying the trace flat ----------------------------------------------------------------------------


def _clip_line(rolled: np.ndarray, uv: np.ndarray, cut: float) -> list[np.ndarray]:
    """A polyline's pieces where b' >= cut (in frame shares), each with two points at least."""
    keep = rolled[:, 1] >= cut
    if keep.all():
        return [uv]
    pieces: list[np.ndarray] = []
    current: list[np.ndarray] = []
    for i in range(len(uv)):
        if i > 0 and keep[i] != keep[i - 1]:
            t = (cut - rolled[i - 1, 1]) / (rolled[i, 1] - rolled[i - 1, 1])
            current.append(uv[i - 1] + t * (uv[i] - uv[i - 1]))
            if not keep[i]:
                pieces.append(np.array(current))
                current = []
        if keep[i]:
            current.append(uv[i])
    if current:
        pieces.append(np.array(current))
    return [p for p in pieces if len(p) >= 2]


def _clip_polygon(rolled: np.ndarray, uv: np.ndarray, cut: float) -> np.ndarray:
    """A ring cut to b' >= cut (Sutherland–Hodgman, one edge), in frame shares."""
    keep = rolled[:, 1] >= cut
    if keep.all():
        return uv
    out: list[np.ndarray] = []
    n = len(uv)
    for i in range(n):
        j = (i + 1) % n
        if keep[i]:
            out.append(uv[i])
        if keep[i] != keep[j]:
            t = (cut - rolled[i, 1]) / (rolled[j, 1] - rolled[i, 1])
            out.append(uv[i] + t * (uv[j] - uv[i]))
    return np.array(out) if len(out) >= 3 else np.zeros((0, 2))


def _mode(element: Element) -> How:
    """How an element named by its kind alone is read: a line, the buildings' outlines, or another kind's
    area."""
    if element.shape == "line":
        return "line"
    return "buildings" if element.kind == "buildings" else "area"


@dataclass(frozen=True)
class Reading:
    """What one element is read against: `stack` (the area's, or what its naming holds there, a
    `tags.View`'s), the `kind` it is held under in it, `how` it is read, whether a miss may count against a
    place (`trusted`), and `key`, the name its layers are kept under: elements read alike share them."""

    stack: g.MapStack
    kind: str
    how: How
    key: str
    trusted: bool = True


#: What each element named more closely reads, by its name and the kind it is read as (`view_kind`).
Views = Mapping[tuple[str, str], tag_views.View]


def view_kind(element: Element) -> str:
    """The kind a named element's naming is read as when it says none of its own (a filter, a query, a
    country pack's tag): its own, but water traced as an outline is read as an area (`AREA_PROXY`), the
    tiles laying water as lines. A tag the tiles carry is read as its own kind whatever is asked."""
    return AREA_PROXY if element.kind == "water" and element.shape == "polygon" else element.kind


def reading(stack: g.MapStack, element: Element, views: Views) -> Reading:
    """What an element is read against: its kind on the area's map, or what its naming holds
    (`views`, `tags.view`), read as a line, an area, the buildings' outlines or points as that holds them.
    ValueError for a naming no view was read for, or a line named by points."""
    trusted = element.mapped != "maybe"
    maybe = "" if trusted else "|maybe"
    how: How
    if element.named is None:
        how = _mode(element)
        return Reading(stack, element.kind, how, f"{element.kind}:{how}{maybe}", trusted)
    view = views.get((element.named, view_kind(element)))
    if view is None:
        raise ValueError(f"no map was read for {element.named!r}")
    kind = next(iter(view.stack.presence))  # a view holds its naming under the one kind it reads as
    if element.shape == "line":
        if kind in g.POINT_KINDS:
            raise ValueError(f"{element.named} {POINTS_ON_A_LINE}")
        how = "line"
    else:
        how = "point" if kind in g.POINT_KINDS else "buildings" if kind == "buildings" else "area"
    return Reading(view.stack, kind, how, f"{kind}:{how}|{element.named}|{view.version}{maybe}", trusted)


def _holds(read: Reading) -> bool:
    """Whether what a named element reads holds anything over the map."""
    if read.how == "point":
        points = read.stack.points.get(read.kind)
        return points is not None and len(points) > 0
    layer = read.stack.presence.get(read.kind)
    return layer is not None and bool(np.any(layer))


def _middle(ring: np.ndarray) -> np.ndarray:
    """An outline's centroid (its points' mean when it has no area)."""
    x, y = ring[:, 0], ring[:, 1]
    xn, yn = np.roll(x, -1), np.roll(y, -1)
    cross = x * yn - xn * y
    area = float(cross.sum()) / 2
    if abs(area) < 1e-12:
        return ring.mean(axis=0)
    return np.array([float(((x + xn) * cross).sum()), float(((y + yn) * cross).sum())]) / (6 * area)


@dataclass
class Traced:
    """A pattern laid flat: each element's pieces in ρ (lines may break at the cut, outlines are cut to
    it), the centre of the whole (`anchor`, ρ) and its radius about it, and those dropped past the cut."""

    camera: Camera
    elements: list[Element]
    pieces: list[list[np.ndarray]]
    anchor: np.ndarray
    radius: float
    dropped: list[str] = field(default_factory=list)
    #: Each outline's area in ρ² (0 for a line).
    areas: list[float] = field(init=False)

    def __post_init__(self) -> None:
        self.areas = [_area_rho(parts[0]) if e.shape == "polygon" else 0.0
                      for e, parts in zip(self.elements, self.pieces)]


def trace(pattern: Pattern, cam: Camera) -> Traced:
    """Each element of `pattern` laid flat through `cam`, what lies past the cut dropped."""
    cut = cam.cut_b()
    kept: list[Element] = []
    pieces: list[list[np.ndarray]] = []
    dropped: list[str] = []
    for element in pattern.elements:
        uv = np.asarray(element.points, dtype=np.float64).reshape(-1, 2)
        rolled = cam.rolled(uv)
        if element.shape == "line":
            parts = [cam.rectify(p) for p in _clip_line(rolled, uv, cut)]
        else:
            ring = _clip_polygon(rolled, uv, cut)
            parts = [cam.rectify(ring)] if len(ring) >= 3 else []
        parts = [p for p in parts if np.isfinite(p).all()]
        if not parts:
            dropped.append(element.id)
            continue
        kept.append(element)
        pieces.append(parts)
    if not kept:
        raise ValueError("nothing traced lies on the ground: trace under the horizon")
    every = np.concatenate([p for parts in pieces for p in parts])
    lo, hi = every.min(axis=0), every.max(axis=0)
    anchor = (lo + hi) / 2
    radius = float(np.max(np.hypot(*(every - anchor).T)))
    return Traced(cam, kept, pieces, anchor, max(radius, 1.0), dropped)


# -- the scale ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Scale:
    """The scales searched, metres per ρ (per pixel at the frame's centre), where they came from and
    what is said about them."""

    low: float
    high: float
    source: Literal["typed", "height", "sizes"]
    says: tuple[str, ...] = ()

    @property
    def said(self) -> bool:
        """Whether the analyst said it (typed, or from the height): the passes closer never leave it."""
        return self.source != "sizes"

    def widened(self) -> tuple[float, float]:
        """The scales the first pass closer tries: the range itself when said, else `FINE_SCALE_SLACK`
        wider either way (sizes are read loosely)."""
        if self.said:
            return self.low, self.high
        return self.low / FINE_SCALE_SLACK, self.high * FINE_SCALE_SLACK

    def held(self, scales: np.ndarray) -> np.ndarray:
        """Scales a pass closer steps to, kept within the range when it was said (each once)."""
        if not self.said:
            return scales
        return np.unique(np.clip(scales, self.low, self.high))


def _area_rho(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2


def _width_rho(cam: Camera, element: Element) -> float | None:
    """A traced line's width in ρ, measured across its middle segment, None when it has none."""
    if element.width is None or element.width <= 0:
        return None
    uv = np.asarray(element.points, dtype=np.float64).reshape(-1, 2)
    i = (len(uv) - 1) // 2
    p, q = uv[i], uv[i + 1]
    px = (q - p) * (cam.width, cam.height)
    length = float(np.hypot(*px))
    if length <= 0:
        return None
    normal = np.array([-px[1], px[0]]) / length
    mid = (p + q) / 2 * (cam.width, cam.height)
    half = normal * element.width * cam.width / 2
    ends = (np.array([mid - half, mid + half]) / (cam.width, cam.height))
    rho = cam.rectify(ends)
    if not np.isfinite(rho).all():
        return None
    return float(np.hypot(*(rho[1] - rho[0])))


def _held(low: float, high: float, says: list[str], most: float = SCALE_RATIO_MAX) -> tuple[float, float]:
    """A range kept within `most` times about its geometric middle and within SCALE_MPP."""
    low, high = max(low, SCALE_MPP[0]), min(high, SCALE_MPP[1])
    if high < low:
        low, high = high, low
    if high / low > most * (1 + 1e-9):
        middle = math.sqrt(low * high)
        low, high = middle / math.sqrt(most), middle * math.sqrt(most)
        says.append(f"The scale range was narrowed to {most:g} times about its middle.")
    return low, high


def _length_rho(ring: np.ndarray) -> float:
    """How long an outline is along its long axis, in ρ: its corners' spread along their principal axis
    (as the front reads it, lib/landmarks/above/pattern.js)."""
    d = ring - ring.mean(axis=0)
    sxx, syy, sxy = float(np.dot(d[:, 0], d[:, 0])), float(np.dot(d[:, 1], d[:, 1])), float(np.dot(d[:, 0], d[:, 1]))
    angle = 0.5 * math.atan2(2 * sxy, sxx - syy)
    along = d[:, 0] * math.cos(angle) + d[:, 1] * math.sin(angle)
    return float(along.max() - along.min())


def _sizes(traced: Traced, loose: bool = False) -> tuple[float, float, list[str]] | None:
    """The scale the sizes traced give: the houses across (`HOUSE_ACROSS_M`, their median), the lines'
    widths (`ROAD_WIDTH_M` unless said), the vehicles' lengths (`VEHICLE_LONG_M`); their ranges crossed, or
    joined when they disagree (said so). `loose`, what holds in every land: the buildings as any building
    (`BUILDING_ACROSS_M`, a Dutch farm is no Yemeni house) and the vehicles, never a road's width. None when
    nothing traced has a size."""
    cam = traced.camera
    says: list[str] = []
    ranges: list[tuple[float, float]] = []
    houses = [math.sqrt(_area_rho(parts[0])) for e, parts in zip(traced.elements, traced.pieces)
              if e.kind == "buildings" and e.shape == "polygon" and _area_rho(parts[0]) > 0]
    if houses:
        across = float(np.median(houses))
        low_m, high_m = BUILDING_ACROSS_M if loose else HOUSE_ACROSS_M
        ranges.append((low_m / across, high_m / across))
        says.append(f"Scale from the {'buildings' if loose else 'houses'}: {low_m:g} to {high_m:g} m across.")
    roads: list[tuple[float, float]] = []
    for element in traced.elements:
        if element.shape != "line" or loose:
            continue
        width = _width_rho(cam, element)
        if width is None:
            continue
        w_low, w_high = element.width_m or ROAD_WIDTH_M
        roads.append((w_low / width, w_high / width))
    if roads:
        ranges.append((float(np.median([r[0] for r in roads])), float(np.median([r[1] for r in roads]))))
        says.append("Scale from the lines' widths.")
    vehicles = [_length_rho(parts[0]) for e, parts in zip(traced.elements, traced.pieces)
                if e.kind in SCALE_ONLY and e.shape == "polygon"]
    vehicles = [length for length in vehicles if length > 0]
    if vehicles:
        length = float(np.median(vehicles))
        ranges.append((VEHICLE_LONG_M[0] / length, VEHICLE_LONG_M[1] / length))
        says.append(f"Scale from the vehicles: {VEHICLE_LONG_M[0]:g} to {VEHICLE_LONG_M[1]:g} m long.")
    if not ranges:
        return None
    low, high = max(r[0] for r in ranges), min(r[1] for r in ranges)
    if low > high:
        low, high = min(r[0] for r in ranges), max(r[1] for r in ranges)
        says.append("The sizes traced disagree on the scale: all of them are searched.")
    return low, high, says


def scale_range(pattern: Pattern, traced: Traced) -> Scale:
    """The metres per pixel searched (`Scale`). Raises ValueError when nothing says a scale.

    A height said with no lens is searched through every lens of `HFOV_UNSAID`, narrowed to what the
    buildings and vehicles traced allow as they are read in every land (`_sizes` loose, `FINE_SCALE_SLACK`
    wider either way) when they agree with it, and kept within `LENS_RATIO_MAX` times, the most zoomed lenses
    let go first. Without them, a small pattern would fit anywhere at the smallest scales."""
    cam = traced.camera
    says: list[str] = []
    if pattern.scale is not None:
        low, high = _held(*pattern.scale, says)
        return Scale(low, high, "typed", tuple(says))
    if pattern.height_m is not None:
        h_low, h_high = pattern.height_m
        c = math.cos(cam.tilt)
        if cam.lens_said:
            low, high = _held(h_low / (cam.f * c), h_high / (cam.f * c), says)
            return Scale(low, high, "height", tuple(says))
        # the lens unsaid: any of HFOV_UNSAID, a wider lens seeing more ground per pixel
        narrow, wide = (_focal_for(fov, cam.width) for fov in HFOV_UNSAID)
        low, high = h_low / (narrow * c), h_high / (wide * c)
        says.append(f"No lens was said: any from {HFOV_UNSAID[0]:g}° (zoomed) to {HFOV_UNSAID[1]:g}° wide is searched.")
        sized = _sizes(traced, loose=True)
        if sized is not None:
            s_low, s_high = sized[0] / FINE_SCALE_SLACK, sized[1] * FINE_SCALE_SLACK
            if max(low, s_low) <= min(high, s_high):
                low, high = max(low, s_low), min(high, s_high)
                says.append("The buildings and vehicles traced narrow it.")
        if high / low > LENS_RATIO_MAX:
            low = high / LENS_RATIO_MAX
            says.append("The most zoomed lenses are left out: say the lens, or trace a vehicle, to search them.")
        low, high = _held(low, high, says, LENS_RATIO_MAX)
        return Scale(low, high, "height", tuple(says))
    sized = _sizes(traced)
    if sized is None:
        raise ValueError("The search needs a scale: say the camera's height or metres per pixel, "
                         "or trace a house, a vehicle or a road's width.")
    low, high = _held(sized[0], sized[1], sized[2])
    return Scale(low, high, "sizes", tuple(sized[2]))


def scale_steps(low: float, high: float, radius_cells: float) -> np.ndarray:
    """The scales a range is read at, in log steps that move the pattern's edge SCALE_MOVE_CELLS."""
    step = min(max(1.0 + SCALE_MOVE_CELLS / max(radius_cells, 1.0), SCALE_STEP_RANGE[0]), SCALE_STEP_RANGE[1])
    if high <= low * step:
        return np.array([math.sqrt(low * high)])
    count = int(math.ceil(math.log(high / low) / math.log(step))) + 1
    return np.exp(np.linspace(math.log(low), math.log(high), count))


# -- the map read for a pattern ------------------------------------------------------------------------


def _cells_over(grid: g.Grid, west: float, south: float, east: float, north: float) -> tuple[int, int, int, int]:
    """(col0, row0, col1, row1) of the grid's cells covering a box in metres, not clipped."""
    c0 = math.floor((west - grid.x0) / grid.res_m)
    c1 = math.ceil((east - grid.x0) / grid.res_m)
    r0 = math.floor((grid.top - north) / grid.res_m)
    r1 = math.ceil((grid.top - south) / grid.res_m)
    return c0, r0, max(c0 + 1, c1), max(r0 + 1, r1)


def _crop(layer: np.ndarray, rows: tuple[int, int], cols: tuple[int, int]) -> np.ndarray:
    """A window of a raster, zero past its edges."""
    (r0, r1), (c0, c1) = rows, cols
    out = np.zeros((r1 - r0, c1 - c0), dtype=np.float32)
    a0, a1, b0, b1 = max(r0, 0), min(r1, layer.shape[0]), max(c0, 0), min(c1, layer.shape[1])
    if a1 > a0 and b1 > b0:
        out[a0 - r0:a1 - r0, b0 - c0:b1 - c0] = layer[a0:a1, b0:b1]
    return out


@dataclass(frozen=True)
class _Window:
    """A window of cells lined up with the map's: its grid pooled `factor` times, or each of its cells split
    `split` times a side (`grid` is then the map's own); (col0, row0) count cells of that lattice."""

    grid: g.Grid
    factor: int
    col0: int
    row0: int
    width: int
    height: int
    split: int = 1

    @property
    def res(self) -> float:
        return self.grid.res_m / self.split

    @property
    def x0(self) -> float:
        return self.grid.x0 + self.col0 * self.res

    @property
    def top(self) -> float:
        return self.grid.top - self.row0 * self.res

    def grown(self, pad: int) -> _Window:
        return _Window(self.grid, self.factor, self.col0 - pad, self.row0 - pad, self.width + 2 * pad,
                       self.height + 2 * pad, self.split)


def _pooled(stack: g.MapStack, layer: np.ndarray, win: _Window) -> np.ndarray:
    """`layer` read onto a window's cells: averaged when pooled (as `Grid.coarser`, pooled cells line up
    with the map's south and west edges, the pooled grid's top row past the map's top), the map cell's own
    value when split."""
    m = win.split
    if m > 1:
        r0, c0 = win.row0 // m, win.col0 // m
        r1, c1 = -(-(win.row0 + win.height) // m), -(-(win.col0 + win.width) // m)
        cells = np.repeat(np.repeat(_crop(layer, (r0, r1), (c0, c1)), m, axis=0), m, axis=1)
        dr, dc = win.row0 - r0 * m, win.col0 - c0 * m
        return np.ascontiguousarray(cells[dr:dr + win.height, dc:dc + win.width], dtype=np.float32)
    f = win.factor
    pad_top = win.grid.height * f - stack.grid.height
    rows = (win.row0 * f - pad_top, (win.row0 + win.height) * f - pad_top)
    cols = (win.col0 * f, (win.col0 + win.width) * f)
    fine = _crop(layer, rows, cols)
    if f > 1:
        fine = fine.reshape(win.height, f, win.width, f).mean(axis=(1, 3))
    return np.ascontiguousarray(fine, dtype=np.float32)


def _outlines(stack: g.MapStack, win: _Window, index: tuple[np.ndarray, np.ndarray]) -> np.ndarray | None:
    """The cells of a window the map's building outlines cover, None when none lie there."""
    centres, reach = index
    west, top, res = win.x0, win.top, win.res
    east, south = west + win.width * res, top - win.height * res
    near = np.flatnonzero((centres[:, 0] + reach >= west) & (centres[:, 0] - reach <= east)
                          & (centres[:, 1] + reach >= south) & (centres[:, 1] - reach <= top))
    if not len(near):
        return None
    mask = np.zeros((win.height, win.width), np.uint8)
    rings = [np.round(np.stack([(stack.footprints[int(i)][:, 0] - west) / res - 0.5,
                                (top - stack.footprints[int(i)][:, 1]) / res - 0.5], axis=1) * 8)
             .astype(np.int32).reshape(-1, 1, 2) for i in near]
    cv2.fillPoly(mask, rings, 1, lineType=cv2.LINE_8, shift=3)
    return mask > 0


def metres_to(mask: np.ndarray, res_m: float) -> np.ndarray:
    """Metres from each cell to the nearest the mask holds (FAR_M where it holds none)."""
    if not mask.any():
        return np.full(mask.shape, FAR_M, dtype=np.float32)
    free = np.where(mask, 0, 255).astype(np.uint8)
    return cv2.distanceTransform(free, cv2.DIST_L2, 5) * np.float32(res_m)


def closeness(mask: np.ndarray, res_m: float, tau: float) -> np.ndarray:
    """How near each cell lies to the mask: 1 on it, 0 from `tau` metres away."""
    return np.clip(1.0 - metres_to(mask, res_m) / np.float32(tau), 0.0, 1.0).astype(np.float32)


def _loaded(stack: g.MapStack, kind: str) -> bool:
    """Whether the map data was read for `kind` (as score.py: a kind not asked is blank and trusted nowhere)."""
    return any(layer is not None and bool(np.any(layer)) for layer in (stack.known.get(kind), stack.presence.get(kind)))


def _points_mask(points: np.ndarray | None, win: _Window) -> np.ndarray:
    """The cells of a window holding one of the points (metres) at least."""
    mask = np.zeros((win.height, win.width), dtype=bool)
    if points is None or not len(points):
        return mask
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    col = np.floor((pts[:, 0] - win.x0) / win.res).astype(np.int64)
    row = np.floor((win.top - pts[:, 1]) / win.res).astype(np.int64)
    inside = (col >= 0) & (col < win.width) & (row >= 0) & (row < win.height)
    mask[row[inside], col[inside]] = True
    return mask


def _layer(read: Reading, win: _Window, tau: float, index: Callable[[], tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    """How much each cell holds of what an element reads: near a line of its kind (within `tau`), near one
    of its points (within `tau`), near a building (within a cell; drawn from their outlines on cells finer
    than the map's, `index` finding them), or the share of an area's kind."""
    stack = read.stack
    if read.how == "point":
        return closeness(_points_mask(stack.points.get(read.kind), win), win.res, tau)
    presence = stack.presence.get(read.kind)
    if presence is None:
        return np.zeros((win.height, win.width), dtype=np.float32)
    pooled = _pooled(stack, presence, win)
    if read.how == "line":
        return closeness(pooled > 0, win.res, tau)
    if read.how == "buildings":
        drawn = _outlines(stack, win, index()) if win.split > 1 else None
        return closeness(pooled > 0 if drawn is None else drawn, win.res, win.res)
    return pooled


def _trust(read: Reading, win: _Window) -> np.ndarray:
    """How far the map is trusted to hold what an element reads, cell by cell: nowhere for one the map may
    lack (`mapped` "maybe")."""
    known = read.stack.known.get(read.kind) if read.trusted else None
    if known is None:
        return np.zeros((win.height, win.width), dtype=np.float32)
    return _pooled(read.stack, known, win)


# -- drawing the pattern at a turn and a scale -------------------------------------------------------


def _resample(line: np.ndarray, step: float) -> np.ndarray:
    """Points every `step` (at most) along a polyline, its ends included."""
    seg = np.hypot(*np.diff(line, axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(seg)])
    if along[-1] <= 0:
        return line[:1]
    count = max(2, int(math.ceil(along[-1] / step)) + 1)
    at = np.linspace(0.0, along[-1], count)
    return np.stack([np.interp(at, along, line[:, 0]), np.interp(at, along, line[:, 1])], axis=1)


@dataclass
class _Drawn:
    """The pattern drawn at a turn and a scale on cells `res` wide, about its centre (`half` cells from
    the kernel's edge): per layer a kernel whose correlation with the map's layer sums each element's
    weight times the layer's mean under it."""

    half: int
    kernels: dict[str, np.ndarray]
    weight: dict[str, float]


def _laid(traced: Traced, part: np.ndarray, turn: float, k: float) -> np.ndarray:
    """A piece in ρ laid at a turn and a scale: metres east and north of the pattern's centre."""
    return g.to_world((part - traced.anchor) * k, turn)


def _cells_of(metres: np.ndarray, half: int, res: float) -> np.ndarray:
    """Metres about the centre to (column, row) on a kernel, the centre cell's centre at (half, half)."""
    return np.stack([half + metres[:, 0] / res, half - metres[:, 1] / res], axis=1)


def _splat(kernel: np.ndarray, cells: np.ndarray, weight: float) -> None:
    """Spread `weight` over the points, bilinearly."""
    if not len(cells):
        return
    each = weight / len(cells)
    c0 = np.floor(cells[:, 0]).astype(np.int64)
    r0 = np.floor(cells[:, 1]).astype(np.int64)
    fc, fr = cells[:, 0] - c0, cells[:, 1] - r0
    size = kernel.shape[0]
    for dr, dc, w in ((0, 0, (1 - fr) * (1 - fc)), (0, 1, (1 - fr) * fc), (1, 0, fr * (1 - fc)), (1, 1, fr * fc)):
        r, c = r0 + dr, c0 + dc
        ok = (r >= 0) & (r < size) & (c >= 0) & (c < size)
        np.add.at(kernel, (r[ok], c[ok]), (each * w[ok]).astype(np.float32))


def _fill(canvas: np.ndarray, cells: np.ndarray, ss: int, value: float) -> None:
    """Fill an outline (kernel cells) on a canvas `ss` times finer, eighths of a pixel kept."""
    pts = np.round(((cells + 0.5) * ss - 0.5) * 8).astype(np.int32)
    cv2.fillPoly(canvas, [pts.reshape(-1, 1, 2)], float(value), lineType=cv2.LINE_8, shift=3)


def _draw(traced: Traced, reads: Sequence[Reading], turn: float, k: float, res: float) -> _Drawn:
    """The pattern's kernels at a turn and a scale, each element's under its reading's key."""
    half = int(math.ceil(traced.radius * k / res)) + 2
    size = 2 * half + 1
    ss = 8 if size <= 64 else 4
    kernels: dict[str, np.ndarray] = {}
    weights: dict[str, float] = {}
    canvases: dict[str, np.ndarray] = {}
    for i, (element, parts, read) in enumerate(zip(traced.elements, traced.pieces, reads)):
        key = read.key
        weight = WEIGHTS[read.how]
        weights[key] = weights.get(key, 0.0) + weight
        if read.how == "point":
            # an outline read against points: its middle, all its weight
            kernel = kernels.setdefault(key, np.zeros((size, size), np.float32))
            middle = _laid(traced, _middle(parts[0])[None, :], turn, k)
            _splat(kernel, _cells_of(middle, half, res), weight)
            continue
        if element.shape == "line":
            kernel = kernels.setdefault(key, np.zeros((size, size), np.float32))
            lengths = [float(np.hypot(*np.diff(p, axis=0).T).sum()) for p in parts]
            total = max(sum(lengths), 1e-9)
            for part, length in zip(parts, lengths):
                samples = _resample(_laid(traced, part, turn, k), res / 2)
                _splat(kernel, _cells_of(samples, half, res), weight * length / total)
            continue
        ring = _laid(traced, parts[0], turn, k)
        area_cells = traced.areas[i] * k * k / res**2
        canvas = canvases.setdefault(key, np.zeros((size * ss, size * ss), np.float32))
        _fill(canvas, _cells_of(ring, half, res), ss, weight / max(area_cells, 1e-6))
    for key, canvas in canvases.items():
        kernels[key] = cv2.resize(canvas, (size, size), interpolation=cv2.INTER_AREA)
    return _Drawn(half, kernels, weights)


def _disc(radius_cells: float) -> np.ndarray:
    r = max(1, int(math.ceil(radius_cells)))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    disc = (np.hypot(xx, yy) <= max(radius_cells, 1.0)).astype(np.float32)
    return disc / disc.sum()


def _correlate(layer: np.ndarray, kernel: np.ndarray, out_shape: tuple[int, int]) -> np.ndarray:
    """Σ kernel × layer about each output cell: `layer` holds the output's cells and `half` round them."""
    got = cv2.matchTemplate(layer, kernel, cv2.TM_CCORR)
    return got[:out_shape[0], :out_shape[1]]


@dataclass
class _Odds:
    """What a hit and a miss of each layer are worth about each place, at one scale (`odds`)."""

    hit: dict[str, np.ndarray]
    miss: dict[str, np.ndarray]


def _odds(layers: dict[str, np.ndarray], known: dict[str, np.ndarray], radius_cells: float, pad: int,
          out_shape: tuple[int, int]) -> _Odds:
    """A hit of a layer is worth -ln of its share about the place (the background, over a disc as wide as
    the pattern), a miss ln(MISS_RATE / (1 - background)), times how far the map is trusted there."""
    disc = _disc(radius_cells)
    hit: dict[str, np.ndarray] = {}
    miss: dict[str, np.ndarray] = {}
    for key, layer in layers.items():
        mean = cv2.filter2D(layer, cv2.CV_32F, disc, borderType=cv2.BORDER_CONSTANT)
        trust = cv2.filter2D(known[key], cv2.CV_32F, disc, borderType=cv2.BORDER_CONSTANT)
        background = np.clip(mean[pad:pad + out_shape[0], pad:pad + out_shape[1]], BACKGROUND_RANGE[0],
                             BACKGROUND_RANGE[1])
        trusted = np.clip(trust[pad:pad + out_shape[0], pad:pad + out_shape[1]], 0.0, 1.0)
        hit[key] = -np.log(background)
        miss[key] = np.log(np.float32(MISS_RATE) / (1.0 - background)) * trusted
    return _Odds(hit, miss)


def _scored(layers: dict[str, np.ndarray], drawn: _Drawn, out_shape: tuple[int, int], pad: int,
            odds: _Odds) -> np.ndarray:
    """The pattern's log odds at each output cell, per unit of weight: each element's mean share of its
    layer counted as hits, the rest as misses.

    `layers` hold the output cells and `pad` cells round them; the kernel's half may be less than `pad`.
    """
    total = np.zeros(out_shape, dtype=np.float32)
    weight = 0.0
    off = pad - drawn.half
    for key, kernel in drawn.kernels.items():
        layer = layers[key]
        sub = layer[off:layer.shape[0] - off, off:layer.shape[1] - off] if off else layer
        w = drawn.weight[key]
        held = np.clip(_correlate(sub, kernel, out_shape) / w, 0.0, 1.0)
        total += w * (held * odds.hit[key] + (1.0 - held) * odds.miss[key])
        weight += w
    return total / max(weight, 1e-9)


# -- the search -------------------------------------------------------------------------------------


@dataclass
class _Anchors:
    """The places of the pattern's centre tried: the window's cells inside the area."""

    win: _Window
    inside: np.ndarray  # bool, the window's shape
    x: np.ndarray  # metres east of every cell's centre, the window's shape
    y: np.ndarray


def _anchors(stack: g.MapStack, area: Sequence[tuple[float, float]], factor: int, split: int) -> _Anchors:
    sg = stack.grid
    corners = np.asarray(area, dtype=np.float64).reshape(-1, 2)
    ax, ay = sg.xy(corners[:, 0], corners[:, 1])
    box = (float(ax.min()), float(ay.min()), float(ax.max()), float(ay.max()))
    if split > 1:
        c0, r0, c1, r1 = _cells_over(sg, *box)
        c0, r0, c1, r1 = max(c0, 0), max(r0, 0), min(c1, sg.width), min(r1, sg.height)
        win = _Window(sg, 1, c0 * split, r0 * split, max(1, c1 - c0) * split, max(1, r1 - r0) * split, split)
    else:
        coarse = sg.coarser(factor)
        c0, r0, c1, r1 = _cells_over(coarse, *box)
        c0, r0, c1, r1 = max(c0, 0), max(r0, 0), min(c1, coarse.width), min(r1, coarse.height)
        win = _Window(coarse, factor, c0, r0, max(1, c1 - c0), max(1, r1 - r0))
    xs = win.x0 + (np.arange(win.width) + 0.5) * win.res
    ys = win.top - (np.arange(win.height) + 0.5) * win.res
    x, y = np.meshgrid(xs, ys)
    lat, lon = sg.latlon(x, y)
    inside = finder.inside([(float(a), float(o)) for a, o in corners], lat, lon)
    return _Anchors(win, inside, x, y)


def _spread(x: np.ndarray, y: np.ndarray, turn: np.ndarray, order: np.ndarray, apart: float,
            most: int) -> list[int]:
    """The first of `order` at least `apart` metres or `TURN_APART_DEG` of turn from every one kept before,
    `most` at most: the same place read at another turn is another reading."""
    kept: list[int] = []
    for i in order:
        if len(kept) >= most:
            break
        if kept:
            close = np.hypot(x[kept] - x[i], y[kept] - y[i]) < apart
            turned = np.abs((turn[kept] - turn[i] + 180.0) % 360.0 - 180.0) >= TURN_APART_DEG
            if (close & ~turned).any():
                continue
        kept.append(int(i))
    return kept


def _turns(pattern: Pattern, step: float) -> np.ndarray:
    if pattern.turn is None:
        return np.arange(0.0, 360.0, step)
    centre, give = pattern.turn
    give = max(give, step)
    count = int(math.floor(give / step))
    return (centre + np.arange(-count, count + 1) * step) % 360.0


@dataclass
class _Best:
    """The best two readings of each place, at turns at least TURN_APART_DEG apart: scores, turns (degrees)
    and scales (their index)."""

    score: np.ndarray
    turn: np.ndarray
    scale: np.ndarray
    second: np.ndarray
    turn2: np.ndarray
    scale2: np.ndarray

    @classmethod
    def empty(cls, shape: tuple[int, int]) -> _Best:
        return cls(np.full(shape, -np.inf, np.float32), np.zeros(shape, np.float32), np.zeros(shape, np.int16),
                   np.full(shape, -np.inf, np.float32), np.zeros(shape, np.float32), np.zeros(shape, np.int16))

    def offer(self, score: np.ndarray, turn: np.ndarray | float, scale: np.ndarray | int) -> None:
        turn_ = np.broadcast_to(np.asarray(turn, np.float32), score.shape)
        scale_ = np.broadcast_to(np.asarray(scale, np.int16), score.shape)
        apart = np.abs((turn_ - self.turn + 180.0) % 360.0 - 180.0) >= TURN_APART_DEG
        up = score > self.score
        down = up & apart  # the best so far becomes the second
        self.second[down], self.turn2[down], self.scale2[down] = self.score[down], self.turn[down], self.scale[down]
        self.score[up], self.turn[up], self.scale[up] = score[up], turn_[up], scale_[up]
        side = ~up & apart & (score > self.second)
        self.second[side], self.turn2[side], self.scale2[side] = score[side], turn_[side], scale_[side]

    def take(self, other: _Best) -> None:
        self.offer(other.score, other.turn, other.scale)
        self.offer(other.second, other.turn2, other.scale2)


def _sweep(layers: dict[str, np.ndarray], traced: Traced, reads: Sequence[Reading], turns: Sequence[float], k: float,
           si: int, res: float, pad: int, out_shape: tuple[int, int], odds: _Odds) -> _Best:
    best = _Best.empty(out_shape)
    for turn in turns:
        drawn = _draw(traced, reads, float(turn), k, res)
        if drawn.half > pad:
            continue
        best.offer(_scored(layers, drawn, out_shape, pad, odds), float(turn), si)
    return best


@dataclass
class _Pose:
    x: float  # metres east of the map's centre, the pattern's centre
    y: float
    turn: float
    k: float
    score: float
    odds: float
    #: The analyst's look at the imagery here: 1 the frame lies here, -1 it does not, 0 not looked.
    verdict: int = 0
    #: What the closer read on the map's own lines says of it (above_match): its worth, and the traced
    #: junctions found here of those traced.
    evidence: float = 0.0
    junctions: tuple[int, int] = (0, 0)
    #: With `Pattern.complete`, what the map draws under the frame untraced (road metres, footprints); how
    #: many things the closer read holds against the place beyond its elements (that, junctions the analyst
    #: said that the map lacks there, and empty outlines holding things); each traced junction found here or
    #: not; what each empty outline holds here.
    untraced: tuple[float, int] = (0.0, 0)
    against_more: int = 0
    met: list[bool] = field(default_factory=list)
    empty: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _Samples:
    """The pattern as points: each element's line samples, inner points or middle in ρ about its centre,
    the element each belongs to and its weight (an element's weight shared among its points), and what each
    element reads (`reads`, its key in `keys`)."""

    rho: np.ndarray
    element: np.ndarray
    weight: np.ndarray
    keys: list[str]
    reads: dict[str, Reading]
    #: The samples' columns read against each layer.
    columns: dict[str, np.ndarray] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for key in set(self.keys):
            mine = [i for i, k in enumerate(self.keys) if k == key]
            self.columns[key] = np.flatnonzero(np.isin(self.element, mine))

    def thinned(self, most: int) -> _Samples:
        """At most `most` points of each element, spread along it, each element keeping its weight."""
        keep: list[np.ndarray] = []
        weight = self.weight.copy()
        for i in range(len(self.keys)):
            mine = np.flatnonzero(self.element == i)
            if len(mine) > most:
                mine = mine[np.round(np.linspace(0, len(mine) - 1, most)).astype(np.int64)]
            weight[mine] = self.weight[self.element == i].sum() / len(mine)
            keep.append(mine)
        at = np.concatenate(keep)
        return _Samples(self.rho[at], self.element[at], weight[at], self.keys, self.reads)


def _inside_ring(pts: np.ndarray, ring: np.ndarray) -> np.ndarray:
    hit = np.zeros(len(pts), dtype=bool)
    for i in range(len(ring)):
        (x1, y1), (x2, y2) = ring[i], ring[(i + 1) % len(ring)]
        crosses = (y1 > pts[:, 1]) != (y2 > pts[:, 1])
        with np.errstate(divide="ignore", invalid="ignore"):
            at = (x2 - x1) * (pts[:, 1] - y1) / (y2 - y1) + x1
        hit ^= crosses & (pts[:, 0] < at)
    return hit


def _inner_points(ring: np.ndarray, grid: int) -> np.ndarray:
    """Points inside an outline: its centre, its corners and sides drawn in toward it, and a grid."""
    centre = ring.mean(axis=0)
    sides = (ring + np.roll(ring, -1, axis=0)) / 2
    drawn_in = np.concatenate([centre + INNER_SHARE * (ring - centre), centre + INNER_SHARE * (sides - centre)])
    lo, hi = ring.min(axis=0), ring.max(axis=0)
    gx, gy = np.meshgrid(np.linspace(lo[0], hi[0], grid + 2)[1:-1], np.linspace(lo[1], hi[1], grid + 2)[1:-1])
    pts = np.concatenate([[centre], drawn_in, np.stack([gx.ravel(), gy.ravel()], axis=1)])
    inside = _inside_ring(pts, ring)
    return pts[inside] if inside.any() else np.array([centre])


def _samples(traced: Traced, reads: Sequence[Reading]) -> _Samples:
    rho: list[np.ndarray] = []
    element: list[np.ndarray] = []
    weight: list[np.ndarray] = []
    for i, (e, parts, read) in enumerate(zip(traced.elements, traced.pieces, reads)):
        if read.how == "point":
            pts = _middle(parts[0])[None, :]
        elif e.shape == "line":
            lengths = np.array([float(np.hypot(*np.diff(p, axis=0).T).sum()) for p in parts])
            share = lengths / max(float(lengths.sum()), 1e-9)
            pts = np.concatenate([_even(p, max(2, int(round(LINE_SAMPLES * s)))) for p, s in zip(parts, share)])
        else:
            pts = _inner_points(parts[0], 2 if read.how == "buildings" else 5)
        rho.append(pts - traced.anchor)
        element.append(np.full(len(pts), i))
        weight.append(np.full(len(pts), WEIGHTS[read.how] / len(pts)))
    return _Samples(np.concatenate(rho), np.concatenate(element), np.concatenate(weight),
                    [read.key for read in reads], {read.key: read for read in reads})


def _even(line: np.ndarray, count: int) -> np.ndarray:
    seg = np.hypot(*np.diff(line, axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(seg)])
    at = np.linspace(0.0, along[-1], count)
    return np.stack([np.interp(at, along, line[:, 0]), np.interp(at, along, line[:, 1])], axis=1)


@dataclass
class _Fields:
    """The map about the whole search on fine cells, `res` wide, lined up with the map's own: for the
    lines and the buildings, how far each cell lies from the nearest of them, in quarter metres (uint8,
    `NEAR_CAP_M` at most). Areas are read off the map's own cells."""

    x0: float
    top: float
    res: float
    width: int
    height: int
    quarter: dict[str, np.ndarray]

    def cells(self, wx: np.ndarray, wy: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        col = np.clip(((wx - self.x0) / self.res).astype(np.int64), 0, self.width - 1)
        row = np.clip(((self.top - wy) / self.res).astype(np.int64), 0, self.height - 1)
        return row, col

    def metres(self, key: str, row: np.ndarray, col: np.ndarray) -> np.ndarray:
        return self.quarter[key][row, col].astype(np.float32) * np.float32(0.25)

    def holds(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x0 + self.width * self.res and self.top - self.height * self.res <= y <= self.top


def _footprint_index(stack: g.MapStack) -> tuple[np.ndarray, np.ndarray]:
    """Each footprint's box centre and half its diagonal (metres), to find those near a place."""
    centre = np.full((len(stack.footprints), 2), np.inf)
    reach = np.zeros(len(stack.footprints))
    lengths = np.array([len(p) for p in stack.footprints], dtype=np.int64)
    some = np.flatnonzero(lengths > 0)
    if not len(some):
        return centre, reach
    pts = np.concatenate([np.asarray(stack.footprints[i], dtype=np.float64).reshape(-1, 2) for i in some])
    starts = np.concatenate([[0], np.cumsum(lengths[some])[:-1]])
    low, high = np.minimum.reduceat(pts, starts, axis=0), np.maximum.reduceat(pts, starts, axis=0)
    centre[some] = (low + high) / 2
    reach[some] = np.hypot(*(high - low).T) / 2
    return centre, reach


def _sample(stack: g.MapStack, layer: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """A map raster read at points (metres), the cell under each, 0 past the map."""
    sg = stack.grid
    col = np.floor((x - sg.x0) / sg.res_m).astype(np.int64)
    row = np.floor((sg.top - y) / sg.res_m).astype(np.int64)
    inside = (col >= 0) & (col < sg.width) & (row >= 0) & (row < sg.height)
    out = np.zeros(np.shape(x), np.float32)
    out[inside] = layer[row[inside], col[inside]]
    return out


def _quarters(mask: np.ndarray, res: float) -> np.ndarray:
    metres = metres_to(mask, res)
    return np.minimum(metres * 4.0, 255.0).astype(np.uint8)


#: A kind's centrelines held together (`_line_index`): their points, where each starts, and each one's box.
LineIndex = tuple[np.ndarray, np.ndarray, np.ndarray]


def _line_index(lines: Sequence[np.ndarray]) -> LineIndex:
    """A kind's centrelines (each (N, 2) metres) held together: their points, where each starts (and the
    end of the last), and each one's box (west, south, east, north), to draw those crossing a window."""
    parts = [np.asarray(part, dtype=np.float32).reshape(-1, 2) for part in lines if len(part) >= 2]
    if not parts:
        return np.zeros((0, 2), np.float32), np.zeros(1, np.int64), np.zeros((0, 4), np.float32)
    starts = np.r_[0, np.cumsum([len(part) for part in parts])].astype(np.int64)
    pts = np.concatenate(parts)
    low = np.minimum.reduceat(pts, starts[:-1], axis=0)
    high = np.maximum.reduceat(pts, starts[:-1], axis=0)
    return pts, starts, np.c_[low, high]


def _drawn_lines(index: LineIndex, win: _Window) -> np.ndarray | None:
    """The cells of a window the centrelines cross (a cell wide), None when none crosses it. The detail
    tiles cut them at their edges, so each lies within a tile of the window: their pixels stay small."""
    pts, starts, boxes = index
    west, top, res = win.x0, win.top, win.res
    east, south = west + win.width * res, top - win.height * res
    near = np.flatnonzero((boxes[:, 2] >= west) & (boxes[:, 0] <= east) & (boxes[:, 3] >= south)
                          & (boxes[:, 1] <= top))
    if not len(near):
        return None
    mask = np.zeros((win.height, win.width), np.uint8)
    drawn = [np.round(np.stack([(pts[starts[i]:starts[i + 1], 0] - west) / res - 0.5,
                                (top - pts[starts[i]:starts[i + 1], 1]) / res - 0.5], axis=1) * 8)
             .astype(np.int32).reshape(-1, 1, 2) for i in near]
    cv2.polylines(mask, drawn, False, 1, 1, cv2.LINE_8, shift=3)
    return mask > 0


def _line_cells(stack: g.MapStack, kind: str, win: _Window, index: LineIndex | None) -> np.ndarray:
    """Where a line kind lies on a window's fine cells: its centrelines as the detail tiles drew them, and
    the map's own cells holding it where no centreline explains them (the far ring's, a lake's, lines the
    map kept no centreline of); the map's own cells alone when it kept none."""
    presence = stack.presence.get(kind)
    cells = _pooled(stack, presence, win) > 0 if presence is not None else np.zeros((win.height, win.width), bool)
    drawn = _drawn_lines(index, win) if index is not None else None
    if drawn is None:
        return cells
    m = win.split
    # a map cell a centreline crosses, or beside one (a wide road's stroke spills a cell over), is explained
    touched = drawn.reshape(win.height // m, m, win.width // m, m).any(axis=(1, 3))
    near = cv2.dilate(touched.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    explained = np.repeat(np.repeat(near, m, axis=0), m, axis=1)
    return drawn | (cells & ~explained)


def _near_cells(read: Reading, win: _Window, outlines: Callable[[Reading], tuple[np.ndarray, np.ndarray]],
                centrelines: Callable[[Reading], LineIndex | None]) -> np.ndarray:
    """The cells of a fine window holding what a line, a building or a point is read against."""
    stack = read.stack
    if read.how == "point":
        return _points_mask(stack.points.get(read.kind), win)
    presence = stack.presence.get(read.kind)
    if presence is None:
        return np.zeros((win.height, win.width), bool)
    if read.how == "buildings":
        drawn = _outlines(stack, win, outlines(read))
        if drawn is not None:
            return drawn
        return _pooled(stack, presence, win) > 0  # no outline read here: the map's own cells
    return _line_cells(stack, read.kind, win, centrelines(read))


def _fields(stack: g.MapStack, reads: Mapping[str, Reading], box: tuple[float, float, float, float],
            outlines: Callable[[Reading], tuple[np.ndarray, np.ndarray]],
            centrelines: Callable[[Reading], LineIndex | None]) -> _Fields:
    """The fine fields over a box (west, south, east, north, metres), its cells a whole fraction of the
    map's, `FINE_CELLS_MAX` of them at most and never under `FINE_RES_MIN_M`: for each reading of a line, a
    building or points, how far each cell lies from what it reads."""
    sg = stack.grid
    c0, r0, c1, r1 = _cells_over(sg, *box)
    target = max(FINE_RES_MIN_M, math.sqrt((c1 - c0) * (r1 - r0) * sg.res_m**2 / FINE_CELLS_MAX))
    m = max(1, int(sg.res_m // target))
    win = _Window(sg, 1, c0 * m, r0 * m, (c1 - c0) * m, (r1 - r0) * m, m)
    quarter: dict[str, np.ndarray] = {}
    for key, read in reads.items():
        if read.how != "area":
            quarter[key] = _quarters(_near_cells(read, win, outlines, centrelines), win.res)
    return _Fields(win.x0, win.top, win.res, win.width, win.height, quarter)


def _fits(samples: _Samples, fields: _Fields, wx: np.ndarray, wy: np.ndarray, loose: bool,
          rel: np.ndarray | float = 1.0) -> np.ndarray:
    """How each sample fits at each pose (poses × samples, 0 to 1), its give `rel` times the taus at each
    pose (poses × 1): a pattern laid smaller is held as closely, for what it is, as one laid larger."""
    row, col = fields.cells(wx, wy)
    out = np.zeros(wx.shape, np.float32)
    wide = (2.0 if loose else 1.0) * np.asarray(rel, dtype=np.float32)
    for key, cols in samples.columns.items():
        read = samples.reads[key]
        if read.how in ("line", "point"):
            got = fields.metres(key, row[:, cols], col[:, cols])
            out[:, cols] = np.clip(1.0 - got / (np.float32(LINE_TAU_M) * wide), 0.0, 1.0)
        elif read.how == "buildings":
            got = fields.metres(key, row[:, cols], col[:, cols])
            out[:, cols] = np.clip(1.0 - got / (np.float32(BUILDING_TAU_M) * wide), 0.0, 1.0)
        else:
            presence = read.stack.presence.get(read.kind)
            if presence is not None:
                out[:, cols] = _sample(read.stack, presence, wx[:, cols], wy[:, cols])
    return out


def _try(samples: _Samples, fields: _Fields, x: np.ndarray, y: np.ndarray, turn: np.ndarray, k: np.ndarray,
         loose: bool, k_ref: float | None = None) -> np.ndarray:
    """The pattern's fit (0 to 1, its elements' weighed mean) at each pose; with `k_ref`, each pose's give
    in proportion to its scale (the taus hold at `k_ref`): a hand's slip and the map's offsets read in
    metres would let a pattern laid smaller fit better wherever a dense map fits it at all."""
    out = np.empty(len(x), np.float32)
    weight = (samples.weight / samples.weight.sum()).astype(np.float32)
    sx, sy = samples.rho[:, 0].astype(np.float32), samples.rho[:, 1].astype(np.float32)
    for start in range(0, len(x), POSE_CHUNK):
        part = slice(start, start + POSE_CHUNK)
        t = np.radians(turn[part]).astype(np.float32)[:, None]
        kk = k[part].astype(np.float32)[:, None]
        c, s = np.cos(t) * kk, np.sin(t) * kk
        wx = x[part].astype(np.float32)[:, None] + sx * c + sy * s
        wy = y[part].astype(np.float32)[:, None] - sx * s + sy * c
        rel = kk / np.float32(k_ref) if k_ref else 1.0
        out[part] = _fits(samples, fields, wx, wy, loose, rel) @ weight
    return out


def _grid_poses(x: float, y: float, reach: float, step: float, turns: np.ndarray,
                scales: np.ndarray) -> tuple[np.ndarray, ...]:
    offsets = np.arange(-reach, reach + step / 2, step)
    dx, dy, tt, kk = np.meshgrid(offsets, offsets, turns, scales, indexing="ij")
    return (x + dx).ravel(), (y + dy).ravel(), tt.ravel(), kk.ravel()


def _best_near(got: np.ndarray, x: np.ndarray, y: np.ndarray, t: np.ndarray, k: np.ndarray, pose: _Pose,
               reach: float) -> int:
    """The pose that fits best, of those that fit alike the one nearest `pose`: np.argmax alone keeps the
    first, the smallest scale, and where a dense map fits a pattern everywhere (a street grid), every place
    would settle on the floor of the scales asked."""
    away = (np.hypot(x - pose.x, y - pose.y) / max(reach, 1e-9)
            + np.abs((t - pose.turn + 180.0) % 360.0 - 180.0) / TURN_STEP_DEG
            + np.abs(np.log(k / pose.k)) / math.log(FINE_SCALE_STEP))
    return int(np.argmax(got - SETTLE_NUDGE * away))


def _first(samples: _Samples, fields: _Fields, pose: _Pose, coarse_res: float, scale: Scale) -> _Pose:
    """A place's first look closer, on a few points of each element: every scale of the range (`widened`),
    the place within a coarse cell, the turn within a step either way."""
    reach = coarse_res * 0.75
    low, high = scale.widened()
    scales = np.exp(np.arange(math.log(low), math.log(high) + 1e-9, math.log(FINE_SCALE_STEP)))
    turns = pose.turn + np.arange(-TURN_STEP_DEG, TURN_STEP_DEG + 1e-9, TURN_STEP_DEG / 2)
    x, y, t, k = _grid_poses(pose.x, pose.y, reach, reach / 2, turns, scales)
    got = _try(samples.thinned(FIRST_POINTS), fields, x, y, t, k, loose=True, k_ref=math.sqrt(low * high))
    i = _best_near(got, x, y, t, k, pose, reach)
    return _Pose(float(x[i]), float(y[i]), float(t[i]), float(k[i]), float(got[i]), pose.odds)


def _closer(samples: _Samples, fields: _Fields, pose: _Pose, coarse_res: float, scale: Scale) -> _Pose:
    """Then on every point the place, turn and scale closer, and the turn by the degree; the scale never
    stepping past one the analyst said (`Scale.held`)."""
    reach = coarse_res * 0.75
    x, y, t, k = _grid_poses(pose.x, pose.y, reach / 2, reach / 6, pose.turn + np.array([-1.25, 0.0, 1.25]),
                             scale.held(pose.k * FINE_SCALE_STEP ** np.arange(-3.0, 3.5)))
    k_ref = math.sqrt(scale.low * scale.high)
    i = _best_near(_try(samples, fields, x, y, t, k, loose=True, k_ref=k_ref), x, y, t, k, pose, reach)
    near = max(fields.res * 3, reach / 4)
    x, y, t, k = _grid_poses(float(x[i]), float(y[i]), near, near / 3,
                             t[i] + np.arange(-3.0, 3.0 + FINE_TURN_DEG / 2, FINE_TURN_DEG),
                             scale.held(k[i] * FINE_SCALE_STEP ** np.linspace(-1.0, 1.0, 5)))
    got = _try(samples, fields, x, y, t, k, loose=False, k_ref=k_ref)
    i = _best_near(got, x, y, t, k, _Pose(float(x[i]), float(y[i]), float(t[i]), float(k[i]), 0.0, 0.0), near)
    return _Pose(float(x[i]), float(y[i]), float(t[i]) % 360.0, float(k[i]), float(got[i]), pose.odds)


def _states(traced: Traced, samples: _Samples, pose: _Pose, fields: _Fields) -> list[dict[str, Any]]:
    """Each element found, against or unknown at a pose (and how well it fits, where its kind came from),
    read against what it reads (`Reading`): one the map may lack is never against."""
    t = math.radians(pose.turn)
    c, s = math.cos(t), math.sin(t)
    sx, sy = samples.rho[:, 0], samples.rho[:, 1]
    wx = pose.x + pose.k * (sx * c + sy * s)
    wy = pose.y + pose.k * (-sx * s + sy * c)
    row, col = fields.cells(wx, wy)
    out: list[dict[str, Any]] = []
    for i, element in enumerate(traced.elements):
        at = samples.element == i
        key = samples.keys[i]
        read = samples.reads[key]
        stack = read.stack
        line: dict[str, Any] = {"id": element.id, "kind": element.kind}
        if read.how in ("line", "point"):
            off = float(np.mean(fields.metres(key, row[at], col[at])))
            # a point anywhere on the thing outlined: as far from its middle as half its width
            reach = LINE_FOUND_M if read.how == "line" else max(
                LINE_FOUND_M, math.sqrt(traced.areas[i]) * pose.k / 2)
            found = off <= reach
            line["off_m"] = round(off, 1) if off < NEAR_CAP_M else None
            fit = max(0.0, 1.0 - off / LINE_TAU_M)
        elif read.how == "buildings":
            covered = float(np.mean(fields.metres(key, row[at], col[at]) <= BUILDING_GIVE_M))
            found = covered >= OUTLINE_FOUND
            line["covered"] = round(covered, 2)
            fit = covered
        else:
            presence = stack.presence.get(read.kind)
            covered = float(np.mean(_sample(stack, presence, wx[at], wy[at]))) if presence is not None else 0.0
            found = covered >= AREA_FOUND
            line["covered"] = round(covered, 2)
            fit = min(1.0, covered)
        known_layer = stack.known.get(read.kind) if read.trusted else None
        known = float(np.mean(_sample(stack, known_layer, wx[at], wy[at]))) if known_layer is not None else 0.0
        line["state"] = "found" if found else ("against" if known >= KNOWN_HIGH else "unknown")
        line["fit"] = round(fit, 2)
        line["origin"] = ""
        origin = stack.origin.get(read.kind)
        if found and origin is not None:
            codes = _sample(stack, origin, wx[at], wy[at]).astype(np.int64)
            codes = codes[(codes > 0) & (codes < len(g.ORIGINS))]
            if len(codes):
                line["origin"] = g.ORIGINS[int(np.bincount(codes).argmax())]
        out.append(line)
    return out


def _centres(traced: Traced, pose: _Pose) -> tuple[tuple[float, float], tuple[float, float]]:
    """A place's pattern centre (the spot's lat and lon) and its frame centre, metres."""
    centre = g.to_world((np.zeros((1, 2)) - traced.anchor) * pose.k, pose.turn)[0]
    return (pose.x, pose.y), (pose.x + float(centre[0]), pose.y + float(centre[1]))


def _gap(traced: Traced, pose: _Pose, x: float, y: float) -> float:
    """How far a check stands from a place: from its pattern centre or its frame centre, the nearer."""
    (px, py), (fx, fy) = _centres(traced, pose)
    return min(math.hypot(px - x, py - y), math.hypot(fx - x, fy - y))


def _forced(samples: _Samples, fields: _Fields, x: float, y: float, coarse_res: float, scale: Scale,
            pattern: Pattern) -> _Pose:
    """The pattern read where the analyst saw the frame lie, at every turn the search allows."""
    middle = math.sqrt(scale.low * scale.high)
    firsts = [_first(samples, fields, _Pose(x, y, float(turn), middle, 0.0, 0.0), coarse_res, scale)
              for turn in _turns(pattern, 2 * TURN_STEP_DEG)]
    return _closer(samples, fields, max(firsts, key=lambda first: first.score), coarse_res, scale)


def _settle(stack: g.MapStack, traced: Traced, samples: _Samples, fields: _Fields,
            checked: list[tuple[_Pose, list[dict[str, Any]]]], checks: Sequence[g.Check], pattern: Pattern,
            coarse_res: float, scale: Scale, says: list[str]) -> int:
    """Settle the places the analyst looked at on the imagery: within CHECK_M of a check (of the place's
    pattern centre or frame centre), the nearest check winning, yes confirms the place (every element
    checked) and no rules it out (every element against). A yes where no place was read is read there
    first. Returns how many checks settled a place (the others' readings at a confirmed place are dropped)."""
    spots = [stack.grid.xy(np.array(check.lat), np.array(check.lon)) for check in checks]
    at = [(float(x), float(y)) for x, y in spots]
    forced = 0
    for check, (x, y) in zip(checks, at):
        if check.verdict != "yes" or forced >= FORCED_MAX or not fields.holds(x, y):
            continue
        if any(_gap(traced, pose, x, y) <= CHECK_M for pose, _ in checked):
            continue
        pose = _forced(samples, fields, x, y, coarse_res, scale, pattern)
        checked.append((pose, _states(traced, samples, pose, fields)))
        forced += 1
    nearest = [math.inf] * len(checked)
    used = {"yes": 0, "no": 0}
    retired: set[int] = set()
    for check, (x, y) in zip(checks, at):
        near = [(gap, -pose.score, i) for i, (pose, _) in enumerate(checked)
                if (gap := _gap(traced, pose, x, y)) <= CHECK_M]
        if not near:
            continue
        used[check.verdict] += 1
        # a no rules the place out at every reading; a yes confirms the reading the analyst saw there, the
        # nearest (the best fitting at a tie), and retires the others at that place
        chosen = [min(near)] if check.verdict == "yes" else near
        for gap, _, i in chosen:
            if gap < nearest[i]:
                nearest[i] = gap
                checked[i][0].verdict = 1 if check.verdict == "yes" else -1
        if check.verdict == "yes":
            retired.update(i for _, _, i in near if i != min(near)[2])
    retired = {i for i in retired if checked[i][0].verdict <= 0}
    checked[:] = [item for i, item in enumerate(checked) if i not in retired]
    for pose, elements in checked:
        if pose.verdict:
            for element in elements:
                element["state"] = "checked" if pose.verdict > 0 else "against"
                element["origin"] = CHECKED
    if used["yes"]:
        says.append(f"The imagery confirmed the frame at {_places(used['yes'])}.")
    if used["no"]:
        says.append(f"The imagery ruled the frame out at {_places(used['no'])}.")
    return used["yes"] + used["no"]


def _places(count: int) -> str:
    return "1 place" if count == 1 else f"{count} places"


def ground_matrix(traced: Traced, turn: float, k: float) -> np.ndarray:
    """3×3: frame shares (u, v, 1) to metres east and north of the pattern's centre, at a turn and scale.

    Scaled so the frame's centre weighs 1: its entries stay metres across the frame (an aircraft's pose
    as small as a drone's in pixels), and every point on the ground keeps a positive weight. Not by its
    corner entry, the top-left corner's weight, which is negative when that corner lies past the horizon.
    """
    t = math.radians(turn)
    c, s = math.cos(t), math.sin(t)
    lay = np.array([[k * c, k * s, 0.0], [-k * s, k * c, 0.0], [0.0, 0.0, 1.0]])
    shift = np.array([[1.0, 0.0, -traced.anchor[0]], [0.0, 1.0, -traced.anchor[1]], [0.0, 0.0, 1.0]])
    matrix = lay @ shift @ traced.camera.homography()
    return matrix / float(matrix[2] @ np.array([0.5, 0.5, 1.0]))


def _latlon(stack: g.MapStack, x: float, y: float) -> list[float]:
    lat, lon = stack.grid.latlon(np.array(x), np.array(y))
    return [round(float(lat), 7), round(float(lon), 7)]


def _hfov(f: float, width: int) -> float:
    """The horizontal field of view, degrees, a focal length (pixels) gives a frame `width` wide."""
    return math.degrees(2 * math.atan(width / 2 / f))


def heights(cam: Camera, k: float, said: tuple[float, float] | None) -> dict[str, Any]:
    """How high the camera flew at `k` metres per ρ, as far as the lens tells it.

    `height_m` when the lens was said. Otherwise `height_range_m`, the heights the lenses `HFOV_UNSAID`
    give at that scale, within the height `said` when one was; and with a height said, `lens_range_deg`,
    the lenses (horizontal fields of view) it implies there. Read as the scale's range is (`scale_range`):
    a lens unsaid on an oblique frame changes how it is laid too, which this leaves aside. A scale no
    unsaid lens reconciles with the height said (never one the search gives) is said with the height said
    and the lenses it would take."""
    c = math.cos(cam.tilt)
    if cam.lens_said:
        return {"height_m": round(k * cam.height_per_rho(), 1), "height_range_m": None, "lens_range_deg": None}
    narrow, wide = (_focal_for(fov, cam.width) for fov in HFOV_UNSAID)
    low, high = k * wide * c, k * narrow * c  # a wider lens sees the same ground from lower
    lens = None
    if said is not None:
        both = (max(low, said[0]), min(high, said[1]))
        low, high = both if both[0] <= both[1] else said
        lens = [round(_hfov(high / (k * c), cam.width), 1), round(_hfov(low / (k * c), cam.width), 1)]
    return {"height_m": None, "height_range_m": [round(low, 1), round(high, 1)], "lens_range_deg": lens}


def _spot(stack: g.MapStack, traced: Traced, pose: _Pose, elements: list[dict[str, Any]],
          said_height: tuple[float, float] | None) -> dict[str, Any]:
    cam = traced.camera
    quad, quad_uv = cam.ground_quad()
    laid = g.to_world((quad - traced.anchor) * pose.k, pose.turn) + (pose.x, pose.y)
    matrix = ground_matrix(traced, pose.turn, pose.k)
    centre = g.to_world((np.zeros((1, 2)) - traced.anchor) * pose.k, pose.turn)[0] + (pose.x, pose.y)
    under = g.to_world((np.array([cam.nadir_rho()]) - traced.anchor) * pose.k, pose.turn)[0] + (pose.x, pose.y)
    states = [e["state"] for e in elements]
    lat, lon = _latlon(stack, pose.x, pose.y)
    return {
        "lat": lat, "lon": lon,
        "turn": round(pose.turn % 360.0, 1),
        "metres_per_px": round(pose.k, 4),
        **heights(cam, pose.k, said_height),
        "score": round(pose.score, 3),
        "odds": round(pose.odds, 3),
        "found": states.count("found"), "against": states.count("against"), "unknown": states.count("unknown"),
        "checked": states.count("checked"),
        "verdict": {1: "yes", -1: "no"}.get(pose.verdict),
        "of": len(elements),
        "elements": elements,
        "frame": [_latlon(stack, float(px), float(py)) for px, py in laid],
        "frame_uv": [[round(float(u), 4), round(float(v), 4)] for u, v in quad_uv],
        "frame_centre": _latlon(stack, float(centre[0]), float(centre[1])),
        "camera_at": _latlon(stack, float(under[0]), float(under[1])),
        "ground": [[round(float(v), 9) for v in row] for row in matrix],
    }


def _heat(stack: g.MapStack, anchors: _Anchors, best: _Best) -> dict[str, Any]:
    """The best log odds (0 to 254, the area's best 254, none or less 0), turn (degrees halved) and scale
    (its index in `scales`) of every place of the pattern's centre, 255 outside the area, rows north first."""
    win = anchors.win
    top = float(best.score[anchors.inside].max()) if anchors.inside.any() else 0.0
    share = np.clip(best.score / top, 0, 1) if top > 0 else np.zeros_like(best.score)
    score = np.where(anchors.inside, np.round(share * 254), 255).astype(np.uint8)
    halved = np.round(best.turn / 2).astype(np.int64) % 180
    turn = np.where(anchors.inside, halved, 255).astype(np.uint8)
    scale = np.where(anchors.inside, best.scale, 255).astype(np.uint8)
    south, west = stack.grid.latlon(np.array(win.x0), np.array(win.top - win.height * win.res))
    north, east = stack.grid.latlon(np.array(win.x0 + win.width * win.res), np.array(win.top))
    return {
        "bounds": [float(south), float(west), float(north), float(east)],
        "width": win.width, "height": win.height,
        "score": base64.b64encode(score.tobytes()).decode("ascii"),
        "turn": base64.b64encode(turn.tobytes()).decode("ascii"),
        "scale": base64.b64encode(scale.tobytes()).decode("ascii"),
    }


@dataclass
class _Ready:
    """A pattern made ready to read over a map (`_ready`): its things laid flat and what each reads, the
    empty outlines apart, the scales searched, what is said of them, and what is left out unread."""

    traced: Traced
    reads: list[Reading]
    scale: Scale
    says: list[str]
    unloaded: list[str]
    unmatched: list[dict[str, Any]]
    #: Each empty outline: its id, its ring in ρ about the pattern's centre, and what it rules out.
    zones: list[tuple[str, np.ndarray, str]] = field(default_factory=list)


def _ready(stack: g.MapStack, area: Sequence[tuple[float, float]], pattern: Pattern, views: Views) -> _Ready:
    """What a search and a reading at a place share: the camera, the scale, the things the map is searched
    for laid flat (vehicles give the scale alone, empty outlines are read apart), what each reads, and the
    kinds not loaded or namings holding nothing, said and left out. ValueError as `search` says."""
    if len(area) < 3:
        raise ValueError("an area needs three corners at least")
    cam = camera(pattern)
    scale = scale_range(pattern, trace(pattern, cam))
    # a vehicle gives the scale alone and an empty outline rules out only: the map is searched for the rest
    mapped = tuple(e for e in pattern.elements if e.kind not in SCALE_ONLY and e.kind != EMPTY)
    if not mapped:
        raise ValueError(EMPTY_ALONE if any(e.kind == EMPTY for e in pattern.elements) else VEHICLE_ALONE)
    full = trace(replace(pattern, elements=mapped), cam)
    says = list(scale.says)
    if not cam.lens_said and pattern.view == "oblique":
        says.append(f"No lens was said: the frame is laid flat as through a {DEFAULT_HFOV_DEG:g}° lens.")
    reads = [reading(stack, e, views) for e in full.elements]
    # a kind the map data was not loaded for, or a naming that holds nothing here, tells nothing: said, left out
    unloaded = sorted({e.kind for e in full.elements if e.named is None and not _loaded(stack, e.kind)})
    unmatched = [{"id": e.id, "says": _unmatched_says(e, views)}
                 for e, read in zip(full.elements, reads) if e.named is not None and not _holds(read)]
    out = {line["id"] for line in unmatched}
    kept = [i for i, e in enumerate(full.elements)
            if e.id not in out and (e.named is not None or e.kind not in unloaded)]
    if not kept:
        if unmatched and not unloaded:
            raise ValueError(unmatched[0]["says"])
        raise ValueError("The map data was not loaded for anything traced: load it for these kinds.")
    dropped = list(full.dropped)
    zones: list[tuple[str, np.ndarray, str]] = []
    empties = tuple(e for e in pattern.elements if e.kind == EMPTY)
    if empties:
        try:
            laid = trace(replace(pattern, elements=empties), cam)
        except ValueError:  # every one past the horizon
            dropped += [e.id for e in empties]
        else:
            dropped += laid.dropped
            zones = [(e.id, np.asarray(parts[0], dtype=np.float64) - full.anchor, e.none)
                     for e, parts in zip(laid.elements, laid.pieces)]
    traced = Traced(cam, [full.elements[i] for i in kept], [full.pieces[i] for i in kept], full.anchor,
                    full.radius, dropped)
    return _Ready(traced, [reads[i] for i in kept], scale, says, unloaded, unmatched, zones)


def search(stack: g.MapStack, area: Sequence[tuple[float, float]], pattern: Pattern, *,
           cache: Cache | None = None, checks: Sequence[g.Check] = (), views: Views | None = None) -> dict[str, Any]:
    """Where in `area` the traced pattern lies on the map, at which turn and scale.

    `area` is a polygon of (lat, lon) corners; `checks` the analyst's looks at the imagery, those naming
    `FRAME_CLUE` read (`_settle`); `views` what each element named more closely reads, by its name and the
    kind it is read as (`view_kind`, `tags.view`). Returns the Result JSON (see the route,
    api/landmarks_above.py). Raises ValueError on a pattern that cannot be searched (no scale, nothing on
    the ground, a tilt past the limit, nothing traced the map holds, a naming no view was read for).
    """
    started = time.monotonic()
    ready = _ready(stack, area, pattern, views or {})
    cache = cache if cache is not None else Cache(CACHE_BYTES)
    with cache.lock:
        cache.bind(stack)
        result = _search(stack, area, pattern, ready, cache, started,
                         [check for check in checks if check.clue == FRAME_CLUE])
    result["unmatched"] = ready.unmatched
    return result


def read_at(stack: g.MapStack, area: Sequence[tuple[float, float]], pattern: Pattern, lat: float, lon: float, *,
            cache: Cache | None = None, checks: Sequence[g.Check] = (), views: Views | None = None) -> dict[str, Any]:
    """The traced pattern read where the analyst clicked on the heat: the best pose whose pattern centre (a
    heat cell's place, as the heat reads it) lies within about a heat cell of (`lat`, `lon`), at every turn
    and scale the search allows, as `_forced` reads a place the imagery confirmed. One spot shaped as the
    search's, `here` the point clicked; a frame check within `score.CHECK_M` settles it as the search
    would. Read on the search's own cells and fields (the cache keeps them), so a place the search gave
    reads alike. Raises ValueError for a point outside the area, or a pattern the search refuses."""
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise ValueError("The place clicked is not a place.")
    if len(area) >= 3 and not finder.inside([(float(a), float(o)) for a, o in area], np.array([lat]),
                                            np.array([lon]))[0]:
        raise ValueError("The place clicked lies outside the area searched.")
    ready = _ready(stack, area, pattern, views or {})
    cache = cache if cache is not None else Cache(CACHE_BYTES)
    with cache.lock:
        cache.bind(stack)
        return _read_at(stack, area, pattern, ready, cache, lat, lon,
                        [check for check in checks if check.clue == FRAME_CLUE])


def _tied(checked: Sequence[tuple[_Pose, list[dict[str, Any]]]], open_: Sequence[int], xs: np.ndarray,
          ys: np.ndarray, apart: float, of: int) -> dict[str, Any] | None:
    """The places that fit as well as the best, said as a minimum when `TIED_MIN` or more do: among the places
    given (`open_`, not looked at on the imagery), those at the best level (fewest against, then most found),
    `apart` metres apart whatever their turn. Places never read closer, or past the places given, may fit as
    well, so it is "at least", never a likelihood. None when one place stands alone at the top."""
    def level(i: int) -> tuple[int, int]:
        states = [e["state"] for e in checked[i][1]]
        return states.count("against"), states.count("found")

    if not open_:
        return None
    levels = {i: level(i) for i in open_}
    against, found = min(levels.values(), key=lambda pair: (pair[0], -pair[1]))
    top = np.array([i for i in open_ if levels[i] == (against, found)], dtype=np.int64)
    places = len(_spread(xs, ys, np.zeros(len(xs)), top, apart, len(top)))
    if places < TIED_MIN:
        return None
    if against == 0 and found == of:
        says = f"At least {places} places fit everything traced: the frame does not single one out."
    else:
        says = (f"At least {places} places fit as well as any, {found} of {of} found and {against} against: the "
                "frame does not single one out.")
    return {"places": places, "found": found, "of": of, "against": against, "says": says}


def _unmatched_says(element: Element, views: Views) -> str:
    """Why an element's naming tells nothing here: what its view says (a pack wanted, a query that could not
    run), else that the map data holds none of it round the area."""
    view = views.get((element.named or "", view_kind(element)))
    if view is not None and view.unread:
        return view.unread
    return explain.unloaded(element.named or element.kind)


def _lattice(stack: g.MapStack, corners: tuple[tuple[float, float], ...], traced: Traced, scale: Scale,
             cache: Cache) -> _Anchors:
    """The places of the pattern's centre a search tries, on cells pooled or split as the pattern's size
    asks (`RADIUS_CELLS_MAX`, `SPLIT_MAX`), pooled further past `ANCHORS_MAX`: the heat's cells."""
    base = stack.grid.res_m
    target = traced.radius * scale.high / RADIUS_CELLS_MAX
    factor = max(1, round(target / base))
    split = 1 if target >= base else max(1, min(SPLIT_MAX, int(base // max(target, 1e-9))))
    anchors = cache.get(("above-anchors", corners, factor, split), lambda: _anchors(stack, corners, factor, split))
    while int(anchors.inside.sum()) > ANCHORS_MAX:
        if split > 1:
            split -= 1
        else:
            factor *= 2
        anchors = cache.get(("above-anchors", corners, factor, split), lambda: _anchors(stack, corners, factor, split))
    return anchors


@dataclass
class _Readers:
    """What the fine fields of one map are drawn from, kept in the search's cache: the footprints a reading's
    buildings are drawn from, and the centrelines a line reading's field is drawn from."""

    stack: g.MapStack
    cache: Cache

    def outlines(self, read: Reading) -> tuple[np.ndarray, np.ndarray]:
        """The footprints found by their boxes: the area's, or what a naming holds."""
        name = ("above-footprints",) if read.stack is self.stack else ("above-footprints", read.key)
        return self.cache.get(name, lambda: _footprint_index(read.stack))

    def centrelines(self, read: Reading) -> LineIndex | None:
        """The area's own kind's centrelines, when the map kept them (a naming's are read on its cells)."""
        stack = self.stack
        if read.stack is not stack or not stack.lines.get(read.kind):
            return None
        return self.cache.get(("above-lines", read.kind), lambda: _line_index(stack.lines[read.kind]))


def _fine(stack: g.MapStack, win: _Window, traced: Traced, scale: Scale, reads: Sequence[Reading],
          cache: Cache) -> _Fields:
    """The fine fields over the whole search (its window and as far round it as a pattern reaches), kept in
    the cache: a reading at one place reads the search's own."""
    res = win.res
    by_key = {read.key: read for read in reads}
    readers = _Readers(stack, cache)
    reach_m = traced.radius * scale.widened()[1] + res + 2 * LINE_TAU_M
    box = (win.x0 - reach_m, win.top - win.height * res - reach_m, win.x0 + win.width * res + reach_m,
           win.top + reach_m)
    return cache.get(("above-fields", tuple(sorted(by_key)), *(round(v, 3) for v in box)),
                     lambda: _fields(stack, by_key, box, readers.outlines, readers.centrelines))


def _matcher(stack: g.MapStack, ready: _Ready, pattern: Pattern, cache: Cache) -> above_match.Matcher:
    """The closer read on the map's own lines (above_match): the plain lines read there (named ones on their
    cells), each element's weight, everything said traced, the junctions said, and the empty outlines."""
    traced, reads = ready.traced, ready.reads
    plain = {i: reads[i].trusted for i, e in enumerate(traced.elements)
             if e.shape == "line" and e.named is None and reads[i].stack is stack}
    weights = {i: WEIGHTS[_mode(e)] for i, e in enumerate(traced.elements)}
    return above_match.Matcher(stack, traced, cache, ready.scale.widened(), plain, weights, pattern.complete,
                               pattern.junctions, ready.zones)


def _house_rings(traced: Traced) -> list[np.ndarray]:
    """The buildings traced by their outline alone, rings in ρ about the pattern's centre."""
    return [parts[0] - traced.anchor for element, parts in zip(traced.elements, traced.pieces)
            if element.kind == "buildings" and element.shape == "polygon" and not element.named and parts
            and len(parts[0]) >= 3]


def _house_boxes(stack: g.MapStack, traced: Traced,
                 cache: Cache) -> tuple[np.ndarray, np.ndarray, above_match.Middles]:
    """The traced buildings' least boxes (ρ), the map's footprints' (metres) and their middles filed, the
    map's read once per map."""
    boxes = cache.get(("above-rects",), lambda: above_match.rects(stack.footprints))
    homes = cache.get(("above-middles",), lambda: above_match.middles(stack.footprints))
    return above_match.rects(_house_rings(traced)), boxes, homes


def _building_seeds(stack: g.MapStack, traced: Traced, cache: Cache, area_m: np.ndarray,
                    scale: Scale) -> above_match.Seeds:
    """Places laid by the frame's buildings on the map's footprints of their shape (above_match.SEED_BUILDINGS):
    none for a frame that traces no building, or a map that holds none."""
    rings = _house_rings(traced)
    if not rings or not stack.footprints:
        return above_match.Seeds(np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0))
    boxes = cache.get(("above-rects",), lambda: above_match.rects(stack.footprints))
    return above_match.building_seeds(rings, boxes, area_m, scale.widened())


def _judged(matcher: above_match.Matcher, pose: _Pose, elements: list[dict[str, Any]]) -> None:
    """A place's closer read kept on its pose: its evidence, junctions, what is held against it past its
    elements, and what each empty outline holds there."""
    worth = matcher.judge(pose, elements, KNOWN_HIGH)
    pose.evidence, pose.junctions = worth.evidence, worth.junctions
    pose.untraced, pose.against_more, pose.met, pose.empty = worth.untraced, worth.against, worth.each, worth.empty


def _dress(spot: dict[str, Any], pose: _Pose, junctions: Sequence[dict[str, Any]], pattern: Pattern,
           zones: Sequence[tuple[str, np.ndarray, str]]) -> None:
    """A spot's closer read, as the answer says it: its evidence, each traced junction found or missing,
    what is held against it past its elements, what the map draws untraced (everything said traced), and
    what each empty outline holds (`{ id, state, buildings, roads_m }`)."""
    spot["evidence"] = round(pose.evidence, 3)
    spot["junctions"] = {"found": pose.junctions[0], "of": pose.junctions[1],
                         "each": [{"id": j["id"], "state": "found" if met else "missing"}
                                  for j, met in zip(junctions, pose.met)]}
    spot["against_more"] = pose.against_more
    if pattern.complete:
        spot["untraced"] = {"roads_m": round(pose.untraced[0]), "buildings": pose.untraced[1]}
    if zones:
        spot["empty"] = [dict(zone) for zone in pose.empty]
        if pose.verdict:
            # the analyst looked at the imagery here: that settles every outline as it settles every element
            for zone in spot["empty"]:
                zone["state"] = "checked" if pose.verdict > 0 else "against"


def _read_at(stack: g.MapStack, area: Sequence[tuple[float, float]], pattern: Pattern, ready: _Ready, cache: Cache,
             lat: float, lon: float, checks: Sequence[g.Check]) -> dict[str, Any]:
    traced, scale = ready.traced, ready.scale
    corners = tuple((float(a), float(o)) for a, o in area)
    win = _lattice(stack, corners, traced, scale, cache).win
    res = win.res
    fields = _fine(stack, win, traced, scale, ready.reads, cache)
    samples = _samples(traced, ready.reads)
    x, y = (float(v) for v in stack.grid.xy(np.array(lat), np.array(lon)))
    pose = _forced(samples, fields, x, y, res, scale, pattern)
    matcher = _matcher(stack, ready, pattern, cache)
    held = (pose.x, pose.y, pose.turn, pose.k)
    matcher.refine(pose)
    if math.hypot(pose.x - x, pose.y - y) > HERE_CELLS * res:
        # the map's lines pulled it off the cell clicked: it is read where it was asked
        pose.x, pose.y, pose.turn, pose.k = held
    elements = _states(traced, samples, pose, fields)
    _judged(matcher, pose, elements)
    checked = [(pose, elements)]
    # only the analyst's looks at this place: one elsewhere is the search's to read, not this reading's
    near = [check for check in checks
            if _gap(traced, pose, *(float(v) for v in stack.grid.xy(np.array(check.lat), np.array(check.lon))))
            <= CHECK_M]
    _settle(stack, traced, samples, fields, checked, near, pattern, res, scale, [])
    spot = _spot(stack, traced, pose, elements, pattern.height_m)
    _dress(spot, pose, matcher.junctions(), pattern, ready.zones)
    spot["here"] = {"lat": round(float(lat), 7), "lon": round(float(lon), 7)}
    return spot


def _search(stack: g.MapStack, area: Sequence[tuple[float, float]], pattern: Pattern, ready: _Ready, cache: Cache,
            started: float, checks: Sequence[g.Check]) -> dict[str, Any]:
    traced, reads, scale, says = ready.traced, ready.reads, ready.scale, ready.says
    corners = tuple((float(a), float(o)) for a, o in area)
    anchors = _lattice(stack, corners, traced, scale, cache)
    readers = _Readers(stack, cache)
    win = anchors.win
    res = win.res
    tau = max(COARSE_TAU_M, 1.5 * res)
    scales = scale_steps(scale.low, scale.high, traced.radius * scale.high / res)
    pad = int(math.ceil(traced.radius * scales[-1] / res)) + 2
    out_shape = (win.height, win.width)
    big = win.grown(pad)
    by_key = {read.key: read for read in reads}
    keys = sorted(by_key)
    span = (win.factor, win.split, big.col0, big.row0, big.width, big.height)
    layers: dict[str, np.ndarray] = {}
    known: dict[str, np.ndarray] = {}
    for key in keys:
        read = by_key[key]
        layers[key] = cache.get(("above-layer", key, *span, tau),
                                lambda: _layer(read, big, tau, lambda: readers.outlines(read)))
        known[key] = cache.get(("above-known", key, *span), lambda: _trust(read, big))
    turns = _turns(pattern, TURN_STEP_DEG)
    best = _Best.empty(out_shape)
    chunks = [[float(t) for t in turns[j::THREADS]] for j in range(THREADS)]
    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        for si, k in enumerate(scales):
            odds = _odds(layers, known, traced.radius * k / res, pad, out_shape)
            runs = [pool.submit(_sweep, layers, traced, reads, chunk, float(k), si, res, pad, out_shape, odds)
                    for chunk in chunks if chunk]
            for run in runs:
                best.take(run.result())
    # each place's two readings, the best first
    inside = anchors.inside.ravel()
    flat_x = np.concatenate([anchors.x.ravel()[inside]] * 2)
    flat_y = np.concatenate([anchors.y.ravel()[inside]] * 2)
    flat_score = np.concatenate([best.score.ravel()[inside], best.second.ravel()[inside]])
    flat_turn = np.concatenate([best.turn.ravel()[inside], best.turn2.ravel()[inside]])
    flat_scale = np.concatenate([best.scale.ravel()[inside], best.scale2.ravel()[inside]])
    order = np.argsort(-flat_score, kind="stable")
    order = order[np.isfinite(flat_score[order])][:SHORTLIST * 50]
    radius_low = traced.radius * scale.low
    picked = _spread(flat_x, flat_y, flat_turn, order, max(1.5 * res, PEAK_SHARE * radius_low), SHORTLIST)
    fields = _fine(stack, win, traced, scale, reads, cache)
    samples = _samples(traced, reads)
    checked: list[tuple[_Pose, list[dict[str, Any]]]] = []
    firsts = []
    starts = []
    for i in picked:
        coarse = _Pose(float(flat_x[i]), float(flat_y[i]), float(flat_turn[i]), float(scales[int(flat_scale[i])]),
                       0.0, float(flat_score[i]))
        firsts.append(_first(samples, fields, coarse, res, scale))
        starts.append(coarse)
    # the best fits are read closer, and the best odds too: the odds weigh what the map is trusted to hold
    # and how rare a fit is there, which a fit alone does not (a street grid fits any line across it)
    by_fit = sorted(range(len(firsts)), key=lambda j: -firsts[j].score)[:CLOSER]
    by_odds = sorted(range(len(firsts)), key=lambda j: -firsts[j].odds)[:CLOSER // 2]
    # the plain lines are read again on the map's own centrelines (above_match): named ones on their cells
    matcher = _matcher(stack, ready, pattern, cache)
    looks = [(firsts[j], starts[j]) for j in dict.fromkeys(by_fit + by_odds)]
    area_m = np.stack(stack.grid.xy(*np.array(corners).T), axis=1)
    seeded = above_match.seeds(matcher.trace, matcher.nets, area_m, scale.widened())
    if len(seeded.x):
        got = _try(samples.thinned(FIRST_POINTS), fields, seeded.x, seeded.y, seeded.turn, seeded.k, loose=True,
                   k_ref=math.sqrt(scale.low * scale.high))
        best_seeds = _spread(seeded.x, seeded.y, seeded.turn, np.argsort(-got, kind="stable")[:SEEDS_LOOKED * 20],
                             max(1.5 * res, PEAK_SHARE * radius_low), SEEDS_LOOKED)
        laid = [_Pose(float(seeded.x[i]), float(seeded.y[i]), float(seeded.turn[i]), float(seeded.k[i]),
                      float(got[i]), 0.0) for i in best_seeds]
        looks += [(pose, pose) for pose in matcher.best(laid, SEEDS_CLOSER)]
        where = ("where the map's junctions take the frame's" if seeded.how == "junctions"
                 else "along the map's roads, the frame's longest line laid on them")
        says.append(f"Also tried {where}: {seeded.tried:,} places"
                    + (f", {len(seeded.x):,} of them read." if seeded.tried > len(seeded.x) else "."))
    # the frame's buildings laid on the map's of their shape, told apart by how each building lies on one
    housed = _building_seeds(stack, traced, cache, area_m, scale)
    if len(housed.x):
        score = above_match.alike_boxes(housed, *_house_boxes(stack, traced, cache))
        # a frame of buildings alone is read on them: with lines laid too, a few more places are enough
        best_houses = _spread(housed.x, housed.y, housed.turn, np.argsort(-score, kind="stable")[:SEEDS_LOOKED * 20],
                              max(1.5 * res, PEAK_SHARE * radius_low),
                              SEEDS_CLOSER if not len(seeded.x) else HOUSES_CLOSER)
        looks += [(pose, pose) for pose in (_Pose(float(housed.x[i]), float(housed.y[i]), float(housed.turn[i]),
                                                  float(housed.k[i]), float(score[i]), 0.0) for i in best_houses)]
        says.append(f"Also tried on the map's buildings of the shape of the frame's largest: {housed.tried:,} places"
                    + (f", {len(housed.x):,} of them read." if housed.tried > len(housed.x) else "."))
    for look, start in looks:
        pose = _closer(samples, fields, look, res, scale)
        matcher.refine(pose, start)
        elements = _states(traced, samples, pose, fields)
        _judged(matcher, pose, elements)
        checked.append((pose, elements))

    used = _settle(stack, traced, samples, fields, checked, checks, pattern, res, scale, says)

    def rank(item: tuple[_Pose, list[dict[str, Any]]]) -> tuple[int, int, float, float, float]:
        states = [e["state"] for e in item[1]]
        return (-item[0].verdict, states.count("against") + item[0].against_more, -item[0].evidence,
                -item[0].score, -item[0].odds)

    checked.sort(key=rank)
    spread_apart = max(SPOT_APART_M, SPOT_SHARE * radius_low)
    xs = np.array([p.x for p, _ in checked])
    ys = np.array([p.y for p, _ in checked])
    ts = np.array([p.turn for p, _ in checked])
    # the places the analyst confirmed first, then the best spread apart, then those ruled out, kept in sight
    confirmed = [i for i, (pose, _) in enumerate(checked) if pose.verdict > 0]
    open_ = [i for i, (pose, _) in enumerate(checked) if pose.verdict == 0]
    ruled = [i for i, (pose, _) in enumerate(checked) if pose.verdict < 0]
    best_spots = _spread(xs, ys, ts, np.array(confirmed + open_, dtype=np.int64), spread_apart,
                         len(confirmed) + SPOTS_MAX)
    best_spots += _spread(xs, ys, ts, np.array(ruled, dtype=np.int64), spread_apart, SPOTS_MAX)
    spots = [_spot(stack, traced, checked[i][0], checked[i][1], pattern.height_m) for i in best_spots]
    junctions = matcher.junctions()
    for spot, i in zip(spots, best_spots):
        _dress(spot, checked[i][0], junctions, pattern, ready.zones)
    levels: dict[tuple[int, int], int] = {}
    for i in best_spots:
        states = [e["state"] for e in checked[i][1]]
        level = (states.count("against"), states.count("found") + states.count("checked"))
        levels[level] = levels.get(level, 0) + 1
    # a place the analyst confirmed settles it; otherwise the places shown that fit as well as the best of them
    # are said a tie (a place read closer but hidden by a nearby one ranked above it is not shown, so not counted)
    shown_open = [i for i in best_spots if checked[i][0].verdict == 0]
    tied = None if confirmed else _tied(checked, shown_open, xs, ys, spread_apart, len(traced.elements))
    return {
        "view": pattern.view,
        "of": len(traced.elements),
        "scale": {"metres_per_px": [round(scale.low, 4), round(scale.high, 4)], "source": scale.source},
        "says": says,
        "searched": {"turns": len(turns), "scales": len(scales), "places": int(anchors.inside.sum()),
                     "res_m": round(res, 3), "looked": len(firsts), "checked": len(checked)},
        "scales": [round(float(k), 5) for k in scales],
        "heat": _heat(stack, anchors, best),
        "levels": [{"against": a, "found": f, "places": n} for (a, f), n in sorted(levels.items(),
                                                                                    key=lambda kv: (kv[0][0], -kv[0][1]))],
        "tied": tied,
        "spots": spots,
        "junctions": junctions,
        "dropped": list(traced.dropped),
        "unloaded": ready.unloaded,
        "checks_used": used,
        "thin": [],  # the API fills it from the map's coverage (coverage.thin_lines)
        "credits": list(stack.credits),
        "missing": list(stack.missing),
        "took_s": round(time.monotonic() - started, 2),
    }


# -- the verifier: does the frame fit the imagery? ------------------------------------------------------


def _grey(image: np.ndarray) -> np.ndarray:
    img = np.asarray(image)
    if img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY if img.shape[2] == 3 else cv2.COLOR_BGRA2GRAY)
    if img.dtype != np.uint8:
        img = np.clip(img, 0, 255).astype(np.uint8)
    return img


def verify(frame: np.ndarray, imagery: np.ndarray, to_imagery: np.ndarray) -> dict[str, Any]:
    """Whether a frame fits the imagery under a candidate, and the pose that fits it best.

    `frame` is the picture (grey or BGR), `imagery` the map's imagery about the candidate, `to_imagery`
    the 3×3 homography from the frame's pixels to the imagery's at the candidate's pose (the spot's
    `ground` matrix, composed with the frame's pixels to shares and the imagery's metres to pixels). The
    frame is warped onto the imagery, AKAZE features matched both ways under Lowe's ratio, and a RANSAC
    homography fitted to them. Returns `{fits, inliers, matches, share, homography, moved_px}`: the
    refined frame-to-imagery homography, and how far it moves the frame's centre (imagery pixels).
    Never reaches the network: the imagery is passed in.
    """
    img = _grey(imagery)
    if max(img.shape) > VERIFY_SIDE_MAX:
        raise ValueError("the imagery is too big to verify on")
    small = _grey(frame)
    h0 = np.asarray(to_imagery, dtype=np.float64).reshape(3, 3)
    warped = cv2.warpPerspective(small, h0, (img.shape[1], img.shape[0]), flags=cv2.INTER_LINEAR)
    seen = cv2.warpPerspective(np.full(small.shape, 255, np.uint8), h0, (img.shape[1], img.shape[0]))
    seen = cv2.erode(seen, np.ones((5, 5), np.uint8))
    akaze = cv2.AKAZE.create()
    kp_frame, des_frame = akaze.detectAndCompute(warped, seen)
    kp_img, des_img = akaze.detectAndCompute(img, None)
    nothing = {"fits": False, "inliers": 0, "matches": 0, "share": 0.0,
               "homography": h0.tolist(), "moved_px": None}
    if des_frame is None or des_img is None or len(kp_frame) < 4 or len(kp_img) < 4:
        return nothing
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    good = []
    for pair in matcher.knnMatch(des_frame, des_img, k=2):
        if len(pair) == 2 and pair[0].distance < VERIFY_RATIO * pair[1].distance:
            good.append(pair[0])
    if len(good) < 4:
        return {**nothing, "matches": len(good)}
    src = np.array([kp_frame[m.queryIdx].pt for m in good], dtype=np.float32).reshape(-1, 1, 2)
    dst = np.array([kp_img[m.trainIdx].pt for m in good], dtype=np.float32).reshape(-1, 1, 2)
    fix, inl = cv2.findHomography(src, dst, cv2.RANSAC, VERIFY_REPROJECT_PX)
    if fix is None or inl is None:
        return {**nothing, "matches": len(good)}
    inliers = int(inl.sum())
    refined = fix @ h0
    refined = refined / refined[2, 2]
    centre = np.array([small.shape[1] / 2, small.shape[0] / 2, 1.0])
    a, b = h0 @ centre, refined @ centre
    moved = float(np.hypot(*(a[:2] / a[2] - b[:2] / b[2])))
    share = inliers / len(good)
    return {
        "fits": inliers >= VERIFY_MIN_INLIERS and share >= VERIFY_MIN_SHARE,
        "inliers": inliers, "matches": len(good), "share": round(share, 3),
        "homography": refined.tolist(), "moved_px": round(moved, 1),
    }


# -- what a DJI original says ----------------------------------------------------------------------------


_DJI_FIELDS: dict[str, tuple[str, str]] = {
    "gimbalpitchdegree": ("gimbal", "pitch"), "gimbalyawdegree": ("gimbal", "yaw"),
    "gimbalrolldegree": ("gimbal", "roll"), "flightpitchdegree": ("flight", "pitch"),
    "flightyawdegree": ("flight", "yaw"), "flightrolldegree": ("flight", "roll"),
    "relativealtitude": ("altitude", "relative_m"), "absolutealtitude": ("altitude", "absolute_m"),
    "gpslatitude": ("gps", "lat"), "gpslongitude": ("gps", "lon"), "gpslongtitude": ("gps", "lon"),
    "calibratedfocallength": ("lens", "focal_px"),
}
_LIMITS = {"pitch": 180.0, "yaw": 360.0, "roll": 180.0, "relative_m": 20_000.0, "absolute_m": 20_000.0,
           "lat": 90.0, "lon": 180.0, "focal_px": 100_000.0}
_XMP_ATTRIBUTE = re.compile(rb"drone-dji:([A-Za-z]{3,40})\s*=\s*\"([^\"]{0,40})\"")
_XMP_ELEMENT = re.compile(rb"<drone-dji:([A-Za-z]{3,40})>([^<]{0,40})</drone-dji:\1>")
_XMP_MAKE = re.compile(rb"tiff:(Make|Model)\s*=\s*\"([^\"]{0,60})\"|<tiff:(Make|Model)>([^<]{0,60})</tiff:")


def xmp_packet(head: bytes) -> bytes | None:
    """The XMP packet in the head of a file, None when there is none (or it runs past XMP_MAX)."""
    start = head.find(b"<x:xmpmeta")
    if start < 0:
        return None
    end = head.find(b"</x:xmpmeta>", start, start + XMP_MAX)
    if end < 0:
        return None
    return head[start:end + len(b"</x:xmpmeta>")]


def _number(text: bytes) -> float | None:
    try:
        value = float(text.decode("ascii", "replace").strip())
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def dji_facts(xmp: bytes | str) -> dict[str, Any]:
    """What a DJI original's XMP says: gimbal and flight angles, altitudes, the place, the calibrated
    focal length. Read with bounded patterns, never an XML parser: the file is the case's, not ours."""
    raw = xmp.encode("utf-8", "replace") if isinstance(xmp, str) else xmp
    raw = raw[:XMP_MAX]
    found: dict[str, Any] = {}
    for pattern in (_XMP_ATTRIBUTE, _XMP_ELEMENT):
        for match in pattern.finditer(raw):
            name = match.group(1).decode("ascii").lower()
            where = _DJI_FIELDS.get(name)
            if where is None:
                continue
            value = _number(match.group(2))
            if value is None or abs(value) > _LIMITS[where[1]]:
                continue
            found.setdefault(where[0], {}).setdefault(where[1], value)
    gps = found.get("gps")
    if gps is not None and (set(gps) != {"lat", "lon"} or (gps["lat"] == 0 and gps["lon"] == 0)):
        del found["gps"]
    if found.get("lens", {}).get("focal_px", 1.0) <= 0:
        del found["lens"]
    make = _XMP_MAKE.search(raw)
    if make is not None:
        found["make"] = (make.group(2) or make.group(4) or b"").decode("utf-8", "replace").strip()[:60]
    if found:
        found["dji"] = any(key in found for key in ("gimbal", "flight", "altitude"))
    return found


def suggest(facts: dict[str, Any], width: int | None = None, focal35: float | None = None) -> dict[str, Any]:
    """What a DJI original's facts suggest searching: the view and tilt from the gimbal's pitch, the
    turn from its yaw (give `YAW_GIVE_DEG`), the height from the altitude, the lens."""
    out: dict[str, Any] = {}
    pitch = facts.get("gimbal", {}).get("pitch")
    if pitch is not None:
        tilt = max(0.0, 90.0 + float(pitch))  # -90 is straight down
        out["view"] = "nadir" if tilt < 5.0 else "oblique"
        if out["view"] == "oblique":
            out["tilt_deg"] = round(min(tilt, 89.0), 1)
    yaw = facts.get("gimbal", {}).get("yaw", facts.get("flight", {}).get("yaw"))
    if yaw is not None:
        out["turn"] = {"deg": round(float(yaw) % 360.0, 1), "give_deg": YAW_GIVE_DEG}
    relative = facts.get("altitude", {}).get("relative_m")
    if relative is not None and relative > 1.0:
        slack = max(ALTITUDE_SLACK[0] * relative, ALTITUDE_SLACK[1])
        out["height_m"] = [round(max(1.0, relative - slack), 1), round(relative + slack, 1)]
    focal = facts.get("lens", {}).get("focal_px")
    if focal and width:
        out["lens"] = {"hfov_deg": round(math.degrees(2 * math.atan(width / 2 / focal)), 2)}
    elif focal35:
        out["lens"] = {"focal35_mm": focal35}
    return out


def picture_meta(path: Path) -> dict[str, Any]:
    """What an image says for a search from above: its DJI facts, lens, GPS and size, and the search they
    suggest. `{}` when it says nothing of use."""
    from .. import enrich

    try:
        with path.open("rb") as handle:
            head = handle.read(XMP_HEAD_BYTES)
    except OSError:
        return {}
    packet = xmp_packet(head)
    facts = dji_facts(packet) if packet is not None else {}
    lens = enrich.lens_facts(path)
    exif = enrich.exif_facts(path)
    if not facts and "gps" not in exif:
        return {}
    out: dict[str, Any] = {**facts}
    if "width" in lens:
        out["width"], out["height"] = lens["width"], lens["height"]
    if "focal35_mm" in lens:
        out["focal35_mm"] = lens["focal35_mm"]
    if "gps" not in out and "gps" in exif:
        out["gps"] = exif["gps"]
    if "taken_at" in exif:
        out["taken_at"] = exif["taken_at"]
    out["suggest"] = suggest(facts, lens.get("width"), lens.get("focal35_mm"))
    return out
