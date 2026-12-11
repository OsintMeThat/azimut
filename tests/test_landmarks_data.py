"""The map stack for an area (engine/landmarks/data.py), read from a made-up world with no network."""

from __future__ import annotations

import os
import threading

import numpy as np
import pytest

import landmarksworld as world
from azimut.engine import peaks
from azimut.engine.buildings import model
from azimut.engine.buildings import service as buildings_service
from azimut.engine.landmarks import data
from azimut.engine.landmarks import grid as g


@pytest.fixture()
def served(tmp_workspace, monkeypatch):
    """The made-up world on every source, small margins, and no area left from another test."""
    data.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    asked = world.serve(monkeypatch)
    yield asked
    data.forget()


def _near(points: np.ndarray, stack: g.MapStack, lat: float, lon: float) -> float:
    """Metres from a place to the nearest of some points."""
    x, y = stack.grid.xy(np.array(lat), np.array(lon))
    return float(np.min(np.hypot(points[:, 0] - x, points[:, 1] - y))) if len(points) else np.inf


def test_each_feature_lands_where_the_map_has_it(served):
    _id, stack = world.built()
    presence, origin = stack.presence, stack.origin
    assert stack.grid.res_m == data.RES_M
    row, col = world.cell(stack, 13.605, 44.005)
    road = presence["road"][row, col - 1:col + 2]
    # a road holds a share of the cells it crosses, never the whole, and nothing a hundred metres off
    assert 0 < road.max() < 0.8 and presence["road"][row, col + 4] == 0
    assert origin["road"][row, col - 1:col + 2].max() == data.OSM
    assert presence["water"][world.cell(stack, 13.603, 44.002)] == 1.0
    assert presence["water"][world.cell(stack, 13.608, 44.009)] > 0  # the river
    assert presence["trees"][world.cell(stack, 13.607, 44.007)] == 1.0
    assert presence["field"][world.cell(stack, 13.6015, 44.008)] == 1.0
    assert presence["trees"][world.cell(stack, 13.6015, 44.008)] == 0
    house_row, house_col = world.cell(stack, 13.6051, 44.0041)
    assert presence["buildings"][house_row - 1:house_row + 2, house_col - 1:house_col + 2].max() > 0
    assert _near(stack.points["worship"], stack, *world.MOSQUE) < 15
    assert presence["worship"][world.cell(stack, *world.MOSQUE)] == 1.0
    assert {kind for kind in g.KINDS} <= set(presence) and set(presence) == set(stack.known) == set(origin)
    for kind in g.KINDS:
        assert presence[kind].shape == stack.grid.shape and presence[kind].dtype == np.float32
        assert origin[kind].dtype == np.uint8 and not presence[kind].flags.writeable
    assert stack.credits == list(dict.fromkeys(stack.credits)) and len(stack.credits) == 3
    assert stack.missing == []


def test_the_far_ring_reads_main_features_and_leaves_the_detail_ring_alone(served):
    _id, stack = world.built()
    # the decoy is in the zoom 12 tiles only, inside the detail ring: the zoom 14 tiles have the last word
    assert stack.presence["road"][world.cell(stack, 13.605, 44.003)] == 0
    far = world.cell(stack, 13.605, 44.050)
    assert stack.presence["road"][far] > 0 and stack.origin["road"][far] == data.OSM
    # no buildings, worship or towers are read out there: their absence says nothing
    assert stack.known["buildings"][far] == 0 and stack.known["worship"][far] == 0
    assert stack.known["road"][far] > 0


def test_a_field_s_outline_and_the_footprints_are_kept_in_metres(served):
    _id, stack = world.built()
    south, west, north, east = world.FARM
    x0, y0 = stack.grid.xy(np.array(south), np.array(west))
    x1, y1 = stack.grid.xy(np.array(north), np.array(east))
    sizes = [(np.ptp(p[:, 0]), np.ptp(p[:, 1])) for p in stack.parcels]
    assert any(abs(w - (x1 - x0)) < 5 and abs(h - (y1 - y0)) < 5 for w, h in sizes)
    assert all(p.dtype == np.float32 and p.shape[1] == 2 for p in stack.parcels + stack.footprints)
    # Overture's houses, each about 11 m a side, where they stand
    assert len(stack.footprints) == len(world.HOUSES) + 1
    s, w, n, e = world.HOUSES[0]
    assert _near(np.array([f.mean(axis=0) for f in stack.footprints]), stack, (s + n) / 2, (w + e) / 2) < 3


def test_overture_fills_the_buildings_openstreetmap_lacks(served):
    _id, stack = world.built()
    s, w, n, e = world.HOUSES[27]
    spot = world.cell(stack, (s + n) / 2, (w + e) / 2)
    assert stack.presence["buildings"][spot] > 0 and stack.origin["buildings"][spot] == data.OVERTURE
    house = world.cell(stack, 13.6051, 44.0041)
    assert stack.origin["buildings"][house] in (data.OSM, 0)


def test_towers_and_minarets_come_from_overture_s_base_theme(served):
    _id, stack = world.built()
    assert _near(stack.points["tower"], stack, *world.TOWER) < 3
    assert len(stack.points["tower"]) == 1  # the street lamp is not a tower
    # the minaret stands where OpenStreetMap's mosque is: one landmark, OpenStreetMap's
    assert len(stack.points["worship"]) == 1
    assert stack.origin["worship"][world.cell(stack, *world.MOSQUE)] == data.OSM
    assert stack.origin["tower"][world.cell(stack, *world.TOWER)] == data.OVERTURE


def test_worldcover_fills_the_land_cover_the_map_lacks(served):
    _id, stack = world.built()
    spot = world.cell(stack, 13.5925, 43.9925)
    assert stack.presence["trees"][spot] == pytest.approx(1.0) and stack.origin["trees"][spot] == data.WORLDCOVER_ORIGIN
    assert stack.presence["trees"][world.cell(stack, 13.5925, 44.020)] == 0
    assert any("WorldCover" in credit for credit in stack.credits)


def test_estimate_counts_the_tiles_and_what_the_disk_holds_without_the_network(served, monkeypatch):
    world.offline(monkeypatch)
    before = data.estimate(world.AREA, [])
    assert before["too_big"] is False and before["reason"] is None
    assert before["tiles"] > 0 and before["cached"] == 0 and before["megabytes"] > 0
    world.serve(monkeypatch)
    world.built()
    world.offline(monkeypatch)
    after = data.estimate(world.AREA, [])
    sources = {name: {**entry, "cached": entry["tiles"], "megabytes": 0.0} for name, entry in before["sources"].items()}
    assert after == {**before, "cached": before["tiles"], "megabytes": 0.0, "sources": sources}
    assert sum(entry["tiles"] for entry in before["sources"].values()) == before["tiles"]


def test_the_kinds_asked_decide_the_sources_read(served, monkeypatch):
    water_only = data.estimate(world.AREA, ["water"])
    everything = data.estimate(world.AREA, [])
    assert water_only["tiles"] < everything["tiles"]
    _id, stack = world.built(("water",))
    assert served["overture"] == 0 and served["base"] == 0
    assert stack.presence["road"].max() == 0 and stack.known["road"].max() == 0
    assert stack.presence["water"].max() == 1.0
    with pytest.raises(ValueError):
        data.estimate(world.AREA, ["volcano"])


def test_an_area_too_big_is_said_before_anything_is_read(served, monkeypatch):
    monkeypatch.setattr(data, "STACK_BYTES", 1000)
    said = data.estimate(world.AREA, [])
    assert said["too_big"] is True and "too big" in said["reason"]
    with pytest.raises(ValueError, match="too big"):
        data.prepare(world.AREA, [])
    monkeypatch.setattr(data, "STACK_BYTES", 10**12)
    monkeypatch.setattr(data, "MAX_TILES", {**data.MAX_TILES, "osm": 0})
    said = data.estimate(world.AREA, [])
    assert said["too_big"] is True and "tiles of OpenStreetMap" in said["reason"]
    assert sum(served.values()) == 0


def test_a_malformed_area_is_refused():
    with pytest.raises(ValueError):
        data.estimate([(13.6, 44.0), (13.61, 44.01)], [])
    with pytest.raises(ValueError):
        data.estimate([(13.6, 44.0), (13.61, 44.01), (91.0, 44.0)], [])
    with pytest.raises(ValueError):
        data.estimate([(13.6, 44.0), (13.61, 44.01), (float("nan"), 44.0)], [])


def test_a_second_reading_comes_from_the_disk(served, monkeypatch):
    _id, first = world.built()
    road = np.array(first.presence["road"])
    data.forget()
    world.offline(monkeypatch)
    prepared, again = world.built()
    assert data.status(prepared)["state"] == "done" and again.missing == []
    assert np.array_equal(again.presence["road"], road)
    assert len(again.footprints) == len(first.footprints)


def test_progress_and_the_same_area_s_id(served):
    prepared, stack = world.built()
    said = data.status(prepared)
    assert set(said) == {"id", "state", "tiles", "done", "megabytes", "missing", "reason", "kinds", "reach_m",
                         "res_m", "detail_zoom", "lost", "seen"}
    assert said["seen"] == ""  # Meta's archive holds no road here
    assert said["kinds"] == list(g.KINDS) and said["res_m"] == data.RES_M and said["lost"] == {}
    assert said["reason"] is None
    assert said["state"] == "done" and said["done"] == said["tiles"] > 0 and said["megabytes"] >= 0
    assert data._records[prepared].received > 0  # the bytes that came over the (made-up) network
    assert data.prepare(world.AREA, []) == prepared and data.stack(prepared) is stack
    assert data.area_of(prepared) == world.AREA
    assert data.area_of("nope") is None and data.stack("nope") is None
    with pytest.raises(KeyError):
        data.status("nope")
    data.cancel("nope")  # nothing to stop


def test_a_reading_can_be_cancelled_and_started_again(served, monkeypatch):
    gate = threading.Event()
    world.serve(monkeypatch, gate=gate)
    prepared = data.prepare(world.AREA, [])
    assert data.status(prepared)["state"] == "running"
    data.cancel(prepared)
    assert data.status(prepared)["state"] == "cancelled"
    gate.set()
    assert data.wait_idle()
    assert data.status(prepared)["state"] == "cancelled" and data.stack(prepared) is None
    assert data.prepare(world.AREA, []) == prepared
    assert data.wait_idle() and data.status(prepared)["state"] == "done"
    assert data.stack(prepared) is not None


def test_a_source_that_fails_is_said_and_the_rest_is_read(served, monkeypatch):
    def refuse(z, x, y):
        raise model.BuildingsUnavailable("Overture's buildings could not be read just now")

    monkeypatch.setattr(data, "_overture_fetch", refuse)
    prepared, stack = world.built()
    assert data.status(prepared)["state"] == "done"
    assert stack.missing == ["Overture buildings"] == data.status(prepared)["missing"]
    assert stack.footprints and stack.origin["buildings"].max() == data.OSM  # OpenStreetMap's alone
    assert stack.presence["road"].max() > 0


def test_a_host_that_keeps_failing_is_given_up(served, monkeypatch):
    monkeypatch.setattr(data, "WINDOW", 1)
    asked = []

    def down(z, x, y):
        asked.append((z, x, y))
        raise peaks.PeaksUnavailable("OpenFreeMap could not be reached a moment ago")

    monkeypatch.setattr(peaks, "fetch_vector_tile", down)
    plan = data._plan(world.AREA, [])
    assert sum(job.source in ("osm", "osm-far") for job in plan.jobs) > data.GIVE_UP_AFTER
    prepared, stack = world.built()
    assert len(asked) == data.GIVE_UP_AFTER
    assert stack.missing == ["OpenStreetMap"]
    # a blank map is never an empty land: nothing about roads can be trusted
    assert stack.presence["road"].max() == 0 and stack.known["road"].max() == 0
    assert data.status(prepared)["done"] == len(plan.jobs)


def test_nothing_read_at_all_is_a_failure(served, monkeypatch):
    world.offline(monkeypatch)
    prepared, stack = world.built()
    assert stack is None and data.status(prepared)["state"] == "failed"
    assert "OpenStreetMap" in data.status(prepared)["missing"]
    assert data.status(prepared)["reason"] == data.NOTHING_READ


def test_a_dense_base_tile_is_left_out_and_said(served, monkeypatch):
    def dense(z, x, y):
        raise data._TooDense()

    monkeypatch.setattr(data, "_base_fetch", dense)
    _id, stack = world.built()
    assert stack.missing == ["Overture towers and minarets (part of the area)"]
    assert len(stack.points["tower"]) == 0
    assert stack.known["tower"].max() == 0


def test_the_base_archive_refuses_a_tile_past_the_cap(monkeypatch):
    monkeypatch.setattr(data.pmtiles, "_http_read", lambda url, offset, length: b"x" * length)
    assert data._capped_read("u", 0, 100) == b"x" * 100
    with pytest.raises(data._TooDense):
        data._capped_read("u", 0, data.BASE_TILE_MAX + 1)


def test_a_worldcover_file_the_bucket_lacks_is_open_sea(served, monkeypatch):
    def lacking(name, row, column, reading):
        served["worldcover"] += 1
        return None

    monkeypatch.setattr(data, "_worldcover_fetch", lacking)
    _id, stack = world.built()
    assert stack.missing == [] and not any("WorldCover" in credit for credit in stack.credits)
    assert served["worldcover"] >= 1
    assert data.estimate(world.AREA, [])["cached"] == data.estimate(world.AREA, [])["tiles"]


def test_a_worldcover_block_is_read_from_its_file(monkeypatch):
    class Tiff:
        width = height = 36_000
        windows: list[tuple[int, ...]] = []

        def __init__(self, read):
            self._lock = threading.Lock()
            self._cache = {1: "decoded"}

        def window(self, band, x0, y0, x1, y1):
            Tiff.windows.append((band, x0, y0, x1, y1))
            return np.zeros((y1 - y0, x1 - x0), dtype=np.uint8)

    monkeypatch.setattr(data.cog, "GeoTiff", Tiff)
    reading = data._Reading(lambda size: None)
    block = data._worldcover_fetch(data.worldcover_name(12, 42), 35, 2, reading)
    assert block.shape == (36_000 - 35 * 1024, 1024)
    assert Tiff.windows == [(0, 2048, 35 * 1024, 3072, 36_000)]

    def absent(name, reading):
        def read(offset, length):
            raise data._Absent()
        return read

    monkeypatch.setattr(data, "_range_reader", absent)
    monkeypatch.setattr(data.cog, "GeoTiff", lambda read: read(0, 8))
    assert data._worldcover_fetch(data.worldcover_name(-3, -60), 0, 0, data._Reading(lambda size: None)) is None


def test_worldcover_files_are_named_by_their_south_west_corner():
    assert data.worldcover_name(12, 42) == "ESA_WorldCover_10m_2021_v200_N12E042_Map.tif"
    assert data.worldcover_name(-3, -60) == "ESA_WorldCover_10m_2021_v200_S03W060_Map.tif"
    assert data._corner(data.worldcover_name(-3, -60)) == (-3, -60)
    blocks = data._worldcover_blocks((13.59, 43.99, 13.62, 44.02))
    assert {name for name, *_ in blocks} == {"ESA_WorldCover_10m_2021_v200_N12E042_Map.tif"}
    # 15° N is the file's top: 13.62° N is row 16 of its 1,024-pixel blocks
    assert {row for _, row, _, _ in blocks} == {16}


def test_only_the_last_stacks_stay_in_memory(served, monkeypatch):
    monkeypatch.setattr(data, "STACKS_KEPT", 1)
    first, _ = world.built()
    shifted = [(lat + 0.02, lon) for lat, lon in world.AREA]
    second = data.prepare(shifted, [])
    assert data.wait_idle()
    assert data.stack(first) is None and data.stack(second) is not None
    assert data.status(first)["state"] == "done"
    # asked again, it is read again under the same id, from the disk
    assert data.prepare(world.AREA, []) == first
    assert data.wait_idle()
    assert data.stack(first) is not None and data.stack(second) is None


# -- what an independent review found --------------------------------------------------------

CORRUPT_GZIP = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff" + b"\xff" * 6  # zlib: invalid block type
CORRUPT_ZIP = b"PK\x03\x04" + bytes(40)  # zipfile: not a zip file


def _refuse(*_args):
    raise AssertionError("the network was asked")


def test_overture_tiles_read_from_the_disk_stay_out_of_horizon_s_memory(served, monkeypatch):
    world.built()
    data.forget()
    buildings_service._decoded.clear()
    world.offline(monkeypatch)
    _id, stack = world.built()
    assert stack.missing == [] and len(stack.footprints) == len(world.HOUSES) + 1
    assert len(buildings_service._decoded) == 0


def test_a_tile_horizon_kept_is_read_from_its_file_not_through_its_memory(served, monkeypatch):
    for key in data._plan(world.AREA, []).overture_keys:
        buildings_service._keep(buildings_service.OVERTURE, key, world.overture_tile(*key))
    buildings_service._decoded.clear()
    monkeypatch.setattr(data, "_overture_fetch", _refuse)
    _id, stack = world.built()
    assert stack.missing == [] and len(stack.footprints) == len(world.HOUSES) + 1
    assert len(buildings_service._decoded) == 0
    # Horizon keeps a height, never floors
    assert np.nanmax(stack.footprint_height_m) == 9.0 and np.isnan(stack.footprint_floors).all()


def test_the_buildings_sweep_leaves_an_area_s_overture_tiles(served, monkeypatch):
    world.built()
    data.forget()
    buildings_service.sweep(tiles_budget=0)
    world.offline(monkeypatch)
    _id, stack = world.built()
    assert stack.missing == [] and len(stack.footprints) == len(world.HOUSES) + 1


def test_a_reading_that_cannot_start_fails_and_starts_afresh(served, monkeypatch):
    real = data._Build.__init__

    def no_memory(self, *args):
        raise MemoryError()

    monkeypatch.setattr(data._Build, "__init__", no_memory)
    prepared = data.prepare(world.AREA, [])
    assert data.wait_idle()
    said = data.status(prepared)
    assert said["state"] == "failed" and said["reason"] == data.NO_MEMORY and data.stack(prepared) is None
    monkeypatch.setattr(data._Build, "__init__", real)
    assert data.prepare(world.AREA, []) == prepared
    assert data.wait_idle()
    said = data.status(prepared)
    assert said["state"] == "done" and said["reason"] is None and data.stack(prepared) is not None


def test_a_reading_that_breaks_after_the_tiles_fails_with_a_reason(served, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("a bug")

    monkeypatch.setattr(data.coverage, "say", broken)
    prepared = data.prepare(world.AREA, [])
    assert data.wait_idle()
    said = data.status(prepared)
    assert said["state"] == "failed" and said["reason"] == data.BROKEN and data.stack(prepared) is None


def test_a_tile_that_does_not_decode_is_one_tile_missing(served, monkeypatch):
    plan = data._plan(world.AREA, [])
    bad = next(job.key for job in plan.jobs if job.source == "osm")
    real = peaks.fetch_vector_tile

    def serve(z, x, y):
        return (world.broken_tile(), world.TEMPLATE) if (z, x, y) == bad else real(z, x, y)

    monkeypatch.setattr(peaks, "fetch_vector_tile", serve)
    prepared, stack = world.built()
    assert data.status(prepared)["state"] == "done"
    assert stack.missing == ["OpenStreetMap (part of the area)"]
    assert not data._osm_path(bad).exists()  # asked for again next time, not kept broken


def test_a_kept_file_that_does_not_read_is_asked_for_again(served, monkeypatch):
    _id, first = world.built()
    road = np.array(first.presence["road"])
    data.forget()
    plan = data._plan(world.AREA, [])
    osm = next(job.key for job in plan.jobs if job.source == "osm")
    block = next(job.key for job in plan.jobs if job.source == "worldcover")
    base = next(job.key for job in plan.jobs if job.source == "base")
    data._osm_path(osm).write_bytes(CORRUPT_GZIP)
    data._block_path(*block).write_bytes(CORRUPT_ZIP)
    data._base_path(base).write_bytes(CORRUPT_GZIP)
    data._overture_path(next(iter(plan.overture_keys))).write_bytes(CORRUPT_ZIP)
    asked = world.serve(monkeypatch)
    _id, stack = world.built()
    assert stack.missing == []
    assert dict(asked) == {"osm": 1, "worldcover": 1, "base": 1, "overture": 1}
    assert np.array_equal(stack.presence["road"], road)


def test_a_tile_the_map_lacks_is_trusted_for_nothing(served, monkeypatch):
    plan = data._plan(world.AREA, [])
    sea = next(job.key for job in plan.jobs if job.source == "osm")
    real = peaks.fetch_vector_tile

    def serve(z, x, y):
        return (None, world.TEMPLATE) if (z, x, y) == sea else real(z, x, y)

    monkeypatch.setattr(peaks, "fetch_vector_tile", serve)
    # nor WorldCover: an all-sea 3° tile is a file the bucket lacks
    monkeypatch.setattr(data, "_worldcover_fetch", lambda name, row, column, reading: None)
    _id, stack = world.built()
    west, south, east, north = model.tile_bounds(*sea)
    spot = world.cell(stack, (south + north) / 2, (west + east) / 2)
    assert stack.known["water"][spot] == 0 and stack.known["road"][spot] == 0


def test_water_past_the_detail_ring_is_trusted_less(served):
    _id, stack = world.built()
    near, far = world.cell(stack, 13.605, 44.005), world.cell(stack, 13.605, 44.050)
    assert stack.known["water"][near] >= 0.9 and stack.known["water"][far] <= 0.6


def test_openstreetmap_outlines_are_kept_over_the_whole_detail_ring(served, monkeypatch):
    monkeypatch.setattr(data, "DETAIL_MARGIN_M", 2_500.0)
    s, w, n, e = world.FAR_HOUSE
    key = model.tile_of((s + n) / 2, (w + e) / 2)
    plan = data._plan(world.AREA, [])
    assert key not in plan.overture_keys and any(job.key == key for job in plan.jobs if job.source == "osm")
    _id, stack = world.built()
    middles = np.array([outline.mean(axis=0) for outline in stack.footprints])
    assert _near(middles, stack, (s + n) / 2, (w + e) / 2) < 3


def test_the_cache_is_held_under_its_budget_oldest_first(tmp_workspace):
    folder = data.cache_dir() / "openfreemap" / "14" / "1"
    folder.mkdir(parents=True)
    for index in range(5):
        path = folder / f"{index}.pbf.gz"
        path.write_bytes(bytes(1000))
        os.utime(path, (1000 + index, 1000 + index))
    stale = folder / "9.pbf.gz.1.2.part"
    stale.write_bytes(bytes(1000))
    os.utime(stale, (1000, 1000))
    assert data.sweep(budget=3000) == 3000
    assert sorted(path.name for path in folder.iterdir()) == ["3.pbf.gz", "4.pbf.gz"]


def test_opening_the_workspace_sweeps_the_landmarks_cache(tmp_workspace, monkeypatch):
    from azimut import workspace

    swept = threading.Event()
    monkeypatch.setattr(data, "sweep", lambda: swept.set())
    workspace.open_workspace()
    assert swept.wait(5)
