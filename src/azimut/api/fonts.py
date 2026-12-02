"""REST API for the analyst's font library (Settings → Fonts).

App-wide, like the icon library: the fonts span every case. A proof names the
family it is set in (`own:<slug>`) and the browser draws it with the faces served
here, so nothing here is ever read by a case. Touches no network.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..engine import fontlibrary

router = APIRouter(prefix="/api", tags=["fonts"])

#: How many files one import request carries. The browser sends a large family in
#: several requests (`frontend/src/lib/fontLibrary.svelte.js`).
MAX_FILES_PER_REQUEST = 20


@router.get("/fonts")
def list_fonts() -> dict[str, Any]:
    return fontlibrary.listing()


@router.get("/fonts/{key}")
def font_file(key: str) -> FileResponse:
    """One face's file. Cached hard: the key is the file's own hash."""
    try:
        path, media_type = fontlibrary.face_file(key)
    except fontlibrary.FontError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type=media_type,
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


@router.post("/fonts")
def import_fonts(files: list[UploadFile]) -> dict[str, Any]:
    """TrueType and OpenType files filed in the library, grouped by family.

    Read one at a time, each bounded by `fontlibrary.MAX_FILE_BYTES`, so a request
    never holds more than one file in memory. A plain `def`: fontTools reads each
    file's tables off the event loop.
    """
    if len(files) > MAX_FILES_PER_REQUEST:
        raise HTTPException(status_code=413, detail=f"send at most {MAX_FILES_PER_REQUEST} fonts at once")

    def read() -> Iterator[tuple[str, bytes]]:
        for upload in files:
            yield (upload.filename or "font")[:300], upload.file.read(fontlibrary.MAX_FILE_BYTES + 1)

    return fontlibrary.add_files(read())


class FontRemoveIn(BaseModel):
    families: list[Annotated[str, Field(max_length=fontlibrary.FAMILY_ID_MAX,
                                        pattern=fontlibrary.FAMILY_ID_PATTERN)]] = Field(
        min_length=1, max_length=fontlibrary.MAX_FACES)


@router.post("/fonts/remove")
def remove_fonts(body: FontRemoveIn) -> dict[str, Any]:
    """Families out of the library. A proof set in one keeps its name and draws in
    the fallback face until the family is imported again."""
    return fontlibrary.remove(body.families)
