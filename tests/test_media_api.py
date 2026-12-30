"""Media Library: upload, dedupe, listing, file serving, deletion."""

import io
import json
import sys
import threading
from pathlib import Path

import graph_read
import pytest
import time

from fakeydl import install_fake_ydl, png_bytes
from jobwait import WAIT, job_result, wait_for_job
from PIL import Image

from azimut.engine.media import safe_filename
from azimut.workspace import Case, CaseError


def _upload(client, cid, name, data, source_url=None):
    return client.post(
        f"/api/cases/{cid}/media/upload",
        files={"file": (name, io.BytesIO(data), "image/png")},
        **({"data": {"source_url": source_url}} if source_url is not None else {}),
    )


def test_safe_filename_sidesteps_the_windows_device_names():
    """A name reserved by Windows cannot be created there, extension or not.

    Nothing stops an analyst titling a frame "AUX", and the file would land fine
    on Linux and macOS. The case folder is meant to be copied between the three,
    so the name is defused here rather than at whichever platform breaks.
    """
    assert safe_filename("AUX.png") == "_AUX.png"
    assert safe_filename("con.mp4") == "_con.mp4"
    assert safe_filename("COM1.roof.png") == "_COM1.roof.png"
    # only the exact device names, not anything starting with one
    assert safe_filename("console.png") == "console.png"
    assert safe_filename("aux room.png") == "aux room.png"


def test_upload_and_list(client):
    cid = client.post("/api/cases", json={"name": "Media"}).json()["id"]

    res = _upload(client, cid, "frame one.png", png_bytes()).json()
    assert res["duplicate"] is False
    item = res["item"]
    assert item["kind"] == "image"
    assert item["title"] == "frame one"
    assert item["filename"] == "frame one.png"
    assert len(item["sha256"]) == 64
    assert item["thumbnail"]  # Pillow thumbnail for images always works

    listed = client.get(f"/api/cases/{cid}/media").json()
    assert [m["filename"] for m in listed] == ["frame one.png"]

    # media entity was filed with provenance
    entities = graph_read.entities(cid)
    assert entities[0]["type"] == "media"
    assert entities[0]["label"] == "frame one"
    assert entities[0]["provenance"]["by"] == "media-library"

    # the file and its thumbnail are served
    assert client.get(f"/files/{cid}/{item['path']}").status_code == 200
    assert client.get(f"/files/{cid}/{item['thumbnail']}").status_code == 200


def test_media_list_reports_thumb_state(client):
    cid = client.post("/api/cases", json={"name": "Thumbs"}).json()["id"]
    _upload(client, cid, "shot.png", png_bytes())

    item = client.get(f"/api/cases/{cid}/media").json()[0]
    assert item["thumb_state"] == "ready"  # image thumbnails render inline


def test_media_list_sees_a_thumbnail_that_left_the_disk(client):
    cid = client.post("/api/cases", json={"name": "Evicted"}).json()["id"]
    _upload(client, cid, "kept.png", png_bytes())
    _upload(client, cid, "gone.png", png_bytes(color=(1, 2, 3)))
    rows = {item["filename"]: item for item in client.get(f"/api/cases/{cid}/media").json()}
    case = Case.open(cid)
    case.resolve_inside(rows["gone.png"]["thumbnail"]).unlink()

    rows = {item["filename"]: item for item in client.get(f"/api/cases/{cid}/media").json()}
    assert rows["kept.png"]["thumb_state"] == "ready"
    assert rows["gone.png"]["thumbnail"] is None and rows["gone.png"]["thumb_state"] == "none"


def test_the_files_on_disk_are_told_by_folder_and_never_outside_the_case(client):
    cid = client.post("/api/cases", json={"name": "On disk"}).json()["id"]
    _upload(client, cid, "shot.png", png_bytes())
    case = Case.open(cid)
    assert case.on_disk([]) == set()
    assert case.on_disk(["media/shot.png", "media/other.png", "nowhere/x.png"]) == {"media/shot.png"}
    # as `exists` says it: the folder itself, and a path written another way
    assert case.on_disk(["media", "media/../media/shot.png"]) == {"media", "media/../media/shot.png"}
    with pytest.raises(CaseError):
        case.on_disk(["../../outside.png"])


def test_a_file_its_folder_spells_another_way_is_still_on_disk(client, monkeypatch):
    # Windows and macOS ignore case, and macOS may give an accent back in two characters
    cid = client.post("/api/cases", json={"name": "Spelled"}).json()["id"]
    _upload(client, cid, "shot.png", png_bytes())
    monkeypatch.setattr("azimut.workspace.os.listdir", lambda folder: ["SHOT.PNG"])
    assert Case.open(cid).on_disk(["media/shot.png", "media/other.png"]) == {"media/shot.png"}


def test_media_list_reports_enrichment_state(client, monkeypatch):
    from azimut.engine import workqueue
    from azimut.workspace import Case

    monkeypatch.setattr(workqueue, "start_workers", False)
    cid = client.post("/api/cases", json={"name": "Enrichment state"}).json()["id"]
    _upload(client, cid, "shot.png", png_bytes())

    assert client.get(f"/api/cases/{cid}/media").json()[0]["enrich_state"] == "queued"
    workqueue.drain(Case.open(cid))
    assert client.get(f"/api/cases/{cid}/media").json()[0]["enrich_state"] == "ready"


def test_video_thumbnail_is_queued_then_regenerated(client, monkeypatch):
    from azimut.engine import thumbnails, workqueue
    from azimut.workspace import Case

    # drive the queue by hand: disable the background worker, force a rendering
    # that always succeeds so the test never depends on a real ffmpeg.
    monkeypatch.setattr(workqueue, "start_workers", False)
    monkeypatch.setattr(
        thumbnails, "_render", lambda mp, out, kind: (out.write_bytes(b"\xff\xd8jpg"), True)[1]
    )
    cid = client.post("/api/cases", json={"name": "Video"}).json()["id"]
    client.post(
        f"/api/cases/{cid}/media/upload",
        files={"file": ("clip.mp4", io.BytesIO(b"bytes"), "video/mp4")},
    )

    item = client.get(f"/api/cases/{cid}/media").json()[0]
    assert item["thumbnail"] is None and item["thumb_state"] == "queued"

    workqueue.drain(Case.open(cid))  # the worker's work, run synchronously
    item = client.get(f"/api/cases/{cid}/media").json()[0]
    assert item["thumb_state"] == "ready" and item["thumbnail"]


def test_regenerate_queues_missing_thumbnails(client, monkeypatch):
    from azimut.engine import workqueue

    monkeypatch.setattr(workqueue, "start_workers", False)
    cid = client.post("/api/cases", json={"name": "Regen"}).json()["id"]
    # an image whose cached thumbnail is then removed (as budget eviction would)
    item = _upload(client, cid, "shot.png", png_bytes()).json()["item"]
    from azimut.workspace import Case

    Case.open(cid).resolve_inside(item["thumbnail"]).unlink()

    res = client.post(f"/api/cases/{cid}/media/thumbnails/regenerate", json={}).json()
    assert res["queued"] == 1  # the now-missing thumbnail is re-queued
    assert client.get(f"/api/cases/{cid}/media").json()[0]["thumb_state"] == "queued"


def test_enrich_backfill_queues_only_items_below_the_current_version(client, monkeypatch):
    from azimut.engine import enrich as enrich_engine
    from azimut.engine import media as media_engine
    from azimut.engine import workqueue
    from azimut.workspace import Case

    monkeypatch.setattr(workqueue, "start_workers", False)
    cid = client.post("/api/cases", json={"name": "Enrich backfill"}).json()["id"]
    rel = _upload(client, cid, "shot.png", png_bytes()).json()["item"]["path"]
    case = Case.open(cid)

    workqueue.drain(case)
    assert client.post(f"/api/cases/{cid}/media/enrich", json={}).json() == {"queued": 0}

    # Simulate a sidecar written by an older enrichment version.
    media_engine.merge_item(case, rel, {"enrich_version": None})

    assert client.post(f"/api/cases/{cid}/media/enrich", json={}).json() == {"queued": 1}
    queued = case.list_jobs(kind=enrich_engine.ENRICH_KIND, state="queued")
    assert [job["payload"]["path"] for job in queued] == [rel]


def test_enrich_backfill_can_force_one_known_path(client, monkeypatch):
    from azimut.engine import workqueue
    from azimut.workspace import Case

    monkeypatch.setattr(workqueue, "start_workers", False)
    cid = client.post("/api/cases", json={"name": "Enrich one"}).json()["id"]
    rel = _upload(client, cid, "shot.png", png_bytes()).json()["item"]["path"]
    case = Case.open(cid)
    workqueue.drain(case)

    response = client.post(f"/api/cases/{cid}/media/enrich", json={"path": rel})

    assert response.json() == {"queued": 1}
    assert case.list_jobs(kind="enrich", state="queued")[0]["payload"]["path"] == rel


def test_listing_carries_category_fields(client):
    """The Media Library groups items into facets (Images/Videos/Imports/…) purely
    from ``kind`` and ``source`` — guard that both survive upload + listing."""
    cid = client.post("/api/cases", json={"name": "Facets"}).json()["id"]
    _upload(client, cid, "shot.png", png_bytes())

    item = client.get(f"/api/cases/{cid}/media").json()[0]
    assert item["kind"] == "image"  # drives the Images facet
    assert item["source"]["type"] == "upload"  # drives the Imports facet


def test_listing_derives_satellite_mode_for_legacy_extension_capture(client):
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Legacy satellite"}).json()["id"]
    media_engine.import_image(
        Case.open(cid),
        Image.new("RGB", (32, 24), (20, 80, 20)),
        "legacy-screenshot.png",
        {
            "type": "screenshot",
            "source_url": "https://www.google.com/maps/@48.8584,2.2945,2000m/data=!3m1!1e3",
        },
        entity_type="capture",
        dedupe=False,
    )

    item = client.get(f"/api/cases/{cid}/media").json()[0]
    assert item["source"]["imagery_mode"] == "satellite"


def _set(client, cid, path, **patch):
    return client.patch(f"/api/cases/{cid}/media", json={"path": path, **patch}).json()


def test_media_page_paginates(client):
    cid = client.post("/api/cases", json={"name": "Page"}).json()["id"]
    for i in range(5):
        _upload(client, cid, f"shot{i}.png", png_bytes(color=(i, 0, 0)))

    first = client.get(f"/api/cases/{cid}/media/page", params={"limit": 2}).json()
    assert len(first["items"]) == 2
    assert first["total"] == 5
    assert first["next_cursor"] == "2"

    mid = client.get(
        f"/api/cases/{cid}/media/page", params={"limit": 2, "cursor": first["next_cursor"]}
    ).json()
    assert len(mid["items"]) == 2
    assert mid["next_cursor"] == "4"

    last = client.get(
        f"/api/cases/{cid}/media/page", params={"limit": 2, "cursor": mid["next_cursor"]}
    ).json()
    assert len(last["items"]) == 1
    assert last["next_cursor"] is None


def test_media_page_query_matches_title_notes_folder(client):
    cid = client.post("/api/cases", json={"name": "Q"}).json()["id"]
    a = _upload(client, cid, "alpha.png", png_bytes(color=(1, 0, 0))).json()["item"]
    b = _upload(client, cid, "beta.png", png_bytes(color=(2, 0, 0))).json()["item"]
    _set(client, cid, a["path"], notes="bridge over the river", folder="ukraine")
    _set(client, cid, b["path"], title="Harbour view")

    hit = client.get(f"/api/cases/{cid}/media/page", params={"q": "bridge"}).json()
    assert [i["path"] for i in hit["items"]] == [a["path"]]
    # folder + a source/title term both match
    assert client.get(f"/api/cases/{cid}/media/page", params={"q": "harbour"}).json()["total"] == 1
    # two space-split terms must both be present (AND)
    assert (
        client.get(f"/api/cases/{cid}/media/page", params={"q": "bridge river"}).json()["total"]
        == 1
    )
    assert (
        client.get(f"/api/cases/{cid}/media/page", params={"q": "bridge harbour"}).json()["total"]
        == 0
    )


def test_media_page_kind_and_folder_filters(client):
    cid = client.post("/api/cases", json={"name": "Filt"}).json()["id"]
    a = _upload(client, cid, "a.png", png_bytes(color=(3, 0, 0))).json()["item"]
    _upload(client, cid, "b.png", png_bytes(color=(4, 0, 0)))
    _set(client, cid, a["path"], folder="kyiv")

    assert client.get(f"/api/cases/{cid}/media/page", params={"kind": "image"}).json()["total"] == 2
    assert (
        client.get(f"/api/cases/{cid}/media/page", params={"folder": "kyiv"}).json()["total"] == 1
    )


def test_media_page_sort_name_and_size(client):
    cid = client.post("/api/cases", json={"name": "Sort"}).json()["id"]
    small = _upload(client, cid, "s.png", png_bytes(color=(5, 0, 0), size=(16, 16))).json()["item"]
    big = _upload(client, cid, "b.png", png_bytes(color=(6, 0, 0), size=(256, 256))).json()["item"]
    small = _set(client, cid, small["path"], title="Zebra")
    big = _set(client, cid, big["path"], title="Alpha")

    by_name = client.get(f"/api/cases/{cid}/media/page", params={"sort": "name"}).json()
    assert [i["title"] for i in by_name["items"]] == ["Alpha", "Zebra"]

    by_size = client.get(f"/api/cases/{cid}/media/page", params={"sort": "size"}).json()
    assert by_size["items"][0]["path"] == big["path"]

    name_desc = client.get(
        f"/api/cases/{cid}/media/page", params={"sort": "name", "direction": "desc"}
    ).json()
    assert [item["title"] for item in name_desc["items"]] == ["Zebra", "Alpha"]

    size_asc = client.get(
        f"/api/cases/{cid}/media/page", params={"sort": "size", "direction": "asc"}
    ).json()
    assert size_asc["items"][0]["path"] == small["path"]


def test_media_page_facets_count_full_set(client):
    cid = client.post("/api/cases", json={"name": "Facets2"}).json()["id"]
    a = _upload(client, cid, "a.png", png_bytes(color=(7, 0, 0))).json()["item"]
    _upload(client, cid, "b.png", png_bytes(color=(8, 0, 0)))
    _set(client, cid, a["path"], folder="kyiv")

    # facets reflect the whole filtered set even when a page slices it
    page = client.get(f"/api/cases/{cid}/media/page", params={"limit": 1}).json()
    assert len(page["items"]) == 1  # only one item on the page
    assert page["facets"]["kind_counts"]["image"] == 2  # ...but both counted
    assert page["facets"]["folder_counts"]["kyiv"] == 1
    assert page["facets"]["category_counts"]["image"] == 2
    assert page["facets"]["category_counts"]["upload"] == 2


def test_media_page_filters_categories_without_page_local_counts(client):
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Categories"}).json()["id"]
    generic = _upload(client, cid, "generic.png", png_bytes()).json()["item"]
    satellite = media_engine.import_image(
        Case.open(cid),
        Image.new("RGB", (32, 24)),
        "map.png",
        {"type": "satellite"},
        entity_type="capture",
        dedupe=False,
    )["item"]

    images = client.get(
        f"/api/cases/{cid}/media/page", params={"category": "image", "limit": 1}
    ).json()
    assert images["total"] == 1
    assert [item["path"] for item in images["items"]] == [generic["path"]]
    # Counts describe all matching media, not only the selected page/category.
    assert images["facets"]["category_counts"]["image"] == 1
    assert images["facets"]["category_counts"]["satellite"] == 1

    maps = client.get(f"/api/cases/{cid}/media/page", params={"category": "satellite"}).json()
    assert [item["path"] for item in maps["items"]] == [satellite["path"]]


def test_media_page_does_not_scan_sidecars_for_each_request(client, monkeypatch):
    from azimut.engine import media as media_engine

    cid = client.post("/api/cases", json={"name": "Indexed page"}).json()["id"]
    _upload(client, cid, "shot.png", png_bytes())
    monkeypatch.setattr(
        media_engine,
        "list_media",
        lambda _case: (_ for _ in ()).throw(AssertionError("sidecar list called")),
    )

    page = client.get(f"/api/cases/{cid}/media/page").json()
    assert page["total"] == 1


# -- what the case collected, apart from what it made ------------------------
#
# A geolocation case ends up with far more extracted frames than collected files,
# and the chips cannot answer "what did we actually collect": they are
# single-select and each says "show me only X". This is the other axis, so it is a
# switch, and it scopes the counts as well as the page — a chooser still
# advertising rows the switch is hiding is a chooser that lies.


def _made_here(client, cid, source_path, *, name=None):
    """One derivative through the real Inspect route.

    The source colours matter: brightening a near-black pixel rounds back to
    itself, the bytes match, and dedupe hands back the *upload* — which is correct
    behaviour and a fixture that would test nothing.
    """
    res = client.post(
        f"/api/cases/{cid}/inspect/save-frames",
        json={
            "items": [
                {
                    "path": source_path,
                    "ops": [{"op": "brightness", "params": {"amount": 1.4}}],
                    **({"label": name} if name else {}),
                }
            ]
        },
    )
    assert res.status_code == 200, res.text
    saved = res.json()["saved"][0]
    assert saved["duplicate"] is False, "fixture produced bytes the case already held"
    return saved["item"]


def test_media_page_can_leave_out_what_the_case_made(client):
    cid = client.post("/api/cases", json={"name": "Collected"}).json()["id"]
    original = _upload(client, cid, "orig.png", png_bytes()).json()["item"]
    made = _made_here(client, cid, original["path"])

    everything = client.get(f"/api/cases/{cid}/media/page").json()
    assert {item["path"] for item in everything["items"]} == {original["path"], made["path"]}
    # The number is reported whether the switch is on or off: off, it is what
    # turning it on would hide.
    assert everything["facets"]["made_here_count"] == 1

    collected = client.get(
        f"/api/cases/{cid}/media/page", params={"collected_only": "true"}
    ).json()
    assert [item["path"] for item in collected["items"]] == [original["path"]]
    assert collected["total"] == 1
    assert collected["facets"]["made_here_count"] == 1


def test_leaving_them_out_scopes_the_counts_too(client):
    """Otherwise the Collages chip offers thirty rows and clicking it shows none."""
    cid = client.post("/api/cases", json={"name": "Scoped counts"}).json()["id"]
    original = _upload(client, cid, "orig.png", png_bytes()).json()["item"]
    _made_here(client, cid, original["path"])

    page = client.get(f"/api/cases/{cid}/media/page", params={"collected_only": "true"}).json()
    assert page["facets"]["category_counts"]["image"] == 1
    assert page["facets"]["category_counts"]["upload"] == 1
    assert page["facets"]["kind_counts"]["image"] == 1


def test_a_capture_is_a_file_the_case_produced_itself(client):
    """The app drew those pixels out of tiles it fetched, and a geolocation ends with
    dozens of them. The extension's screenshot is the same act through another window,
    filed as a capture too, so it is held back with them. What stays is the material
    that came from outside."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Untouched"}).json()["id"]
    upload = _upload(client, cid, "orig.png", png_bytes()).json()["item"]
    case = Case.open(cid)
    media_engine.import_image(
        case, Image.new("RGB", (32, 24)), "map.png",
        {"type": "satellite"}, entity_type="capture", dedupe=False,
    )
    media_engine.import_image(
        case, Image.new("RGB", (32, 24)), "maps-screen.png",
        {"type": "screenshot", "imagery_mode": "satellite"},
        entity_type="capture", dedupe=False,
    )

    page = client.get(f"/api/cases/{cid}/media/page", params={"collected_only": "true"}).json()
    assert {item["path"] for item in page["items"]} == {upload["path"]}
    assert page["facets"]["made_here_count"] == 2


#: How a file the analyst gathered enters the case: brought in by hand (dropped,
#: picked or pasted), downloaded, or found already in the folder. Every other route
#: a file arrives by is the app's own work.
COLLECTED_ROUTES = {"upload", "clipboard", "download", "manual"}


def test_every_route_a_file_arrives_by_is_collected_or_a_working_file(client):
    """Drift gate. A tool filing a picture of its own stamps its route on the file,
    and the route has to be in `links.PRODUCED_HERE`, or the picture lands among what
    the case collected. A note's Add filing a Map plate page or a Timeline reading
    once did just that. The full case holds a file from every tool, so a new route
    fails here until it is sorted into one of the two."""
    import fullcase

    from azimut.engine import links as link_engine

    full = fullcase.build_full_case(client)
    url = f"/api/cases/{full.case_id}/media/page"
    everything = client.get(url, params={"limit": 500}).json()
    assert everything["total"] == len(everything["items"])
    routes = {(item.get("source") or {}).get("type") for item in everything["items"]}
    assert not routes - COLLECTED_ROUTES - set(link_engine.PRODUCED_HERE), (
        "sort each new route into COLLECTED_ROUTES or links.PRODUCED_HERE"
    )

    collected = client.get(url, params={"limit": 500, "collected_only": "true"}).json()
    kept = {item["path"]: (item.get("source") or {}).get("type") for item in collected["items"]}
    assert set(kept.values()) <= COLLECTED_ROUTES
    # the ones a note's Add files, by name
    assert not {full.map_plate_figure, full.reading_figure, full.wall_figure} & set(kept)
    held = {item["path"] for item in everything["items"]} - set(kept)
    assert {full.map_plate_figure, full.reading_figure, full.wall_figure} <= held
    assert collected["facets"]["made_here_count"] == len(held)


def test_the_switch_reads_how_a_file_entered_not_everything_true_about_it(client):
    """Dedupe hands back the entity that is already there, and its row with it. Bytes
    that arrived as an upload stay on the collected side even once Inspect produces
    the same picture, because that is how they entered the case."""
    cid = client.post("/api/cases", json={"name": "Entered by"}).json()["id"]
    original = _upload(client, cid, "orig.png", png_bytes()).json()["item"]
    made = _made_here(client, cid, original["path"])
    same_bytes = client.get(f"/files/{cid}/{made['path']}").content

    again = _upload(client, cid, "handed-over.png", same_bytes).json()
    assert again["duplicate"] is True

    page = client.get(f"/api/cases/{cid}/media/page", params={"collected_only": "true"}).json()
    # Still one made-here row, not two, and the import did not resurrect it.
    assert [item["path"] for item in page["items"]] == [original["path"]]
    assert page["facets"]["made_here_count"] == 1


def test_leaving_them_out_pages_and_counts_together(client):
    """The page and the total come from the same SQL, so a client-side filter would
    have produced a right-looking first page and a wrong count under it."""
    cid = client.post("/api/cases", json={"name": "Paged"}).json()["id"]
    originals = [
        _upload(client, cid, f"orig{i}.png", png_bytes(color=(40 + i * 40, 20, 20))).json()["item"]
        for i in range(3)
    ]
    for original in originals:
        _made_here(client, cid, original["path"])

    first = client.get(
        f"/api/cases/{cid}/media/page", params={"collected_only": "true", "limit": 2}
    ).json()
    assert first["total"] == 3
    assert len(first["items"]) == 2
    assert first["next_cursor"] == "2"

    rest = client.get(
        f"/api/cases/{cid}/media/page",
        params={"collected_only": "true", "limit": 2, "cursor": first["next_cursor"]},
    ).json()
    assert len(rest["items"]) == 1
    assert rest["next_cursor"] is None
    seen = {item["path"] for item in first["items"] + rest["items"]}
    assert seen == {item["path"] for item in originals}


def test_media_metadata_returns_only_requested_paths(client):
    cid = client.post("/api/cases", json={"name": "Metadata"}).json()["id"]
    first = _upload(client, cid, "first.png", png_bytes(color=(10, 0, 0))).json()["item"]
    second = _upload(client, cid, "second.png", png_bytes(color=(20, 0, 0))).json()["item"]

    items = client.post(
        f"/api/cases/{cid}/media/metadata",
        json={"paths": [second["path"], "media/missing.png", first["path"]]},
    ).json()
    assert [item["path"] for item in items] == [second["path"], first["path"]]
    assert all(item["thumb_state"] == "ready" for item in items)


def test_media_page_items_carry_thumb_state(client):
    cid = client.post("/api/cases", json={"name": "PageThumb"}).json()["id"]
    _upload(client, cid, "shot.png", png_bytes())
    page = client.get(f"/api/cases/{cid}/media/page").json()
    assert page["items"][0]["thumb_state"] == "ready"


def test_media_page_reports_pending_thumbnails_beyond_the_loaded_page(client, monkeypatch):
    from azimut.engine import workqueue

    monkeypatch.setattr(workqueue, "start_workers", False)
    cid = client.post("/api/cases", json={"name": "Paged thumbnail jobs"}).json()["id"]
    for index, name in enumerate(("a.mp4", "b.mp4")):
        client.post(
            f"/api/cases/{cid}/media/upload",
            files={"file": (name, io.BytesIO(f"video {index}".encode()), "video/mp4")},
        )

    page = client.get(f"/api/cases/{cid}/media/page", params={"limit": 1}).json()

    assert len(page["items"]) == 1
    assert page["facets"]["thumbnail_pending"] == 2


def test_duplicate_detection(client):
    cid = client.post("/api/cases", json={"name": "Dup"}).json()["id"]
    data = png_bytes(color=(1, 2, 3))
    first = _upload(client, cid, "a.png", data).json()
    second = _upload(client, cid, "b.png", data).json()
    assert second["duplicate"] is True
    assert second["entity"]["id"] == first["entity"]["id"]
    assert len(client.get(f"/api/cases/{cid}/media").json()) == 1


def test_delete_media_removes_entity(client):
    cid = client.post("/api/cases", json={"name": "Del"}).json()["id"]
    item = _upload(client, cid, "x.png", png_bytes()).json()["item"]
    client.delete(f"/api/cases/{cid}/media", params={"path": item["path"]})
    assert client.get(f"/api/cases/{cid}/media").json() == []
    assert graph_read.entities(cid) == []
    assert client.get(f"/files/{cid}/{item['path']}").status_code == 404


def test_path_traversal_refused(client):
    cid = client.post("/api/cases", json={"name": "Sec"}).json()["id"]
    # percent-encoded so the HTTP client doesn't normalize it away:
    # the decoded rel_path reaching the route is "../../etc/passwd"
    res = client.get(f"/files/{cid}/%2e%2e/%2e%2e/%2e%2e/etc/passwd")
    assert res.status_code in (403, 404)
    assert b"root:" not in res.content


def test_update_media_notes_and_folder(client):
    cid = client.post("/api/cases", json={"name": "Update"}).json()["id"]
    item = _upload(client, cid, "clip.png", png_bytes()).json()["item"]

    updated = client.patch(
        f"/api/cases/{cid}/media",
        json={"path": item["path"], "notes": "found at coordinates", "folder": "ukraine"},
    ).json()
    assert updated["notes"] == "found at coordinates"
    assert updated["folder"] == "ukraine"

    # persisted: shows up in listing
    listing = client.get(f"/api/cases/{cid}/media").json()
    assert listing[0]["notes"] == "found at coordinates"
    assert listing[0]["folder"] == "ukraine"

    # folder + notes mirrored onto the media entity (so the sidebar sees them)
    entity = graph_read.entities(cid)[0]
    assert entity["attrs"]["folder"] == "ukraine"
    assert entity["attrs"]["notes"] == "found at coordinates"

    # clearing the folder mirrors an empty value on the entity
    client.patch(f"/api/cases/{cid}/media", json={"path": item["path"], "folder": ""})
    entity = graph_read.entities(cid)[0]
    assert entity["attrs"]["folder"] == ""


def test_update_media_title(client):
    from azimut import layout
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Title"}).json()["id"]
    item = _upload(client, cid, "img.png", png_bytes()).json()["item"]

    updated = client.patch(
        f"/api/cases/{cid}/media",
        json={"path": item["path"], "title": "Strike video — Kharkiv"},
    ).json()
    # the media's own title lives on the sidecar (shown in the Media tab)
    assert updated["title"] == "Strike video — Kharkiv"
    assert updated["filename"] == "Strike video — Kharkiv.png"
    assert updated["path"] == "media/Strike video — Kharkiv.png"
    case = Case.open(cid)
    assert not case.resolve_inside(item["path"]).exists()
    assert not case.resolve_inside(layout.sidecar_rel("img.png")).exists()
    assert case.resolve_inside(updated["path"]).is_file()
    assert case.resolve_inside(layout.sidecar_rel(updated["filename"])).is_file()

    # the entity label mirrors the title so the case sidebar stays in sync
    entities = graph_read.entities(cid)
    assert entities[0]["label"] == "Strike video — Kharkiv"

    # An empty edit keeps the current filename stem: media no longer have a
    # second, nullable display name that can drift from the file.
    cleared = client.patch(
        f"/api/cases/{cid}/media", json={"path": updated["path"], "title": ""}
    ).json()
    assert cleared["title"] == "Strike video — Kharkiv"
    assert cleared["filename"] == "Strike video — Kharkiv.png"
    assert cleared["path"] == "media/Strike video — Kharkiv.png"

    # The graph label is the same stem too.
    entities = graph_read.entities(cid)
    assert entities[0]["label"] == "Strike video — Kharkiv"


def test_media_rename_rewrites_exact_references_everywhere(client):
    from azimut import layout
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Rename references"}).json()["id"]
    source = _upload(client, cid, "source.png", png_bytes()).json()["item"]
    derived = _upload(client, cid, "derived.png", png_bytes(color=(20, 40, 60))).json()["item"]
    case = Case.open(cid)
    old = source["path"]
    sentence = f"Analyst prose mentions {old} but is not a path field."
    media_engine.merge_item(
        case,
        derived["path"],
        {
            "source": {
                "type": "inspect",
                "from": old,
                "sources": [old],
                "description": sentence,
            }
        },
    )
    reference = case.add_entity(
        "bookmark",
        "Reference",
        {"path": old, "nested": [old], "notes": sentence},
        by="user",
    )
    job = case.enqueue_job(
        "thumbnail",
        key=old,
        payload={"path": old, "nested": [old], "notes": sentence},
    )
    records = {
        layout.proof_spec_rel("Ref proof"): {"panels": [{"src": old}], "notes": sentence},
        layout.session_rel("Ref inspect"): {"source": {"path": old}, "notes": sentence},
        layout.draft_rel("Ref post"): {
            "state": {"mediaPath": old, "mediaPaths": [old]},
            "notes": sentence,
        },
        layout.grid_rel("ref-search"): {"source": old, "notes": sentence},
        layout.horizon_view_rel("Ref view"): {"spec": {"photo": {"path": old}}, "notes": sentence},
        layout.horizon_work_rel(): {"photo": {"path": old}, "notes": sentence},
        layout.horizon_find_rel("Ref find"): {"ask": {"photo": {"path": old}}, "notes": sentence},
        layout.map_plate_rel("Ref plate"): {
            "spec": {"elements": [{"kind": "image", "src": old}, {"kind": "video", "src": old}]},
            "notes": sentence,
        },
    }
    for rel, data in records.items():
        path = case.resolve_inside(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    renamed = media_engine.update_media(case, old, {"title": "Canonical source"})
    new = renamed["path"]

    dependent = media_engine.read_item(case, derived["path"])
    assert dependent["source"]["from"] == new
    assert dependent["source"]["sources"] == [new]
    assert dependent["source"]["description"] == sentence
    entity = case.get_entity(reference["id"])
    assert entity["attrs"]["path"] == new
    assert entity["attrs"]["nested"] == [new]
    assert entity["attrs"]["notes"] == sentence
    queued = case.get_job(job["id"])
    assert queued["key"] == new
    assert queued["payload"]["path"] == new
    assert queued["payload"]["nested"] == [new]
    assert queued["payload"]["notes"] == sentence
    proof = json.loads(
        case.resolve_inside(layout.proof_spec_rel("Ref proof")).read_text(encoding="utf-8")
    )
    inspect = json.loads(
        case.resolve_inside(layout.session_rel("Ref inspect")).read_text(encoding="utf-8")
    )
    post = json.loads(case.resolve_inside(layout.draft_rel("Ref post")).read_text(encoding="utf-8"))
    search = json.loads(
        case.resolve_inside(layout.grid_rel("ref-search")).read_text(encoding="utf-8")
    )
    assert proof["panels"][0]["src"] == new
    assert inspect["source"]["path"] == new
    assert post["state"]["mediaPath"] == new
    assert post["state"]["mediaPaths"] == [new]
    assert search["source"] == new
    assert {proof["notes"], inspect["notes"], post["notes"], search["notes"]} == {sentence}

    def kept(rel):
        return json.loads(case.resolve_inside(rel).read_text(encoding="utf-8"))

    assert kept(layout.horizon_view_rel("Ref view"))["spec"]["photo"]["path"] == new
    assert kept(layout.horizon_work_rel())["photo"]["path"] == new
    assert kept(layout.horizon_find_rel("Ref find"))["ask"]["photo"]["path"] == new
    plate = kept(layout.map_plate_rel("Ref plate"))
    assert [element["src"] for element in plate["spec"]["elements"]] == [new, new]
    assert plate["notes"] == sentence


def test_media_rename_recovers_after_files_moved_before_database_update(client, monkeypatch):
    from azimut import layout
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Rename recovery"}).json()["id"]
    item = _upload(client, cid, "before.png", png_bytes()).json()["item"]
    case = Case.open(cid)
    real_replace = Case.replace_path_references

    def interrupt(_case, _old, _new):
        raise RuntimeError("simulated interruption")

    monkeypatch.setattr(Case, "replace_path_references", interrupt)
    with pytest.raises(RuntimeError, match="simulated interruption"):
        media_engine.rename_media(case, item["path"], "After")

    journal = case.resolve_inside(f"{layout.DATA_DIR}/rename.json")
    assert journal.is_file()
    assert case.resolve_inside("media/After.png").is_file()
    assert not case.resolve_inside(item["path"]).exists()

    monkeypatch.setattr(Case, "replace_path_references", real_replace)
    # the next open of the case finishes it
    case = Case.open(cid)

    recovered = media_engine.read_item(case, "media/After.png")
    assert recovered["title"] == "After"
    assert case.find_entity(attr="path", value="media/After.png")["label"] == "After"
    assert not journal.exists()


def test_media_rename_takes_the_name_of_a_deleted_file(client):
    # Deleting a file keeps its finished jobs (enqueue resets them on reuse), so the
    # second rename onto "Shared" used to fail on the jobs' (kind, key) uniqueness
    # after the file had already moved, leaving the entity on the old path.
    cid = client.post("/api/cases", json={"name": "Rename over deleted"}).json()["id"]
    first = _upload(client, cid, "one.png", png_bytes()).json()["item"]
    renamed = client.patch(f"/api/cases/{cid}/media", json={"path": first["path"], "title": "Shared"})
    assert renamed.status_code == 200
    client.delete(f"/api/cases/{cid}/media", params={"path": "media/Shared.png"})

    second = _upload(client, cid, "two.png", png_bytes(color=(90, 10, 10))).json()["item"]
    again = client.patch(f"/api/cases/{cid}/media", json={"path": second["path"], "title": "Shared"})

    assert again.status_code == 200
    from azimut.workspace import Case

    assert Case.open(cid).find_entity(attr="path", value="media/Shared.png")["label"] == "Shared"


def test_media_rename_uses_portable_case_insensitive_collisions(client):
    cid = client.post("/api/cases", json={"name": "Portable names"}).json()["id"]
    _upload(client, cid, "Clip.png", png_bytes()).json()["item"]
    other = _upload(client, cid, "other.png", png_bytes(color=(90, 80, 70))).json()["item"]

    renamed = _set(client, cid, other["path"], title="clip")

    assert renamed["title"] == "clip-1"
    assert renamed["filename"] == "clip-1.png"


def test_update_media_clear_notes(client):
    cid = client.post("/api/cases", json={"name": "Clear"}).json()["id"]
    item = _upload(client, cid, "img.png", png_bytes()).json()["item"]

    client.patch(f"/api/cases/{cid}/media", json={"path": item["path"], "notes": "initial"})
    updated = client.patch(
        f"/api/cases/{cid}/media", json={"path": item["path"], "notes": ""}
    ).json()
    assert "notes" not in updated


def test_import_states_where_the_file_came_from(client):
    """A file fetched by hand elsewhere carries no address of its own, and the
    import is the first chance to state one.

    Stated, never fetched: the source type stays ``upload``, so the facet still
    reads how the file arrived and a reader can tell this address from the one a
    download really pulled from.
    """
    cid = client.post("/api/cases", json={"name": "Stated"}).json()["id"]
    item = _upload(
        client, cid, "shot.png", png_bytes(), source_url="https://t.me/channel/42"
    ).json()["item"]

    assert item["source"] == {
        "type": "upload",
        "original_name": "shot.png",
        "url": "https://t.me/channel/42",
    }
    entity = graph_read.entities(cid)[0]
    assert entity["attrs"]["source_url"] == "https://t.me/channel/42"

    # searchable like a download's address, through the same indexed field
    hit = client.get(f"/api/cases/{cid}/media/page", params={"q": "t.me/channel"}).json()
    assert [i["path"] for i in hit["items"]] == [item["path"]]

    # and still an import, not a download
    assert (
        client.get(f"/api/cases/{cid}/media/page", params={"category": "upload"}).json()["total"]
        == 1
    )


def test_a_stated_source_must_be_a_link(client):
    cid = client.post("/api/cases", json={"name": "Not a link"}).json()["id"]
    res = _upload(client, cid, "shot.png", png_bytes(), source_url="a friend sent it")
    assert res.status_code == 422
    assert client.get(f"/api/cases/{cid}/media").json() == []


def test_a_source_can_be_stated_after_the_import(client):
    """The origin is often remembered after the files have landed — and for a batch
    dropped in one go, stated once for all of them."""
    cid = client.post("/api/cases", json={"name": "Later"}).json()["id"]
    item = _upload(client, cid, "shot.png", png_bytes()).json()["item"]

    updated = _set(client, cid, item["path"], source_url="https://example.org/post/7")
    assert updated["source"]["url"] == "https://example.org/post/7"
    assert updated["source"]["type"] == "upload"
    assert graph_read.entities(cid)[0]["attrs"]["source_url"] == "https://example.org/post/7"

    # and taken back, without disturbing the rest of what the sidecar records
    cleared = _set(client, cid, item["path"], source_url="")
    assert "url" not in cleared["source"]
    assert cleared["source"]["original_name"] == "shot.png"
    assert graph_read.entities(cid)[0]["attrs"]["source_url"] == ""

    # typed wrong, refused at the edge like every other surface that takes one
    assert (
        client.patch(
            f"/api/cases/{cid}/media", json={"path": item["path"], "source_url": "ftp://host/x"}
        ).status_code
        == 422
    )


def test_only_a_file_brought_in_by_hand_can_be_given_a_source(client):
    """What a tool recorded about where bytes came from is not something a later
    edit gets to write over: a case that cannot tell a fetched address from a
    stated one is holding neither."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Fetched"}).json()["id"]
    filed = media_engine.import_image(
        Case.open(cid),
        Image.new("RGB", (32, 24), (10, 10, 90)),
        "post.png",
        {
            "type": "download",
            "url": "https://x.com/user/status/1",
            "webpage_url": "https://x.com/user/status/1",
        },
    )

    res = client.patch(
        f"/api/cases/{cid}/media",
        json={"path": filed["item"]["path"], "source_url": "https://example.org/other"},
    )
    assert res.status_code == 400
    assert "brought in by hand" in res.json()["detail"]

    listed = client.get(f"/api/cases/{cid}/media").json()[0]
    assert listed["source"]["url"] == "https://x.com/user/status/1"


def test_update_media_bad_path(client):
    cid = client.post("/api/cases", json={"name": "Bad"}).json()["id"]
    res = client.patch(
        f"/api/cases/{cid}/media",
        json={"path": "media/nonexistent.png", "notes": "x"},
    )
    assert res.status_code == 400


def test_download_captures_description(client, monkeypatch):
    """yt-dlp's info dict already carries the video description — it must land
    in the media item's source sidecar so we can show it on the source panel."""
    import sys
    import types

    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Desc"}).json()["id"]
    case = Case.open(cid)

    info = {
        "id": "abc123",
        "title": "A clip",
        "description": "Line one\nLine two with a link https://example.com",
        "uploader": "Some Channel",
        "upload_date": "20260701",
        "webpage_url": "https://example.com/watch?v=abc123",
        "extractor": "generic",
        "duration": 12,
    }

    class FakeYDL:
        def __init__(self, opts):
            self._tmpl = opts["outtmpl"]

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def prepare_filename(self, info):
            import os

            path = os.path.join(os.path.dirname(self._tmpl), f"{info['title']} [{info['id']}].png")
            with open(path, "wb") as fh:
                fh.write(png_bytes())
            return path

        def process_ie_result(self, info, download=True):
            return info

        def extract_info(self, url, download=False):
            return info

    fake = types.ModuleType("yt_dlp")
    fake.YoutubeDL = FakeYDL
    monkeypatch.setitem(sys.modules, "yt_dlp", fake)

    result = media_engine.download_url(case, "https://example.com/watch?v=abc123")
    assert result["item"]["source"]["description"] == info["description"]
    assert result["item"]["source"]["title"] == "A clip"


def test_download_reports_multi_without_downloading(client, monkeypatch):
    """A post with several attachments (e.g. a tweet with photos) comes back
    from yt-dlp as a playlist with ``entries``. Without an ``index``,
    ``download_url`` must report each candidate (title/thumbnail/kind) for a
    picker and download *nothing* — one extraction, no file, no case entity."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Multi"}).json()["id"]
    case = Case.open(cid)
    entries = [
        {"id": "p1", "title": "photo 1", "ext": "jpg", "thumbnail": "https://x.test/p1.jpg"},
        {
            "id": "p2",
            "title": "photo 2",
            "ext": "jpg",
            "thumbnails": [
                {"url": "https://x.test/p2-small.jpg"},
                {"url": "https://x.test/p2.jpg"},
            ],
        },
        {"id": "p3", "title": None, "ext": "mp4"},
    ]
    install_fake_ydl(
        monkeypatch, lambda ydl, url, download: {"_type": "playlist", "entries": entries}
    )

    result = media_engine.download_url(case, "https://x.com/user/status/123")
    # `own` is the vouch: past the first, this extractor cannot say whether an
    # attachment is the post's or the one it quotes.
    assert result == {
        "multi": True,
        "items": [
            {"index": 1, "title": "photo 1", "thumbnail": "https://x.test/p1.jpg",
             "kind": "image", "own": True},
            {"index": 2, "title": "photo 2", "thumbnail": "https://x.test/p2.jpg",
             "kind": "image", "own": False},
            {"index": 3, "title": "p3", "thumbnail": None, "kind": "video", "own": False},
        ],
    }
    assert case.list_entities() == []
    assert client.get(f"/api/cases/{cid}/media").json() == []


def test_download_route_surfaces_multi_via_job(client, monkeypatch):
    """Same as above, exercised through the actual HTTP route + job polling
    (not just the engine function) to check the request/response wiring."""
    from azimut.engine import media as media_engine

    cid = client.post("/api/cases", json={"name": "MultiRoute"}).json()["id"]
    entries = [{"id": "p1", "title": "a", "ext": "jpg"}, {"id": "p2", "title": "b", "ext": "jpg"}]
    monkeypatch.setattr(
        media_engine,
        "download_url",
        lambda case, url, progress_hook=None, index=None, title=None, cookies=None: {
            "multi": True,
            "items": media_engine._picker_items(entries),
        },
    )

    job_id = client.post(
        f"/api/cases/{cid}/media/download", json={"url": "https://x.com/u/status/1"}
    ).json()["job_id"]

    result = job_result(client, job_id)
    assert result["multi"] is True
    assert [i["title"] for i in result["items"]] == ["a", "b"]


def test_download_with_index_picks_entry_and_keeps_custom_title(client, monkeypatch):
    """Downloading item #2 of a multi-item post must fetch that specific entry
    (via yt-dlp's ``playlist_items``) and let the caller override the display
    title while keeping the originally-extracted title in the source record."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "MultiPick"}).json()["id"]
    case = Case.open(cid)
    entries = [{"id": "p1", "title": "photo one"}, {"id": "p2", "title": "photo two"}]

    def extract_info(ydl, url, download):
        assert ydl.opts["playlist_items"] == "2"
        return {"_type": "playlist", "entries": [entries[int(ydl.opts["playlist_items"]) - 1]]}

    install_fake_ydl(monkeypatch, extract_info)

    result = media_engine.download_url(
        case, "https://x.com/user/status/123", index=2, title="My custom title"
    )
    assert result["item"]["title"] == "My custom title"
    assert result["item"]["source"]["title"] == "photo two"  # provenance stays honest


def test_download_autofills_title_from_extraction(client, monkeypatch):
    """No explicit title given — the display title should default to whatever
    yt-dlp reported, instead of leaving the media card stuck on the raw
    filename until the analyst manually renames it."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "AutoTitle"}).json()["id"]
    case = Case.open(cid)

    install_fake_ydl(
        monkeypatch, lambda ydl, url, download: {"id": "abc123", "title": "Strike footage"}
    )

    result = media_engine.download_url(case, "https://example.com/watch?v=abc123")
    assert result["item"]["title"] == "Strike footage"


def _install_failing_ydl(monkeypatch, message="No video could be found in this tweet"):
    """A fake yt_dlp module whose extract_info always raises DownloadError —
    used to exercise the gallery-dl fallback (yt-dlp's extractors are
    video-first and hard-fail on e.g. a photo-only tweet). ``message`` lets a
    test choose an auth-shaped vs. a generic failure."""
    import sys
    import types

    class DownloadError(Exception):
        pass

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=False):
            # real yt-dlp reports the failure through its console/logger first,
            # then raises — the report is what used to reach the terminal
            reporter = self.opts.get("logger")
            if reporter is not None:
                reporter.error(f"[twitter] 1: {message}")
            raise DownloadError(message)

    utils = types.ModuleType("yt_dlp.utils")
    utils.DownloadError = DownloadError
    fake = types.ModuleType("yt_dlp")
    fake.YoutubeDL = FakeYDL
    fake.utils = utils
    monkeypatch.setitem(sys.modules, "yt_dlp", fake)
    monkeypatch.setitem(sys.modules, "yt_dlp.utils", utils)


def _install_fake_gallery_dl(monkeypatch, files=(), *, error=None, unsupported=False):
    """Stand in for gallery-dl's command line, the one boundary the app talks to it across.

    ``files`` are ``(url, metadata)`` pairs. A listing (``-j``) prints them as gallery-dl
    does; a download (``--range N -D dir``) writes the N-th where the app looks for it,
    its metadata beside it. ``error`` is ``(name, message)``, what gallery-dl raised: in
    the listing's JSON, and in a download's log with its exit status. ``unsupported`` is
    a bool, or a test on the address, for an address no extractor knows. Returns the
    runs it saw as ``(kind, address, args)``.
    """
    from azimut.engine import gallerydl

    runs = []

    def run(args):
        address = args[-1]
        kind = "listing" if "-j" in args else "download"
        runs.append((kind, address, list(args)))
        if unsupported(address) if callable(unsupported) else unsupported:
            return gallerydl.Finished(64, "", f"[gallery-dl][error] Unsupported URL '{address}'\n")
        if kind == "listing":
            if error:
                return gallerydl.Finished(
                    0, json.dumps([[-1, {"error": error[0], "message": error[1]}]]), ""
                )
            listed = [[2, {}], *([3, url, kw] for url, kw in files)]
            return gallerydl.Finished(0, json.dumps(listed, default=str), "")
        if error:
            name, message = error
            said = f"{name}: {message}" if name.endswith(("Error", "Required")) else message
            status = 16 if name in ("AuthenticationError", "AuthorizationError") else 4
            return gallerydl.Finished(status, "", f"[twitter][error] {said}\n")
        index = int(args[args.index("--range") + 1])
        into = Path(args[args.index("-D") + 1])
        if index > len(files):
            return gallerydl.Finished(0, "", "")
        (into / "media").write_bytes(png_bytes())
        (into / ".meta").mkdir(exist_ok=True)
        (into / ".meta" / "media.json").write_text(json.dumps(files[index - 1][1], default=str))
        return gallerydl.Finished(0, "", "")

    monkeypatch.setattr(gallerydl, "run", run)
    return runs


def test_gallery_dl_fallback_downloads_single_image(client, monkeypatch):
    """A photo-only tweet: yt-dlp raises, gallery-dl finds one image — it
    must still land in the case, with provenance naming gallery-dl."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "GalleryFallback"}).json()["id"]
    case = Case.open(cid)

    _install_failing_ydl(monkeypatch)
    items = [
        (
            "https://pbs.twimg.com/media/abc.jpg",
            {
                "filename": "abc",
                "extension": "jpg",
                "content": "Impact on the substation\nsecond line",
                "author": {"nick": "someone"},
                "date": "2024-05-01 12:34:56",
            },
        )
    ]
    runs = _install_fake_gallery_dl(monkeypatch, items)

    result = media_engine.download_url(case, "https://x.com/u/status/1")
    assert result["multi"] is False
    assert result["item"]["source"]["downloader"] == "gallery-dl"
    assert result["item"]["title"] == "Impact on the substation"
    assert result["item"]["source"]["uploader"] == "someone"
    assert result["item"]["source"]["upload_date"] == "20240501"
    # A listing to learn there is one file, then that file.
    assert [(kind, address) for kind, address, _ in runs] == [
        ("listing", "https://x.com/u/status/1"),
        ("download", "https://x.com/u/status/1"),
    ]



@pytest.mark.parametrize("words", ["", "Impact on the substation"])
def test_gallery_dl_download_of_an_x_post_takes_missing_words_from_x(client, monkeypatch, words):
    """X's newer answer keeps a post's words where gallery-dl 1.32.21 does not look, so its
    `content` came back empty: the download takes X's embed read's words for its title and
    description, asked once though the post is listed then downloaded, never when
    gallery-dl had them."""
    import httpx

    from azimut.engine import media as media_engine
    from azimut.engine import xwords
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "XWords"}).json()["id"]
    case = Case.open(cid)
    _install_failing_ydl(monkeypatch)
    asked = []

    def embed(request):
        asked.append(request)
        return httpx.Response(200, json={"__typename": "Tweet", "id_str": "1990000000000000009",
                                         "text": "Impact on the substation https://t.co/pic",
                                         "entities": {"media": [{"url": "https://t.co/pic"}]}})

    real = xwords.client
    monkeypatch.setattr(xwords, "client", lambda transport=None: real(httpx.MockTransport(embed)))
    monkeypatch.setattr(xwords, "_said", {})
    items = [("https://pbs.twimg.com/media/abc.jpg", {
        "category": "twitter", "tweet_id": 1990000000000000009, "filename": "abc", "extension": "jpg",
        "content": words, "author": {"nick": "someone"}, "date": "2024-05-01 12:34:56",
    })]
    _install_fake_gallery_dl(monkeypatch, items)

    result = media_engine.download_url(case, "https://x.com/u/status/1990000000000000009")
    assert result["item"]["title"] == "Impact on the substation"
    assert result["item"]["source"]["description"] == "Impact on the substation"
    assert len(asked) == (0 if words else 1)


def test_ytdlp_failure_does_not_print_to_the_terminal(client, monkeypatch, capsys, caplog):
    """An image-only post makes yt-dlp report "No video could be found", then
    gallery-dl downloads it anyway. Nothing about that working download may
    reach the terminal; the extractor's own words stay at debug level."""
    import logging

    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "QuietFallback"}).json()["id"]
    case = Case.open(cid)

    _install_failing_ydl(monkeypatch)
    items = [("https://pbs.twimg.com/media/abc.jpg", {"filename": "abc", "extension": "jpg"})]
    _install_fake_gallery_dl(monkeypatch, items)

    capsys.readouterr()  # drop whatever the fixtures printed before this call
    with caplog.at_level(logging.DEBUG, logger="azimut.engine.media"):
        result = media_engine.download_url(case, "https://x.com/u/status/1")

    assert result["item"]["source"]["downloader"] == "gallery-dl"
    captured = capsys.readouterr()
    assert "No video could be found" not in captured.out + captured.err
    assert any(
        "No video could be found" in rec.getMessage() and rec.levelno == logging.DEBUG
        for rec in caplog.records
    )


def test_gallery_dl_fallback_multi_images(client, monkeypatch):
    """Two photos on the same post: reported as a picker like the yt-dlp
    path, downloads nothing until an ``index`` is picked."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "GalleryMulti"}).json()["id"]
    case = Case.open(cid)
    items = [
        ("https://pbs.twimg.com/media/a.jpg", {"filename": "a", "extension": "jpg"}),
        ("https://pbs.twimg.com/media/b.png", {"filename": "b", "extension": "png"}),
    ]

    _install_failing_ydl(monkeypatch)
    runs = _install_fake_gallery_dl(monkeypatch, items)

    result = media_engine.download_url(case, "https://x.com/u/status/2")
    assert result == {
        "multi": True,
        "items": [
            # gallery-dl drops a quoted tweet before listing, so both are vouched for.
            {"index": 1, "title": "a", "thumbnail": items[0][0], "kind": "image", "own": True},
            {"index": 2, "title": "b", "thumbnail": items[1][0], "kind": "image", "own": True},
        ],
    }
    assert case.list_entities() == []
    assert [kind for kind, _, _ in runs] == ["listing"]

    runs.clear()
    picked = media_engine.download_url(case, "https://x.com/u/status/2", index=2)
    assert picked["multi"] is False
    assert picked["item"]["filename"].startswith("b")
    # A pick is one run: that file, read with its metadata, no listing first.
    assert [kind for kind, _, _ in runs] == ["download"]
    assert runs[0][2][runs[0][2].index("--range") + 1] == "2"


def test_gallery_dl_fallback_no_extractor_raises(client, monkeypatch):
    """Neither yt-dlp nor gallery-dl recognizes the link — a clear error, not
    a silent no-op."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "GalleryNone"}).json()["id"]
    case = Case.open(cid)

    _install_failing_ydl(monkeypatch)
    _install_fake_gallery_dl(monkeypatch, unsupported=True)

    try:
        media_engine.download_url(case, "https://example.com/nope")
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "no extractor" in str(exc)


def test_a_slot_that_holds_footage_takes_photographs_too(client, monkeypatch):
    """`wants` binds one way, and only one way.

    A slot that holds a **picture** has nowhere for a video: the composer lays panels out
    on a canvas and a clip has nothing to lay out. That is a requirement.

    "Footage" is not the mirror of it. A still photographed on the spot is material as
    much as the clip beside it, so the footage roads say `wants="video"` as a
    *preference* — which of two attachments to reach for — and a post of four
    photographs is an ordinary geolocation. Reading it as a requirement refused those
    rows outright, on a road whose own tests could not see it: they stub the downloader,
    so `wants` never reaches the code that reads it.
    """
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Photos"}).json()["id"]
    case = Case.open(cid)
    _install_failing_ydl(monkeypatch)
    _install_fake_gallery_dl(
        monkeypatch, [("https://cdn.test/a.jpg", {"filename": "a", "extension": "jpg"})]
    )

    taken = media_engine.download_url(case, "https://x.com/u/status/7", wants="video")
    assert taken["item"]["filename"] == "a.jpg"


def test_a_post_holding_only_a_clip_is_refused_a_slot_that_holds_pictures(
    client, monkeypatch
):
    """The road a video-only post took into a proof's picture slot.

    `wants="image"` bound on the yt-dlp path — a pick of the wrong kind counted as
    nothing found — and then fell through to gallery-dl, which registered whatever it
    had. So a post carrying one clip came back as the proof's picture, was staged, and
    was shown as "Proof: clip.mp4"; the refusal waited for the preview, two screens on.

    This is the last road, so the wrong kind is a refusal rather than a fallback. And a
    refusal of its own type: a wall handler that turned it into "sign in" would be
    offering a login that could not fix what is not a permission problem.
    """
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "ClipOnly"}).json()["id"]
    case = Case.open(cid)
    _install_failing_ydl(monkeypatch)
    runs = _install_fake_gallery_dl(
        monkeypatch, [("https://cdn.test/clip.mp4", {"filename": "clip", "extension": "mp4"})]
    )

    with pytest.raises(media_engine.WrongKind, match="image"):
        media_engine.download_url(case, "https://x.com/u/status/9", wants="image")
    assert case.list_entities() == []  # nothing filed on the way out
    assert [kind for kind, _, _ in runs] == ["listing"], "refused before any download"

    # A pick made by index is refused the same way, and leaves nothing behind either.
    with pytest.raises(media_engine.WrongKind, match="image"):
        media_engine.download_url(case, "https://x.com/u/status/9", index=1, wants="image")
    assert case.list_entities() == []

    # With room for it, the same address is an ordinary download.
    assert media_engine.download_url(case, "https://x.com/u/status/9")["item"]["filename"] == (
        "clip.mp4"
    )


def test_the_picker_vouches_only_for_what_the_post_itself_holds(monkeypatch):
    """Which of a post's attachments are certainly its own, and which may be quoted.

    yt-dlp's X extractor reads a tweet's media *and* the media of the tweet it quotes
    into one list — the post's own first — and nothing in the result says which is which.
    So the first row is vouched for and the rest are not, and every road that takes
    attachments without asking reads that flag rather than writing the rule again.
    gallery-dl needs no flag of its own: it drops a quoted tweet before listing anything.
    """
    from azimut.engine import media as media_engine

    items = media_engine._picker_items([
        {"id": "a", "title": "the post's own clip", "ext": "mp4"},
        {"id": "b", "title": "the quoted clip", "ext": "mp4"},
        {"id": "c", "title": "and another", "ext": "mp4"},
    ])
    assert [one["own"] for one in items] == [True, False, False]
    assert [one["index"] for one in items] == [1, 2, 3]


def test_a_mastodon_status_on_any_server_reaches_the_extractor(client, monkeypatch):
    """gallery-dl names three Mastodon servers in its pattern, and the fediverse is the
    one place a list of servers can never be the answer.

    Its own `mastodon:<url>` prefix says "read this address with that extractor", so a
    status nothing recognized is offered to it once before the link is refused. Only a
    status, and only by shape: an account page is not a download, and a link of any
    other shape is refused exactly as before.
    """
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Fediverse"}).json()["id"]
    case = Case.open(cid)
    _install_failing_ydl(monkeypatch)
    # Nothing is downloaded here; the question is what was tried.
    runs = _install_fake_gallery_dl(monkeypatch, unsupported=True)

    for index in (None, 2):  # a listing and a pick ask in the same order
        for url, tried in (
            ("https://infosec.exchange/@user/112233445566", ["mastodon:"]),
            ("https://mstdn.social/users/bob/statuses/998877", ["mastodon:"]),
            ("https://infosec.exchange/@user", []),
            ("https://example.com/nope", []),
        ):
            runs.clear()
            with pytest.raises(RuntimeError, match="no extractor"):
                media_engine.download_url(case, url, index=index)
            asked = [address for _, address, _ in runs]
            assert asked[0] == url  # the address as typed is always asked first
            assert [a[: len(t)] for a, t in zip(asked[1:], tried)] == tried
            assert len(asked) == 1 + len(tried)

    # A status its pattern does not name is read, and downloaded, as the one it was read as.
    items = [("https://files.test/a.png", {"filename": "a", "extension": "png"})]
    runs = _install_fake_gallery_dl(
        monkeypatch, items, unsupported=lambda address: not address.startswith("mastodon:")
    )
    status = "https://infosec.exchange/@user/112233445566"
    assert media_engine.download_url(case, status)["item"]["source"]["downloader"] == "gallery-dl"
    assert [(kind, address) for kind, address, _ in runs] == [
        ("listing", status),
        ("listing", f"mastodon:{status}"),
        ("download", f"mastodon:{status}"),
    ]


def test_telegram_embed_media_parses_photos(monkeypatch):
    """The Telegram embed reader extracts photo CDN URLs and reports no size
    wall, while a non-Telegram URL makes no network call at all."""
    from azimut.engine import media as media_engine

    html = """
    <a class="tgme_widget_message_photo_wrap grouped_media_wrap blured js-message_photo"
       style="background-image:url('https://cdn1.telesco.pe/file/AAA')"></a>
    <a class="tgme_widget_message_photo_wrap grouped_media_wrap blured js-message_photo"
       style="background-image:url('https://cdn1.telesco.pe/file/BBB')"></a>
    """

    class FakeResp:
        text = html

        def raise_for_status(self):
            pass

    import requests

    monkeypatch.setattr(requests, "get", lambda *a, **kw: FakeResp())

    photos, too_large = media_engine._telegram_embed_media(
        "https://t.me/exilenova_plus/24988"
    )
    assert [p["url"] for p in photos] == [
        "https://cdn1.telesco.pe/file/AAA",
        "https://cdn1.telesco.pe/file/BBB",
    ]
    assert too_large is False

    def boom(*a, **kw):
        raise AssertionError("must not be called for a non-Telegram URL")

    monkeypatch.setattr(requests, "get", boom)
    assert media_engine._telegram_embed_media("https://x.com/u/status/1") == ([], False)


def test_telegram_embed_media_detects_video_too_large(monkeypatch):
    """Telegram replaces the video URL with this wall for large app-only
    videos; preserve that distinction instead of treating it as a broken URL."""
    from azimut.engine import media as media_engine

    html = """
    <a class="tgme_widget_message_video_player not_supported js-message_video_player">
      <div class="message_media_not_supported_label">Media is too big</div>
      <span class="message_media_view_in_telegram">VIEW IN TELEGRAM</span>
    </a>
    """

    class FakeResp:
        text = html

        def raise_for_status(self):
            pass

    import requests

    monkeypatch.setattr(requests, "get", lambda *a, **kw: FakeResp())

    assert media_engine._telegram_embed_media(
        "https://t.me/warhistoryalconafter/104333"
    ) == ([], True)


def test_download_reports_large_telegram_video_without_fallback(client, monkeypatch):
    """An app-only Telegram video is an actionable result, not the generic
    `no extractor recognizes this link` error from the gallery-dl fallback."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "TelegramLarge"}).json()["id"]
    case = Case.open(cid)
    url = "https://t.me/warhistoryalconafter/104333"

    install_fake_ydl(monkeypatch, lambda ydl, target, download: None)
    monkeypatch.setattr(media_engine, "_telegram_embed_media", lambda target: ([], True))
    runs = _install_fake_gallery_dl(monkeypatch)

    assert media_engine.download_url(case, url) == {"telegram_only": True}
    assert case.list_entities() == []
    assert runs == [], "gallery-dl must not run"


def test_download_merges_telegram_video_and_photos(client, monkeypatch):
    """A mixed Telegram album (2 videos yt-dlp finds + 2 photos it silently
    drops) must surface all 4 in one picker, videos first then photos, not
    just the videos yt-dlp itself reports."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "TelegramMixed"}).json()["id"]
    case = Case.open(cid)

    entries = [
        {"id": "v1", "title": "clip one", "ext": "mp4"},
        {"id": "v2", "title": "clip two", "ext": "mp4"},
    ]
    install_fake_ydl(
        monkeypatch, lambda ydl, url, download: {"_type": "playlist", "entries": entries}
    )
    monkeypatch.setattr(
        media_engine,
        "_telegram_embed_media",
        lambda url: ([{"url": "https://cdn/a.jpg"}, {"url": "https://cdn/b.jpg"}], False),
    )

    result = media_engine.download_url(case, "https://t.me/exilenova_plus/24988")
    assert result["multi"] is True
    assert [(i["index"], i["kind"]) for i in result["items"]] == [
        (1, "video"),
        (2, "video"),
        (3, "image"),
        (4, "image"),
    ]
    assert case.list_entities() == []  # detection only — nothing downloaded


def test_download_picks_telegram_photo_from_mixed_post(client, monkeypatch):
    """Picking index 3 out of the merged 2-video + 2-photo post must resolve
    to the *first* extra photo, not a yt-dlp entry."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "TelegramPickPhoto"}).json()["id"]
    case = Case.open(cid)

    entries = [
        {"id": "v1", "title": "clip one", "ext": "mp4"},
        {"id": "v2", "title": "clip two", "ext": "mp4"},
    ]
    install_fake_ydl(
        monkeypatch, lambda ydl, url, download: {"_type": "playlist", "entries": entries}
    )
    monkeypatch.setattr(
        media_engine,
        "_telegram_embed_media",
        lambda url: ([{"url": "https://cdn/a.jpg"}, {"url": "https://cdn/b.jpg"}], False),
    )

    captured = {}

    def fake_register(case_, post_url, photo, *, title=None, stage=None):
        captured["photo"] = photo
        captured["stage"] = stage
        return {"multi": False, "item": {"filename": "a.jpg"}}

    monkeypatch.setattr(media_engine, "_register_telegram_photo", fake_register)

    result = media_engine.download_url(case, "https://t.me/exilenova_plus/24988", index=3)
    assert captured["photo"]["url"] == "https://cdn/a.jpg"
    assert result["item"]["filename"] == "a.jpg"
    # No staging directory asked for, so this path files into the library as before
    assert captured["stage"] is None


def test_download_picks_yt_dlp_video_from_mixed_post(client, monkeypatch):
    """Picking index 2 out of the same merged post must still resolve to
    yt-dlp's second video entry, not a photo."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "TelegramPickVideo"}).json()["id"]
    case = Case.open(cid)

    entries = [
        {"id": "v1", "title": "clip one", "ext": "mp4"},
        {"id": "v2", "title": "clip two", "ext": "mp4"},
    ]
    install_fake_ydl(
        monkeypatch, lambda ydl, url, download: {"_type": "playlist", "entries": entries}
    )
    monkeypatch.setattr(
        media_engine,
        "_telegram_embed_media",
        lambda url: ([{"url": "https://cdn/a.jpg"}, {"url": "https://cdn/b.jpg"}], False),
    )

    result = media_engine.download_url(case, "https://t.me/exilenova_plus/24988", index=2)
    assert result["item"]["source"]["title"] == "clip two"


def test_concurrent_downloads_dont_lose_entities(client, monkeypatch):
    """The multi-item picker fires one download per selected attachment, and
    those run concurrently (each on its own job thread). Every one of them
    ends in ``_register`` -> ``case.add_entity``, a read-modify-write of
    case.json — without a lock, whichever thread wins the write races drops
    every entity added in between (regression: reported as attachments
    silently vanishing / only one of several selected items ending up filed)."""
    import threading

    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Concurrent"}).json()["id"]
    case = Case.open(cid)
    n = 8

    def extract_info(ydl, url, download):
        idx = int(ydl.opts["playlist_items"])
        time.sleep(0.02)  # widen the race window
        return {"id": f"item{idx}", "title": f"clip {idx}"}

    # distinct bytes per item — identical content would legitimately dedup
    # via sha256 and mask what this test is actually checking (entity loss,
    # not the separate dedup-check race)
    install_fake_ydl(
        monkeypatch,
        extract_info,
        content_fn=lambda info: png_bytes(color=(int(info["id"][4:]), 0, 0)),
    )

    errors = []

    def run(i):
        try:
            media_engine.download_url(case, "https://x.com/u/status/1", index=i, title=f"title {i}")
        except Exception:  # pragma: no cover - assertion below reports it
            import traceback

            errors.append(traceback.format_exc())

    threads = [threading.Thread(target=run, args=(i,)) for i in range(1, n + 1)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == [], "\n\n".join(errors)
    # Media only: the link pass may have filed the account the address names.
    assert len([e for e in case.list_entities() if e["type"] == "media"]) == n
    assert len(client.get(f"/api/cases/{cid}/media").json()) == n


def test_download_job_bad_url(client):
    cid = client.post("/api/cases", json={"name": "Job"}).json()["id"]
    job_id = client.post(
        f"/api/cases/{cid}/media/download",
        json={"url": "https://localhost:1/nothing-here"},
    ).json()["job_id"]

    job = wait_for_job(client, job_id)
    assert job["status"] == "error"
    assert job["error"]


# --- gated downloads: on-demand cookies (v2) ------------------------------


def test_public_download_never_passes_cookies(client, monkeypatch):
    """Local-first: the first (default) attempt must carry no cookie options at
    all — public media is downloaded without ever touching the browser session,
    even once a cookie source has been saved."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "NoCookies"}).json()["id"]
    case = Case.open(cid)

    def extract_info(ydl, url, download):
        assert "cookiesfrombrowser" not in ydl.opts
        assert "cookiefile" not in ydl.opts
        return {"id": "abc123", "title": "Public clip"}

    install_fake_ydl(monkeypatch, extract_info)
    result = media_engine.download_url(case, "https://example.com/watch?v=abc123")
    assert result["item"]["title"] == "Public clip"


def test_auth_wall_returns_needs_auth(client, monkeypatch):
    """A login-gated link (yt-dlp reports an auth-shaped error, gallery-dl has
    no extractor) must not just error — it returns a needs_auth signal carrying
    the platform so the UI can offer the cookie affordance."""
    import sys

    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Gated"}).json()["id"]
    case = Case.open(cid)

    _install_failing_ydl(monkeypatch, "ERROR: Private video. Sign in if you've been granted access")
    _install_fake_gallery_dl(monkeypatch, unsupported=True)

    result = media_engine.download_url(case, "https://youtube.com/watch?v=priv")
    assert result == {"needs_auth": True, "platform": sys.platform}


def test_gallery_auth_error_returns_needs_auth(client, monkeypatch):
    """The image path can hit the wall too: gallery-dl raising its typed
    AuthenticationError must surface needs_auth, not crash the job — whether the
    listing reports it or the download of a picked file does."""
    import sys

    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "GatedImg"}).json()["id"]
    case = Case.open(cid)

    _install_failing_ydl(monkeypatch, "No video could be found")
    # "Credentials", not a phrase the message reading knows: the name alone says wall.
    _install_fake_gallery_dl(monkeypatch, error=("AuthenticationError", "Bad credentials"))

    result = media_engine.download_url(case, "https://instagram.com/p/priv")
    assert result == {"needs_auth": True, "platform": sys.platform}
    picked = media_engine.download_url(case, "https://instagram.com/p/priv", index=2)
    assert picked == {"needs_auth": True, "platform": sys.platform}


def test_non_auth_failure_does_not_prompt_cookies(client, monkeypatch):
    """A dead link (no auth signal anywhere) keeps today's behavior: a plain
    error, never a cookie prompt the user can do nothing useful with."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Dead"}).json()["id"]
    case = Case.open(cid)

    _install_failing_ydl(monkeypatch, "ERROR: Unable to download webpage: HTTP Error 404")
    _install_fake_gallery_dl(monkeypatch, unsupported=True)

    try:
        media_engine.download_url(case, "https://example.com/nope")
        raise AssertionError("expected RuntimeError, not a needs_auth prompt")
    except RuntimeError as exc:
        assert "no extractor" in str(exc)


def test_retry_with_browser_threads_cookiesfrombrowser(client, monkeypatch):
    """Retrying a gated link with a browser cookie source hands yt-dlp
    cookiesfrombrowser=(name,) so it downloads as the logged-in user."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "CookieBrowser"}).json()["id"]
    case = Case.open(cid)

    def extract_info(ydl, url, download):
        assert ydl.opts["cookiesfrombrowser"] == ("firefox",)
        return {"id": "abc123", "title": "Gated clip"}

    install_fake_ydl(monkeypatch, extract_info)
    result = media_engine.download_url(
        case, "https://youtube.com/watch?v=priv", cookies={"browser": "firefox"}
    )
    assert result["item"]["title"] == "Gated clip"


def test_windows_chromium_returns_guidance(client, monkeypatch):
    """On Windows a Chromium cookie DB is locked/app-bound-encrypted, so we do
    not even attempt it: pick Chrome there and the backend returns a guidance
    signal instead of constructing yt-dlp."""
    import sys

    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "WinChrome"}).json()["id"]
    case = Case.open(cid)

    monkeypatch.setattr(sys, "platform", "win32")
    called = []
    install_fake_ydl(monkeypatch, lambda ydl, url, download: called.append(1) or {"id": "x"})

    result = media_engine.download_url(
        case, "https://youtube.com/watch?v=priv", cookies={"browser": "chrome"}
    )
    assert result == {"needs_auth": True, "guidance": "windows-chromium"}
    assert called == [], "must not touch yt-dlp for a locked Windows Chromium store"


def test_cookies_file_threads_absolute_cookiefile(client, monkeypatch):
    """A cookies.txt source hands yt-dlp its protected absolute path."""
    import os

    from azimut import config
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "CookieFile"}).json()["id"]
    case = Case.open(cid)

    def extract_info(ydl, url, download):
        assert os.path.isabs(ydl.opts["cookiefile"])
        assert ydl.opts["cookiefile"] == str(config.cookies_file_path())
        return {"id": "abc123", "title": "Gated via file"}

    install_fake_ydl(monkeypatch, extract_info)
    result = media_engine.download_url(
        case, "https://youtube.com/watch?v=priv", cookies={"file": "cookies.txt"}
    )
    assert result["item"]["title"] == "Gated via file"


def test_gallery_dl_is_told_facets_always_and_a_session_only_when_given(client, monkeypatch):
    """What gallery-dl is told before it reads a link.

    Cookies when there are any: a browser source as a [name] list, a file source as a
    path string. And Bluesky's facets always — an AT Protocol post keeps its links
    beside its words rather than in them, and the words hold an address printed with an
    ellipsis through it.

    Each run is told on its own. In-process, a session once set stayed in gallery-dl's
    config for every later read, so a cookie-less attempt was not cookie-less any more.
    """
    from azimut import config
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Told"}).json()["id"]
    case = Case.open(cid)
    _install_failing_ydl(monkeypatch)
    runs = _install_fake_gallery_dl(
        monkeypatch, [("https://cdn.test/a.jpg", {"filename": "a", "extension": "jpg"})]
    )

    def said(cookies):
        runs.clear()
        media_engine.download_url(case, "https://x.com/u/status/5", cookies=cookies)
        args = runs[0][2]
        assert args[args.index("-o") : args.index("-o") + 2] == [
            "-o", "extractor.bluesky.metadata=facets"
        ]
        return [args[i + 1] for i, one in enumerate(args) if one == "-o"][1:]

    assert said({"browser": "firefox"}) == ['extractor.cookies=["firefox"]']
    assert said({"file": "cookies.txt"}) == [
        "extractor.cookies=" + json.dumps(str(config.cookies_file_path()))
    ]
    assert said(None) == [], "no cookies → nothing about cookies is said"


def test_a_post_is_read_for_its_words_whatever_the_platform_calls_them(monkeypatch):
    """Where a post keeps its text, and where it keeps the links it points at.

    Everything the import prefills is read from a post's own words: the name, the
    position scanned out of it, the source it names. `content` is what X and Mastodon
    call them and it was the only field read, so a Bluesky post — which carries `text`
    — arrived with a filename for a title, no coordinates and no source, three symptoms
    of one missing key.

    Its links are a second reading: an AT Protocol post prints an address truncated to
    an ellipsis and keeps the whole of it in a facet, so scanning the words gives half
    an address with nothing to say it is half.
    """
    from azimut.engine import media as media_engine

    bluesky = media_engine._gallery_dl_item(
        "https://cdn.test/a.jpg",
        {
            "filename": "3mthgt4lups2f_1",
            "extension": "jpg",
            "text": "Quito, Ecuador\nSource: bsky.app/profile/x/post/…",
            "author": {"handle": "scaratlas.bsky.social", "displayName": "Scar Atlas"},
            "uris": ["https://x.com/atummundi/status/1"],
        },
    )
    assert bluesky["title"] == "Quito, Ecuador"
    assert bluesky["uploader"] == "Scar Atlas"
    assert bluesky["links"] == ["https://x.com/atummundi/status/1"]

    # And what already worked keeps working: `content` still wins where a site has it.
    x = media_engine._gallery_dl_item(
        "https://cdn.test/b.jpg",
        {"filename": "b", "extension": "jpg", "content": "10.39, -66.89", "text": "ignored"},
    )
    assert x["title"] == "10.39, -66.89"
    assert x["links"] == []


def test_cookies_from_preference_maps_each_source():
    from azimut.engine import media as media_engine

    assert media_engine.cookies_from_preference(None) is None
    assert media_engine.cookies_from_preference({"source": "none"}) is None
    assert media_engine.cookies_from_preference({"source": "browser", "browser": "firefox"}) == {
        "browser": "firefox"
    }
    assert media_engine.cookies_from_preference({"source": "file", "file": "cookies.txt"}) == {
        "file": "cookies.txt"
    }
    # an incomplete record is treated as off, never a half-applied source
    assert media_engine.cookies_from_preference({"source": "browser"}) is None


def test_download_use_cookies_threads_saved_preference(client, monkeypatch):
    """The download route stays cookie-less by default; only ``use_cookies``
    reads the saved preference and hands it to the engine — that's what keeps
    public media off the login session."""
    from azimut.engine import media as media_engine

    cid = client.post("/api/cases", json={"name": "UseCookies"}).json()["id"]
    client.put(
        "/api/settings/prefs",
        json={"download_cookies": {"source": "browser", "browser": "firefox"}},
    )

    seen = []

    def fake_download(case, url, progress_hook=None, *, index=None, title=None, cookies=None):
        seen.append(cookies)
        return {"multi": False, "duplicate": False, "item": {"path": "media/x"}, "entity": {}}

    monkeypatch.setattr(media_engine, "download_url", fake_download)

    for use_cookies, expected in ((False, None), (True, {"browser": "firefox"})):
        job_id = client.post(
            f"/api/cases/{cid}/media/download",
            json={"url": "https://x.test/1", "use_cookies": use_cookies},
        ).json()["job_id"]
        job_result(client, job_id)

    assert seen == [None, {"browser": "firefox"}]


def test_concurrent_sidecar_merges_do_not_drop_each_other(client, monkeypatch):
    """Two background writers touching one sidecar keep both fields: the merge is
    a read-modify-write under the case lock, not a last-writer-wins overwrite.

    The real worker is off: this is about the lock, not about when enrichment
    happens to land.
    """
    import threading

    from azimut.engine import media as media_engine
    from azimut.engine import workqueue
    from azimut.workspace import Case

    monkeypatch.setattr(workqueue, "start_workers", False)
    cid = client.post("/api/cases", json={"name": "Merge"}).json()["id"]
    rel = _upload(client, cid, "shot.png", png_bytes()).json()["item"]["path"]
    case = Case.open(cid)

    start = threading.Barrier(2)

    def write(patch):
        start.wait(timeout=WAIT)
        for _ in range(20):
            media_engine.merge_item(case, rel, patch)

    threads = [
        threading.Thread(target=write, args=({"thumbnail": "media/.thumbs/x.jpg"},)),
        threading.Thread(target=write, args=({"dhash": "ff00ff00ff00ff00"},)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        # A join that gives up does not stop the thread: it goes on writing into a
        # case the teardown is about to delete, which on Windows is a locked
        # `case.db` and a temp directory that cannot be removed — reported as an
        # error against whichever test happened to be running. Ten seconds was
        # this machine's budget for forty merges; the Windows shard commits each
        # one at `synchronous = FULL` and wants the suite's own. A writer that
        # really is stuck now says so here, where the stack still means something.
        t.join(timeout=WAIT)
        assert not t.is_alive(), "a sidecar writer never finished"

    item = media_engine.read_item(case, rel)
    assert item["thumbnail"] == "media/.thumbs/x.jpg"
    assert item["dhash"] == "ff00ff00ff00ff00"


def test_naming_an_item_survives_the_enrichment_of_the_same_sidecar(client, monkeypatch):
    """The Save gate names an item just after filing it, while the enrichment job
    that filing queued is writing the file's own facts to the same sidecar. Both
    writes have to survive: the regression this guards dropped the typed name.
    """
    import threading

    from azimut.engine import media as media_engine
    from azimut.engine import workqueue
    from azimut.workspace import Case

    monkeypatch.setattr(workqueue, "start_workers", False)
    cid = client.post("/api/cases", json={"name": "Naming"}).json()["id"]
    rel = _upload(client, cid, "shot.png", png_bytes()).json()["item"]["path"]
    case = Case.open(cid)

    enrichment_started = threading.Event()
    let_enrichment_finish = threading.Event()
    real_write = media_engine._write_sidecar
    blocked_once = False

    def block_enrichment_write(path, data):
        nonlocal blocked_once
        if data.get("dhash") and not blocked_once:
            blocked_once = True
            enrichment_started.set()
            assert let_enrichment_finish.wait(timeout=WAIT)
        real_write(path, data)

    monkeypatch.setattr(media_engine, "_write_sidecar", block_enrichment_write)
    enrich_thread = threading.Thread(
        target=media_engine.merge_item,
        args=(case, rel, {"dhash": "ff00ff00ff00ff00"}),
    )
    enrich_thread.start()
    assert enrichment_started.wait(timeout=WAIT)

    renamed = {}

    def name_it():
        renamed.update(media_engine.update_media(case, rel, {"title": "Yard panorama"}))

    name_thread = threading.Thread(target=name_it)
    name_thread.start()
    let_enrichment_finish.set()
    enrich_thread.join(timeout=WAIT)
    name_thread.join(timeout=WAIT)
    assert not enrich_thread.is_alive()
    assert not name_thread.is_alive()

    item = media_engine.read_item(case, renamed["path"])
    assert item["title"] == "Yard panorama"
    assert item["dhash"] == "ff00ff00ff00ff00"


def test_media_page_filters_and_counts_the_files_that_state_a_position(client):
    """The GPS facet is the browse-time half of import enrichment: a case of four
    hundred files, and the question is which ones told us where they were taken.
    A video's container tags count exactly like an image's EXIF — both land on the
    same sidecar field."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Positions"}).json()["id"]
    case = Case.open(cid)
    photo = _upload(client, cid, "photo.png", png_bytes(color=(9, 0, 0))).json()["item"]
    clip = _upload(client, cid, "clip.png", png_bytes(color=(10, 0, 0))).json()["item"]
    _upload(client, cid, "plain.png", png_bytes(color=(11, 0, 0)))

    media_engine.merge_item(case, photo["path"], {"gps": {"lat": 48.8583, "lon": 2.2945}})
    # a video states its position in the container tags, not in EXIF
    media_engine.merge_item(
        case, clip["path"], {"kind": "video", "gps": {"lat": -33.86, "lon": 151.21}}
    )

    everything = client.get(f"/api/cases/{cid}/media/page").json()
    assert everything["total"] == 3
    assert everything["facets"]["gps_count"] == 2

    located = client.get(f"/api/cases/{cid}/media/page", params={"gps": "true"}).json()
    assert located["total"] == 2
    assert {item["path"] for item in located["items"]} == {photo["path"], clip["path"]}
    # the type chooser keeps counting inside the GPS filter, so its numbers say
    # what clicking one would actually give
    assert located["facets"]["category_counts"]["video"] == 1
    assert located["facets"]["category_counts"]["image"] == 1

    # ...and the GPS count follows the selected category the same way
    videos = client.get(
        f"/api/cases/{cid}/media/page", params={"gps": "true", "category": "video"}
    ).json()
    assert videos["total"] == 1
    assert videos["facets"]["gps_count"] == 1


def test_media_page_ignores_a_half_written_position(client):
    """Enrichment never writes a partial point, but a hand-edited sidecar can hold
    one. A row the map could not place must not be offered as locatable."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Half position"}).json()["id"]
    case = Case.open(cid)
    item = _upload(client, cid, "odd.png", png_bytes(color=(12, 0, 0))).json()["item"]

    for broken in ({"lat": 48.0}, {"lat": 48.0, "lon": None}, {"lat": "north", "lon": "east"}):
        media_engine.merge_item(case, item["path"], {"gps": broken})
        page = client.get(f"/api/cases/{cid}/media/page").json()
        assert page["facets"]["gps_count"] == 0, broken


def test_the_browse_index_leaves_the_metadata_dumps_to_the_per_item_read(client):
    """Enrichment's full EXIF/video dumps are hundreds of rows per file. The
    listings are read 200 at a time (and whole, by the pickers), so a fat field on
    every row would multiply every one of those responses. They live in the
    sidecar and reach the UI one file at a time."""
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Fat metadata"}).json()["id"]
    case = Case.open(cid)
    item = _upload(client, cid, "shot.png", png_bytes()).json()["item"]
    exif = {f"Tag{n:03d}": "v" * 64 for n in range(120)}
    media_engine.merge_item(case, item["path"], {"exif": exif, "gps": {"lat": 1.0, "lon": 2.0}})

    page = client.get(f"/api/cases/{cid}/media/page").json()
    listed = client.get(f"/api/cases/{cid}/media").json()
    assert "exif" not in page["items"][0]
    assert "exif" not in listed[0]
    # the parsed facts are small and stay indexed: the grid's pin and the GPS
    # filter both read them off the page
    assert page["items"][0]["gps"] == {"lat": 1.0, "lon": 2.0}
    assert page["facets"]["gps_count"] == 1

    one = client.get(f"/api/cases/{cid}/media/item", params={"path": item["path"]}).json()
    assert one["exif"] == exif
    assert one["path"] == item["path"]
    # the states the UI polls come along, so one read serves the whole panel
    assert one["thumb_state"] == "ready"
    assert one["entity_id"] == graph_read.entities(cid)[0]["id"]


def test_the_per_item_read_refuses_a_path_outside_the_case(client):
    cid = client.post("/api/cases", json={"name": "Traversal"}).json()["id"]

    assert (
        client.get(f"/api/cases/{cid}/media/item", params={"path": "../../etc/passwd"}).status_code
        == 400
    )
    assert (
        client.get(f"/api/cases/{cid}/media/item", params={"path": "media/gone.png"}).status_code
        == 404
    )


def test_enrich_counts_the_jobs_the_queue_took(client):
    """Naming a file whose kind carries no enrichment queues nothing, and the
    toast must not announce work that will never run."""
    from azimut.engine import workqueue

    cid = client.post("/api/cases", json={"name": "Enrich count"}).json()["id"]
    image = _upload(client, cid, "shot.png", png_bytes()).json()["item"]
    audio = client.post(
        f"/api/cases/{cid}/media/upload",
        files={"file": ("note.mp3", io.BytesIO(b"ID3\x04\x00\x00\x00\x00\x00\x00"), "audio/mpeg")},
    ).json()["item"]

    assert audio["kind"] not in ("image", "video")
    assert client.post(f"/api/cases/{cid}/media/enrich", json={"path": audio["path"]}).json() == {
        "queued": 0
    }
    assert client.post(f"/api/cases/{cid}/media/enrich", json={"path": image["path"]}).json() == {
        "queued": 1
    }
    assert workqueue.wait_until_idle(timeout=WAIT)


# ── clipboard paste ──────────────────────────────────────────────────────────
# A screenshot taken with the system tool exists only in the clipboard, so there
# is no file to drop and no name or origin to read off one. That is the whole
# reason this route is not `upload`: the title and the source are stated in the
# dialog or not at all, and the provenance must not claim a file was chosen.


def _paste(client, cid, data=None, name="image.png", **fields):
    return client.post(
        f"/api/cases/{cid}/media/paste",
        files={"file": (name, io.BytesIO(png_bytes() if data is None else data), "image/png")},
        data=fields,
    )


def test_paste_files_the_image_under_its_typed_title_and_source(client):
    cid = client.post("/api/cases", json={"name": "Paste"}).json()["id"]

    body = _paste(
        client, cid, title="Front gate", source_url="https://example.com/page"
    ).json()

    assert body["duplicate"] is False
    item = body["item"]
    # the title names the file, because "image.png" is what every clipboard calls it
    assert item["filename"] == "Front gate.png"
    assert item["title"] == "Front gate"
    assert item["kind"] == "image"
    # recorded as a paste, never as an upload: a screenshot with no stated source
    # must not read like a file somebody picked off a disk
    assert item["source"]["type"] == "clipboard"
    assert item["source"]["url"] == "https://example.com/page"
    assert item["source"]["original_name"] == "image.png"

    entity = graph_read.entities(cid)[0]
    assert entity["type"] == "media"
    assert entity["label"] == "Front gate"
    assert entity["provenance"]["by"] == "paste"
    assert entity["attrs"]["source_url"] == "https://example.com/page"
    assert client.get(f"/files/{cid}/{item['path']}").status_code == 200


def test_paste_without_a_title_is_stamped_rather_than_called_image(client):
    cid = client.post("/api/cases", json={"name": "Unnamed paste"}).json()["id"]

    item = _paste(client, cid).json()["item"]

    assert item["filename"].startswith("paste-")
    assert item["filename"].endswith(".png")
    # nothing was stated, so nothing is claimed
    assert "url" not in item["source"]


def test_pasting_the_same_crop_twice_is_one_file(client):
    """Deduped like any import: the bytes are the identity, whatever gesture
    brought them in, and a second Ctrl+V is usually a doubt about the first."""
    cid = client.post("/api/cases", json={"name": "Twice"}).json()["id"]
    pixels = png_bytes(color=(3, 9, 27))

    first = _paste(client, cid, pixels, title="Gate").json()
    again = _paste(client, cid, pixels, title="Gate again").json()

    assert first["duplicate"] is False and again["duplicate"] is True
    assert len(client.get(f"/api/cases/{cid}/media").json()) == 1


def test_a_paste_and_a_drop_count_as_one_facet(client):
    """Both are material the analyst brought in by hand, which is what the
    Imports filter asks. They stay two source types because only one of them can
    say where it came from."""
    cid = client.post("/api/cases", json={"name": "Facet"}).json()["id"]
    _upload(client, cid, "dropped.png", png_bytes(color=(1, 2, 3)))
    _paste(client, cid, png_bytes(color=(4, 5, 6)), title="Pasted")

    facets = client.get(f"/api/cases/{cid}/media/page").json()["facets"]
    assert facets["category_counts"]["upload"] == 2

    filtered = client.get(
        f"/api/cases/{cid}/media/page", params={"category": "upload"}
    ).json()
    assert len(filtered["items"]) == 2


def test_paste_refuses_anything_that_is_not_a_readable_image(client):
    """The clipboard is not a file picker: a case takes a pasted screenshot, not
    an arbitrary payload."""
    cid = client.post("/api/cases", json={"name": "Not an image"}).json()["id"]

    refused = _paste(client, cid, b"this is not a png", name="clip.txt")

    assert refused.status_code == 422
    assert "readable image" in refused.json()["detail"]
    assert client.get(f"/api/cases/{cid}/media").json() == []


def test_paste_refuses_a_source_that_is_not_an_http_url(client):
    """The source is provenance. A `javascript:` or `data:` string is not one,
    and it would be read back as a link in the details panel."""
    cid = client.post("/api/cases", json={"name": "Bad source"}).json()["id"]

    refused = _paste(client, cid, title="Gate", source_url="javascript:alert(1)")

    assert refused.status_code == 422
    assert "http(s)" in refused.json()["detail"]
    assert client.get(f"/api/cases/{cid}/media").json() == []


def test_paste_is_bounded_at_the_edge_like_every_other_swallowed_image(client, monkeypatch):
    """Refusing early is what keeps a mistaken Ctrl+V from writing an enormous
    temporary nobody asked for."""
    from azimut.api import media as media_api
    from azimut.workspace import Case

    monkeypatch.setattr(media_api, "MAX_IMAGE_BYTES", 100)
    cid = client.post("/api/cases", json={"name": "Bounded paste"}).json()["id"]

    refused = _paste(client, cid, title="Huge")

    assert refused.status_code == 413
    assert "under" in refused.json()["detail"]
    assert list(Case.open(cid).media_dir.glob("*.png")) == []


def test_cancelling_a_job_is_a_flag_and_never_a_kill(client):
    """A thread cannot be interrupted from outside, so a cancel is a question the work
    answers where stopping is safe. What the route owes the caller is whether anybody
    heard — and a job already over heard nothing, which is not an error about it."""
    from azimut import jobs

    finished = jobs.start("test", lambda set_progress: "done")
    for _ in range(100):
        if jobs.get(finished)["status"] != "running":
            break
        time.sleep(0.02)
    assert client.post(f"/api/jobs/{finished}/cancel").json() == {"stopped": False}

    held = threading.Event()
    running = jobs.start("test", lambda set_progress, stopping: held.wait(5), stoppable=True)
    assert client.post(f"/api/jobs/{running}/cancel").json() == {"stopped": True}
    assert jobs.cancelled(running) is True
    held.set()

    assert client.post("/api/jobs/nope/cancel").status_code == 404


def test_a_slot_that_needs_a_picture_is_not_handed_the_quoted_video(client, monkeypatch):
    """A post publishing a geolocation carries the picture *and* quotes the footage.

    yt-dlp reads a post for its video, so it answers with the clip and the published
    picture stays invisible — and the slot that receives it is the one place in the app
    that has nowhere to put a video. Saying so before the download is what lets the image
    extractor be tried at all, where today it is only reached when yt-dlp found nothing.
    """
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "QuotedVideo"}).json()["id"]
    case = Case.open(cid)
    install_fake_ydl(
        monkeypatch,
        lambda ydl, url, download=False: {
            "id": "v1", "title": "the quoted clip", "ext": "mp4", "extractor": "twitter",
        },
        # Distinct bytes from the picture below, or the library would dedupe the two and
        # the test would be reading the first download back twice.
        content_fn=lambda info: png_bytes(color=(10, 90, 200)),
    )
    _install_fake_gallery_dl(
        monkeypatch,
        [("https://pbs.twimg.com/media/proof.jpg",
          {"filename": "proof", "extension": "jpg", "content": "the published proof"})],
    )

    # Asked for nothing in particular, the clip is a perfectly good answer.
    plain = media_engine.download_url(case, "https://x.com/u/status/1")
    assert plain["item"]["source"]["title"] == "the quoted clip"
    assert plain["item"]["source"]["downloader"] == "yt-dlp"

    # Asked for a picture, the same post answers with the picture instead.
    wanted = media_engine.download_url(case, "https://x.com/u/status/2", wants="image")
    assert wanted["item"]["source"]["downloader"] == "gallery-dl"
    assert wanted["item"]["title"] == "the published proof"


def test_a_tombstone_is_read_as_a_wall_so_the_cookies_can_be_offered(client, monkeypatch):
    """What a site says about content a guest cannot see is what it says about content
    that is gone, and X says both in the same words.

    Read as a plain failure, a login wall was unrecoverable: no ``needs_auth``, so no
    prompt, so no cookie source was ever stored — and every later retry went out
    cookie-less too, because the only thing that sets that source is the prompt.
    """
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Tombstone"}).json()["id"]
    case = Case.open(cid)
    _install_failing_ydl(monkeypatch, message="No video could be found in this tweet")
    _install_fake_gallery_dl(monkeypatch, error=("AbortExtraction", "Unavailable"))

    assert media_engine.download_url(case, "https://x.com/u/status/1") == {
        "needs_auth": True,
        "platform": sys.platform,
    }

    # Refused *with* a session is a third answer, and it is the one worth saying out loud:
    # the platform's own wording is a tombstone nobody can act on, where "the session did
    # not get through" names the thing to fix.
    refused = media_engine.download_url(
        case, "https://x.com/u/status/1", cookies={"browser": "firefox"}
    )
    assert refused == {"needs_auth": True, "platform": sys.platform, "refused": True}


def test_a_session_given_once_is_not_asked_for_again(client, monkeypatch):
    """An answer given once should not be asked for again.

    The wall prompt is what *stores* a cookie source, and every road went out cookie-less,
    hit the wall and put the question back on screen — which for a hundred rows of a binder
    is a hundred questions with one answer. Public media still never touches the session:
    cookie-less first, then once, on a wall, with whatever the settings hold.
    """
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Session"}).json()["id"]
    case = Case.open(cid)
    _install_failing_ydl(monkeypatch, message="No video could be found in this tweet")

    # With nothing configured, the wall stands and the prompt is what has to appear.
    tried = _install_fake_gallery_dl(monkeypatch, error=("AbortExtraction", "Unavailable"))
    assert media_engine.fetch_url(case, "https://x.com/u/status/1")["needs_auth"] is True
    assert len(tried) == 1, "no session to try, so one attempt"

    # With one configured, the same wall is answered rather than reported — and when the
    # session does not get past it either, the real error surfaces instead of the question
    # being asked a second time.
    client.put(
        "/api/settings/prefs",
        json={"download_cookies": {"source": "browser", "browser": "firefox"}},
    )
    tried.clear()
    answer = media_engine.fetch_url(case, "https://x.com/u/status/2")
    assert answer["needs_auth"] is True and answer["refused"] is True
    assert len(tried) == 2, "cookie-less first, then once with the stored session"

    # And a caller that named its own session is answered on its own attempt alone. A
    # cookie file rather than a browser, because a Chromium pick is answered by the
    # Windows guard before anything is tried and the assertion would be about that.
    tried.clear()
    assert media_engine.fetch_url(
        case, "https://x.com/u/status/3", cookies={"file": "cookies.txt"}
    )["refused"] is True
    assert len(tried) == 1


def test_a_link_that_only_says_unavailable_is_retried_with_the_session(client, monkeypatch):
    """The accepted cost of reading a tombstone as a wall, stated as a test.

    "Unavailable" is what X says about a post a guest cannot read *and* about one that was
    deleted, so a dead link gets the second attempt too, and that attempt carries the
    analyst's cookies to a host that never asked for them. Kept, because the alternative is
    a question in the middle of a hundred-row press and because the first attempt is always
    cookie-less — and written down here and in SPEC's security posture so it is a decision
    rather than a surprise.
    """
    from azimut.engine import media as media_engine
    from azimut.workspace import Case

    cid = client.post("/api/cases", json={"name": "Dead"}).json()["id"]
    case = Case.open(cid)
    _install_failing_ydl(monkeypatch, message="Unable to extract")
    sessions = []
    _install_fake_gallery_dl(monkeypatch, error=("RuntimeError", "Unavailable"))
    real = media_engine.download_url

    def watched(case_, url, **asked):  # noqa: ANN001 — a spy over one call
        sessions.append(asked.get("cookies"))
        return real(case_, url, **asked)

    monkeypatch.setattr(media_engine, "download_url", watched)
    client.put(
        "/api/settings/prefs",
        json={"download_cookies": {"source": "browser", "browser": "firefox"}},
    )

    media_engine.fetch_url(case, "https://x.com/u/status/9")
    assert sessions[0] is None, "the first attempt is cookie-less, always"
    assert sessions[1] == {"browser": "firefox"}, "and the wall is answered with the session"
