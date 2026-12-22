"""A library: the analyst's own arrangement of a case's notes, made to be read.

The Notebook's folders say where a note was written; a library says in which order it is
read. It is shelves, each holding notes in an order, and shelves inside shelves. A shelf
either lists its notes by hand or follows a folder of the case, so a note written there
later lands on it with no one filing it. A note may stand on several shelves and in
several libraries: a library only points at notes, it never moves or changes one.

A case keeps as many libraries as the analyst makes (one for the whole case, one for the
team, one for a lawyer…), each case work in `.libraries/<stem>.json`, filed as a
`library` entity whose `spec` is that file, so the Trash, a bundle and the delete preview
answer for it as for any saved work (`engine/artifacts.py`, `engine/uses.py`). The stem
is drawn once at random and never follows the title, so renaming a library rewrites its
record and its label and moves nothing.

**Its revision** counts its saves. A save that names the revision it read is refused once
another save came in between, so a program putting back what it changed overwrites nothing
the analyst did since; the Notebook's own saves name none.

**What a library remembers.** Its title and a line on who it is for, the edition it is
read and exported in (`internal` or `public`), its shelves, and the notes left out of it
on purpose (`left_out`). A note written after the library was made, on none of its
shelves and not left out, is *to file*: the Notebook offers it to be shelved or left
out, so a library never goes stale without saying so. "Folders", the arrangement the
case's own folders make, is drawn by the Notebook and never kept.

A record names notes by id. One that names a note since deleted keeps the id, which
shows nothing and comes back with the note if the Trash gives it back.
"""

from __future__ import annotations

import json
import re
import secrets
import unicodedata
from collections.abc import Iterable, Iterator
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from .. import __version__, layout
from ..store.folders import in_subtree, moved
from .media import write_json_atomic

if TYPE_CHECKING:
    from ..workspace import Case

TYPE = "library"
VERSION = 1
PRODUCER = "notebook"
#: What a library is called when nothing names it.
FALLBACK = "Library"
EDITIONS = ("internal", "public")
#: How many shelves a library holds at most, counted at every depth, and how deep they nest.
MAX_SHELVES = 300
MAX_DEPTH = 4
#: How many note ids a library names at most, every shelf's notes, hidden notes and left-out
#: notes together: a case of 317 notes shelved twice over fits with room to spare.
MAX_NOTE_REFS = 10_000
MAX_TITLE = 120
MAX_DESCRIPTION = 500
MAX_FOLDER = 500
#: A shelf's colour when none is given: the app's amber.
DEFAULT_COLOUR = "#e8a33d"


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_stem() -> str:
    """A file name no library holds, drawn once and kept through every rename."""
    return f"library-{secrets.token_hex(5)}"


def read(case: "Case", rel: str) -> dict[str, Any] | None:
    """A library as the case keeps it, or None when the file is missing or not one."""
    from ..workspace import CaseError

    try:
        saved = json.loads(case.resolve_inside(rel).read_text(encoding="utf-8"))
    except (CaseError, OSError, ValueError):
        return None
    if not isinstance(saved, dict) or saved.get("azimut_library") != VERSION:
        return None
    saved.setdefault("description", "")
    saved.setdefault("edition", "internal")
    saved.setdefault("left_out", [])
    saved.setdefault("shelves", [])
    saved.setdefault("revision", 0)
    return saved


def save(case: "Case", rel: str | None, fields: dict[str, Any]) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Keep a library and file it: a new one when `rel` is None, else the one at `rel`.

    `fields` holds `title`, `description`, `edition`, `left_out` and `shelves` as the API
    checked them. A library saved again keeps the day it was made, which is what decides
    the notes it has to file. Returns its spec path, its record and its entity. The caller
    holds the case lock.
    """
    case.subdir(layout.LIBRARIES_DIR)  # made hidden on Windows the first time
    if rel is None:
        rel = layout.library_rel(new_stem())
        while case.resolve_inside(rel).exists():
            rel = layout.library_rel(new_stem())
    before = read(case, rel)
    stamp = now()
    title = " ".join(str(fields.get("title") or "").split()) or FALLBACK
    record = {
        "azimut_library": VERSION,
        "title": title,
        "description": str(fields.get("description") or ""),
        "edition": fields.get("edition") if fields.get("edition") in EDITIONS else "internal",
        "created_at": (before or {}).get("created_at") or stamp,
        "updated_at": stamp,
        # each save one more: a program that read revision 4 writes over revision 4 only
        "revision": int((before or {}).get("revision") or 0) + 1,
        "app_version": __version__,
        "left_out": list(fields.get("left_out") or []),
        "shelves": list(fields.get("shelves") or []),
    }
    write_json_atomic(case.resolve_inside(rel), record)
    entity = case.find_entity(attr="spec", value=rel)
    if entity is None:
        entity = case.add_entity(TYPE, title, attrs={"spec": rel}, by=PRODUCER)
    elif entity.get("label") != title:
        entity = case.update_entity(str(entity["id"]), {"label": title})
    return rel, record, entity


def entities(case: "Case") -> Iterator[dict[str, Any]]:
    """Every library entity of the case, bounded as any listing is."""
    cursor: str | None = None
    while True:
        page = case.page_entities(types=[TYPE], limit=500, cursor=cursor)
        yield from page["items"]
        cursor = page.get("next_cursor")
        if not cursor:
            return


def spec_of(entity: dict[str, Any] | None) -> str | None:
    """The record a library entity is filed under, or None for anything else."""
    if not entity or entity.get("type") != TYPE:
        return None
    spec = (entity.get("attrs") or {}).get("spec")
    return spec if isinstance(spec, str) and spec else None


def follow_folder(case: "Case", source: str, target: str | None, inside: Iterable[dict[str, Any]] = ()) -> None:
    """Keep the shelves that follow `source`, or a folder inside it, true to it: renamed to
    `target`, they follow it there; dropped (None), they follow nothing and keep its notes by
    hand, in the order they stood, read off `inside`, what the folder held before.

    Each library changed is saved whole, one revision more, so a program that read it before
    the folder moved is refused. The caller holds the case lock.
    """
    held: dict[str, list[tuple[Any, str]]] = {}
    for entity in inside:
        if entity.get("type") == "note":
            folder = str((entity.get("attrs") or {}).get("folder") or "")
            held.setdefault(folder, []).append((title_key(str(entity.get("label") or "Note")), str(entity["id"])))
    for entity in list(entities(case)):
        rel = spec_of(entity)
        record = read(case, rel) if rel else None
        if rel is None or record is None:
            continue
        changed = False
        for shelf, _ in walk(record.get("shelves")):
            follows = shelf.get("follows")
            if not isinstance(follows, str) or not in_subtree(follows, source):
                continue
            changed = True
            if target is not None:
                shelf["follows"] = moved(follows, source, target)
                continue
            hidden = {item for item in shelf.get("hidden") or [] if isinstance(item, str)}
            own = [item for item in shelf.get("notes") or [] if item not in hidden]
            filed = [note_id for _, note_id in sorted(held.get(follows, [])) if note_id not in hidden]
            shelf["notes"] = list(dict.fromkeys([*own, *filed]))
            shelf["hidden"], shelf["follows"] = [], None
        if changed:
            save(case, rel, {**record, "title": entity.get("label") or record.get("title")})


def view(entity: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    """What the Notebook reads of one library: its record under its entity's id."""
    return {
        "id": entity["id"],
        # the label is the title, also where Files or Details rename the library
        "title": entity.get("label") or record.get("title") or FALLBACK,
        "description": record.get("description", ""),
        "edition": record.get("edition", "internal"),
        "created_at": record.get("created_at"),
        "updated_at": record.get("updated_at"),
        "revision": record.get("revision", 0),
        "left_out": record.get("left_out", []),
        "shelves": record.get("shelves", []),
    }


def listing(case: "Case") -> list[dict[str, Any]]:
    """Every library of the case as the Notebook reads it, the most recently saved first."""
    found = []
    for entity in entities(case):
        rel = spec_of(entity)
        record = read(case, rel) if rel else None
        if record is not None:
            found.append(view(entity, record))
    return sorted(found, key=lambda item: str(item.get("updated_at") or ""), reverse=True)


def walk(shelves: Any, depth: int = 0) -> Iterator[tuple[dict[str, Any], int]]:
    """Every shelf of a record, each before the shelves inside it, with its depth."""
    for shelf in shelves if isinstance(shelves, list) else []:
        if isinstance(shelf, dict):
            yield shelf, depth
            yield from walk(shelf.get("shelves"), depth + 1)


def shelved(record: dict[str, Any]) -> Iterator[str]:
    """The notes a library names on its shelves by hand, each once, in reading order.

    A shelf following a folder names none of the folder's notes: they are on it because of
    where they were written, and that is not a use of them (`engine/uses.py`).
    """
    seen: set[str] = set()
    for shelf, _ in walk(record.get("shelves")):
        for note_id in shelf.get("notes") or []:
            if isinstance(note_id, str) and note_id not in seen:
                seen.add(note_id)
                yield note_id


_DIGITS = re.compile(r"([0-9]+)")
_MARKS = re.compile(r"[^\w\s]|_")
#: The case notes, the case's own page: on a shelf like any note, though no entity files them.
CASE_NOTES = "case"


def title_key(title: str) -> tuple[tuple[int, int, str] | tuple[int, str], ...]:
    """How the Notebook orders the notes of a folder (`lib/notes/libraries.js`, `titleKey`):
    accents, case and punctuation left out, a run of digits 0-9 read as its number, so "10. Fishing"
    comes after "9. Wines" and "« Le port »" stands with the P. Two titles alike go by id.

    A number is kept as its digits, without leading zeros and after its length, so a long one
    orders as exactly here as in the browser, where a JavaScript number would round it."""
    folded = "".join(ch for ch in unicodedata.normalize("NFKD", str(title)) if not unicodedata.combining(ch)).lower()
    folded = " ".join(_MARKS.sub("", folded).split())
    key: list[tuple[int, int, str] | tuple[int, str]] = []
    for part in _DIGITS.split(folded):
        if not part:
            continue
        if _DIGITS.fullmatch(part):
            number = part.lstrip("0") or "0"
            key.append((0, len(number), number))
        else:
            key.append((1, part))
    return tuple(key)


def reading_order(case: "Case", record: dict[str, Any], folders: dict[str, list[str]]) -> list[tuple[str, str]]:
    """Each note a library holds once, as `(note_id, shelf_id)`, in the order it is read.

    `folders` gives each folder's notes in the order the Notebook lists them (by title); a
    shelf reads its own notes first, then the notes of the folder it follows that it does
    not already hold, less those hidden from it, then its inner shelves. The Notebook draws
    the same order (`frontend/src/lib/notes/libraries.js`).
    """
    order: list[tuple[str, str]] = []
    seen: set[str] = set()
    for shelf, _ in walk(record.get("shelves")):
        hidden = {item for item in shelf.get("hidden") or [] if isinstance(item, str)}
        own = [item for item in shelf.get("notes") or [] if isinstance(item, str) and item not in hidden]
        follows = shelf.get("follows")
        if isinstance(follows, str) and follows:
            own += [item for item in folders.get(follows, []) if item not in hidden and item not in own]
        for note_id in own:
            if note_id not in seen and (note_id == CASE_NOTES or case.get_entity(note_id) is not None):
                seen.add(note_id)
                order.append((note_id, str(shelf.get("id") or "")))
    return order
