"""Sending a wall to somebody else, and bringing theirs in.

**Out**, a wall becomes one file in the folder the analyst exports views to: Azimut's own, a
table, a family for a genealogy program, or FollowTheMoney. `send/preview` says first what
leaves and what is kept back, from the same bytes `send` writes. Nothing is sent anywhere.

**In**, a file is compared with the case before anything is written (`bring/plan`), then the
lines kept are written in one go (`bring`), which one press takes back (`bring/undo`). The file
comes with each request rather than being kept: until it is accepted, the case holds none of it.

What each format can say is in `engine/wallexchange_*.py`, and what is trusted of a file, which
is nothing, in `engine/wallexchange.py`.
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError

from .. import errors, layout
from ..engine import exportdir, wallexchange, wallhidden, walls
from ..engine import wallexchange_compare as compare
from ..engine import wallexchange_file as wallfile
from ..engine import wallexchange_ftm as ftm
from ..engine import wallexchange_gedcom as gedcom
from ..engine import wallexchange_land as landing
from ..engine import wallexchange_list as pasted
from ..engine import wallexchange_table as table
from ..engine.wallexchange import ExchangeError, Parcel
from ..workspace import Case, CaseError
from .cases import get_case
from .cases.common import delete_entities_deep

router = APIRouter(prefix="/api", tags=["walls"])

#: Read by `server.BulkBodyLimit` before each of these bodies is parsed.
MAX_BRING_BODY_BYTES = wallfile.MAX_FILE_BYTES + 6_000_000
MAX_UNDO_BODY_BYTES = 6_000_000
#: The answers an analyst gives about one file: matches, choices, and what an undo carries.
MAX_ANSWERS_CHARS = 5_000_000
#: The lines of a table shown before it is written.
SAMPLE = 40

Ident = Annotated[str, Field(min_length=1, max_length=400)]
CaseId = Annotated[str, Field(min_length=1, max_length=64)]


class KeepIn(BaseModel):
    """What the sender keeps back."""

    sources: bool = False
    #: Who told a statement: kept back, they are numbered.
    witnesses: bool = True
    notes: bool = True
    births: bool = True
    #: Phones, plates, accounts, and whatever would give one away.
    identifiers: bool = True
    #: Where somebody lives, with who was seen there.
    homes: bool = True


class SendIn(BaseModel):
    format: Literal["wall", "units", "ties", "gedcom", "ftm"] = "wall"
    keep: KeepIn = Field(default_factory=KeepIn)
    #: Which GEDCOM, for that format alone.
    version: Literal["5.5.1", "7.0"] = "5.5.1"
    #: Whose wall it is, and a word to its reader. Both optional.
    sender: str = Field(default="", max_length=120)
    word: str = Field(default="", max_length=2000)


class AskedIn(BaseModel):
    """How a file is to be read, as the analyst corrected it."""

    kind: Literal["", "units", "ties"] = ""
    #: What each column is, in order; an empty one is left out.
    roles: list[Annotated[str, Field(max_length=20)]] | None = Field(default=None, max_length=1000)
    encoding: str = Field(default="", max_length=20)
    tab: str = Field(default="", max_length=200)
    #: For the dates of a table that read two ways: 03/04 is the 3rd of April.
    day_first: bool | None = None
    sender: str = Field(default="", max_length=120)
    #: A match made or undone by hand: the case's entity, or none for a thing it does not have.
    matches: dict[Ident, CaseId | None] = Field(default_factory=dict, max_length=wallexchange.MAX_THINGS)


class BringIn(AskedIn):
    digest: str = Field(min_length=1, max_length=64)
    choices: dict[Ident, Literal["add", "leave", "mine", "theirs", "both"]] = Field(default_factory=dict, max_length=60_000)


Change = Annotated[list[Any], Field(min_length=2, max_length=2)]


class ReceiptIn(BaseModel):
    """What a landing did, as it answered it."""

    made: list[CaseId] = Field(default_factory=list, max_length=60_000)
    links: list[CaseId] = Field(default_factory=list, max_length=60_000)
    fields: dict[CaseId, dict[Annotated[str, Field(max_length=64)], Change]] = Field(default_factory=dict, max_length=30_000)
    rated: dict[CaseId, dict[Literal["confidence", "status"], Change]] = Field(default_factory=dict, max_length=30_000)
    images: list[Annotated[list[Ident], Field(min_length=3, max_length=3)]] = Field(default_factory=list, max_length=wallexchange.MAX_THINGS)


class UndoIn(BaseModel):
    receipt: ReceiptIn


class RedoIn(AskedIn):
    receipt: ReceiptIn
    trash: str | None = Field(default=None, max_length=64)
    #: The ties `undo` took off, as it answered them.
    links: list[dict[str, Any]] = Field(default_factory=list, max_length=60_000)


def refused(exc: ExchangeError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=str(exc))


def _answers(raw: str, model: type[BaseModel]) -> Any:
    try:
        return model.model_validate_json(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        raise HTTPException(status_code=422, detail=f"{'.'.join(str(part) for part in first['loc'][:3])}: {first['msg']}") from exc


# -- out ---------------------------------------------------------------------------------


def _written(case: Case, name: str, body: SendIn) -> tuple[Parcel, bytes, str]:
    """What leaves, its bytes, and the name of its file."""
    parcel = wallexchange.pack(case, name, wallexchange.Keep(**body.keep.model_dump()))
    parcel.sender, parcel.word = wallexchange.line(body.sender, 120), wallexchange.text(body.word, 2000)
    stem = layout.slugify(parcel.title, walls.FALLBACK)
    if body.format in (table.UNITS, table.TIES):
        return parcel, table.write(parcel, body.format), f"{stem} {body.format}.csv"
    if body.format == "gedcom":
        return gedcom.family(parcel), gedcom.write(parcel, body.version), f"{stem}.ged"
    if body.format == "ftm":
        return replace(parcel, pictures={}, spec=None), ftm.write(parcel), f"{stem}.ftm.json"
    return parcel, wallfile.write(parcel), f"{stem}{wallfile.SUFFIX}"


def _loses(format_: str) -> str:
    return table.LOSES.get(format_, "") or {"gedcom": gedcom.LOSES, "ftm": ftm.LOSES}.get(format_, "")


@router.post("/cases/{case_id}/walls/{name}/send/preview")
def preview_send(case_id: str, name: str, body: SendIn) -> dict[str, Any]:
    """What a wall's file would hold and what it keeps back. It writes nothing."""
    case = get_case(case_id)
    try:
        parcel, data, filename = _written(case, name, body)
        sample = None
        if body.format in (table.UNITS, table.TIES):
            columns, rows = table.rows(parcel, body.format)
            sample = {"columns": columns, "rows": rows[:SAMPLE], "total": len(rows)}
    except ExchangeError as exc:
        raise refused(exc) from exc
    return {
        "file": filename, "title": parcel.title, "bytes": len(data), "loses": _loses(body.format), "table": sample,
        "inside": [] if sample else wallexchange.inside(parcel),
        # whether there is a witness's name to keep back or to let out
        "heard": bool(wallhidden.tellers(case)),
        # a table of the units on one day says no end
        "ended": 0 if body.format == table.UNITS else sum(one["id"] in parcel.closed for one in parcel.statements),
        "left": [{"what": what, "count": count} for what, count in parcel.left.most_common() if count],
    }


@router.post("/cases/{case_id}/walls/{name}/send")
def send_wall(case_id: str, name: str, body: SendIn) -> dict[str, Any]:
    """Write a wall's file into the folder saved for analysis views. The analyst passes it on.

    In the case's own exports a second one replaces the first; in a folder of the analyst's,
    nothing is written over (`api/plates.write_plate`).
    """
    case = get_case(case_id)
    try:
        _, data, filename = _written(case, name, body)
        destination = exportdir.destination("views", case.path)
        if destination == layout.subdir(case.path, exportdir.CASE_EXPORTS):
            path = destination / filename
            path.write_bytes(data)
        else:
            path = exportdir.write_out(data, destination, filename)
    except ExchangeError as exc:
        raise refused(exc) from exc
    except exportdir.ExportDirError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=409, detail=f"could not write the file: {errors.explain(exc)}") from exc
    return {"file": path.name, "path": str(destination), "bytes": len(data)}


# -- in ----------------------------------------------------------------------------------


def _format_of(data: bytes) -> str:
    """What a file is, by what it holds: its name proves nothing."""
    if data[:4] == b"PK\x03\x04":
        if wallexchange.crowded(data):
            raise ExchangeError("this file holds more parts than this can read", 413)
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = {entry.filename for entry in archive.infolist()[:2000]}
        except (zipfile.BadZipFile, OSError, ValueError) as exc:
            raise ExchangeError("this file cannot be opened") from exc
        if wallfile.MANIFEST in names and wallfile.WALL in names:
            return "wall"
        return "gedcom" if gedcom.ZIPPED in names else "table"
    head = data[:4000].replace(b"\x00", b"").lstrip(b"\xef\xbb\xbf\xff\xfe").lstrip()
    if head.startswith(b"0 HEAD"):
        return "gedcom"
    if pasted.is_one(head):
        return "list"
    return "ftm" if head.startswith((b"{", b"[")) else "table"


def _read(data: bytes, filename: str, asked: AskedIn) -> tuple[Parcel, dict[str, Any] | None]:
    """A file as a parcel, and the table it was if it was one."""
    if not data:
        raise ExchangeError("this file is empty")
    how, shown = _format_of(data), None
    if how == "wall":
        parcel = wallfile.read(data)
    elif how == "gedcom":
        parcel = gedcom.read(data, filename)
    elif how == "ftm":
        parcel = ftm.read(data, filename)
    elif how == "list":
        parcel = pasted.read(data)
    else:
        parcel, shown = table.read(data, filename, asked.model_dump())
    parcel.sender = wallexchange.line(asked.sender, 120) or parcel.sender
    parcel.title = parcel.title or wallexchange.line(filename.rsplit(".", 1)[0], 120)
    return parcel, shown


def _upload(file: UploadFile) -> tuple[bytes, str]:
    data = file.file.read(wallfile.MAX_FILE_BYTES + 1)
    if len(data) > wallfile.MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="this file is larger than a wall can be")
    return data, wallexchange.line((file.filename or "").replace("\\", "/").rsplit("/", 1)[-1], 200)


@router.post("/cases/{case_id}/walls/bring/plan")
def plan_bring(case_id: str, file: UploadFile = File(), asked: str = Form(default="{}", max_length=MAX_ANSWERS_CHARS)) -> dict[str, Any]:
    """What a file would change in the case, line by line. It writes nothing."""
    case, options = get_case(case_id), _answers(asked, AskedIn)
    data, filename = _upload(file)
    try:
        parcel, shown = _read(data, filename, options)
        plan = compare.plan(case, parcel, options.matches)
    except ExchangeError as exc:
        raise refused(exc) from exc
    return {
        "format": parcel.kind, "file": filename, "title": parcel.title, "sender": parcel.sender, "word": parcel.word, "table": shown,
        "digest": plan.digest, "lines": plan.lines, "layout": parcel.spec is not None, "view": landing.view_of(parcel),
        "left": [{"what": what, "count": count} for what, count in parcel.left.most_common() if count],
    }


@router.post("/cases/{case_id}/walls/bring")
def bring_wall(case_id: str, file: UploadFile = File(), asked: str = Form(max_length=MAX_ANSWERS_CHARS)) -> dict[str, Any]:
    """Write the lines of a file the analyst kept, and say where they go on the wall."""
    case, options = get_case(case_id), _answers(asked, BringIn)
    data, filename = _upload(file)
    try:
        parcel, _ = _read(data, filename, options)
        return landing.land(case, parcel, matches=options.matches, choices=options.choices, digest=options.digest,
                            sha=hashlib.sha256(data).hexdigest(), year=str(datetime.now(timezone.utc).year))
    except ExchangeError as exc:
        raise refused(exc) from exc
    except CaseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/cases/{case_id}/walls/bring/undo")
def undo_bring(case_id: str, body: UndoIn) -> dict[str, Any]:
    """Take a file back out: what it made to the Trash, what it changed as it was."""
    try:
        return landing.undo(get_case(case_id), body.receipt.model_dump(), delete_entities_deep)
    except CaseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/cases/{case_id}/walls/bring/redo")
def redo_bring(case_id: str, file: UploadFile = File(), asked: str = Form(max_length=MAX_ANSWERS_CHARS)) -> dict[str, Any]:
    """Put back what `undo` took out, under the ids it had."""
    case, options = get_case(case_id), _answers(asked, RedoIn)
    data, filename = _upload(file)
    try:
        parcel, _ = _read(data, filename, options)
        return landing.redo(case, parcel, options.receipt.model_dump(), options.trash, options.links)
    except ExchangeError as exc:
        raise refused(exc) from exc
    except CaseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
