"""One state of a case held in memory, to be compared with two others.

A `Side` is read from a database and the files beside it, whether they are the live case, a save
just fetched, or an older one. An entity's files are held by what they are to it (`main`, `side`,
its picture…) rather than by their path, so a file one side renamed is still the same file:
`Side.anchors` says where each stands for the name the entity has.

`Blobs` hands out the bytes of any of these files by hash, and takes in the ones a joining writes.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass, field, fields
from pathlib import Path, PurePosixPath
from typing import Any, NamedTuple

from ... import layout
from .. import artifacts
from .changes import open_read
from .scan import DATABASE, MANIFEST, mark

#: A record is read to be compared or followed; past this a file is only moved whole.
MAX_RECORD = 64 * 1024 * 1024
RECORDS = (".json", ".md", ".csv")

#: The columns of an entity but its id, its fields (`attrs`) and what is derived from them.
ROW = ("type", "label", "prov_by", "prov_at", "prov_status", "prov_source")
LINK = (
    "from_id",
    "to_id",
    "type",
    "prov_by",
    "prov_at",
    "prov_status",
    "prov_source",
    "confidence",
    "nature",
)
IMAGE = ("media_id", "path", "thumbnail", "title", "position", "is_primary")
VIEW = ("name", "mode", "surface", "spec_json", "snapshot_count", "created_at", "updated_at")
REDIRECT = ("new_id", "old_label", "old_key", "at")

Row = dict[str, Any]


class Held(NamedTuple):
    sha: str
    size: int


class Blobs:
    """The bytes of every file a joining may need, by hash."""

    def __init__(self) -> None:
        self._at: dict[str, Path] = {}
        self.made: dict[str, bytes] = {}
        self._read: dict[str, bytes] = {}

    def at(self, sha: str, path: Path) -> None:
        self._at.setdefault(sha, path)

    def put(self, data: bytes) -> Held:
        sha = hashlib.sha256(data).hexdigest()
        if sha not in self._at:
            self.made[sha] = data
        return Held(sha, len(data))

    def path(self, sha: str) -> Path | None:
        return self._at.get(sha)

    def bytes(self, held: Held | None) -> bytes | None:
        """None for a file nobody holds any more: an older save's, not fetched."""
        if held is None:
            return None
        if held.sha in self.made:
            return self.made[held.sha]
        found = self._at.get(held.sha)
        if found is None:
            return None
        if held.size > 128 * 1024:
            return found.read_bytes()
        if held.sha not in self._read:
            self._read[held.sha] = found.read_bytes()
        return self._read[held.sha]

    def text(self, held: Held | None) -> str | None:
        data = self.bytes(held)
        try:
            return None if data is None else data.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def record(self, held: Held | None) -> Any:
        """A JSON record, or None when it is not one."""
        text = self.text(held)
        try:
            return None if text is None else json.loads(text)
        except ValueError:
            return None


def restated(data: Any, like: str) -> bytes:
    """A record written the way ``like``, the text it was read from, was."""
    if like[:2] == "{\n":
        said = json.dumps(data, indent=2, ensure_ascii=False)
    else:
        said = json.dumps(data, ensure_ascii=False)
    return (said + ("\n" if like.endswith("\n") else "")).encode("utf-8")


@dataclass
class Side:
    entities: dict[str, Row] = field(default_factory=dict)
    links: dict[str, Row] = field(default_factory=dict)
    #: (entity, image) -> row
    images: dict[tuple[str, str], Row] = field(default_factory=dict)
    #: (entity, lens) -> (x, y)
    pins: dict[tuple[str, str], tuple[float, float]] = field(default_factory=dict)
    views: dict[str, Row] = field(default_factory=dict)
    folders: list[str] = field(default_factory=list)
    settings: dict[str, str] = field(default_factory=dict)
    redirects: dict[str, Row] = field(default_factory=dict)
    manifest: dict[str, Any] = field(default_factory=dict)
    #: How far the pass that proposes relations had read (`scan.MARK`).
    mark: dict[str, Any] | None = None
    #: entity -> what the file is to it -> the file
    parts: dict[str, dict[str, Held]] = field(default_factory=dict)
    #: files nobody owns, by path under the case folder
    loose: dict[str, Held] = field(default_factory=dict)

    def copy(self) -> "Side":
        """Apart from this one: rows are replaced in it, never written in."""
        said = {
            one.name: type(value)(value)
            for one in fields(self)
            if (value := getattr(self, one.name)) is not None
        }
        return Side(**{**said, "parts": {ident: dict(parts) for ident, parts in self.parts.items()}})

    def anchors(self, ident: str) -> dict[str, str]:
        """What each file or folder an entity owns is to it -> where that stands, under the case
        folder."""
        row = self.entities[ident]
        out = {f"photo:{image}": str(one["path"]) for image, one in self.photos(ident).items() if one["path"]}
        out |= {
            f"small:{image}": str(one["thumbnail"])
            for image, one in self.photos(ident).items()
            if one["thumbnail"]
        }
        out |= owned(ident, row["type"], main_of(row))
        return {role: f"{layout.TOOL_DIR}/{rel}" for role, rel in out.items()}

    def photos(self, ident: str) -> dict[str, Row]:
        held: dict[str, dict[str, Row]] | None = self.__dict__.get("_photos")
        if held is None:
            held = self.__dict__["_photos"] = {}
            for (owner, image), row in self.images.items():
                held.setdefault(owner, {})[image] = row
        return held.get(ident, {})

    def path(self, ident: str, role: str) -> str:
        head, _, rest = role.partition("/")
        at = self.anchors(ident)[head]
        return f"{at}/{rest}" if rest else at

    def files(self) -> dict[str, Held]:
        """Every file by its path under the case folder."""
        out = dict(self.loose)
        for ident, parts in self.parts.items():
            anchors = self.anchors(ident)
            for role, held in parts.items():
                head, _, rest = role.partition("/")
                out[f"{anchors[head]}/{rest}" if rest else anchors[head]] = held
        return out


def main_of(row: Row) -> str:
    """The file an entity stands for, or "" when it is only in the graph."""
    kind = artifacts.KINDS.get(row["type"])
    main = row["attrs"].get(kind.path_attr) if kind else None
    return main if isinstance(main, str) else ""


def owned(ident: str, type_: str, main: str) -> dict[str, str]:
    """What an entity's main file and those named after it are to it -> their path under ``azimut/``."""
    kind = artifacts.KINDS.get(type_)
    if kind is None or not main:
        return {}
    out = {"main": main}
    for number, companion in enumerate(kind.companions):
        if isinstance(companion, artifacts.ById):
            if rel := companion.owner_rel({"id": ident}):
                out["own"] = rel
        elif isinstance(companion, artifacts.Sidecar):
            out["side"] = layout.sidecar_rel(main)
        elif isinstance(companion, artifacts.Named) and companion.travels:
            out[f"named{number}"] = companion.build(PurePosixPath(main).stem)
    return out


def _dicts(
    conn: sqlite3.Connection, table: str, keys: tuple[str, ...], columns: tuple[str, ...]
) -> list[tuple[Any, Row]]:
    said = ", ".join((*keys, *columns))
    cut = len(keys)
    return [
        (row[0] if cut == 1 else tuple(row[:cut]), dict(zip(columns, row[cut:], strict=True)))
        for row in conn.execute(f"SELECT {said} FROM {table} ORDER BY rowid")
    ]  # noqa: S608 - our own names


def read(database: Path, files: Mapping[str, Held], blobs: Blobs) -> Side:
    """A state of a case, from a database of this version and the files beside it."""
    side = Side()
    with closing(open_read(database)) as conn:
        for ident, row in _dicts(conn, "entities", ("id",), (*ROW, "attrs_json")):
            attrs = json.loads(row.pop("attrs_json") or "{}")
            side.entities[ident] = {**row, "attrs": attrs if isinstance(attrs, dict) else {}}
        side.links = dict(_dicts(conn, "links", ("id",), LINK))
        side.images = dict(_dicts(conn, "entity_images", ("entity_id", "image_id"), IMAGE))
        side.pins = {
            key: (row["x"], row["y"])
            for key, row in _dicts(conn, "graph_pins", ("entity_id", "lens"), ("x", "y"))
        }
        side.views = dict(_dicts(conn, "analysis_views", ("id",), VIEW))
        side.folders = [str(path) for (path,) in conn.execute("SELECT path FROM folders ORDER BY path")]
        side.settings = {
            str(key): str(value)
            for key, value in conn.execute(
                "SELECT key, value FROM meta WHERE key LIKE 'setting:%' ORDER BY key"
            )
        }
        side.redirects = dict(_dicts(conn, "entity_redirects", ("old_id",), REDIRECT))
    manifest = blobs.record(files.get(MANIFEST))
    side.manifest = manifest if isinstance(manifest, dict) else {}
    side.mark = mark(database)
    _sort_files(side, files)
    return side


def _sort_files(side: Side, files: Mapping[str, Held]) -> None:
    held: dict[str, tuple[str, str]] = {}
    for ident in side.entities:
        for role, path in side.anchors(ident).items():
            held.setdefault(path, (ident, role))
    for path, one in files.items():
        if path in (MANIFEST, DATABASE):
            continue
        found, rest = held.get(path), ""
        for parent in PurePosixPath(path).parents if found is None else ():
            if (found := held.get(parent.as_posix())) is not None:
                rest = path[len(parent.as_posix()) :]
                break
        if found is None:
            side.loose[path] = one
        else:
            side.parts.setdefault(found[0], {})[found[1] + rest] = one
