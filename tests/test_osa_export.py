"""OSA export: a proof or the whole case as an OSA 0.5.0 document, or a `.osa.zip`.

Every document an export answers is checked against the format's own schemas,
vendored from its tag (`tests/fixtures/osa-0.5.0/`), and against the rules the format
states outside them (the OSA validator's `_checks.py` at that tag): ids once each,
every reference resolving, time values in its grammar. The mapping itself is
`docs/OSA.md`.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import shutil
import subprocess
import uuid
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from PIL import Image
from referencing import Registry, Resource

from azimut import config, layout
from azimut.engine import bundles, osa, tiles, workqueue
from azimut.engine import media as media_engine
from azimut.workspace import Case

needs_ffmpeg = pytest.mark.skipif(not media_engine.ffmpeg_available(), reason="ffmpeg not installed")

SCHEMAS = Path(__file__).parent / "fixtures" / "osa-0.5.0"


def _validator() -> Draft202012Validator:
    resources = []
    for path in sorted(SCHEMAS.glob("*.schema.json")):
        contents = json.loads(path.read_text(encoding="utf-8"))
        resources.append((contents["$id"], Resource.from_contents(contents)))
    registry = Registry().with_resources(resources)
    return Draft202012Validator(
        registry.contents(osa.SCHEMA), registry=registry, format_checker=Draft202012Validator.FORMAT_CHECKER
    )


VALIDATOR = _validator()

# The time grammar OSA's validator checks (`_checks.is_time_value`).
_DATE = re.compile(r"([0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?)[~?%]?")
_INSTANT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})")


def _kind(bound: str) -> str | None:
    if match := _DATE.fullmatch(bound):
        date.fromisoformat((match[1] + "-01-01")[:10])
        return "date"
    if _INSTANT.fullmatch(bound):
        datetime.fromisoformat(bound.replace("Z", "+00:00"))
        return "instant"
    return None


def _time_value(value: str) -> bool:
    bounds = value.split("/")
    if len(bounds) == 1:
        return _kind(value) is not None
    kinds = {_kind(bound) for bound in bounds if bound != ".."}
    return len(bounds) == 2 and len(kinds) == 1 and None not in kinds


def assert_osa(document: dict[str, Any]) -> None:
    """Valid by OSA 0.5.0's schemas and by the rules it states outside them."""
    errors = [f"{list(error.path)}: {error.message}" for error in VALIDATOR.iter_errors(document)]
    assert not errors, errors
    cases, events, sources = document.get("cases", []), document["events"], document["sources"]
    assert cases or events or sources
    for records in (cases, events, sources):
        ids = [record["id"] for record in records]
        assert len(ids) == len(set(ids)), ids
    known_events = {event["id"] for event in events}
    known_sources = {source["id"] for source in sources}
    for case in cases:
        assert {ref["id"] for ref in case.get("events", [])} <= known_events
        assert {ref["id"] for ref in case.get("sources", [])} <= known_sources
    for event in events:
        named = [cited["id"] for cited in event["sources"]]
        named += [entry["source"] for entry in event.get("time", []) if "source" in entry]
        named += [point["source"] for point in event.get("proof", {}).get("points", []) if "source" in point]
        assert set(named) <= known_sources, named
        for entry in event.get("time", []):
            assert _time_value(entry["value"]), entry


# -- building a case through the API --------------------------------------------------


def _png(color=(10, 20, 30), size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def _case(client, name: str = "Harbour") -> str:
    res = client.post("/api/cases", json={"name": name})
    assert res.status_code == 200, res.text
    return res.json()["id"]


def _upload(client, cid: str, name: str, data: bytes, source_url: str = "") -> dict[str, Any]:
    res = client.post(
        f"/api/cases/{cid}/media/upload",
        files={"file": (name, io.BytesIO(data), "application/octet-stream")},
        data={"source_url": source_url},
    )
    assert res.status_code == 200, res.text
    return res.json()["item"]


def _video(client, cid: str, tmp_path: Path, name: str = "clip.mp4") -> dict[str, Any]:
    path = tmp_path / name
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=64x48:r=10:d=4",
         "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )
    return _upload(client, cid, name, path.read_bytes())


def _proof(client, cid: str, title: str, spec: dict[str, Any], png: bytes | None = None) -> dict[str, Any]:
    res = client.post(
        f"/api/cases/{cid}/proofs",
        json={"title": title, "spec": spec, "png_base64": base64.b64encode(png or _png((200, 100, 50))).decode()},
    )
    assert res.status_code == 200, res.text
    return res.json()


def _sign(client, handle: str = "@analyst") -> None:
    res = client.put("/api/settings/prefs", json={"signature_handle": handle})
    assert res.status_code == 200, res.text


def _export(client, cid: str, **params) -> dict[str, Any]:
    res = client.get(f"/api/cases/{cid}/osa", params=params)
    assert res.status_code == 200, res.text
    document = res.json()
    assert_osa(document)
    return document


def _harbour(client) -> tuple[str, dict[str, Any]]:
    """A photo from a stated post, and a proof on it concluding on three points: the
    conclusion, a second impact and the camera."""
    cid = _case(client)
    photo = _upload(client, cid, "photo.png", _png(), source_url="https://t.me/harbour_watch/42")
    _proof(client, cid, "Harbour strike", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}],
        "points": [
            {"coords": "48.85840, 2.29450"},
            {"coords": "48.86000, 2.30000", "label": "impact 2"},
            {"coords": "48.85700, 2.29000", "label": "rooftop", "pov": True},
        ],
        "coordsText": "48.85840, 2.29450",
        "when": "2026-03-14",
        "description": "The crane and the quay match the imagery.",
    })
    return cid, photo


# -- ids ---------------------------------------------------------------------------------


def test_computed_ids_follow_the_osa_vectors():
    assert osa.OSA_IDS == uuid.uuid5(uuid.NAMESPACE_URL, "https://open-geolocation.org/osa/ids")
    # the vectors `docs/format.md` lists under "Computed ids" on OSA's main branch
    vectors = [
        ("event", "1234", "14bb0d97-9cd2-5d38-9cd5-eeeaa59e1d21"),
        ("source", "1234", "1ccc6336-0e76-5700-9cde-ae7ddb661d90"),
        ("case", "1234", "33a41bde-894a-5838-8786-ade6fa05bfc8"),
        ("event", "EV-0042", "0365a22e-f29b-506a-bc33-4d6b3d7104cf"),
        ("event", "ev-0042", "bf465272-b23c-5061-9274-b6a5abcc4814"),
        ("event", "a3f1c2d4-5b6e-4f70-1c2d-3e4f5a6b7c8d", "1f433860-2927-582f-8e75-c8fcab2bff89"),
        ("event", "layer:42", "bdc931c2-2a37-5d54-b95f-da70abcf4a27"),
        ("event", "точка-7", "b4a35c8c-1734-5788-95e1-da2fd2a492e4"),
        ("event", "4F1C0C2E-8A7B-4D2E-9C1A-2B3C4D5E6F70", "4f1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f70"),
    ]
    for kind, native, expected in vectors:
        assert osa.derive_id("example", kind, native) == expected


def test_ids_hold_across_two_exports_a_rename_and_a_move(client):
    _sign(client)
    cid, _photo = _harbour(client)
    first = _export(client, cid)
    again = _export(client, cid)
    ids = lambda doc: (  # noqa: E731
        doc["cases"][0]["id"], [e["id"] for e in doc["events"]], [s["id"] for s in doc["sources"]]
    )
    assert ids(first) == ids(again)
    case_uuid = Case.open(cid).read()["osa_id"]
    assert first["cases"][0]["id"] == case_uuid
    proof = Case.open(cid).find_entity(attr="spec", value=layout.proof_spec_rel("Harbour strike"))
    assert first["events"][0]["id"] == str(uuid.uuid5(osa.OSA_IDS, f"azimut:event:{case_uuid}/{proof['id']}"))

    # a new name, then a new folder: the case id is its folder name, the OSA id is not
    assert client.patch(f"/api/cases/{cid}", json={"name": "Harbour, March"}).status_code == 200
    workqueue.wait_until_idle(timeout=60)  # nothing writing into the folder as it moves
    moved = Case.open(cid).path.with_name("harbour-moved")
    shutil.move(str(Case.open(cid).path), str(moved))
    after = _export(client, "harbour-moved")
    assert ids(after) == ids(first)
    assert after["cases"][0]["title"] == "Harbour, March"

    # and a renamed proof keeps its event
    spec = client.get("/api/cases/harbour-moved/proofs/Harbour strike").json()
    renamed = client.post("/api/cases/harbour-moved/proofs", json={
        "rename_from": "Harbour strike", "title": "Quay strike", "spec": spec,
    })
    assert renamed.status_code == 200, renamed.text
    assert ids(_export(client, "harbour-moved")) == ids(first)


def test_a_bundle_carries_the_case_identity(client):
    _sign(client)
    cid, _photo = _harbour(client)
    sent = _export(client, cid)
    exported = bundles.export_case(Case.open(cid))
    landed = Case.create(bundles.imported_name("Harbour"))
    received = bundles.import_into(landed, exported)["case_id"]
    after = _export(client, received)
    assert after["cases"][0]["id"] == sent["cases"][0]["id"]
    assert [e["id"] for e in after["events"]] == [e["id"] for e in sent["events"]]
    assert [s["id"] for s in after["sources"]] == [s["id"] for s in sent["sources"]]


# -- the mapping ------------------------------------------------------------------------


def test_one_proof_is_a_standalone_event(client):
    _sign(client)
    cid, photo = _harbour(client)
    document = _export(client, cid, proof="Harbour strike")

    assert document["$schema"] == "https://open-geolocation.org/osa/schemas/0.5.0/document.schema.json"
    assert document["producer"]["tool"] == "azimut"
    assert "cases" not in document
    [event] = document["events"]
    [source] = document["sources"]
    assert event["title"] == "Harbour strike"
    # the first point is the conclusion, with no confidence: a proof has none
    assert event["location"] == {"lat": 48.8584, "lng": 2.2945}
    # the camera is a proof point that names the footage it filmed
    assert event["proof"]["points"] == [
        {"lat": 48.857, "lng": 2.29, "role": "camera", "source": source["id"], "label": "rooftop"},
    ]
    # the other points are peer conclusions, never landmarks
    assert event["azimut:points"] == [{"lat": 48.86, "lng": 2.3, "label": "impact 2"}]
    # a day stays a day, observed in the footage, on the clock of the place
    assert event["time"] == [
        {"value": "2026-03-14", "role": "observed", "source": source["id"], "azimut:zone": "Europe/Paris"},
    ]
    assert event["sources"] == [{"id": source["id"]}]
    assert event["authors"] == [{"name": "@analyst"}]
    assert event["proof"]["text"] == "The crane and the quay match the imagery."
    [picture] = event["proof"]["media"]
    png = Case.open(cid).resolve_inside(layout.proof_export_rel("Harbour strike")).read_bytes()
    assert picture == {"sha256": hashlib.sha256(png).hexdigest(), "mime": "image/png"}
    assert event["origin"] == {"tool": "azimut"}
    spec = json.loads(Case.open(cid).resolve_inside(layout.proof_spec_rel("Harbour strike")).read_text("utf-8"))
    assert event["updated_at"] >= spec["updated_at"]

    assert source["links"] == [{"url": "https://t.me/harbour_watch/42"}]
    assert source["media"] == {"sha256": photo["sha256"], "mime": "image/png", "filename": "photo.png"}
    assert source["title"] == "photo"
    for absent in ("capture_device", "publisher", "graphic", "license"):
        assert absent not in source
    for absent in ("confidence",):
        assert absent not in event["location"]


def test_the_case_holds_its_proofs_and_their_sources(client):
    _sign(client)
    cid, _photo = _harbour(client)
    _upload(client, cid, "unused.png", _png((90, 90, 90)))  # material of no proof stays out
    # the link pass filing queues writes to the graph, and a slow machine ran it after the
    # export, moving the case on past the document
    assert workqueue.wait_until_idle(timeout=180)
    document = _export(client, cid)
    [case] = document["cases"]
    manifest = Case.open(cid).read()
    assert case["title"] == "Harbour"
    assert case["created_at"] == manifest["created_at"]
    assert case["updated_at"] >= Case.open(cid).updated_at()
    assert case["authors"] == [{"name": "@analyst"}]
    assert case["events"] == [{"id": event["id"]} for event in document["events"]]
    assert case["sources"] == [{"id": source["id"]} for source in document["sources"]]
    assert len(document["sources"]) == 1
    for absent in ("description", "license"):
        assert absent not in case


def test_a_proof_with_no_checked_point_or_no_file_is_not_an_event(client):
    _sign(client)
    cid = _case(client)
    photo = _upload(client, cid, "photo.png", _png())
    _proof(client, cid, "Still looking", {"panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}]})
    _proof(client, cid, "Unchecked", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}],
        "coords": {"lat": 10.0, "lon": 20.0, "proposed": True},
    })
    _proof(client, cid, "Pasted only", {"panels": [], "coordsText": "10, 20"})
    # left for Later in the check dialog: the conclusion unchecked, the camera checked
    _proof(client, cid, "Later", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}],
        "points": [{"coords": "15.35, 44.2", "proposed": True}, {"coords": "15.36, 44.21", "pov": True}],
        "coordsText": "15.35, 44.2",
    })

    for name, words in (("Still looking", osa.NOT_LOCATED), ("Unchecked", osa.NOT_LOCATED),
                        ("Later", osa.NOT_LOCATED), ("Pasted only", osa.NO_SOURCE)):
        res = client.get(f"/api/cases/{cid}/osa", params={"proof": name})
        assert (res.status_code, res.json()["detail"]) == (422, words), name
    assert client.get(f"/api/cases/{cid}/osa", params={"proof": "Nowhere"}).status_code == 404
    assert client.get(f"/api/cases/{cid}/osa", params={"proof": "../../case"}).status_code == 404

    # a case with nothing an event can say is refused, rather than answered empty
    res = client.get(f"/api/cases/{cid}/osa")
    assert (res.status_code, res.json()["detail"]) == (422, osa.NOTHING)


def test_a_peer_nobody_checked_is_dropped_and_the_conclusion_holds(client):
    _sign(client)
    cid = _case(client)
    photo = _upload(client, cid, "photo.png", _png())
    _proof(client, cid, "Checked first", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}],
        "points": [{"coords": "15.35, 44.2"}, {"coords": "15.36, 44.21", "proposed": True},
                   {"coords": "15.37, 44.22", "label": "impact 2"}],
        "coordsText": "15.35, 44.2",
    })
    [event] = _export(client, cid, proof="Checked first")["events"]
    assert event["location"] == {"lat": 15.35, "lng": 44.2}
    assert event["azimut:points"] == [{"lat": 15.37, "lng": 44.22, "label": "impact 2"}]


@pytest.mark.parametrize(("stated", "zone", "written"), [
    ("2026-03-14", "Europe/Kyiv", "2026-03-14"),
    ("2026-03", "Europe/Kyiv", "2026-03"),
    ("2026-03-14~", "Europe/Kyiv", "2026-03-14~"),
    ("2026-03-14/2026-03-16", "Europe/Kyiv", "2026-03-14/2026-03-16"),
    ("2026-03-14T08:30:00Z", "Europe/Kyiv", "2026-03-14T08:30:00Z"),
    ("2026-03-14T08:30:00+05:30", "Europe/Kyiv", "2026-03-14T08:30:00+05:30"),
    # a wall clock takes the zone's offset on that day, summer time included
    ("2026-03-14T08:30:00", "Europe/Kyiv", "2026-03-14T08:30:00+02:00"),
    ("2026-07-14T08:30:00", "Europe/Kyiv", "2026-07-14T08:30:00+03:00"),
    ("2026-07-14T08:30:00.25", "America/New_York", "2026-07-14T08:30:00.25-04:00"),
    ("2026-03-14T08:00:00/2026-03-14T09:00:00", "Asia/Aden", "2026-03-14T08:00:00+03:00/2026-03-14T09:00:00+03:00"),
    ("not a date", "UTC", None),
])
def test_a_stated_date_as_osa_writes_it(stated, zone, written):
    assert osa.osa_time(stated, zone) == written
    if written:
        assert _time_value(written)


def test_an_instant_is_stated_with_the_zone_it_was_read_in(client):
    _sign(client)
    cid = _case(client)
    photo = _upload(client, cid, "photo.png", _png())
    _proof(client, cid, "Night", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}],
        "coordsText": "15.35, 44.2", "when": "2026-03-14T21:10:00", "whenZone": "UTC",
    })
    [event] = _export(client, cid, proof="Night")["events"]
    assert event["time"][0]["value"] == "2026-03-14T21:10:00+00:00"
    assert event["time"][0]["azimut:zone"] == "UTC"


def test_where_the_place_is_pinned_rides_on_the_location(client):
    _sign(client)
    cid, _photo = _harbour(client)
    case = Case.open(cid)
    place = next(e for e in case.list_entities() if e["type"] == "place" and e["attrs"]["lat"] == 48.8584)
    square = [[2.294, 48.858], [2.295, 48.858], [2.295, 48.859], [2.294, 48.859], [2.294, 48.858]]
    case.update_entity(place["id"], {"attrs": {"radius_m": 25, "footprint": {"type": "Polygon", "coordinates": [square]}}})
    [event] = _export(client, cid, proof="Harbour strike")["events"]
    assert event["location"]["radius_m"] == 25
    assert event["location"]["footprint"] == {"type": "Polygon", "coordinates": [square]}


def test_a_camera_with_no_footage_to_name_stays_a_peer_marked_pov(client):
    """A proof on a capture alone: OSA's camera point needs the footage it filmed, so the
    point stays under `azimut:points`, saying it was the camera."""
    _sign(client)
    cid = _case(client)
    client.put("/api/settings/keys", json={"google_js": "AIza.js"})
    shot = client.post(
        f"/api/cases/{cid}/satellite/screenshot",
        files={"image": ("shot.png", _png((40, 80, 40)), "image/png")},
        data={"lat": "15.35", "lon": "44.2", "zoom": "18", "provider": "google-js"},
    )
    assert shot.status_code == 200, shot.text
    _proof(client, cid, "Overhead", {
        "panels": [{"id": "p0", "src": shot.json()["path"], "natural": [64, 48]}],
        "points": [{"coords": "15.35, 44.2"}, {"coords": "15.36, 44.21", "label": "rooftop", "pov": True}],
        "coordsText": "15.35, 44.2",
    })
    [event] = _export(client, cid, proof="Overhead")["events"]
    assert event["azimut:points"] == [{"lat": 15.36, "lng": 44.21, "label": "rooftop", "pov": True}]
    assert "points" not in event.get("proof", {})


def _age_the_spec(cid: str, name: str) -> None:
    """The proof's spec as if saved long ago, so a later change has to show."""
    path = Case.open(cid).resolve_inside(layout.proof_spec_rel(name))
    spec = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**spec, "updated_at": "2020-01-01T00:00:00Z"}), encoding="utf-8")


def test_an_edit_in_details_moves_the_event_on(client):
    """Details edits the date and the sentence on the entity, never the spec."""
    _sign(client)
    cid, _photo = _harbour(client)
    _age_the_spec(cid, "Harbour strike")
    proof = Case.open(cid).find_entity(attr="spec", value=layout.proof_spec_rel("Harbour strike"))
    res = client.patch(f"/api/cases/{cid}/entities/{proof['id']}",
                       json={"attrs": {"when": "2026-03-15", "notes": "Edited in Details."}})
    assert res.status_code == 200, res.text
    assert workqueue.wait_until_idle(timeout=180)  # nothing filed moves the case on after the export
    [event] = _export(client, cid, proof="Harbour strike")["events"]
    assert event["time"][0]["value"] == "2026-03-15"
    assert event["proof"]["text"] == "Edited in Details."
    assert event["updated_at"] > "2020-01-01T00:00:00Z"
    assert event["updated_at"] == Case.open(cid).updated_at()


def test_a_precision_edit_on_the_place_moves_the_event_on(client):
    _sign(client)
    cid, _photo = _harbour(client)
    _age_the_spec(cid, "Harbour strike")
    case = Case.open(cid)
    place = next(e for e in case.list_entities() if e["type"] == "place" and e["attrs"]["lat"] == 48.8584)
    case.update_entity(place["id"], {"attrs": {"radius_m": 100}})
    [event] = _export(client, cid, proof="Harbour strike")["events"]
    assert event["location"]["radius_m"] == 100
    assert event["updated_at"] > "2020-01-01T00:00:00Z"


def test_a_case_never_changed_before_it_was_made(client):
    _sign(client)
    cid, _photo = _harbour(client)
    [case] = _export(client, cid)["cases"]
    assert case["updated_at"] >= case["created_at"]


def test_an_unnamed_proof_is_titled_by_where_it_stands(client):
    _sign(client)
    cid = _case(client)
    photo = _upload(client, cid, "photo.png", _png())
    saved = _proof(client, cid, "", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}], "coordsText": "15.35, 44.2",
    })
    [event] = _export(client, cid, proof=saved["name"])["events"]
    assert event["title"] == "15.350000, 44.200000"


def test_the_derivation_reaches_the_footage_and_keeps_the_frames_out(client):
    """A collage of two photos: the photos are the sources, the collage the analyst made is not."""
    _sign(client)
    cid = _case(client)
    left = _upload(client, cid, "left.png", _png((10, 10, 10)))
    right = _upload(client, cid, "right.png", _png((200, 200, 200)))
    collage = client.post(f"/api/cases/{cid}/inspect/compose", json={
        "width": 120, "height": 60, "label": "Both",
        "nodes": [{"src": {"path": left["path"]}, "quad": [[0, 0], [60, 0], [60, 60], [0, 60]]},
                  {"src": {"path": right["path"]}, "quad": [[60, 0], [120, 0], [120, 60], [60, 60]]}],
    })
    assert collage.status_code == 200, collage.text
    _proof(client, cid, "Both sides", {
        "panels": [{"id": "p0", "src": collage.json()["item"]["path"], "natural": [120, 60]}],
        "coordsText": "15.35, 44.2", "when": "2026-03-14",
    })
    document = _export(client, cid, proof="Both sides")
    digests = {source["media"]["sha256"] for source in document["sources"]}
    assert digests == {left["sha256"], right["sha256"]}
    [event] = document["events"]
    assert event["time"][0]["source"] in {source["id"] for source in document["sources"]}


@needs_ffmpeg
def test_the_footage_leads_the_citations_whatever_the_panel_order(client, tmp_path):
    """A capture laid out before a frame of the clip: the clip is still cited first, so a
    reader taking the first source for what was filmed lands on the footage."""
    _sign(client)
    cid = _case(client)
    clip = _video(client, cid, tmp_path)
    cut = client.post(f"/api/cases/{cid}/inspect/save-frames", json={"items": [{"path": clip["path"], "time": 1.5}]})
    assert cut.status_code == 200, cut.text
    frame = cut.json()["saved"][0]["item"]["path"]
    pass_ = media_engine.import_image(
        Case.open(cid), Image.new("RGB", (64, 48), (90, 60, 30)), "s2.png",
        {"type": "satellite", "provider": "sentinel2~TRUE_COLOR~2026-05-01~2026-05-31",
         "attribution": "Contains modified Copernicus Sentinel data", "imagery_date": "2026-05-12"},
        by="satellite", entity_type="capture", extra_attrs={"lat": 15.35, "lon": 44.2}, title="Sentinel pass",
        dedupe=False,
    )["item"]
    _proof(client, cid, "Capture first", {
        "panels": [{"id": "p0", "src": pass_["path"], "natural": [64, 48]},
                   {"id": "p1", "src": frame, "natural": [64, 48]}],
        "coordsText": "15.35, 44.2", "when": "2026-03-14",
    })
    document = _export(client, cid, proof="Capture first")
    by_digest = {source["media"]["sha256"]: source["id"] for source in document["sources"]}
    [event] = document["events"]
    assert [cited["id"] for cited in event["sources"]] == [by_digest[clip["sha256"]], by_digest[pass_["sha256"]]]
    # no role: a proof never states one
    assert all("role" not in cited for cited in event["sources"])
    assert event["time"][0]["source"] == by_digest[clip["sha256"]]


@needs_ffmpeg
def test_moments_ride_on_the_footage_the_proof_states_them_in(client, tmp_path):
    _sign(client)
    cid = _case(client)
    clip = _video(client, cid, tmp_path)
    photo = _upload(client, cid, "photo.png", _png())
    _proof(client, cid, "Passage", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}],
        "coordsText": "15.35, 44.2", "when": "2026-03-14",
        "scene": {"video": clip["path"], "moments": [{"start": 1.0, "end": 2.5}, {"start": 3.0, "end": None}]},
    })
    _proof(client, cid, "Whole", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}],
        "coordsText": "15.36, 44.21",
        "scene": {"video": clip["path"], "moments": []},
    })
    document = _export(client, cid, proof="Passage")
    by_digest = {source["media"]["sha256"]: source["id"] for source in document["sources"]}
    [event] = document["events"]
    footage = by_digest[clip["sha256"]]
    assert {"id": footage, "azimut:moments": [{"start": 1.0, "end": 2.5}, {"start": 3.0, "end": None}]} in event["sources"]
    assert {"id": by_digest[photo["sha256"]]} in event["sources"]
    assert event["time"][0]["source"] == footage

    [whole] = _export(client, cid, proof="Whole")["events"]
    assert all("azimut:moments" not in cited for cited in whole["sources"])


def _cut(client, cid: str, video: str, *times: float) -> list[str]:
    res = client.post(f"/api/cases/{cid}/inspect/save-frames",
                      json={"items": [{"path": video, "time": time} for time in times]})
    assert res.status_code == 200, res.text
    return [one["item"]["path"] for one in res.json()["saved"]]


def _esri(cid: str, name: str = "Oceanside z17.png") -> dict[str, Any]:
    """A capture of Esri's imagery, as Satellite files one."""
    return media_engine.import_image(
        Case.open(cid), Image.new("RGB", (64, 48), (40, 90, 60)), name,
        {"type": "satellite", "provider": "esri-world-imagery",
         "attribution": "Esri, Maxar, Earthstar Geographics", "imagery_date": "2025-02-20"},
        by="satellite", entity_type="capture", extra_attrs={"lat": 33.2597, "lon": -117.4365}, title=name,
        dedupe=False,
    )["item"]


@needs_ffmpeg
def test_each_cited_video_names_the_seconds_of_the_frames_the_proof_shows(client, tmp_path):
    """The demo case, built: Inspect cut frames of a clip at 1.2 s and 2.65 s, and each
    proof lays one or two out beside a capture. Its citation of the clip names the seconds
    it shows (`azimut:frames`), once each and in order; a proof about the clip that shows
    no frame of it names none, and a capture never does."""
    _sign(client)
    cid = _case(client)
    clip = _video(client, cid, tmp_path)
    late, early = _cut(client, cid, clip["path"], 2.65, 1.2)
    esri = _esri(cid)
    _proof(client, cid, "Shoreline and rail line", {
        "panels": [{"id": "p0", "src": esri["path"], "natural": [64, 48]},
                   {"id": "p1", "src": early, "natural": [64, 48]}],
        "coordsText": "33.259707, -117.436515",
    })
    _proof(client, cid, "Candidate check", {
        "panels": [{"id": "p0", "src": late, "natural": [64, 48]},
                   {"id": "p1", "src": early, "natural": [64, 48]},
                   {"id": "p2", "src": early, "natural": [64, 48]}],
        "coordsText": "33.37194, -117.55611",
    })
    _proof(client, cid, "Whole clip", {
        "panels": [{"id": "p0", "src": esri["path"], "natural": [64, 48]}],
        "coordsText": "33.26, -117.44",
        "scene": {"video": clip["path"], "moments": []},
    })
    document = _export(client, cid)
    by_digest = {source["media"]["sha256"]: source["id"] for source in document["sources"]}
    footage = by_digest[clip["sha256"]]
    events = {event["title"]: event for event in document["events"]}
    assert events["Shoreline and rail line"]["sources"] == [
        {"id": footage, "azimut:frames": [1.2]}, {"id": by_digest[esri["sha256"]]},
    ]
    assert events["Candidate check"]["sources"] == [{"id": footage, "azimut:frames": [1.2, 2.65]}]
    assert events["Whole clip"]["sources"] == [{"id": footage}, {"id": by_digest[esri["sha256"]]}]
    # one proof exported alone says the same
    [alone] = _export(client, cid, proof="Shoreline and rail line")["events"]
    assert alone["sources"][0]["azimut:frames"] == [1.2]


@needs_ffmpeg
def test_the_frames_are_read_through_the_derivation_on_the_collected_clips_clock(client, tmp_path):
    """A collage laying the clip at two instants beside a frame of it, a Horizon capture
    made over a frame, a frame of an enhanced copy and one of a clip cut from 1 s on: every
    second is stated on the clip the case collected, on its own clock."""
    _sign(client)
    cid = _case(client)
    clip = _video(client, cid, tmp_path)
    frame, under = _cut(client, cid, clip["path"], 1.2, 2.65)
    quad = [[0, 0], [64, 0], [64, 48], [0, 48]]
    collage = client.post(f"/api/cases/{cid}/inspect/compose", json={
        "width": 200, "height": 60, "background": None, "label": "Strip",
        "nodes": [{"src": {"path": clip["path"], "time": 0.5}, "quad": quad},
                  {"src": {"path": frame}, "quad": quad},
                  {"src": {"path": clip["path"], "time": 3.0}, "quad": quad}],
    })
    assert collage.status_code == 200, collage.text
    horizon = client.post(
        f"/api/cases/{cid}/horizon/captures",
        files={"image": ("capture.png", io.BytesIO(_png((30, 40, 90))), "image/png")},
        data={"filename": "Ridge", "lat": "33.26", "lon": "-117.44", "heading": "303", "fov": "30", "photo": under},
    )
    assert horizon.status_code == 200, horizon.text
    enhanced = client.post(f"/api/cases/{cid}/inspect/enhance-video",
                           json={"path": clip["path"], "params": {"brightness": 2}})
    assert enhanced.status_code == 200, enhanced.text
    [brighter] = _cut(client, cid, enhanced.json()["item"]["path"], 2.0)
    cut_path = tmp_path / "cut.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=64x48:r=10:d=2",
         "-pix_fmt", "yuv420p", str(cut_path)],
        check=True,
    )
    post_clip = media_engine.import_produced_file(
        Case.open(cid), cut_path, "For the post.mp4",
        {"type": "inspect", "op": "clip", "from": clip["path"], "start": 1.0, "end": 3.0}, by="proof",
    )["item"]["path"]
    [from_cut] = _cut(client, cid, post_clip, 0.5)
    _proof(client, cid, "Derived", {
        "panels": [{"id": "p0", "src": collage.json()["item"]["path"], "natural": [200, 60]},
                   {"id": "p1", "src": horizon.json()["path"], "natural": [80, 60]},
                   {"id": "p2", "src": brighter, "natural": [64, 48]},
                   {"id": "p3", "src": from_cut, "natural": [64, 48]}],
        "coordsText": "33.259707, -117.436515",
    })
    document = _export(client, cid, proof="Derived")
    by_digest = {source["media"]["sha256"]: source["id"] for source in document["sources"]}
    [event] = document["events"]
    # everything here was made from the clip, so the clip is all the event cites
    assert event["sources"] == [{"id": by_digest[clip["sha256"]], "azimut:frames": [0.5, 1.2, 1.5, 2.0, 2.65, 3.0]}]


@needs_ffmpeg
def test_footage_made_from_the_clip_names_its_frames_on_its_own_clock(client, tmp_path):
    """A proof cut from an enhanced copy, or from a clip made for a post, cites that video
    as its footage. The footage names the seconds of its own frames, and the collected
    clip names the same frames on its clock, so the import lands at the right second."""
    _sign(client)
    cid = _case(client)
    clip = _video(client, cid, tmp_path)
    enhanced = client.post(f"/api/cases/{cid}/inspect/enhance-video",
                           json={"path": clip["path"], "params": {"brightness": 2}})
    assert enhanced.status_code == 200, enhanced.text
    brighter = enhanced.json()["item"]
    [frame] = _cut(client, cid, brighter["path"], 2.0)
    _proof(client, cid, "On the brighter copy", {
        "panels": [{"id": "p0", "src": frame, "natural": [64, 48]}],
        "coordsText": "33.259707, -117.436515",
    })
    cut_path = tmp_path / "cut.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=64x48:r=10:d=2",
         "-pix_fmt", "yuv420p", str(cut_path)],
        check=True,
    )
    post_clip = media_engine.import_produced_file(
        Case.open(cid), cut_path, "For the post.mp4",
        {"type": "inspect", "op": "clip", "from": clip["path"], "start": 1.0, "end": 3.0}, by="proof",
    )["item"]
    [from_cut] = _cut(client, cid, post_clip["path"], 0.5)
    _proof(client, cid, "On the post clip", {
        "panels": [{"id": "p0", "src": from_cut, "natural": [64, 48]}],
        "coordsText": "33.259707, -117.436515",
    })
    document = _export(client, cid)
    by_digest = {source["media"]["sha256"]: source["id"] for source in document["sources"]}
    events = {event["title"]: event for event in document["events"]}
    on_copy = events["On the brighter copy"]["sources"]
    assert on_copy[0] == {"id": by_digest[brighter["sha256"]], "azimut:frames": [2.0]}
    assert {"id": by_digest[clip["sha256"]], "azimut:frames": [2.0]} in on_copy
    on_cut = events["On the post clip"]["sources"]
    assert on_cut[0] == {"id": by_digest[post_clip["sha256"]], "azimut:frames": [0.5]}
    assert {"id": by_digest[clip["sha256"]], "azimut:frames": [1.5]} in on_cut


def test_a_downloaded_file_says_who_posted_it_when_and_where_it_is_archived(client):
    _sign(client)
    cid = _case(client)
    case = Case.open(cid)
    scratch = config.workspace_root() / "post.jpg"
    Image.new("RGB", (40, 30), (1, 2, 3)).save(scratch, "JPEG")
    filed = media_engine.import_produced_file(case, scratch, "post.jpg", {
        "type": "download", "url": "https://x.com/port_watch/status/1900", "downloader": "yt-dlp",
        "uploader": "Port Watch", "extractor": "twitter", "upload_date": "20260314",
    }, by="import")
    case.add_entity("bookmark", "Port Watch post", attrs={
        "url": "https://twitter.com/port_watch/status/1900?s=20",
        "archive_url": "https://web.archive.org/web/20260315000000/https://x.com/port_watch/status/1900",
        "archived_at": "2026-03-15T00:00:00Z",
    }, by="capture-extension")
    _proof(client, cid, "Quay", {
        "panels": [{"id": "p0", "src": filed["item"]["path"], "natural": [40, 30]}], "coordsText": "15.35, 44.2",
    })
    [source] = _export(client, cid, proof="Quay")["sources"]
    assert source["publisher"] == {"name": "Port Watch", "platform": "twitter"}
    assert source["links"] == [{
        "url": "https://x.com/port_watch/status/1900",
        "posted_at": "2026-03-14",
        "archive": {
            "url": "https://web.archive.org/web/20260315000000/https://x.com/port_watch/status/1900",
            "provider": "wayback",
            "archived_at": "2026-03-15T00:00:00Z",
        },
    }]
    assert source["media"]["mime"] == "image/jpeg"
    assert "capture_device" not in source


def test_an_address_written_in_capitals_is_written_as_osa_takes_it(client):
    _sign(client)
    cid = _case(client)
    photo = _upload(client, cid, "photo.png", _png())
    case = Case.open(cid)
    entity = case.find_entity(attr="path", value=photo["path"])
    case.update_entity(entity["id"], {"attrs": {
        "source_url": "HTTPS://t.me/x/42",
        "archive_url": "HTTP://Archive.ph/AbC12", "archived_at": "2026-03-15T00:00:00Z",
    }})
    _proof(client, cid, "Capitals", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}], "coordsText": "15.35, 44.2",
    })
    [source] = _export(client, cid, proof="Capitals")["sources"]
    assert source["links"] == [{
        "url": "https://t.me/x/42",
        "archive": {"url": "http://Archive.ph/AbC12", "provider": "archive_today", "archived_at": "2026-03-15T00:00:00Z"},
    }]
    # what still is not an address OSA takes is left out, never written
    assert osa._address("https://") is None
    assert osa._address("ftp://example.org/a") is None
    assert osa._address("https://example.org/a b") is None


def test_a_login_in_an_address_never_leaves_in_an_export(client):
    assert osa._address("https://u:p@example.org/x") == "https://example.org/x"
    assert osa._address("HTTPS://user@Example.org:8443/x?q=1#f") == "https://Example.org:8443/x?q=1#f"
    assert osa._address("http://u:p@[2001:db8::1]:8080/x") == "http://[2001:db8::1]:8080/x"
    _sign(client)
    cid = _case(client)
    photo = _upload(client, cid, "photo.png", _png(), source_url="https://analyst:secret@t.me/x/42")
    _proof(client, cid, "Login", {
        "panels": [{"id": "p0", "src": photo["path"], "natural": [64, 48]}], "coordsText": "15.35, 44.2",
    })
    res = client.get(f"/api/cases/{cid}/osa", params={"proof": "Login"})
    assert "secret" not in res.text and "analyst:" not in res.text
    assert res.json()["sources"][0]["links"] == [{"url": "https://t.me/x/42"}]


def test_only_a_capture_taken_from_orbit_says_satellite(client):
    """Esri, Wayback, Mapbox and Google are mosaics that turn aerial at high zoom, and a
    map site's screenshot is whatever the site drew: only a satellite's own layer says so."""
    _sign(client)
    cid = _case(client)
    client.put("/api/settings/keys", json={"google_js": "AIza.js"})
    mosaic = client.post(
        f"/api/cases/{cid}/satellite/screenshot",
        files={"image": ("shot.png", _png((40, 80, 40)), "image/png")},
        data={"lat": "15.35", "lon": "44.2", "zoom": "18", "provider": "google-js"},
    )
    assert mosaic.status_code == 200, mosaic.text
    token = client.post("/api/settings/ingest-token").json()["ingest_token"]
    pages = {
        "satellite": "https://www.google.com/maps/@15.35,44.2,500m/data=!3m1!1e3",
        "road map": "https://www.google.com/maps/@15.35,44.2,17z",
    }
    taken = {}
    for shade, (kind, page) in enumerate(pages.items()):
        res = client.post("/api/ingest/screenshot", headers={"X-Azimut-Token": token},
                          files={"image": ("shot.png", _png((30, 60, 90 + shade)), "image/png")},
                          data={"url": page, "lat": "15.35", "lon": "44.2", "zoom": "17", "case_id": cid})
        assert res.status_code == 200, res.text
        taken[kind] = res.json()["path"]
    # a Sentinel-2 pass, filed as the satellite tab files one
    pass_ = media_engine.import_image(
        Case.open(cid), Image.new("RGB", (64, 48), (90, 60, 30)), "s2.png",
        {"type": "satellite", "provider": "sentinel2~TRUE_COLOR~2026-05-01~2026-05-31",
         "attribution": "Contains modified Copernicus Sentinel data", "imagery_date": "2026-05-12"},
        by="satellite", entity_type="capture", extra_attrs={"lat": 15.35, "lon": 44.2}, title="Sentinel pass",
        dedupe=False,
    )["item"]["path"]
    files = [mosaic.json()["path"], taken["satellite"], taken["road map"], pass_]
    _proof(client, cid, "From above", {
        "panels": [{"id": f"p{i}", "src": src, "natural": [64, 48]} for i, src in enumerate(files)],
        "coordsText": "15.35, 44.2",
    })
    document = _export(client, cid, proof="From above")
    by_digest = {
        entity["attrs"]["sha256"]: entity["attrs"]["path"]
        for entity in Case.open(cid).list_entities() if entity["type"] == "capture"
    }
    device = {by_digest[source["media"]["sha256"]]: source.get("capture_device") for source in document["sources"]}
    assert device == {files[0]: None, files[1]: None, files[2]: None, pass_: "satellite"}
    # each capture keeps the credit it was burned with
    assert all(source["media"].get("credit") for source in document["sources"])
    assert any("Google" in source["media"]["credit"] for source in document["sources"])
    # no date: a capture was taken when the provider flew over, so nothing is observed
    assert "time" not in document["events"][0]


def test_orbital_is_read_off_the_provider_id(client):
    cid = _case(client)
    reader = osa._Reader(Case.open(cid), {"name": "@analyst"}, "4f1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f70")
    orbital = ["sentinel2", "sentinel2~TRUE_COLOR~2026-05-01~2026-05-31", "sentinel1~2026-05-12",
               "s2cloudless~2024"]
    for provider in orbital:
        assert reader._from_orbit({}, {"type": "satellite", "provider": provider}) is True, provider
    for provider in ["esri-world-imagery", "esri-wayback~12345", "mapbox-satellite", "google-satellite",
                     "google-js", "osm", "my-own-tiles", ""]:
        assert reader._from_orbit({}, {"type": "satellite", "provider": provider}) is False, provider
    street = "https://www.google.com/maps/@15.35,44.2,3a,75y,90t/data=!3m6!1e1!3m4!1sx!2e0!7i1!8i1"
    assert reader._from_orbit({}, {"type": "screenshot", "imagery_mode": "satellite", "source_url": street}) is False
    assert reader._from_orbit({}, {"type": "screenshot", "imagery_mode": "satellite", "site": "copernicus-browser"}) is False
    assert reader._from_orbit({}, {"type": "horizon"}) is False


def test_every_orbital_id_is_a_provider_the_app_has(tmp_workspace):
    """`osa.ORBITAL` names providers by id; one renamed in `tiles` would quietly stop
    saying satellite."""
    settings = config.load_settings()
    settings["api_keys"] = {"sentinelhub": "inst"}
    settings["sentinel1_layer"] = "RADAR"
    config.save_settings(settings)
    known = {provider.id: provider for provider in (*tiles.BUILTIN_PROVIDERS, *tiles.all_providers())}
    for base in osa.ORBITAL:
        assert base in known and known[base].imagery, base


# -- who signs ---------------------------------------------------------------------------


def test_an_export_with_nobody_to_sign_it_says_where_the_name_is_set(client):
    cid, _photo = _harbour(client)
    for path in (f"/api/cases/{cid}/osa", f"/api/cases/{cid}/osa/package"):
        res = client.get(path, params={"proof": "Harbour strike"})
        assert (res.status_code, res.json()["detail"]) == (422, osa.NO_AUTHOR)
    # a name asked for signs it, and the Settings name signs it once set
    asked = _export(client, cid, author="Field team")
    assert asked["events"][0]["authors"] == asked["cases"][0]["authors"] == [{"name": "Field team"}]
    _sign(client, "@harbour_analyst")
    assert _export(client, cid)["events"][0]["authors"] == [{"name": "@harbour_analyst"}]
    assert _export(client, cid, author="Field team")["events"][0]["authors"] == [{"name": "Field team"}]


def test_the_handle_signs_with_the_website_beside_it(client):
    cid, _photo = _harbour(client)
    res = client.put("/api/settings/prefs", json={"signature_handle": "@harbour_analyst", "report_site": "osint.example.org"})
    assert res.status_code == 200, res.text
    document = _export(client, cid)
    signed = [{"name": "@harbour_analyst", "url": "https://osint.example.org/"}]
    assert document["cases"][0]["authors"] == document["events"][0]["authors"] == signed
    # a name asked for is somebody else's: the analyst's site is not theirs
    assert _export(client, cid, author="Field team")["events"][0]["authors"] == [{"name": "Field team"}]


# -- the case's OSA id -------------------------------------------------------------------


def test_only_an_export_that_succeeds_keeps_the_case_id(client, monkeypatch):
    cid, _photo = _harbour(client)
    held = lambda: (Case.open(cid).read().get("osa_id"), Case.open(cid).get_setting("osa_id"))  # noqa: E731
    assert client.get(f"/api/cases/{cid}/osa").status_code == 422  # nobody to sign
    _sign(client)
    assert client.get(f"/api/cases/{cid}/osa", params={"proof": "Nowhere"}).status_code == 404
    monkeypatch.setattr(osa, "MAX_PACKAGE_BYTES", 100)
    assert client.get(f"/api/cases/{cid}/osa/package").status_code == 413
    assert client.head(f"/api/cases/{cid}/osa/package").status_code == 413
    assert held() == (None, None)
    # a HEAD that would succeed answers no document to carry the id, so keeps none either
    monkeypatch.setattr(osa, "MAX_PACKAGE_BYTES", 10**9)
    assert client.head(f"/api/cases/{cid}/osa/package").status_code == 200
    assert held() == (None, None)

    document = _export(client, cid)
    assert held() == (document["cases"][0]["id"],) * 2


def _settled_manifest(cid: str) -> bytes:
    """The manifest once the background work queued by filing has run: the link pass
    writes its mark into it, and a slow machine would otherwise run it mid-test."""
    assert workqueue.wait_until_idle(timeout=180)
    return layout.manifest(Case.open(cid).path).read_bytes()


def _drop_manifest_copy(cid: str) -> None:
    """A manifest written back without the id, as one restored before the database kept it."""
    manifest = Case.open(cid).read()
    del manifest["osa_id"]
    layout.manifest(Case.open(cid).path).write_text(json.dumps(manifest), encoding="utf-8")


def test_a_copy_of_the_case_id_that_went_missing_is_written_back(client):
    """The id is kept twice; the next export that succeeds gives the copy that lost it
    back its value, and a read alone writes nothing."""
    _sign(client)
    cid, _photo = _harbour(client)
    sent = _export(client, cid)["cases"][0]["id"]

    Case.open(cid).set_setting("osa_id", None)  # a database the Doctor rebuilt
    assert Case.open(cid).osa_id() == sent
    assert Case.open(cid).get_setting("osa_id") is None
    assert _export(client, cid)["cases"][0]["id"] == sent
    assert Case.open(cid).get_setting("osa_id") == sent

    _drop_manifest_copy(cid)
    before = _settled_manifest(cid)
    assert Case.open(cid).osa_id() == sent
    assert layout.manifest(Case.open(cid).path).read_bytes() == before
    assert _export(client, cid, proof="Harbour strike")["events"]
    assert Case.open(cid).read()["osa_id"] == sent

    # held in both, an export writes nothing
    before = _settled_manifest(cid)
    _export(client, cid)
    assert layout.manifest(Case.open(cid).path).read_bytes() == before


def test_a_refused_export_or_a_head_leaves_a_missing_copy_missing(client, monkeypatch):
    _sign(client)
    cid, _photo = _harbour(client)
    sent = _export(client, cid)["cases"][0]["id"]

    Case.open(cid).set_setting("osa_id", None)
    assert client.get(f"/api/cases/{cid}/osa", params={"proof": "Nowhere"}).status_code == 404
    monkeypatch.setattr(osa, "MAX_PACKAGE_BYTES", 100)
    assert client.get(f"/api/cases/{cid}/osa/package").status_code == 413
    assert Case.open(cid).get_setting("osa_id") is None
    monkeypatch.setattr(osa, "MAX_PACKAGE_BYTES", 10**9)

    Case.open(cid).set_setting("osa_id", sent)
    _drop_manifest_copy(cid)
    before = _settled_manifest(cid)
    assert client.head(f"/api/cases/{cid}/osa/package").status_code == 200
    # nothing written, the manifest's updated_at included
    assert layout.manifest(Case.open(cid).path).read_bytes() == before


def test_a_restored_manifest_keeps_the_case_id(client):
    from azimut.workspace import restore_manifest

    _sign(client)
    cid, _photo = _harbour(client)
    sent = _export(client, cid)
    workqueue.wait_until_idle(timeout=60)
    layout.manifest(Case.open(cid).path).unlink()
    restore_manifest(cid)
    after = _export(client, cid)
    assert after["cases"][0]["id"] == sent["cases"][0]["id"]
    assert [e["id"] for e in after["events"]] == [e["id"] for e in sent["events"]]


# -- the package -------------------------------------------------------------------------


def test_the_package_holds_the_document_and_each_file_by_its_digest(client):
    _sign(client)
    cid, photo = _harbour(client)
    res = client.get(f"/api/cases/{cid}/osa/package", params={"proof": "Harbour strike"})
    assert res.status_code == 200, res.text
    assert res.headers["content-type"] == "application/zip"
    assert "Harbour%20strike.osa.zip" in res.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(res.content)) as archive:
        names = archive.namelist()
        document = json.loads(archive.read(osa.PACKAGE_DOCUMENT))
        assert_osa(document)
        png = hashlib.sha256(
            Case.open(cid).resolve_inside(layout.proof_export_rel("Harbour strike")).read_bytes()
        ).hexdigest()
        assert sorted(names) == sorted([osa.PACKAGE_DOCUMENT, f"files/{png}.png", f"files/{photo['sha256']}.png"])
        named = {source["media"]["sha256"] for source in document["sources"]}
        named |= {image["sha256"] for event in document["events"] for image in event["proof"]["media"]}
        for name in names[1:]:
            digest = name.removeprefix("files/").split(".")[0]
            assert digest in named
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest


def test_the_package_leaves_out_a_file_whose_bytes_changed(client):
    _sign(client)
    cid, photo = _harbour(client)
    Case.open(cid).resolve_inside(photo["path"]).write_bytes(_png((1, 1, 1)))
    res = client.get(f"/api/cases/{cid}/osa/package")
    with zipfile.ZipFile(io.BytesIO(res.content)) as archive:
        assert f"files/{photo['sha256']}.png" not in archive.namelist()
        document = json.loads(archive.read(osa.PACKAGE_DOCUMENT))
    # its digest stays in the document, as OSA allows for a file a package leaves out
    assert photo["sha256"] in {source["media"]["sha256"] for source in document["sources"]}


def test_head_answers_what_the_package_would_and_sends_nothing(client):
    _sign(client)
    cid, _photo = _harbour(client)
    res = client.head(f"/api/cases/{cid}/osa/package", params={"proof": "Harbour strike"})
    assert res.status_code == 200
    assert res.content == b""
    assert res.headers["content-type"] == "application/zip"
    assert "Harbour%20strike.osa.zip" in res.headers["content-disposition"]
    assert client.head(f"/api/cases/{cid}/osa/package", params={"proof": "Nowhere"}).status_code == 404


def test_the_package_is_refused_past_its_bounds(client, monkeypatch):
    _sign(client)
    cid, _photo = _harbour(client)
    monkeypatch.setattr(osa, "MAX_PACKAGE_BYTES", 100)
    res = client.get(f"/api/cases/{cid}/osa/package")
    assert res.status_code == 413
    assert res.json()["detail"].startswith("These files weigh ")
    assert res.json()["detail"].endswith("Export without files, or one proof at a time.")
    monkeypatch.setattr(osa, "MAX_PACKAGE_BYTES", 10**9)
    monkeypatch.setattr(osa, "MAX_PACKAGE_FILES", 1)
    assert client.get(f"/api/cases/{cid}/osa/package").status_code == 413
    # the document alone is never refused for its files
    assert client.get(f"/api/cases/{cid}/osa").status_code == 200


# -- the full case -----------------------------------------------------------------------


def test_the_full_case_exports_and_validates(client):
    """Every tool's artifact in one case: the export reads past what it does not map."""
    import fullcase

    _sign(client)
    full = fullcase.build_full_case(client)
    # its proofs state no point, so none is an event; a located one on its photo is
    res = client.get(f"/api/cases/{full.case_id}/osa")
    assert (res.status_code, res.json()["detail"]) == (422, osa.NOTHING)
    _proof(client, full.case_id, "Located", {
        "panels": [{"id": "p0", "src": full.photo, "natural": [80, 60]},
                   {"id": "p1", "src": full.collage, "natural": [200, 120]},
                   {"id": "p2", "src": full.capture, "natural": [80, 60]}],
        "coordsText": "48.8584, 2.2945", "when": "2026-03-14",
    })
    res = client.get(f"/api/cases/{full.case_id}/osa")
    assert res.headers["x-azimut-left-out"] == "2"  # the two proofs with no point
    document = res.json()
    assert_osa(document)
    assert document["cases"][0]["title"] == "Full case"
    [event] = document["events"]
    assert event["title"] == "Located"
    package = client.get(f"/api/cases/{full.case_id}/osa/package")
    assert package.status_code == 200
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        assert_osa(json.loads(archive.read(osa.PACKAGE_DOCUMENT)))
        assert len(archive.namelist()) == 1 + len({s["media"]["sha256"] for s in document["sources"]}) + 1
