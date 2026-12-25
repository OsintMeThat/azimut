"""How a question is put to the analyst, in the shapes the page draws (`Choice.said`).

A position is two points, a text its first passage that differs with a little around it, a
composition its two pictures, and the rest a short table in the words of the forms. One question is
asked per thing, however many of its fields or passages both changed, since *both* keeps the thing
twice: `Choice.more` says how many of them are not on show, and `Choice.mark` holds them all.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from .. import entities
from ..proposals import metres
from .sides import Blobs, Held
from .threeway import Clash

_POSITION = ("lat", "lon")
#: How many fields a question shows.
ROWS = 20


@dataclass
class Choice:
    id: str
    type: str
    name: str
    options: list[str]
    show: dict[str, Any]
    #: What this question's answer decides, whole: an answer kept for later stands while this is the same.
    mark: str
    #: How many other differences the same answer decides, beside what is shown.
    more: int = 0
    #: The picture of each side, for a choice shown as pictures.
    pictures: dict[str, Held] = field(default_factory=dict)

    def said(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "options": self.options,
            "show": self.show,
            "more": self.more,
            "mark": self.mark,
        }


def _marked(*said: Any) -> str:
    text = json.dumps(said, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:16]


def removed(ident: str, type_: str, name: str, by: str, left: Any) -> Choice:
    """One side deleted what the other changed. ``left`` is the thing as it stands on that one."""
    return Choice(ident, type_, name, ["mine", "theirs"], {"kind": "removed", "by": by}, _marked(by, left))


def asked(
    ident: str,
    type_: str,
    name: str,
    options: list[str],
    clashes: list[Clash],
    blobs: Blobs,
    *,
    pictures: dict[str, Held] | None = None,
    record: Held | None = None,
    versions: Iterable[Held | None] = (),
) -> Choice:
    """The question on what both changed. ``record`` is the file the clashes are of, to name what they
    are in, and ``versions`` the two files of one asked about whole."""
    show, more = _shown(clashes, type_, blobs, record)
    drawn = (pictures or {}) if show["kind"] == "picture" else {}
    mark = _marked(clashes, [held and held.sha for held in (*versions, *drawn.values())])
    return Choice(ident, type_, name, options, show, mark, more, drawn)


def _shown(clashes: list[Clash], type_: str, blobs: Blobs, record: Held | None) -> tuple[dict[str, Any], int]:
    """How a question is put, the first passage, the two pictures, the two places or a table, and how
    many differences that leaves out."""
    first = clashes[0]
    if all((clash.kind, clash.field) == ("text", first.field) for clash in clashes):
        return {
            "kind": "text",
            "before": first.before[-400:],
            "mine": first.mine,
            "theirs": first.theirs,
            "after": first.after[:400],
        }, len(clashes) - 1
    if any(clash.kind == "picture" for clash in clashes):
        return {"kind": "picture"}, len(clashes) - 1
    if (
        first.kind == "position"
        and len(clashes) == 1
        and all(
            isinstance(side.get(key), (int, float))
            for side in (first.mine, first.theirs)
            for key in _POSITION
        )
    ):
        here, there = ((float(side["lat"]), float(side["lon"])) for side in (first.mine, first.theirs))
        return {
            "kind": "position",
            "mine": {"lat": here[0], "lon": here[1]},
            "theirs": {"lat": there[0], "lon": there[1]},
            "metres": round(metres(here, there)),
        }, 0
    rows: list[tuple[str, Any, Any]] = []
    for clash in clashes:
        if clash.kind == "whole":
            ours, others = clash.mine or {}, clash.theirs or {}
            apart = [
                (key, ours.get(key, ""), others.get(key, ""))
                for key in dict.fromkeys([*ours, *others])
                if ours.get(key, "") != others.get(key, "")
            ]
            rows += apart or [("Version", "As here", "As changed there")]
        else:
            rows.append((_field(type_, clash.field, blobs, record), _short(clash.mine), _short(clash.theirs)))
    names: dict[str, int] = {}
    said = []
    for name, here_, there_ in rows[:ROWS]:
        names[name] = again = names.get(name, 0) + 1  # two rows of a table may go by one name
        said.append(
            {"field": f"{name} ({again})" if again > 1 else name, "mine": here_, "theirs": there_}
        )
    return {"kind": "values", "rows": said}, len(rows) - len(said)


def _field(type_: str, path: str, blobs: Blobs, held: Held | None) -> str:
    """A field as the page says it: its name in the form, or what it is of in a record."""
    entry = entities.entity_type(type_)
    if path == "name":
        return entry.identity_label if entry else "Name"
    if (
        entry is not None
        and (attr := next((one for one in entry.attrs if one.key == path), None)) is not None
    ):
        return attr.label
    if " · " in path or "/" not in path:
        return {"lat": "Place", "when": "Date", "states": "Says"}.get(
            path, path if " · " in path else _worded(path)
        )
    said, value = [], blobs.record(held)
    for step in path.split("/"):
        if isinstance(value, dict):
            value = value.get(step)
        elif isinstance(value, list):
            value = next(
                (one for one in value if isinstance(one, dict) and step in (one.get("id"), one.get("key"))),
                None,
            )
            name = next(
                (
                    str(value[key])
                    for key in ("label", "name", "title", "text")
                    if isinstance(value, dict) and value.get(key)
                ),
                "",
            )
            if name:
                said.append(name[:60])
    return " · ".join([*said[-1:], _worded(path.rpartition("/")[2])])


def told(held: Held | None, blobs: Blobs) -> dict[str, Any]:
    """A few words on a record that has no picture, so two versions can be told apart."""
    data = blobs.record(held)
    if not isinstance(data, dict):
        return {"Size": f"{held.size:,} bytes" if held else ""}
    state = data["state"] if isinstance(data.get("state"), dict) else data
    out: dict[str, Any] = {"Last changed": str(data.get("updated_at") or "")[:16].replace("T", " ")}
    for key in ("text", "intro", "note", "description"):
        if isinstance(state.get(key), str) and state[key].strip():
            out[_worded(key)] = state[key].strip()[:300]
    for key in (
        "extraTweets",
        "marks",
        "frames",
        "scenes",
        "clues",
        "features",
        "elements",
        "places",
        "area_dates",
    ):
        if isinstance(state.get(key), list):
            out[{"extraTweets": "Other posts", "area_dates": "Dates"}.get(key, _worded(key))] = len(
                state[key]
            )
    return out


def _worded(key: str) -> str:
    said = key.replace("_", " ").strip()
    return said[:1].upper() + said[1:]


def _short(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return (
            "" if value is None else {True: "yes", False: "no"}[value] if isinstance(value, bool) else value
        )
    if isinstance(value, dict) and set(_POSITION) <= set(value):
        return f"{value['lat']}, {value['lon']}"
    if isinstance(value, dict) and "coordinates" in value:
        value = value["coordinates"]
    if isinstance(value, dict):
        value = ", ".join(str(one) for one in value.values() if one not in (None, "", False))
    elif isinstance(value, list):
        value = ", ".join(str(one) for one in value if not isinstance(one, dict))
    return str(value)[:300]
