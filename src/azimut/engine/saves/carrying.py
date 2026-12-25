"""One state of a case said in the names another one uses.

Two states can only be compared once a thing has one name in both. A proof renamed on one side is
named by its file in the records, notes and posts of the other, and a picture both imported has two
ids. `carried` gives a `Side` back with every reference following, the way the app's own rename and
merge do (`engine/renames.py`), whose pure parts are used here:

- by path: every string equal to an old path, in the graph, in the records and in the saved views;
  and a note's `/files/` address;
- by name: the posts of a video thread, a dating statement, a collage's picture, a note's `plate:`
  line, and, since a layer may have to be renamed here though the app never does, the layers a note
  and a plate name;
- by id: anywhere, for the one of two entities that are one file.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import unquote

from ... import layout
from ...store.rows import replace_paths
from .. import maplayers, renames
from .. import scenes as scene_engine
from .sides import MAX_RECORD, RECORDS, Blobs, Held, Row, Side, main_of, owned, restated

#: The records whose `title` is the name of their file (`renames.title_record`).
TITLED = frozenset(
    {
        "proof",
        "post",
        "collage",
        "compare-session",
        "horizon-view",
        "map-plate",
        "landmark-search",
        "wall",
        "inspect-session",
    }
)


@dataclass(frozen=True)
class Name:
    """What an entity is called, and the file it stands for ("" when it is only in the graph)."""

    label: str
    main: str


@dataclass
class Moves:
    #: old path -> new path, under ``azimut/``
    paths: dict[str, str] = field(default_factory=dict)
    #: type -> old name -> new name, for what is named by its file's stem
    names: dict[str, dict[str, str]] = field(default_factory=dict)
    ids: dict[str, str] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.paths or self.names or self.ids)


def moves(side: Side, names: dict[str, Name], ids: dict[str, str]) -> Moves:
    """What has to follow for the entities of ``side`` to go by ``names``."""
    out = Moves(ids=ids)
    for ident, name in names.items():
        row = side.entities.get(ident)
        was = main_of(row) if row is not None else ""
        if row is None or not was or was == name.main:
            continue
        old, new = owned(ident, row["type"], was), owned(ident, row["type"], name.main)
        out.paths |= {old[role]: new[role] for role in old if old[role] != new.get(role, old[role])}
        for role in side.parts.get(ident, {}):  # what lies in a folder that is renamed with it
            head, _, rest = role.partition("/")
            if rest and head in old and old[head] != new[head]:
                out.paths[f"{old[head]}/{rest}"] = f"{new[head]}/{rest}"
        before, after = PurePosixPath(was).stem, PurePosixPath(name.main).stem
        if before != after:
            out.names.setdefault(row["type"], {})[before] = after
    return out


def carried(side: Side, names: dict[str, Name], ids: dict[str, str], blobs: Blobs) -> Side:
    """``side`` with its entities named by ``names``, and every reference following."""
    moved = moves(side, names, ids)
    out = side.copy()
    for ident, row in side.entities.items():
        out.entities[ident] = _entity(ident, row, names.get(ident), moved)
    if not moved:
        return out
    for ident, view in side.views.items():
        said = json.loads(_ids(view["spec_json"], moved))
        follow = replace_paths(said, moved.paths)
        if follow != json.loads(view["spec_json"]):
            out.views[ident] = {**view, "spec_json": json.dumps(follow, ensure_ascii=False)}
    for key, value in side.settings.items():
        out.settings[key] = _ids(value, moved)
    for path, held in side.loose.items():
        out.loose[path] = _file(path, held, "", moved, blobs)
    for ident, parts in side.parts.items():
        row = side.entities[ident]
        for role, held in parts.items():
            title = ""
            if role == "main" and row["type"] in TITLED:
                title = moved.names.get(row["type"], {}).get(PurePosixPath(main_of(row)).stem, "")
            follow_held = _file(
                side.path(ident, role), held, row["type"] if role == "main" else "", moved, blobs, title
            )
            if role == "side" and follow_held is not None and main_of(row) in moved.paths:
                follow_held = _named(follow_held, names[ident], blobs)
            out.parts[ident][role] = follow_held
    return out


def _entity(ident: str, row: Row, name: Name | None, moved: Moves) -> Row:
    attrs = row["attrs"]
    if moved:
        attrs = replace_paths(attrs, moved.paths)
        if moved.ids:
            attrs = json.loads(_ids(json.dumps(attrs, ensure_ascii=False), moved))
        if row["type"] == "media" and (
            collage := moved.names.get("collage", {}).get(str(attrs.get("collage")))
        ):
            attrs = {**attrs, "collage": collage}
    label = row["label"]
    if row["type"] == "claim" and moved.names.get("proof"):
        # the date a proof states is called after it, until somebody rewords it
        proof = PurePosixPath(str(row["attrs"].get(scene_engine.DATED_BY) or "")).stem
        if (new := moved.names["proof"].get(proof)) and label == scene_engine.dating_label(proof):
            label = scene_engine.dating_label(new)
    if name is not None:
        label = name.label
        if name.main and main_of(row):
            attrs = {**attrs, _attr(row["type"]): name.main}
    return {**row, "label": label, "attrs": attrs}


def _attr(type_: str) -> str:
    from ..artifacts import KINDS

    return KINDS[type_].path_attr


def _ids(text: str, moved: Moves) -> str:
    for old, new in moved.ids.items():
        if old in text:
            text = text.replace(old, new)
    return text


def _named(held: Held, name: Name, blobs: Blobs) -> Held:
    """A media's sidecar says the name its file has (`media.finish_media_rename`)."""
    text = blobs.text(held)
    data = blobs.record(held)
    if text is None or not isinstance(data, dict):
        return held
    return blobs.put(restated({**data, "filename": PurePosixPath(name.main).name, "title": name.label}, text))


def _file(path: str, held: Held, type_: str, moved: Moves, blobs: Blobs, title: str = "") -> Held:
    if not path.startswith(f"{layout.TOOL_DIR}/") or not path.endswith(RECORDS) or held.size > MAX_RECORD:
        return held
    text = blobs.text(held)
    if text is None:
        return held
    said = _ids(text, moved)
    if path.endswith(".json"):
        try:
            data = json.loads(said)
        except ValueError:
            return held
        follow = _record(replace_paths(data, moved.paths), type_, moved)
        if title and isinstance(follow, dict) and "title" in follow:
            follow = {**follow, "title": title}
        if follow != data:
            said = restated(follow, text).decode("utf-8")
    elif path.endswith(".md"):
        said = _note(said, moved)
    return held if said == text else blobs.put(said.encode("utf-8"))


def _record(data: Any, type_: str, moved: Moves) -> Any:
    if type_ == "post" and (proofs := moved.names.get("proof")):
        return _keyed(
            data,
            {f"{renames.THREAD_PLACE}{old}": f"{renames.THREAD_PLACE}{new}" for old, new in proofs.items()},
        )
    if type_ == "map-plate" and (layers := moved.names.get("map-layer")):
        return _layered(data, layers)
    return data


def _keyed(data: Any, posts: dict[str, str]) -> Any:
    state = data.get("state") if isinstance(data, dict) else None
    if not isinstance(state, dict):
        return data
    state = dict(state)
    if state.get("first") in posts:
        state["first"] = posts[state["first"]]
    if isinstance(state.get("extraTweets"), list):
        state["extraTweets"] = [
            {**one, "key": posts[one["key"]]} if isinstance(one, dict) and one.get("key") in posts else one
            for one in state["extraTweets"]
        ]
    return {**data, "state": state}


def _layered(value: Any, layers: dict[str, str]) -> Any:
    """A plate's spec with a layer's name followed: on its maps, its labels and tables, and where
    a legend names a row by `layer/group`."""
    if isinstance(value, list):
        return [_layered(one, layers) for one in value]
    if not isinstance(value, dict):
        return value
    out = {}
    for key, one in value.items():
        if key == "layer" and isinstance(one, str):
            one = layers.get(one, one)
        elif key == "layers" and isinstance(one, list):
            one = [
                {**each, "name": layers.get(each["name"], each["name"])}
                if isinstance(each, dict) and isinstance(each.get("name"), str)
                else each
                for each in one
            ]
        elif key == "names" and isinstance(one, dict):
            one = {
                (
                    f"{layers[row.partition('/')[0]]}/{row.partition('/')[2]}"
                    if "/" in row and row.partition("/")[0] in layers
                    else row
                ): said
                for row, said in one.items()
            }
        else:
            one = _layered(one, layers)
        out[key] = one
    return out


def _note(text: str, moved: Moves) -> str:
    if moved.paths and "/files/" in text:

        def follow(match: re.Match[str]) -> str:
            target = moved.paths.get(unquote(match.group(2)))
            return match.group(0) if target is None else f"/files/{match.group(1)}/{renames._encoded(target)}"

        text = renames._FILE_ADDRESS.sub(follow, text)
    for old, new in moved.names.get("map-plate", {}).items():
        if old in text:
            text = renames._plate_lines_renamed(text, old, new)
    for old, new in moved.names.get("map-layer", {}).items():
        if old in text:
            text = _layer_lines(text, old, new)
    return text


def _layer_lines(text: str, old: str, new: str) -> str:
    """``text`` with the lines of its map blocks that name the layer ``old`` saying ``new``."""
    lines, fenced, inside = text.split("\n"), False, False
    for at, raw in enumerate(lines):
        if renames._FENCE.match(raw):
            fenced = not fenced
        elif fenced:
            continue
        elif renames._MAP_OPEN.match(raw):
            inside = True
        elif renames._BLOCK_CLOSE.match(raw):
            inside = False
        elif inside:
            key, colon, value = raw.strip().partition(":")
            word, rest = " ".join(key.split()).lower(), ""
            if word == "colour":
                value, equals, after = value.rpartition("=")
                rest = f" {equals}{after}"
            if colon and word in ("layer", "layers", "hide", "colour") and " ".join(value.split()) == old:
                lead = raw[: len(raw) - len(raw.lstrip())]
                lines[at] = f"{lead}{key.strip()}: {new}{rest}"
    return "\n".join(lines)


def layer_document(data: Any) -> bool:
    """Whether a layer is one the analyst draws in, whose features stand in its own record."""
    return (
        isinstance(data, dict)
        and isinstance(data.get("source"), dict)
        and data["source"].get("kind") == "editable"
        and isinstance(data.get("document"), dict)
        and isinstance(data["document"].get("features"), list)
        and "azimut_layer" in data
        and maplayers.MAX_FEATURES >= len(data["document"]["features"])
    )
