"""Settings API: API keys management, key tests, usage counters (all offline)."""

import json
import os
import stat
import sys

import httpx
import pytest

from azimut import config
from azimut.engine import google_tiles, scrapers, sentinel


def test_get_settings_defaults(client):
    body = client.get("/api/settings").json()
    assert body["api_keys"] == {}
    assert body["usage"] == {}
    assert body["month"] == config.month_key()


def test_ffmpeg_info_reports_bundled_copy(client, monkeypatch):
    from azimut.engine import ffmpeg

    monkeypatch.setattr(ffmpeg, "ffmpeg_path", lambda: "/opt/azimut/ffmpeg")
    monkeypatch.setattr(ffmpeg, "_bundled", lambda name: "/opt/azimut/ffmpeg")
    monkeypatch.setattr(ffmpeg, "_version", lambda exe: "n7.1")

    body = client.get("/api/settings/ffmpeg").json()
    assert body == {
        "available": True,
        "path": "/opt/azimut/ffmpeg",
        "source": "bundled",
        "version": "n7.1",
        "notice": False,
    }


def test_ffmpeg_info_reports_missing(client, monkeypatch):
    from azimut.engine import ffmpeg

    monkeypatch.setattr(ffmpeg, "ffmpeg_path", lambda: None)
    body = client.get("/api/settings/ffmpeg").json()
    assert body == {"available": False, "path": None, "source": None, "version": None, "notice": False}


def test_put_keys_lights_up_keyed_providers(client):
    saved = client.put("/api/settings/keys", json={"mapbox": "pk.abc"}).json()
    assert saved["api_keys"] == {"mapbox": "pk.abc"}
    ids = {p["id"] for p in client.get("/api/satellite/providers").json()}
    assert "mapbox-satellite" in ids
    assert "google-satellite" not in ids  # no google key yet

    client.put("/api/settings/keys", json={"google": "AIza.x"})
    providers = {p["id"]: p for p in client.get("/api/satellite/providers").json()}
    assert "mapbox-satellite" in providers  # untouched key survives a partial PUT
    google = providers["google-satellite"]
    assert google["capturable"] is True
    assert google["cacheable"] is False
    assert google["session"] == "google"
    assert google["meter"] == "google"


def test_put_empty_key_removes_it(client):
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    saved = client.put("/api/settings/keys", json={"mapbox": "  "}).json()
    assert saved["api_keys"] == {}
    ids = {p["id"] for p in client.get("/api/satellite/providers").json()}
    assert "mapbox-satellite" not in ids


def test_keys_never_reach_a_case_folder(client, monkeypatch):
    """Principle 7: keys live in settings.json only — nothing under cases/."""
    from PIL import Image

    from azimut.engine import tiles, workqueue

    monkeypatch.setattr(
        tiles, "_default_fetch", lambda c, u: Image.new("RGB", (256, 256), (9, 9, 9))
    )
    client.put("/api/settings/keys", json={"mapbox": "pk.SECRET"})
    cid = client.post("/api/cases", json={"name": "K"}).json()["id"]
    client.post(
        f"/api/cases/{cid}/satellite/capture",
        json={
            "lat": 48.85,
            "lon": 2.29,
            "zoom": 15,
            "width": 512,
            "height": 512,
            "provider": "mapbox-satellite",
        },
    )
    # the capture's thumbnail rewrites its sidecar, which Windows cannot open mid-rename
    assert workqueue.wait_until_idle(timeout=60)
    case_dir = config.cases_dir() / cid
    hits = [
        p
        for p in case_dir.rglob("*")
        if p.is_file() and p.suffix in (".json", ".md") and "pk.SECRET" in p.read_text()
    ]
    assert hits == []


def _upstream(status=200, content=b"JPEGDATA", headers=None):
    def get(url, **kwargs):
        get.urls.append(url)
        return httpx.Response(
            status,
            content=content,
            headers={"content-type": "image/jpeg", **(headers or {})},
            request=httpx.Request("GET", url),
        )

    get.urls = []
    return get


def _use_tile_upstream(monkeypatch, handler):
    """Route the tile proxy's pooled client through *handler* (``url -> Response``).

    The proxy reuses one shared httpx.Client, so patching module-level
    ``httpx.get`` no longer intercepts it — swap in a client with a mock
    transport that calls the same handler the old tests used.
    """
    from azimut.api import satellite

    monkeypatch.setattr(
        satellite,
        "_tile_client",
        httpx.Client(transport=httpx.MockTransport(lambda request: handler(str(request.url)))),
    )


def _png_bytes(size=512, colour=(10, 120, 10)):
    """A real encoded tile — the overzoom path decodes what it magnifies."""
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (size, size), colour).save(buf, format="PNG")
    return buf.getvalue()


def test_tile_proxy_serves_and_counts_exactly(client, monkeypatch):
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    upstream = _upstream(headers={"cache-control": "max-age=43200"})
    _use_tile_upstream(monkeypatch, upstream)

    r = client.get("/api/tiles/mapbox-satellite/14/8298/5639")
    assert r.status_code == 200
    assert r.content == b"JPEGDATA"
    assert r.headers["content-type"] == "image/jpeg"
    # provider cache policy passed through so the browser caches (and a cached
    # tile never re-hits the proxy — the counter can't over-count)
    assert r.headers["cache-control"] == "max-age=43200"
    assert "access_token=pk.abc" in upstream.urls[0]
    assert "/tiles/512/14/8298/5639" in upstream.urls[0]

    client.get("/api/tiles/mapbox-satellite/14/8298/5640")
    body = client.get("/api/settings").json()
    assert body["usage"]["mapbox"][body["month"]] == 2  # one bump per served tile


def test_tile_proxy_does_not_count_errors(client, monkeypatch):
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    _use_tile_upstream(monkeypatch, _upstream(status=404, content=b""))
    r = client.get("/api/tiles/mapbox-satellite/14/0/0")
    assert r.status_code == 404
    assert client.get("/api/settings").json()["usage"] == {}


def test_tile_proxy_unknown_provider_404(client):
    assert client.get("/api/tiles/nope/14/0/0").status_code == 404


def _flaky_upstream(monkeypatch, failures, content=b"JPEGDATA"):
    """An upstream that fails *failures* times (a status, or an exception to
    raise) before serving a tile. Returns the list of urls it was asked for."""
    from azimut.engine import tiles

    monkeypatch.setattr(tiles, "RETRY_PAUSE", 0)  # the wait is real, not the test's
    asked: list[str] = []

    def get(url, **kwargs):
        asked.append(url)
        if len(asked) <= len(failures):
            trouble = failures[len(asked) - 1]
            if isinstance(trouble, Exception):
                raise trouble
            return httpx.Response(
                trouble, content=b"", headers={"content-type": "text/plain"},
                request=httpx.Request("GET", url),
            )
        return httpx.Response(
            200, content=content, headers={"content-type": "image/jpeg"},
            request=httpx.Request("GET", url),
        )

    _use_tile_upstream(monkeypatch, get)
    return asked


def test_tile_proxy_asks_again_for_a_tile_that_timed_out(client, monkeypatch):
    """A renderer that misses its window usually answers the moment after. The
    tile the analyst asked for beats the hole they would have to notice."""
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    asked = _flaky_upstream(monkeypatch, [httpx.ReadTimeout("too slow")])

    r = client.get("/api/tiles/mapbox-satellite/14/8298/5639")
    assert r.status_code == 200
    assert r.content == b"JPEGDATA"
    assert len(asked) == 2
    # the lost attempt was never served, so it is not on the meter
    body = client.get("/api/settings").json()
    assert body["usage"]["mapbox"][body["month"]] == 1


def test_tile_proxy_asks_again_after_a_gateway_answer(client, monkeypatch):
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    asked = _flaky_upstream(monkeypatch, [503, 502])

    r = client.get("/api/tiles/mapbox-satellite/14/8298/5639")
    assert r.status_code == 200
    assert len(asked) == 3  # tiles.MAX_TILE_TRIES, all of them used
    body = client.get("/api/settings").json()
    assert body["usage"]["mapbox"][body["month"]] == 1


def test_tile_proxy_gives_up_rather_than_asking_forever(client, monkeypatch):
    from azimut.engine import tiles

    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    asked = _flaky_upstream(monkeypatch, [503] * 5)

    r = client.get("/api/tiles/mapbox-satellite/14/8298/5639")
    assert r.status_code == 503  # the provider's own answer, passed through
    assert len(asked) == tiles.MAX_TILE_TRIES
    assert client.get("/api/settings").json()["usage"] == {}


def test_tile_proxy_hands_on_what_the_provider_said_about_the_refusal(client, monkeypatch):
    """The day Copernicus' elevation service was down, every radar tile failed
    with a perfectly clear sentence and the map said "try again"."""
    from azimut.engine import tiles

    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    body = (
        b"<ows:ExceptionReport><ows:Exception><ows:ExceptionText>"
        b"java.lang.RuntimeException: Could not load necessary digital elevation "
        b"model for orthorectification! Please try again later."
        b"</ows:ExceptionText></ows:Exception></ows:ExceptionReport>"
    )
    asked: list[str] = []

    def refuse(url, **kwargs):
        asked.append(url)
        return httpx.Response(
            500, content=body, headers={"content-type": "application/xml"},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(tiles, "RETRY_PAUSE", 0)
    _use_tile_upstream(monkeypatch, refuse)

    r = client.get("/api/tiles/mapbox-satellite/14/8298/5639")
    assert r.status_code == 500
    assert r.text == (
        "Could not load necessary digital elevation model for orthorectification! "
        "Please try again later."
    )
    assert r.headers["content-type"].startswith("text/plain")
    # a 500 is the service's verdict on this render, not a hiccup to sit through
    assert len(asked) == 1
    assert client.get("/api/settings").json()["usage"] == {}


def test_tile_proxy_never_asks_again_for_a_refusal(client, monkeypatch):
    """A 4xx is a verdict about the request: asking again changes nothing and
    spends the allowance twice."""
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    asked = _flaky_upstream(monkeypatch, [400] * 5)

    assert client.get("/api/tiles/mapbox-satellite/14/8298/5639").status_code == 400
    assert len(asked) == 1


def test_tile_proxy_google_remints_session_on_403(client, monkeypatch):
    client.put("/api/settings/keys", json={"google": "AIza.x"})
    tokens = iter(["tok-stale", "tok-fresh"])
    monkeypatch.setattr(
        google_tiles, "resolve_template", lambda url, **kw: url.replace("{session}", next(tokens))
    )
    invalidated = []
    monkeypatch.setattr(google_tiles, "invalidate", invalidated.append)

    def get(url, **kwargs):
        status = 403 if "session=tok-stale" in url else 200
        return httpx.Response(
            status,
            content=b"TILE",
            headers={"content-type": "image/jpeg"},
            request=httpx.Request("GET", url),
        )

    _use_tile_upstream(monkeypatch, get)
    r = client.get("/api/tiles/google-satellite/15/16597/11278")
    assert r.status_code == 200
    assert r.content == b"TILE"
    assert invalidated == ["AIza.x"]
    body = client.get("/api/settings").json()
    assert body["usage"]["google"][body["month"]] == 1  # the retry isn't double-counted


def test_get_settings_exposes_prefs_and_free_tier(client):
    body = client.get("/api/settings").json()
    assert body["free_tier"] == config.FREE_TIER
    assert body["block_share"] == config.BLOCK_SHARE
    assert body["eco_max_zoom"] == config.ECO_MAX_ZOOM
    assert body["eco_zoom_fallback"] is True
    assert body["providers_enabled"] == {}
    assert body["usage_overrides"] == {}
    assert body["signature_handle"] == ""
    # startup update pop-up: on by default, nothing muted yet
    assert body["update_check_on_start"] is True
    assert body["update_dismissed_version"] == ""


def test_the_capture_ticks_are_kept_in_settings(client):
    fresh = client.get("/api/settings").json()
    assert (fresh["capture_scale_north"], fresh["capture_layers"]) == (False, False)
    saved = client.put("/api/settings/prefs", json={"capture_layers": True}).json()
    assert saved["capture_layers"] is True
    # one tick saved leaves the other as it was
    assert saved["capture_scale_north"] is False
    assert client.get("/api/settings").json()["capture_layers"] is True


def test_put_prefs_roundtrips_update_popup_prefs(client):
    saved = client.put(
        "/api/settings/prefs",
        json={"update_check_on_start": False, "update_dismissed_version": "v0.2.0"},
    ).json()
    assert saved["update_check_on_start"] is False
    assert saved["update_dismissed_version"] == "v0.2.0"
    # partial PUT leaves the other one untouched
    saved = client.put("/api/settings/prefs", json={"update_check_on_start": True}).json()
    assert saved["update_check_on_start"] is True
    assert saved["update_dismissed_version"] == "v0.2.0"


def test_the_tour_and_whats_new_are_kept_with_the_workspace(client):
    fresh = client.get("/api/settings").json()
    assert (fresh["tour"], fresh["whats_new_seen"]) == ("", "")
    saved = client.put("/api/settings/prefs", json={"tour": "3", "whats_new_seen": " 0.3.3 "}).json()
    assert (saved["tour"], saved["whats_new_seen"]) == ("3", "0.3.3")
    assert client.put("/api/settings/prefs", json={"tour": "done"}).json()["tour"] == "done"
    # a tour state is a page or done, nothing else
    for wrong in ("0", "12", "finished", "../x"):
        assert client.put("/api/settings/prefs", json={"tour": wrong}).status_code == 422, wrong
    assert client.get("/api/settings").json()["tour"] == "done"


def test_the_find_beta_notice_is_kept_once_read(client):
    assert client.get("/api/settings").json()["find_beta_seen"] is False
    assert client.put("/api/settings/prefs", json={"find_beta_seen": True}).json()["find_beta_seen"] is True
    # another preference saved leaves it read
    client.put("/api/settings/prefs", json={"units": "imperial"})
    assert client.get("/api/settings").json()["find_beta_seen"] is True
    # the settings backup carries it to another machine
    blob = client.get("/api/settings/export").json()
    assert blob["settings"]["find_beta_seen"] is True
    client.put("/api/settings/prefs", json={"find_beta_seen": False})
    client.post("/api/settings/import", json=blob)
    assert client.get("/api/settings").json()["find_beta_seen"] is True


SUPPORT_ASK = {
    "days": 4,
    "last_day": "2026-12-22",
    "asked": "0.3.5",
    "asked_day": "2026-12-22",
    "quiet_day": "2026-12-20",
    "quiet_until": "2027-12-22",
}


def test_the_tip_card_memory_is_kept_whole_and_travels_with_the_backup(client):
    fresh = client.get("/api/settings").json()["support_ask"]
    assert fresh == {key: (0 if key == "days" else "") for key in SUPPORT_ASK}
    put = client.put("/api/settings/prefs", json={"support_ask": SUPPORT_ASK})
    assert put.json()["support_ask"] == SUPPORT_ASK
    # another preference saved leaves it alone
    client.put("/api/settings/prefs", json={"units": "imperial"})
    assert client.get("/api/settings").json()["support_ask"] == SUPPORT_ASK
    # a tab sends only what it changed, and the rest stays as another one left it
    put = client.put("/api/settings/prefs", json={"support_ask": {"quiet_day": "2026-12-23"}})
    assert put.json()["support_ask"] == {**SUPPORT_ASK, "quiet_day": "2026-12-23"}
    client.put("/api/settings/prefs", json={"support_ask": SUPPORT_ASK})
    # a day that is not one, a negative count or a field nobody reads is refused, changing nothing
    for wrong in (
        {**SUPPORT_ASK, "last_day": "22/12/2026"},
        {**SUPPORT_ASK, "quiet_until": "../x"},
        {**SUPPORT_ASK, "days": -1},
        {**SUPPORT_ASK, "asked": "x" * 65},
        {**SUPPORT_ASK, "never": True},
    ):
        assert client.put("/api/settings/prefs", json={"support_ask": wrong}).status_code == 422, wrong
    assert client.get("/api/settings").json()["support_ask"] == SUPPORT_ASK
    # the settings backup carries it to another machine
    blob = client.get("/api/settings/export").json()
    assert blob["settings"]["support_ask"] == SUPPORT_ASK
    client.put("/api/settings/prefs", json={"support_ask": fresh})
    assert client.post("/api/settings/import", json=blob).status_code == 200
    assert client.get("/api/settings").json()["support_ask"] == SUPPORT_ASK


def test_a_tip_card_memory_that_cannot_be_read_starts_over(client):
    # settings.json mended by hand
    settings = config.load_settings()
    settings["support_ask"] = {"days": "many"}
    config.save_settings(settings)
    assert client.get("/api/settings").json()["support_ask"]["days"] == 0
    # a field a later version dropped is read past
    settings["support_ask"] = {**SUPPORT_ASK, "gone": True}
    config.save_settings(settings)
    assert client.get("/api/settings").json()["support_ask"] == SUPPORT_ASK
    # a backup holding a broken one still imports, the card starting over
    blob = client.get("/api/settings/export").json()
    blob["settings"]["support_ask"] = "broken"
    assert client.post("/api/settings/import", json=blob).status_code == 200
    assert client.get("/api/settings").json()["support_ask"]["days"] == 0


def test_the_play_buttons_on_video_panels_are_kept_and_travel_with_the_backup(client):
    assert client.get("/api/settings").json()["proof_scene_plays"] is True
    assert client.put("/api/settings/prefs", json={"proof_scene_plays": False}).json()["proof_scene_plays"] is False
    # another preference saved leaves them hidden
    client.put("/api/settings/prefs", json={"units": "imperial"})
    assert client.get("/api/settings").json()["proof_scene_plays"] is False
    assert client.put("/api/settings/prefs", json={"proof_scene_plays": "maybe"}).status_code == 422
    # the analyst's own way of working: the backup carries it to another machine
    blob = client.get("/api/settings/export").json()
    assert blob["settings"]["proof_scene_plays"] is False
    client.put("/api/settings/prefs", json={"proof_scene_plays": True})
    client.post("/api/settings/import", json=blob)
    assert client.get("/api/settings").json()["proof_scene_plays"] is False


def test_posts_alt_text_box_is_off_kept_once_ticked_and_travels_with_the_backup(client):
    assert client.get("/api/settings").json()["post_alt_text"] is False
    assert client.put("/api/settings/prefs", json={"post_alt_text": True}).json()["post_alt_text"] is True
    client.put("/api/settings/prefs", json={"units": "imperial"})
    assert client.get("/api/settings").json()["post_alt_text"] is True
    assert client.put("/api/settings/prefs", json={"post_alt_text": "maybe"}).status_code == 422
    blob = client.get("/api/settings/export").json()
    assert blob["settings"]["post_alt_text"] is True
    client.put("/api/settings/prefs", json={"post_alt_text": False})
    client.post("/api/settings/import", json=blob)
    assert client.get("/api/settings").json()["post_alt_text"] is True


def test_the_3d_quality_is_this_computers_and_stays_behind_in_the_backup(client):
    assert client.get("/api/settings").json()["quality_3d"] == "full"
    assert client.put("/api/settings/prefs", json={"quality_3d": "light"}).json()["quality_3d"] == "light"
    client.put("/api/settings/prefs", json={"units": "imperial"})
    assert client.get("/api/settings").json()["quality_3d"] == "light"
    for wrong in ("ultra", "", "Light"):
        assert client.put("/api/settings/prefs", json={"quality_3d": wrong}).status_code == 422, wrong
    # another machine has its own graphics card: the backup leaves the level here, and an import keeps this one's
    blob = client.get("/api/settings/export").json()
    assert "quality_3d" not in blob["settings"]
    client.put("/api/settings/prefs", json={"quality_3d": "balanced"})
    client.post("/api/settings/import", json={**blob, "settings": {**blob["settings"], "quality_3d": "light"}})
    assert client.get("/api/settings").json()["quality_3d"] == "balanced"


def test_put_prefs_roundtrips_signature_handle(client):
    saved = client.put("/api/settings/prefs", json={"signature_handle": "  @example  "}).json()
    assert saved["signature_handle"] == "@example"
    assert client.get("/api/settings").json()["signature_handle"] == "@example"


def test_put_prefs_roundtrips_and_filters_unknown_providers(client):
    saved = client.put(
        "/api/settings/prefs",
        json={
            "providers_enabled": {"mapbox": False, "bogus": False},
            "usage_overrides": {"google": True},
            "eco_zoom_fallback": False,
        },
    ).json()
    assert saved["providers_enabled"] == {"mapbox": False}  # unknown ids dropped
    assert saved["usage_overrides"] == {"google": True}
    assert saved["eco_zoom_fallback"] is False
    # partial PUT leaves other prefs untouched
    saved = client.put("/api/settings/prefs", json={"eco_zoom_fallback": True}).json()
    assert saved["providers_enabled"] == {"mapbox": False}
    assert saved["eco_zoom_fallback"] is True


def test_disabled_provider_hidden_but_key_kept(client):
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    client.put("/api/settings/prefs", json={"providers_enabled": {"mapbox": False}})
    ids = {p["id"] for p in client.get("/api/satellite/providers").json()}
    assert "mapbox-satellite" not in ids
    assert client.get("/api/settings").json()["api_keys"] == {"mapbox": "pk.abc"}
    client.put("/api/settings/prefs", json={"providers_enabled": {"mapbox": True}})
    ids = {p["id"] for p in client.get("/api/satellite/providers").json()}
    assert "mapbox-satellite" in ids


def test_tile_proxy_blocks_at_soft_limit_and_override_lifts(client, monkeypatch):
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    _use_tile_upstream(monkeypatch, _upstream())
    config.record_usage("mapbox", int(config.FREE_TIER["mapbox"] * config.BLOCK_SHARE))

    r = client.get("/api/tiles/mapbox-satellite/14/8298/5639")
    assert r.status_code == 429
    assert "Settings" in r.json()["detail"]

    client.put("/api/settings/prefs", json={"usage_overrides": {"mapbox": True}})
    assert client.get("/api/tiles/mapbox-satellite/14/8298/5639").status_code == 200


def test_tile_proxy_disk_cache_serves_repeats_without_rebilling(client, monkeypatch):
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})
    upstream = _upstream()
    _use_tile_upstream(monkeypatch, upstream)

    assert client.get("/api/tiles/mapbox-satellite/14/8298/5639").status_code == 200
    r = client.get("/api/tiles/mapbox-satellite/14/8298/5639")
    assert r.status_code == 200
    assert r.content == b"JPEGDATA"
    assert len(upstream.urls) == 1  # second hit came from the disk cache
    assert (config.tile_cache_dir() / "mapbox-satellite").is_dir()
    body = client.get("/api/settings").json()
    assert body["usage"]["mapbox"][body["month"]] == 1  # cache hits aren't billed


def test_tile_proxy_never_caches_google(client, monkeypatch):
    client.put("/api/settings/keys", json={"google": "AIza.x"})
    monkeypatch.setattr(
        google_tiles, "resolve_template", lambda url, **kw: url.replace("{session}", "tok")
    )
    upstream = _upstream()
    _use_tile_upstream(monkeypatch, upstream)

    client.get("/api/tiles/google-satellite/15/16597/11278")
    client.get("/api/tiles/google-satellite/15/16597/11278")
    assert len(upstream.urls) == 2  # terms forbid a disk cache — always upstream
    assert not (config.tile_cache_dir() / "google-satellite").exists()
    body = client.get("/api/settings").json()
    assert body["usage"]["google"][body["month"]] == 2


def _png_tile(size=256, colour=(30, 90, 200)):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (size, size), colour).save(buf, format="PNG")
    return buf.getvalue()


def test_tile_proxy_overzoom_fills_coverage_gaps(client, monkeypatch):
    parent_png = _png_tile()

    def get(url, **kwargs):
        get.urls.append(url)
        # imagery ends at z18: deeper levels 404, the parent level serves
        if "/tile/19/" in url:
            return httpx.Response(404, content=b"", request=httpx.Request("GET", url))
        return httpx.Response(
            200,
            content=parent_png,
            headers={"content-type": "image/png"},
            request=httpx.Request("GET", url),
        )

    get.urls = []
    _use_tile_upstream(monkeypatch, get)

    r = client.get("/api/tiles/esri-world-imagery/19/155000/400000")
    assert r.status_code == 200
    assert r.headers["x-azimut-overzoom"] == "1"
    assert r.headers["content-type"] == "image/png"
    # served tile is a full-size upscale of the parent quadrant
    import io

    from PIL import Image

    img = Image.open(io.BytesIO(r.content))
    assert img.size == (256, 256)


def test_tile_proxy_placeholder_tile_triggers_overzoom(client, monkeypatch):
    import hashlib

    from azimut.engine import tiles

    placeholder = b"esri-map-data-not-yet-available"
    monkeypatch.setattr(
        tiles, "PLACEHOLDER_TILE_SHA256", frozenset({hashlib.sha256(placeholder).hexdigest()})
    )
    parent_png = _png_tile(colour=(120, 40, 40))

    def get(url, **kwargs):
        body, ctype = (
            (placeholder, "image/jpeg") if "/tile/19/" in url else (parent_png, "image/png")
        )
        return httpx.Response(
            200,
            content=body,
            headers={"content-type": ctype},
            request=httpx.Request("GET", url),
        )

    _use_tile_upstream(monkeypatch, get)
    r = client.get("/api/tiles/esri-world-imagery/19/155000/400000")
    assert r.status_code == 200
    assert r.headers["x-azimut-overzoom"] == "1"


def test_test_key_without_saved_key_is_404(client):
    assert client.post("/api/settings/keys/mapbox/test").status_code == 404
    assert client.post("/api/settings/keys/unknown/test").status_code == 404


def test_test_key_mapbox_ok_and_failure(client, monkeypatch):
    client.put("/api/settings/keys", json={"mapbox": "pk.abc"})

    def ok(url, **kwargs):
        assert "access_token=pk.abc" in url
        return httpx.Response(200, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", ok)
    assert client.post("/api/settings/keys/mapbox/test").json()["ok"] is True

    def unauthorized(url, **kwargs):
        return httpx.Response(401, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", unauthorized)
    result = client.post("/api/settings/keys/mapbox/test").json()
    assert result["ok"] is False
    assert result["detail"] == "the service refused the key or the account (401)"
    # httpx puts the URL, token included, in its message: none of it may reach
    # the page, settings.json or the backup that carries provider_status.
    assert "pk.abc" not in json.dumps(client.get("/api/settings").json()["provider_status"])


def test_test_key_google_mints_a_session(client, monkeypatch):
    client.put("/api/settings/keys", json={"google": "AIza.x"})
    minted = []

    def fake_token(key, **kwargs):
        minted.append(key)
        return "tok"

    monkeypatch.setattr(google_tiles, "session_token", fake_token)
    assert client.post("/api/settings/keys/google/test").json()["ok"] is True
    assert minted == ["AIza.x"]


def test_test_key_sentinelhub_reports_the_services_own_words(client, monkeypatch):
    """A bad instance id (or an instance without a TRUE_COLOR layer) comes back
    as a 400 ExceptionReport — the analyst gets Sentinel Hub's sentence, not
    "400 Bad Request"."""
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})

    def ok(url, **kwargs):
        assert "/ogc/wmts/inst-uuid?" in url
        assert "TILEMATRIX=14" in url  # the zoom_offset applies here too
        return httpx.Response(200, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", ok)
    assert client.post("/api/settings/keys/sentinelhub/test").json()["ok"] is True

    body = (
        "<?xml version='1.0'?><ows:ExceptionReport "
        'xmlns:ows="http://www.opengis.net/ows/1.1"><ows:Exception>'
        "<ows:ExceptionText>Invalid instance id: inst-uuid</ows:ExceptionText>"
        "</ows:Exception></ows:ExceptionReport>"
    )

    def bad(url, **kwargs):
        return httpx.Response(400, content=body.encode(), request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", bad)
    result = client.post("/api/settings/keys/sentinelhub/test").json()
    assert result["ok"] is False
    assert result["detail"] == "Invalid instance id: <key>"

    def forbidden(url, **kwargs):
        return httpx.Response(403, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", forbidden)
    result = client.post("/api/settings/keys/sentinelhub/test").json()
    assert result == {"ok": False, "detail": "the service refused the key or the account (403)"}


def test_sentinel2_tile_proxy_offsets_the_matrix_and_counts_tiles(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    upstream = _upstream()
    _use_tile_upstream(monkeypatch, upstream)

    # the frontend asks in grid levels; WMTS wants that level named one higher
    assert client.get("/api/tiles/sentinel2/13/4151/2818").status_code == 200
    assert "TILEMATRIX=14" in upstream.urls[0]
    assert "TILECOL=4151" in upstream.urls[0] and "TILEROW=2818" in upstream.urls[0]
    body = client.get("/api/settings").json()
    assert body["usage"]["sentinelhub"][body["month"]] == 1  # 1 tile == 1 PU


def test_sentinel2_proxy_never_asks_upstream_past_the_native_ceiling(client, monkeypatch):
    """A grid level deeper than z14 exists only as Sentinel Hub's own upsampling
    of pixels we already have — and every tile of it is billed. Serve the native
    tile magnified instead."""
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    upstream = _upstream(content=_png_bytes(), headers={"content-type": "image/png"})
    _use_tile_upstream(monkeypatch, upstream)

    # grid 17 == view z18 for a 512px provider; native is grid 13 (TILEMATRIX 14)
    r = client.get("/api/tiles/sentinel2/17/66424/45097")
    assert r.status_code == 200
    assert r.headers["x-azimut-overzoom"] == "4"  # magnified, not fetched
    assert len(upstream.urls) == 1
    assert "TILEMATRIX=14" in upstream.urls[0]  # the native level, nothing deeper
    body = client.get("/api/settings").json()
    assert body["usage"]["sentinelhub"][body["month"]] == 1  # one tile, not sixteen


def test_sentinel2_proxy_never_asks_upstream_shallower_than_it_renders(client, monkeypatch):
    """Sentinel Hub refuses a pixel over 1500 m (400), which the 3D view's
    coarse ground asked for. Below its floor the proxy says "no imagery" itself."""
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    upstream = _upstream(content=_png_bytes(), headers={"content-type": "image/png"})
    _use_tile_upstream(monkeypatch, upstream)

    listed = {p["id"]: p for p in client.get("/api/satellite/providers").json()}
    assert listed["sentinel2"]["min_zoom"] == 7 and listed["esri-world-imagery"]["min_zoom"] == 0
    # grid 5 == view z6 for a 512px provider: too coarse, never asked
    assert client.get("/api/tiles/sentinel2/5/16/11").status_code == 404
    assert upstream.urls == []
    # grid 6 == view z7: the shallowest it renders
    assert client.get("/api/tiles/sentinel2/6/33/22").status_code == 200
    assert "TILEMATRIX=7" in upstream.urls[0]


def test_sentinel2_proxy_waits_out_the_rate_limit(client, monkeypatch):
    """Sentinel Hub allows 300 requests a minute, which a tilted 3D view's burst
    can pass. Its 429 is waited out as it asks, not said as a spent allowance."""
    from azimut.engine import tiles

    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    answers = [httpx.Response(429, headers={"retry-after": "9"}), httpx.Response(200, content=b"JPEGDATA")]
    asked: list[str] = []

    def get(url):
        asked.append(url)
        return answers.pop(0)

    paused: list[float] = []
    monkeypatch.setattr(tiles.time, "sleep", paused.append)
    _use_tile_upstream(monkeypatch, get)
    assert client.get("/api/tiles/sentinel2/13/4151/2818").status_code == 200
    assert len(asked) == 2
    assert paused == [tiles.THROTTLE_PAUSE_MAX]  # never the nine seconds it asked


def test_sentinel_layers_does_not_touch_the_network_without_check(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})

    def explode(*a, **k):
        raise AssertionError("opening the layer list must never phone out")

    monkeypatch.setattr(httpx, "get", explode)
    body = client.get("/api/satellite/sentinel/layers").json()
    assert body["source"] == "catalogue"
    ids = [entry["id"] for entry in body["layers"]]
    assert "TRUE_COLOR" in ids and "FALSE_COLOR" in ids and "SWIR" in ids
    assert all(entry["label"] for entry in body["layers"])


def test_sentinel_layers_check_asks_the_instance(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    xml = (
        '<?xml version="1.0"?><Capabilities xmlns="http://www.opengis.net/wmts/1.0" '
        'xmlns:ows="http://www.opengis.net/ows/1.1"><Contents>'
        "<Layer><ows:Identifier>TRUE_COLOR</ows:Identifier></Layer>"
        "<Layer><ows:Identifier>VESSELS</ows:Identifier><ows:Title>Vessels</ows:Title></Layer>"
        "</Contents></Capabilities>"
    )

    def get(url, **kwargs):
        return httpx.Response(200, content=xml.encode(), request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    body = client.get("/api/satellite/sentinel/layers?check=true").json()
    assert body["source"] == "instance"
    assert [entry["id"] for entry in body["layers"]] == ["TRUE_COLOR", "VESSELS"]


def test_sentinel_layers_check_falls_back_to_the_catalogue_and_says_why(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})

    def boom(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", boom)
    body = client.get("/api/satellite/sentinel/layers?check=true").json()
    # a failed discovery leaves a usable list rather than an empty dropdown
    assert body["source"] == "catalogue"
    # the reason is said, and never the address the instance id travels in
    assert body["detail"] == "could not read the instance's layers: the provider could not be reached (ConnectError)"


def test_sentinel_dates_lists_passes_and_counts_the_request(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    payload = '{"features": [{"properties": {"date": "2026-05-11", "cloudCoverPercentage": 4}}]}'

    def get(url, **kwargs):
        assert "/ogc/wfs/inst-uuid" in url
        return httpx.Response(200, content=payload.encode(), request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    body = client.get(
        "/api/satellite/sentinel/dates?lat=48.8584&lon=2.2945&start=2026-05-01&end=2026-05-31"
    ).json()
    assert body["dates"] == [{"date": "2026-05-11", "cloud": 4.0, "granules": 1}]
    # a WFS query is ~0.01 PU but one whole request against the request quota —
    # the meter counts what the account is charged for, tile or not
    settings = client.get("/api/settings").json()
    assert settings["usage"]["sentinelhub"][settings["month"]] == 1


def _area(west=2.0, south=48.0, east=2.5, north=48.5):
    return {"id": "harbour", "name": "Harbour", "kind": "rect",
            "points": [[west, south], [east, north]]}


def test_sentinel_acquisitions_reports_cover_over_the_areas_and_counts_the_request(
    client, monkeypatch
):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    payload = (
        '{"features": [{"properties": {"date": "2026-05-11", "cloudCoverPercentage": 4},'
        ' "geometry": {"type": "Polygon", "coordinates": [[[1.5, 47.5], [2.2, 47.5],'
        ' [2.2, 49.5], [1.5, 49.5], [1.5, 47.5]]]}}]}'
    )

    def get(url, **kwargs):
        assert "/ogc/wfs/inst-uuid" in url
        return httpx.Response(200, content=payload.encode(), request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    body = client.post("/api/satellite/sentinel/acquisitions", json={
        "zones": [_area()], "start": "2026-05-01", "end": "2026-05-31",
    }).json()
    entry = body["dates"][0]
    assert entry["date"] == "2026-05-11"
    # the granule stops at longitude 2.2, so it reaches part of a 2.0…2.5 area
    assert 0 < entry["coverage"] < 1
    assert body["truncated"] is False
    settings = client.get("/api/settings").json()
    assert settings["usage"]["sentinelhub"][settings["month"]] == 1


@pytest.mark.parametrize("patch", [
    {"zones": []},
    {"start": "not-a-date"},
    {"end": "2026-13-01"},
    {"zones": [{**_area(), "shade": "#fff"}]},  # extra="forbid" on the zone model
])
def test_sentinel_acquisitions_refuses_a_malformed_request(client, patch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    body = {"zones": [_area()], "start": "2026-05-01", "end": "2026-05-31", **patch}
    assert client.post("/api/satellite/sentinel/acquisitions", json=body).status_code == 422


def test_sentinel_acquisitions_without_a_key_is_a_404(client):
    body = {"zones": [_area()], "start": "2026-05-01", "end": "2026-05-31"}
    assert client.post("/api/satellite/sentinel/acquisitions", json=body).status_code == 404


def test_sentinel_dates_without_a_key_is_a_404(client):
    assert (
        client.get(
            "/api/satellite/sentinel/dates?lat=1&lon=1&start=2026-05-01&end=2026-05-31"
        ).status_code
        == 404
    )


def test_sentinel_coverage_checks_the_layer_and_counts_the_request(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    calls = []

    def check(instance, lat, lon, layer, day, maxcc):
        calls.append((instance, lat, lon, layer, day, maxcc))
        return {
            "available": False,
            "coverage": 0.0,
            "date": day,
            "layer": layer,
            "maxcc": maxcc,
        }

    monkeypatch.setattr(sentinel, "coverage", check)
    body = client.get(
        "/api/satellite/sentinel/coverage"
        "?lat=48.8584&lon=2.2945&layer=SWIR&date=2026-05-11&maxcc=20"
    ).json()

    assert body["available"] is False
    # the probe answers for the ceiling the tiles will carry, not for 100%
    assert calls == [("inst-uuid", 48.8584, 2.2945, "SWIR", "2026-05-11", 20)]
    settings = client.get("/api/settings").json()
    assert settings["usage"]["sentinelhub"][settings["month"]] == 1


def test_sentinel_coverage_defaults_to_no_cloud_filter(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    calls = []

    def check(instance, lat, lon, layer, day, maxcc):
        calls.append(maxcc)
        return {"available": True, "coverage": 1.0, "date": day, "layer": layer, "maxcc": maxcc}

    monkeypatch.setattr(sentinel, "coverage", check)
    client.get("/api/satellite/sentinel/coverage?lat=48&lon=2&layer=SWIR&date=2026-05-11")
    assert calls == [100]


def test_sentinel_coverage_refuses_a_ceiling_outside_the_scale(client):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    # refused before anything is sent: no request, no charge
    response = client.get(
        "/api/satellite/sentinel/coverage?lat=48&lon=2&layer=SWIR&date=2026-05-11&maxcc=150"
    )
    assert response.status_code == 422
    assert client.get("/api/settings").json()["usage"] == {}


def test_sentinel_coverage_rejects_bad_input_without_counting(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})

    def reject(*args):
        raise ValueError("malformed Sentinel-2 layer")

    monkeypatch.setattr(sentinel, "coverage", reject)
    response = client.get(
        "/api/satellite/sentinel/coverage?lat=48.8584&lon=2.2945&layer=bad&date=2026-05-11"
    )
    assert response.status_code == 422
    assert client.get("/api/settings").json()["usage"] == {}


def test_sentinel_coverage_failure_is_upstream_error(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})

    def fail(*args):
        raise sentinel.CoverageError("no readable image")

    monkeypatch.setattr(sentinel, "coverage", fail)
    response = client.get(
        "/api/satellite/sentinel/coverage?lat=48.8584&lon=2.2945&layer=SWIR&date=2026-05-11"
    )
    assert response.status_code == 502
    assert client.get("/api/settings").json()["usage"] == {}


def test_free_tier_defaults_to_the_provisioned_sentinel_allowance(client):
    body = client.get("/api/settings").json()
    # Copernicus documents 10k but provisions 30k to a General account
    # (observed 2026-07) — the counter measures against what they actually give
    assert body["free_tier"]["sentinelhub"] == 30_000
    assert body["free_tier_default"]["sentinelhub"] == 30_000


def test_free_tier_override_moves_the_soft_block(client, monkeypatch):
    client.put("/api/settings/keys", json={"sentinelhub": "inst-uuid"})
    r = client.put("/api/settings/prefs", json={"free_tiers": {"sentinelhub": 1000, "bogus": 5}})
    assert r.json()["free_tiers"] == {"sentinelhub": 1000}  # unknown meters ignored
    assert client.get("/api/settings").json()["free_tier"]["sentinelhub"] == 1000

    # the block now measures against the user's figure, not the shipped default
    config.record_usage("sentinelhub", 900)  # 90% of 1000
    _use_tile_upstream(monkeypatch, _upstream())
    assert client.get("/api/tiles/sentinel2/13/4151/2818").status_code == 429

    # ...and clearing it restores the default, which 900 is nowhere near
    client.put("/api/settings/prefs", json={"free_tiers": {"sentinelhub": None}})
    assert client.get("/api/settings").json()["free_tier"]["sentinelhub"] == 30_000
    assert client.get("/api/tiles/sentinel2/13/4151/2818").status_code == 200


def test_key_test_records_status_and_benches_the_basemap(client, monkeypatch):
    """A failing key test benches the basemap; saving a different key clears
    the verdict and the basemap comes back."""
    client.put("/api/settings/keys", json={"mapbox": "pk.bad"})

    def unauthorized(url, **kwargs):
        return httpx.Response(401, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", unauthorized)
    assert client.post("/api/settings/keys/mapbox/test").json()["ok"] is False

    status = client.get("/api/settings").json()["provider_status"]
    assert status["mapbox"]["ok"] is False
    ids = {p["id"] for p in client.get("/api/satellite/providers").json()}
    assert "mapbox-satellite" not in ids

    # a new key wipes the old key's verdict — the basemap is offered again
    client.put("/api/settings/keys", json={"mapbox": "pk.fresh"})
    assert "mapbox" not in client.get("/api/settings").json()["provider_status"]
    ids = {p["id"] for p in client.get("/api/satellite/providers").json()}
    assert "mapbox-satellite" in ids


def test_google_key_test_speaks_googles_own_words(client, monkeypatch):
    """The EEA policy block arrives as a 403 with a full explanation in the
    body — the test verdict must carry that sentence, not '403 Forbidden'."""
    client.put("/api/settings/keys", json={"google": "AIza.eea"})
    eea = (
        '{"error": {"code": 403, "status": "PERMISSION_DENIED", "message": '
        '"Your request cannot be served because satellite tiles and 3D tiles '
        'are not available for your account and region."}}'
    )

    def blocked(url, **kwargs):
        return httpx.Response(
            403,
            content=eea.encode(),
            headers={"content-type": "application/json"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(google_tiles.httpx, "post", blocked)
    result = client.post("/api/settings/keys/google/test").json()
    assert result["ok"] is False
    assert "not available for your account and region" in result["detail"]
    # and the dead basemap is no longer offered
    ids = {p["id"] for p in client.get("/api/satellite/providers").json()}
    assert "google-satellite" not in ids


def test_google_js_key_is_tested_in_the_browser(client):
    """No server-side probe exists for a Maps JS key — the backend says so,
    and the browser reports its gm_authFailure verdict through /status."""
    client.put("/api/settings/keys", json={"google_js": "AIza.js"})
    assert client.post("/api/settings/keys/google_js/test").json()["ok"] is None

    r = client.post(
        "/api/settings/keys/google_js/status",
        json={"ok": False, "detail": "gm_authFailure: InvalidKeyMapError"},
    )
    assert r.status_code == 200
    ids = {p["id"] for p in client.get("/api/satellite/providers").json()}
    assert "google-js" not in ids  # benched by the browser's verdict

    assert (
        client.post("/api/settings/keys/nope/status", json={"ok": True, "detail": ""}).status_code
        == 404
    )


def test_per_provider_eco_thresholds(client):
    """Each tile API gets its own eco threshold; the widget is not tunable
    (an eco swap re-bills a map load) and unknown names are ignored."""
    client.put(
        "/api/settings/keys", json={"mapbox": "pk.x", "sentinelhub": "inst", "google_js": "AIza.js"}
    )
    r = client.put(
        "/api/settings/prefs",
        json={"eco_max_zooms": {"mapbox": 12, "sentinelhub": 0, "google_js": 9, "bogus": 3}},
    ).json()
    assert r["eco_max_zooms"] == {"mapbox": 12, "sentinelhub": 0}

    by_id = {p["id"]: p for p in client.get("/api/satellite/providers").json()}
    assert by_id["mapbox-satellite"]["eco_max_zoom"] == 12  # user override
    assert by_id["sentinel2"]["eco_max_zoom"] == 0  # user turned eco off for it
    assert by_id["google-js"]["eco_max_zoom"] == 0  # pinned, not settable

    # None removes the override: sentinel2 falls back to its own default (7)
    r = client.put("/api/settings/prefs", json={"eco_max_zooms": {"sentinelhub": None}}).json()
    assert r["eco_max_zooms"] == {"mapbox": 12}
    by_id = {p["id"]: p for p in client.get("/api/satellite/providers").json()}
    assert by_id["sentinel2"]["eco_max_zoom"] == 7


def test_providers_expose_tile_size(client):
    client.put("/api/settings/keys", json={"mapbox": "pk.abc", "google": "AIza.x"})
    providers = {p["id"]: p for p in client.get("/api/satellite/providers").json()}
    assert providers["esri-world-imagery"]["tile_size"] == 256
    assert providers["esri-world-imagery"]["oversample"] == 1
    assert providers["mapbox-satellite"]["tile_size"] == 512  # 4× cheaper, same m/px
    assert providers["mapbox-satellite"]["oversample"] == 1  # its @2x is upsampled — no gain
    assert providers["google-satellite"]["tile_size"] == 1024  # hi-DPI 4x session
    # the live map shows Google one zoom deeper (mid-zoom mosaics are soft)
    assert providers["google-satellite"]["oversample"] == 2


def test_put_prefs_eco_max_zoom_clamped(client):
    saved = client.put("/api/settings/prefs", json={"eco_max_zoom": 15}).json()
    assert saved["eco_max_zoom"] == 15
    assert client.get("/api/settings").json()["eco_max_zoom"] == 15
    assert client.put("/api/settings/prefs", json={"eco_max_zoom": 99}).json()["eco_max_zoom"] == 21
    assert client.put("/api/settings/prefs", json={"eco_max_zoom": -3}).json()["eco_max_zoom"] == 1


def test_display_prefs_default_and_round_trip(client):
    body = client.get("/api/settings").json()
    assert body["coord_format"] == "dd"
    assert body["units"] == "metric"
    assert body["post_target"] == "x"

    saved = client.put(
        "/api/settings/prefs",
        json={"coord_format": "mgrs", "units": "imperial", "post_target": "bluesky"},
    )
    assert saved.json()["coord_format"] == "mgrs"
    assert saved.json()["units"] == "imperial"
    assert saved.json()["post_target"] == "bluesky"
    reloaded = client.get("/api/settings").json()
    assert reloaded["coord_format"] == "mgrs"
    assert reloaded["units"] == "imperial"
    assert reloaded["post_target"] == "bluesky"


def test_default_mention_holds_several_full_handles(client):
    mention = "@geoconfirmed.org @uacontrolmap.bsky.social @ukrainedailyupdate.bsky.social"
    saved = client.put("/api/settings/prefs", json={"post_mention": mention})
    assert saved.json()["post_mention"] == mention


def test_the_bluesky_mention_is_not_chosen_until_the_analyst_says_one(client):
    """Not chosen is null, and the app decides it from the X mention; nothing is
    written for it until the field is edited, and an empty one is a choice of none."""
    assert client.get("/api/settings").json()["post_mention_bluesky"] is None
    client.put("/api/settings/prefs", json={"post_mention": "@desk"})
    assert config.load_settings()["post_mention_bluesky"] is None

    saved = client.put("/api/settings/prefs", json={"post_mention_bluesky": "  @desk.bsky.social  "})
    assert saved.json()["post_mention_bluesky"] == "@desk.bsky.social"
    # a PUT about something else, or saying null, leaves it as it was
    client.put("/api/settings/prefs", json={"units": "imperial", "post_mention_bluesky": None})
    assert client.get("/api/settings").json()["post_mention_bluesky"] == "@desk.bsky.social"
    # emptied, it is no mention, which is not the same as not chosen
    assert client.put("/api/settings/prefs", json={"post_mention_bluesky": ""}).json()["post_mention_bluesky"] == ""
    assert config.load_settings()["post_mention_bluesky"] == ""


def test_a_bluesky_mention_that_is_no_text_reads_as_not_chosen(client):
    config.update_settings(lambda settings: settings.update(post_mention_bluesky=["@hand.edited"]))
    assert client.get("/api/settings").json()["post_mention_bluesky"] is None


def test_post_template_default_is_none_and_round_trips(client):
    assert client.get("/api/settings").json()["post_template"] == ""

    saved = client.put("/api/settings/prefs", json={"post_template": "tpl_1-A"})
    assert saved.json()["post_template"] == "tpl_1-A"
    assert client.get("/api/settings").json()["post_template"] == "tpl_1-A"
    # a PUT about something else leaves it as it was
    client.put("/api/settings/prefs", json={"units": "imperial"})
    assert client.get("/api/settings").json()["post_template"] == "tpl_1-A"
    # the empty string is how the analyst goes back to the classic layout
    assert client.put("/api/settings/prefs", json={"post_template": ""}).json()["post_template"] == ""


def test_post_template_rejects_anything_that_is_not_an_id(client):
    client.put("/api/settings/prefs", json={"post_template": "keep"})
    for bad in ("../x", "has space", "a" * 65, "tpl/1", "é"):
        res = client.put("/api/settings/prefs", json={"post_template": bad})
        assert res.status_code == 422, bad
    assert client.get("/api/settings").json()["post_template"] == "keep"


@pytest.mark.parametrize("key", ["post_template", "proof_template"])
def test_each_default_template_is_its_own_setting(client, key):
    other = "proof_template" if key == "post_template" else "post_template"
    assert client.get("/api/settings").json()[key] == ""
    saved = client.put("/api/settings/prefs", json={key: "tpl_house"})
    assert saved.json()[key] == "tpl_house"
    assert saved.json()[other] == ""
    for bad in ("../x", "has space", "a" * 65):
        assert client.put("/api/settings/prefs", json={key: bad}).status_code == 422
    assert client.get("/api/settings").json()[key] == "tpl_house"
    assert client.put("/api/settings/prefs", json={key: ""}).json()[key] == ""


def test_each_kind_of_post_keeps_a_default_template_of_its_own(client):
    """Geolocation's stays `post_template`; the other kinds share one map of their own,
    sent whole by Settings, so a kind left out is a kind with no default."""
    body = client.get("/api/settings").json()
    assert body["post_kind_templates"] == {}

    saved = client.put("/api/settings/prefs", json={"post_kind_templates": {"free": "tpl_free", "plate": ""}})
    assert saved.status_code == 200, saved.text
    assert saved.json()["post_kind_templates"] == {"free": "tpl_free"}
    assert saved.json()["post_template"] == ""
    client.put("/api/settings/prefs", json={"post_template": "tpl_geo"})
    assert client.get("/api/settings").json()["post_kind_templates"] == {"free": "tpl_free"}

    # Compare posts keep theirs beside the others
    both = client.put("/api/settings/prefs", json={"post_kind_templates": {"free": "tpl_free", "compare": "tpl_cmp"}})
    assert both.json()["post_kind_templates"] == {"free": "tpl_free", "compare": "tpl_cmp"}

    for bad in ({"geolocation": "tpl"}, {"telegram": "tpl"}, {"free": "../x"}, ["free"]):
        assert client.put("/api/settings/prefs", json={"post_kind_templates": bad}).status_code == 422, bad
    assert client.put("/api/settings/prefs", json={"post_kind_templates": {}}).json()["post_kind_templates"] == {}


def test_extension_hand_off_switches_default_on_and_round_trip(client):
    """Both are on out of the box, because with no extension installed neither
    changes anything: Publish opens the intent page and a Reverse Search button
    copies or saves the image, exactly as they did before either existed."""
    body = client.get("/api/settings").json()
    assert body["post_prefill"] is True
    assert body["reverse_prefill"] is True

    saved = client.put("/api/settings/prefs", json={"reverse_prefill": False}).json()
    assert saved["reverse_prefill"] is False
    assert saved["post_prefill"] is True  # one switch per question, never one for both
    assert client.get("/api/settings").json()["reverse_prefill"] is False


def test_support_heart_beats_by_default_and_the_switch_round_trips(client):
    """On out of the box so the tip stays findable; off for anyone the motion distracts."""
    assert client.get("/api/settings").json()["support_heartbeat"] is True

    saved = client.put("/api/settings/prefs", json={"support_heartbeat": False}).json()
    assert saved["support_heartbeat"] is False
    assert client.get("/api/settings").json()["support_heartbeat"] is False

    back = client.put("/api/settings/prefs", json={"support_heartbeat": True}).json()
    assert back["support_heartbeat"] is True


def test_scouts_bubble_shows_by_default_and_is_hidden_for_good(client):
    assert client.get("/api/settings").json()["scout_bubble"] is True
    saved = client.put("/api/settings/prefs", json={"scout_bubble": False}).json()
    assert saved["scout_bubble"] is False
    assert client.get("/api/settings").json()["scout_bubble"] is False


def test_map_tabs_share_one_camera_by_default_and_the_switch_round_trips(client):
    assert client.get("/api/settings").json()["map_sync"] is True

    saved = client.put("/api/settings/prefs", json={"map_sync": False}).json()
    assert saved["map_sync"] is False
    assert client.get("/api/settings").json()["map_sync"] is False
    # a PUT about something else leaves it as it was
    client.put("/api/settings/prefs", json={"units": "imperial"})
    assert client.get("/api/settings").json()["map_sync"] is False


def test_display_prefs_reject_unknown_values(client):
    assert client.put("/api/settings/prefs", json={"coord_format": "utm"}).status_code == 422
    assert client.put("/api/settings/prefs", json={"units": "furlongs"}).status_code == 422
    assert client.put("/api/settings/prefs", json={"post_target": "threads"}).status_code == 422
    # a rejected value leaves the stored preference alone
    assert client.get("/api/settings").json()["coord_format"] == "dd"


def test_partial_prefs_put_leaves_other_fields_untouched(client):
    client.put("/api/settings/prefs", json={"coord_format": "dms", "units": "imperial"})
    saved = client.put("/api/settings/prefs", json={"eco_max_zoom": 12}).json()
    assert saved["coord_format"] == "dms"  # untouched by an unrelated PUT
    assert saved["units"] == "imperial"


def test_home_view_default_and_round_trip(client):
    assert client.get("/api/settings").json()["home_view"] == config.DEFAULT_SETTINGS["home_view"]

    view = {"lat": -33.8568, "lon": 151.2153, "zoom": 18}
    assert client.put("/api/settings/prefs", json={"home_view": view}).json()["home_view"] == view
    assert client.get("/api/settings").json()["home_view"] == view


def test_home_view_rejects_points_off_the_globe(client):
    bad = [
        {"lat": 91, "lon": 0, "zoom": 16},
        {"lat": 0, "lon": -181, "zoom": 16},
        {"lat": 0, "lon": 0, "zoom": 0},
        {"lat": 0, "lon": 0, "zoom": 30},
    ]
    for view in bad:
        assert client.put("/api/settings/prefs", json={"home_view": view}).status_code == 422
    assert client.get("/api/settings").json()["home_view"] == config.DEFAULT_SETTINGS["home_view"]


def test_about_facts_are_served(client):
    body = client.get("/api/settings").json()
    assert body["version"]
    assert body["workspace_root"] == str(config.workspace_root())


# ---- signature: the analyst's logo, app-wide and never inside a case ---------

# the smallest thing that is genuinely a PNG: the 8-byte magic is what the
# upload sniffs, so a body starting with it is accepted and nothing else is
PNG = config.PNG_MAGIC + b"\x00 fake body, never decoded"


def test_signature_absent_by_default(client):
    assert client.get("/api/settings").json()["signature"] is False
    assert client.get("/api/settings/signature.png").status_code == 404


def test_signature_upload_serve_and_delete(client):
    saved = client.post("/api/settings/signature", files={"file": ("logo.png", PNG, "image/png")})
    assert saved.status_code == 200
    assert saved.json() == {"signature": True}
    assert client.get("/api/settings").json()["signature"] is True

    served = client.get("/api/settings/signature.png")
    assert served.status_code == 200
    assert served.content == PNG
    assert served.headers["content-type"] == "image/png"

    assert client.delete("/api/settings/signature").json() == {"signature": False}
    assert client.get("/api/settings").json()["signature"] is False
    assert client.get("/api/settings/signature.png").status_code == 404


def test_signature_replace_overwrites_in_place(client):
    client.post("/api/settings/signature", files={"file": ("a.png", PNG, "image/png")})
    other = config.PNG_MAGIC + b"\x00 second logo"
    client.post("/api/settings/signature", files={"file": ("b.png", other, "image/png")})
    assert client.get("/api/settings/signature.png").content == other


def test_signature_delete_is_idempotent(client):
    assert client.delete("/api/settings/signature").json() == {"signature": False}


def test_signature_rejects_non_png(client):
    # the bytes are what count, not the name or the content-type the browser sent
    body = client.post(
        "/api/settings/signature", files={"file": ("logo.png", b"GIF89a...", "image/png")}
    )
    assert body.status_code == 422
    assert "PNG" in body.json()["detail"]
    assert client.get("/api/settings").json()["signature"] is False


def test_signature_rejects_oversized(client):
    huge = config.PNG_MAGIC + b"\x00" * config.SIGNATURE_MAX_BYTES
    body = client.post("/api/settings/signature", files={"file": ("logo.png", huge, "image/png")})
    assert body.status_code == 413
    assert client.get("/api/settings").json()["signature"] is False


# ---- the logo editor: a framed logo keeps the picture it was drawn from -------

ORIGINAL = config.PNG_MAGIC + b"\x00 the logo as picked"
LOOK = {"shape": "circle", "radius": 0.2, "border": 0.05, "colour": "#e8a33d", "fill": "#ffffff",
        "padding": 0.1, "zoom": 1.5, "x": 0.25, "y": -0.1}


def frame(client, look=LOOK, original=ORIGINAL):
    files = {"file": ("logo.png", PNG, "image/png")}
    if original is not None:
        files["original"] = ("original.png", original, "image/png")
    return client.post("/api/settings/signature", files=files, data={"look": json.dumps(look)})


def test_a_logo_saved_before_the_editor_reads_as_it_always_did(client):
    """A settings.json without logo_look and a bare signature.png: the logo as picked."""
    config.write_private(config.signature_path(), ORIGINAL)

    def forget(settings):
        settings.pop("logo_look", None)

    config.update_settings(forget)
    body = client.get("/api/settings").json()
    assert body["signature"] is True
    assert body["logo_look"] is None
    assert client.get("/api/settings/signature.png").content == ORIGINAL
    assert client.get("/api/settings/logo-original.png").status_code == 404


def test_a_plain_logo_keeps_no_original_and_no_frame(client):
    client.post("/api/settings/signature", files={"file": ("logo.png", PNG, "image/png")})
    assert client.get("/api/settings").json()["logo_look"] is None
    assert client.get("/api/settings/logo-original.png").status_code == 404
    assert not config.logo_original_path().exists()


def test_a_framed_logo_keeps_its_original_and_its_frame(client):
    assert frame(client).json() == {"signature": True}
    assert client.get("/api/settings/signature.png").content == PNG
    assert client.get("/api/settings/logo-original.png").content == ORIGINAL
    assert client.get("/api/settings").json()["logo_look"] == LOOK


def test_picking_a_new_plain_logo_forgets_the_frame(client):
    frame(client)
    other = config.PNG_MAGIC + b"\x00 another logo"
    client.post("/api/settings/signature", files={"file": ("b.png", other, "image/png")})
    assert client.get("/api/settings").json()["logo_look"] is None
    assert not config.logo_original_path().exists()
    assert client.get("/api/settings/signature.png").content == other


def test_removing_the_logo_removes_its_original_and_frame(client):
    frame(client)
    client.delete("/api/settings/signature")
    assert not config.logo_original_path().exists()
    assert config.load_settings()["logo_look"] is None


@pytest.mark.parametrize(
    "look",
    [
        {**LOOK, "shape": "star"},
        {**LOOK, "border": 0.5},
        {**LOOK, "colour": "red"},
        {**LOOK, "fill": "#fff"},
        {**LOOK, "zoom": 10},
        {**LOOK, "x": 3},
    ],
)
def test_a_frame_out_of_bounds_is_refused_and_nothing_changes(client, look):
    client.post("/api/settings/signature", files={"file": ("logo.png", ORIGINAL, "image/png")})
    assert frame(client, look).status_code == 422
    assert client.get("/api/settings/signature.png").content == ORIGINAL
    assert client.get("/api/settings").json()["logo_look"] is None


def test_a_frame_without_its_original_is_refused(client):
    assert frame(client, original=None).status_code == 422
    assert client.get("/api/settings").json()["signature"] is False


def test_an_original_that_is_no_png_is_refused(client):
    assert frame(client, original=b"GIF89a...").status_code == 422
    assert client.get("/api/settings").json()["signature"] is False
    assert not config.logo_original_path().exists()


def test_the_logo_is_never_kept_stale_by_the_browser(client):
    """A proof drew the logo a browser read first, long after it was framed."""
    assert client.get("/api/settings").json()["logo_rev"] == ""
    frame(client)
    first = client.get("/api/settings").json()["logo_rev"]
    assert first
    for path in ("/api/settings/signature.png", "/api/settings/logo-original.png"):
        assert client.get(path).headers["cache-control"] == "no-cache"
    old = config.signature_path().stat()
    os.utime(config.signature_path(), ns=(old.st_atime_ns, old.st_mtime_ns - 10_000_000_000))
    assert client.get("/api/settings").json()["logo_rev"] != first


def test_a_frame_whose_original_went_missing_is_not_handed_back(client):
    """The editor would draw a second frame over the first."""
    frame(client)
    config.logo_original_path().unlink()
    assert client.get("/api/settings").json()["logo_look"] is None


# ---- the website's own logo: its pages carry it, else the Publishing logo -----

SITE_PNG = config.PNG_MAGIC + b"\x00 the site's own logo"


def test_the_site_logo_is_absent_by_default_and_the_site_has_no_logo(client):
    assert client.get("/api/settings").json()["site_logo"] is False
    assert client.get("/api/settings/site-logo.png").status_code == 404
    assert config.site_logo() is None


def test_the_site_logo_upload_serve_and_delete(client):
    saved = client.post("/api/settings/site-logo", files={"file": ("logo.png", SITE_PNG, "image/png")})
    assert saved.status_code == 200 and saved.json() == {"site_logo": True}
    body = client.get("/api/settings").json()
    assert body["site_logo"] is True and body["signature"] is False
    served = client.get("/api/settings/site-logo.png")
    assert served.status_code == 200 and served.content == SITE_PNG
    assert served.headers["content-type"] == "image/png" and served.headers["cache-control"] == "no-cache"
    assert config.site_logo() == (SITE_PNG, "site")
    # replacing it overwrites in place; deleting is idempotent
    other = config.PNG_MAGIC + b"\x00 second"
    client.post("/api/settings/site-logo", files={"file": ("b.png", other, "image/png")})
    assert client.get("/api/settings/site-logo.png").content == other
    assert client.delete("/api/settings/site-logo").json() == {"site_logo": False}
    assert client.delete("/api/settings/site-logo").json() == {"site_logo": False}
    assert client.get("/api/settings").json()["site_logo"] is False
    assert client.get("/api/settings/site-logo.png").status_code == 404


def test_the_site_uses_its_own_logo_else_the_publishing_one_else_none(client):
    client.post("/api/settings/signature", files={"file": ("logo.png", PNG, "image/png")})
    # no logo of its own: the Publishing logo is what the site uses, and the Publishing logo stays its own
    assert client.get("/api/settings/site-logo.png").content == PNG
    assert client.get("/api/settings").json()["site_logo"] is False
    assert config.site_logo() == (PNG, "publishing")
    client.post("/api/settings/site-logo", files={"file": ("s.png", SITE_PNG, "image/png")})
    assert client.get("/api/settings/site-logo.png").content == SITE_PNG
    assert client.get("/api/settings/signature.png").content == PNG
    # back to the Publishing logo, which the delete never touched
    client.delete("/api/settings/site-logo")
    assert client.get("/api/settings/site-logo.png").content == PNG
    assert client.get("/api/settings").json()["signature"] is True
    # and deleting the Publishing logo leaves a site with none
    client.delete("/api/settings/signature")
    assert client.get("/api/settings/site-logo.png").status_code == 404


def test_a_site_logo_that_is_no_png_is_refused_like_the_publishing_logo(client):
    bad = client.post("/api/settings/site-logo", files={"file": ("logo.png", b"GIF89a...", "image/png")})
    assert bad.status_code == 422 and "PNG" in bad.json()["detail"]
    huge = config.PNG_MAGIC + b"\x00" * config.SIGNATURE_MAX_BYTES
    assert client.post("/api/settings/site-logo", files={"file": ("logo.png", huge, "image/png")}).status_code == 413
    assert client.get("/api/settings").json()["site_logo"] is False and not config.site_logo_path().exists()


def test_a_site_logo_file_that_is_no_png_is_no_logo_and_the_publishing_one_stands_in(client):
    """A file dropped into the settings folder by hand has been through no gate."""
    config.write_private(config.signature_path(), PNG)
    config.write_private(config.site_logo_path(), b"GIF89a not really an image")
    assert config.site_logo() == (PNG, "publishing")
    config.write_private(config.site_logo_path(), config.PNG_MAGIC + b"\x00" * (config.SIGNATURE_MAX_BYTES + 1))
    assert config.site_logo() == (PNG, "publishing")
    assert client.get("/api/settings/site-logo.png").content == PNG


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_the_site_logo_is_owner_only_beside_the_settings(client):
    client.post("/api/settings/site-logo", files={"file": ("logo.png", SITE_PNG, "image/png")})
    assert config.site_logo_path().parent == config.settings_dir()
    assert stat.S_IMODE(os.stat(config.site_logo_path()).st_mode) == 0o600


# ---- download cookies: the login session gated media needs -------------------


def test_download_cookies_off_by_default(client):
    body = client.get("/api/settings").json()
    assert body["download_cookies"] == {"source": "none"}
    assert body["cookies_file"] is False


def test_put_download_cookies_browser(client):
    saved = client.put(
        "/api/settings/prefs",
        json={"download_cookies": {"source": "browser", "browser": "firefox"}},
    ).json()
    assert saved["download_cookies"] == {"source": "browser", "browser": "firefox"}
    assert client.get("/api/settings").json()["download_cookies"] == {
        "source": "browser",
        "browser": "firefox",
    }


def test_put_download_cookies_rejects_unknown_browser(client):
    body = client.put(
        "/api/settings/prefs",
        json={"download_cookies": {"source": "browser", "browser": "netscape"}},
    )
    assert body.status_code == 422


def test_cookies_file_upload_sets_file_source_and_is_private(client):
    saved = client.post(
        "/api/settings/cookies-file",
        files={"file": ("cookies.txt", b"# Netscape HTTP Cookie File\n", "text/plain")},
    )
    assert saved.status_code == 200
    assert saved.json()["download_cookies"] == {"source": "file", "file": "cookies.txt"}

    body = client.get("/api/settings").json()
    assert body["cookies_file"] is True
    assert body["download_cookies"]["source"] == "file"

    path = config.cookies_file_path()
    assert path.is_file()
    import os
    import sys

    if sys.platform != "win32":  # POSIX perms only
        assert oct(os.stat(path).st_mode & 0o777) == "0o600"


def test_cookies_file_delete_reverts_to_off(client):
    client.post(
        "/api/settings/cookies-file",
        files={"file": ("cookies.txt", b"# cookies\n", "text/plain")},
    )
    assert client.delete("/api/settings/cookies-file").json()["download_cookies"] == {
        "source": "none"
    }
    assert client.get("/api/settings").json()["cookies_file"] is False
    assert not config.cookies_file_path().exists()


def test_switching_to_browser_removes_stored_cookies_file(client):
    """A login session on disk is a liability once it isn't the chosen source —
    picking a browser (or turning cookies off) deletes the exported file."""
    client.post(
        "/api/settings/cookies-file",
        files={"file": ("cookies.txt", b"# cookies\n", "text/plain")},
    )
    client.put(
        "/api/settings/prefs",
        json={"download_cookies": {"source": "browser", "browser": "firefox"}},
    )
    assert not config.cookies_file_path().exists()
    assert client.get("/api/settings").json()["cookies_file"] is False


def test_signature_never_lands_in_a_case(client):
    """It is workspace-level, like the API keys — a case folder never sees it."""
    client.post("/api/settings/signature", files={"file": ("logo.png", PNG, "image/png")})
    assert config.signature_path().is_file()
    assert config.signature_path().parent == config.settings_dir()
    case_id = client.post("/api/cases", json={"name": "Signed"}).json()["id"]
    case_dir = config.cases_dir() / case_id
    assert not list(case_dir.rglob("signature.png"))


# ---- scrapers: version reporting and the update button ----------------------


def test_get_scrapers_reports_both_offline(client, monkeypatch):
    """Opening Settings must not reach the network — local-first."""

    def explode(*a, **k):
        raise AssertionError("GET /settings/scrapers phoned home without check=true")

    monkeypatch.setattr(scrapers.httpx, "get", explode)
    body = client.get("/api/settings/scrapers").json()["scrapers"]
    assert {e["dist"] for e in body} == {"yt-dlp", "gallery-dl"}
    assert all(e["source"] == "bundled" and e["version"] for e in body)


def test_get_scrapers_check_reports_what_is_newer(client, monkeypatch):
    monkeypatch.setattr(scrapers, "latest_version", lambda dist: "9999.1.1")
    body = client.get("/api/settings/scrapers", params={"check": True}).json()["scrapers"]
    assert all(e["latest"] == "9999.1.1" and e["outdated"] is True for e in body)


def test_check_reports_up_to_date_when_it_matches(client, monkeypatch):
    current = scrapers.active_version("yt-dlp")[0]
    monkeypatch.setattr(scrapers, "latest_version", lambda dist: current)
    entry = next(
        e
        for e in client.get("/api/settings/scrapers", params={"check": True}).json()["scrapers"]
        if e["dist"] == "yt-dlp"
    )
    assert entry["outdated"] is False


def test_update_unknown_scraper_is_404(client):
    assert client.post("/api/settings/scrapers/pip/update").status_code == 404
    assert client.delete("/api/settings/scrapers/pip").status_code == 404


def test_update_reports_failure_inline_rather_than_500(client, monkeypatch):
    """A download that fails is a message in the tab, not a broken app."""

    def offline(*a, **k):
        raise OSError("no route to host")

    monkeypatch.setattr(scrapers.httpx, "get", offline)
    body = client.post("/api/settings/scrapers/yt-dlp/update").json()
    assert body["ok"] is False
    assert "no route to host" in body["detail"]


def test_update_then_reset_round_trip(client, monkeypatch):
    monkeypatch.setattr(
        scrapers,
        "update",
        lambda dist: {
            "dist": dist,
            "updated": True,
            "version": "3.2.1",
            "previous": "1.0.0",
            "restart_required": True,
            "detail": "updated to 3.2.1 — restart Azimut to use it",
        },
    )
    body = client.post("/api/settings/scrapers/yt-dlp/update").json()
    assert body["ok"] is True and body["restart_required"] is True

    reset = client.delete("/api/settings/scrapers/yt-dlp").json()
    assert reset["ok"] is True and reset["removed"] is False


def test_scrapers_live_in_the_workspace_not_the_install(client):
    """The runtime dir has to be somewhere writable — the binary's own dir isn't."""
    assert config.runtime_dir().parent == config.internal_dir()


def test_detect_layers_are_no_longer_a_setting(client):
    # Each map keeps its layers per case in the browser. A settings file written
    # while Detect kept them app-wide reads back without them, and the field is gone.
    config.update_settings(lambda settings: settings.update(
        detect_view={"collapsed": True, "overlays": ["labels", "roads"]}))
    view = client.get("/api/settings").json()["detect_view"]
    assert view == {"collapsed": True, "width": 380, "basemap": "esri-world-imagery"}
    refused = client.put("/api/settings/prefs", json={"detect_view": {"overlays": ["roads"]}})
    assert refused.status_code == 422


def test_a_source_run_has_every_part_a_binary_can_lose(client):
    """What the release smoke test asks a binary: zones, PDF faces, the HTML report's
    stylesheet and script, the extension, the scrapers' metadata, the buildings' decoders."""
    assert client.get("/api/settings/bundled").json() == {
        "zones": True, "pdf_fonts": True, "report_reader": True, "extension": True, "scrapers": True,
        "buildings": True,
    }


def test_a_build_that_cannot_decode_buildings_is_reported(monkeypatch):
    """A frozen build missing a decoder still starts; only the self-check says so."""
    from azimut.engine import cog, diagnostics

    def broken(*_args):
        raise ImportError("no zlib in this build")

    monkeypatch.setattr(cog, "_decompress", broken)
    assert diagnostics.bundled_parts()["buildings"] is False


def test_a_build_without_the_scrapers_metadata_is_reported(monkeypatch):
    """PyInstaller collects the scraper modules but not their .dist-info. Without it
    a stale workspace copy shadows the scraper the build ships, so the smoke test fails."""
    import importlib.metadata

    from azimut.engine import diagnostics

    def missing(dist):
        raise importlib.metadata.PackageNotFoundError(dist)

    monkeypatch.setattr(importlib.metadata, "version", missing)
    assert diagnostics.bundled_parts()["scrapers"] is False


def test_the_ffmpeg_notice_is_served_only_for_a_bundled_build(client, monkeypatch, tmp_path):
    import sys

    assert client.get("/api/settings/ffmpeg/notice").status_code == 404
    licenses = tmp_path / "ffmpeg-licenses"
    licenses.mkdir()
    (licenses / "NOTICE.txt").write_text("Build: N-1\nSHA-256: abc\n", encoding="utf-8")
    (licenses / "GPL-3.0.txt").write_text("GNU GENERAL PUBLIC LICENSE\n", encoding="utf-8")
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    r = client.get("/api/settings/ffmpeg/notice")
    assert r.status_code == 200
    assert r.text.startswith("Build: N-1") and "===== GPL-3.0.txt =====" in r.text


def test_a_bug_report_names_a_missing_bundled_part(monkeypatch):
    from azimut.engine import diagnostics

    monkeypatch.setattr(diagnostics, "_environment", None)
    monkeypatch.setattr(diagnostics, "bundled_parts", lambda: {"zones": False, "pdf_fonts": True, "extension": True})
    assert diagnostics.environment()["Missing"] == "zones"
    monkeypatch.setattr(diagnostics, "_environment", None)
