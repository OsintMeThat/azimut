"""Everything a frame seen from above shows, found at once (engine/landmarks/frameread.py), the frame reader
that reads it best (engine/landmarks/framemodel.py: a checkpoint read without PyTorch, written as ONNX for
OpenCV, downloaded on a press) and the route's `find` op (api/landmarks_trace.py), on frames and class maps
drawn here: a paved road, woods, a light track, houses, water, a logo that stays put."""

from __future__ import annotations

import io
import pickle
import sys
import types
import zipfile

import cv2
import httpx
import numpy as np
import pytest
from PIL import Image

from azimut.engine.landmarks import framemodel, frameread, trace

W, H = 960, 540


@pytest.fixture(autouse=True)
def _clean():
    trace.forget_frames()
    framemodel.forget()
    yield
    framemodel.wait_idle(10)
    framemodel.forget()
    trace.forget_frames()


def ground(seed=0, size=(H, W)):
    """Beige open ground, a little grainy and patchy, as a hazy drone frame shows it."""
    rng = np.random.default_rng(seed)
    image = np.empty((*size, 3), np.float64)
    image[:] = (176, 160, 132)
    patches = cv2.resize(rng.normal(0, 1, (size[0] // 16, size[1] // 16)), (size[1], size[0]), interpolation=cv2.INTER_CUBIC)
    return image + 14 * patches[..., None] + rng.normal(0, 5, image.shape)


def woods(image, centres, radius, seed=1):
    """Dark green crowns and the shadows between them: dark and textured."""
    rng = np.random.default_rng(seed)
    for cx, cy in centres:
        cv2.circle(image, (cx, cy), radius, (28, 36, 26), -1)
        for _ in range(260):
            angle, reach = rng.uniform(0, 2 * np.pi), radius * np.sqrt(rng.uniform(0, 0.8))
            x, y = cx + reach * np.cos(angle), cy + reach * np.sin(angle)
            lit = rng.uniform(0.6, 1.4)
            cv2.circle(image, (int(x), int(y)), int(rng.integers(4, 8)), (60 * lit, 88 * lit, 50 * lit), -1)
    return image


def done(image):
    return np.clip(image, 0, 255).astype(np.uint8)


def road_centre(x):
    return 120 + 0.35 * np.asarray(x, np.float64)


def aerial():
    """Ground with a smooth grey road across it (36 px wide), two woods below it and a light track."""
    image = ground()
    xs = np.arange(W)
    rows = np.arange(H)[:, None]
    on_road = np.abs(rows - road_centre(xs)[None, :]) <= 18
    image[on_road] = (128, 130, 134)
    image = woods(image, [(220, 420), (760, 490)], 70)
    return trace.frame_from(done(image))


def near(points, xy, tolerance):
    """The share of `points` (shares of the frame) within `tolerance` pixels of the path `xy`."""
    pts = np.asarray(points, np.float64) * (W, H)
    path = np.asarray(xy, np.float64)
    path = trace._at(path, trace._arcs(path), np.arange(0.0, trace._arcs(path)[-1] + 1, 1.0))
    gaps = np.min(np.hypot(pts[:, None, 0] - path[None, :, 0], pts[:, None, 1] - path[None, :, 1]), axis=1)
    return float(np.mean(gaps <= tolerance))


# -- the colour reader -----------------------------------------------------------------------------------


def test_colour_finds_the_paved_road_as_its_centre_line_with_its_width_and_the_woods_as_outlines():
    said = frameread.read(aerial())
    assert said["by"] == "colour"
    assert "frame reader" in said["says"]
    roads = [one for one in said["found"] if one["what"] == "paved"]
    assert roads and roads[0]["kind"] == "road" and roads[0]["shape"]["kind"] == "line"
    centre = np.column_stack([np.arange(W), road_centre(np.arange(W))])
    assert near(roads[0]["shape"]["points"], centre, 8) > 0.95
    assert roads[0]["width"] * W == pytest.approx(36, abs=8)
    woods_found = [one for one in said["found"] if one["what"] == "trees"]
    assert len(woods_found) == 2
    for one in woods_found:
        assert one["kind"] == "trees" and one["shape"]["kind"] == "polygon"
    centres = sorted(np.mean(np.asarray(one["shape"]["points"]) * (W, H), axis=0)[0] for one in woods_found)
    assert centres == pytest.approx([220, 760], abs=30)
    assert not [one for one in said["found"] if one["what"] == "track"]
    assert not [one for one in said["found"] if one["what"] in ("building", "water")]


def test_plain_ground_holds_nothing_and_says_so():
    said = frameread.read(trace.frame_from(done(ground(seed=4))))
    assert said["found"] == []
    assert said["says"].startswith("Nothing clear enough to trace was found.")


# -- what a model's covers become ------------------------------------------------------------------------

BUILDING, PERVIOUS, PAVED, BARE, WATER, DECIDUOUS, CROPS, GRASS = 0, 1, 2, 3, 4, 6, 10, 9


def covers(classes):
    return frameread.elements_of(frameread.covers_from_classes(classes))


def test_houses_come_back_as_their_turned_boxes_and_a_ragged_one_as_its_outline():
    classes = np.full((H, W), GRASS, np.uint8)
    box = cv2.boxPoints(((300.0, 200.0), (60.0, 40.0), 30.0)).astype(np.int32)
    cv2.fillPoly(classes, [box], BUILDING)
    ragged = np.array([[600, 300], [700, 300], [700, 330], [640, 330], [640, 400], [600, 400]], np.int32)
    cv2.fillPoly(classes, [ragged], BUILDING)
    found = covers(classes)
    houses = [one for one in found if one["what"] == "building"]
    assert len(houses) == 2 and all(one["kind"] == "buildings" for one in houses)
    square = min(houses, key=lambda one: len(one["shape"]["points"]))
    corners = np.asarray(square["shape"]["points"]) * (W, H)
    assert len(corners) == 4
    for corner in box:
        assert np.min(np.hypot(*(corners - corner).T)) < 4
    other = max(houses, key=lambda one: len(one["shape"]["points"]))
    assert len(other["shape"]["points"]) >= 5


def test_a_paved_band_is_a_road_line_and_only_the_path_across_bare_ground_a_track():
    classes = np.full((H, W), GRASS, np.uint8)
    classes[250:280, :] = PAVED
    classes[340:520, 100:860] = BARE  # an open field: no track
    cv2.line(classes, (480, 0), (480, 230), PERVIOUS, 12)  # a path north of the road
    cv2.line(classes, (300, 300), (300, 539), PERVIOUS, 10)  # a path through the field and past it
    found = covers(classes)
    roads = [one for one in found if one["what"] == "paved"]
    assert len(roads) == 1
    assert near(roads[0]["shape"]["points"], [(0, 265), (W - 1, 265)], 4) == 1.0
    assert roads[0]["width"] * W == pytest.approx(30, abs=4)
    tracks = [one for one in found if one["what"] == "track"]
    assert tracks and all(one["kind"] == "road" and "width" not in one for one in tracks)
    north = [one for one in tracks if near(one["shape"]["points"], [(480, 0), (480, 230)], 6) > 0.9]
    assert north
    # nothing of the field itself comes back as a track
    for one in tracks:
        pts = np.asarray(one["shape"]["points"]) * (W, H)
        in_field = (pts[:, 0] > 330) & (pts[:, 0] < 830) & (pts[:, 1] > 370) & (pts[:, 1] < 500)
        assert not in_field.any()


def test_a_stream_is_a_water_line_and_a_pond_an_outline():
    classes = np.full((H, W), GRASS, np.uint8)
    cv2.line(classes, (0, 100), (W - 1, 160), WATER, 9)
    found = covers(classes)
    assert [(one["kind"], one["shape"]["kind"]) for one in found] == [("water", "line")]
    pond = np.full((H, W), GRASS, np.uint8)
    cv2.circle(pond, (480, 270), 90, WATER, -1)
    found = covers(pond)
    assert [(one["kind"], one["shape"]["kind"]) for one in found] == [("water", "polygon")]


def test_each_kind_keeps_its_largest_first_within_its_cap_and_all_within_the_most():
    classes = np.full((H, W), GRASS, np.uint8)
    for k in range(40):
        x, y = 30 + (k % 10) * 90, 30 + (k // 10) * 90
        cv2.rectangle(classes, (x, y), (x + 20 + k % 7, y + 20), BUILDING, -1)
    cv2.rectangle(classes, (0, 400), (W - 1, 539), CROPS, -1)
    found = covers(classes)
    houses = [one for one in found if one["what"] == "building"]
    assert len(houses) == frameread.CAPS["building"]
    areas = [cv2.contourArea((np.asarray(one["shape"]["points"]) * (W, H)).astype(np.float32)) for one in houses]
    assert all(a >= b * 0.98 for a, b in zip(areas, areas[1:]))
    assert [one["kind"] for one in found if one["what"] == "field"] == ["field"]
    assert len(found) <= frameread.FOUND_MAX


# -- what stays on the screen ----------------------------------------------------------------------------


def with_logo(image):
    image = image.copy()
    image[20:120, 20:160] = (230, 40, 40)
    image[50:90, 50:130] = (250, 250, 250)
    return image


def test_a_videos_logo_stays_put_while_the_ground_moves_and_nothing_found_on_it_is_kept():
    scene = done(ground(seed=7, size=(H + 60, W + 60)))
    cv2.rectangle(scene, (300, 260), (360, 300), (210, 210, 210), -1)
    frames = [trace.frame_from(with_logo(scene[dy : dy + H, dx : dx + W])) for dx, dy in ((0, 0), (30, 20), (55, 45))]
    screen = frameread.overlay(frames[1], [frames[0], frames[2]])
    assert screen is not None
    assert screen[30:110, 30:150].all()
    assert screen.mean() < 0.1

    def classify(rgb):
        # a model reading the logo and the roof alike as buildings
        bright = rgb.min(axis=2) > 200
        return np.where(bright | (rgb[..., 0] > 220), BUILDING, GRASS).astype(np.uint8)

    alone = frameread.read(frames[1], classify=classify)
    beside = frameread.read(frames[1], classify=classify, others=[frames[0], frames[2]])
    assert alone["by"] == beside["by"] == "model"
    assert alone["counts"]["building"] == 2
    assert beside["counts"]["building"] == 1
    roof = np.mean(np.asarray(beside["found"][0]["shape"]["points"]) * (W, H), axis=0)
    assert roof == pytest.approx((330 - 30, 280 - 20), abs=6)


def test_a_camera_held_still_or_another_shot_tells_nothing_of_the_screen():
    frame = trace.frame_from(with_logo(done(ground(seed=8))))
    assert frameread.overlay(frame, [frame, frame]) is None
    assert frameread.overlay(frame, []) is None
    other_shot = trace.frame_from(done(ground(seed=9) * 0.35))  # a darker scene: nothing the same
    assert frameread.overlay(frame, [other_shot]) is None
    moved = trace.frame_from(with_logo(done(ground(seed=8, size=(H + 40, W + 40)))[40:, 40:]))
    alone = frameread.overlay(frame, [moved])
    assert alone is not None and frameread.overlay(frame, [moved, other_shot, frame]) == pytest.approx(alone)


def test_the_model_reads_at_its_own_scale_when_the_frame_says_what_it_measures():
    assert frameread.scale_for(192.0, 960, 960) == pytest.approx(1.0)
    assert frameread.scale_for(96.0, 960, 960) == pytest.approx(0.5)
    assert frameread.scale_for(1e6, 960, 960) == 4.0
    assert frameread.scale_for(None, 960, 960) == pytest.approx(framemodel.MODEL_DEFAULT_PX / 960)


# -- the frame reader: a checkpoint read without PyTorch, as ONNX for OpenCV --------------------------------


def unet_weights(fill=0.0):
    """Every weight of the U-Net (ResNet-34 encoder, smp's decoder, 19 outputs), named as the checkpoint
    names them, all `fill`, the batch norms an identity."""
    out: dict[str, np.ndarray] = {}

    def conv(name, o, i, k, bias=False):
        out[f"{name}.weight"] = np.full((o, i, k, k), fill, np.float32)
        if bias:
            out[f"{name}.bias"] = np.zeros(o, np.float32)

    def bn(name, n):
        out[f"{name}.weight"] = np.ones(n, np.float32)
        out[f"{name}.bias"] = np.zeros(n, np.float32)
        out[f"{name}.running_mean"] = np.zeros(n, np.float32)
        out[f"{name}.running_var"] = np.ones(n, np.float32)
        out[f"{name}.num_batches_tracked"] = np.zeros((), np.int64)

    conv("encoder.conv1", 64, 3, 7)
    bn("encoder.bn1", 64)
    into = 64
    for stage, (blocks, width) in enumerate(framemodel.STAGES, start=1):
        for block in range(blocks):
            name = f"encoder.layer{stage}.{block}"
            conv(f"{name}.conv1", width, into, 3)
            bn(f"{name}.bn1", width)
            conv(f"{name}.conv2", width, width, 3)
            bn(f"{name}.bn2", width)
            if block == 0 and stage > 1:
                conv(f"{name}.downsample.0", width, into, 1)
                bn(f"{name}.downsample.1", width)
            into = width
    for index, (width, skip) in enumerate(zip(framemodel.DECODER, (256, 128, 64, 64, 0))):
        name = f"decoder.blocks.{index}"
        conv(f"{name}.conv1.0", width, into + skip, 3)
        bn(f"{name}.conv1.1", width)
        conv(f"{name}.conv2.0", width, width, 3)
        bn(f"{name}.conv2.1", width)
        into = width
    conv("segmentation_head.0", framemodel.OUTPUTS, 16, 3, bias=True)
    return out


@pytest.fixture()
def fake_torch(monkeypatch):
    """Just enough of `torch`'s names for pickle to write a checkpoint as PyTorch does."""
    torch = types.ModuleType("torch")
    utils = types.ModuleType("torch._utils")

    def _rebuild_tensor_v2(*args):
        raise AssertionError("never called while writing")

    _rebuild_tensor_v2.__module__ = "torch._utils"
    _rebuild_tensor_v2.__qualname__ = "_rebuild_tensor_v2"
    utils._rebuild_tensor_v2 = _rebuild_tensor_v2
    for name in ("FloatStorage", "LongStorage"):
        setattr(torch, name, type(name, (), {"__module__": "torch"}))
    torch._utils = utils
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "torch._utils", utils)
    return torch


def checkpoint(torch, weights, prefix="model.seg_model."):
    """A checkpoint in PyTorch's zip form: `archive/data.pkl` naming tensors, `archive/data/<n>` their bytes."""

    class Tensor:
        def __init__(self, key, array):
            self.key, self.array = key, array

        def __reduce__(self):
            kind = torch.FloatStorage if self.array.dtype == np.float32 else torch.LongStorage
            storage = ("storage", kind, self.key, "cpu", int(self.array.size))
            stride = tuple(int(s // self.array.itemsize) for s in self.array.strides)
            return (sys.modules["torch._utils"]._rebuild_tensor_v2, (_Persist(storage), 0, self.array.shape, stride, False, {}))

    class _Persist:
        def __init__(self, pid):
            self.pid = pid

    class Pickler(pickle.Pickler):
        def persistent_id(self, obj):
            return obj.pid if isinstance(obj, _Persist) else None

    from collections import OrderedDict

    state = OrderedDict()
    blobs = {}
    for k, (name, array) in enumerate(weights.items()):
        array = np.ascontiguousarray(array)
        state[prefix + name] = Tensor(str(k), array)
        blobs[str(k)] = array.astype(array.dtype.newbyteorder("<")).tobytes()
    state["criterion.weight"] = Tensor("crit", np.ones(19, np.float32))
    blobs["crit"] = np.ones(19, np.float32).tobytes()
    pickled = io.BytesIO()
    Pickler(pickled, protocol=2).dump(state)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("archive/data.pkl", pickled.getvalue())
        for key, data in blobs.items():
            archive.writestr(f"archive/data/{key}", data)
        archive.writestr("archive/version", "3\n")
    return out.getvalue()


def test_a_checkpoint_is_read_without_pytorch_and_its_network_runs_in_opencv(fake_torch, tmp_path):
    weights = unet_weights()
    # the last decoder block's batch norm says 1 everywhere, the head adds its 16 channels' middles for cover 3
    weights["decoder.blocks.4.conv2.1.bias"][:] = 0.5
    weights["decoder.blocks.4.conv2.1.weight"][:] = 2.0
    weights["decoder.blocks.4.conv2.1.running_mean"][:] = -0.25
    weights["decoder.blocks.4.conv2.1.running_var"][:] = 3.0
    weights["segmentation_head.0.weight"][3, :, 1, 1] = 1.0
    weights["segmentation_head.0.bias"][5] = -2.0
    read = framemodel._weights(checkpoint(fake_torch, weights))
    assert set(read) == set(weights) | {"criterion.weight"}
    assert read["decoder.blocks.4.conv2.1.running_var"][0] == 3.0
    path = tmp_path / "net.onnx"
    with path.open("wb") as out:
        framemodel.write_onnx(read, out)
    net = framemodel._net(path.read_bytes())
    net.setInput(np.zeros((1, 3, 64, 64), np.float32))
    logits = net.forward()
    assert logits.shape == (1, framemodel.OUTPUTS, 64, 64)
    each = 2.0 / np.sqrt(3.0 + framemodel.BN_EPS) * 0.25 + 0.5  # (0 - mean) × scale + beta, through the ReLU
    assert logits[0, 3] == pytest.approx(np.full((64, 64), 16 * each), abs=1e-4)
    assert logits[0, 5] == pytest.approx(np.full((64, 64), -2.0), abs=1e-5)
    assert np.abs(logits[0, [0, 1, 2, 4, 6]]).max() < 1e-5


def test_a_checkpoint_naming_anything_else_is_refused(fake_torch):
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as archive:
        archive.writestr("archive/data.pkl", b"cos\nsystem\n(S'echo pwned'\ntR.")
    with pytest.raises(framemodel.ModelError, match="names os.system"):
        framemodel._weights(evil.getvalue())
    with pytest.raises(framemodel.ModelError, match="not a zip"):
        framemodel._weights(b"not a zip")
    weights = unet_weights()
    del weights["encoder.layer3.2.conv1.weight"]
    with pytest.raises(framemodel.ModelError, match="lacks encoder.layer3.2.conv1.weight"):
        framemodel.write_onnx(framemodel._weights(checkpoint(fake_torch, weights)), io.BytesIO())
    weights = unet_weights()
    weights["segmentation_head.0.weight"] = np.zeros((12, 16, 3, 3), np.float32)
    with pytest.raises(framemodel.ModelError, match="segmentation_head.0.weight"):
        framemodel.write_onnx(weights, io.BytesIO())


def test_a_reading_covers_the_whole_picture_in_squares_and_never_a_switched_off_cover():
    class Net:
        """Says cover 14 (switched off) loudest, cover 6 next, everywhere, as a tile of the size given."""

        def __init__(self):
            self.shapes = []

        def setInput(self, blob):
            self.shapes.append(blob.shape)

        def forward(self):
            out = np.zeros((1, framemodel.OUTPUTS, *self.shapes[-1][2:]), np.float32)
            out[0, 14], out[0, 6] = 9.0, 5.0
            return out

    net = Net()
    chance = framemodel.probabilities(net, np.zeros((500, 900, 3), np.uint8))
    assert chance.shape == (framemodel.OUTPUTS, 500, 900)
    assert (chance.argmax(axis=0) == 6).all()
    assert len(net.shapes) == len(framemodel._starts(500)) * len(framemodel._starts(900)) > 1
    assert all(shape == (1, 3, framemodel.TILE, framemodel.TILE) for shape in net.shapes)
    small = framemodel.probabilities(Net(), np.zeros((100, 120, 3), np.uint8))
    assert small.shape == (framemodel.OUTPUTS, 100, 120)


# -- its download ------------------------------------------------------------------------------------------


@pytest.fixture()
def hub(monkeypatch, tmp_path, fake_torch):
    """Hugging Face as a stand-in: the page redirects to its store, which sends the checkpoint."""
    monkeypatch.setattr(framemodel, "models_dir", lambda: tmp_path / "models")
    body = checkpoint(fake_torch, unet_weights())
    import hashlib

    monkeypatch.setattr(framemodel, "SHA256", hashlib.sha256(body).hexdigest())
    monkeypatch.setattr(framemodel, "BYTES", len(body))
    seen = []
    where = {"store": "https://cas-bridge.xethub.hf.co/blob"}

    def handler(request):
        seen.append(str(request.url))
        if request.url.host == "huggingface.co":
            return httpx.Response(302, headers={"location": where["store"]})
        return httpx.Response(200, content=body)

    monkeypatch.setattr(framemodel, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return seen, where, body


def test_the_reader_downloads_on_a_press_is_checked_and_kept_as_onnx(hub):
    seen, _, _ = hub
    assert framemodel.state()["state"] == "none"
    framemodel.start()
    assert framemodel.wait_idle(60)
    state = framemodel.state()
    assert state["state"] == "kept", state
    assert state["licence"].startswith("Etalab")
    assert seen == [framemodel.URL, "https://cas-bridge.xethub.hf.co/blob"]
    assert framemodel.available()
    assert not list((framemodel.models_dir()).glob(".staging-*"))
    covers = framemodel.classify(np.zeros((90, 160, 3), np.uint8), 1.0)
    assert covers.shape == (90, 160) and covers.dtype == np.uint8
    framemodel.remove()
    assert framemodel.state()["state"] == "none"


@pytest.mark.parametrize(
    "store, says",
    [
        ("http://cas-bridge.xethub.hf.co/blob", "pointed away"),
        ("https://example.com/blob", "pointed away"),
        ("https://huggingface.co.evil.example/blob", "pointed away"),
    ],
)
def test_the_reader_is_only_taken_from_hugging_face_over_https(hub, store, says):
    _, where, _ = hub
    where["store"] = store
    framemodel.start()
    assert framemodel.wait_idle(60)
    state = framemodel.state()
    assert state["state"] == "failed" and says in state["reason"]
    assert not framemodel.available()


def test_a_reader_that_is_not_the_one_expected_is_not_kept(hub, monkeypatch):
    monkeypatch.setattr(framemodel, "SHA256", "0" * 64)
    framemodel.start()
    assert framemodel.wait_idle(60)
    assert framemodel.state() == {**framemodel.state(), "state": "failed", "reason": "what came is not the reader expected: try again"}
    assert not framemodel.available()
    assert not list(framemodel.models_dir().glob("*"))


# -- the route ---------------------------------------------------------------------------------------------


def _case_with(client, files):
    from azimut.workspace import Case

    case_id = client.post("/api/cases", json={"name": "Find"}).json()["id"]
    media = Case.open(case_id).tool_root / "media"
    media.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (media / name).write_bytes(data)
    return case_id


def _png(rgb):
    out = io.BytesIO()
    Image.fromarray(rgb).save(out, "PNG")
    return out.getvalue()


def test_the_route_finds_everything_on_a_case_picture_by_colour_until_the_reader_is_here(client):
    case_id = _case_with(client, {"drone.png": _png(aerial().rgb), "clip.mp4": b"not really"})
    body = {"case": case_id, "picture": "media/drone.png", "op": "find"}
    answer = client.post("/api/landmarks/trace", json=body)
    assert answer.status_code == 200, answer.text
    said = answer.json()
    assert said["shape"] is None and said["by"] == "colour"
    assert said["reader"]["state"] == "none" and said["reader"]["megabytes"] == 98
    assert {one["kind"] for one in said["found"]} >= {"road", "trees"}
    assert client.post("/api/landmarks/trace", json={**body, "across_m": 180}).status_code == 200
    for wrong in ({"across_m": 0}, {"across_m": 1e6}, {"stroke": [[0.1, 0.1], [0.2, 0.2]]}, {"box": [0, 0, 1, 1]}):
        assert client.post("/api/landmarks/trace", json={**body, **wrong}).status_code == 422, wrong
    assert client.post("/api/landmarks/trace", json={"case": case_id, "picture": "media/drone.png", "op": "tracks", "across_m": 5}).status_code == 422


def test_the_route_reads_a_videos_frame_beside_its_moments_before_and_after_keeping_only_its_own(client, monkeypatch):
    case_id = _case_with(client, {"clip.mp4": b"not really"})
    decoded = []
    picture = aerial().rgb
    monkeypatch.setattr(trace, "video_duration", lambda path: 10.0)
    monkeypatch.setattr(trace, "_decode", lambda path, time: decoded.append(time) or picture)
    body = {"case": case_id, "picture": "media/clip.mp4", "op": "find"}
    assert client.post("/api/landmarks/trace", json={**body, "time": 5.0}).status_code == 200
    assert decoded == [5.0, 3.5, 6.5, 2.0, 8.0]
    # the moments beside it are read once and let go: the traced one stays decoded for the next stroke
    assert trace.frames_kept() == 1
    decoded.clear()
    assert client.post("/api/landmarks/trace", json={**body, "time": 5.0, "op": "horizon"}).status_code == 200
    assert decoded == []
    assert client.post("/api/landmarks/trace", json={**body, "time": 8.0}).status_code == 200
    assert decoded == [8.0, 6.5, 9.5, 5.0]


def test_a_reader_failing_on_a_frame_falls_back_on_colour_logs_it_and_says_so(client, monkeypatch, caplog):
    case_id = _case_with(client, {"drone.png": _png(aerial().rgb)})
    monkeypatch.setattr(framemodel, "available", lambda: True)

    def broken(scale):
        def classify(rgb):
            raise cv2.error("the network would not read this frame")

        return classify

    monkeypatch.setattr(framemodel, "classifier", broken)
    with caplog.at_level("WARNING", logger="azimut.api.landmarks_trace"):
        answer = client.post("/api/landmarks/trace", json={"case": case_id, "picture": "media/drone.png", "op": "find"})
    assert answer.status_code == 200, answer.text
    said = answer.json()
    assert said["by"] == "colour" and said["reader_failed"] is True
    assert said["says"] == "The frame reader failed on this frame, so it was read by colour."
    assert said["found"]
    assert any("frame reader failed" in record.getMessage() for record in caplog.records)


def test_the_reader_routes_say_it_download_it_on_a_press_and_delete_it(client, monkeypatch):
    started = []
    monkeypatch.setattr(framemodel, "start", lambda: started.append(1) or {"state": "downloading"})
    assert client.get("/api/landmarks/reader").json()["state"] == "none"
    assert client.post("/api/landmarks/reader").json() == {"state": "downloading"}
    assert started == [1]

    def busy():
        raise framemodel.Refused("The reader is downloading already.")

    monkeypatch.setattr(framemodel, "start", busy)
    refused = client.post("/api/landmarks/reader")
    assert refused.status_code == 409 and refused.json()["detail"] == "The reader is downloading already."
    assert client.post("/api/landmarks/reader/cancel").status_code == 200
    framemodel.models_dir().mkdir(parents=True, exist_ok=True)
    framemodel._onnx_path().write_bytes(b"x")
    kept = client.get("/api/landmarks/reader").json()
    assert kept["state"] == "kept" and kept["bytes"] == 1
    assert client.delete("/api/landmarks/reader").json()["state"] == "none"
    assert not framemodel._onnx_path().exists()


def test_nothing_reaches_the_network_until_the_reader_is_asked_for(client, monkeypatch):
    def no_network():
        raise AssertionError("the network was reached")

    monkeypatch.setattr(framemodel, "_client", no_network)
    case_id = _case_with(client, {"drone.png": _png(aerial().rgb)})
    assert client.post("/api/landmarks/trace", json={"case": case_id, "picture": "media/drone.png", "op": "find"}).status_code == 200
    assert client.get("/api/landmarks/reader").status_code == 200
