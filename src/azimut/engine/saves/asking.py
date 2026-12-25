"""How a question is put to the analyst, in the shapes the page draws (`Choice.said`).

A position is two points, a text its first passage that differs with a little around it, a
composition its two pictures, and the rest a short table in the words of the forms. One question is
asked per thing, however many of its fields both changed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import entities
from ..proposals import metres
from .sides import Blobs, Held
from .threeway import Clash

_POSITION = ("lat", "lon")


@dataclass
class Choice:
    id: str
    type: str
    name: str
    options: list[str]
    show: dict[str, Any]
    #: The picture of each side, for a choice shown as pictures.
    pictures: dict[str, Held] = field(default_factory=dict)

    def said(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "name": self.name,
            "options": self.options,
            "show": self.show,
        }


def shown(
    clashes: list[Clash],
    type_: str,
    blobs: Blobs,
    pictures: dict[str, Held] | None = None,
    record: Held | None = None,
) -> tuple[dict[str, Any], dict[str, Held]]:
    """How a question is put: the first passage, the two pictures, the two places, or a table."""
    by_kind = {clash.kind: clash for clash in reversed(clashes)}
    if (text := by_kind.get("text")) is not None and len(clashes) == 1:
        return {
            "kind": "text",
            "before": text.before[-400:],
            "mine": text.mine,
            "theirs": text.theirs,
            "after": text.after[:400],
        }, {}
    if "picture" in by_kind:
        return {"kind": "picture"}, pictures or {}
    if (
        (place := by_kind.get("position")) is not None
        and len(clashes) == 1
        and all(
            isinstance(side.get(key), (int, float))
            for side in (place.mine, place.theirs)
            for key in _POSITION
        )
    ):
        here, there = ((float(side["lat"]), float(side["lon"])) for side in (place.mine, place.theirs))
        return {
            "kind": "position",
            "mine": {"lat": here[0], "lon": here[1]},
            "theirs": {"lat": there[0], "lon": there[1]},
            "metres": round(metres(here, there)),
        }, {}
    rows: dict[str, dict[str, Any]] = {}
    for clash in clashes:
        if clash.kind == "whole":
            for key in dict.fromkeys([*(clash.mine or {}), *(clash.theirs or {})]):
                ours, others = (clash.mine or {}).get(key, ""), (clash.theirs or {}).get(key, "")
                if ours != others:
                    rows[key] = {"field": key, "mine": ours, "theirs": others}
            if not rows:
                rows["Version"] = {"field": "Version", "mine": "As here", "theirs": "As changed there"}
            continue
        name = _field(type_, clash.field, blobs, record)
        rows.setdefault(name, {"field": name, "mine": _short(clash.mine), "theirs": _short(clash.theirs)})
    return {"kind": "values", "rows": list(rows.values())[:20]}, {}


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
