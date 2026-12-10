"""Importing geolocations in OSA, the open format tools exchange them in.

An OSA event is somebody else's geolocation: a place, the sources it was read from,
the points their proof names and who answers for it. **It lands as leads to check,
never as a proof.** Each event goes onto a scene to geolocate of the file that is its
footage, as leads the analyst finds on the map while geolocating that scene, and the
analyst proves it through Geo Proof's lead list like any other scene, or abandons it.

**One road, two entrances.** A `.osa.json` or a `.osa.zip` dropped on the Media
Library, and one event an agent sends over the local API as a JSON document, are
staged the same way (`proofimport.open_import`, under ``media/.dl/<token>/``), read the
same way (`preview`) and land the same way (`commit`). Staging writes nothing to the
case and reaches no network; the sweep clears what nobody came back for.

**The footage** is the first source the event cites, in role order (direct, not
assessed, indirect, context), that the import holds: a file of the case with the
same bytes (``sha256`` or ``original_sha256``) or downloaded from one of its links,
the file the package carries, or one the analyst downloaded or attached for it.
Failing those, the first one with a link waits for the analyst's Download press, and
an event with no footage at all is left out with a way to attach the file. A link
stays a link until the analyst asks for what it points at.

**Where it lands** follows the rules a mark from the Media Library follows
(`geolocate.mark`): the scene of that file at the event's moments
(``azimut:moments`` on its citation of the source, else the whole clip; a picture is
always whole), a live scene about the whole video when the event names a time, else
a new scene named after the event. A scene the analyst abandoned or already proved
is left alone, and so is the whole of a video already cut into passages. The seconds
of the footage whose frames their proof shows (``azimut:frames``) say where to look in
it, never where to cut: the scene's card answers them, and the landing the first.

**What lands.** The concluded place is lead 1 and the points of their proof follow,
each lead saying its role (`inspectwork.LEAD_ROLES`). The event is kept on the scene
word for word with the sources it cites (``scene["osa"]``), so the fields Azimut does
not read, prefixed extensions included, can be written back by an export. The proof
pictures a package carries are kept in the work's own folder
(`layout.session_osa_rel`); one only linked is fetched when the analyst asks.

**Importing again updates.** An event is found by its id wherever it landed. What the
import wrote last (``said``) is how the analyst's own edits are told apart: a lead they
moved or deleted, a scene they renamed or retimed, stays theirs. A proved or abandoned
scene is left as it is. An event that is one of the case's own proofs, exported and
brought back (`osa.event_ids`), lands nothing: it is proved here already.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import lzma
import math
import re
import shutil
import socket
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Callable
from urllib.parse import urlsplit

import httpx

from .. import layout
from ..workspace import CaseError, _new_id
from . import artifacts, filescreen, geolocate, inspectwork, proofimport
from . import media as media_engine
from . import osa as osa_engine
from . import scenes as scenes_engine
from .tiles import USER_AGENT

if TYPE_CHECKING:
    from ..workspace import Case

LOG = logging.getLogger(__name__)

#: The kind of import a staging directory holds (`proofimport.open_import`).
KIND = "osa"
#: Provenance on every file this road files.
BY = "osa-import"
#: The document as staged, whether it came alone or out of a package.
DOCUMENT = "document.osa.json"
#: A package as staged, kept until the commit takes its files out of it.
PACKAGE = "package.osa.zip"
#: Where a package keeps its document and its files (OSA, "The package").
PACKAGE_DOCUMENT = "document.osa.json"
PACKAGE_FILE = re.compile(r"^files/([0-9a-f]{64})(?:\.[A-Za-z0-9]{1,10})?$")

#: Bounds on what a document may hold, checked before anything else reads it.
MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
MAX_EVENTS = 1000
MAX_MEMBERS = 10_000
#: The most one event may weigh with the sources it cites, as kept on its scene: a
#: work holds at most `inspectwork.MAX_SPEC_BYTES`.
MAX_RECORD_BYTES = 64 * 1024
#: The proof pictures one event keeps, and the most one may weigh.
MAX_PICTURES = 8
MAX_PICTURE_BYTES = proofimport.MAX_PICTURE_BYTES
#: The largest file a package may hand over as footage.
MAX_PACKAGE_FILE = 8 * 1024 * 1024 * 1024
MAX_TITLE = 255
MAX_AUTHORS = 10
MAX_TIMES = 20
MAX_LINKS = 10
MAX_CARD_TEXT = 4000
#: How deeply an event and the sources it cites may nest. Kept on a scene, they are read
#: back with every Inspect work, and a work nested past what its answer can serialize
#: would leave that file's work unreadable: no field OSA writes nests past a few levels.
MAX_DEPTH = 32

#: What a corrupt, encrypted or truncated package raises as it is read: refused, never
#: answered as a crash. `RuntimeError` is an encrypted member asking for a password.
UNREADABLE_ZIP = (
    zipfile.BadZipFile, zipfile.LargeZipFile, OSError, NotImplementedError, RuntimeError,
    EOFError, zlib.error, lzma.LZMAError, ValueError,
)

#: The OSA versions this reads. A newer 0.x is read too, and the preview says so.
READ_MINORS = (5, 6)
SCHEMA = re.compile(r"^https://open-geolocation\.org/osa/schemas/0\.(\d+)\.(\d+)/document\.schema\.json$")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")

#: Azimut's own extension: the moments of a video a geolocation is about, in seconds,
#: on the event's citation of that source (written by the export too).
MOMENTS = "azimut:moments"
#: Azimut's own extension: the seconds of a video whose frames a geolocation shows, on
#: the event's citation of that source (written by the export too). Where to look in the
#: video, never a cut: the scene still lands by its moments.
FRAMES = osa_engine.FRAMES
#: The most of those seconds an import reads off one citation.
MAX_FRAMES = 100
#: Azimut's own extension, on the event: the further points a proof concludes on,
#: ``{lat, lng, label?}``, one with ``pov: true`` the camera of a proof with no footage to cite.
POINTS = "azimut:points"
#: Which cited source is the footage first: what shows the act, then what is not
#: assessed, then its consequences, then the rest.
ROLE_ORDER = {"direct": 0, "": 1, "indirect": 2, "context": 3}
POINT_ROLES = ("camera", "landmark", "candidate")
CONFIDENCES = ("certain", "probable", "possible", "refuted")
TIME_ROLES = ("occurred", "observed", "valid")
#: A file the case can geolocate, by the suffix it is filed under. Fixed here rather
#: than read from the system's table, which differs between the three systems.
SUFFIXES = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif",
    "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
    "video/x-matroska": ".mkv", "video/x-msvideo": ".avi", "video/mpeg": ".mpg",
}

#: What the preview says an event would do.
NEW = "new"  # a new scene of its file
ADDED = "added"  # onto a scene the file already has
UPDATE = "update"
UNCHANGED = "unchanged"
OLDER = "older"
PROVED = "proved"
ABANDONED = "abandoned"
PASSAGES = "passages"
UNREADABLE = "unreadable"
OWN = "own"  # one of this case's own proofs, exported and brought back
LANDING = (NEW, ADDED, UPDATE)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _text(value: Any, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def _number(value: Any, bound: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except OverflowError:  # an integer of hundreds of digits is no coordinate
        return None
    return number if math.isfinite(number) and -bound <= number <= bound else None


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _web(url: Any) -> str:
    """An address worth showing as a link or fetching: http or https, or "". One that does
    not even parse (``http://[::1``) is no address, never an error."""
    if not isinstance(url, str) or len(url) > 4000:
        return ""
    try:
        return url.strip() if media_engine.is_address(url) else ""
    except ValueError:
        return ""


# -- reading a document ----------------------------------------------------------------


@dataclass
class Document:
    version: str
    newer: bool
    producer: dict[str, str]
    license: str
    events: list[Any]
    sources: dict[str, dict[str, Any]]
    #: Each cited source's shape, judged once per document however many events cite it.
    faults: dict[str, str | None] = field(default_factory=dict)


def read_document(raw: bytes) -> Document:
    """An OSA document, checked as far as it must be before any event is read: an object
    naming an OSA schema this reads, with lists of events and sources. Every event is
    read on its own afterwards (`read_event`), so one broken event leaves the rest."""
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise CaseError(f"that document is over {MAX_DOCUMENT_BYTES // 1024 // 1024} MB")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise CaseError("that file is not JSON") from exc
    except RecursionError as exc:
        raise CaseError("that document is nested too deeply to read") from exc
    schema = data.get("$schema") if isinstance(data, dict) else None
    found = SCHEMA.match(schema) if isinstance(schema, str) else None
    if not isinstance(data, dict) or found is None:
        raise CaseError("that file is not an OSA document")
    minor = int(found.group(1))
    if minor < READ_MINORS[0]:
        raise CaseError(f"OSA 0.{minor} is older than Azimut reads (0.{READ_MINORS[0]})")
    events = _list(data.get("events"))
    if len(events) > MAX_EVENTS:
        raise CaseError(f"that document holds over {MAX_EVENTS} events")
    sources: dict[str, dict[str, Any]] = {}
    for source in _list(data.get("sources")):
        ident = source.get("id") if isinstance(source, dict) else None
        if isinstance(ident, str) and ident.lower() not in sources:
            sources[ident.lower()] = source
    producer = _object(data.get("producer"))
    return Document(
        version=f"0.{minor}.{found.group(2)}",
        newer=minor > READ_MINORS[-1],
        producer={"tool": _text(producer.get("tool"), 64), "version": _text(producer.get("version"), 64)},
        license=_text(data.get("license"), 400),
        events=events,
        sources=sources,
    )


class Unreadable(ValueError):
    """An event the import cannot read, and why, in a few words."""


@dataclass
class Event:
    id: str
    title: str
    lat: float
    lon: float
    radius: float | None
    confidence: str
    #: The points that become leads, the concluded place first: ``key``, ``role``,
    #: ``lat``, ``lon``, ``label`` and ``radius_m`` when they say one.
    points: list[dict[str, Any]]
    #: The sources it cites, in its order: ``id``, ``role``, ``moments`` (None: not said),
    #: ``frames`` (the seconds whose frames it shows, maybe none).
    cited: list[dict[str, Any]]
    authors: list[dict[str, str]]
    tool: str
    updated_at: str
    graphic: bool
    raw: dict[str, Any]
    sources: list[dict[str, Any]] = field(default_factory=list)
    digest: str = ""


def _moments(value: Any) -> list[inspectwork.Moment] | None:
    """The moments a citation says the event shows, or None when it says none it can."""
    if not isinstance(value, list) or not value or not isinstance(value[0], dict):
        return None
    first, *rest = value
    try:
        time = inspectwork._scene_time({"start": first.get("start"), "end": first.get("end"), "more": rest})
    except CaseError:
        return None
    return inspectwork.scene_moments(time)


def _frames(value: Any) -> list[float]:
    """The seconds a citation says the geolocation shows frames at (`FRAMES`), ascending,
    each once, to the millisecond; what does not read as a second is left out."""
    seconds = {round(at, 3) for one in _list(value)[:MAX_FRAMES] if (at := inspectwork._seconds(one)) is not None}
    return sorted(seconds)


def _shape_fault(value: Any) -> str | None:
    """Why a JSON value cannot be kept, judged by its shape before its bytes, or None.

    Walked without recursion, so no depth can make the walk run out of stack, and under a
    budget of nodes: a value of more nodes than `MAX_RECORD_BYTES` cannot fit in that many
    bytes, so the walk stops there rather than visit millions of them."""
    seen = 0
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        item, level = stack.pop()
        children: Any = item.values() if isinstance(item, dict) else item
        if level > MAX_DEPTH:
            return f"nests deeper than {MAX_DEPTH} levels"
        for child in children:
            seen += 1
            if seen > MAX_RECORD_BYTES:
                return f"is too large to keep (over {MAX_RECORD_BYTES // 1024} KB)"
            if isinstance(child, (dict, list)):
                stack.append((child, level + 1))
    return None


def _source_fault(document: Document, source_id: str) -> str | None:
    """A cited source's fault, judged once per document: its shape, then its size, which
    a source of few nodes and long strings can pass the shape with."""
    if source_id not in document.faults:
        source = document.sources[source_id]
        fault = _shape_fault(source)
        if fault is None and len(json.dumps(source, ensure_ascii=False).encode("utf-8")) > MAX_RECORD_BYTES:
            fault = f"is too large to keep (over {MAX_RECORD_BYTES // 1024} KB)"
        document.faults[source_id] = fault
    return document.faults[source_id]


def read_event(raw: Any, document: Document) -> Event:
    """One event, read as far as a lead needs, or `Unreadable` with why."""
    if not isinstance(raw, dict):
        raise Unreadable("it is not an object")
    fault = _shape_fault(raw)
    if fault:
        raise Unreadable(f"it {fault}")
    ident = raw.get("id")
    ident = ident.lower() if isinstance(ident, str) else ""
    if not UUID.match(ident):
        raise Unreadable("its id is not a UUID")
    title = _text(raw.get("title"), MAX_TITLE)
    if not title:
        raise Unreadable("it has no title")
    location = _object(raw.get("location"))
    lat, lon = _number(location.get("lat"), 90), _number(location.get("lng"), 180)
    if lat is None or lon is None:
        raise Unreadable("its place cannot be read")
    radius = _number(location.get("radius_m"), inspectwork.MAX_LEAD_RADIUS)
    radius = radius if radius is not None and radius > 0 else None
    confidence = str(location.get("confidence")) if location.get("confidence") in CONFIDENCES else ""
    place: dict[str, Any] = {"key": "location", "role": "location", "lat": lat, "lon": lon}
    if radius is not None:
        place["radius_m"] = radius
    proof = _object(raw.get("proof"))
    # Azimut's own points (`azimut:points`), on the event where its export writes them: a
    # camera with no footage to cite reads as one of their camera points, the rest as
    # places concluded on
    ours = [
        {**one, "role": "camera" if one.get("pov") is True else "location"}
        for one in _list(raw.get(POINTS)) if isinstance(one, dict)
    ]
    points = [place, *_points([*_list(proof.get("points")), *ours])]
    cited: list[dict[str, Any]] = []
    for citation in _list(raw.get("sources")):
        source_id = citation.get("id") if isinstance(citation, dict) else None
        if not isinstance(source_id, str) or not source_id:
            continue
        role = citation.get("role")
        role = role if isinstance(role, str) and role in ROLE_ORDER else ""
        cited.append({
            "id": source_id.lower(), "role": role, "moments": _moments(citation.get(MOMENTS)),
            "frames": _frames(citation.get(FRAMES)),
        })
    if not cited:
        raise Unreadable("it cites no source")
    authors = _authors(raw)
    origin = _object(raw.get("origin"))
    known = [c["id"] for c in cited if c["id"] in document.sources]
    for source_id in known:
        fault = _source_fault(document, source_id)
        if fault:
            raise Unreadable(f"a source it cites {fault}")
    sources = [document.sources[source_id] for source_id in known]
    event = Event(
        id=ident,
        title=title,
        lat=lat,
        lon=lon,
        radius=radius,
        confidence=confidence,
        points=points,
        cited=cited,
        authors=authors,
        tool=_text(origin.get("tool"), 64) or document.producer["tool"],
        updated_at=_text(raw.get("updated_at"), 64),
        graphic=any(source.get("graphic") is True for source in sources),
        raw=raw,
        sources=sources,
    )
    try:
        kept = json.dumps({"event": raw, "sources": sources}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        # what the event says, without when it says it changed: a producer that moves
        # `updated_at` with anything (Azimut's own export does) changes nothing by it
        said = json.dumps(
            {"event": {k: v for k, v in raw.items() if k != "updated_at"}, "sources": sources},
            sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        )
    except (RecursionError, ValueError, TypeError) as exc:
        raise Unreadable("it is nested too deeply to keep") from exc
    if len(kept.encode("utf-8")) > MAX_RECORD_BYTES:
        raise Unreadable(f"it is too large to keep (over {MAX_RECORD_BYTES // 1024} KB)")
    event.digest = hashlib.sha256(said.encode("utf-8")).hexdigest()
    return event


def _points(raw: list[Any]) -> list[dict[str, Any]]:
    """The points of their proof that become leads, each with the key an import finds it by
    again: ``<role>:<name>`` when its whole name names one point of the role, else
    ``<role>#<rank>`` among that role's points no name tells apart, two spellings no name
    and no rank share.
    OSA gives a point no id; a re-import matches a ranked point by its exact place first
    (`_rekeyed`), so taking one out does not shift the others. A place concluded on beside
    the first (`azimut:points`) is a ``location`` point keyed apart from the event's own."""
    read: list[dict[str, Any]] = []
    for point in raw:
        if not isinstance(point, dict) or point.get("role") not in (*POINT_ROLES, "location"):
            continue
        lat, lon = _number(point.get("lat"), 90), _number(point.get("lng"), 180)
        if lat is None or lon is None:
            continue
        one: dict[str, Any] = {"role": point["role"], "lat": lat, "lon": lon}
        label = _text(point.get("label"), inspectwork.MAX_SCENE_LABEL)
        if label:
            one["label"] = label
        read.append(one)
    names: dict[tuple[str, str], int] = {}
    for one in read:
        if "label" in one:
            names[(one["role"], one["label"])] = names.get((one["role"], one["label"]), 0) + 1
    ranks: dict[str, int] = {}
    for one in read:
        if "label" in one and names[(one["role"], one["label"])] == 1:
            one["key"] = f"{one['role']}:{one['label']}"
            continue
        # ranked among the points of its role a name does not tell apart
        ranks[one["role"]] = ranks.get(one["role"], 0) + 1
        one["key"] = f"{one['role']}#{ranks[one['role']]}"
    return read


def _authors(raw: dict[str, Any]) -> list[dict[str, str]]:
    """Who answers for an event: each name, and the address that identifies them."""
    out = []
    for author in _list(raw.get("authors")):
        name = _text(author.get("name"), 200) if isinstance(author, dict) else ""
        if name:
            out.append({"name": name, **({"url": _web(author.get("url"))} if _web(author.get("url")) else {})})
    return out[:MAX_AUTHORS]


def _instant(value: str) -> datetime | None:
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else stamp.replace(tzinfo=timezone.utc)


# -- staging ---------------------------------------------------------------------------


def open_import(case: Case, name: str) -> str:
    """Mint a staging directory for one document or package (`proofimport.open_import`)."""
    return proofimport.open_import(case, KIND, name=_text(name, 200) or "document", package=None, held={})


def _draft(case: Case, token: str) -> dict[str, Any]:
    return proofimport.read_draft(case, token, KIND)


def _stage(case: Case, token: str) -> Path:
    return proofimport.staging_dir(case, token)


def stage_document(case: Case, token: str, raw: bytes) -> None:
    """Hold a document sent alone, refusing it here when it is no OSA document."""
    _draft(case, token)
    read_document(raw)
    (_stage(case, token) / DOCUMENT).write_bytes(raw)


def stage_upload(case: Case, token: str, path: Path) -> None:
    """Hold an uploaded file already written into the staging directory: a package, read
    for its document and the files it lists, or a document alone."""
    draft = _draft(case, token)
    with path.open("rb") as head:
        packaged = head.read(4) == b"PK\x03\x04"
    if not packaged:
        if path.stat().st_size > MAX_DOCUMENT_BYTES:
            raise CaseError(f"that document is over {MAX_DOCUMENT_BYTES // 1024 // 1024} MB")
        raw = path.read_bytes()
        path.unlink(missing_ok=True)
        stage_document(case, token, raw)
        return
    package = _stage(case, token) / PACKAGE
    if path != package:
        shutil.move(str(path), str(package))
    members: dict[str, dict[str, Any]] = {}
    try:
        with zipfile.ZipFile(package) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_MEMBERS:
                raise CaseError(f"that package holds over {MAX_MEMBERS} files")
            document = next((info for info in infos if info.filename == PACKAGE_DOCUMENT), None)
            if document is None:
                raise CaseError("that package holds no document.osa.json")
            if document.file_size > MAX_DOCUMENT_BYTES:
                raise CaseError(f"that document is over {MAX_DOCUMENT_BYTES // 1024 // 1024} MB")
            with archive.open(document) as handle:
                raw = handle.read(MAX_DOCUMENT_BYTES + 1)
            # A name is read for the digest it carries and never used as a path, so a
            # member named to climb out of the folder names nothing here.
            for info in infos:
                found = PACKAGE_FILE.match(info.filename)
                if found and not info.is_dir() and found.group(1) not in members:
                    members[found.group(1)] = {"name": info.filename, "size": int(info.file_size)}
    except UNREADABLE_ZIP as exc:
        raise CaseError("that package cannot be read") from exc
    stage_document(case, token, raw)
    draft["package"] = {"members": members}
    proofimport.write_draft(case, token, draft)


def _held(draft: dict[str, Any]) -> dict[str, dict[str, Any]]:
    held = draft.get("held")
    return {k: v for k, v in held.items() if isinstance(v, dict)} if isinstance(held, dict) else {}


def _members(draft: dict[str, Any]) -> dict[str, dict[str, Any]]:
    package = draft.get("package")
    members = package.get("members") if isinstance(package, dict) else None
    return {k: v for k, v in members.items() if isinstance(v, dict)} if isinstance(members, dict) else {}


def _document(case: Case, token: str) -> Document:
    try:
        raw = (_stage(case, token) / DOCUMENT).read_bytes()
    except OSError as exc:
        raise CaseError("this import is no longer open") from exc
    return read_document(raw)


def _source_urls(source: dict[str, Any]) -> list[str]:
    """Where a source can be fetched from, the address serving its very bytes first."""
    media = _object(source.get("media"))
    urls = [_web(media.get("url"))]
    for link in _list(source.get("links")):
        if isinstance(link, dict):
            urls.append(_web(link.get("url")))
    return [url for url in dict.fromkeys(urls) if url][:MAX_LINKS]


def _post_urls(source: dict[str, Any]) -> list[str]:
    """The posts a source was published at, the addresses a download records."""
    return [
        url for link in (_list(source.get("links")))
        if isinstance(link, dict) and (url := _web(link.get("url")))
    ][:MAX_LINKS]


def _digests(source: dict[str, Any]) -> list[str]:
    media = _object(source.get("media"))
    return [
        d.lower() for d in (media.get("sha256"), media.get("original_sha256"))
        if isinstance(d, str) and DIGEST.match(d.lower())
    ]


def _mime(source: dict[str, Any]) -> str:
    media = _object(source.get("media"))
    mime = media.get("mime")
    return mime.lower() if isinstance(mime, str) else ""


def _inspectable(source: dict[str, Any]) -> bool:
    """Whether a source may be footage: a picture or a video, or not said yet."""
    mime = _mime(source)
    return not mime or mime.startswith(("image/", "video/"))


def stage_footage(case: Case, token: str, source_id: str, staged: dict[str, Any], url: str = "") -> dict[str, Any]:
    """Hold a file downloaded or attached for one cited source, replacing what it held."""
    draft = _draft(case, token)
    if staged.get("kind") not in ("image", "video"):
        (_stage(case, token) / str(Path(str(staged.get("filename") or "")).name)).unlink(missing_ok=True)
        raise CaseError("that file is not a picture or a video")
    held = _held(draft)
    before = held.get(source_id)
    if before and before.get("filename") != staged.get("filename"):
        (_stage(case, token) / str(Path(str(before.get("filename") or "")).name)).unlink(missing_ok=True)
    held[source_id] = {**staged, **({"for_url": url} if url else {})}
    draft["held"] = held
    proofimport.write_draft(case, token, draft)
    return held[source_id]


def source_of(case: Case, token: str, source_id: str, url: str = "") -> dict[str, Any]:
    """A source the staged document holds, checked before anything is fetched for it:
    ``url``, when given, must be one of the addresses it states."""
    _draft(case, token)
    source = _document(case, token).sources.get(source_id.lower())
    if source is None:
        raise CaseError("that source is not in the document")
    if url and url not in _source_urls(source):
        raise CaseError("that address is not one the source states")
    return source


# -- where an event lands --------------------------------------------------------------


@dataclass
class Footage:
    """The file an event is geolocated on, as far as the import holds it."""

    state: str  # case, package, held, linked, none
    source: str = ""
    path: str = ""  # a file of the case
    kind: str = ""
    title: str = ""
    size: int = 0
    links: list[str] = field(default_factory=list)
    #: A file downloaded or attached whose bytes are not the ones the document names.
    other_bytes: bool = False

    def answer(self) -> dict[str, Any]:
        out: dict[str, Any] = {"state": self.state, "source": self.source, "links": self.links}
        for key in ("path", "kind", "title"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        if self.size:
            out["size"] = self.size
        if self.other_bytes:
            out["other_bytes"] = True
        return out


def _case_file(case: Case, entity: dict[str, Any] | None) -> tuple[str, str] | None:
    """A media file of the case that can be geolocated, as (path, kind)."""
    if entity is None or entity.get("type") != "media":
        return None
    path = (entity.get("attrs") or {}).get("path")
    if not isinstance(path, str) or not path:
        return None
    kind = str((media_engine.read_item(case, path) or {}).get("kind") or "")
    return (path, kind) if kind in ("image", "video") else None


def _footage_order(event: Event, document: Document) -> list[str]:
    """The cited sources footage is looked for in, by id. What the event itself says was
    filmed comes first and alone: the source its moments are on (`azimut:moments`), the
    one an ``observed`` time names, the one its camera point stood for. Without any of
    those, every source in role order. Imagery from orbit is never footage."""
    usable = [
        c["id"] for c in event.cited
        if (source := document.sources.get(c["id"])) is not None and _inspectable(source)
        and source.get("capture_device") != "satellite"
    ]
    named = [c["id"] for c in event.cited if c["moments"]]
    named += [
        t["source"].lower() for t in _list(event.raw.get("time"))
        if isinstance(t, dict) and t.get("role") == "observed" and isinstance(t.get("source"), str)
    ]
    named += [
        p["source"].lower() for p in _list(_object(event.raw.get("proof")).get("points"))
        if isinstance(p, dict) and p.get("role") == "camera" and isinstance(p.get("source"), str)
    ]
    said = [one for one in dict.fromkeys(named) if one in usable]
    if said:
        return said
    order = {c["id"]: ROLE_ORDER.get(c["role"], 1) for c in event.cited}
    return sorted(usable, key=lambda one: order.get(one, 1))


def _footage(case: Case, event: Event, document: Document, draft: dict[str, Any]) -> Footage:
    """Which file the event is geolocated on, and how far the import holds it."""
    held, members = _held(draft), _members(draft)
    linked: Footage | None = None
    for sid in _footage_order(event, document):
        source = document.sources[sid]
        for digest in _digests(source):
            found = _case_file(case, case.find_entity(attr="sha256", value=digest))
            if found:
                return _in_case(case, sid, *found)
        for url in _post_urls(source):
            found = _case_file(case, case.find_entity(attr="source_url", value=url))
            if found:
                return _in_case(case, sid, *found)
        if sid in held:
            staged = held[sid]
            same = _case_file(case, case.find_entity(attr="sha256", value=str(staged.get("sha256") or "")))
            if same:
                return _in_case(case, sid, *same)
            return Footage(
                "held", sid, kind=str(staged.get("kind") or ""), title=str(staged.get("title") or staged.get("filename") or ""),
                size=int(staged.get("size") or 0), links=_source_urls(source),
                other_bytes=bool(_digests(source)) and str(staged.get("sha256") or "") not in _digests(source),
            )
        digest = next(iter(_digests(source)), "")
        media = _object(source.get("media"))
        if digest and digest in members and _suffix(source, members[digest]["name"]):
            return Footage(
                "package", sid, kind=_mime(source).split("/")[0] or _kind_of(members[digest]["name"]),
                title=_text(media.get("filename"), 200) or members[digest]["name"].rsplit("/", 1)[-1],
                size=int(members[digest].get("size") or 0), links=_source_urls(source),
            )
        if linked is None and _source_urls(source):
            linked = Footage("linked", sid, links=_source_urls(source))
    return linked or Footage("none")


def _in_case(case: Case, source: str, path: str, kind: str) -> Footage:
    item = media_engine.read_item(case, path)
    return Footage("case", source, path=path, kind=kind, title=scenes_engine.file_title(item, path))


def _kind_of(name: str) -> str:
    kind = media_engine.media_kind(name)
    return kind if kind in ("image", "video") else ""


def _suffix(source: dict[str, Any], member: str) -> str:
    """The suffix a package's file is filed under: its media type's, else its own name's
    when that names a picture or a video, else "" (not a file the case geolocates)."""
    mime = _mime(source)
    if mime in SUFFIXES:
        return SUFFIXES[mime]
    if mime and not mime.startswith(("image/", "video/")):
        return ""
    own = PurePosixPath(member).suffix.lower()
    return own if own and _kind_of(f"x{own}") else ""


def _same_moments(a: list[inspectwork.Moment], b: list[inspectwork.Moment]) -> bool:
    return inspectwork._same_moments(a, b)


@dataclass
class Landing:
    """Where an event goes on its file: a scene there (``scene``) or a new one, or why not."""

    outcome: str
    scene: dict[str, Any] | None = None
    reason: str = ""


def _landing(
    case: Case, path: str, kind: str, moments: list[inspectwork.Moment], specs: list[tuple[str, dict[str, Any]]]
) -> Landing:
    """The scene of a file an event lands on, by the rules a mark follows (`geolocate.mark`)."""
    drafts = geolocate._drafts(case, path)
    if kind == "image":
        moments = []
        if scenes_engine.laid_out_by(specs, path) and geolocate._settled(specs, path, "", kind):
            return Landing(PROVED, reason="Its picture is already proved")
    same = [s for s in drafts if _same_moments(inspectwork.scene_moments(s), moments)]
    live = [s for s in same if not s.get("abandoned")]
    if moments and kind == "video" and not live:
        # a time on a video whose live scene is about the whole of it: that scene holds it
        live = [s for s in drafts if not s.get("abandoned") and not inspectwork.scene_moments(s)]
    if live:
        scene = live[0]
        if geolocate._settled(specs, path, scene["id"], kind):
            return Landing(PROVED, scene, "Its scene is already proved")
        return Landing(ADDED, scene)
    if same:
        return Landing(ABANDONED, same[0], "Its scene was abandoned: bring it back first")
    if kind == "video" and not moments and geolocate.holds_passages(case, path):
        return Landing(PASSAGES, reason="Its video holds passages, so the whole of it is not one place")
    return Landing(NEW)


def _records(case: Case) -> dict[str, tuple[str, dict[str, Any]]]:
    """Every imported event, by its id: the file and the scene it landed on."""
    found: dict[str, tuple[str, dict[str, Any]]] = {}
    for subject, spec in inspectwork.subject_specs(case).items():
        for scene in spec.get("scenes") or []:
            if not isinstance(scene, dict):
                continue
            for record in inspectwork.clean_osa(scene.get("osa")):
                found.setdefault(record["id"], (subject, scene))
    return found


def _record(scene: dict[str, Any], event_id: str) -> dict[str, Any] | None:
    return next((r for r in inspectwork.clean_osa(scene.get("osa")) if r["id"] == event_id), None)


@dataclass
class Plan:
    """What one event of the document would do, and what the commit needs to do it."""

    row: dict[str, Any]
    event: Event | None = None
    footage: Footage | None = None
    video: str = ""
    scene: dict[str, Any] | None = None
    #: The id an unreadable event gives, as written, for a commit asking for it by that id.
    said_id: str = ""


def _moments_on(event: Event, source: str) -> list[inspectwork.Moment]:
    citation = next((c for c in event.cited if c["id"] == source), None)
    return list((citation or {}).get("moments") or [])


def _frames_on(event: Event, source: str) -> list[float]:
    citation = next((c for c in event.cited if c["id"] == source), None)
    return list((citation or {}).get("frames") or [])


def _plan(case: Case, token: str) -> tuple[Document, dict[str, Any], list[Plan]]:
    draft = _draft(case, token)
    document = _document(case, token)
    records = _records(case)
    deleted = set(inspectwork.osa_deleted(inspectwork.subject_specs(case).values()))
    specs = scenes_engine.proof_specs(case)
    own = osa_engine.event_ids(case)
    seen: set[str] = set()
    plans: list[Plan] = []
    for raw in document.events:
        try:
            event = read_event(raw, document)
            if event.id in seen:
                raise Unreadable("it appears twice in the file")
        except Unreadable as exc:
            plans.append(_unreadable(raw, str(exc)))
            continue
        except (TypeError, ValueError, AttributeError, KeyError, RecursionError, OverflowError):
            # a field shaped as nothing OSA writes: that event is refused, the rest read on
            plans.append(_unreadable(raw, "it holds a field Azimut cannot read"))
            continue
        plan = _plan_event(case, event, document, draft, records, specs, own)
        seen.add(event.id)
        if event.id in deleted and event.id not in records and plan.row["ready"]:
            # its scene was deleted by the analyst: offered again, never brought back unasked
            plan.row.update(ticked=False, reason="You deleted it")
        plans.append(plan)
    return document, draft, plans


def _unreadable(raw: Any, why: str) -> Plan:
    title = _text(raw.get("title"), MAX_TITLE) if isinstance(raw, dict) else ""
    ident = raw.get("id") if isinstance(raw, dict) else None
    row = {"id": "", "title": title, "outcome": UNREADABLE, "ready": False, "ticked": False, "reason": f"Not read: {why}"}
    return Plan(row, said_id=ident.lower() if isinstance(ident, str) else "")


def _row(event: Event, outcome: str, ready: bool, reason: str = "") -> dict[str, Any]:
    return {
        "id": event.id,
        "title": event.title,
        "tool": event.tool,
        "authors": [a["name"] for a in event.authors],
        "refuted": event.confidence == "refuted",
        "graphic": event.graphic,
        "outcome": outcome,
        "ready": ready,
        # a place its own authors ruled out is imported only when the analyst asks
        "ticked": ready and event.confidence != "refuted",
        "reason": reason,
        "leads": min(len(event.points), inspectwork.MAX_LEADS),
        "pictures": len(_pictures_of(event.raw)),
    }


def _plan_event(
    case: Case,
    event: Event,
    document: Document,
    draft: dict[str, Any],
    records: dict[str, tuple[str, dict[str, Any]]],
    specs: list[tuple[str, dict[str, Any]]],
    own: set[str],
) -> Plan:
    if event.id in own:
        # the case's own proof, exported and brought back: it is proved here already
        return Plan(_row(event, OWN, False, "Already a proof in this case"), event)
    if event.id in records:
        video, scene = records[event.id]
        record = _record(scene, event.id) or {}
        kind = geolocate._kinds(case, [video]).get(video, "video")
        where = {"video": video, "id": scene["id"], "label": str(scene.get("label") or "")}
        if scene.get("abandoned"):
            row = _row(event, ABANDONED, False, "Abandoned: left as is")
        elif geolocate._settled(specs, video, scene["id"], kind):
            row = _row(event, PROVED, False, "Proved: left as is")
        elif record.get("digest") == event.digest:
            row = _row(event, UNCHANGED, False, "Already imported")
        elif _older(event.updated_at, str(record.get("updated_at") or "")):
            row = _row(event, OLDER, False, "Older than the one imported: left as is")
        else:
            row = _row(event, UPDATE, True)
        return Plan({**row, "scene": where}, event, video=video, scene=scene)
    footage = _footage(case, event, document, draft)
    if footage.state == "none":
        return Plan({**_row(event, NEW, False, "No footage"), "footage": footage.answer()}, event, footage)
    if footage.state == "linked":
        return Plan({**_row(event, NEW, False, "Download its footage first"), "footage": footage.answer()}, event, footage)
    if footage.state != "case":
        return Plan({**_row(event, NEW, True), "footage": footage.answer()}, event, footage)
    landing = _landing(case, footage.path, footage.kind, _moments_on(event, footage.source), specs)
    ready = landing.outcome in LANDING
    row = {**_row(event, landing.outcome, ready, landing.reason), "footage": footage.answer()}
    if landing.scene is not None:
        row["scene"] = {"video": footage.path, "id": landing.scene["id"], "label": str(landing.scene.get("label") or "")}
    return Plan(row, event, footage, footage.path, landing.scene)


def _older(incoming: str, kept: str) -> bool:
    """Whether an event says it was changed before the copy the case holds."""
    a, b = _instant(incoming) if incoming else None, _instant(kept) if kept else None
    return a is not None and b is not None and a < b


def preview(case: Case, token: str) -> dict[str, Any]:
    """Everything the import would do, event by event, before it does any of it.
    Read-only and offline: it downloads nothing and writes nothing to the case."""
    document, draft, plans = _plan(case, token)
    rows = [plan.row for plan in plans]
    return {
        "document": {
            "name": str(draft.get("name") or ""),
            "version": document.version,
            "newer": document.newer,
            "producer": document.producer,
            "events": len(rows),
        },
        "events": rows,
    }


# -- landing ---------------------------------------------------------------------------


def _unpack(case: Case, token: str, member: dict[str, Any], digest: str, into: Path, limit: int) -> bool:
    """Copy one file out of the staged package to ``into``, True when it arrived whole,
    under ``limit`` and with the bytes its name says."""
    package = _stage(case, token) / PACKAGE
    hasher = hashlib.sha256()
    written = 0
    try:
        with zipfile.ZipFile(package) as archive:
            info = archive.getinfo(str(member["name"]))
            if info.file_size > limit:
                return False
            with archive.open(info) as source, into.open("wb") as out:
                for chunk in iter(lambda: source.read(1 << 20), b""):
                    written += len(chunk)
                    if written > limit:
                        return False
                    hasher.update(chunk)
                    out.write(chunk)
    except (KeyError, *UNREADABLE_ZIP):
        return False
    return hasher.hexdigest() == digest


def _file_footage(
    case: Case, token: str, draft: dict[str, Any], plan: Plan, document: Document
) -> tuple[str, str, bool]:
    """Bring the event's footage into the case and answer its path, its kind, and whether
    it was filed now rather than found in the case."""
    footage = plan.footage
    assert footage is not None and plan.event is not None
    if footage.state == "case":
        return footage.path, footage.kind, False
    source = document.sources[footage.source]
    stage = _stage(case, token)
    if footage.state == "held":
        held = _held(draft)[footage.source]
        path = stage / str(Path(str(held.get("filename") or "")).name)
        if not path.is_file():
            # another event citing the same source filed it a moment ago
            same = _case_file(case, case.find_entity(attr="sha256", value=str(held.get("sha256") or "")))
            if same is None:
                raise CaseError("its footage is no longer held")
            return (*same, False)
        filed = media_engine.import_produced_file(case, path, path.name, dict(held.get("source") or {}), by=BY)
    else:
        digest = _digests(source)[0]
        member = _members(draft)[digest]
        suffix = _suffix(source, str(member["name"]))
        media = _object(source.get("media"))
        stem = PurePosixPath(_text(media.get("filename"), 200)).stem or digest[:12]
        path = stage / f"{digest}{suffix}"
        if not _unpack(case, token, member, digest, path, MAX_PACKAGE_FILE):
            path.unlink(missing_ok=True)
            raise CaseError("its file in the package is not the one it names")
        with path.open("rb") as handle:
            head = handle.read(filescreen.HEAD_BYTES)
        if not (filescreen.is_picture(head) if suffix in filescreen.PICTURE_SUFFIXES else filescreen.is_video(head)):
            path.unlink(missing_ok=True)
            raise CaseError("its file in the package is not the picture or the video it claims")
        origin: dict[str, Any] = {"type": "upload", "original_name": _text(media.get("filename"), 200) or path.name}
        posts = _post_urls(source)
        if posts:
            origin["url"] = posts[0]
        filed = media_engine.import_produced_file(case, path, f"{stem}{suffix}", origin, by=BY)
    rel = filed["entity"]["attrs"]["path"]
    found = _case_file(case, case.get_entity(filed["entity"]["id"]))
    if found is None:
        raise CaseError("its footage is not a picture or a video")
    return rel, found[1], not filed.get("duplicate")


def _pictures_of(raw: dict[str, Any]) -> list[dict[str, Any]]:
    media = _list(_object(raw.get("proof")).get("media"))
    return [m if isinstance(m, dict) else {} for m in media][:MAX_PICTURES]


def _picture(data: bytes) -> tuple[str, bytes] | None:
    """How one proof picture is kept, as a proof keeps a published one
    (`proofimport.published_asset`): its name and bytes, or None when it is no picture
    Azimut keeps. A stranger's file that does not decode is left out, never a crash."""
    if len(data) > MAX_PICTURE_BYTES:
        return None
    try:
        name, kept, _natural = proofimport.published_asset(data)
    except Exception:
        return None
    return name, kept


def _keep_picture(folder: Path, picture: tuple[str, bytes]) -> str:
    """Write one prepared picture into a work's folder, once, and answer its name."""
    name, kept = picture
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    if not target.exists():
        temporary = folder / f".{name}.part"
        temporary.write_bytes(kept)
        temporary.replace(target)
    return name


#: One proof picture as prepared before anything is written: the name it is kept under
#: already, or the name and bytes to keep, or nothing.
Prepared = tuple[str | None, tuple[str, bytes] | None]


def _earlier_pictures(case: Case, rel: str | None, before: dict[str, Any] | None) -> dict[str, str]:
    """The pictures a work keeps for an event already, by their digest in its proof."""
    if not before or rel is None:
        return {}
    folder = inspectwork.osa_folder(case, rel)
    earlier: dict[str, str] = {}
    for entry, name in zip(_pictures_of(_object(before.get("event"))), _list(before.get("pictures"))):
        digest = str(entry.get("sha256") or "").lower()
        if digest and isinstance(name, str) and (folder / name).is_file():
            earlier[digest] = name
    return earlier


def _prepare_pictures(
    case: Case, token: str, draft: dict[str, Any], event: Event, earlier: dict[str, str]
) -> list[Prepared]:
    """An event's proof pictures, by position in its ``proof.media``, read and checked
    before any scene is written: those kept already by their digest, then those the
    package carries, its bytes checked against the digest they are named by."""
    members = _members(draft)
    prepared: list[Prepared] = []
    for entry in _pictures_of(event.raw):
        digest = str(entry.get("sha256") or "").lower()
        if digest in earlier:
            prepared.append((earlier[digest], None))
            continue
        picture = None
        if DIGEST.match(digest) and digest in members:
            part = _stage(case, token) / f"{digest}.picture"
            try:
                if _unpack(case, token, members[digest], digest, part, MAX_PICTURE_BYTES):
                    picture = _picture(part.read_bytes())
            finally:
                part.unlink(missing_ok=True)
        prepared.append((None, picture))
    return prepared


def _write_pictures(case: Case, rel: str, prepared: list[Prepared]) -> list[str | None]:
    folder = inspectwork.osa_folder(case, rel)
    return [name if name else (_keep_picture(folder, picture) if picture else None) for name, picture in prepared]


def _lead(point: dict[str, Any], event_id: str, n: int) -> dict[str, Any]:
    lead = {"id": _new_id("ld"), "n": n, "lat": point["lat"], "lon": point["lon"], "role": point["role"]}
    for key in ("label", "radius_m"):
        if key in point:
            lead[key] = point[key]
    lead["osa"] = {"event": event_id, "key": point["key"]}
    return lead


def _said_points(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"key": p["key"], "lat": p["lat"], "lon": p["lon"]} for p in points]


def _new_record(
    event: Event, document: Document, source: str, pictures: list[str | None],
    points: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": event.id,
        "source": source,
        "digest": event.digest,
        "imported_at": _now(),
        "producer": document.producer,
        "from": {"tool": event.tool, "authors": [a["name"] for a in event.authors][:3]},
        "said": {"points": _said_points(event.points if points is None else points)},
        "pictures": pictures,
        "event": event.raw,
        "sources": event.sources,
    }
    if event.updated_at:
        record["updated_at"] = event.updated_at
    if document.license:
        record["license"] = document.license
    return record


def _number_after(leads: list[dict[str, Any]]) -> int:
    return max((lead["n"] for lead in leads), default=0) + 1


def _arrive(scene: dict[str, Any], event: Event, record: dict[str, Any]) -> None:
    """Hang a newly imported event on a scene: its record, and a lead per point, numbered
    after the scene's own, as many as a scene keeps."""
    records = inspectwork.clean_osa(scene.get("osa"))
    if len(records) >= inspectwork.MAX_SCENE_EVENTS:
        raise CaseError("its scene holds as many geolocations as it can")
    leads = inspectwork.clean_leads(scene.get("leads"))
    for point in event.points:
        if len(leads) >= inspectwork.MAX_LEADS:
            break
        leads.append(_lead(point, event.id, _number_after(leads)))
    if leads:
        scene["leads"] = leads
    scene["osa"] = [*records, record]


def _refresh_current(
    scene: dict[str, Any], event: Event, before: dict[str, Any], record: dict[str, Any],
    moments: list[inspectwork.Moment] | None, points: list[dict[str, Any]],
) -> None:
    """`_refresh`, unless another landing changed the event's record since this update was
    planned: of two updates at once, the later is refused rather than laid over what it
    did not see, and sending it again plans it against what is there."""
    now = _record(scene, event.id) or {}
    if (now.get("digest"), now.get("imported_at")) != (before.get("digest"), before.get("imported_at")):
        raise CaseError("it changed while it was landing; send it again")
    _refresh(scene, event, before, record, moments, points)


def _said_places(record: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """Where the import last said each point of an event was, by its key."""
    out: dict[str, tuple[float, float]] = {}
    for point in _list(_object(record.get("said")).get("points")):
        if not isinstance(point, dict) or not isinstance(point.get("key"), str):
            continue
        lat, lon = _number(point.get("lat"), 90), _number(point.get("lon"), 180)
        if lat is not None and lon is not None:
            out[point["key"]] = (lat, lon)
    return out


def _ranked(key: str, role: str) -> bool:
    """Whether a key is a rank of this role (``candidate#2``), never a name holding a ``#``
    (``candidate:Tower #9``)."""
    return key.startswith(f"{role}#")


def _rekeyed(points: list[dict[str, Any]], said: dict[str, tuple[float, float]]) -> list[dict[str, Any]]:
    """The event's points keyed as the import knew them: a ranked point standing exactly
    where a ranked point of its role stood last time takes that point's key, whatever its
    rank now, and a ranked point whose key another took gets a rank no key holds yet."""
    out = [dict(point) for point in points]
    fixed = [False] * len(out)
    adopted: set[str] = set()
    for at, point in enumerate(out):
        if not _ranked(point["key"], point["role"]):
            fixed[at] = True
            continue
        for key, place in said.items():
            if key not in adopted and _ranked(key, point["role"]) and place == (point["lat"], point["lon"]):
                point["key"] = key
                adopted.add(key)
                fixed[at] = True
                break
    taken = {point["key"] for at, point in enumerate(out) if fixed[at]}
    for at, point in enumerate(out):
        if fixed[at]:
            continue
        if point["key"] in taken:
            rank = 1
            while f"{point['role']}#{rank}" in taken or f"{point['role']}#{rank}" in said:
                rank += 1
            point["key"] = f"{point['role']}#{rank}"
        taken.add(point["key"])
    return out


def _close(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[0] - b[0]) < 1e-9 and abs(a[1] - b[1]) < 1e-9


def _refresh(
    scene: dict[str, Any], event: Event, before: dict[str, Any], record: dict[str, Any],
    moments: list[inspectwork.Moment] | None, points: list[dict[str, Any]],
) -> None:
    """Bring an event already on a scene up to date, the analyst's edits left as they are.

    A point is weighed against what the import said of it last time: one the event still
    says the same leaves its lead as the analyst left it, moved, kept or deleted. One it
    says differently moves its lead if the analyst had not, and comes back if they had
    deleted it. A point new to the event adds a lead; one gone from it takes its lead
    unless the analyst moved it. The scene's name and moments follow the event only on
    a scene it made, and only while the analyst has not changed them."""
    said = _said_places(before)
    leads = inspectwork.clean_leads(scene.get("leads"))
    mine = {lead["osa"]["key"]: lead for lead in leads if (lead.get("osa") or {}).get("event") == event.id}
    keys = set()
    for point in points:
        keys.add(point["key"])
        now = (point["lat"], point["lon"])
        was = said.get(point["key"])
        lead = mine.get(point["key"])
        if lead is not None:
            for key in ("role", "label", "radius_m"):
                if key in point:
                    lead[key] = point[key]
                else:
                    lead.pop(key, None)
        if was is not None and _close(was, now):
            continue  # the event says what it said: whatever the analyst did stands
        if lead is None:
            if len(leads) < inspectwork.MAX_LEADS:
                leads.append(_lead(point, event.id, _number_after(leads)))
        elif was is not None and _close((lead["lat"], lead["lon"]), was):
            lead.update(lat=now[0], lon=now[1])
    gone = {
        key for key, lead in mine.items()
        if key not in keys and key in said and _close((lead["lat"], lead["lon"]), said[key])
    }
    leads = [lead for lead in leads if not ((lead.get("osa") or {}).get("event") == event.id and lead["osa"]["key"] in gone)]
    if leads:
        scene["leads"] = leads
    else:
        scene.pop("leads", None)
    if before.get("made"):
        made = _object(before.get("said"))
        label = event.title[: inspectwork.MAX_SCENE_LABEL]
        if str(scene.get("label") or "") == str(made.get("label") or ""):
            scene["label"] = label
        record["made"] = True
        record["said"]["label"] = label
        said_moments = _said_moments(made.get("moments"))
        record["said"]["moments"] = [dict(m) for m in said_moments or []]
        current = inspectwork.scene_moments(scene)
        # a passage moved by the event's own export, while the analyst left it where it was
        if moments and current and said_moments is not None and _same_moments(current, said_moments) \
                and not _same_moments(moments, said_moments):
            time = inspectwork.scene_time(moments)
            scene["start"], scene["end"] = time["start"], time["end"]
            inspectwork._set_more(scene, time.get("more"))
            record["said"]["moments"] = [dict(m) for m in moments]
    scene["osa"] = [record if r["id"] == event.id else r for r in inspectwork.clean_osa(scene.get("osa"))]


def _said_moments(value: Any) -> list[inspectwork.Moment] | None:
    """The moments the import gave a scene it made, as kept, or None when they do not read."""
    try:
        return [inspectwork._moment(m) for m in _list(value)]
    except CaseError:
        return None


def _land_new(case: Case, token: str, draft: dict[str, Any], plan: Plan, document: Document) -> dict[str, Any]:
    """Land one event on its file, all of it or nothing of it: its pictures are read and
    checked first, and a scene made for it goes again when what follows fails, with the
    work it made. Footage it filed is a file of the case and stays: the reason says so."""
    path, kind, filed = _file_footage(case, token, draft, plan, document)
    try:
        return _land_on(case, token, draft, plan, document, path, kind)
    except CaseError as exc:
        if filed:
            raise CaseError(f"{exc}; its footage stays in Media") from exc
        raise
    except Exception as exc:
        if not filed:
            raise
        LOG.warning("an OSA event could not be landed", exc_info=True)
        raise CaseError("it could not be landed; its footage stays in Media") from exc


def _forget_empty_work(case: Case, path: str) -> None:
    """Take away a file's work a landing made and then emptied again, as if never made."""
    found = inspectwork.find_work(case, path)
    spec = (found or {}).get("spec") or {}
    if found is None or spec.get("scenes") or spec.get("frames") or spec.get("marks"):
        return
    rel = layout.session_rel(str(found["name"]))
    entity = case.find_entity(attr="spec", value=rel)
    artifacts.delete(case, entity or {"type": inspectwork.WORK_TYPE, "attrs": {"spec": rel}})
    if entity is not None:
        case.remove_entity(entity["id"])


def _land_on(
    case: Case, token: str, draft: dict[str, Any], plan: Plan, document: Document, path: str, kind: str
) -> dict[str, Any]:
    event, footage = plan.event, plan.footage
    assert event is not None and footage is not None
    moments = [] if kind == "image" else _moments_on(event, footage.source)
    # Decoded before the case's lock, which the rest holds from the last look to the write:
    # nothing else lands in between, so two programs landing one event at once land it
    # once, the second hearing it was imported, and no rollback takes the other's scene.
    prepared = _prepare_pictures(case, token, draft, event, {})
    with case.lock:
        if event.id in _records(case):
            raise CaseError("already imported")
        landing = _landing(case, path, kind, moments, scenes_engine.proof_specs(case))
        if landing.outcome not in (NEW, ADDED):
            raise CaseError(landing.reason)
        made = landing.scene is None
        created = inspectwork.work_rel(case, path) is None
        if made:
            time = inspectwork.scene_time(moments)
            label = event.title[: inspectwork.MAX_SCENE_LABEL]
            added = inspectwork.add_scenes(case, path, [{**time, "label": label}])
            if not added:
                raise CaseError("its file holds as many scenes as it can")
            scene_id = added[0]
        else:
            assert landing.scene is not None
            scene_id = landing.scene["id"]
        written: list[str | None] = []
        rel = inspectwork.work_rel(case, path)
        try:
            if rel is None:
                raise CaseError("its file has no work to keep it in")
            written = _write_pictures(case, rel, prepared)
            record = _new_record(event, document, footage.source, written)
            if made:
                record["made"] = True
                record["said"]["label"] = event.title[: inspectwork.MAX_SCENE_LABEL]
                record["said"]["moments"] = [dict(m) for m in moments]
            scene = inspectwork.update_scene(case, path, scene_id, lambda s: _arrive(s, event, record), bounded=True)
        except BaseException:
            if made:
                inspectwork.remove_scenes(case, {scene_id})
            if rel is not None:
                inspectwork.drop_osa_pictures(case, rel, {p for p in written if p} - _still_kept(case, path))
            if created:
                _forget_empty_work(case, path)
            raise
    frames = _frames_on(event, footage.source) if kind == "video" else []
    return _landed(path, scene, event, NEW if made else ADDED, frames)


def _still_kept(case: Case, path: str) -> set[str]:
    spec = (inspectwork.find_work(case, path) or {}).get("spec") or {}
    return inspectwork.osa_pictures(spec.get("scenes"))


def _land_update(case: Case, token: str, draft: dict[str, Any], plan: Plan, document: Document) -> dict[str, Any]:
    event = plan.event
    assert event is not None and plan.scene is not None
    path, scene_id = plan.video, plan.scene["id"]
    rel = inspectwork.work_rel(case, path)
    before = _record(plan.scene, event.id) or {}
    if rel is None:
        raise CaseError("its scene is no longer there")
    prepared = _prepare_pictures(case, token, draft, event, _earlier_pictures(case, rel, before))
    source = str(before.get("source") or "")
    kind = geolocate._kinds(case, [path]).get(path, "video")
    moments = _moments_on(event, source) if kind == "video" else None
    points = _rekeyed(event.points, _said_places(before))
    pictures = _write_pictures(case, rel, prepared)
    record = _new_record(event, document, source, pictures, points)
    try:
        scene = inspectwork.update_scene(
            case, path, scene_id, lambda s: _refresh_current(s, event, before, record, moments, points), bounded=True
        )
    except BaseException:
        inspectwork.drop_osa_pictures(case, rel, {p for p in pictures if p} - _still_kept(case, path))
        raise
    inspectwork.drop_osa_pictures(case, rel, {p for p in _list(before.get("pictures")) if isinstance(p, str)} - _still_kept(case, path))
    frames = _frames_on(event, source) if kind == "video" else []
    return _landed(path, scene, event, UPDATE, frames)


def _landed(path: str, scene: dict[str, Any], event: Event, outcome: str, frames: list[float]) -> dict[str, Any]:
    """What a landing answers: where it landed, the first second of the video whose frame
    their geolocation shows (``at``, when it names one) and the leads it holds there."""
    leads = [
        {"n": lead["n"], "role": lead.get("role", ""), **({"label": lead["label"]} if "label" in lead else {})}
        for lead in inspectwork.clean_leads(scene.get("leads"))
        if (lead.get("osa") or {}).get("event") == event.id
    ]
    return {
        "event": event.id, "outcome": outcome, "video": path, "scene": scene["id"],
        **({"at": frames[0]} if frames else {}), "leads": leads,
    }


def commit(case: Case, token: str, wanted: list[str]) -> dict[str, Any]:
    """Land the events asked for, in the document's order: each on its scene, its
    footage filed first when the case did not hold it. One that cannot land is left out
    with why, and the rest still land."""
    asked = {str(one).lower() for one in wanted}
    document, draft, plans = _plan(case, token)
    landed: list[dict[str, Any]] = []
    left: list[dict[str, Any]] = []
    for plan in plans:
        event = plan.event
        if event is None or event.id not in asked:
            continue
        if not plan.row["ready"]:
            left.append({"event": event.id, "reason": plan.row["reason"], "links": (plan.footage.links if plan.footage else [])})
            continue
        try:
            if plan.row["outcome"] == UPDATE:
                landed.append(_land_update(case, token, draft, plan, document))
            else:
                landed.append(_land_new(case, token, draft, plan, document))
        except CaseError as exc:
            left.append({"event": event.id, "reason": str(exc)[:1].upper() + str(exc)[1:], "links": []})
        except Exception:
            # one event that cannot land never takes the others, or the answer, with it
            LOG.warning("an OSA event could not be landed", exc_info=True)
            left.append({"event": event.id, "reason": "It could not be landed", "links": []})
    known = {plan.event.id for plan in plans if plan.event is not None}
    # an event in the document it could not read answers why, as the preview said it
    unread = {plan.said_id: plan.row["reason"] for plan in plans if plan.event is None and plan.said_id}
    for unknown in dict.fromkeys(str(one).lower() for one in wanted):
        if unknown not in known:
            left.append({"event": unknown, "reason": unread.get(unknown, "Not in this import"), "links": []})
    return {"landed": landed, "left": left}


# -- what the analyst sees of an imported geolocation -----------------------------------


def _times(raw: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for entry in _list(raw.get("time")):
        if isinstance(entry, dict) and _text(entry.get("value"), 80):
            out.append({
                "value": _text(entry.get("value"), 80),
                "role": entry.get("role") if entry.get("role") in TIME_ROLES else "occurred",
                **({"confidence": entry["confidence"]} if entry.get("confidence") in CONFIDENCES else {}),
            })
    return out[:MAX_TIMES]


def _graphic(sources: list[Any]) -> str:
    """Whether what an event cites shows death, injury or remains: ``yes`` when a source
    says so, ``no`` only when every one says not, else ``unknown``. OSA asks a reader to
    warn on ``unknown`` too; Azimut warns on ``yes`` only, since their pictures are how
    the analyst checks the answer and Azimut's own export never says (`docs/OSA.md`)."""
    said = [source.get("graphic") for source in sources if isinstance(source, dict)]
    if any(value is True for value in said):
        return "yes"
    return "no" if said and all(value is False for value in said) else "unknown"


def _record_frames(record: dict[str, Any]) -> list[float]:
    """The seconds of its footage whose frames an imported event shows, read off its
    citation of that source as the scene keeps it word for word: an event imported before
    the import read them answers them too, and no field is added to what is stored."""
    source = str(record.get("source") or "")
    for citation in _list(_object(record.get("event")).get("sources")):
        ident = citation.get("id") if isinstance(citation, dict) else None
        if isinstance(ident, str) and ident.lower() == source:
            return _frames(citation.get(FRAMES))
    return []


def cards(case: Case, video: str, scene: dict[str, Any]) -> list[dict[str, Any]]:
    """The geolocations imported onto a scene, as its pill shows them: who answers for
    each and where it was made, how sure they were, when they say it happened, the seconds
    of the video whose frames they show (``frames``, none on a picture), their reasoning,
    their proof pictures (kept, or only linked) and the posts they cite."""
    records = inspectwork.clean_osa(scene.get("osa"))
    if not records:
        return []
    rel = inspectwork.work_rel(case, video)
    folder = inspectwork.osa_folder(case, rel) if rel else None
    filmed = geolocate._kinds(case, [video]).get(video) == "video"
    out = []
    for record in records:
        raw = _object(record.get("event"))
        location = _object(raw.get("location"))
        origin = _object(raw.get("origin"))
        proof = _object(raw.get("proof"))
        kept = _list(record.get("pictures"))
        pictures = []
        for at, entry in enumerate(_pictures_of(raw)):
            name = kept[at] if at < len(kept) and isinstance(kept[at], str) else None
            picture: dict[str, Any] = {"at": at}
            if rel and folder is not None and name and inspectwork.OSA_PICTURE_NAME.match(name) and (folder / name).is_file():
                picture["path"] = f"{layout.session_osa_rel(Path(rel).stem)}/{name}"
            if _web(entry.get("url")):
                picture["url"] = _web(entry["url"])
            if _text(entry.get("credit"), 200):
                picture["credit"] = _text(entry.get("credit"), 200)
            pictures.append(picture)
        authors = _authors(raw)
        links = [url for source in record.get("sources") or [] if isinstance(source, dict) for url in _post_urls(source)]
        card: dict[str, Any] = {
            "event": record["id"],
            "title": _text(raw.get("title"), MAX_TITLE),
            "tool": _text(origin.get("tool"), 64) or str((record.get("producer") or {}).get("tool") or ""),
            "authors": authors,
            "origin": _web(origin.get("url")),
            "confidence": location.get("confidence") if location.get("confidence") in CONFIDENCES else "",
            "time": _times(raw),
            "frames": _record_frames(record) if filmed else [],
            "text": _text(proof.get("text"), MAX_CARD_TEXT),
            "pictures": pictures,
            "links": list(dict.fromkeys(links))[:MAX_LINKS],
            "graphic": _graphic(_list(record.get("sources"))),
        }
        radius = _number(location.get("radius_m"), inspectwork.MAX_LEAD_RADIUS)
        if radius is not None and radius > 0:
            card["radius_m"] = radius
        out.append(card)
    return out


# -- a proof picture only linked, fetched on the analyst's press ------------------------


#: How many redirects one fetch may take, each hop checked before it is followed.
MAX_HOPS = 5
FETCH_TIMEOUT = 20.0
#: NAT64's prefixes, whose addresses carry an IPv4 one in their last 32 bits.
_NAT64 = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("64:ff9b:1::/48"))
#: How a host's name becomes addresses: the system's resolver, which a test replaces.
resolve: Callable[..., Any] = socket.getaddrinfo
#: A host spelled as numbers alone (``127.1``, ``2130706433``, ``0x7f.1``, ``0177.0.0.1``).
#: Resolvers disagree on some of these, macOS reading ``0177`` as 177 where Linux reads it
#: as octal 127, so only an address written out whole is taken.
_NUMERIC_HOST = re.compile(r"(?:0x[0-9a-f]*|[0-9]+)(?:\.(?:0x[0-9a-f]*|[0-9]+))*\.?", re.IGNORECASE)


def _global(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Whether an address is on the internet, an IPv4 one wrapped in IPv6 read as itself."""
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return _global(address.ipv4_mapped)
        if address.sixtofour is not None:
            return _global(address.sixtofour)
        if address.teredo is not None:
            return _global(address.teredo[1])
        if any(address in network for network in _NAT64):
            return _global(ipaddress.IPv4Address(int(address) & 0xFFFFFFFF))
    return address.is_global and not address.is_multicast


def public_addresses(url: str) -> list[str]:
    """The addresses an http or https URL's host is reached at, refused unless every one
    its name resolves to is on the internet: a document from elsewhere does not get to
    make the app read this machine or its network. A short or numeric spelling of an
    address (``127.1``, ``2130706433``, ``0177.0.0.1``) does not read, whatever it would
    resolve to, since systems resolve some of them differently.
    Where only a proxy resolves names, the refusal says the address could not be checked
    from this machine rather than that it does not exist."""
    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise CaseError("that address does not read") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise CaseError("that is not a web address")
    if _NUMERIC_HOST.fullmatch(parts.hostname):
        try:
            ipaddress.IPv4Address(parts.hostname)
        except ValueError as exc:
            raise CaseError("that address does not read") from exc
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise CaseError("that address does not read") from exc
    try:
        infos = resolve(parts.hostname, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        if urllib.request.getproxies():
            raise CaseError("that address could not be checked from this machine") from exc
        raise CaseError("that address does not resolve") from exc
    addresses: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for info in infos:
        try:
            addresses.append(ipaddress.ip_address(str(info[4][0]).split("%")[0]))
        except (ValueError, IndexError, TypeError):
            continue
    if not addresses or not all(_global(one) for one in addresses):
        raise CaseError("that address is on this machine or its network")
    return list(dict.fromkeys(str(one) for one in addresses))


def fetch_public(url: str, limit: int, transport: httpx.BaseTransport | None = None) -> bytes:
    """One GET of a page on the internet, bounded: every hop's host is resolved and
    checked (`public_addresses`), the connection is made to an address checked, each in
    turn until one answers, rather than resolved again, and redirects are followed here,
    each checked the same way. An address the client cannot parse, the first or a
    redirect's, does not read."""
    try:
        return _fetch_public(url, limit, transport)
    except (httpx.InvalidURL, UnicodeError) as exc:
        raise CaseError("that address does not read") from exc


def _fetch_public(url: str, limit: int, transport: httpx.BaseTransport | None) -> bytes:
    current = httpx.URL(url)
    with httpx.Client(
        timeout=FETCH_TIMEOUT, follow_redirects=False, transport=transport, headers={"User-Agent": USER_AGENT}
    ) as http:
        for _hop in range(MAX_HOPS + 1):
            name = current.raw_host.decode("ascii")
            response = None
            for address in public_addresses(str(current)):
                request = http.build_request(
                    "GET", current.copy_with(host=address), headers={"Host": current.netloc.decode("ascii")},
                    extensions={"sni_hostname": name} if current.scheme == "https" else {},
                )
                try:
                    response = http.send(request, stream=True)
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    continue  # that address does not answer: the next one the name gave
                except httpx.HTTPError as exc:
                    raise CaseError("that address could not be reached") from exc
            if response is None:
                raise CaseError("that address could not be reached")
            try:
                if response.is_redirect:
                    current = current.join(response.headers.get("location") or "")
                    continue
                if response.status_code >= 400:
                    raise CaseError(f"that address answered {response.status_code}")
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > limit:
                    raise CaseError(f"that picture is over {limit // 1024 // 1024} MB")
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > limit:
                        raise CaseError(f"that picture is over {limit // 1024 // 1024} MB")
                    chunks.append(chunk)
                return b"".join(chunks)
            except httpx.HTTPError as exc:
                raise CaseError("that address could not be reached") from exc
            finally:
                response.close()
    raise CaseError("that address redirects too many times")


def fetch_picture(
    case: Case, video: str, draft_id: str, event_id: str, at: int,
    download: Callable[[str, int], bytes] | None = None,
) -> dict[str, Any]:
    """Fetch one proof picture an imported event only links, keep it with the work, and
    answer the scene's cards. Only ever run by the analyst's press."""
    scene = geolocate._draft(case, video, draft_id)
    record = _record(scene or {}, event_id.lower())
    if scene is None or record is None:
        raise CaseError("that geolocation is no longer on its scene")
    entries = _pictures_of(record.get("event") or {})
    if not 0 <= at < len(entries):
        raise CaseError("that picture is not in their proof")
    url = _web(entries[at].get("url"))
    if not url:
        raise CaseError("that picture has no address to fetch it from")
    public_addresses(url)
    rel = inspectwork.work_rel(case, video)
    if rel is None:
        raise CaseError("that scene is no longer in its file's work")
    data = (download or fetch_public)(url, MAX_PICTURE_BYTES)
    # their picture is the one their proof names: other bytes at that address are refused
    named = [d.lower() for d in (entries[at].get("sha256"), entries[at].get("original_sha256")) if isinstance(d, str)]
    if named and hashlib.sha256(data).hexdigest() not in named:
        raise CaseError("that address serves another picture than the one their proof names")
    picture = _picture(data)
    if picture is None:
        raise CaseError("that address does not serve a picture")
    name = _keep_picture(inspectwork.osa_folder(case, rel), picture)

    def keep(s: dict[str, Any]) -> None:
        records = inspectwork.clean_osa(s.get("osa"))
        for one in records:
            if one["id"] == record["id"]:
                kept = list(one.get("pictures") or []) if isinstance(one.get("pictures"), list) else []
                kept += [None] * (len(entries) - len(kept))
                kept[at] = name
                one["pictures"] = kept[: len(entries)]
        s["osa"] = records

    updated = inspectwork.update_scene(case, video, draft_id, keep, bounded=True)
    return {"osa": cards(case, video, updated)}
