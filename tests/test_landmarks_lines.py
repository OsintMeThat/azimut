"""A drawn line's shape and where drawn lines meet (engine/landmarks/lines.py), held to the drawing pane's
own reading (`sketch/line.js`) on shared cases: tests/fixtures/landmarks_line_shapes.json, which
`sketch/line.cases.test.js` holds line.js to as well."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from azimut.engine.landmarks import lines

CASES = json.loads((Path(__file__).parent / "fixtures" / "landmarks_line_shapes.json").read_text(encoding="utf-8"))


def _close(got, want, path="") -> None:
    if isinstance(want, dict):
        assert set(got) == set(want), path
        for key in want:
            _close(got[key], want[key], f"{path}.{key}")
    elif isinstance(want, list):
        assert len(got) == len(want), path
        for k, (a, b) in enumerate(zip(got, want)):
            _close(a, b, f"{path}[{k}]")
    elif isinstance(want, float):
        assert got == pytest.approx(want, abs=1e-5), path
    else:
        assert got == want, path


@pytest.mark.parametrize("case", CASES["shapes"], ids=lambda case: case["name"])
def test_a_line_s_shape_reads_as_the_drawing_pane_reads_it(case):
    points = [p if None not in p else (float("nan"), 0.0) for p in case["points"]]
    _close(lines.as_json(lines.line_shape(points)), case["shape"])


@pytest.mark.parametrize("case", CASES["junctions"], ids=lambda case: case["name"])
def test_lines_meet_where_the_drawing_pane_has_them_meet(case):
    _close(lines.as_json(lines.find_junctions(case["lines"])), case["junctions"])


def test_a_bend_says_where_which_way_and_how_sharp():
    shape = lines.line_shape([(0, 0), (0, 200), (100, 373.2)])
    assert shape is not None and len(shape.bends) == 1 and len(shape.parts) == 2
    bend = shape.bends[0]
    assert bend.at == pytest.approx(200) and bend.turn == "right" and bend.angle == pytest.approx(30, abs=0.01)
    assert [round(p.bearing) for p in shape.parts] == [0, 30]
    assert lines.line_shape([(1, 1)]) is None and lines.line_shape([(1, 1), (1, 1)]) is None
