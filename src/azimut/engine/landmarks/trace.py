"""Tracing assist from the picture itself: the frame's own edges, regions and lines, read with OpenCV.

The analyst draws clues on a photo or a drone's frame: a road's side, a building's outline, a field. Each
operation here reads one frame and hands back a suggestion in the frame's own coordinates (shares of its
width and its height, 0..1, v down), which the analyst keeps or drops; the stroke as drawn is never lost.

- `snap_line`: a rough stroke laid on the edge it follows, a magnetic line. Anchors along the stroke are
  moved onto the strongest edge running its way across it, OpenCV's intelligent scissors find the edge
  path between them, and a path straying out of a corridor round the stroke is refused for a straight
  piece. Where no edge runs, the stroke is kept as drawn, and said.
- `wand`: the region round a click whose colour stays within a tolerance of the clicked one (a flood fill),
  as its outline; refused when it runs over most of the frame.
- `cut`: the thing a rough box or loop holds, cut from its background (GrabCut), as its outline.
- `horizon`: the row and the roll of the horizon from the straight edges that converge (a road's two
  sides meet on it), read off the frame's straight segments (the line segment detector), in the sketch's
  terms (`lib/landmarks/sketch/ground.js`), or why not.
- `tracks`: seen from above, the centre lines of light tracks (a white top-hat, a threshold, a skeleton).

Every op reads one working copy of the frame, `WORK_PX` pixels at most on its longer side, decoded once and
kept in a small LRU (`frame_of`), so the next stroke on the same frame costs no decode. Every op is
deterministic, takes well under a third of a second on a 1080p frame, and says so when it finds nothing
(`says`) rather than handing back something made up.
"""

from __future__ import annotations

import math
import subprocess
import threading
import warnings
from collections import OrderedDict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TypeVar

import cv2
import numpy as np
from PIL import Image, ImageOps

#: The ops, as the route takes them.
OPS = ("snap", "wand", "cut", "horizon", "tracks")
#: The longer side of the copy every op reads, pixels.
WORK_PX = 1600
#: The shorter side a picture needs to be traced at all, pixels.
SMALLEST_PX = 16
#: The most pixels a picture is decoded at (a JPEG decodes straight at a fraction of its size): past it,
#: the decode alone would weigh more than the analyst's machine should give a stroke.
PIXELS_MAX = 50_000_000
#: Frames kept decoded: a sitting's photo and a few moments of a video.
CACHE_FRAMES = 4
#: The most points a stroke or a region carries.
STROKE_MAX = 500
#: The most corners an outline is handed back with (api/landmarks.py `SHAPE_POINTS_MAX`).
OUTLINE_MAX = 200
#: The most points a snapped line is handed back with.
LINE_MAX = 400
#: Ops running at once: each is short, and the analyst's machine has other work.
BUSY_MAX = 2

# -- the magnetic line
#: How far the snapped line may stray from the stroke, a share of the frame's longer side.
CORRIDOR = 0.015
CORRIDOR_MIN_PX = 8.0
#: The least gradient an edge must show to be followed, grey levels a pixel.
EDGE_MIN = 8.0
#: The shortest stroke worth snapping, pixels of the working copy.
SNAP_SHORTEST_PX = 6.0
#: How far a snapped line's points may sit off the path found, pixels: a pixel's staircase smoothed out.
LINE_SIMPLIFY_PX = 0.7

# -- the wand
#: Grey levels either way of the clicked colour, per channel: the least, the most and the default.
TOLERANCE = (1.0, 128.0)
TOLERANCE_DEFAULT = 24.0
#: The most of the frame a region may cover before it is said to leak.
LEAK_SHARE = 0.5
#: The least region worth an outline, pixels of the working copy.
REGION_MIN_PX = 30
#: How far an outline's corners may sit off the region's edge, a share of its perimeter.
OUTLINE_SIMPLIFY = 0.005

# -- the cut
#: The longer side GrabCut works at, pixels: its cost grows faster than the area.
CUT_PX = 240
CUT_ROUNDS = 3
CUT_SEED = 7
#: A box this much of the frame leaves GrabCut no background to learn.
BOX_MAX_SHARE = 0.95

# -- the horizon
#: Segments a vanishing point is read from: this long at least, a share of the longer side.
VANISH_MIN = 0.03
#: How near a segment's line must pass by a vanishing point to vote for it, pixels: `VOTE_PX`, and
#: `VOTE_END_PX` more for each of its own lengths the point stands away (its ends are known to a pixel or
#: so, so a short segment points less surely than a long one).
VOTE_PX = 2.0
VOTE_END_PX = 1.0
#: Segments this near upright or flat, degrees, do not vote: walls and poles meet far below or above,
#: and a line across the view runs along the horizon rather than toward a point on it.
UPRIGHT_DEG = 12.0
FLAT_DEG = 3.0
#: The longest segments pairs are tried among, and the most voters.
PAIRS_FROM = 40
VOTERS_MAX = 400
#: Two lines this near parallel, degrees, meet nowhere worth reading; voters all within this of one
#: another, degrees, are one band (ripples, a kerb) rather than lines converging.
PAIR_SPREAD_DEG = 6.0
VOTERS_SPREAD_DEG = 10.0
#: The least support for a vanishing point: its voters' length together, a share of the longer side.
SUPPORT_MIN = 0.15
#: The least of that support from below the point, the ground's side: two roads' inner sides also meet,
#: below both, and rooflines alone converge down to where no horizon is.
GROUND_SHARE = 0.25
#: A roll read off two vanishing points this far apart at least, a share of the width, and no steeper.
BASELINE_MIN = 0.5
ROLL_MAX = 20.0
#: Upright edges a roll is read off: within this of upright, degrees (a crane's leg leans on purpose),
#: this many at least, this long together, a share of the longer side.
UPRIGHT_ROLL_DEG = 6.0
UPRIGHTS_MIN = 3
UPRIGHTS_LENGTH = 0.1
#: How sure each way of reading the roll is, degrees, and the least and most give (sketch's).
ROLL_DOUBT = {"two": 0.5, "upright": 1.5, "level": 3.0}
HORIZON_GIVE = 0.003
HORIZON_GIVE_MAX = 0.2

# -- tracks from above
#: The longer side tracks are read at, pixels: they are wide, and the skeleton costs by the pixel.
TRACKS_PX = 900
#: The widest track, a share of the longer side: the top-hat's square.
TRACK_WIDTH = 0.03
#: How much lighter than its surroundings a track must be, grey levels.
TRACK_CONTRAST = 12.0
#: The shortest track, a share of the longer side, and how many times longer than wide it is.
TRACK_MIN = 0.05
TRACK_ELONGATION = 5.0
#: A branch with a free end shorter than this, a share of the longer side, is a skeleton's whisker.
SPUR = 0.03
#: Branches leaving a crossing this near straight on, degrees, are one track going through it.
THROUGH_DEG = 30.0
#: How much longer than its broad course (simplified to `COURSE` of the longer side) a track may run:
#: past it, it zigzags through a texture rather than following a track.
COURSE = 0.02
WIGGLE_MAX = 1.15
TRACKS_MAX = 60

Point = tuple[float, float]
T = TypeVar("T")


# -- the frame -------------------------------------------------------------------------------------


class Frame:
    """One frame's working copy, its grey, and what the ops read of it, worked out once."""

    def __init__(self, rgb: np.ndarray) -> None:
        self.rgb = rgb
        self.gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        self.height, self.width = (int(n) for n in self.gray.shape)
        self._memo: dict[str, Any] = {}
        self._lock = threading.Lock()

    @property
    def long_side(self) -> int:
        return max(self.width, self.height)

    def memo(self, key: str, make: Callable[[], T]) -> T:
        """What `make` works out of the frame, once."""
        with self._lock:
            if key in self._memo:
                return self._memo[key]  # type: ignore[no-any-return]
        value = make()
        with self._lock:
            return self._memo.setdefault(key, value)  # type: ignore[no-any-return]

    def to_px(self, points: Any) -> np.ndarray:
        """Shares of the frame as pixel coordinates of the working copy (pixel centres on integers)."""
        uv = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        return uv * (self.width, self.height) - 0.5

    def to_uv(self, xy: Any) -> list[list[float]]:
        return _uv(xy, self.width, self.height)


def _uv(xy: Any, width: int, height: int) -> list[list[float]]:
    """Pixel coordinates of a `width` × `height` picture as shares of it, inside it, to a hundred-thousandth."""
    uv = (np.asarray(xy, dtype=np.float64).reshape(-1, 2) + 0.5) / (width, height)
    return [[round(float(u), 5), round(float(v), 5)] for u, v in np.clip(uv, 0.0, 1.0)]


class PictureError(ValueError):
    """A picture that cannot be traced, said in words the analyst reads."""


def frame_from(rgb: np.ndarray) -> Frame:
    """A frame from its pixels (RGB, 8 bits), its working copy no longer than `WORK_PX`."""
    rgb = np.asarray(rgb, dtype=np.uint8)
    if rgb.ndim == 2:
        rgb = cv2.cvtColor(rgb, cv2.COLOR_GRAY2RGB)
    height, width = rgb.shape[:2]
    if min(width, height) < SMALLEST_PX:
        raise PictureError("The picture is too small to trace.")
    scale = WORK_PX / max(width, height)
    if scale < 1:
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        rgb = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
    return Frame(np.ascontiguousarray(rgb[:, :, :3]))


def _decode(path: Path, time: float | None) -> np.ndarray:
    """A photo upright as the browser shows it (its EXIF turn applied), or a video's frame at `time`.

    A photo past the pixels Pillow is let decode (`azimut/__init__`, 100 MP) is refused in words, its
    warning made an error here too, whatever warning policy the process runs under.
    """
    if time is None:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                opened = Image.open(path)
        except (Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
            limit = round((Image.MAX_IMAGE_PIXELS or 0) / 1_000_000)
            raise PictureError(f"The picture is over the {limit} MP the app decodes.") from exc
        with opened:
            width, height = opened.size
            if max(width, height) > WORK_PX:
                # a JPEG decodes straight at a half, a quarter or an eighth: no larger than needed
                scale = WORK_PX / max(width, height)
                opened.draft("RGB", (max(1, int(width * scale)), max(1, int(height * scale))))
            if opened.size[0] * opened.size[1] > PIXELS_MAX:
                raise PictureError("The picture is too large to trace.")
            picture = ImageOps.exif_transpose(opened).convert("RGB")
    else:
        from ..inspect import extract_frame

        picture = extract_frame(path, time)
    return np.asarray(picture, dtype=np.uint8)


_frames: OrderedDict[tuple[str, int, int, float | None], Frame] = OrderedDict()
_frames_lock = threading.Lock()


def frame_of(path: Path, time: float | None = None) -> Frame:
    """The working copy of a photo, or of a video's frame at `time` seconds, through a small LRU keyed by
    the file as it is on disk (a file changed is decoded again)."""
    stat = path.stat()
    moment = None if time is None else round(float(time), 3)
    key = (str(path), stat.st_mtime_ns, stat.st_size, moment)
    with _frames_lock:
        hit = _frames.get(key)
        if hit is not None:
            _frames.move_to_end(key)
            return hit
    frame = frame_from(_decode(path, moment))
    with _frames_lock:
        frame = _frames.setdefault(key, frame)
        _frames.move_to_end(key)
        while len(_frames) > CACHE_FRAMES:
            _frames.popitem(last=False)
    return frame


def frame_once(path: Path, time: float | None = None) -> Frame:
    """A frame decoded for one use and not kept: the LRU keeps the moments the analyst traces on."""
    return frame_from(_decode(path, None if time is None else round(float(time), 3)))


def frames_kept() -> int:
    with _frames_lock:
        return len(_frames)


def forget_frames() -> None:
    with _frames_lock:
        _frames.clear()


_durations: OrderedDict[tuple[str, int, int], float | None] = OrderedDict()
_durations_lock = threading.Lock()


def video_duration(path: Path) -> float | None:
    """Seconds a video runs, as its container says (ffprobe), or None when that is not known."""
    from .. import ffmpeg as ffmpeg_engine

    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    with _durations_lock:
        if key in _durations:
            return _durations[key]
    seconds: float | None = None
    if ffmpeg_engine.ffprobe_available():
        try:
            proc = subprocess.run(
                [ffmpeg_engine.ffprobe_exe(), "-v", "error", "-show_entries", "format=duration",
                 "-of", "csv=p=0", str(path)],
                capture_output=True, timeout=30,
            )
            said = float(proc.stdout.decode("utf-8", "replace").strip() or "nan")
            seconds = said if proc.returncode == 0 and math.isfinite(said) and said > 0 else None
        except (OSError, subprocess.SubprocessError, ValueError):
            seconds = None
    with _durations_lock:
        _durations[key] = seconds
        while len(_durations) > 16:
            _durations.popitem(last=False)
    return seconds


# -- what an op answers -------------------------------------------------------------------------------


def _nothing(says: str, **more: Any) -> dict[str, Any]:
    return {"shape": None, "says": says, **more}


def _line(frame: Frame, xy: np.ndarray) -> dict[str, Any]:
    return {"kind": "line", "points": frame.to_uv(xy)}


def _segment_lines(frame: Frame, segments: np.ndarray) -> list[dict[str, Any]]:
    return [_line(frame, row.reshape(2, 2)) for row in segments]


_busy = threading.BoundedSemaphore(BUSY_MAX)


def busy() -> threading.BoundedSemaphore:
    """The ops running at once, `BUSY_MAX` at most: a reading of the whole frame takes its place among them."""
    return _busy


def run(
    frame: Frame,
    op: str,
    *,
    stroke: Sequence[Point] | None = None,
    point: Point | None = None,
    box: Sequence[float] | None = None,
    region: Sequence[Point] | None = None,
    tolerance: float | None = None,
) -> dict[str, Any]:
    """One op on a frame, as the route asks it: `{shape, suggestions?, says?}` and what the op adds."""
    if op not in OPS:
        raise ValueError(f"no such op: {op}")
    with _busy:
        if op == "snap":
            return snap_line(frame, stroke or [])
        if op == "wand":
            if point is None:
                raise ValueError("the wand needs a point")
            return wand(frame, point, tolerance)
        if op == "cut":
            return cut(frame, box=box, stroke=stroke)
        if op == "horizon":
            return horizon(frame, box=box, region=region)
        return tracks(frame, box=box, region=region)


# -- shared geometry --------------------------------------------------------------------------------


def _clean_path(xy: np.ndarray) -> np.ndarray:
    """A path without its repeated points (within half a pixel)."""
    xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
    xy = xy[np.isfinite(xy).all(axis=1)]
    if len(xy) < 2:
        return xy
    keep = [0]
    for i in range(1, len(xy)):
        if math.hypot(*(xy[i] - xy[keep[-1]])) > 0.5:
            keep.append(i)
    return xy[keep]


def _arcs(xy: np.ndarray) -> np.ndarray:
    """How far along the path each of its points lies, pixels."""
    steps = np.hypot(*np.diff(xy, axis=0).T) if len(xy) > 1 else np.zeros(0)
    return np.concatenate([[0.0], np.cumsum(steps)])


def _at(xy: np.ndarray, arcs: np.ndarray, s: np.ndarray) -> np.ndarray:
    """The points `s` pixels along the path."""
    return np.column_stack([np.interp(s, arcs, xy[:, 0]), np.interp(s, arcs, xy[:, 1])])


def _area_mask(width: int, height: int, polygon: np.ndarray | None, grow: float = 0.0) -> np.ndarray | None:
    """The pixels of a `width` × `height` picture inside a polygon (pixel coordinates), grown by `grow`
    pixels; None for no polygon."""
    if polygon is None:
        return None
    mask: np.ndarray = np.zeros((height, width), np.uint8)
    cv2.fillPoly(mask, [np.round(polygon).astype(np.int32).reshape(-1, 1, 2)], 255)
    if grow >= 1:
        size = 2 * int(math.ceil(grow)) + 1
        mask = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size)))
    return mask


def _polygon_of(frame: Frame, box: Sequence[float] | None, region: Sequence[Point] | None) -> np.ndarray | None:
    """A box `[u0, v0, u1, v1]` or a region's corners as a polygon in pixels of the working copy."""
    if region is not None and len(region) >= 3:
        return frame.to_px(region)
    if box is not None:
        u0, v0, u1, v1 = (float(n) for n in box)
        u0, u1 = sorted((u0, u1))
        v0, v1 = sorted((v0, v1))
        return frame.to_px([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
    return None


def _ring(contour: np.ndarray) -> np.ndarray | None:
    """A contour as an outline of `OUTLINE_MAX` corners at most, or None when it is no outline."""
    perimeter = cv2.arcLength(contour, True)
    epsilon = max(1.0, OUTLINE_SIMPLIFY * perimeter)
    ring = cv2.approxPolyDP(contour, epsilon, True)
    while len(ring) > OUTLINE_MAX:
        epsilon *= 1.5
        ring = cv2.approxPolyDP(contour, epsilon, True)
    if len(ring) < 3:
        return None
    return ring.reshape(-1, 2).astype(np.float64)


def _outline(mask: np.ndarray, seed: tuple[int, int] | None = None) -> np.ndarray | None:
    """The outer outline of a mask's region holding `seed` (else its largest), in its pixels."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    chosen = None
    if seed is not None:
        chosen = next((c for c in contours if cv2.pointPolygonTest(c, (float(seed[0]), float(seed[1])), False) >= 0), None)
    if chosen is None:
        chosen = max(contours, key=cv2.contourArea)
    return _ring(chosen)


# -- the magnetic line --------------------------------------------------------------------------------


def _scissors(tool: Any, gray: np.ndarray, a: np.ndarray, b: np.ndarray, pad: int) -> np.ndarray | None:
    """The intelligent scissors' edge path from `a` to `b` (pixels), read in their box grown by `pad`."""
    height, width = gray.shape
    ia = np.clip(np.round(a).astype(int), 0, (width - 1, height - 1))
    ib = np.clip(np.round(b).astype(int), 0, (width - 1, height - 1))
    x0, y0 = max(0, int(min(ia[0], ib[0])) - pad), max(0, int(min(ia[1], ib[1])) - pad)
    x1, y1 = min(width, int(max(ia[0], ib[0])) + pad + 1), min(height, int(max(ia[1], ib[1])) + pad + 1)
    if x1 - x0 < 3 or y1 - y0 < 3:
        return None
    tool.applyImage(np.ascontiguousarray(gray[y0:y1, x0:x1]))
    tool.buildMap((int(ia[0] - x0), int(ia[1] - y0)))
    contour = tool.getContour((int(ib[0] - x0), int(ib[1] - y0)))
    if contour is None or len(contour) == 0:
        return None
    return contour.reshape(-1, 2).astype(np.float64) + (x0, y0)


def _tidy_line(path: np.ndarray) -> np.ndarray:
    """A pixel path smoothed (a moving mean over five points, its ends kept) and thinned to `LINE_MAX`."""
    path = _clean_path(path)
    if len(path) > 5:
        kernel = np.ones(5) / 5
        padded = np.pad(path, ((2, 2), (0, 0)), mode="edge")
        smooth = np.column_stack([np.convolve(padded[:, i], kernel, mode="valid") for i in (0, 1)])
        smooth[0], smooth[-1] = path[0], path[-1]
        path = smooth
    epsilon = LINE_SIMPLIFY_PX
    curve = path.astype(np.float32).reshape(-1, 1, 2)
    thin = cv2.approxPolyDP(curve, epsilon, False)
    while len(thin) > LINE_MAX:
        epsilon *= 1.5
        thin = cv2.approxPolyDP(curve, epsilon, False)
    return thin.reshape(-1, 2).astype(np.float64)


def snap_line(frame: Frame, stroke: Sequence[Point]) -> dict[str, Any]:
    """A rough stroke (`[u, v]` shares) laid on the edge it follows: `{shape: line}`, or why not.

    Anchors every three corridor widths along the stroke are each moved, across the stroke and within the
    corridor, onto the strongest edge running the stroke's way (the gradient across it, nearer counting
    more). Between two anchors on an edge the intelligent scissors find the edge path, read in the two
    anchors' box only; a path leaving the corridor is replaced by the straight piece between them. Where an
    anchor finds no edge the stroke is kept as drawn, and the answer says so.
    """
    xy = _clean_path(frame.to_px(stroke))
    arcs = _arcs(xy)
    if len(xy) < 2 or arcs[-1] < SNAP_SHORTEST_PX:
        return _nothing("Too short to snap: draw it longer.")
    reach = max(CORRIDOR_MIN_PX, CORRIDOR * frame.long_side)
    span = int(math.ceil(reach))

    # the gradient over the stroke's box, room left for the corridor
    pad = 2 * span + 3
    x0 = max(0, int(math.floor(xy[:, 0].min())) - pad)
    y0 = max(0, int(math.floor(xy[:, 1].min())) - pad)
    x1 = min(frame.width, int(math.ceil(xy[:, 0].max())) + pad + 1)
    y1 = min(frame.height, int(math.ceil(xy[:, 1].max())) + pad + 1)
    smooth = cv2.GaussianBlur(frame.gray[y0:y1, x0:x1], (5, 5), 0)
    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3) / 4
    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3) / 4
    magnitude = cv2.magnitude(gx, gy)
    corridor: np.ndarray = np.zeros(smooth.shape, np.uint8)
    width_px = 2 * int(math.ceil(reach * 1.25)) + 1
    cv2.polylines(corridor, [np.round(xy - (x0, y0)).astype(np.int32).reshape(-1, 1, 2)], False, 255, width_px)

    # anchors, each moved across the stroke onto its edge
    stations = np.linspace(0.0, arcs[-1], max(2, int(math.ceil(arcs[-1] / (3 * reach))) + 1))
    anchors = _at(xy, arcs, stations)
    ahead = _at(xy, arcs, np.minimum(stations + reach, arcs[-1])) - _at(xy, arcs, np.maximum(stations - reach, 0.0))
    ahead /= np.maximum(np.hypot(ahead[:, 0], ahead[:, 1]), 1e-9)[:, None]
    normal = np.column_stack([-ahead[:, 1], ahead[:, 0]])
    offsets = np.arange(-span, span + 1, dtype=np.float64)
    across = anchors[:, None, :] + offsets[None, :, None] * normal[:, None, :]
    ix = np.clip(np.round(across[..., 0] - x0).astype(int), 0, smooth.shape[1] - 1)
    iy = np.clip(np.round(across[..., 1] - y0).astype(int), 0, smooth.shape[0] - 1)
    size = magnitude[iy, ix]
    facing = np.abs(gx[iy, ix] * normal[:, None, 0] + gy[iy, ix] * normal[:, None, 1]) / (size + 1e-6)
    strength = size * facing
    best = np.argmax(strength * (1 - 0.5 * (offsets / max(span, 1)) ** 2), axis=1)
    rows = np.arange(len(anchors))
    floor = np.maximum(EDGE_MIN, 1.5 * np.median(size, axis=1))
    found = strength[rows, best] >= floor
    if not found.any():
        return _nothing("No edge runs along this stroke: it stays as drawn.")
    snapped = np.where(found[:, None], across[rows, best], anchors)

    tool = cv2.segmentation.IntelligentScissorsMB()
    tool.setEdgeFeatureCannyParameters(32, 100)
    tool.setGradientMagnitudeMaxLimit(200)
    path: list[np.ndarray] = [snapped[0]]
    for k in range(len(stations) - 1):
        a, b = snapped[k], snapped[k + 1]
        if not (found[k] and found[k + 1]):
            inside = (arcs > stations[k]) & (arcs < stations[k + 1])
            path.extend(xy[inside])
            path.append(b)
            continue
        piece = _scissors(tool, frame.gray, a, b, span)
        if piece is not None:
            cx = np.clip(np.round(piece[:, 0] - x0).astype(int), 0, corridor.shape[1] - 1)
            cy = np.clip(np.round(piece[:, 1] - y0).astype(int), 0, corridor.shape[0] - 1)
            if corridor[cy, cx].all():
                path.extend(piece[1:-1])
        path.append(b)
    line = _tidy_line(np.array(path))
    says = None if found.all() else "Part of it follows no edge: kept as drawn there."
    answer: dict[str, Any] = {"shape": _line(frame, line)}
    if says:
        answer["says"] = says
    return answer


# -- the wand ----------------------------------------------------------------------------------------


def wand(frame: Frame, point: Point, tolerance: float | None = None) -> dict[str, Any]:
    """The region round a click whose colour stays within `tolerance` grey levels of the clicked one, per
    channel, on a lightly smoothed frame: `{shape: polygon}`, or why not (it runs over most of the frame,
    or is too small)."""
    level = float(np.clip(TOLERANCE_DEFAULT if tolerance is None else tolerance, *TOLERANCE))
    smooth = frame.memo("median", lambda: cv2.medianBlur(frame.rgb, 5))
    sx, sy = (int(n) for n in np.clip(np.round(frame.to_px([point])[0]), 0, (frame.width - 1, frame.height - 1)))
    mask = np.zeros((frame.height + 2, frame.width + 2), np.uint8)
    flags = 4 | cv2.FLOODFILL_MASK_ONLY | cv2.FLOODFILL_FIXED_RANGE | (255 << 8)
    cv2.floodFill(smooth, mask, (sx, sy), (0, 0, 0), (level,) * 3, (level,) * 3, flags)
    region: np.ndarray = mask[1:-1, 1:-1]
    area = cv2.countNonZero(region)
    if area > LEAK_SHARE * frame.width * frame.height:
        return _nothing("It runs over most of the frame: lower the tolerance.")
    if area < REGION_MIN_PX:
        return _nothing("Too small a region: raise the tolerance.")
    region = cv2.morphologyEx(region, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    ring = _outline(region, (sx, sy))
    if ring is None:
        return _nothing("Too small a region: raise the tolerance.")
    return {"shape": {"kind": "polygon", "points": frame.to_uv(ring)}}


# -- the cut ------------------------------------------------------------------------------------------


def cut(frame: Frame, *, box: Sequence[float] | None = None, stroke: Sequence[Point] | None = None) -> dict[str, Any]:
    """The thing a rough box (`[u0, v0, u1, v1]`) or loop drawn round it holds, cut from its background
    by GrabCut: `{shape: polygon}`, or why not. Outside the box or the loop is background; inside, the
    thing or not, as its colours say."""
    if box is not None:
        polygon = _polygon_of(frame, box, None)
    else:
        polygon = _clean_path(frame.to_px(stroke or []))
    if polygon is None or len(polygon) < 3 or cv2.contourArea(polygon.astype(np.float32)) < REGION_MIN_PX:
        return _nothing("Draw round the thing first.")
    x0, y0 = polygon.min(axis=0)
    x1, y1 = polygon.max(axis=0)
    if (x1 - x0) * (y1 - y0) >= BOX_MAX_SHARE * frame.width * frame.height:
        return _nothing("Draw round the thing itself, not the whole frame.")
    margin = max(8.0, 0.15 * max(x1 - x0, y1 - y0))
    cx0, cy0 = max(0, int(x0 - margin)), max(0, int(y0 - margin))
    cx1, cy1 = min(frame.width, int(math.ceil(x1 + margin)) + 1), min(frame.height, int(math.ceil(y1 + margin)) + 1)
    scale = min(1.0, CUT_PX / max(cx1 - cx0, cy1 - cy0))
    size = (max(1, round((cx1 - cx0) * scale)), max(1, round((cy1 - cy0) * scale)))
    image = cv2.resize(frame.rgb[cy0:cy1, cx0:cx1], size, interpolation=cv2.INTER_AREA)
    mask = np.full((size[1], size[0]), cv2.GC_BGD, np.uint8)
    inside = (polygon - (cx0, cy0) + 0.5) * scale - 0.5
    cv2.fillPoly(mask, [np.round(inside).astype(np.int32).reshape(-1, 1, 2)], cv2.GC_PR_FGD)
    held = int(np.count_nonzero(mask == cv2.GC_PR_FGD))
    if held == mask.size or held < REGION_MIN_PX:
        return _nothing("Draw round the thing itself, not the whole frame.")
    cv2.setRNGSeed(CUT_SEED)
    background, foreground = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    try:
        cv2.grabCut(image, mask, (0, 0, 0, 0), background, foreground, CUT_ROUNDS, cv2.GC_INIT_WITH_MASK)
    except cv2.error:
        return _nothing("Nothing stands apart in it.")
    thing: np.ndarray = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    thing = cv2.morphologyEx(thing, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(thing, connectivity=8)
    if count < 2:
        return _nothing("Nothing stands apart in it.")
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    share = stats[biggest, cv2.CC_STAT_AREA] / held
    if share < 0.02:
        return _nothing("Nothing stands apart in it.")
    if share > 0.985:
        return _nothing("Nothing stands apart from the rest of it: draw closer round the thing.")
    ring = _outline(np.where(labels == biggest, 255, 0).astype(np.uint8))
    if ring is None:
        return _nothing("Nothing stands apart in it.")
    return {"shape": {"kind": "polygon", "points": frame.to_uv((ring + 0.5) / scale - 0.5 + (cx0, cy0))}}


# -- the horizon --------------------------------------------------------------------------------------


def _segments(frame: Frame) -> np.ndarray:
    """The frame's straight segments, `[x1, y1, x2, y2]` pixels, by the line segment detector."""

    def detect() -> np.ndarray:
        detector = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD)
        found = detector.detect(frame.gray)[0]
        if found is None:
            return np.zeros((0, 4), np.float64)
        return found.reshape(-1, 4).astype(np.float64)

    return frame.memo("segments", detect)


def _lengths(segments: np.ndarray) -> np.ndarray:
    return np.hypot(segments[:, 2] - segments[:, 0], segments[:, 3] - segments[:, 1])


def _inside(frame: Frame, segments: np.ndarray, box: Sequence[float] | None, region: Sequence[Point] | None) -> np.ndarray:
    """Which segments have their middle in a box or a region grown by a corridor (all with neither)."""
    polygon = _polygon_of(frame, box, region)
    if polygon is None:
        return np.ones(len(segments), bool)
    mask = _area_mask(frame.width, frame.height, polygon, max(CORRIDOR_MIN_PX, CORRIDOR * frame.long_side))
    assert mask is not None
    middle = (segments[:, :2] + segments[:, 2:]) / 2
    mx = np.clip(np.round(middle[:, 0]).astype(int), 0, frame.width - 1)
    my = np.clip(np.round(middle[:, 1]).astype(int), 0, frame.height - 1)
    return np.asarray(mask[my, mx] > 0)


def _vanishing(segments: np.ndarray, frame: Frame) -> tuple[np.ndarray, np.ndarray, float] | None:
    """The point most of the segments' length converges on: `(point, voters, spread)`, the point in pixels,
    the segments voting for it, how far their lines pass from it (pixels, root mean square); None when no
    point gathers `SUPPORT_MIN` of the longer side from two segments at least, turned
    `VOTERS_SPREAD_DEG` apart at least.

    The points tried are where the longest segments' lines meet two by two (deterministic, no sampling);
    the one whose voters are longest together wins, moved to where their lines pass nearest."""
    if len(segments) < 2:
        return None
    p1, p2 = segments[:, :2], segments[:, 2:]
    lengths = _lengths(segments)
    direction = (p2 - p1) / lengths[:, None]
    ones = np.ones((len(segments), 1))
    lines = np.cross(np.hstack([p1, ones]), np.hstack([p2, ones]))
    lines /= np.hypot(lines[:, 0], lines[:, 1])[:, None]
    longest = np.argsort(-lengths, kind="stable")[:PAIRS_FROM]
    i, j = np.triu_indices(len(longest), 1)
    i, j = longest[i], longest[j]
    spread = np.abs(np.sum(direction[i] * direction[j], axis=1)) < math.cos(math.radians(PAIR_SPREAD_DEG))
    i, j = i[spread], j[spread]
    meets = np.cross(lines[i], lines[j])
    finite = np.abs(meets[:, 2]) > 1e-9
    if not finite.any():
        return None
    points = meets[finite, :2] / meets[finite, 2:3]
    w, h = frame.width, frame.height
    near = (points[:, 0] > -2 * w) & (points[:, 0] < 3 * w) & (points[:, 1] > -0.5 * h) & (points[:, 1] < 1.5 * h)
    points = points[near]
    if not len(points):
        return None

    middle = (p1 + p2) / 2

    def votes(candidates: np.ndarray) -> np.ndarray:
        # a segment votes for a point its line passes near enough, as surely as its length points, and
        # that lies beyond its ends rather than on it
        to = candidates[:, None, :] - middle[None, :, :]
        far = np.hypot(to[..., 0], to[..., 1])
        off = np.abs(direction[None, :, 0] * to[..., 1] - direction[None, :, 1] * to[..., 0])
        along = np.abs(np.sum(direction[None, :, :] * to, axis=2))
        return (off <= VOTE_PX + VOTE_END_PX * far / lengths[None, :]) & (along >= 0.4 * lengths[None, :])

    def grounded(candidates: np.ndarray, voted: np.ndarray) -> np.ndarray:
        # each candidate's support, nil when too little of it stands below it
        support = voted.astype(np.float64) @ lengths
        below = (voted & (middle[None, :, 1] > candidates[:, None, 1])).astype(np.float64) @ lengths
        return np.asarray(np.where(below >= GROUND_SHARE * support, support, 0.0))

    voted = votes(points)
    support = grounded(points, voted)
    best = int(np.argmax(support))
    if support[best] <= 0:
        return None
    point, voters = points[best], voted[best]
    # the point the voters' lines pass nearest, weighted by their length
    a, c = lines[voters, :2], -lines[voters, 2]
    weight = lengths[voters]
    normal = (a * weight[:, None]).T @ a
    if abs(np.linalg.det(normal)) > 1e-9:
        refined = np.linalg.solve(normal, (a * weight[:, None]).T @ c)
        again = votes(refined[None, :])
        if again[0].sum() >= 2 and grounded(refined[None, :], again)[0] > 0:
            point, voters = refined, again[0]
    if voters.sum() < 2 or lengths[voters].sum() < SUPPORT_MIN * frame.long_side:
        return None
    # the voters' slopes round the half turn: the widest gap between them left out is how far they spread
    slopes = np.sort(np.degrees(np.arctan2(direction[voters, 1], direction[voters, 0])) % 180)
    if 180 - np.diff(np.concatenate([slopes, slopes[:1] + 180])).max() < VOTERS_SPREAD_DEG:
        return None
    residual = lines[voters] @ np.array([point[0], point[1], 1.0])
    rms = float(np.sqrt(np.average(residual**2, weights=lengths[voters])))
    return point, voters, rms


def _upright_roll(segments: np.ndarray, frame: Frame) -> float | None:
    """The roll upright edges lean by, degrees (positive when the camera turned clockwise, the uprights'
    tops leaning left), their length-weighted median; None for too few."""
    lengths = _lengths(segments)
    dx, dy = segments[:, 2] - segments[:, 0], segments[:, 3] - segments[:, 1]
    tilt = np.degrees(np.arctan2(np.abs(dx), np.abs(dy)))
    upright = (tilt < UPRIGHT_ROLL_DEG) & (lengths >= VANISH_MIN * frame.long_side)
    if upright.sum() < UPRIGHTS_MIN or lengths[upright].sum() < UPRIGHTS_LENGTH * frame.long_side:
        return None
    # its bottom's x past its top's (the segment's second end the lower one, or the first) is a lean
    # to the left
    sign = np.where(dy[upright] > 0, 1.0, -1.0)
    lean = np.degrees(np.arctan2(dx[upright] * sign, np.abs(dy[upright])))
    weights = lengths[upright]
    order = np.argsort(lean, kind="stable")
    cumulative = np.cumsum(weights[order])
    return float(lean[order][np.searchsorted(cumulative, cumulative[-1] / 2)])


def horizon(frame: Frame, *, box: Sequence[float] | None = None, region: Sequence[Point] | None = None) -> dict[str, Any]:
    """The horizon from the edges that converge on it: `{shape: line, horizon: {v, roll, give}, vanishing:
    {u, v}, suggestions: [the segments that met]}` in the sketch's terms (`v` the row it crosses the
    centre column at, `roll` degrees positive when it rises to the right, `give` a share of the height), or
    why not. A box or a region drawn round a road reads that road's edges only.

    Straight edges on flat ground (a road's two sides, a kerb, a roofline) meet at a vanishing point on the
    horizon. Its row is read off the point most of the long slanted segments converge on. Its roll comes
    from a second such point when one stands far enough across, else from upright edges' lean, else the
    camera is taken as held level; each widens the give by how sure it is. The segments that met come
    back with it, so the analyst sees what it was read from.
    """
    segments = _segments(frame)
    lengths = _lengths(segments)
    dx, dy = segments[:, 2] - segments[:, 0], segments[:, 3] - segments[:, 1]
    slope = np.degrees(np.arctan2(np.abs(dy), np.abs(dx)))
    voting = (lengths >= VANISH_MIN * frame.long_side) & (slope > FLAT_DEG) & (slope < 90 - UPRIGHT_DEG)
    voting &= _inside(frame, segments, box, region)
    candidates = np.flatnonzero(voting)
    candidates = candidates[np.argsort(-lengths[candidates], kind="stable")][:VOTERS_MAX]
    first = _vanishing(segments[candidates], frame)
    if first is None:
        return _nothing("No converging edges to read a horizon from: drag it by hand.")
    point, voters, rms = first
    met = candidates[voters]
    w, h = frame.width, frame.height

    roll, how = 0.0, "level"
    rest = candidates[~voters]
    second = _vanishing(segments[rest], frame)
    if second is not None:
        other = second[0]
        left, right = (point, other) if point[0] <= other[0] else (other, point)
        tilt = -math.degrees(math.atan2(right[1] - left[1], right[0] - left[0]))
        if right[0] - left[0] >= BASELINE_MIN * w and abs(tilt) <= ROLL_MAX:
            roll, how = tilt, "two"
            met = np.concatenate([met, rest[second[1]]])
    if how == "level":
        lean = _upright_roll(segments, frame)
        if lean is not None and abs(lean) <= ROLL_MAX:
            roll, how = lean, "upright"

    turn = math.tan(math.radians(roll))
    row = float(point[1] + turn * (point[0] - (w - 1) / 2))
    v = (row + 0.5) / h
    give = max(HORIZON_GIVE, 2 * rms / h) + abs(float(point[0]) - (w - 1) / 2) * math.tan(math.radians(ROLL_DOUBT[how])) / h
    aspect = w / h
    ends = [[0.0, v + turn * aspect * 0.5], [1.0, v - turn * aspect * 0.5]]
    says = {
        "two": None,
        "upright": "Its roll is read off upright edges.",
        "level": "One vanishing point only: the camera is taken as held level.",
    }[how]
    if v < 0:
        says = "It stands above the frame: the camera looks down." if says is None else f"{says} It stands above the frame."
    elif v > 1:
        says = "It stands below the frame: the camera looks up." if says is None else f"{says} It stands below the frame."
    answer: dict[str, Any] = {
        "shape": {"kind": "line", "points": [[round(u, 5), round(row_at, 5)] for u, row_at in ends]},
        "horizon": {"v": round(v, 5), "roll": round(roll, 2), "give": round(min(give, HORIZON_GIVE_MAX), 4)},
        "vanishing": {"u": round(float((point[0] + 0.5) / w), 5), "v": round(float((point[1] + 0.5) / h), 5)},
        "suggestions": _segment_lines(frame, segments[met]),
    }
    if says:
        answer["says"] = says
    return answer


# -- tracks from above --------------------------------------------------------------------------------

#: The eight neighbours as one byte: N 1, NE 2, E 4, SE 8, S 16, SW 32, W 64, NW 128 (filter2D correlates).
_NEIGHBOURS = np.array([[128, 1, 2], [64, 0, 4], [32, 16, 8]], np.float32)


def _tables() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """For each byte of neighbours: whether Zhang-Suen's first and second passes peel the pixel, and how
    many separate groups the neighbours form (8-connected round the ring)."""
    first = np.zeros(256, bool)
    second = np.zeros(256, bool)
    groups = np.zeros(256, np.int8)
    for code in range(256):
        p = [(code >> k) & 1 for k in range(8)]  # N, NE, E, SE, S, SW, W, NW
        n, _, e, _, s, _, w, _ = p
        count = sum(p)
        turns = sum(1 for k in range(8) if p[k] == 0 and p[(k + 1) % 8] == 1)
        base = 2 <= count <= 6 and turns == 1
        first[code] = base and n * e * s == 0 and e * s * w == 0
        second[code] = base and n * e * w == 0 and n * s * w == 0
        # groups: neighbours next to each other round the ring, or two sides with a corner between
        parent = list(range(8))

        def root(k: int) -> int:
            while parent[k] != k:
                k = parent[k]
            return k

        for k in range(8):
            if not p[k]:
                continue
            for other in ((k + 1) % 8, (k + 2) % 8 if k % 2 == 0 else None):
                if other is not None and p[other]:
                    parent[root(k)] = root(other)
        groups[code] = len({root(k) for k in range(8) if p[k]})
    return first, second, groups


_PEEL_FIRST, _PEEL_SECOND, _GROUPS = _tables()


def _codes(image: np.ndarray) -> np.ndarray:
    return cv2.filter2D(image, cv2.CV_32F, _NEIGHBOURS, borderType=cv2.BORDER_CONSTANT).astype(np.uint8)


_COUNT = np.array([bin(code).count("1") for code in range(256)], np.int8)


def _skeleton(mask: np.ndarray) -> np.ndarray:
    """A mask thinned to lines a pixel wide (Zhang-Suen), its stray staircase corners taken off, worked
    out in the box its pixels take."""
    out = np.zeros(mask.shape, np.uint8)
    x, y, w, h = cv2.boundingRect((mask > 0).astype(np.uint8))
    if w and h:
        out[y : y + h, x : x + w] = _thinned(np.ascontiguousarray(mask[y : y + h, x : x + w]))
    return out


def _thinned(mask: np.ndarray) -> np.ndarray:
    image = (mask > 0).astype(np.uint8)
    for _ in range(200):
        changed = False
        for table in (_PEEL_FIRST, _PEEL_SECOND):
            peel = table[_codes(image)] & (image == 1)
            if peel.any():
                image[peel] = 0
                changed = True
        if not changed:
            break
    # a pixel whose neighbours stay one group without it is a corner of a staircase: one at a time
    for _ in range(4):
        codes = _codes(image)
        spare = np.argwhere((image == 1) & (_GROUPS[codes] == 1) & (_COUNT[codes] >= 2))
        if not len(spare):
            break
        padded = np.pad(image, 1)
        for y, x in spare:
            code = int((padded[y : y + 3, x : x + 3] * _NEIGHBOURS).sum())
            if _COUNT[code] >= 2 and _GROUPS[code] == 1:
                padded[y + 1, x + 1] = 0
        image = np.ascontiguousarray(padded[1:-1, 1:-1])
    return image


_STEPS = ((-1, 0), (0, 1), (1, 0), (0, -1), (-1, 1), (1, 1), (1, -1), (-1, -1))


def _branches(skeleton: np.ndarray) -> list[tuple[list[tuple[float, float]], int | None, int | None]]:
    """A skeleton's branches between its knots: `(points (y, x) in order, knot at the start, knot at the
    end)`, a knot being a cluster of pixels where three branches or more meet (None for a free end). A
    branch reaching a knot ends on the knot's middle, so the branches there meet."""
    codes = _codes(skeleton)
    # three neighbours: on a skeleton rid of its staircase corners, only where lines meet (a meeting
    # can be three pixels touching each other, none of them with three separate neighbours)
    knot = (skeleton == 1) & (_COUNT[codes] >= 3)
    count, knots = cv2.connectedComponents(knot.astype(np.uint8), connectivity=8)
    middles: dict[int, tuple[float, float]] = {}
    if count > 1:
        ky, kx = np.nonzero(knots)
        label = knots[ky, kx]
        weight = np.bincount(label, minlength=count)
        my = np.bincount(label, weights=ky, minlength=count) / np.maximum(weight, 1)
        mx = np.bincount(label, weights=kx, minlength=count) / np.maximum(weight, 1)
        middles = {k: (float(my[k]), float(mx[k])) for k in range(1, count)}
    plain = (skeleton == 1) & ~knot
    on = {(int(y), int(x)) for y, x in np.argwhere(plain)}
    height, width = skeleton.shape

    def around(y: int, x: int) -> list[tuple[int, int]]:
        return [(y + dy, x + dx) for dy, dx in _STEPS if 0 <= y + dy < height and 0 <= x + dx < width]

    def knot_by(y: int, x: int) -> int | None:
        return next((int(knots[q]) for q in around(y, x) if knots[q]), None)

    seen: set[tuple[int, int]] = set()
    found: list[tuple[list[tuple[float, float]], int | None, int | None]] = []
    ends = sorted(p for p in on if sum(q in on for q in around(*p)) <= 1)
    for start in [*ends, *sorted(on)]:
        if start in seen:
            continue
        walk = [start]
        seen.add(start)
        while True:
            step = next((q for q in around(*walk[-1]) if q in on and q not in seen), None)
            if step is None:
                break
            walk.append(step)
            seen.add(step)
        first, last = knot_by(*walk[0]), knot_by(*walk[-1])
        line: list[tuple[float, float]] = [(float(y), float(x)) for y, x in walk]
        if first is not None:
            line.insert(0, middles[first])
        if last is not None:
            line.append(middles[last])
        found.append((line, first, last))
    return found


def _leaving(path: np.ndarray, from_start: bool, reach: float) -> np.ndarray:
    """The way a path leaves one of its ends, over its first `reach` pixels, as a unit vector."""
    ordered = path if from_start else path[::-1]
    arcs = _arcs(ordered)
    there = _at(ordered, arcs, np.array([min(reach, arcs[-1])]))[0]
    way = there - ordered[0]
    return np.asarray(way / max(float(np.hypot(*way)), 1e-9))


def _joined(branches: list[tuple[np.ndarray, int | None, int | None]], reach: float) -> list[np.ndarray]:
    """Branches made whole lines through their knots: two meeting alone at a knot, or the two of a crossing
    that go through it nearest straight on (within `THROUGH_DEG`). Knots joined by a branch shorter than
    `reach` (a crossing thinned to two forks and a bridge) are one knot, the bridge left out."""
    knots: dict[int, int] = {}

    def root(knot: int) -> int:
        while knots.get(knot, knot) != knot:
            knot = knots[knot]
        return knot

    kept = []
    for path, a, b in branches:
        if a is not None and b is not None and a != b and _arcs(path)[-1] < reach:
            knots[root(a)] = root(b)
        else:
            kept.append((path, a, b))
    lines: dict[int, list[Any]] = {
        index: [path, None if a is None else root(a), None if b is None else root(b)] for index, (path, a, b) in enumerate(kept)
    }
    meeting: dict[int, list[int]] = {}
    for index, (_, a, b) in lines.items():
        for knot in {a, b} - {None}:
            meeting.setdefault(knot, []).append(index)
    through = -math.cos(math.radians(THROUGH_DEG))
    for knot in sorted(meeting):
        while True:
            ids = [i for i in meeting[knot] if i in lines and knot in lines[i][1:]]
            if len(ids) < 2:
                break
            if len(ids) == 2:
                i, j = ids
            else:
                ways = {i: _leaving(lines[i][0], lines[i][1] == knot, reach) for i in ids}
                straight, i, j = min((float(ways[i] @ ways[j]), i, j) for k, i in enumerate(ids) for j in ids[k + 1 :])
                if straight > through:
                    break
            pi, ai, bi = lines[i]
            pj, aj, bj = lines.pop(j)
            if bi != knot:
                pi, ai, bi = pi[::-1], bi, ai
            if aj != knot:
                pj, aj, bj = pj[::-1], bj, aj
            lines[i] = [np.vstack([pi, pj]), ai, bj]
            if bj is not None:
                meeting[bj] = [i if x == j else x for x in meeting[bj]]
            meeting[knot] = [x for x in meeting[knot] if x not in (i, j)]
    return [line[0] for _, line in sorted(lines.items())]


def _wiggle(line: np.ndarray, course: float) -> float:
    """How much longer a line runs than its broad course (the line simplified to `course` pixels)."""
    broad = cv2.approxPolyDP(line.astype(np.float32).reshape(-1, 1, 2), course, False).reshape(-1, 2)
    return float(_arcs(line)[-1] / max(_arcs(broad.astype(np.float64))[-1], 1e-9))


def tracks(frame: Frame, *, box: Sequence[float] | None = None, region: Sequence[Point] | None = None) -> dict[str, Any]:
    """Seen from above, the centre lines of tracks lighter than the ground round them, in a box or a
    region when one is given: `{suggestions: [line]}`, longest first, or why not.

    A white top-hat keeps what is lighter than its surroundings and narrower than `TRACK_WIDTH`; Otsu's
    threshold (no lower than `TRACK_CONTRAST`) keeps the clearly lighter; the long and thin pieces are
    thinned to their centre lines, whiskers trimmed, branches joined through crossings, and a line that
    zigzags through a texture (`WIGGLE_MAX`) left out.
    """

    def base() -> np.ndarray:
        scale = min(1.0, TRACKS_PX / frame.long_side)
        size = (max(1, round(frame.width * scale)), max(1, round(frame.height * scale)))
        small = cv2.resize(frame.gray, size, interpolation=cv2.INTER_AREA) if scale < 1 else frame.gray
        return cv2.GaussianBlur(small, (3, 3), 0)

    small = frame.memo("tracks", base)
    height, width = small.shape
    long_side = max(width, height)
    side = max(9, int(round(TRACK_WIDTH * long_side)) | 1)
    tophat = cv2.morphologyEx(small, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (side, side)))
    polygon = _polygon_of(frame, box, region)
    area = None
    if polygon is not None:
        area = _area_mask(width, height, (polygon + 0.5) * (width / frame.width, height / frame.height) - 0.5)
    values = tophat[area > 0] if area is not None else tophat.ravel()
    if values.size < 2:
        return _nothing("No light track stands out here.", suggestions=[])
    otsu, _ = cv2.threshold(np.ascontiguousarray(values).reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask: np.ndarray = np.where(tophat >= max(float(otsu), TRACK_CONTRAST), 255, 0).astype(np.uint8)
    if area is not None:
        mask &= area
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    # a piece whose box is shorter than the shortest track holds none
    reach = np.hypot(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) >= TRACK_MIN * long_side
    reach[0] = False
    if not reach.any():
        return _nothing("No light track stands out here.", suggestions=[])
    mask = np.where(reach[labels], 255, 0).astype(np.uint8)
    skeleton = _skeleton(mask)
    # long and thin pieces only: a roof or a bright yard is about as wide as it is long
    length = np.bincount(labels[skeleton > 0].astype(np.intp), minlength=count).astype(np.float64)
    pieces = stats[:, cv2.CC_STAT_AREA].astype(np.float64)
    keep = (length >= TRACK_MIN * long_side) & (length * length >= TRACK_ELONGATION * np.maximum(pieces, 1))
    keep[0] = False
    skeleton = (skeleton & keep[labels]).astype(np.uint8)
    spur = SPUR * long_side
    branches = [
        (np.array(pixels, np.float64)[:, ::-1], start, end)
        for pixels, start, end in _branches(skeleton)
        if len(pixels) >= 2 and not ((start is None or end is None) and _arcs(np.array(pixels, np.float64))[-1] < spur)
    ]
    lines = [_tidy_line(line) for line in _joined(branches, spur)]
    lines = [
        line for line in lines
        if len(line) >= 2 and _arcs(line)[-1] >= TRACK_MIN * long_side and _wiggle(line, COURSE * long_side) <= WIGGLE_MAX
    ]
    lines.sort(key=lambda line: -_arcs(line)[-1])
    if not lines:
        return _nothing("No light track stands out here.", suggestions=[])
    return {
        "shape": None,
        "suggestions": [{"kind": "line", "points": _uv(line, width, height)} for line in lines[:TRACKS_MAX]],
    }
