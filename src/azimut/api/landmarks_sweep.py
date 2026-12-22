"""The road sweep (`engine/landmarks/sweep.py`): every piece of road in a province read against a scene.

Estimated first from the disk alone (Geofabrik's list and the packs' sizes read only with `check`); run as a job
under the heavy-job gate it shares with a skyline rank and a scene measured from a video, followed and stopped
here. Nothing reaches the network unless the request says `download`, and a pack only when it is named.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
from pydantic import BaseModel, Field, model_validator

from .. import jobs
from ..engine import terrain
from ..engine.landmarks import pack, sweep
from ..engine.landmarks import tags as tag_catalogue

router = APIRouter(prefix="/api/landmarks", tags=["landmarks"])

SWEEP_JOB = "road-sweep"
LIMIT_MAX = 300
THINGS_MAX = 10
SweepId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{12}$")]
Lat = Annotated[float, Field(ge=-terrain.MAX_LAT, le=terrain.MAX_LAT, allow_inf_nan=False)]
Lon = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class RoadIn(BaseModel):
    surface: Literal["paved", "unpaved", "any"] | None = None
    shape: Literal["straight", "bends", "winding", "any"] | None = None
    #: How much of the road the scene shows, metres.
    length_m: float | None = Field(default=None, ge=50, le=2_000, allow_inf_nan=False)


class ReliefIn(BaseModel):
    kind: Literal["flat", "rolling", "hills", "mountains", "any"] | None = None
    on: Literal["ridge", "slope", "valley", "any"] | None = None


class BuildingsIn(BaseModel):
    min: int = Field(default=0, ge=0, le=1_000)
    max: int | None = Field(default=None, ge=0, le=10_000)
    within_m: float = Field(default=sweep.BUILDINGS_WITHIN_M, ge=20, le=2_000, allow_inf_nan=False)

    @model_validator(mode="after")
    def _ordered(self) -> BuildingsIn:
        if self.max is not None and self.max < self.min:
            raise ValueError("buildings: the most is less than the least")
        return self


class WaterIn(BaseModel):
    within_m: float = Field(default=200.0, ge=10, le=5_000, allow_inf_nan=False)


class ThingIn(BaseModel):
    tag: str = Field(max_length=200, pattern=tag_catalogue.TAG_PATTERN)
    within_m: float = Field(default=200.0, ge=10, le=5_000, allow_inf_nan=False)

    @model_validator(mode="after")
    def _a_value(self) -> ThingIn:
        if self.tag.endswith("=*"):
            raise ValueError(f"name a thing by its value, not by a key alone: {self.tag}")
        return self


class SceneIn(BaseModel):
    road: RoadIn | None = None
    relief: ReliefIn | None = None
    buildings: BuildingsIn | None = None
    trees: Literal["none", "some", "dense", "any"] | None = None
    water: WaterIn | None = None
    things: list[ThingIn] = Field(default_factory=list, max_length=THINGS_MAX)

    def to_scene(self) -> sweep.Scene:
        return sweep.Scene.of(self.model_dump(exclude_none=True))

    @model_validator(mode="after")
    def _says_something(self) -> SceneIn:
        if not self.to_scene().asked():
            raise ValueError("the scene says nothing: give one thing at least (a road's shape, the relief, the trees...)")
        return self


class DownloadIn(BaseModel):
    """The packs a sweep may download: those the estimate named (`packs_to_download`), or any the area needs
    while they weigh `max_mb` at most. The terrain, WorldCover and Overture are fetched too."""

    packs: list[Annotated[str, Field(min_length=1, max_length=81, pattern=pack.PACK_ID)]] | None = Field(
        default=None, max_length=20)
    max_mb: float | None = Field(default=None, gt=0, le=pack.PACK_MAX_BYTES * 20 / 1e6, allow_inf_nan=False)

    @model_validator(mode="after")
    def _said(self) -> DownloadIn:
        if self.packs is None and self.max_mb is None:
            raise ValueError("download names the packs (packs) or the weight allowed (max_mb)")
        return self


class SweepIn(BaseModel):
    area: list[tuple[Lat, Lon]] = Field(min_length=3, max_length=200)
    scene: SceneIn
    limit: int = Field(default=50, ge=1, le=LIMIT_MAX)
    #: false: nothing fetched. true: the terrain, WorldCover and Overture, no pack. Packs named or weighed: those too.
    download: bool | DownloadIn = False

    @model_validator(mode="after")
    def _sized(self) -> SweepIn:
        try:
            sweep.check_area(self.corners())
        except sweep.Refused as exc:
            raise ValueError(str(exc)) from exc
        return self

    def corners(self) -> list[tuple[float, float]]:
        return [(float(lat), float(lon)) for lat, lon in self.area]

    def download_asked(self) -> sweep.Download:
        said = self.download
        return sweep.Download.of(said.model_dump() if isinstance(said, DownloadIn) else said)


class EstimateIn(SweepIn):
    #: Read Geofabrik's list and the sizes of the packs the area may need (network), before weighing them.
    check: bool = False


@router.post("/sweep/estimate")
def sweep_estimate(body: EstimateIn) -> dict[str, Any]:
    """What a sweep of the area needs: what is on the disk, the packs to download (`packs_to_download`, to send
    back as `download.packs`) and what a download would bring (MB, hosts), about how long, and `refused` when it
    cannot run as asked. From the disk alone unless `check`."""
    try:
        return sweep.estimate(body.corners(), body.scene.to_scene(), body.limit, body.download_asked(), body.check)
    except sweep.Refused as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/sweep")
def sweep_start(body: SweepIn) -> dict[str, Any]:
    """Start a sweep, one at a time: `{id, status}`, followed with `GET /api/landmarks/sweep/{id}`."""
    corners, scene = body.corners(), body.scene.to_scene()

    asked = body.download_asked()

    def work(set_progress: Any, stopping: Any) -> dict[str, Any]:
        return sweep.run(corners, scene, body.limit, asked, set_progress, stopping)

    try:
        return {"id": jobs.start_heavy(SWEEP_JOB, "a road sweep", work), "status": "running"}
    except jobs.Busy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _said(sweep_id: str) -> dict[str, Any]:
    found = jobs.told(sweep_id, SWEEP_JOB)
    if found is None:
        raise HTTPException(status_code=404, detail="No sweep under that id.")
    return found


@router.get("/sweep/{sweep_id}")
def sweep_state(sweep_id: SweepId) -> dict[str, Any]:
    """How a sweep stands: `{id, status, progress, message?}`, and once done `candidates` best first and
    `coverage`."""
    return _said(sweep_id)


@router.post("/sweep/{sweep_id}/cancel")
def sweep_cancel(sweep_id: SweepId) -> dict[str, Any]:
    """Stop a sweep at its next chunk."""
    _said(sweep_id)
    jobs.cancel(sweep_id)
    return _said(sweep_id)
