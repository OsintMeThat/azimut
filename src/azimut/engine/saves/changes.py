"""What differs between two states of a case, as things rather than files.

"4 to save" and "2 pictures added, 1 proof and 1 note changed" are counted here. A thing is an
entity, with every file it owns (`artifacts.KINDS`): a proof whose picture and settings both changed
is one proof. A file nobody owns counts as itself, the case's Notes page as a note, and a relation is
counted apart.

A state is a database and the hashes of the files beside it, so either side may be a save.

What Azimut writes in a case by itself is nobody's work and does not count: a preview, the country of a
point, what it reads in a picture, a relation it suggests until somebody says yes or no to it. Counting
is all this is about: the next save carries it with the rest.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Mapping
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from ... import layout
from .. import artifacts, enrich, notelinks, proposals
from .scan import DATABASE, MANIFEST

ADDED, CHANGED, REMOVED = "added", "changed", "removed"
#: The columns of an entity that another one restates, or that only Azimut reads.
_DERIVED = {"search_text"}
#: What Azimut writes on an entity by itself: a preview's path, the country of a point.
MACHINE = frozenset({"thumb", "geo"})
#: What somebody says of a media in its sidecar: the rest is what the file is and what was read in it.
SAID_OF_MEDIA = ("filename", "title", "notes", "folder", "source")
#: Who suggests relations with nobody asking, as a relation's provenance names them.
_SUGGESTS = {enrich.ENRICH_KIND, proposals.BY}
#: A setting written when a case opens, not by the analyst.
_NOT_SET = f"setting:{notelinks.RESTATED}"
#: What a media can be counted as (`_KIND`).
_MEDIA = {"media", "video", "audio", "file"}
#: The Notes page of the case, which no entity owns and an analyst calls a note.
_PAGE = layout.notes_file(Path()).as_posix()
MAX_THINGS = 5000
MAX_PICTURES = 5


@dataclass(frozen=True)
class State:
    database: Path
    #: Path under the case folder -> its hash and size.
    files: Mapping[str, tuple[str, int]]


@dataclass
class Changes:
    #: (kind, id or path) -> added, changed or removed.
    things: dict[tuple[str, str], str] = field(default_factory=dict)
    links: int = 0
    #: Something of the case itself moved: its folders, its layout, its tasks, its name.
    other: bool = False
    #: Bytes of files the older state does not hold.
    size: int = 0
    #: Small previews of what is new, by path under ``azimut/``.
    pictures: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.things or self.links or self.other)

    def said(self) -> dict[str, Any]:
        """What the page shows, by kind, the kinds that count most first."""
        rows: dict[str, dict[str, Any]] = {}
        for (kind, _), how in self.things.items():
            row = rows.setdefault(kind, {"type": kind, ADDED: 0, CHANGED: 0, REMOVED: 0})
            row[how] += 1
        entries = sorted(rows.values(), key=lambda row: (-(row[ADDED] + row[CHANGED] + row[REMOVED]), row["type"]))
        return {"count": len(self.things) or int(bool(self)), "entries": entries, "links": self.links,
                "other": self.other, "bytes": self.size, "pictures": self.pictures}


def merged(parts: Iterable[Iterable[Any]]) -> Changes:
    """Several saves' `things` in the order they were made, as one change. One media is one thing by
    its id: a save made before videos were told apart says "media" where a later one says "video"."""
    out = Changes()
    kinds: dict[str, str] = {}
    for things in parts:
        for one in things:
            if not (isinstance(one, list) and len(one) == 3 and all(isinstance(word, str) for word in one)):
                continue
            kind, ident, how = one
            if how not in (ADDED, CHANGED, REMOVED):
                continue
            if kind in _MEDIA:
                was = str(kinds.get(ident, kind))
                kind = kinds[ident] = was if kind == "media" else kind
                if (was, ident) in out.things:
                    out.things[(kind, ident)] = out.things.pop((was, ident))
            key, before = (kind, ident), out.things.get((kind, ident))
            if before == ADDED and how == REMOVED:
                del out.things[key]
            elif before == ADDED or (before == CHANGED and how == ADDED):
                continue
            else:
                out.things[key] = CHANGED if before == REMOVED and how == ADDED else how
    return out


# -- reading a database --------------------------------------------------------------------------


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]  # noqa: S608 - our own names


def _rows(conn: sqlite3.Connection, table: str, columns: list[str], keys: int) -> dict[Any, tuple[Any, ...]]:
    said = ", ".join(columns)
    rows = conn.execute(f"SELECT {said} FROM {table}")  # noqa: S608 - our own names
    return {(row[0] if keys == 1 else tuple(row[:keys])): tuple(row) for row in rows}


def _same(old: tuple[Any, ...], new: tuple[Any, ...], attrs: int) -> bool:
    if old == new:
        return True
    if attrs < 0 or old[:attrs] + old[attrs + 1:] != new[:attrs] + new[attrs + 1:]:
        return False
    try:
        was, now = ({key: value for key, value in json.loads(row[attrs]).items() if key not in MACHINE}
                    for row in (old, new))
        return bool(was == now)
    except (AttributeError, TypeError, ValueError):
        return False


def suggested(by: str, status: str) -> bool:
    """A relation Azimut suggests and nobody has answered yet."""
    return status == "suggested" and by in _SUGGESTS


def said_of_media(data: Any) -> dict[str, Any]:
    """A sidecar without what Azimut writes in it by itself."""
    return {key: data[key] for key in SAID_OF_MEDIA if data.get(key)} if isinstance(data, dict) else {}


def _words(conn: sqlite3.Connection, moved: set[str]) -> dict[str, dict[str, Any]]:
    """What each of these sidecars says, by its path. The database repeats it, and a save's own files
    are in its place, not here."""
    rows = ((f"{layout.TOOL_DIR}/{layout.sidecar_rel(str(path))}", item)
            for path, item in conn.execute("SELECT path, item_json FROM media_items"))
    return {path: said_of_media(json.loads(item)) for path, item in rows if path in moved}


class Owners:
    """Which entity owns a file, by its path under the case folder."""

    def __init__(self, rows: Iterable[tuple[str, str, str]], images: Iterable[tuple[Any, ...]] = ()) -> None:
        self._by_path: dict[str, str] = {}
        for ident, type_, attrs_json in rows:
            kind = artifacts.KINDS.get(type_)
            if kind is None:
                continue
            try:
                main = json.loads(attrs_json).get(kind.path_attr)
            except (AttributeError, ValueError):
                continue
            if not isinstance(main, str) or not main:
                continue
            self._add(main, ident)
            for companion in kind.companions:
                if isinstance(companion, artifacts.ById):
                    self._add(companion.owner_rel({"id": ident}), ident)
                elif isinstance(companion, artifacts.Sidecar):
                    self._add(layout.sidecar_rel(main), ident)
                elif isinstance(companion, artifacts.Named) and companion.travels:
                    self._add(companion.build(PurePosixPath(main).stem), ident)
        for ident, *paths in images:
            for path in paths:
                self._add(path, str(ident))

    def _add(self, rel: Any, ident: str) -> None:
        if isinstance(rel, str) and rel:
            self._by_path.setdefault(f"{layout.TOOL_DIR}/{rel}", ident)

    def of(self, path: str) -> str | None:
        """The owner of a file, or of a folder it stands in."""
        found = self._by_path.get(path)
        for parent in PurePosixPath(path).parents if found is None else ():
            found = self._by_path.get(parent.as_posix())
            if found is not None:
                break
        return found


def open_read(database: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def owners(conn: sqlite3.Connection) -> Owners:
    # A picture of the Media Library shown on an entity belongs to its media, so only direct ones count.
    return Owners(conn.execute("SELECT id, type, attrs_json FROM entities"),
                  conn.execute("SELECT entity_id, path, thumbnail FROM entity_images WHERE media_id IS NULL"))


#: Rows of the case itself, by table and the number of columns of its key. What another table or a
#: file restates (`media_items`, `temporal_items`) says nothing of its own.
_CASE_ROWS = {"folders": 1, "graph_pins": 2}
#: A media counts as what it is, "media" for a picture, so that "2 pictures added" is true.
_KIND = ("SELECT e.id, CASE WHEN e.type <> 'media' OR COALESCE(m.kind, '') IN ('', 'image') THEN e.type"
         " WHEN m.kind IN ('video', 'audio') THEN m.kind ELSE 'file' END AS said"
         " FROM entities e LEFT JOIN media_items m ON m.entity_id = e.id")


def between(old: State, new: State) -> Changes:
    out = Changes()
    with closing(open_read(old.database)) as was, closing(open_read(new.database)) as now:
        shared = [name for name in _columns(was, "entities") if name in _columns(now, "entities")
                  and name not in _DERIVED]
        attrs = shared.index("attrs_json")
        type_at = shared.index("type")
        before, after = _rows(was, "entities", shared, 1), _rows(now, "entities", shared, 1)
        for ident, row in after.items():
            if ident not in before:
                out.things[(row[type_at], ident)] = ADDED
            elif not _same(before[ident], row, attrs):
                out.things[(row[type_at], ident)] = CHANGED
        for ident, row in before.items():
            if ident not in after:
                out.things[(row[type_at], ident)] = REMOVED

        columns = [name for name in _columns(was, "links") if name in _columns(now, "links")]
        tied, ties = _rows(was, "links", columns, 1), _rows(now, "links", columns, 1)
        by, status = columns.index("prov_by"), columns.index("prov_status")
        out.links = sum(tied.get(key) != ties.get(key) for key in {*tied, *ties}
                        if key in tied or not suggested(ties[key][by], ties[key][status]))

        # A photo put on an entity, or taken off, changes that entity.
        images = [name for name in _columns(was, "entity_images") if name in _columns(now, "entity_images")]
        shown, shows = _rows(was, "entity_images", images, 2), _rows(now, "entity_images", images, 2)
        for key in {*shown, *shows}:
            if shown.get(key) != shows.get(key) and key[0] in before and key[0] in after:
                out.things.setdefault((after[key[0]][type_at], key[0]), CHANGED)

        views = ["id", "name", "mode", "surface", "spec_json"]
        kept, keeps = _rows(was, "analysis_views", views, 1), _rows(now, "analysis_views", views, 1)
        for key in {*kept, *keeps}:
            if kept.get(key) != keeps.get(key):
                out.things[("analysis-view", key)] = (
                    ADDED if key not in kept else REMOVED if key not in keeps else CHANGED)

        for table, keys in _CASE_ROWS.items():
            names = [name for name in _columns(was, table) if name in _columns(now, table)]
            out.other = out.other or _rows(was, table, names, keys) != _rows(now, table, names, keys)
        settings = "SELECT key, value FROM meta WHERE key LIKE 'setting:%' AND key <> ?"
        out.other = out.other or (dict(was.execute(settings, (_NOT_SET,)).fetchall())
                                  != dict(now.execute(settings, (_NOT_SET,)).fetchall()))

        moved = {path for path, held in new.files.items() if path in old.files and old.files[path][0] != held[0]
                 and f"/{layout.META_DIR}/" in path}
        told, tells = (_words(was, moved), _words(now, moved)) if moved else ({}, {})
        quiet = {path for path, said in tells.items() if told.get(path) == said}
        _files(out, old, new, owners(was), owners(now), before, after, type_at, quiet)
        _pictures(out, now)
        said = {**dict(was.execute(_KIND).fetchall()), **dict(now.execute(_KIND).fetchall())}
        out.things = {(said[ident] if kind == "media" else kind, ident): how for (kind, ident), how in out.things.items()}
    return out


def _files(out: Changes, old: State, new: State, had: Owners, has: Owners, before: dict[Any, Any],
           after: dict[Any, Any], type_at: int, quiet: set[str]) -> None:
    held = {sha for sha, _ in old.files.values()}
    for path in {*old.files, *new.files}:
        if path == DATABASE:
            continue
        was, now = old.files.get(path), new.files.get(path)
        if was is not None and now is not None and (was[0] == now[0] or path in quiet):
            continue
        if now is not None and now[0] not in held:
            out.size += now[1]
        if path == MANIFEST:
            out.other = True
            continue
        owner = has.of(path) or had.of(path)
        row = after.get(owner) or before.get(owner) if owner else None
        if owner and row is not None:
            out.things.setdefault((row[type_at], owner), CHANGED)
        else:
            out.things[("note" if path == _PAGE else "file", path)] = ADDED if was is None else REMOVED if now is None else CHANGED


def _pictures(out: Changes, conn: sqlite3.Connection) -> None:
    fresh = [ident for (_, ident), how in out.things.items() if how == ADDED]
    if not fresh:
        return
    wanted = set(fresh)
    for ident, item_json in conn.execute("SELECT entity_id, item_json FROM media_items ORDER BY added_at DESC"):
        if ident in wanted and len(out.pictures) < MAX_PICTURES:
            try:
                thumb = json.loads(item_json).get("thumbnail")
            except (AttributeError, ValueError):
                continue
            if isinstance(thumb, str) and thumb:
                out.pictures.append(thumb)


def contents(database: Path) -> dict[str, int]:
    """How many of each thing a case holds."""
    with closing(open_read(database)) as conn:
        return {str(kind): int(count) for kind, count in
                conn.execute(f"SELECT said, COUNT(*) FROM ({_KIND}) GROUP BY said ORDER BY COUNT(*) DESC, said")}  # noqa: S608
