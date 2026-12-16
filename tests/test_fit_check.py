"""The held-out check in metres (engine/fitcheck.py, POST /api/geo/fit-check)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from azimut.engine import fitcheck
from azimut.engine.landmarks import above_match, grid

#: Seven roofs either side of a road, metres east and north of the middle.
ROOFS = {"A": (-41, 6), "C": (-33, 38), "G": (-22, -19), "J": (-52, -30), "B": (28, 12), "H": (46, 33), "I": (35, -24)}
PLACE = (14.72, -16.9)


def pairs_of(roofs=ROOFS, *, turn=117.0, scale=2.5, noise=0.0, mirrored=False, place=PLACE, use=None, seed=3):
    """The roofs as a camera facing `turn` measured them: y ahead, x right, `scale` metres a unit."""
    rng = np.random.default_rng(seed)
    out = []
    for name, (east, north) in roofs.items():
        heading = math.radians(turn)
        ahead = east * math.sin(heading) + north * math.cos(heading)
        right = east * math.cos(heading) - north * math.sin(heading)
        x, y = (np.array([right, ahead]) + rng.normal(0, noise, 2)) / scale
        lat, lon = grid.from_local(*place, np.array(float(east)), np.array(float(north)))
        out.append(fitcheck.Pair(name, (-x if mirrored else x, y), (float(lat), float(lon)), (use or {}).get(name)))
    return out


def test_a_true_layout_predicts_the_held_out_side_within_its_noise():
    use = dict.fromkeys("GJCA", "fit") | dict.fromkeys("BHI", "check")
    found = fitcheck.check(pairs_of(noise=0.8, use=use))
    assert found["ok"] and found["held_out"] == "said"
    assert [one["name"] for one in found["checked"]] == ["B", "H", "I"]
    assert {one["name"] for one in found["fit"]["residuals"]} == set("GJCA")
    assert found["worst_m"] < 6 and found["median_m"] <= found["worst_m"]
    assert found["fit"]["turn_deg"] == pytest.approx(117, abs=3)
    assert found["fit"]["scale"] == pytest.approx(2.5, rel=0.05)
    assert found["fit"]["mirrored"] is False
    # where the fit puts a thing, to look at on the map
    lat, lon = found["checked"][0]["predicted"]
    x, y = grid.local(*PLACE, np.array(lat), np.array(lon))
    assert math.hypot(float(x) - 28, float(y) - 12) == pytest.approx(found["checked"][0]["m"], abs=0.2)


def test_with_no_use_said_each_is_held_out_in_turn_and_the_far_side_together():
    found = fitcheck.check(pairs_of(noise=0.5))
    assert found["held_out"] == "each in turn"
    assert [one["name"] for one in found["checked"]] == list(ROOFS)
    assert found["worst_m"] < 4
    # three of the seven, the four others fitted on
    assert set(found["side"]["held"]) in (set("BHI"), set("ACJ"), set("GJA"), set("GJC"))
    assert found["side"]["worst_m"] < 6


def test_held_out_in_turn_is_the_fit_made_again_without_each():
    pairs = pairs_of(noise=3.0)
    found = fitcheck.check(pairs)
    for i, pair in enumerate(pairs):
        use = {p.name: "check" if p is pair else "fit" for p in pairs}
        alone = fitcheck.check(pairs_of(noise=3.0, use=use))
        assert alone["checked"][0]["m"] == pytest.approx(found["checked"][i]["m"], abs=0.02)
        assert alone["checked"][0]["predicted"] == pytest.approx(found["checked"][i]["predicted"], abs=2e-6)


def test_the_fit_is_the_one_landmarks_makes():
    pairs = pairs_of(noise=2.0)
    found = fitcheck.check(pairs)
    east, north = grid.local(*PLACE, np.array([p.ground[0] for p in pairs]), np.array([p.ground[1] for p in pairs]))
    rows = np.column_stack([[p.scene[0] for p in pairs], [p.scene[1] for p in pairs], east, north])
    angle, size, _shift = above_match._similarity(rows, scaled=True)
    assert found["fit"]["scale"] == pytest.approx(size, rel=1e-3)
    assert found["fit"]["turn_deg"] == pytest.approx((-math.degrees(angle)) % 360, abs=0.05)


def test_exchanging_two_things_of_a_true_layout_misses_by_far_more():
    found = fitcheck.check(pairs_of(noise=0.5))
    assert len(found["swaps"]) == fitcheck.SWAPS_MOST
    assert all(swap["median_m"] > 3 * found["median_m"] for swap in found["swaps"])
    assert [swap["a"] != swap["b"] for swap in found["swaps"]]
    assert not any("Exchanging" in line for line in found["warnings"])


def test_two_things_side_by_side_are_said_not_told_apart():
    found = fitcheck.check(pairs_of({**ROOFS, "B2": (29, 13)}, noise=1.5))
    assert (found["swaps"][0]["a"], found["swaps"][0]["b"]) == ("B", "B2")
    assert any("Exchanging B with B2" in line for line in found["warnings"])


def test_a_wrong_place_misses_by_tens_of_metres_and_says_so():
    rng = np.random.default_rng(1)
    elsewhere = {name: tuple(rng.uniform(-60, 60, 2)) for name in ROOFS}
    truth, other = pairs_of(noise=0.5), pairs_of(elsewhere)
    wrong = [fitcheck.Pair(a.name, a.scene, b.ground) for a, b in zip(truth, other)]
    found = fitcheck.check(wrong)
    assert found["median_m"] > 15
    assert any("hardly look alike" in line for line in found["warnings"])
    assert any("large beside" in line for line in found["warnings"])


def test_a_mirrored_scene_is_read_only_when_asked():
    pairs = pairs_of(noise=0.3, mirrored=True)
    assert fitcheck.check(pairs)["median_m"] > 10
    found = fitcheck.check(pairs, mirror=True)
    assert found["fit"]["mirrored"] and found["worst_m"] < 3
    assert found["fit"]["turn_deg"] == pytest.approx(117, abs=2)
    assert not fitcheck.check(pairs_of(noise=0.3), mirror=True)["fit"]["mirrored"]


def test_a_nearly_straight_layout_says_mirrored_does_as_well():
    # measured no finer than the street is wide
    street = {"A": (-60, 0), "B": (-20, 3), "C": (15, -3), "D": (40, 3), "E": (75, -2)}
    found = fitcheck.check(pairs_of(street, noise=4.0, seed=4), mirror=True)
    assert any("about as well mirrored" in line for line in found["warnings"])


@pytest.mark.parametrize(("pairs", "reason"), [
    (pairs_of({k: ROOFS[k] for k in "ABC"}), "3 pairs to fit on and 1 to check"),
    (pairs_of(use=dict.fromkeys("ACGJB", "check")), "2 are left to fit on"),
    (pairs_of({"A": (0, 0), "B": (10, 0), "C": (25, 0), "D": (60, 0)}), "on one line in the scene"),
    (pairs_of({**ROOFS, "Z": (70_000, 0)}), "not one scene"),
    ([fitcheck.Pair(str(i), (i, i * i), PLACE) for i in range(5)], "on one line on the ground"),
])
def test_what_cannot_be_checked_is_refused_with_its_reason(pairs, reason):
    found = fitcheck.check(pairs)
    assert found["ok"] is False and reason in found["reason"]
    assert "checked" not in found


def test_points_either_side_of_the_antimeridian_stand_together():
    found = fitcheck.check(pairs_of(noise=0.2, place=(-16.8, 179.9999)))
    wrapped = [fitcheck.Pair(p.name, p.scene, (p.ground[0], (p.ground[1] + 180) % 360 - 180))
               for p in pairs_of(noise=0.2, place=(-16.8, 179.9999))]
    assert fitcheck.check(wrapped)["median_m"] == pytest.approx(found["median_m"], abs=0.01)


def test_the_route_answers_and_holds_its_bounds(client):
    pairs = [{"name": p.name, "scene": p.scene, "ground": p.ground} for p in pairs_of(noise=0.5)]
    found = client.post("/api/geo/fit-check", json={"pairs": pairs}).json()
    assert found["ok"] and found["worst_m"] < 4
    assert set(found) >= {"fit", "checked", "median_m", "worst_m", "swaps", "warnings", "side"}
    few = client.post("/api/geo/fit-check", json={"pairs": pairs[:2]})
    assert few.status_code == 200 and few.json()["ok"] is False

    def refused(body):
        return client.post("/api/geo/fit-check", json=body).status_code == 422

    assert refused({"pairs": pairs + [pairs[0]]})
    assert refused({"pairs": [{**pairs[0], "ground": [91, 0]}]})
    assert refused({"pairs": [{**pairs[0], "scene": [1e9, 0]}]})
    assert refused({"pairs": [{**pairs[0], "scene": [1, 2, 3]}]})
    assert refused({"pairs": [{**pairs[0], "name": f"p{i}"} for i in range(61)]})
    body = client.post("/api/geo/fit-check", content='{"pairs": [{"name": "A", "scene": [NaN, 0], "ground": [1, 2]}]}',
                       headers={"content-type": "application/json"})
    assert body.status_code == 422
