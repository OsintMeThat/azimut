"""The filter routes (api/landmarks.py, api/landmarks_pattern.py): a filter checked as it is typed, a pasted
Overpass query mapped, a filter counted and shown on the map, and clues and Pattern items holding one, over
the made-up world, with no network."""

from __future__ import annotations

import pytest


from test_landmarks_tags_api import AREA, loaded  # noqa: F401  (a fixture)


def _clue(**over):
    return {"id": "c1", "kind": "worship", "bearing": 0, "slack": 4, "band": "mid", **over}


def test_a_filter_is_checked_as_it_is_typed(client):
    said = client.post("/api/landmarks/filters/check", json={"text": "[shop][name~'^BLA',i]"})
    assert said.status_code == 200
    assert said.json() == {"ok": True, "filter": '[shop][name~"^BLA",i]', "name": '[shop][name~"^BLA",i]',
                           "tag": None, "kind": "tower", "geometry": "point", "needs_pack": False,
                           "says": said.json()["says"]}
    wrong = client.post("/api/landmarks/filters/check", json={"text": '[name~"(a+)+"]'}).json()
    assert wrong["ok"] is False and "for ever" in wrong["error"] and "at" in wrong
    assert client.post("/api/landmarks/filters/check", json={"text": ""}).status_code == 422
    assert client.post("/api/landmarks/filters/check", json={"text": "[k]" * 400}).status_code == 422


def test_a_pasted_query_is_mapped(client):
    said = client.post("/api/landmarks/filters/parse",
                       json={"text": 'node["amenity"="fuel"]->.a;\nnode(around.a:200)["man_made"="water_tower"];\nout;'})
    assert said.status_code == 200
    body = said.json()
    assert [thing["id"] for thing in body["things"]] == ["q1", "q2"]
    assert body["pairs"] == [{"a": "q1", "b": "q2", "within_m": 200.0}]
    assert body["skipped"][0]["text"] == "out"
    assert set(body["things"][0]) == {"id", "filter", "name", "tag", "kind", "geometry", "needs_pack", "label", "says"}
    assert client.post("/api/landmarks/filters/parse", json={"text": "x" * 20_001}).status_code == 422


def test_a_filter_is_counted_and_shown_in_a_loaded_area(client, loaded):  # noqa: F811
    counted = client.get(f"/api/landmarks/tags/{loaded}", params={"filter": '[religion][name~"nur",i]'})
    assert counted.status_code == 200, counted.text
    assert counted.json() == {"filter": '[religion][name~"nur",i]', "count": 1, "kind": "worship",
                              "geometry": "point", "needs_pack": False, "source": "OpenStreetMap tiles", "note": ""}
    wanting = client.get(f"/api/landmarks/tags/{loaded}", params={"filter": "[man_made=mast][height>20]"}).json()
    assert wanting["count"] == 0 and wanting["needs_pack"] and "country pack" in wanting["note"]
    assert client.get(f"/api/landmarks/tags/{loaded}", params={"filter": "[shop"}).status_code == 422
    shown = client.get(f"/api/landmarks/features/{loaded}", params={"filter": '[religion][name~"nur",i]'})
    assert shown.status_code == 200 and shown.json()["count"] == 1 and shown.json()["filter"]
    for params in ({"kind": "road", "filter": "[shop]"}, {"tag": "shop=*", "filter": "[shop]"}):
        assert client.get(f"/api/landmarks/features/{loaded}", params=params).status_code == 422
    assert client.get(f"/api/landmarks/features/{loaded}", params={"filter": '[name~"(a+)+"]'}).status_code == 422


def test_a_clue_holding_a_filter_is_scored_on_it(client, loaded):  # noqa: F811
    scored = client.post("/api/landmarks/score", json={"prepared": loaded, "area": AREA, "clues": [
        _clue(filter='[amenity=place_of_worship][name~"^Al-"]')]})
    assert scored.status_code == 200, scored.text
    assert scored.json()["spots"][0]["clues"][0]["why"].startswith("A place of worship with [name~")
    as_tag = client.post("/api/landmarks/score", json={"prepared": loaded, "area": AREA, "clues": [
        _clue(filter="[religion=muslim]")]})
    assert as_tag.status_code == 200 and as_tag.json()["spots"][0]["clues"][0]["why"].startswith("A mosque")


@pytest.mark.parametrize(("over", "said"), [
    ({"filter": "[religion=muslim]", "kind": "tower"}, "is read as worship"),
    ({"filter": "[shop", "kind": "tower"}, "does not read"),
    ({"filter": "[shop]", "tag": "shop=*", "kind": "tower"}, "one of them"),
])
def test_a_clue_s_filter_is_refused_at_the_edge(client, loaded, over, said):  # noqa: F811
    refused = client.post("/api/landmarks/score", json={"prepared": loaded, "area": AREA, "clues": [_clue(**over)]})
    assert refused.status_code == 422 and said in refused.text


def test_a_pattern_item_holding_a_filter_is_searched(client, loaded):  # noqa: F811
    body = {"prepared": loaded, "area": AREA, "radius_m": 300,
            "items": [{"id": "a", "filter": '[amenity=place_of_worship][name~"^Al-"]'}]}
    found = client.post("/api/landmarks/pattern", json=body)
    assert found.status_code == 200, found.text
    assert found.json()["spots"]
    nameless = {**body, "items": [{"id": "a", "filter": "[height>20]"}]}
    refused = client.post("/api/landmarks/pattern", json=nameless)
    assert refused.status_code == 422 and "say the kind" in refused.text
    kept = {**body, "items": [{"id": "a", "filter": "[height>20]", "kind": "field"}]}
    assert client.post("/api/landmarks/pattern", json=kept).status_code == 200


def test_a_search_keeps_its_filters(client):
    case = client.post("/api/cases", json={"name": "Filters"}).json()["id"]
    saved = client.post(f"/api/cases/{case}/landmarks",
                        json={"title": "Kept", "clues": [_clue(kind="tower", filter="[shop][name~'^BLA']")]})
    assert saved.status_code == 200, saved.text
    opened = client.get(f"/api/cases/{case}/landmarks/{saved.json()['name']}").json()
    assert opened["clues"][0]["filter"] == "[shop][name~'^BLA']"



