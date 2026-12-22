"""A small .osm.pbf written byte by byte, for the tests of what reads country packs."""

from __future__ import annotations

import struct
import zlib
from collections.abc import Sequence
from pathlib import Path

from azimut.engine import mvt


def varint_field(number: int, value: int) -> bytes:
    return mvt._varint(number << 3) + mvt._varint(value)


def packed(values: Sequence[int]) -> bytes:
    return b"".join(mvt._varint(v) for v in values)


def zigzag(value: int) -> int:
    return (value << 1) ^ (value >> 63)


def blob(kind: bytes, payload: bytes, raw: bool = False) -> bytes:
    body = mvt._field(1, payload) if raw else varint_field(2, len(payload)) + mvt._field(3, zlib.compress(payload))
    header = mvt._field(1, kind) + varint_field(3, len(body))
    return struct.pack(">I", len(header)) + header + body


def write_pbf(path: Path, nodes: Sequence[tuple[int, float, float, dict[str, str]]],
              ways: Sequence[tuple[int, Sequence[int], dict[str, str]]], *, raw: bool = False,
              relations: Sequence[tuple[int, Sequence[tuple[int, int, str]], dict[str, str]]] = ()) -> Path:
    """A small .osm.pbf: one header block, a block of dense nodes, a block of ways, and one of relations
    (members as (type: 0 node, 1 way, 2 relation; id; role)) when given."""
    strings = [""]
    for _, _, _, tags in nodes:
        strings += [s for kv in tags.items() for s in kv]
    for _, _, tags in ways:
        strings += [s for kv in tags.items() for s in kv]
    for _, members, tags in relations:
        strings += [s for kv in tags.items() for s in kv] + [role for _, _, role in members]
    strings = list(dict.fromkeys(strings))
    index = {s: i for i, s in enumerate(strings)}
    table = mvt._field(1, b"".join(mvt._field(1, s.encode()) for s in strings))
    ids, lats, lons, kv = [], [], [], []
    last = (0, 0, 0)
    for ident, lat, lon, tags in nodes:
        raw_lat, raw_lon = round(lat * 1e7), round(lon * 1e7)
        ids.append(zigzag(ident - last[0]))
        lats.append(zigzag(raw_lat - last[1]))
        lons.append(zigzag(raw_lon - last[2]))
        last = (ident, raw_lat, raw_lon)
        for k, v in tags.items():
            kv += [index[k], index[v]]
        kv.append(0)
    dense = mvt._field(1, packed(ids)) + mvt._field(8, packed(lats)) + mvt._field(9, packed(lons)) \
        + mvt._field(10, packed(kv))
    node_block = table + mvt._field(2, mvt._field(2, dense)) + varint_field(17, 100)
    way_messages = b""
    for ident, refs, tags in ways:
        deltas = [zigzag(b - a) for a, b in zip([0, *refs[:-1]], refs)]
        way = varint_field(1, ident) + mvt._field(2, packed([index[k] for k in tags])) \
            + mvt._field(3, packed([index[v] for v in tags.values()])) + mvt._field(8, packed(deltas))
        way_messages += mvt._field(3, way)
    way_block = table + mvt._field(2, way_messages)
    relation_messages = b""
    for ident, members, tags in relations:
        ids = [ref for _, ref, _ in members]
        deltas = [zigzag(b - a) for a, b in zip([0, *ids[:-1]], ids)]
        relation = varint_field(1, ident) + mvt._field(2, packed([index[k] for k in tags])) \
            + mvt._field(3, packed([index[v] for v in tags.values()])) \
            + mvt._field(8, packed([index[role] for _, _, role in members])) + mvt._field(9, packed(deltas)) \
            + mvt._field(10, packed([kind for kind, _, _ in members]))
        relation_messages += mvt._field(4, relation)
    header = mvt._field(4, b"OsmSchema-V0.6") + mvt._field(4, b"DenseNodes")
    blocks = blob(b"OSMHeader", header) + blob(b"OSMData", node_block, raw) + blob(b"OSMData", way_block, raw)
    if relations:
        blocks += blob(b"OSMData", table + mvt._field(2, relation_messages), raw)
    path.write_bytes(blocks)
    return path
