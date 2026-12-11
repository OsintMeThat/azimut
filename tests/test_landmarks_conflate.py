"""Detected roads against the map (engine/landmarks/conflate.py): Rapid's rule, a road cut where it leaves the
map, one road seen by both detectors, and ends laid on the roads they meet. Metres on a flat frame."""

from __future__ import annotations

import numpy as np
import pytest

from azimut.engine.landmarks import conflate as cf
from azimut.engine.landmarks import grid as g


def line(*points: tuple[float, float]) -> np.ndarray:
    return np.array(points, dtype=np.float64)


# a mapped road running east along y = 0 for 2 km
MAPPED = [line((0.0, 0.0), (2000.0, 0.0))]


def test_samples_leave_the_ends_out_and_spread_evenly():
    pts = cf.samples(line((0, 0), (210, 0)), 20)
    assert len(pts) == 20
    assert pts[0, 0] == pytest.approx(10.0) and pts[-1, 0] == pytest.approx(200.0)
    assert np.allclose(np.diff(pts[:, 0]), 10.0)


def test_the_index_answers_distances_to_the_lines_not_only_their_vertices():
    rng = np.random.default_rng(4)
    lines = [rng.uniform(-500, 500, (rng.integers(2, 6), 2)) for _ in range(40)]
    index = cf.Index(lines, 15.0)
    pts = rng.uniform(-500, 500, (3000, 2))
    got = index.distance(pts, 15.0)
    # brute force: distance to every segment
    best = np.full(len(pts), np.inf)
    for part in lines:
        for a, b in zip(part[:-1], part[1:]):
            ab = b - a
            t = np.clip(((pts - a) @ ab) / max(ab @ ab, 1e-12), 0, 1)
            best = np.minimum(best, np.hypot(*(pts - (a + t[:, None] * ab)).T))
    inside = best <= 14.0
    assert inside.sum() > 50
    # read on points STEP_M apart, kept as float32 (a millimetre): never under the true distance, at most
    # half a step aside over it
    assert np.all(got[inside] >= best[inside] - 1e-3)
    assert np.all(got[inside] <= np.hypot(best[inside], cf.STEP_M / 2) + 1e-3)
    assert np.all(np.isinf(got[best > 15.05]))
    with pytest.raises(ValueError):
        index.pairs(pts, 16.0)


def test_a_road_the_map_holds_goes_and_one_it_lacks_stays_whole():
    along = line((100, 6), (900, 7))  # the mapped road, drawn 6 m off by the detector
    away = line((100, 300), (400, 320), (800, 300))
    result = cf.conflate(MAPPED, meta=[(along, False), (away, True)])
    assert [road.origin for road in result.roads] == [cf.META]
    kept = result.roads[0]
    assert kept.track and np.allclose(kept.points, away)
    assert result.read_m[cf.META] == pytest.approx(cf.length(along) + cf.length(away), rel=1e-6)
    assert result.kept_m[cf.META] == pytest.approx(cf.length(away), rel=1e-6)


def test_the_distance_is_read_at_ten_metres_not_rapid_s_five():
    offset = line((100, 8), (900, 8))  # 8 m off: under Rapid's 5 m a new road, here the mapped one
    assert cf.conflate(MAPPED, meta=[(offset, False)]).roads == []
    assert len(cf.conflate(MAPPED, meta=[(offset, False)], near=5.0).roads) == 1


def test_a_road_crossing_the_map_is_kept_its_crossing_is_not_the_road():
    across = line((1000, -400), (1000, 400))
    result = cf.conflate(MAPPED, microsoft=[across])
    assert len(result.roads) == 1 and result.roads[0].origin == cf.MICROSOFT


def test_a_road_that_joins_the_map_then_leaves_it_keeps_the_stretch_away():
    # 600 m along the mapped road, then 700 m north: Rapid would drop it all (more than 20% near)
    joined = line((200, 4), (800, 4), (800, 700))
    result = cf.conflate(MAPPED, microsoft=[joined])
    assert len(result.roads) == 1
    kept = result.roads[0].points
    assert cf.length(kept) == pytest.approx(700, abs=20)
    assert kept[-1].tolist() == pytest.approx([800, 700])
    # the end where it was cut is laid on the mapped road, so the junction stands on the map
    assert kept[0][1] == pytest.approx(0.0, abs=1.0)
    assert result.roads[0].cut == (True, False)


def test_a_short_stretch_away_is_not_a_road_of_its_own():
    wobble = line((200, 4), (500, 4), (520, 25), (540, 4), (900, 4))  # a 40 m loop out: noise
    assert cf.conflate(MAPPED, microsoft=[wobble]).roads == []


def test_an_end_near_a_mapped_road_is_laid_on_it():
    spur = line((500, 6), (500, 400))  # starts 6 m short of the road
    result = cf.conflate(MAPPED, meta=[(spur, False)])
    assert result.roads[0].points[0].tolist() == pytest.approx([500.0, 0.0], abs=1.0)
    assert result.roads[0].points[-1].tolist() == pytest.approx([500.0, 400.0])
    far = cf.conflate(MAPPED, meta=[(line((500, 30), (500, 400)), False)])
    assert far.roads[0].points[0].tolist() == pytest.approx([500.0, 30.0])


def test_a_road_both_detectors_saw_is_one_road_said_by_both():
    meta = line((100, 500), (900, 503))
    micro = line((90, 497), (910, 500))
    result = cf.conflate(MAPPED, meta=[(meta, True)], microsoft=[micro])
    assert [road.origin for road in result.roads] == [cf.BOTH]
    assert np.allclose(result.roads[0].points, micro)  # Microsoft's line, the newer imagery
    assert result.kept_m[cf.BOTH] == pytest.approx(cf.length(micro))


def test_a_microsoft_line_both_saw_in_part_is_cut_where_meta_stops():
    meta = line((100, 500), (600, 500))
    micro = line((100, 503), (1500, 503))
    result = cf.conflate([], meta=[(meta, False)], microsoft=[micro])
    said = {road.origin: cf.length(road.points) for road in result.roads}
    assert len(result.roads) == 2 and set(said) == {cf.BOTH, cf.MICROSOFT}
    assert said[cf.BOTH] == pytest.approx(500, abs=15)
    assert sum(said.values()) == pytest.approx(1400, abs=1)


def test_one_detector_s_copies_are_one_road_the_longest_kept():
    long = line((0, 500), (1000, 500))
    copy = line((100, 502), (700, 502))
    other = line((0, 900), (1000, 900))
    result = cf.conflate([], meta=[(copy, False), (long, False), (other, False)])
    kept = sorted(cf.length(road.points) for road in result.roads)
    assert kept == pytest.approx([1000.0, 1000.0])


def _cells() -> cf.Raster:
    """The mapped road along y = 0 as a 25 m grid's cells."""
    grid = g.Grid(0.0, 0.0, 25.0, -1000.0, -1000.0, 80, 80)
    held = np.zeros(grid.shape, dtype=bool)
    cols, rows = grid.cell(np.arange(-1000, 1000, 5.0), np.zeros(400))
    held[np.floor(rows).astype(int), np.floor(cols).astype(int)] = True
    return cf.Raster(grid, held)


def test_a_map_too_dense_for_its_centrelines_is_read_on_its_cells():
    along = line((-800, 3), (800, 3))
    away = line((-800, 300), (800, 300))
    spur = line((0, 6), (0, 250))  # 6 m short of the road: on the cells, no end is laid on it
    result = cf.conflate(_cells(), meta=[(along, False), (away, False), (spur, False)])
    assert sorted(road.points[0][1] for road in result.roads) == [6.0, 300.0]


def test_centrelines_past_the_most_points_are_read_on_the_cells(monkeypatch):
    mapped = [line((-1000, 0), (1000, 0))]
    spur = line((0, 6), (0, 250))
    assert cf.dense_count(mapped) == 801  # 2 km at 2.5 m, both ends
    laid = cf.conflate(mapped, meta=[(spur, False)], cells=_cells())
    assert laid.roads[0].points[0][1] == pytest.approx(0.0, abs=1.0)  # read on the centreline: laid on it
    monkeypatch.setattr(cf, "DENSE_MAX", 800)
    coarse = cf.conflate(mapped, meta=[(spur, False)], cells=_cells())
    assert coarse.roads[0].points[0][1] == 6.0  # read on the cells


def test_the_mapped_roads_are_read_a_few_vertices_at_a_time_as_float32():
    rng = np.random.default_rng(2)
    lines = [rng.uniform(-3000, 3000, (int(rng.integers(1, 9)), 2)) for _ in range(300)]
    whole, owner = cf._dense(lines, cf.STEP_M, chunk=10**9)
    parts, owner_parts = cf._dense(lines, cf.STEP_M, chunk=7)
    assert whole.dtype == np.float32 and np.array_equal(whole, parts) and np.array_equal(owner, owner_parts)
    assert len(whole) == cf.dense_count(lines)


def test_nothing_read_is_nothing_kept():
    result = cf.conflate(MAPPED)
    assert result.roads == [] and result.read_m == {cf.META: 0.0, cf.MICROSOFT: 0.0}
    assert cf.conflate([], meta=[(line((0, 0), (0, 0)), False)]).roads == []
