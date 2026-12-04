"""The shared vocabulary of Landmarks: angles, the flat ground and a clue's slack (engine/landmarks/grid.py)."""

from __future__ import annotations

import numpy as np
import pytest

from azimut.engine.landmarks import grid as g


def test_a_point_straight_ahead_lies_along_the_heading():
    ahead = np.array([[0.0, 1000.0]])
    east = g.to_world(ahead, 90.0)
    assert east[0] == pytest.approx([1000.0, 0.0], abs=1e-6)
    assert g.azimuth(*g.to_world(ahead, 212.0)[0]) == pytest.approx(212.0)


def test_a_point_to_the_right_turns_with_the_heading():
    right = np.array([[500.0, 0.0]])
    assert g.to_world(right, 0.0)[0] == pytest.approx([500.0, 0.0], abs=1e-6)  # right of north is east
    assert g.azimuth(*g.to_world(right, 30.0)[0]) == pytest.approx(120.0)


def test_the_grid_round_trips_and_puts_north_on_row_zero():
    area = [(12.60, 43.40), (12.65, 43.40), (12.65, 43.46), (12.60, 43.46)]
    grid = g.Grid.around(area, 25.0, margin_m=500.0)
    lat, lon = np.array([12.62, 12.64]), np.array([43.41, 43.45])
    back = grid.latlon(*grid.xy(lat, lon))
    assert back[0] == pytest.approx(lat) and back[1] == pytest.approx(lon)
    xs, ys = grid.centres()
    assert xs.shape == grid.shape and ys[0, 0] > ys[-1, 0]
    col, row = grid.cell(np.array([grid.x0 + 1.0]), np.array([grid.top - 1.0]))
    assert 0 <= col[0] < 1 and 0 <= row[0] < 1
    south, west, north, east = grid.bounds()
    assert south < 12.60 < 12.65 < north and west < 43.40 < 43.46 < east


def test_a_coarser_grid_covers_the_same_ground():
    grid = g.Grid.around([(0.0, 0.0), (0.1, 0.1)], 25.0)
    coarse = grid.coarser(8)
    assert coarse.res_m == 200.0
    assert coarse.width * coarse.res_m >= grid.width * grid.res_m


def test_a_said_band_is_searched_twice_as_wide_and_a_measure_tighter():
    said = g.Clue("a", "road", bearing=10.0, band="mid")
    assert said.reach() == (150.0, 4000.0)
    measured = g.Clue("b", "road", bearing=10.0, distance_m=800.0)
    near, far = measured.reach()
    assert near == pytest.approx(601.5, abs=0.1) and far == pytest.approx(1064.0)
    assert g.Clue("c", "tower", band="far").reach()[1] == g.REACH_MAX_M


def test_a_clue_off_the_frame_stands_in_its_side_wedge_and_a_mirror_swaps_it():
    left = g.Clue("a", "trees", side="left")
    assert left.span() == g.SIDES["left"]
    assert left.mirrored().side == "right"
    clicked = g.Clue("b", "worship", bearing=-12.0, slack=2.0, shape=g.Shape("polygon", ((-5.0, 100.0), (5.0, 110.0))))
    mirror = clicked.mirrored()
    assert mirror.bearing == 12.0 and mirror.span() == (10.0, 14.0)
    assert mirror.shape is not None and mirror.shape.points[0] == (5.0, 100.0)


def test_the_kinds_stay_few():
    assert len(g.KINDS) <= 8
    assert g.POINT_KINDS <= set(g.KINDS) and g.COMPLETE_KINDS <= set(g.KINDS)


def test_a_drawn_clue_keeps_its_give_and_its_mirror_keeps_everything_else():
    drawn = g.Clue("r", "road", how="plan", shape=g.Shape("line", ((0.0, 0.0), (30.0, 400.0))),
                   give=g.Give(distance=1.5, angle=5.0, metres=10.0), on_eye=True, mapped="maybe")
    mirror = drawn.mirrored()
    assert mirror.how == "plan" and mirror.on_eye and mirror.mapped == "maybe" and mirror.give.angle == 5.0
    assert mirror.shape is not None and mirror.shape.points[1] == (-30.0, 400.0)
    assert g.Clue("c", "tower").how == "click" and g.Clue("c", "tower").mapped == "auto"
