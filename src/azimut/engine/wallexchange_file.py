"""The `.azimut-wall` file: one wall and the facts behind it, for another Azimut.

A zip of three things: `wall.json`, the pictures it needs under `pictures/`, and
`manifest.json`, which says what the file is and gives each part's SHA-256. Nothing in it names
the case it left but the words the sender saw listed.

**Reading one trusts none of it.** The parts are read by the names the manifest gives, each a
name this module could have written, so no path is ever built from the file's own. How far it may
expand is bounded before anything is unzipped and again as it is read, a part whose digest is not
the stated one is refused, and what its JSON holds goes in through the one door every format
uses (`wallexchange.Parcel`).
"""

from __future__ import annotations

import hashlib
import io
import json
import lzma
import re
import zipfile
import zlib
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from .. import __version__
from .walls import WallSpec
from .wallexchange import SAID, ExchangeError, Parcel, crowded, line, name_of, redrawn, text

FORMAT = "azimut-wall"
VERSION = 1
SUFFIX = ".azimut-wall"
WALL = "wall.json"
MANIFEST = "manifest.json"
_PICTURE = re.compile(r"^pictures/[0-9a-f]{64}\.webp$")

MAX_FILE_BYTES = 96 * 1024 * 1024
MAX_JSON_BYTES = 40 * 1024 * 1024
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
MAX_PART_BYTES = 8 * 1024 * 1024
MAX_UNZIPPED_BYTES = 256 * 1024 * 1024
MAX_PARTS = 6_000
MAX_DEPTH = 12
#: What a broken, encrypted or truncated zip raises as it is read.
_BROKEN = (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, NotImplementedError, RuntimeError, EOFError,
           zlib.error, lzma.LZMAError, ValueError, KeyError)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write(parcel: Parcel) -> bytes:
    """A parcel as the file's bytes. The same picture on two cards is stored once."""
    parts: dict[str, bytes] = {}
    pictured: dict[str, str] = {}
    for ident, data in parcel.pictures.items():
        name = f"pictures/{_digest(data)}.webp"
        parts[name] = data
        pictured[ident] = name
    body = {
        "title": parcel.title, "sender": parcel.sender, "word": parcel.word, "day": parcel.day,
        "entities": [{"id": ident, **thing, "picture": pictured.get(ident)} for ident, thing in parcel.things.items()],
        "ties": parcel.ties, "statements": parcel.statements,
        "sources": [{"id": ident, **source} for ident, source in parcel.sources.items()],
        "wall": parcel.spec,
    }
    parts = {WALL: json.dumps(body, ensure_ascii=False, indent=1).encode("utf-8"), **parts}
    manifest = {
        "format": FORMAT, "version": VERSION, "app": f"Azimut {__version__}",
        "made_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files": {name: {"bytes": len(data), "sha256": _digest(data)} for name, data in parts.items()},
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(MANIFEST, json.dumps(manifest, indent=1))
        for name, data in parts.items():
            archive.writestr(name, data, zipfile.ZIP_STORED if name.endswith(".webp") else zipfile.ZIP_DEFLATED)
    return out.getvalue()


def _json(data: bytes) -> Any:
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise ExchangeError("this wall file is damaged") from exc
    _shallow(value)
    return value


def _shallow(value: Any) -> None:
    """Refuse what a wall never is: nested past any field it has."""
    level = [value]
    for _ in range(MAX_DEPTH):
        level = [inner for one in level for inner in
                 (one.values() if isinstance(one, dict) else one if isinstance(one, list) else ())]
        if not level:
            return
    raise ExchangeError("this wall file is damaged")


def _part(archive: zipfile.ZipFile, name: str, limit: int) -> bytes:
    with archive.open(name) as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ExchangeError("this wall file is larger than a wall can be", 413)
    return data


def _rows(value: Any) -> list[dict[str, Any]]:
    return [one for one in value if isinstance(one, dict)] if isinstance(value, list) else []


def _ids(value: Any) -> list[str]:
    return [one for one in value if isinstance(one, str)] if isinstance(value, list) else []


def read(data: bytes) -> Parcel:
    """The parcel a file holds, or `ExchangeError` in a sentence."""
    if crowded(data, MAX_PARTS):
        raise ExchangeError("this wall file is larger than a wall can be", 413)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if sum(max(0, entry.file_size) for entry in archive.infolist()) > MAX_UNZIPPED_BYTES:
                raise ExchangeError("this wall file is larger than a wall can be", 413)
            manifest = _json(_part(archive, MANIFEST, MAX_MANIFEST_BYTES))
            if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or not isinstance(manifest.get("files"), dict):
                raise ExchangeError("this is not a wall made by Azimut")
            version = manifest.get("version")
            if not isinstance(version, int) or version < 1:
                raise ExchangeError("this is not a wall made by Azimut")
            if version > VERSION:
                raise ExchangeError("this wall was made by a newer Azimut; update this one to read it")
            parts: dict[str, bytes] = {}
            for name, stated in manifest["files"].items():
                if name != WALL and not _PICTURE.match(name):
                    continue
                held = _part(archive, name, MAX_JSON_BYTES if name == WALL else MAX_PART_BYTES)
                if not isinstance(stated, dict) or stated.get("sha256") != _digest(held):
                    raise ExchangeError("this wall file is damaged: a part of it is not the one that was sent")
                parts[name] = held
    except ExchangeError:
        raise
    except _BROKEN as exc:
        raise ExchangeError("this wall file cannot be opened") from exc
    body = _json(parts.get(WALL, b""))
    if not isinstance(body, dict):
        raise ExchangeError("this wall file is damaged")
    return _parcel(body, parts)


def _parcel(body: dict[str, Any], parts: dict[str, bytes]) -> Parcel:
    parcel = Parcel("wall", title=line(body.get("title"), 120), sender=line(body.get("sender"), 120), word=text(body.get("word"), 2000))
    #: By part: `write` stores a picture once for every card that has it.
    redone: dict[str, bytes | None] = {}
    for entity in _rows(body.get("entities")):
        ident, attrs = name_of(entity.get("id")), entity.get("attrs")
        if not ident or not parcel.add_thing(ident, str(entity.get("type") or ""), entity.get("label"), attrs if isinstance(attrs, dict) else {}):
            continue
        part = str(entity.get("picture") or "")
        if part in parts and part not in redone:
            redone[part] = redrawn(parts[part])
        if picture := redone.get(part):
            parcel.pictures[ident] = picture
    for source in _rows(body.get("sources")):
        parcel.add_source(name_of(source.get("id")), source.get("label"), by=source.get("by"), at=source.get("at"),
                          reliability=source.get("reliability"), url=source.get("url"), witness=source.get("witness"), who=source.get("who"))
    for tie in _rows(body.get("ties")):
        parcel.add_tie(str(tie.get("type") or ""), name_of(tie.get("from")), name_of(tie.get("to")),
                       confidence=tie.get("confidence"), nature=tie.get("nature"), cites=_ids(tie.get("cites")))
    for one in _rows(body.get("statements")):
        other = one.get("joins") or one.get("at")
        parcel.add_statement(
            str(one.get("states") or ""), name_of(one.get("about")), name_of(other) if other else None, value=one.get("value"),
            **{key: one.get(key) for key in SAID if key not in ("states", "value")},
            cites=_ids(one.get("cites")), contradicts=_ids(one.get("contradicts")), ident=line(one.get("id"), 64), label=one.get("label"),
        )
    if isinstance(body.get("wall"), dict):
        try:
            parcel.spec = WallSpec.model_validate(body["wall"]).model_dump(mode="json")
            parcel.day = parcel.spec["day"]
            parcel.sides = {ident: side for ident, side in parcel.spec["orbat"]["sides"].items() if ident in parcel.things}
        except ValidationError:
            parcel.left["the layout of the wall"] += 1
    return parcel
