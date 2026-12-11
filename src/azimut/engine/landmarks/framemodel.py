"""The frame reader: IGN's FLAIR land-cover network, downloaded once on the analyst's press and run on this
machine through OpenCV (`cv2.dnn`), so reading a drone's frame needs no new program and no Python package.

**The model.** FLAIR-INC RGB, 15 covers, a U-Net with a ResNet-34 encoder (`segmentation_models_pytorch`'s
`Unet`), trained by IGN on 218,400 patches of French aerial photos at 0.2 m a pixel. Licence: Etalab Open
Licence 2.0, free reuse (commercial included) crediting IGN. It is published as PyTorch weights only, on
IGN's page on Hugging Face: `URL` (pinned to a commit) is downloaded, checked against `SHA256`, read without
PyTorch (`_weights`: the checkpoint is a zip of raw tensors and a pickle naming them, read by an unpickler
that knows four names and refuses any other), its batch norms folded into its convolutions, and written as
an ONNX graph (`write_onnx`, protobuf written by hand) that OpenCV reads. Only the ONNX file is kept, under
`models_dir()`; the download is thrown away. The checkpoint goes to the disk as it comes and is read from
there, each weight a view on its bytes, folded and written straight to the ONNX file: about 0.3 GB at the
most while it converts.

**A reading** (`classify`): the frame's working copy resized to about 0.2 m a pixel (`scale`), normalised as
IGN trained it, read in overlapping `TILE` squares, each cover's probability averaged where squares
overlap; FLAIR's four switched-off covers never win. The network is loaded for each reading and let go
after, so it holds no memory between presses. A 1280 × 720 frame read at the default scale peaks at about
0.6 GB for the whole process, 3 s on eight cores; squares of 384 would take 1 GB for the same answer.

**The download** runs on the analyst's press (`start`), one at a time, its size said first, from
`huggingface.co` over HTTPS, following redirects only to Hugging Face's own hosts; anything failing ends it
with its reason and keeps nothing.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import pickle
import shutil
import threading
import time
import zipfile
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

import cv2
import httpx
import numpy as np

from ... import config
from .. import tiles

logger = logging.getLogger(__name__)

MODEL_ID = "flair-inc-rgb-15cl-resnet34-unet"
NAME = "IGN FLAIR land cover (RGB, 15 covers)"
LICENCE = "Etalab Open Licence 2.0 (IGN)"
PAGE = "https://huggingface.co/IGNF/FLAIR-INC_rgb_15cl_resnet34-unet"
URL = (
    "https://huggingface.co/IGNF/FLAIR-INC_rgb_15cl_resnet34-unet/resolve/d8a81bc5bc46357677ba0569e83c4c68d3f78b89/"
    "FLAIR-INC_rgb_15cl_resnet34-unet_weights.pth"
)
SHA256 = "d0033871116361360fa6d2024cc4425a01858afdff1bef2ed1d35514cd48a015"
BYTES = 97_932_755
#: Hosts the download may be sent to: Hugging Face and the stores it redirects to.
HOSTS = ("huggingface.co", ".huggingface.co", ".hf.co")
TIMEOUT = httpx.Timeout(30.0, read=120.0)
CHUNK = 1 << 20

#: What a pixel measures in the photos the model learnt from, metres, and the longer side a frame is read
#: at when its scale is unknown (a drone's frame at 100 to 150 m is near that).
MODEL_MPP = 0.2
MODEL_DEFAULT_PX = 768
#: The square read at once, its overlap with the next, pixels (multiples of 32, the encoder's stride).
TILE = 256
OVERLAP = 64
#: The most pixels a reading resizes a frame to: past it, it is read coarser.
READ_PIXELS_MAX = 2_000_000
#: IGN's normalisation (the mean and spread of its training photos, RGB).
MEAN = np.array([105.08, 110.87, 101.82], np.float32)
STD = np.array([52.17, 45.38, 44.00], np.float32)
#: The network's outputs, and the four covers IGN switched off in training (clear cut, mixed, ligneous, other).
OUTPUTS = 19
OFF = (14, 15, 16, 18)
#: ResNet-34's blocks per stage and their widths, and the decoder's.
STAGES = ((3, 64), (4, 128), (6, 256), (3, 512))
DECODER = (256, 128, 64, 32, 16)
BN_EPS = 1e-5


def models_dir() -> Path:
    """Where the reader is kept: the workspace's cache, never beside the program."""
    return config.internal_dir() / "cache" / "frame-reader"


def _onnx_path() -> Path:
    return models_dir() / f"{MODEL_ID}.onnx"


def _meta_path() -> Path:
    return models_dir() / f"{MODEL_ID}.json"


class ModelError(ValueError):
    """A checkpoint that is not the network expected, said in words."""


# -- the checkpoint, read without PyTorch -------------------------------------------------------------------


@dataclass(frozen=True)
class _Storage:
    dtype: np.dtype[Any]
    key: str


@dataclass(frozen=True)
class _Tensor:
    storage: _Storage
    offset: int
    size: tuple[int, ...]
    stride: tuple[int, ...]


def _rebuild(storage: _Storage, offset: int, size: tuple[int, ...], stride: tuple[int, ...], *_: Any) -> _Tensor:
    return _Tensor(storage, int(offset), tuple(int(n) for n in size), tuple(int(n) for n in stride))


_DTYPES: dict[str, np.dtype[Any]] = {"FloatStorage": np.dtype("<f4"), "LongStorage": np.dtype("<i8"), "HalfStorage": np.dtype("<f2")}


class _Unpickler(pickle.Unpickler):
    """A checkpoint's pickle, which may name an ordered dict, tensors and their storages, and nothing else."""

    def find_class(self, module: str, name: str) -> Any:
        if (module, name) == ("collections", "OrderedDict"):
            return OrderedDict
        if (module, name) == ("torch._utils", "_rebuild_tensor_v2"):
            return _rebuild
        if module == "torch" and name in _DTYPES:
            return name
        raise ModelError(f"the checkpoint names {module}.{name}, which a plain set of weights never does")

    def persistent_load(self, pid: Any) -> _Storage:
        if not (isinstance(pid, tuple) and len(pid) >= 3 and pid[0] == "storage" and pid[1] in _DTYPES):
            raise ModelError("the checkpoint holds a storage of an unknown kind")
        return _Storage(_DTYPES[str(pid[1])], str(pid[2]))


def _weights(source: Path | bytes) -> dict[str, np.ndarray]:
    """A PyTorch checkpoint (its zip form, a file or its bytes) as arrays by name, the `model.seg_model.`
    before each dropped. Each array is a view on its storage's bytes, read once: no copy."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source)
    except zipfile.BadZipFile as exc:
        raise ModelError("the checkpoint is not a zip") from exc
    with archive:
        pickled = [name for name in archive.namelist() if name.endswith("/data.pkl") or name == "data.pkl"]
        if len(pickled) != 1:
            raise ModelError("the checkpoint holds no single data.pkl")
        root = pickled[0][: -len("data.pkl")]
        loaded = _Unpickler(io.BytesIO(archive.read(pickled[0]))).load()
        if isinstance(loaded, dict) and "state_dict" in loaded:
            loaded = loaded["state_dict"]
        if not isinstance(loaded, dict):
            raise ModelError("the checkpoint holds no weights")
        storages: dict[str, bytes] = {}
        out: dict[str, np.ndarray] = {}
        for name, tensor in loaded.items():
            if not isinstance(tensor, _Tensor):
                continue
            key = tensor.storage.key
            if key not in storages:
                storages[key] = archive.read(f"{root}data/{key}")
            flat = np.frombuffer(storages[key], dtype=tensor.storage.dtype)
            itemsize = flat.itemsize
            need = tensor.offset + 1 + sum((n - 1) * s for n, s in zip(tensor.size, tensor.stride))
            if min(tensor.size, default=1) <= 0 or need > len(flat):
                raise ModelError(f"the checkpoint's {name} runs past its storage")
            view = np.lib.stride_tricks.as_strided(
                flat[tensor.offset:], shape=tensor.size, strides=tuple(s * itemsize for s in tensor.stride)
            )
            short = str(name)
            for prefix in ("model.seg_model.", "seg_model.", "model."):
                if short.startswith(prefix):
                    short = short[len(prefix):]
                    break
            if view.dtype.kind == "f" and view.dtype != np.float32:
                view = view.astype(np.float32)
            out[short] = np.ascontiguousarray(view)
        return out


# -- the network as an ONNX graph ------------------------------------------------------------------------------


def _varint(value: int) -> bytes:
    value &= (1 << 64) - 1
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _field(number: int, payload: bytes | int | str) -> bytes:
    """One protobuf field: a varint for an int, length-delimited for bytes and text."""
    if isinstance(payload, int):
        return _varint(number << 3) + _varint(payload)
    data = payload.encode("utf-8") if isinstance(payload, str) else payload
    return _varint(number << 3 | 2) + _varint(len(data)) + data


def _tensor(name: str, array: np.ndarray) -> tuple[bytes, np.ndarray]:
    """An ONNX TensorProto as its head (everything up to its raw bytes' length) and the array whose bytes
    follow, little-endian float32: written straight from the array, never copied into bytes."""
    raw = np.ascontiguousarray(array, dtype=np.dtype("<f4"))
    head = b"".join(_field(1, int(n)) for n in raw.shape) + _field(2, 1) + _field(8, name)
    return head + _varint(9 << 3 | 2) + _varint(raw.nbytes), raw


def _attribute(name: str, value: int | str | Iterable[int]) -> bytes:
    if isinstance(value, int):
        return _field(1, name) + _field(3, value) + _field(20, 2)
    if isinstance(value, str):
        return _field(1, name) + _field(4, value.encode()) + _field(20, 3)
    return _field(1, name) + b"".join(_field(8, int(n)) for n in value) + _field(20, 7)


def _value_info(name: str, shape: Iterable[int]) -> bytes:
    dims = b"".join(_field(1, _field(1, int(n))) for n in shape)
    return _field(1, name) + _field(2, _field(1, _field(1, 1) + _field(2, dims)))


class _Graph:
    """The network written node by node, its weights as initializers."""

    def __init__(self, weights: dict[str, np.ndarray]) -> None:
        self.weights = weights
        self.nodes: list[bytes] = []
        self.initializers: list[tuple[bytes, np.ndarray]] = []
        self.count = 0

    def _name(self, stem: str) -> str:
        self.count += 1
        return f"{stem}_{self.count}"

    def _const(self, stem: str, array: np.ndarray) -> str:
        name = self._name(stem)
        self.initializers.append(_tensor(name, array))
        return name

    def node(self, op: str, inputs: list[str], **attributes: int | str | Iterable[int]) -> str:
        out = self._name(op.lower())
        body = b"".join(_field(1, name) for name in inputs) + _field(2, out) + _field(3, out) + _field(4, op)
        body += b"".join(_field(5, _attribute(key, value)) for key, value in attributes.items())
        self.nodes.append(body)
        return out

    def _get(self, key: str, shape: tuple[int, ...] | None = None) -> np.ndarray:
        """A weight, taken from the checkpoint's (its storage let go once folded in)."""
        if key not in self.weights:
            raise ModelError(f"the checkpoint lacks {key}")
        array = self.weights.pop(key)
        if shape is not None and array.shape != shape:
            raise ModelError(f"the checkpoint's {key} is {array.shape}, not {shape}")
        return array

    def conv(self, x: str, conv: str, bn: str | None, *, out: int, into: int, size: int, stride: int = 1, relu: bool = True) -> str:
        """A convolution, its batch norm folded in, and a ReLU after it unless said."""
        weight = self._get(f"{conv}.weight", (out, into, size, size)).astype(np.float64)
        bias = self._get(f"{conv}.bias", (out,)).astype(np.float64) if f"{conv}.bias" in self.weights else np.zeros(out)
        if bn is not None:
            gamma, beta = self._get(f"{bn}.weight", (out,)), self._get(f"{bn}.bias", (out,))
            mean, var = self._get(f"{bn}.running_mean", (out,)), self._get(f"{bn}.running_var", (out,))
            scale = gamma / np.sqrt(var.astype(np.float64) + BN_EPS)
            weight = weight * scale[:, None, None, None]
            bias = (bias - mean) * scale + beta
        pad = size // 2
        y = self.node(
            "Conv", [x, self._const("w", weight.astype(np.float32)), self._const("b", bias.astype(np.float32))],
            kernel_shape=(size, size), strides=(stride, stride), pads=(pad, pad, pad, pad), dilations=(1, 1), group=1,
        )
        return self.node("Relu", [y]) if relu else y

    def chunks(self) -> list[bytes | np.ndarray]:
        """The model's protobuf in pieces, the weights' arrays among them as they are: written one after
        another they make the ONNX file."""
        x = "image"
        g = self
        # the encoder: ResNet-34, its features at a half, a quarter … a thirty-second of the input
        x = g.conv(x, "encoder.conv1", "encoder.bn1", out=64, into=3, size=7, stride=2)
        features = [x]
        x = g.node("MaxPool", [x], kernel_shape=(3, 3), strides=(2, 2), pads=(1, 1, 1, 1), ceil_mode=0, dilations=(1, 1))
        into = 64
        for stage, (blocks, width) in enumerate(STAGES, start=1):
            for block in range(blocks):
                stride = 2 if block == 0 and stage > 1 else 1
                name = f"encoder.layer{stage}.{block}"
                y = g.conv(x, f"{name}.conv1", f"{name}.bn1", out=width, into=into, size=3, stride=stride)
                y = g.conv(y, f"{name}.conv2", f"{name}.bn2", out=width, into=width, size=3, relu=False)
                skip = x
                if f"{name}.downsample.0.weight" in g.weights:
                    skip = g.conv(x, f"{name}.downsample.0", f"{name}.downsample.1", out=width, into=into, size=1, stride=stride, relu=False)
                x = g.node("Relu", [g.node("Add", [y, skip])])
                into = width
            features.append(x)
        # the decoder: up by two, the encoder's feature of that size beside it, two convolutions
        skips: list[str | None] = [features[3], features[2], features[1], features[0], None]
        skip_widths = [256, 128, 64, 64, 0]
        scales = g._const("scales", np.array([1.0, 1.0, 2.0, 2.0], np.float32))
        for index, (width, beside, skip_width) in enumerate(zip(DECODER, skips, skip_widths)):
            x = g.node("Resize", [x, "", scales], mode="nearest", coordinate_transformation_mode="asymmetric", nearest_mode="floor")
            if beside is not None:
                x = g.node("Concat", [x, beside], axis=1)
            name = f"decoder.blocks.{index}"
            x = g.conv(x, f"{name}.conv1.0", f"{name}.conv1.1", out=width, into=into + skip_width, size=3)
            x = g.conv(x, f"{name}.conv2.0", f"{name}.conv2.1", out=width, into=width, size=3)
            into = width
        logits = g.conv(x, "segmentation_head.0", None, out=OUTPUTS, into=into, size=3, relu=False)
        small = b"".join(_field(1, node) for node in g.nodes) + _field(2, MODEL_ID)
        tail = _field(11, _value_info("image", (1, 3, TILE, TILE))) + _field(12, _value_info(logits, (1, OUTPUTS, TILE, TILE)))
        pieces: list[bytes | np.ndarray] = [small]
        for head, raw in g.initializers:
            pieces += [_varint(5 << 3 | 2) + _varint(len(head) + raw.nbytes) + head, raw]
        pieces.append(tail)
        graph_length = sum(piece.nbytes if isinstance(piece, np.ndarray) else len(piece) for piece in pieces)
        opset = _field(1, "") + _field(2, 13)
        top = _field(1, 7) + _field(2, "azimut") + _field(8, opset) + _varint(7 << 3 | 2) + _varint(graph_length)
        return [top, *pieces]


def write_onnx(weights: dict[str, np.ndarray], out: BinaryIO) -> None:
    """The network the weights are for, written as an ONNX model OpenCV reads, each weight's bytes straight
    from its array; `ModelError` when they are not its. The weights are taken from `weights` as they are
    folded in, so the checkpoint's memory goes as the model's comes."""
    for piece in _Graph(weights).chunks():
        out.write(memoryview(piece).cast("B") if isinstance(piece, np.ndarray) else piece)


# -- a reading ----------------------------------------------------------------------------------------------


def available() -> bool:
    return _onnx_path().is_file()


def _net(model: bytes) -> Any:
    """The network from its ONNX bytes (read from memory: OpenCV's own file reading trips on a path
    outside ASCII on Windows)."""
    return cv2.dnn.readNetFromONNX(np.frombuffer(model, np.uint8))


_read_lock = threading.Lock()


def _starts(length: int) -> list[int]:
    if length <= TILE:
        return [0]
    step = TILE - OVERLAP
    starts = list(range(0, length - TILE + 1, step))
    if starts[-1] + TILE < length:
        starts.append(length - TILE)
    return starts


def probabilities(net: Any, rgb: np.ndarray) -> np.ndarray:
    """Each cover's probability for every pixel of an RGB picture, `(OUTPUTS, height, width)`, read in
    overlapping squares (a picture smaller than one is padded by reflection)."""
    height, width = rgb.shape[:2]
    tall, wide = max(height, TILE), max(width, TILE)
    padded = cv2.copyMakeBorder(rgb, 0, tall - height, 0, wide - width, cv2.BORDER_REFLECT_101) if (tall, wide) != (height, width) else rgb
    total = np.zeros((OUTPUTS, tall, wide), np.float32)
    weight = np.zeros((tall, wide), np.float32)
    # each square counts most at its middle, so the seams do not show
    ramp = np.minimum(np.arange(TILE) + 1, TILE - np.arange(TILE)).astype(np.float32)
    taper = np.minimum(np.outer(ramp, ramp) / (OVERLAP / 2) ** 2, 1.0)
    for y in _starts(tall):
        for x in _starts(wide):
            square = (padded[y : y + TILE, x : x + TILE].astype(np.float32) - MEAN) / STD
            net.setInput(np.ascontiguousarray(square.transpose(2, 0, 1)[None]))
            logits = net.forward()[0]
            logits = logits - logits.max(axis=0, keepdims=True)
            chance = np.exp(logits)
            chance /= chance.sum(axis=0, keepdims=True)
            total[:, y : y + TILE, x : x + TILE] += chance * taper
            weight[y : y + TILE, x : x + TILE] += taper
    total /= np.maximum(weight, 1e-6)
    total[list(OFF)] = 0.0
    return total[:, :height, :width]


def classify(rgb: np.ndarray, scale: float) -> np.ndarray:
    """Each pixel's cover (FLAIR's, 0-based) for an RGB picture, read resized by `scale` (bounded by
    `READ_PIXELS_MAX`) and handed back at the picture's size."""
    path = _onnx_path()
    if not path.is_file():
        raise FileNotFoundError("the frame reader is not downloaded")
    height, width = rgb.shape[:2]
    scale = min(scale, (READ_PIXELS_MAX / max(1, width * height)) ** 0.5)
    size = (max(32, round(width * scale)), max(32, round(height * scale)))
    small = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    with _read_lock:
        model = path.read_bytes()
        net = _net(model)
        del model
        try:
            chance = probabilities(net, small)
        finally:
            del net
    covers = chance.argmax(axis=0).astype(np.uint8)
    return np.asarray(cv2.resize(covers, (width, height), interpolation=cv2.INTER_NEAREST))


def classifier(scale: float) -> Callable[[np.ndarray], np.ndarray]:
    return lambda rgb: classify(rgb, scale)


# -- the download ------------------------------------------------------------------------------------------


@dataclass
class _Download:
    state: str = "running"
    bytes: int = 0
    total: int = BYTES
    reason: str | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


_lock = threading.Lock()
_job: _Download | None = None


class Refused(Exception):
    """A download that cannot start, and why."""


class Unavailable(Exception):
    """Hugging Face could not be read, or sent what is not the model."""


def state() -> dict[str, Any]:
    """How the reader stands: `kept` (with the bytes it takes on the disk), `downloading` (with its
    progress), `failed` (with why) or `none`, with what it is, how much it weighs and its licence."""
    with _lock:
        job = _job
        running = None if job is None else (job.state, job.bytes, job.total, job.reason)
    try:
        kept: int | None = _onnx_path().stat().st_size
    except OSError:
        kept = None
    out: dict[str, Any] = {
        "state": "kept" if kept is not None else "none", "name": NAME, "licence": LICENCE, "page": PAGE,
        "megabytes": round(BYTES / 1e6), "bytes": kept, "progress": None, "reason": None,
    }
    if running is not None and running[0] == "running":
        out["state"] = "downloading"
        out["progress"] = {"bytes": running[1], "total": running[2]}
    elif running is not None and running[0] == "failed" and out["state"] == "none":
        out["state"], out["reason"] = "failed", running[3]
    return out


def start() -> dict[str, Any]:
    """Download the reader, on the analyst's press. `Refused` when another download runs or the disk is short."""
    global _job
    models_dir().mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(models_dir()).free
    if free < 3 * BYTES:
        raise Refused(f"The disk has {free / 1e9:.1f} GB free: the reader needs {3 * BYTES / 1e9:.1f} GB while it downloads.")
    with _lock:
        if _job is not None and _job.state == "running":
            raise Refused("The reader is downloading already.")
        _job = _Download()
        _job.thread = threading.Thread(target=_download, args=(_job,), name="landmarks-reader", daemon=True)
        _job.thread.start()
    return state()


def cancel() -> dict[str, Any]:
    with _lock:
        if _job is not None and _job.state == "running":
            _job.cancel.set()
    return state()


def remove() -> dict[str, Any]:
    """Delete the reader from the disk; the next Find everything reads by colour until it is downloaded again."""
    for path in (_onnx_path(), _meta_path()):
        path.unlink(missing_ok=True)
    return state()


def _allowed(url: httpx.URL) -> bool:
    host = url.host or ""
    return url.scheme == "https" and url.port in (None, 443) and any(
        host == suffix or (suffix.startswith(".") and host.endswith(suffix)) for suffix in HOSTS
    )


def _fetch(job: _Download, client: httpx.Client, path: Path) -> None:
    """The checkpoint written to `path`, followed through Hugging Face's redirects, checked against `SHA256`."""
    url = URL
    for _ in range(5):
        where = httpx.URL(url)
        if not _allowed(where):
            raise Unavailable("Hugging Face pointed away from its own servers")
        response = client.send(client.build_request("GET", url), stream=True)
        try:
            if response.status_code in (301, 302, 303, 307, 308) and "location" in response.headers:
                url = str(response.url.join(response.headers["location"]))
                continue
            if response.status_code != 200:
                raise Unavailable(f"Hugging Face answered {response.status_code}")
            digest = hashlib.sha256()
            got = 0
            with path.open("wb") as out:
                for chunk in response.iter_bytes(CHUNK):
                    if job.cancel.is_set():
                        raise InterruptedError("cancelled")
                    got += len(chunk)
                    if got > BYTES:
                        raise Unavailable("Hugging Face sent more than the reader weighs")
                    out.write(chunk)
                    digest.update(chunk)
                    with _lock:
                        job.bytes = got
            if digest.hexdigest() != SHA256:
                raise Unavailable("what came is not the reader expected: try again")
            return
        finally:
            response.close()
    raise Unavailable("Hugging Face redirected too many times")


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers={"User-Agent": tiles.USER_AGENT})


def _download(job: _Download) -> None:
    stem = models_dir() / f".staging-{os.urandom(4).hex()}"
    checkpoint, staging = stem.with_suffix(".pth"), stem.with_suffix(".onnx")
    try:
        with _client() as client:
            _fetch(job, client, checkpoint)
        with staging.open("wb") as out:
            write_onnx(_weights(checkpoint), out)
        checkpoint.unlink()
        _net(staging.read_bytes())  # it reads, or nothing is kept
        os.replace(staging, _onnx_path())
        _meta_path().write_text(json.dumps({
            "id": MODEL_ID, "name": NAME, "licence": LICENCE, "page": PAGE, "url": URL, "sha256": SHA256,
            "downloaded_at": time.time(),
        }), "utf-8")
        with _lock:
            job.state = "done"
    except InterruptedError:
        with _lock:
            job.state = "cancelled"
    except Unavailable as exc:
        _failed(job, str(exc))
    except httpx.HTTPError:
        _failed(job, "The connection to Hugging Face dropped: try again.")
    except (ModelError, cv2.error) as exc:
        logger.warning("landmarks: frame reader not usable: %s", exc)
        _failed(job, "The reader downloaded could not be read: try again.")
    except OSError as exc:
        _failed(job, f"The reader could not be written to the disk ({exc.strerror or exc}).")
    except Exception:  # whatever else: the download still ends, said
        logger.exception("landmarks: downloading the frame reader")
        _failed(job, "The reader could not be downloaded: try again.")
    finally:
        with _lock:
            if job.state == "running":
                job.state, job.reason = "failed", job.reason or "The reader could not be downloaded: try again."
        checkpoint.unlink(missing_ok=True)
        staging.unlink(missing_ok=True)


def _failed(job: _Download, reason: str) -> None:
    logger.info("landmarks: frame reader: %s", reason)
    with _lock:
        job.state, job.reason = "failed", reason


def wait_idle(timeout: float = 30.0) -> bool:
    """For tests: wait for a download to end."""
    with _lock:
        thread = None if _job is None else _job.thread
    if thread is not None:
        thread.join(timeout)
        return not thread.is_alive()
    return True


def forget() -> None:
    """For tests: forget the last download."""
    global _job
    with _lock:
        _job = None

