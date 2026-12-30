"""Satellite captures and their one-to-one ``capture`` entities.

A capture is a satellite imagery crop. It is filed through the *media* pipeline
(:mod:`azimut.engine.media`) so it lives in ``<case>/media/`` alongside every
other image — hashed, thumbnailed, listed in the Media Library and openable in
Inspect — but it is registered under a ``capture`` entity (not ``media``) that
carries the crop's coordinates/zoom/bearing. Its media sidecar's ``source`` dict
holds the full capture provenance (provider, attribution, acquisition, …) with
``type == "satellite"``, which is how a capture is told apart from an ordinary
media item both here and in the Media Library facet.

Because a capture *is* a media item, all of its lifecycle (list/patch/delete)
funnels through the media engine; this module adds the satellite-flavoured
listing view on top of it, plus the compact saved index the Map's Saved panel
navigates (places and captures together, with the geography each was resolved
to).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from ..casestore import one_reading
from ..repository import EntityStatus
from ..workspace import Case, CaseError
from . import comparisons, continents, copernicus_credit, horizon_views
from . import coords as coords_engine
from . import countries
from . import geo as geo_engine
from . import links
from . import media as media_engine
from . import proposals as proposal_engine
from . import timeline

# Saved work is places, captures, saved comparisons and saved Horizon views; a
# screenshot filed by the capture extension is a capture with a different origin,
# not a type of its own.
SAVED_TYPES = ["place", "capture", "compare-session", horizon_views.TYPE]

# One page of the catalog per query while collecting saved entities: bounded
# memory per round-trip, and the whole set is still tens of KB on the wire.
_ENTITY_PAGE = 500


def coords_label(lat: float, lon: float, fmt: str | None = None) -> str:
    """Default capture title / place label: the point's coordinates, written in
    the user's coordinate format (Settings → General).

    Only *new* labels are minted here — a title already stored keeps whatever it
    was named, so switching format never rewrites the case's existing titles.
    Machine-readable fields (``lat``/``lon``, the ``coords`` attribute) stay in
    decimal degrees regardless.
    """
    return coords_engine.format_coords(lat, lon, fmt)


def save_place(
    case: Case,
    lat: float,
    lon: float,
    zoom: Any = None,
    bearing: Any = None,
    title: str | None = None,
    by: str = "satellite",
    extra_attrs: dict[str, Any] | None = None,
    status: EntityStatus = "confirmed",
) -> dict[str, Any]:
    """Register a point as a navigable ``place`` — no image, no download.

    Two callers save places: the map's own pin (api/satellite.py) and the
    capture extension filing the map site you are looking at (api/ingest.py).
    They agree on what a place *is* here, so the Saved panel renders both the
    same way whatever route wrote them. The caller resolves the geography
    afterwards (``locate_on_save``); ``extra_attrs`` carries whatever only one
    of them has, such as the extension's source URL.

    ``status`` is how a place the analyst has not seen yet enters the case:
    import enrichment proposes one from a photo's EXIF as ``suggested`` (a
    camera's claim, not a finding), and the map's own pin stays ``confirmed``.
    """
    attrs: dict[str, Any] = {
        "coords": coords_label(lat, lon, "dd"),
        "lat": lat,
        "lon": lon,
        "plus_code": geo_engine.plus_code(lat, lon),
        "zoom": zoom,
        "bearing": bearing,
    }
    attrs.update(extra_attrs or {})
    label = (title or "").strip() or coords_label(lat, lon)
    return case.add_entity("place", label, attrs=attrs, by=by, status=status)


def place_words(place: dict[str, Any] | None) -> str:
    """Where a place stands, as a label says it: its region and its country, in English
    where the case has them, "Al Jawf, Yemen". Read off the geography the Locate pass
    files (`attrs.geo`), so nothing is looked up here, and "" until it is known."""
    geo = ((place or {}).get("attrs") or {}).get("geo")
    if not isinstance(geo, dict) or geo.get("state") != "ok":
        return ""
    region = str(geo.get("region_en") or geo.get("region") or "").strip()
    country = countries.name_for(geo.get("country_code")) or str(geo.get("country") or "").strip()
    return ", ".join(part for part in (region, country) if part)


#: Which attribute holds the rounded point two places are considered one at.
#: Five decimals is about a metre. The name is import enrichment's, which wrote
#: the key first, and it is **shared rather than copied**: a photo's EXIF point
#: and a capture framed on the same spot have to land on one node, or the case
#: grows two places nobody asked it to tell apart.
COORD_KEY = "enrich_coord_key"


def coord_key(lat: float, lon: float) -> str:
    """The dedup key for a point, rounded to roughly one metre."""
    return f"{float(lat):.5f},{float(lon):.5f}"


def place_at(
    case: Case, lat: float, lon: float, *, keyed_only: bool = True
) -> dict[str, Any] | None:
    """The place already standing at this point, or None.

    ``keyed_only`` is the difference between a machine's reading and the
    analyst's own gesture, and it decides whether a place they pinned by hand can
    be reused.

    **Enrichment keeps it on** (the default). A camera's EXIF proposing a point
    must not attach itself to a pin somebody placed deliberately: those two may
    be the same spot or may not, and deciding is a judgement the Suggestions
    panel exists to let them make.

    **A capture turns it off.** The analyst framed that view themselves, so the
    pin already at that point is not somebody else's claim to be weighed — it is
    the same act, made twice. Reusing it is what keeps one point from drawing as
    two pins a metre apart.
    """
    key = coord_key(lat, lon)
    found = case.find_entity(attr=COORD_KEY, value=key)
    if found is None:
        # A place merged into another is found where it went, or enrichment would
        # file the same point again as a new place (`engine/merge.py`).
        survivor = case.redirect_by_key(key)
        found = case.get_entity(survivor) if survivor else None
    if found is not None or keyed_only:
        return found
    for place in _page_all(case, ["place"]):
        attrs = place.get("attrs") or {}
        if attrs.get("lat") is None or attrs.get("lon") is None:
            continue
        try:
            if coord_key(attrs["lat"], attrs["lon"]) == key:
                return place
        except (TypeError, ValueError):
            continue
    return None


def place_for_proof(
    case: Case,
    point: dict[str, Any],
    *,
    by: str = "proof-composer",
) -> dict[str, Any]:
    """File one point a proof states as a ``place``.

    **A geolocation is concluded in the composer, not while framing the map.** The
    coordinates a proof carries are the analyst's answer — what they typed, or the
    point their panels gave it and they left standing — where a capture is one of
    the dozen views taken while looking. So the point becomes a node here, once,
    at the moment somebody commits to it, rather than on every crop.

    **The label names the ground.** A place is the one entity whose identity is a
    number, so it is normally called by its coordinates; a proof that says which
    impact this is has already named it better than the numbers can, and the tree
    reads "impact 2" instead of `64.148100, -21.940100`.

    Filed ``confirmed``: whether it was typed or accepted from the panels, the
    proof is the analyst's own act, and a review step over one's own answer is a
    step over nothing.

    Files only. The caller checks :func:`place_at` first so a point already in the case is never
    duplicated, and states the whole list at once
    (:func:`restate_proof_point`) — a point cannot be joined on its own without
    withdrawing the others the same proof concludes on.
    """
    lat, lon = float(point["lat"]), float(point["lon"])
    label = str(point.get("label") or "").strip()
    return save_place(
        case, lat, lon, title=label or None, by=by,
        extra_attrs={COORD_KEY: coord_key(lat, lon)},
    )


class PlaceHeld(CaseError):
    """A place a proof states cannot be moved on the map: the proof holds its own
    coordinates, and its export prints them."""

    def __init__(self, proofs: list[dict[str, Any]]) -> None:
        names = ", ".join(str(proof.get("label") or proof["id"]) for proof in proofs)
        super().__init__(f"A proof states this point ({names}). Move it in the proof")


def proofs_stating(case: Case, place_id: str) -> list[dict[str, Any]]:
    """The proofs that conclude on this place, in the order their edges were written.

    A proof always ``depicts`` the points it states (:func:`_state_point`), so the
    edge is the whole question, whoever wrote it: the composer or a sheet's build.
    """
    found: list[dict[str, Any]] = []
    for link in case.links_of(place_id):
        if link["to"] != place_id or link["type"] != links.DEPICTS:
            continue
        source = case.get_entity(link["from"])
        if source is not None and source["type"] == "proof" and source not in found:
            found.append(source)
    return found


def _shifted(geometry: Any, dlat: float, dlon: float) -> Any:
    """A GeoJSON coordinate tree moved by a fixed offset, latitudes kept on the globe."""
    if isinstance(geometry, list):
        if len(geometry) >= 2 and all(isinstance(v, (int, float)) for v in geometry[:2]):
            lon, lat = float(geometry[0]) + dlon, float(geometry[1]) + dlat
            return [lon, max(-90.0, min(90.0, lat)), *geometry[2:]]
        return [_shifted(part, dlat, dlon) for part in geometry]
    if isinstance(geometry, dict):
        return {
            key: _shifted(value, dlat, dlon) if key in ("coordinates", "geometries", "geometry") else value
            for key, value in geometry.items()
        }
    return geometry


def move_place(case: Case, place_id: str, lat: float, lon: float) -> dict[str, Any]:
    """Put a saved place somewhere else, with everything that stands on it.

    The files located at it and the layer markers following it read its point, so
    they move with it and nothing else is rewritten. A traced footprint moves by
    the same offset, since it is the place's own shape. A place still named by its
    coordinates is named by the new ones; a name the analyst gave stays.

    **A point a proof states stays where the proof put it** (:class:`PlaceHeld`):
    the proof keeps the coordinates in its spec and prints them on its export, so
    moving the place alone would have the two disagree, and the proof's next save
    file the old point again. It is moved in the proof.

    Another place already standing on the new point is refused rather than merged:
    two places one metre apart are the analyst's to tell apart. The geography is
    the caller's to look up again (``locate_on_save``).
    """
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise CaseError("The point is off the globe")
    with case.lock:
        place = case.get_entity(place_id)
        if place is None or place["type"] != "place":
            raise LookupError(place_id)
        held = proofs_stating(case, place_id)
        if held:
            raise PlaceHeld(held)
        there = place_at(case, lat, lon, keyed_only=False)
        if there is not None and there["id"] != place_id:
            raise CaseError(f"Another place already stands there: {there.get('label') or there['id']}")
        attrs = place.get("attrs") or {}
        old_lat, old_lon = attrs.get("lat"), attrs.get("lon")
        patch: dict[str, Any] = {
            "coords": coords_label(lat, lon, "dd"),
            "lat": lat,
            "lon": lon,
            "plus_code": geo_engine.plus_code(lat, lon),
            # the old answer is about the old point: unresolved until the caller looks
            # the new one up, and the Locate pass picks it up if that lookup fails
            "geo": None,
        }
        if attrs.get(COORD_KEY):
            patch[COORD_KEY] = coord_key(lat, lon)
        label = str(place.get("label") or "")
        if old_lat is not None and old_lon is not None:
            if attrs.get("footprint"):
                patch["footprint"] = _shifted(attrs["footprint"], lat - float(old_lat), lon - float(old_lon))
            named_by_numbers = {
                coords_label(old_lat, old_lon),
                coords_label(old_lat, old_lon, "dd"),
                str(attrs.get("coords") or ""),
            }
            if label in named_by_numbers:
                label = coords_label(lat, lon)
        return case.update_entity(place_id, {"label": label, "attrs": patch})


#: The two verbs a proof's point is stated with. `depicts` for the composition and
#: for anything it shows; `located-at` for material POV says was recorded there.
PLACE_VERBS = (links.DEPICTS, links.LOCATED_AT)

#: The roads that pose a proof's point on its **material**, and the whole reason the set
#: is smaller than "everybody": a proof reaching a place is the proof's own conclusion,
#: so it is read and withdrawn whoever filed it — but a media reaching a place is one
#: claim among several about that file, and only these two write one *because a proof
#: concluded there*. The composer's save, and the sheet's build (`sheetproofs.BY`, named
#: here rather than imported since that module reads this one). Import enrichment's EXIF
#: reading and an edge the analyst stated in Details are not this save's to take back.
POINT_ROADS = ("proof-composer", "sheet-proofs")


def restate_proof_point(
    case: Case,
    proof_id: str,
    stated: list[dict[str, Any]],
    *,
    by: str = "proof-composer",
) -> list[dict[str, Any]]:
    """Make the graph say what this proof says now, and stop saying what it said.

    **A save is the restatement of everything a proof states** — the same rule its
    panels already follow (``links.sync``, ONTOLOGY §3). Re-opening a proof and
    correcting the coordinates is the analyst withdrawing an answer, so the old
    edges go rather than piling up beside the new ones; taking a point off the list
    rends its place exactly as clearing the field once did; moving POV to another
    line is them saying the two points mean something else, so the verbs on the
    material follow. Without this a corrected proof read as two geolocations, and a
    POV answer could only ever be given once.

    ``stated`` is the whole list the proof concludes on now — ``{"id", "pov"}`` per
    place, in the composer's own order — and an empty one withdraws everything.
    **It has to be the whole list**: this reconciles by difference, so filing one
    point on its own would take back every other point the same proof holds.

    **Every point the proof states, whoever filed it.** A sheet row files one for a
    proof it never composed, and the composer *opens on it* as a row of its own
    (:func:`open_spec`) — so read on the composer's own provenance, deleting that row
    found nothing to withdraw: the save reported no orphan, the mark stayed on the map,
    and the next open adopted the point again. A row that cannot be deleted is worse
    than one that was never offered. The material is the narrower question, and it keeps
    its own answer (:data:`POINT_ROADS`).

    Answers with the places this proof let go of that nothing else holds — the
    caller asks about deleting them (``api/proofs``), since a point nobody points
    at is the analyst's own leftover to keep or drop, not ours to sweep. A link
    proposal nobody has reviewed holds nothing (``proposals.unreviewed``).
    """
    material = _material_of(case, proof_id)
    wanted = {entry["id"]: bool(entry.get("pov")) for entry in stated}
    released: list[dict[str, Any]] = []
    for old_id in _stated_places(case, proof_id):
        if old_id in wanted:
            continue
        _withdraw_point(case, proof_id, old_id, material)
        old = case.get_entity(old_id)
        if old is not None and all(
            proposal_engine.unreviewed(link) for link in case.links_of(old_id)
        ):
            released.append(old)
    for place_id, pov in wanted.items():
        _state_point(case, proof_id, place_id, material, pov=pov, by=by)
    return released


def proof_leaving(
    case: Case, proof_id: str, *, leaving: frozenset[str] = frozenset()
) -> tuple[list[str], list[dict[str, Any]]]:
    """What a deleted proof takes with it: ``(places, links)``.

    **A proof's conclusion goes with the proof.** Deleting it is withdrawing the
    geolocation it stated, so its points come off the footage they were posed on,
    and the map stops drawing a video where nothing says it stood any more.

    - **places**: the points that were only this proof's — filed by a proof's save
      (:data:`POINT_ROADS`), stated by no other proof, held by nothing but this proof
      and what its saves posed there (a proposal nobody reviewed holds nothing). They
      go to the Trash with the proof, their edges with them.
    - **links**: what this proof's saves posed on a point it does not take — a place
      the analyst saved by hand, or one another proof's footage also holds. The place
      stays, and loses only those.

    A point another proof still concludes on is left whole: its edges on the footage
    say what that proof says too. ``leaving`` names the other proofs going in the same
    delete, which hold nothing any more. Both lists go into the delete's own Trash
    group (``delete_entities_deep``), so restoring the proof puts its geolocation back.
    """
    places: list[str] = []
    posed_links: list[dict[str, Any]] = []
    gone = leaving | {proof_id}
    for place_id in _stated_places(case, proof_id):
        if any(
            link["to"] == place_id
            and link["type"] in PLACE_VERBS
            and link["from"] not in gone
            and (case.get_entity(link["from"]) or {}).get("type") == "proof"
            for link in case.links_of(place_id)
        ):
            continue
        place = case.get_entity(place_id)
        if place is None:
            continue
        incident = case.links_of(place_id)
        posed = [
            link
            for link in incident
            if link["to"] == place_id
            and link["from"] not in gone
            and link["type"] in PLACE_VERBS
            and (link.get("provenance") or {}).get("by") in POINT_ROADS
        ]
        posed_ids = {link["id"] for link in posed}
        held_elsewhere = any(
            link["from"] not in gone
            and link["id"] not in posed_ids
            and not proposal_engine.unreviewed(link)
            for link in incident
        )
        own = (place.get("provenance") or {}).get("by") in POINT_ROADS
        if own and not held_elsewhere:
            places.append(place_id)
        else:
            posed_links.extend(posed)
    return places, posed_links


def _material_of(case: Case, proof_id: str) -> list[dict[str, Any]]:
    """The files a proof was composed from, the whole chain down: the frame, the collage,
    the video two hops up, the capture. Read off the derivation closure rather than the
    panels, since a frame stands between a proof and the clip it came from."""
    return [
        entity
        for entity in (links.derivation_subgraph(case, proof_id) or {}).get("entities", [])
        if entity["id"] != proof_id
    ]


def _stated_places(case: Case, proof_id: str) -> list[str]:
    """The points this proof currently concludes on, read off its own edges.

    The proof is the only reliable record of where a save put its material: the
    edges it wrote on a video carry no proof id, so what a re-save has to undo is
    read from the composition that wrote them.

    **Whoever wrote them.** A proof reaching a place has one reading — this composition
    concludes there — so a row filed by another road is a row this list holds, and the
    same list the composer opens on (:func:`_adopted_points`) is the one a save
    reconciles. Read on one provenance, the two disagreed and a point nobody could
    delete was the result.
    """
    seen: list[str] = []
    for link in case.links_of(proof_id):
        if link["from"] != proof_id or link["type"] not in PLACE_VERBS:
            continue
        target = case.get_entity(link["to"])
        if target is not None and target["type"] == "place" and link["to"] not in seen:
            seen.append(link["to"])
    return seen


def _other_proof_states(case: Case, place_id: str, proof_id: str) -> bool:
    """True if another proof still concludes on this point.

    Two proofs built from one video can land on the same roof, and the edges they
    wrote on that video are indistinguishable. So a save withdraws its own point
    only while it is the last one claiming it: dropping the material's edge here
    would undo a conclusion this proof never made — including one a sheet built,
    which is why this asks what the other proof says and not who wrote it down.
    """
    for link in case.links_of(place_id):
        if link["to"] != place_id or link["type"] not in PLACE_VERBS or link["from"] == proof_id:
            continue
        source = case.get_entity(link["from"])
        if source is not None and source["type"] == "proof":
            return True
    return False


def _drop_stated(
    case: Case,
    entity_id: str,
    place_id: str,
    verbs: tuple[str, ...],
    authors: tuple[str, ...] | None,
) -> None:
    """Remove statements about a point, from the authors named — and nothing else's.

    ``None`` is every author, which is what a proof's own edge to a place is reconciled
    on: there is one thing that edge can mean. A media's edge is scoped instead, since
    the same edge is what a camera's EXIF and the analyst's own hand also write.
    """
    for link in case.links_of(entity_id):
        if link["from"] != entity_id or link["to"] != place_id or link["type"] not in verbs:
            continue
        if authors is None or (link.get("provenance") or {}).get("by") in authors:
            case.remove_link(link["id"])


def _sweep_point(
    case: Case, proof_id: str, place_id: str, keep: list[dict[str, Any]]
) -> None:
    """Take the point off everything a save posed on it, bar the material named.

    **Read from the point, not from the chain.** The material is what the proof
    rests on *now*, so walking it reaches nothing a previous save posed and this
    one dropped: swapping the footage for another clip left the old one standing
    on the place, and the map went on showing a video the proof no longer rests
    on. What a re-save has to undo is read off the place, where the edges are.

    Scoped the way :func:`_drop_stated` is — only the roads a proof files by, so a
    camera's EXIF and the analyst's own hand keep their answer — and only ever
    called for a point no other proof concludes on, since the composition speaks
    for itself alone. The proof's own edge is not this sweep's to take: withdrawing
    it is the caller's decision, restating it is unconditional.
    """
    held = {entity["id"] for entity in keep} | {proof_id}
    stale: list[str] = []
    for link in case.links_of(place_id):
        if link["to"] != place_id or link["type"] not in PLACE_VERBS:
            continue
        if link["from"] not in held and link["from"] not in stale:
            stale.append(link["from"])
    for entity_id in stale:
        _drop_stated(case, entity_id, place_id, PLACE_VERBS, POINT_ROADS)


def _withdraw_point(
    case: Case, proof_id: str, place_id: str, material: list[dict[str, Any]]
) -> None:
    """Take back a point this proof no longer concludes on, material included."""
    shared = _other_proof_states(case, place_id, proof_id)
    _drop_stated(case, proof_id, place_id, PLACE_VERBS, None)
    if shared:
        return
    _sweep_point(case, proof_id, place_id, [])


def _state_point(
    case: Case,
    proof_id: str,
    place_id: str,
    material: list[dict[str, Any]],
    *,
    pov: bool,
    by: str,
) -> None:
    """Join the proof and the material it was composed from to the same point.

    **The proof itself always ``depicts``.** It was composed, never recorded
    anywhere, so ``located-at`` is not a reading it can take — which is what the
    registry says too. ``pov`` decides the verb for the *material*, and only there.

    A proof stating a point is the analyst's answer about **the footage**, not
    about the composition: the whole reason the proof exists is to say where that
    video was. So the files behind it carry the edge too — the frame, the collage,
    the video two hops up, the capture — read off the derivation closure rather
    than the panels alone, since a frame stands between a proof and the clip it
    came from.

    **``pov`` picks the verb, because the composition cannot.** Recorded-at and
    shows are independent claims: a rooftop shot was recorded somewhere it never
    shows, and a skyline is shown from kilometres away. Neither entails the other,
    and a match between a frame and an imagery says only that they meet — not
    whether the analyst located the camera or what it was pointed at. So the
    answer is given per point, on the line it belongs to, and travels in the spec:

    - ``pov`` — the point is where the camera stood → ``located-at`` on the media
      (an image, a video or a recording of the moment);
    - otherwise — the point is what the frame shows → ``depicts``.

    **A capture is never ``located-at``.** Orbital imagery was not recorded on the
    ground, so it shows the place whichever answer the analyst gave.

    Filed ``confirmed``, because composing is the assertion: putting a frame beside
    a capture and writing the coordinates *is* the geolocation, and there is no
    second opinion to collect from the person who just made it. A review everybody
    clicks through is what makes ``suggested`` stop meaning anything where it is
    real, on a camera's EXIF or a hash match (ONTOLOGY §4). Being wrong costs one
    removal: a relation drops alone, cascading nothing and leaving no tombstone.

    Only what the verb accepts. A PDF in the chain is skipped rather than refused,
    and so is an audio file unless the point is where it was recorded.

    **The verb is restated, not only added.** Answering POV differently on a
    re-save is the analyst correcting what the point means, so the reading it
    replaces goes: a video stops showing the place and is recorded there instead,
    and an audio file drops the edge ``shows`` would refuse. A point another proof
    still concludes on is left alone (:func:`_other_proof_states`) — the answer
    being restated is this proof's, and it does not speak for that one.

    **And the material is restated too, not only its verb** (:func:`_sweep_point`).
    Swapping the footage for another clip keeps the point, so nothing here withdraws
    it — and the chain this walks no longer holds the old video, so nothing here
    reached it either. It stayed on the map, under a proof that had stopped resting
    on it.
    """
    verb = links.LOCATED_AT if pov else links.DEPICTS
    kinds = ("image", "video", "audio") if pov else ("image", "video")
    shared = _other_proof_states(case, place_id, proof_id)
    case.add_link(proof_id, place_id, links.DEPICTS, by=by, unique=True)
    if not shared:
        _sweep_point(case, proof_id, place_id, material)
    for entity in material:
        wanted: str | None = None
        if entity["type"] == "capture":
            wanted = links.DEPICTS
        elif entity["type"] == "media" and links.media_kind(entity) in kinds:
            wanted = verb
        if not shared:
            stale = tuple(v for v in PLACE_VERBS if v != wanted)
            _drop_stated(case, entity["id"], place_id, stale, POINT_ROADS)
        if wanted is not None:
            case.add_link(entity["id"], place_id, wanted, by=by, unique=True)


def is_capture(item: dict[str, Any]) -> bool:
    """True if a media listing item is a capture: a satellite crop, or an
    external-map screenshot filed by the capture extension (api/ingest.py) —
    the latter rides the same panel so its coordinates stay one click away."""
    return (item.get("source") or {}).get("type") in ("satellite", "screenshot")


def list_captures(case: Case) -> list[dict[str, Any]]:
    """The case's satellite captures, newest first, flattened for the UI.

    Each item merges the capture provenance (from the media sidecar's
    ``source``: provider, zoom, bearing, coordinates, acquisition date, …) with
    the media item's own fields (path, title, notes, thumbnail), so the Satellite
    panel keeps rendering exactly the fields it did when captures had their own
    store.
    """
    return _captures_of(media_engine.list_media(case))


def _captures_of(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    captures: list[dict[str, Any]] = []
    for item in items:
        if not is_capture(item):
            continue
        source = item.get("source") or {}
        merged = {**source, **item}  # media fields (title/notes/path) win
        if isinstance(merged.get("attribution"), str):
            # an older capture's Copernicus credit, read in today's words
            merged["attribution"] = copernicus_credit.normalise_attribution(
                merged["attribution"], merged.get("imagery_date")
            )
        lat, lon = merged.get("lat"), merged.get("lon")
        if not merged.get("title") and lat is not None and lon is not None:
            merged["title"] = coords_label(lat, lon)
        captures.append(merged)
    captures.sort(key=lambda d: d.get("fetched_at") or d.get("added_at") or "", reverse=True)
    return captures


# -- saved work: the compact index the Saved panel navigates ----------------------


def _page_all(case: Case, types: list[str]) -> list[dict[str, Any]]:
    """Every entity of these types, read a bounded page at a time.

    Never materialises the whole graph — the panels above these lists are the
    screens that must stay fast on a case with hundreds of saved points.
    """
    out: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        page = case.page_entities(limit=_ENTITY_PAGE, cursor=cursor, types=types)
        out.extend(page["items"])
        cursor = page.get("next_cursor")
        if not cursor:
            return out


def saved_entities(case: Case) -> list[dict[str, Any]]:
    """Every ``place``, ``capture``, saved comparison and saved view, in insertion order."""
    return _page_all(case, SAVED_TYPES)


def _utc_stamp(value: Any) -> str:
    """One timestamp spelling for the whole index: ``2026-07-20T09:12:04Z``.

    Places carry the entity's ``provenance.at`` (already Z-suffixed), captures
    the media sidecar's ``fetched_at`` (an offset-aware isoformat). Both mean
    the same instant, but they don't sort against each other as text — and both
    the "newest first" order here and the client's own sort are text sorts. So
    normalise once, at the edge, rather than parsing dates in three places.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _saved_when(entity: dict[str, Any], capture: dict[str, Any] | None) -> str:
    """The one timestamp the saved list orders on: when the item was filed."""
    if capture:
        stamp = capture.get("fetched_at") or capture.get("added_at")
        if stamp:
            return _utc_stamp(stamp)
    return _utc_stamp((entity.get("provenance") or {}).get("at"))


def _saved_row(
    case: Case,
    entity: dict[str, Any],
    capture: dict[str, Any] | None,
    proofs: int = 0,
    relations: int = 0,
    comparison: dict[str, Any] | None = None,
    view: dict[str, Any] | None = None,
) -> dict[str, Any]:
    attrs = entity.get("attrs") or {}
    source = capture or {}
    geo = attrs.get("geo") if isinstance(attrs.get("geo"), dict) else None
    lat, lon = attrs.get("lat"), attrs.get("lon")
    # A comparison's picture is its preview, which is a media file of its own: its
    # title, folder and notes are the session's, and only the image is borrowed.
    preview = (comparison or {}).get("preview") or {}
    if comparison is not None:
        kind = "comparison"
    elif view is not None:
        kind = "view"
    elif capture is None:
        kind = "place"
    else:
        kind = "screenshot" if source.get("method") == "screenshot" else "capture"

    if comparison is not None:
        thumbnail = preview.get("thumbnail")
    elif view is not None:
        # a view's preview sits beside its spec, drawn by the browser at its save
        thumbnail = attrs.get("thumb")
    else:
        thumbnail = source.get("thumbnail")
    # a thumbnail the LRU budget has evicted must read as absent, not as a
    # broken image — the row falls back to its kind glyph
    if thumbnail and not case.resolve_inside(str(thumbnail)).exists():
        thumbnail = None

    row = {
        "id": entity["id"],
        # a saved point is one row, so its render key is its id. Proof rows
        # repeat one entity across its source points and key themselves apart.
        "key": entity["id"],
        "kind": kind,
        "title": source.get("title") or entity.get("label") or "",
        # the My-work folder, so the saved-work modal can browse by folder. The
        # capture sidecar is the authority for images; places carry their own.
        "folder": source.get("folder") or attrs.get("folder") or "",
        "lat": lat,
        "lon": lon,
        "geo": geo,
        # the point decides for a country that straddles two continents, so an
        # eastern-Russia capture files under Asia and not under its country's
        # single verdict
        "continent": continents.continent_for((geo or {}).get("country_code"), lat, lon),
        # derived on read like the continent, so every row saved before the
        # tree spoke English gets its English country name without a lookup
        "country_en": countries.name_for((geo or {}).get("country_code")),
        "path": source.get("path"),
        "thumbnail": thumbnail,
        "zoom": attrs.get("zoom") if attrs.get("zoom") is not None else source.get("zoom"),
        "bearing": attrs.get("bearing") if attrs.get("bearing") is not None else source.get("bearing"),
        # a tilted capture's camera, which the map leans back to when it is opened
        "pitch": attrs.get("pitch") if attrs.get("pitch") is not None else source.get("pitch"),
        "exaggeration": (source.get("relief") or {}).get("exaggeration"),
        "elevation": source.get("elevation"),
        "provider": source.get("provider_label") or source.get("provider"),
        "site": attrs.get("site") or source.get("site"),
        "source_url": attrs.get("source_url") or source.get("source_url"),
        "fetched_at": _saved_when(entity, capture),
        "imagery_date": source.get("imagery_date"),
        # a capture taken with the layers on the map lists them, so it is never
        # read as the imagery alone (`api/satellite.capture_oblique`)
        **({"layers": source["layers"], "layer_names": source.get("layer_names") or []}
           if capture is not None and source.get("layers") else {}),
        "notes": source.get("notes") or attrs.get("notes") or "",
        # How tightly the point is pinned (ONTOLOGY §2). Carried in the index
        # because the map overlay draws it: an approximate place is a circle or a
        # polygon rather than a pin, and a pin on a guess is the lie this fixes.
        # Absent stays absent — a point with no radius draws exactly as before.
        "radius_m": attrs.get("radius_m"),
        "footprint": attrs.get("footprint"),
        # the colour a place's mark is drawn in; none is the app's pin red
        **({"color": attrs.get("color") or None} if kind == "place" else {}),
        # a place saved as a zone, whose pin follows its shape when it is reshaped
        **({"zone": True} if kind == "place" and attrs.get("zone") else {}),
        # how many proofs were built on this point. `All` draws every point
        # once, so a worked row is marked rather than doubled by a proof
        # marker landing on the capture it composes.
        "proofs": proofs,
        # how many relations (non-chain edges) touch this point, so the popup can
        # offer to load them without the index carrying the edges themselves.
        "relations": relations,
        # `suggested` means a tool proposed this point and nobody has looked yet —
        # enrichment mints one per GPS-tagged file. The tree and the popup mark
        # those rather than letting them read as the analyst's own work.
        "status": (entity.get("provenance") or {}).get("status") or "confirmed",
    }
    if comparison is not None:
        pictured = preview.get("source") or {}
        row.update({
            "path": preview.get("path"),
            # the name Compare reopens it by
            "session": comparisons.session_name(str(attrs.get("spec") or "")),
            # each picture's date, an estimate marked as the Time panel marks it
            "imagery_a": timeline.imagery_reading(pictured, "imagery_a"),
            "imagery_b": timeline.imagery_reading(pictured, "imagery_b"),
            # the images kept from it, newest last: the row counts them, the card
            # lists them, and none is a mark of its own
            "kept": comparison.get("kept") or [],
        })
    if view is not None:
        row.update({
            # the name Horizon reopens it by, and the cone the map draws
            "view": horizon_views.view_name(str(attrs.get("spec") or "")),
            "heading": attrs.get("heading"),
            "fov": attrs.get("fov"),
            "projection": attrs.get("projection") or "camera",
            "kept": view.get("kept") or [],
        })
    return row


def saved_index(case: Case) -> list[dict[str, Any]]:
    """Places, captures, comparisons and views as one flat list, newest first.

    Everything the Saved tree, the search modal and the map overlay read, and
    nothing else: no media rows, no derivation, no edges.

    **A place a proof filed under its footage is left out** (:func:`behind_its_file`):
    the file's own mark already stands there, and a place drawn under it would
    be the same point twice. Work that hangs off a
    point is a count (proofs, relations) rather than a list, so hundreds of rows
    stay in the tens of KB — which is what lets the panel load the whole set on
    case open instead of paging it. The popup loads the edges themselves from the
    bounded chain endpoint when it opens. A comparison or a view lists the images
    kept from it, which are few and are what its card is for.
    """
    items = media_engine.list_media(case)
    by_path = {c["path"]: c for c in _captures_of(items)}
    pictures, kept = comparisons.grouped(items)
    kept_views = horizon_views.grouped(items)
    # two grouped queries for the whole case rather than one per row: this list
    # is read on case open and must not walk the graph row by row
    worked = case.count_dependents(link_type=links.DERIVED_FROM, from_type="proof")
    # a proof is composed from captures and *states* places, which it depicts
    # (`_state_point`): a place's count is the proofs concluding on it
    stated = case.count_dependents(link_type=links.DEPICTS, from_type="proof")
    related = case.count_incident_links(
        exclude_types=[
            *links.CHAIN_TYPES,
            links.MENTIONS,
            *links.CLAIM_CONNECTION_TYPES,
        ]
    )
    collected = _collected_files(items)
    rows = []
    for entity in saved_entities(case):
        if behind_its_file(case, entity, collected):
            continue
        attrs = entity.get("attrs") or {}
        is_image = entity["type"] == "capture"
        capture = by_path.get(attrs.get("path")) if is_image else None
        if is_image and capture is None:
            continue  # the image is gone; the media listing is the authority
        comparison = ({"preview": pictures.get(str(attrs.get("preview") or "")),
                       "kept": kept.get(str(attrs.get("spec") or ""), [])}
                      if entity["type"] == "compare-session" else None)
        view = ({"kept": kept_views.get(str(attrs.get("spec") or ""), [])}
                if entity["type"] == horizon_views.TYPE else None)
        rows.append(
            _saved_row(
                case,
                entity,
                capture,
                (stated if entity["type"] == "place" else worked).get(entity["id"], 0),
                related.get(entity["id"], 0),
                comparison,
                view,
            )
        )
    # newest first, and within one second the later save wins — saving a place
    # and capturing it are one gesture, and they must not come back shuffled
    order = {row["id"]: i for i, row in enumerate(rows)}
    rows.sort(key=lambda r: (r["fetched_at"], order[r["id"]]), reverse=True)
    return rows


def _collected_files(items: list[dict[str, Any]]) -> set[str]:
    """The entities of the photos and videos the case collected, which the Media layer
    draws: never what the app made out of them (``links.PRODUCED_HERE``)."""
    return {
        str(item["entity_id"])
        for item in items
        if item.get("entity_id")
        and item.get("kind") in MAP_MEDIA_KINDS
        and (item.get("source") or {}).get("type") not in links.PRODUCED_HERE
    }


def behind_its_file(case: Case, entity: dict[str, Any], collected: set[str]) -> bool:
    """True for a place a proof filed that a collected file stands on.

    A proof files its point as a place so that the footage behind it has somewhere
    to stand (:func:`_state_point`), and the Media layer then draws that footage on
    the point. The place is how the file is placed, not something the analyst saved:
    listed or drawn, it would be the same point twice. It stays in the graph,
    named and moved through its proof.

    **Only a proof's own.** A place the analyst saved by hand stays in sight even when
    a proof concludes on it and a file stands on it: that one was saved to be seen.
    A proof with no footage (captures only, a sheet row) keeps its place in sight
    too, since nothing else would draw its point.
    """
    if entity.get("type") != "place":
        return False
    if (entity.get("provenance") or {}).get("by") not in POINT_ROADS:
        return False
    place_id = entity["id"]
    return any(
        link["to"] == place_id and link["type"] in PLACE_VERBS and link["from"] in collected
        for link in case.links_of(place_id)
    )


#: How many points one proof may state. A composition arguing fifteen positions is
#: a case rather than a proof, and the cap is what keeps a spec written by hand from
#: filing a hundred places on one save. Same number as ``PLACEMENT_LIMIT``, for the
#: same reason: past that a panel is a wall rather than a reading.
MAX_PROOF_POINTS = 15


def _typed_point(text: Any) -> dict[str, Any] | None:
    """One coordinate field read as a point, or None when it holds no point.

    The text comes back with it. A proof reopened has to show the analyst what
    they wrote, not a rendering of it: somebody who works in DMS typed DMS.
    """
    trimmed = str(text or "").strip()
    parsed = geo_engine.parse_coords(trimmed)
    return {"lat": parsed[0], "lon": parsed[1], "coords": trimmed} if parsed else None


def _stated_once(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """The single point a spec written before the list states.

    ``coordsText`` is what the analyst typed into the composer's coordinate field,
    in whatever format they use, and it wins: it is their own assertion, and it is
    the reason the field exists. ``coords`` is what the panels gave the proof,
    frozen at save — which is what keeps a proof on the map after the capture it
    was built from is deleted, since outputs outlive their sources (ONTOLOGY §3).

    Still the live reading for a sheet row and an import, which each state one
    point and have no reason to learn the list to say so.
    """
    point = _typed_point(spec.get("coordsText"))
    if point is None:
        coords = spec.get("coords")
        frozen = _point((coords or {}).get("lat"), (coords or {}).get("lon")) \
            if isinstance(coords, dict) else None
        # nothing was typed, so the row carries no text: the composer shows the
        # panels' own answer there and the reset arrow stays away, as it always has
        point = {**frozen, "coords": ""} if frozen else None
        if point is not None and isinstance(coords, dict) and coords.get("proposed") is True:
            point["proposed"] = True
    if point is None:
        return []
    return [{**point, "label": "", "pov": bool(spec.get("pov"))}]


def _mirror_broken(spec: dict[str, Any], entries: list[Any]) -> bool:
    """True when the single-point field says something the list does not.

    Only when the field is *there*: a spec holding a list and no ``coordsText`` was
    written by something that states them all, and has nothing to disagree with.
    """
    if "coordsText" not in spec:
        return False
    first = entries[0] if entries and isinstance(entries[0], dict) else {}
    return str(spec.get("coordsText") or "").strip() != str(first.get("coords") or "").strip()


def spec_points(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Every point a proof states, its conclusion first.

    **A proof shows more than one place more often than it shows one** — three
    impacts, a building and the camera that filmed it. Each is a point the analyst
    concluded on, and they are peers: the list is what they typed, in the order
    they typed it.

    **The first one is the conclusion.** It places the proof on the map, a post
    cites it, the export prints it — every surface that can carry only one answer
    reads that one. Nothing else about a point takes that rank, POV included: an
    analyst concluding on the camera moves it to the top themselves, and a list
    that reordered itself would take a coordinate out of a tweet without saying so.

    **``pov`` rides on the point, not on the proof**, because that is what it says:
    the material was recorded *there*. At most one point carries it — a camera
    stood in one place, and two would have one video recorded twice — so the first
    to claim it keeps it whatever a hand-written spec asked for.

    Text that reads as no point is skipped (prose in the field is a caption), and
    two entries a metre apart are one place, so the second is dropped rather than
    drawn as a second mark on the same roof.

    **``proposed`` marks a point nobody checked**: the middle of a capture the
    composer read off the panels, which the analyst chose to save before looking at
    it on the map. It rides along so the save can keep it off the case map. Absent
    means checked, so every spec written before it and every road that states its
    own point (a sheet row, an import) reads as the analyst's answer.

    A spec holding no list falls back to the single point it was written with
    (:func:`_stated_once`), so nothing has to be migrated and nothing that states
    one point has to learn the list.

    **The mirror is also a check.** ``coordsText`` and the first entry are written
    together and never drift (:func:`state_points`), so when they disagree the
    field was set by something that does not know the list — an older build, a
    route stating one point by hand — and what it says is the newer answer. The
    list is dropped rather than quietly outvoting the coordinates somebody typed.
    """
    entries = spec.get("points")
    points: list[dict[str, Any]] = []
    if isinstance(entries, list) and not _mirror_broken(spec, entries):
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            point = _typed_point(entry.get("coords"))
            if point is None:
                continue
            if entry.get("proposed") is True:
                point["proposed"] = True
            points.append(
                {
                    **point,
                    "label": str(entry.get("label") or "").strip(),
                    "pov": bool(entry.get("pov")),
                }
            )
    return _settled(points or _stated_once(spec))


def _settled(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per point, one POV at most, capped — whatever order they arrived in.

    A point written twice is one row, and it keeps the answer **either** line gave about
    the camera: dropped with the duplicate, a POV ticked on the second of two lines a
    metre apart was an assertion nothing in the graph carried, on a line the composer
    still showed it on.
    """
    kept: list[dict[str, Any]] = []
    at: dict[str, int] = {}
    pov_taken = False
    for point in points:
        key = coord_key(point["lat"], point["lon"])
        pov = point["pov"] and not pov_taken
        if key in at:
            if pov:
                kept[at[key]] = {**kept[at[key]], "pov": True}
                pov_taken = True
            continue
        at[key] = len(kept)
        kept.append({**point, "pov": pov})
        pov_taken = pov_taken or pov
        if len(kept) == MAX_PROOF_POINTS:
            break
    return kept


def _recorded_there(case: Case, place_id: str, material: set[str]) -> bool:
    """True when this proof's material says it was recorded at this point — POV, read off
    the graph rather than off a spec that never learned about the point.

    **Its own material.** Two proofs conclude on one place often enough, and somebody
    else's footage being recorded there says nothing about this composition: read on any
    media at all, a second proof's clip ticked POV on a row of this one, and the next save
    wrote `located-at` onto footage that had never claimed it.
    """
    for link in case.links_of(place_id):
        if link["to"] == place_id and link["type"] == links.LOCATED_AT:
            if link["from"] not in material:
                continue
            source = case.get_entity(link["from"])
            if source is not None and source["type"] == "media":
                return True
    return False


def _adopted_points(
    case: Case,
    proof_id: str,
    held: set[str],
    incident: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Points filed for this proof by a road that never wrote its composition.

    A sheet row does exactly that (``api/sheetproofs._added_point``): the binder's
    cross-border shape is one picture and two lines, so the second line's point
    joins the proof under the sheet's own provenance rather than composing the
    picture twice. The graph then holds a point the spec never learned, and a
    composer opening on one row while the map draws two is the proof saying two
    different things.

    ``held`` is what the spec already states, and skipping those early is what
    keeps the common case cheap: every proof points at its own places, so without
    it the index would read the POV of every point it already knows about.

    A place named by its own coordinates is unnamed — that label is what a place
    with nothing else to say gets — so it arrives as a point with no name.

    The proof's chain is read once, and only when there is an adopted point to read it
    for: POV is a question about this composition's own footage
    (:func:`_recorded_there`), and every other proof answers it without a query.
    """
    found: list[tuple[str, dict[str, Any]]] = []
    for link in incident if incident is not None else case.links_of(proof_id):
        if link["from"] != proof_id or link["type"] not in PLACE_VERBS:
            continue
        place = case.get_entity(link["to"])
        if place is None or place.get("type") != "place":
            continue
        attrs = place.get("attrs") or {}
        point = _point(attrs.get("lat"), attrs.get("lon"))
        if point is None or coord_key(point["lat"], point["lon"]) in held:
            continue
        label = str(place.get("label") or "").strip()
        if label == coords_label(point["lat"], point["lon"]):
            label = ""
        found.append((
            place["id"],
            {
                **point,
                "coords": coords_label(point["lat"], point["lon"], "dd"),
                "label": label,
            },
        ))
    if not found:
        return []
    material = {entity["id"] for entity in _material_of(case, proof_id)}
    return [
        {**point, "pov": _recorded_there(case, place_id, material)}
        for place_id, point in found
    ]


def proof_points(
    case: Case,
    proof_id: str,
    stated: list[dict[str, Any]],
    incident: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Every point a proof concludes on: what it states, then what was filed for it.

    ``stated`` is :func:`spec_points` — the analyst's own list, and the authority
    on order, so the conclusion stays the conclusion. What another road filed
    follows, and only where the list does not already hold that point.

    Every surface that asks what a proof concludes on reads this one: the map rows,
    the composer opening the proof, the placement walk. Reading only the spec left
    the composer showing one row for a proof the map drew twice.
    """
    held = {coord_key(one["lat"], one["lon"]) for one in stated}
    return _settled([*stated, *_adopted_points(case, proof_id, held, incident)])


def open_spec(case: Case, proof_id: str, spec: dict[str, Any]) -> dict[str, Any]:
    """The spec a proof reopens on, holding every point it concludes on.

    Untouched when the spec already states them all, which is every proof but the
    one a sheet row filed a second point for — reopening must not rewrite what the
    analyst wrote, down to the format they typed it in.

    When there *is* more to show, the rows are materialised: a point with no text
    is the panels answering for the proof, and that answer has to become the
    conclusion in writing before another point can sit under it. Same rule as the
    composer's own `+`.
    """
    stated = spec_points(spec)
    merged = proof_points(case, proof_id, stated)
    if len(merged) <= len(stated):
        return spec
    return state_points(spec, [
        {**one, "coords": one["coords"] or coords_label(one["lat"], one["lon"], "dd")}
        for one in merged
    ])


def state_points(spec: dict[str, Any], entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Write what a proof states into its spec: the list, and the mirror of it.

    **One place writes a point, on both sides at once**, so a spec on disk never
    carries the two saying different things. Setting ``coordsText`` alone on a proof
    that holds a list leaves a contradiction behind, and while the read resolves it
    the right way (:func:`spec_points`), a file nobody can read twice the same way
    is not a file to write. Everything that states a point for a proof it did not
    compose comes through here.

    **The mirror is not a leftover.** A case bundle travels between installations
    and the binaries are versioned, so a build older than the list has to find the
    conclusion where it has always been rather than open a proof with no point.
    It carries the first point, which is the one such a build could hold anyway.
    """
    points: list[dict[str, Any]] = []
    for entry in entries:
        coords = str(entry.get("coords") or "").strip()
        if not coords:
            continue
        point: dict[str, Any] = {"coords": coords}
        label = str(entry.get("label") or "").strip()
        if label:
            point["label"] = label
        if entry.get("pov"):
            point["pov"] = True
        if entry.get("proposed") is True:
            point["proposed"] = True
        points.append(point)
    spec["points"] = points
    first = points[0] if points else {}
    spec["coordsText"] = first.get("coords", "")
    spec["pov"] = bool(first.get("pov"))
    return spec


def _at(lat: Any, lon: Any) -> tuple[float, float] | None:
    """One point rounded to about a metre — the precision the map groups marks at."""
    try:
        return (round(float(lat), 5), round(float(lon), 5))
    except (TypeError, ValueError):
        return None


def _located(attrs: dict[str, Any]) -> bool:
    """True once this entity's geography came back with a country."""
    geo = attrs.get("geo")
    return isinstance(geo, dict) and geo.get("state") == "ok"


def _geo_by_point(
    entities: list[dict[str, Any]],
) -> dict[tuple[float, float], dict[str, Any]]:
    """The attrs of each point these entities stand on, a located one winning."""
    found: dict[tuple[float, float], dict[str, Any]] = {}
    for place in entities:
        attrs = place.get("attrs") or {}
        key = _at(attrs.get("lat"), attrs.get("lon"))
        if key is not None and not _located(found.get(key) or {}):
            found[key] = attrs
    return found


#: What the Media position draws: photographs and footage. Audio has a place it was
#: recorded but nothing to look at beside the imagery, and a document has neither.
MAP_MEDIA_KINDS = ("image", "video")


@one_reading
def media_index(case: Case) -> list[dict[str, Any]]:
    """Located images and videos as map rows, newest first — one row per point.

    A file holds no coordinates (ONTOLOGY §2), so where it stands is read off the
    graph, by every road that says it:

    - a ``located-at`` or ``depicts`` edge to a place: stated in Details, posed on a
      proof's material by the point the proof concludes on, or proposed by
      enrichment from the file's own GPS;
    - the derivation chain (:func:`placements`), which puts a video where the proof
      that composed a frame of it stands.

    One file can stand in several places — recorded from a rooftop, showing the
    crossroads below — and each is a row, as each of a proof's points is. Roads
    that agree on a point are one row that keeps every one of them, so the map
    never draws one file twice on the same metre.

    **Only material the case collected.** What the app produced out of that
    material — a frame cut in Inspect, a capture, a screenshot, a rendered
    comparison — is working material, and it stands where the thing it was made
    from already stands: a layer drawing both marks one spot twice and buries the
    footage under the frames taken out of it. The set is the Media Library's own
    (``links.PRODUCED_HERE``), so both surfaces answer "what did I bring in" the
    same way, and the captures are read in Saved work where they belong.

    Only files touching a place or a chain edge are walked. The rest cannot be
    placed, and one grouped count finds them rather than a walk per file.

    Lazy like the proofs index: read when the Media position is opened.
    """
    unrelated = [
        *(verb.type for verb in links.RELATION_TYPES if verb.type not in PLACE_VERBS),
        links.MENTIONS,
        links.SAME_IMAGE_AS,
        *links.CLAIM_CONNECTION_TYPES,
    ]
    linked = case.count_incident_links(exclude_types=unrelated)
    saved = saved_entities(case)
    places = {entity["id"]: entity for entity in saved if entity["type"] == "place"}
    geo = _geo_by_point(saved)
    proofs = {entity["id"]: entity for entity in _page_all(case, ["proof"])}

    rows: list[dict[str, Any]] = []
    for item in case.list_media_items():
        entity_id = item.get("entity_id")
        if (
            not entity_id
            or not linked.get(entity_id)
            or (item.get("source") or {}).get("type") in links.PRODUCED_HERE
            or item.get("kind") not in MAP_MEDIA_KINDS
        ):
            continue
        incident = case.links_of(entity_id)
        spots = media_spots(case, entity_id, incident=incident, places=places)
        if not spots:
            continue
        for spot in spots:
            for road in spot["roads"]:
                if road.get("id") in proofs:
                    road["name"] = _proof_name(proofs[road["id"]])
        # the proofs built straight on this file, offered wherever it stands: the
        # one that placed a row is listed first on that row
        composed = [
            proofs[link["from"]]
            for link in incident
            if link["type"] == links.DERIVED_FROM
            and link["to"] == entity_id
            and link["from"] in proofs
        ]
        rows.extend(_media_row(case, item, spot, geo, composed) for spot in spots)
    rows.sort(key=lambda r: r["fetched_at"], reverse=True)
    return rows


def media_spots(
    case: Case,
    entity_id: str,
    *,
    incident: list[dict[str, Any]] | None = None,
    places: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Every point one file stands on, each with the roads that put it there.

    The roads are the ones :func:`media_index` names: a ``located-at`` or
    ``depicts`` edge to a place, and the derivation chain. A road a tool only
    proposed says ``"suggested"``. The index hands over the file's edges and the
    case's places, read once for the whole library; alone, they are read here.
    """
    if incident is None:
        incident = case.links_of(entity_id)
    spots: dict[tuple[float, float], dict[str, Any]] = {}
    for link in incident:
        if link["from"] != entity_id or link["type"] not in PLACE_VERBS:
            continue
        place = places.get(link["to"]) if places is not None else case.get_entity(link["to"])
        if place is None or place.get("type") != "place":
            continue
        attrs = place.get("attrs") or {}
        point = _point(attrs.get("lat"), attrs.get("lon"))
        if point is None:
            continue
        _stand(spots, point, {"type": link["type"], "status": road_status(link, place)})
    # A file with no chain edge derives from nothing and nothing derives from
    # it, so the walk could only come back empty: the edges are already read
    # here, and asking anyway is two queries per file on a whole library.
    walked = (
        placements(case, entity_id)
        if any(link["type"] in links.CHAIN_TYPES for link in incident)
        else None
    )
    for point in (walked or {}).get("points", []):
        via = point.get("via") or {}
        _stand(spots, point, {
            "type": via.get("type"),
            "id": via.get("id"),
            "title": via.get("label") or "",
            "status": "confirmed",
        })
    return list(spots.values())


def road_status(link: dict[str, Any], place: dict[str, Any]) -> str:
    """Whether an edge to a place is the analyst's: ``"suggested"`` while a tool only
    proposed the edge or the place, ``"confirmed"`` otherwise. The Notebook's
    ``placeOf`` reads an edge the same way (`lib/noteHere.svelte.js`)."""
    proposed = "suggested" in (
        (link.get("provenance") or {}).get("status"),
        (place.get("provenance") or {}).get("status"),
    )
    return "suggested" if proposed else "confirmed"


def is_confirmed(spot: dict[str, Any]) -> bool:
    """A point stands confirmed once one road to it is the analyst's: a file placed
    only by what a tool proposed is a proposal."""
    return any(road.get("status") != "suggested" for road in spot.get("roads", []))


def confirmed_spots(
    case: Case,
    entity_id: str,
    *,
    incident: list[dict[str, Any]] | None = None,
    places: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """The points :func:`media_spots` puts one entity on that are the analyst's."""
    return [
        spot
        for spot in media_spots(case, entity_id, incident=incident, places=places)
        if is_confirmed(spot)
    ]


def _proof_name(entity: dict[str, Any]) -> str:
    """The name the composer reopens a proof by: its spec file's stem."""
    spec = str((entity.get("attrs") or {}).get("spec") or "")
    return spec.rsplit("/", 1)[-1].removesuffix(".json")


def _stand(
    spots: dict[tuple[float, float], dict[str, Any]],
    point: dict[str, Any],
    road: dict[str, Any],
) -> None:
    """File one road to a point, merging it with any road already at that metre."""
    key = _at(point["lat"], point["lon"])
    if key is None:
        return
    spot = spots.setdefault(key, {"lat": point["lat"], "lon": point["lon"], "roads": []})
    if road not in spot["roads"]:
        spot["roads"].append(road)


def _media_row(
    case: Case,
    item: dict[str, Any],
    spot: dict[str, Any],
    geo_at: dict[tuple[float, float], dict[str, Any]],
    composed: list[dict[str, Any]],
) -> dict[str, Any]:
    lat, lon = spot["lat"], spot["lon"]
    key = _at(lat, lon)
    here = (geo_at.get(key) if key else None) or {}
    geo = here.get("geo") if isinstance(here.get("geo"), dict) else None
    thumbnail = item.get("thumbnail")
    if thumbnail and not case.resolve_inside(str(thumbnail)).exists():
        thumbnail = None  # evicted by the budget: the row falls back to its glyph
    linked_proofs: list[dict[str, Any]] = []
    for road in spot["roads"]:
        if road.get("name"):
            linked_proofs.append({"id": road["id"], "name": road["name"], "title": road["title"]})
    for proof in composed:
        if all(known["id"] != proof["id"] for known in linked_proofs):
            linked_proofs.append({
                "id": proof["id"],
                "name": _proof_name(proof),
                "title": proof.get("label") or "",
            })
    return {
        "id": item["entity_id"],
        "key": f"{item['entity_id']}@{lat},{lon}",
        "kind": "media",
        "media_kind": item.get("kind"),
        "title": item.get("title") or item.get("filename") or "",
        "folder": item.get("folder") or "",
        "notes": item.get("notes") or "",
        "path": item.get("path"),
        "thumbnail": thumbnail,
        "lat": lat,
        "lon": lon,
        "geo": geo,
        "continent": continents.continent_for((geo or {}).get("country_code"), lat, lon),
        "country_en": countries.name_for((geo or {}).get("country_code")),
        "fetched_at": _utc_stamp(item.get("added_at")),
        # a file placed only by what a tool proposed reads as a proposal; one road
        # the analyst stands behind is enough to make the point theirs
        "status": "confirmed" if is_confirmed(spot) else "suggested",
        "roads": spot["roads"],
        "linked_proofs": linked_proofs,
    }


# -- placement: where the chain puts an entity (ONTOLOGY §3) ----------------------
#
# The chain is read backwards as geography: a proof with no point of its own stands
# at the point of every capture it composes, one hop back. This walks the same edges
# in both directions and further, because
# the artifact holding the point is rarely the one being read: a video reaches its
# capture through a proof that composed a frame of it, three hops away through a
# shared descendant. That V is what the geolocation gesture actually looks like —
# putting a frame beside a satellite view *is* the assertion they are one place.

#: How far a placement walk travels over chain edges. A note sits three hops above a
#: capture (note → post → proof → capture) and a video three below one
#: (video ← frame ← proof → capture), so four covers every shape `CHAIN_ENDPOINTS`
#: declares with one hop to spare.
PLACEMENT_DEPTH = 4
#: Entities one walk may read, whatever the depth would allow. A video cut into forty
#: frames across ten proofs must not turn opening a panel into a graph scan.
PLACEMENT_NODES = 200
#: Points one entity reports. Fifteen distinct placements is a case already
#: contradicting itself; past that the panel is a wall rather than a reading.
PLACEMENT_LIMIT = 15
#: The types a point travels *through*: the material itself, and the proof composed
#: from it. Everything else in the chain is a document that **collects** files rather
#: than one the pixels pass through — a post publishing two clips, a note citing
#: three, an Inspect session holding a morning's work. Two videos in one post were
#: published together, which says nothing about where either was filmed, so walking
#: through it put each on the other's geolocation and the map counted two.
#:
#: Nothing is lost by stopping there: the two types that carry a point inside a chain
#: are the capture and the proof (:func:`_entity_points`), and both are on this list.
PLACEMENT_THROUGH = ("media", "capture", "proof")


def _point(lat: Any, lon: Any) -> dict[str, float] | None:
    if lat is None or lon is None:
        return None
    try:
        return {"lat": float(lat), "lon": float(lon)}
    except (TypeError, ValueError):
        return None


def _entity_points(case: Case, entity: dict[str, Any]) -> list[dict[str, Any]]:
    """The points this entity carries itself, or nothing if it carries none.

    Two types hold them inside a chain. A ``capture`` records the one marker it was
    taken at. A ``proof`` states its own through the composer, and ``spec_points``
    is what decides which: what the analyst typed wins over what the panels froze,
    and a proof arguing three impacts reports all three. Reading them here is what
    keeps a video from reporting a capture's raw point while the proof beside it
    shows the corrected one — and what makes the footage behind a three-point proof
    answer for all three rather than for its conclusion alone.
    """
    attrs = entity.get("attrs") or {}
    if entity.get("type") == "capture":
        point = _point(attrs.get("lat"), attrs.get("lon"))
        return [point] if point is not None else []
    if entity.get("type") != "proof":
        return []
    spec_rel = attrs.get("spec")
    if not isinstance(spec_rel, str) or not spec_rel:
        return []
    try:
        spec = json.loads(case.resolve_inside(spec_rel).read_text(encoding="utf-8"))
    except (OSError, ValueError, CaseError):
        return []  # a spec deleted or half-written places nothing
    stated = spec_points(spec) if isinstance(spec, dict) else []
    return proof_points(case, entity["id"], stated)


def _filed_at(entity: dict[str, Any]) -> str:
    return str((entity.get("provenance") or {}).get("at") or "")


def placements(
    case: Case, entity_id: str, *, limit: int | None = None
) -> dict[str, Any] | None:
    """Where the derivation chain puts one entity, nearest placement first.

    Breadth-first over ``derived-from``/``depends-on`` in both directions, so the
    artifact that placed this one is found however far round the V it sits. Each
    point comes back with the entity it was read off — the *via* the panel names —
    and the entity's own point comes back with none, because nothing placed it.

    **An artifact that carries a point is where the walk stops.** A proof that states
    where it is answers with its own points, rather than also reporting the panels it
    overrode, and a panel that listed both would contradict itself about one proof.
    Stopping there is also what keeps a video to its own argument: the capture behind
    its proof is reached, the second proof that happens to reuse that capture is not.

    **And the walk only crosses material** (:data:`PLACEMENT_THROUGH`). A post that
    published two clips, a note citing three, an Inspect session holding a morning's
    work: the chain runs through them, but being collected together says nothing
    about where either file was filmed. Crossed anyway, each clip landed on the
    other's geolocation and the map drew two.

    Points are deduplicated on the exact pair, never on a rounded one: two captures
    of the same roof are metres apart, and merging them would assert they are one
    place, which is the analyst's call and not a rounding. The nearest hop wins a
    repeated point, and the most recently filed artifact wins inside one hop.

    A ``capture`` reports nothing at all. Its point is its own, written at the save
    and already read under Info, so listing it here would show one datum twice in one
    panel for the single type that never derived it.

    Returns ``None`` when the entity is gone.
    """
    root = case.get_entity(entity_id)
    if root is None:
        return None
    if root.get("type") == "capture":
        return {"points": [], "truncated": False}

    cap = PLACEMENT_LIMIT if limit is None else limit
    found: dict[tuple[float, float], dict[str, Any]] = {}
    seen: set[str] = {entity_id}
    frontier = [root]
    reads = 1
    truncated = False
    for depth in range(PLACEMENT_DEPTH + 1):
        if not frontier:
            break
        # newest first inside one hop: when two artifacts state the same point, the
        # freshest reading is the one worth attributing it to
        frontier.sort(key=_filed_at, reverse=True)
        neighbours: list[str] = []
        for node in frontier:
            carried = _entity_points(case, node)
            if carried:
                for point in carried:
                    key = (point["lat"], point["lon"])
                    if key in found:  # a nearer artifact already stands here
                        continue
                    if len(found) >= cap:
                        truncated = True
                        break
                    found[key] = {
                        "lat": point["lat"],
                        "lon": point["lon"],
                        "depth": depth,
                        "via": None
                        if node["id"] == entity_id
                        else {
                            "id": node["id"],
                            "type": node.get("type"),
                            "label": node.get("label"),
                        },
                    }
                continue  # this artifact is the placement; what it was made from is not
            if depth == PLACEMENT_DEPTH:
                continue
            if node["id"] != entity_id and node.get("type") not in PLACEMENT_THROUGH:
                continue  # a document collects files; it does not carry a point across them
            for link in case.links_of(node["id"]):
                if link["type"] not in links.CHAIN_TYPES:
                    continue
                other = link["to"] if link["from"] == node["id"] else link["from"]
                if other in seen:
                    continue
                seen.add(other)
                neighbours.append(other)
        nxt: list[dict[str, Any]] = []
        for other_id in neighbours:
            if reads >= PLACEMENT_NODES:
                truncated = True  # the walk stopped short, so the list may be partial
                break
            neighbour = case.get_entity(other_id)
            reads += 1
            if neighbour is not None:
                nxt.append(neighbour)
        frontier = nxt
    return {"points": list(found.values()), "truncated": truncated}


def is_unlocated(entity: dict[str, Any]) -> bool:
    """True when geography was never resolved for this entity, or the lookup
    failed. ``nocoords``/``nocountry``/``ok`` are settled and never retried."""
    geo = (entity.get("attrs") or {}).get("geo")
    if not isinstance(geo, dict):
        return True
    return geo.get("state") == "failed"


def unlocated_entities(case: Case, limit: int | None = None) -> list[dict[str, Any]]:
    """Saved entities still waiting on a country, oldest first.

    Oldest first so a long backfill works forward through the case's history
    and the analyst watches the tree fill from the top. ``limit`` caps the
    batch; None counts the whole backlog.
    """
    found = [e for e in saved_entities(case) if is_unlocated(e)]
    return found if limit is None else found[:limit]


def resolve_geo(case: Case, entity_id: str, lat: Any, lon: Any, timeout: float = 8) -> None:
    """Look up one saved item's geography and file it. Never raises.

    The entity is already written by the time this runs, so a failed or slow
    lookup can only leave ``state: failed`` behind for a later Locate pass — it
    can never turn a filed capture into an error the analyst sees.
    """
    if lat is None or lon is None:
        set_geo(case, entity_id, {"state": "nocoords"})
        return
    set_geo(case, entity_id, geo_engine.locate_point(float(lat), float(lon), timeout))


def set_geo(case: Case, entity_id: str, geo: dict[str, Any]) -> None:
    """File a geography verdict on an entity, leaving every other attr alone.

    Tolerant of a vanished entity: the lookup that produced ``geo`` runs after
    the response was sent, and the item may have been deleted meanwhile.
    """
    try:
        case.update_entity(entity_id, {"attrs": {"geo": geo}})
    except Exception:
        pass
