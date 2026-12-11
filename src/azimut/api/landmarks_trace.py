"""Tracing assist: a case picture's own edges, regions and lines, read on the analyst's stroke
(`engine/landmarks/trace`), and everything a frame seen from above shows, found at once
(`engine/landmarks/frameread`, op `find`).

One route, one op a request: the drawing tools ask it when the magnet is on, and keep or drop what it
answers. Everything a request carries is bounded here: the picture is a file inside the case, a video's
moment lies within it, a stroke is `STROKE_MAX` points at most, every coordinate a finite share of the
frame. Nothing reaches the network and nothing is written: the frame is read, worked on in memory and
kept decoded in a small LRU for the next stroke.

The frame reader (`engine/landmarks/framemodel`), the model `find` reads with when it is on this machine,
is downloaded on the analyst's press (`POST /api/landmarks/reader`) from Hugging Face, and only then.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated, Any, Literal

import cv2
from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, BaseModel, Field, model_validator

from ..engine import media as media_engine
from ..engine.landmarks import framemodel, frameread, trace
from ..workspace import CaseError
from .cases import get_case

router = APIRouter(prefix="/api", tags=["landmarks"])
logger = logging.getLogger(__name__)

#: What a reading by colour says when the frame reader is on this machine and failed on the frame.
READER_FAILED = "The frame reader failed on this frame, so it was read by colour."

#: The latest moment a video may be asked at, seconds: a week of footage, past any real file.
TIME_MAX = 7 * 24 * 3600.0
#: How far past a video's end its last frame may be asked, seconds: players round its length.
TIME_SLACK = 0.5

Share = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
UV = tuple[Share, Share]
Op = Literal["snap", "wand", "cut", "horizon", "tracks", "find"]

#: What each op reads of a request, past the picture: anything else sent is refused, not ignored.
READS: dict[str, frozenset[str]] = {
    "snap": frozenset({"stroke"}),
    "wand": frozenset({"point", "tolerance"}),
    "cut": frozenset({"box", "stroke"}),
    "horizon": frozenset({"box", "region"}),
    "tracks": frozenset({"box", "region"}),
    "find": frozenset({"across_m"}),
}
OPTIONAL = ("stroke", "point", "box", "region", "tolerance", "across_m")
#: How far before and after a video's moment `find` looks to tell the screen's logo and captions from the
#: ground, seconds.
SCREEN_AROUND_S = (1.5, 3.0)


def _box(value: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    u0, v0, u1, v1 = value
    return (min(u0, u1), min(v0, v1), max(u0, u1), max(v0, v1))


#: A box as two opposite corners `[u0, v0, u1, v1]`, either way round.
Box = Annotated[tuple[Share, Share, Share, Share], AfterValidator(_box)]


class TraceIn(BaseModel):
    """One op on a case picture, or on a case video's frame at `time` seconds."""

    case: str = Field(min_length=1, max_length=200)
    picture: str = Field(min_length=1, max_length=1000)
    time: float | None = Field(default=None, ge=0, le=TIME_MAX, allow_inf_nan=False)
    op: Op
    stroke: list[UV] | None = Field(default=None, min_length=2, max_length=trace.STROKE_MAX)
    point: UV | None = None
    box: Box | None = None
    region: list[UV] | None = Field(default=None, min_length=3, max_length=trace.STROKE_MAX)
    tolerance: float | None = Field(default=None, ge=trace.TOLERANCE[0], le=trace.TOLERANCE[1], allow_inf_nan=False)
    #: What the frame measures across on the ground, metres, when the analyst said it (its scale, or the
    #: drone's height and lens): the frame reader reads best at the scale it learnt.
    across_m: float | None = Field(default=None, gt=0, le=100_000, allow_inf_nan=False)

    @model_validator(mode="after")
    def _asks(self) -> TraceIn:
        sent = {name for name in OPTIONAL if getattr(self, name) is not None}
        extra = sent - READS[self.op]
        if extra:
            raise ValueError(f"{self.op} reads no {', '.join(sorted(extra))}")
        if self.op == "snap" and self.stroke is None:
            raise ValueError("snap needs the stroke to lay on an edge")
        if self.op == "wand" and self.point is None:
            raise ValueError("the wand needs the point clicked")
        if self.op == "cut":
            if (self.box is None) == (self.stroke is None):
                raise ValueError("cut needs a box or a loop drawn round the thing, one of them")
            if self.stroke is not None and len(self.stroke) < 3:
                raise ValueError("a loop round the thing needs three points at least")
        if self.box is not None and self.region is not None:
            raise ValueError("send a box or a region, not both")
        return self


@router.post("/landmarks/trace")
def trace_picture(body: TraceIn) -> dict[str, Any]:
    """One tracing op on a case picture: `{shape: {kind: line | polygon, points} | null, suggestions?,
    says?}` in shares of the frame (`engine/landmarks/trace.run`), the horizon adding `horizon` and
    `vanishing`. An op that finds nothing answers a null shape and says why."""
    owner = get_case(body.case)
    try:
        file = owner.resolve_inside(body.picture)
    except CaseError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not file.is_file():
        raise HTTPException(status_code=404, detail="no such file in the case")
    kind = media_engine.media_kind(file.name)
    time: float | None = None
    duration: float | None = None
    if kind == "image":
        if body.time is not None:
            raise HTTPException(status_code=422, detail="a photo has no moment: send no time")
    elif kind == "video":
        time = body.time or 0.0
        duration = trace.video_duration(file)
        if duration is not None and time > duration + TIME_SLACK:
            raise HTTPException(status_code=422, detail=f"the video ends at {duration:.2f} s")
    else:
        raise HTTPException(status_code=422, detail="only a photo or a video's frame can be traced")
    try:
        frame = trace.frame_of(file, time)
    except (trace.PictureError, RuntimeError) as exc:
        # its own words: too small, past the pixels the app decodes, or ffmpeg's failure on the video
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (OSError, ValueError, cv2.error) as exc:
        raise HTTPException(status_code=422, detail="the picture could not be read") from exc
    if body.op == "find":
        others = _around(file, time, duration) if time is not None else []
        return find(frame, others, body.across_m)
    return trace.run(
        frame, body.op, stroke=body.stroke, point=body.point, box=body.box, region=body.region, tolerance=body.tolerance
    )


def _around(file: Path, time: float, duration: float | None) -> list[trace.Frame]:
    """A video's frames `SCREEN_AROUND_S` before and after a moment, those that can be read, decoded once
    and not kept: the frames kept decoded stay the moments the analyst traces on."""
    end = duration if duration is not None else time + max(SCREEN_AROUND_S)
    moments = [t for gap in SCREEN_AROUND_S for t in (time - gap, time + gap) if 0 <= t <= end]
    frames = []
    for moment in moments:
        try:
            frames.append(trace.frame_once(file, moment))
        except (trace.PictureError, RuntimeError, OSError, ValueError, cv2.error):
            continue
    return frames


def find(frame: trace.Frame, others: list[trace.Frame], across_m: float | None) -> dict[str, Any]:
    """Everything the frame shows (`frameread.read`): by the frame reader when it is on this machine, else by
    colour; the reader's state rides along, so the pane can offer it."""
    classify = None
    if framemodel.available():
        height, width = frameread.work_copy(frame).shape[:2]
        classify = framemodel.classifier(frameread.scale_for(across_m, width, max(width, height)))
    with trace.busy():
        try:
            answer = frameread.read(frame, classify=classify, others=others)
        except (FileNotFoundError, cv2.error) as exc:
            # the reader went (removed) or would not read this frame: by colour, and said so
            logger.warning("landmarks: the frame reader failed, read by colour instead: %s", exc)
            answer = frameread.read(frame, others=others)
            answer["says"] = ("" if answer["found"] else "Nothing clear enough to trace was found. ") + READER_FAILED
            answer["reader_failed"] = True
    return {"shape": None, **answer, "reader": framemodel.state()}


@router.get("/landmarks/reader")
def reader_state() -> dict[str, Any]:
    """Whether the frame reader is on this machine, downloading, or not, with its size and licence."""
    return framemodel.state()


@router.post("/landmarks/reader")
def reader_download() -> dict[str, Any]:
    """Download the frame reader from Hugging Face, on the analyst's press."""
    try:
        return framemodel.start()
    except framemodel.Refused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/landmarks/reader/cancel")
def reader_cancel() -> dict[str, Any]:
    return framemodel.cancel()


@router.delete("/landmarks/reader")
def reader_remove() -> dict[str, Any]:
    """Delete the frame reader from this machine."""
    return framemodel.remove()
