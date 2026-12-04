"""OSA export: a proof or the whole case as an OSA 0.5.0 document, or as a package.

Two reads, the same query on each: ``proof`` names one proof (the whole case without
it) and ``author`` signs the export in place of Settings › Publishing's account handle.
The document answers as JSON; the package is a `.osa.zip` holding the document and the
files it names, streamed as it is written. `engine/osa.py` is the mapping and
`docs/OSA.md` says it field by field.

Reads, apart from one write: the case's OSA id is minted into its manifest on the
first export (`Case.osa_id`), so the ids an export gives stay the same on the next.
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, StreamingResponse

from ..engine import osa as osa_engine
from .cases import get_case

router = APIRouter(prefix="/api/cases", tags=["osa"])

#: What OSA calls its documents when they travel over HTTP.
MEDIA_TYPE = "application/vnd.osa+json"


def _export(case_id: str, proof: str | None, author: str | None) -> osa_engine.Export:
    case = get_case(case_id)
    signed = (author or "").strip() or osa_engine.signature()
    try:
        return osa_engine.build(case, author=signed, proof=proof)
    except osa_engine.OsaError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


def _attachment(filename: str) -> dict[str, str]:
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename, safe='')}"}


@router.get("/{case_id}/osa")
def osa_document(
    case_id: str,
    proof: str | None = Query(default=None, min_length=1, max_length=200),
    author: str | None = Query(default=None, max_length=200),
) -> JSONResponse:
    """The OSA document: one proof as an event with its sources, or the whole case."""
    made = _export(case_id, proof, author)
    return JSONResponse(made.document, media_type=MEDIA_TYPE, headers=_attachment(f"{made.stem}.osa.json"))


@router.get("/{case_id}/osa/package")
def osa_package(
    case_id: str,
    proof: str | None = Query(default=None, min_length=1, max_length=200),
    author: str | None = Query(default=None, max_length=200),
) -> StreamingResponse:
    """The same document in a `.osa.zip`, with each file it names that the case holds:
    every source's file and every proof picture, under `files/<sha256>.<ext>`."""
    made = _export(case_id, proof, author)
    try:
        planned = osa_engine.package_plan(made)
    except osa_engine.OsaError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    return StreamingResponse(
        osa_engine.package_chunks(made, planned),
        media_type="application/zip",
        headers=_attachment(f"{made.stem}.osa.zip"),
    )
