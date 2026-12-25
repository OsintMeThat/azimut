"""Where an item of the case comes from: the one reading a printed note uses.

A note printed for someone else has to say, for everything it shows or cites,
where that came from, and say it the same way everywhere. The credit line under a
picture, the `Watch` line under a video, the address a reference links to and the
numbered list of sources at the end of the document all read this module, so the
four can never disagree.

**What it reads.** Only the case's own index: the entity, the media sidecar the
browse index keeps (`media_items_by_paths`), the `derived-from` chain
(`links.derivation_subgraph`, the slice Geo Proof and the Post composer trace a
picture back to its original over) and a confirmed `posted` edge. Nothing is
fetched, and every address is checked to be one a reader can open (`web`).

**What each producer recorded.** A download keeps its post's address, author and
day; a capture its imagery's provider, day and credit; an extension screenshot
the page it was taken on as well; a Compare or Detect picture the day of each of
its two images; a Horizon picture the eye it was drawn from and the terrain's
credits. A file uploaded with nothing said about it says nothing, and nothing is
made up for it.

**Origins.** An Inspect frame, a collage, a proof: each was made in the case out
of other items and carries no address of its own. Its origins are the items it was
made from, followed a few hops at most and never round a loop, and its credit is
taken from them: a frame cut from a video posted on x.com credits `Source: x.com`,
linked to the post, and a collage of three posts says the first and `+2`.

**One source, one key.** Two citations of the same item are one source: an item of
the case is keyed by its entity id (or its path, for a file the graph does not
hold) and a written link by its address. A written link to the page of an item the
document also cites is that item: the same address, or the same page as the case's
source lookup reads it (`urltitles.url_key`), which drops the `#fragment`. So a
quote linked to the passage it was taken from (`#:~:text=…`) beside the chip of the
page it is on is one source, not two.

**A written link finds what the case holds at its address**, cited or not: the file
downloaded from that post, the bookmark of that page, the capture of that map view
(`urltitles.AddressIndex`, read once per document). The link is then that item, with
its author, its day, its archived copy and the day it was collected, and the text
keeps the words it was written with. A proof imported from somebody's post is not the
post: a link to that post stays a web page, collected the day the proof was imported.
A link the case holds nothing for is a bare web page, exactly as before.
"""

from __future__ import annotations

import math
import re
from collections import deque
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any, Iterable, Iterator
from urllib.parse import parse_qsl, urlsplit

from . import copernicus_credit, entities, links, notes_style, timeline, urltitles, verifylinks
from .proposals import URL_ATTRS

if TYPE_CHECKING:
    from ..workspace import Case

#: How far back a made item's origins are followed: a proof, the frame it shows,
#: the video that frame was cut from, and one more.
MAX_HOPS = 4
#: How many items one made item names as its origins (a collage of many pieces).
MAX_ORIGINS = 12
#: How many sources the list at the end of a document holds.
MAX_ENTRIES = 500
#: How long a label or an author is kept, in characters.
MAX_LABEL = 200

#: The types a note can show as a picture: a file of the case, with its origins.
FILE_TYPES = links.EMBEDDED_TYPES
#: The attr an archived copy is kept under (a bookmark's declared field).
ARCHIVE = "archive_url"
#: Where the analyst published an item of their own, a proof on X say (a proof's
#: declared field). Not where it comes from: a report links the item to it. A proof
#: Post marked posted with a link is read the same way (`urltitles.own_posts`).
POSTED = "posted_url"

#: What kind of thing a source is.
PAGE = "page"
POST = "post"
ACCOUNT = "account"
IMAGERY = "imagery"
FILE = "file"

#: The routes a picture of the ground from above came in by, which say whose
#: imagery it is and of which day.
IMAGERY_ROUTES = ("satellite", "screenshot", "compare")
#: A picture Horizon drew of the terrain from an eye.
HORIZON = "horizon"
#: A page of a Map plate, whose face carries the credits it owes.
PLATE = "map-plate"
#: A Graph or a Timeline reading drawn as a picture, and the snapshot that froze it.
READING = "analysis-view"
#: How the day an item came into the case is said, by the route it came in by.
ARRIVALS = {"satellite": "captured", "screenshot": "captured", "inspect": "made", "compare": "made",
            "horizon": "made", "map-plate": "made", "wall": "made", "analysis-view": "made"}

#: How many days one provider's imagery names before the first and the last stand for them.
MAX_DAYS_SAID = 4
#: What a figure filed from a Map plate is called.
PLATE_NOUN = "Map plate"
#: What a file of the case is called, by what its bytes are.
FILE_NOUNS = {"image": "Picture", "video": "Video", "audio": "Audio"}
#: Imagery named when the app no longer lists it (a keyed basemap whose key is gone):
#: the passes Detect reads and the keyed basemaps a Compare picture can hold.
KNOWN_NAMES = {
    "sentinel2": "Sentinel-2", "sentinel1": "Sentinel-1", "esri-wayback": "Esri Wayback",
    "google-satellite": "Google Satellite", "google-js": "Google Satellite", "mapbox-satellite": "Mapbox Satellite",
}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
#: A day, and a moment of one (`2026-03-02T10:22:00Z`, a radar pass's time).
INSTANT = re.compile(r"^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2})?Z$")
#: The day a copy was made, kept beside its address once something archived it.
ARCHIVED_AT = "archived_at"
#: A bookmark's page as it called itself and the day it was published, read back from
#: its archived copy by Archive every link (`linkarchive`), never typed.
PAGE_TITLE = "page_title"
PUBLISHED_AT = "published_at"
#: Who files the bookmarks of a note's links: their label is the link's words, not a title.
LINKS_FILED_BY = "note"
#: A Wayback copy's address says when it was taken: `web.archive.org/web/20261118093012/…`.
WAYBACK_STAMP = re.compile(r"^/web/(\d{4})(\d{2})(\d{2})\d*[a-z_]*/", re.I)
#: Where an archived copy of a page lives: such a link is a copy already, dated by the archive.
ARCHIVE_HOSTS = ("web.archive.org", "wayback.archive.org", "archive.org", "archive.today", "archive.ph",
                 "archive.is", "archive.li", "archive.md", "archive.vn", "ghostarchive.org", "perma.cc")
#: Pages that are the app's own tools rather than sources: the viewers a reader checks
#: imagery in (`verifylinks`) and the imagery services the captures are drawn from, each
#: a host, or a host and the path the tool lives under.
OWN_TOOLS = ("livingatlas.arcgis.com/wayback", "browser.dataspace.copernicus.eu", "server.arcgisonline.com",
             "services.arcgisonline.com", "wayback.maptiles.arcgis.com")


@dataclass(frozen=True)
class Credit:
    """The small line under a picture saying where it came from: what kind of source
    (`Source`, `Imagery`, `Terrain`, `Watch`), the place, and the address it links to
    ("" for none)."""

    kind: str
    value: str
    link: str = ""


@dataclass(frozen=True)
class Reading:
    """One picture of the ground in an item: whose imagery, and of which day (as the
    Time panel reads it, `~` at the end when the provider only estimates it)."""

    provider: str
    day: str = ""


@dataclass(frozen=True)
class Source:
    """What the case knows about where one item comes from, each field empty when it
    knows nothing."""

    #: What makes two citations one source: `entity:<id>`, `path:<case path>` or `url:<address>`.
    key: str
    #: What the item is called, and what kind of thing it is: `page`, `post`,
    #: `account`, `imagery` or `file`, and the word a reader is told (`Video`).
    label: str = ""
    kind: str = ""
    noun: str = ""
    #: The original address and an archived copy, both http(s), and the day that copy
    #: was made when the case knows it.
    address: str = ""
    archive: str = ""
    archived: str = ""
    #: Where the analyst published it (`POSTED`), http(s).
    posted: str = ""
    #: The account or author the case records.
    author: str = ""
    #: The day the content is from (a post's day; imagery days are in ``readings``),
    #: and the day it came into the case, said with ``arrival`` (`collected`, `made`).
    published: str = ""
    collected: str = ""
    arrival: str = "collected"
    #: Each picture of the ground it holds, and the provider's own credit line.
    readings: tuple[Reading, ...] = ()
    attribution: str = ""
    #: Public pages a reader checks that imagery on, as `(site, address)` (`verifylinks`).
    verify: tuple[tuple[str, str], ...] = ()
    #: Where a drawn view was seen from, and the moment a frame was cut at.
    seen: str = ""
    at: str = ""
    #: A file of the case: its fingerprint and its path.
    sha256: str = ""
    path: str = ""
    entity_id: str = ""
    #: Made in the case out of other items, which are its origins (nearest first).
    derived: bool = False
    origins: tuple["Source", ...] = ()
    #: The road a file came in by, as its sidecar says (`download`, `inspect`, `horizon`…),
    #: and the type of its record: what "How this was made" names the tools from.
    route: str = ""
    type: str = ""
    #: Every set of words the note links a page the case holds nothing of with, in order:
    #: where a written title is found when the first link only named the site.
    words: tuple[str, ...] = ()
    #: The work's own title as it was published: a page's, read back from its archived
    #: copy (`linkarchive`), or a publication's. Never the words a note linked it with.
    title: str = ""
    #: Who issued a publication: its press or its organization.
    publisher: str = ""

    @property
    def host(self) -> str:
        return host(self.address or self.archive)

    @property
    def sourced(self) -> bool:
        """Whether anything says where it comes from: an address, an archived copy, an
        author, the imagery it holds, the terrain it draws, or what it was made from."""
        return bool(
            self.address or self.archive or self.author or self.readings or self.attribution or self.origins
        )

    @property
    def citable(self) -> bool:
        """Whether a reference to it belongs in a list of sources: it says where it
        comes from, or it is a file of the case, which is evidence of its own."""
        return self.sourced or bool(self.path)

    def lineage(self) -> Iterator["Source"]:
        """Itself, then its origins, nearest first, each once."""
        seen: set[str] = set()
        queue: deque[Source] = deque([self])
        while queue:
            one = queue.popleft()
            if one.key in seen:
                continue
            seen.add(one.key)
            yield one
            queue.extend(one.origins)

    @property
    def traced_address(self) -> str:
        """Its own address, else the first one along its origins."""
        return next((one.address for one in self.lineage() if one.address), "")

    @property
    def link(self) -> str:
        """Where a reference to it links: where the analyst published it, else its
        address, its archived copy, else the first address along its origins. A proof
        named in the text opens the post that showed it, the citation after it still
        reaching its sources; a reader wants the page itself and only falls back on the
        snapshot."""
        return self.posted or self.address or self.archive or self.traced_address

    def imagery(self) -> str:
        """`Esri World Imagery, about 12 March 2024 · Maxar`: whose imagery and of
        which day, a pair's two days together, and the provider's own credit last,
        where a cut costs least."""
        said: list[str] = []
        for provider in dict.fromkeys(reading.provider for reading in self.readings):
            days = [spoken_day(reading.day) for reading in self.readings if reading.provider == provider]
            days = [day for day in days if day]
            # an evolution sheet holds many days: its first and last stand for the rest
            if len(days) > MAX_DAYS_SAID:
                when = f"{len(days)} pictures, {days[0]} to {days[-1]}"
            else:
                when = ", ".join(days[:-1]) + (" and " if len(days) > 1 else "") + "".join(days[-1:])
            said.append(", ".join(part for part in (provider, when) if part))
        shown = " and ".join(part for part in said if part)
        lead = self.readings[0].provider if len(self.readings) == 1 else ""
        if self.attribution and self.attribution != lead and self.kind == IMAGERY:
            shown = f"{shown} · {self.attribution}" if shown else self.attribution
        return shown

    def credit(self) -> Credit | None:
        """The line under a picture of it, from what the case recorded.

        Imagery says whose and of which day, linked to the page it was taken on when
        there was one. Anything else with an address says where it is online. A
        made item says what its origins say, the first and how many more; a terrain
        drawing with no photo of its own credits the terrain.
        """
        if self.kind == IMAGERY:
            shown = self.imagery()
            if shown:
                return Credit("Imagery", shown, self.address)
        if self.address:
            return Credit("Source", host(self.address), self.address)
        found: list[Credit] = []
        for origin in self.origins:
            credit = origin.credit()
            if credit is not None and credit not in found:
                found.append(credit)
        if found:
            first = found[0]
            more = f" +{len(found) - 1}" if len(found) > 1 else ""
            return Credit(first.kind, f"{first.value}{more}", first.link)
        if self.attribution:
            return Credit("Map" if self.noun == PLATE_NOUN else "Terrain", self.attribution)
        return None


class Reader:
    """One document's reading of a case: each item read once, nothing written.

    A source is kept once read, so a picture shown three times and cited twice
    costs one lookup. A reading that fails (an index the case does not have) leaves
    the item without what it would have said rather than failing the document.
    ``case`` is None for a template, which cites only the web.
    """

    def __init__(self, case: "Case | None") -> None:
        self.case = case
        self._entities: dict[str, Source | None] = {}
        self._files: dict[str, Source | None] = {}
        self._links: dict[str, Source] = {}
        self._items: dict[str, dict[str, Any]] = {}
        self._rows: dict[str, dict[str, Any] | None] = {}
        self._parents: dict[str, list[str]] = {}
        self._reading: set[str] = set()
        self._names: dict[str, str] | None = None
        self._index: urltitles.AddressIndex | None = None

    # -- what a note can point at ---------------------------------------------

    def entity(self, entity_id: str) -> Source | None:
        """The source of a record of the case, or None when it is no longer there."""
        return self._entity(entity_id, 0)

    def file(self, relative: str) -> Source | None:
        """The source of a case file named by its path: its entity's, when the index
        knows one, else what the index says of the file itself."""
        if self.case is None:
            return None
        if relative in self._files:
            return self._files[relative]
        item = self._item(relative)
        entity_id = str(item.get("entity_id") or "")
        source = self.entity(entity_id) if entity_id else None
        if source is None:
            source = self._read(None, relative, 0)
        self._files[relative] = source
        return source

    def link(self, address: str, words: str = "") -> Source:
        """A web page a note links to: the item the case holds at that address when it
        holds one, else the page, named by the words of its first link."""
        said = _line(words)
        found = self._links.get(address)
        if found is not None:
            if found.key.startswith("url:") and said and said != address and said not in found.words:
                found = replace(found, words=(*found.words, said))
                self._links[address] = found
            return found
        label = said
        if not label or label == address:
            label = host(address)
        source = Source(key=f"url:{address}", label=label, kind=PAGE, noun="Web page", address=address,
                        words=(said,) if said and said != address else ())
        source = self._held(address, source)
        self._links[address] = source
        return source

    def latest(self, source: Source) -> Source:
        """A written link's source with every set of words the note has linked it with so far."""
        if source.key.startswith("url:"):
            return self._links.get(source.address, source)
        return source

    @property
    def index(self) -> urltitles.AddressIndex:
        """Every item of the case that holds an address, read the first time a link asks."""
        if self._index is None:
            try:
                self._index = urltitles.AddressIndex(self.case)
            except Exception:  # a case that cannot be read says nothing more of its links
                self._index = urltitles.AddressIndex(None)
        return self._index

    def held(self, address: str) -> dict[str, Any] | None:
        """The record a written link to ``address`` finds in the case, or None."""
        if self.case is None or not urltitles.url_key(address):
            return None
        return self.index.first(address)

    def _held(self, address: str, page: Source) -> Source:
        """``page``, or what the case holds at its address."""
        record = self.held(address)
        if record is None:
            return page
        item = self.entity(str(record.get("id") or ""))
        if item is None:
            return page
        if record.get("type") == "proof":
            # the post a proof was imported from: still that page, seen the day it came in
            return replace(page, collected=item.collected)
        return item if item.address else page

    # -- reading --------------------------------------------------------------

    def _entity(self, entity_id: str, depth: int) -> Source | None:
        if entity_id in self._entities:
            return self._entities[entity_id]
        record = self._row(entity_id)
        if record is None:
            self._entities[entity_id] = None
            return None
        kind = str(record.get("type") or "")
        attrs = record.get("attrs") or {}
        # a record with no type is read as the file it points at, as the renderer does
        path = str(attrs.get("path") or "") if kind in FILE_TYPES or not kind else ""
        self._reading.add(entity_id)
        try:
            source = self._read(record, path, depth)
        finally:
            self._reading.discard(entity_id)
        self._entities[entity_id] = source
        return source

    def _read(self, record: dict[str, Any] | None, path: str, depth: int) -> Source:
        """What one item says about itself and, for a file, what its sidecar says."""
        attrs: dict[str, Any] = (record or {}).get("attrs") or {}
        kind = str((record or {}).get("type") or "")
        entity_id = str((record or {}).get("id") or "")
        item = self._item(path) if path else {}
        recorded = item.get("source")
        sidecar: dict[str, Any] = recorded if isinstance(recorded, dict) else {}
        route = str(sidecar.get("type") or "")
        imagery = route in IMAGERY_ROUTES or kind == "capture"

        declared = entities.entity_type(kind)
        keys = [
            *([URL_ATTRS[kind]] if kind in URL_ATTRS else []),
            "url",
            "source_url",
            *(attr.key for attr in (declared.attrs if declared else ()) if attr.kind == "url" and attr.key not in (ARCHIVE, POSTED)),
        ]
        address = next((one for one in (web(attrs.get(key)) for key in keys) if one), "")
        address = address or web(sidecar.get("url")) or web(sidecar.get("webpage_url"))
        archive = web(attrs.get(ARCHIVE)) or web(sidecar.get(ARCHIVE))
        archived = (_day(attrs.get(ARCHIVED_AT)) or _day(sidecar.get(ARCHIVED_AT)) or archive_day(archive)) if archive else ""

        author = _line(sidecar.get("uploader"))
        if not author and entity_id and path:
            author = self._posted_by(entity_id)
        collected = ""
        if kind == "social-post":
            collected = _day(((record or {}).get("provenance") or {}).get("at"))
        elif path or kind == "bookmark":
            provenance = (record or {}).get("provenance") or {}
            collected = next(
                (day for day in (_day(sidecar.get("fetched_at")), _day(attrs.get("fetched_at")),
                                 _day(sidecar.get("rendered_at")), _day(item.get("added_at")),
                                 _day(provenance.get("at"))) if day),
                "",
            )
        sha = str(attrs.get("sha256") or item.get("sha256") or "").lower()

        readings = self._readings(sidecar, attrs) if imagery else ()
        verify = self._verify(sidecar, attrs) if imagery else ()
        # Older captures keep the app's former Copernicus wording on disk: read as the notice,
        # dated by the imagery they show (`engine/copernicus_credit.py`).
        attribution = copernicus_credit.normalise_attribution(
            _line(sidecar.get("attribution")), *(reading.day.rstrip("~") for reading in readings)
        ) if imagery or route in (HORIZON, PLATE) else ""
        if kind == "social-post":
            # someone's post the case keeps: its author and its day are its record's own
            noun, what = "Post", POST
            author = author or _post_author(attrs)
        elif kind == "account":
            noun, what = "Account", ACCOUNT
        elif kind == "bookmark":
            noun, what = "Web page", PAGE
        elif kind == PUBLICATION:
            noun, what = _line(attrs.get("medium")) or "Book", PAGE if address else ""
            author = _line(attrs.get("author"))
        elif imagery:
            noun, what = "Imagery", IMAGERY
        elif path:
            media = str(attrs.get("kind") or item.get("kind") or "")
            if kind == "proof":
                noun = "Proof"
            elif route == HORIZON and sidecar.get("kind") != "photo":
                noun = "Terrain view"
            elif route == PLATE:
                noun = PLATE_NOUN
            elif route == READING:
                noun = f"{str(sidecar.get('surface') or 'analysis').capitalize()} snapshot"
            else:
                noun = FILE_NOUNS.get(media, "File")
            what = POST if address else FILE
        else:
            noun, what = (declared.label if declared else "Record"), (PAGE if address else "")

        origins = self._origins(entity_id, depth) if entity_id and path else ()
        derived = bool(self._parents.get(entity_id)) if entity_id and path else False
        label = _line((record or {}).get("label")) or _line(item.get("title")) or PurePosixPath(path).name
        title = label if kind == PUBLICATION else ""
        if kind == "bookmark":
            # the page's own title, read back from its copy; a bookmark someone filed by hand
            # is named after its page, one a note's links filed only after the link's words
            title = _line(attrs.get(PAGE_TITLE))
            # who put it up, as the analyst wrote it on the bookmark
            author = author or _line(attrs.get("author"))
            filed_by = ((record or {}).get("provenance") or {}).get("by")
            if (not title and filed_by != LINKS_FILED_BY and label not in (address, host(address))
                    and not _cites_site(label, address) and not _an_address(label)):
                title = label
        return Source(
            key=f"entity:{entity_id}" if entity_id else f"path:{path}",
            label=label,
            kind=what,
            noun=noun,
            address=address,
            archive=archive,
            archived=archived,
            posted=next(iter(urltitles.own_posts(attrs)), ""),
            author=author,
            published=(_day(attrs.get("posted_at")) if kind == "social-post"
                       else _day(attrs.get(PUBLISHED_AT)) if kind == "bookmark"
                       else _line(attrs.get("year"))[:20] if kind == PUBLICATION
                       else timeline.media_published(sidecar) or "" if not imagery else ""),
            collected=collected,
            arrival="made" if derived or kind == "proof" else ARRIVALS.get(route, "collected"),
            readings=readings,
            attribution=attribution,
            verify=verify,
            seen=_seen(sidecar) if route == HORIZON else "",
            at=_moment(sidecar.get("time")) if route == "inspect" and sidecar.get("op") == "frame" else "",
            sha256=sha if path and SHA256.match(sha) else "",
            path=path,
            entity_id=entity_id,
            derived=derived,
            origins=origins,
            route=route,
            type=kind,
            title=title,
            publisher=_line(attrs.get("publisher")) if kind == PUBLICATION else "",
        )

    def _readings(self, sidecar: dict[str, Any], attrs: dict[str, Any]) -> tuple[Reading, ...]:
        """The pictures of the ground an item holds: a capture's one, or a Compare or
        Detect picture's two, or every day of an evolution sheet, each with whose imagery
        it is and its day."""
        evolution = sidecar.get("evolution")
        if isinstance(evolution, dict) and isinstance(evolution.get("days"), list):
            name = self._name(evolution.get("provider"))
            held = [(one.get("day"), one.get("exact") is not False) for one in evolution["days"] if isinstance(one, dict)]
            return tuple(Reading(name, f"{day}{'' if exact else '~'}") for day, exact in held if isinstance(day, str) and day)
        pair = [(side, timeline.imagery_reading(sidecar, f"imagery_{side}")) for side in ("a", "b")]
        if any(day for _, day in pair):
            providers = sidecar.get("providers")
            named: dict[str, Any] = providers if isinstance(providers, dict) else {}
            passes = self._passes(sidecar)
            return tuple(
                Reading(self._name(named.get(side) or passes.get(side, {}).get("provider")), day or "")
                for side, day in pair
                if day
            )
        day = timeline.capture_imagery(sidecar) or ""
        provider = _line(sidecar.get("provider_label") or attrs.get("provider"))
        if not provider:
            # a Detect picture of one pass names its imagery in the run it came from
            provider = self._name(self._passes(sidecar).get("b", {}).get("provider"))
        return (Reading(provider, day),) if provider or day else ()

    def _verify(self, sidecar: dict[str, Any], attrs: dict[str, Any]) -> tuple[tuple[str, str], ...]:
        """Where a reader checks each picture of the ground an item holds without the
        app: at its point, its Wayback release or its Sentinel pass's day. Only what the
        item recorded; an evolution sheet's many days are read in the app."""
        if isinstance(sidecar.get("evolution"), dict):
            return ()
        lat = sidecar.get("lat", attrs.get("lat"))
        lon = sidecar.get("lon", attrs.get("lon"))
        pair = [(side, timeline.imagery_reading(sidecar, f"imagery_{side}")) for side in ("a", "b")]
        if any(day for _, day in pair):
            providers = sidecar.get("providers")
            named: dict[str, Any] = providers if isinstance(providers, dict) else {}
            passes = self._passes(sidecar)
            sides = [(named.get(side) or passes.get(side, {}).get("provider"), day or "") for side, day in pair if day]
        else:
            sides = [(sidecar.get("provider") or attrs.get("provider"), timeline.capture_imagery(sidecar) or "")]
        found: list[tuple[str, str]] = []
        for provider, day in sides:
            for link in verifylinks.verify_links(provider, lat, lon, sidecar.get("zoom"), day):
                if link not in found:
                    found.append(link)
        return tuple(found)

    @staticmethod
    def _passes(sidecar: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """The two passes a Detect picture was read on, as its run recorded them."""
        candidate = sidecar.get("candidate")
        found = candidate.get("sources") if isinstance(candidate, dict) else None
        held = found if isinstance(found, dict) else sidecar.get("input")
        if not isinstance(held, dict):
            return {}
        return {side: held[side] for side in ("a", "b") if isinstance(held.get(side), dict)}

    def _name(self, provider_id: Any) -> str:
        """What a basemap is called, as this app's own list of basemaps (read from
        its settings, never the network) names it; its id when it is not one."""
        text = str(provider_id or "").strip()
        if not text:
            return ""
        if self._names is None:
            self._names = {}
            try:
                from . import tiles

                for provider in tiles.all_providers():
                    self._names[provider.id] = provider.label.split(" (", 1)[0]
            except Exception:  # a name is a nicety; the day still prints
                pass
        base = text.split("~", 1)[0]
        return self._names.get(base) or KNOWN_NAMES.get(base) or text

    def _origins(self, entity_id: str, depth: int) -> tuple[Source, ...]:
        """The items one was made from, each read as a source with its own origins."""
        parents = self._parents_of(entity_id)
        if depth >= MAX_HOPS:
            return ()
        found: list[Source] = []
        for parent in parents:
            if parent in self._reading:
                continue  # a loop: the chain is already being read above
            source = self._entity(parent, depth + 1)
            if source is not None and all(one.key != source.key for one in found):
                found.append(source)
            if len(found) >= MAX_ORIGINS:
                break
        return tuple(found)

    def _parents_of(self, entity_id: str) -> list[str]:
        """The items one was made from, read off the `derived-from` closure the other
        tools trace with. One closure answers for every item in it."""
        if entity_id in self._parents:
            return self._parents[entity_id]
        try:
            graph = links.derivation_subgraph(self.case, entity_id) if self.case is not None else None
        except Exception:  # a case without a graph to walk tells nothing more
            graph = None
        if not graph:
            self._parents[entity_id] = []
            return []
        fresh = {str(row["id"]) for row in graph["entities"] if str(row["id"]) not in self._parents}
        for row in graph["entities"]:
            self._rows.setdefault(str(row["id"]), row)
        for one in fresh:
            self._parents[one] = []
        for link in graph["links"]:
            holder, target = str(link["from"]), str(link["to"])
            if holder in fresh and target not in self._parents[holder]:
                self._parents[holder].append(target)
        self._parents.setdefault(entity_id, [])
        return self._parents[entity_id]

    def _posted_by(self, entity_id: str) -> str:
        """The account a confirmed `posted` edge says put this item online."""
        links_of = getattr(self.case, "links_of", None)
        if links_of is None:
            return ""
        try:
            edges = links_of(entity_id)
        except Exception:
            return ""
        for edge in edges:
            if edge.get("type") != links.POSTED or edge.get("to") != entity_id:
                continue
            if (edge.get("provenance") or {}).get("status") == "suggested":
                continue  # a proposal nobody has looked at says nothing yet
            account = self._row(str(edge.get("from") or ""))
            if account is not None and account.get("type") == "account":
                return _line(account.get("label"))
        return ""

    def _row(self, entity_id: str) -> dict[str, Any] | None:
        if not entity_id or self.case is None:
            return None
        if entity_id not in self._rows:
            self._rows[entity_id] = self.case.get_entity(entity_id)
        return self._rows[entity_id]

    def _item(self, path: str) -> dict[str, Any]:
        """What the media index says of a case file, or nothing."""
        if path in self._items:
            return self._items[path]
        lookup = getattr(self.case, "media_items_by_paths", None)
        found: list[Any] = []
        if lookup is not None:
            try:
                found = lookup([path])
            except Exception:
                found = []
        item = found[0] if found and isinstance(found[0], dict) else {}
        self._items[path] = item
        return item


# -- the list at the end of a document --------------------------------------------


@dataclass
class Entry:
    """One numbered source, and the numbers of the items it was made from."""

    number: int
    source: Source
    origins: tuple[int, ...] = ()


class Annex:
    """The numbered sources a document cites, in the order they first appear.

    Built from every citation at once, so a written link to the address of an item
    the document shows later is still that item. An item made from others brings
    them in after itself. Past ``limit`` entries the rest are counted, not listed.
    """

    def __init__(self, cited: Iterable[Source], *, limit: int | None = None) -> None:
        self.limit = MAX_ENTRIES if limit is None else limit
        self.entries: list[Entry] = []
        self._numbers: dict[str, int] = {}
        self._left_out: set[str] = set()
        cited = list(cited)
        #: Who owns an address, and the page it is, so a written link to it is that item.
        self._owners: dict[str, Source] = {}
        self._pages: dict[str, Source] = {}
        for source in cited:
            for one in source.lineage():
                if one.address and (one.entity_id or one.path):
                    self._owners.setdefault(one.address, one)
                    page = urltitles.url_key(one.address)
                    if page:
                        self._pages.setdefault(page, one)
        for source in cited:
            self._add(source)

    def _owner(self, source: Source) -> Source:
        """The item a citation is of: itself, or for a written link the item whose page it is."""
        if source.entity_id or source.path:
            return source
        owner = self._owners.get(source.address)
        if owner is None and self._pages:
            owner = self._pages.get(urltitles.url_key(source.address))
        return owner or source

    def _key(self, source: Source) -> str:
        return self._owner(source).key

    def _add(self, cited: Source) -> int:
        # a link written before the item whose page it is lists that item, not the link
        source = self._owner(cited)
        key = source.key
        if key in self._numbers:
            return self._numbers[key]
        if key in self._left_out:
            return 0
        if len(self.entries) >= self.limit:
            self._left_out.add(key)
            return 0
        entry = Entry(len(self.entries) + 1, source)
        self._numbers[key] = entry.number
        self.entries.append(entry)
        entry.origins = tuple(number for number in (self._add(origin) for origin in source.origins) if number)
        return entry.number

    def number(self, source: Source | None) -> int:
        """The entry a citation of ``source`` links to, or 0 when it has none."""
        if source is None:
            return 0
        return self._numbers.get(self._key(source), 0)

    @property
    def left_out(self) -> int:
        """How many sources the list had no room for."""
        return len(self._left_out)


def details(source: Source) -> list[str]:
    """What an entry says after its label: `Video`, `x.com`, `by @port_watch`,
    `posted 12 March 2026`, `collected 13 March 2026`."""
    parts = [source.noun]
    if source.at:
        parts.append(f"at {source.at}")
    if source.readings or (source.kind == IMAGERY and source.attribution):
        parts.append(source.imagery())
    if source.seen:
        parts.append(source.seen)
    if source.attribution and source.kind != IMAGERY:
        parts.append(source.attribution)
    if source.host and source.host != source.label:
        parts.append(source.host)
    if source.author:
        parts.append(f"by {source.author}")
    if source.published:
        parts.append(f"posted {spoken_day(source.published)}")
    if source.collected:
        parts.append(f"{source.arrival} {spoken_day(source.collected)}")
    return [part for part in parts if part]


# -- one entry, written in a style -------------------------------------------------


@dataclass(frozen=True)
class Part:
    """A stretch of one entry as a style writes it.

    ``kind`` says how it is set: "" plain words, `title` a title in its quotes,
    `outlet` the outlet in italics, `address` an address written out and linked to
    itself, `link` words linked to ``link``, `cite` the entry ``number`` links to.
    """

    text: str
    kind: str = ""
    link: str = ""
    number: int = 0


#: What the sources list calls a site, by its host or a domain above it: outlets a
#: reader knows by name. Any other site is named by its host.
OUTLETS: dict[str, str] = {
    "aa.com.tr": "Anadolu Agency", "aawsat.com": "Asharq Al-Awsat", "acleddata.com": "ACLED",
    "al-monitor.com": "Al-Monitor", "alarabiya.net": "Al Arabiya", "aljazeera.com": "Al Jazeera",
    "aljazeera.net": "Al Jazeera", "alkhabaralyemeni.net": "Al-Khabar al-Yemeni", "amnesty.org": "Amnesty International",
    "apnews.com": "Associated Press", "arabnews.com": "Arab News", "bbc.co.uk": "BBC News", "bbc.com": "BBC News",
    "bellingcat.com": "Bellingcat", "bloomberg.com": "Bloomberg", "bsky.app": "Bluesky", "cnn.com": "CNN",
    "cyprus-mail.com": "Cyprus Mail", "defence24.pl": "Defence24", "dsca.mil": "DSCA", "dw.com": "DW",
    "economist.com": "The Economist", "facebook.com": "Facebook", "france24.com": "France 24",
    "ft.com": "Financial Times", "geoconfirmed.org": "GeoConfirmed", "i24news.tv": "i24NEWS",
    "instagram.com": "Instagram", "law.cornell.edu": "Legal Information Institute",
    "legrandcontinent.eu": "Le Grand Continent", "lemonde.fr": "Le Monde", "liveuamap.com": "Liveuamap",
    "middleeasteye.net": "Middle East Eye", "newarab.com": "The New Arab", "nytimes.com": "The New York Times",
    "reddit.com": "Reddit", "reuters.com": "Reuters", "south24.net": "South24 Center", "t.me": "Telegram",
    "theguardian.com": "The Guardian", "thenationalnews.com": "The National", "tiktok.com": "TikTok",
    "twitter.com": "X", "understandingwar.org": "Institute for the Study of War", "vk.com": "VK",
    "washingtonpost.com": "The Washington Post", "wikipedia.org": "Wikipedia", "wsj.com": "The Wall Street Journal",
    "x.com": "X", "yenisafak.com": "Yeni Şafak", "youtu.be": "YouTube", "youtube.com": "YouTube",
}
#: The sites whose addresses name the account that posted: `x.com/<handle>/status/…`.
HANDLE_SITES = ("x.com", "twitter.com", "t.me")
SHORT_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def outlet(url: str) -> str:
    """The name a reader knows a site by: `Al Jazeera` for aljazeera.com, else its host."""
    name = host(url)
    labels = name.split(".")
    for at in range(len(labels) - 1):
        known = OUTLETS.get(".".join(labels[at:]))
        if known:
            return known
    return name


def handle_of(url: str) -> str:
    """`@MMY1444` for a post at `x.com/MMY1444/status/…`: the account its address names."""
    name = host(url)
    if name.removeprefix("mobile.") not in HANDLE_SITES:
        return ""
    try:
        first = urlsplit(url).path.strip("/").split("/", 1)[0]
    except ValueError:
        return ""
    if not re.fullmatch(r"[A-Za-z0-9_]{2,40}", first) or first.lower() in ("i", "s", "share", "home", "search", "intent"):
        return ""
    return f"@{first}"


def short_day(reading: str | None) -> str:
    """`10 Sep 2026`: a day as the web writes it, `about` kept when the day is estimated."""
    text = " ".join((reading or "").split())[:40]
    about = text.endswith("~")
    text = text.rstrip("~")[:10]
    try:
        day = date.fromisoformat(text)
    except ValueError:
        return spoken_day(reading)
    said = f"{day.day} {SHORT_MONTHS[day.month - 1]} {day.year}"
    return f"about {said}" if about else said


def _squeezed(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


#: How many words a written citation of a site runs to at most: `Al Jazeera Arabic, 9 Nov`.
CITATION_WORDS = 6


def _cites_site(words: str, address: str) -> bool:
    """Whether a written link's words cite its site (`Al Jazeera, 10 Sep`, `DSCA, 2014`): a
    few words opening on the site's name, which the analyst wrote, not the page's title. A
    title says more, or holds a colon (`DSCA 14-26: UAE, excess MRAP vehicles`)."""
    if len(words.split()) > CITATION_WORDS or ":" in words:
        return False
    said = _squeezed(words)
    labels = host(address).split(".")
    names = {_squeezed(outlet(address)), _squeezed(labels[-2] if len(labels) > 1 else labels[0])}
    return any(len(name) >= 3 and said.startswith(name) for name in names)


def _an_address(words: str) -> bool:
    """Whether link words are an address written out (`x.com/user/status/1`), not a title."""
    return " " not in words.strip() and ("/" in words or words.lower().startswith(("http:", "https:", "www.")))


def _title(source: Source) -> str:
    """What an entry quotes as the title: the item's name, unless it is only the site's. A
    link the case holds nothing for takes the longest words the note linked it with that
    do not name the site (the title written in a sources list, past `Al Jazeera, 10 Sep`)."""
    if source.key.startswith("url:"):
        held = source.address or source.archive
        page = original(held) or held
        written = [words for words in (source.words or (source.label,))
                   if words and words not in (source.host, source.address) and not _cites_site(words, page)
                   and not _an_address(words)]
        return max(written, key=len) if written else ""
    label = source.label.strip()
    if not label or label in (source.host, source.address, source.archive):
        return ""
    return label


def original(url: str) -> str:
    """The page a Wayback copy keeps, read off the copy's address, or ""."""
    if not archive_day(url):
        return ""
    try:
        path = urlsplit(url).path
    except ValueError:
        return ""
    match = WAYBACK_STAMP.match(path)
    rest = url[url.find(path) + match.end():] if match else ""
    return web(rest)


def _held_copy(source: Source) -> Source:
    """A written link to an archived copy, read as that copy of its page: the page's site,
    the copy's address and day."""
    page = original(source.address)
    if not page or source.archive:
        return source
    return replace(source, address="", archive=source.address, archived=archive_day(source.address),
                   words=source.words or (source.label,), label=source.label)


def _imagery_said(source: Source) -> str:
    """Whose imagery and of which day, its credit after without the provider said twice."""
    said = source.imagery()
    lead = source.readings[0].provider if source.readings else ""
    if lead and source.attribution.startswith(f"{lead} · "):
        said = said.replace(f"{lead} · {lead} · ", f"{lead} · ", 1)
    return said


def _author(source: Source) -> str:
    """Who the entry leads with: the author the case records, else the account its address names."""
    handle = handle_of(source.address)
    if source.author and handle and handle.lower() not in source.author.lower():
        return f"{source.author} ({handle})"
    return source.author or handle


def entry(source: Source, style: str, origins: Iterable[int] = ()) -> list[Part]:
    """One source as ``style`` writes it, ending on its full stop; a part the case does not
    know is left out with its comma, never written as `n.d.`.

    `academic`: Author, "Title", medium, *Outlet*, day, address, archived day at copy,
    accessed day. `web`: Outlet, "Title" linked, short day, Archived copy. `short` is the
    form the renderers always drew (`details`) and is not written here. The items it was
    made from close it, `from [1], [2]`, each linked to its entry.
    """
    numbers = list(origins)
    parts = _web(source) if style == "web" else _academic(source)
    if numbers:
        parts.append(Part(", from " if parts else "From "))
        for position, number in enumerate(numbers):
            if position:
                parts.append(Part(", "))
            parts.append(Part(f"[{number}]", "cite", number=number))
    parts.append(Part("."))
    return parts


def _joined(groups: list[list[Part]]) -> list[Part]:
    parts: list[Part] = []
    for group in groups:
        if not group:
            continue
        if parts:
            parts.append(Part(", "))
        parts.extend(group)
    return parts


def _academic(source: Source) -> list[Part]:
    groups: list[list[Part]] = []
    page = ""
    if source.key.startswith("url:") and original(source.address):
        page = original(source.address)
        source = _held_copy(source)
    author = _author(source)
    if author:
        groups.append([Part(author)])
    title = _title(source)
    if title:
        groups.append([Part(f"\u201c{title}\u201d", "title")])
    if source.publisher:
        groups.append([Part(source.publisher)])
    if source.kind != PAGE and source.noun:
        medium = source.noun.lower() if source.noun != PLATE_NOUN else source.noun
        groups.append([Part(f"{medium} at {source.at}" if source.at else medium)])
    if source.readings or (source.kind == IMAGERY and source.attribution):
        groups.append([Part(_imagery_said(source))])
    if source.seen:
        groups.append([Part(source.seen)])
    if source.attribution and source.kind != IMAGERY:
        groups.append([Part(source.attribution)])
    if (source.address or page) and source.kind != IMAGERY:
        groups.append([Part(outlet(source.address or page), "outlet")])
    if source.published:
        groups.append([Part(spoken_day(source.published))])
    if source.address:
        groups.append([Part(source.address, "address", source.address)])
    if source.archive and source.archive != source.address:
        when = f"archived {spoken_day(source.archived)} at " if source.archived else "archived at "
        groups.append([Part(when), Part(source.archive, "address", source.archive)])
    if source.posted and source.posted not in (source.address, source.archive):
        groups.append([Part("published at "), Part(source.posted, "address", source.posted)])
    if source.collected:
        verb = "accessed" if source.kind == PAGE else source.arrival
        groups.append([Part(f"{verb} {spoken_day(source.collected)}")])
    if not groups:
        groups.append([Part(source.label or "Untitled")])
    return _joined(groups)


def _web(source: Source) -> list[Part]:
    groups: list[list[Part]] = []
    page = original(source.address) if source.key.startswith("url:") else ""
    lead = outlet(page or source.address) if source.address and source.kind != IMAGERY else ""
    author = _author(source)
    if author and lead:
        lead = f"{author} on {lead}"
    elif author:
        lead = author
    title = _title(source)
    link = source.address or source.archive
    words = source.label.strip()
    if (title or not source.key.startswith("url:") or not words or words in (source.host, source.address)
            or _an_address(words)):
        if title:
            groups.extend([[Part(lead)]] if lead else [])
            groups.append([Part(f"\u201c{title}\u201d", "title", link)])
        elif lead:
            groups.append([Part(lead, "link", link)])
        else:
            groups.append([Part(words or "Untitled", "link", link)])
    else:
        # a written link's own words, which name the site already: linked as they were written
        groups.append([Part(words, "link", link)])
    if source.kind != PAGE and source.noun and not source.address:
        groups.append([Part(source.noun.lower() if source.noun != PLATE_NOUN else source.noun)])
    if source.readings or (source.kind == IMAGERY and source.attribution):
        groups.append([Part(_imagery_said(source))])
    if source.publisher:
        groups.append([Part(source.publisher)])
    if source.published:
        groups.append([Part(short_day(source.published))])
    parts = _joined(groups)
    if source.archive and source.archive != source.address:
        parts.extend([Part(". "), Part("Archived copy", "link", source.archive)])
    return parts


def entry_text(parts: Iterable[Part]) -> str:
    """An entry's words as one line, for the fonts to cover and for tests to read."""
    return "".join(part.text for part in parts)


def reference(source: Source, style: str = "short") -> str:
    """One entry of the list of sources as a line of plain text, written in ``style`` as
    the note's list writes it, for the citation card to copy. `short`: its label and what
    `details` says, then its addresses. `academic` and `web`: as `entry` writes them, each
    linked stretch followed by its address, which plain text cannot carry. A capture's
    check pages and a file's fingerprint close it, as they print under every entry."""
    if style in ("academic", "web"):
        words: list[str] = []
        for part in entry(source, style):
            words.append(part.text)
            if part.link and part.kind in ("title", "link") and part.link != part.text:
                words.append(f" ({part.link})")
        said = ["".join(words)]
        if style == "web" and source.posted and source.posted not in (source.address, source.archive):
            said.append(f"Posted: {source.posted}")
    else:
        head = " · ".join((source.label or source.host or "Untitled", *details(source)))
        said = [f"{head}."]
        if source.address:
            said.append(source.address)
        if source.archive and source.archive != source.address:
            said.append(f"Archive: {source.archive}")
        if source.posted and source.posted not in (source.address, source.archive):
            said.append(f"Posted: {source.posted}")
    said.extend(f"{site}: {address}" for site, address in source.verify)
    if source.sha256:
        said.append(f"SHA-256 {source.sha256}")
    return " ".join(said)


# -- the web page's list: grouped, each entry a card ---------------------------------
#
# A web page cites by its words: each linked stretch opens a card with the source's
# entry, and the list at the end groups the entries by what they are, each group in the
# order a reader meets them. Paper keeps the numbered list (`entry`), since nothing on
# paper opens a card. The same words are written for osintmethat.com's older articles.

#: The groups of the list, in their order.
BOOKS = "Books and reports"
PAGES = "Articles and pages"
POSTS = "Posts and footage"
IMAGERY_GROUP = "Imagery"
MADE = "Made for this article"
FILES = "Other files"
GROUPS = (BOOKS, PAGES, POSTS, IMAGERY_GROUP, MADE, FILES)
#: The record a book or a report printed without an address is kept as.
PUBLICATION = "publication"
#: Sites a source is cited on by account and day: their pages are posts and profiles,
#: whose copies say nothing a title could (`linkarchive` reads no title there).
WALLED = ("x.com", "twitter.com", "t.me", "telegram.me", "instagram.com", "facebook.com", "fb.watch", "tiktok.com",
          "bsky.app", "threads.net", "vk.com")
#: X's ids count milliseconds from this moment (its "snowflake" ids), TikTok's seconds
#: from 1970 in their top 32 bits: a post's address says when it was posted.
X_EPOCH_MS = 1288834974657
#: Before this an id is not one that carries its moment.
FIRST_MOMENT = datetime(2010, 11, 4, tzinfo=timezone.utc)
_FILE_NAME = re.compile(r"^\S+\.[A-Za-z0-9]{2,5}$")
_GENERIC_POST = re.compile(r"^(post|video|picture|reel|tiktok video|instagram (post|reel)|facebook (post|video)|"
                           r"youtube (video|short))\b.*\b(by|on)\b", re.I)


@dataclass(frozen=True)
class PostLink:
    """What a post's or an account's address says by itself: its platform, the account
    when the address names it, whether it is a post rather than a profile, and when it
    was posted when its id carries the moment (`2026-03-09T14:22:00Z`)."""

    platform: str
    account: str = ""
    post: bool = True
    moment: str = ""


def post_link(url: str) -> PostLink | None:
    """The post or the account at ``url`` on a platform a reader knows, or None for any other page."""
    name = host(url)
    for prefix in ("mobile.", "m."):
        name = name.removeprefix(prefix)
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    segs = [seg for seg in parts.path.split("/") if seg]
    query = dict(parse_qsl(parts.query))
    platform = outlet(f"https://{name}/")
    if name in ("x.com", "twitter.com"):
        if len(segs) >= 3 and segs[1] == "status" and segs[2].isdigit() and segs[0] not in ("i",):
            return PostLink("X", f"@{segs[0]}", True, _snowflake(segs[2]))
        if "status" in segs:
            return PostLink("X")
        if len(segs) == 1 and handle_of(url):
            return PostLink("X", f"@{segs[0]}", False)
        return None
    if name in ("t.me", "telegram.me"):
        segs = segs[1:] if segs[:1] == ["s"] else segs
        if len(segs) >= 2 and segs[1].isdigit() and segs[0] != "c":
            return PostLink("Telegram", f"@{segs[0]}")
        if len(segs) >= 3 and segs[0] == "c":
            return PostLink("Telegram")
        return PostLink("Telegram", f"@{segs[0]}", False) if len(segs) == 1 else None
    if name == "tiktok.com":
        account = segs[0] if segs and segs[0].startswith("@") else ""
        if len(segs) >= 3 and segs[1] in ("video", "photo") and segs[2].isdigit():
            return PostLink("TikTok", account, True, _tiktok_moment(segs[2]))
        return PostLink("TikTok", account, False) if account and len(segs) == 1 else None
    if name == "instagram.com":
        if len(segs) >= 2 and segs[0] in ("p", "reel", "reels", "tv"):
            return PostLink("Instagram")
        if len(segs) >= 3 and segs[1] in ("p", "reel"):
            return PostLink("Instagram", f"@{segs[0]}")
        return PostLink("Instagram", f"@{segs[0]}", False) if len(segs) == 1 else None
    if name in ("facebook.com", "fb.watch"):
        if name == "fb.watch" or set(segs) & {"posts", "videos", "reel", "watch", "permalink.php", "story.php", "share"}:
            return PostLink("Facebook")
        return PostLink("Facebook", segs[0], False) if len(segs) == 1 else None
    if name == "bsky.app" and segs[:1] == ["profile"] and len(segs) >= 2:
        return PostLink("Bluesky", f"@{segs[1]}", len(segs) >= 4 and segs[2] == "post")
    if name in ("youtube.com", "youtu.be"):
        if name == "youtu.be" or (segs[:1] == ["watch"] and query.get("v")) or segs[:1] == ["shorts"]:
            return PostLink("YouTube")
        return PostLink("YouTube", segs[0], False) if segs and segs[0].startswith("@") else None
    if name == "threads.net" and segs and segs[0].startswith("@"):
        return PostLink("Threads", segs[0], len(segs) >= 3 and segs[1] == "post")
    if name == "vk.com" and segs:
        return PostLink(platform, "", segs[0].startswith(("wall", "video")))
    return None


def _snowflake(ident: str) -> str:
    """When an X post was posted, read off its id, or "" for an id older than X's ids: the ones
    counted one by one before them all fall within seconds of their epoch."""
    try:
        offset = int(ident) >> 22
        if offset < 86_400_000:
            return ""
        moment = datetime.fromtimestamp((offset + X_EPOCH_MS) / 1000, tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return ""
    return _moment_said(moment)


def _tiktok_moment(ident: str) -> str:
    try:
        moment = datetime.fromtimestamp(int(ident) >> 32, tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return ""
    return _moment_said(moment)


def _moment_said(moment: datetime) -> str:
    if moment < FIRST_MOMENT or moment > datetime.now(timezone.utc) + timedelta(days=1):
        return ""
    return moment.strftime("%Y-%m-%dT%H:%M:00Z")


def walled(url: str) -> bool:
    """Whether ``url`` is on a site cited by account and day, whose page has no title to read."""
    return _on(url, WALLED)


def is_report(url: str) -> bool:
    """Whether ``url`` is a document rather than a page: a PDF."""
    try:
        return urlsplit(url).path.lower().endswith(".pdf")
    except ValueError:
        return False


def _page_of(source: Source) -> Source:
    """A written link to an archived copy, read as that copy of its page."""
    return _held_copy(source) if source.key.startswith("url:") and original(source.address) else source


def _address(source: Source) -> str:
    return source.address or original(source.archive)


def group(source: Source) -> str:
    """Which group of the web page's list a source falls in."""
    source = _page_of(source)
    address = _address(source)
    if source.type == PUBLICATION:
        return BOOKS
    if source.kind == IMAGERY:
        return IMAGERY_GROUP
    if source.derived or source.arrival == "made":
        return MADE
    if source.kind in (POST, ACCOUNT) or (address and post_link(address)):
        return POSTS
    if address and is_report(address):
        return BOOKS
    if address:
        return PAGES
    return FILES


def _named(source: Source) -> str:
    """What an entry may quote as the item's name: the work's own title, else a name the
    analyst gave an item of the case. Never the words a note linked a page with, a file's
    name, an address, or a stock name like *Post by @h on X*."""
    if source.title:
        return source.title
    if source.key.startswith("url:") or source.type == "bookmark":
        return ""
    label = source.label.strip()
    if not label or label in (source.host, source.address, source.archive) or _an_address(label):
        return ""
    if _FILE_NAME.match(label) or _GENERIC_POST.match(label):
        return ""
    return label


def card_label(source: Source) -> str:
    """The card's small heading: `Post on X`, `Video on TikTok`, `Page`, `Imagery`, `Proof`."""
    source = _page_of(source)
    found = group(source)
    if found == BOOKS:
        return "Report" if source.type != PUBLICATION else (source.noun or "Book")
    if found == PAGES:
        return "Article" if source.published else "Page"
    if found == IMAGERY_GROUP:
        return "Imagery"
    if found in (MADE, FILES):
        return source.noun or "File"
    address = _address(source)
    link = post_link(address) if address else None
    platform = link.platform if link else (outlet(address) if address else "")
    if source.kind == ACCOUNT or (link is not None and not link.post):
        what = "Account"
    elif source.kind == POST and source.noun and source.type != "social-post":
        what = source.noun
    else:
        what = "Post"
    return f"{what} on {platform}" if platform else what


def short_name(source: Source) -> str:
    """How an entry names another one it was made from: `@almasaobl on X (video)`."""
    source = _page_of(source)
    address = _address(source)
    found = group(source)
    if found == POSTS:
        link = post_link(address) if address else None
        platform = link.platform if link else outlet(address)
        who = _author(source) or (link.account if link else "")
        noun = (source.noun or "post").lower() if source.kind == POST and source.type != "social-post" else "post"
        if source.kind == ACCOUNT or (link is not None and not link.post):
            noun = "account"
        return f"{who} on {platform} ({noun})" if who else f"{platform} {noun}"
    if found == IMAGERY_GROUP:
        provider = next((reading.provider for reading in source.readings if reading.provider), "")
        return provider or (f"“{_named(source)}”" if _named(source) else "imagery")
    named = _named(source)
    if named:
        return f"“{named}”"
    if address:
        return outlet(address)
    return (source.noun or "file").lower()


def card_entry(source: Source, origins: Iterable[tuple[int, Source]] = ()) -> list[Part]:
    """One source as the web page's list and its card write it (SOURCES 4B): who and
    where first, the work's own title linked to it, its day, its archived copy. A part
    the case does not know is left out with its comma; nothing is made up. The items it
    was made from close it, each named and linked to its own entry (`ref`)."""
    source = _page_of(source)
    address = _address(source)
    target = address or source.archive
    found = group(source)
    named = _named(source)
    groups: list[list[Part]] = []
    if found == POSTS:
        link = post_link(address) if address else None
        platform = link.platform if link else (outlet(address) if address else "")
        who = _author(source) or (link.account if link else "")
        lead = f"{who} on {platform}" if who and platform else who or platform
        if lead:
            groups.append([Part(lead)])
        account = source.kind == ACCOUNT or (link is not None and not link.post)
        word = "account" if account else (
            source.noun.lower() if source.kind == POST and source.noun and source.type != "social-post" else "post")
        groups.append([Part(named, "title", target)] if named else [Part(word, "link", target)])
        when = source.published or (link.moment if link is not None else "")
        if when and not account:
            groups.append([Part(spoken_day(when))])
    elif source.type == PUBLICATION:
        if source.author:
            groups.append([Part(source.author)])
        groups.append([Part(source.title or source.label or "Untitled", "work", target)])
        if source.publisher:
            groups.append([Part(source.publisher)])
        if source.published:
            groups.append([Part(spoken_day(source.published))])
    elif found in (PAGES, BOOKS):
        if address:
            groups.append([Part(outlet(address))])
        word = "report" if found == BOOKS else "page"
        groups.append([Part(source.title, "title", target)] if source.title else [Part(word, "link", target)])
        if source.published:
            groups.append([Part(spoken_day(source.published))])
    elif found == IMAGERY_GROUP:
        if named:
            groups.append([Part(named, "title", address)])
        said = _imagery_said(source)
        if said:
            groups.append([Part(said)])
        if address and not named:
            groups.append([Part("via "), Part(outlet(address), "link", address)])
    else:
        groups.append([Part(named, "title")] if named else [Part(source.noun or "File")])
        if named and source.noun:
            groups.append([Part(source.noun.lower() if source.noun != PLATE_NOUN else source.noun)])
        if source.at:
            groups.append([Part(f"at {source.at}")])
        if source.seen:
            groups.append([Part(source.seen)])
        made_from: list[Part] = []
        listed = list(origins)
        for position, (number, origin) in enumerate(listed):
            if position:
                made_from.append(Part(" and " if position == len(listed) - 1 else ", "))
            made_from.append(Part(short_name(origin), "ref", number=number))
        if made_from:
            groups.append([Part("made from "), *made_from])
        elif source.readings:
            groups.append([Part(_imagery_said(source))])
    if source.collected and source.type != PUBLICATION:
        # the day the analyst read the page or the file came into the case: what an OSINT reader checks against
        verb = "accessed" if source.kind == PAGE else source.arrival
        groups.append([Part(f"{verb} {spoken_day(source.collected)}")])
    parts = _joined(groups) or [Part(source.label or "Untitled")]
    parts.append(Part("."))
    if source.archive and source.archive != address:
        parts.extend([Part(" "), Part("Archived copy", "archive", source.archive)])
    return parts


# -- small readings ---------------------------------------------------------------


def web(value: Any) -> str:
    """``value`` when it is a web address a reader can open, else ""."""
    text = str(value or "").strip()
    try:
        parts = urlsplit(text)
        hostname = parts.hostname
    except ValueError:
        return ""
    return text if parts.scheme in ("http", "https") and hostname else ""


def host(url: str) -> str:
    """`example.org` for an address, as a credit line names where a picture came from."""
    try:
        name = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return name[4:] if name.startswith("www.") else name


def _on(url: str, places: tuple[str, ...]) -> bool:
    """Whether ``url`` is on one of ``places``: a host and its subdomains, or a host and a path under it."""
    name = host(url)
    try:
        path = urlsplit(url).path
    except ValueError:
        return False
    for place in places:
        site, _, under = place.partition("/")
        if (name == site or name.endswith(f".{site}")) and (not under or f"{path}/".startswith(f"/{under}/")):
            return True
    return False


def is_archive(url: str) -> bool:
    """Whether ``url`` is an archived copy (the Wayback Machine, archive.today…)."""
    return _on(url, ARCHIVE_HOSTS)


def is_own_tool(url: str) -> bool:
    """Whether ``url`` is one of the app's own tools rather than a source: a viewer a
    reader checks imagery in, or an imagery service the captures are drawn from."""
    return _on(url, OWN_TOOLS)


def archive_day(url: str) -> str:
    """The day a Wayback copy was taken, read off its address, or ""."""
    if not url or host(url) not in ("web.archive.org", "wayback.archive.org"):
        return ""
    try:
        match = WAYBACK_STAMP.match(urlsplit(url).path)
    except ValueError:
        return ""
    return _day("-".join(match.groups())) if match else ""


def spoken_day(reading: str | None) -> str:
    """A day as the Time panel reads it (`2024-03-12`, `2024-03-12~` when the
    provider only estimates it, `2024-03-12T10:22:00Z` for a radar pass) said in
    words: `about 12 March 2024`, `12 March 2024, 10:22 UTC`."""
    text = " ".join((reading or "").split())[:40]
    about = text.endswith("~")
    text = text.rstrip("~")
    if not text:
        return ""
    clock = ""
    instant = INSTANT.match(text)
    if instant:
        text, clock = instant.group(1), f", {instant.group(2)} UTC"
    try:
        text = notes_style.long_date(date.fromisoformat(text)) if len(text) == 10 else text
    except ValueError:
        pass
    return f"about {text}{clock}" if about else f"{text}{clock}"


def _post_author(attrs: dict[str, Any]) -> str:
    """`Coast Monitor (@coast_monitor)`: who wrote a kept post, as its record says."""
    name = _line(attrs.get("author"))
    handle = _line(attrs.get("handle"))
    if name and handle and name.lower() != handle.lower():
        return f"{name} (@{handle})"
    return f"@{handle}" if handle else name


def _seen(sidecar: dict[str, Any]) -> str:
    """Where a Horizon picture was drawn from: `eye at 15.36940, 44.19100, facing 245°`."""
    try:
        lat, lon = float(sidecar["lat"]), float(sidecar["lon"])
    except (KeyError, TypeError, ValueError):
        return ""
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return ""
    said = f"eye at {lat:.5f}, {lon:.5f}"
    heading = sidecar.get("heading")
    if isinstance(heading, (int, float)) and math.isfinite(heading):
        said += f", facing {round(heading) % 360}°"
    return said


def _moment(seconds: Any) -> str:
    """`1:23.5` for a frame cut 83.5 seconds into its video."""
    if not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds < 0:
        return ""
    whole = int(seconds)
    tenths = int(round((seconds - whole) * 10))
    if tenths == 10:
        whole, tenths = whole + 1, 0
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    said = f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"
    return f"{said}.{tenths}" if tenths else said


def _day(value: Any) -> str:
    """The day of a stamp (`2026-03-13T10:02:00Z` → `2026-03-13`), or ""."""
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def _line(value: Any) -> str:
    """A value on one line, bounded."""
    return " ".join(value.split())[:MAX_LABEL] if isinstance(value, str) else ""


__all__ = ["GROUPS", "Annex", "Credit", "Entry", "Part", "PostLink", "Reader", "Reading", "Source", "archive_day",
           "card_entry", "card_label", "details", "entry", "entry_text", "group", "handle_of", "host", "is_archive",
           "is_own_tool", "is_report", "outlet", "post_link", "reference", "short_day", "short_name", "spoken_day",
           "walled", "web"]
