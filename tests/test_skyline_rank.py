"""Places given, ranked by a traced skyline (engine/skyrank.py, POST .../horizon/finds/rank)."""

from __future__ import annotations

import time

import pytest

from azimut import jobs
from azimut.engine import horizon, skyrank, terrain
from fakerelief import Relief, offset
from findfixture import CAMERA, PEAKS
from findfixture import ask as _ask


@pytest.fixture(autouse=True)
def synthetic_relief(monkeypatch):
    terrain.forget_decoded()
    monkeypatch.setattr(terrain, "tile", Relief(peaks=PEAKS, plain=200.0, ripple=0.5))
    yield
    terrain.forget_decoded()


def _body(points, **change):
    body = {key: value for key, value in _ask().items() if key not in ("area", "spacing", "title", "effort")}
    return {**body, "points": points, "speed": "gentle", "download": True, **change}


def _finished(client, url, started, timeout=120):
    deadline = time.monotonic() + timeout
    while True:
        said = client.get(f"{url}/{started['id']}").json()
        if said["status"] != "running" or time.monotonic() > deadline:
            return said
        time.sleep(0.2)


def test_the_true_place_is_ranked_first_and_a_spot_near_it_is_found(client):
    case_id = client.post("/api/cases", json={"name": "Rank"}).json()["id"]
    url = f"/api/cases/{case_id}/horizon/finds/rank"
    away = [offset(*CAMERA, bearing, 2_500.0) for bearing in (30, 140, 260)]
    near = offset(*CAMERA, 90.0, 120.0)
    started = client.post(url, json=_body([*away, near, CAMERA]))
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "running"
    said = _finished(client, url, started.json())
    assert said["status"] == "done", said
    places = said["places"]
    assert [place["index"] for place in places[:2]] in ([4, 3], [3, 4])
    best = next(place for place in places if place["index"] == 4)
    assert best["heading_deg"] == pytest.approx(80.0, abs=2.0) and best["explained"] > 0.5
    assert {"lat", "lon", "index", "explained", "heading_deg", "hfov_deg", "tilt_deg", "height_m"} <= set(best)
    assert said["unread"] == [] and said["progress"]["done"] == said["progress"]["total"] == 5
    # with a ring of spots about each, the place 120 m off moves onto ground about as good as the truth
    again = _finished(client, url, client.post(url, json=_body([near], around_m=120.0)).json())
    assert again["places"][0]["moved_m"] == pytest.approx(120, abs=2)
    assert again["places"][0]["explained"] >= said["places"][0]["explained"] - 0.05
    # the six spots roughly, then the place and its best spot in full
    assert again["progress"]["total"] == 1 + skyrank.SPOTS + 2
    # the true place, ringed, stays where it is: it is scored in full beside its spots
    kept = _finished(client, url, client.post(url, json=_body([CAMERA], around_m=300.0)).json())
    assert "moved_m" not in kept["places"][0]


def test_a_drone_s_range_is_tried_at_heights_a_ratio_apart(client):
    assert skyrank.heights(50, 400) == (50.0, 75.8, 114.9, 174.1, 263.9, 400.0)
    assert skyrank.heights(1.6, 1.6) == (1.6,)
    assert len(skyrank.heights(1, 3000)) == skyrank.HEIGHTS_MOST
    assert len(skyrank.heights(100, 120)) == 3
    case_id = client.post("/api/cases", json={"name": "Drone"}).json()["id"]
    url = f"/api/cases/{case_id}/horizon/finds/rank"
    said = _finished(client, url, client.post(url, json=_body([CAMERA], who={"mode": "drone", "low": 50, "high": 400})).json())
    assert said["heights"] == list(skyrank.heights(50, 400))
    assert said["places"][0]["height_m"] in said["heights"]


def test_without_download_the_terrain_is_read_from_the_disk_alone(client):
    case_id = client.post("/api/cases", json={"name": "Disk"}).json()["id"]
    url = f"/api/cases/{case_id}/horizon/finds/rank"
    body = _body([CAMERA, offset(*CAMERA, 90, 2_000.0)], download=False)
    estimate = client.post(f"{url}/estimate", json=body).json()
    assert estimate["terrain"]["tiles"] > 0 and estimate["terrain"]["on_disk"] == 0
    assert estimate["download_mb"] > 0 and estimate["heights"] == [round(horizon.EYE_HEIGHT, 1)]
    said = _finished(client, url, client.post(url, json=body).json())
    assert said["status"] == "done" and said["places"] == []
    assert [one["index"] for one in said["unread"]] == [0, 1]
    assert all("not on the disk" in one["reason"] for one in said["unread"])
    # the tiles it named put on the disk, the estimate counts them and a rank without download reads every place
    plan, trace = skyrank._plan(None, {k: v for k, v in body.items() if k not in ("points", "download")}, body["points"])
    for key in skyrank.tiles_needed(plan, trace, body["points"]):
        content, media, _source = terrain.tile(*key)
        terrain._store(terrain.MAPTERHORN.id, *key, content, terrain._EXT[media])
    again = client.post(f"{url}/estimate", json=body).json()
    assert again["terrain"]["on_disk"] == again["terrain"]["tiles"] and again["download_mb"] == 0
    read = _finished(client, url, client.post(url, json=body).json())
    assert read["unread"] == [] and [place["index"] for place in read["places"]][0] == 0


def test_the_processes_are_held_to_four_and_half_the_cores(monkeypatch):
    from azimut.engine import horizon_finds

    monkeypatch.setattr(horizon_finds, "lanes_for", lambda speed: 12)
    monkeypatch.setattr(horizon_finds, "cores", lambda: 6)
    assert skyrank.lanes("fast") == 3 and skyrank.lanes("fastest") == 12
    monkeypatch.setattr(horizon_finds, "cores", lambda: 32)
    assert skyrank.lanes("fast") == 4


def test_it_is_refused_out_of_bounds_and_while_another_heavy_job_runs(client):
    case_id = client.post("/api/cases", json={"name": "Bounds"}).json()["id"]
    url = f"/api/cases/{case_id}/horizon/finds/rank"
    for wrong in ([], [[95, 0]], [[0, 0]] * 201):
        assert client.post(url, json=_body(wrong)).status_code == 422
    assert client.post(url, json=_body([CAMERA], around_m=5_000)).status_code == 422
    assert client.post(url, json=_body([CAMERA], who={"mode": "drone", "low": 50, "high": 4000})).status_code == 422
    sun = {"date": "2024-06-21", "sides": ["ahead"]}
    far_apart = [CAMERA, offset(*CAMERA, 90, 400_000.0)]
    assert "300 km" in client.post(url, json=_body(far_apart, sun=sun)).json()["detail"]
    with jobs.heavy("a road sweep"):
        busy = client.post(url, json=_body([CAMERA]))
    assert busy.status_code == 409 and "road sweep is running" in busy.json()["detail"]

def test_a_rank_is_stopped_read_only_in_its_case_and_writes_nothing(client, monkeypatch):
    from azimut.engine import finder

    scored = finder._score_stage

    def slowly(*args, **kwargs):
        time.sleep(0.3)
        return scored(*args, **kwargs)

    monkeypatch.setattr(finder, "_score_stage", slowly)
    first = client.post("/api/cases", json={"name": "One"}).json()["id"]
    other = client.post("/api/cases", json={"name": "Two"}).json()["id"]
    url = f"/api/cases/{first}/horizon/finds/rank"
    before = client.get(f"/api/cases/{first}/horizon/finds").json()
    started = client.post(url, json=_body([offset(*CAMERA, b, 900.0) for b in range(0, 360, 30)])).json()
    assert client.get(f"/api/cases/{other}/horizon/finds/rank/{started['id']}").status_code == 404
    assert client.get(f"{url}/0123456789ab").status_code == 404
    assert client.get(f"{url}/not-an-id").status_code == 422
    stopped = client.post(f"{url}/{started['id']}/cancel")
    assert stopped.status_code == 200
    said = _finished(client, url, started)
    # twelve places at 0.3 s each: a rank that ran to its end was never stopped
    assert said["status"] == "cancelled" and "places" not in said
    assert said["progress"].get("done", 0) < 12
    assert client.get(f"/api/cases/{first}/horizon/finds").json() == before
    # and the gate is given back: another heavy job may start
    with jobs.heavy("a check"):
        pass


def test_the_place_no_eye_can_stand_at_is_said_unread(client):
    case_id = client.post("/api/cases", json={"name": "Under"}).json()["id"]
    url = f"/api/cases/{case_id}/horizon/finds/rank"
    # an aircraft at 500 m over the sea stands over the plain (200 m) and under a summit 900 m above it
    summit = (PEAKS[1].lat, PEAKS[1].lon)
    said = _finished(client, url, client.post(url, json=_body([CAMERA, summit], who={"mode": "aircraft", "low": 500, "high": 500})).json())
    assert [one["index"] for one in said["unread"]] == [1] and said["unread"][0]["reason"]
    assert [place["index"] for place in said["places"]] == [0]
