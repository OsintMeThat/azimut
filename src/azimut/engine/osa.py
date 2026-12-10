"""OSA export: a case's proofs as OSA 0.5.0 events, the files they rest on as sources.

OSA, the Open Standard for Analysts, is the JSON format geolocation tools exchange
cases, events and sources in (https://github.com/open-geolocation/osa). A proof is
where Azimut concludes a geolocation, so a proof is what becomes an event; the
footage and the captures behind it are its sources, and the case is the case.
`docs/OSA.md` is the mapping field by field, and what stays out.

**Ids are computed, never stored per record**, by OSA's rule for a tool without UUIDs:
`uuid5(OSA_IDS, "azimut:<kind>:<native id>")`. The native id is the case's own OSA id,
a UUID minted by its first export that succeeds and kept in its manifest and its
database (`Case.keep_osa_id`), then the
entity id, so it survives a rename of the case, which changes its folder, and of the
proof or the file, which keeps its entity. Two exports of one proof say the same thing
under the same ids, and a receiver updates rather than duplicates.

**Nothing here reaches the network.** Whether a capture was taken from orbit is read
off the provider id it recorded (`ORBITAL`), never by resolving the provider, which may
read a release list.

The package (`.osa.zip`) is written as it is sent, a file at a time, so a case of
videos never sits in memory; it is bounded in bytes and in files before a byte goes.
"""

from __future__ import annotations

import hashlib
import json
import math
import mimetypes
import re
import uuid
import zipfile
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import IO, Any, cast
from urllib.parse import urlsplit, urlunsplit

from .. import __version__, config, layout
from ..workspace import OSA_UUID, Case, CaseError
from . import cloudless, copernicus_credit, localtime, satellite, scenes, sentinel, temporal
from . import links as link_engine
from .urltitles import AddressIndex

VERSION = "0.5.0"
SCHEMA = f"https://open-geolocation.org/osa/schemas/{VERSION}/document.schema.json"
#: The name Azimut signs as: the producer, every record's origin, and the first part of
#: every id it computes.
TOOL = "azimut"
#: OSA's namespace for computed ids, `uuid5(NAMESPACE_URL, "https://open-geolocation.org/osa/ids")`.
OSA_IDS = uuid.UUID("1d13e93c-12c1-5109-b2bf-0123761aa18f")
_KINDS = ("case", "event", "source")

#: Where the document sits in a package, by OSA's rule.
PACKAGE_DOCUMENT = "document.osa.json"
#: What one package may weigh and hold. Past either, the export is refused before a
#: byte is sent, rather than cut short where nobody can tell what is missing.
MAX_PACKAGE_BYTES = 4 * 1024**3
MAX_PACKAGE_FILES = 2000
#: How much of a file is read, hashed and sent at once.
_CHUNK = 1024 * 1024

#: Said when nobody would sign the export; the dialog shows it as the server says it.
NO_AUTHOR = "An OSA export needs an author: set Your account handle in Settings › Publishing › On proofs."
NOT_LOCATED = "This proof states no checked point yet, and an OSA event needs one."
NO_SOURCE = "This proof rests on no file of the case, and an OSA event cites at least one."
NOTHING = (
    "No proof of this case states a checked point and rests on a file of the case, "
    "so there is no OSA event to export."
)

#: The providers whose every pixel was taken from orbit, by base id: Sentinel-2 and its
#: dated or scripted variants, the Sentinel-1 radar layer, and EOX's Sentinel-2 cloudless.
#: Read off the id a capture recorded, never by resolving the provider, which reads
#: settings and may read the network.
ORBITAL = frozenset({"sentinel2", sentinel.RADAR_ID, cloudless.BASE_ID})

#: Media types by extension, for the formats a case holds, so the three systems agree:
#: `mimetypes` reads the Windows registry there, and older Pythons lack some of these.
_MIME = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".gif": "image/gif", ".tif": "image/tiff", ".tiff": "image/tiff", ".heic": "image/heic",
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
    ".mkv": "video/x-matroska", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg",
    ".opus": "audio/ogg", ".wav": "audio/wav", ".pdf": "application/pdf",
}
_MIME_SHAPE = re.compile(r"[a-z]+/[A-Za-z0-9][A-Za-z0-9.+_-]*")
_SUFFIX = re.compile(r"\.[a-z0-9]{1,8}")
#: OSA's `url` pattern (common.schema.json): http or https, a host, no whitespace.
_URL = re.compile(r"https?://[^\s/?#]+[^\s]*")

#: Archive services OSA names, by host. Any other archive is `other`.
_ARCHIVES = {
    "web.archive.org": "wayback", "wayback.archive.org": "wayback", "archive.org": "wayback",
    "archive.today": "archive_today", "archive.ph": "archive_today", "archive.is": "archive_today",
    "archive.li": "archive_today", "archive.md": "archive_today", "archive.vn": "archive_today",
    "archive.fo": "archive_today", "ghostarchive.org": "ghostarchive",
}
#: What a downloader records as its extractor when it names no platform.
_NO_PLATFORM = frozenset({"generic", "gallery-dl", "html5"})
_PLATFORM_OF = {"telegram-scrape": "telegram"}

#: Azimut's own extension on a citation of a video: the seconds of it whose frames the
#: proof shows, ascending, each once. Where to look in it, never a cut of it.
FRAMES = "azimut:frames"
#: The videos Inspect makes from another that keep its clock: an enhanced copy runs on
#: it (`inspect.enhance_video`), a clip cut for a post starts at its ``start`` (`postclips`).
_ENHANCED = "enhance-video"
_CLIP = "clip"
#: How many such videos an instant is carried back through to the one the case collected.
_CLOCK_DEPTH = 4


class OsaError(Exception):
    """An export that cannot be written, and the status that says why."""

    status = 422


class UnknownProof(OsaError):
    status = 404


class TooLarge(OsaError):
    status = 413


def derive_id(origin: str, kind: str, native_id: str) -> str:
    """OSA's computed id: a native id shaped as an OSA id is kept, lowercased; any
    other is `uuid5(OSA_IDS, "<origin>:<kind>:<native id>")`, exactly as written."""
    if kind not in _KINDS or not native_id:
        raise ValueError(f"no OSA id for {kind!r} {native_id!r}")
    if OSA_UUID.fullmatch(native_id.lower()):
        return native_id.lower()
    return str(uuid.uuid5(OSA_IDS, f"{origin}:{kind}:{native_id}"))


def _native(case_uuid: str, entity_id: str) -> str:
    """The native id of a record of the case: its OSA id, then the entity's."""
    return f"{case_uuid}/{entity_id}"


def event_ids(case: Case) -> set[str]:
    """The event ids this case's proofs export under, none before its first export: what
    an import reads to know the case's own proofs. Reads only, so an import never mints
    the case's OSA id."""
    held = case.osa_id()
    if not held:
        return set()
    return {derive_id(TOOL, "event", _native(held, proof["id"])) for proof in _proofs(case)}


def signer(asked: str | None = None) -> dict[str, str]:
    """Who signs the export: the name asked for, else Settings › Publishing's account
    handle with the Website beside it as its `url`. Refused when neither names anyone."""
    named = (asked or "").strip()
    if named:
        return {"name": named}
    settings = config.load_settings()
    handle = str(settings.get("signature_handle") or "").strip()
    if not handle:
        raise OsaError(NO_AUTHOR)
    from .notefill import site_of

    site = _address(site_of(settings.get("report_site")))
    return {"name": handle, **({"url": site} if site else {})}


@dataclass(frozen=True)
class Packed:
    """A file a package may carry: the digest the document names it by, its name in
    the package and where it is in the case."""

    sha256: str
    name: str
    path: Path


@dataclass
class Export:
    """A document, the files a package of it would carry, and what to call either."""

    document: dict[str, Any]
    files: list[Packed] = field(default_factory=list)
    stem: str = "export"
    #: The case's OSA id the ids were computed from.
    case_uuid: str = ""
    #: How many proofs of a case export could not be an event.
    left_out: int = 0
    #: What a package carries, each file with its size, once its bounds are checked.
    planned: list[tuple[Packed, int]] = field(default_factory=list)


def build(
    case: Case, *, author: str | None = None, proof: str | None = None, package: bool = False, keep: bool = True,
) -> Export:
    """The OSA document for one proof, by its name, or for the whole case, and with
    ``package`` the files a `.osa.zip` of it carries, bounds checked.

    One proof is a standalone event with its sources. The case is `cases[0]`, holding
    every proof that states a checked point and rests on a file as an event; a proof
    that does neither has nothing an event can say, and stays out, counted.

    The case's OSA id is kept only once the export is known good, in whichever of its
    two copies lacks it: a refused one, past a bound included, writes nothing, and nor
    does one that answers no document (``keep=False``, a HEAD). Two first exports at once
    keep the first id, and the second is computed again under it.
    """
    signed = signer(author)
    held = case.osa_id()
    made = _build(case, signed, proof, held or str(uuid.uuid4()), package)
    if keep:
        # Written only now, and only into a copy that lacks it: a refused export and a
        # HEAD leave the case as they found it, its last change included.
        kept = case.keep_osa_id(made.case_uuid)
        if kept != made.case_uuid:
            made = _build(case, signed, proof, kept, package)
    return made


def _build(case: Case, signed: dict[str, str], proof: str | None, case_uuid: str, package: bool) -> Export:
    reader = _Reader(case, signed, case_uuid)
    if proof is not None:
        entity, spec = _named_proof(case, proof)
        event = reader.event(entity, spec)
        if event is None:
            raise OsaError(reader.refusal or NOT_LOCATED)
        made = Export(reader.document([event], with_case=False), reader.packed(),
                      stem=Path(entity["attrs"]["spec"]).stem, case_uuid=case_uuid)
    else:
        events = []
        left_out = 0
        for filed in _proofs(case):
            stated = _spec(case, filed)
            event = reader.event(filed, stated) if stated is not None else None
            if event is None:
                left_out += 1
            else:
                events.append(event)
        if not events:
            raise OsaError(NOTHING)
        made = Export(reader.document(events, with_case=True), reader.packed(),
                      stem=layout.slugify(str(case.read().get("name") or case.id), "case"),
                      case_uuid=case_uuid, left_out=left_out)
    if package:
        made.planned = package_plan(made)
    return made


def package_plan(export: Export) -> list[tuple[Packed, int]]:
    """The files a package carries, each with its size, refused past the bounds.

    A file the case no longer holds is left out, as OSA allows: its digest stays in
    the document, and a reader asks for it elsewhere."""
    planned: list[tuple[Packed, int]] = []
    total = 0
    for packed in export.files:
        try:
            size = packed.path.stat().st_size
        except OSError:
            continue
        if not packed.path.is_file():
            continue
        planned.append((packed, size))
        total += size
    if len(planned) > MAX_PACKAGE_FILES:
        raise TooLarge(
            f"These files are {len(planned)}, past the {MAX_PACKAGE_FILES} a package holds. "
            "Export without files, or one proof at a time."
        )
    if total > MAX_PACKAGE_BYTES:
        raise TooLarge(
            f"These files weigh {_gb(total)}, past the {_gb(MAX_PACKAGE_BYTES)} a package holds. "
            "Export without files, or one proof at a time."
        )
    return planned


def package_chunks(export: Export, planned: list[tuple[Packed, int]]) -> Iterator[bytes]:
    """The `.osa.zip`, as it is written: the document, then each file under
    `files/<sha256>.<ext>`.

    Each file is hashed before it goes. One whose bytes no longer match the digest the
    case recorded is left out rather than sent under a name that would lie about it,
    which a reader refuses the whole package for. So each file is read twice, once to
    check and once to send, and could still change in between: hashing while sending
    would find a mismatch only after its name was written, and the gap is a moment.
    """
    sink = _Sink()
    archive = zipfile.ZipFile(cast(IO[bytes], sink), mode="w", compression=zipfile.ZIP_STORED, allowZip64=True)
    try:
        now = datetime.now(timezone.utc)
        info = zipfile.ZipInfo(PACKAGE_DOCUMENT, (now.year, now.month, now.day, now.hour, now.minute, now.second))
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, json.dumps(export.document, ensure_ascii=False, indent=2).encode("utf-8"))
        yield sink.take()
        for packed, size in planned:
            try:
                if _digest(packed.path) != packed.sha256:
                    continue
                member = zipfile.ZipInfo.from_file(packed.path, packed.name, strict_timestamps=False)
                source = packed.path.open("rb")
            except OSError:
                continue  # gone since the plan: left out like a file the case no longer holds
            member.compress_type = zipfile.ZIP_STORED
            member.file_size = size
            with source, archive.open(member, "w") as written:
                for chunk in iter(lambda: source.read(_CHUNK), b""):
                    written.write(chunk)
                    if sink.size >= _CHUNK:
                        yield sink.take()
            yield sink.take()
        archive.close()
        yield sink.take()
    finally:
        try:
            archive.close()
        except ValueError:
            pass  # a file was still open: the reader left, nothing more is sent


# -- reading the case ------------------------------------------------------------------


def _named_proof(case: Case, name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The proof a name stands for, and its spec, or UnknownProof."""
    rel = layout.proof_spec_rel(layout.existing_stem(name, "proof"))
    try:
        case.resolve_inside(rel)
    except CaseError as exc:
        raise UnknownProof("proof not found") from exc
    entity = case.find_entity(attr="spec", value=rel)
    spec = _spec(case, entity) if entity is not None and entity.get("type") == "proof" else None
    if entity is None or spec is None:
        raise UnknownProof("proof not found")
    return entity, spec


def _proofs(case: Case) -> Iterator[dict[str, Any]]:
    """Every proof of the case, a bounded page at a time."""
    cursor: str | None = None
    while True:
        page = case.page_entities(limit=500, cursor=cursor, types=["proof"])
        yield from page["items"]
        cursor = page.get("next_cursor")
        if not cursor:
            return


def _spec(case: Case, entity: dict[str, Any]) -> dict[str, Any] | None:
    rel = (entity.get("attrs") or {}).get("spec")
    if not isinstance(rel, str) or not rel:
        return None
    try:
        spec = json.loads(case.resolve_inside(rel).read_text(encoding="utf-8"))
    except (OSError, ValueError, CaseError):
        return None
    return spec if isinstance(spec, dict) and spec.get("azimut_proof") == 1 else None


class _Reader:
    """One export's reads of the case, each entity, link list and file read once."""

    def __init__(self, case: Case, author: dict[str, str], case_uuid: str) -> None:
        self.case = case
        self.author = author
        self.case_uuid = case_uuid
        self.refusal = ""
        #: When the case last changed, which every graph write moves.
        self.case_changed = case.updated_at()
        self._entities: dict[str, dict[str, Any] | None] = {}
        self._links: dict[str, list[dict[str, Any]]] = {}
        self._sources: dict[str, dict[str, Any]] = {}  # entity id -> entity, in citation order
        self._files: dict[str, Packed] = {}  # sha256 -> the file a package carries for it
        self._addresses: AddressIndex | None = None
        # each file's media item, looked up once, and the collages read back to their pieces
        self._trace = scenes._Trace(case)

    # -- ids

    def native(self, entity_id: str) -> str:
        return _native(self.case_uuid, entity_id)

    def source_id(self, entity_id: str) -> str:
        return derive_id(TOOL, "source", self.native(entity_id))

    # -- the graph, read once

    def entity(self, entity_id: str) -> dict[str, Any] | None:
        if entity_id not in self._entities:
            self._entities[entity_id] = self.case.get_entity(entity_id)
        return self._entities[entity_id]

    def links(self, entity_id: str) -> list[dict[str, Any]]:
        if entity_id not in self._links:
            self._links[entity_id] = self.case.links_of(entity_id)
        return self._links[entity_id]

    def _collected_parents(self, entity_id: str) -> list[dict[str, Any]]:
        """What this was derived from, among the case's files and captures."""
        found = []
        for link in self.links(entity_id):
            if link["type"] != link_engine.DERIVED_FROM or link["from"] != entity_id:
                continue
            parent = self.entity(link["to"])
            if parent is not None and parent.get("type") in ("media", "capture"):
                found.append(parent)
        return found

    def _behind(self, entity_id: str) -> list[dict[str, Any]]:
        """Every file and capture reached from this one along `derived-from`, nearest first."""
        reached: list[dict[str, Any]] = []
        seen = {entity_id}
        queue = deque([entity_id])
        while queue:
            for parent in self._collected_parents(queue.popleft()):
                if parent["id"] not in seen:
                    seen.add(parent["id"])
                    reached.append(parent)
                    queue.append(parent["id"])
        return reached

    def _is_source(self, entity: dict[str, Any]) -> bool:
        """A capture, or a file nothing collected stands behind: what was gathered,
        not the frames, crops and collages the analyst made out of it."""
        if entity.get("type") == "capture":
            return True
        return entity.get("type") == "media" and not self._collected_parents(entity["id"])

    # -- a proof as an event

    def event(self, proof: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any] | None:
        """The event a proof states, or None when it cannot state one (`refusal` says why)."""
        self.refusal = ""
        attrs = proof.get("attrs") or {}
        stated = satellite.proof_points(self.case, proof["id"], satellite.spec_points(spec))
        # The first point is the conclusion and nothing else takes its rank: one nobody
        # checked leaves the proof unlocated, rather than handing the location to the
        # next point, a camera included. A later peer nobody checked is only dropped.
        if not stated or stated[0].get("proposed"):
            self.refusal = NOT_LOCATED
            return None
        points = [stated[0], *(point for point in stated[1:] if not point.get("proposed"))]
        behind = self._behind(proof["id"])
        material = [entity for entity in behind if self._is_source(entity)]
        footage, moments = self._footage(spec, material)
        # The footage leads the citations, wherever the derivation reached it: a reader
        # taking the first source for what was filmed must not land on a capture. Its
        # role stays unsaid, as a proof states none.
        cited = material if footage is None else [
            footage, *(entity for entity in material if entity["id"] != footage["id"])
        ]
        cited = [entity for entity in cited if self._citable(entity)]
        if not cited:
            self.refusal = NO_SOURCE
            return None
        for entity in cited:
            self._sources.setdefault(entity["id"], entity)
        footage_id = (
            self.source_id(footage["id"])
            if footage is not None and any(entity["id"] == footage["id"] for entity in cited)
            else None
        )

        places = self._places(proof["id"])
        first = points[0]
        place = places.get(satellite.coord_key(first["lat"], first["lon"]))
        event: dict[str, Any] = {
            "id": derive_id(TOOL, "event", self.native(proof["id"])),
            "title": self._title(proof, spec, first, place),
            "location": {"lat": first["lat"], "lng": first["lon"], **_precision(place)},
        }
        when = self._time(attrs, spec, first, footage_id)
        if when is not None:
            event["time"] = [when]
        frames = self._frames(behind)
        event["sources"] = [self._citation(entity, footage, moments, frames) for entity in cited]
        event["authors"] = [dict(self.author)]
        # The spec moves on a save only, where Details edits the date and the sentence and
        # a place's precision is edited on the place: the case's last change covers those.
        # Saying it changed when it did not costs a reader a look; the other way, an update.
        event["updated_at"] = _latest(
            spec.get("updated_at"), (proof.get("provenance") or {}).get("at"), self.case_changed,
        )
        reasoning = self._proof(proof, spec, points, footage_id)
        if reasoning:
            event["proof"] = reasoning
        # The camera is a proof point when there is footage it filmed; with none to name,
        # OSA cannot hold it there, and it stays a peer that says it was the camera.
        others = [
            {
                "lat": point["lat"], "lng": point["lon"],
                **({"label": point["label"]} if point["label"] else {}),
                **({"pov": True} if point.get("pov") else {}),
            }
            for point in points[1:]
            if not (point.get("pov") and footage_id)
        ]
        if others:
            event["azimut:points"] = others
        event["origin"] = {"tool": TOOL}
        return event

    def _citation(
        self, entity: dict[str, Any], footage: dict[str, Any] | None, moments: list[dict[str, Any]],
        frames: dict[str, list[float]],
    ) -> dict[str, Any]:
        """One source the event cites, with the moments the proof states in it when it
        is the footage the proof is about (a proof about a whole video states none), and
        the seconds of each video whose frames it shows."""
        cited: dict[str, Any] = {"id": self.source_id(entity["id"])}
        if moments and footage is not None and entity["id"] == footage["id"]:
            cited["azimut:moments"] = moments
        if frames.get(entity["id"]):
            cited[FRAMES] = frames[entity["id"]]
        return cited

    def _frames(self, behind: list[dict[str, Any]]) -> dict[str, list[float]]:
        """The seconds of each video whose frames the proof shows, by the video's entity:
        each frame Inspect cut and each piece a collage laid at an instant of a video,
        wherever the derivation reached them, a capture made over a frame included."""
        items = self._trace.items([path for entity in behind if (path := _path_of(entity))])
        found: dict[str, set[float]] = {}
        for entity in behind:
            item = items.get(_path_of(entity) or "")
            source = (item or {}).get("source")
            if not isinstance(source, dict) or source.get("type") != "inspect":
                continue
            if source.get("op") == scenes.FRAME_OP:
                at = scenes._seconds(source.get("time"))
                if at is not None:
                    for parent in self._collected_parents(entity["id"]):
                        self._carry(parent, at, found, 0)
            elif source.get("op") == scenes.COLLAGE_OP:
                # a piece that is a frame is reached by the walk itself; one that is the
                # video names its instant only on the collage
                parents = {_path_of(parent): parent for parent in self._collected_parents(entity["id"])}
                for path, time in scenes._composed_pieces(self._trace, item) or []:
                    at = scenes._seconds(time)
                    if at is not None and path in parents:
                        self._carry(parents[path], at, found, 0)
        return {entity_id: sorted(instants) for entity_id, instants in found.items()}

    def _carry(self, entity: dict[str, Any], at: float, found: dict[str, set[float]], depth: int) -> None:
        """Note an instant on each video it is a second of, each on its own clock: the one
        the frame was cut from, then back through an enhanced copy or a clip to the video
        the case collected. Each video keeps its own, since the footage an event cites
        can be the enhanced copy the analyst worked on."""
        path = _path_of(entity)
        item = (self._trace.items([path]).get(path) if path else None) or {}
        if item.get("kind") == "video":
            found.setdefault(entity["id"], set()).add(round(at, 3))
        if self._is_source(entity):
            return
        shift = _clock_shift(item.get("source"))
        if shift is None or depth >= _CLOCK_DEPTH:
            return
        for parent in self._collected_parents(entity["id"]):
            self._carry(parent, at + shift, found, depth + 1)

    def _footage(
        self, spec: dict[str, Any], material: list[dict[str, Any]]
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        """The file the proof's date and its camera are about, and the moments in it.

        The video the proof is about (`scenes.star_video`, its ★) when it rests on one;
        else the first file it rests on that is not a capture, since an orbital picture
        was taken when the provider flew over, not when anything happened.
        """
        video, moments = scenes.star_video(self.case, spec)
        if video:
            items = self.case.media_items_by_paths([video])
            entity = self.entity(str(items[0].get("entity_id"))) if items and items[0].get("entity_id") else None
            if entity is not None:
                return entity, [{"start": one["start"], "end": one["end"]} for one in moments]
        for entity in material:
            if entity.get("type") == "media":
                return entity, []
        return None, []

    def _citable(self, entity: dict[str, Any]) -> bool:
        """Whether OSA can name it: by its file's digest, or by the address it came from."""
        attrs = entity.get("attrs") or {}
        return bool(_sha256(attrs.get("sha256")) or _address(attrs.get("source_url")))

    def _places(self, proof_id: str) -> dict[str, dict[str, Any]]:
        """The places this proof concludes on, by the point they stand at."""
        found: dict[str, dict[str, Any]] = {}
        for link in self.links(proof_id):
            if link["from"] != proof_id or link["type"] not in satellite.PLACE_VERBS:
                continue
            place = self.entity(link["to"])
            attrs = (place or {}).get("attrs") or {}
            if place is None or place.get("type") != "place":
                continue
            try:
                found.setdefault(satellite.coord_key(attrs["lat"], attrs["lon"]), place)
            except (KeyError, TypeError, ValueError):
                continue
        return found

    def _title(
        self, proof: dict[str, Any], spec: dict[str, Any], first: dict[str, Any], place: dict[str, Any] | None
    ) -> str:
        """The proof's own name; for one the app named, where it stands, as its list says it."""
        name = str(spec.get("title") or proof.get("label") or "").strip()
        if name and not layout.is_default_name(name, "proof"):
            return name[:255]
        return (satellite.place_words(place) or satellite.coords_label(first["lat"], first["lon"], "dd"))[:255]

    def _time(
        self, attrs: dict[str, Any], spec: dict[str, Any], first: dict[str, Any], footage_id: str | None
    ) -> dict[str, Any] | None:
        """The date the proof states: observed in its footage when it rests on one.

        Read as `load_proof` reads it, Details winning over the spec, blank included,
        on the clock it was stated on: the analyst's zone, else the point's.
        """
        stated = attrs["when"] if "when" in attrs else spec.get("when")
        if not isinstance(stated, str) or not stated.strip():
            return None
        held = attrs.get("when_zone")
        picked = spec.get("whenZone")
        zone = next(
            (one for one in (held, picked) if isinstance(one, str) and temporal.valid_zone(one)),
            localtime.zone_for(first["lat"], first["lon"]),
        )
        value = osa_time(stated.strip(), zone)
        if value is None:
            return None
        entry: dict[str, Any] = {"value": value}
        if footage_id:
            entry["role"] = "observed"
            entry["source"] = footage_id
        entry["azimut:zone"] = zone
        return entry

    def _proof(
        self, proof: dict[str, Any], spec: dict[str, Any], points: list[dict[str, Any]], footage_id: str | None
    ) -> dict[str, Any]:
        """What the proof shows: its sentence, its picture, and where the camera stood."""
        attrs = proof.get("attrs") or {}
        reasoning: dict[str, Any] = {}
        text = attrs["notes"] if "notes" in attrs else spec.get("description")
        if isinstance(text, str) and text.strip():
            reasoning["text"] = text.strip()
        picture = self._picture(attrs)
        if picture is not None:
            reasoning["media"] = [picture]
        camera = next((point for point in points if point.get("pov")), None)
        if camera is not None and footage_id:
            reasoning["points"] = [{
                "lat": camera["lat"], "lng": camera["lon"], "role": "camera", "source": footage_id,
                **({"label": camera["label"]} if camera["label"] else {}),
            }]
        return reasoning

    def _picture(self, attrs: dict[str, Any]) -> dict[str, Any] | None:
        """The proof's rendered picture, by its digest, with the credits it carries."""
        rel = attrs.get("path")
        if not isinstance(rel, str) or not rel:
            return None
        try:
            path = self.case.resolve_inside(rel)
            digest = _digest(path)
        except (OSError, CaseError):
            return None
        self._files.setdefault(digest, Packed(digest, _packed_name(digest, path), path))
        picture: dict[str, Any] = {"sha256": digest, "mime": _mime(path.name)}
        credit = str(attrs.get("imagery_credits") or "").strip()
        if credit:
            picture["credit"] = credit
        return picture

    # -- sources

    def _render_sources(self) -> list[dict[str, Any]]:
        entities = list(self._sources.values())
        paths = [str((entity.get("attrs") or {}).get("path") or "") for entity in entities]
        items: dict[str, dict[str, Any]] = {}
        wanted = [path for path in paths if path]
        for start in range(0, len(wanted), 500):
            for item in self.case.media_items_by_paths(wanted[start:start + 500]):
                items[str(item.get("path"))] = item
        return [self._source(entity, items.get(path) or {}) for entity, path in zip(entities, paths)]

    def _source(self, entity: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
        attrs = entity.get("attrs") or {}
        held = item.get("source")
        origin: dict[str, Any] = held if isinstance(held, dict) else {}
        out: dict[str, Any] = {"id": self.source_id(entity["id"])}
        url = _address(attrs.get("source_url")) or _address(origin.get("url"))
        if url:
            link: dict[str, Any] = {"url": url}
            posted = _day(origin.get("upload_date"))
            if posted:
                link["posted_at"] = posted
            archive = self._archive(attrs, url)
            if archive:
                link["archive"] = archive
            out["links"] = [link]
        digest = _sha256(attrs.get("sha256"))
        rel = attrs.get("path")
        if digest:
            filename = str(origin.get("original_name") or item.get("filename") or Path(str(rel or "")).name).strip()
            media: dict[str, Any] = {"sha256": digest, "mime": _mime(filename or str(rel or ""))}
            if filename:
                media["filename"] = filename
            credit = copernicus_credit.normalise_attribution(
                str(origin.get("attribution") or ""), _text(origin.get("imagery_date"))
            ).strip()
            if credit:
                media["credit"] = credit
            out["media"] = media
            if isinstance(rel, str) and rel:
                try:
                    path = self.case.resolve_inside(rel)
                except CaseError:
                    path = None
                if path is not None:
                    self._files.setdefault(digest, Packed(digest, _packed_name(digest, path), path))
        if self._from_orbit(attrs, origin):
            out["capture_device"] = "satellite"
        publisher = _publisher(origin)
        if publisher:
            out["publisher"] = publisher
        title = str(entity.get("label") or "").strip()
        if title:
            out["title"] = title[:255]
        out["origin"] = {"tool": TOOL}
        return out

    def _archive(self, attrs: dict[str, Any], url: str) -> dict[str, Any] | None:
        """The archived copy of the page the file came from: kept on the file, else on
        the bookmark the case holds for that page."""
        held = _archive(attrs.get("archive_url"), attrs.get("archived_at"))
        if held:
            return held
        if self._addresses is None:
            self._addresses = AddressIndex(self.case)
        for bookmark in self._addresses.find(url, types=("bookmark",)):
            kept = bookmark.get("attrs") or {}
            found = _archive(kept.get("archive_url"), kept.get("archived_at"))
            if found:
                return found
        return None

    def _from_orbit(self, attrs: dict[str, Any], origin: dict[str, Any]) -> bool:
        """Whether a capture was taken from orbit: one the app drew from a satellite's
        own layer (`ORBITAL`). Esri, Wayback, Mapbox and Google serve mosaics that turn
        aerial at high zoom, and OSA counts an aircraft apart, so their captures and every
        map site's screenshot say nothing: OSA reads that as unknown."""
        if origin.get("type") != "satellite":
            return False
        provider = str(origin.get("provider") or attrs.get("provider") or "")
        return provider.partition(sentinel.VARIANT_SEP)[0] in ORBITAL

    # -- the document

    def document(self, events: list[dict[str, Any]], *, with_case: bool) -> dict[str, Any]:
        sources = self._render_sources()
        document: dict[str, Any] = {
            "$schema": SCHEMA,
            "producer": {"tool": TOOL, "version": __version__},
            "created_at": _now(),
        }
        if with_case:
            document["cases"] = [self._case(events, sources)]
        document["events"] = events
        document["sources"] = sources
        return document

    def _case(self, events: list[dict[str, Any]], sources: list[dict[str, Any]]) -> dict[str, Any]:
        manifest = self.case.read()
        made: dict[str, Any] = {
            "id": derive_id(TOOL, "case", self.case_uuid),
            "title": (str(manifest.get("name") or "").strip() or self.case.id)[:255],
        }
        if events:
            made["events"] = [{"id": event["id"]} for event in events]
        if sources:
            made["sources"] = [{"id": source["id"]} for source in sources]
        made["authors"] = [dict(self.author)]
        created = _instant(manifest.get("created_at"))
        if created:
            made["created_at"] = created
        made["updated_at"] = _latest(self.case_changed, manifest.get("updated_at"), manifest.get("created_at"))
        made["origin"] = {"tool": TOOL}
        return made

    def packed(self) -> list[Packed]:
        return list(self._files.values())


# -- values --------------------------------------------------------------------------


def osa_time(value: str, zone: str) -> str | None:
    """A date the proof states, as OSA writes it, or None when it reads as no date.

    A date, a month, a year and their intervals are written as they are, qualifiers
    included: OSA reads a date in the local time of the place. An instant with an
    offset or a Z is too. A wall-clock reading gets the offset ``zone`` had on that
    day; a located proof always has one, its point's when the analyst picked none.
    """
    try:
        parsed = temporal.parse_temporal(value, tz=zone)
    except temporal.TemporalError:
        return None
    ends = [parsed.start] if parsed.end is None else [parsed.start, parsed.end]
    written = [_bound(end, zone) for end in ends]
    if any(bound is None for bound in written):
        return None
    return "/".join(bound for bound in written if bound is not None)


def _bound(end: temporal.TemporalEndpoint, zone: str) -> str | None:
    if end.zone in ("date-only", "utc", "offset"):
        return end.raw
    try:
        naive = datetime.fromisoformat(end.raw)
    except ValueError:
        return None
    aware = naive.replace(tzinfo=localtime.zone_info(zone))
    offset = aware.utcoffset() or timedelta(0)
    seconds = int(offset.total_seconds())
    if seconds % 60:
        # a historical local mean time, which an RFC 3339 offset cannot write
        return aware.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    sign = "+" if seconds >= 0 else "-"
    hours, minutes = divmod(abs(seconds) // 60, 60)
    return f"{end.raw}{sign}{hours:02d}:{minutes:02d}"


def _precision(place: dict[str, Any] | None) -> dict[str, Any]:
    """How tightly the place is pinned (ONTOLOGY "How precise a place is"), as OSA says it."""
    attrs = (place or {}).get("attrs") or {}
    out: dict[str, Any] = {}
    radius = attrs.get("radius_m")
    if isinstance(radius, (int, float)) and not isinstance(radius, bool) and math.isfinite(radius) and radius > 0:
        out["radius_m"] = radius
    footprint = _footprint(attrs.get("footprint"))
    if footprint is not None:
        out["footprint"] = footprint
    return out


def _footprint(shape: Any) -> dict[str, Any] | None:
    """A Polygon or MultiPolygon in OSA's shape: rings of `[lng, lat]`, closed, nothing else."""
    if not isinstance(shape, dict) or shape.get("type") not in ("Polygon", "MultiPolygon"):
        return None

    def ring(raw: Any) -> list[list[float]] | None:
        if not isinstance(raw, list) or len(raw) < 4:
            return None
        points = []
        for position in raw:
            if not isinstance(position, (list, tuple)) or len(position) < 2:
                return None
            lng, lat = position[0], position[1]
            if not all(isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) for n in (lng, lat)):
                return None
            if not (-180 <= lng <= 180 and -90 <= lat <= 90):
                return None
            points.append([lng, lat])
        return points if points[0] == points[-1] else None

    def polygon(raw: Any) -> list[list[list[float]]] | None:
        if not isinstance(raw, list) or not raw:
            return None
        rings = [ring(one) for one in raw]
        return None if any(one is None for one in rings) else [one for one in rings if one is not None]

    coordinates = shape.get("coordinates")
    if shape["type"] == "Polygon":
        made = polygon(coordinates)
        return {"type": "Polygon", "coordinates": made} if made else None
    if not isinstance(coordinates, list) or not coordinates:
        return None
    parts = [polygon(one) for one in coordinates]
    if any(part is None for part in parts):
        return None
    return {"type": "MultiPolygon", "coordinates": [part for part in parts if part is not None]}


def _path_of(entity: dict[str, Any]) -> str | None:
    path = (entity.get("attrs") or {}).get("path")
    return path if isinstance(path, str) and path else None


def _clock_shift(source: Any) -> float | None:
    """How far into the video it was made from a video Inspect made starts, when it keeps
    that video's clock: an enhanced copy at 0, a clip at its ``start``. None for any other."""
    if not isinstance(source, dict) or source.get("type") != "inspect":
        return None
    if source.get("op") == _ENHANCED:
        return 0.0
    return scenes._seconds(source.get("start")) if source.get("op") == _CLIP else None


def _publisher(origin: dict[str, Any]) -> dict[str, Any] | None:
    """Who published a downloaded file, as its downloader read it: the uploader, on
    the platform its extractor names."""
    name = _text(origin.get("uploader"))
    if not name:
        return None
    publisher: dict[str, Any] = {"name": name}
    extractor = (_text(origin.get("extractor")) or "").split(":", 1)[0].strip().lower()
    platform = _PLATFORM_OF.get(extractor, extractor)
    if platform and platform not in _NO_PLATFORM:
        publisher["platform"] = platform
    return publisher


def _archive(url: Any, at: Any) -> dict[str, Any] | None:
    address = _address(url)
    if not address:
        return None
    host = (urlsplit(address).hostname or "").lower().removeprefix("www.")
    archive: dict[str, Any] = {"url": address, "provider": _ARCHIVES.get(host, "other")}
    stamped = _instant(at)
    if stamped:
        archive["archived_at"] = stamped
    return archive


def _address(value: Any) -> str | None:
    """An absolute http(s) address as OSA's url pattern takes one, its scheme lowercased
    (`HTTPS://` names the same page, and the pattern refuses it) and any user name or
    password taken out, so a login typed into an address never leaves in an export;
    None for anything else."""
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return None
    host = parts.netloc.rpartition("@")[2]
    text = urlunsplit(parts._replace(scheme=parts.scheme.lower(), netloc=host))
    return text if _URL.fullmatch(text) else None


def _sha256(value: Any) -> str | None:
    return value.lower() if isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value) else None


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _day(value: Any) -> str | None:
    """A downloader's upload day, `YYYYMMDD`, as an RFC 3339 date."""
    text = _text(value)
    if not text or not re.fullmatch(r"\d{8}", text):
        return None
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:])).isoformat()
    except ValueError:
        return None


def _instant(value: Any) -> str | None:
    """A stored moment as an RFC 3339 instant with seconds, in UTC, or None."""
    text = _text(value)
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _latest(*moments: Any) -> str:
    """The latest of these stored moments as an RFC 3339 instant, now when none reads."""
    read = [stamp for stamp in (_instant(moment) for moment in moments) if stamp]
    return max(read) if read else _now()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mime(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    found = _MIME.get(suffix) or mimetypes.guess_type(f"file{suffix}", strict=False)[0] or ""
    return found if _MIME_SHAPE.fullmatch(found) else "application/octet-stream"


def _packed_name(digest: str, path: Path) -> str:
    """`files/<sha256>` and the file's own extension, so it opens outside OSA tools."""
    suffix = path.suffix.lower()
    return f"files/{digest}{suffix if _SUFFIX.fullmatch(suffix) else ''}"


def _digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _gb(size: int) -> str:
    return f"{size / 1024**3:.1f} GB"


class _Sink:
    """Where the zip writes, handed on as bytes as soon as there are some: it never
    seeks, so `zipfile` writes each size after its file rather than going back."""

    def __init__(self) -> None:
        self._chunks: list[bytes] = []
        self.size = 0

    def write(self, data: bytes) -> int:
        self._chunks.append(bytes(data))
        self.size += len(data)
        return len(data)

    def flush(self) -> None:
        pass

    def take(self) -> bytes:
        out = b"".join(self._chunks)
        self._chunks.clear()
        self.size = 0
        return out
