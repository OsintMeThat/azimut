"""A library exported for reading: a zip of web pages a reader opens offline, from the disk.

The analyst hands a whole library over (`engine/libraries.py`): the recipient unzips it and
double-clicks `index.html`, in any browser, with no server and nothing fetched.

```
<Library title> - <edition> - <day>.zip
  <Library title>/
    index.html                  the cover: the title, its line, its counts, the edition,
                                every shelf with its notes in reading order, the appendix,
                                and a search through every page
    README.txt                  how to open it
    notes/<page>.html           one page per note, as the HTML report lays it out
    notes/assets/<sha8>-<name>  its pictures, clips, faces and reader files, each once
    notes/assets/library.css    the library's own frame, beside the reader's
    notes/assets/library.js
    notes/assets/search.js      every page's words, read by the search when it is first used
```

**Why a folder of pages, read from the disk.** The HTML report is one file holding its
pictures as `data:` addresses: a library of them would hold a picture shared by ten notes ten
times, and every page its own copy of the faces. These are a web folder's pages
(`engine/notes_web.py`, `notes_html.Folder`) sharing one `assets/`, each file named by its
content so it is stored once, under the web folder's own policy (`notes_web.folder_csp`:
`'self'`, no inline script, nothing from any other host). Read from the disk, `'self'` admits the
pages' own files in Firefox (its default `security.fileuri.strict_origin_policy`, which a page
cannot `fetch` its neighbours under) and in Chrome: their scripts, style sheets, pictures, clips
and faces, in the page's folder and above it. Nothing is fetched by script, so the search's words
are a script of their own (`search.js`) rather than JSON a page would ask for. A browser test opens
an unzipped export from the disk in both (`tests/test_library_export.py`, `library_disk.mjs`).

**Each page** is the note laid out by the HTML report's own renderer (`notes_html.render`), in the
edition asked, its look, its chapters, its diagrams and its earlier editions as a single export
has them, with the library's bar above it: the way back to the cover, the shelf it stands on,
Previous and Next in the library's reading order (`libraries.reading_order`) and the search.
A note's mention of another note whose page is in the zip opens that page (`note_href`, the page's
name beside it); one outside it stays its words.

**Notes cited from outside the library** (`outside`): `text` leaves them their words; `annex`
exports them too, as pages listed after the shelves on the cover under Appendix, in the order
the library first cites them, read from what each page prints (`_cites`). One level only: a note
only an appendix page cites stays words, and so does one the analyst left out of the library
or took off a shelf.

**The public edition** keeps every guarantee of the single export: each page is laid out from
the public edition, a note still holding an internal passage is refused and left out (its page
says only that it is not in this export, and the cover leaves it off), and nothing in the zip
names a record: a page is named after its note's title, its words in the search are the public
page's, its pictures are encoded again without their metadata. A refused note's title still
names its page and stands on its neighbours' Previous and Next, which are written before it is
laid out. A note that cannot be laid out for any other reason is left out the same way, and
the export goes on.

**Pictures** are `screen` (at most `SCREEN_SIDE` pixels on their long side) or `full` (the
report's own, `notes_html.PICTURE_SIDE`). Faces go whole (`Folder.whole_fonts`), one file of
each for every page, rather than cut to each page's characters.

**Its weight.** The check lays every page out as the export would (`check`), its pictures at
their full size, and says what the zip would weigh with each picture choice: the screen one
from the full one, each picture past `SCREEN_SIDE` scaled down by its area. Each page keeps the
report's own budget (`notes_html.MAX_BYTES`), counted over the files it shows.

**Nothing is recorded in the case.** A note's record of editions (`api/notes.py`) is for the
documents made of that note, each checked again by its own file: a library's export of a
hundred notes would push each note's own editions out of its record, and the zip is no file
its Check could read. The zip is written to the notes' export folder streamed
(`exportdir.write_stream`), under its name only once whole.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import re
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO, Callable, Iterable, Mapping

from PIL import Image, UnidentifiedImageError

from .. import errors, layout
from . import libraries, notelinks, notelook, notes_style
from . import notes_html as html_engine
from . import notes_markdown as md
from . import notes_web as web_engine

if TYPE_CHECKING:
    from ..workspace import Case

logger = logging.getLogger(__name__)

#: The picture choices, by the long side a picture is encoded at.
SCREEN_SIDE = 1600
SIDES = {"screen": SCREEN_SIDE, "full": html_engine.PICTURE_SIDE}
#: What becomes of a note the library cites from outside it.
OUTSIDE = ("annex", "text")
#: Where the pages and their files stand in the folder.
NOTES_DIR = "notes"
ASSETS_DIR = f"{NOTES_DIR}/{html_engine.FOLDER_ASSETS}"
INDEX = "index.html"
README = "README.txt"
#: The library's own frame, beside the reader's files, and every page's words for the search.
FRAME_FILES = ("library.css", "library.js")
SEARCH = "search.js"
#: How many pages one export holds at most, the appendix included: the notes the Notebook reads.
MAX_PAGES = 2000
#: How long a page's name, the folder's and the zip's are, in characters: unzipped on Windows,
#: the zip's name, the folder's and a picture's under `notes/assets` stay well inside 260.
MAX_PAGE_NAME = 60
MAX_FOLDER_NAME = 40
MAX_ZIP_TITLE = 50
#: How many characters of one page the search reads, and of every page together: a library of
#: hundreds of pages gives each its share, never under `MIN_SEARCH_CHARS`.
MAX_SEARCH_CHARS = 100_000
MAX_SEARCH_TOTAL = 20_000_000
MIN_SEARCH_CHARS = 2_000
#: How long a note's line on the cover is.
MAX_DESCRIPTION = 200
#: How many warnings the check says of one note, and the export of the whole library.
MAX_NOTE_WARNINGS = 20
MAX_WARNINGS = 200
MAX_WARNING_CHARS = 300
#: How a picture's bytes follow its area when it is made smaller, for the check's estimate of the
#: screen size from the full one.
SCREEN_WEIGHT = 0.75
#: A picture smaller than this on its long side is a mark or an icon, not counted as a picture.
MIN_PICTURE_SIDE = 160
#: Files already packed, which the zip stores as they are.
PACKED = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp", ".woff", ".woff2", ".mp4", ".m4v", ".webm"})
PICTURE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".gif", ".webp"})
#: What one entry of a zip adds beside its bytes: its local header, its central record and its
#: name twice. A data descriptor is not written by a seekable stream.
ENTRY_OVERHEAD = 30 + 46
#: The page's words left of a note whose page could not be made.
NOT_EXPORTED = "This note is not in this export."
WINDOWS_RESERVED = frozenset(["con", "prn", "aux", "nul"] + [f"com{n}" for n in range(1, 10)]
                             + [f"lpt{n}" for n in range(1, 10)])
_ASSETS = Path(__file__).resolve().parent / "notes_html_assets"


class LibraryExportError(Exception):
    """The library cannot be exported as asked, said for the analyst."""


class Stopped(Exception):
    """The analyst stopped the export."""


@dataclass(frozen=True)
class Options:
    """What the analyst chose: the edition, the notes cited from outside, the pictures."""

    edition: str = md.INTERNAL
    outside: str = "text"
    pictures: str = "screen"
    round_pov: bool = False
    #: Each Mermaid fence's SVG as the browser drew it, by `notes_markdown.diagram_key`.
    diagrams: Mapping[str, str] = field(default_factory=dict)

    @property
    def public(self) -> bool:
        return self.edition == md.PUBLIC


@dataclass
class Entry:
    """One page of the export: its note, the shelf it stands on ("" in the appendix), its address."""

    note_id: str
    title: str
    shelf: str
    href: str
    appendix: bool = False
    #: Filled as it is laid out: the note's line on the cover, and whether its page was made.
    description: str = ""
    made: bool = False


@dataclass
class Plan:
    """What an export holds, read from the case alone: nothing is laid out yet."""

    title: str
    description: str
    shelves: list[dict[str, Any]]
    entries: list[Entry]
    #: Each shelf's names from the outermost in, by its id: where a page stands.
    paths: dict[str, list[str]]

    @property
    def pages(self) -> int:
        return sum(1 for entry in self.entries if not entry.appendix)

    @property
    def appendix(self) -> int:
        return sum(1 for entry in self.entries if entry.appendix)


@dataclass
class Report:
    """What laying the pages out found, the check's answer and the export's."""

    internal: int = 0
    pov: int = 0
    #: What the clips the pages play would add, as the check weighs them without copying one.
    clip_bytes: int = 0
    #: Per note: its id, title, whether it is in the appendix, and its warnings as the check says them.
    notes: list[dict[str, Any]] = field(default_factory=list)
    #: The fences drawn as their source because no SVG came with them, by key, in page order.
    diagrams: dict[str, str] = field(default_factory=dict)
    #: What the export says to the analyst, one line each.
    said: list[str] = field(default_factory=list)


# -- what the library holds -----------------------------------------------------------------------


def folder_notes(case: "Case") -> dict[str, list[str]]:
    """Each folder's notes, in the order the Notebook lists them (by title), for a shelf that
    follows one (`libraries.reading_order`): the notes filed in that folder itself."""
    found: dict[str, list[tuple[Any, str]]] = {}
    cursor: str | None = None
    read = 0
    while read < MAX_PAGES:
        page = case.page_entities(types=["note"], limit=500, cursor=cursor)
        for entity in page.get("items", []):
            read += 1
            folder = str((entity.get("attrs") or {}).get("folder") or "").strip("/")
            if folder:
                label = str(entity.get("label") or "Note")
                found.setdefault(folder, []).append((libraries.title_key(label), str(entity["id"])))
        cursor = page.get("next_cursor")
        if not cursor:
            break
    return {folder: [note_id for _, note_id in sorted(items)] for folder, items in found.items()}


def plan(case: "Case", record: Mapping[str, Any], title: str, options: Options) -> Plan:
    """The pages an export of a library writes, in reading order, the appendix after them when
    ``options.outside`` is `annex`, each named. Reads the notes' text for what they cite."""
    order = [(note_id, shelf) for note_id, shelf in libraries.reading_order(case, dict(record), folder_notes(case))
             if note_id == libraries.CASE_NOTES or (case.get_entity(note_id) or {}).get("type") == "note"]
    if len(order) > MAX_PAGES:
        raise LibraryExportError(f"A library exports {MAX_PAGES} notes at most; this one holds {len(order)}.")
    shelved = {note_id for note_id, _ in order}
    cited: list[str] = []
    if options.outside == "annex":
        # a note the analyst left out of the library, or took off a shelf, stays words
        kept_out = {str(item) for item in record.get("left_out") or []}
        for held, _ in libraries.walk(record.get("shelves")):
            kept_out.update(str(item) for item in held.get("hidden") or [])
        resolve = md.case_resolver(case)
        seen = set(shelved) | kept_out
        for note_id, _ in order:
            for named in _cites(case, note_id, resolve, options.public):
                if named not in seen:
                    seen.add(named)
                    if (case.get_entity(named) or {}).get("type") == "note":
                        cited.append(named)
        cited = cited[:max(0, MAX_PAGES - len(order))]
    names: set[str] = set()
    entries: list[Entry] = []
    for note_id, shelf in [*order, *((note_id, "") for note_id in cited)]:
        # the case notes have no entity: their page is titled as the Notebook titles them
        label = "Case notes" if note_id == libraries.CASE_NOTES else str((case.get_entity(note_id) or {}).get("label") or "Note")
        entries.append(Entry(note_id, label, shelf, f"{NOTES_DIR}/{page_name(label, names)}",
                             appendix=note_id not in shelved))
    return Plan(title=title, description=str(record.get("description") or ""),
                shelves=list(record.get("shelves") or []), entries=entries, paths=_paths(record.get("shelves")))


def _cites(case: "Case", note_id: str, resolve: md.Resolve, public: bool) -> list[str]:
    """The records a note's page mentions, read as the page is printed (`notes_html.render`): the
    sections its look writes itself emptied, its chapters in place and, in the public edition, its
    internal passages out. What the page prints is what it links from."""
    found = md.read_note(case, note_id)
    if found is None:
        return []
    title, text = found
    look = notelook.stored(case, note_id) or notelook.DEFAULT
    text = md.sections_cut(text, look, look.profile())
    printed = md.printed_source(md.expand(title, text, resolve=resolve, note_id=note_id, public=public))
    return notelinks.mentions(printed)


def _paths(shelves: Any) -> dict[str, list[str]]:
    paths: dict[str, list[str]] = {}

    def walk(items: Any, above: list[str]) -> None:
        for shelf in items if isinstance(items, list) else []:
            if isinstance(shelf, dict):
                here = [*above, " ".join(str(shelf.get("name") or "").split()) or "Shelf"]
                paths[str(shelf.get("id") or "")] = here
                walk(shelf.get("shelves"), here)

    walk(shelves, [])
    return paths


def page_name(title: str, taken: set[str]) -> str:
    """A page's file name from its note's title: plain lower-case letters, digits and hyphens,
    safe on every system and never a record's id, numbered past one already taken."""
    stem = ascii_slug(title, MAX_PAGE_NAME) or "note"
    if stem in WINDOWS_RESERVED:
        stem = f"note-{stem}"
    name, number = stem, 1
    while name in taken:
        number += 1
        name = f"{stem}-{number}"
    taken.add(name)
    return f"{name}.html"


def ascii_slug(words: str, limit: int) -> str:
    folded = unicodedata.normalize("NFKD", words).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:limit].strip("-")


def folder_name(title: str) -> str:
    """The folder the zip holds, named after the library as the analyst wrote it."""
    return layout.slugify(title, libraries.FALLBACK, limit=MAX_FOLDER_NAME)


def zip_name(title: str, edition: str, day: datetime) -> str:
    """`<library> - <edition> - <day>.zip`, the edition named only when there was one to choose."""
    tail = f" - {edition} - {day.date().isoformat()}.zip" if edition else f" - {day.date().isoformat()}.zip"
    room = max(1, min(MAX_ZIP_TITLE, layout.MAX_MEDIA_NAME - len(tail) - len(" (999)")))
    return f"{layout.slugify(title, libraries.FALLBACK, limit=room)}{tail}"


# -- where the files go -----------------------------------------------------------------------------


class _Out:
    """Where the export's files go: into the zip, or, for the check, into a count of what the zip
    would weigh. Each file is written as it comes and let go."""

    def __init__(self, root: str, archive: zipfile.ZipFile | None, when: tuple[int, int, int, int, int, int]) -> None:
        self.root = root
        self.archive = archive
        self.when = when
        self.bytes = 0
        self.files = 0

    def add(self, name: str, data: bytes) -> None:
        packed = Path(name).suffix.lower() not in PACKED
        full = f"{self.root}/{name}"
        self.files += 1
        if self.archive is not None:
            info = zipfile.ZipInfo(full, date_time=self.when)
            info.compress_type = zipfile.ZIP_DEFLATED if packed else zipfile.ZIP_STORED
            info.external_attr = 0o644 << 16
            self.archive.writestr(info, data, compresslevel=6 if packed else None)
            return
        size = len(zlib.compress(data, 6)) - 6 if packed else len(data)
        self.bytes += size + ENTRY_OVERHEAD + 2 * len(full.encode("utf-8"))


class _Store:
    """The files every page shares, each written once under the name the first page gave it."""

    def __init__(self, out: _Out) -> None:
        self.out = out
        self._named: dict[str, str] = {}
        self._taken: set[str] = set()
        #: The pictures written: how many, their bytes, and what they would weigh at `SCREEN_SIDE`.
        self.pictures = 0
        self.picture_bytes = 0
        self.screen_bytes = 0

    def put(self, data: bytes, name: str, suffix: str) -> str:
        """The address of ``data`` from a page, `assets/<sha8>-<name><suffix>`, written the first time."""
        digest = hashlib.sha256(data).hexdigest()
        known = self._named.get(digest)
        if known is not None:
            return known
        stem = ascii_slug(name, 40) or "file"
        path = f"{html_engine.FOLDER_ASSETS}/{digest[:8]}-{stem}{suffix}"
        if path in self._taken:
            path = f"{html_engine.FOLDER_ASSETS}/{digest[:16]}-{stem}{suffix}"
        self._taken.add(path)
        self._named[digest] = path
        self.out.add(f"{NOTES_DIR}/{path}", data)
        self._weigh(data, suffix.lower())
        return path

    def _weigh(self, data: bytes, suffix: str) -> None:
        if suffix not in PICTURE_SUFFIXES:
            return
        self.picture_bytes += len(data)
        try:
            with Image.open(BytesIO(data)) as image:
                side = max(image.size)
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
            side = 0
        self.pictures += side >= MIN_PICTURE_SIDE
        # a JPEG's bytes grow slower than its area: three quarters of a power is the rule of thumb
        area = min(1.0, SCREEN_SIDE / side) ** 2 if side else 1.0
        self.screen_bytes += round(len(data) * area ** SCREEN_WEIGHT)


@dataclass
class _PageFolder(html_engine.Folder):
    """One page's folder: its files go to the store every page shares, and its weight is the
    files it shows, each once, so each page keeps the report's own budget."""

    store: "_Store | None" = None
    shown: dict[str, int] = field(default_factory=dict)

    @property
    def weight(self) -> int:
        return sum(self.shown.values())

    def put(self, data: bytes, name: str, suffix: str) -> str:
        assert self.store is not None
        path = self.store.put(data, name, suffix)
        self.shown[path] = len(data)
        return path


# -- laying the pages out ---------------------------------------------------------------------------


Progress = Callable[[dict[str, Any]], None]
Stopping = Callable[[], bool]
Earlier = Callable[[str], Iterable[dict[str, Any]]]


def check(case: "Case", made: Plan, options: Options, *, earlier: Earlier,
          progress: Progress | None = None, stopping: Stopping | None = None) -> dict[str, Any]:
    """Lay every page out as the export would, at the pictures' full size, and say what the zip
    holds and weighs, with each picture choice, what each note's page warns about, and the
    diagrams the browser has to draw. Writes nothing."""
    out = _Out(folder_name(made.title), None, _now_tuple(datetime.now()))
    store = _Store(out)
    full = Options(edition=options.edition, outside=options.outside, pictures="full", round_pov=options.round_pov)
    report = _lay_out(case, made, full, store, earlier=earlier, check=True, progress=progress, stopping=stopping,
                      stage="Checking the pages")
    _finish(made, options, store, report, day=datetime.now().astimezone())
    other = store.picture_bytes - store.screen_bytes
    zipped = out.bytes + report.clip_bytes
    warned = [note for note in report.notes if note["warnings"]]
    diagrams = list(report.diagrams.items())
    return {
        "edition": options.edition,
        "outside": options.outside,
        "pages": made.pages,
        "appendix": made.appendix,
        # notes whose page could not be made: each says why among the warnings
        "left_out": sum(1 for entry in made.entries if not entry.made),
        "pictures": {"count": store.pictures, "screen": store.screen_bytes, "full": store.picture_bytes},
        "clip_bytes": report.clip_bytes,
        "internal": report.internal,
        "pov": report.pov,
        "zip_bytes": {"screen": max(0, zipped - other), "full": zipped},
        "warnings": {"total": sum(note["count"] for note in warned), "notes": warned},
        "diagrams": [{"key": key, "source": source} for key, source in diagrams],
    }


def export(case: "Case", made: Plan, options: Options, stream: BinaryIO, *, earlier: Earlier,
           progress: Progress | None = None, stopping: Stopping | None = None,
           now: datetime | None = None) -> tuple[str, Report]:
    """Write the library into ``stream`` as a zip, page by page, and answer the name the file
    takes and what laying it out found. `Stopped` when ``stopping`` says so between two pages;
    `LibraryExportError` when no page could be made."""
    when = now or datetime.now().astimezone()
    with zipfile.ZipFile(stream, "w", allowZip64=True) as archive:
        out = _Out(folder_name(made.title), archive, _now_tuple(when))
        store = _Store(out)
        report = _lay_out(case, made, options, store, earlier=earlier, check=False, progress=progress,
                          stopping=stopping, stage="Writing the pages")
        if stopping is not None and stopping():
            raise Stopped()
        if not any(entry.made for entry in made.entries):
            raise LibraryExportError("; ".join(report.said[:5]) or "This library holds no note to export.")
        _finish(made, options, store, report, day=when)
    edition = options.edition if report.internal else ""
    return zip_name(made.title, edition, when), report


def _now_tuple(when: datetime) -> tuple[int, int, int, int, int, int]:
    return (max(1980, when.year), when.month, when.day, when.hour, when.minute, when.second)


def _lay_out(case: "Case", made: Plan, options: Options, store: _Store, *, earlier: Earlier, check: bool,
             progress: Progress | None, stopping: Stopping | None, stage: str) -> Report:
    """Each page in turn, its files written as it is laid out: the pages, then the words the search reads."""
    report = Report()
    resolve = md.case_resolver(case)
    # a mention of a note whose page is in the zip opens it; the pages stand side by side
    pages = {entry.note_id: entry.href.rsplit("/", 1)[-1] for entry in made.entries}
    index: list[dict[str, str]] = []
    diagrams = dict(options.diagrams)
    total = len(made.entries)
    share = max(MIN_SEARCH_CHARS, min(MAX_SEARCH_CHARS, MAX_SEARCH_TOTAL // max(1, total)))
    for number, entry in enumerate(made.entries):
        if stopping is not None and stopping():
            raise Stopped()
        if progress is not None:
            progress({"done": number, "total": total, "stage": stage})
        bar = _bar(made, number)
        found = md.read_note(case, entry.note_id)
        rendered: html_engine.RenderedHtml | None = None
        failed = "the note is no longer in the case"
        if found is not None:
            title, text = found
            try:
                # its look and its author's picture too: one note that cannot be laid out costs only its page
                look = notelook.stored(case, entry.note_id)
                folder = _PageFolder(csp=web_engine.folder_csp(), head=_page_head, bar=bar,
                                     side=SIDES.get(options.pictures, SCREEN_SIDE), whole_fonts=True, store=store,
                                     author_face=_face(case, look, store))
                rendered = html_engine.render(
                    case, title=title, text=text, look=look, note_id=entry.note_id,
                    resolve=resolve, public=options.public, diagrams=diagrams,
                    round_pov=options.round_pov, earlier=earlier(entry.note_id), check=check, folder=folder,
                    note_href=pages.get,
                )
            except html_engine.NotesHtmlError as exc:
                failed = str(exc)
            except Exception as exc:  # one note that cannot be laid out never costs the others theirs
                logger.warning("library export: note %s could not be laid out", entry.note_id, exc_info=True)
                failed = f"the page could not be made: {errors.explain(exc)}"
        if rendered is None:
            report.said.append(f"{entry.title}: {failed}")
            report.notes.append(_noted(entry, [{"text": failed[:MAX_WARNING_CHARS], "line": None, "kind": md.OTHER}]))
            store.out.add(entry.href, _left_out_page(made, bar))
            continue
        entry.made = True
        entry.description = _cut(rendered.description, MAX_DESCRIPTION)
        report.internal += rendered.internal
        report.pov += len(rendered.pov)
        if check:
            # the clips the page would play, weighed and not copied: its weight past its own files
            report.clip_bytes += max(0, rendered.weight - len(rendered.html) - folder.weight)
        for key, source in rendered.diagrams:
            report.diagrams.setdefault(key, source)
        report.said.extend(f"{entry.title}: {warning}" for warning in rendered.warnings)
        report.notes.append(_noted(entry, _warnings(rendered, options.public)))
        store.out.add(entry.href, rendered.html)
        index.append({"h": entry.href, "t": entry.title, "w": _where(made, entry),
                      "x": _cut(_words(rendered.html.decode("utf-8"), bar), share)})
    if progress is not None:
        progress({"done": total, "total": total, "stage": "Writing the cover"})
    store.out.add(f"{ASSETS_DIR}/{SEARCH}", _search_script(index))
    for name in FRAME_FILES:
        store.out.add(f"{ASSETS_DIR}/{name}", (_ASSETS / name).read_bytes())
    return report


def _face(case: "Case", look: notelook.NoteLook | None, store: _Store) -> str:
    """A guest author's picture by their name, a file the pages share (`notes_html.author_face`); ""
    for none."""
    if look is None or not look.author_image:
        return ""
    made = html_engine.author_face(case, look.author_image)
    if made is None:
        return ""
    name, data = made
    return store.put(data, "author", Path(name).suffix)


def _noted(entry: Entry, warnings: list[dict[str, Any]]) -> dict[str, Any]:
    return {"note": entry.note_id, "title": entry.title, "appendix": entry.appendix, "count": len(warnings),
            "warnings": warnings[:MAX_NOTE_WARNINGS], "more": max(0, len(warnings) - MAX_NOTE_WARNINGS)}


def _warnings(rendered: html_engine.RenderedHtml, public: bool) -> list[dict[str, Any]]:
    """A page's warnings as the single note's check says them, and the internal passages the
    public edition leaves out."""
    said: list[dict[str, Any]] = [
        {"text": text[:MAX_WARNING_CHARS], "line": line, "kind": kind}
        for text, line, kind in zip(rendered.warnings, rendered.warning_lines, rendered.warning_kinds)
    ]
    if public and rendered.internal:
        count = rendered.internal
        said.append({"text": f"{count} internal passage{'s' if count > 1 else ''} left out.", "line": None,
                     "kind": md.LEFT_OUT})
    return said


def _finish(made: Plan, options: Options, store: _Store, report: Report, *, day: datetime) -> None:
    """The cover and the how-to, once every page is laid out: a library none of whose pages held
    an internal passage has one edition, shareable as it stands, which says public."""
    edition = options.edition if report.internal else md.PUBLIC
    store.out.add(INDEX, cover(made, edition=edition, day=day.date(), pictures=store.pictures).encode("utf-8"))
    store.out.add(README, readme(made.title, edition=edition, day=day.date()).encode("utf-8"))


# -- the frame -----------------------------------------------------------------------------------------


def _page_head(_: str) -> str:
    return (f'<link rel="stylesheet" href="{html_engine.FOLDER_ASSETS}/library.css">\n'
            f'<script src="{html_engine.FOLDER_ASSETS}/library.js" defer></script>\n')


def _where(made: Plan, entry: Entry) -> str:
    return "Appendix" if entry.appendix else " › ".join(made.paths.get(entry.shelf, []))


def _bar(made: Plan, number: int) -> str:
    """The library's bar over a page: the way back to the cover, where the page stands, its
    neighbours in reading order and the search. Links only: it reads without script."""
    entry = made.entries[number]
    total = len(made.entries)

    def step(at: int, kind: str, words: str) -> str:
        if 0 <= at < total:
            near = made.entries[at]
            return (f'<a class="azlib-{kind}" rel="{kind}" href="{_attr(near.href.rsplit("/", 1)[-1])}" '
                    f'title="{_attr(near.title)}">{words}</a>')
        return f'<span class="azlib-{kind}" aria-disabled="true">{words}</span>'

    where = _where(made, entry)
    return (f'<nav class="azlib-bar" aria-label="Library" data-root="../">\n'
            f'<a class="azlib-home" href="../{INDEX}">{_text(made.title)}</a>\n'
            f'<span class="azlib-where" dir="auto">{_text(where)}</span>\n'
            f'<span class="azlib-steps">{step(number - 1, "prev", "Previous")}'
            f'<span class="azlib-at">{number + 1} of {total}</span>{step(number + 1, "next", "Next")}</span>\n'
            f"{_search_box()}</nav>\n")


def _search_box() -> str:
    return ('<div class="azlib-find"><input class="azlib-search" type="search" placeholder="Search the library" '
            'aria-label="Search the library" autocomplete="off" spellcheck="false">'
            '<div class="azlib-results" role="listbox" aria-label="Pages found" hidden></div></div>\n')


def _left_out_page(made: Plan, bar: str) -> bytes:
    """What stands at the address of a note whose page could not be made: nothing of the note."""
    return (_document(made.title, f'{bar}<main class="azlib-gone"><p>{_text(NOT_EXPORTED)}</p>'
                      f'<p><a href="../{INDEX}">Back to the library</a></p></main>\n',
                      assets=f"{html_engine.FOLDER_ASSETS}/")).encode("utf-8")


def _document(title: str, body: str, *, assets: str) -> str:
    return ('<!doctype html>\n<html lang="en" dir="auto">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<meta name="referrer" content="no-referrer">\n'
            f'<meta http-equiv="Content-Security-Policy" content="{web_engine.folder_csp()}">\n'
            '<meta name="generator" content="Azimut">\n'
            f"<title>{_text(title)}</title>\n"
            f'<link rel="stylesheet" href="{assets}library.css">\n'
            f'<script src="{assets}library.js" defer></script>\n'
            f'</head>\n<body class="azlib">\n{body}</body>\n</html>\n')


def cover(made: Plan, *, edition: str, day: date, pictures: int = 0) -> str:
    """The library's cover: its title, its line, its counts and edition, every shelf holding a
    page with its notes in reading order, numbered, inner shelves inside, then the appendix."""
    written = [entry for entry in made.entries if entry.made]
    position = {id(entry): number for number, entry in enumerate(made.entries, 1)}
    by_shelf: dict[str, list[Entry]] = {}
    for entry in written:
        if not entry.appendix:
            by_shelf.setdefault(entry.shelf, []).append(entry)

    def notes(entries: list[Entry]) -> str:
        items = []
        for entry in entries:
            line = f'<p dir="auto">{_text(entry.description)}</p>' if entry.description else ""
            items.append(f'<li value="{position[id(entry)]}"><a href="{_attr(entry.href)}" dir="auto">'
                         f"{_text(entry.title)}</a>{line}</li>")
        return f'<ol class="azlib-notes">{"".join(items)}</ol>\n' if items else ""

    def holds(shelf: dict[str, Any]) -> bool:
        return bool(by_shelf.get(str(shelf.get("id") or ""))) or any(
            holds(inner) for inner in shelf.get("shelves") or [] if isinstance(inner, dict))

    def shelves(items: Any, depth: int) -> str:
        out = []
        for shelf in items if isinstance(items, list) else []:
            if not isinstance(shelf, dict) or not holds(shelf):
                continue
            colour = str(shelf.get("colour") or "")
            paint = f' style="--azlib-colour:{colour}"' if re.fullmatch(r"#[0-9a-fA-F]{6}", colour) else ""
            name = " ".join(str(shelf.get("name") or "").split()) or "Shelf"
            level = min(6, depth + 2)
            out.append(f'<section class="azlib-shelf"{paint}>\n<h{level} dir="auto">{_text(name)}</h{level}>\n'
                       f'{notes(by_shelf.get(str(shelf.get("id") or ""), []))}'
                       f'{shelves(shelf.get("shelves"), depth + 1)}</section>\n')
        return "".join(out)

    appendix = [entry for entry in written if entry.appendix]
    shelved = sum(1 for entry in written if not entry.appendix)
    facts = [f"{shelved} note{'' if shelved == 1 else 's'}"]
    if appendix:
        facts.append(f"{len(appendix)} in the appendix")
    if pictures:
        facts.append(f"{pictures} picture{'' if pictures == 1 else 's'}")
    said = (f'<p class="azlib-about" dir="auto">{_text(" ".join(made.description.split()))}</p>\n'
            if made.description.strip() else "")
    marking = "Internal edition" if edition == md.INTERNAL else "Public edition"
    head = (f'<header class="azlib-cover">\n<p class="azlib-kicker">Library</p>\n'
            f'<h1 dir="auto">{_text(made.title)}</h1>\n{said}'
            f'<p class="azlib-facts">{" · ".join(facts)}</p>\n'
            f'<p class="azlib-edition" data-edition="{edition}">{marking} · '
            f'<time datetime="{day.isoformat()}">{_text(notes_style.long_date(day))}</time></p>\n'
            f'<div class="azlib-cover-find" data-root="">{_search_box()}</div>\n</header>\n')
    tail = ""
    if appendix:
        tail = (f'<section class="azlib-shelf azlib-appendix">\n<h2>Appendix</h2>\n'
                f'<p class="azlib-why">Notes the library cites.</p>\n{notes(appendix)}</section>\n')
    body = f'{head}<main class="azlib-shelves">\n{shelves(made.shelves, 0)}{tail}</main>\n'
    return _document(made.title, body, assets=f"{ASSETS_DIR}/")


def readme(title: str, *, edition: str, day: date) -> str:
    """How to open the export, said once, at its top."""
    lines = [
        title,
        "",
        "Unzip the whole folder first, then open index.html in a web browser.",
        "Every page opens offline, from this folder: nothing is fetched from the internet.",
        "Keep the folder whole: the pages read their pictures from notes/assets.",
        "",
        f"{'Internal' if edition == md.INTERNAL else 'Public'} edition, made with Azimut on "
        f"{notes_style.long_date(day)}.",
    ]
    if edition == md.INTERNAL:
        lines.append("It holds the passages marked internal. Share it only with those who may read them.")
    return "\r\n".join(lines) + "\r\n"


# -- the search -------------------------------------------------------------------------------------


_HIDDEN = re.compile(r"<(svg|script|style|template|noscript)\b.*?</\1>", re.S | re.I)
#: A tag that ends a run of words, and any other, which sits inside one.
_BLOCK = re.compile(r"</?(?:p|div|li|ul|ol|dl|dt|dd|h[1-6]|br|hr|tr|td|th|table|section|article|figure|figcaption|"
                    r"blockquote|header|footer|aside|nav|main|details|summary|pre)\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]*>")


def _words(page: str, bar: str) -> str:
    """The words a page shows, for the search: its markup, its pictures and the bar left out."""
    body = page.split("<body", 1)[-1].replace(bar, " ", 1)
    text = html.unescape(_TAG.sub("", _BLOCK.sub(" ", _HIDDEN.sub(" ", body))))
    return " ".join(text.split())


def _search_script(index: list[dict[str, str]]) -> bytes:
    """Every page's words as a script the search loads, since a page read from the disk cannot
    fetch a file: an address, a title, where it stands and its words for each."""
    written = json.dumps(index, ensure_ascii=False, separators=(",", ":"))
    written = written.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return f"window.azLibrarySearch={written};\n".encode("utf-8")


# -- small readings ---------------------------------------------------------------------------------


def _cut(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _text(value: str) -> str:
    return html.escape(value, quote=False)


def _attr(value: str) -> str:
    return html.escape(value, quote=True)
