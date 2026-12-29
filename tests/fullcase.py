"""One case holding an artifact from every tool, built through the real API.

The gates that keep the trash and the bundle honest all need the same thing: a
case that actually contains what a case can contain. Building it once, through
the endpoints the app itself serves, is what makes those gates cheap — a new
tool adds its artifact here and the gates cover it for free.

Nothing is written by hand. If a tool changes where it files its work, this
fixture changes with it, and the gates read the result rather than a
hand-maintained list of paths.

Standard library plus Pillow, and it lives under ``tests/`` so hatchling never
packages it into the wheel or the frozen binaries.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image
from jobwait import WAIT
from azimut import layout


def _png(size: tuple[int, int] = (80, 60), color: tuple[int, int, int] = (120, 60, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def _kml() -> bytes:
    """A small KML with one folder, which is one legend category and two marks.

    Its mark points at an icon beside it, so the KMZ below has pictograms of its
    own to compose — which is what puts a `.icons` companion in the full case
    without any gate needing the network.
    """
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Checkpoints</name>'
        '<Style id="red"><IconStyle><color>ff0000ff</color>'
        "<Icon><href>images/gate.png</href></Icon>"
        '<hotSpot x="0.5" xunits="fraction" y="0" yunits="fraction"/>'
        "</IconStyle></Style>"
        "<Folder><name>Roadblocks</name>"
        "<Placemark><name>North gate</name><styleUrl>#red</styleUrl>"
        "<Point><coordinates>2.3522,48.8566,0</coordinates></Point></Placemark>"
        "<Placemark><name>Riverside</name>"
        "<LineString><coordinates>2.30,48.85 2.32,48.86</coordinates></LineString>"
        "</Placemark></Folder></Document></kml>"
    ).encode()


def _kmz() -> bytes:
    """The same map, zipped with the icon it names. The whole of a layer's
    pictograms without a byte leaving the machine."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("doc.kml", _kml())
        archive.writestr("images/gate.png", _png((24, 24), (255, 255, 255)))
    return buf.getvalue()


@dataclass
class FullCase:
    """What was planted, so a gate can name it rather than rediscover it."""

    case_id: str
    photo: str = ""
    piece: str = ""
    collage: str = ""  # the exported picture, which is media
    collage_doc: str = ""  # the layout it was exported from
    collage_thumb: str = ""  # the layout's preview, which travels with it
    capture: str = ""
    session: str = ""  # the photo's Inspect work
    compare_session: str = ""
    compare_image: str = ""  # the session's render, a media working file
    compare_pair: str = ""  # a still kept for a note with its two sides, which it is derived from
    compare_sides: tuple[str, ...] = ()  # those two sides, working files of their own
    horizon_view: str = ""  # a saved Horizon view, matched on the photo
    horizon_thumb: str = ""  # its preview, which travels with it
    horizon_find: str = ""  # a search for where the photo was taken, run to its end
    horizon_work: str = ""  # the work on Horizon's bench, kept so a reload brings it back
    landmark_search: str = ""  # a Landmarks search: the photo's clues, its area, the best places
    library: str = ""  # a library: the note shelved by hand, and a shelf following its folder
    map_plate: str = ""  # a page laid out round a map of the case
    map_plate_thumb: str = ""  # its preview, which travels with it
    map_plate_figure: str = ""  # a page of it filed in the case for a note: media that names its plate
    wall: str = ""  # a wall: cards, forces and a family, each by the case's own ids
    wall_thumb: str = ""  # its preview, which travels with it
    wall_figure: str = ""  # a picture of it filed in the case for a note: media that names its wall
    reading_figure: str = ""  # a Timeline reading filed as a picture, naming the snapshot that froze it
    reading_snapshot_id: str = ""  # that snapshot, stored with the case
    analyzer_zones: str = ""
    analyzer_area: str = ""
    analyzer_followup: str = ""
    analyzer_run: str = ""
    proof: str = ""
    proof_asset: str = ""
    post_clip: str = ""  # the clip cut for the proof's post, which its scene keeps
    osa_event: str = ""  # a geolocation imported in OSA onto the photo, as leads on its scene
    osa_picture: str = ""  # their proof picture, kept with the photo's work
    published_proof: str = ""  # a proof imported as published: its picture is the proof
    published_asset: str = ""  # that picture, kept in the proof's assets folder
    draft: str = ""
    thread_draft: str = ""  # a video thread: made from its video, naming its contact sheet and clip
    thread_sheet: str = ""  # that sheet, a picture filed in Media
    thread_map: str = ""  # its recap map, a picture filed in Media the same way
    thread_animation: str = ""  # that map animated, a video filed beside it
    note_id: str = ""
    note: str = ""  # its case-relative path
    note_edition: str = ""  # the folder keeping the public text its HTML export printed
    map_note_id: str = ""  # a note holding a map: it names a layer, a plate and its ground
    map_note: str = ""
    wall_picture_id: str = ""  # a picture the map note's picture wall shows, named by its id alone
    social_post_id: str = ""  # someone's post kept for a note: its record and its owned pictures
    social_post: str = ""
    social_post_files: str = ""  # its author's profile picture, which travels with it
    social_picture: str = ""  # the picture it shows, filed as media of its own
    post_note_id: str = ""  # a note drawing that post
    sheet_id: str = ""
    sheet: str = ""  # the CSV, which is the sheet
    sheet_meta: str = ""  # the sidecar beside it
    place_id: str = ""
    grid: str = ""
    layer_id: str = ""
    editable_layer_id: str = ""
    editable_layer: str = ""
    layer: str = ""  # the spec, which is what the entity points at
    layer_snapshot: str = ""  # the bytes as received, which travel with it
    layer_icons: str = ""  # the source's own pictograms, which travel too
    layer_cache: str = ""  # the parsed copy, which does not
    person_id: str = ""
    org_id: str = ""
    unit_id: str = ""  # a battalion whose brigade, leader, base, name and losses are dated statements
    entity_photo_id: str = ""
    entity_photo: str = ""
    entity_photo_thumb: str = ""
    account_id: str = ""
    network_id: str = ""
    vessel_id: str = ""
    structure_id: str = ""
    model_id: str = ""
    bookmark_id: str = ""
    publication_id: str = ""
    claim_id: str = ""
    counted_id: str = ""  # the statement that counts a model rather than objects
    pinned_id: str = ""  # a node placed by hand on the graph canvas
    analysis_view_id: str = ""  # a named Board reading stored with the case
    timeline_view_id: str = ""  # a named Timeline reading stored with the case
    entity_types: set[str] = field(default_factory=set)


def _plant_published_proof(client, case_id: str, full: FullCase) -> None:
    """A proof imported as published: no panel, its picture kept in its assets folder,
    and a mark drawn over it. Left out of a case standing for a release before it."""
    published_picture = _png(size=(48, 32), color=(40, 120, 200))
    published_name = f"{hashlib.sha256(published_picture).hexdigest()[:16]}.png"
    published = client.post(
        f"/api/cases/{case_id}/proofs",
        json={
            "title": "Published proof",
            "spec": {
                "ink": "page",
                "panels": [],
                "pastes": [],
                "published": [{"id": "u0", "asset": published_name, "natural": [48, 32],
                               "url": "https://example.org/post/1"}],
                # a mark drawn over someone else's picture
                "shapes": [{"id": "s1", "panel": "u0", "kind": "rect", "color": "#ff5252",
                            "x": 4, "y": 4, "w": 20, "h": 12}],
            },
            "png_base64": base64.b64encode(_png(size=(48, 32))).decode(),
            "assets": [{"name": published_name, "data": base64.b64encode(published_picture).decode()}],
        },
    )
    assert published.status_code == 200, published.text
    full.published_proof = published.json()["spec_path"]
    full.published_asset = f"{layout.proof_assets_rel(published.json()['name'])}/{published_name}"


def build_full_case(
    client, name: str = "Full case", *, subject_changes: bool = True, personal_layers: bool = True,
    horizon_find: bool = True,
    published_proof: bool = True,
    landmark_search: bool = True,
) -> FullCase:
    """Fill one case through every tool that files an artifact.

    Returns once the background queue is idle, so a caller can move or delete the
    case directory without racing an enrichment or a thumbnail write.
    """
    from azimut.engine import workqueue

    case_id = client.post("/api/cases", json={"name": name}).json()["id"]
    full = FullCase(case_id=case_id)

    # A plugin's own folder in the case: no entity owns it, and the bundle leaves it behind.
    from azimut import plugins

    (plugins.PluginHost("scout").case_dir(case_id) / "memory.md").write_text("Seen: a ridge.\n", encoding="utf-8")

    # Checklists are manifest metadata, with no graph entity or owned files.
    response = client.put(f"/api/cases/{case_id}/todos", json={
        "revision": 0,
        "lists": [{"id": "checks", "name": "Checks", "tasks": [
            {"id": "source", "text": "Verify source", "done": True},
        ]}],
    })
    assert response.status_code == 200, response.text

    # -- media: two uploads, and a collage composed from both ----------------
    def upload(filename: str, data: bytes) -> str:
        res = client.post(
            f"/api/cases/{case_id}/media/upload",
            files={"file": (filename, io.BytesIO(data), "image/png")},
        )
        assert res.status_code == 200, res.text
        return res.json()["item"]["path"]

    full.photo = upload("photo.png", _png(color=(10, 20, 30)))
    full.piece = upload("piece.png", _png(color=(200, 100, 50), size=(60, 60)))

    collage = client.post(
        f"/api/cases/{case_id}/inspect/compose",
        json={
            "width": 200,
            "height": 120,
            "nodes": [
                {"src": {"path": full.photo},
                 "quad": [[5, 5], [95, 5], [95, 110], [5, 110]]},
                {"src": {"path": full.piece},
                 "quad": [[105, 5], [195, 5], [195, 110], [105, 110]]},
            ],
            "label": "Collage",
        },
    )
    assert collage.status_code == 200, collage.text
    full.collage = collage.json()["item"]["path"]

    # -- inspect work: the photo's edits (depends-on) --------------------------
    work = client.put(
        f"/api/cases/{case_id}/inspect/work",
        json={
            "path": full.photo,
            "spec": {"frames": [{
                "id": "fr_1", "path": full.photo, "time": None,
                "adjust": {"brightness": 1.2}, "crop": {"x": 0.1, "y": 0.1, "w": 0.5, "h": 0.5},
            }], "marks": [{"id": "mk_1", "time": 1.5, "label": "Plate visible"}],
                "scenes": [{"id": "sc_1", "start": 1.0, "end": 2.5, "label": "Bridge?"}]},
        },
    )
    assert work.status_code == 200, work.text
    full.session = f".inspect/{work.json()['name']}.json"

    # -- capture: a screenshot, which needs no network, taken while the photo's
    #    scene is being geolocated, so the scene gathers it --------------------
    geolocating = client.put(f"/api/cases/{case_id}/geolocating", json={"video": full.photo, "draft": "sc_1"})
    assert geolocating.status_code == 200, geolocating.text
    client.put("/api/settings/keys", json={"google_js": "AIza.js"})
    shot = client.post(
        f"/api/cases/{case_id}/satellite/screenshot",
        files={"image": ("shot.png", _png(color=(40, 80, 40)), "image/png")},
        data={"lat": "48.8584", "lon": "2.2945", "zoom": "18",
              "provider": "google-js", "bearing": "45"},
    )
    assert shot.status_code == 200, shot.text
    assert shot.json()["scene"]["id"] == "sc_1", shot.text
    # and a lead dropped for it, kept on the scene in the work
    lead = client.post(f"/api/cases/{case_id}/geolocating/leads", json={"lat": 48.8586, "lon": 2.2947})
    assert lead.status_code == 200, lead.text
    assert client.delete(f"/api/cases/{case_id}/geolocating").json() == {"ended": True}
    full.capture = client.get(f"/api/cases/{case_id}/satellite").json()[0]["path"]

    # -- a geolocation imported in OSA: leads on a scene of the photo, the event kept on
    #    it word for word and their proof picture kept with the photo's work ----------
    osa_picture = _png(color=(0, 90, 160), size=(30, 20))
    full.osa_event = "4f1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f70"
    osa_source = {"id": "9b2d7e1a-3c4f-4a5b-8c6d-7e8f9a0b1c2d",
                  "media": {"sha256": hashlib.sha256(_png(color=(10, 20, 30))).hexdigest(), "mime": "image/png"}}
    osa_document = {
        "$schema": "https://open-geolocation.org/osa/schemas/0.5.0/document.schema.json",
        "producer": {"tool": "example", "version": "1.0"}, "created_at": "2026-11-05T10:00:00Z",
        "events": [{
            "id": full.osa_event, "title": "Depot", "location": {"lat": 48.5, "lng": 35.0},
            "sources": [{"id": osa_source["id"], "role": "direct"}], "authors": [{"name": "analyst_a"}],
            "proof": {"points": [{"lat": 48.51, "lng": 35.01, "role": "landmark", "label": "Tower"}],
                      "media": [{"sha256": hashlib.sha256(osa_picture).hexdigest(), "mime": "image/png"}]},
            "x:kept": True,
        }],
        "sources": [osa_source],
    }
    package = io.BytesIO()
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("document.osa.json", json.dumps(osa_document))
        archive.writestr(f"files/{hashlib.sha256(osa_picture).hexdigest()}.png", osa_picture)
    staged = client.post(
        f"/api/cases/{case_id}/osa-imports", files={"file": ("feed.osa.zip", package.getvalue(), "application/zip")}
    )
    assert staged.status_code == 200, staged.text
    landed = client.post(
        f"/api/cases/{case_id}/osa-imports/{staged.json()['token']}/commit", json={"events": [full.osa_event]}
    )
    assert landed.status_code == 200 and landed.json()["landed"], landed.text
    kept = client.get(f"/api/cases/{case_id}/inspect/work", params={"path": full.photo}).json()["work"]
    [osa_name] = [p for s in kept["spec"]["scenes"] for r in s.get("osa") or [] for p in r["pictures"] if p]
    full.osa_picture = f".inspect/{kept['name']}.osa/{osa_name}"

    # -- a collage layout: pieces from both uploads, its own document ---------
    layout_doc = client.post(
        f"/api/cases/{case_id}/collages",
        json={
            "title": "Harbour strip",
            "spec": {"width": 400, "height": 200, "nodes": [
                {"id": "nd_1", "save": {"path": full.photo, "time": None, "ops": []},
                 "w": 80, "h": 60, "quad": [[0, 0], [80, 0], [80, 60], [0, 60]]},
                {"id": "nd_2", "save": {"path": full.piece, "time": None, "ops": []},
                 "w": 60, "h": 60, "quad": [[90, 0], [150, 0], [150, 60], [90, 60]]},
            ], "clip": {"x": 0, "y": 0, "w": 150, "h": 50}},
        },
    )
    assert layout_doc.status_code == 200, layout_doc.text
    full.collage_doc = f".collages/{layout_doc.json()['name']}.json"
    preview = client.put(
        f"/api/cases/{case_id}/collages/{layout_doc.json()['name']}/thumb",
        files={"file": ("preview.png", io.BytesIO(_png((160, 80))), "image/png")},
    )
    assert preview.status_code == 200, preview.text
    full.collage_thumb = preview.json()["thumb"]

    comparison = client.post(
        f"/api/cases/{case_id}/compare/sessions",
        json={
            "title": "Harbour change",
            "spec": {
                "version": 2,
                "camera": {"lat": 48.8584, "lon": 2.2945, "zoom": 17, "bearing": 0},
                "mode": "swipe",
                "divider": 55,
                "opacity": 50,
                "a": {"present": True, "provider": "esri-world-imagery", "overlays": []},
                "b": {"present": True, "provider": "osm", "overlays": ["boundaries"]},
            },
        },
    )
    assert comparison.status_code == 200, comparison.text
    full.compare_session = f".compare/{comparison.json()['name']}.json"
    rendered = client.post(
        f"/api/cases/{case_id}/compare/sessions/{comparison.json()['name']}/preview",
        files={"image_a": ("comparison.png", _png(color=(90, 60, 30)), "image/png")},
        data={"format": "png"},
    )
    assert rendered.status_code == 200, rendered.text
    full.compare_image = rendered.json()["path"]
    pair = client.post(
        f"/api/cases/{case_id}/compare/sessions/{comparison.json()['name']}/images",
        files={"image_a": ("pair.png", _png(color=(90, 60, 30)), "image/png"),
               "side_a": ("a.png", _png((40, 60), (90, 60, 30)), "image/png"),
               "side_b": ("b.png", _png((40, 60), (30, 60, 90)), "image/png")},
        data={"format": "png", "filename": "Harbour change for a note", "imagery_a": "2024-05-03",
              "imagery_b": "2026-09-02", "spec": json.dumps({
                  "version": 2, "camera": {"lat": 48.8584, "lon": 2.2945, "zoom": 17, "bearing": 0},
                  "mode": "swipe", "a": {"present": True, "provider": "esri-world-imagery", "overlays": []},
                  "b": {"present": True, "provider": "osm", "overlays": []}})},
    )
    assert pair.status_code == 200, pair.text
    full.compare_pair = pair.json()["path"]
    full.compare_sides = (pair.json()["sides"]["a"], pair.json()["sides"]["b"])

    view = client.post(
        f"/api/cases/{case_id}/horizon/views",
        json={
            "title": "North ridge",
            "spec": {
                "eye": {"lat": 46.5586, "lon": 7.8353, "mode": "ground", "height": 1.7},
                "look": {"heading": 95, "tilt": 2, "fov": 60},
                "picture": {"ground": "imagery", "imagery": "esri-world-imagery"},
                "photo": {
                    "path": full.photo, "kind": "image", "mix": 0.6,
                    "strokes": [[{"u": 0.1, "v": 0.4}, {"u": 0.5, "v": 0.35}]],
                },
            },
            "made": {"terrain": [{"label": "Mapterhorn", "attribution": "© Mapterhorn"}],
                     "resolution_m": 9.6, "refraction": 0.13},
            "footprint": [[7.8353, 46.5586], [7.95, 46.6], [7.96, 46.5]],
        },
    )
    assert view.status_code == 200, view.text
    full.horizon_view = view.json()["spec_path"]
    view_thumb = client.put(
        f"/api/cases/{case_id}/horizon/views/{view.json()['name']}/thumb",
        files={"file": ("preview.png", io.BytesIO(_png((160, 80))), "image/png")},
    )
    assert view_thumb.status_code == 200, view_thumb.text
    full.horizon_thumb = view_thumb.json()["thumb"]

    # A search for where the photo was taken, run on flat relief drawn here: no network.
    if horizon_find:
        _add_horizon_find(client, case_id, full)

    # The bench Horizon keeps while the analyst works: the photo laid and Find's area.
    bench = client.put(
        f"/api/cases/{case_id}/horizon/work",
        json={
            "view": view.json()["name"],
            "photo": {"path": full.photo, "kind": "image", "strokes": [[{"u": 0.1, "v": 0.4}, {"u": 0.5, "v": 0.35}]]},
            "find": {"area": [{"lat": 46.0, "lon": 7.0}, {"lat": 46.0, "lon": 7.01}, {"lat": 46.01, "lon": 7.01}]},
        },
    )
    assert bench.status_code == 200, bench.text
    full.horizon_work = ".horizon/.work.json"

    # A Landmarks search kept with its clues and its best places: saved, so no map data is loaded.
    if landmark_search:
        _add_landmark_search(client, case_id, full)

    # A map plate: one map, its legend and a title. Drawn by the browser; only the layout is kept.
    plate = client.post(
        f"/api/cases/{case_id}/map-plates",
        json={"title": "Situation", "spec": {"elements": [
            {"id": "map", "kind": "map", "box": [10, 20, 200, 150],
             "view": {"lat": 48.85, "lon": 2.29, "zoom": 12}},
            {"id": "legend", "kind": "legend", "box": [215, 20, 70, 60], "of": "map"},
            {"id": "title", "kind": "text", "box": [10, 6, 200, 12], "text": "Situation", "size": 18, "weight": 700},
        ]}},
    )
    assert plate.status_code == 200, plate.text
    full.map_plate = plate.json()["spec_path"]
    plate_thumb = client.put(
        f"/api/cases/{case_id}/map-plates/{plate.json()['name']}/thumb",
        files={"file": ("preview.png", io.BytesIO(_png((160, 110))), "image/png")},
    )
    assert plate_thumb.status_code == 200, plate_thumb.text
    full.map_plate_thumb = plate_thumb.json()["thumb"]
    plate_figure = client.post(
        f"/api/cases/{case_id}/map-plates/{plate.json()['name']}/figure",
        files={"frame": ("page.png", _png((120, 90), (230, 230, 230)), "image/png")},
        data={"filename": "Situation, 2 Mar 2026", "day": "2026-03-02", "attribution": "Esri, Maxar"},
    )
    assert plate_figure.status_code == 200, plate_figure.text
    full.map_plate_figure = plate_figure.json()["path"]


    # -- a place, and a relation to the photo ---------------------------------
    place = client.post(
        f"/api/cases/{case_id}/satellite/place",
        json={"lat": 48.8584, "lon": 2.2945, "zoom": 17, "title": "Tower"},
    )
    assert place.status_code == 200, place.text
    full.place_id = place.json()["id"]
    photo_entity = client.get(
        f"/api/cases/{case_id}/entities/lookup", params={"attr": "path", "value": full.photo}
    ).json()["entity"]
    related = client.post(
        f"/api/cases/{case_id}/links",
        json={"from_id": photo_entity["id"], "to_id": full.place_id, "type": "located-at"},
    )
    assert related.status_code == 200, related.text

    # -- the hand-made vocabulary: one entity per family, and the verbs ------
    # These own nothing on disk, so they are here for the registry and bundle
    # gates rather than for the file ones: a type that reaches the graph without
    # deciding what it owns fails `test_every_type_in_a_full_case_declares...`.
    def entity(type_: str, label: str, attrs: dict | None = None) -> str:
        res = client.post(
            f"/api/cases/{case_id}/entities",
            json={"type": type_, "label": label, "attrs": attrs or {}},
        )
        assert res.status_code == 200, res.text
        return res.json()["id"]

    full.person_id = entity("person", "A. Nadeau")
    full.org_id = entity("organization", "Northwind Shipping")
    full.account_id = entity("account", "@harbourwatch", {})
    full.network_id = entity("network", "203.0.113.0/24", {"asn": "AS64496"})
    full.vessel_id = entity(
        "vessel", "MV Aurora", {"imo": "9074729", "condition": "intact"}
    )
    full.structure_id = entity(
        "structure", "Quay 4 warehouse", {"kind": "warehouse", "condition": "damaged"}
    )
    # A model rather than an object, and the one member of the `class` family: the
    # bundle has to carry it, and the vessel above has to be able to say it is one.
    full.model_id = entity(
        "equipment-type", "Handysize bulker",
        {"category": "cargo vessel", "aliases": "handy bulker"},
    )

    gallery = client.post(
        f"/api/cases/{case_id}/entities/{full.person_id}/images",
        json={"media_ids": [photo_entity["id"]]},
    )
    assert gallery.status_code == 200, gallery.text
    assert gallery.json()["images"][0]["primary"] is True

    direct_photo = client.post(
        f"/api/cases/{case_id}/entities/{full.org_id}/images/upload",
        files={
            "file": (
                "organization-logo.png",
                io.BytesIO(_png(color=(70, 90, 120))),
                "image/png",
            )
        },
    )
    assert direct_photo.status_code == 200, direct_photo.text
    direct_item = direct_photo.json()["images"][0]
    full.entity_photo_id = direct_item["id"]
    full.entity_photo = direct_item["path"]
    full.entity_photo_thumb = direct_item["thumbnail"]

    for from_id, to_id, verb in (
        (full.person_id, full.account_id, "owns"),
        (full.person_id, full.network_id, "owns"),
        (full.org_id, full.vessel_id, "owns"),
        (full.account_id, photo_entity["id"], "posted"),
        (full.vessel_id, photo_entity["id"], "appears-in"),
        (full.vessel_id, full.model_id, "instance-of"),
        (full.structure_id, full.place_id, "sited-at"),
    ):
        stated = client.post(
            f"/api/cases/{case_id}/links",
            json={"from_id": from_id, "to_id": to_id, "type": verb},
        )
        assert stated.status_code == 200, f"{verb}: {stated.text}"

    # -- a wall: a card of a person and of a photo, one force, one family ------
    wall = client.post(f"/api/cases/{case_id}/walls", json={"title": "Harbour people", "spec": {
        "view": "people", "day": "2026-03-02",
        "people": {
            "cards": {full.person_id: {"x": 0, "y": 0}, photo_entity["id"]: {"x": 260, "y": 40}},
            "free": [{"id": "f_1", "kind": "theory", "state": "leading", "text": "The same crew twice", "x": 120, "y": 200}],
            "lines": [{"id": "l_1", "from": "f_1", "to": full.person_id, "text": "same boots", "side": 1}],
        },
        "orbat": {"roots": [full.org_id], "sides": {full.org_id: "neutral"}},
        "family": {"roots": [full.person_id]},
    }})
    assert wall.status_code == 200, wall.text
    full.wall = wall.json()["spec_path"]
    wall_thumb = client.put(
        f"/api/cases/{case_id}/walls/{wall.json()['name']}/thumb",
        files={"file": ("wall.png", _png((160, 100)), "image/png")},
    )
    assert wall_thumb.status_code == 200, wall_thumb.text
    full.wall_thumb = wall_thumb.json()["thumb"]
    wall_figure = client.post(
        f"/api/cases/{case_id}/walls/{wall.json()['name']}/figure",
        files={"frame": ("wall.png", _png((130, 90), (240, 240, 235)), "image/png")},
        data={"filename": "Harbour people, 2 Mar 2026", "day": "2026-03-02", "view": "people", "key": "light"},
    )
    assert wall_figure.status_code == 200, wall_figure.text
    full.wall_figure = wall_figure.json()["path"]

    # -- proof: one panel from the case, one pasted image ---------------------
    # The clip cut for its post. The full case holds no video, so a picture stands in
    # for the file `postclips` would cut, as one stands in for the video below.
    full.post_clip = upload("clip.png", _png(color=(90, 30, 160), size=(64, 36)))
    pasted = _png(size=(40, 30), color=(220, 220, 40))
    asset_name = f"{hashlib.sha256(pasted).hexdigest()[:16]}.png"
    proof = client.post(
        f"/api/cases/{case_id}/proofs",
        json={
            "title": "Convoy proof",
            "png_base64": base64.b64encode(_png(size=(200, 120))).decode(),
            "spec": {
                "panels": [{"id": "p0", "src": full.photo, "natural": [80, 60]}],
                # A vehicle model, turned and tilted: two fields only a model stamp writes.
                "shapes": [{"id": "s0", "panel": "p0", "kind": "icon", "name": "model-tank", "color": "#ff5252",
                            "x": 40, "y": 30, "size": 56, "heading": 40, "tilt": 55}],
                "pastes": [{"id": "x0", "asset": asset_name, "natural": [40, 30],
                            "x": 10, "y": 10, "scale": 1}],
                # When in its clip the proof happens. The full case holds no video, so
                # a picture the proof does not compose stands in for one.
                "scene": {"video": full.piece, "moments": [{"start": 1.0, "end": 2.5}], "draft": None,
                          "clip": {"path": full.post_clip, "start": 1.0, "end": 2.5}},
                # Who it shows, and a model damaged, which is a statement about whose it is.
                "seen": [{"key": "who", "entity": full.person_id},
                         {"key": "hit", "entity": full.model_id, "of": full.org_id, "count": 1, "condition": "damaged"}],
            },
            "assets": [{"name": asset_name, "data": base64.b64encode(pasted).decode()}],
        },
    )
    assert proof.status_code == 200, proof.text
    full.proof = proof.json()["spec_path"]
    full.proof_asset = f"{layout.proof_assets_rel(proof.json()['name'])}/{asset_name}"

    # -- a proof imported as published: no panel, its picture kept with it -----------
    if published_proof:
        _plant_published_proof(client, case_id, full)

    # -- post: derived from the proof and the photo, and gone out on X --------
    # Its link goes on the proof as a `posted` record (`api/drafts.py`), which names no
    # case file: a record of the post, never a source of the proof.
    draft = client.post(
        f"/api/cases/{case_id}/drafts",
        json={
            "title": "Thread draft",
            "state": {
                "proofPng": proof.json()["png"], "mediaPaths": [full.photo],
                "publish": {
                    "opened_at": "2026-11-10T10:00:00Z", "site": "x",
                    "url": "https://x.com/desk/status/1850000000000000009",
                    "posted_at": "2026-11-10T10:05:00Z", "mark": "1a2b3c", "changed": False,
                },
            },
        },
    )
    assert draft.status_code == 200, draft.text
    full.draft = draft.json()["draft"]

    # -- a video thread: the proof's places, on its contact sheet, then its clip --------
    # The full case holds no video, so the pictures stand in for the video and the sheet
    # and the recap map the thread files (`api/postclips.file_sheet`), animated or not.
    full.thread_sheet = upload("thread-sheet.png", _png(color=(20, 23, 28), size=(64, 36)))
    full.thread_map = upload("thread-map.png", _png(color=(40, 70, 40), size=(64, 36)))
    full.thread_animation = upload("thread-animation.png", _png(color=(40, 70, 90), size=(64, 36)))
    thread = client.post(
        f"/api/cases/{case_id}/drafts",
        json={
            "title": "Video thread draft",
            "state": {
                "kind": "video", "video": full.piece, "order": ["recap", "video", "places"], "sheet": full.thread_sheet, "clip": full.post_clip,
                "title": "Convoy at dawn", "recap": "map", "map": full.thread_map, "animated": True, "animation": full.thread_animation,
                "mapOptions": {"background": "satellite", "line": True, "signature": False, "mark": False},
                "posts": [{"role": "video", "body": "Source: #source"}, {"role": "place", "body": "#description"}],
                "tweet1": "1. Convoy proof", "firstMedia": [full.thread_animation], "firstMediaType": "video",
                "mediaEnabled": False, "mediaType": "none", "first": "recap",
                "extraTweets": [
                    {"text": "", "mediaPaths": [full.post_clip], "mediaType": "video", "key": "video"},
                    {"text": "Convoy proof", "mediaPaths": [proof.json()["png"]], "mediaType": "images", "key": "place:Convoy proof"},
                ],
            },
        },
    )
    assert thread.status_code == 200, thread.text
    full.thread_draft = thread.json()["draft"]

    # -- a filed note, the free-form notes, a folder, and a saved grid --------
    client.post(f"/api/cases/{case_id}/folders", json={"name": "Sources/Telegram"})
    note = client.post(
        f"/api/cases/{case_id}/notes",
        json={"title": "Witness", "folder": "Sources/Telegram", "content": "# Witness\n"},
    )
    assert note.status_code == 200, note.text
    full.note_id = note.json()["id"]
    full.note = note.json()["attrs"]["path"]
    client.put(f"/api/cases/{case_id}/notes", json={"text": "# Full case\n\nRunning notes.\n"})
    # how both print: a look on the note's entity, and the case notes' in the case settings
    look = client.put(
        f"/api/cases/{case_id}/notes/{full.note_id}/look",
        json={"style": "report", "tlp": "amber", "toc": True, "cover": {"on": True, "subtitle": "Witness"},
              "font": "book", "size": "large", "category": "Sources", "role": "page",
              "place": {"lat": 12.725004, "lon": 43.5075, "name": "Bab al-Mandab"},
              "author": "Guest Writer", "author_image": photo_entity["id"]},
    )
    assert look.status_code == 200, look.text
    # a library shelving the note by hand, and a shelf following the note's folder
    library = client.post(
        f"/api/cases/{case_id}/libraries",
        json={"title": "For the team", "description": "What the team reads first.", "shelves": [
            {"id": "start", "name": "Start here", "notes": [full.note_id]},
            {"id": "sources", "name": "Sources", "colour": "#3fb6a8", "follows": "Sources/Telegram"},
        ]},
    )
    assert library.status_code == 200, library.text
    from azimut.workspace import Case

    full.library = Case.open(case_id).get_entity(library.json()["id"])["attrs"]["spec"]
    case_look = client.put(f"/api/cases/{case_id}/notes/case/look", json={"style": "journal"})
    assert case_look.status_code == 200, case_look.text
    # a public HTML edition of it: the note keeps the text it printed, for What changed
    # (`engine/noteeditions.py`); the page itself is the analyst's file, not case state
    edition = client.post(f"/api/cases/{case_id}/notes/html", json={"notes": [full.note_id], "edition": "public"})
    assert edition.status_code == 200, edition.text
    Path(edition.json()["path"], edition.json()["written"][0]["file"]).unlink()
    full.note_edition = layout.note_editions_rel(full.note_id)

    # -- a sheet: a CSV in the case, and the sidecar that paints it ------------
    sheet = client.post(f"/api/cases/{case_id}/sheets", json={"title": "Candidates"})
    assert sheet.status_code == 200, sheet.text
    full.sheet_id = sheet.json()["id"]
    full.sheet = sheet.json()["attrs"]["path"]
    full.sheet_meta = layout.sheet_meta_rel(Path(full.sheet).stem)
    # The sidecar carries what the app knows about a column as well as how it looks — a
    # role, its vocabulary, a line of instruction, and which column the progress is read
    # off — so the bundle gates see all of it and not only the colours.
    saved_sheet = client.put(
        f"/api/cases/{case_id}/sheets/{full.sheet_id}",
        json={
            "columns": [
                "id", "Subject", "Status", "Coordinates", "Added", "On map",
                "Links with others", "start synchro",
            ],
            "rows": [
                ["r1", "Quai sud", "ruled out", "48.85660, 2.35220", "", "", "", "-00:01:50"],
                ["r2", "Pont nord", "to do", "", "", "", "Quai sud", "00:04:04"],
            ],
            "meta": {
                "colours": {"r1": "grey"},
                "widths": {"Subject": 220},
                "frozen": "Subject",
                "roles": {
                    "Status": {"kind": "state", "values": ["to do", "done", "ruled out"]},
                    "Coordinates": {"kind": "latlon"},
                    "Added": {"kind": "stamped"},
                    "On map": {"kind": "computed", "of": "has_point"},
                    "Links with others": {"kind": "row", "of": "Subject", "multi": ", "},
                    "start synchro": {"kind": "offset", "anchor": "IGLA launch"},
                },
                "notes": {"Status": "where this candidate got to"},
                "progress": "Coordinates",
                # The three tables the bridge to the case writes, each a different grain:
                # a named moment several videos are lined up on, a case file a row carries,
                # and what a column's words mean in the graph.
                "anchors": {"IGLA launch": {"at": "2026-01-03T01:57:00Z"}},
                "attachments": {"r1": [photo_entity["id"]]},
                "values": {"Subject": {"Quai sud": full.structure_id}},
                "description": "What is left to geolocate.",
            },
        },
    )
    assert saved_sheet.status_code == 200, saved_sheet.text
    assert saved_sheet.json()["rows"][0][4], "a stamped column is dated by the save"
    assert saved_sheet.json()["meta"]["anchors"]["IGLA launch"]["at"]
    assert saved_sheet.json()["meta"]["attachments"] == {"r1": [photo_entity["id"]]}

    # -- a claim, with its three dedicated connectors --------------------------
    # The reified statement carries one confidence for the whole assertion. Its
    # connectors only identify the subject, place and supporting material.
    # The source it rests on, graded on the axis that is never multiplied into the
    # edge's own rating: the bundle has to carry both and keep them apart.
    full.bookmark_id = entity(
        "bookmark",
        "Harbour watch thread",
        {
            "url": "https://example.test/thread/48",
            "fetched_at": "2026-08-01T09:12:00+00:00",
            "archive_url": "https://web.archive.test/web/2026/https://example.test/thread/48",
            "reliability": "B",
        },
    )

    # A book a note cites, which owns nothing on disk and travels as a record.
    full.publication_id = entity(
        "publication",
        "Straits of Salt: A History of the Merrow Crossing",
        {"author": "Helena Marsh", "publisher": "Northgate University Press", "year": "2019", "medium": "Book"},
    )

    full.claim_id = entity(
        "claim",
        "Where was the photo taken?",
        {
            "when": "2026-08-01T09:12:00Z",
            "time_role": "observed",
            "method": "spans counted against Esri imagery",
            "confidence": "probable",
        },
    )
    for to_id, verb in (
        (photo_entity["id"], "about"),
        (full.place_id, "at"),
        (full.note_id, "cites"),
        (full.bookmark_id, "cites"),
    ):
        stated = client.post(
            f"/api/cases/{case_id}/links",
            json={"from_id": full.claim_id, "to_id": to_id, "type": verb},
        )
        assert stated.status_code == 200, f"{verb}: {stated.text}"

    # The counted statement: how many of one model, in what state. One kind of thing
    # per claim, so the number on the node is never ambiguous about what it counts.
    full.counted_id = entity(
        "claim",
        "Two Handysize bulkers berthed at Quay 4",
        {"count": 2, "condition": "intact", "confidence": "possible"},
    )
    for to_id, verb in ((full.model_id, "about"), (full.place_id, "at")):
        stated = client.post(
            f"/api/cases/{case_id}/links",
            json={"from_id": full.counted_id, "to_id": to_id, "type": verb},
        )
        assert stated.status_code == 200, f"{verb}: {stated.text}"

    # -- a unit through time and a family, by ties and by dated statements ------
    # What a wall reads at a day: a battalion moved between two brigades, its leader, its
    # base, a loss, how one of them ended, and a couple with a child, one tie of each kind.
    full.unit_id = entity("organization", "3rd Battalion", {"echelon": "battalion", "arm": "mechanized"})
    old_brigade, new_brigade = (
        entity("organization", label, {"echelon": "brigade"}) for label in ("41st Brigade", "12th Brigade")
    )
    barracks = entity("place", "Sarne barracks", {"lat": 1.0, "lon": 2.0, "kind": "barracks"})
    commander, partner, child = (
        entity("person", name, {"born": born})
        for name, born in (("Radko Vescar", "1971-05"), ("Tilda Maren", "1974"), ("Milo Vescar", "2003-02-11"))
    )
    for from_id, to_id, verb, more in (
        (full.unit_id, old_brigade, "part-of", {}),
        (commander, partner, "partner-of", {"nature": "married"}),
        (commander, child, "parent-of", {}),
        (commander, full.vessel_id, "uses", {}),
        (commander, barracks, "based-at", {"nature": "work"}),
    ):
        stated = client.post(
            f"/api/cases/{case_id}/links", json={"from_id": from_id, "to_id": to_id, "type": verb, **more}
        )
        assert stated.status_code == 200, f"{verb}: {stated.text}"
    for statement, about, said in (
        ("3rd Battalion moved to the 12th", full.unit_id,
         {"states": "part-of", "joins": [new_brigade], "when": "2026-03-14", "cites": [photo_entity["id"]]}),
        ("Radko Vescar leads the 3rd", full.unit_id, {"states": "led-by", "joins": [commander], "when": "2026-01-05"}),
        ("The 3rd is at Sarne", full.unit_id, {"states": "based-at", "at": [barracks], "when": "2026-02"}),
        ("Two bulkers lost", full.unit_id,
         {"states": "equipped-with", "joins": [full.model_id], "count": 2, "condition": "destroyed"}),
        ("Renamed", full.unit_id, {"states": "named", "value": "Guards Battalion", "when": "2026-05-09"}),
        ("The 41st was merged", old_brigade, {"states": "ended", "joins": [new_brigade], "when": "2026-06-01"}),
        ("Tilda is Milo's mother", partner, {"states": "parent-of", "joins": [child], "status": "suggested"}),
        # the sentence left to the claim, which writes it from its own fields
        ("", commander, {"states": "based-at", "at": [barracks], "value": "home", "when": "2025-09/2026-02"}),
        ("", commander, {"states": "seen-at", "at": [barracks], "when": "2026-03-02T09:40:00", "when_zone": "Europe/Kyiv"}),
        ("", child, {"states": "member-of", "joins": [full.org_id], "value": "accountant", "when": "2026-04-30", "ends": True}),
    ):
        filed = client.post(
            f"/api/cases/{case_id}/timeline/claims", json={"statement": statement, "about": [about], **said}
        )
        assert filed.status_code == 200, f"{statement}: {filed.text}"

    grid = client.put(
        f"/api/cases/{case_id}/search-grids/north-sweep",
        json={
            "title": "North sweep",
            "spec": {
                "azimut_grid": 1,
                "cell_m": 500,
                "anchor": {"lat": 48.0, "lon": 2.0},
                "lat_step": 0.0045,
                "lon_step": 0.0067,
                "aoi": {"type": "rect",
                        "bounds": {"south": 48.0, "west": 2.0, "north": 48.02, "east": 2.02}},
                "statuses": {"0:0": "cleared"},
            },
        },
    )
    assert grid.status_code == 200, grid.text
    full.grid = f".search/{grid.json()['name']}.json"

    # -- a map layer: somebody else's file, drawn over the case's own map ------
    # Four files with two different answers to "does this travel?", which is why
    # it is here: the spec, the snapshot and the composed icons are the case's,
    # the parsed copy is a cache the gates must see dropped rather than carried.
    # A KMZ rather than a KML so the icons are real without a fetch.
    layer = client.post(
        f"/api/cases/{case_id}/map-layers/upload",
        files={"file": ("checkpoints.kmz", io.BytesIO(_kmz()), "application/vnd.google-earth.kmz")},
        data={"title": "Checkpoints", "icons": "true"},
    )
    assert layer.status_code == 200, layer.text
    assert layer.json()["icons"] == 1, "the KMZ's own pictogram was composed"
    layer_name = layer.json()["name"]
    full.layer = layout.layer_spec_rel(layer_name)
    full.layer_snapshot = layout.layer_snapshot_rel(layer_name)
    full.layer_icons = layout.layer_icons_rel(layer_name)
    full.layer_cache = layout.layer_cache_rel(layer_name)
    full.layer_id = client.get(
        f"/api/cases/{case_id}/entities/lookup", params={"attr": "spec", "value": full.layer}
    ).json()["entity"]["id"]

    # A personal layer owns its edited collection as well as the original KMZ.
    if personal_layers:
        personal = client.post(
            f"/api/cases/{case_id}/map-layers/{layer_name}/editable-copy",
            json={"title": "Working checkpoints"},
        )
        assert personal.status_code == 200, personal.text
        personal_name = personal.json()["name"]
        group = client.post(f"/api/cases/{case_id}/map-layers/{personal_name}/groups",
                            json={"name": "Reviewed"})
        assert group.status_code == 200, group.text
        group_id = group.json()["group"]["id"]
        styled = client.patch(f"/api/cases/{case_id}/map-layers/{personal_name}/groups/{group_id}",
                              json={"colour": "#009e73", "symbol": "badge-building", "size": 1.75, "stroke": 4})
        assert styled.status_code == 200, styled.text
        shared = client.post(f"/api/cases/{case_id}/map-layers/{personal_name}/links",
                             json={"items": [{"id": full.place_id, "lat": 48.8584, "lon": 2.2945}], "group": group_id})
        assert shared.status_code == 200, shared.text
        # its card shows the photo, which stands somewhere else: a use of the photo
        added = client.post(f"/api/cases/{case_id}/map-layers/{personal_name}/markers",
                            json={"lat": 48.8, "lon": 2.3, "name": "Review point", "symbol": "star",
                                  "picture": photo_entity["id"]})
        assert added.status_code == 200, added.text
        # A marker in the analyst's own icon: the layer takes its copy, so the case
        # carries the picture and how it is drawn wherever it goes.
        mark = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
        mark.paste((200, 30, 30, 255), (8, 8, 32, 32))
        drawn = io.BytesIO()
        mark.save(drawn, "PNG")
        library = client.post("/api/icons", files=[("files", ("full-case-mark.png", drawn.getvalue(), "image/png"))])
        assert library.status_code == 200, library.text
        icon_key = next(icon["key"] for icon in library.json()["icons"] if icon["name"] == "Full case mark")
        worn = client.post(f"/api/cases/{case_id}/map-layers/{personal_name}/markers",
                           json={"lat": 48.81, "lon": 2.31, "name": "Own icon", "icon": icon_key})
        assert worn.status_code == 200, worn.text
        ordered = client.post(f"/api/cases/{case_id}/map-layers/{personal_name}/groups/order",
                              json={"ids": [group_id, *[g["id"] for g in styled.json()["groups"]
                                                        if g["id"] != group_id]]})
        assert ordered.status_code == 200, ordered.text
        shape = client.post(f"/api/cases/{case_id}/map-layers/{personal_name}/shapes", json={
            "geometry": {"type": "Polygon", "coordinates": [[[2.3, 48.8], [2.4, 48.8],
                                                               [2.4, 48.9], [2.3, 48.8]]]},
            "name": "Review area", "group": group_id,
        })
        assert shape.status_code == 200, shape.text
        checkpoint = client.post(f"/api/cases/{case_id}/map-layers/{personal_name}/edit")
        assert checkpoint.status_code == 200, checkpoint.text
        full.editable_layer = layout.layer_spec_rel(personal_name)
        full.editable_layer_id = client.get(
            f"/api/cases/{case_id}/entities/lookup", params={"attr": "spec", "value": full.editable_layer}
        ).json()["entity"]["id"]

    # -- a note holding a map: the layer and the plate it draws and its ground, all uses ----
    # Its written link finds the bookmark of that thread, which makes it a use as well, and
    # its picture wall shows a picture by its id alone, which no graph edge says.
    ground_id = client.get(
        f"/api/cases/{case_id}/entities/lookup", params={"attr": "path", "value": full.capture}
    ).json()["entity"]["id"]
    full.wall_picture_id = client.get(
        f"/api/cases/{case_id}/entities/lookup", params={"attr": "path", "value": full.piece}
    ).json()["entity"]["id"]
    mapped = client.post(f"/api/cases/{case_id}/notes", json={"title": "Map", "content": (
        f"::: map\ntitle: Situation\nlayer: {layer_name}\nplate: {Path(full.map_plate).stem}\n"
        f"proofs: all\nground: {ground_id}\n:::\n\nAs [the harbour thread](https://example.test/thread/48#post-3) said.\n"
        f"\n::: chart\nkind: pictures\n| Picture | # |\n| --- | --- |\n| {full.wall_picture_id} | #1 |\n:::\n")})
    assert mapped.status_code == 200, mapped.text
    full.map_note_id = mapped.json()["id"]
    full.map_note = mapped.json()["attrs"]["path"]

    # -- someone's post, kept for a note: read from a Bluesky stood in for, never the network
    _plant_social_post(client, case_id, full)

    # -- the graph as the analyst arranged it ---------------------------------
    # Not an artifact and not an assertion: where a node was dragged to, in one
    # reading. Planted here so the trash and bundle gates cover it — a pin has to
    # travel with the case and die with the entity it places.
    full.pinned_id = full.person_id
    pinned = client.put(
        f"/api/cases/{case_id}/graph/pins",
        json={"lens": "all", "pins": [{"id": full.person_id, "x": -220.5, "y": 118.25}]},
    )
    assert pinned.status_code == 200, pinned.text

    saved_view = client.post(
        f"/api/cases/{case_id}/analysis-views",
        json={
            "name": "People in review",
            "mode": "live",
            "surface": "board",
            "spec": {
                "query": {
                    "filter": {"families": ["actor"], "status": "suggested"},
                    "terms": {"type": "person,organization", "status": "suggested"},
                },
                "board": {"order": "-created", "sortKey": "created", "sortDesc": True},
            },
        },
    )
    assert saved_view.status_code == 200, saved_view.text
    full.analysis_view_id = saved_view.json()["id"]

    timeline_view = client.post(
        f"/api/cases/{case_id}/analysis-views",
        json={
            "name": "Chronology in review",
            "mode": "live",
            "surface": "timeline",
            "spec": {
                "timeline": {
                    "from": "2026-08-01",
                    "to": "2026-08-02",
                    "tracks": [
                        {
                            "id": "events",
                            "label": "Events",
                            "categories": ["statement"],
                        }
                    ],
                }
            },
        },
    )
    assert timeline_view.status_code == 200, timeline_view.text
    full.timeline_view_id = timeline_view.json()["id"]

    # a Timeline reading filed as a picture: media that names the snapshot which froze it,
    # planted once the case holds its statements so that snapshot freezes them
    reading = client.post(
        f"/api/cases/{case_id}/analysis-views/figure",
        json={
            "name": "Chronology, 1 to 2 Aug 2026", "surface": "timeline", "filename": "Chronology 1 to 2 Aug 2026",
            "png": base64.b64encode(_png((160, 100), (250, 250, 250))).decode("ascii"),
            "spec": {"timeline": {"from": "2026-08-01", "to": "2026-08-02",
                                  "tracks": [{"id": "events", "label": "Events", "categories": ["statement"]}]}},
        },
    )
    assert reading.status_code == 200, reading.text
    full.reading_figure = reading.json()["path"]
    full.reading_snapshot_id = reading.json()["view"]

    # Analyzer input tiles are deterministic cached provider responses; all
    # permanent case artifacts are still produced through the public API.
    from analyzerfixture import sample_input, seed_images
    analysis = sample_input()
    seed_images(analysis)
    from azimut.engine.analysis_models import Zone
    ring = Zone.model_validate(analysis["zones"][0]).ring()
    area = client.post(f"/api/cases/{case_id}/analysis/areas", json={
        "name": "Port", "colour": "#38bdf8", "geometry": {
            "type": "Polygon", "coordinates": [ring + [ring[0]]]},
    })
    assert area.status_code == 200, area.text
    full.analyzer_area = f"{layout.ANALYSIS_DIR}/areas-{area.json()['id']}.json"
    for kind, body, attr in (
        ("zones", {"title": "Port areas", "area_ids": [area.json()["id"]]}, "analyzer_zones"),
        ("followups", analysis, "analyzer_followup"),
        ("runs", analysis, "analyzer_run"),
    ):
        saved = client.post(f"/api/cases/{case_id}/analysis/{kind}", json=body)
        assert saved.status_code == 200, saved.text
        setattr(full, attr, f"{layout.ANALYSIS_DIR}/{kind}-{saved.json()['id']}.json")

    # Enrichment and thumbnails were queued along the way; let them land, or the
    # caller's first delete races a background write into the same case.
    assert workqueue.wait_until_idle(timeout=WAIT)
    run_id = Path(full.analyzer_run).stem.split("-", 1)[1]
    result = client.get(f"/api/cases/{case_id}/analysis/runs/{run_id}").json()
    assert result["status"] == "ready", result

    # Exercise the local merge journal, portable redirects, and retained fields in
    # the same birth-state and bundle gates as every other case artifact.
    if subject_changes:
        first = entity("vehicle", "Unclassified subject")
        changed = client.patch(f"/api/cases/{case_id}/entities/{first}", json={"type": "vessel"})
        assert changed.status_code == 200, changed.text
        duplicate = entity("vessel", "Duplicate subject")
        merged = client.post(f"/api/cases/{case_id}/entities/{first}/merge", json={"other": duplicate})
        assert merged.status_code == 200, merged.text

    entities = client.get(
        f"/api/cases/{case_id}/catalog/entities", params={"limit": 500}
    ).json()["items"]
    full.entity_types = {e["type"] for e in entities}
    return full


def _plant_social_post(client, case_id: str, full: FullCase) -> None:
    """A post from Bluesky kept in the case (`engine/socialposts.py`): its record, its
    author's profile picture beside it, its picture filed as media, and a note drawing it."""
    import httpx
    from azimut.engine import socialposts
    from fakeposts import BLUESKY_URL, Sites
    from jobwait import job_result

    sites = Sites()
    real = socialposts.client
    socialposts.client = lambda transport=None: real(httpx.MockTransport(sites.handle))
    try:
        job = client.post(f"/api/cases/{case_id}/social-posts/fetch", json={"links": [BLUESKY_URL]})
        assert job.status_code == 200, job.text
        answer = job_result(client, job.json()["job_id"])["results"][0]
    finally:
        socialposts.client = real
    assert answer.get("id"), answer
    full.social_post_id = answer["id"]
    entity = client.get(f"/api/cases/{case_id}/entities/lookup", params={"attr": "url", "value": BLUESKY_URL}).json()
    assert entity["entity"]["id"] == full.social_post_id, entity
    full.social_post = entity["entity"]["attrs"]["spec"]
    full.social_post_files = layout.social_post_files_rel(Path(full.social_post).stem)
    described = client.post(f"/api/cases/{case_id}/social-posts/describe",
                            json={"text": f"post: {full.social_post_id}"}).json()
    full.social_picture = described["posts"][0]["pictures"][0]["media"]
    note = client.post(f"/api/cases/{case_id}/notes", json={"title": "Post", "content": (
        f"The checkpoint emptied.\n\n::: post\npost: {full.social_post_id}\nhighlight: no vehicles left\n"
        "translation: Aucun véhicule.\n:::\n")})
    assert note.status_code == 200, note.text
    full.post_note_id = note.json()["id"]


def _add_horizon_find(client, case_id: str, full: FullCase) -> None:
    """A search for where the photo was taken, run to its end on flat relief drawn here: no network."""
    from azimut.engine import terrain, workqueue
    from fakerelief import Relief

    terrain.forget_decoded()

    fetch, terrain.tile = terrain.tile, Relief(peaks=(), plain=500.0, ripple=0.5)
    try:
        ring = [(46.0, 7.0), (46.0, 7.008), (46.006, 7.008), (46.006, 7.0)]
        searched = client.post(
            f"/api/cases/{case_id}/horizon/finds",
            json={
                "title": "North ridge search",
                "photo": {"path": full.photo, "kind": "image", "title": "summit"},
                "trace": {"x": [-0.8, -0.4, 0.0, 0.3, 0.6, 0.9], "y": [0.1, 0.12, 0.15, 0.11, 0.09, 0.1],
                          "half_width": 600, "fov": 60, "known": True},
                "area": [{"lat": lat, "lon": lon} for lat, lon in ring],
                "reach": 5000,
                "spacing": 500,
            },
        )
        assert searched.status_code == 200, searched.text
        assert workqueue.wait_until_idle(timeout=WAIT)
    finally:
        terrain.tile = fetch
        terrain.forget_decoded()
    full.horizon_find = f".horizon/finds/{searched.json()['name']}.json"


def _add_landmark_search(client, case_id: str, full: FullCase) -> None:
    """A Landmarks search on the photo, kept with two clues, its area and its best places."""
    saved = client.put(
        f"/api/cases/{case_id}/landmarks/Harbour landmarks",
        json={
            "picture": {"path": full.photo, "kind": "image", "title": "photo"},
            "lens": {"zoom": ["normal"], "fov": {"min": 50, "max": 85}},
            "clues": [
                {"id": "c1", "kind": "worship", "bearing": -12.5, "band": "mid", "click": {"u": 0.42, "v": 0.71}},
                {"id": "c2", "kind": "road", "side": "left", "band": "near",
                 "shape": {"kind": "line", "points": [[-40, 10], [-60, 200]]}},
            ],
            "area": [[48.85, 2.29], [48.85, 2.31], [48.87, 2.31], [48.87, 2.29]],
            "summary": {"of": 2, "best": 2, "spots": [
                {"lat": 48.86, "lon": 2.30, "heading": 212, "matched": 2, "of": 2},
            ]},
        },
    )
    assert saved.status_code == 200, saved.text
    full.landmark_search = layout.landmark_search_rel(saved.json()["name"])
