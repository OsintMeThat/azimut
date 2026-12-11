"""Big areas (engine/landmarks/data.py): the margin, the cell, the detail and the sources follow the clues, a
loaded area says what a new clue lacks, and windows are laid again from the disk alone."""

from __future__ import annotations

import numpy as np
import pytest

import landmarksworld as world
from azimut.engine.landmarks import coverage, data, pattern, score
from azimut.engine.landmarks import grid as g


@pytest.fixture()
def served(tmp_workspace, monkeypatch):
    data.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    asked = world.serve(monkeypatch)
    yield asked
    data.forget()


def _square(lat: float, lon: float, km: float) -> list[tuple[float, float]]:
    """A square area `km` a side round a point."""
    dlat = km * 500 / 111_195.0
    dlon = dlat / np.cos(np.radians(lat))
    return [(lat - dlat, lon - dlon), (lat - dlat, lon + dlon), (lat + dlat, lon + dlon), (lat + dlat, lon - dlon)]


def test_the_margin_and_the_detail_ring_follow_the_clues_reach(served):
    wide = data._plan(world.AREA, [])
    near = data._plan(world.AREA, [], reach_m=300.0)
    assert near.reach_m == near.detail_m == 300.0 and wide.reach_m == data.FAR_MARGIN_M
    assert near.grid.width * near.grid.height < wide.grid.width * wide.grid.height / 4
    # clues that all stand near read no far ring
    assert not any(job.source == "osm-far" for job in near.jobs)
    assert any(job.source == "osm-far" for job in wide.jobs)
    said = data.estimate(world.AREA, reach_m=300.0)
    assert said["reach_m"] == 300.0 and said["tiles"] < data.estimate(world.AREA)["tiles"]
    # never under the least margin, never past the farthest a clue looks
    assert data._plan(world.AREA, [], reach_m=1.0).reach_m == data.REACH_MIN_M
    assert data._plan(world.AREA, [], reach_m=1e9).reach_m == data.FAR_MARGIN_M
    with pytest.raises(ValueError):
        data.estimate(world.AREA, reach_m=float("nan"))


def test_the_clues_say_the_kinds_and_the_reach_by_the_search_s_own_rule(served):
    clue = g.Clue("c1", "road", bearing=10.0, band="near")
    said = data.estimate(world.AREA, clues=[clue])
    expected = score.reach_of([clue], scale=getattr(score, "SCALE_MOST", 1.0))
    assert said["reach_m"] == pytest.approx(min(max(expected, data.REACH_MIN_M), data.FAR_MARGIN_M))
    assert set(said["sources"]) == {"openstreetmap", "worldcover", "meta_roads"}
    items = [pattern.Item("a", "tower")]
    said = data.estimate(world.AREA, items=items, radius_m=250.0)
    assert said["reach_m"] == pytest.approx(max(pattern.reach_of(250.0), data.REACH_MIN_M))
    assert "overture_base" in said["sources"]
    prepared = data.prepare(world.AREA, clues=[clue])
    assert data.wait_idle() and data.status(prepared)["kinds"] == ["road"]


def test_heavy_sources_are_read_only_for_the_clues_that_need_them(served):
    roads = data.estimate(world.AREA, ["road", "rail"])
    assert set(roads["sources"]) == {"openstreetmap", "worldcover", "meta_roads"}
    assert set(data.estimate(world.AREA, ["rail"])["sources"]) == {"openstreetmap", "worldcover"}
    built = data.estimate(world.AREA, ["road", "buildings"])
    assert built["sources"]["overture"]["megabytes"] > 0
    assert built["megabytes"] == pytest.approx(sum(s["megabytes"] for s in built["sources"].values()), abs=0.2)
    towers = data.estimate(world.AREA, ["tower"])
    assert "overture_base" in towers["sources"] and "overture" not in towers["sources"]
    # a tag Overture's base theme holds asks for it too
    assert "overture_base" in data.estimate(world.AREA, ["road"], tags=["power=tower"])["sources"]
    world.built(("road", "rail"))
    assert served["overture"] == 0 and served["base"] == 0


def test_a_big_area_is_laid_coarser_within_its_memory(served, monkeypatch):
    plan = data._plan(world.AREA, [])
    per_cell = data._CELL_BYTES_KIND * len(g.KINDS) + data._CELL_BYTES_LAYING
    monkeypatch.setattr(data, "STACK_BYTES", plan.grid.width * plan.grid.height * per_cell // 3)
    coarse = data._plan(world.AREA, [])
    assert coarse.grid.res_m > data.RES_M and coarse.grid.res_m % data.RES_STEP_M == 0
    assert coarse.grid.width * coarse.grid.height * per_cell <= data.STACK_BYTES
    _id, stack = world.built()
    assert stack.grid.res_m == coarse.grid.res_m
    row, col = world.cell(stack, 13.605, 44.005)
    assert 0 < stack.presence["road"][row, col - 1:col + 2].max() < 0.8
    assert stack.presence["water"][world.cell(stack, 13.603, 44.002)] > 0.5


def test_a_hundred_km_square_of_roads_and_rail_is_planned_within_memory():
    area = _square(13.6, 44.0, 100.0)
    for reach in (2_000.0, data.FAR_MARGIN_M):
        plan = data._plan(area, ["road", "rail"], reach_m=reach)
        assert plan.reason is None, plan.reason
        cells = plan.grid.width * plan.grid.height
        assert cells * (data._CELL_BYTES_KIND * 2 + data._CELL_BYTES_LAYING) <= data.STACK_BYTES
        assert plan.detail_zoom < data.DETAIL_ZOOM and plan.lost == {}  # roads and rail lose nothing at 13
        assert all(sum(job.source == source for job in plan.jobs) <= data.MAX_TILES[source] for source in data.MAX_TILES)
    # every kind over it is too much
    assert data._plan(area, []).reason is not None


def _zoom_13(monkeypatch) -> data._Plan:
    plan = data._plan(world.AREA, [])
    box = data._widen(plan.grid, plan.area, plan.detail_m)
    assert data._count(box, 13) < data._count(box, 14)
    monkeypatch.setattr(data, "MAX_TILES", {**data.MAX_TILES, "osm": data._count(box, 13)})
    return data._plan(world.AREA, [])


def test_a_coarser_detail_says_what_it_leaves_out_and_trusts_nothing_of_it(served, monkeypatch):
    plan = _zoom_13(monkeypatch)
    assert plan.detail_zoom == 13
    # Overture's footprints hold the buildings over the area; places of worship are gone
    assert plan.lost == {"worship": "places of worship"}
    said = data.estimate(world.AREA)
    assert said["detail_zoom"] == 13 and said["lost"] == {"worship": "places of worship"}
    prepared, stack = world.built()
    assert stack.dropped == frozenset({"worship"}) and data.status(prepared)["lost"] == plan.lost
    assert stack.known["worship"].max() == 0
    # buildings are trusted where Overture's were read, and nowhere else
    assert stack.known["buildings"][world.cell(stack, 13.605, 44.005)] >= 0.9
    assert stack.known["buildings"][world.cell(stack, 13.605, 44.050)] == 0
    assert "Over an area this big, places of worship are not read." in coverage.thin_lines(stack)


def test_a_loaded_area_says_what_a_new_clue_lacks_and_reading_it_costs_only_that(served, monkeypatch):
    first = data.prepare(world.AREA, ["road"], reach_m=500.0)
    assert data.wait_idle()
    same = data.estimate(world.AREA, ["road"], reach_m=400.0, prepared=first)
    assert same["lacks"] == {"kinds": [], "reach_m": None, "tags": [], "any": False, "megabytes": 0.0}
    # an area loaded for more holds a clue that asks less: no reading again
    assert data.prepare(world.AREA, ["road"], reach_m=400.0) == first
    more = data.estimate(world.AREA, ["road", "buildings"], reach_m=2_000.0, tags=["man_made=chimney"],
                         prepared=first)
    lacks = more["lacks"]
    assert lacks["kinds"] == ["buildings"] and lacks["reach_m"] == 2_000.0 and lacks["any"]
    assert lacks["tags"][0]["tag"] == "man_made=chimney" and lacks["tags"][0]["needs"] == "pack"
    assert lacks["megabytes"] == more["megabytes"] > 0
    asked_before = dict(served)
    second = data.prepare(world.AREA, ["road", "buildings"], reach_m=2_000.0)
    assert data.wait_idle() and second != first and data.status(second)["state"] == "done"
    # the tiles the first reading kept were not asked again
    assert served["osm"] - asked_before.get("osm", 0) < data.status(second)["tiles"]
    assert data.estimate(world.AREA, ["buildings"], reach_m=1_000.0, prepared=second)["lacks"]["any"] is False
    # an id of another area, or none known, says nothing
    assert data.estimate(world.AREA, ["road"], prepared="nope")["lacks"] is None


def test_a_window_is_laid_again_from_the_disk_in_the_area_s_own_frame(served, monkeypatch):
    prepared, stack = world.built()
    world.offline(monkeypatch)
    box = (13.600, 44.000, 13.610, 44.010)
    fine = data.window(prepared, box, 12.5)
    assert fine is not None and fine.grid.res_m == 12.5
    assert (fine.grid.lat0, fine.grid.lon0) == (stack.grid.lat0, stack.grid.lon0)
    assert fine.grid.width * fine.grid.height < stack.grid.width * stack.grid.height
    row, col = world.cell(fine, 13.605, 44.005)
    assert fine.presence["road"][row, col - 2:col + 3].max() > 0
    assert fine.presence["road"][row, col + 8] == 0
    assert fine.known["water"][world.cell(fine, 13.605, 44.005)] >= 0.9
    assert len(fine.points["worship"]) == len(stack.points["worship"]) == 1
    assert fine.dropped == stack.dropped and set(fine.presence) == set(g.KINDS)
    assert len(fine.footprint_floors) == len(fine.footprints) and np.nanmax(fine.footprint_floors) == 3.0
    # the same window is the same stack, for the search's cache
    assert data.window(prepared, box, 12.5) is fine
    same = data.window(prepared, box)
    assert same is not None and same.grid.res_m == data.RES_M
    assert np.allclose(same.presence["road"], stack.presence["road"][
        int(round((stack.grid.top - same.grid.top) / data.RES_M)):][:same.grid.height,
        int(round((same.grid.x0 - stack.grid.x0) / data.RES_M)):][:, :same.grid.width], atol=1e-6)
    with pytest.raises(ValueError):
        data.window(prepared, (13.0, 43.0, 14.0, 45.0), 1.0)
    assert data.window("nope", box) is None


def test_a_window_over_tiles_not_on_the_disk_is_none_never_blank(served, monkeypatch):
    prepared, _stack = world.built()
    world.offline(monkeypatch)
    plan = data._plan(world.AREA, [])
    tile = next(job.key for job in plan.jobs if job.source == "osm")
    data._osm_path(tile).unlink()
    south, west, north, east = data._tile_box(tile)
    assert data.window(prepared, (south + 0.001, west + 0.001, north - 0.001, east - 0.001), 20.0) is None


def _nearest(stack: g.MapStack, box: tuple[float, float, float, float]) -> int:
    south, west, north, east = box
    x, y = stack.grid.xy(np.array((south + north) / 2), np.array((west + east) / 2))
    middles = np.array([outline.mean(axis=0) for outline in stack.footprints])
    return int(np.argmin(np.hypot(middles[:, 0] - x, middles[:, 1] - y)))


def test_each_footprint_keeps_its_height_starting_level_and_floors(served, monkeypatch):
    monkeypatch.setattr(data, "DETAIL_MARGIN_M", 2_500.0)
    _id, stack = world.built()
    count = len(stack.footprints)
    for said in (stack.footprint_height_m, stack.footprint_min_height_m, stack.footprint_floors):
        assert said.shape == (count,) and said.dtype == np.float32
    # Overture's: a height, the ground it starts on, and floors when it says them
    tall = _nearest(stack, world.TALL[0])
    assert (stack.footprint_height_m[tall], stack.footprint_min_height_m[tall], stack.footprint_floors[tall]) == (
        9.0, 0.0, 3.0)
    # the tiles': OpenMapTiles' render heights, and no floors
    far = _nearest(stack, world.FAR_HOUSE)
    assert (stack.footprint_height_m[far], stack.footprint_min_height_m[far]) == (12.0, 3.0)
    assert np.isnan(stack.footprint_floors[far])
    others = np.setdiff1d(np.arange(count), [tall, far])
    assert np.isnan(stack.footprint_height_m[others]).all() and np.isnan(stack.footprint_floors[others]).all()


def test_a_big_area_laid_coarse_is_refined_by_windows_round_its_clusters(served, monkeypatch):
    # a 40 km square read for roads alone, laid at 100 m: the search's coarse pass reads it, its fine pass
    # asks a window round each cluster of top cells, never the whole area at the fine cell
    area = _square(13.605, 44.005, 40.0)
    monkeypatch.setattr(data, "STACK_BYTES", 200_000 * (data._CELL_BYTES_KIND + data._CELL_BYTES_LAYING))
    prepared = data.prepare(area, ["road"], reach_m=100.0)
    assert data.wait_idle(120) and data.status(prepared)["state"] == "done"
    stack = data.stack(prepared)
    assert stack is not None and stack.grid.res_m >= 90.0
    world.offline(monkeypatch)
    south, west, north, east = data._plan(area, ["road"], 100.0).grid.bounds()
    with pytest.raises(ValueError):
        data.window(prepared, (south, west, north, east), 12.5)  # 10 million cells: the area is too big for it
    clusters = [(13.600, 44.000, 13.612, 44.012), (13.585, 43.998, 13.596, 44.010)]
    for box in clusters:
        fine = data.window(prepared, box, 12.5)
        assert fine is not None and fine.grid.res_m == 12.5
        assert fine.grid.width * fine.grid.height <= 120 * 120
        row, col = world.cell(fine, (box[0] + box[2]) / 2, 44.005)
        assert fine.presence["road"][row, col - 2:col + 3].max() > 0  # the road through both
        assert fine.presence["road"][row, col + 16] == 0  # and nothing 200 m off, which 100 m cells blur
        coarse = world.cell(stack, (box[0] + box[2]) / 2, 44.005)
        assert stack.presence["road"][coarse] < fine.presence["road"][row, col - 2:col + 3].max()


def test_the_reach_is_as_far_as_the_lenses_and_heights_the_search_tries(served):
    drawn = g.Clue("d1", "road", how="photo", shape=g.Shape("line", ((0.0, 50.0), (0.0, 100.0))))
    said = score.Camera(70.0, 1.6)
    widest = score.Camera(100.0, 1.6, search_lens=True, search_height=True)
    # the lens and the eye said: the shape is laid where it was drawn
    at_said = data.estimate(world.AREA, clues=[drawn], camera=said)["reach_m"]
    assert at_said == pytest.approx(score.reach_of([drawn], scale=1.0))
    # a 100° lens drawn, the lens and the height searched: a 55° lens from 8 m lays it 11.4 times out
    scale = score.scale_of(widest)
    assert scale == pytest.approx(11.44, abs=0.01) and scale > score.SCALE_MOST
    at_widest = data.estimate(world.AREA, clues=[drawn], camera=widest)["reach_m"]
    assert at_widest == pytest.approx(min(score.reach_of([drawn], scale=scale), data.FAR_MARGIN_M))
    # no camera sent: as far as any search tries
    unknown = data.estimate(world.AREA, clues=[drawn])["reach_m"]
    assert unknown == pytest.approx(score.reach_of([drawn], scale=score.SCALE_MOST))
    assert at_said < unknown < at_widest
