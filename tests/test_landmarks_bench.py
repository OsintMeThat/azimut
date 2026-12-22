"""The drone-frame bench's own helpers (scripts/landmarks_bench.py): the map made poorer as reality makes it,
and a frame traced by hand from it. The bench itself runs on real map data, outside the suite."""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from azimut.engine.landmarks import above, data
from azimut.engine.landmarks import grid as g

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "landmarks_bench.py"


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("landmarks_bench", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _stack() -> g.MapStack:
    grid = g.Grid(13.5, 44.0, 25.0, -1000.0, -1000.0, 80, 80)
    stack = g.MapStack(grid)
    stack.presence["road"] = np.zeros(grid.shape, np.float32)
    stack.known["road"] = np.full(grid.shape, 0.9, np.float32)
    stack.origin["road"] = np.zeros(grid.shape, np.uint8)
    return stack


def _roads(bench) -> list:
    return [bench.Road("primary", np.array([[-900.0, 0.0], [900.0, 0.0]])),
            *[bench.Road("track", np.array([[x, 0.0], [x + 30.0, 400.0]])) for x in range(-800, 800, 100)]]


def test_a_line_is_kept_to_its_tile(bench) -> None:
    runs = bench._in_tile(np.array([[-0.1, 0.5], [0.2, 0.5], [0.8, 0.5], [1.2, 0.5]]))
    assert len(runs) == 1 and len(runs[0]) == 4  # from the edge crossing in to the one out


def test_the_map_made_thin_and_off(bench) -> None:
    stack, roads = _stack(), _roads(bench)
    case = bench.Case("x/thin", None, thin=0.5, offset=10.0)
    poor = bench.map_for(data, stack, roads, case, seed=3, seen=[])
    kept = poor.lines["road"]
    assert 4 <= len(kept) < len(roads)  # about half the tracks dropped, the primary road kept
    assert any(abs(float(line[0, 1])) > 0 and abs(float(line[0, 0]) + 900) < 20 for line in kept)
    # each kept road moved, by its own offset and the map's (10 m at most each)
    shifts = [min(float(np.hypot(*(line[0] - road.points[0]))) for road in roads) for line in kept]
    assert 0 < min(shifts) and max(shifts) <= 10.0 * 1.5 + 1e-6
    assert poor.presence["road"].sum() > 0 and poor.detected == {} and poor.mapped == {}
    # the roads it lacks, seen from space instead: kept apart, painted, never centrelines
    seen = bench.map_for(data, stack, roads, bench.Case("x/seen", None, thin=0.5, detected=True), seed=3, seen=[])
    assert seen.detected["road"] and set(seen.detected_origin["road"]) == {"Meta"}
    assert (seen.presence["road"] >= seen.mapped["road"]).all()
    assert (seen.origin["road"] == 4).any()


def test_a_frame_traced_by_hand(bench) -> None:
    stack, roads = _stack(), _roads(bench)
    frame = bench.Frame("x-roads0-nadir", "roads", np.array([0.0, 100.0]), 30.0, "nadir", 0.2, site="x")
    cam = bench.camera_for(above, frame)
    rng = np.random.default_rng(1)
    whole = bench.trace(above, cam, frame, roads, stack, rng, houses=0)
    assert 3 <= len(whole) <= 8
    for element in whole:
        uv = np.asarray(element.points)
        assert element.kind == "road" and (uv > -0.05).all() and (uv < 1.05).all()
    third = bench.trace(above, cam, frame, roads, stack, np.random.default_rng(1), third=True, houses=0)
    spans = [float(np.ptp(np.asarray(e.points)[:, 0])) for e in third]
    assert spans and max(spans) <= 1 / 3 + 0.05
    every = bench.trace(above, cam, frame, roads, stack, np.random.default_rng(1), houses=0, everything=True)
    assert len(every) >= len(whole)


def test_the_truth_is_judged_by_where_its_frame_falls(bench) -> None:
    stack = _stack()
    frame = bench.Frame("x", "roads", np.array([100.0, 50.0]), 40.0, "nadir", 0.2)
    lat, lon = stack.grid.latlon(np.array(100.0), np.array(50.0))
    far_lat, far_lon = stack.grid.latlon(np.array(700.0), np.array(50.0))
    spot = {"against": 0, "found": 3, "of": 3, "score": 0.9, "turn": 42.0, "metres_per_px": 0.21}
    result = {"spots": [{**spot, "frame_centre": [float(far_lat), float(far_lon)]},
                        {**spot, "frame_centre": [float(lat), float(lon)]}]}
    got = bench.judge(stack, result, frame)
    assert got["rank"] == 2 and got["ties_above"] == 1 and got["err_m"] < 1.0
    assert math.isclose(got["scale_err"], 0.05, abs_tol=1e-3)


def test_a_patch_traced_empty_holds_nothing_on_the_ground(bench) -> None:
    stack, roads = _stack(), _roads(bench)
    # a house beside the road, in the frame
    stack.footprints.append(np.array([[-40.0, 30.0], [-28.0, 30.0], [-28.0, 40.0], [-40.0, 40.0]]))
    frame = bench.Frame("x-roads0-nadir", "roads", np.array([0.0, 100.0]), 30.0, "nadir", 0.2, site="x")
    cam = bench.camera_for(above, frame)
    uv = np.array([[0.2, 0.3], [0.7, 0.6]])
    assert np.allclose(bench._to_frame(cam, frame, bench._to_ground(cam, frame, uv)), uv)
    patches = bench.empty_patches(above, cam, frame, roads, stack, np.random.default_rng(2))
    assert patches and len(patches) <= bench.EMPTY_MOST
    homes = np.concatenate([np.asarray(f) for f in stack.footprints])
    lines = np.concatenate([bench._sampled(r.points, 4.0) for r in roads])
    for patch in patches:
        assert patch.kind == "empty" and patch.shape == "polygon"
        ring = bench._to_ground(cam, frame, np.asarray(patch.points))
        assert not above.above_match._inside(homes, ring).any()
        if patch.none == "both":
            assert not above.above_match._inside(lines, ring).any()
    # traced with the frame's roads when asked, never otherwise
    with_patches = bench.trace(above, cam, frame, roads, stack, np.random.default_rng(1), houses=0,
                               empty=np.random.default_rng(5))
    plain = bench.trace(above, cam, frame, roads, stack, np.random.default_rng(1), houses=0)
    assert any(e.kind == "empty" for e in with_patches) and not any(e.kind == "empty" for e in plain)
    # the rest traced alike: an -empty variant differs from its base by its patches alone
    assert [e for e in with_patches if e.kind != "empty"] == plain
    assert [bench.base_variant(v) for v in ("empty", "thin50-empty", "decoy-empty", "decoy")] == \
        ["clean", "thin50", "decoy", "decoy"]
