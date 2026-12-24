"""The project's own plugins fetched from its site: on a press alone, signed like any
other, and never over the full edition, which the public one would replace."""

from __future__ import annotations

from contextlib import contextmanager

import httpx
import pytest

from azimut import officialplugins, plugins

from pluginkit import KEY, entry, fixture_files, install, isolated, zipped

ADDRESS = "https://osintmethat.com/azimut/scout.azimut-plugin.zip"


@pytest.fixture(autouse=True)
def plugins_apart(monkeypatch):
    yield from isolated(monkeypatch)


def scout(version: str = "0.16.0+public", **changes) -> bytes:
    """The test plugin, signed under Scout's id."""
    return zipped(fixture_files("scout/", id="scout", name="Scout", version=version, **changes))


@pytest.fixture()
def site(monkeypatch):
    """The project's site, standing in: what it answers, and what was asked of it."""

    class Site:
        asked: list[tuple[str, str, dict]] = []
        status = 200
        body = b""
        error: Exception | None = None

    held = Site()
    held.asked = []

    @contextmanager
    def stream(method, url, **kwargs):
        held.asked.append((method, url, kwargs))
        if held.error:
            raise held.error
        yield httpx.Response(held.status, content=held.body)

    monkeypatch.setattr(officialplugins.httpx, "stream", stream)
    return held


def test_scout_is_fetched_from_the_site_installed_and_switched_on(client, site):
    site.body = scout()
    answer = client.post("/api/plugins/scout/download")
    assert answer.status_code == 200, answer.text
    assert answer.json()["installed"] == "scout"
    ((method, url, kwargs),) = site.asked
    assert (method, url) == ("GET", ADDRESS)
    # nothing of this computer goes with the request
    assert kwargs["headers"] == {"User-Agent": "azimut"}
    assert "follow_redirects" not in kwargs
    found = entry(client, "scout")
    assert (found["version"], found["enabled"], found["loaded"]) == ("0.16.0+public", True, True)


def test_nothing_is_fetched_before_the_press(client, site):
    client.get("/api/plugins")
    client.get("/api/settings")
    client.get("/api/settings/update")
    assert site.asked == []


def test_a_newer_public_scout_takes_the_place_of_the_public_one(client, site):
    install(client, scout("0.15.0+public"))
    site.body = scout("0.16.0+public")
    assert client.post("/api/plugins/scout/download").status_code == 200
    assert entry(client, "scout")["version"] == "0.16.0+public"


def test_the_full_scout_is_never_replaced_by_the_download(client, site):
    install(client, scout("0.15.0"), enable=True)
    site.body = scout("0.16.0+public")
    refused = client.post("/api/plugins/scout/download")
    assert refused.status_code == 409
    assert "Scout 0.15.0 is the full edition" in refused.json()["detail"]
    assert site.asked == [], "refused before anything is fetched"
    assert entry(client, "scout")["version"] == "0.15.0"


def test_a_public_zip_picked_by_hand_says_what_it_would_take_from_the_full_one(client):
    install(client, scout("0.16.0"))
    asked = install(client, scout("0.16.0+public"))
    assert asked.status_code == 409
    assert asked.json()["detail"] == (
        "Scout 0.16.0 is installed already, the full edition, and this zip is the public one, without Geolocate"
    )
    # the other way round, and a newer copy of either, are asked about as any plugin is
    assert install(client, scout("0.16.0+public"), replace=True).status_code == 200
    for version in ("0.17.0", "0.17.0+public"):
        assert install(client, scout(version)).json()["detail"] == "Scout 0.16.0+public is installed already"


def test_only_what_the_project_publishes_is_fetched(client, site):
    assert client.post("/api/plugins/hello/download").status_code == 404
    assert client.post("/api/plugins/..%2Fscout/download").status_code in (404, 405, 422)
    assert site.asked == []


def test_a_zip_the_projects_key_did_not_sign_installs_nothing(client, site):
    site.body = scout(signed=False)
    refused = client.post("/api/plugins/scout/download")
    assert refused.status_code == 422 and "sign" in refused.json()["detail"]
    assert client.get("/api/plugins").json()["plugins"] == []


def test_another_plugin_under_scouts_address_is_refused(client, site):
    site.body = zipped(fixture_files(key=KEY))
    refused = client.post("/api/plugins/scout/download")
    assert refused.status_code == 422
    assert refused.json()["detail"] == "the zip holds hello, not scout"
    assert client.get("/api/plugins").json()["plugins"] == []


def test_a_site_out_of_reach_or_answering_wrong_is_said(client, site):
    site.error = httpx.ConnectError("offline")
    out = client.post("/api/plugins/scout/download")
    assert (out.status_code, out.json()["detail"]) == (502, "osintmethat.com could not be reached")
    site.error, site.status = None, 404
    out = client.post("/api/plugins/scout/download")
    assert (out.status_code, out.json()["detail"]) == (502, "osintmethat.com answered 404")
    site.status, site.body = 200, b"<html>not a zip</html>"
    assert client.post("/api/plugins/scout/download").status_code == 422


def test_a_file_larger_than_a_plugin_may_be_is_given_up_on(client, site, monkeypatch):
    monkeypatch.setattr(plugins, "MAX_ZIP_BYTES", 1000)
    site.body = b"x" * 5000
    out = client.post("/api/plugins/scout/download")
    assert (out.status_code, out.json()["detail"]) == (502, "the file is larger than a plugin may be")


def test_the_update_check_says_which_copy_azimut_can_fetch_itself(client, monkeypatch):
    from azimut.engine import updates

    newer = {"id": "scout", "latest": "0.16.0", "url": ""}
    monkeypatch.setattr(updates, "check", lambda *a, **k: {"current": "1", "latest": None, "update_available": False})
    for version, download in (("0.13.5+public", True), ("0.13.5", False)):
        monkeypatch.setattr(updates, "check_plugins", lambda installed, v=version: [{**newer, "current": v}])
        (found,) = client.get("/api/settings/update?check=true").json()["plugins"]
        assert found["download"] is download
    assert officialplugins.replaceable("someone-elses", "1.0.0+public") is False
