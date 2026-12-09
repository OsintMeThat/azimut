"""How far the map can be trusted over an area (engine/landmarks/coverage.py)."""

from __future__ import annotations

import gc

import numpy as np
import pytest

import landmarksworld as world
from azimut.engine.landmarks import coverage, data
from azimut.engine.landmarks import grid as g


def _cover(osm=None, everything=None, built_up=None, rect=(0, 2, 0, 2), near=True):
    return coverage.TileCover((14, 0, 0), (0.0, 0.0, 1.0, 1.0), rect, near=near, osm=osm,
                              all=everything, built_up=built_up)


def test_openstreetmap_s_share_of_the_buildings_is_how_complete_it_is():
    assert coverage.share(_cover(27, 7518)) == pytest.approx(27 / 7518)
    assert coverage.completeness(_cover(27, 7518)) == pytest.approx(27 / 7518)
    # Overture a little behind OpenStreetMap is still all of it
    assert coverage.completeness(_cover(12, 10)) == 1.0
    assert coverage.share(_cover(None, 10)) is None and coverage.share(_cover(3, None)) is None


def test_no_building_anywhere_is_open_country_unless_the_land_is_built():
    assert coverage.completeness(_cover(0, 0, built_up=0.0)) > 0.7
    assert coverage.completeness(_cover(0, 0, built_up=None)) > 0.7
    assert coverage.completeness(_cover(0, 0, built_up=0.3)) < 0.5
    # without Overture, built land OpenStreetMap leaves empty is thin, open land is not
    assert coverage.completeness(_cover(0, None, built_up=0.3)) < 0.2
    assert coverage.completeness(_cover(0, None, built_up=0.0)) > 0.6
    assert coverage.completeness(_cover(5, None, built_up=None)) == 0.5


def _reads(shape, osm=True, worldcover=True, base=True, detail=None):
    def full(value):
        return np.full(shape, value, dtype=bool)

    return coverage.Reads(full(osm), full(worldcover), full(base), detail or (0, shape[0], 0, shape[1]))


def test_water_is_trusted_wherever_it_was_read_and_nothing_where_it_was_not():
    shape = (4, 4)
    covers = [_cover(10, 10)]
    both = coverage.known_layers(shape, ["water"], covers, _reads(shape))["water"]
    assert both.dtype == np.float32 and both.min() >= 0.9
    one = coverage.known_layers(shape, ["water"], covers, _reads(shape, worldcover=False))["water"]
    assert 0.8 <= one.max() < both.min()
    none = coverage.known_layers(shape, ["water"], covers, _reads(shape, osm=False, worldcover=False))["water"]
    assert none.max() == 0


def test_kinds_only_openstreetmap_holds_are_trusted_less_where_it_is_thin():
    shape = (2, 4)
    thin = _cover(5, 100, rect=(0, 2, 0, 2))
    full = _cover(100, 100, rect=(0, 2, 2, 4))
    known = coverage.known_layers(shape, g.KINDS, [thin, full], _reads(shape))
    for kind in ("road", "worship", "tower"):
        assert known[kind][0, 0] < known[kind][0, 3], kind
    # Overture's footprints are trusted wherever they were read, OpenStreetMap's thin or not
    assert known["buildings"][0, 0] == known["buildings"][0, 3] >= 0.9
    # WorldCover's kinds hold where it was read, however thin OpenStreetMap is
    assert known["trees"][0, 0] == known["trees"][0, 3] >= 0.8
    no_worldcover = coverage.known_layers(shape, ["trees"], [thin, full], _reads(shape, worldcover=False))
    assert no_worldcover["trees"][0, 0] < no_worldcover["trees"][0, 3] < 0.85
    with pytest.raises(ValueError):
        coverage.known_layers(shape, ["volcano"], [], _reads(shape))


def test_past_the_detail_ring_buildings_and_worship_are_not_trusted():
    shape = (4, 4)
    reads = _reads(shape, detail=(0, 2, 0, 4))
    known = coverage.known_layers(shape, g.KINDS, [_cover(50, 100, rect=(0, 2, 0, 4))], reads)
    assert known["buildings"][3].max() == 0 and known["worship"][3].max() == 0
    assert known["road"][3].min() > 0 and known["road"][3].max() < known["road"][0].max()
    # zoom 12 keeps no streams or ponds: water's absence there rules nothing out
    assert known["water"][0].min() >= 0.9 and known["water"][3].max() <= 0.6


def test_the_thin_map_is_said_in_words():
    assert coverage.say([_cover(15, 100)], overture_asked=True, far_kinds=[], far_km=4) == [
        "OpenStreetMap has 15% of the buildings Overture holds here.",
    ]
    assert coverage.say([_cover(0, 80)], overture_asked=True, far_kinds=[], far_km=4) == [
        "OpenStreetMap has none of the buildings Overture holds here.",
    ]
    # a well-mapped place, or too few buildings to tell, says nothing
    assert coverage.say([_cover(90, 100)], overture_asked=True, far_kinds=[], far_km=4) == []
    assert coverage.say([_cover(1, 10)], overture_asked=True, far_kinds=[], far_km=4) == []
    # tiles past Overture's reach are not counted
    assert coverage.say([_cover(15, 100, near=False)], overture_asked=True, far_kinds=[], far_km=4) == [
        "Without Overture's buildings, how complete OpenStreetMap is here is not known.",
    ]
    assert coverage.say([_cover(0, 0, built_up=0.4), _cover(60, 60)], overture_asked=True, far_kinds=[],
                        far_km=4) == ["Some built-up land here has no building on any map."]
    assert coverage.say([], overture_asked=False, far_kinds=["road", "worship", "buildings", "tower"],
                        far_km=4) == ["Past 4 km from the area, buildings, places of worship and towers are not read."]
    assert coverage.say([], overture_asked=False, far_kinds=["tower"], far_km=4) == [
        "Past 4 km from the area, towers are not read.",
    ]


def test_a_stack_s_lines_live_as_long_as_the_stack():
    grid = g.Grid.around([(0.0, 0.0), (0.01, 0.01), (0.0, 0.01)], 25.0)
    stack = g.MapStack(grid)
    assert coverage.thin_lines(stack) == []
    coverage.remember(stack, ["OpenStreetMap has 15% of the buildings Overture holds here."])
    assert coverage.thin_lines(stack) == ["OpenStreetMap has 15% of the buildings Overture holds here."]
    key = id(stack)
    del stack
    gc.collect()
    other = g.MapStack(grid)
    coverage.remember(other, [])
    assert key not in coverage._said or coverage._said[key][0]() is other
    assert coverage.thin_lines(other) == []


@pytest.fixture()
def served(tmp_workspace, monkeypatch):
    data.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    yield
    data.forget()


def test_an_area_s_tiles_and_lines_from_its_reading(served):
    prepared, stack = world.built()
    said = coverage.tiles(prepared)
    assert said["says"] == coverage.thin_lines(stack)
    # 64 houses Overture holds where OpenStreetMap draws one
    assert said["says"][0] == "OpenStreetMap has 2% of the buildings Overture holds here."
    assert said["says"][-1].startswith("Past 0.6 km from the area")
    listed = said["tiles"]
    assert listed and all(set(tile) == {"bounds", "osm", "all", "share", "built_up"} for tile in listed)
    assert sum(tile["osm"] for tile in listed) == 1 and sum(tile["all"] for tile in listed) == 65
    busy = max(listed, key=lambda tile: tile["all"])
    south, west, north, east = busy["bounds"]
    assert south < 13.607 < north and west < 44.001 < east
    assert busy["share"] < 0.05 and busy["built_up"] > 0
    # where OpenStreetMap holds a fiftieth of the buildings, its roads are trusted less than its water
    spot = world.cell(stack, 13.607, 44.001)
    assert stack.known["road"][spot] < 0.5 < stack.known["water"][spot]
    with pytest.raises(KeyError):
        coverage.tiles("nope")


def test_a_coarser_detail_ring_trusts_nothing_it_no_longer_holds():
    shape = (4, 4)
    reads = _reads(shape, detail=(0, 2, 0, 4))
    covers = [_cover(50, 100, rect=(0, 2, 0, 4))]
    at14 = coverage.known_layers(shape, g.KINDS, covers, reads)
    at13 = coverage.known_layers(shape, g.KINDS, covers, reads, detail_zoom=13)
    at12 = coverage.known_layers(shape, g.KINDS, covers, reads, detail_zoom=12)
    assert at14["worship"][0].min() > 0 and at13["worship"].max() == 0 == at12["worship"].max()
    # zoom 13 still holds the tracks; zoom 12 is trusted as the far ring, every kind
    assert at13["road"][0].max() == at14["road"][0].max() > at12["road"][0].max()
    assert at12["water"][0].max() <= 0.6 < at13["water"][0].min()
    # Overture's buildings hold wherever they were read, whatever the zoom
    assert at13["buildings"][0].min() >= 0.9 and at13["buildings"][3].max() == 0
    marked = np.zeros(shape, dtype=bool)
    marked[0, 0] = True
    only = coverage.Reads(reads.osm, reads.worldcover, reads.base, reads.detail, overture=marked)
    held = coverage.known_layers(shape, ["buildings"], covers, only, detail_zoom=13)["buildings"]
    assert held[0, 0] >= 0.9 and held[0, 1] == 0


def test_what_a_big_area_leaves_out_is_said_once():
    lost = {"worship": "places of worship", "road": "tracks"}
    assert coverage.say([], overture_asked=True, far_kinds=["worship", "tower"], far_km=4, lost=lost) == [
        "Over an area this big, places of worship and tracks are not read.",
        "Past 4 km from the area, towers are not read.",
    ]
