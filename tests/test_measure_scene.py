"""Positions measured from a video (engine/scenemeasure.py, POST .../inspect/measure-scene): synthetic scenes
with a known truth, as tracks and as rendered frames."""

from __future__ import annotations

import math
import shutil

import numpy as np
import pytest

import scenesynth as synth
from azimut.engine import scenemeasure as sm

PINHOLE = sm.Lens("pinhole", 80.0)
FISHEYE = sm.Lens("fisheye", 150.0)


def _read(cams, lens, *, hills=True, noise=0.5, said=True, count=900):
    tracks = synth.seen(cams, synth.points(count, hills), lens, noise)
    clicks = synth.click_rows(cams, synth.roofs(hills), lens)
    start = lens if said else sm.Lens(lens.model, sm.HFOV_TRIED[lens.model][1])
    return sm.read(tracks, clicks, synth.SIZE[0], start, said), tracks, clicks


def _within_spread(found, truth):
    """Each thing's miss from the truth, laid onto it by one turn, scale and shift, in its own spreads."""
    names = [one["name"] for one in found]
    a = np.array([complex(*truth[n][:2]) for n in names])
    b = np.array([complex(one["x"], one["y"]) for one in found])
    ca, cb = a - a.mean(), b - b.mean()
    scale = (ca * np.conj(cb)).sum() / (np.abs(cb) ** 2).sum()
    misses = np.abs(scale * cb - ca) / abs(scale)
    return misses / np.array([one["spread"] for one in found])


@pytest.mark.parametrize(("lens", "hills"), [(PINHOLE, True), (FISHEYE, True), (PINHOLE, False), (FISHEYE, False)])
def test_a_flight_s_things_are_laid_out_as_they_stand(lens, hills):
    reading, tracks, clicks = _read(synth.flight(), lens, hills=hills)
    assert reading.sol.rms_px < 1.0 and reading.sol.placed.all()
    assert reading.parallax_deg > 4
    assert synth.layout_error(reading.things, synth.roofs(hills)) < 0.15
    assert (_within_spread(reading.things, synth.roofs(hills)) < 3).all()
    # the first camera stands over the plan's origin, at a height of one
    assert reading.cameras[0] == pytest.approx((0, 0, 1), abs=1e-6)
    # the roofs stand four metres over the ground, the camera about sixty: a fifteenth of its height
    heights = [one["z"] for one in reading.things]
    assert np.median(heights) == pytest.approx(4 / 66, abs=0.05)
    steady = sm.stability(reading, tracks, clicks, synth.SIZE[0])
    assert steady.lost is None and steady.share < sm.STABLE_SHARE
    if not hills:
        assert reading.ground.inliers > 0.95


def test_a_lens_not_said_is_fitted():
    for lens in (PINHOLE, FISHEYE):
        reading, _tracks, _clicks = _read(synth.flight(), lens, said=False)
        assert reading.lens.hfov_deg == pytest.approx(lens.hfov_deg, abs=6) and not reading.said
        assert synth.layout_error(reading.things, synth.roofs()) < 0.15


def test_noise_widens_the_spread_and_the_miss_stays_within_it():
    calm, _t, _c = _read(synth.flight(), PINHOLE, noise=0.3)
    rough, _t, _c = _read(synth.flight(), PINHOLE, noise=2.0)
    assert rough.sol.rms_px > calm.sol.rms_px
    assert (_within_spread(rough.things, synth.roofs()) < 3).all()


@pytest.mark.parametrize(("cams", "said", "hills"), [
    (synth.spin(), "only turned", True),
    (synth.flight(step=0.3), "only turned", True),
    (synth.flight(frames=2, step=25), "two motions fit", False),
])
def test_what_tells_no_distance_is_refused(cams, said, hills):
    with pytest.raises(sm.Refused, match=said):
        _read(cams, PINHOLE, hills=hills)


def test_a_small_motion_is_refused_for_its_parallax(monkeypatch):
    monkeypatch.setattr(sm, "TURN_ONLY", 0.0)
    with pytest.raises(sm.Refused, match="barely moved"):
        _read(synth.flight(step=0.5), PINHOLE)


def test_too_few_points_are_refused():
    with pytest.raises(sm.Refused, match="Too few points match"):
        _read(synth.flight(), PINHOLE, count=25)


def test_points_that_stay_put_while_the_picture_moves_are_left_out():
    rng = np.random.default_rng(0)
    descriptors = rng.normal(size=(200, 128)).astype(np.float32)
    moving = rng.uniform(100, 800, (150, 2)).astype(np.float32)
    burnt = rng.uniform(100, 800, (50, 2)).astype(np.float32)
    found = [(np.concatenate([moving + 9 * k, burnt]), descriptors) for k in range(3)]
    tracks, left_out = synth_tracks = sm.tracks_of(found, synth.SIZE)
    assert left_out == 100 and len(tracks) == 150
    assert synth_tracks[0].shape == (150, 3, 2)


def _rendered(lens=PINHOLE, osd=True):
    ground = synth.texture()
    cache = {}

    def frame(t):
        if t not in cache:
            cache[t] = synth.render(synth.flight_at(t), lens, ground, osd)
        return cache[t]

    things = [(name, [(k, u, v) for k, u, v in seen]) for name, seen in synth.clicks(
        synth.flight(), {name: (x, y, 0.0) for name, (x, y) in synth.ROOFS.items()}, lens)]
    return frame, things


def test_rendered_frames_with_burnt_in_text_are_measured():
    frame, things = _rendered()
    found = sm.measure(frame, synth.SIZE, things, "pinhole", 80.0)
    assert found["ok"], found
    assert found["lens_used"] == {"model": "pinhole", "hfov_deg": 80.0, "said": True}
    assert any("burnt-in" in line for line in found["warnings"])
    truth = {name: (x, y, 0.0) for name, (x, y) in synth.ROOFS.items()}
    assert synth.layout_error(found["things"], truth) < 0.15
    assert found["reprojection_px"] < 1.5 and found["parallax_deg"] > 4
    assert [one["time"] for one in found["cameras"]] == [0, 1, 2, 3]
    assert {"x", "y", "z", "spread", "parallax_deg"} <= set(found["things"][0])
    # the text masked is never read: nothing burnt in is left to leave out
    masked = sm.measure(frame, synth.SIZE, things, "pinhole", 80.0,
                        mask=[(0, 0, 1, 0.12), (0, 0.85, 1, 1), (0.45, 0.42, 0.55, 0.58)])
    assert masked["ok"] and not any("burnt-in" in line for line in masked["warnings"])


def test_both_lenses_are_tried_when_none_is_said_and_moments_are_added_when_too_far_apart():
    frame, things = _rendered(osd=False)
    found = sm.measure(frame, synth.SIZE, things)
    assert found["ok"], found
    # rendered through a pinhole lens: the pinhole reading comes first, the fisheye one beside it
    assert [one["lens_used"]["model"] for one in found["by_lens"]] == ["pinhole", "fisheye"]
    assert found["lens_used"]["model"] == "pinhole" and found["lens_used"]["said"] is False
    assert found["by_lens"][0]["reprojection_px"] < found["by_lens"][1]["reprojection_px"]
    far = [(name, [one for one in seen if one[0] in (0, 3)]) for name, seen in things]
    far = [(name, seen) for name, seen in far if len(seen) == 2]
    # two moments of a flat ground fit two motions: refused, unless moments are read between them
    assert "two motions" in sm.measure(frame, synth.SIZE, far, "pinhole", 80.0)["reason"]
    sm_min = sm.MATCHES_MIN
    try:
        sm.MATCHES_MIN = 250  # 592 points shared by the two moments named are then too few to follow
        spaced = sm.measure(frame, synth.SIZE, far, "pinhole", 80.0)
    finally:
        sm.MATCHES_MIN = sm_min
    assert spaced["ok"], spaced
    assert [one["time"] for one in spaced["cameras"]] == [0, 1.5, 3]
    assert any("1 moments were read between" in line for line in spaced["warnings"])


def _thinned_last_moment(keep: int):
    """A flight whose last moment shares only `keep` of its points with the others."""
    cams = synth.flight(frames=5)
    tracks = synth.seen(cams, synth.points(900, True), PINHOLE, 0.5)
    last = np.flatnonzero(np.isfinite(tracks[:, 4, 0]))
    tracks[np.random.default_rng(0).permutation(last)[keep:], 4] = np.nan
    return tracks, synth.click_rows(cams, synth.roofs(True), PINHOLE)


def test_a_half_that_loses_a_moment_is_unstable_and_says_which():
    tracks, clicks = _thinned_last_moment(14)
    reading = sm.read(tracks, clicks, synth.SIZE[0], PINHOLE, True)
    assert reading.sol.placed.all()
    steady = sm.stability(reading, tracks, clicks, synth.SIZE[0], moments=[0.0, 1.0, 2.0, 3.0, 4.0])
    assert math.isinf(steady.share) and "the moment at 4 s" in steady.lost


def test_layouts_are_compared_on_what_both_hold():
    one = {("thing", "A"): 0j, ("thing", "B"): 10 + 0j, ("thing", "C"): 10j, ("moment", 0): 5 + 5j}
    other = {key: value * 2 + 3 for key, value in one.items() if key != ("moment", 0)}
    assert sm._apart(one, other) == pytest.approx(0.0, abs=1e-9)
    assert sm._apart(one, {("thing", "A"): 0j, ("thing", "B"): 1 + 0j}) is None


def test_lenses_placing_different_moments_say_so():
    tracks, clicks = _thinned_last_moment(900)
    whole = sm.read(tracks, clicks, synth.SIZE[0], PINHOLE, True)
    fewer = tracks.copy()
    fewer[:, 4] = np.nan
    part = sm.read(fewer, clicks, synth.SIZE[0], PINHOLE, True)
    said = sm.lenses_disagree(whole, part, [0.0, 1.0, 2.0, 3.0, 4.0])
    assert said is not None and "4 s" in said and "different moments" in said
    assert sm.lenses_disagree(whole, whole) is None


def test_one_moment_is_refused():
    frame, things = _rendered()
    alone = [(name, seen[:1]) for name, seen in things]
    assert sm.measure(frame, synth.SIZE, alone)["ok"] is False


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_the_route_reads_the_video_and_keeps_nothing(client, tmp_path):
    import cv2

    frame, things = _rendered()
    video = tmp_path / "flight.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 10, synth.SIZE)
    for k in range(31):
        writer.write(cv2.cvtColor(frame(k / 10), cv2.COLOR_GRAY2BGR))
    writer.release()
    case_id = client.post("/api/cases", json={"name": "Measure"}).json()["id"]
    with video.open("rb") as handle:
        uploaded = client.post(f"/api/cases/{case_id}/media/upload", files={"file": ("flight.avi", handle, "video/x-msvideo")})
    assert uploaded.status_code == 200, uploaded.text
    path = uploaded.json()["item"]["path"]
    url = f"/api/cases/{case_id}/inspect/measure-scene"
    body = {"path": path, "lens": {"model": "pinhole", "hfov_deg": 80},
            "things": [{"name": name, "seen": [{"time": k + 0.01, "u": u, "v": v} for k, u, v in seen]}
                       for name, seen in things]}
    def files():
        return sorted(one["path"] for one in client.get(f"/api/cases/{case_id}/media").json())

    before = files()
    found = client.post(url, json=body)
    assert found.status_code == 200, found.text
    assert found.json()["ok"], found.json()
    assert files() == before
    refused = [
        {**body, "path": "../elsewhere.avi"},
        {**body, "things": [{"name": "A", "seen": [{"time": 0, "u": 0.5, "v": 0.5}]}]},
        {**body, "things": [{"name": "A", "seen": [{"time": 0, "u": 1.5, "v": 0.5}, {"time": 1, "u": 0.5, "v": 0.5}]}]},
        {**body, "lens": {"hfov_deg": 200}},
        {**body, "mask": [[0, 0, 2, 1]]},
        {**body, "things": body["things"] + body["things"][:1]},
    ]
    assert [client.post(url, json=one).status_code for one in refused] == [400, 422, 422, 422, 422, 422]
    late = {**body, "things": [{"name": "A", "seen": [{"time": 0, "u": 0.5, "v": 0.5}, {"time": 99, "u": 0.5, "v": 0.5}]}]}
    assert client.post(url, json=late).status_code == 422


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_an_mp4_is_read_at_the_frames_a_player_shows_its_last_included(client, tmp_path):
    """Clicks made on the frame a player shows, the last one of an mp4 among them: ffmpeg's seek alone finds no
    frame inside an mp4's last one, which made the route answer that it could not read the video."""
    import subprocess

    import cv2

    frame, things = _rendered()
    avi, video = tmp_path / "flight.avi", tmp_path / "flight.mp4"
    writer = cv2.VideoWriter(str(avi), cv2.VideoWriter_fourcc(*"MJPG"), 10, synth.SIZE)
    for k in range(31):
        writer.write(cv2.cvtColor(frame(k / 10), cv2.COLOR_GRAY2BGR))
    writer.release()
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(avi), "-c:v", "mpeg4", "-q:v", "3", str(video)],
                   check=True, timeout=120)
    case_id = client.post("/api/cases", json={"name": "Measure mp4"}).json()["id"]
    with video.open("rb") as handle:
        uploaded = client.post(f"/api/cases/{case_id}/media/upload", files={"file": ("flight.mp4", handle, "video/mp4")})
    path = uploaded.json()["item"]["path"]
    # the flight's moments 0..3 are the video's frames at 0, 1, 2 and 3 s, the last one of the file
    body = {"path": path, "lens": {"model": "pinhole", "hfov_deg": 80},
            "things": [{"name": name, "seen": [{"time": k + 0.05, "u": u, "v": v} for k, u, v in seen]}
                       for name, seen in things]}
    found = client.post(f"/api/cases/{case_id}/inspect/measure-scene", json=body)
    assert found.status_code == 200, found.text
    assert found.json()["ok"], found.json()
    truth = {name: (x, y, 0.0) for name, (x, y) in synth.ROOFS.items()}
    assert synth.layout_error(found.json()["things"], truth) < 0.15


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_the_route_says_what_failed_and_waits_for_no_other_heavy_job(client, tmp_path, monkeypatch):
    import subprocess

    import cv2

    from azimut import jobs
    from azimut.engine import inspect as inspect_engine

    video = tmp_path / "short.avi"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for k in range(10):
        writer.write(np.full((48, 64, 3), 20 * k, dtype=np.uint8))
    writer.release()
    case_id = client.post("/api/cases", json={"name": "Failures"}).json()["id"]
    with video.open("rb") as handle:
        path = client.post(f"/api/cases/{case_id}/media/upload",
                           files={"file": ("short.avi", handle, "video/x-msvideo")}).json()["item"]["path"]
    url = f"/api/cases/{case_id}/inspect/measure-scene"
    body = {"path": path, "things": [{"name": "A", "seen": [{"time": 0.05, "u": 0.5, "v": 0.5},
                                                             {"time": 0.55, "u": 0.4, "v": 0.5}]}]}
    for failure in (ValueError("operands could not be broadcast"), cv2.error("bad"), np.linalg.LinAlgError("singular")):
        def failing(*args, failure=failure, **kwargs):
            raise failure

        monkeypatch.setattr(sm, "measure", failing)
        said = client.post(url, json=body)
        assert said.status_code == 422 and said.json()["detail"].startswith("The scene could not be measured")

    def slow(*args, **kwargs):
        raise subprocess.TimeoutExpired("ffmpeg", 60)

    monkeypatch.setattr(inspect_engine, "extract_frame", slow)
    assert client.post(url, json=body).status_code == 422
    with jobs.heavy("a road sweep"):
        busy = client.post(url, json=body)
    assert busy.status_code == 409 and "road sweep is running" in busy.json()["detail"]
