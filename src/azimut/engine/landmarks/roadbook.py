"""A country pack's roads, water and houses, read once for the whole country and kept as plain arrays.

`pack.py` reads a pack for an area of a few hundred square kilometres, every node of it held. A road sweep
(`sweep.py`) covers a province, where that would take gigabytes, and asks far less: where the roads run and
what they are made of, where the water is, where a house stands. So a pack is read here once, whole, into a
*road book* a later sweep of any area of that country opens at once.

**Two passes, bounded.** The file lists its nodes first, then the ways naming them. The ways are read first
(`osmpbf.Blocks`), keeping the roads and the water with the nodes they name and one node of each building;
then the nodes, keeping only those named. Past `REFS_BATCH` nodes named, what is held is settled and
written, and the reading goes on: a pack of any size is read holding a few hundred MB (Rhône-Alpes, 535 MB,
in five passes over its nodes, under 450 MB and 105 s). A part of the book is written per pass, and a sweep reads the parts one at a time.

**Roads** are what a vehicle drives: OpenStreetMap's highways from motorway to track, their links read as
the road they belong to. Paths, footways, parking aisles, driveways and tunnels are left out, as the rest
of Landmarks leaves them. Each keeps its class, and its surface as said (`surface`, else `tracktype`).

**Things** a scene names by a tag (`things`) are read on their own, the blocks that never write the tag's
words skipped whole, and kept per pack and tag: nodes as points, ways as lines or outlines.

Kept under `cache/landmarks/roads/`, inside Landmarks' cache budget: swept with its other data, the one read
longest ago first (opening a book touches it). Named by the pack's checksum, so a newer pack is read afresh,
and deleted when its pack is removed or replaced (`forget`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import struct
import threading
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from . import data, osmpbf
from . import pack as packs

logger = logging.getLogger(__name__)

#: What a book holds and how; a kept one of another version is read again.
VERSION = 1
MAGIC = b"AZROADS1"
#: The nodes named before what is held is settled and written. Ten million held Rhône-Alpes under 930 MB, four
#: million under 450 MB, a fifth slower.
REFS_BATCH = 4_000_000

#: The road classes kept, in the order their number is kept; a `_link` is read as its road.
CLASSES: tuple[str, ...] = (
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street",
    "service", "track", "road",
)
_CLASS = {name: i for i, name in enumerate(CLASSES)} | {
    f"{name}_link": i for i, name in enumerate(CLASSES[:5])
}
TRACK = CLASSES.index("track")
#: A service road this kind is not one a camera follows.
_SERVICE_OUT = frozenset({"driveway", "parking_aisle", "drive-through", "drive_through", "emergency_access"})

#: The surfaces kept, by number: none said, then the paved, then the unpaved, each as OpenStreetMap writes it.
_PAVED = ("paved", "asphalt", "concrete", "concrete:plates", "concrete:lanes", "paving_stones", "sett",
          "cobblestone", "unhewn_cobblestone", "metal", "chipseal", "bricks", "brick")
_UNPAVED = ("unpaved", "compacted", "fine_gravel", "gravel", "pebblestone", "dirt", "earth", "ground", "mud",
            "sand", "rock", "clay", "laterite", "grass", "soil", "dirt/sand", "stone", "grass_paver", "woodchips",
            "salt", "snow", "ice")
_GRADES = ("grade2", "grade3", "grade4", "grade5")
SURFACES: tuple[str, ...] = (
    "", *(f"surface={word}" for word in _PAVED), *(f"surface={word}" for word in _UNPAVED),
    *(f"tracktype={word}" for word in _GRADES),
)
#: Whether each surface kept is paved (1), unpaved (-1) or not said (0).
PAVING = np.array([0] + [1] * len(_PAVED) + [-1] * (len(_UNPAVED) + len(_GRADES)), dtype=np.int8)
_SURFACE = {name: i for i, name in enumerate(SURFACES)}

_WATERWAYS = frozenset({"river", "stream", "canal", "drain", "ditch", "wadi", "riverbank", "tidal_channel"})
_WATER_USES = frozenset({"reservoir", "basin"})
_RUNS_DRY = frozenset({"yes", "seasonal"})
INTERMITTENT, OUTLINE = 1, 2
_KEYS = ("highway", "building", "waterway", "natural", "landuse", "water")

#: What one reading of a pack's things keeps at most, every tag together: things, and the points laying them
#: (about 100 MB at the peak). A tag past it is said cut.
THINGS_MAX = 1_000_000
THING_POINTS_MAX = 6_000_000

Box = tuple[float, float, float, float]  # south, west, north, east
Progress = Callable[[float], None]
Cancelled = Callable[[], bool]


class Unreadable(Exception):
    """A pack that cannot be read into a book, and why (said as is)."""


# -- arrays kept in one file ------------------------------------------------------------------


def _write(path: Path, write: Callable[[Callable[[dict[str, np.ndarray]], None]], dict[str, Any]]) -> None:
    """Parts of named arrays written one after the other in one file, with where each lies said at its end,
    written aside then moved in. `write` is given the function that adds a part, and answers what else to say."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    parts: list[dict[str, Any]] = []
    try:
        with part.open("wb") as out:
            out.write(MAGIC)

            def add(arrays: dict[str, np.ndarray]) -> None:
                said = {}
                for name, array in arrays.items():
                    out.write(b"\0" * (-out.tell() % 8))
                    said[name] = [out.tell(), array.dtype.str, list(array.shape)]
                    out.write(memoryview(np.ascontiguousarray(array)).cast("B") if array.size else b"")
                parts.append(said)

            about = write(add)
            end = json.dumps({"version": VERSION, "about": about, "parts": parts}).encode()
            out.write(end + struct.pack("<Q", len(end)))
        try:
            os.replace(part, path)
        except PermissionError:
            # Windows moves nothing over a file another reading holds open: named by what it was read of,
            # that one holds the same
            if not path.is_file():
                raise
    finally:
        part.unlink(missing_ok=True)


@dataclass(frozen=True)
class Kept:
    """A kept file opened: what it says of itself, and its parts as arrays read off the disk as they are used."""

    about: dict[str, Any]
    parts: list[dict[str, np.ndarray]]


def _open(path: Path) -> Kept | None:
    """A kept file's parts, or None (and the file dropped) when it does not read or is of another version."""
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if handle.read(len(MAGIC)) != MAGIC or size < len(MAGIC) + 8:
                raise ValueError("not a kept book")
            handle.seek(size - 8)
            (length,) = struct.unpack("<Q", handle.read(8))
            if not 0 < length <= size - 8:
                raise ValueError("a kept book cut short")
            handle.seek(size - 8 - length)
            said = json.loads(handle.read(length))
        if said.get("version") != VERSION:
            raise ValueError("a kept book of another version")
        # read now: the cache's sweep, which lets the oldest go first, keeps a book in use
        os.utime(path)
        parts = []
        for one in said["parts"]:
            arrays = {}
            for name, (at, dtype, shape) in one.items():
                count = math.prod(shape)
                if at + count * np.dtype(dtype).itemsize > size:
                    raise ValueError("a kept book cut short")
                arrays[name] = np.memmap(path, dtype=dtype, mode="r", offset=at, shape=tuple(shape)) if count \
                    else np.zeros(tuple(shape), dtype=dtype)
            parts.append(arrays)
        return Kept(said["about"], parts)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        logger.info("landmarks: dropping %s, which does not read", path)
        try:
            path.unlink()
        except OSError:
            pass
        return None


def _folder() -> Path:
    return data.cache_dir() / "roads"


def _stem(meta: dict[str, Any]) -> str:
    return f"{str(meta.get('id')).replace('/', '--')}-{str(meta.get('md5'))[:12]}"


def _book_path(meta: dict[str, Any]) -> Path:
    return _folder() / f"{_stem(meta)}.roads"


def _things_path(meta: dict[str, Any], tag: str) -> Path:
    return _folder() / f"{_stem(meta)}-{hashlib.sha256(tag.encode()).hexdigest()[:16]}.things"


def forget(pack_id: str, keep_md5: str | None = None) -> None:
    """Delete what was read of a pack (its book, its things), but what was read of the copy `keep_md5` names:
    called when a pack is removed or downloaded again. Best effort: a file another reading holds open (Windows)
    is left for the cache's sweep."""
    folder = _folder()
    if not folder.is_dir():
        return
    named = re.compile(rf"^{re.escape(str(pack_id).replace('/', '--'))}-([0-9a-f]{{12}})(\.roads|-[0-9a-f]{{16}}\.things)$")
    for path in folder.iterdir():
        found = named.match(path.name)
        if found and (keep_md5 is None or found.group(1) != str(keep_md5)[:12]):
            try:
                path.unlink()
            except OSError:
                logger.info("landmarks: %s is in use, left for the sweep", path)


def is_read(meta: dict[str, Any]) -> bool:
    """Whether a pack's book is on the disk already."""
    return _book_path(meta).is_file()


def opened(meta: dict[str, Any]) -> Kept | None:
    """A pack's book as the disk holds it, or None when it is not read yet: the pack itself is never read here."""
    return _open(_book_path(meta))



# -- settling the nodes ways name ---------------------------------------------------------------


def _node_groups(blocks: osmpbf.Blocks, only: Sequence[bytes] = ()) -> Iterator[tuple[int, bytes, osmpbf._Block | None, int, int]]:
    """Each group of nodes: the file's bytes read for it, its block and where it lies in it. A block holding
    none of the words `only` names is passed over (its block None, so the reading's progress is still said)."""
    for weight, buf in blocks.read(osmpbf.NODES):
        if only and not any(word in buf for word in only):
            yield weight, buf, None, 0, 0
            continue
        block = osmpbf._block(buf)
        for n, (start, end) in enumerate(block.groups):
            yield (weight if n == 0 else 0), buf, block, start, end


def _settle(blocks: osmpbf.Blocks, wanted: np.ndarray, told: Progress, cancelled: Cancelled) -> tuple[np.ndarray, np.ndarray]:
    """Where the nodes `wanted` (ids, sorted, each once) stand, (lat, lon) in 1e-7 degrees, and which the
    file holds: one pass over its nodes, only the blocks holding a wanted one decoded in full."""
    where = np.zeros((len(wanted), 2), dtype=np.int32)
    held = np.zeros(len(wanted), dtype=bool)
    total, done = max(1, blocks.bytes_of(osmpbf.NODES)), 0

    def lay(ids: np.ndarray, lat: np.ndarray, lon: np.ndarray, low: int, high: int) -> None:
        at = np.searchsorted(ids, wanted[low:high])
        at[at == len(ids)] = 0
        hit = ids[at] == wanted[low:high]
        rows = low + np.flatnonzero(hit)
        where[rows, 0] = np.rint(lat[at[hit]] * 1e7)
        where[rows, 1] = np.rint(lon[at[hit]] * 1e7)
        held[rows] = True

    for weight, buf, block, start, end in _node_groups(blocks):
        if cancelled():
            raise InterruptedError("cancelled")
        assert block is not None
        for number, value, stop in osmpbf._fields(buf, start, end):
            if stop < 0:
                continue
            if number == 2:
                parts = osmpbf.dense_parts(buf, value, stop)
                if 1 not in parts:
                    continue
                ids = osmpbf.dense_ids(buf, parts)
                if not len(ids):
                    continue
                low, high = np.searchsorted(wanted, [ids[0], ids[-1] + 1])
                if low < high:
                    lat, lon = osmpbf.dense_places(buf, parts, block, len(ids))
                    lay(ids, lat, lon, int(low), int(high))
            elif number == 1:
                ident, lat1, lon1, _keys, _values = osmpbf.plain_node(buf, value, stop, block)
                low = int(np.searchsorted(wanted, ident))
                if low < len(wanted) and wanted[low] == ident:
                    lay(np.array([ident]), np.array([lat1]), np.array([lon1]), low, low + 1)
        done += weight
        told(done / total)
    return where, held


def _laid(refs: np.ndarray, start: np.ndarray, wanted: np.ndarray, where: np.ndarray,
          held: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Several ways' points, (lat, lon) in 1e-7 degrees, and where each way's start: the nodes the file lacks
    left out."""
    if not len(refs):
        return np.zeros((0, 2), dtype=np.int32), start
    at = np.searchsorted(wanted, refs)
    has = held[at]
    counts = np.add.reduceat(np.concatenate([has, [False]]).astype(np.int64), np.minimum(start[:-1], len(refs)))
    counts[np.diff(start) == 0] = 0
    return where[at[has]], np.concatenate([[0], np.cumsum(counts)])


# -- reading a pack ---------------------------------------------------------------------------


@dataclass
class _Held:
    """What the ways pass holds until it is settled: the roads and the water with the nodes they name, and a
    node of each building."""

    road: list[tuple[int, int, int]]  # id, class, surface
    road_refs: list[np.ndarray]
    water: list[int]
    water_refs: list[np.ndarray]
    houses: list[int]
    refs: int = 0


def _water_members(blocks: osmpbf.Blocks, cancelled: Cancelled) -> set[int]:
    """The ways drawing a lake's or a wide river's outline through a relation: they carry no tag of their own."""
    out: set[int] = set()
    for _weight, buf in blocks.read(osmpbf.RELATIONS):
        if cancelled():
            raise InterruptedError("cancelled")
        if b"water" not in buf and b"reservoir" not in buf and b"basin" not in buf:
            continue
        block = osmpbf._block(buf)
        strings = block.strings
        for start, end in block.groups:
            for number, value, stop in osmpbf._fields(buf, start, end):
                if number != 4 or stop < 0:
                    continue
                _ident, keys, values, _roles, members, types = osmpbf._relation_parts(buf, value, stop)
                said = dict(osmpbf._tags(strings, keys, values))
                if _water_of(said) is not None and len(members) == len(types):
                    out.update(int(m) for m, kind in zip(members, types) if kind == 1)
    return out


def _water_of(said: dict[str, str]) -> int | None:
    """What a thing's tags say of it as water, as the flags kept; None for none."""
    way, natural = said.get("waterway"), said.get("natural")
    body = natural == "water" or said.get("landuse") in _WATER_USES or way == "riverbank"
    if not body and way not in _WATERWAYS:
        return None
    if said.get("tunnel", "no") != "no" or said.get("water") in ("wastewater", "pool"):
        return None
    flags = OUTLINE if body else 0
    if said.get("intermittent") in _RUNS_DRY or said.get("seasonal", "no") not in ("no", "") or way == "wadi":
        flags |= INTERMITTENT
    return flags


def _road_of(said: dict[str, str]) -> tuple[int, int] | None:
    """A way's road class and surface, by number; None when it is no road a vehicle drives in the open."""
    kind = _CLASS.get(said.get("highway", ""))
    if kind is None or said.get("area") == "yes" or said.get("tunnel", "no") != "no" \
            or said.get("service") in _SERVICE_OUT:
        return None
    surface = _SURFACE.get(f"surface={said.get('surface', '').split(';')[0]}", 0)
    return kind, surface or _SURFACE.get(f"tracktype={said.get('tracktype')}", 0)


def _first_ref(buf: bytes, at: int) -> int:
    value, _ = osmpbf._varint(buf, at)
    return (value >> 1) ^ -(value & 1)


def _scan(buf: bytes, members: set[int], held: _Held) -> None:
    """One block of ways: its roads, its water and its buildings taken into what is held."""
    block = osmpbf._block(buf)
    strings = block.strings
    wanted = {i for i, word in enumerate(strings) if word in _KEYS}
    building = {i for i in wanted if strings[i] == "building"}
    if not wanted and not members:
        return
    for start, end in block.groups:
        roads: list[tuple[int, int]] = []
        water: list[tuple[int, int]] = []
        for number, value, stop in osmpbf._fields(buf, start, end):
            if number != 3 or stop < 0:
                continue
            ident, ks, ke, vs, ve, rs, re_ = osmpbf._way_parts(buf, value, stop)
            if re_ <= rs:
                continue
            if ke <= ks:
                if ident in members:
                    held.water.append(OUTLINE)
                    water.append((rs, re_))
                continue
            keys = osmpbf._small(buf, ks, ke)
            mine = wanted.intersection(keys)
            if not mine:
                if ident in members:
                    held.water.append(OUTLINE)
                    water.append((rs, re_))
                continue
            if mine <= building:
                held.houses.append(_first_ref(buf, rs))
                continue
            said = dict(osmpbf._tags(strings, keys, osmpbf._small(buf, vs, ve)))
            road = _road_of(said)
            if road is not None:
                held.road.append((ident, *road))
                roads.append((rs, re_))
                continue
            flags = _water_of(said)
            if flags is None and ident in members:
                flags = OUTLINE
            if flags is not None:
                held.water.append(flags)
                water.append((rs, re_))
            elif said.get("building", "no") != "no":
                held.houses.append(_first_ref(buf, rs))
        for spans, into in ((roads, held.road_refs), (water, held.water_refs)):
            if spans:
                nodes, starts, counts = osmpbf.references(buf, spans)
                into.extend(np.split(nodes, starts[1:]))
                held.refs += int(counts.sum())


def _joined(refs: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    start = np.concatenate([[0], np.cumsum([len(one) for one in refs])]).astype(np.int64)
    return (np.concatenate(refs) if refs else np.zeros(0, dtype=np.int64)), start


def _part(held: _Held, blocks: osmpbf.Blocks, told: Progress, cancelled: Cancelled) -> dict[str, np.ndarray]:
    """What is held, its nodes found, as the arrays a book keeps."""
    road_refs, road_start = _joined(held.road_refs)
    water_refs, water_start = _joined(held.water_refs)
    houses = np.array(held.houses, dtype=np.int64)
    held.road_refs, held.water_refs, held.houses = [], [], []
    wanted = np.unique(np.concatenate([road_refs, water_refs, houses]))
    where, found = _settle(blocks, wanted, told, cancelled)
    roads = np.array(held.road, dtype=np.int64).reshape(-1, 3)
    points, start = _laid(road_refs, road_start, wanted, where, found)
    empty = np.diff(start) == 0
    ends = np.zeros((len(roads), 2), dtype=np.int64)
    if len(roads):
        ends = np.stack([road_refs[road_start[:-1]], road_refs[road_start[1:] - 1]], axis=1)
    boxes = np.zeros((len(roads), 4), dtype=np.int32)
    if len(points):
        # a road with none of its nodes here keeps an empty span; reduceat reads the next one's point for it
        at = np.minimum(start[:-1], len(points) - 1)
        boxes = np.concatenate([np.minimum.reduceat(points, at), np.maximum.reduceat(points, at)], axis=1)
        boxes[empty] = 0
    lake, lake_start = _laid(water_refs, water_start, wanted, where, found)
    at_house = np.searchsorted(wanted, houses)
    return {
        "way": roads[:, 0], "kind": roads[:, 1].astype(np.uint8), "surface": roads[:, 2].astype(np.uint8),
        "ends": ends, "start": start, "points": points, "box": boxes,
        "water": np.array(held.water, dtype=np.uint8), "water_start": lake_start, "water_points": lake,
        "houses": where[at_house[found[at_house]]] if len(houses) else np.zeros((0, 2), dtype=np.int32),
    }


def _never() -> bool:
    return False


def book(meta: dict[str, Any], told: Progress = lambda share: None, cancelled: Cancelled = _never) -> Kept:
    """A pack's roads, water and houses: the book on the disk, or the pack read for it (minutes for the
    largest). `InterruptedError` once `cancelled`, `Unreadable` for a pack this reader does not take."""
    path = _book_path(meta)
    kept = _open(path)
    if kept is not None:
        return kept
    try:
        blocks = osmpbf.Blocks(Path(meta["path"]))
        ways = max(1, blocks.bytes_of(osmpbf.WAYS))
        nodes = max(1, blocks.bytes_of(osmpbf.NODES))

        def write(add: Callable[[dict[str, np.ndarray]], None]) -> dict[str, Any]:
            members = _water_members(blocks, cancelled)
            held = _Held([], [], [], [], [])
            # ways are slower to read than the nodes' bytes: each takes about four times a node's
            done, passes = 0.0, 0
            for weight, buf in blocks.read(osmpbf.WAYS):
                if cancelled():
                    raise InterruptedError("cancelled")
                _scan(buf, members, held)
                done += weight
                share = done / ways
                # the passes over the nodes this pack will take, as far as it is read by now
                expected = max(passes + 1, round((passes * REFS_BATCH + held.refs + len(held.houses)) / share / REFS_BATCH))
                whole = 4 * ways + expected * nodes
                if held.refs + len(held.houses) >= REFS_BATCH:
                    before = 4 * done + passes * nodes
                    add(_part(held, blocks, lambda s: told((before + s * nodes) / whole), cancelled))  # noqa: B023
                    held = _Held([], [], [], [], [])
                    passes += 1
                told(min(0.99, (4 * done + passes * nodes) / whole))
            before = 4 * ways + passes * nodes
            add(_part(held, blocks, lambda s: told((before + s * nodes) / (before + nodes)), cancelled))
            return {"id": meta.get("id")}

        _write(path, write)
        forget(str(meta.get("id")), keep_md5=str(meta.get("md5")))  # what an older copy of the pack left
    except osmpbf.PbfError as exc:
        raise Unreadable(f"The {meta.get('name') or meta.get('id')} pack could not be read: download it again.") from exc
    except (IndexError, OverflowError, ValueError, TypeError, struct.error) as exc:
        logger.warning("landmarks: reading %s for its roads: %r", meta.get("id"), exc)
        raise Unreadable(f"The {meta.get('name') or meta.get('id')} pack could not be read: download it again.") from exc
    except MemoryError as exc:
        raise Unreadable(f"There was not enough memory to read the {meta.get('name') or meta.get('id')} pack.") from exc
    kept = _open(path)
    if kept is None:
        raise Unreadable("What the pack holds could not be kept on the disk.")
    return kept


# -- what a book holds in a box --------------------------------------------------------------


@dataclass
class Roads:
    """Several roads: their points, (lat, lon) in 1e-7 degrees, from `start[i]` to `start[i + 1]`, each with its
    class, its surface and the nodes at its two ends."""

    way: np.ndarray
    kind: np.ndarray
    surface: np.ndarray
    ends: np.ndarray
    start: np.ndarray
    points: np.ndarray

    def __len__(self) -> int:
        return len(self.way)


def _scaled(box: Box) -> np.ndarray:
    return np.rint(np.array(box) * 1e7).astype(np.int64)


def gather(start: np.ndarray, rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The points of some of several things, one after the other: their indexes, and where each thing starts."""
    counts = start[rows + 1] - start[rows]
    out = np.concatenate([[0], np.cumsum(counts)]).astype(np.int64)
    index = np.repeat(start[rows] - out[:-1], counts) + np.arange(out[-1])
    return index, out


def _meeting(boxes: np.ndarray, box: Box) -> np.ndarray:
    """Which boxes (south, west, north, east in 1e-7 degrees) meet one."""
    south, west, north, east = _scaled(box)
    return np.asarray((boxes[:, 0] <= north) & (boxes[:, 2] >= south) & (boxes[:, 1] <= east) & (boxes[:, 3] >= west))


def roads_in(books: Sequence[Kept], box: Box) -> Roads:
    """The roads of several books meeting a box, whole, each once (two packs hold the same road at their border)."""
    taken: list[Roads] = []
    for kept in books:
        for part in kept.parts:
            rows = np.flatnonzero(_meeting(part["box"], box) & (np.diff(part["start"]) >= 2))
            index, start = gather(np.asarray(part["start"]), rows)
            taken.append(Roads(np.asarray(part["way"][rows]), np.asarray(part["kind"][rows]),
                               np.asarray(part["surface"][rows]), np.asarray(part["ends"][rows]), start,
                               np.asarray(part["points"][index])))
    if not taken:
        return Roads(np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.uint8), np.zeros(0, dtype=np.uint8),
                     np.zeros((0, 2), dtype=np.int64), np.zeros(1, dtype=np.int64), np.zeros((0, 2), dtype=np.int32))
    offsets = np.cumsum([0] + [len(one.points) for one in taken])
    whole = Roads(
        np.concatenate([one.way for one in taken]), np.concatenate([one.kind for one in taken]),
        np.concatenate([one.surface for one in taken]), np.concatenate([one.ends for one in taken]),
        np.concatenate([np.zeros(1, dtype=np.int64)] + [one.start[1:] + at for one, at in zip(taken, offsets)]),
        np.concatenate([one.points for one in taken]),
    )
    _ways, first = np.unique(whole.way, return_index=True)
    if len(first) == len(whole):
        return whole
    rows = np.sort(first)
    index, start = gather(whole.start, rows)
    return Roads(whole.way[rows], whole.kind[rows], whole.surface[rows], whole.ends[rows], start, whole.points[index])


def lines_in(points: np.ndarray, start: np.ndarray, box: Box) -> list[int]:
    """Which lines (points in 1e-7 degrees, as a book keeps them) have a point in a box or span it."""
    counts = np.diff(start)
    rows = np.flatnonzero(counts > 0)
    if not len(rows):
        return []
    at = start[:-1][rows]
    # the points past a line's own (none here: the lines follow one another) are never read by reduceat
    low = np.minimum.reduceat(points, at)
    high = np.maximum.reduceat(points, at)
    meets = _meeting(np.concatenate([low, high], axis=1), box)
    return [int(i) for i in rows[meets]]


def points_in(points: np.ndarray, box: Box) -> np.ndarray:
    """Which points (lat, lon in 1e-7 degrees) fall in a box."""
    south, west, north, east = _scaled(box)
    return np.asarray((points[:, 0] >= south) & (points[:, 0] <= north) & (points[:, 1] >= west) & (points[:, 1] <= east))


# -- things by their tag ----------------------------------------------------------------------


def _words(tags: Sequence[str]) -> list[tuple[str, str, str]]:
    """Each OpenStreetMap tag a thing may hold, as (the tag asked, its key, its value or `*`)."""
    from . import tags as catalogue

    out = []
    for tag in tags:
        known = catalogue.get(tag)
        for one in known.osm if known is not None else (tag,):
            key, _, value = one.partition("=")
            if re.match(catalogue.TAG_PATTERN, one):
                out.append((tag, key, value))
    return out


def _holding(words: Sequence[tuple[str, str, str]], strings: list[str]) -> list[tuple[str, int, int | None]]:
    """The tags a block's words may say: (the tag asked, its key's index, its value's or None for any)."""
    at = {word: i for i, word in enumerate(strings)}
    return [(tag, at[key], None if value == "*" else at[value]) for tag, key, value in words
            if key in at and (value == "*" or value in at)]


def things(meta: dict[str, Any], tags: Sequence[str], told: Progress = lambda share: None,
           cancelled: Cancelled = _never) -> dict[str, Kept]:
    """What a pack holds under each tag, kept per tag: `points` (lat, lon in 1e-7 degrees) from `start[i]` to
    `start[i + 1]`, `outline` whether a thing is an area. The tags not kept yet are read in one pass, under one
    budget for them all: past `THINGS_MAX` things or `THING_POINTS_MAX` points the rest are left out, and
    `about.cut` says so. A key with any value (`building=*`) is refused (ValueError): it names too much to read."""
    broad = [tag for tag in tags if tag.endswith("=*")]
    if broad:
        raise ValueError(f"name a value, not a key alone: {', '.join(broad)}")
    out = {tag: kept for tag in tags if (kept := _open(_things_path(meta, tag))) is not None}
    missing = [tag for tag in tags if tag not in out]
    if not missing:
        return out
    words = _words(missing)
    seek = [key.encode() for _tag, key, _value in words]
    spots: dict[str, list[np.ndarray]] = {tag: [] for tag in missing}
    refs: dict[str, list[np.ndarray]] = {tag: [] for tag in missing}
    closed: dict[str, list[bool]] = {tag: [] for tag in missing}
    cut: set[str] = set()
    budget = Budget()
    try:
        blocks = osmpbf.Blocks(Path(meta["path"]))
        total = max(1, blocks.bytes_of(osmpbf.WAYS) + 2 * blocks.bytes_of(osmpbf.NODES))
        done = 0
        for weight, buf in blocks.read(osmpbf.WAYS):
            if cancelled():
                raise InterruptedError("cancelled")
            done += weight
            told(done / total)
            if any(word in buf for word in seek):
                _tagged_ways(buf, words, refs, closed, budget, cut)
        for weight, buf, block, start, end in _node_groups(blocks, seek):
            if cancelled():
                raise InterruptedError("cancelled")
            done += weight
            told(done / total)
            if block is not None:
                _tagged_nodes(buf, block, start, end, words, spots, budget, cut)
        every = [one for tag in missing for one in refs[tag]]
        wanted = np.unique(np.concatenate(every)) if every else np.zeros(0, dtype=np.int64)
        where, found = _settle(blocks, wanted, lambda s: told((done + s * (total - done)) / total), cancelled) \
            if len(wanted) else (np.zeros((0, 2), dtype=np.int32), np.zeros(0, dtype=bool))
    except (osmpbf.PbfError, IndexError, OverflowError, ValueError, TypeError, struct.error) as exc:
        raise Unreadable(f"The {meta.get('name') or meta.get('id')} pack could not be read: download it again.") from exc
    for tag in missing:
        joined, start_of = _joined(refs[tag])
        lines, line_start = _laid(joined, start_of, wanted, where, found)
        nodes = np.concatenate(spots[tag]) if spots[tag] else np.zeros((0, 2), dtype=np.int32)
        part = {
            "points": np.concatenate([nodes, lines]),
            "start": np.concatenate([np.arange(len(nodes)), line_start + len(nodes)]).astype(np.int64),
            "outline": np.concatenate([np.zeros(len(nodes), dtype=np.uint8), np.array(closed[tag], dtype=np.uint8)]),
        }

        def write(add: Callable[[dict[str, np.ndarray]], None], part: dict[str, np.ndarray] = part,
                  tag: str = tag) -> dict[str, Any]:
            add(part)
            return {"id": meta.get("id"), "tag": tag, "cut": tag in cut}

        _write(_things_path(meta, tag), write)
        kept = _open(_things_path(meta, tag))
        if kept is None:
            raise Unreadable("What the pack holds could not be kept on the disk.")
        out[tag] = kept
    return out


@dataclass
class Budget:
    """What one reading of things has kept, every tag together."""

    things: int = 0
    points: int = 0

    def room(self, things: int, points: int) -> bool:
        return self.things + things <= THINGS_MAX and self.points + points <= THING_POINTS_MAX

    def take(self, things: int, points: int) -> None:
        self.things += things
        self.points += points


def _tagged_ways(buf: bytes, words: Sequence[tuple[str, str, str]], refs: dict[str, list[np.ndarray]],
                 closed: dict[str, list[bool]], budget: Budget, cut: set[str]) -> None:
    block = osmpbf._block(buf)
    asked = _holding(words, block.strings)
    if not asked:
        return
    keys_asked = {key for _tag, key, _value in asked}
    for start, end in block.groups:
        for number, value, stop in osmpbf._fields(buf, start, end):
            if number != 3 or stop < 0:
                continue
            _ident, ks, ke, vs, ve, rs, re_ = osmpbf._way_parts(buf, value, stop)
            if ke <= ks or re_ <= rs:
                continue
            keys = osmpbf._small(buf, ks, ke)
            if keys_asked.isdisjoint(keys):
                continue
            said = dict(zip(keys, osmpbf._small(buf, vs, ve)))
            mine = {tag for tag, key, want in asked if key in said and want in (None, said[key])}
            if not mine:
                continue
            # checked before the references are decoded: a way holds at most as many as its bytes
            if not budget.room(len(mine), (re_ - rs) * len(mine)):
                cut.update(mine)
                continue
            nodes, _starts, _counts = osmpbf.references(buf, [(rs, re_)])
            ring = len(nodes) >= 4 and nodes[0] == nodes[-1]
            outline = ring and packs._is_area(osmpbf._tags(block.strings, list(said), list(said.values())), True)
            for tag in mine:
                refs[tag].append(nodes)
                closed[tag].append(outline)
            budget.take(len(mine), len(nodes) * len(mine))


def _tagged_nodes(buf: bytes, block: osmpbf._Block, start: int, end: int, words: Sequence[tuple[str, str, str]],
                  spots: dict[str, list[np.ndarray]], budget: Budget, cut: set[str]) -> None:
    asked = _holding(words, block.strings)
    if not asked:
        return

    def take(tag: str, lat: np.ndarray, lon: np.ndarray) -> None:
        if not budget.room(len(lat), len(lat)):
            cut.add(tag)
        elif len(lat):
            spots[tag].append(np.rint(np.stack([lat, lon], axis=1) * 1e7).astype(np.int32))
            budget.take(len(lat), len(lat))

    for number, value, stop in osmpbf._fields(buf, start, end):
        if stop < 0:
            continue
        if number == 2:
            parts = osmpbf.dense_parts(buf, value, stop)
            if 1 not in parts or 10 not in parts:
                continue
            count = len(osmpbf.dense_ids(buf, parts))
            pairs, begins, _stops = osmpbf.dense_tags(buf, parts, count)
            node = np.repeat(np.arange(count), np.diff(np.concatenate([begins, [len(pairs)]])))
            key = (np.arange(len(pairs)) - begins[node]) % 2 == 0
            place: tuple[np.ndarray, np.ndarray] | None = None
            for tag in {tag for tag, _key, _value in asked}:
                rows: list[np.ndarray] = []
                for one, want_key, want_value in asked:
                    if one != tag:
                        continue
                    at = np.flatnonzero(key & (pairs == want_key))
                    if want_value is not None:
                        at = at[pairs[np.minimum(at + 1, len(pairs) - 1)] == want_value]
                    rows.append(node[at])
                hit = np.unique(np.concatenate(rows))
                if len(hit):
                    if place is None:
                        place = osmpbf.dense_places(buf, parts, block, count)
                    take(tag, place[0][hit], place[1][hit])
        elif number == 1:
            _ident, lat1, lon1, keys, values = osmpbf.plain_node(buf, value, stop, block)
            said = dict(zip(keys, values))
            for tag in {tag for tag, k, want in asked if k in said and want in (None, said[k])}:
                take(tag, np.array([lat1]), np.array([lon1]))
