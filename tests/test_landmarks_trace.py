"""Tracing assist from the picture itself (engine/landmarks/trace.py) and its route
(api/landmarks_trace.py), on synthetic frames drawn here: a road's edge, a field, a dark shape on a light
yard, a building's walls, a road's two sides converging, light tracks seen from above."""

from __future__ import annotations

import io
import json
import math
import os

import cv2
import numpy as np
import pytest
from PIL import Image

from azimut.engine.landmarks import trace

W, H = 1600, 900


@pytest.fixture(autouse=True)
def _no_frames_kept():
    trace.forget_frames()
    yield
    trace.forget_frames()


def noisy(colour, seed=0, spread=6.0, size=(H, W)):
    rng = np.random.default_rng(seed)
    base = np.empty((*size, 3), np.float64)
    base[:] = colour
    return base + rng.normal(0, spread, base.shape)


def done(image):
    return np.clip(image, 0, 255).astype(np.uint8)


def uv(points, width=W, height=H):
    return [((x + 0.5) / width, (y + 0.5) / height) for x, y in points]


def px(points, width=W, height=H):
    return np.array(points, np.float64) * (width, height) - 0.5


def edge_y(x):
    return 450 + 80 * np.sin(np.asarray(x, np.float64) / 300)


def road_edge_frame(until=W):
    """Dark ground above a curved edge, a light road below it, the road stopping at `until`."""
    image = noisy((60, 62, 58), seed=1)
    rows = np.arange(H)[:, None]
    light = (rows >= edge_y(np.arange(W))[None, :]) & (np.arange(W)[None, :] < until)
    image[light] = (170, 166, 160)
    return trace.frame_from(done(image))


def off_path(points, path):
    """Each point's distance to a polyline, pixels."""
    a, b = path[:-1], path[1:]
    d = b - a
    t = np.clip(np.einsum("pnk,nk->pn", points[:, None, :] - a[None], d) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
    nearest = a[None] + t[..., None] * d[None]
    return np.hypot(*(points[:, None, :] - nearest).transpose(2, 0, 1)).min(axis=1)


# -- the magnetic line --------------------------------------------------------------------------------


def test_a_rough_stroke_is_laid_on_the_edge_it_follows_never_out_of_its_corridor():
    frame = road_edge_frame()
    rng = np.random.default_rng(4)
    xs = np.arange(200, 1401, 25)
    drawn = np.column_stack([xs, edge_y(xs) - 9 + rng.normal(0, 2, len(xs))])
    answer = trace.snap_line(frame, uv(drawn))
    assert "says" not in answer
    assert answer["shape"]["kind"] == "line"
    snapped = px(answer["shape"]["points"])
    # the stroke was nine pixels off; the snapped line lies on the edge, between the two rows it splits
    assert np.median(np.abs(drawn[:, 1] - edge_y(drawn[:, 0]))) > 7
    off = np.abs(snapped[:, 1] - (edge_y(snapped[:, 0]) - 0.5))
    assert np.median(off) < 1.0 and off.max() < 2.0
    # from the stroke's first end to its last, and within the corridor round it
    assert snapped[0, 0] == pytest.approx(200, abs=3) and snapped[-1, 0] == pytest.approx(1400, abs=3)
    reach = max(trace.CORRIDOR_MIN_PX, trace.CORRIDOR * W)
    assert off_path(snapped, drawn).max() <= reach * 1.25 + 1
    assert trace.snap_line(frame, uv(drawn)) == answer


def test_where_no_edge_runs_the_stroke_is_kept_as_drawn_and_said():
    frame = road_edge_frame(until=800)
    xs = np.arange(200, 1401, 25)
    drawn = np.column_stack([xs, edge_y(xs) - 6])
    answer = trace.snap_line(frame, uv(drawn))
    assert answer["says"] == "Part of it follows no edge: kept as drawn there."
    snapped = px(answer["shape"]["points"])
    left, right = snapped[snapped[:, 0] < 760], snapped[snapped[:, 0] > 840]
    assert np.abs(left[:, 1] - (edge_y(left[:, 0]) - 0.5)).max() < 2.0
    # past the road's end, the stroke as drawn
    assert off_path(right, drawn).max() < 1.0

    flat = trace.frame_from(done(noisy((90, 90, 90), seed=2)))
    nothing = trace.snap_line(flat, uv(drawn))
    assert nothing == {"shape": None, "says": "No edge runs along this stroke: it stays as drawn."}
    assert trace.snap_line(flat, uv([(10, 10), (11, 10)]))["says"] == "Too short to snap: draw it longer."


def test_an_edge_beyond_the_corridor_is_not_followed():
    image = noisy((60, 60, 60), seed=3)
    image[450:] = (180, 180, 180)
    frame = trace.frame_from(done(image))
    # 60 pixels above the edge: the corridor reaches 24 either way
    drawn = [(x, 390.0) for x in range(200, 1401, 50)]
    assert trace.snap_line(frame, uv(drawn))["shape"] is None


# -- the wand -----------------------------------------------------------------------------------------


def field_frame():
    image = noisy((96, 110, 80), seed=5, spread=8)
    image[300:600, 400:800] = noisy((180, 150, 90), seed=6, size=(300, 400))
    return trace.frame_from(done(image))


def test_the_wand_turns_a_click_in_a_field_into_its_outline():
    frame = field_frame()
    answer = trace.wand(frame, uv([(600, 450)])[0], 30)
    assert answer["shape"]["kind"] == "polygon"
    ring = px(answer["shape"]["points"])
    assert 4 <= len(ring) <= 8
    assert ring.min(axis=0) == pytest.approx((400, 300), abs=2)
    assert ring.max(axis=0) == pytest.approx((799, 599), abs=2)
    assert cv2.contourArea(ring.astype(np.float32)) == pytest.approx(400 * 300, rel=0.03)
    assert trace.wand(frame, uv([(600, 450)])[0], 30) == answer


def test_the_wand_refuses_a_region_that_leaks_over_the_frame_or_holds_nothing():
    plain = trace.frame_from(done(noisy((120, 120, 120), seed=7, spread=2)))
    assert trace.wand(plain, (0.5, 0.5), 40) == {"shape": None, "says": "It runs over most of the frame: lower the tolerance."}
    grainy = trace.frame_from(done(noisy((120, 120, 120), seed=8, spread=30)))
    assert trace.wand(grainy, (0.5, 0.5), 1)["says"] == "Too small a region: raise the tolerance."


# -- the cut ------------------------------------------------------------------------------------------


def shape_frame():
    image = noisy((205, 200, 190), seed=9, spread=10)
    image[::12] -= 25  # a striped yard
    thing = np.zeros((H, W), np.uint8)
    cv2.ellipse(thing, (800, 450), (150, 100), 0, 0, 360, 255, -1)
    image[thing > 0] = noisy((60, 50, 40), seed=10, size=(H, W))[thing > 0]
    return trace.frame_from(done(image)), thing


def overlap(points, truth):
    mask = np.zeros_like(truth)
    cv2.fillPoly(mask, [np.round(px(points)).astype(np.int32).reshape(-1, 1, 2)], 255)
    return np.logical_and(mask, truth).sum() / np.logical_or(mask, truth).sum()


def test_a_box_or_a_loop_round_a_thing_cuts_it_from_its_ground():
    frame, truth = shape_frame()
    boxed = trace.cut(frame, box=[600 / W, 320 / H, 1000 / W, 580 / H])
    assert boxed["shape"]["kind"] == "polygon"
    assert overlap(boxed["shape"]["points"], truth) > 0.9
    assert trace.cut(frame, box=[600 / W, 320 / H, 1000 / W, 580 / H]) == boxed
    loop = [(800 + 200 * math.cos(a), 450 + 140 * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 24, endpoint=False)]
    looped = trace.cut(frame, stroke=uv(loop))
    assert overlap(looped["shape"]["points"], truth) > 0.9


def test_a_cut_needs_a_box_round_something():
    frame, _ = shape_frame()
    assert trace.cut(frame, box=[0, 0, 1, 1])["says"] == "Draw round the thing itself, not the whole frame."
    assert trace.cut(frame, stroke=[(0.5, 0.5), (0.5001, 0.5)])["says"] == "Draw round the thing first."
    plain = trace.frame_from(done(noisy((120, 120, 120), seed=11, spread=1)))
    assert trace.cut(plain, box=[0.3, 0.3, 0.6, 0.6])["shape"] is None


# -- the horizon --------------------------------------------------------------------------------------


def building_frame():
    image = noisy((70, 70, 70), seed=12, spread=3)
    image[300:700, 500:1100] = (190, 185, 175)
    return trace.frame_from(done(image))


def road_frame(vanish=(800.0, 360.0), poles_lean=None):
    """A light road on dark ground running toward `vanish`, its sides stopping 140 pixels short of it."""
    image = noisy((70, 75, 65), seed=13, spread=3)
    vx, vy = vanish
    stop = vy + 140
    bottom = [(100.0, H - 1.0), (1500.0, H - 1.0)]
    ends = [(vx + (x - vx) * (stop - vy) / (y - vy), stop) for x, y in bottom]
    road = np.array([bottom[0], ends[0], ends[1], bottom[1]])
    cv2.fillPoly(image, [np.round(road * 16).astype(np.int32)], (175, 170, 160), cv2.LINE_AA, 4)
    if poles_lean is not None:
        for x in (150, 300, 1300, 1450):
            top = (x - 260 * math.tan(math.radians(poles_lean)), 120.0)
            cv2.line(image, (round(x * 16), round(380 * 16)), (round(top[0] * 16), round(top[1] * 16)), (20, 20, 20), 6, cv2.LINE_AA, 4)
    return trace.frame_from(done(image))


def test_the_horizon_is_read_off_a_roads_two_converging_sides():
    frame = road_frame()
    answer = trace.horizon(frame)
    found = answer["horizon"]
    assert found["v"] * H - 0.5 == pytest.approx(360, abs=3)
    assert found["roll"] == 0.0
    assert answer["says"] == "One vanishing point only: the camera is taken as held level."
    assert answer["vanishing"]["u"] * W - 0.5 == pytest.approx(800, abs=4)
    assert len(answer["suggestions"]) >= 2
    # the line drawn is the sketch's: the row at the centre column, turned by the roll
    (u0, v0), (u1, v1) = answer["shape"]["points"]
    assert (u0, u1) == (0.0, 1.0) and v0 == pytest.approx(found["v"], abs=1e-4) == v1
    assert found["give"] >= trace.HORIZON_GIVE


def test_the_horizons_roll_is_read_off_upright_edges():
    frame = road_frame(poles_lean=3.0)
    answer = trace.horizon(frame)
    assert answer["says"] == "Its roll is read off upright edges."
    roll = answer["horizon"]["roll"]
    assert roll == pytest.approx(3.0, abs=0.5)
    # it rises to the right by the roll (sketch/ground.js horizonAt), through the vanishing point
    (u0, v0), (u1, v1) = answer["shape"]["points"]
    assert (v0 - v1) * H / W == pytest.approx(math.tan(math.radians(roll)), abs=1e-4)
    vp = answer["vanishing"]
    assert v0 + (v1 - v0) * vp["u"] == pytest.approx(vp["v"], abs=2 / H)


def test_two_roads_meeting_the_horizon_far_apart_give_its_roll():
    # a horizon through the centre column at row 360, rising 4 degrees to the right
    def row(x):
        return 360 - math.tan(math.radians(4)) * (x - (W - 1) / 2)

    image = noisy((70, 75, 65), seed=17, spread=3)
    for (a, b), vx in (((100.0, 600.0), -150.0), ((1000.0, 1500.0), 1750.0)):
        vy = row(vx)
        bottom = [(a, H - 1.0), (b, H - 1.0)]
        ends = [(x + 0.55 * (vx - x), H - 1 + 0.55 * (vy - (H - 1))) for x, _ in bottom]
        road = np.array([bottom[0], ends[0], ends[1], bottom[1]])
        cv2.fillPoly(image, [np.round(road * 16).astype(np.int32)], (175, 170, 160), cv2.LINE_AA, 4)
    answer = trace.horizon(trace.frame_from(done(image)))
    assert "says" not in answer
    assert answer["horizon"]["roll"] == pytest.approx(4.0, abs=0.5)
    assert answer["horizon"]["v"] * H - 0.5 == pytest.approx(360, abs=4)
    assert len(answer["suggestions"]) >= 4


def test_no_horizon_is_made_up_from_a_frame_with_no_converging_edges():
    assert trace.horizon(building_frame())["shape"] is None
    plain = trace.frame_from(done(noisy((120, 120, 120), seed=14)))
    assert trace.horizon(plain) == {"shape": None, "says": "No converging edges to read a horizon from: drag it by hand."}
    # a box away from the road reads nothing of it
    assert trace.horizon(road_frame(), box=[0, 0, 0.2, 0.2])["shape"] is None


# -- tracks from above --------------------------------------------------------------------------------


def aerial_frame():
    rng = np.random.default_rng(3)
    low = cv2.resize(rng.normal(0, 1, (9, 16)).astype(np.float32), (W, H), interpolation=cv2.INTER_CUBIC)
    base = 95 + 12 * low + rng.normal(0, 6, (H, W))
    image = np.stack([base * 0.8, base * 1.0, base * 0.7], axis=-1)
    tracks = np.zeros((H, W), np.uint8)
    t = np.linspace(0, 1, 400)[:, None]
    curve = (1 - t) ** 2 * np.array([60, 780]) + 2 * (1 - t) * t * np.array([700, 100]) + t**2 * np.array([1550, 700])
    cv2.polylines(tracks, [np.round(curve).astype(np.int32).reshape(-1, 1, 2)], False, 255, 12, cv2.LINE_AA)
    straight = np.array([(300.0, 60.0), (1100.0, 860.0)])
    cv2.line(tracks, (300, 60), (1100, 860), 255, 10, cv2.LINE_AA)
    image += (tracks[..., None] / 255.0) * 55
    for x, y in [(1200, 150), (1350, 200), (200, 300)]:
        cv2.rectangle(image, (x, y), (x + 60, y + 40), (215, 210, 200), -1)
    for _ in range(30):
        cv2.circle(image, (int(rng.integers(0, W)), int(rng.integers(0, H))), int(rng.integers(8, 20)), (40, 60, 35), -1)
    return trace.frame_from(done(image)), curve, straight


def test_light_tracks_seen_from_above_are_suggested_as_their_centre_lines():
    frame, curve, straight = aerial_frame()
    answer = trace.tracks(frame)
    assert answer["shape"] is None and "says" not in answer
    lines = [px(s["points"]) for s in answer["suggestions"]]
    # the two tracks, each whole through their crossing, longest first; no roof
    assert len(lines) == 2
    for truth in (curve, straight):
        best = min(lines, key=lambda line: float(np.median(off_path(line, truth))))
        assert np.median(off_path(best, truth)) < 3.0
        assert off_path(best, truth).max() < 8.0
        # it runs most of the track's length
        assert np.hypot(*np.diff(best, axis=0).T).sum() > 0.8 * np.hypot(*np.diff(truth, axis=0).T).sum()
    assert trace.tracks(frame) == answer
    inside = trace.tracks(frame, box=[0, 0, 0.45, 1])
    assert inside["suggestions"] and all(px(s["points"])[:, 0].max() < 0.45 * W + 2 for s in inside["suggestions"])


def test_no_track_is_made_up_on_plain_ground():
    plain = trace.frame_from(done(noisy((100, 110, 90), seed=15, spread=4)))
    assert trace.tracks(plain) == {"shape": None, "says": "No light track stands out here.", "suggestions": []}


# -- the frame and its cache --------------------------------------------------------------------------


def write_png(path, colour=(10, 20, 30), size=(64, 48)):
    Image.new("RGB", size, colour).save(path)
    return path


def test_frames_are_kept_decoded_in_a_small_lru(tmp_path, monkeypatch):
    decoded = []
    real = trace._decode
    monkeypatch.setattr(trace, "_decode", lambda path, time: decoded.append(path.name) or real(path, time))
    files = [write_png(tmp_path / f"p{i}.png", (i * 30, 0, 0)) for i in range(trace.CACHE_FRAMES + 2)]
    frames = [trace.frame_of(f) for f in files]
    assert trace.frames_kept() == trace.CACHE_FRAMES
    assert trace.frame_of(files[-1]) is frames[-1]
    assert len(decoded) == len(files)
    # the oldest went first, so it is decoded again
    assert trace.frame_of(files[0]) is not frames[0]
    assert len(decoded) == len(files) + 1
    # a file changed on disk is a new frame
    before = files[-1].stat().st_mtime_ns
    write_png(files[-1], (255, 255, 255), size=(65, 48))
    os.utime(files[-1], ns=(before + 10**9, before + 10**9))
    assert trace.frame_of(files[-1]).width == 65


def test_a_photo_is_read_upright_and_no_larger_than_the_working_copy(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6  # turned a quarter clockwise to be shown
    Image.new("RGB", (200, 100), (90, 120, 160)).save(tmp_path / "turned.jpg", exif=exif)
    turned = trace.frame_of(tmp_path / "turned.jpg")
    assert (turned.width, turned.height) == (100, 200)
    write_png(tmp_path / "wide.png", size=(4000, 1000))
    wide = trace.frame_of(tmp_path / "wide.png")
    assert (wide.width, wide.height) == (trace.WORK_PX, 400)
    with pytest.raises(trace.PictureError):
        trace.frame_of(write_png(tmp_path / "tiny.png", size=(8, 8)))


# -- the route ----------------------------------------------------------------------------------------


def _case_with(client, files):
    from azimut.workspace import Case

    case_id = client.post("/api/cases", json={"name": "Trace"}).json()["id"]
    media = Case.open(case_id).tool_root / "media"
    media.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (media / name).write_bytes(data)
    return case_id


def _png(frame_rgb):
    out = io.BytesIO()
    Image.fromarray(frame_rgb).save(out, "PNG")
    return out.getvalue()


@pytest.fixture()
def traced(client):
    rng = np.random.default_rng(16)
    image = np.full((360, 640, 3), 60.0) + rng.normal(0, 3, (360, 640, 3))
    image[180:] = 170
    case_id = _case_with(client, {"road.png": _png(done(image)), "notes.txt": b"words", "clip.mp4": b"not really"})
    return client, case_id


def post(client, body):
    return client.post("/api/landmarks/trace", json=body)


def test_the_route_snaps_a_stroke_on_a_case_picture(traced):
    client, case_id = traced
    stroke = [[x / 640, 172.5 / 360] for x in range(40, 600, 20)]
    answer = post(client, {"case": case_id, "picture": "media/road.png", "op": "snap", "stroke": stroke})
    assert answer.status_code == 200, answer.text
    line = answer.json()["shape"]
    assert line["kind"] == "line"
    assert all(abs(v * 360 - 180) < 2 for _, v in line["points"])
    wand = post(client, {"case": case_id, "picture": "media/road.png", "op": "wand", "point": [0.5, 0.2], "tolerance": 20})
    assert wand.status_code == 200 and wand.json()["shape"]["kind"] == "polygon"
    for op in ("horizon", "tracks"):
        assert post(client, {"case": case_id, "picture": "media/road.png", "op": op}).status_code == 200


@pytest.mark.parametrize(
    "change, status",
    [
        ({"picture": "../../../etc/passwd"}, 403),
        ({"picture": "media/missing.png"}, 404),
        ({"case": "no-such-case"}, 404),
        ({"picture": "media/notes.txt"}, 422),
        ({"op": "erase"}, 422),
        ({"time": 1.0}, 422),
        ({"stroke": [[0.1, 0.1]] * (trace.STROKE_MAX + 1)}, 422),
        ({"stroke": [[0.1, 0.1], [1.5, 0.2]]}, 422),
        ({"stroke": [[0.1, 0.1], [-0.01, 0.2]]}, 422),
        ({"stroke": None}, 422),
        ({"tolerance": 20}, 422),
        ({"op": "wand", "stroke": None}, 422),
        ({"op": "wand", "stroke": None, "point": [0.5, 0.5], "tolerance": 500}, 422),
        ({"op": "cut", "stroke": None}, 422),
        ({"op": "cut", "box": [0.1, 0.1, 0.4, 0.4]}, 422),
        ({"op": "cut", "stroke": [[0.1, 0.1], [0.2, 0.2]]}, 422),
        ({"op": "horizon", "stroke": None, "box": [0, 0, 1, 1], "region": [[0, 0], [1, 0], [1, 1]]}, 422),
        ({"op": "edges", "stroke": None}, 422),
        ({"op": "horizon", "stroke": None, "region": [[0, 0], [1, 0]]}, 422),
    ],
)
def test_the_route_refuses_what_it_cannot_trace(traced, change, status):
    client, case_id = traced
    body = {"case": case_id, "picture": "media/road.png", "op": "snap", "stroke": [[0.1, 0.5], [0.9, 0.5]]}
    body.update(change)
    body = {key: value for key, value in body.items() if value is not None}
    answer = post(client, body)
    assert answer.status_code == status, answer.text


def test_the_route_refuses_a_coordinate_that_is_not_a_number(traced):
    client, case_id = traced
    raw = json.dumps({"case": case_id, "picture": "media/road.png", "op": "snap", "stroke": [[0.1, 0.5], [0.9, 0.5]]})
    answer = client.post(
        "/api/landmarks/trace", content=raw.replace("0.9", "NaN"), headers={"Content-Type": "application/json"}
    )
    assert answer.status_code == 422


def test_a_videos_frame_is_traced_at_a_moment_within_it(traced, monkeypatch):
    client, case_id = traced
    asked = []
    image = np.full((360, 640, 3), 60, np.uint8)
    image[180:] = 170
    monkeypatch.setattr(trace, "video_duration", lambda path: 12.0)
    monkeypatch.setattr(trace, "frame_of", lambda path, time=None: asked.append((path.name, time)) or trace.frame_from(image))
    body = {"case": case_id, "picture": "media/clip.mp4", "op": "horizon"}
    assert post(client, {**body, "time": 3.25}).status_code == 200
    assert post(client, body).status_code == 200
    assert asked == [("clip.mp4", 3.25), ("clip.mp4", 0.0)]
    late = post(client, {**body, "time": 13.0})
    assert late.status_code == 422 and "12.00" in late.json()["detail"]


def test_a_picture_that_cannot_be_read_is_said(traced, client):
    _, case_id = traced
    from azimut.workspace import Case

    (Case.open(case_id).tool_root / "media" / "broken.png").write_bytes(b"not a png")
    answer = post(client, {"case": case_id, "picture": "media/broken.png", "op": "horizon"})
    assert answer.status_code == 422 and answer.json()["detail"] == "the picture could not be read"


def test_the_route_and_the_engine_name_the_same_ops():
    from typing import get_args

    from azimut.api import landmarks_trace as route

    assert set(get_args(route.Op)) == set(trace.OPS) | {"find"} == set(route.READS)
    with pytest.raises(ValueError):
        trace.run(building_frame(), "erase")


@pytest.mark.parametrize("size", [(2000, 1500), (3000, 1500)])
def test_a_picture_past_the_pixels_the_app_decodes_is_refused_in_words(traced, monkeypatch, size):
    """Past Pillow's limit (100 MP in the app, here 2 MP) it warns, past twice that it refuses:
    either is a plain 422, never a server error."""
    client, case_id = traced
    from azimut.workspace import Case

    write_png(Case.open(case_id).tool_root / "media" / "huge.png", size=size)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 2_000_000)
    with pytest.raises(trace.PictureError, match="over the 2 MP"):
        trace.frame_of(Case.open(case_id).tool_root / "media" / "huge.png")
    answer = post(client, {"case": case_id, "picture": "media/huge.png", "op": "horizon"})
    assert answer.status_code == 422
    assert answer.json()["detail"] == "The picture is over the 2 MP the app decodes."
