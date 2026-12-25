"""Turning a stored record into its indexed columns, and back.

An entity and a media item each reach SQLite as a JSON blob plus the handful of
denormalised columns the catalog filters and sorts on. These compute those
columns, so the write path and the migrations that backfill them cannot come to
disagree about what a column holds.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..engine import entities as entity_engine
from ..engine import links as link_engine
from ..engine import mapsites
from ..engine.textfold import fold_text
from .sql import _quoted


def _folder_of(attrs: dict[str, Any] | None) -> str | None:
    """The indexed folder value for an entity: its ``attrs.folder`` path, or None
    when unfiled — an absent or empty folder both read as unfiled."""
    folder = (attrs or {}).get("folder")
    return folder or None


def _entity_search_text(type_: str, label: str, attrs: dict[str, Any] | None) -> str:
    """What a case search matches an entity against.

    The label, the type, the folder and the notes, plus the type's own declared text
    fields (``entities.search_values``): a vehicle is looked for by its plate and a
    claim by the words it quotes, and neither was findable while the index stopped
    at the notes. Folded the way every search term is (``engine/textfold.py``).
    Recomputed on every write, and rebuilt for existing rows by a migration whenever
    what goes in changes: the declared fields at schema 9, the fold at 19.
    """
    attrs = attrs or {}
    fixed = (label, type_, attrs.get("folder"), attrs.get("notes"))
    declared = entity_engine.search_values(type_, attrs)
    return fold_text("\n".join(str(value) for value in (*fixed, *declared) if value))


def _media_search_text(item: dict[str, Any]) -> str:
    """What a Media Library search matches a file against, folded like a term."""
    source: dict[str, Any] = item["source"] if isinstance(item.get("source"), dict) else {}
    filename = str(item.get("filename") or Path(str(item.get("path") or "")).name)
    return fold_text("\n".join(
        str(value)
        for value in (
            filename,
            item.get("title"),
            item.get("notes"),
            item.get("folder"),
            source.get("title"),
            source.get("uploader"),
            source.get("webpage_url") or source.get("url"),
        )
        if value
    ))


def replace_paths(value: Any, moved: dict[str, str]) -> Any:
    """Recursively replace every string equal to a key of ``moved`` by its value, as
    a value or as a key; never edit prose.

    A key counts because a record can be keyed by a file: a post's descriptions are
    one per picture (`api/drafts._alt_texts`). A key that lands on one already there
    takes its place, since a rename only lands on a free path and whatever was kept
    under it named nothing.
    """
    if isinstance(value, str):
        return moved.get(value, value)
    if isinstance(value, list):
        return [replace_paths(item, moved) for item in value]
    if isinstance(value, dict):
        kept: dict[Any, Any] = {}
        renamed: dict[Any, Any] = {}
        for key, item in value.items():
            if isinstance(key, str) and key in moved:
                renamed[moved[key]] = replace_paths(item, moved)
            else:
                kept[key] = replace_paths(item, moved)
        return {**kept, **renamed}
    return value


def _replace_exact(value: Any, old: str, new: str) -> Any:
    """Recursively replace strings equal to ``old``; never edit prose."""
    return replace_paths(value, {old: new})

_MEDIA_CATEGORIES = (
    "image",
    "video",
    "collage",
    "satellite",
    "comparison",
    "upload",
    "download",
    "other",
)
_NOT_COMPARISON_SQL = "COALESCE(source_type, '') != 'compare'"
_SATELLITE_SQL = (
    "(COALESCE(source_type, '') = 'satellite' OR "
    "(COALESCE(source_type, '') = 'screenshot' AND imagery_mode = 'satellite'))"
)
_MEDIA_CATEGORY_SQL = {
    "image": f"(kind = 'image' AND NOT {_SATELLITE_SQL} AND {_NOT_COMPARISON_SQL})",
    "video": "kind = 'video'",
    "collage": "source_op = 'collage'",
    "satellite": _SATELLITE_SQL,
    "comparison": "source_type = 'compare'",
    # A paste and a drop are one facet: both are material the analyst brought in
    # by hand, which is the question this filter asks. They stay two source types
    # because the gesture is part of the record — a screenshot is not a file that
    # was chosen off a disk, whatever origin was stated for either.
    "upload": "source_type IN ('upload', 'clipboard')",
    "download": "source_type = 'download'",
    "other": "kind NOT IN ('image', 'video')",
}

#: Rows the app **produced** rather than ones the analyst gathered, as one predicate.
#: The set is the relation layer's (`engine/links.py` PRODUCED_HERE), which is where the
#: two sets and the reason they differ by a capture are written down.
_PRODUCED_HERE_SQL = (
    "COALESCE(source_type, '') IN ("
    + ", ".join(f"'{route}'" for route in link_engine.PRODUCED_HERE)
    + ")"
)

#: Media rows nothing leans on, as far as the graph and the entity photos say: the half
#: of `engine/uses.py` a query can ask. The other half, the records outside the graph,
#: arrives as the `temp.used_refs` table the caller fills. The rule and why each part
#: is there is written down in that module; `_graph_leans` is its reading of one link.
_UNUSED_SQL = (
    # incoming: anything of the chain, or a confirmed statement or pointer
    "NOT EXISTS (SELECT 1 FROM links l WHERE l.to_id = media_items.entity_id AND ("
    f"l.type IN ({_quoted(link_engine.CHAIN_TYPES)}) OR (l.prov_status = 'confirmed'"
    f" AND l.type <> '{link_engine.SAME_IMAGE_AS}')))"
    # outgoing: a confirmed statement; its own sources and pointers do not count
    " AND NOT EXISTS (SELECT 1 FROM links l WHERE l.from_id = media_items.entity_id"
    " AND l.prov_status = 'confirmed' AND l.type NOT IN ("
    f"{_quoted((*link_engine.CHAIN_TYPES, *link_engine.POINTER_TYPES, link_engine.SAME_IMAGE_AS))}))"
    " AND NOT EXISTS (SELECT 1 FROM entity_images i WHERE i.media_id = media_items.entity_id)"
    " AND NOT EXISTS (SELECT 1 FROM temp.used_refs u"
    " WHERE u.ref = media_items.path OR u.ref = media_items.entity_id)"
)

#: The same question asked of a timeline row ``t``: whether its owner is such a file.
_PRODUCED_HERE_ROW_SQL = (
    "EXISTS (SELECT 1 FROM media_items produced"
    f" WHERE produced.entity_id = t.owner_id AND {_PRODUCED_HERE_SQL})"
)

#: A timeline row's owner's attributes when it is a Claim, read for its ``span``
#: (`_claim_span`) and the tie it states (`_claim_states`), and nothing for every other row.
_CLAIM_ATTRS_ROW_SQL = "CASE WHEN e.type = 'claim' THEN e.attrs_json END"


def _claim_span(attrs_json: str | None) -> dict[str, Any] | None:
    """Where in a video a Claim's date holds: ``{path, moments}``, or None.

    A dated proof states it on the Claim about its video (`api/proofs.py`), and the
    file's Time panel prints the moments beside the date.
    """
    if not attrs_json or '"span"' not in attrs_json:
        return None
    try:
        span = json.loads(attrs_json).get("span")
    except (ValueError, AttributeError):
        return None
    if not isinstance(span, dict) or not isinstance(span.get("moments"), list):
        return None
    return span

def _claim_states(attrs_json: str | None) -> dict[str, Any]:
    """The tie a Claim states, in its own words and whether it is of the day it stopped
    (`engine/statements.py`), when it states one."""
    if not attrs_json or '"states": "' not in attrs_json:
        return {}
    try:
        attrs = json.loads(attrs_json)
    except ValueError:
        return {}
    if not isinstance(attrs, dict) or not attrs.get("states"):
        return {}
    return {
        "states": attrs["states"], "value": attrs.get("value"),
        # the date is the day it stopped, which a row says differently
        **({"ends": True} if attrs.get("ends") else {}),
    }

#: Whether the entity ``file`` pictures the ground from above (`FROM_ABOVE`): a
#: capture, or a file one of those routes made. The Timeline's two file lanes split on it.
_FROM_ABOVE_FILE_SQL = (
    "(file.type = 'capture' OR EXISTS (SELECT 1 FROM media_items above"
    " WHERE above.entity_id = file.id AND COALESCE(above.source_type, '') IN ("
    + ", ".join(f"'{route}'" for route in link_engine.FROM_ABOVE)
    + ")))"
)


def _has_gps(item: dict[str, Any]) -> bool:
    """Whether an indexed media item carries a usable position.

    Enrichment writes ``gps`` as ``{lat, lon}`` when a file's own metadata states
    one (engine/enrich.py). Anything else — absent, half-filled, non-numeric —
    counts as no position, so the filter can never offer a row it cannot place.
    """
    gps = item.get("gps")
    if not isinstance(gps, dict):
        return False
    try:
        float(gps["lat"]), float(gps["lon"])
    except (KeyError, TypeError, ValueError):
        return False
    return True


#: Sidecar fields the browse index deliberately does not mirror. Enrichment's
#: full metadata dumps (engine/enrich.py) are hundreds of rows per file, and this
#: index is read 200 items at a time by the grid and whole by the pickers — one
#: fat field would multiply every one of those responses by ten. They stay in the
#: sidecar, which is the file-level record, and reach the UI one file at a time
#: through ``GET .../media/item``. Parsed facts (``gps``, ``taken_at``,
#: ``dhash``) are small and stay indexed.
_UNINDEXED_MEDIA_FIELDS = ("exif", "video_metadata")


def _normalise_media_item(item: dict[str, Any]) -> tuple[dict[str, Any], tuple[Any, ...]]:
    """Return a JSON-safe browse item plus its indexed column values."""
    clean = json.loads(json.dumps(item, ensure_ascii=False))
    for field_name in _UNINDEXED_MEDIA_FIELDS:
        clean.pop(field_name, None)
    source = clean.get("source")
    if not isinstance(source, dict):
        source = {}
        clean["source"] = source
    if (
        source.get("type") == "screenshot"
        and "imagery_mode" not in source
        and isinstance(source.get("source_url"), str)
    ):
        parsed = mapsites.parse_map_url(source["source_url"])
        if parsed and parsed.get("imagery_mode"):
            source = {**source, "imagery_mode": parsed["imagery_mode"]}
            clean["source"] = source

    path = str(clean.get("path") or "")
    filename = str(clean.get("filename") or Path(path).name)
    kind = str(clean.get("kind") or "file")
    folder = str(clean.get("folder") or "") or None
    title = str(clean.get("title") or "")
    name_sort = (title or filename).casefold()
    try:
        size = max(0, int(clean.get("size") or 0))
    except (TypeError, ValueError):
        size = 0
    added_at = str(clean.get("added_at") or "")
    search_text = _media_search_text(clean)
    return clean, (
        path,
        json.dumps(clean, ensure_ascii=False),
        filename,
        kind,
        folder,
        name_sort,
        size,
        added_at,
        search_text,
        source.get("type"),
        source.get("op"),
        source.get("imagery_mode"),
        int(_has_gps(clean)),
    )
