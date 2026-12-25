"""The records two people can write in at once, put together field by field.

A sheet, a wall, a library, a search grid, the notes taken on a video and a layer drawn by hand are
lists of independent things: a row, a card, a cell, a mark, a marker. Both sides' go in, and only
one of them changed on both sides is asked about. Every other record (a proof, a collage, a map
plate, a saved comparison…) is one composition with its rendered picture, so it is taken whole.

Each reader answers None when what it is given is not what it knows; the record is then taken whole.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError

from .. import layerediting, sheets, walls
from .carrying import layer_document
from .changes import SAID_OF_MEDIA
from .threeway import Meet, Table, same, tables

#: What a record says of itself, which nobody is asked about.
_ITSELF = frozenset({"updated_at", "created_at", "app_version", "version", "enriched_at"})


def _quiet(*names: str) -> Callable[[str], bool]:
    said = _ITSELF | set(names)
    return lambda path: not said.isdisjoint(path.split("/"))


_WORK = _quiet("activeFrameId", "videoAdjust", "videoRotation", "videoFiled", "n", "title")
_WALL = _quiet(
    "cards",
    "x",
    "y",
    "w",
    "auto",
    "view",
    "day",
    "show",
    "camera",
    "folds",
    "order",
    "tint",
    "title",
    "anchor",
    "dx",
    "dy",
)
_LIBRARY = _quiet("colour", "follows", "edition", "title")
_SHEET = _quiet(
    "widths",
    "hidden",
    "sort",
    "colours",
    "frozen",
    "progress",
    "query",
    "filters",
    "legend",
    "pinned",
    "tall",
    "promoted",
    "built",
    "roles",
)
_GRID = _quiet("title")
_LAYER = _quiet("index", "hidden", "period", "refresh", "title")


def sidecar(meet: Meet, start: Any, mine: Any, theirs: Any, main: str) -> dict[str, Any]:
    """A media's sidecar. What Azimut read out of the file follows the file (``main``, the side it
    was taken from). Read out of one same file, a fact only one side has stays, and of two the one
    read since the start, or the later save's."""
    lead, other = (theirs, mine) if (main or meet.later) == "theirs" else (mine, theirs)
    out = {}
    for key in dict.fromkeys([*lead, *other]):
        begun, here, there = (one.get(key) for one in (start, mine, theirs))
        if key == "folder":
            found = meet.value(begun, here, there, key, quiet=lambda _: True)
        elif key in SAID_OF_MEDIA:
            found = meet.value(begun, here, there, key)
        elif main or same(here, there):
            found = lead.get(key)
        elif here is None or there is None:
            found = there if here is None else here
        else:
            found = meet.taken(begun, here, there)
        if found is not None and (found != "" or key in mine or key in theirs):
            out[key] = found
    return out


def put_together(type_: str, meet: Meet, start: Any, mine: Any, theirs: Any) -> dict[str, Any] | None:
    """One record of ``type_`` both sides changed, or None to take it whole."""
    if not isinstance(mine, dict) or not isinstance(theirs, dict):
        return None
    begun = start if isinstance(start, dict) else {}
    reader = {
        "inspect-session": _work,
        "wall": _wall,
        "library": _library,
        "map-layer": _layer,
        "grid": _grid,
    }.get(type_)
    asked = len(meet.clashes)
    out = reader(meet, begun, mine, theirs) if reader is not None else None
    if out is None:
        del meet.clashes[asked:]
        return None
    if isinstance(out.get("revision"), int):
        # past both, so a tab holding either copy hears that the record moved on
        out["revision"] = max(int(one.get("revision") or 0) for one in (mine, theirs)) + 1
    return out


def _work(meet: Meet, start: Any, mine: Any, theirs: Any) -> dict[str, Any] | None:
    if any(not isinstance(one.get("scenes"), list) for one in (mine, theirs)):
        return None
    out = meet.fields(start, mine, theirs, quiet=_WORK)
    scenes = []
    for scene in out.get("scenes") or []:
        leads: list[Any] = []
        taken: set[int] = set()
        for lead in scene.get("leads") or []:  # two leads numbered alike: the second takes the next number
            number = lead.get("n") if isinstance(lead, dict) else None
            if isinstance(number, int):
                if number in taken:
                    number = max(taken) + 1
                    lead = {**lead, "n": number}
                taken.add(number)
            leads.append(lead)
        scenes.append({**scene, "leads": leads} if leads else scene)
    return {**out, "scenes": scenes}


def _wall(meet: Meet, start: Any, mine: Any, theirs: Any) -> dict[str, Any] | None:
    out = meet.fields(start, mine, theirs, quiet=_WALL)
    if meet.virtual:
        return out
    try:
        walls.WallSpec.model_validate(out.get("spec"))
    except ValidationError:
        return None
    return out


def _library(meet: Meet, start: Any, mine: Any, theirs: Any) -> dict[str, Any]:
    return meet.fields(start, mine, theirs, quiet=_LIBRARY)


def _grid(meet: Meet, start: Any, mine: Any, theirs: Any) -> dict[str, Any] | None:
    # cells are numbered from the grid's own corner, so another shape is another grid
    if any(mine.get(key) != theirs.get(key) for key in ("anchor", "cell_m", "lat_step", "lon_step")):
        return None
    return meet.fields(start, mine, theirs, quiet=_GRID)


#: What a layer's record restates of its features (`layerediting.settle`).
_RESTATED = ("summary", "content_sha256", "edit_checkpoint", "document", "removed_features", "removed_batch")
_SERIALS = ("marker_serial", "line_serial", "area_serial")


def _layer(meet: Meet, start: Any, mine: Any, theirs: Any) -> dict[str, Any] | None:
    if not layer_document(mine) or not layer_document(theirs):
        return None
    sides = [
        one if layer_document(one) else {**one, "document": {"features": []}} for one in (start, mine, theirs)
    ]
    features = [found for one in sides if (found := _features(one)) is not None]
    if len(features) != 3:
        return None
    begun, here, there = ({key: value for key, value in one.items() if key not in _RESTATED} for one in sides)
    out = meet.fields(begun, here, there, quiet=_LAYER)
    was, ours, others = (list(one.values()) for one in features)
    held = meet.things(was, ours, others, "key", "features", quiet=_LAYER)
    out["document"] = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "geometry": one["place"], "properties": one["said"], "id": number}
            for number, one in enumerate(held)
        ],
    }
    for serial in _SERIALS:
        if any(serial in one for one in (mine, theirs)):
            out[serial] = max(int(one.get(serial) or 0) for one in (mine, theirs))
    if meet.virtual:
        return out
    try:
        layerediting.settle(out, layerediting.drawing(out))
    except (KeyError, TypeError, ValueError):
        return None
    return out


def _features(layer: dict[str, Any]) -> dict[str, dict[str, Any]] | None:
    """A layer's features by the key each carries."""
    out: dict[str, dict[str, Any]] = {}
    for feature in layer["document"]["features"]:
        properties = feature.get("properties") if isinstance(feature, dict) else None
        key = properties.get("key") if isinstance(properties, dict) else None
        if not isinstance(properties, dict) or not isinstance(key, str) or key in out:
            return None
        out[key] = {
            "key": key,
            "place": feature.get("geometry"),
            "said": {k: v for k, v in properties.items() if k != "index"},
        }
    return out


def icons(mine: bytes, theirs: bytes) -> bytes | None:
    """The pictograms of a layer both added some to: each is kept under the digest it goes by."""
    held: dict[str, bytes] = {}
    try:
        for data in (theirs, mine):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for entry in archive.infolist():
                    if entry.file_size <= 1024 * 1024 and len(held) < 1024:
                        held[entry.filename] = archive.read(entry)
    except (OSError, RuntimeError, NotImplementedError, zipfile.BadZipFile):
        return None
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as archive:
        for name in sorted(held):
            archive.writestr(zipfile.ZipInfo(name), held[name])
    return out.getvalue()


def sheet(meet: Meet, start: str | None, mine: str, theirs: str) -> bytes | None:
    """A sheet's table, row by row and cell by cell, or None for one that is asked about whole. It is
    read as the app reads it and written as it was: a row neither side touched keeps its bytes."""

    def read(text: str) -> Table | None:
        return Table.read(text, sheets.key_index, sheets.sniff_delimiter)

    here, there = read(mine), read(theirs)
    begun = read(start) if start is not None else Table([], {})
    if here is None or there is None or begun is None:
        return None
    if here.columns[sheets.key_index(here.columns)] != there.columns[sheets.key_index(there.columns)]:
        return None
    out = tables(meet, begun, here, there)
    if len(out.columns) > sheets.MAX_COLUMNS or len(out.rows) > sheets.MAX_ROWS:
        return None
    said = out.written((here, there) if meet.later == "mine" else (there, here))
    again = read(said)
    if again is None or (again.columns, again.rows) != (out.columns, out.rows):
        return None
    return said.encode("utf-8")


def grid_of_sheet(meet: Meet, start: Any, mine: Any, theirs: Any) -> dict[str, Any] | None:
    """What a sheet's grid remembers beside its table: a link or a word chosen by both is asked,
    how it is shown is not."""
    if not isinstance(mine, dict) or not isinstance(theirs, dict):
        return None
    return meet.fields(start if isinstance(start, dict) else {}, mine, theirs, "", quiet=_SHEET)
