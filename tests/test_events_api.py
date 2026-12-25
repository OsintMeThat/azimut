"""The SSE nudge channel (api/events.py) and its one producer so far, ingest.

Events are advisory ("case X gained a capture") — the contract that matters is
that an ingest reliably nudges listeners with enough to know whether to
refresh, and that a saturated listener degrades to a missed nudge, never an
error inside the request that produced it.
"""

import asyncio
import io
import json

from PIL import Image

from azimut.api import events


def _png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (30, 90, 30)).save(buf, format="PNG")
    return buf.getvalue()


def test_publish_reaches_every_subscriber_and_unsubscribe_stops_it():
    async def scenario():
        a, b = events.subscribe(), events.subscribe()
        events.publish({"type": "capture", "case_id": "x"})
        assert (await a.get())["case_id"] == "x"
        assert (await b.get())["case_id"] == "x"
        events.unsubscribe(a)
        events.publish({"type": "capture", "case_id": "y"})
        assert (await b.get())["case_id"] == "y"
        assert a.empty()  # unsubscribed — no longer receives
        events.unsubscribe(b)

    asyncio.run(scenario())


def test_a_full_queue_drops_the_nudge_instead_of_failing_the_producer():
    async def scenario():
        q = events.subscribe()
        try:
            for i in range(events._QUEUE_SIZE + 10):  # overflow must not raise
                events.publish({"n": i})
            assert q.qsize() == events._QUEUE_SIZE
        finally:
            events.unsubscribe(q)

    asyncio.run(scenario())


def test_ingest_publishes_a_capture_nudge(client):
    token = client.post("/api/settings/ingest-token").json()["ingest_token"]
    cid = client.post("/api/cases", json={"name": "Live"}).json()["id"]
    q = events.subscribe()
    try:
        r = client.post(
            "/api/ingest/screenshot",
            files={"image": ("shot.png", _png_bytes(), "image/png")},
            data={"url": "https://www.openstreetmap.org/#map=17/48.85/2.29",
                  "case_id": cid,
                  "lat": "48.85", "lon": "2.29", "title": "Test spot"},
            headers={"X-Azimut-Token": token},
        )
        assert r.status_code == 200
        event = q.get_nowait()  # the nudge is emitted inside the request
        assert event["type"] == "capture"
        assert event["case_id"] == cid
        assert event["title"] == "Test spot"
        assert event["site"] == "openstreetmap"
        assert event["path"] == r.json()["path"]
    finally:
        events.unsubscribe(q)


def test_sse_stream_frames_events_and_ends_on_disconnect(monkeypatch):
    # The generator is tested directly: TestClient deadlocks on infinite
    # streams (the disconnect never reaches a generator the response task is
    # itself waiting on), and what matters is ours anyway — framing, the
    # settle/keepalive comments, and that a disconnect unsubscribes the queue.
    monkeypatch.setattr(events, "_PING_SECONDS", 0.01)

    async def scenario():
        q = events.subscribe()
        polls = 0

        async def is_disconnected():
            nonlocal polls
            polls += 1
            return polls > 3  # stay connected long enough to see a ping

        events.publish({"type": "capture", "case_id": "c1"})
        chunks = [chunk async for chunk in events.sse_stream(q, is_disconnected)]
        assert chunks[0] == ": connected\n\n"
        assert 'data: {"type": "capture", "case_id": "c1"}\n\n' in chunks
        assert ": ping\n\n" in chunks  # keepalive fired once the queue drained
        # the disconnect cleaned up: no lingering subscriber
        events.publish({"type": "capture", "case_id": "c2"})
        assert q.empty()

    asyncio.run(scenario())


def test_events_route_is_registered(client):
    # resolves through FastAPI's (lazily included) routers — a plain GET would
    # hang the TestClient on the infinite stream, so prove registration by name
    assert client.app.url_path_for("events") == "/api/events"


def test_event_payload_is_json_on_the_wire():
    # what the frontend JSON.parses — one data: line per event
    line = f"data: {json.dumps({'type': 'capture', 'case_id': 'c1'})}\n\n"
    assert json.loads(line[len('data: '):].strip()) == {"type": "capture", "case_id": "c1"}


# --- the second channel: the extension's panels ---------------------------------
#
# A panel drawn over another map works the same case from the other side, and it
# cannot read the app's own channel: a content script's fetch carries the map
# site's origin, which the local guard refuses. So the same bus is offered on the
# token-gated ingest island, read by the extension's background worker.


def test_the_extension_channel_needs_the_pairing_token(client):
    assert client.get("/api/ingest/events").status_code == 401


def test_both_channels_are_registered(client):
    # A plain GET would hang the TestClient on a stream that never ends, so
    # registration is proved by name — the framing itself is tested above, on the
    # generator both routes share.
    assert client.app.url_path_for("events") == "/api/events"
    assert client.app.url_path_for("ingest_events") == "/api/ingest/events"


def _token(client):
    return client.post("/api/settings/ingest-token").json()["ingest_token"]


def _rect_grid(statuses=None, title=None):
    return {
        "title": title,
        "spec": {
            "azimut_grid": 1,
            "cell_m": 500,
            "anchor": {"lat": 48.0, "lon": 2.0},
            "lat_step": 0.0045,
            "lon_step": 0.0067,
            "aoi": {
                "type": "rect",
                "bounds": {"south": 48.0, "west": 2.0, "north": 48.02, "east": 2.02},
            },
            "statuses": statuses or {},
        },
    }


def _drain(q):
    out = []
    while not q.empty():
        out.append(q.get_nowait())
    return out


# --- what a sweep worked from two places says out loud --------------------------


def test_writing_a_grid_nudges_with_the_revision_it_wrote(client):
    cid = client.post("/api/cases", json={"name": "Sweep"}).json()["id"]
    q = events.subscribe()
    try:
        saved = client.put(
            f"/api/cases/{cid}/search-grids/north", json=_rect_grid(title="North")
        ).json()
        event = q.get_nowait()
        assert event["type"] == "grid"
        assert event["case_id"] == cid
        assert event["name"] == "north"
        assert event["title"] == "North"
        # the revision is what lets the surface that wrote it stay put, and every
        # other one know the nudge is news
        assert event["revision"] == saved["revision"]
    finally:
        events.unsubscribe(q)


def test_marking_cells_nudges_from_either_road_to_the_file(client):
    token = _token(client)
    cid = client.post("/api/cases", json={"name": "Sweep"}).json()["id"]
    client.put(f"/api/cases/{cid}/search-grids/north", json=_rect_grid())
    q = events.subscribe()
    try:
        _drain(q)
        # the app's own half
        first = client.post(
            f"/api/cases/{cid}/search-grids/north/marks", json={"marks": {"0:0": "cleared"}}
        ).json()
        app_event = q.get_nowait()
        # the extension's, over another map
        second = client.post(
            "/api/ingest/grid/marks",
            json={"case_id": cid, "name": "north", "marks": {"1:1": "flagged"}},
            headers={"X-Azimut-Token": token},
        ).json()
        ext_event = q.get_nowait()
    finally:
        events.unsubscribe(q)

    for event, answer in ((app_event, first), (ext_event, second)):
        assert event["type"] == "grid-marks"
        assert event["case_id"] == cid
        assert event["name"] == "north"
        assert event["revision"] == answer["revision"]
    # one file, one counter: the second mark is behind the first, never beside it
    assert second["revision"] > first["revision"]
    assert client.get(f"/api/cases/{cid}/search-grids/north").json()["statuses"] == {
        "0:0": "cleared",
        "1:1": "flagged",
    }


def test_the_app_marks_cells_without_writing_the_sweep_around_them(client):
    # The point of the route: two surfaces sweeping different cells of one grid
    # both land. A whole-spec save from either would carry the copy it loaded.
    token = _token(client)
    cid = client.post("/api/cases", json={"name": "Sweep"}).json()["id"]
    client.put(f"/api/cases/{cid}/search-grids/north", json=_rect_grid())
    client.post(
        "/api/ingest/grid/marks",
        json={"case_id": cid, "name": "north", "marks": {"0:0": "cleared"}},
        headers={"X-Azimut-Token": token},
    )
    client.post(
        f"/api/cases/{cid}/search-grids/north/marks", json={"marks": {"1:1": "flagged"}}
    )
    assert client.get(f"/api/cases/{cid}/search-grids/north").json()["statuses"] == {
        "0:0": "cleared",
        "1:1": "flagged",
    }


def test_the_app_can_clear_a_cell_back_to_unchecked(client):
    cid = client.post("/api/cases", json={"name": "Sweep"}).json()["id"]
    client.put(f"/api/cases/{cid}/search-grids/north", json=_rect_grid({"0:0": "cleared"}))
    client.post(f"/api/cases/{cid}/search-grids/north/marks", json={"marks": {"0:0": None}})
    assert client.get(f"/api/cases/{cid}/search-grids/north").json()["statuses"] == {}


def test_marking_a_grid_the_case_does_not_have(client):
    cid = client.post("/api/cases", json={"name": "Sweep"}).json()["id"]
    r = client.post(f"/api/cases/{cid}/search-grids/nope/marks", json={"marks": {"0:0": "cleared"}})
    assert r.status_code == 404


def test_discarding_a_grid_nudges_once_and_only_when_it_existed(client):
    cid = client.post("/api/cases", json={"name": "Sweep"}).json()["id"]
    client.put(f"/api/cases/{cid}/search-grids/north", json=_rect_grid())
    q = events.subscribe()
    try:
        _drain(q)
        client.delete(f"/api/cases/{cid}/search-grids/north")
        event = q.get_nowait()
        assert event == {"type": "grid-removed", "case_id": cid, "name": "north"}
        # gone already: nothing changed, so nothing is said
        client.delete(f"/api/cases/{cid}/search-grids/north")
        assert q.empty()
    finally:
        events.unsubscribe(q)


# --- and what the case's points say ---------------------------------------------


def test_saving_a_point_in_the_app_nudges_the_panels(client):
    cid = client.post("/api/cases", json={"name": "Points"}).json()["id"]
    q = events.subscribe()
    try:
        client.post(
            f"/api/cases/{cid}/satellite/place",
            json={"lat": 48.85, "lon": 2.29, "zoom": 17, "bearing": 0},
        )
        assert q.get_nowait() == {"type": "saved", "case_id": cid}
    finally:
        events.unsubscribe(q)


def test_generic_place_creation_and_edits_nudge_other_maps(client):
    cid = client.post("/api/cases", json={"name": "Generic points"}).json()["id"]
    q = events.subscribe()
    try:
        place = client.post(
            f"/api/cases/{cid}/entities",
            json={"type": "place", "label": "Quay", "attrs": {"lat": 48.85, "lon": 2.29}},
        ).json()
        assert q.get_nowait() == {"type": "saved", "case_id": cid}

        client.patch(
            f"/api/cases/{cid}/entities/{place['id']}",
            json={"label": "North quay"},
        )
        assert q.get_nowait() == {"type": "saved", "case_id": cid}
    finally:
        events.unsubscribe(q)


def test_deleting_a_point_nudges_the_panels(client):
    cid = client.post("/api/cases", json={"name": "Points"}).json()["id"]
    entity = client.post(
        f"/api/cases/{cid}/satellite/place",
        json={"lat": 48.85, "lon": 2.29, "zoom": 17, "bearing": 0},
    ).json()
    q = events.subscribe()
    try:
        _drain(q)
        client.delete(f"/api/cases/{cid}/entities/{entity['id']}")
        assert q.get_nowait() == {"type": "saved", "case_id": cid}
    finally:
        events.unsubscribe(q)


def test_deleting_something_no_map_draws_says_nothing(client):
    # the nudge is for the surfaces drawing a case on a map; a note is not one
    cid = client.post("/api/cases", json={"name": "Points"}).json()["id"]
    note = client.post(
        f"/api/cases/{cid}/entities", json={"type": "note", "label": "A thought"}
    ).json()
    q = events.subscribe()
    try:
        _drain(q)
        client.delete(f"/api/cases/{cid}/entities/{note['id']}")
        assert q.empty()
    finally:
        events.unsubscribe(q)


# --- and what a program writes ----------------------------------------------------


class _AsProgram:
    """The fixture's client speaks as the app's tab (Sec-Fetch-Site); a program sends
    neither that nor an Origin."""

    def __init__(self, client):
        self.client = client

    def __enter__(self):
        self.kept = self.client.headers.pop("sec-fetch-site")
        return self.client

    def __exit__(self, *exc):
        self.client.headers["sec-fetch-site"] = self.kept


def _place(client, cid, **headers):
    return client.post(
        f"/api/cases/{cid}/satellite/place",
        json={"lat": 48.85, "lon": 2.29, "zoom": 17, "bearing": 0},
        headers=headers or None,
    )


def test_a_program_writing_to_a_case_tells_the_tabs_to_read_it_again(client):
    cid = client.post("/api/cases", json={"name": "Programs"}).json()["id"]
    q = events.subscribe()
    try:
        _drain(q)
        with _AsProgram(client):
            assert _place(client, cid).status_code == 200
        # the route's own nudge for the maps, then the program's, once its answer went out
        assert _drain(q) == [{"type": "saved", "case_id": cid}, {"type": "changed", "case_id": cid}]
    finally:
        events.unsubscribe(q)


def test_the_tabs_own_writes_say_nothing_more(client):
    cid = client.post("/api/cases", json={"name": "Tab"}).json()["id"]
    q = events.subscribe()
    try:
        _drain(q)
        _place(client, cid)
        # a browser page sends an Origin on a write, whether or not it sends Sec-Fetch-Site
        with _AsProgram(client):
            _place(client, cid, origin="http://127.0.0.1")
        assert [e["type"] for e in _drain(q)] == ["saved", "saved"]
    finally:
        events.unsubscribe(q)


def test_a_plugins_panel_counts_as_a_program(client):
    cid = client.post("/api/cases", json={"name": "Panel"}).json()["id"]
    q = events.subscribe()
    try:
        _drain(q)
        _place(client, cid, **{"x-azimut-plugin": "scout"})
        assert {"type": "changed", "case_id": cid} in _drain(q)
    finally:
        events.unsubscribe(q)


def test_a_refused_write_a_read_and_a_reading_post_say_nothing(client):
    cid = client.post("/api/cases", json={"name": "Quiet"}).json()["id"]
    q = events.subscribe()
    try:
        _drain(q)
        with _AsProgram(client):
            client.get(f"/api/cases/{cid}/satellite/index")
            assert client.delete(f"/api/cases/{cid}/entities/nope").status_code >= 400
            client.post(f"/api/cases/{cid}/delete-impact", json={"paths": []})
        assert [e for e in _drain(q) if e["type"] == "changed"] == []
    finally:
        events.unsubscribe(q)


def test_which_requests_are_a_programs_write():
    from azimut.server import ProgramWrites

    def scope(method, path, *headers):
        return {"type": "http", "method": method, "path": path, "headers": [(h, b"x") for h in headers]}

    named = ProgramWrites.case_written
    assert named(scope("PUT", "/api/cases/c1/inspect/work")) == "c1"
    assert named(scope("DELETE", "/api/cases/c1/geolocating/leads/ld1")) == "c1"
    assert named(scope("POST", "/api/cases/c1/satellite/place", b"x-azimut-plugin", b"origin")) == "c1"
    # a page's own, a read, a route outside a case, a case itself, a reading POST
    assert named(scope("POST", "/api/cases/c1/satellite/place", b"origin")) is None
    assert named(scope("POST", "/api/cases/c1/satellite/place", b"sec-fetch-site")) is None
    assert named(scope("GET", "/api/cases/c1/media")) is None
    assert named(scope("POST", "/api/plugins/scout/ask")) is None
    assert named(scope("DELETE", "/api/cases/c1")) is None
    assert named(scope("POST", "/api/cases/c1/inspect/render-preview")) is None
    assert named(scope("POST", "/api/cases/c1/sheets/s1/promote/preview")) is None
    assert named({"type": "websocket", "path": "/api/cases/c1/x"}) is None
    # a comparison's preview files a picture, a search's check is kept with it, and a
    # proof or a search may be called by one of those words
    assert named(scope("POST", "/api/cases/c1/compare/sessions/Quay/preview")) == "c1"
    assert named(scope("POST", "/api/cases/c1/horizon/finds/Quay/check")) == "c1"
    assert named(scope("DELETE", "/api/cases/c1/proofs/preview")) == "c1"
    # a note's pieces may file a chart's picture
    assert named(scope("POST", "/api/cases/c1/notes/n1/pieces")) == "c1"
    assert named(scope("POST", "/api/cases/c1/sheets/s1/points")) is None
    assert named(scope("PUT", "/api/cases/c1/landmarks/overview")) == "c1"
    # the computing routes a program drives keep nothing in the case; a search named "rank" still writes
    assert named(scope("POST", "/api/cases/c1/horizon/finds/try")) is None
    assert named(scope("POST", "/api/cases/c1/horizon/finds/rank")) is None
    assert named(scope("POST", "/api/cases/c1/horizon/finds/rank/0123456789ab/cancel")) is None
    assert named(scope("POST", "/api/cases/c1/horizon/finds/rank/cancel")) == "c1"
    assert named(scope("POST", "/api/cases/c1/inspect/measure-scene")) is None


def test_the_posts_that_say_nothing_are_the_ones_that_only_read(client):
    # a new route ending in one of these words is listed here once it is known to write
    # nothing, or ProgramWrites learns that it does
    from azimut.server import ProgramWrites

    silent = set()
    for path, methods in client.app.openapi()["paths"].items():
        parts = path.strip("/").split("/")
        if len(parts) > 3 and parts[:2] == ["api", "cases"]:
            silent |= {"/".join(parts[3:]) for method in methods if ProgramWrites.only_reads(method.upper(), parts)}
    assert silent == {
        "bundle/reveal",
        "catalog/events",
        "entities/redirects",
        "horizon/finds/rank",
        "horizon/finds/rank/estimate",
        "horizon/finds/rank/{rank}/cancel",
        "horizon/finds/try",
        "notes/figure",
        "notes/infographic",
        "notes/pdf/diagrams",
        "notes/{note_id}/editions/compare",
        "scenes/ties",
        # a file sent out is written beside the other exports, never in the case
        "walls/bring/plan",
        # the words of a picture with its names covered, told and not kept
        "walls/hide",
        "walls/scene",
        "walls/{name}/send",
        "walls/{name}/send/preview",
        "sheets/{sheet_id}/media",
        "sheets/{sheet_id}/pictures",
        "sheets/{sheet_id}/points",
        "delete-impact",
        "entities/missing",
        "inspect/analyze",
        "inspect/auto-stitch",
        "inspect/measure-scene",
        "inspect/overview",
        "inspect/panorama-frames",
        "inspect/render-preview",
        "inspect/suggest",
        "libraries/{library_id}/export",
        "libraries/{library_id}/export/check",
        "libraries/{library_id}/export/{job_id}/cancel",
        "media/export/reveal",
        "media/metadata",
        "media/reveal",
        "notes/figure/counts",
        "notes/figure/kinds",
        "notes/figure/rows",
        "notes/html/preview",
        "notes/maps/describe",
        "notes/maps/steps",
        "notes/pdf/check",
        "notes/pdf/reveal",
        "notes/preview",
        "notes/{note_id}/editions/check",
        "notes/{note_id}/editions/reveal",
        "notes/{note_id}/github/check",
        "plates/reveal",
        "proof-imports/{token}/preview",
        "proofs/export/reveal",
        "reveal",
        "sheets/csv/reveal",
        "sheets/parse",
        "sheets/{sheet_id}/links/check",
        "sheets/{sheet_id}/map/preview",
        "sheets/{sheet_id}/promote/preview",
        "sheets/{sheet_id}/proofs/preview",
        "social-posts/describe",
    }


def test_a_nudge_from_another_thread_wakes_the_stream_at_once():
    # a job's thread, or a route run in the pool: the stream's loop is asleep in its wait
    import threading
    import time

    async def scenario():
        q = events.subscribe()
        try:
            getter = asyncio.ensure_future(q.get())
            await asyncio.sleep(0)
            began = time.monotonic()

            def later():
                time.sleep(0.1)  # the loop is asleep in its wait by then
                events.publish({"type": "changed", "case_id": "c1"})

            threading.Thread(target=later).start()
            assert await asyncio.wait_for(getter, timeout=3) == {"type": "changed", "case_id": "c1"}
            assert time.monotonic() - began < 1
        finally:
            events.unsubscribe(q)

    asyncio.run(scenario())


def test_which_callers_are_programs():
    assert events.from_program([]) is True
    assert events.from_program(["content-type", "user-agent"]) is True
    assert events.from_program(["origin"]) is False
    assert events.from_program(["sec-fetch-site", "origin"]) is False
    assert events.from_program(["sec-fetch-site", "x-azimut-plugin"]) is True


def test_a_programs_download_says_so_again_when_it_lands(client, monkeypatch):
    import time

    from azimut.api import media as media_api

    cid = client.post("/api/cases", json={"name": "Downloads"}).json()["id"]
    monkeypatch.setattr(media_api.media_engine, "fetch_url", lambda case, url, **kw: {"items": []})

    def finish(job_id):
        for _ in range(200):
            if client.get(f"/api/jobs/{job_id}").json()["status"] != "running":
                return
            time.sleep(0.01)

    q = events.subscribe()
    try:
        _drain(q)
        job = client.post(f"/api/cases/{cid}/media/download", json={"url": "https://example.org/v"}).json()
        finish(job["job_id"])
        assert [e for e in _drain(q) if e["type"] == "changed"] == []
        with _AsProgram(client):
            job = client.post(f"/api/cases/{cid}/media/download", json={"url": "https://example.org/v"}).json()
            finish(job["job_id"])
        # once as it was asked, once as it landed
        assert _drain(q) == [{"type": "changed", "case_id": cid}] * 2
    finally:
        events.unsubscribe(q)
