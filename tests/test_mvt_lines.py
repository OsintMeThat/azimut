"""Reading the lines of a vector tile (engine/mvt.py `read_lines`), from tiles written by hand."""

from __future__ import annotations

import gzip

import numpy as np
import pytest

from azimut.engine import mvt


def _zigzag(d: int) -> int:
    return (d << 1) ^ (d >> 63)


def _line_geometry(*lines: list[tuple[int, int]], close: bool = False) -> bytes:
    """Lines as the specification writes them: MoveTo the first point, LineTo the rest. The cursor
    carries from one line to the next. `close` adds a ClosePath, which a line may not hold."""
    commands: list[int] = []
    cx = cy = 0
    for line in lines:
        for index, (px, py) in enumerate(line):
            if index == 0:
                commands.append(mvt._command(1, 1))
            elif index == 1:
                commands.append(mvt._command(2, len(line) - 1))
            commands += [_zigzag(px - cx), _zigzag(py - cy)]
            cx, cy = px, py
        if close:
            commands.append(mvt._command(7, 1))
    return b"".join(mvt._varint(c) for c in commands)


def _layer(name: str, *features: tuple[int, bytes, dict]) -> mvt.Layer:
    layer = mvt.Layer(name)
    layer.features.extend(features)
    return layer


def _fractions(points: list[tuple[int, int]], extent: int = mvt.EXTENT) -> list[tuple[float, float]]:
    return [(x / extent, y / extent) for x, y in points]


ROAD = [(0, 0), (100, 0), (100, 200)]
STREAM = [(300, 300), (400, 350)]


def test_one_line_comes_back_where_it_was_put_with_its_properties():
    layer = _layer("transportation", (2, _line_geometry(ROAD), {"class": "primary", "oneway": 1}))
    assert mvt.read_lines(mvt.encode([layer]), "transportation") == [
        (_fractions(ROAD), {"class": "primary", "oneway": 1}),
    ]


def test_a_multiline_is_one_entry_a_line_and_the_cursor_carries_over():
    layer = _layer("waterway", (2, _line_geometry(ROAD, STREAM), {"class": "stream"}))
    assert mvt.read_lines(mvt.encode([layer]), "waterway") == [
        (_fractions(ROAD), {"class": "stream"}),
        (_fractions(STREAM), {"class": "stream"}),
    ]


def test_points_polygons_and_other_layers_are_left_out():
    point = mvt.points_geometry(np.array([5]), np.array([5]))
    square = mvt.rectangles_geometry(np.array([0]), np.array([0]), np.array([10]), np.array([10]))
    roads = _layer("transportation", (1, point, {"class": "a point"}), (3, square, {"class": "pedestrian"}),
                   (2, _line_geometry(ROAD), {"class": "minor"}))
    water = _layer("waterway", (2, _line_geometry(STREAM), {"class": "river"}))
    tile = mvt.encode([water, roads])
    assert mvt.read_lines(tile, "transportation") == [(_fractions(ROAD), {"class": "minor"})]
    assert mvt.read_lines(tile, "waterway") == [(_fractions(STREAM), {"class": "river"})]
    assert mvt.read_lines(tile, "building") == []


def test_a_stretch_in_the_buffer_falls_outside_the_tile():
    beyond = [(-64, 10), (4160, 10)]
    layer = _layer("transportation", (2, _line_geometry(beyond), {}))
    [(points, _)] = mvt.read_lines(mvt.encode([layer]), "transportation")
    assert points[0][0] < 0 < 1 < points[1][0]


def test_a_line_of_one_point_is_dropped():
    lone = mvt._varint(mvt._command(1, 1)) + mvt._varint(_zigzag(7)) + mvt._varint(_zigzag(9))
    layer = _layer("transportation", (2, lone, {}), (2, _line_geometry(ROAD), {"class": "track"}))
    assert mvt.read_lines(mvt.encode([layer]), "transportation") == [(_fractions(ROAD), {"class": "track"})]


def test_a_layer_s_own_extent_is_kept():
    body = _layer("transportation", (2, _line_geometry(ROAD), {})).encode()
    extent = mvt._varint(5 << 3) + mvt._varint(mvt.EXTENT)
    assert body.endswith(extent)
    small = mvt._field(3, body[: -len(extent)] + mvt._varint(5 << 3) + mvt._varint(512))
    assert mvt.read_lines(small, "transportation") == [(_fractions(ROAD, 512), {})]


def test_a_gzipped_tile_is_opened_first():
    tile = mvt.encode([_layer("transportation", (2, _line_geometry(ROAD), {"class": "primary"}))])
    assert mvt.read_lines(gzip.compress(tile), "transportation") == mvt.read_lines(tile, "transportation")


def test_a_tile_cut_short_a_closed_line_or_not_a_tile_is_refused():
    tile = mvt.encode([_layer("transportation", (2, _line_geometry(ROAD), {}))])
    with pytest.raises(ValueError):
        mvt.read_lines(tile[:-3], "transportation")
    closed = mvt.encode([_layer("transportation", (2, _line_geometry(ROAD, close=True), {}))])
    with pytest.raises(ValueError):
        mvt.read_lines(closed, "transportation")
    with pytest.raises(ValueError):
        mvt.read_lines(b"\x1f\x8b not gzip at all", "transportation")
