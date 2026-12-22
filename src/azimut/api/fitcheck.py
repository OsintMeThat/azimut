"""The held-out check in metres (`engine/fitcheck.py`): a layout measured in a picture, against the ground."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, model_validator

from ..engine import fitcheck, terrain

router = APIRouter(prefix="/api", tags=["geo"])

PAIRS_MAX = 60
#: A scene's unit is its own (a pixel, a share of its width), so only a number no picture gives is refused.
SCENE_MAX = 1e7

Along = Annotated[float, Field(ge=-SCENE_MAX, le=SCENE_MAX, allow_inf_nan=False)]
Lat = Annotated[float, Field(ge=-terrain.MAX_LAT, le=terrain.MAX_LAT, allow_inf_nan=False)]
Lon = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]


class PairIn(BaseModel):
    """One thing in the scene and on the ground. `scene` is x to the right and y ahead, seen from above."""

    name: str = Field(min_length=1, max_length=80)
    scene: tuple[Along, Along]
    ground: tuple[Lat, Lon]
    #: What the pair is for: fitted on, or held out and predicted. None said at all: each held out in turn.
    use: Literal["fit", "check"] | None = None


class FitCheckIn(BaseModel):
    pairs: list[PairIn] = Field(min_length=1, max_length=PAIRS_MAX)
    #: Try the scene flipped left to right too.
    mirror: bool = False

    @model_validator(mode="after")
    def _named_once(self) -> FitCheckIn:
        if len({pair.name for pair in self.pairs}) != len(self.pairs):
            raise ValueError("two pairs share a name")
        return self


@router.post("/geo/fit-check")
def fit_check(body: FitCheckIn) -> dict[str, Any]:
    """Fit the scene's turn, scale and place on some pairs and say how far off it puts the others."""
    return fitcheck.check([fitcheck.Pair(p.name, p.scene, p.ground, p.use) for p in body.pairs], body.mirror)
