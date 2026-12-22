"""A Landmarks search kept in the case: the photo, its clues, the area and what was found there.

A search is case work in `.landmarks/<name>.json`, saved on the analyst's press as a Horizon view
is: the picture it reads (a media of the case, a still of a video at its time), the lens it was
read through, the clues as the photo pane made them (clicked or drawn), the camera the drawing was
laid with, the area drawn on the map, the plan laid by hand, the analyst's checks on the imagery,
whether it searched from the ground, from above (and the frame traced for that) or by a pattern of
things standing together (and that pattern), and a summary
of the answer: how many clues, the most any place matched, the first places. A search kept before
the camera, the checks, the view from above and the pattern were said reads back from the ground, with
none.

The heatmap is not kept. The map data under it is a cache of the workspace, and scoring the clues
again takes seconds once that data is loaded, so a reopened search asks for it again.

Filed as a `landmark-search` entity whose `spec` is the record: the Trash, the bundle and the
delete preview read it through `engine/artifacts.py` and `engine/uses.py` like any saved work.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from ... import __version__, layout
from ..media import write_json_atomic

if TYPE_CHECKING:
    from ...workspace import Case

TYPE = "landmark-search"
VERSION = 1
#: What a search is called when nothing names it.
FALLBACK = "Landmarks search"
PRODUCER = "landmarks"
#: The places a summary keeps, best first.
SPOTS_KEPT = 5
#: What a search keeps of a place: where, which way the camera faced, how many clues it matched and
#: how many the map holds against it.
SPOT_FIELDS = ("lat", "lon", "heading", "matched", "against", "of")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read(case: Case, name: str) -> dict[str, Any] | None:
    """A search as the case keeps it, or None."""
    from ...workspace import CaseError

    try:
        path = case.resolve_inside(layout.landmark_search_rel(name))
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (CaseError, OSError, ValueError):
        return None
    if not isinstance(saved, dict) or saved.get("azimut_landmarks") != VERSION:
        return None
    saved.setdefault("camera", None)
    saved.setdefault("checks", [])
    saved.setdefault("mode", "ground")
    saved.setdefault("above", None)
    saved.setdefault("pattern", None)
    return saved


def taken(case: Case) -> set[str]:
    """The names a new search cannot take, casefolded: those in use, and those waiting in the
    Trash, whose restore would otherwise find its name taken."""
    folder = case.subdir(layout.LANDMARKS_DIR)
    live = {path.stem.casefold() for path in folder.glob("*.json")}
    return live | case.trashed_stems(layout.LANDMARKS_DIR)


def summary_of(summary: dict[str, Any] | None) -> dict[str, Any] | None:
    """What a search keeps of its answer: the count of clues, the most matched, the first places."""
    if summary is None:
        return None
    spots = [
        {key: spot.get(key) for key in SPOT_FIELDS}
        for spot in (summary.get("spots") or [])[:SPOTS_KEPT]
        if isinstance(spot, dict)
    ]
    return {"of": summary.get("of"), "best": summary.get("best"), "spots": spots}


def save(case: Case, name: str, fields: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Keep a search under `name`, a stem `layout` already cleaned, and file it; True when new.

    `fields` holds `picture`, `lens`, `clues`, `area`, `laid`, `summary`, `camera`, `checks`, `mode`,
    `above` and `pattern` as the API checked them. A search saved again keeps the day it was made. The caller holds the case lock.
    """
    rel = layout.landmark_search_rel(name)
    case.subdir(layout.LANDMARKS_DIR)  # made hidden on Windows the first time
    path = case.resolve_inside(rel)
    before = read(case, name)
    stamp = now()
    record = {
        "azimut_landmarks": VERSION,
        "title": name,
        "created_at": (before or {}).get("created_at") or stamp,
        "updated_at": stamp,
        "app_version": __version__,
        "picture": fields.get("picture"),
        "lens": fields.get("lens"),
        "clues": list(fields.get("clues") or []),
        "area": fields.get("area"),
        "laid": fields.get("laid"),
        "summary": summary_of(fields.get("summary")),
        "camera": fields.get("camera"),
        "checks": list(fields.get("checks") or []),
        "mode": fields.get("mode") or "ground",
        "above": fields.get("above"),
        "pattern": fields.get("pattern"),
    }
    write_json_atomic(path, record)
    if case.find_entity(attr="spec", value=rel) is None:
        case.add_entity(TYPE, name, attrs={"spec": rel}, by=PRODUCER)
    return record, before is None


def row(name: str, record: dict[str, Any]) -> dict[str, Any]:
    """What the list of searches shows of one."""
    picture = record.get("picture") or {}
    summary = record.get("summary") or {}
    spots = summary.get("spots") or []
    return {
        "name": name,
        "title": record.get("title", name),
        "created_at": record.get("created_at"),
        "updated_at": record.get("updated_at"),
        "picture": picture.get("path"),
        "clues": len(record.get("clues") or []),
        "of": summary.get("of"),
        "best": summary.get("best"),
        "spot": spots[0] if spots else None,
    }


def rows(case: Case) -> list[dict[str, Any]]:
    """The case's searches, newest first."""
    folder = case.subdir(layout.LANDMARKS_DIR)
    out = []
    for path in sorted(folder.glob("*.json")):
        record = read(case, path.stem)
        if record is not None:
            out.append(row(path.stem, record))
    out.sort(key=lambda item: (item.get("created_at") or "", item["name"]), reverse=True)
    return out
