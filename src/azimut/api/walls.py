"""Walls: the people, the forces and the families of a case, read at a day.

A wall is a layout saved under `.walls/` (`engine/walls.py`) with the preview its list shows,
filed as a `wall` entity that the Trash and a bundle answer for. What stands on it is the
case's own: `walls/scene` reads it (`engine/wallscene.py`), and a tie or a statement made on
a wall is written through the routes every tool uses (`/links`, `/timeline/claims`).

A picture of a wall is drawn in the browser. Filed for a note, it is a media file that says
which wall it shows, on which day and in which reading.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from .. import errors, layout
from ..engine import artifacts as artifact_engine
from ..engine import inspectwork, mapplates, snapshots, wallhidden, walls, wallscene
from ..engine import media as media_engine
from ..workspace import CaseError
from .cases import delete_by_path, get_case

router = APIRouter(prefix="/api", tags=["walls"])

#: Read by `server.BulkBodyLimit` before each of these bodies is parsed.
MAX_WALL_BODY_BYTES = walls.MAX_SPEC_CHARS + 100_000
MAX_SCENE_BODY_BYTES = 1_500_000
MAX_HIDE_BODY_BYTES = 6_000_000
MAX_THUMB_BODY_BYTES = inspectwork.MAX_THUMB_BYTES + 100_000
MAX_FIGURE_BODY_BYTES = mapplates.MAX_PAGE_BYTES + 100_000

EntityId = Annotated[str, Field(min_length=1, max_length=64)]


class WallIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    #: The wall being saved, by its name; absent for a new one.
    name: str | None = Field(default=None, min_length=1, max_length=200)
    #: The revision it was read at: any other than the current is refused.
    revision: int | None = Field(default=None, ge=0)
    spec: walls.WallSpec


class SceneIn(BaseModel):
    """What a wall names: its cards, the forces it draws and the people its trees start from."""

    members: list[EntityId] = Field(default_factory=list, max_length=wallscene.MAX_ASKED)
    roots: list[EntityId] = Field(default_factory=list, max_length=wallscene.MAX_ASKED)
    family: list[EntityId] = Field(default_factory=list, max_length=wallscene.MAX_ASKED)


class HideIn(BaseModel):
    """What a picture of a wall writes, and which of it is to be hidden."""

    names: bool = False
    homes: bool = False
    #: The cards on the page: what is answered of a card is of one of these.
    cards: list[EntityId] = Field(default_factory=list, max_length=wallscene.MAX_ASKED)
    words: list[Annotated[str, Field(max_length=10_000)]] = Field(default_factory=list, max_length=30_000)


def refused(exc: walls.WallError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


def wall_spec(name: str) -> str:
    """The record a wall's name stands for, as its delete and its preview read it."""
    return layout.wall_rel(walls.stem_of(name))


@router.get("/cases/{case_id}/walls")
def list_walls(case_id: str) -> list[dict[str, Any]]:
    """The case's walls, the last changed first."""
    return walls.rows(get_case(case_id))


@router.post("/cases/{case_id}/walls/scene")
def read_scene(case_id: str, body: SceneIn) -> dict[str, Any]:
    """Everything a wall shows, with no day applied. It reads, and keeps nothing."""
    return wallscene.scene(get_case(case_id), body.members, body.roots, body.family)


@router.post("/cases/{case_id}/walls/hide")
def hide_in_picture(case_id: str, body: HideIn) -> dict[str, Any]:
    """The words of a wall's picture with the names of people or their homes covered, and the
    cards and ties it must not draw. A wall sent as a file is told by the same reading
    (`engine/wallhidden.py`). It reads, and keeps nothing."""
    return wallhidden.hide(get_case(case_id), body.words, body.cards, names=body.names, homes=body.homes)


@router.get("/cases/{case_id}/walls/around/{entity_id}")
def read_around(case_id: str, entity_id: str) -> dict[str, Any]:
    """What one entity is tied to, by a tie or a statement, by label: what a card's "+4" holds."""
    found = wallscene.around(get_case(case_id), entity_id)
    if found is None:
        raise HTTPException(status_code=404, detail="no such entity in the case")
    return found


@router.get("/cases/{case_id}/walls/{name}")
def load_wall(case_id: str, name: str) -> dict[str, Any]:
    case = get_case(case_id)
    stem = walls.stem_of(name)
    saved = walls.read(case, stem)
    if saved is None:
        raise HTTPException(status_code=404, detail="wall not found")
    try:
        spec = walls.followed(case, saved["spec"])
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="this wall's file cannot be read") from exc
    return {
        "name": stem,
        "title": saved.get("title") or stem,
        "revision": int(saved.get("revision") or 0),
        "updated_at": saved.get("updated_at"),
        "spec": spec,
        "thumb": walls.thumb_of(case, stem),
    }


@router.post("/cases/{case_id}/walls")
def save_wall(case_id: str, body: WallIn) -> dict[str, Any]:
    case = get_case(case_id)
    try:
        return walls.save(case, body.title, body.spec.model_dump(mode="json"), name=body.name, revision=body.revision)
    except walls.WallError as exc:
        raise refused(exc) from exc


@router.post("/cases/{case_id}/walls/{name}/duplicate")
def duplicate_wall(case_id: str, name: str) -> dict[str, Any]:
    try:
        return walls.duplicate(get_case(case_id), name)
    except walls.WallError as exc:
        raise refused(exc) from exc


@router.delete("/cases/{case_id}/walls/{name}")
def delete_wall(case_id: str, name: str) -> dict[str, Any]:
    """Send the wall and its preview to the Trash. The people, units and ties on it stay."""
    case = get_case(case_id)
    rel = wall_spec(name)
    result = delete_by_path(case, rel)
    if not result["deleted"]:
        if walls.read(case, walls.stem_of(name)) is None:
            raise HTTPException(status_code=404, detail="wall not found")
        artifact_engine.delete(case, {"type": walls.TYPE, "attrs": {"spec": rel}})
    return result


@router.put("/cases/{case_id}/walls/{name}/thumb")
async def save_wall_thumb(case_id: str, name: str, file: UploadFile = File()) -> dict[str, Any]:
    """The picture the walls' list shows for one, drawn by the browser."""
    case = get_case(case_id)
    raw = await file.read(inspectwork.MAX_THUMB_BYTES + 1)
    try:
        data = await run_in_threadpool(inspectwork.preview_webp, raw)
        return {"thumb": walls.keep_thumb(case, name, data)}
    except CaseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except walls.WallError as exc:
        raise refused(exc) from exc


def _day(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat() if value else ""
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="a wall's picture is of one day, YYYY-MM-DD") from exc


@router.post("/cases/{case_id}/walls/{name}/figure")
async def file_wall_figure(
    case_id: str,
    name: str,
    frame: UploadFile = File(),
    filename: str = Form(min_length=1, max_length=120),
    day: str = Form(default="", max_length=10),
    view: Literal["people", "orbat", "family"] = Form(default="people"),
    key: str = Form(default="", max_length=200),
    reuse: bool = Form(default=False),
) -> dict[str, Any]:
    """File a picture of a saved wall in the case, for a note to show.

    An ordinary media file that says which wall, which day and which reading it shows, so it
    can be hashed and cited, and the note can open the wall where it was taken. `key` is what
    else decided its pixels, as the browser drew it: the same wall, day, reading and key are
    one figure, which a second press cites rather than files again.
    """
    case = get_case(case_id)
    stem = walls.stem_of(name)
    rel = layout.wall_rel(stem)
    saved = walls.read(case, stem)
    if saved is None or case.find_entity(attr="spec", value=rel) is None:
        raise HTTPException(status_code=404, detail="wall not found")
    day = _day(day)
    raw = await frame.read(mapplates.MAX_PAGE_BYTES + 1)
    try:
        page = await run_in_threadpool(
            lambda: mapplates.picture(raw, max_bytes=mapplates.MAX_PAGE_BYTES, max_pixels=mapplates.MAX_PAGE_PIXELS))
    except mapplates.ExportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    state = snapshots.view_key(walls.TYPE, wall=rel, spec=saved["spec"], day=day, view=view, key=key,
                               size=[page.width, page.height])
    if reuse and (filed := snapshots.filed_view(case, state)) is not None:
        return {"path": (filed.get("attrs") or {}).get("path"), "entity": filed["id"], "reused": True}
    data = await run_in_threadpool(mapplates.png_bytes, page)
    source: dict[str, Any] = {
        "type": walls.TYPE, "wall": rel, "view": view, "rendered_at": walls.now(), snapshots.VIEW_KEY: state}
    attrs: dict[str, Any] = {"wall_spec": rel, "wall_view": view, snapshots.VIEW_KEY: state}
    if day:
        source["day"] = attrs["wall_day"] = day
    try:
        made = media_engine.import_rendered_bytes(case, data, filename, ".png", source, by=walls.PRODUCER, extra_attrs=attrs)
    except (OSError, ValueError, CaseError) as exc:
        raise HTTPException(status_code=409, detail=f"could not file the picture: {errors.explain(exc)}") from exc
    return {"path": made["item"]["path"], "entity": made["entity"]["id"], "reused": False}
