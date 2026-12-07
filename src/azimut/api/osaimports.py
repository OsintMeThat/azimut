"""REST API for importing geolocations in OSA (`engine/osaimport.py`).

One road, in the order that keeps the case untouched until the analyst says so:

1. ``POST /osa-imports`` stages a document: a ``.osa.json`` or a ``.osa.zip`` sent as a
   file, or one document sent as JSON, which is how an agent hands over one event. It
   answers the token and the preview, and nothing has entered the case;
2. ``fetch`` downloads the footage one source links to, and ``attach`` takes it from the
   computer, both into the staging directory and only on the analyst's press;
3. ``GET`` reads the preview again;
4. ``commit`` lands the events asked for, as leads on their scenes, and the staging
   directory goes;
5. ``DELETE`` at any point leaves no trace, and so does walking away (the sweep).

A proof picture an imported event only links is fetched later, from the scene's pill,
on the analyst's press too (``POST /scenes/{draft}/osa-pictures``).
"""

from __future__ import annotations

import logging
import shutil
from typing import Any, BinaryIO

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from .. import config, jobs
from ..engine import media as media_engine
from ..engine import osaimport
from ..engine import proofimport
from ..workspace import Case, CaseError, ensure_dir
from . import events
from .cases import get_case
from .inspect import say_geolocating

router = APIRouter(prefix="/api", tags=["osa-imports"])
LOG = logging.getLogger(__name__)

#: Where an uploaded file is written while it is read, inside the import's staging directory.
UPLOAD = "upload.part"


class FetchIn(BaseModel):
    #: The cited source the footage is for, by its OSA id.
    source: str = Field(min_length=1, max_length=64)
    #: One of the addresses that source states.
    url: str = Field(min_length=1, max_length=4000)
    #: 1-based pick when the post carries several attachments, as in Media.
    index: int | None = Field(default=None, ge=1)
    use_cookies: bool = False


class CommitIn(BaseModel):
    #: The events to land, by their OSA ids, ticked in the preview.
    events: list[str] = Field(default_factory=list, max_length=osaimport.MAX_EVENTS)


class PictureIn(BaseModel):
    video: str = Field(min_length=1, max_length=1024)
    event: str = Field(min_length=1, max_length=64)
    at: int = Field(ge=0, lt=osaimport.MAX_PICTURES)


def _refused(exc: CaseError, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail=str(exc))


def _open(case: Case, token: str) -> None:
    try:
        proofimport.read_draft(case, token, osaimport.KIND)
    except CaseError as exc:
        raise _refused(exc, 404) from exc


async def _body(request: Request, limit: int) -> bytes:
    """The request's body, refused past ``limit`` before it is all read."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise HTTPException(status_code=413, detail=f"that document is over {limit // 1024 // 1024} MB")
        chunks.append(chunk)
    return b"".join(chunks)


def _copy(source: BinaryIO, case: Case, token: str) -> Any:
    target = proofimport.staging_dir(case, token) / UPLOAD
    with target.open("wb") as out:
        shutil.copyfileobj(source, out)
    return target


@router.post("/cases/{case_id}/osa-imports")
async def start_import(case_id: str, request: Request) -> dict[str, Any]:
    """Stage an OSA document and answer its preview. The body is the document itself as
    JSON (``application/json`` or any ``+json`` type, such as ``application/vnd.osa+json``),
    or a form whose ``file`` is a ``.osa.json`` or a ``.osa.zip``. Nothing enters
    the case and nothing is fetched."""
    case = get_case(case_id)
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind == "application/json" or (kind.startswith("application/") and kind.endswith("+json")):
        raw = await _body(request, osaimport.MAX_DOCUMENT_BYTES)
        token = osaimport.open_import(case, "document")
        return await _staged(case, token, lambda: osaimport.stage_document(case, token, raw))
    if kind == "multipart/form-data":
        async with request.form(max_files=1, max_fields=2) as form:
            upload = form.get("file")
            if not isinstance(upload, UploadFile):
                raise HTTPException(status_code=422, detail="send the document as the form's file")
            token = osaimport.open_import(case, upload.filename or "")
            received = upload.file

            def stage() -> None:
                osaimport.stage_upload(case, token, _copy(received, case, token))

            return await _staged(case, token, stage)
    raise HTTPException(status_code=415, detail="send an OSA document as JSON, or as a file")


async def _staged(case: Case, token: str, stage: Any) -> dict[str, Any]:
    """Stage a document and read its preview, or refuse it with a sentence and leave no
    staging behind: a document is somebody else's file, and nothing in it answers a crash."""
    try:
        await run_in_threadpool(stage)
        preview = await run_in_threadpool(osaimport.preview, case, token)
    except CaseError as exc:
        proofimport.discard(case, token)
        raise _refused(exc) from exc
    except Exception as exc:
        proofimport.discard(case, token)
        LOG.warning("an OSA document could not be read", exc_info=True)
        raise HTTPException(status_code=400, detail="that document cannot be read") from exc
    return {"token": token, "preview": preview}


@router.get("/cases/{case_id}/osa-imports/{token}")
def read_import(case_id: str, token: str) -> dict[str, Any]:
    case = get_case(case_id)
    _open(case, token)
    return osaimport.preview(case, token)


@router.post("/cases/{case_id}/osa-imports/{token}/fetch")
def fetch(case_id: str, token: str, body: FetchIn) -> dict[str, str]:
    """Download the footage one cited source links to into the staging directory, as the
    Media Library downloads, without filing it. Only an address the source states."""
    case = get_case(case_id)
    _open(case, token)
    try:
        osaimport.source_of(case, token, body.source, body.url)
        # the downloaders follow their own redirects; the address the document hands
        # them is at least one on the internet, never this machine or its network
        osaimport.public_addresses(body.url)
    except CaseError as exc:
        raise _refused(exc) from exc
    stage = proofimport.staging_dir(case, token)
    ensure_dir(stage)
    cookies = (
        media_engine.cookies_from_preference(config.load_settings().get("download_cookies"))
        if body.use_cookies
        else None
    )

    def work(set_progress):
        def hook(d):
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                done = d.get("downloaded_bytes") or 0
                set_progress({"percent": round(done * 100 / total, 1) if total else None})
            elif d.get("status") == "finished":
                set_progress({"percent": 100, "stage": "processing"})

        result = media_engine.fetch_url(
            case, body.url, progress_hook=hook, index=body.index, cookies=cookies, stage=stage,
        )
        staged = result.get("staged")
        if not staged:
            return result  # a picker, a login wall
        osaimport.stage_footage(case, token, body.source.lower(), staged, body.url)
        return {"staged": staged, "preview": osaimport.preview(case, token)}

    return {"job_id": jobs.start("osa-import", work)}


@router.post("/cases/{case_id}/osa-imports/{token}/attach")
async def attach(case_id: str, token: str, request: Request) -> dict[str, Any]:
    """Give a cited source its footage from the computer: the answer to a link that is
    gone, or a file no link reaches. A form with ``file`` and ``source``."""
    case = get_case(case_id)
    _open(case, token)
    async with request.form(max_files=1, max_fields=3) as form:
        upload, source = form.get("file"), form.get("source")
        if not isinstance(upload, UploadFile) or not isinstance(source, str) or not source:
            raise HTTPException(status_code=422, detail="send the file and the source it is for")
        try:
            osaimport.source_of(case, token, source)
        except CaseError as exc:
            raise _refused(exc) from exc
        stage = proofimport.staging_dir(case, token)
        name = media_engine.safe_filename(upload.filename or "attachment")
        path = media_engine.unique_path(stage, name)
        original = upload.filename or name
        chosen = source.lower()
        received = upload.file

        def keep() -> dict[str, Any]:
            with path.open("wb") as out:
                shutil.copyfileobj(received, out)
            staged = media_engine.stage_descriptor(path, {"type": "manual", "original_name": original})
            return osaimport.stage_footage(case, token, chosen, staged)

        try:
            staged = await run_in_threadpool(keep)
        except CaseError as exc:
            raise _refused(exc) from exc
    return {"staged": staged, "preview": osaimport.preview(case, token)}


@router.post("/cases/{case_id}/osa-imports/{token}/commit")
def commit(case_id: str, token: str, body: CommitIn) -> dict[str, Any]:
    """Land the events asked for as leads on their scenes, then let the staging go."""
    case = get_case(case_id)
    _open(case, token)
    try:
        done = osaimport.commit(case, token, body.events)
    except CaseError as exc:
        raise _refused(exc) from exc
    proofimport.discard(case, token)
    for video in dict.fromkeys(one["video"] for one in done["landed"]):
        events.publish({"type": "scenes", "case_id": case.id, "video": video})
    if done["landed"]:
        say_geolocating(case)
    return done


@router.delete("/cases/{case_id}/osa-imports/{token}")
def discard(case_id: str, token: str) -> dict[str, bool]:
    case = get_case(case_id)
    _open(case, token)
    proofimport.discard(case, token)
    return {"discarded": True}


@router.post("/cases/{case_id}/scenes/{draft}/osa-pictures")
def fetch_picture(case_id: str, draft: str, body: PictureIn) -> dict[str, Any]:
    """Fetch one proof picture an imported geolocation only links, on the analyst's press,
    and keep it with the file's work. Answers the scene's imported geolocations."""
    case = get_case(case_id)
    try:
        answer = osaimport.fetch_picture(case, body.video, draft, body.event, body.at)
    except CaseError as exc:
        raise _refused(exc, 409) from exc
    say_geolocating(case)
    return answer
