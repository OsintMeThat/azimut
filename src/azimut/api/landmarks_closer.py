"""Look closer: the ground each clue should stand on from the best places, for the analyst's eye on the
imagery (`engine/landmarks/closer`), and a frame seen from above matched against the imagery.

`/landmarks/closer` is asked when the sheet opens, with the clues as the score takes them (the same
models, bounded the same way) and the places to look from: no map is read and nothing reaches the
network, the sheet asks the app's own tiles itself.

`/landmarks/above/verify` is a press on one card: the frame (a case's picture, or a video's moment) is
matched against the free imagery round the place it was found at, its tiles asked through the app's own
tile path (`api/satellite.serve_tile`: the disk cache, the overzoom over gaps), one match at a time.
"""

from __future__ import annotations

import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Any

import cv2
import numpy as np
from fastapi import APIRouter, HTTPException
from PIL import Image, ImageOps
from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from ..engine import inspect as inspect_engine
from ..engine import media as media_engine
from ..engine import terrain, tiles
from ..engine.landmarks import closer
from ..workspace import CaseError
from .cases import get_case
from .landmarks import _SCORING, CLUES_MAX, Clues, switched_on
from .satellite import serve_tile

router = APIRouter(prefix="/api", tags=["landmarks"])

ClueId = Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")]


def _once(value: list[str]) -> list[str]:
    return list(dict.fromkeys(value))


#: Clue ids, each once.
ClueIds = Annotated[list[ClueId], AfterValidator(_once), Field(max_length=CLUES_MAX)]


class CloserSpotIn(BaseModel):
    """A place to look from: where the camera stands, the way it faced (none for any), and the clues to
    look for there (none for the look's own)."""

    lat: float = Field(ge=-terrain.MAX_LAT, le=terrain.MAX_LAT, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    heading: float | None = Field(default=None, ge=-360, le=720, allow_inf_nan=False)
    ids: ClueIds | None = None


class CloserIn(BaseModel):
    """The clues, the places, best first, and the clues to look for at every place (none for each
    clue said seen)."""

    clues: Clues = Field(min_length=1, max_length=CLUES_MAX)
    spots: list[CloserSpotIn] = Field(min_length=1, max_length=closer.SPOTS_MAX)
    ids: ClueIds | None = None

    @model_validator(mode="after")
    def _known(self) -> CloserIn:
        known = {clue.id for clue in self.clues}
        asked = [*(self.ids or []), *(i for spot in self.spots for i in (spot.ids or []))]
        if any(i not in known for i in asked):
            raise ValueError("a clue asked for is not among the clues")
        return self


@router.post("/landmarks/closer")
def look_closer(body: CloserIn) -> dict[str, Any]:
    """Where each clue should stand from each place: `{cards, left_out, more}`
    (`engine/landmarks/closer.cards`)."""
    spots = [
        closer.Spot(spot.lat, spot.lon, spot.heading, None if spot.ids is None else tuple(spot.ids))
        for spot in body.spots
    ]
    return closer.cards([clue.to_clue() for clue in switched_on(body.clues)], spots, body.ids)


# -- a frame seen from above, matched against the imagery ----------------------------------------

#: A traced share stays on the frame, a hair past its edges at most (api/landmarks_above.py).
UV_SPAN = (-0.05, 1.05)
#: The largest entry a pose's matrix may hold: metres a share of the frame, or its perspective terms.
GROUND_MAX = 1e7
#: Tiles asked at once.
TILES_AT_ONCE = 4
#: The most pixels a photo is decoded at once its JPEG draft is taken (trace's own cap).
FRAME_PIXELS_MAX = 50_000_000


class PoseIn(BaseModel):
    """A place found from above, as the search gave it: its pattern's centre, the `ground` matrix from
    the frame's shares to metres east and north of it, and the laid frame's corners in shares."""

    lat: float = Field(ge=-terrain.MAX_LAT, le=terrain.MAX_LAT, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)
    ground: list[list[float]] = Field(min_length=3, max_length=3)
    frame_uv: list[tuple[float, float]] = Field(min_length=4, max_length=4)

    @field_validator("ground")
    @classmethod
    def _matrix(cls, rows: list[list[float]]) -> list[list[float]]:
        if any(len(row) != 3 for row in rows):
            raise ValueError("the ground matrix is 3 by 3")
        if not all(np.isfinite(v) and abs(v) <= GROUND_MAX for row in rows for v in row):
            raise ValueError("the ground matrix holds finite numbers only")
        return rows

    @field_validator("frame_uv")
    @classmethod
    def _on_frame(cls, corners: list[tuple[float, float]]) -> list[tuple[float, float]]:
        low, high = UV_SPAN
        if not all(low <= u <= high and low <= v <= high for u, v in corners):  # NaN fails both
            raise ValueError("a frame corner stays on the frame")
        return corners

    def to_pose(self) -> closer.Pose:
        return closer.Pose(self.lat, self.lon, np.array(self.ground, dtype=np.float64),
                           np.array(self.frame_uv, dtype=np.float64))


class VerifyIn(BaseModel):
    """A frame matched against the imagery: the case, its picture (a video at `time` seconds), the pose."""

    case: str = Field(min_length=1, max_length=200)
    picture: str = Field(min_length=1, max_length=1000)
    time: float | None = Field(default=None, ge=0, le=1e7, allow_inf_nan=False)
    spot: PoseIn


def _photo(file: Path) -> Image.Image:
    """A photo grey and upright as the browser shows it (its EXIF turn applied), decoded no larger than
    needed: a JPEG straight at a half, a quarter or an eighth (its draft). Too many pixels are refused."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(file) as opened:
            width, height = opened.size
            side = closer.FRAME_SIDE_MAX
            if max(width, height) > side:
                scale = side / max(width, height)
                opened.draft("L", (max(1, int(width * scale)), max(1, int(height * scale))))
            if opened.size[0] * opened.size[1] > FRAME_PIXELS_MAX:
                raise HTTPException(status_code=422, detail="The picture is too large to match.")
            return ImageOps.exif_transpose(opened).convert("L")


def _frame(case_id: str, picture: str, time: float | None) -> np.ndarray:
    """The picture as grey pixels, turned as it shows (its EXIF orientation) and `FRAME_SIDE_MAX` at most."""
    case = get_case(case_id)
    try:
        file = case.resolve_inside(picture)
    except CaseError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not file.is_file():
        raise HTTPException(status_code=404, detail="No such picture in the case.")
    kind = media_engine.media_kind(file.name)
    try:
        if kind == "video":
            if time is None:
                raise HTTPException(status_code=422, detail="A video's moment is needed to match it.")
            image = inspect_engine.extract_frame(file, time)
        elif kind == "image":
            image = _photo(file)
        else:
            raise HTTPException(status_code=422, detail="Only a picture or a video can be matched.")
        grey = image.convert("L")
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise HTTPException(status_code=422, detail="The picture is too large to match.") from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="The picture could not be read.") from exc
    grey.thumbnail((closer.FRAME_SIDE_MAX, closer.FRAME_SIDE_MAX))
    return np.asarray(grey, dtype=np.uint8)


def _tile(provider: tiles.Provider, z: int, x: int, y: int) -> np.ndarray | None:
    """One tile, grey, as the map's proxy serves it, or None where there is none: a gap is filled by its
    parent magnified, as the map shows it to the analyst matching by eye."""
    try:
        answer = serve_tile(provider, z, x, y, climb=True)
    except HTTPException:
        return None
    if answer.status_code != 200 or not answer.body:
        return None
    pixels = cv2.imdecode(np.frombuffer(bytes(answer.body), np.uint8), cv2.IMREAD_GRAYSCALE)
    if pixels is None:
        return None
    if pixels.shape != (tiles.TILE_SIZE, tiles.TILE_SIZE):
        pixels = cv2.resize(pixels, (tiles.TILE_SIZE, tiles.TILE_SIZE), interpolation=cv2.INTER_AREA)
    return pixels


def _imagery(win: closer.Window) -> np.ndarray:
    """The window's tiles stitched, grey; 502 when none could be read."""
    provider = tiles.get_provider(closer.MATCH_PROVIDER)
    asked = win.tiles()
    with ThreadPoolExecutor(max_workers=TILES_AT_ONCE) as pool:
        got = list(pool.map(lambda xy: _tile(provider, win.zoom, *xy), asked))
    if not any(tile is not None for tile in got):
        raise HTTPException(status_code=502, detail="The imagery could not be read here.")
    out = np.full((win.height, win.width), 40, np.uint8)
    size = tiles.TILE_SIZE
    for index, tile in enumerate(got):
        if tile is not None:
            r, c = divmod(index, win.cols)
            out[r * size:(r + 1) * size, c * size:(c + 1) * size] = tile
    return out


@router.post("/landmarks/above/verify")
def verify_above(body: VerifyIn) -> dict[str, Any]:
    """Whether a frame found from above fits the imagery where it was found, and the pose it fits best:
    `{fits, inliers, matches, share, moved_m, ground, frame, zoom, provider}`
    (`engine/landmarks/closer.matched`). Reaches the network for the tiles the disk cache lacks."""
    pose = body.spot.to_pose()
    try:
        win = closer.window(pose)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    frame = _frame(body.case, body.picture, body.time)
    imagery = _imagery(win)
    with _SCORING:
        try:
            return closer.matched(frame, imagery, pose, win)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
