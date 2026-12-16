"""OpenStreetMap's `.osm.pbf`, read without a library, for the part of a country extract round an area.

The format is protobuf in blocks (the OSM PBF specification): a 4-byte length, a `BlobHeader`, then a
`Blob` holding a zlib-compressed `PrimitiveBlock` of at most 8,000 entities. Geofabrik's extracts list the
nodes first, sorted by id, then the ways, then the relations. The repo already reads protobuf by hand for
vector tiles (`engine/mvt.py`); this reads the three message kinds an extract holds, the packed integers a
block at a time with numpy, so a country of tens of millions of nodes goes by in a minute or so with no
compiled dependency.

**Bounded.** Only what falls in a box is kept: the nodes inside the box widened by `margin` (so a way that
leaves the box keeps its shape a little way out), the tagged nodes inside the box, and the ways with a node
inside it. A country is never held: each block is read, sifted and let go. A node of the widened box is
kept in 17 bytes (its id, its place in 1e-7 degrees, whether it is inside the box) while the ways are read,
some 66 bytes a node at the peak with the ways and tags; past `nodes_most` of them the reading stops with
`TooDense` rather than take the memory.

**Relations.** Every relation with a member in the box is kept whole (its members' types, ids and roles,
those past the box included), and so is every relation holding one of those, however deep (a route master
over its routes). A multipolygon's outer rings are also joined end to end from member ways with a node in
the box and read as areas carrying its tags (a military zone, a forest drawn as a relation); a ring the box
cuts is left out. Untagged ways with a node in the box are kept too (`members`): relations and an Overpass
query's recursion (`osmarea.py`) need them.

**A whole file, a block at a time.** `Blocks` lists where each block lies and reads one at will, for a
reading that wants the ways before the nodes they name (`roadbook.py`): the file lists the nodes first, so
the ways are found without opening them.

**Refused.** A block, a header or a decompressed body past the format's own limits, a compression the
format allows but Geofabrik never uses (lzma, zstd), a file that ends in the middle of a block, and any
block that does not decode are refused as `PbfError`, never another error.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import numpy as np

#: The format's own limits: a header of 64 KiB, a block of 32 MiB, compressed or not.
HEADER_MAX = 64 * 1024
BLOB_MAX = 32 * 1024 * 1024

Box = tuple[float, float, float, float]  # south, west, north, east
#: A tag list as kept: (key, value) pairs.
Tags = list[tuple[str, str]]


class PbfError(ValueError):
    """A file that is not an OSM PBF this reader takes."""


class TooDense(Exception):
    """A box holding more nodes than a reading keeps (`read`'s `nodes_most`)."""


#: A block's granularity and offsets, nanodegrees, past which it is not a real one.
GRANULARITY_MAX = 10**7
OFFSET_MAX = 10**13
#: The member ways a multipolygon is joined from, at most: a larger one is left out.
MEMBERS_MAX = 2000
#: The relations a box keeps at most, past which `truncated` is said.
RELATIONS_MAX = 100_000


def _varint(buf: bytes, i: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        if i >= len(buf):
            raise PbfError("a number cut short")
        byte = buf[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, i
        shift += 7
        if shift > 63:
            raise PbfError("a number too long")


def _fields(buf: bytes, start: int = 0, end: int | None = None) -> Iterator[tuple[int, int, int]]:
    """(field number, value, end) of a message's fields: for a length-delimited field, `value` is where its
    bytes start and `end` where they stop; for a number, `value` is the number and `end` is -1."""
    i = start
    stop = len(buf) if end is None else end
    while i < stop:
        key, i = _varint(buf, i)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _varint(buf, i)
            yield number, value, -1
        elif wire == 2:
            size, i = _varint(buf, i)
            if i + size > stop:
                raise PbfError("a field runs past its message")
            yield number, i, i + size
            i += size
        elif wire == 1:
            i += 8
        elif wire == 5:
            i += 4
        else:
            raise PbfError(f"wire type {wire} is not one OSM PBF uses")
        if i > stop:
            raise PbfError("a field runs past its message")


def varints(buf: bytes | memoryview) -> np.ndarray:
    """Packed unsigned varints, all at once (uint64)."""
    b = np.frombuffer(buf, dtype=np.uint8)
    if not b.size:
        return np.zeros(0, dtype=np.uint64)
    ends = np.flatnonzero(b < 0x80)
    if not len(ends) or ends[-1] != len(b) - 1:
        raise PbfError("packed numbers cut short")
    starts = np.empty_like(ends)
    starts[0] = 0
    starts[1:] = ends[:-1] + 1
    lengths = ends - starts + 1
    if int(lengths.max()) > 10:
        raise PbfError("a number too long")
    low = (b & 0x7F).astype(np.uint64)
    out = np.zeros(len(ends), dtype=np.uint64)
    for k in range(int(lengths.max())):
        has = lengths > k
        out[has] |= low[starts[has] + k] << np.uint64(7 * k)
    return out


def zigzag(values: np.ndarray) -> np.ndarray:
    """Packed sint64s as signed numbers."""
    return (values >> np.uint64(1)).astype(np.int64) ^ -(values & np.uint64(1)).astype(np.int64)


def _small(buf: bytes, start: int, end: int) -> list[int]:
    """A few packed varints, without numpy's overhead."""
    out = []
    i = start
    while i < end:
        value, i = _varint(buf, i)
        out.append(value)
    return out


def blobs(path: Path, progress: Callable[[int], None] | None = None) -> Iterator[tuple[str, bytes]]:
    """Each block of a file, decompressed: ("OSMHeader" or "OSMData", its bytes). `progress` is told the
    bytes of the file read so far."""
    with path.open("rb") as handle:
        done = 0
        while True:
            said = _blob_header(handle)
            if said is None:
                return
            kind, size, datasize = said
            body = handle.read(datasize)
            if len(body) < datasize:
                raise PbfError("the file ends inside a block")
            done += 4 + size + datasize
            if progress is not None:
                progress(done)
            yield kind, _unpack(body)


def _blob_header(handle: BinaryIO) -> tuple[str, int, int] | None:
    """The next block's kind, its header's size and its body's, the file left at the body; None at its end."""
    head = handle.read(4)
    if not head:
        return None
    if len(head) < 4:
        raise PbfError("the file ends inside a block")
    (size,) = struct.unpack(">I", head)
    if not 0 < size <= HEADER_MAX:
        raise PbfError("a block header past the format's size")
    header = handle.read(size)
    kind = ""
    datasize = -1
    for number, value, end in _fields(header):
        if number == 1 and end >= 0:
            kind = header[value:end].decode("utf-8", "replace")
        elif number == 3 and end < 0:
            datasize = value
    if not 0 < datasize <= BLOB_MAX:
        raise PbfError("a block past the format's size")
    return kind, size, datasize


#: What a block holds, in the order the file lists them.
NODES, WAYS, RELATIONS = 0, 1, 2


class Blocks:
    """A file's data blocks by where they lie, each read at will. `first` says where the ways and the
    relations start: the file is sorted by type (Geofabrik's are, and say so), so both are found by halving,
    a dozen blocks opened. One that does not say it is sorted has every block opened once to check."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.places: list[tuple[int, int]] = []
        size = path.stat().st_size
        header: tuple[int, int] | None = None
        with path.open("rb") as handle:
            while (said := _blob_header(handle)) is not None:
                kind, _size, datasize = said
                at = handle.tell()
                if at + datasize > size:
                    raise PbfError("the file ends inside a block")
                if kind == "OSMHeader":
                    header = (at, datasize)
                elif kind == "OSMData":
                    self.places.append((at, datasize))
                handle.seek(datasize, 1)
        if header is None:
            raise PbfError("a file with no header block")
        with path.open("rb") as handle:
            buf = _body(handle, header)
            _check_header(buf)
            features = {buf[value:end] for number, value, end in _fields(buf) if number == 5 and end >= 0}
            self._held: dict[int, int] = {}
            if b"Sort.Type_then_ID" not in features:
                held = [self._kind(handle, i) for i in range(len(self.places))]
                if held != sorted(held):
                    raise PbfError("a file whose nodes, ways and relations are not in order")
            self.first = {kind: self._halve(handle, kind) for kind in (WAYS, RELATIONS)}

    def _kind(self, handle: BinaryIO, i: int) -> int:
        """What a block holds first: its nodes, ways or relations."""
        if i not in self._held:
            buf = _body(handle, self.places[i])
            self._held[i] = NODES
            for number, value, end in _fields(buf):
                if number == 2 and end >= 0:
                    inside = next((n for n, _value, _end in _fields(buf, value, end)), 1)
                    self._held[i] = {3: WAYS, 4: RELATIONS}.get(inside, NODES)
                    break
        return self._held[i]

    def _halve(self, handle: BinaryIO, kind: int) -> int:
        low, high = 0, len(self.places)
        while low < high:
            middle = (low + high) // 2
            if self._kind(handle, middle) >= kind:
                high = middle
            else:
                low = middle + 1
        return low

    def span(self, kind: int) -> range:
        """The blocks holding nodes, ways or relations."""
        ways, relations = self.first[WAYS], self.first[RELATIONS]
        return {NODES: range(0, ways), WAYS: range(ways, relations),
                RELATIONS: range(relations, len(self.places))}[kind]

    def bytes_of(self, kind: int) -> int:
        """What those blocks weigh in the file: how long reading them takes, beside the others."""
        return sum(self.places[i][1] for i in self.span(kind))

    def read(self, kind: int) -> Iterator[tuple[int, bytes]]:
        """Each block holding a kind, decompressed, with its weight in the file."""
        with self.path.open("rb") as handle:
            for i in self.span(kind):
                yield self.places[i][1], _body(handle, self.places[i])


def _body(handle: BinaryIO, place: tuple[int, int]) -> bytes:
    at, size = place
    handle.seek(at)
    body = handle.read(size)
    if len(body) < size:
        raise PbfError("the file ends inside a block")
    return _unpack(body)


def _unpack(blob: bytes) -> bytes:
    raw_size = -1
    for number, value, end in _fields(blob):
        if number == 1 and end >= 0:
            return blob[value:end]
        if number == 2 and end < 0:
            raw_size = value
        elif number == 3 and end >= 0:
            if not 0 < raw_size <= BLOB_MAX:
                raise PbfError("a block past the format's size")
            unpacker = zlib.decompressobj()
            try:
                out = unpacker.decompress(blob[value:end], raw_size)
            except zlib.error as exc:
                raise PbfError("a block that does not decompress") from exc
            if len(out) != raw_size or unpacker.unconsumed_tail:
                raise PbfError("a block that does not decompress to its size")
            return out
        elif number in (4, 5, 6, 7) and end >= 0:
            raise PbfError("a block compressed in a way this reader does not take")
    if raw_size == 0:
        return b""
    raise PbfError("a block with no data")


@dataclass
class _Block:
    strings: list[str]
    granularity: int = 100
    lat_offset: int = 0
    lon_offset: int = 0
    groups: list[tuple[int, int]] = field(default_factory=list)


def _block(buf: bytes) -> _Block:
    block = _Block([])
    for number, value, end in _fields(buf):
        if number == 1 and end >= 0:
            block.strings = [buf[s:e].decode("utf-8", "replace") for n, s, e in _fields(buf, value, end) if n == 1 and e >= 0]
        elif number == 2 and end >= 0:
            block.groups.append((value, end))
        elif number == 17 and end < 0:
            block.granularity = value
        elif number == 19 and end < 0:
            block.lat_offset = value - (1 << 64) if value >= 1 << 63 else value
        elif number == 20 and end < 0:
            block.lon_offset = value - (1 << 64) if value >= 1 << 63 else value
    if not 0 < block.granularity <= GRANULARITY_MAX or max(abs(block.lat_offset), abs(block.lon_offset)) > OFFSET_MAX:
        raise PbfError("a block whose coordinates are not a map's")
    return block


@dataclass
class Found:
    """What a box holds of a file: tagged `nodes` (id, lat, lon, tags), `ways` (id, tags, node ids) and
    multipolygons' outer `rings` (relation id, tags, each ring's node ids), with every node of the widened
    box (`node_ids` sorted, `node_lat` and `node_lon` in 1e-7 degrees) to lay them with. `members` holds the
    untagged ways a multipolygon may be joined from, while the file is read."""

    nodes: list[tuple[int, float, float, Tags]] = field(default_factory=list)
    ways: list[tuple[int, Tags, np.ndarray]] = field(default_factory=list)
    rings: list[tuple[int, Tags, list[np.ndarray]]] = field(default_factory=list)
    members: dict[int, np.ndarray] = field(default_factory=dict)
    #: Relations kept whole: (id, tags, member types 0 node 1 way 2 relation, member ids, member roles).
    relations: list[Relation] = field(default_factory=list)
    #: Relations whose only link to the box may be another relation, settled once the file is read.
    pending: list[Relation] = field(default_factory=list)
    node_ids: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    node_lat: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int32))
    node_lon: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.int32))
    truncated: bool = False
    #: Node references the ways and members hold, counted against `refs_most`.
    refs: int = 0

    @property
    def things(self) -> int:
        return len(self.nodes) + len(self.ways) + len(self.rings)


#: A relation as kept: id, tags, member types, member ids, member roles.
Relation = tuple[int, Tags, np.ndarray, np.ndarray, list[str]]


def _tags(strings: list[str], keys: list[int], values: list[int]) -> Tags:
    count = len(strings)
    return [(strings[k], strings[v]) for k, v in zip(keys, values) if k < count and v < count]


def read(path: Path, box: Box, margin: float, *, keep: Callable[[Tags], Tags],
         most: int, nodes_most: int, refs_most: int, progress: Callable[[int], None] | None = None,
         cancelled: Callable[[], bool] | None = None) -> Found:
    """What a file holds in `box` (degrees), the nodes of the box widened by `margin` degrees kept to lay
    the ways. `keep` sifts a tag list (an empty one leaves the thing out); past `most` things or `refs_most`
    node references the rest are left out and `truncated` said. Raises `TooDense` past `nodes_most` nodes,
    `PbfError` on a file this reader does not take, whatever is wrong in it."""
    south, west, north, east = box
    wide = (south - margin, west - margin, north + margin, east + margin)
    nodes = _Nodes(wide, box, nodes_most)
    found = Found()
    inner: np.ndarray | None = None
    seen_header = False
    for kind, buf in blobs(path, progress):
        if cancelled is not None and cancelled():
            raise InterruptedError("cancelled")
        if kind == "OSMHeader":
            seen_header = True
            _check_header(buf)
            continue
        if kind != "OSMData":
            continue
        if not seen_header:
            raise PbfError("a file with no header block")
        try:
            inner = _read_block(buf, nodes, inner, keep, found, most, refs_most)
        except (PbfError, TooDense):
            raise
        except (IndexError, OverflowError, ValueError, TypeError, KeyError, struct.error, UnicodeError) as exc:
            raise PbfError("a block this reader cannot decode") from exc
    if inner is None:
        nodes.close(found)
    _settle(found)
    return found


def _settle(found: Found) -> None:
    """The relations holding a kept relation, however deep, kept too; the others let go."""
    kept = {relation[0] for relation in found.relations}
    pending = found.pending
    grew = True
    while grew and pending:
        grew = False
        left = []
        for relation in pending:
            _ident, _tags_of, types, refs, _roles = relation
            if any(int(ref) in kept for ref in refs[types == 2]):
                if len(found.relations) >= RELATIONS_MAX:
                    found.truncated = True
                    break
                found.relations.append(relation)
                kept.add(relation[0])
                grew = True
            else:
                left.append(relation)
        pending = left
    found.pending = []


def _read_block(buf: bytes, nodes: _Nodes, inner: np.ndarray | None, keep: Callable[[Tags], Tags], found: Found,
                most: int, refs_most: int) -> np.ndarray | None:
    """One data block: its nodes kept, or its ways and relations read against the nodes kept before them.
    Returns the box's own node ids once the nodes are over (the file lists them first)."""
    block = _block(buf)
    for start, end in block.groups:
        ways: list[tuple[int, int]] = []
        relations: list[tuple[int, int]] = []
        for number, value, stop in _fields(buf, start, end):
            if stop < 0:
                continue
            if number == 2:  # dense nodes
                nodes.dense(buf, value, stop, block, keep, found, most)
            elif number == 1:  # a plain node
                nodes.plain(buf, value, stop, block, keep, found, most)
            elif number == 3:  # a way, read with the group's others
                ways.append((value, stop))
            elif number == 4:  # a relation, read with the group's others
                relations.append((value, stop))
        if ways or relations:
            if inner is None:
                inner = nodes.close(found)
            if ways:
                _ways(buf, ways, block, inner, keep, found, most, refs_most)
            if relations:
                _relations(buf, relations, block, keep, found, most)
    return inner


def _check_header(buf: bytes) -> None:
    """Refuse a file needing a feature this reader lacks (anything past dense nodes)."""
    for number, value, end in _fields(buf):
        if number == 4 and end >= 0:
            feature = buf[value:end].decode("utf-8", "replace")
            if feature not in ("OsmSchema-V0.6", "DenseNodes", "HistoricalInformation"):
                raise PbfError(f"a file needing {feature}, which this reader does not take")


def plain_node(buf: bytes, start: int, end: int, block: _Block) -> tuple[int, float, float, list[int], list[int]]:
    """A node written on its own: its id, its (lat, lon) and the indexes of its tags' keys and values."""
    ident = lat_raw = lon_raw = 0
    keys: list[int] = []
    values: list[int] = []
    for number, value, stop in _fields(buf, start, end):
        if number == 1 and stop < 0:
            ident = (value >> 1) ^ -(value & 1)
        elif number == 8 and stop < 0:
            lat_raw = (value >> 1) ^ -(value & 1)
        elif number == 9 and stop < 0:
            lon_raw = (value >> 1) ^ -(value & 1)
        elif number == 2 and stop >= 0:
            keys = _small(buf, value, stop)
        elif number == 3 and stop >= 0:
            values = _small(buf, value, stop)
    lat = (block.lat_offset + block.granularity * lat_raw) * 1e-9
    lon = (block.lon_offset + block.granularity * lon_raw) * 1e-9
    return ident, lat, lon, keys, values


def dense_parts(buf: bytes, start: int, end: int) -> dict[int, tuple[int, int]]:
    """Where a dense group's columns lie: 1 the ids, 8 and 9 the places, 10 the tags."""
    return {number: (value, stop) for number, value, stop in _fields(buf, start, end) if stop >= 0}


def dense_ids(buf: bytes, parts: dict[int, tuple[int, int]]) -> np.ndarray:
    return np.cumsum(zigzag(varints(buf[slice(*parts[1])])))


def dense_places(buf: bytes, parts: dict[int, tuple[int, int]], block: _Block,
                 count: int) -> tuple[np.ndarray, np.ndarray]:
    """The (lat, lon) of a dense group's nodes, degrees."""
    lat = (block.lat_offset + block.granularity * np.cumsum(zigzag(varints(buf[slice(*parts.get(8, (0, 0)))])))) * 1e-9
    lon = (block.lon_offset + block.granularity * np.cumsum(zigzag(varints(buf[slice(*parts.get(9, (0, 0)))])))) * 1e-9
    if not (count == len(lat) == len(lon)):
        raise PbfError("dense nodes whose columns differ in length")
    return lat, lon


def dense_tags(buf: bytes, parts: dict[int, tuple[int, int]], count: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A dense group's tags as one run of key and value indexes, and where each node's start and stop in it."""
    pairs = varints(buf[slice(*parts[10])]).astype(np.int64)
    stops = np.flatnonzero(pairs == 0)  # each node's list ends with a 0
    if len(stops) != count:
        raise PbfError("dense nodes whose tags do not line up")
    return pairs, np.concatenate([[0], stops[:-1] + 1]), stops


class _Nodes:
    """The nodes of the widened box as the file goes by, a block at a time: ids, places in 1e-7 degrees and
    whether each is inside the box itself, capped at `most`."""

    def __init__(self, wide: Box, box: Box, most: int) -> None:
        self.wide, self.box, self.most = wide, box, most
        self.ids: list[np.ndarray] = []
        self.lats: list[np.ndarray] = []
        self.lons: list[np.ndarray] = []
        self.inside: list[np.ndarray] = []
        self.count = 0

    def _keep(self, ident: np.ndarray, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
        """Keep the nodes of the widened box; whether each one is inside the box itself."""
        wide = _in(lat, lon, self.wide)
        if not wide.any():
            return np.zeros(len(ident), dtype=bool)
        self.count += int(wide.sum())
        if self.count > self.most:
            raise TooDense(f"more than {self.most:,} nodes")
        self.ids.append(ident[wide])
        self.lats.append(np.rint(lat[wide] * 1e7).astype(np.int32))
        self.lons.append(np.rint(lon[wide] * 1e7).astype(np.int32))
        inside = _in(lat, lon, self.box)
        self.inside.append(inside[wide])
        return inside

    def dense(self, buf: bytes, start: int, end: int, block: _Block, keep: Callable[[Tags], Tags], found: Found,
              most: int) -> None:
        parts = dense_parts(buf, start, end)
        if 1 not in parts:
            return
        node = dense_ids(buf, parts)
        lat, lon = dense_places(buf, parts, block, len(node))
        box_in = self._keep(node, lat, lon)
        if not box_in.any() or 10 not in parts:
            return
        pairs, begins, stops = dense_tags(buf, parts, len(node))
        strings = block.strings
        for i in np.flatnonzero(box_in & (stops > begins)):
            if found.things >= most:
                found.truncated = True
                return
            flat = pairs[begins[i]:stops[i]]
            tags = keep(_tags(strings, flat[0::2].tolist(), flat[1::2].tolist()))
            if tags:
                found.nodes.append((int(node[i]), float(lat[i]), float(lon[i]), tags))

    def plain(self, buf: bytes, start: int, end: int, block: _Block, keep: Callable[[Tags], Tags], found: Found,
              most: int) -> None:
        ident, lat, lon, keys, values = plain_node(buf, start, end, block)
        inside = self._keep(np.array([ident], dtype=np.int64), np.array([lat]), np.array([lon]))
        if not inside[0] or not keys:
            return
        if found.things >= most:
            found.truncated = True
            return
        tags = keep(_tags(block.strings, keys, values))
        if tags:
            found.nodes.append((ident, lat, lon, tags))

    def close(self, found: Found) -> np.ndarray:
        """The nodes are over: kept on `found`, sorted by id (Geofabrik's already are); the box's own ids."""
        every = np.concatenate(self.ids) if self.ids else np.zeros(0, dtype=np.int64)
        lats = np.concatenate(self.lats) if self.lats else np.zeros(0, dtype=np.int32)
        lons = np.concatenate(self.lons) if self.lons else np.zeros(0, dtype=np.int32)
        inside = np.concatenate(self.inside) if self.inside else np.zeros(0, dtype=bool)
        self.ids, self.lats, self.lons, self.inside = [], [], [], []
        if len(every) > 1 and not bool((np.diff(every) > 0).all()):
            order = np.argsort(every, kind="stable")
            every, lats, lons, inside = every[order], lats[order], lons[order], inside[order]
        found.node_ids, found.node_lat, found.node_lon = every, lats, lons
        return every[inside]


def _in(lat: np.ndarray, lon: np.ndarray, box: Box) -> np.ndarray:
    return (lat >= box[0]) & (lat <= box[2]) & (lon >= box[1]) & (lon <= box[3])


def _way_parts(buf: bytes, start: int, end: int) -> tuple[int, int, int, int, int, int, int]:
    """A way's id and where its keys, values and node references lie: one pass, the common one-byte keys
    and lengths read inline (a way is read hundreds of thousands of times a country)."""
    ident = ks = ke = vs = ve = rs = re_ = 0
    i = start
    while i < end:
        key = buf[i]
        i += 1
        if key & 0x80:
            key, i = _varint(buf, i - 1)
        wire = key & 7
        if wire == 0:
            byte = buf[i]
            if byte < 0x80:
                value = byte
                i += 1
            else:
                value, i = _varint(buf, i)
            if key >> 3 == 1:
                ident = value
        elif wire == 2:
            byte = buf[i]
            if byte < 0x80:
                size = byte
                i += 1
            else:
                size, i = _varint(buf, i)
            number = key >> 3
            if number == 2:
                ks, ke = i, i + size
            elif number == 3:
                vs, ve = i, i + size
            elif number == 8:
                rs, re_ = i, i + size
            i += size
        elif wire == 1:
            i += 8
        elif wire == 5:
            i += 4
        else:
            raise PbfError(f"wire type {wire} is not one OSM PBF uses")
    if i != end:
        raise PbfError("a way runs past its message")
    return ident, ks, ke, vs, ve, rs, re_


def references(buf: bytes, spans: list[tuple[int, int]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The node ids several ways list, decoded at once: the ids one way after the other, where each way's
    start among them, and how many it has. `spans` holds where each way's packed references lie, none empty."""
    joined = b"".join(buf[start:end] for start, end in spans)
    deltas = zigzag(varints(joined))
    # each way's references run from one of its bytes ending a number to the next way's
    ends_at = np.cumsum([end - start for start, end in spans])
    last = np.flatnonzero(np.frombuffer(joined, dtype=np.uint8) < 0x80)
    counts = np.diff(np.concatenate([[0], np.searchsorted(last, ends_at - 1, side="right")]))
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    running = np.cumsum(deltas)
    before = np.where(starts > 0, running[np.maximum(starts - 1, 0)], 0)
    return running - np.repeat(before, counts), starts, counts


def _ways(buf: bytes, ways: list[tuple[int, int]], block: _Block, inner: np.ndarray,
          keep: Callable[[Tags], Tags], found: Found, most: int, refs_most: int) -> None:
    """A group's ways: their node references decoded at once, and those with a node inside the box kept, the
    untagged ones aside for the multipolygons that may join them."""
    if not len(inner):
        return
    parts = [_way_parts(buf, start, end) for start, end in ways]
    referring = [part for part in parts if part[6] > part[5]]
    if not referring:
        return
    nodes, starts, counts = references(buf, [(part[5], part[6]) for part in referring])
    at = np.minimum(np.searchsorted(inner, nodes), len(inner) - 1)
    hit = inner[at] == nodes
    some = np.zeros(len(referring), dtype=bool)
    filled = counts > 0
    some[filled] = np.logical_or.reduceat(hit, starts[filled])
    for w in np.flatnonzero(some):
        ident, ks, ke, vs, ve, _rs, _re = referring[w]
        refs = nodes[starts[w]:starts[w] + counts[w]]
        if found.refs + len(refs) > refs_most:
            found.truncated = True
            return
        if ke <= ks:
            found.members[ident] = refs.copy()
            found.refs += len(refs)
            continue
        if found.things >= most:
            found.truncated = True
            return
        tags = keep(_tags(block.strings, _small(buf, ks, ke), _small(buf, vs, ve)))
        if tags:
            found.ways.append((ident, tags, refs.copy()))
            found.refs += len(refs)


def _relation_parts(buf: bytes, start: int, end: int) -> tuple[int, list[int], list[int], list[int], np.ndarray,
                                                                 list[int]]:
    ident = 0
    keys: list[int] = []
    values: list[int] = []
    roles: list[int] = []
    types: list[int] = []
    members = np.zeros(0, dtype=np.int64)
    for number, value, stop in _fields(buf, start, end):
        if number == 1 and stop < 0:
            ident = value
        elif stop < 0:
            continue
        elif number == 2:
            keys = _small(buf, value, stop)
        elif number == 3:
            values = _small(buf, value, stop)
        elif number == 8:
            roles = _small(buf, value, stop)
        elif number == 9:
            members = np.cumsum(zigzag(varints(buf[value:stop])))
        elif number == 10:
            types = _small(buf, value, stop)
    return ident, keys, values, roles, members, types


def _relations(buf: bytes, relations: list[tuple[int, int]], block: _Block, keep: Callable[[Tags], Tags],
               found: Found, most: int) -> None:
    """A group's relations: kept whole when a member is in the box (or set aside when only a relation
    member may be), and a multipolygon's outer rings joined from the member ways kept, those that close."""
    strings = block.strings
    by_id: dict[int, np.ndarray] | None = None
    way_ids = np.zeros(0, dtype=np.int64)
    kept = {relation[0] for relation in found.relations}
    for start, end in relations:
        ident, keys, values, roles, members, types = _relation_parts(buf, start, end)
        if not (len(members) == len(roles) == len(types)):
            continue
        if by_id is None:
            by_id = {way: refs for way, _tags_of, refs in found.ways}
            by_id.update(found.members)
            way_ids = np.array(sorted(by_id), dtype=np.int64)
        kinds = np.asarray(types, dtype=np.uint8)
        tags = keep(_tags(strings, keys, values))
        names = [strings[role] if role < len(strings) else "" for role in roles]
        record = (ident, tags, kinds, members.astype(np.int64), names)
        touches = _sorted_has(found.node_ids, members[kinds == 0]) or _sorted_has(way_ids, members[kinds == 1]) \
            or any(int(ref) in kept for ref in members[kinds == 2])
        if touches:
            if len(found.relations) >= RELATIONS_MAX:
                found.truncated = True
            else:
                found.relations.append(record)
                kept.add(ident)
        elif (kinds == 2).any() and len(found.pending) < RELATIONS_MAX:
            found.pending.append(record)
        if ("type", "multipolygon") not in tags or len(members) > MEMBERS_MAX:
            continue
        ring_tags = [(k, v) for k, v in tags if k != "type"]
        if not ring_tags:
            continue
        outer = [by_id.get(int(member)) for member, role, kind in zip(members, names, types)
                 if kind == 1 and role in ("outer", "")]
        if not outer or any(part is None for part in outer):
            continue  # a member past the box: its outline is cut
        rings = join_rings([part for part in outer if part is not None])
        if rings:
            if found.things >= most:
                found.truncated = True
                return
            found.rings.append((ident, ring_tags, rings))


def _sorted_has(sorted_ids: np.ndarray, ids: np.ndarray) -> bool:
    """Whether any of `ids` is in a sorted array."""
    if not len(sorted_ids) or not len(ids):
        return False
    at = np.minimum(np.searchsorted(sorted_ids, ids), len(sorted_ids) - 1)
    return bool((sorted_ids[at] == ids).any())


def join_rings(parts: list[np.ndarray]) -> list[np.ndarray]:
    """Ways joined end to end into closed rings (node ids), as a multipolygon draws its outline; the ends
    that never meet are left out."""
    pending = [list(map(int, part)) for part in parts if len(part) >= 2]
    rings: list[np.ndarray] = []
    while pending:
        ring = pending.pop()
        joined = True
        while ring[0] != ring[-1] and joined:
            joined = False
            for i, part in enumerate(pending):
                if part[0] == ring[-1]:
                    ring = ring + part[1:]
                elif part[-1] == ring[-1]:
                    ring = ring + part[-2::-1]
                elif part[-1] == ring[0]:
                    ring = part[:-1] + ring
                elif part[0] == ring[0]:
                    ring = part[:0:-1] + ring
                else:
                    continue
                pending.pop(i)
                joined = True
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append(np.array(ring, dtype=np.int64))
    return rings


def lay(found: Found, nodes: np.ndarray) -> np.ndarray:
    """A way's nodes as (lat, lon) rows, those outside the widened box left out."""
    if not len(found.node_ids):
        return np.zeros((0, 2), dtype=np.float64)
    at = np.minimum(np.searchsorted(found.node_ids, nodes), len(found.node_ids) - 1)
    hit = found.node_ids[at] == nodes
    return np.stack([found.node_lat[at[hit]], found.node_lon[at[hit]]], axis=1).astype(np.float64) * 1e-7
