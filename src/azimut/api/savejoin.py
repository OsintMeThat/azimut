"""Save online: somebody else's save brought into this case.

`get` when only the other side worked since; `join` to see what comes in and what is to be chosen,
which changes nothing, then `join/apply` with the answers. Each is a run (`GET …/online` follows
it) and the analyst's own press. The work is `engine/saves/joining.py`.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..engine.saves import joining, runs, status
from ..engine.saves.format import SaveError
from ..workspace import Case
from . import events
from .cases.common import get_case
from .saves import PRESS, refused, tell

router = APIRouter(prefix="/api/cases/{case_id}/online", tags=["saves"])

#: The pictures a browser draws and cannot run.
_SHOWN = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".avif": "image/avif",
    ".bmp": "image/bmp",
}


class Answers(BaseModel):
    plan: str = Field(pattern="^[0-9a-f]{32}$")
    choices: dict[str, Literal["mine", "theirs", "both"]] = Field(default_factory=dict, max_length=100_000)


def _start(
    case: Case, kind: str, work: Callable[[runs.Run], dict[str, Any]], *, writes: bool
) -> dict[str, Any]:
    def go(run: runs.Run) -> dict[str, Any]:
        try:
            said = work(run)
            if writes:
                events.publish({"type": "changed", "case_id": case.id})
            return said
        finally:
            status.forget(case.id)
            tell(case.id)

    try:
        return runs.start(kind, go, case_id=case.id).said()
    except SaveError as exc:
        raise refused(exc) from exc


@router.post("/get", dependencies=PRESS)
def get(case_id: str) -> dict[str, Any]:
    """Bring in what the other side saved, where nothing was done here since."""
    case = get_case(case_id)
    return _start(case, "get", lambda run: joining.get(case, run), writes=True)


@router.post("/join", dependencies=PRESS)
def join(case_id: str) -> dict[str, Any]:
    """Look at what comes in and at what is to be chosen. The case is not touched."""
    case = get_case(case_id)
    return _start(case, "join", lambda run: joining.prepare(case, run), writes=False)


@router.post("/join/apply", dependencies=PRESS)
def apply(case_id: str, body: Answers) -> dict[str, Any]:
    """Put the two together, every question answered."""
    case = get_case(case_id)
    return _start(case, "join", lambda run: joining.apply(case, run, body.plan, body.choices), writes=True)


@router.get("/join/{plan}/picture/{choice}/{side}")
def picture(case_id: str, plan: str, choice: str, side: Literal["mine", "theirs"]) -> FileResponse:
    """One of the two pictures a question shows."""
    try:
        path, suffix = joining.picture(get_case(case_id), plan, choice, side)
    except SaveError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if suffix not in _SHOWN:
        raise HTTPException(status_code=404, detail="that question shows no picture")
    return FileResponse(
        path,
        media_type=_SHOWN[suffix],
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
