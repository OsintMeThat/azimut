"""Outlines and lines for the Landmarks search (engine/landmarks/shapes.py) and its words (explain.py)."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from azimut.engine.landmarks import explain, shapes

L = np.array([(0, 0), (30, 0), (30, 10), (10, 10), (10, 25), (0, 25)], float)


def turned(points: np.ndarray, degrees: float, scale: float = 1.0, at: tuple[float, float] = (0, 0)) -> np.ndarray:
    r = np.radians(degrees)
    rot = np.array([[np.cos(r), -np.sin(r)], [np.sin(r), np.cos(r)]])
    return points @ rot.T * scale + np.array(at)


def test_moments_match_opencv_and_keep_their_precision_far_from_the_origin():
    near = turned(L, 33.0, at=(3.0, 2.0))
    cv = cv2.moments(near.reshape(-1, 1, 2).astype(np.float32))
    row = shapes.moments([near, near[::-1]])
    assert row[0, 0] == pytest.approx(cv["m00"], rel=1e-5)
    assert row[0, 0] == pytest.approx(450.0) and row[1, 0] == pytest.approx(450.0)  # either way round
    assert row[0, 1:3] == pytest.approx([cv["m10"] / cv["m00"], cv["m01"] / cv["m00"]], abs=1e-4)
    for k, name in enumerate(("mu20", "mu11", "mu02", "mu30", "mu21", "mu12", "mu03"), start=3):
        assert row[0, k] == pytest.approx(cv[name], rel=1e-4, abs=1e-3)
    assert shapes.hu(row)[0] == pytest.approx(cv2.HuMoments(cv).ravel()[:4], rel=1e-4)
    far = shapes.moments([near + (12_000.0, -8_000.0)])[0]
    assert far[1:3] == pytest.approx(row[0, 1:3] + (12_000.0, -8_000.0))
    assert far[3:] == pytest.approx(row[0, 3:], rel=1e-6, abs=1e-6)


def test_two_touching_shapes_add_up_to_their_union():
    a = np.array([(0, 0), (30, 0), (30, 10), (0, 10)], float)
    b = np.array([(0, 10), (10, 10), (10, 25), (0, 25)], float)
    joined = shapes.combine(shapes.moments([a]), shapes.moments([b]))
    assert joined[0] == pytest.approx(shapes.moments([L])[0], rel=1e-9, abs=1e-6)


def test_the_descriptor_tells_an_l_from_rectangles_whatever_its_turn_and_size():
    drawn = shapes.descriptor(shapes.moments([L]))[0]
    ls = [turned(L, 70.0, 1.3, (500, 500)), L + np.random.default_rng(0).normal(0, 0.8, L.shape),
          np.array([(0, 0), (28, 0), (28, 11), (11, 11), (11, 24), (0, 24)], float)]
    rects = [np.array([(0, 0), (w, 0), (w, h), (0, h)], float) for w, h in ((30, 25), (30, 10), (40, 8), (20, 15))]
    near = shapes.apart(shapes.descriptor(shapes.moments(ls)), drawn)
    far = shapes.apart(shapes.descriptor(shapes.moments(rects)), drawn)
    assert near.max() < shapes.OUTLINE_FIT < far.min()


def test_an_l_split_in_two_rectangles_fits_as_one_and_size_is_held_apart():
    a = np.array([(0, 0), (30, 0), (30, 10), (0, 10)], np.float32) + 1000
    b = np.array([(0, 10), (10, 10), (10, 25), (0, 25)], np.float32) + 1000
    loose = np.array([(0, 0), (30, 0), (30, 12), (0, 12)], np.float32) + (1060, 1000)  # 30 m off: no pair
    big = turned(L, 0, 2.5, (-500, 0)).astype(np.float32)
    found = shapes.outlines([a, b, loose, big])
    assert [tuple(p) for p in found.pairs] == [(0, 1)]
    fit = shapes.fits(found, L)
    assert len(fit.x) == 1 and 0 < fit.fit[0] <= 1
    assert (fit.x[0], fit.y[0]) == pytest.approx(tuple(shapes.moments([L + 1000])[0, 1:3]))
    # a pair whose boxes touch but whose edges stand apart is not one shape
    c = np.array([(0, 0), (30, 0), (30, 10)], float)
    d = np.array([(0, 10.5), (10, 25), (0, 25)], float)
    e = np.array([(30.5, 0), (40, 0), (40, 10), (30.5, 10)], float)
    pairs = np.array([[0, 1], [0, 2]])
    assert list(shapes.touching([c, d, e], pairs)) == [False, True]


def test_outlines_scale_to_a_city():
    # rows of houses sharing walls, 100 000 of them
    x = np.repeat(np.arange(500) * 12.0, 200)
    y = np.tile(np.arange(200) * 25.0, 500)
    house = np.array([(0, 0), (12, 0), (12, 9), (0, 9)], np.float32)
    polys = [house + (a, b) for a, b in zip(x, y)]
    found = shapes.outlines(polys)
    assert found.count == 100_000 and len(found.pairs) >= 99_000
    fit = shapes.fits(found, [(0, 0), (12, 0), (12, 9), (0, 9)])
    assert len(fit.x) >= 100_000  # every house, and every two side by side


def test_a_line_is_resampled_evenly():
    pts = shapes.resample([(0, 0), (0, 100), (100, 100)], most=5)
    assert len(pts) == 5 and pts[2] == pytest.approx([0, 100])
    assert len(shapes.resample([(1, 1)])) == 1


def test_the_distance_field_counts_metres():
    mask = np.zeros((20, 20), bool)
    mask[10, 10] = True
    field = shapes.distance_field(mask, 25.0)
    assert field[10, 10] == 0 and field[10, 14] == pytest.approx(100, rel=0.05)
    assert (shapes.distance_field(np.zeros((3, 3), bool), 25.0) > 1e6).all()


def test_the_words_stay_plain():
    assert explain.found("road", 640, 205) == "A road 640 m away at 205°"
    assert explain.found("worship", 1234, 31) == "A place of worship 1.2 km away at 31°"
    assert explain.found("buildings", 300, 120, outline=True) == "A building of that outline 300 m away at 120°"
    assert explain.none_there("road", 150, 4000) == "No road on the map that way, 150 m to 4 km"
    assert explain.none_there("trees", 0, 600) == "No trees on the map that way, within 600 m"
    assert explain.distance(12_400) == "12 km" and explain.distance(2000) == "2 km"
    says = explain.mirror(5, 5, 12, 9)
    assert says == "Mirrored, 9 places match all 5: these landmarks don't tell places apart."
    assert explain.mirror(5, 4, 40, 0) == "Mirrored, no place matches 4 of 5: these landmarks tell places apart."
    assert explain.mirror(5, 5, 40, 3) == "Mirrored, 3 places match all 5, against 40 as clicked."
    assert explain.mirror(0, 0, 0, 0) == ""
    for text in (says, explain.against("rail", 900, 80, thin=True), explain.along("road", 500, 10, 120, False)):
        assert "%" not in text and "—" not in text


def test_a_kind_not_loaded_is_said_plainly():
    assert explain.unloaded("tower") == "Towers weren't loaded for this area: load the map data again."
    assert explain.unloaded("water") == "Water wasn't loaded for this area: load the map data again."
    assert explain.unloaded("worship").startswith("Places of worship weren't loaded")
