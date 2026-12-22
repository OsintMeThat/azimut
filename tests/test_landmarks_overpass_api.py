"""The Overpass routes (api/landmarks.py): a query checked as it is typed, run over a loaded area, stopped by
its id, and clues and Pattern items holding one, over the made-up world, with no network."""

from __future__ import annotations

import pytest

from azimut.engine.landmarks import qlrun
from test_landmarks_tags_api import AREA, loaded  # noqa: F401  (a fixture)

WORSHIP = 'nwr[amenity=place_of_worship][name~"^Al-"];\nout center;'
SHAPE = {"ok", "source", "elements", "counts", "style", "csv", "errors", "unsupported", "needs_pack", "says",
         "truncated", "took_s"}


def _clue(**over):
    return {"id": "c1", "kind": "worship", "bearing": 0, "slack": 4, "band": "mid", **over}


def test_a_query_is_checked_as_it_is_typed(client):
    said = client.post("/api/landmarks/overpass/check", json={"query": WORSHIP})
    assert said.status_code == 200
    assert said.json() == {"ok": True, "errors": [], "statements": 2,
                           "settings": {"out": "json", "timeout": None, "bbox": None, "csv": None},
                           "style": [], "tiles": True, "tiles_why": ""}
    wrong = client.post("/api/landmarks/overpass/check", json={"query": "node[amenity\nout;"}).json()
    assert wrong["ok"] is False and wrong["errors"][0]["line"] >= 1 and wrong["errors"][0]["message"]
    refused = client.post("/api/landmarks/overpass/check", json={"query": 'node(user:"x");out;'}).json()
    assert refused["ok"] is False and "no user names" in refused["errors"][0]["message"]
    assert client.post("/api/landmarks/overpass/check", json={"query": ""}).status_code == 422
    assert client.post("/api/landmarks/overpass/check", json={"query": "x" * 50_001}).status_code == 422


def test_a_query_runs_over_a_loaded_area(client, loaded):  # noqa: F811
    ran = client.post("/api/landmarks/overpass", json={"prepared": loaded, "query": WORSHIP, "run": "r1"})
    assert ran.status_code == 200, ran.text
    body = ran.json()
    assert set(body) == SHAPE and body["ok"] and body["source"] == "OpenStreetMap"
    assert len(body["elements"]) == 1 and body["elements"][0]["geometry"]["type"] == "Point"
    assert body["counts"][0] == {"line": 1, "col": 1, "statement": "query", "total": 1}
    csv = client.post("/api/landmarks/overpass", json={
        "prepared": loaded, "query": '[out:csv(name, ::lat; true; ",")];' + WORSHIP}).json()
    assert csv["csv"].splitlines()[0] == "name,@lat" and len(csv["csv"].splitlines()) == 2
    styled = client.post("/api/landmarks/overpass", json={
        "prepared": loaded, "query": WORSHIP + "\n{{style: node { color: red; } }}"}).json()
    assert styled["style"] == [{"selector": "node", "color": "red"}]
    needs = client.post("/api/landmarks/overpass", json={"prepared": loaded, "query": "node(id:1);out;"}).json()
    assert needs["ok"] is False and needs["needs_pack"] and needs["says"]
    wrong = client.post("/api/landmarks/overpass", json={"prepared": loaded, "query": "node[\nout;"}).json()
    assert wrong["ok"] is False and wrong["errors"][0]["line"] >= 1
    assert client.post("/api/landmarks/overpass", json={"prepared": "nothing", "query": WORSHIP}).status_code == 409
    assert client.post("/api/landmarks/overpass", json={"prepared": "../x", "query": WORSHIP}).status_code == 422
    assert client.post("/api/landmarks/overpass",
                       json={"prepared": loaded, "query": WORSHIP, "run": "a b"}).status_code == 422


def test_a_running_query_is_stopped_by_its_id(client):
    assert client.post("/api/landmarks/overpass/cancel", json={"run": "none"}).json() == {"stopped": False}
    budget = qlrun.Budget(20)
    qlrun._runs["r2"] = budget
    try:
        assert client.post("/api/landmarks/overpass/cancel", json={"run": "r2"}).json() == {"stopped": True}
        assert budget.cancel.is_set()
    finally:
        qlrun._runs.pop("r2", None)
    assert client.post("/api/landmarks/overpass/cancel", json={"run": "../x"}).status_code == 422


def test_a_clue_holding_a_query_is_scored_on_it(client, loaded):  # noqa: F811
    scored = client.post("/api/landmarks/score", json={"prepared": loaded, "area": AREA, "clues": [
        _clue(query=WORSHIP)]})
    assert scored.status_code == 200, scored.text
    assert scored.json()["spots"][0]["clues"][0]["state"] == "found"


@pytest.mark.parametrize(("over", "said"), [
    ({"query": "node[amenity\nout;"}, "does not read at line"),
    ({"query": WORSHIP, "filter": "[shop]"}, "one of them"),
    ({"query": "x" * 8_001}, "at most"),
])
def test_a_clue_s_query_is_refused_at_the_edge(client, loaded, over, said):  # noqa: F811
    refused = client.post("/api/landmarks/score", json={"prepared": loaded, "area": AREA, "clues": [_clue(**over)]})
    assert refused.status_code == 422 and said in refused.text


def test_a_pattern_item_holding_a_query_is_searched(client, loaded):  # noqa: F811
    body = {"prepared": loaded, "area": AREA, "radius_m": 300, "items": [{"id": "a", "query": WORSHIP}]}
    refused = client.post("/api/landmarks/pattern", json=body)
    assert refused.status_code == 422 and "say the kind" in refused.text
    kept = {**body, "items": [{"id": "a", "query": WORSHIP, "kind": "worship"}]}
    found = client.post("/api/landmarks/pattern", json=kept)
    assert found.status_code == 200, found.text
    assert found.json()["spots"]


def test_a_search_keeps_its_queries(client):
    case = client.post("/api/cases", json={"name": "Queries"}).json()["id"]
    saved = client.post(f"/api/cases/{case}/landmarks", json={"title": "Kept", "clues": [_clue(query=WORSHIP)]})
    assert saved.status_code == 200, saved.text
    opened = client.get(f"/api/cases/{case}/landmarks/{saved.json()['name']}").json()
    assert opened["clues"][0]["query"] == WORSHIP


def test_a_query_thing_has_its_eye_on_the_map(client, loaded):  # noqa: F811
    shown = client.post(f"/api/landmarks/features/{loaded}", json={"query": WORSHIP})
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["type"] == "FeatureCollection" and body["query"] == WORSHIP and body["count"] == 1
    assert body["source"] == "OpenStreetMap" and body["features"][0]["properties"]["query"] == WORSHIP
    again = client.post(f"/api/landmarks/features/{loaded}", json={"query": WORSHIP}).json()
    assert again == body  # kept, as a filter's is
    needs = client.post(f"/api/landmarks/features/{loaded}", json={"query": "node(id:1);out;"}).json()
    assert needs["count"] == 0 and "pack" in needs["note"] and needs["source"] is None
    wrong = client.post(f"/api/landmarks/features/{loaded}", json={"query": "node[\nout;"})
    assert wrong.status_code == 422 and "does not read" in wrong.text
    assert client.post(f"/api/landmarks/features/{loaded}", json={"query": "x" * 8_001}).status_code == 422
    assert client.post("/api/landmarks/features/nothing", json={"query": WORSHIP}).status_code == 409
    assert client.get(f"/api/landmarks/features/{loaded}", params={"kind": "road"}).json()["query"] is None


def test_a_height_filter_is_checked_as_the_footprints_read_it(client):
    said = client.post("/api/landmarks/filters/check", json={"text": "[building][height>20]"}).json()
    assert said["ok"] and said["needs_pack"] is False and said["kind"] == "buildings"
    assert said["geometry"] == "area" and "footprints" in said["says"] and "Overture" in said["says"]
    plain = client.post("/api/landmarks/filters/check", json={"text": "[man_made=mast][height>20]"}).json()
    assert plain["needs_pack"] is True  # a mast's height: only a pack holds it


@pytest.mark.parametrize("text", ['[name~"a{99999999999}"]', '[name~"(?:a?){30}a{30}"]', "[height>" + "9" * 40 + "]"])
def test_a_filter_that_would_crash_or_freeze_is_said_not_run(client, text):
    said = client.post("/api/landmarks/filters/check", json={"text": text})
    assert said.status_code == 200 and said.json()["ok"] is False and said.json()["error"]


@pytest.mark.parametrize("query", ["node(id:1e400);\nout;", "node(if: number());\nout;", "(.a; - .b; .c;);\nout;",
                                   "node(around:1e400);\nout;"])
def test_a_query_that_would_crash_is_said_with_where(client, loaded, query):  # noqa: F811
    checked = client.post("/api/landmarks/overpass/check", json={"query": query})
    assert checked.status_code == 200 and checked.json()["ok"] is False and checked.json()["errors"][0]["line"]
    ran = client.post("/api/landmarks/overpass", json={"prepared": loaded, "query": query})
    assert ran.status_code == 200 and ran.json()["ok"] is False
    scored = client.post("/api/landmarks/score", json={"prepared": loaded, "area": AREA, "clues": [_clue(query=query)]})
    assert scored.status_code == 422 and "does not read" in scored.text


def test_a_score_says_what_its_query_things_left_out(client, loaded):  # noqa: F811
    scored = client.post("/api/landmarks/score", json={"prepared": loaded, "area": AREA, "clues": [_clue(query=WORSHIP)]})
    assert scored.status_code == 200 and scored.json()["said"] == []
    assert client.post("/api/landmarks/overpass/cancel", json={"run": "all"}).json() == {"stopped": False}
