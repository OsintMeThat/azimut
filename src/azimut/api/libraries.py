"""Libraries: the analyst's own arrangements of a case's notes, shelf by shelf (`engine/libraries.py`).

The Notebook reads every library of the case at once (they are small: shelves and note ids),
saves one whole on each change the analyst makes while arranging, and deletes one to the
Trash. A library only ever names notes; saving one writes no note.

**Export for reading** (`engine/libraryexport.py`): a library as a zip of web pages a reader
opens offline from the disk, written into the notes' export folder. Laying hundreds of notes
out takes a while, so both the check and the export are jobs held in memory, one heavy job at a
time (`jobs.start_heavy`), followed by polling and stopped by `cancel`:

- `POST .../libraries/{id}/export/check` with `{edition?, outside, pictures, round_pov?}`
  answers `{id, status: "running", what: "check"}`. `edition` is `internal` or `public`, the
  library's own when left out; `outside` is `text` (the default) or `annex`; `pictures` is
  `screen` (the default) or `full`; `round_pov` rounds the points of view as the HTML export does.
- `POST .../libraries/{id}/export` with the same and `diagrams` (`{key: svg}`, the SVG the
  browser drew for each fence the check named) answers the same with `what: "export"`.
- `GET .../libraries/{id}/export/{job_id}` answers `{id, what, status, progress, message?}`:
  `status` is `running`, `done`, `failed` or `cancelled`, `progress` `{done, total, stage}`,
  `message` why it failed. Once `done`, a check adds `edition`, `outside`, `pages`, `appendix`,
  `appendix_notes [{note, title}]` (what `annex` adds), `left_out` (notes whose page could not
  be made), `pictures {count, screen, full}` (bytes), `clip_bytes`, `internal`, `pov`,
  `zip_bytes {screen, full}`, `warnings {total, notes: [{note, title, appendix, count,
  warnings: [{text, line, kind}], more}]}`, `diagrams [{key, source}]` and `diagrams_more`;
  an export adds `file`, `folder`, `path`, `bytes`, `pages`, `appendix`, `left_out`, `edition`
  and `warnings` (one line each).
- `POST .../libraries/{id}/export/{job_id}/cancel` stops it between two pages and answers
  its state; a stopped export leaves no file.

Starting either answers 409 while another heavy job runs, 404 for a library the case does not
hold, 422 for diagrams past their bounds. A job's id answers 404 after a restart. The zip is an
export, not case state, and no edition is recorded on the notes.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Annotated, Any, Callable, Literal

from fastapi import APIRouter, HTTPException
from fastapi import Path as PathParam
from pydantic import BaseModel, Field, StringConstraints, model_validator

from .. import jobs, layout
from ..engine import exportdir, libraries, libraryexport
from ..engine import notes_html as html_engine
from . import notes as notes_api
from .cases import get_case
from .cases.common import delete_entity_deep

router = APIRouter(prefix="/api", tags=["notebook"])

#: A library's save: shelves and note ids, at most `libraries.MAX_NOTE_REFS` of them.
MAX_LIBRARY_BODY_BYTES = 2_000_000
#: The diagrams an export carries, as the SVG the browser drew: how many, and their bytes together.
MAX_EXPORT_DIAGRAMS = 200
MAX_EXPORT_DIAGRAM_BYTES = 24_000_000
#: The export's whole body, read by `server.BulkBodyLimit` before it is parsed: its diagrams, and
#: JSON's escaping of the quotes SVG is full of.
MAX_EXPORT_BODY_BYTES = 32_000_000
#: The two jobs, by kind, and what a 409 calls one while it runs.
CHECK_JOB = "library-check"
EXPORT_JOB = "library-export"
#: How many warning lines an export answers, the rest counted.
MAX_EXPORT_WARNINGS = 200
#: Which case and library each job is of, and what it is, so a job answers under its own library only.
MAX_KEPT_JOBS = 200
_jobs: "OrderedDict[str, tuple[str, str, str]]" = OrderedDict()
_jobs_lock = threading.Lock()
JobId = Annotated[str, PathParam(pattern=r"^[0-9a-f]{12}$")]

#: An entity's id as the case writes it, and a shelf's own id as the Notebook draws it.
EntityId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
ShelfId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Colour = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


class ShelfIn(BaseModel):
    """One shelf: its notes by hand, or the folder it follows, and the shelves inside it."""

    id: ShelfId
    name: str = Field(min_length=1, max_length=libraries.MAX_TITLE)
    colour: Colour = libraries.DEFAULT_COLOUR
    #: The folder whose notes stand on the shelf with no one filing them; None for none.
    follows: str | None = Field(default=None, max_length=libraries.MAX_FOLDER)
    notes: list[EntityId] = Field(default_factory=list)
    #: The followed folder's notes taken off this shelf.
    hidden: list[EntityId] = Field(default_factory=list)
    shelves: list["ShelfIn"] = Field(default_factory=list)


class LibraryIn(BaseModel):
    title: str = Field(min_length=1, max_length=libraries.MAX_TITLE)
    description: str = Field(default="", max_length=libraries.MAX_DESCRIPTION)
    edition: Literal["internal", "public"] = "internal"
    #: Notes written since the library was made and kept out of it on purpose.
    left_out: list[EntityId] = Field(default_factory=list)
    shelves: list[ShelfIn] = Field(default_factory=list)
    #: The revision the writer read: a save over a newer one is refused (409). The Notebook
    #: sends none, a program putting a library back sends the one it read.
    revision: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _bounded(self) -> "LibraryIn":
        count = 0
        refs = len(self.left_out)
        ids: set[str] = set()
        stack = [(shelf, 0) for shelf in self.shelves]
        while stack:
            shelf, depth = stack.pop()
            count += 1
            refs += len(shelf.notes) + len(shelf.hidden)
            if depth >= libraries.MAX_DEPTH:
                raise ValueError(f"shelves nest {libraries.MAX_DEPTH} deep at most")
            if shelf.id in ids:
                raise ValueError("two shelves share one id")
            ids.add(shelf.id)
            stack.extend((inner, depth + 1) for inner in shelf.shelves)
        if count > libraries.MAX_SHELVES:
            raise ValueError(f"a library holds {libraries.MAX_SHELVES} shelves at most")
        if refs > libraries.MAX_NOTE_REFS:
            raise ValueError(f"a library names {libraries.MAX_NOTE_REFS} notes at most")
        return self

    def fields(self) -> dict[str, Any]:
        def shelf(item: ShelfIn) -> dict[str, Any]:
            return {
                "id": item.id,
                "name": " ".join(item.name.split()),
                "colour": item.colour.lower(),
                "follows": item.follows.strip("/") if item.follows and item.follows.strip("/") else None,
                "notes": list(dict.fromkeys(item.notes)),
                "hidden": list(dict.fromkeys(item.hidden)),
                "shelves": [shelf(inner) for inner in item.shelves],
            }

        return {
            "title": self.title,
            "description": " ".join(self.description.split()),
            "edition": self.edition,
            "left_out": list(dict.fromkeys(self.left_out)),
            "shelves": [shelf(item) for item in self.shelves],
        }


def _spec(case: Any, library_id: str) -> str:
    rel = libraries.spec_of(case.get_entity(library_id))
    if rel is None or libraries.read(case, rel) is None:
        raise HTTPException(status_code=404, detail="No such library in the case.")
    return rel


@router.get("/cases/{case_id}/libraries")
def list_libraries(case_id: str) -> dict[str, Any]:
    """Every library of the case, its shelves whole, the most recently saved first."""
    return {"items": libraries.listing(get_case(case_id))}


@router.post("/cases/{case_id}/libraries")
def new_library(case_id: str, body: LibraryIn) -> dict[str, Any]:
    """Make a library. The notes it will offer to file are those written from now on."""
    case = get_case(case_id)
    with case.lock:
        _, record, entity = libraries.save(case, None, body.fields())
    return libraries.view(entity, record)


@router.put("/cases/{case_id}/libraries/{library_id}")
def save_library(case_id: str, library_id: str, body: LibraryIn) -> dict[str, Any]:
    """Keep a library as the Notebook has it now, whole. Its title is its entity's label too."""
    case = get_case(case_id)
    with case.lock:
        rel = _spec(case, library_id)
        if body.revision is not None and (libraries.read(case, rel) or {}).get("revision", 0) != body.revision:
            raise HTTPException(status_code=409, detail="This library changed since it was read. Read it again before saving.")
        _, record, entity = libraries.save(case, rel, body.fields())
    return libraries.view(entity, record)


@router.delete("/cases/{case_id}/libraries/{library_id}")
def delete_library(case_id: str, library_id: str) -> dict[str, Any]:
    """Delete a library to the Trash. Its notes stay where they are, in every other library too."""
    case = get_case(case_id)
    with case.lock:
        _spec(case, library_id)
        return delete_entity_deep(case, library_id)


# -- export for reading ----------------------------------------------------------------------------


class ExportCheckIn(BaseModel):
    """What the export dialog chose: the edition (the library's own when left out), the notes it
    cites from outside it, the pictures, and whether points of view are rounded."""

    edition: Literal["internal", "public"] | None = None
    outside: Literal["annex", "text"] = "text"
    pictures: Literal["screen", "full"] = "screen"
    round_pov: bool = False


class ExportIn(ExportCheckIn):
    """The same, and each Mermaid fence's SVG as the browser drew it, under the key the check gave it."""

    diagrams: dict[str, str] = Field(default_factory=dict)


def _library(case: Any, library_id: str) -> tuple[dict[str, Any], str]:
    """A library's record and its title, the label of its entity; 404 for none."""
    entity = case.get_entity(library_id)
    rel = libraries.spec_of(entity)
    record = libraries.read(case, rel) if rel else None
    if entity is None or record is None:
        raise HTTPException(status_code=404, detail="No such library in the case.")
    return record, str(entity.get("label") or record.get("title") or libraries.FALLBACK)


def _options(record: dict[str, Any], body: ExportCheckIn, diagrams: dict[str, str] | None = None) -> libraryexport.Options:
    edition = body.edition or (record.get("edition") if record.get("edition") in libraries.EDITIONS else "internal")
    return libraryexport.Options(edition=str(edition), outside=body.outside, pictures=body.pictures,
                                 round_pov=body.round_pov, diagrams=diagrams or {})


def _diagrams(drawn: dict[str, str]) -> dict[str, str]:
    """The diagrams an export carries, each bounded before a page is laid out; what each SVG may
    hold is the renderer's to clean."""
    if len(drawn) > MAX_EXPORT_DIAGRAMS:
        raise HTTPException(status_code=422, detail=f"an export carries at most {MAX_EXPORT_DIAGRAMS} diagrams")
    total = 0
    for key, svg in drawn.items():
        if not key or len(key) > 64 or not key.isalnum():
            raise HTTPException(status_code=422, detail="invalid diagram key")
        size = len(svg.encode("utf-8"))
        if not size or size > html_engine.MAX_SVG_BYTES:
            raise HTTPException(status_code=422, detail="diagram too large")
        total += size
        if total > MAX_EXPORT_DIAGRAM_BYTES:
            raise HTTPException(status_code=422, detail="diagram batch too large")
    return drawn


def _start(kind: str, what: str, case_id: str, library_id: str, work: Callable[[Any, Any], Any]) -> dict[str, Any]:
    try:
        job_id = jobs.start_heavy(kind, f"a library {what}", work)
    except jobs.Busy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    with _jobs_lock:
        _jobs[job_id] = (case_id, library_id, what)
        while len(_jobs) > MAX_KEPT_JOBS:
            _jobs.popitem(last=False)
    return {"id": job_id, "status": "running", "what": what}


def _said(case_id: str, library_id: str, job_id: str) -> dict[str, Any]:
    with _jobs_lock:
        owner = _jobs.get(job_id)
    found = jobs.told(job_id, CHECK_JOB if owner and owner[2] == "check" else EXPORT_JOB) if owner else None
    if owner is None or owner[:2] != (case_id, library_id) or found is None:
        raise HTTPException(status_code=404, detail="No export of this library under that id.")
    return {**found, "what": owner[2]}


@router.post("/cases/{case_id}/libraries/{library_id}/export/check")
def check_export(case_id: str, library_id: str, body: ExportCheckIn) -> dict[str, Any]:
    """Start laying the library out as its export would, writing nothing, for the dialog to say
    what the zip holds and weighs and which diagrams to draw. Followed at `export/{job_id}`."""
    case = get_case(case_id)
    record, title = _library(case, library_id)
    options = _options(record, body)

    def work(set_progress: Any, stopping: Any) -> dict[str, Any]:
        made = libraryexport.plan(case, record, title, options)
        try:
            said = libraryexport.check(case, made, options, earlier=lambda note: notes_api._read_editions(case, note),
                                       progress=set_progress, stopping=stopping)
        except libraryexport.Stopped:
            return {}
        drawn = said.pop("diagrams")
        annexed = [{"note": entry.note_id, "title": entry.title} for entry in made.entries if entry.appendix]
        return {**said, "appendix_notes": annexed, "diagrams": drawn[:MAX_EXPORT_DIAGRAMS],
                "diagrams_more": max(0, len(drawn) - MAX_EXPORT_DIAGRAMS)}

    return _start(CHECK_JOB, "check", case_id, library_id, work)


@router.post("/cases/{case_id}/libraries/{library_id}/export")
def start_export(case_id: str, library_id: str, body: ExportIn) -> dict[str, Any]:
    """Start writing the library as a zip into the notes' export folder, a new file each time.
    Followed at `export/{job_id}`, which answers the file once it is whole."""
    case = get_case(case_id)
    record, title = _library(case, library_id)
    options = _options(record, body, _diagrams(body.diagrams))
    try:
        destination = exportdir.destination("notes", case.path)
    except exportdir.ExportDirError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    in_case = destination == layout.subdir(case.path, notes_api.EXPORTS_DIR)

    def work(set_progress: Any, stopping: Any) -> dict[str, Any]:
        made = libraryexport.plan(case, record, title, options)
        found: list[libraryexport.Report] = []

        def fill(stream: Any) -> str:
            name, report = libraryexport.export(case, made, options, stream,
                                                earlier=lambda note: notes_api._read_editions(case, note),
                                                progress=set_progress, stopping=stopping)
            found.append(report)
            return name

        try:
            path = exportdir.write_stream(destination, fill)
        except libraryexport.Stopped:
            return {}
        if stopping():
            # stopped while its last files went in: a stopped export leaves no file
            path.unlink(missing_ok=True)
            return {}
        report = found[0]
        written = [entry for entry in made.entries if entry.made]
        warnings = report.said[:MAX_EXPORT_WARNINGS]
        if len(report.said) > MAX_EXPORT_WARNINGS:
            warnings.append(f"{len(report.said) - MAX_EXPORT_WARNINGS} more.")
        return {
            "file": path.name,
            "folder": notes_api.EXPORTS_DIR if in_case else str(destination),
            "path": str(destination),
            "bytes": path.stat().st_size,
            "pages": sum(1 for entry in written if not entry.appendix),
            "appendix": sum(1 for entry in written if entry.appendix),
            "left_out": len(made.entries) - len(written),
            "edition": options.edition if report.internal else "public",
            "warnings": warnings,
        }

    return _start(EXPORT_JOB, "export", case_id, library_id, work)


@router.get("/cases/{case_id}/libraries/{library_id}/export/{job_id}")
def export_state(case_id: str, library_id: str, job_id: JobId) -> dict[str, Any]:
    """How a check or an export stands, and once done what it answered."""
    return _said(case_id, library_id, job_id)


@router.post("/cases/{case_id}/libraries/{library_id}/export/{job_id}/cancel")
def cancel_export(case_id: str, library_id: str, job_id: JobId) -> dict[str, Any]:
    """Stop a check or an export between two pages; a stopped export leaves no file."""
    _said(case_id, library_id, job_id)
    jobs.cancel(job_id)
    return _said(case_id, library_id, job_id)
