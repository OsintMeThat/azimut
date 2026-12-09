"""OSA export: a proof or the whole case as an OSA 0.5.0 document, or as a package.

Two reads, the same query on each: ``proof`` names one proof (the whole case without
it) and ``author`` signs the export in place of Settings › Publishing's account handle.
The document answers as JSON; the package is a `.osa.zip` holding the document and the
files it names, streamed as it is written. `engine/osa.py` is the mapping and
`docs/OSA.md` says it field by field.

Reads, apart from one write: the first export that succeeds mints the case's OSA id
into its manifest and its database (`Case.keep_osa_id`), so the ids an export gives stay
the same on the next. A refused export writes nothing, and nor does a HEAD.
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from ..engine import osa as osa_engine
from .cases import get_case

router = APIRouter(prefix="/api/cases", tags=["osa"])

#: What OSA calls its documents when they travel over HTTP.
MEDIA_TYPE = "application/vnd.osa+json"
#: How many proofs of a case export could not be an event: no checked point, or no file.
LEFT_OUT = "X-Azimut-Left-Out"


def _export(
    case_id: str, proof: str | None, author: str | None, *, package: bool = False, keep: bool = True,
) -> osa_engine.Export:
    case = get_case(case_id)
    try:
        return osa_engine.build(case, author=author, proof=proof, package=package, keep=keep)
    except osa_engine.OsaError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


def _headers(made: osa_engine.Export, suffix: str) -> dict[str, str]:
    """The file's name, and how many proofs of a case could not be an event."""
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(made.stem + suffix, safe='')}"}
    if made.left_out:
        headers[LEFT_OUT] = str(made.left_out)
    return headers


@router.get("/{case_id}/osa")
def osa_document(
    case_id: str,
    proof: str | None = Query(default=None, min_length=1, max_length=200),
    author: str | None = Query(default=None, max_length=200),
) -> JSONResponse:
    """The OSA document: one proof as an event with its sources, or the whole case."""
    made = _export(case_id, proof, author)
    return JSONResponse(made.document, media_type=MEDIA_TYPE, headers=_headers(made, ".osa.json"))


@router.get("/{case_id}/osa/package")
@router.head("/{case_id}/osa/package")
def osa_package(
    request: Request,
    case_id: str,
    proof: str | None = Query(default=None, min_length=1, max_length=200),
    author: str | None = Query(default=None, max_length=200),
) -> Response:
    """The same document in a `.osa.zip`, with each file it names that the case holds:
    every source's file and every proof picture, under `files/<sha256>.<ext>`.

    HEAD answers what GET would, its refusals and bounds included, reading no source
    file and sending none: the dialog asks it before the browser downloads. It keeps no
    OSA id for the case, since it answers no document to carry one."""
    head = request.method == "HEAD"
    made = _export(case_id, proof, author, package=True, keep=not head)
    headers = _headers(made, ".osa.zip")
    if head:
        return Response(media_type="application/zip", headers=headers)
    return StreamingResponse(osa_engine.package_chunks(made, made.planned), media_type="application/zip", headers=headers)
