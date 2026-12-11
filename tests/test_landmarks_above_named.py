"""Landmarks from above, elements named more closely than their kind (engine/landmarks/above.py `Reading`,
api/landmarks_above.py): a tag, a filter or a query matched against only what it names, a naming that holds
nothing said, an outline read against points by its middle, an element the map may lack, and the map's
own centrelines read closer.

The engine's tests lay views by hand over tests/test_landmarks_above.py's village; the route's run over the
made-up world of tests/test_landmarks_tags_api.py, with no network.
"""

from __future__ import annotations

import math
import threading
import time

import cv2
import numpy as np
import pytest

from azimut.engine.landmarks import above, explain, qlrun
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import tags as tag_views
from test_landmarks_above import (
    DECOY, FRAME, HOUSES, JUNCTION, ROADS, SS, World, _frame_pattern, metres, toward, village_world,
)
from test_landmarks_searches import _search as saved_search
from test_landmarks_tags_api import AREA, loaded  # noqa: F401  (a fixture)

TWIN = DECOY  # a second village, whole: the twin of the one at JUNCTION
ROAD_TAG = "highway=primary"
MOSQUE_TAG = "amenity=place_of_worship"


@pytest.fixture(scope="module")
def twins() -> World:
    """Two whole villages alike, at JUNCTION and at TWIN: only what an element is named by tells them apart."""
    world = World(seed=11)
    world.noise()
    world.village(JUNCTION)
    world.village(TWIN)
    world.done()
    return world


@pytest.fixture()
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(above, "SHORTLIST", 60)
    monkeypatch.setattr(above, "CLOSER", 20)


def _road_view(world: World, at: tuple[float, float], road: int) -> tag_views.View:
    """What a tag naming one road of the village at `at` reads: that road alone, the map trusted for it."""
    canvas = np.zeros((world.grid.height * SS, world.grid.width * SS), np.float32)
    azimuth, length = ROADS[road]
    line = world.px(np.array([at, toward(at, azimuth, length)], dtype=np.float64))
    cv2.polylines(canvas, [line.reshape(-1, 1, 2)], False, 1.0, max(1, int(round(6.0 / 25.0 * SS))), cv2.LINE_8,
                  shift=3)
    share = canvas.reshape(world.grid.height, SS, world.grid.width, SS).mean(axis=(1, 3)).astype(np.float32)
    shape = world.grid.shape
    return tag_views.View(g.MapStack(world.grid, presence={"road": share},
                                     known={"road": np.ones(shape, np.float32)},
                                     origin={"road": np.ones(shape, np.uint8)}))


def _points_view(world: World, points: list[tuple[float, float]], kind: str = "worship") -> tag_views.View:
    """What a tag holding points reads: those points, under a point kind, the map trusted for them."""
    shape = world.grid.shape
    return tag_views.View(g.MapStack(world.grid, presence={kind: np.zeros(shape, np.float32)},
                                     known={kind: np.ones(shape, np.float32)},
                                     origin={kind: np.ones(shape, np.uint8)},
                                     points={kind: np.asarray(points, dtype=np.float64)}))


def _named(pattern: above.Pattern, names: dict[str, str], maybe: tuple[str, ...] = ()) -> above.Pattern:
    elements = tuple(above.Element(e.id, e.kind, e.shape, e.points, e.width, e.width_m, named=names.get(e.id),
                                   mapped="maybe" if e.id in maybe else "auto") for e in pattern.elements)
    return above.Pattern(pattern.width, pattern.height, elements, view=pattern.view, tilt_deg=pattern.tilt_deg,
                         lens=pattern.lens, scale=pattern.scale, height_m=pattern.height_m)


def _near(world: World, spot: dict, at: tuple[float, float], within: float) -> bool:
    return math.hypot(*np.subtract(metres(world, spot["frame_centre"]), at)) < within


def _element(spot: dict, ident: str) -> dict:
    return next(e for e in spot["elements"] if e["id"] == ident)


# -- what an element is read against -----------------------------------------------------------------


def test_a_reading_follows_the_naming_and_its_form(twins: World) -> None:
    road = above.Element("r", "road", "line", ((0.1, 0.5), (0.9, 0.5)))
    lake = above.Element("w", "water", "polygon", ((0.1, 0.1), (0.4, 0.1), (0.4, 0.4)))
    house = above.Element("h", "buildings", "polygon", ((0.1, 0.1), (0.2, 0.1), (0.2, 0.2)))
    assert above.view_kind(road) == "road" and above.view_kind(lake) == above.AREA_PROXY
    assert above.view_kind(above.Element("w", "water", "line", road.points)) == "water"
    plain = above.reading(twins.stack, road, {})
    assert (plain.stack, plain.kind, plain.how, plain.key, plain.trusted) == (twins.stack, "road", "line", "road:line",
                                                                              True)
    maybe = above.reading(twins.stack, above.Element("r", "road", "line", road.points, mapped="maybe"), {})
    assert not maybe.trusted and maybe.key != plain.key  # its misses are weighed apart
    mosque = _points_view(twins, [(0.0, 0.0)])
    named = above.Element("h", "buildings", "polygon", house.points, named=MOSQUE_TAG)
    read = above.reading(twins.stack, named, {(MOSQUE_TAG, "buildings"): mosque})
    assert read.how == "point" and read.kind == "worship" and read.stack is mosque.stack and MOSQUE_TAG in read.key
    with pytest.raises(ValueError, match="marks points"):
        above.reading(twins.stack, above.Element("r", "road", "line", road.points, named=MOSQUE_TAG),
                      {(MOSQUE_TAG, "road"): mosque})
    with pytest.raises(ValueError, match="no map was read"):
        above.reading(twins.stack, named, {})


def test_an_element_the_map_may_lack_costs_nothing_where_it_misses(twins: World) -> None:
    road = above.Element("r", "road", "line", ((0.1, 0.5), (0.9, 0.5)), mapped="maybe")
    win = above._Window(twins.grid, 1, 0, 0, 20, 20)
    assert not above._trust(above.reading(twins.stack, road, {}), win).any()
    plain = above.reading(twins.stack, above.Element("r", "road", "line", road.points), {})
    assert above._trust(plain, win).all()


def test_named_elements_match_only_what_their_naming_holds(twins: World, quick: None) -> None:
    """Twin villages tie on their kinds; a road named by a tag held only at the twin, and a house named by a
    place of worship standing only there, put the twin first and hold the other against."""
    centre = (TWIN[0] + 15.0, TWIN[1] - 10.0)
    plain = _frame_pattern(centre, 40.0, 0.26, at=TWIN)
    first_house = sorted(HOUSES, key=lambda h: math.hypot(h[0], h[1]))[0]
    mosque_at = (TWIN[0] + first_house[0] + 2.0, TWIN[1] + first_house[1] - 1.0)
    views = {(ROAD_TAG, "road"): _road_view(twins, TWIN, 0), (MOSQUE_TAG, "buildings"): _points_view(twins, [mosque_at])}
    result = above.search(twins.stack, twins.area, _named(plain, {"r0": ROAD_TAG, "h0": MOSQUE_TAG}), views=views)
    assert result["unmatched"] == []
    best = result["spots"][0]
    assert _near(twins, best, centre, 25.0), best["frame_centre"]
    assert _element(best, "r0")["state"] == "found" and _element(best, "h0")["state"] == "found"
    assert _element(best, "h0")["off_m"] is not None and _element(best, "h0")["off_m"] < 10.0
    assert "covered" not in _element(best, "h0")  # read by its middle, as a line is
    other = [s for s in result["spots"] if _near(twins, s, (JUNCTION[0] + 15.0, JUNCTION[1] - 10.0), 40.0)]
    assert other, "the other village, alike in every kind, is among the places"
    assert _element(other[0], "r0")["state"] == "against" and _element(other[0], "h0")["state"] == "against"
    assert other[0]["against"] >= 2


def test_a_naming_that_holds_nothing_is_said_and_left_out(twins: World, quick: None) -> None:
    centre = (JUNCTION[0] + 10.0, JUNCTION[1] + 5.0)
    plain = _frame_pattern(centre, 120.0, 0.26)
    shape = twins.grid.shape
    empty = tag_views.View(g.MapStack(twins.grid, presence={"road": np.zeros(shape, np.float32)},
                                      known={"road": np.zeros(shape, np.float32)}))
    wanting = tag_views.View(empty.stack, "Needs the testland pack (Map data): the map tiles hold no ids.", "none")
    query = qlrun.NAME_PREFIX + "way[highway=motorway];\nout geom;"
    views = {("highway=motorway", "road"): empty, (query, "road"): wanting}
    result = above.search(twins.stack, twins.area, _named(plain, {"r1": "highway=motorway", "r2": query}),
                          views=views)
    assert result["unmatched"] == [
        {"id": "r1", "says": explain.unloaded("highway=motorway")},
        {"id": "r2", "says": "Needs the testland pack (Map data): the map tiles hold no ids."},
    ]
    assert "No motorways" in result["unmatched"][0]["says"]
    best = result["spots"][0]
    assert _near(twins, best, centre, 25.0)
    assert {e["id"] for e in best["elements"]}.isdisjoint({"r1", "r2"}) and result["of"] == len(plain.elements) - 2
    roads = above.Pattern(*FRAME, tuple(e for e in plain.elements if e.id in ("r1", "r2")), scale=(0.2, 0.3))
    with pytest.raises(ValueError, match="No motorways"):
        above.search(twins.stack, twins.area, _named(roads, {"r1": "highway=motorway", "r2": query}), views=views)


def test_an_element_the_map_may_lack_is_never_against() -> None:
    """The decoy village lacks one road: said to be maybe missing from the map, that road is unknown there,
    never against, and the true village still comes first on what it holds."""
    world = village_world(seed=5)
    centre = (JUNCTION[0] + 20.0, JUNCTION[1] + 10.0)
    pattern = _named(_frame_pattern(centre, 75.0, 0.26), {}, maybe=("r1",))
    result = above.search(world.stack, world.area, pattern)
    assert _near(world, result["spots"][0], centre, 40.0)
    decoy = [s for s in result["spots"] if _near(world, s, (DECOY[0] + 20.0, DECOY[1] + 10.0), 60.0)]
    assert decoy, "the decoy is a look-alike and should be among the places"
    assert _element(decoy[0], "r1")["state"] == "unknown"


# -- the map's lines, read closer --------------------------------------------------------------------


def test_the_fine_field_follows_the_centrelines_not_the_cells() -> None:
    """A road the detail tiles drew runs through the map's 25 m cells: closer, a point 6 m off its centreline
    reads 6 m, not 0 as the cell it falls in would. A cell holding the kind that no centreline explains (a
    lake, the far ring's roads) is still read whole."""
    grid = g.Grid(13.0, 43.0, 25.0, -500.0, -500.0, 40, 40)
    stack = g.MapStack(grid)
    middle = 12.5  # where the road crosses x = 0: the middle of a cell's row
    road = np.array([[-400.0, middle - 12.0], [400.0, middle + 12.0]], dtype=np.float32)
    presence = np.zeros(grid.shape, np.float32)
    canvas = np.zeros((grid.height * 5, grid.width * 5), np.uint8)
    c, r = grid.cell(road[:, 0].astype(np.float64), road[:, 1].astype(np.float64))
    cv2.polylines(canvas, [np.round(np.stack([c, r], axis=1) * 5 * 8).astype(np.int32).reshape(-1, 1, 2)], False,
                  255, 1, cv2.LINE_8, shift=3)
    presence[:] = canvas.reshape(grid.height, 5, grid.width, 5).mean(axis=(1, 3)) / 255.0
    lone = grid.cell(np.array([300.0]), np.array([300.0]))
    presence[int(lone[1][0]), int(lone[0][0])] = 1.0  # a cell of the kind no centreline crosses
    stack.presence["road"] = presence
    stack.lines["road"] = [road]
    read = above.reading(stack, above.Element("r", "road", "line", ((0.1, 0.5), (0.9, 0.5))), {})
    box = (-450.0, -450.0, 450.0, 450.0)

    def field(lines: bool) -> above._Fields:
        def centrelines(_read: above.Reading) -> above.LineIndex | None:
            return above._line_index(stack.lines["road"]) if lines else None
        return above._fields(stack, {read.key: read}, box, lambda _read: above._footprint_index(stack), centrelines)

    def at(fields: above._Fields, x: float, y: float) -> float:
        row, col = fields.cells(np.array([x]), np.array([y]))
        return float(fields.metres(read.key, row, col)[0])

    fine = field(True)
    assert fine.res <= 5.0
    off = 6.0 / math.cos(math.atan2(24.0, 800.0))
    assert at(fine, 0.0, middle + off) == pytest.approx(6.0, abs=fine.res)
    assert at(fine, 0.0, middle - off) == pytest.approx(6.0, abs=fine.res)
    assert at(fine, 300.0, 300.0) == 0.0  # the lone cell, read whole
    blocks = field(False)
    assert at(blocks, 0.0, middle + off) == 0.0  # the cells alone: 6 m off still reads as on the road


# -- the route ---------------------------------------------------------------------------------------


WORSHIP = 'nwr[amenity=place_of_worship][name~"^Al-"];\nout center;'
PRIMARY = "way[highway=primary];\nout geom;"


def _above(element_list: list[dict], **over) -> dict:
    return {"prepared": over.pop("prepared"), "area": AREA,
            "pattern": {"view": "nadir", "frame": {"width": 1000, "height": 800}, "elements": element_list,
                        "scale": {"metres_per_px_min": 0.6, "metres_per_px_max": 1.0}, **over}}


def _line(ident: str, **over) -> dict:
    return {"id": ident, "kind": "road", "shape": {"kind": "line", "points": [[0.5, 0.05], [0.5, 0.95]]}, **over}


def _outline(ident: str, **over) -> dict:
    return {"id": ident, "kind": "buildings",
            "shape": {"kind": "polygon", "points": [[0.6, 0.4], [0.63, 0.4], [0.63, 0.43], [0.6, 0.43]]}, **over}


def test_the_route_reads_each_naming_over_the_loaded_area(client, loaded):  # noqa: F811
    body = _above([_line("e1", tag=ROAD_TAG), _line("e2", filter="[highway=motorway]"),
                   _outline("e3", tag="religion=muslim"), _line("e4", query=PRIMARY), _line("e5", mapped="maybe")],
                  prepared=loaded)
    found = client.post("/api/landmarks/above", json=body)
    assert found.status_code == 200, found.text
    said = found.json()
    assert said["unmatched"] == [{"id": "e2", "says": explain.unloaded("highway=motorway")}]
    assert said["said"] == [] and said["unloaded"] == []
    spot = said["spots"][0]
    assert {e["id"] for e in spot["elements"]} == {"e1", "e3", "e4", "e5"}
    assert "off_m" in _element(spot, "e3")  # a mosque the tiles hold as a point: the outline's middle
    assert _element(spot, "e5")["state"] != "against"
    # the scale was typed: a single height needs the lens, so a range is given
    assert spot["height_m"] is None and spot["height_range_m"][0] <= spot["height_range_m"][1]
    assert spot["lens_range_deg"] is None and "height_said" not in spot


@pytest.mark.parametrize(("over", "said"), [
    ({"tag": "religion=muslim"}, "marks points"),
    ({"tag": ROAD_TAG, "filter": "[highway=primary]"}, "one of them"),
    ({"query": "way[highway\nout;"}, "does not read at line"),
    ({"filter": "[name~\"a{99999999999}\"]"}, "filter does not read"),
    ({"mapped": "surely"}, "Mapped must be one of"),
])
def test_the_route_refuses_a_naming_that_does_not_read(client, loaded, over, said):  # noqa: F811
    refused = client.post("/api/landmarks/above", json=_above([_line("e1", **over)], prepared=loaded))
    assert refused.status_code == 422 and said in refused.text


def test_a_query_an_element_runs_is_stopped_like_a_clue_s(client, loaded, monkeypatch):  # noqa: F811
    """A query that would run long holds the search until the analyst stops every query: the element is
    then left out, said stopped, and the search answers with the rest."""
    started = threading.Event()

    def slow(prepared_id, script, plans, budget):
        started.set()
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            budget.tick()
            time.sleep(0.01)
        raise AssertionError("the query was never stopped")

    monkeypatch.setattr(qlrun, "run_tiles", slow)
    body = _above([_line("e1", tag=ROAD_TAG), _line("e4", query="way[highway=trunk];\nout geom;")], prepared=loaded)
    answer: dict = {}
    searching = threading.Thread(target=lambda: answer.setdefault("res", client.post("/api/landmarks/above",
                                                                                      json=body)))
    searching.start()
    assert started.wait(10.0)
    assert client.post("/api/landmarks/overpass/cancel", json={"run": "all"}).json() == {"stopped": True}
    searching.join(30.0)
    res = answer["res"]
    assert res.status_code == 200, res.text
    assert [line["id"] for line in res.json()["unmatched"]] == ["e4"]
    assert "stopped" in res.json()["unmatched"][0]["says"]


def test_a_query_cut_at_its_caps_is_said(client, loaded, monkeypatch):  # noqa: F811
    monkeypatch.setattr(qlrun, "ELEMENTS_MAX", 0)
    res = client.post("/api/landmarks/above", json=_above([_line("e1", tag=ROAD_TAG), _line("e4", query=PRIMARY)],
                                                         prepared=loaded))
    assert res.status_code == 200, res.text
    assert any(qlrun.CUT_SAY in line for line in res.json()["said"])


def test_a_load_reads_the_kinds_and_namings_of_the_traced_elements(client, loaded):  # noqa: F811
    from azimut.api.landmarks import LoadIn

    asked = LoadIn.model_validate({"area": AREA, "kinds": ["field"], "elements": [
        _line("e1", tag=ROAD_TAG), _outline("e2", filter="[building][height>20]"),
        _line("e3", query=PRIMARY), _line("e4", tag="man_made=mast", off=True)]}).needs()
    assert sorted(set(asked["kinds"])) == ["buildings", "field", "road"]
    assert asked["tags"] == [ROAD_TAG, "[building][height>20]", qlrun.NAME_PREFIX + PRIMARY]
    lacking = client.post("/api/landmarks/estimate", json={
        "area": AREA, "prepared": loaded, "elements": [_line("e1", tag=ROAD_TAG), _outline("e2", tag="man_made=mast")]})
    assert lacking.status_code == 200, lacking.text
    assert [(t["tag"], t["needs"]) for t in lacking.json()["lacks"]["tags"]] == [("man_made=mast", "pack")]
    assert client.post("/api/landmarks/estimate", json={
        "area": AREA, "elements": [_line("e1", tag=ROAD_TAG, query=PRIMARY)]}).status_code == 422


def test_a_saved_search_keeps_each_element_s_naming(client):
    cid = client.post("/api/cases", json={"name": "Named from above"}).json()["id"]
    pattern = {"view": "nadir", "frame": {"width": 1280, "height": 720},
               "elements": [_line("e1", tag=ROAD_TAG), _line("e2", filter="[highway=track]", mapped="maybe"),
                            _outline("e3", query=WORSHIP)]}
    body = saved_search(None, mode="above", above=pattern)
    saved = client.put(f"/api/cases/{cid}/landmarks/Named", json=body)
    assert saved.status_code == 200, saved.text
    assert client.get(f"/api/cases/{cid}/landmarks/Named").json()["above"] == pattern
    bad = {**pattern, "elements": [_line("e1", tag=ROAD_TAG, query=PRIMARY)]}
    assert client.put(f"/api/cases/{cid}/landmarks/Bad", json={**body, "above": bad}).status_code == 422
