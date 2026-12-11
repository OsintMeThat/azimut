"""Find everything a frame seen from above shows: its roads and tracks, water, buildings, trees and fields,
read by the app and handed back as the traces the search from above takes (Landmarks › Above, Find
everything). The analyst keeps, fixes or deletes each one; nothing found is searched until it is offered.

**Two readers**, the better one when it is on this machine:

- **The model** (`framemodel`): IGN's FLAIR land-cover network, a U-Net trained on French aerial photos at
  0.2 m a pixel, reads every pixel as one of 15 covers, run on this machine through OpenCV (`cv2.dnn`). It
  is downloaded once on the analyst's press. It finds buildings, paved and unpaved surfaces, water, trees
  and crops. Its covers map to the search's kinds (`COVERS`).
- **Colour** (no download): trees from dark and textured ground, paved roads from smooth grey bands. It
  finds no buildings, no water and no tracks (light lines over open ground read by colour are wrong more
  often than right; Suggest tracks offers them one by one), and says so.

A video's frame is also read beside its moments a little before and after (`overlay`): what stays put on
the screen while the ground moves (a logo, a caption, a sight) is left out, with what was found on it.

**What a cover becomes.** Each kind's pixels are cleaned (an opening, a closing) and read at `WORK_PX`:

- roads (`paved`, `track`) and a narrow water course are **lines**: the long and thin pieces thinned to
  their centre lines (`trace._skeleton`), joined through crossings, whiskers and zigzags left out, with
  their width from the distance to their edges. A track is what stays of unpaved ground once its wide
  parts are opened away (`TRACK_WIDE`): a bare field is not a track, its path across is.
- buildings, trees, fields and open water are **outlines**: each piece's outer edge, simplified; a building
  as square as a rectangle is handed back as that rectangle.

Each kind keeps its longest or largest first, `CAPS` of it, `FOUND_MAX` in all: the search takes 60
elements, and the analyst's own traces need room. Everything is in shares of the frame (u, v), as traced.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from . import trace

#: The longer side the covers are read at, pixels.
WORK_PX = 960
#: The most elements handed back, and per kind (what each is called on the card: `what`).
FOUND_MAX = 40
CAPS = {"paved": 8, "track": 10, "water": 4, "building": 20, "trees": 10, "field": 6}
#: The kind the search from above takes for each thing found, and its form.
KIND = {"paved": "road", "track": "road", "water": "water", "building": "buildings", "trees": "trees", "field": "field"}
#: The shortest line kept, a share of the longer side, and how many times longer than wide it is at least.
LINE_MIN = 0.08
LINE_ELONGATION = 4.0
#: A line straying more than this from its broad course zigzags through a texture.
LINE_WIGGLE_MAX = 1.25
#: Unpaved ground wider than this, a share of the longer side, is open ground rather than a track.
TRACK_WIDE = 0.045
#: Water narrower than this, a share of the longer side, is a stream (a line); wider, a pond (an outline).
STREAM_WIDE = 0.03
#: The smallest outline kept, a share of the frame's area, per kind.
AREA_MIN = {"building": 0.0006, "trees": 0.004, "field": 0.01, "water": 0.002}
#: How far an outline's corners may sit off its edge, a share of the longer side.
OUTLINE_SIMPLIFY = 0.004
#: The narrowest neck an outline keeps, a share of the longer side: woods joined by a hedge are two.
OPEN = {"building": 0.004, "trees": 0.015, "field": 0.01, "water": 0.004}
#: A building filling this much of its turned box is handed back as that box.
SQUARE_FILL = 0.82

# -- colour
#: Texture (grey levels' spread over `TEXTURE_PX`) above which dark ground is trees, below which a band is smooth.
TEXTURE_PX = 7
TREES_TEXTURE = 5.0
SMOOTH_TEXTURE = 3.2
#: How far a paved road's colour may stray from grey, Lab units.
PAVED_CHROMA = 6.0
# -- what stays on the screen
#: Grey levels a pixel may change by between a video's moments and still be the screen's, not the ground's.
#: A moment with more of the frame unchanged than `OVERLAY_SHARE_MAX` is one the camera hovered through, one
#: with less than `OVERLAY_SHARE_MIN` another shot (or a screen with nothing on it): neither tells.
OVERLAY_DIFF = 3
OVERLAY_SHARE_MIN = 0.02
OVERLAY_SHARE_MAX = 0.4
#: The narrowest patch of the screen, pixels of the working copy, and the smallest, a share of the frame.
OVERLAY_SOLID_PX = 5
OVERLAY_MIN = 0.0005
#: A thing found lying this much on the screen is the screen's, and left out.
ON_SCREEN = 0.25


@dataclass
class Covers:
    """What each pixel of a frame's working copy is, as one boolean mask per kind, and who read it."""

    masks: dict[str, np.ndarray]
    by: str
    says: list[str]

    @property
    def size(self) -> tuple[int, int]:
        height, width = next(iter(self.masks.values())).shape
        return width, height


def work_copy(frame: trace.Frame) -> np.ndarray:
    """The frame at `WORK_PX` on its longer side at most, RGB."""
    scale = min(1.0, WORK_PX / frame.long_side)
    if scale >= 1:
        return frame.rgb
    size = (max(1, round(frame.width * scale)), max(1, round(frame.height * scale)))
    return np.asarray(cv2.resize(frame.rgb, size, interpolation=cv2.INTER_AREA))


# -- the colour reader ---------------------------------------------------------------------------------


def _disc(diameter: float) -> np.ndarray:
    size = max(3, int(round(diameter)) | 1)
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))


def covers_by_colour(rgb: np.ndarray) -> Covers:
    """Trees and paved roads read from colour and texture alone.

    Trees are darker than the frame's ground (Otsu's threshold on a blurred lightness) and textured
    (crowns and their shadows); the halo a dark edge leaves in the texture is opened away. A paved road is
    smooth, near grey and lighter than the trees.
    """
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    light = lab[..., 0] * (100 / 255)
    a, b = lab[..., 1] - 128, lab[..., 2] - 128
    mean = cv2.blur(light, (TEXTURE_PX, TEXTURE_PX))
    texture = np.sqrt(np.maximum(cv2.blur(light * light, (TEXTURE_PX, TEXTURE_PX)) - mean * mean, 0))
    texture = cv2.GaussianBlur(texture, (0, 0), 2)
    blurred = cv2.GaussianBlur(light, (0, 0), 3)
    otsu, _ = cv2.threshold(np.clip(blurred * 2.55, 0, 255).astype(np.uint8), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    dark = blurred < otsu / 2.55
    long_side = max(rgb.shape[:2])
    trees = (dark & (texture > TREES_TEXTURE)).astype(np.uint8)
    trees = cv2.morphologyEx(trees, cv2.MORPH_OPEN, _disc(0.008 * long_side))
    trees = cv2.morphologyEx(trees, cv2.MORPH_CLOSE, _disc(0.012 * long_side)) > 0
    ground_b = float(np.median(b[~trees])) if (~trees).any() else 0.0
    chroma = np.hypot(a, b - min(ground_b, 0.0))
    paved = ~trees & ~dark & (texture < SMOOTH_TEXTURE) & (chroma < PAVED_CHROMA)
    paved = cv2.morphologyEx(paved.astype(np.uint8), cv2.MORPH_OPEN, _disc(0.006 * long_side)) > 0
    masks = {"paved": paved, "trees": trees}
    return Covers(masks, "colour", ["By colour only: the frame reader also finds buildings, tracks and water."])


# -- the model's covers ----------------------------------------------------------------------------------

#: FLAIR's covers (0-based, as its 19 outputs run) and the kind each is read as; the rest is left out:
#: herbaceous (grass is everywhere), snow, swimming pools, greenhouses, and its four switched-off covers.
COVERS = {
    0: "building",
    1: "track",  # pervious surface: earth, gravel
    2: "paved",  # impervious surface: asphalt, concrete
    3: "track",  # bare soil
    4: "water",
    5: "trees",  # coniferous
    6: "trees",  # deciduous
    7: "trees",  # brushwood
    8: "field",  # vineyard
    10: "field",  # agricultural land
    11: "field",  # plowed land
}


def covers_from_classes(classes: np.ndarray) -> Covers:
    """A model's class map (one FLAIR cover per pixel) as the kinds' masks."""
    masks: dict[str, np.ndarray] = {}
    for index, kind in COVERS.items():
        hit = classes == index
        masks[kind] = masks[kind] | hit if kind in masks else hit
    return Covers(masks, "model", [])


# -- what the covers become ------------------------------------------------------------------------------

Found = dict[str, Any]


def _uv(xy: np.ndarray, width: int, height: int) -> list[list[float]]:
    return trace._uv(xy, width, height)


def _lines(mask: np.ndarray, *, wide: float | None = None) -> list[tuple[np.ndarray, float]]:
    """A mask's long and thin pieces as centre lines `(points px, width px)`, longest first. With `wide`
    (pixels), what is wider than that is opened away first: the paths across open ground are kept."""
    height, width = mask.shape
    long_side = max(width, height)
    piece: np.ndarray = mask.astype(np.uint8)
    piece = cv2.morphologyEx(piece, cv2.MORPH_CLOSE, _disc(0.006 * long_side))
    piece = cv2.morphologyEx(piece, cv2.MORPH_OPEN, _disc(0.004 * long_side))
    if wide is not None:
        broad = cv2.morphologyEx(piece, cv2.MORPH_OPEN, _disc(wide))
        piece = piece & (cv2.dilate(broad, _disc(5)) == 0).astype(np.uint8)
        piece = cv2.morphologyEx(piece, cv2.MORPH_OPEN, _disc(0.004 * long_side))
    shortest = LINE_MIN * long_side
    count, labels, stats, _ = cv2.connectedComponentsWithStats(piece, connectivity=8)
    reach = np.hypot(stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]) >= shortest
    reach[0] = False
    if not reach.any():
        return []
    piece = np.where(reach[labels], 1, 0).astype(np.uint8)
    distance = cv2.distanceTransform(piece, cv2.DIST_L2, 3)
    skeleton = trace._skeleton(piece * 255)
    spur = trace.SPUR * long_side
    branches = [
        (np.array(pixels, np.float64)[:, ::-1], start, end)
        for pixels, start, end in trace._branches(skeleton)
        if len(pixels) >= 2 and not ((start is None or end is None) and trace._arcs(np.array(pixels, np.float64))[-1] < spur)
    ]
    found: list[tuple[np.ndarray, float]] = []
    for line in trace._joined(branches, spur):
        line = trace._tidy_line(line)
        length = float(trace._arcs(line)[-1]) if len(line) >= 2 else 0.0
        if length < shortest:
            continue
        ix = np.clip(np.round(line[:, 0]).astype(int), 0, width - 1)
        iy = np.clip(np.round(line[:, 1]).astype(int), 0, height - 1)
        across = 2.0 * float(np.median(distance[iy, ix]))
        if length < LINE_ELONGATION * across or trace._wiggle(line, trace.COURSE * long_side) > LINE_WIGGLE_MAX:
            continue
        found.append((line, across))
    found.sort(key=lambda item: -float(trace._arcs(item[0])[-1]))
    return found


def _outlines(mask: np.ndarray, kind: str) -> list[np.ndarray]:
    """A mask's pieces as outlines (pixels), largest first; a building square enough as its turned box."""
    height, width = mask.shape
    long_side = max(width, height)
    piece: np.ndarray = mask.astype(np.uint8) * 255
    piece = cv2.morphologyEx(piece, cv2.MORPH_OPEN, _disc(OPEN[kind] * long_side))
    piece = cv2.morphologyEx(piece, cv2.MORPH_CLOSE, _disc(0.008 * long_side))
    # a smooth edge: the mask blurred and cut at its middle, so an outline follows it without a staircase
    piece = np.where(cv2.GaussianBlur(piece, (0, 0), max(1.0, 0.003 * long_side)) >= 128, 255, 0).astype(np.uint8)
    contours, _ = cv2.findContours(piece, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    smallest = AREA_MIN[kind] * width * height
    rings: list[tuple[float, np.ndarray]] = []
    for contour in contours:
        area = float(cv2.contourArea(contour))
        if area < smallest:
            continue
        ring: np.ndarray | None
        if kind == "building":
            box = cv2.minAreaRect(contour)
            fill = area / max(box[1][0] * box[1][1], 1e-9)
            if fill >= SQUARE_FILL:
                ring = cv2.boxPoints(box).astype(np.float64)
            else:
                ring = _simplified(contour, long_side)
        else:
            ring = _simplified(contour, long_side)
        if ring is not None:
            rings.append((area, ring))
    rings.sort(key=lambda item: -item[0])
    return [ring for _, ring in rings]


def _simplified(contour: np.ndarray, long_side: int) -> np.ndarray | None:
    epsilon = max(1.5, OUTLINE_SIMPLIFY * long_side)
    ring = cv2.approxPolyDP(contour, epsilon, True)
    while len(ring) > trace.OUTLINE_MAX:
        epsilon *= 1.5
        ring = cv2.approxPolyDP(contour, epsilon, True)
    return ring.reshape(-1, 2).astype(np.float64) if len(ring) >= 3 else None


def elements_of(covers: Covers) -> list[Found]:
    """The covers as things found: `{what, kind, shape: {kind, points}, width?}`, roads first, then
    buildings, water, trees and fields, each kind's longest or largest first, `CAPS` and `FOUND_MAX` held."""
    width, height = covers.size
    long_side = max(width, height)
    masks = covers.masks
    found: dict[str, list[Found]] = {what: [] for what in CAPS}

    def line(what: str, xy: np.ndarray, across: float) -> Found:
        out: Found = {"what": what, "kind": KIND[what], "shape": {"kind": "line", "points": _uv(xy, width, height)}}
        share = across / width
        if what == "paved" and 0 < share <= 0.5:
            out["width"] = round(share, 4)
        return out

    def outline(what: str, ring: np.ndarray) -> Found:
        return {"what": what, "kind": KIND[what], "shape": {"kind": "polygon", "points": _uv(ring, width, height)}}

    paved = masks.get("paved")
    if paved is not None and paved.any():
        found["paved"] = [line("paved", xy, across) for xy, across in _lines(paved)]
    track = masks.get("track")
    if track is not None and track.any():
        # a track beside a paved road is its verge
        if paved is not None:
            track = track & (cv2.dilate(paved.astype(np.uint8), _disc(0.02 * long_side)) == 0)
        found["track"] = [line("track", xy, across) for xy, across in _lines(track, wide=TRACK_WIDE * long_side)]
    water = masks.get("water")
    if water is not None and water.any():
        streams = _lines(water)
        thin = [(xy, across) for xy, across in streams if across < STREAM_WIDE * long_side]
        found["water"] = [line("water", xy, across) for xy, across in thin]
        if not thin:
            found["water"] = [outline("water", ring) for ring in _outlines(water, "water")]
    for what in ("building", "trees", "field"):
        mask = masks.get(what)
        if mask is not None and mask.any():
            found[what] = [outline(what, ring) for ring in _outlines(mask, what)]
    out: list[Found] = []
    for what in ("paved", "track", "building", "water", "trees", "field"):
        out.extend(found[what][: CAPS[what]])
    return out[:FOUND_MAX]


# -- what stays put while the ground moves: a video's logo, captions and sight ------------------------------


def overlay(frame: trace.Frame, others: list[trace.Frame]) -> np.ndarray | None:
    """The pixels of a video's frame that stay the same in its other moments while the ground moves under
    the camera (a logo, a caption, a sight), at the working copy's size; None when no moment tells (none
    given, or each one hovered or of another shot).

    Kept strict, since what it holds is left out: a pixel the same to `OVERLAY_DIFF` grey levels in every
    moment that tells, in a solid patch (`OVERLAY_SOLID_PX` across) with edges in it (a plain stretch of
    asphalt looks the same a moment later wherever the camera is), the patch `OVERLAY_MIN` of the frame
    at least, what its outline closes round taken with it."""
    if not others:
        return None
    rgb = work_copy(frame)
    height, width = rgb.shape[:2]
    grey = cv2.GaussianBlur(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (5, 5), 0).astype(np.int16)
    still = np.ones((height, width), bool)
    told = False
    for other in others:
        theirs = cv2.cvtColor(work_copy(other), cv2.COLOR_RGB2GRAY)
        if theirs.shape != (height, width):
            theirs = cv2.resize(theirs, (width, height), interpolation=cv2.INTER_AREA)
        theirs = cv2.GaussianBlur(theirs, (5, 5), 0).astype(np.int16)
        same = np.abs(grey - theirs) <= OVERLAY_DIFF
        # a moment where the camera hovered tells nothing, nor one of another shot (nothing the same)
        if OVERLAY_SHARE_MIN <= same.mean() <= OVERLAY_SHARE_MAX:
            still &= same
            told = True
    if not told:
        return None
    square = np.ones((OVERLAY_SOLID_PX, OVERLAY_SOLID_PX), np.uint8)
    solid = cv2.dilate(cv2.erode(still.astype(np.uint8), square), square)
    edges = cv2.dilate(cv2.Canny(grey.astype(np.uint8), 40, 120), _disc(0.006 * max(width, height))) > 0
    patches = (solid > 0) & edges
    count, labels, stats, _ = cv2.connectedComponentsWithStats(patches.astype(np.uint8), connectivity=8)
    keep = stats[:, cv2.CC_STAT_AREA] >= OVERLAY_MIN * width * height
    keep[0] = False
    mask = keep[labels].astype(np.uint8)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(mask, contours, -1, 1, cv2.FILLED)
    return mask > 0


def _on(one: Found, mask: np.ndarray) -> float:
    """How much of a thing found lies on a mask: an outline's pixels, a line's points along it."""
    height, width = mask.shape
    xy = np.asarray(one["shape"]["points"], np.float64) * (width, height)
    if one["shape"]["kind"] == "polygon":
        inside: np.ndarray = np.zeros((height, width), np.uint8)
        cv2.fillPoly(inside, [np.round(xy).astype(np.int32)], 1)
        area = int(inside.sum())
        return float((inside & mask).sum()) / area if area else 0.0
    samples = trace._at(xy, trace._arcs(xy), np.linspace(0.0, trace._arcs(xy)[-1], 50))
    ix = np.clip(np.round(samples[:, 0]).astype(int), 0, width - 1)
    iy = np.clip(np.round(samples[:, 1]).astype(int), 0, height - 1)
    return float(mask[iy, ix].mean())


# -- the whole reading ------------------------------------------------------------------------------------


def read(
    frame: trace.Frame,
    *,
    classify: Callable[[np.ndarray], np.ndarray] | None = None,
    others: list[trace.Frame] | None = None,
) -> dict[str, Any]:
    """Everything a frame shows, as things found: `{found, by, counts, says?}`. `classify` (the model, as
    `framemodel.classify`) reads the working copy pixel by pixel; without it the colour reader does. A
    video's `others` (frames a moment before and after) tell what stays put on the screen, which is left
    out."""
    rgb = work_copy(frame)
    covers = covers_from_classes(classify(rgb)) if classify is not None else covers_by_colour(rgb)
    found = elements_of(covers)
    screen = overlay(frame, others or [])
    if screen is not None:
        near = cv2.dilate(screen.astype(np.uint8), _disc(0.012 * max(screen.shape)))
        found = [one for one in found if _on(one, near) < ON_SCREEN]
    counts = {what: sum(1 for one in found if one["what"] == what) for what in CAPS}
    answer: dict[str, Any] = {"found": found, "by": covers.by, "counts": counts}
    says = list(covers.says)
    if not found:
        says.insert(0, "Nothing clear enough to trace was found.")
    if says:
        answer["says"] = " ".join(says)
    return answer


def scale_for(across_m: float | None, width: int, long_side: int) -> float:
    """How much to resize a working copy `width` pixels wide for the model, which reads 0.2 m a pixel: by
    what the frame measures across on the ground when it is known, else as a drone's frame usually is
    (`MODEL_DEFAULT_PX` on its longer side)."""
    from .framemodel import MODEL_DEFAULT_PX, MODEL_MPP

    if across_m is not None and math.isfinite(across_m) and across_m > 0 and width > 0:
        return float(np.clip(across_m / width / MODEL_MPP, 0.25, 4.0))
    return float(min(4.0, MODEL_DEFAULT_PX / max(long_side, 1)))
