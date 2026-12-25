"""When things happened: the timeline page, its map, and the Claims behind it.

A Claim is the entity that states a time, so creating one is an entity write plus
its connectors. The projection those rows are read from is derived and rebuildable
(`store/temporal.py`); Claims and media sidecars stay authoritative.
"""

from __future__ import annotations

import json
import math
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, StrictInt

from ...engine import entities as entity_engine
from ...engine import links as link_engine
from ...engine import statements as statement_engine
from ...engine import timeline as timeline_engine
from ...repository import EntityStatus
from ...workspace import Case, CaseError
from .common import (
    _check_attrs,
    _timeline_bound,
    check_proposal,
    delete_entity_deep,
    get_case,
)

router = APIRouter(prefix="/api/cases", tags=["cases"])


class NewSubjectIn(BaseModel):
    """A subject the entry line names for the first time, created with the Claim."""

    slot: Literal["about", "joins", "at", "cites"]
    type: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=300)

class TemporalClaimIn(BaseModel):
    #: The sentence. Left out for a Claim that ties two things, it is written from what the
    #: Claim states, and then follows a name corrected later (`statements.sentence`).
    statement: str = Field(default="", max_length=300)
    #: The tie this Claim dates between its subject and its other end, which is what
    #: lets a day be read from it: `part-of`, `led-by`, `based-at`… `GET
    #: /statement-types` lists them with what each one joins (`engine/statements.py`).
    states: str | None = Field(default=None, max_length=40)
    #: What the tie is in its own words: the new name of a Claim that states `named`,
    #: `home`, `work` or `site` for `based-at`, and anything else for a tie whose
    #: `/statement-types` row has `words` ("accountant", "60 %").
    value: str | None = None
    #: `when` is the day the tie stopped, and nobody says when it began.
    ends: bool | None = None
    when: str | None = None
    #: The IANA zone `when` was stated in: a day then spans that zone's day.
    when_zone: str | None = Field(default=None, max_length=64)
    time_role: Literal["occurred", "observed", "valid"] | None = None
    confidence: Literal["certain", "probable", "possible", "refuted"] | None = None
    method: str | None = None
    verbatim: str | None = None
    count: StrictInt | None = None
    condition: Literal["intact", "damaged", "destroyed", "abandoned"] | None = None
    about: list[str] = Field(default_factory=list, max_length=200)
    #: The other end of what the Claim states: a unit, a person, a model, an account. A
    #: place is under `at`. One, or none when the answer is that there is none.
    joins: list[str] = Field(default_factory=list, max_length=20)
    at: list[str] = Field(default_factory=list, max_length=50)
    cites: list[str] = Field(default_factory=list, max_length=200)
    #: Subjects named for the first time on this line. They are created in the same
    #: transaction as the Claim, so abandoning or failing the line leaves nothing.
    create: list[NewSubjectIn] = Field(default_factory=list, max_length=10)
    #: `suggested` files a proposal the analyst keeps or drops: what a program states.
    status: EntityStatus = "confirmed"

class TemporalClaimPatch(BaseModel):
    #: Empty gives a dated tie back the sentence its fields make.
    statement: str | None = Field(default=None, max_length=300)
    states: str | None = Field(default=None, max_length=40)
    value: str | None = None
    ends: bool | None = None
    when: str | None = None
    when_zone: str | None = Field(default=None, max_length=64)
    time_role: Literal["occurred", "observed", "valid"] | None = None
    confidence: Literal["certain", "probable", "possible", "refuted"] | None = None
    method: str | None = None
    verbatim: str | None = None
    count: StrictInt | None = None
    condition: Literal["intact", "damaged", "destroyed", "abandoned"] | None = None
    about: list[str] | None = Field(default=None, max_length=200)
    joins: list[str] | None = Field(default=None, max_length=20)
    at: list[str] | None = Field(default=None, max_length=50)
    cites: list[str] | None = Field(default=None, max_length=200)
    status: EntityStatus | None = None

@router.get("/{case_id}/timeline")
def timeline(
    case_id: str,
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
    category: list[str] | None = Query(default=None),
    entity: str | None = None,
    include_undated: bool = True,
    limit: int = Query(default=100, ge=1, le=200),
    cursor: str | None = None,
    bucket: Literal["year", "month", "day", "hour"] | None = None,
    track: str | None = None,
    spread: bool = False,
) -> dict[str, Any]:
    """One bounded temporal page, independent of the projection's SQL shape.

    ``spread`` is for a caller drawing the page on an axis: it samples the window
    rather than serving its front, so a lopsided case fills the axis it spans.
    """
    since = _timeline_bound(from_, upper=False)
    until = _timeline_bound(to, upper=True)
    if since is not None and until is not None and since >= until:
        raise HTTPException(status_code=400, detail="the timeline window ends before it starts")
    if track and len(track.encode("utf-8")) > 64 * 1024:
        raise HTTPException(status_code=400, detail="timeline track query is too large")
    try:
        track_query = json.loads(track) if track else None
        if track_query is not None and not isinstance(track_query, dict):
            raise CaseError("a timeline track query must be an object")
        page = get_case(case_id).timeline_page(
            since=since,
            until=until,
            categories=category,
            entity_id=entity,
            include_undated=include_undated,
            limit=limit,
            cursor=cursor,
            bucket=bucket,
            track=track_query,
            spread=spread,
        )
    except (CaseError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # A file's row carries the preview the case already cached for it, so a card on a
    # zoomed axis can show the picture. One indexed read per page, and nothing is made.
    media_owners = [
        str(item["owner_id"]) for item in page["items"]
        if item.get("category") == timeline_engine.MEDIA
    ]
    if media_owners:
        thumbs = get_case(case_id).media_thumbs(media_owners)
        for item in page["items"]:
            thumb = thumbs.get(str(item["owner_id"]))
            if thumb and item.get("category") == timeline_engine.MEDIA:
                item["thumb"] = thumb
    lane = (track_query or {}).get("as_files")
    if lane in ("sources", "imagery"):
        _situate_files(get_case(case_id), page["items"], from_above=lane == "imagery")
    return {**page, "window": {"from": since, "to": until}}


#: What an event can put at its date: a picture or a video, or a picture from orbit.
_SITUATED = ("media", "capture")


def _situate_files(case: Case, items: list[dict[str, Any]], *, from_above: bool) -> None:
    """Name, on each event of a file lane, the file it puts at its date, with its preview.

    A file's own dates are what it says about itself; the date an analyst gives it is
    an event about it or citing it: a proof's date stated for its footage, a
    correction, "seen in" a video. That event is what places the file in time, so the
    lane draws the file itself there. The sources' lane draws a picture or a video the
    case collected, the imagery lane one the app pictured from above (`FROM_ABOVE`),
    so an event about a video that cites a Compare render is the video on one and the
    render on the other. The file the event is *about* comes first, since a proof's
    date is about the footage and cites the proof. Two indexed reads per page.
    """
    named = {
        str(entry["id"]): entry
        for item in items if item.get("category") == timeline_engine.STATEMENT
        for key in ("subject_entities", "source_entities")
        for entry in item.get(key) or [] if entry.get("type") in _SITUATED
    }
    if not named:
        return
    ids = sorted(named)
    origins = case.media_origins(ids)

    def above(entry: dict[str, Any]) -> bool:
        route = (origins.get(str(entry["id"])) or {}).get("type")
        return entry.get("type") == "capture" or route in link_engine.FROM_ABOVE

    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        if item.get("category") != timeline_engine.STATEMENT:
            continue
        for key in ("subject_entities", "source_entities"):
            entry = next(
                (e for e in item.get(key) or []
                 if e.get("type") in _SITUATED and above(e) == from_above),
                None,
            )
            if entry is not None:
                chosen[str(item["id"])] = entry
                break
    if not chosen:
        return
    ids = sorted({str(entry["id"]) for entry in chosen.values()})
    thumbs = dict(case.media_thumbs(ids))
    for entity in case.entities_by_ids(ids):
        # A capture records its own preview rather than owning an indexed media row.
        recorded = (entity.get("attrs") or {}).get("thumb")
        if recorded and entity["id"] not in thumbs:
            thumbs[entity["id"]] = recorded
    for item in items:
        entry = chosen.get(str(item.get("id")))
        if entry is not None:
            item["file"] = {
                "id": entry["id"],
                "label": entry.get("label", ""),
                "type": entry.get("type"),
                **({"thumb": thumbs[entry["id"]]} if thumbs.get(entry["id"]) else {}),
            }

# Every way the case puts something on the map. A Claim says where it happened with
# `at`, and that was the only one this layer knew — so a window full of photographs
# recorded somewhere, captures showing somewhere, or a structure standing somewhere
# answered with an empty map and the words "nothing carries a place". `mentions` is
# not here: a note referring to a place is not a thing that was there.
_MAP_PLACE_LINKS = (
    link_engine.AT,
    link_engine.LOCATED_AT,
    link_engine.DEPICTS,
    link_engine.SITED_AT,
)

@router.get("/{case_id}/timeline/map")
def timeline_map(
    case_id: str,
    from_: str = Query(alias="from"),
    to: str = Query(),
    category: list[str] | None = Query(default=None),
) -> dict[str, Any]:
    """Whatever the window holds that the case has put somewhere, for the Map layer."""
    since = _timeline_bound(from_, upper=False)
    until = _timeline_bound(to, upper=True)
    if since is None or until is None or since >= until:
        raise HTTPException(status_code=400, detail="the timeline window ends before it starts")
    categories = (
        list(dict.fromkeys(part.strip() for part in ",".join(category).split(",") if part.strip()))
        if category
        else list(timeline_engine.DEFAULT_CATEGORIES)
    )
    invalid = sorted(set(categories) - set(timeline_engine.ALL_CATEGORIES))
    if invalid:
        raise HTTPException(status_code=400, detail=f"unknown timeline category '{invalid[0]}'")
    if not categories:
        raise HTTPException(status_code=400, detail="a temporal filter needs a category")

    case = get_case(case_id)
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    read = 0
    total = 0
    ceiling = 5000
    while read < ceiling:
        page = case.timeline_page(
            since=since,
            until=until,
            categories=categories,
            include_undated=False,
            limit=min(200, ceiling - read),
            cursor=cursor,
        )
        if read == 0:
            total = int(page["total"])
        batch = list(page["items"])
        rows.extend(batch)
        read += len(batch)
        cursor = page["next_cursor"]
        if cursor is None or not batch:
            break

    # Resolved from the edges themselves rather than from the row's own `at` list,
    # which only a Claim ever fills.
    owners = {str(item["owner_id"]) for item in rows}
    held: dict[str, list[str]] = {}
    for edge in case.links_touching(
        sorted(owners), types=list(_MAP_PLACE_LINKS), end_types=["place"]
    ):
        if edge["from"] in owners and edge["to"] != edge["from"]:
            held.setdefault(edge["from"], []).append(edge["to"])

    place_ids = list(dict.fromkeys(
        place_id for places in held.values() for place_id in places
    ))
    places = {entity["id"]: entity for entity in case.entities_by_ids(place_ids)}

    # What a mark on the map has to know to hand its row back to the tool that owns
    # it, and to show a photograph as a photograph rather than as a line of text.
    placed_owners = sorted(held)
    owned = {entity["id"]: entity for entity in case.entities_by_ids(placed_owners)}
    thumbs = dict(case.media_thumbs(placed_owners))
    thumbs.update(case.entity_image_thumbs(placed_owners))
    for owner_id, entity in owned.items():
        # A capture or a proof records its own preview rather than owning an indexed
        # media row, and the graph reads them the same way.
        recorded = (entity.get("attrs") or {}).get("thumb")
        if recorded and owner_id not in thumbs:
            thumbs[owner_id] = recorded

    mapped: list[dict[str, Any]] = []
    mark_count = 0
    for item in rows:
        owner_id = str(item["owner_id"])
        owner = owned.get(owner_id)
        positioned = []
        for place_id in dict.fromkeys(held.get(owner_id, [])):
            place = places.get(place_id)
            attrs = place.get("attrs") if place else None
            if place is None or not isinstance(attrs, dict):
                continue
            try:
                lat = float(attrs["lat"])
                lon = float(attrs["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            if not math.isfinite(lat) or not math.isfinite(lon):
                continue
            positioned.append({
                "id": place_id,
                "label": place.get("label", "Place"),
                "lat": lat,
                "lon": lon,
                "radius_m": attrs.get("radius_m"),
                "footprint": attrs.get("footprint"),
            })
        if positioned:
            mapped.append({
                **item,
                "place_entities": positioned,
                "owner": {
                    "id": owner_id,
                    "type": owner.get("type", "") if owner else item.get("owner_type", ""),
                    "label": owner.get("label", "") if owner else item.get("label", ""),
                    "attrs": owner.get("attrs") or {} if owner else {},
                    "thumb": thumbs.get(owner_id),
                },
            })
            mark_count += len(positioned)

    return {
        "items": mapped,
        "matched": total,
        "mapped": len(mapped),
        "marks": mark_count,
        "truncated": read < total,
        "window": {"from": since, "to": until},
    }

_TEMPORAL_CLAIM_ATTRS = (
    "states", "value", "ends", "when", "when_zone", "time_role", "confidence", "method", "verbatim", "count",
    "condition",
)


def _without_orphan_zone(attrs: dict[str, Any]) -> dict[str, Any]:
    """A zone says how a date reads, so it leaves with the date it read."""
    if not attrs.get("when"):
        attrs.pop("when_zone", None)
    return attrs


def _without_orphan_words(
    attrs: dict[str, Any], given: set[str], before: str | None
) -> dict[str, Any]:
    """The words of a tie are of that tie: they leave when the Claim states another, or
    none, unless the request gives its own."""
    if attrs.get("states") != before:
        for key in {"value", "ends"} - given:
            attrs.pop(key, None)
    for key in ("value", "ends"):
        if not attrs.get(key):
            attrs.pop(key, None)
    return attrs

_TEMPORAL_CONNECTORS = link_engine.CLAIM_CONNECTION_TYPES

def _temporal_item(case: Case, claim_id: str) -> dict[str, Any]:
    """The row this Claim owns, wherever the entity scope puts it.

    That scope also answers with rows owned by whatever cites the Claim, and they
    are ordered by date rather than by ownership — so a Claim many others rest on
    can sit past the first page, and reading only that page would fail a write
    that has already been committed.
    """
    cursor: str | None = None
    while True:
        page = case.timeline_page(
            categories=[timeline_engine.STATEMENT],
            entity_id=claim_id,
            include_undated=True,
            limit=200,
            cursor=cursor,
        )
        for item in page["items"]:
            if item["owner_id"] == claim_id:
                return item
        cursor = page["next_cursor"]
        if cursor is None:
            raise HTTPException(
                status_code=500,
                detail=f"claim '{claim_id}' was saved without a temporal row",
            )

def _check_claim_connectors(
    case: Case,
    source: dict[str, Any],
    connectors: dict[str, list[str]],
) -> None:
    for type_, targets in connectors.items():
        for target in dict.fromkeys(targets):
            target_entity = case.get_entity(target)
            if type_ == "about" and target_entity is not None and target_entity["type"] == "claim":
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "A Claim has one date or range. Edit its date, or create a"
                        " separate Claim."
                    ),
                )
            try:
                link_engine.check_relation_target(case, source, target, type_)
            except CaseError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

def _named_ends(
    case: Case, connectors: dict[str, list[str]]
) -> dict[str, list[dict[str, Any]]]:
    """The entities a request names for each end a tie reads (`statements.check`)."""
    return {
        key: [
            entity for entity_id in dict.fromkeys(connectors[key])
            if (entity := case.get_entity(entity_id)) is not None
        ]
        for key in ("about", "joins", "at") if key in connectors
    }

@router.get("/{case_id}/timeline/claims/{claim_id}")
def read_temporal_claim(case_id: str, claim_id: str) -> dict[str, Any]:
    """Where one Claim sits on the Timeline: its own row, dated, undated or off the
    UTC axis. What opening a Claim from anywhere reads, so it lands on its entry."""
    case = get_case(case_id)
    entity = case.get_entity(claim_id)
    if entity is None or entity["type"] != "claim":
        raise HTTPException(status_code=404, detail=f"claim '{claim_id}' not found")
    return {"item": _temporal_item(case, claim_id)}

@router.post("/{case_id}/timeline/claims")
def create_temporal_claim(case_id: str, body: TemporalClaimIn) -> dict[str, Any]:
    """Create the statement, date and all of its connectors in one transaction."""
    case = get_case(case_id)
    statement = body.statement.strip()
    if not statement and not body.states:
        raise HTTPException(status_code=400, detail="a Claim statement cannot be empty")
    attrs = {
        key: getattr(body, key)
        for key in _TEMPORAL_CLAIM_ATTRS
        if getattr(body, key) is not None
    }
    _without_orphan_zone(attrs)
    _without_orphan_words(attrs, set(), body.states)
    _check_attrs("claim", attrs)
    connectors = {key: list(getattr(body, key)) for key in _TEMPORAL_CONNECTORS}
    new_subjects = [_new_subject(entry) for entry in body.create]
    created: list[dict[str, Any]] = []
    try:
        # One transaction for the subjects and the Claim: a connector the vocabulary
        # refuses rolls the new subjects back with it.
        with case.batch():
            for entry, label in new_subjects:
                entity = case.add_entity(entry.type, label, {}, by="user", status=body.status)
                connectors[entry.slot].append(entity["id"])
                created.append({"id": entity["id"], "type": entry.type,
                                "label": label, "slot": entry.slot})
            _check_claim_connectors(case, {"type": "claim"}, connectors)
            ends = _named_ends(case, connectors)
            statement_engine.check_claim(case, attrs, ends, status=body.status)
            saved = case.save_temporal_claim(
                entity_id=None,
                label=statement or statement_engine.sentence(attrs, ends),
                attrs=attrs,
                connectors=connectors,
                by="user",
                status=body.status,
            )
    except CaseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        **saved,
        "created": created,
        "temporal": _temporal_item(case, saved["entity"]["id"]),
    }

def _new_subject(entry: NewSubjectIn) -> tuple[NewSubjectIn, str]:
    """A new subject checked before anything is written: a type an analyst makes by
    hand, and a name that is more than spaces. A Claim is not a subject here, since a
    line that names one files a second statement rather than a subject of this one."""
    declared = entity_engine.entity_type(entry.type)
    if declared is None or not declared.manual or entry.type == "claim":
        raise HTTPException(
            status_code=400, detail=f"a new subject cannot be a '{entry.type}'"
        )
    label = entry.label.strip()
    if not label:
        raise HTTPException(status_code=400, detail="a new subject needs a name")
    return entry, label

@router.patch("/{case_id}/timeline/claims/{claim_id}")
def update_temporal_claim(
    case_id: str, claim_id: str, body: TemporalClaimPatch
) -> dict[str, Any]:
    """Replace a Claim's temporal fields and selected connector sets atomically."""
    if not body.model_fields_set:
        raise HTTPException(status_code=400, detail="nothing to update")
    case = get_case(case_id)
    current = case.get_entity(claim_id)
    if current is None:
        raise HTTPException(status_code=404, detail=f"entity '{claim_id}' not found")
    if current["type"] != "claim":
        raise HTTPException(status_code=400, detail=f"entity '{claim_id}' is not a Claim")
    check_proposal(current, body)
    if "statement" in body.model_fields_set and body.statement is None:
        raise HTTPException(status_code=400, detail="a Claim statement cannot be empty")
    statement = (body.statement or "").strip()

    attrs = dict(current.get("attrs") or {})
    for key in _TEMPORAL_CLAIM_ATTRS:
        if key in body.model_fields_set:
            attrs[key] = getattr(body, key)
    _without_orphan_zone(attrs)
    _without_orphan_words(attrs, body.model_fields_set, (current.get("attrs") or {}).get("states"))
    _check_attrs("claim", attrs, current=current.get("attrs") or {})
    connector_keys = set(_TEMPORAL_CONNECTORS) & body.model_fields_set
    connectors = (
        {key: list(getattr(body, key) or []) for key in connector_keys}
        if connector_keys
        else None
    )
    if connectors is not None:
        _check_claim_connectors(case, current, connectors)
    before = str(current["provenance"]["status"])
    status: EntityStatus = body.status or ("suggested" if before == "suggested" else "confirmed")
    try:
        # What it states is judged whole, as it will stand: a field changed alone is
        # read beside the ends the Claim already has.
        held = statement_engine.ends_of(case, claim_id)
        ends = {**held, **_named_ends(case, connectors or {})}
        statement_engine.check_claim(case, attrs, ends, claim_id=claim_id, status=status)
        if not statement:
            # Emptied, the sentence is the Claim's own again; left out, it follows what
            # changed unless somebody typed it.
            written = current["label"] == statement_engine.sentence(current.get("attrs") or {}, held)
            made = statement_engine.sentence(attrs, ends) if written or "statement" in body.model_fields_set else ""
            statement = made or ("" if "statement" in body.model_fields_set else current["label"])
        if not statement:
            raise CaseError("a Claim statement cannot be empty")
        with case.batch():
            saved = case.save_temporal_claim(
                entity_id=claim_id,
                label=statement,
                attrs=attrs,
                connectors=connectors,
                by="user",
                status=status,
            )
            if status == "confirmed" and before == "suggested":
                # Kept, and with it the edges and the proposed subjects it names.
                link_engine.confirm_incident_relations(case, claim_id)
                saved["links"] = [
                    link for link in case.links_of(claim_id)
                    if link["from"] == claim_id and link["type"] in _TEMPORAL_CONNECTORS
                ]
    except CaseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**saved, "temporal": _temporal_item(case, claim_id)}

@router.delete("/{case_id}/timeline/claims/{claim_id}")
def remove_temporal_claim(case_id: str, claim_id: str) -> dict[str, Any]:
    """Delete one Claim through the normal recoverable Trash workflow."""
    case = get_case(case_id)
    entity = case.get_entity(claim_id)
    if entity is None:
        raise HTTPException(status_code=404, detail=f"entity '{claim_id}' not found")
    if entity["type"] != "claim":
        raise HTTPException(status_code=400, detail=f"entity '{claim_id}' is not a Claim")
    try:
        return delete_entity_deep(case, claim_id)
    except CaseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
