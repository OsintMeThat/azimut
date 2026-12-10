"""Importing geolocations in OSA: each event lands as leads to check on its file's scene,
never as a proof (`engine/osaimport.py`, `api/osaimports.py`).

One road for a file dropped on the Media Library and for an agent's single event sent as
JSON: stage, preview, commit. Nothing reaches the network but the analyst's presses, and
importing the same document again updates what it made without touching the analyst's
own edits.
"""

from __future__ import annotations

import base64
import threading
import copy
import io
import json
import os
import socket
import time
from pathlib import Path

import graph_read
import osafixture as osa
import pytest

from azimut.engine import inspectwork, media as media_engine, osaimport, proofimport
from azimut.workspace import Case, CaseError


def _case(client, name="OSA") -> str:
    return client.post("/api/cases", json={"name": name}).json()["id"]


#: The names the tests resolve, and what to: one on the internet, one on a home network.
NAMES = {"images.example": "93.184.216.34", "t.me": "149.154.167.99", "printer.local": "192.168.1.20",
         "localtest.me": "127.0.0.1"}


def _resolve(host, port, *args, **kwargs):
    """A resolver that reads a spelled address as the system does and looks a name up
    here, never on the network."""
    try:
        return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM, flags=socket.AI_NUMERICHOST)
    except socket.gaierror:
        if host not in NAMES:
            raise
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (NAMES[host], port))]


@pytest.fixture()
def offline(monkeypatch):
    """Fail any download: what an import does before a press reaches nothing."""
    def refuse(*_args, **_kwargs):
        raise AssertionError("the import reached the network")

    monkeypatch.setattr(media_engine, "fetch_url", refuse)
    monkeypatch.setattr(media_engine, "download_url", refuse)
    monkeypatch.setattr(osaimport, "fetch_public", refuse)
    monkeypatch.setattr(osaimport, "resolve", _resolve)


def _photo(client, cid, color=(120, 60, 30), name="photo.png", source_url=""):
    data = osa.png(color)
    item = osa.upload(client, cid, data, name=name, source_url=source_url)["item"]
    return item["path"], osa.sha(data)


def _leads(scene):
    return {lead.get("role"): lead for lead in scene.get("leads") or []}


# -- the JSON entrance, an agent's one event --------------------------------------------


def test_an_event_on_a_case_file_lands_as_leads_on_a_new_scene_of_it(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    doc = osa.document([osa.event()], [osa.source(digest=digest)])

    token, preview = osa.stage(client, cid, doc)
    [row] = preview["events"]
    assert (row["outcome"], row["ready"], row["ticked"]) == ("new", True, True)
    assert row["footage"]["state"] == "case" and row["footage"]["path"] == path
    assert (row["tool"], row["authors"], row["leads"]) == ("example", ["analyst_a"], 4)
    # staging wrote nothing to the case: no work, no scene
    assert osa.scenes_of(client, cid, path) == []

    done = osa.commit(client, cid, token, [osa.EVENT])
    [landed] = done["landed"]
    assert (landed["outcome"], landed["video"]) == ("new", path)
    assert [(one["n"], one["role"]) for one in landed["leads"]] == [
        (1, "location"), (2, "camera"), (3, "landmark"), (4, "candidate"),
    ]

    scene = osa.scene_of(client, cid, path)
    assert scene["label"] == "Strike on a depot north of the river"
    assert (scene["start"], scene["end"]) == (None, None)
    leads = _leads(scene)
    assert (leads["location"]["lat"], leads["location"]["lon"], leads["location"]["radius_m"]) == (48.5123, 35.0456, 50)
    assert leads["landmark"]["label"] == "Water tower"
    # each found again by its role, and its name when it has one
    assert leads["camera"]["osa"] == {"event": osa.EVENT, "key": "camera#1"}
    assert leads["landmark"]["osa"]["key"] == "landmark:Water tower"
    # the event is kept word for word, prefixed fields and the sources it cites included
    [record] = scene["osa"]
    assert record["event"] == doc["events"][0] and record["event"]["x:review"] == {"state": "checked"}
    assert record["sources"] == doc["sources"]
    assert record["made"] is True and record["from"] == {"tool": "example", "authors": ["analyst_a"]}
    # a lead asserts nothing: no place, no proof in the graph
    assert not [e for e in graph_read.entities(cid) if e["type"] in ("place", "proof")]
    # and the staging went with the commit
    assert client.get(f"/api/cases/{cid}/osa-imports/{token}").status_code == 404


def test_the_scene_says_where_its_geolocations_come_from(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    osa.bring(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    queue = client.get(f"/api/cases/{cid}/scenes/queue").json()
    row = next(s for f in queue["files"] for s in f["scenes"] if f["video"] == path)
    assert row["imported"] == [{"tool": "example", "authors": ["analyst_a"]}]
    assert [lead["role"] for lead in row["leads"]] == ["location", "camera", "landmark", "candidate"]

    # the pill of the scene being geolocated shows their geolocation whole
    assert client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": row["id"]}).status_code == 200
    gathered = client.get(f"/api/cases/{cid}/geolocating/gathered").json()
    [card] = gathered["osa"]
    assert card["tool"] == "example" and card["authors"][0]["name"] == "analyst_a"
    assert card["origin"] == "https://platform.example/events/1842"
    assert (card["confidence"], card["radius_m"]) == ("certain", 50)
    assert card["text"].startswith("The water tower")
    assert [t["role"] for t in card["time"]] == ["occurred", "observed"]


def test_geo_proof_reads_their_geolocation_beside_the_scene_leads(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    osa.bring(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    scene = osa.scene_of(client, cid, path)
    # what the point map reads, the scene geolocated or not
    listed = client.get(f"/api/cases/{cid}/scenes/{scene['id']}/leads", params={"video": path}).json()
    assert [lead["role"] for lead in listed["leads"]] == ["location", "camera", "landmark", "candidate"]
    [card] = listed["osa"]
    assert card["event"] == osa.EVENT and card["tool"] == "example"
    assert {lead["osa"]["event"] for lead in listed["leads"]} == {card["event"]}


def test_importing_the_same_document_again_changes_nothing(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    doc = osa.document([osa.event()], [osa.source(digest=digest)])
    osa.bring(client, cid, doc)
    before = osa.scenes_of(client, cid, path)

    token, preview = osa.stage(client, cid, doc)
    [row] = preview["events"]
    assert (row["outcome"], row["ready"]) == ("unchanged", False)
    done = osa.commit(client, cid, token, [osa.EVENT])
    assert done["landed"] == [] and done["left"][0]["reason"] == "Already imported"
    assert osa.scenes_of(client, cid, path) == before


def test_a_06_document_without_change_dates_and_with_an_uppercase_id_is_read(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    upper = osa.EVENT.upper()
    doc = osa.document([osa.event(id=upper, updated_at=None)], [osa.source(digest=digest)], schema=osa.SCHEMA_06)
    token, preview = osa.stage(client, cid, doc)
    assert preview["document"]["version"] == "0.6.0" and not preview["document"]["newer"]
    assert preview["events"][0]["id"] == osa.EVENT
    osa.commit(client, cid, token, [upper])
    assert osa.scene_of(client, cid, path)["osa"][0]["id"] == osa.EVENT


@pytest.mark.parametrize(
    ("body", "said"),
    [
        ({"events": [], "sources": []}, "not an OSA document"),
        ({"$schema": "https://open-geolocation.org/osa/schemas/0.4.0/document.schema.json", "events": [], "sources": []}, "older"),
        ({"$schema": "https://example.org/other.json", "events": [], "sources": []}, "not an OSA document"),
    ],
)
def test_a_document_that_is_not_one_this_reads_is_refused_and_leaves_nothing(client, body, said):
    cid = _case(client)
    res = client.post(f"/api/cases/{cid}/osa-imports", json=body)
    assert res.status_code == 400 and said in res.json()["detail"]
    assert not list((Case.open(cid).subdir("media") / proofimport.STAGING_PARENT).glob("*/import.json"))


def test_a_broken_event_is_listed_and_the_others_still_import(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    broken = osa.event(id="not-a-uuid")
    no_place = osa.event(id="5a1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f71", location={"lat": "north"})
    doc = osa.document([broken, no_place, osa.event()], [osa.source(digest=digest)])
    _token, preview = osa.stage(client, cid, doc)
    outcomes = [(row["outcome"], row["reason"]) for row in preview["events"]]
    assert outcomes[0] == ("unreadable", "Not read: its id is not a UUID")
    assert outcomes[1] == ("unreadable", "Not read: its place cannot be read")
    assert outcomes[2][0] == "new"


def test_a_place_its_own_authors_ruled_out_comes_unticked(client, offline):
    cid = _case(client)
    _path, digest = _photo(client, cid)
    refuted = osa.event(location={"lat": 48.5, "lng": 35.0, "confidence": "refuted"})
    _token, preview = osa.stage(client, cid, osa.document([refuted], [osa.source(digest=digest)]))
    [row] = preview["events"]
    assert row["ready"] and row["refuted"] and not row["ticked"]


# -- the footage --------------------------------------------------------------------------


def test_footage_is_found_by_its_original_digest_and_by_the_post_it_was_downloaded_from(client, offline):
    cid = _case(client)
    first, digest = _photo(client, cid, (10, 20, 30), name="a.png")
    second, _ = _photo(client, cid, (40, 50, 60), name="b.png", source_url="https://t.me/channel/1234")
    by_original = osa.source(digest="0" * 64, original_sha256=digest)
    by_original["media"]["original_sha256"] = digest
    _t, preview = osa.stage(client, cid, osa.document([osa.event()], [by_original]))
    assert preview["events"][0]["footage"]["path"] == first

    linked = osa.source(links=["https://t.me/channel/1234"])
    _t, preview = osa.stage(client, cid, osa.document([osa.event()], [linked]))
    assert preview["events"][0]["footage"]["path"] == second


def test_the_footage_is_the_first_cited_source_the_import_holds_in_role_order(client, offline):
    cid = _case(client)
    context, context_digest = _photo(client, cid, (1, 2, 3), name="before.png")
    direct, direct_digest = _photo(client, cid, (4, 5, 6), name="strike.png")
    sources = [
        osa.source(ident="00000000-0000-4000-8000-000000000001", digest=context_digest),
        osa.source(ident="00000000-0000-4000-8000-000000000002", digest=direct_digest),
    ]
    cited = [{"id": sources[0]["id"], "role": "context"}, {"id": sources[1]["id"], "role": "direct"}]
    _t, preview = osa.stage(client, cid, osa.document([osa.event(sources=cited)], sources))
    assert preview["events"][0]["footage"]["path"] == direct != context


def test_linked_footage_waits_for_the_download_press(client, monkeypatch):
    cid = _case(client)
    data = osa.png((90, 90, 90))
    doc = osa.document([osa.event()], [osa.source(links=["https://t.me/channel/77"], digest=osa.sha(data))])
    calls = []

    def fake_fetch(case, url, **asked):
        calls.append(url)
        target = asked["stage"] / "77.png"
        target.write_bytes(data)
        return {"staged": media_engine.stage_descriptor(target, {"type": "download", "url": url})}

    monkeypatch.setattr(media_engine, "fetch_url", fake_fetch)
    monkeypatch.setattr(osaimport, "resolve", _resolve)
    token, preview = osa.stage(client, cid, doc)
    [row] = preview["events"]
    assert (row["ready"], row["reason"], row["footage"]["state"]) == (False, "Download its footage first", "linked")
    assert row["footage"]["links"] == ["https://t.me/channel/77"]
    assert calls == []  # staging and preview fetched nothing

    # only an address the source states is fetched
    wrong = client.post(f"/api/cases/{cid}/osa-imports/{token}/fetch", json={"source": osa.SOURCE, "url": "https://evil.example/x"})
    assert wrong.status_code == 400
    job = client.post(f"/api/cases/{cid}/osa-imports/{token}/fetch", json={"source": osa.SOURCE, "url": "https://t.me/channel/77"})
    assert job.status_code == 200, job.text
    result = _job(client, job.json()["job_id"])
    assert calls == ["https://t.me/channel/77"]
    [row] = result["preview"]["events"]
    assert (row["ready"], row["footage"]["state"]) == (True, "held")

    done = osa.commit(client, cid, token, [osa.EVENT])
    [landed] = done["landed"]
    item = media_engine.read_item(Case.open(cid), landed["video"])
    assert item["sha256"] == osa.sha(data) and item["source"]["url"] == "https://t.me/channel/77"


def _job(client, job_id):
    for _ in range(200):
        status = client.get(f"/api/jobs/{job_id}").json()
        if status["status"] == "done":
            return status["result"]
        assert status["status"] != "error", status
        time.sleep(0.02)
    raise AssertionError("the job never ended")


def test_an_event_nobody_can_reach_is_left_out_until_its_file_is_attached(client, offline):
    cid = _case(client)
    doc = osa.document([osa.event()], [osa.source(digest="a" * 64)])
    token, preview = osa.stage(client, cid, doc)
    [row] = preview["events"]
    assert (row["ready"], row["reason"], row["footage"]["state"]) == (False, "No footage", "none")
    left = osa.commit(client, cid, token, [osa.EVENT])["left"]
    assert left == [{"event": osa.EVENT, "reason": "No footage", "links": []}]

    token, _ = osa.stage(client, cid, doc)
    attached = client.post(
        f"/api/cases/{cid}/osa-imports/{token}/attach",
        files={"file": ("mine.png", io.BytesIO(osa.png((5, 5, 5))), "image/png")}, data={"source": osa.SOURCE},
    )
    assert attached.status_code == 200, attached.text
    [row] = attached.json()["preview"]["events"]
    assert row["ready"] and row["footage"]["other_bytes"] is True
    [landed] = osa.commit(client, cid, token, [osa.EVENT])["landed"]
    assert landed["outcome"] == "new"


def test_a_token_of_one_kind_of_import_opens_nothing_of_the_other(client, offline):
    cid = _case(client)
    _path, digest = _photo(client, cid)
    token, _ = osa.stage(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    assert client.post(f"/api/cases/{cid}/proof-imports/{token}/preview", json={}).status_code == 404
    post = client.post(f"/api/cases/{cid}/proof-imports").json()["token"]
    assert client.get(f"/api/cases/{cid}/osa-imports/{post}").status_code == 404


def test_discard_and_the_sweep_leave_no_staging_behind(client, offline):
    cid = _case(client)
    _path, digest = _photo(client, cid)
    doc = osa.document([osa.event()], [osa.source(digest=digest)])
    token, _ = osa.stage(client, cid, doc)
    case = Case.open(cid)
    assert client.delete(f"/api/cases/{cid}/osa-imports/{token}").status_code == 200
    assert not proofimport.staging_dir(case, token).exists()

    token, _ = osa.stage(client, cid, doc)
    old = time.time() - proofimport.MAX_STAGED_AGE - 60
    os.utime(proofimport.staging_dir(case, token), (old, old))
    assert proofimport.sweep(case) == 1
    assert not proofimport.staging_dir(case, token).exists()


# -- the package --------------------------------------------------------------------------


def _picture_event(picture_digest, url=""):
    media = {"sha256": picture_digest, "mime": "image/png", **({"url": url} if url else {}), "credit": "© Them"}
    ev = osa.event()
    ev["proof"]["media"] = [media]
    return ev


def test_a_package_files_its_footage_and_keeps_their_proof_picture_with_the_work(client, offline):
    cid = _case(client)
    footage, picture = osa.png((200, 10, 10), (64, 48)), osa.png((10, 200, 10), (40, 30))
    doc = osa.document(
        [_picture_event(osa.sha(picture))],
        [osa.source(digest=osa.sha(footage), filename="1234.png")],
    )
    res = osa.stage_file(client, cid, osa.package(doc, {f"{osa.sha(footage)}.png": footage, osa.sha(picture): picture}))
    assert res.status_code == 200, res.text
    token, preview = res.json()["token"], res.json()["preview"]
    [row] = preview["events"]
    assert row["footage"]["state"] == "package" and row["pictures"] == 1

    [landed] = osa.commit(client, cid, token, [osa.EVENT])["landed"]
    path = landed["video"]
    assert path == "media/1234.png"
    entity = Case.open(cid).find_entity(attr="path", value=path)
    assert entity["provenance"]["by"] == "osa-import"

    # the picture is kept with the work, and the pill offers it full size
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]
    [name] = [p for p in osa.scene_of(client, cid, path)["osa"][0]["pictures"] if p]
    kept = f".inspect/{work['name']}.osa/{name}"
    assert Case.open(cid).resolve_inside(kept).is_file()
    draft = osa.scene_of(client, cid, path)["id"]
    client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": draft})
    card = client.get(f"/api/cases/{cid}/geolocating/gathered").json()["osa"][0]
    assert card["pictures"] == [{"at": 0, "path": kept, "credit": "© Them"}]
    # nobody said whether their sources are graphic: the pill shows them, warning on "yes" only
    assert card["graphic"] == "unknown"
    assert client.get(f"/files/{cid}/{kept}").status_code == 200


def test_a_package_file_that_is_not_what_it_names_is_left_out(client, offline):
    cid = _case(client)
    footage = osa.png((1, 1, 1))
    lying = osa.document([osa.event()], [osa.source(digest="b" * 64)])
    res = osa.stage_file(client, cid, osa.package(lying, {f"{'b' * 64}.png": footage}))
    token = res.json()["token"]
    left = osa.commit(client, cid, token, [osa.EVENT])["left"]
    assert left[0]["reason"] == "Its file in the package is not the one it names"

    disguised = b"MZ" + bytes(200)
    doc = osa.document([osa.event()], [osa.source(digest=osa.sha(disguised))])
    token = osa.stage_file(client, cid, osa.package(doc, {f"{osa.sha(disguised)}.png": disguised})).json()["token"]
    left = osa.commit(client, cid, token, [osa.EVENT])["left"]
    assert left[0]["reason"] == "Its file in the package is not the picture or the video it claims"
    assert not [e for e in graph_read.entities(cid) if e["type"] == "media"]


def test_a_package_reads_its_document_and_files_and_nothing_else(client, offline):
    cid = _case(client)
    doc = osa.document([osa.event()], [osa.source(digest="c" * 64)])
    data = osa.package(doc, {}, extra={"../../escape.txt": b"x", "files/../../escape.png": osa.png()})
    res = osa.stage_file(client, cid, data)
    assert res.status_code == 200, res.text
    assert res.json()["preview"]["events"][0]["footage"]["state"] == "none"
    case = Case.open(cid)
    assert not (case.path / "escape.txt").exists() and not (case.path.parent / "escape.txt").exists()

    empty = io.BytesIO()
    import zipfile
    with zipfile.ZipFile(empty, "w") as archive:
        archive.writestr("readme.txt", "no document")
    res = osa.stage_file(client, cid, empty.getvalue())
    assert res.status_code == 400 and "no document.osa.json" in res.json()["detail"]
    too_big = osa.stage_file(client, cid, b"{" + b" " * (osaimport.MAX_DOCUMENT_BYTES + 1) + b"}", name="big.osa.json")
    assert too_big.status_code == 400


def test_a_picture_only_linked_is_fetched_on_the_press_and_kept(client, monkeypatch, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    picture = osa.png((0, 0, 250), (30, 30))
    doc = osa.document([_picture_event(osa.sha(picture), url="https://images.example/match.png")], [osa.source(digest=digest)])
    osa.bring(client, cid, doc)
    draft = osa.scene_of(client, cid, path)["id"]
    client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": draft})
    card = client.get(f"/api/cases/{cid}/geolocating/gathered").json()["osa"][0]
    assert card["pictures"] == [{"at": 0, "url": "https://images.example/match.png", "credit": "© Them"}]

    asked = []
    monkeypatch.setattr(osaimport, "fetch_public", lambda url, limit: asked.append(url) or picture)
    res = client.post(f"/api/cases/{cid}/scenes/{draft}/osa-pictures", json={"video": path, "event": osa.EVENT, "at": 0})
    assert res.status_code == 200, res.text
    assert asked == ["https://images.example/match.png"]
    assert res.json()["osa"][0]["pictures"][0]["path"].endswith(".png")


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8477/api/health", "http://localhost/x.png", "http://10.0.0.1/x.png",
    # the short and numeric spellings of the loopback, and nothing at all
    "http://127.1/x.png", "http://2130706433/x.png", "http://0x7f000001/x.png", "http://0177.0.0.1/x.png",
    "http://0/x.png", "http://[::ffff:127.0.0.1]/x.png", "http://[64:ff9b::7f00:1]/x.png",
    # names that resolve to this machine or a home network
    "http://localtest.me/x.png", "http://printer.local/x.png",
])
def test_a_linked_picture_on_this_machine_or_its_network_is_never_fetched(client, offline, url):
    cid = _case(client)
    path, digest = _photo(client, cid)
    osa.bring(client, cid, osa.document([_picture_event("d" * 64, url=url)], [osa.source(digest=digest)]))
    draft = osa.scene_of(client, cid, path)["id"]
    res = client.post(f"/api/cases/{cid}/scenes/{draft}/osa-pictures", json={"video": path, "event": osa.EVENT, "at": 0})
    assert res.status_code == 409


# -- where it lands -----------------------------------------------------------------------


def test_an_event_lands_on_the_scene_the_analyst_already_marked(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    marked = client.post(f"/api/cases/{cid}/scenes/mark", json={"path": path, "label": "Bridge?"}).json()["scene"]
    client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": marked["id"]})
    mine = client.post(f"/api/cases/{cid}/geolocating/leads", json={"lat": 1.0, "lon": 2.0}).json()["lead"]

    _t, preview = osa.stage(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    assert preview["events"][0]["outcome"] == "added"
    assert preview["events"][0]["scene"]["label"] == "Bridge?"
    osa.bring(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    [scene] = osa.scenes_of(client, cid, path)
    assert scene["label"] == "Bridge?"
    assert [lead["n"] for lead in scene["leads"]] == [1, 2, 3, 4, 5]
    assert scene["leads"][0] == mine
    # the analyst's scene keeps its name and time: the event did not make it
    assert "made" not in scene["osa"][0]


def test_a_proved_or_abandoned_scene_takes_no_new_event(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    marked = client.post(f"/api/cases/{cid}/scenes/mark", json={"path": path}).json()["scene"]
    client.put(f"/api/cases/{cid}/scenes/{marked['id']}/abandon", json={"video": path, "reason": "no luck"})
    _t, preview = osa.stage(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    assert (preview["events"][0]["outcome"], preview["events"][0]["ready"]) == ("abandoned", False)

    other, other_digest = _photo(client, cid, (3, 3, 3), name="proved.png")
    proof = {"title": "Proved", "spec": {"panels": [{"id": "p0", "src": other}], "coordsText": "48.5, 35.0"}}
    assert client.post(f"/api/cases/{cid}/proofs", json=proof).status_code == 200
    _t, preview = osa.stage(client, cid, osa.document([osa.event()], [osa.source(digest=other_digest)]))
    assert (preview["events"][0]["outcome"], preview["events"][0]["reason"]) == ("proved", "Its picture is already proved")


# -- importing again ----------------------------------------------------------------------


def _moved(ev, where, lat, lon):
    """The event with its place, or the point at this position of its proof, moved."""
    ev = copy.deepcopy(ev)
    (ev["location"] if where == "location" else ev["proof"]["points"][where]).update(lat=lat, lng=lon)
    return ev


def test_importing_a_changed_event_updates_it_and_keeps_the_analysts_edits(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    src = [osa.source(digest=digest)]
    first = osa.event()
    osa.bring(client, cid, osa.document([first], src))
    scene = osa.scene_of(client, cid, path)
    leads = _leads(scene)

    # the analyst moves the camera, deletes the candidate, renames the scene, drops a lead
    client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": scene["id"]})
    client.patch(f"/api/cases/{cid}/geolocating/leads/{leads['camera']['id']}", json={"lat": 1.5, "lon": 1.5})
    client.delete(f"/api/cases/{cid}/geolocating/leads/{leads['candidate']['id']}")
    own = client.post(f"/api/cases/{cid}/geolocating/leads", json={"lat": 9.0, "lon": 9.0}).json()["lead"]
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]["spec"]
    for s in work["scenes"]:
        if s["id"] == scene["id"]:
            s["label"] = "My name for it"
    client.put(f"/api/cases/{cid}/inspect/work", json={"path": path, "spec": work})

    # their new version moves every point, renames the event and drops the landmark
    second = _moved(_moved(_moved(first, "location", 40.0, 30.0), 0, 41.0, 31.0), 2, 42.0, 32.0)
    second["title"] = "Strike on the depot"
    second["updated_at"] = "2026-11-06T10:00:00Z"
    second["proof"]["points"].pop(1)
    _t, preview = osa.stage(client, cid, osa.document([second], src))
    assert preview["events"][0]["outcome"] == "update"
    [landed] = osa.bring(client, cid, osa.document([second], src))["landed"]
    assert landed["outcome"] == "update"

    after = osa.scene_of(client, cid, path)
    by_key = {lead["osa"]["key"]: lead for lead in after["leads"] if "osa" in lead}
    assert (by_key["location"]["lat"], by_key["location"]["lon"]) == (40.0, 30.0)  # untouched: it moves
    assert (by_key["camera#1"]["lat"], by_key["camera#1"]["lon"]) == (1.5, 1.5)  # moved by the analyst: stays
    assert (by_key["candidate#1"]["lat"], by_key["candidate#1"]["lon"]) == (42.0, 32.0)  # deleted, then changed: back
    assert "landmark:Water tower" not in by_key  # gone from the event and never moved
    assert own in after["leads"]
    assert after["label"] == "My name for it"
    assert after["osa"][0]["event"]["title"] == "Strike on the depot"

    # an older copy of the event leaves it as it is
    _t, preview = osa.stage(client, cid, osa.document([first], src))
    assert preview["events"][0]["outcome"] == "older"


def test_an_unchanged_point_keeps_what_the_analyst_did_to_it(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    src = [osa.source(digest=digest)]
    first = osa.event()
    osa.bring(client, cid, osa.document([first], src))
    scene = osa.scene_of(client, cid, path)
    client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": scene["id"]})
    client.delete(f"/api/cases/{cid}/geolocating/leads/{_leads(scene)['candidate']['id']}")

    second = copy.deepcopy(first)
    second["title"] = "Renamed by them"
    second["updated_at"] = "2026-11-07T00:00:00Z"
    osa.bring(client, cid, osa.document([second], src))
    after = osa.scene_of(client, cid, path)
    assert "candidate" not in _leads(after)
    # a scene the import made follows the event's name while the analyst kept it
    assert after["label"] == "Renamed by them"


def test_a_proved_scene_is_left_as_it_is_by_a_new_version(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    src = [osa.source(digest=digest)]
    osa.bring(client, cid, osa.document([osa.event()], src))
    proof = {"title": "Mine", "spec": {"panels": [{"id": "p0", "src": path}], "coordsText": "48.5123, 35.0456"}}
    assert client.post(f"/api/cases/{cid}/proofs", json=proof).status_code == 200

    later = osa.event(title="Changed", updated_at="2026-12-01T00:00:00Z")
    _t, preview = osa.stage(client, cid, osa.document([later], src))
    assert (preview["events"][0]["outcome"], preview["events"][0]["reason"]) == ("proved", "Proved: left as is")


# -- the scene record through every road that rewrites a scene ---------------------------


def test_inspect_saving_its_scenes_keeps_the_imported_record(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    osa.bring(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]["spec"]
    bare = [{k: s[k] for k in ("id", "start", "end", "label")} for s in work["scenes"]]
    assert client.put(f"/api/cases/{cid}/inspect/work", json={"path": path, "spec": {**work, "scenes": bare}}).status_code == 200
    assert osa.scene_of(client, cid, path)["osa"][0]["id"] == osa.EVENT


def test_a_scene_deleted_in_inspect_takes_the_pictures_only_it_kept(client, offline):
    cid = _case(client)
    footage, picture = osa.png((200, 10, 10)), osa.png((10, 200, 10), (20, 20))
    doc = osa.document([_picture_event(osa.sha(picture))], [osa.source(digest=osa.sha(footage), filename="f.png")])
    token = osa.stage_file(client, cid, osa.package(doc, {osa.sha(footage): footage, osa.sha(picture): picture})).json()["token"]
    path = osa.commit(client, cid, token, [osa.EVENT])["landed"][0]["video"]
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]
    folder = Case.open(cid).resolve_inside(f".inspect/{work['name']}.osa")
    assert len(list(folder.iterdir())) == 1
    client.put(f"/api/cases/{cid}/inspect/work", json={"path": path, "spec": {**work["spec"], "scenes": []}})
    assert not folder.exists()


def test_joining_two_scenes_keeps_both_geolocations_and_an_undo_gives_each_back(client, offline, tmp_path):
    cid = _case(client)
    path, digest = _photo(client, cid)
    osa.bring(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    imported = osa.scene_of(client, cid, path)
    # a second scene about the whole picture, as an older case can hold
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]["spec"]
    other = "sc_other"
    work["scenes"].append({"id": other, "start": None, "end": None, "label": "other"})
    assert client.put(f"/api/cases/{cid}/inspect/work", json={"path": path, "spec": work}).status_code == 200
    joined = client.post(f"/api/cases/{cid}/scenes/{imported['id']}/join", json={"video": path, "into": other})
    assert joined.status_code == 200, joined.text
    into = next(s for s in osa.scenes_of(client, cid, path) if s["id"] == other)
    assert [r["id"] for r in into["osa"]] == [osa.EVENT]
    assert {lead["osa"]["key"] for lead in into["leads"]} == {"location", "camera#1", "landmark:Water tower", "candidate#1"}
    undo = joined.json()["undo"]
    undone = client.post(f"/api/cases/{cid}/scenes/{other}/unjoin", json={"video": path, "kept": undo["kept"], "gone": undo["gone"]})
    assert undone.status_code == 200, undone.text
    assert "osa" not in next(s for s in osa.scenes_of(client, cid, path) if s["id"] == other)
    assert osa.scene_of(client, cid, path)["id"] == imported["id"]


def test_a_lead_keeps_what_an_import_said_of_it_and_drops_what_does_not_read():
    leads = inspectwork.clean_leads([
        {"id": "a", "n": 1, "lat": 1, "lon": 2, "role": "landmark", "label": " Tower ", "radius_m": 30,
         "osa": {"event": "e", "key": "landmark:Tower"}},
        {"id": "b", "n": 2, "lat": 1, "lon": 2, "role": "pin", "label": 4, "radius_m": -1, "osa": {"event": ""}},
    ])
    assert leads == [
        {"id": "a", "n": 1, "lat": 1.0, "lon": 2.0, "role": "landmark", "label": "Tower", "radius_m": 30.0,
         "osa": {"event": "e", "key": "landmark:Tower"}},
        {"id": "b", "n": 2, "lat": 1.0, "lon": 2.0},
    ]


def test_merging_stray_works_keeps_what_the_server_held_on_their_scenes(client, offline):
    """`_merge_subject` used to keep a scene's time and label and drop its captures, leads,
    abandonment and imports, and the pictures those imports kept."""
    cid = _case(client)
    footage, picture = osa.png((200, 10, 10)), osa.png((10, 200, 10), (20, 20))
    doc = osa.document([_picture_event(osa.sha(picture))], [osa.source(digest=osa.sha(footage), filename="f.png")])
    token = osa.stage_file(client, cid, osa.package(doc, {osa.sha(footage): footage, osa.sha(picture): picture})).json()["token"]
    path = osa.commit(client, cid, token, [osa.EVENT])["landed"][0]["video"]
    case = Case.open(cid)
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]
    rel = f".inspect/{work['name']}.json"
    # a second, newer work of the same file beside it, as a restore from the Trash can leave
    stray = {**work["spec"], "title": "stray", "updated_at": "2999-01-01T00:00:00.000Z", "scenes": []}
    case.resolve_inside(".inspect/stray.json").write_text(json.dumps(stray), encoding="utf-8")
    case.add_entity(inspectwork.WORK_TYPE, "stray", attrs={"spec": ".inspect/stray.json"}, by="test")
    # and a scene of the older one given up on, with the captures gathered for it
    older = json.loads(case.resolve_inside(rel).read_text(encoding="utf-8"))
    older["scenes"].append({"id": "sc_given_up", "start": 1.0, "end": None, "label": "Bridge?",
                            "captures": ["media/capture.png"], "abandoned": {"reason": "no luck", "at": "t"}})
    case.resolve_inside(rel).write_text(json.dumps(older), encoding="utf-8")

    found = inspectwork.find_work(case, path)
    assert found["name"] == "stray"  # the newer work survives, the older one merged into it
    scene, given_up = sorted(found["spec"]["scenes"], key=lambda one: one["id"] != osa.scene_of(client, cid, path)["id"])
    assert scene["osa"][0]["id"] == osa.EVENT and len(scene["leads"]) == 4
    assert given_up["captures"] == ["media/capture.png"] and given_up["abandoned"] == {"reason": "no luck", "at": "t"}
    name = scene["osa"][0]["pictures"][0]
    assert case.resolve_inside(f".inspect/stray.osa/{name}").is_file()
    assert not case.resolve_inside(rel).exists()
    assert not case.resolve_inside(f".inspect/{work['name']}.osa").exists()


# -- the case's lifecycle ------------------------------------------------------------------


def test_deleting_the_file_takes_its_kept_pictures_to_the_trash_and_a_restore_brings_them(client, offline):
    cid = _case(client)
    footage, picture = osa.png((200, 10, 10)), osa.png((10, 200, 10), (20, 20))
    doc = osa.document([_picture_event(osa.sha(picture))], [osa.source(digest=osa.sha(footage), filename="f.png")])
    token = osa.stage_file(client, cid, osa.package(doc, {osa.sha(footage): footage, osa.sha(picture): picture})).json()["token"]
    path = osa.commit(client, cid, token, [osa.EVENT])["landed"][0]["video"]
    case = Case.open(cid)
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]
    folder = case.resolve_inside(f".inspect/{work['name']}.osa")
    assert folder.is_dir()

    media = case.find_entity(attr="path", value=path)
    res = client.delete(f"/api/cases/{cid}/entities/{media['id']}")
    assert res.status_code == 200, res.text
    assert not folder.exists()
    groups = client.get(f"/api/cases/{cid}/trash").json()["groups"]
    restored = client.post(f"/api/cases/{cid}/trash/{groups[0]['id']}/restore")
    assert restored.status_code == 200, restored.text
    assert folder.is_dir() and osa.scene_of(client, cid, path)["osa"][0]["id"] == osa.EVENT


def test_renaming_the_work_moves_its_kept_pictures(client, offline):
    cid = _case(client)
    footage, picture = osa.png((200, 10, 10)), osa.png((10, 200, 10), (20, 20))
    doc = osa.document([_picture_event(osa.sha(picture))], [osa.source(digest=osa.sha(footage), filename="f.png")])
    token = osa.stage_file(client, cid, osa.package(doc, {osa.sha(footage): footage, osa.sha(picture): picture})).json()["token"]
    path = osa.commit(client, cid, token, [osa.EVENT])["landed"][0]["video"]
    case = Case.open(cid)
    work = case.find_entity(attr="spec", value=f".inspect/{client.get(f'/api/cases/{cid}/inspect/work', params={'path': path}).json()['work']['name']}.json")
    res = client.patch(f"/api/cases/{cid}/entities/{work['id']}", json={"label": "Renamed work"})
    assert res.status_code == 200, res.text
    assert Case.open(cid).resolve_inside(".inspect/Renamed work.osa").is_dir()
    card_draft = osa.scene_of(client, cid, path)["id"]
    client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": card_draft})
    card = client.get(f"/api/cases/{cid}/geolocating/gathered").json()["osa"][0]
    assert card["pictures"][0]["path"].startswith(".inspect/Renamed work.osa/")


def test_two_events_on_one_downloaded_footage_both_land_on_it(client, monkeypatch):
    cid = _case(client)
    data = osa.png((70, 70, 70))
    second = osa.event(id="5a1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f71", title="Second place in the same clip")
    doc = osa.document([osa.event(), second], [osa.source(links=["https://t.me/channel/88"])])

    def fake_fetch(case, url, **asked):
        target = asked["stage"] / "88.png"
        target.write_bytes(data)
        return {"staged": media_engine.stage_descriptor(target, {"type": "download", "url": url})}

    monkeypatch.setattr(media_engine, "fetch_url", fake_fetch)
    monkeypatch.setattr(osaimport, "resolve", _resolve)
    token, _ = osa.stage(client, cid, doc)
    job = client.post(f"/api/cases/{cid}/osa-imports/{token}/fetch", json={"source": osa.SOURCE, "url": "https://t.me/channel/88"})
    rows = _job(client, job.json()["job_id"])["preview"]["events"]
    assert [row["ready"] for row in rows] == [True, True]
    done = osa.commit(client, cid, token, [row["id"] for row in rows])
    assert done["left"] == [] and len({one["video"] for one in done["landed"]}) == 1
    # one picture is one place: the second event's leads join the first's scene
    [scene] = osa.scenes_of(client, cid, done["landed"][0]["video"])
    assert [r["id"] for r in scene["osa"]] == [osa.EVENT, second["id"]]
    assert [lead["n"] for lead in scene["leads"]] == list(range(1, 9))


# -- a video: its moments, and the whole of it ---------------------------------------------


needs_ffmpeg = pytest.mark.skipif(not media_engine.ffmpeg_available(), reason="ffmpeg not installed")


def _clip(client, cid, tmp_path, name="clip.mp4"):
    import subprocess

    path = tmp_path / name
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=64x48:r=10:d=4",
         "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )
    data = path.read_bytes()
    with path.open("rb") as fh:
        res = client.post(f"/api/cases/{cid}/media/upload", files={"file": (name, fh, "video/mp4")})
    assert res.status_code == 200, res.text
    return res.json()["item"]["path"], osa.sha(data)


@needs_ffmpeg
def test_an_event_names_the_moments_of_a_video_it_is_about(client, offline, tmp_path):
    cid = _case(client)
    video, digest = _clip(client, cid, tmp_path)
    cited = [{"id": osa.SOURCE, "role": "direct", "azimut:moments": [{"start": 1.0, "end": 2.0}, {"start": 3.0, "end": None}]}]
    [landed] = osa.bring(client, cid, osa.document([osa.event(sources=cited)], [osa.source(digest=digest, mime="video/mp4")]))["landed"]
    assert landed["outcome"] == "new"
    scene = osa.scene_of(client, cid, video)
    assert (scene["start"], scene["end"], scene["more"]) == (1.0, 2.0, [{"start": 3.0, "end": None}])

    # a later version moves the passage, and the scene it made follows while nobody retimed it
    moved = [{"id": osa.SOURCE, "role": "direct", "azimut:moments": [{"start": 1.5, "end": 2.5}]}]
    later = osa.event(sources=moved, updated_at="2026-12-01T00:00:00Z")
    osa.bring(client, cid, osa.document([later], [osa.source(digest=digest, mime="video/mp4")]))
    scene = osa.scene_of(client, cid, video)
    assert (scene["start"], scene["end"], scene.get("more")) == (1.5, 2.5, None)


@needs_ffmpeg
def test_an_event_about_the_whole_of_a_video_cut_into_passages_is_left_out(client, offline, tmp_path):
    cid = _case(client)
    video, digest = _clip(client, cid, tmp_path)
    assert client.post(f"/api/cases/{cid}/scenes/mark", json={"path": video, "start": 1.0, "end": 2.0}).status_code == 200
    _t, preview = osa.stage(client, cid, osa.document([osa.event()], [osa.source(digest=digest, mime="video/mp4")]))
    [row] = preview["events"]
    assert (row["outcome"], row["ready"]) == ("passages", False)
    assert row["reason"] == "Its video holds passages, so the whole of it is not one place"


@needs_ffmpeg
def test_a_time_on_a_video_marked_whole_lands_on_its_whole_scene(client, offline, tmp_path):
    cid = _case(client)
    video, digest = _clip(client, cid, tmp_path)
    whole = client.post(f"/api/cases/{cid}/scenes/mark", json={"path": video, "label": "Convoy"}).json()["scene"]
    cited = [{"id": osa.SOURCE, "role": "direct", "azimut:moments": [{"start": 1.0, "end": 2.0}]}]
    [landed] = osa.bring(client, cid, osa.document([osa.event(sources=cited)], [osa.source(digest=digest, mime="video/mp4")]))["landed"]
    assert (landed["outcome"], landed["scene"]) == ("added", whole["id"])
    [scene] = osa.scenes_of(client, cid, video)
    assert (scene["start"], scene["label"]) == (None, "Convoy")


def _cards(client, cid, video, scene_id):
    assert client.put(f"/api/cases/{cid}/geolocating", json={"video": video, "draft": scene_id}).status_code == 200
    return client.get(f"/api/cases/{cid}/geolocating/gathered").json()["osa"]


@needs_ffmpeg
def test_the_seconds_their_frames_show_reach_the_pill_and_the_landing(client, offline, tmp_path):
    """`azimut:frames` on the footage's citation: the seconds whose frames their proof shows,
    ascending, once each, to the millisecond, what is no second left out. They say where to
    look, never a cut: the scene is still the whole clip."""
    cid = _case(client)
    video, digest = _clip(client, cid, tmp_path)
    cited = [{"id": osa.SOURCE, "role": "direct", "azimut:frames": [2.65, 1.2, 1.2, 2.6504, -1, "3", True, None]}]
    doc = osa.document([osa.event(sources=cited)], [osa.source(digest=digest, mime="video/mp4")])
    [landed] = osa.bring(client, cid, doc)["landed"]
    assert (landed["outcome"], landed["video"], landed["at"]) == ("new", video, 1.2)
    assert list(landed) == ["event", "outcome", "video", "scene", "at", "leads"]
    scene = osa.scene_of(client, cid, video)
    assert (scene["start"], scene["end"]) == (None, None)
    [card] = _cards(client, cid, video, scene["id"])
    assert card["frames"] == [1.2, 2.65]
    # kept word for word on the scene, so the same document again is no update
    record = scene["osa"][0]
    assert record["event"]["sources"] == cited and "frames" not in record
    _token, preview = osa.stage(client, cid, doc)
    assert preview["events"][0]["outcome"] == "unchanged"

    # a later version looks elsewhere: the landing and the pill follow
    later = osa.event(sources=[{"id": osa.SOURCE, "role": "direct", "azimut:frames": [3.5]}], updated_at="2026-12-01T00:00:00Z")
    [again] = osa.bring(client, cid, osa.document([later], [osa.source(digest=digest, mime="video/mp4")]))["landed"]
    assert (again["outcome"], again["at"]) == ("update", 3.5)
    assert _cards(client, cid, video, scene["id"])[0]["frames"] == [3.5]


@needs_ffmpeg
def test_frames_are_read_only_on_the_footage_and_never_on_a_picture(client, offline, tmp_path):
    """Seconds named on another source than the footage are no seconds of the scene's video,
    and a picture has none: the pill answers an empty list, and the landing no `at`."""
    cid = _case(client)
    video, digest = _clip(client, cid, tmp_path)
    other = "00000000-0000-4000-8000-00000000abcd"
    cited = [{"id": osa.SOURCE, "role": "direct"}, {"id": other, "azimut:frames": [1.0]}]
    sources = [osa.source(digest=digest, mime="video/mp4"), osa.source(ident=other, links=["https://t.me/x/1"])]
    [landed] = osa.bring(client, cid, osa.document([osa.event(sources=cited)], sources))["landed"]
    assert landed["video"] == video and "at" not in landed
    assert _cards(client, cid, video, landed["scene"])[0]["frames"] == []

    path, photo = _photo(client, cid)
    named = [{"id": osa.SOURCE, "role": "direct", "azimut:frames": [1.0]}]
    ev = osa.event(id="00000000-0000-4000-8000-00000000beef", sources=named)
    [pictured] = osa.bring(client, cid, osa.document([ev], [osa.source(digest=photo)]))["landed"]
    assert pictured["video"] == path and "at" not in pictured
    assert _cards(client, cid, path, pictured["scene"])[0]["frames"] == []


def test_azimuts_own_points_read_back_as_a_camera_and_places_concluded_on(client, offline):
    """What Azimut's export writes for a proof's further points (`azimut:points`): the
    point of view of a proof with no footage to cite is a camera, the others are places
    the proof concludes on beside the first."""
    cid = _case(client)
    path, digest = _photo(client, cid)
    ev = osa.event()
    ev["proof"] = {"azimut:points": [{"lat": 1.0, "lng": 1.0}]}  # not where the export writes them
    ev["azimut:points"] = [{"lat": 48.54, "lng": 35.07}, {"lat": 48.52, "lng": 35.05, "pov": True},
                           {"lat": 48.53, "lng": 35.06, "label": "impact 2"}]
    osa.bring(client, cid, osa.document([ev], [osa.source(digest=digest)]))
    leads = osa.scene_of(client, cid, path)["leads"]
    assert [(lead["role"], lead["osa"]["key"], lead.get("label")) for lead in leads] == [
        ("location", "location", None),
        ("location", "location#1", None),
        ("camera", "camera#1", None),
        ("location", "location:impact 2", "impact 2"),
    ]


# -- what a fetch of their picture may reach ---------------------------------------------


def _hops(answers):
    """A transport answering each request in turn, and keeping what it was asked."""
    asked = []

    def handle(request):
        asked.append(request)
        return answers.pop(0)

    import httpx
    return httpx.MockTransport(handle), asked


def test_a_fetch_connects_to_the_address_it_checked_and_keeps_the_name(monkeypatch):
    import httpx
    monkeypatch.setattr(osaimport, "resolve", _resolve)
    transport, asked = _hops([httpx.Response(200, content=b"bytes")])
    assert osaimport.fetch_public("https://images.example/match.png", 100, transport=transport) == b"bytes"
    [request] = asked
    assert request.url.host == "93.184.216.34" and request.headers["host"] == "images.example"
    assert request.extensions["sni_hostname"] == "images.example"


@pytest.mark.parametrize(("location", "said"), [
    ("http://127.0.0.1:8477/secret.png", "on this machine or its network"),
    ("http://127.1:8477/secret.png", "does not read"),  # a short spelling reads on no system
])
def test_a_redirect_to_this_machine_is_refused_before_it_is_followed(monkeypatch, location, said):
    import httpx
    monkeypatch.setattr(osaimport, "resolve", _resolve)
    transport, asked = _hops([httpx.Response(302, headers={"location": location})])
    with pytest.raises(CaseError, match=said):
        osaimport.fetch_public("https://images.example/match.png", 100, transport=transport)
    assert len(asked) == 1  # the loopback was never asked


def test_a_fetch_refuses_a_picture_over_its_limit_and_too_many_redirects(monkeypatch):
    import httpx
    monkeypatch.setattr(osaimport, "resolve", _resolve)
    transport, _ = _hops([httpx.Response(200, content=b"x" * 101)])
    with pytest.raises(CaseError, match="over"):
        osaimport.fetch_public("https://images.example/big.png", 100, transport=transport)
    loop = [httpx.Response(302, headers={"location": "/again"}) for _ in range(osaimport.MAX_HOPS + 1)]
    transport, _ = _hops(loop)
    with pytest.raises(CaseError, match="too many"):
        osaimport.fetch_public("https://images.example/a", 100, transport=transport)


def test_footage_is_never_downloaded_from_this_machine_or_its_network(client, offline):
    cid = _case(client)
    doc = osa.document([osa.event()], [osa.source(links=["http://127.0.0.1:8477/clip.mp4"])])
    token, _ = osa.stage(client, cid, doc)
    res = client.post(f"/api/cases/{cid}/osa-imports/{token}/fetch", json={"source": osa.SOURCE, "url": "http://127.0.0.1:8477/clip.mp4"})
    assert res.status_code == 400 and "on this machine or its network" in res.json()["detail"]


# -- a document that is not what it says, from a file or an agent ---------------------------


def _staging(cid):
    return list((Case.open(cid).subdir("media") / proofimport.STAGING_PARENT).glob("*/import.json"))


def test_a_field_shaped_as_nothing_osa_writes_is_read_around_never_a_crash(client, offline):
    cid = _case(client)
    _path, digest = _photo(client, cid)
    odd = osa.event(sources=[{"id": osa.SOURCE, "role": ["direct"]}])
    other = osa.event(id="5a1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f71", proof={"points": "everywhere"}, location={"lat": 1, "lng": 2, "confidence": ["x"]})
    _t, preview = osa.stage(client, cid, osa.document([odd, other], [osa.source(digest=digest)]))
    assert [row["outcome"] for row in preview["events"]] == ["new", "new"]


def test_a_document_nested_too_deeply_is_refused_and_leaves_nothing(client):
    cid = _case(client)
    deep = '{"$schema": "' + osa.SCHEMA_05 + '", "events": [' + "[" * 100_000 + "]" * 100_000 + '], "sources": []}'
    res = client.post(f"/api/cases/{cid}/osa-imports", content=deep, headers={"content-type": "application/json"})
    assert res.status_code == 400 and res.json()["detail"]
    assert _staging(cid) == []


def _corrupt(data: bytes, member: str) -> bytes:
    """A package whose member's compressed bytes were damaged on the way."""
    import zipfile
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        info = archive.getinfo(member)
    start = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
    raw = bytearray(data)
    for at in range(start + 2, start + min(info.compress_size, 40)):
        raw[at] ^= 0xFF
    return bytes(raw)


def _deflated(doc, files):
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("document.osa.json", json.dumps(doc) + " " * 4000)
        for name, data in files.items():
            archive.writestr(f"files/{name}", data)
    return buf.getvalue()


def test_a_damaged_package_is_refused_with_a_sentence_and_leaves_nothing(client):
    cid = _case(client)
    doc = osa.document([osa.event()], [osa.source(digest="c" * 64)])
    res = osa.stage_file(client, cid, _corrupt(_deflated(doc, {}), "document.osa.json"))
    assert res.status_code == 400 and res.json()["detail"] == "that package cannot be read"
    assert _staging(cid) == []
    res = osa.stage_file(client, cid, b"PK\x03\x04" + bytes(64))
    assert res.status_code == 400 and _staging(cid) == []


# -- one event at a time, all of it or nothing of it -----------------------------------------


def test_an_event_that_fails_to_land_leaves_no_scene_and_the_others_still_land(client, offline, monkeypatch):
    cid = _case(client)
    first, first_digest = _photo(client, cid, (1, 1, 1), name="a.png")
    second, second_digest = _photo(client, cid, (2, 2, 2), name="b.png")
    one = osa.event(sources=[{"id": "00000000-0000-4000-8000-000000000001", "role": "direct"}])
    two = osa.event(id="5a1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f71", sources=[{"id": "00000000-0000-4000-8000-000000000002", "role": "direct"}])
    sources = [osa.source(ident="00000000-0000-4000-8000-000000000001", digest=first_digest),
               osa.source(ident="00000000-0000-4000-8000-000000000002", digest=second_digest)]
    real = osaimport._arrive

    def fails_first(scene, event, record):
        if event.id == osa.EVENT:
            raise RuntimeError("disk gone")
        return real(scene, event, record)

    monkeypatch.setattr(osaimport, "_arrive", fails_first)
    token, _ = osa.stage(client, cid, osa.document([one, two], sources))
    done = osa.commit(client, cid, token, [osa.EVENT, two["id"]])
    assert done["left"] == [{"event": osa.EVENT, "reason": "It could not be landed", "links": []}]
    assert [one["video"] for one in done["landed"]] == [second]
    # the scene made for the event that failed went with it, and the work it made too
    assert client.get(f"/api/cases/{cid}/inspect/work", params={"path": first}).json()["work"] is None
    assert not [e for e in graph_read.entities(cid) if e["type"] == "inspect-session" and e["label"] == "a"]
    assert _staging(cid) == []


def test_an_event_that_fails_after_filing_its_footage_says_the_footage_stays(client, offline, monkeypatch):
    cid = _case(client)
    footage = osa.png((44, 44, 44))
    doc = osa.document([osa.event()], [osa.source(digest=osa.sha(footage), filename="kept.png")])
    token = osa.stage_file(client, cid, osa.package(doc, {osa.sha(footage): footage})).json()["token"]

    def fails(scene, event, record):
        raise RuntimeError("disk gone")

    monkeypatch.setattr(osaimport, "_arrive", fails)
    done = osa.commit(client, cid, token, [osa.EVENT])
    assert done["left"] == [{"event": osa.EVENT, "reason": "It could not be landed; its footage stays in Media", "links": []}]
    assert [e["attrs"]["path"] for e in graph_read.entities(cid) if e["type"] == "media"] == ["media/kept.png"]
    assert client.get(f"/api/cases/{cid}/inspect/work", params={"path": "media/kept.png"}).json()["work"] is None


def test_an_event_its_scene_cannot_hold_is_left_out_and_its_scene_goes(client, offline, monkeypatch):
    cid = _case(client)
    path, digest = _photo(client, cid)
    monkeypatch.setattr(inspectwork, "MAX_SPEC_BYTES", 600)
    token, _ = osa.stage(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    done = osa.commit(client, cid, token, [osa.EVENT])
    assert done["landed"] == [] and done["left"][0]["reason"] == "That is too large to save"
    assert osa.scenes_of(client, cid, path) == []


def test_a_picture_that_does_not_decode_is_left_out_and_the_event_lands(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    broken = b"\x89PNG\r\n\x1a\n" + bytes(40)
    ev = osa.event()
    ev["proof"]["media"] = [{"sha256": osa.sha(broken), "mime": "image/png"}]
    token = osa.stage_file(client, cid, osa.package(osa.document([ev], [osa.source(digest=digest)]), {osa.sha(broken): broken})).json()["token"]
    [landed] = osa.commit(client, cid, token, [osa.EVENT])["landed"]
    assert landed["outcome"] == "new"
    assert osa.scene_of(client, cid, path)["osa"][0]["pictures"] == [None]


# -- Azimut's own export, read back ------------------------------------------------------------

#: A package Azimut's OSA export wrote (the `osa-export` branch, `GET /osa/package`): a clip,
#: a frame of it and a Sentinel-2 pass laid out in a proof stating 1–2 s of the clip, its
#: conclusion and a camera on a rooftop.
EXPORTED = Path(__file__).parent / "fixtures" / "osa-export-harbour.osa.zip"


def _exported(change=None) -> bytes:
    """The exported package, its document changed by ``change`` and its files as written."""
    import zipfile
    with zipfile.ZipFile(EXPORTED) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    doc = json.loads(files.pop("document.osa.json"))
    if change:
        change(doc["events"][0])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.writestr("document.osa.json", json.dumps(doc))
        for name, data in files.items():
            archive.writestr(name, data)
    return buf.getvalue()


def test_azimuts_own_export_lands_on_its_clip_at_its_moments(client, offline):
    cid = _case(client)
    res = osa.stage_file(client, cid, EXPORTED.read_bytes(), name="Harbour strike.osa.zip")
    assert res.status_code == 200, res.text
    [row] = res.json()["preview"]["events"]
    assert (row["outcome"], row["footage"]["kind"], row["footage"]["title"]) == ("new", "video", "clip.mp4")
    [landed] = osa.commit(client, cid, res.json()["token"], [row["id"]])["landed"]
    assert landed["video"] == "media/clip.mp4"
    scene = osa.scene_of(client, cid, landed["video"], row["id"])
    assert (scene["start"], scene["end"], scene["label"]) == (1.0, 2.0, "Harbour strike")
    assert [(lead["role"], lead.get("label")) for lead in scene["leads"]] == [("location", None), ("camera", "rooftop")]
    assert scene["osa"][0]["pictures"][0]  # the proof's picture, kept
    # the orbital pass is no footage, and nothing files it
    assert [e["attrs"]["path"] for e in graph_read.entities(cid) if e["type"] == "media"] == ["media/clip.mp4"]


def _capture_first(ev):
    ev["sources"].reverse()


def _no_moments(ev):
    _capture_first(ev)
    for cited in ev["sources"]:
        cited.pop("azimut:moments", None)


def _no_time(ev):
    _no_moments(ev)
    ev.pop("time", None)


def _no_camera(ev):
    _no_time(ev)
    ev["proof"].pop("points", None)


@pytest.mark.parametrize("change", [_capture_first, _no_moments, _no_time, _no_camera])
def test_the_footage_is_what_the_event_says_was_filmed_never_the_orbital_pass(client, offline, change):
    """The clip is found by its moments, then by the observed time naming it, then by the
    camera standing for it; the Sentinel-2 pass cited first is never taken for footage."""
    cid = _case(client)
    res = osa.stage_file(client, cid, _exported(change))
    assert res.status_code == 200, res.text
    [row] = res.json()["preview"]["events"]
    assert row["footage"]["title"] == "clip.mp4"



# -- keys a re-import finds each point by ----------------------------------------------------


def _candidates(*points):
    ev = osa.event()
    ev["proof"] = {"points": [{"lat": lat, "lng": lng, "role": "candidate", **({"label": label} if label else {})}
                              for lat, lng, label in points]}
    return ev


def _by_place(scene):
    return {(lead["lat"], lead["lon"]): lead for lead in scene["leads"] if lead.get("role") == "candidate"}


def test_two_names_alike_for_48_characters_and_a_name_like_a_rank_stay_apart(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    long = "Zone of the northern industrial estate beyond the river, sector "
    first = _candidates((10.0, 10.0, long + "A"), (20.0, 20.0, long + "B"), (30.0, 30.0, "1"), (40.0, 40.0, None))
    src = [osa.source(digest=digest)]
    osa.bring(client, cid, osa.document([first], src))
    keys = [lead["osa"]["key"] for lead in osa.scene_of(client, cid, path)["leads"]]
    assert len(set(keys)) == len(keys) == 5
    assert "candidate:1" in keys and "candidate#1" in keys

    # their new version moves zone B alone: zone A stays where it was
    second = _candidates((10.0, 10.0, long + "A"), (21.0, 21.0, long + "B"), (30.0, 30.0, "1"), (40.0, 40.0, None))
    second["updated_at"] = "2026-11-06T00:00:00Z"
    osa.bring(client, cid, osa.document([second], src))
    places = _by_place(osa.scene_of(client, cid, path))
    assert set(places) == {(10.0, 10.0), (21.0, 21.0), (30.0, 30.0), (40.0, 40.0)}


def test_a_candidate_taken_out_leaves_the_other_where_it_is(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    src = [osa.source(digest=digest)]
    osa.bring(client, cid, osa.document([_candidates((10.0, 10.0, None), (20.0, 20.0, None))], src))
    scene = osa.scene_of(client, cid, path)
    first = _by_place(scene)[(10.0, 10.0)]
    client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": scene["id"]})
    client.patch(f"/api/cases/{cid}/geolocating/leads/{first['id']}", json={"lat": 11.0, "lon": 11.0})
    untouched = _by_place(osa.scene_of(client, cid, path))[(20.0, 20.0)]

    # their new version drops the first candidate: the second stays its own lead, untouched
    later = _candidates((20.0, 20.0, None))
    later["updated_at"] = "2026-11-06T00:00:00Z"
    osa.bring(client, cid, osa.document([later], src))
    places = _by_place(osa.scene_of(client, cid, path))
    assert set(places) == {(11.0, 11.0), (20.0, 20.0)}
    assert places[(20.0, 20.0)]["id"] == untouched["id"] and places[(20.0, 20.0)]["n"] == untouched["n"]



def test_a_linked_picture_with_other_bytes_than_their_proof_names_is_refused(client, monkeypatch, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    picture = osa.png((0, 0, 250), (30, 30))
    doc = osa.document([_picture_event(osa.sha(picture), url="https://images.example/match.png")], [osa.source(digest=digest)])
    osa.bring(client, cid, doc)
    draft = osa.scene_of(client, cid, path)["id"]
    monkeypatch.setattr(osaimport, "fetch_public", lambda url, limit: osa.png((250, 0, 0), (30, 30)))
    res = client.post(f"/api/cases/{cid}/scenes/{draft}/osa-pictures", json={"video": path, "event": osa.EVENT, "at": 0})
    assert res.status_code == 409
    assert res.json()["detail"] == "that address serves another picture than the one their proof names"
    assert osa.scene_of(client, cid, path)["osa"][0]["pictures"] == [None]



def test_the_place_its_own_authors_ruled_out_says_so_on_its_lead(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    refuted = osa.event(location={"lat": 48.5, "lng": 35.0, "confidence": "refuted"})
    osa.bring(client, cid, osa.document([refuted], [osa.source(digest=digest)]))
    queue = client.get(f"/api/cases/{cid}/scenes/queue").json()
    [row] = [s for f in queue["files"] for s in f["scenes"]]
    assert [lead.get("refuted", False) for lead in row["leads"]] == [True, False, False, False]


EPS = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 10 10\nnewpath 0 0 moveto 10 10 lineto stroke\nshowpage\n%%EOF\n"


def test_a_picture_is_decoded_only_as_a_format_kept_never_handed_to_another_decoder(client, offline):
    from PIL import UnidentifiedImageError
    with pytest.raises(UnidentifiedImageError):
        proofimport.published_asset(EPS)
    cid = _case(client)
    path, digest = _photo(client, cid)
    ev = osa.event()
    ev["proof"]["media"] = [{"sha256": osa.sha(EPS), "mime": "image/png"}]
    token = osa.stage_file(client, cid, osa.package(osa.document([ev], [osa.source(digest=digest)]), {osa.sha(EPS): EPS})).json()["token"]
    osa.commit(client, cid, token, [osa.EVENT])
    assert osa.scene_of(client, cid, path)["osa"][0]["pictures"] == [None]



def test_a_new_change_date_alone_changes_nothing_and_a_06_event_without_one_updates(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    src = [osa.source(digest=digest)]
    osa.bring(client, cid, osa.document([osa.event()], src))
    # Azimut's own export moves updated_at with anything in the case: the event said nothing new
    _t, preview = osa.stage(client, cid, osa.document([osa.event(updated_at="2026-12-24T00:00:00Z")], src))
    assert preview["events"][0]["outcome"] == "unchanged"

    # a 0.6 producer that publishes no change date, its event changed
    moved = osa.event(updated_at=None, location={"lat": 40.0, "lng": 30.0})
    _t, preview = osa.stage(client, cid, osa.document([moved], src, schema=osa.SCHEMA_06))
    assert preview["events"][0]["outcome"] == "update"
    osa.bring(client, cid, osa.document([moved], src, schema=osa.SCHEMA_06))
    lead = _leads(osa.scene_of(client, cid, path))["location"]
    assert (lead["lat"], lead["lon"]) == (40.0, 30.0)



def test_an_event_whose_scene_the_analyst_deleted_comes_back_only_when_ticked(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    doc = osa.document([osa.event()], [osa.source(digest=digest)])
    osa.bring(client, cid, doc)
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]["spec"]
    assert client.put(f"/api/cases/{cid}/inspect/work", json={"path": path, "spec": {**work, "scenes": []}}).status_code == 200
    stored = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]["spec"]
    assert stored["osa_deleted"] == [osa.EVENT]

    token, preview = osa.stage(client, cid, doc)
    [row] = preview["events"]
    assert (row["ready"], row["ticked"], row["reason"]) == (True, False, "You deleted it")
    # pressed anyway, it lands again
    [landed] = osa.commit(client, cid, token, [osa.EVENT])["landed"]
    assert landed["outcome"] == "new"



def test_an_event_whose_proof_was_deleted_with_its_scene_comes_back_only_when_ticked(client, offline):
    """Geo Proof's delete with its scene does what a save without the scene does: the work
    remembers the event as deleted and lets go of the pictures only that scene kept, so a
    program sending it again finds it offered unticked, landing only when pressed."""
    cid = _case(client)
    footage, picture = osa.png((200, 10, 10), (64, 48)), osa.png((10, 200, 10), (40, 30))
    doc = osa.document([_picture_event(osa.sha(picture))], [osa.source(digest=osa.sha(footage), filename="1234.png")])
    package = osa.package(doc, {f"{osa.sha(footage)}.png": footage, osa.sha(picture): picture})
    token = osa.stage_file(client, cid, package).json()["token"]
    [landed] = osa.commit(client, cid, token, [osa.EVENT])["landed"]
    path, draft = landed["video"], landed["scene"]
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]
    [name] = osa.scene_of(client, cid, path)["osa"][0]["pictures"]
    kept = Case.open(cid).resolve_inside(f".inspect/{work['name']}.osa/{name}")
    assert kept.is_file()
    res = client.post(f"/api/cases/{cid}/proofs", json={
        "title": "Taken up", "spec": {"panels": [{"id": "p0", "src": path, "natural": [64, 48]}],
                                      "scene": {"video": path, "draft": draft}},
        "png_base64": base64.b64encode(osa.png((10, 120, 60))).decode(),
    })
    assert res.status_code == 200, res.text

    deleted = client.delete(f"/api/cases/{cid}/proofs/Taken up", params={"scene": "drop"})
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["dropped"] == [draft]
    assert not kept.exists()

    staged = osa.stage_file(client, cid, package).json()
    token, [row] = staged["token"], staged["preview"]["events"]
    assert (row["ready"], row["ticked"], row["reason"]) == (True, False, "You deleted it")
    # pressed anyway, it lands again
    [again] = osa.commit(client, cid, token, [osa.EVENT])["landed"]
    assert again["outcome"] == "new"


def test_scenes_a_failed_delete_puts_back_keep_their_events(client, offline):
    """A delete that fails puts its scenes back as they were: their events are on a scene
    again, so sending one finds it there, never "You deleted it"."""
    cid = _case(client)
    path, digest = _photo(client, cid)
    doc = osa.document([osa.event()], [osa.source(digest=digest)])
    osa.bring(client, cid, doc)
    draft = osa.scene_of(client, cid, path)["id"]
    case = Case.open(cid)
    taken = inspectwork.remove_scenes(case, {draft}, by_analyst=True)
    inspectwork.put_back_scenes(case, taken)
    assert [scene["id"] for scene in inspectwork.find_work(case, path)["spec"]["scenes"]] == [draft]

    _t, preview = osa.stage(client, cid, doc)
    [row] = preview["events"]
    assert (row["outcome"], row["reason"]) == ("unchanged", "Already imported")


def test_one_event_committed_by_two_programs_at_once_lands_once(client, offline):
    """Two programs each staged the event and planned it new; the first lands it, and the
    second, landing on the plan it made before, hears it was imported and adds nothing."""
    cid = _case(client)
    path, digest = _photo(client, cid)
    doc = osa.document([osa.event()], [osa.source(digest=digest)])
    first, _ = osa.stage(client, cid, doc)
    second, _ = osa.stage(client, cid, doc)
    case = Case.open(cid)
    document, draft, plans = osaimport._plan(case, second)
    [stale] = plans
    assert stale.row["outcome"] == "new"
    osa.commit(client, cid, first, [osa.EVENT])
    [landed] = osa.scenes_of(client, cid, path)
    with pytest.raises(CaseError, match="already imported"):
        osaimport._land_new(case, second, draft, stale, document)
    [scene] = osa.scenes_of(client, cid, path)
    assert [record["id"] for record in scene["osa"]] == [osa.EVENT]
    assert scene["leads"] == landed["leads"]


def test_a_landing_held_mid_write_makes_the_other_wait_and_find_it_imported(client, offline, monkeypatch):
    """The case's lock is held from the last look to the write: a second landing on a stale
    plan, arriving while the first has made its scene and not yet written the event, waits,
    then finds the event there, and neither takes the other's scene away."""
    cid = _case(client)
    path, digest = _photo(client, cid)
    doc = osa.document([osa.event()], [osa.source(digest=digest)])
    first, _ = osa.stage(client, cid, doc)
    second, _ = osa.stage(client, cid, doc)
    case = Case.open(cid)
    document, draft, [stale] = osaimport._plan(case, second)
    entered, release = threading.Event(), threading.Event()
    real = osaimport._write_pictures

    def held(case, rel, prepared):
        entered.set()  # the first has made its scene and not yet written the event on it
        release.wait(10)
        return real(case, rel, prepared)

    monkeypatch.setattr(osaimport, "_write_pictures", held)
    answers = {}
    landing = threading.Thread(target=lambda: answers.update(first=osaimport.commit(case, first, [osa.EVENT])))
    landing.start()
    assert entered.wait(10)

    def late():
        try:
            osaimport._land_new(case, second, draft, stale, document)
        except CaseError as exc:
            answers["second"] = str(exc)

    other = threading.Thread(target=late)
    other.start()
    other.join(0.5)
    assert other.is_alive()  # it waits on the lock the first holds while it writes
    release.set()
    landing.join(10)
    other.join(10)
    assert [one["outcome"] for one in answers["first"]["landed"]] == ["new"]
    assert answers["second"] == "already imported"
    [scene] = osa.scenes_of(client, cid, path)
    assert [record["id"] for record in scene["osa"]] == [osa.EVENT]


def test_of_two_updates_at_once_the_later_is_refused_rather_than_laid_over(client, offline):
    """Two programs planned an update against the same record: the first lands, and the
    second, older one is refused, so the record keeps the newer and its lead follows it."""
    cid = _case(client)
    path, digest = _photo(client, cid)
    src = [osa.source(digest=digest)]
    osa.bring(client, cid, osa.document([osa.event(updated_at="2026-12-01T00:00:00Z")], src))
    newer = osa.document([osa.event(updated_at="2026-12-20T00:00:00Z", location={"lat": 40.0, "lng": 30.0})], src)
    older = osa.document([osa.event(updated_at="2026-12-10T00:00:00Z", location={"lat": 41.0, "lng": 31.0})], src)
    first, _ = osa.stage(client, cid, newer)
    second, _ = osa.stage(client, cid, older)
    case = Case.open(cid)
    document, draft, [stale] = osaimport._plan(case, second)
    assert stale.row["outcome"] == "update"
    osa.commit(client, cid, first, [osa.EVENT])
    with pytest.raises(CaseError, match="changed while it was landing"):
        osaimport._land_update(case, second, draft, stale, document)
    scene = osa.scene_of(client, cid, path)
    assert scene["osa"][0]["updated_at"] == "2026-12-20T00:00:00Z"
    lead = _leads(scene)["location"]
    assert (lead["lat"], lead["lon"]) == (40.0, 30.0)
    # sent again, it is planned against what is there: older than the record, left alone
    _t, preview = osa.stage(client, cid, older)
    assert preview["events"][0]["outcome"] != "update"


# -- a case's own proof, brought back ---------------------------------------------------------


def _proof_exported(client, cid, photo):
    """A proof laying out this photo, exported alone as Geo Proof's Export OSA does."""
    assert client.put("/api/settings/prefs", json={"signature_handle": "@analyst"}).status_code == 200
    res = client.post(f"/api/cases/{cid}/proofs", json={
        "title": "Depot", "spec": {"panels": [{"id": "p0", "src": photo, "natural": [80, 60]}],
                                   "coordsText": "48.5123, 35.0456"},
        "png_base64": base64.b64encode(osa.png((200, 100, 50))).decode(),
    })
    assert res.status_code == 200, res.text
    exported = client.get(f"/api/cases/{cid}/osa", params={"proof": "Depot"})
    assert exported.status_code == 200, exported.text
    return exported.json()


def test_a_proof_brought_back_into_its_own_case_lands_nothing_and_another_case_copies_it(client, offline):
    cid = _case(client)
    path, _digest = _photo(client, cid)
    document = _proof_exported(client, cid, path)
    token, preview = osa.stage(client, cid, document)
    [row] = preview["events"]
    assert (row["outcome"], row["ready"], row["ticked"]) == ("own", False, False)
    assert row["reason"] == "Already a proof in this case"
    # asked for anyway, it is left out with the same reason, and no scene or lead appears
    done = osa.commit(client, cid, token, [row["id"]])
    assert done == {"landed": [], "left": [{"event": row["id"], "reason": "Already a proof in this case", "links": []}]}
    assert osa.scenes_of(client, cid, path) == []

    # a case that never exported owns no event, and importing gives it no OSA id
    other = _case(client, "Other")
    copied, _same = _photo(client, other)
    token, preview = osa.stage(client, other, document)
    assert (preview["events"][0]["outcome"], preview["events"][0]["ready"]) == ("new", True)
    [landed] = osa.commit(client, other, token, [row["id"]])["landed"]
    assert landed["video"] == copied
    assert Case.open(other).osa_id() is None


def test_an_agent_hears_of_an_id_not_in_its_import_and_may_send_any_json_type(client, offline):
    cid = _case(client)
    _path, digest = _photo(client, cid)
    doc = osa.document([osa.event()], [osa.source(digest=digest)])
    res = client.post(f"/api/cases/{cid}/osa-imports", content=json.dumps(doc),
                      headers={"content-type": "application/vnd.osa+json; charset=utf-8"})
    assert res.status_code == 200, res.text
    stray = "00000000-0000-4000-8000-0000000000ff"
    done = osa.commit(client, cid, res.json()["token"], [osa.EVENT, stray])
    assert [one["event"] for one in done["landed"]] == [osa.EVENT]
    assert done["left"] == [{"event": stray, "reason": "Not in this import", "links": []}]
    assert client.post(f"/api/cases/{cid}/osa-imports", content=b"x", headers={"content-type": "text/plain"}).status_code == 415



def _kept_package(client, cid, color=(200, 10, 10), shade=(10, 200, 10)):
    footage, picture = osa.png(color), osa.png(shade, (20, 20))
    doc = osa.document([_picture_event(osa.sha(picture))], [osa.source(digest=osa.sha(footage), filename="f.png")])
    token = osa.stage_file(client, cid, osa.package(doc, {osa.sha(footage): footage, osa.sha(picture): picture})).json()["token"]
    return osa.commit(client, cid, token, [osa.EVENT])["landed"][0]["video"]


def test_a_merge_carries_only_the_pictures_a_record_still_names(client, offline):
    """One scene in two works: the newer copy, which names no picture, is the one kept, so the
    older copy's picture is named by nothing and stays out of the survivor's folder."""
    cid = _case(client)
    path = _kept_package(client, cid)
    case = Case.open(cid)
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]
    bare = [{k: one[k] for k in ("id", "start", "end", "label")} for one in work["spec"]["scenes"]]
    stray = {**work["spec"], "title": "stray", "updated_at": "2999-01-01T00:00:00.000Z", "scenes": bare}
    case.resolve_inside(".inspect/stray.json").write_text(json.dumps(stray), encoding="utf-8")
    case.add_entity(inspectwork.WORK_TYPE, "stray", attrs={"spec": ".inspect/stray.json"}, by="test")
    found = inspectwork.find_work(case, path)
    assert found["name"] == "stray" and "osa" not in found["spec"]["scenes"][0]
    assert not case.resolve_inside(".inspect/stray.osa").exists()
    assert not case.resolve_inside(f".inspect/{work['name']}.osa").exists()


def test_a_scene_moved_to_a_collage_exported_again_takes_its_pictures(client, offline):
    cid = _case(client)
    path = _kept_package(client, cid)
    again, _ = _photo(client, cid, (9, 9, 9), name="again.png")
    case = Case.open(cid)
    [moved] = inspectwork.move_scenes(case, path, again)
    name = moved["osa"][0]["pictures"][0]
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": again}).json()["work"]
    assert case.resolve_inside(f".inspect/{work['name']}.osa/{name}").is_file()
    client.put(f"/api/cases/{cid}/geolocating", json={"video": again, "draft": moved["id"]})
    card = client.get(f"/api/cases/{cid}/geolocating/gathered").json()["osa"][0]
    assert card["pictures"][0]["path"] == f".inspect/{work['name']}.osa/{name}"


def test_a_join_past_what_one_scene_holds_is_refused(client, offline):
    cid = _case(client)
    path, digest = _photo(client, cid)
    osa.bring(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    work = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]["spec"]
    work["scenes"].append({"id": "sc_other", "start": None, "end": None, "label": "other"})
    client.put(f"/api/cases/{cid}/inspect/work", json={"path": path, "spec": work})
    many = [{"id": f"00000000-0000-4000-8000-{n:012d}"} for n in range(inspectwork.MAX_SCENE_EVENTS)]
    inspectwork.update_scene(Case.open(cid), path, "sc_other", lambda s: s.update(osa=many))
    imported = osa.scene_of(client, cid, path)["id"]
    res = client.post(f"/api/cases/{cid}/scenes/{imported}/join", json={"video": path, "into": "sc_other"})
    assert res.status_code == 400 and "more geolocations than one scene keeps" in res.json()["detail"]


def test_a_lead_is_dropped_whatever_the_imports_beside_it_weigh(client, offline, monkeypatch):
    cid = _case(client)
    path, digest = _photo(client, cid)
    osa.bring(client, cid, osa.document([osa.event()], [osa.source(digest=digest)]))
    client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": osa.scene_of(client, cid, path)["id"]})
    monkeypatch.setattr(inspectwork, "MAX_SPEC_BYTES", 600)
    assert client.post(f"/api/cases/{cid}/geolocating/leads", json={"lat": 1.0, "lon": 2.0}).status_code == 200



@pytest.mark.parametrize(("said", "graphic"), [((True, False), "yes"), ((False, False), "no"), ((False, None), "unknown")])
def test_the_pill_says_whether_their_sources_are_graphic(client, offline, said, graphic):
    cid = _case(client)
    path, digest = _photo(client, cid)
    first = osa.source(ident="00000000-0000-4000-8000-000000000001", digest=digest)
    second = osa.source(ident="00000000-0000-4000-8000-000000000002", links=["https://t.me/c/1"])
    for source, value in zip((first, second), said):
        if value is not None:
            source["graphic"] = value
    ev = osa.event(sources=[{"id": first["id"], "role": "direct"}, {"id": second["id"]}])
    osa.bring(client, cid, osa.document([ev], [first, second]))
    client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": osa.scene_of(client, cid, path)["id"]})
    assert client.get(f"/api/cases/{cid}/geolocating/gathered").json()["osa"][0]["graphic"] == graphic



def _nested(levels):
    value: object = "bottom"
    for _ in range(levels - 1):
        value = {"x": value}
    return {"x:deep": value} if levels else {}


def test_a_field_nested_past_the_limit_is_refused_and_inspect_still_reads_the_file(client, offline):
    """Kept on a scene, an event nested hundreds of levels deep made the file's Inspect work
    fail to serialize, and nothing could take it off again."""
    cid = _case(client)
    path, digest = _photo(client, cid)
    at_limit = osa.event(**{"x:deep": _nested(osaimport.MAX_DEPTH - 1)["x:deep"]})
    past = osa.event(id="5a1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f71", **{"x:deep": _nested(250)["x:deep"]})
    deep_source = osa.event(id="6a1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f72",
                            sources=[{"id": "00000000-0000-4000-8000-000000000003"}])
    sources = [osa.source(digest=digest), osa.source(ident="00000000-0000-4000-8000-000000000003", digest=digest,
                                                     **{"x:deep": _nested(40)["x:deep"]})]
    token, preview = osa.stage(client, cid, osa.document([at_limit, past, deep_source], sources))
    reasons = [row["reason"] for row in preview["events"]]
    assert reasons[1] == f"Not read: it nests deeper than {osaimport.MAX_DEPTH} levels"
    assert reasons[2] == f"Not read: a source it cites nests deeper than {osaimport.MAX_DEPTH} levels"
    done = osa.commit(client, cid, token, [osa.EVENT, past["id"]])
    assert [one["event"] for one in done["landed"]] == [osa.EVENT]
    # asked for by its id, the event it could not read says why, as the preview did
    assert done["left"] == [{"event": past["id"], "reason": reasons[1], "links": []}]
    for route, params in ((f"/api/cases/{cid}/inspect/work", {"path": path}), (f"/api/cases/{cid}/inspect/works", {})):
        res = client.get(route, params=params)
        assert res.status_code == 200, res.text
    name = client.get(f"/api/cases/{cid}/inspect/work", params={"path": path}).json()["work"]["name"]
    assert client.get(f"/api/cases/{cid}/inspect/works/{name}").status_code == 200



def test_a_name_holding_a_hash_is_a_name_never_a_rank():
    tower = {"key": "candidate:Tower #9", "role": "candidate", "lat": 5.0, "lon": 5.0}
    ranked = {"key": "candidate#1", "role": "candidate", "lat": 6.0, "lon": 6.0}
    # last time a ranked candidate stood exactly where the named one stands now: the name
    # keeps its key, and the ranked point its rank
    keyed = osaimport._rekeyed([tower, ranked], {"candidate#1": (5.0, 5.0)})
    assert [point["key"] for point in keyed] == ["candidate:Tower #9", "candidate#1"]
    assert osaimport._points([{"lat": 5, "lng": 5, "role": "candidate", "label": "Tower #9"}])[0]["key"] == "candidate:Tower #9"



def test_a_fetch_tries_each_address_checked_until_one_answers(monkeypatch):
    import httpx

    def two(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (one, port)) for one in ("93.184.216.34", "93.184.216.35")]

    monkeypatch.setattr(osaimport, "resolve", two)
    asked = []

    def handle(request):
        asked.append(request.url.host)
        if request.url.host == "93.184.216.34":
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200, content=b"bytes")

    assert osaimport.fetch_public("https://images.example/a.png", 100, transport=httpx.MockTransport(handle)) == b"bytes"
    assert asked == ["93.184.216.34", "93.184.216.35"]


def test_behind_a_proxy_an_address_not_resolved_here_says_it_could_not_be_checked(monkeypatch):
    def nowhere(host, port, *args, **kwargs):
        raise socket.gaierror("no resolver here")

    monkeypatch.setattr(osaimport, "resolve", nowhere)
    monkeypatch.setattr(osaimport.urllib.request, "getproxies", lambda: {})
    with pytest.raises(CaseError, match="does not resolve"):
        osaimport.public_addresses("https://images.example/a.png")
    monkeypatch.setattr(osaimport.urllib.request, "getproxies", lambda: {"https": "http://proxy.example:3128"})
    with pytest.raises(CaseError, match="could not be checked from this machine"):
        osaimport.public_addresses("https://images.example/a.png")



def test_a_bug_in_planning_an_event_is_not_passed_off_as_an_unreadable_field(client, offline, monkeypatch):
    cid = _case(client)
    _path, digest = _photo(client, cid)

    def broken(*args, **kwargs):
        raise KeyError("a bug, not a field")

    case = Case.open(cid)
    token = osaimport.open_import(case, "feed.osa.json")
    osaimport.stage_document(case, token, json.dumps(osa.document([osa.event()], [osa.source(digest=digest)])).encode())
    monkeypatch.setattr(osaimport, "_plan_event", broken)
    with pytest.raises(KeyError, match="a bug"):
        osaimport.preview(case, token)


def test_a_wide_source_is_judged_once_and_refused_without_walking_all_of_it(client, offline, monkeypatch):
    """A source of millions of items, cited by many events, once cost a full walk per
    citing event; its shape is judged once per document and stops at the node budget."""
    cid = _case(client)
    _path, digest = _photo(client, cid)
    wide = osa.source(digest=digest, **{"x:wide": list(range(osaimport.MAX_RECORD_BYTES * 3))})
    events = [osa.event(id=f"{n:08x}-8a7b-4d2e-9c1a-2b3c4d5e6f70") for n in range(1, 21)]
    calls = []
    judge = osaimport._shape_fault

    def counted(value):
        calls.append(value is wide or value.get("id") == osa.SOURCE)
        return judge(value)

    monkeypatch.setattr(osaimport, "_shape_fault", counted)
    _token, preview = osa.stage(client, cid, osa.document(events, [wide]))
    reasons = {row["reason"] for row in preview["events"]}
    assert reasons == {f"Not read: a source it cites is too large to keep (over {osaimport.MAX_RECORD_BYTES // 1024} KB)"}
    # the source judged once for the twenty events that cite it
    assert sum(calls) == 1


def test_the_shape_walk_stops_at_its_node_budget():
    budget = osaimport.MAX_RECORD_BYTES
    assert osaimport._shape_fault({"x": list(range(budget - 1))}) is None
    assert "too large" in osaimport._shape_fault({"x": list(range(budget * 50))})
    assert osaimport._shape_fault({"x": 1}) is None


def test_a_malformed_link_neither_breaks_the_pill_nor_refuses_the_document(client, offline):
    """`http://[::1` does not parse: it is no address, never an error, wherever it sits."""
    cid = _case(client)
    path, digest = _photo(client, cid)
    broken = "http://[::1"
    here = osa.event(
        origin={"tool": "example", "url": broken},
        proof={**osa.event()["proof"], "media": [{"sha256": "a" * 64, "mime": "image/png", "url": broken}]},
    )
    elsewhere_id = "7b1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f73"
    elsewhere = osa.event(id=elsewhere_id, sources=[{"id": "00000000-0000-4000-8000-000000000009"}])
    sources = [
        osa.source(digest=digest, links=[broken]),
        osa.source(ident="00000000-0000-4000-8000-000000000009", digest="b" * 64, links=[broken]),
    ]
    token, preview = osa.stage(client, cid, osa.document([here, elsewhere], sources))
    rows = {row["id"]: row for row in preview["events"]}
    assert rows[osa.EVENT]["ready"] is True
    assert rows[elsewhere_id]["footage"]["links"] == []
    done = osa.commit(client, cid, token, [osa.EVENT])
    assert [one["event"] for one in done["landed"]] == [osa.EVENT]
    held = client.put(f"/api/cases/{cid}/geolocating", json={"video": path, "draft": done["landed"][0]["scene"]})
    assert held.status_code == 200, held.text
    gathered = client.get(f"/api/cases/{cid}/geolocating/gathered")
    assert gathered.status_code == 200, gathered.text


def test_a_malformed_address_is_refused_by_the_address_check(offline):
    with pytest.raises(CaseError, match="does not read"):
        osaimport.public_addresses("http://[::1")


@pytest.mark.parametrize("host", ["127.1", "2130706433", "0x7f000001", "0x7f.1", "0177.0.0.1", "0", "177.0.0.1."])
def test_an_address_spelled_short_does_not_read_whatever_the_system_resolves_it_to(monkeypatch, host):
    """macOS reads 0177.0.0.1 as 177.0.0.1 where Linux reads octal 127.0.0.1: a spelling
    is refused before any resolver gets to say it is on the internet."""
    monkeypatch.setattr(osaimport, "resolve", lambda h, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))])
    with pytest.raises(CaseError, match="does not read"):
        osaimport.public_addresses(f"http://{host}/x.png")
    assert osaimport.public_addresses("http://93.184.216.34/x.png") == ["93.184.216.34"]


def test_a_source_of_long_strings_is_judged_once_by_its_size(client, offline, monkeypatch):
    """Few nodes but many bytes pass the shape walk; the size is measured once per document."""
    cid = _case(client)
    _path, digest = _photo(client, cid)
    heavy = osa.source(digest=digest, **{"x:heavy": ["x" * 300] * 400})
    events = [osa.event(id=f"{n:08x}-8a7b-4d2e-9c1a-2b3c4d5e6f70") for n in range(1, 11)]
    dumped = []
    real_dumps = osaimport.json.dumps

    def counted(value, *args, **kwargs):
        # the document arrives as JSON, so its source is a copy: known by its field
        if isinstance(value, dict) and "x:heavy" in value:
            dumped.append(1)
        return real_dumps(value, *args, **kwargs)

    monkeypatch.setattr(osaimport.json, "dumps", counted)
    _token, preview = osa.stage(client, cid, osa.document(events, [heavy]))
    assert {row["reason"] for row in preview["events"]} == {
        f"Not read: a source it cites is too large to keep (over {osaimport.MAX_RECORD_BYTES // 1024} KB)"
    }
    assert sum(dumped) == 1


def test_a_number_too_long_for_a_float_spoils_only_its_own_event(client, offline):
    cid = _case(client)
    _path, digest = _photo(client, cid)
    huge = int("9" * 400)
    clean = osa.event()
    bad_place = osa.event(id="8c1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f74", location={"lat": huge, "lng": 35.0})
    bad_moment = osa.event(id="9d1c0c2e-8a7b-4d2e-9c1a-2b3c4d5e6f75",
                           sources=[{"id": osa.SOURCE, "azimut:moments": [{"start": huge, "end": None}]}])
    _token, preview = osa.stage(client, cid, osa.document([clean, bad_place, bad_moment], [osa.source(digest=digest)]))
    clean_row, place_row, moment_row = preview["events"]
    assert clean_row["ready"] is True
    # an unreadable event shows no id, only why it was not read
    assert (place_row["outcome"], place_row["reason"]) == ("unreadable", "Not read: its place cannot be read")
    # a moment past any float is no moment: the event lands on the whole clip
    assert moment_row["ready"] is True


def test_an_address_the_http_client_cannot_parse_does_not_read():
    for url in ("http://pics.example/a\x7f.png", "https://ﬁ.example/a.png"):
        with pytest.raises(CaseError, match="does not read"):
            osaimport.fetch_public(url, 1024)
