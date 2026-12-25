"""Settings backup (export/import) and the lazy pairing-token mint.

The backup is one JSON file carrying everything portable that isn't a case:
settings, templates and the logos. Two invariants are worth more than
the individual cases below — every exported setting can be imported back (the
drift gate), and machine-bound paths never travel.
"""

import base64
import json

import pytest

from azimut import config
from azimut.api.settings import ImportedSettings

PNG = config.PNG_MAGIC + b"a tiny fake logo"


def bundle_of(client) -> dict:
    return client.get("/api/settings/export").json()


# -- the drift gate ---------------------------------------------------------

# Keys that settings.json holds but a backup deliberately does not export.
# Each entry is a deliberate portability decision. Anything else showing up in
# the gate below is an oversight, not a policy.
NOT_EXPORTED: dict[str, str] = {
    "export_dirs": "absolute export paths belong to the machine that selected them",
    "sentinel_draft_layer": "a layer half-written in the picker, replaced by the next "
    "preview; the saved ones travel in sentinel_layers",
    "quality_3d": "how much the 3D views draw answers this computer's graphics card",
    "saves_place": "where cases are saved is a folder of this computer, or a repository reached with a "
    "token that stays here",
    "plugins_enabled": "which code runs is this computer's own choice, so a restored backup "
    "switches no plugin on",
}


def test_every_exported_setting_can_be_imported_back():
    """Export and import deliberately meet at one typed portability boundary.

    A new key in DEFAULT_SETTINGS fails here until it is either typed into
    ImportedSettings or listed in NOT_EXPORTED with a reason.
    """
    exported = set(config.DEFAULT_SETTINGS) - set(NOT_EXPORTED)
    importable = {
        field.alias or name for name, field in ImportedSettings.model_fields.items()
    }
    unhandled = exported - importable
    assert not unhandled, (
        f"settings key(s) {sorted(unhandled)} are exported but not importable: type them "
        "in ImportedSettings, or list them in NOT_EXPORTED with the reason"
    )
    # And nothing claims to import a setting the app doesn't have.
    assert not importable - exported


def test_opening_settings_does_not_mint_the_pairing_token(client):
    # loading Settings must not create a credential (it used to mint on read)
    assert client.get("/api/settings").json()["ingest_token"] == ""
    minted = client.post("/api/settings/ingest-token").json()["ingest_token"]
    assert minted
    # once minted, it's reported and stable across reads
    assert client.get("/api/settings").json()["ingest_token"] == minted
    assert client.post("/api/settings/ingest-token").json()["ingest_token"] == minted


def test_export_then_import_restores_keys_and_prefs(client):
    client.put("/api/settings/keys", json={"mapbox": "pk.exported"})
    client.put("/api/settings/prefs", json={"units": "imperial"})

    exported = client.get("/api/settings/export")
    assert exported.headers["content-disposition"].startswith("attachment")
    blob = exported.json()
    assert blob["settings"]["api_keys"]["mapbox"] == "pk.exported"
    assert blob["settings"]["units"] == "imperial"

    # wipe both, then restore from the exported bundle
    client.put("/api/settings/keys", json={"mapbox": ""})
    client.put("/api/settings/prefs", json={"units": "metric"})
    res = client.post("/api/settings/import", json=blob).json()
    assert "api_keys" in res["imported"]

    restored = client.get("/api/settings").json()
    assert restored["api_keys"]["mapbox"] == "pk.exported"
    assert restored["units"] == "imperial"


def test_the_bluesky_mention_travels_chosen_or_not(client):
    client.put("/api/settings/prefs", json={"post_mention_bluesky": "@desk.bsky.social"})
    chosen = bundle_of(client)
    assert chosen["settings"]["post_mention_bluesky"] == "@desk.bsky.social"
    client.put("/api/settings/prefs", json={"post_mention_bluesky": ""})
    client.post("/api/settings/import", json=chosen)
    assert client.get("/api/settings").json()["post_mention_bluesky"] == "@desk.bsky.social"

    # a machine that never chose one hands over that it never did
    config.update_settings(lambda settings: settings.update(post_mention_bluesky=None))
    unchosen = bundle_of(client)
    assert unchosen["settings"]["post_mention_bluesky"] is None
    client.put("/api/settings/prefs", json={"post_mention_bluesky": "@other.bsky.social"})
    assert "post_mention_bluesky" in client.post("/api/settings/import", json=unchosen).json()["imported"]
    assert client.get("/api/settings").json()["post_mention_bluesky"] is None


def test_a_backup_from_before_the_bluesky_mention_leaves_it_not_chosen(client):
    response = client.post("/api/settings/import", json={"settings": {"post_mention": "  @GeoConfirmed "}})
    assert response.status_code == 200, response.text
    assert response.json()["imported"] == ["post_mention"]
    body = client.get("/api/settings").json()
    assert body["post_mention"] == "@GeoConfirmed"
    assert body["post_mention_bluesky"] is None


def test_the_map_tabs_switch_travels_with_the_backup(client):
    client.put("/api/settings/prefs", json={"map_sync": False})
    blob = bundle_of(client)
    assert blob["settings"]["map_sync"] is False

    client.put("/api/settings/prefs", json={"map_sync": True})
    client.post("/api/settings/import", json=blob)
    assert client.get("/api/settings").json()["map_sync"] is False


def test_the_capture_layers_tick_travels_with_the_backup(client):
    client.put("/api/settings/prefs", json={"capture_layers": True})
    blob = bundle_of(client)
    assert blob["settings"]["capture_layers"] is True

    client.put("/api/settings/prefs", json={"capture_layers": False})
    client.post("/api/settings/import", json=blob)
    assert client.get("/api/settings").json()["capture_layers"] is True


# -- what the bundle carries ------------------------------------------------


def test_export_carries_templates_and_the_signature(client):
    client.post(
        "/api/templates/proof",
        json={"name": "House style", "data": {"frameColor": "#ff0000"}},
    )
    client.post("/api/settings/signature", files={"file": ("logo.png", PNG, "image/png")})

    blob = bundle_of(client)
    assert [t["name"] for t in blob["templates"]["proof"]] == ["House style"]
    assert base64.b64decode(blob["signature_png"]) == PNG


def test_import_restores_templates_and_the_signature(client):
    client.post("/api/templates/post", json={"name": "Thread", "data": {"body": "hello"}})
    client.post("/api/settings/signature", files={"file": ("logo.png", PNG, "image/png")})
    blob = bundle_of(client)

    # a fresh machine: no presets, no logo
    template_id = client.get("/api/templates").json()["post"][0]["id"]
    client.delete(f"/api/templates/post/{template_id}")
    client.delete("/api/settings/signature")
    assert client.get("/api/settings").json()["signature"] is False

    res = client.post("/api/settings/import", json=blob).json()
    assert res["templates"] == 1
    assert res["signature"] is True
    assert [t["name"] for t in client.get("/api/templates").json()["post"]] == ["Thread"]
    assert config.signature_path().read_bytes() == PNG


ORIGINAL = config.PNG_MAGIC + b"the logo as picked"
LOOK = {"shape": "rounded", "radius": 0.25, "border": 0.04, "colour": "#112233", "fill": "",
        "padding": 0.05, "zoom": 1.0, "x": 0.0, "y": 0.0}


def frame_logo(client, look=LOOK):
    client.post(
        "/api/settings/signature",
        files={"file": ("logo.png", PNG, "image/png"), "original": ("original.png", ORIGINAL, "image/png")},
        data={"look": json.dumps(look)},
    )


def test_a_framed_logo_travels_with_its_original_and_frame(client):
    frame_logo(client)
    blob = bundle_of(client)
    assert base64.b64decode(blob["logo_original_png"]) == ORIGINAL
    assert blob["settings"]["logo_look"] == LOOK

    client.delete("/api/settings/signature")
    res = client.post("/api/settings/import", json=blob).json()
    assert res["signature"] is True
    assert config.signature_path().read_bytes() == PNG
    assert config.logo_original_path().read_bytes() == ORIGINAL
    assert client.get("/api/settings").json()["logo_look"] == LOOK


def test_a_backup_of_a_plain_logo_drops_the_frame_made_here(client):
    """An older backup, or one of a logo as picked: this machine's frame was for another logo."""
    frame_logo(client)
    res = client.post("/api/settings/import", json={"signature_png": base64.b64encode(PNG).decode()}).json()
    assert res["signature"] is True
    assert not config.logo_original_path().exists()
    assert client.get("/api/settings").json()["logo_look"] is None


def test_a_backup_without_a_logo_leaves_the_frame_here_alone(client):
    frame_logo(client)
    client.post("/api/settings/import", json={"settings": {"units": "imperial", "logo_look": None}})
    assert config.logo_original_path().read_bytes() == ORIGINAL
    assert client.get("/api/settings").json()["logo_look"] == LOOK


def test_a_frame_that_does_not_read_restores_the_logo_plain(client):
    blob = {
        "settings": {"units": "imperial", "logo_look": {"shape": "star"}},
        "signature_png": base64.b64encode(PNG).decode(),
        "logo_original_png": base64.b64encode(ORIGINAL).decode(),
    }
    res = client.post("/api/settings/import", json=blob)
    assert res.status_code == 200
    assert res.json()["imported"] == ["units"]
    assert config.signature_path().read_bytes() == PNG
    assert config.load_settings()["logo_look"] is None


SITE_PNG = config.PNG_MAGIC + b"the website's own logo"


def test_the_site_logo_travels_in_the_backup_beside_the_publishing_logo(client):
    client.post("/api/settings/signature", files={"file": ("logo.png", PNG, "image/png")})
    client.post("/api/settings/site-logo", files={"file": ("site.png", SITE_PNG, "image/png")})
    blob = bundle_of(client)
    assert base64.b64decode(blob["site_logo_png"]) == SITE_PNG and base64.b64decode(blob["signature_png"]) == PNG
    # a fresh machine: neither logo
    client.delete("/api/settings/site-logo")
    client.delete("/api/settings/signature")
    res = client.post("/api/settings/import", json=blob).json()
    assert res["site_logo"] is True and res["signature"] is True
    assert config.site_logo_path().read_bytes() == SITE_PNG and config.signature_path().read_bytes() == PNG
    assert client.get("/api/settings").json()["site_logo"] is True


def test_a_backup_without_a_site_logo_leaves_the_one_here_alone(client):
    assert bundle_of(client)["site_logo_png"] == ""
    client.post("/api/settings/site-logo", files={"file": ("site.png", SITE_PNG, "image/png")})
    res = client.post("/api/settings/import", json={"settings": {"units": "imperial"}}).json()
    assert res["site_logo"] is False and config.site_logo_path().read_bytes() == SITE_PNG


def test_a_site_logo_no_gate_passes_is_dropped_coming_in_and_left_out_going_out(client):
    for encoded in (base64.b64encode(b"GIF89a not really an image").decode(), "not base64 at all!!",
                    base64.b64encode(PNG + b"\x00" * config.SIGNATURE_MAX_BYTES).decode()):
        res = client.post("/api/settings/import", json={"settings": {"units": "imperial"}, "site_logo_png": encoded})
        assert res.status_code == 200 and res.json()["site_logo"] is False
        assert not config.site_logo_path().exists()
    assert client.post("/api/settings/import", json={"site_logo_png": "A" * 10_000_000}).status_code == 422
    # a file dropped in by hand that no gate saw is not exported
    config.write_private(config.site_logo_path(), b"GIF89a not really an image")
    assert bundle_of(client)["site_logo_png"] == ""
    config.write_private(config.site_logo_path(), PNG + b"\x00" * (config.SIGNATURE_MAX_BYTES + 1))
    assert bundle_of(client)["site_logo_png"] == ""


def test_export_leaves_the_login_session_behind(client):
    """cookies.txt is a live session: it stays on the machine that made it.

    Only the *choice* of login source travels (the test below); the session
    itself would expire in transit, trip the site's device checks, and multiply
    where a credential lives.
    """
    session = b"# Netscape HTTP Cookie File\n.x.com\tTRUE\t/\tTRUE\t0\tauth_token\tsecret\n"
    client.post(
        "/api/settings/cookies-file",
        files={"file": ("cookies.txt", session, "text/plain")},
    )
    assert config.cookies_file_path().is_file()
    assert config.cookies_file_path().name in NOT_CARRIED_FILES

    raw = client.get("/api/settings/export").text
    assert "auth_token" not in raw
    assert "Netscape" not in raw


#: Files beside settings.json that a backup deliberately leaves on this machine, each
#: with its reason, the way NOT_EXPORTED records the keys.
NOT_CARRIED_FILES: dict[str, str] = {
    "cookies.txt": "a live login session, which would expire in transit and trip device checks",
    "publishing.json": "live credentials stay on the machine that made them: the WordPress password and the "
    "GitHub tokens, which write, and the Cloudflare API token, which reads",
    "saves.json": "the keys of the cases saved from this computer: another one opens them with their password",
}


def test_export_leaves_the_publishing_credentials_behind(client):
    """The WordPress application password writes to the analyst's site: it stays here,
    while the site's address and the username travel as ordinary settings."""
    from azimut.engine import publishsecrets

    saved = client.put("/api/publishing/wordpress", json={
        "site": "https://desk.example.org", "user": "desk", "password": "abcd EFGH 1234 ijkl MNOP 6789"})
    assert saved.status_code == 200, saved.text
    assert publishsecrets.path().name in NOT_CARRIED_FILES
    raw = client.get("/api/settings/export").text
    assert "abcd EFGH 1234" not in raw and "abcdEFGH1234" not in raw
    blob = json.loads(raw)
    assert blob["settings"]["wordpress_site"] == "https://desk.example.org"
    assert blob["settings"]["wordpress_user"] == "desk"


def test_the_name_on_saves_and_the_reminder_travel_and_where_cases_go_stays(client, tmp_path):
    from azimut.engine.saves import keys

    folder = tmp_path / "Azimut cases"
    client.put("/api/saves/preferences", json={"me": "Kestrel", "remind": 7})
    assert client.put("/api/saves/place", json={"kind": "folder", "path": str(folder)}).status_code == 200
    keys.keep("a1" * 6, b"k" * 32)
    assert keys.path().name in NOT_CARRIED_FILES
    raw = client.get("/api/settings/export").text
    blob = json.loads(raw)
    assert "saves_place" not in blob["settings"] and "Azimut cases" not in raw
    assert base64.b64encode(b"k" * 32).decode() not in raw

    client.put("/api/saves/preferences", json={"me": "", "remind": 3})
    client.post("/api/settings/import", json=blob)
    said = client.get("/api/saves/places").json()
    assert said["me"] == "Kestrel" and said["remind"] == 7 and said["chosen"]["path"] == str(folder)
    # one written by hand
    client.post("/api/settings/import", json={"settings": {"saves_name": " a\nb" + "c" * 100}})
    assert client.get("/api/saves/places").json()["me"] == ("a b" + "c" * 100)[:60]
    assert client.post("/api/settings/import", json={"settings": {"saves_remind": 5}}).status_code == 422


def test_a_wordpress_address_settings_would_refuse_reads_as_none(client):
    res = client.post("/api/settings/import", json={"settings": {
        "wordpress_site": "http://desk.example.org", "wordpress_user": "desk", "units": "imperial"}})
    assert res.status_code == 200, res.text
    stored = config.load_settings()
    assert stored["wordpress_site"] == "" and stored["wordpress_user"] == "desk"


def test_export_leaves_the_workspace_location_behind(client, tmp_path):
    """Where the workspace is, is an address on *this* machine.

    A backup exists to carry keys and presets to another computer, where that
    path may be a drive letter that doesn't exist or someone else's home. So the
    pointer stays put, and it is deliberately not a settings key — which is why
    the drift gate above cannot be the thing that catches this.
    """
    pointed = tmp_path / "somewhere" / "Azimut"
    pointed.mkdir(parents=True)
    config.write_pointer(pointed)

    blob = bundle_of(client)

    assert "somewhere" not in str(blob)


def test_export_leaves_absolute_export_destinations_behind(client, tmp_path):
    chosen = tmp_path / "reports"
    chosen.mkdir()
    client.put(
        "/api/settings/prefs", json={"export_dirs": {"notes": str(chosen)}}
    )

    blob = bundle_of(client)

    assert "export_dirs" not in blob["settings"]
    assert str(chosen) not in str(blob)


def test_the_browser_login_choice_travels_but_a_missing_file_does_not(client):
    client.put(
        "/api/settings/prefs",
        json={"download_cookies": {"source": "browser", "browser": "firefox"}},
    )
    blob = bundle_of(client)
    assert blob["settings"]["download_cookies"] == {"source": "browser", "browser": "firefox"}

    client.put("/api/settings/prefs", json={"download_cookies": {"source": "none"}})
    client.post("/api/settings/import", json=blob)
    assert client.get("/api/settings").json()["download_cookies"] == {
        "source": "browser",
        "browser": "firefox",
    }


def test_a_file_login_source_lands_on_none_because_the_file_never_travels(client):
    client.post("/api/settings/import", json={"settings": {"download_cookies": {"source": "file"}}})
    assert client.get("/api/settings").json()["download_cookies"] == {"source": "none"}


def test_an_unknown_browser_lands_on_none(client):
    client.post(
        "/api/settings/import",
        json={"settings": {"download_cookies": {"source": "browser", "browser": "netscape"}}},
    )
    assert client.get("/api/settings").json()["download_cookies"]["source"] == "none"


# -- restoring is forgiving where it can be, strict where it must be --------


def test_an_older_backup_without_the_new_sections_still_imports(client):
    """A file written before templates, the logo, the icons and the fonts travelled: settings only."""
    res = client.post("/api/settings/import", json={"settings": {"units": "imperial"}}).json()
    assert res == {"imported": ["units"], "templates": 0, "signature": False, "site_logo": False,
                   "report_signature": False, "icons": 0, "fonts": 0}
    assert client.get("/api/settings").json()["units"] == "imperial"


def test_a_bundle_with_only_templates_imports(client):
    res = client.post(
        "/api/settings/import",
        json={"templates": {"schema": 1, "proof": [{"id": "a1", "name": "Style", "data": {}}]}},
    ).json()
    assert res["imported"] == []
    assert res["templates"] == 1
    assert [t["name"] for t in client.get("/api/templates").json()["proof"]] == ["Style"]


def test_a_backup_from_before_map_templates_keeps_the_ones_here(client):
    """A 0.3.2 backup has proof and post styles but no map list: restoring it must not
    empty the map templates this machine already has."""
    made = client.post("/api/templates/map", json={"name": "Situation", "data": {"elements": []}})
    assert made.status_code == 200, made.text

    res = client.post(
        "/api/settings/import",
        json={"templates": {"schema": 1, "proof": [{"id": "a1", "name": "Style", "data": {}}], "post": []}},
    ).json()

    kept = client.get("/api/templates").json()
    assert res["templates"] == 1
    assert [t["name"] for t in kept["proof"]] == ["Style"]
    assert [t["name"] for t in kept["map"]] == ["Situation"]


def test_a_backup_merges_its_templates_with_the_ones_made_here(client):
    """As the icons do: one of the same id is replaced, one made only here stays."""
    here = client.post("/api/templates/proof", json={"name": "Made here", "data": {}}).json()
    shared = client.post("/api/templates/proof", json={"name": "Old name", "data": {}}).json()

    client.post(
        "/api/settings/import",
        json={"templates": {"schema": 1, "proof": [
            {"id": shared["id"], "name": "New name", "data": {}},
            {"id": "b1", "name": "From the backup", "data": {}},
        ]}},
    )

    names = [t["name"] for t in client.get("/api/templates").json()["proof"]]
    assert names == [here["name"], "New name", "From the backup"]


def test_malformed_templates_are_dropped_not_saved(client):
    res = client.post(
        "/api/settings/import",
        json={"templates": {"schema": 1, "proof": [{"id": "bad id", "name": "", "data": "x"}]}},
    ).json()
    assert res["templates"] == 0
    assert client.get("/api/templates").json()["proof"] == []


@pytest.mark.parametrize(
    "encoded",
    [
        "not base64 at all",
        base64.b64encode(b"GIF89a not a png").decode(),
        base64.b64encode(b"").decode(),
    ],
)
def test_a_bad_signature_is_dropped_without_failing_the_restore(client, encoded):
    res = client.post(
        "/api/settings/import",
        json={"settings": {"units": "imperial"}, "signature_png": encoded},
    )
    assert res.status_code == 200
    assert res.json()["signature"] is False
    # the valuable part still landed
    assert client.get("/api/settings").json()["units"] == "imperial"
    assert config.signature_path().is_file() is False


def test_a_signature_over_the_size_cap_is_dropped_like_a_malformed_one(client):
    oversized = base64.b64encode(PNG + b"\0" * config.SIGNATURE_MAX_BYTES).decode()
    res = client.post("/api/settings/import", json={"signature_png": oversized})
    assert res.status_code == 200
    assert res.json()["signature"] is False
    assert config.signature_path().is_file() is False


def test_a_grotesque_signature_field_is_refused_before_it_is_decoded(client):
    """The string bound comes first: a field far past any real logo is rejected
    without spending memory to base64-decode it."""
    res = client.post("/api/settings/import", json={"signature_png": "A" * 10_000_000})
    assert res.status_code == 422
    assert config.signature_path().is_file() is False


def test_import_ignores_unknown_keys(client):
    res = client.post(
        "/api/settings/import", json={"settings": {"evil": "boom", "units": "imperial"}}
    ).json()
    assert res["imported"] == ["units"]
    stored = config.load_settings()
    assert "evil" not in stored
    assert stored["units"] == "imperial"


def test_import_canonicalizes_known_fields_and_ignores_future_provider_keys(client):
    response = client.post(
        "/api/settings/import",
        json={
            "settings": {
                "api_keys": {"mapbox": "  pk.restored  ", "empty": "   "},
                "providers_enabled": {"mapbox": False, "future": True},
                "eco_max_zooms": {"mapbox": 12, "future": 4},
                "post_mention": "  @account  ",
            }
        },
    )
    assert response.status_code == 200
    stored = config.load_settings()
    assert stored["api_keys"] == {"mapbox": "pk.restored"}
    assert stored["providers_enabled"] == {"mapbox": False}
    assert stored["eco_max_zooms"] == {"mapbox": 12}
    assert stored["post_mention"] == "@account"


@pytest.mark.parametrize(
    "field,value",
    [
        ("api_keys", ["bad"]),
        ("free_tiers", ["bad"]),
        ("free_tiers", {"mapbox": 0}),
        ("usage", {"mapbox": {"2026-13": 1}}),
        ("usage", {"mapbox": {"2026-07": -1}}),
        ("home_view", {"lat": 91.0, "lon": 0.0, "zoom": 12}),
        ("eco_max_zoom", 99),
        ("coord_format", "utm"),
        ("update_check_on_start", 1),
        ("tile_providers", [{"id": "bad id", "url": "https://tiles/{z}/{x}/{y}"}]),
    ],
)
def test_import_rejects_malformed_known_fields_without_partial_write(client, field, value):
    """Malformed means the shape is wrong — a latitude past the pole, a negative
    count, an id with a space. A publishing target this build no longer offers is
    not that: it is a value Azimut wrote itself, and the test below restores it."""
    before = config.settings_path().read_bytes()
    response = client.post(
        "/api/settings/import",
        json={"settings": {"units": "imperial", field: value}},
    )
    assert response.status_code == 422
    assert config.settings_path().read_bytes() == before
    assert config.load_settings()["units"] == "metric"


def test_a_signature_no_gate_ever_saw_is_left_out_of_the_backup(client):
    """The upload route bounds what Settings accepts, but a file dropped into the
    workspace by hand has been through nothing. A backup is not the place to
    discover it: reading it whole to encode it is the work the gate exists to
    refuse."""
    from azimut import config

    path = config.signature_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    # too big, even though it really is a PNG
    path.write_bytes(PNG + b"\x00" * (config.SIGNATURE_MAX_BYTES + 1))
    assert client.get("/api/settings/export").json()["signature_png"] == ""

    # small enough, but not a PNG at all
    path.write_bytes(b"GIF89a not really an image")
    assert client.get("/api/settings/export").json()["signature_png"] == ""

    # the real thing still travels
    path.write_bytes(PNG)
    assert base64.b64decode(client.get("/api/settings/export").json()["signature_png"]) == PNG


def test_a_backup_naming_a_dropped_target_still_restores(client):
    """Mastodon was a publishing target and is not one any more. A backup written
    while it was is a whole machine's settings — keys, presets, export folders —
    and refusing all of it over one preference the analyst re-picks in a click is
    not a portability boundary, it is a wall."""
    token = client.post("/api/settings/ingest-token").json()["ingest_token"]
    r = client.post(
        "/api/settings/import",
        json={"settings": {"post_target": "mastodon", "post_mention": "@GeoConfirmed"}},
    )
    assert r.status_code == 200, r.text
    assert sorted(r.json()["imported"]) == ["post_mention", "post_target"]
    assert client.get("/api/settings").json()["post_target"] == "x"
    assert token  # and nothing else in the file was lost to the refusal

    # The live route is the other side of that: there the caller is the UI, and a
    # target it does not offer is a bug rather than a machine's history.
    assert client.put("/api/settings/prefs", json={"post_target": "mastodon"}).status_code == 422


@pytest.mark.parametrize("key", ["post_template", "proof_template"])
def test_default_template_travels_with_the_backup(client, key):
    client.put("/api/settings/prefs", json={key: "tpl_house"})
    blob = client.get("/api/settings/export").json()
    assert blob["settings"][key] == "tpl_house"

    client.put("/api/settings/prefs", json={key: ""})
    res = client.post("/api/settings/import", json=blob)
    assert res.status_code == 200, res.text
    assert key in res.json()["imported"]
    assert client.get("/api/settings").json()[key] == "tpl_house"


@pytest.mark.parametrize("key", ["post_template", "proof_template"])
def test_a_backup_with_an_unreadable_template_id_still_restores(client, key):
    """The default template is one preference among a machine's keys and presets,
    so an id no template can carry reads as none instead of refusing the rest."""
    res = client.post(
        "/api/settings/import",
        json={"settings": {key: "../not an id", "post_mention": "@kept"}},
    )
    assert res.status_code == 200, res.text
    body = client.get("/api/settings").json()
    assert body[key] == ""
    assert body["post_mention"] == "@kept"


def test_every_kind_of_posts_default_travels_with_the_backup(client):
    client.put("/api/settings/prefs", json={"post_template": "tpl_geo"})
    kinds = {"video": "tpl_thread", "free": "tpl_free", "plate": "tpl_plate", "compare": "tpl_cmp"}
    client.put("/api/settings/prefs", json={"post_kind_templates": kinds})
    blob = client.get("/api/settings/export").json()
    assert blob["settings"]["post_kind_templates"] == kinds

    client.put("/api/settings/prefs", json={"post_template": "", "post_kind_templates": {}})
    res = client.post("/api/settings/import", json=blob)
    assert res.status_code == 200, res.text
    assert {"post_template", "post_kind_templates"} <= set(res.json()["imported"])
    body = client.get("/api/settings").json()
    assert body["post_template"] == "tpl_geo"
    assert body["post_kind_templates"] == kinds


def test_a_backup_with_unreadable_kind_defaults_keeps_the_readable_ones(client):
    res = client.post(
        "/api/settings/import",
        json={"settings": {
            "post_kind_templates": {"free": "tpl_ok", "plate": "../bad", "telegram": "x"},
            "post_mention": "@kept",
        }},
    )
    assert res.status_code == 200, res.text
    body = client.get("/api/settings").json()
    assert body["post_kind_templates"] == {"free": "tpl_ok"}
    assert body["post_mention"] == "@kept"
    odd = client.post("/api/settings/import", json={"settings": {"post_kind_templates": "free"}})
    assert odd.status_code == 200, odd.text
    assert client.get("/api/settings").json()["post_kind_templates"] == {}


def test_a_backup_naming_detect_layers_still_imports(client):
    # Detect's layers were a setting until they moved to the browser, per case.
    res = client.post(
        "/api/settings/import",
        json={"settings": {"detect_view": {"collapsed": True, "overlays": ["labels", "roads"]}}},
    )
    assert res.status_code == 200, res.text
    view = client.get("/api/settings").json()["detect_view"]
    assert view["collapsed"] is True and "overlays" not in view


def test_a_backup_from_an_unpaired_machine_keeps_this_ones_pairing(client):
    """The machine the backup came from never revealed its token. Restoring it on a
    paired machine must leave that pairing alone, or the extension silently stops."""
    token = client.post("/api/settings/ingest-token").json()["ingest_token"]
    r = client.post("/api/settings/import", json={"settings": {"ingest_token": "", "units": "imperial"}})
    assert r.status_code == 200, r.text
    assert "ingest_token" not in r.json()["imported"]
    assert client.get("/api/settings").json()["ingest_token"] == token


def test_an_unpaired_machine_exports_no_empty_token(client):
    assert "ingest_token" not in client.get("/api/settings/export").json()["settings"]
    token = client.post("/api/settings/ingest-token").json()["ingest_token"]
    assert client.get("/api/settings/export").json()["settings"]["ingest_token"] == token
