"""Save online: a case's saves, their progress, and one brought back.

The work is `engine/saves/`; these routes start it, follow it and hand its answers to the page.
Everything that sends a case away, or changes one from a place, is the analyst's own press in the
app: a program writing through the API is refused (`analysts_press`). Reading what a save would do
is open to it.

`GET /api/cases/{case_id}/online` never reaches the network, unless the analyst ticked *Look when
this case opens* for that case and it says the case was just `opened`; `POST …/online/look` is the press that does.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..engine.saves import bringing, format as fmt, keys, link, places, runs, saving, status
from ..engine.saves.format import NewerSave, SaveError, WrongPassword
from ..engine.saves.stores import Place, PlaceGone, open_store
from ..workspace import Case
from . import events
from .cases.common import get_case


def analysts_press(request: Request) -> None:
    """Sending a case away is never a program's decision: not an agent's, not a plugin's."""
    if events.from_program(request.headers.keys()):
        raise HTTPException(status_code=403, detail="saving a case online is the analyst's own press in Azimut")


case_router = APIRouter(prefix="/api/cases/{case_id}/online", tags=["saves"])
router = APIRouter(prefix="/api/saves", tags=["saves"])
PRESS = [Depends(analysts_press)]
#: What a program is told of a trouble with the place.
SEEN_IN_AZIMUT = "something is wrong with this case's saves; Azimut says what beside the case's name"


def refused(exc: SaveError) -> HTTPException:
    code = 403 if isinstance(exc, WrongPassword) else 409 if isinstance(exc, (runs.Busy, NewerSave, PlaceGone)) else 400
    return HTTPException(status_code=code, detail=str(exc))


def tell(case_id: str) -> None:
    """The button of every tab showing this case reads its state again."""
    events.publish({"type": "online", "case_id": case_id})


class Password(BaseModel):
    password: str = Field(min_length=1, max_length=fmt.MAX_PASSWORD)


class Watch(BaseModel):
    watch: bool


class OpenOlder(BaseModel):
    save: str = Field(pattern=fmt.SAVE_ID.pattern)


class PlaceBody(BaseModel):
    kind: str = Field(pattern="^(folder|github)$")
    path: str = Field(default="", max_length=1000)
    repo: str = Field(default="", max_length=200)

    def place(self) -> Place:
        found = Place.read(self.model_dump())
        if found is None:
            raise HTTPException(status_code=400, detail="choose where to save first")
        return found


class Save(BaseModel):
    #: Only for the first save of a case, and again when this computer lost its key.
    password: str | None = Field(default=None, max_length=fmt.MAX_PASSWORD)
    #: Where this case goes for its first save, when not where the others do.
    place: PlaceBody | None = None


class Share(Password):
    place: PlaceBody


class Look(BaseModel):
    #: Another place than the chosen one, for a case saved elsewhere.
    place: PlaceBody | None = None


class Unlock(Look):
    vault: str = Field(pattern=fmt.VAULT_ID.pattern)
    #: Absent for a case whose key this computer holds.
    password: str | None = Field(default=None, max_length=fmt.MAX_PASSWORD)


class Bring(BaseModel):
    vault: str = Field(pattern=fmt.VAULT_ID.pattern)
    save: str = Field(pattern=fmt.SAVE_ID.pattern)


# -- one case ------------------------------------------------------------------------------------


@case_router.get("")
def read_state(case_id: str, request: Request, opened: bool = False) -> dict[str, Any]:
    program = events.from_program(request.headers.keys())
    case = get_case(case_id)
    said = status.state(case, opened=opened and not program)
    return _for_program(case, said) if program else said


def _quiet(run: dict[str, Any]) -> dict[str, Any]:
    return {**run, "to": "", "error": SEEN_IN_AZIMUT if run["error"] else ""}


def _for_program(case: Case, said: dict[str, Any]) -> dict[str, Any]:
    """The state without where the case goes: a drive's folder can be named after the analyst's
    account, and a sentence about what went wrong names that folder."""
    held = link.read(case)
    place = held.place if held is not None else places.chosen()
    if place is not None:
        said["place"] = {"kind": place.kind, "name": places.service(place) or "a folder"}
    if said["run"] is not None:
        said["run"] = _quiet(said["run"])
    return {**said, "error": SEEN_IN_AZIMUT if said["error"] else ""}


@case_router.post("/look", dependencies=PRESS)
def look(case_id: str) -> dict[str, Any]:
    """Ask the place what is new, GitHub included."""
    return status.state(get_case(case_id), ask=True)


@case_router.post("/save", dependencies=PRESS)
def save(case_id: str, body: Save) -> dict[str, Any]:
    """Start a save and answer its run. The first one of a case takes its password and goes to the
    chosen place."""
    case = get_case(case_id)
    if case.is_scratch:
        raise HTTPException(status_code=409, detail="name this session as a case first, then save it")
    held = link.read(case)
    try:
        if held is not None:
            if body.password and keys.read(held.vault) is None:
                keys.keep(held.vault, fmt.unlock_key(held.lock, body.password, held.vault))
            return _start(case, held.place, body.password)
        place = _checked(body.place) if body.place is not None else places.chosen()
        if place is None:
            raise SaveError("choose where to save first")
        fmt.check_password(body.password or "")
        open_store(place, writing=True).close()  # said now rather than after the case is read
        return _start(case, place, body.password)
    except SaveError as exc:
        raise refused(exc) from exc


def _checked(body: PlaceBody) -> Place:
    return places.asked(body.kind, body.path, body.repo)


def _start(case: Case, place: Place, password: str | None, *, anew: bool = False) -> dict[str, Any]:
    def work(run: runs.Run) -> dict[str, Any]:
        try:
            return saving.save(case, run, place=place, password=password, by=places.my_name(), anew=anew)
        finally:
            status.forget(case.id)
            tell(case.id)

    return runs.start("share" if anew else "save", work, case_id=case.id, to=places.label(place)).said()


@case_router.get("/contents", dependencies=PRESS)
def read_contents(case_id: str) -> dict[str, Any]:
    """What the whole case would send, for one about to go somewhere else."""
    return status.contents(get_case(case_id))


@case_router.post("/share", dependencies=PRESS)
def share(case_id: str, body: Share) -> dict[str, Any]:
    """Send this case alone to another place, whole and under a password of its own, and follow it
    there. The saves made so far stay where they are, and so does where the other cases go."""
    case = get_case(case_id)
    held = link.read(case)
    if held is None:
        raise HTTPException(status_code=409, detail="this case is not saved online")
    try:
        place = _checked(body.place)
        if places.same(place, held.place):
            raise SaveError("this case is saved there already; choose another place")
        fmt.check_password(body.password)
        open_store(place, writing=True).close()
        return _start(case, place, body.password, anew=True)
    except SaveError as exc:
        raise refused(exc) from exc


@case_router.post("/cancel")
def cancel(case_id: str) -> dict[str, Any]:
    run = runs.of_case(get_case(case_id).id)
    if run is None or run.state != "running":
        raise HTTPException(status_code=404, detail="nothing is running for this case")
    runs.cancel(run)
    return run.said()


#: The latest saves of a list that bring their pictures; an older one shows its words alone.
PICTURED = 30


@case_router.get("/history", dependencies=PRESS)
def history(case_id: str) -> dict[str, Any]:
    """The saves of this case, the latest first, from its place."""
    case = get_case(case_id)
    held = link.read(case)
    if held is None:
        return {"saves": []}
    try:
        said = bringing.unlock(held.place, held.vault, None)
    except SaveError as exc:
        raise refused(exc) from exc
    return {"saves": [{**one, "here": one["id"] in held.parents,
                       "pictures": bringing.pictures(held.vault, one["id"])[:3] if k < PICTURED else []}
                      for k, one in enumerate(said["saves"])]}


@case_router.post("/open", dependencies=PRESS)
def open_older(case_id: str, body: OpenOlder) -> dict[str, Any]:
    """Bring one save of this case back beside it, as a copy that follows nothing."""
    case = get_case(case_id)
    held = link.read(case)
    if held is None:
        raise HTTPException(status_code=409, detail="this case is not saved online")
    try:
        said = bringing.unlock(held.place, held.vault, None)
        one = next((one for one in said["saves"] if one["id"] == body.save), None)
        if one is None:
            raise SaveError("that save is not there any more")
        name = f"{case.read().get('name') or case.id} ({one['at'][:16].replace('T', ' ').replace(':', '.')})"
        run = runs.start("bring", lambda run: bringing.bring(run, held.vault, body.save, name=name[:120], follow=False))
    except SaveError as exc:
        raise refused(exc) from exc
    return run.said()


@case_router.put("/password", dependencies=PRESS)
def change_password(case_id: str, body: Password) -> dict[str, str]:
    """Lock the next saves with another password; this computer's key is what allows it."""
    try:
        saving.change_password(get_case(case_id), body.password)
    except SaveError as exc:
        raise refused(exc) from exc
    return {"status": "changed"}


@case_router.put("/watch", dependencies=PRESS)
def watch(case_id: str, body: Watch) -> dict[str, bool]:
    """Whether to look in the place each time this case opens, for one on the network."""
    if link.change(get_case(case_id), watch=body.watch) is None:
        raise HTTPException(status_code=409, detail="this case is not saved online")
    return {"watch": body.watch}


@case_router.put("/place", dependencies=PRESS)
def move_place(case_id: str, body: PlaceBody) -> dict[str, Any]:
    """Follow this case's saves where they stand now: its drive's folder moved, or its repository
    was renamed. The saves themselves are moved by whoever moved them."""
    case, place = get_case(case_id), body.place()
    held = link.read(case)
    if held is None:
        raise HTTPException(status_code=409, detail="this case is not saved online")
    try:
        store = open_store(place)
        try:
            if fmt.save_name(held.base) not in store.listing(held.vault):
                raise SaveError("this case's saves are not there")
        finally:
            store.close()
    except SaveError as exc:
        raise refused(exc) from exc
    link.change(case, place=place)
    return status.state(case)


@case_router.delete("", dependencies=PRESS)
def stop(case_id: str) -> dict[str, str]:
    """Stop following. The saves stay in their place, and their password still opens them."""
    case = get_case(case_id)
    if not runs.settle(case.id):
        raise HTTPException(status_code=409, detail="a save of this case is still being written; try again in a moment")
    link.forget(case)
    status.forget(case.id)
    tell(case.id)
    return {"status": "stopped"}


# -- a place, and a case brought back from it ----------------------------------------------------


def _place(body: Look) -> Place:
    place = body.place.place() if body.place is not None else places.chosen()
    if place is None:
        raise HTTPException(status_code=409, detail="choose where your cases are saved first")
    return place


@router.post("/look", dependencies=PRESS)
def look_in_place(body: Look) -> dict[str, Any]:
    """The cases saved in a place."""
    place = _place(body)
    try:
        return {"place": status.place_said(place), "cases": bringing.look(place)}
    except SaveError as exc:
        raise refused(exc) from exc


@router.post("/unlock", dependencies=PRESS)
def unlock(body: Unlock) -> dict[str, Any]:
    """Open one with its password: its name, its previews and its saves."""
    try:
        return {"vault": body.vault, **bringing.unlock(_place(body), body.vault, body.password)}
    except SaveError as exc:
        raise refused(exc) from exc


@router.post("/bring", dependencies=PRESS)
def bring(body: Bring) -> dict[str, Any]:
    """Bring a save of an opened case back, as a case beside the others."""
    try:
        bringing.opened(body.vault)
        return runs.start("bring", lambda run: bringing.bring(run, body.vault, body.save)).said()
    except SaveError as exc:
        raise refused(exc) from exc


@router.get("/runs/{run_id}")
def read_run(run_id: str, request: Request) -> dict[str, Any]:
    run = runs.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="that run is not known any more")
    return _quiet(run.said()) if events.from_program(request.headers.keys()) else run.said()


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str) -> dict[str, Any]:
    run = runs.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="that run is not known any more")
    runs.cancel(run)
    return run.said()

