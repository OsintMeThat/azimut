"""An area's OpenStreetMap, whole: every node, way and relation a country pack holds round it, with ids, node
references, members and roles, and every tag, for an Overpass query run on the analyst's machine (`qlrun.py`).

Built from the same reading of the pack as its tags (`pack.py`, `osmpbf.read`), kept beside them on the
disk, and held as flat arrays, not objects: nodes by id (sorted) with their places in 1e-7 degrees, ways as
their node ids end to end (`way_start` cuts them), relations as their members end to end (`rel_start`), and
the tags of all three as rows of (element type, element, key, value), the words once each in `keys`,
`values` and `roles`. A node or a way the box cut away is not there: a way keeps the ids of nodes past the
box, laid only where they are known; a relation keeps every member's id, those past the box included.

**Areas.** Overpass derives an area from a closed way that is an area (`pack._is_area`) and from a
multipolygon or boundary relation, its id the way's plus 2,400,000,000 or the relation's plus 3,600,000,000.
`areas` does the same, from the outlines the box holds whole; an area cut by the box is not one here.
"""

from __future__ import annotations

import math
import os
import threading
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .. import dirswap
from . import osmpbf

#: Element types, as rows and members code them.
NODE, WAY, RELATION = 0, 1, 2
TYPES = ("node", "way", "relation")
#: Overpass's offsets from a way's or a relation's id to its area's.
WAY_AREA, RELATION_AREA = 2_400_000_000, 3_600_000_000
#: What a kept model is; another version is read again.
VERSION = 1
_K = math.radians(1) * 6_371_008.8


@dataclass
class Area:
    """An area as Overpass derives it: its id, the element it comes from, its outlines and holes (lat, lon)."""

    id: int
    source: int  # WAY or RELATION
    index: int
    outers: list[np.ndarray]
    inners: list[np.ndarray]
    box: tuple[float, float, float, float]


@dataclass
class OsmArea:
    node_id: np.ndarray
    node_lat: np.ndarray
    node_lon: np.ndarray
    way_id: np.ndarray
    way_start: np.ndarray
    way_ref: np.ndarray
    rel_id: np.ndarray
    rel_start: np.ndarray
    mem_type: np.ndarray
    mem_ref: np.ndarray
    mem_role: np.ndarray
    roles: np.ndarray
    tag_type: np.ndarray
    tag_index: np.ndarray
    tag_key: np.ndarray
    tag_value: np.ndarray
    keys: np.ndarray
    values: np.ndarray
    box: tuple[float, float, float, float]
    truncated: bool = False
    packs: tuple[str, ...] = ()
    #: Which reading of which packs it is, as the pack's own index (`pack._index_key`).
    key: str = ""
    _cache: dict[str, Any] = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    # -- sizes and lookups

    def count(self, kind: int) -> int:
        return len((self.node_id, self.way_id, self.rel_id)[kind])

    def ids(self, kind: int) -> np.ndarray:
        return (self.node_id, self.way_id, self.rel_id)[kind]

    def index_of(self, kind: int, ids: np.ndarray) -> np.ndarray:
        """Each id's index among its type, -1 for one the area does not hold."""
        known = self.ids(kind)
        ids = np.asarray(ids, dtype=np.int64)
        if not len(known) or not len(ids):
            return np.full(len(ids), -1, dtype=np.int64)
        at = np.minimum(np.searchsorted(known, ids), len(known) - 1)
        return np.where(known[at] == ids, at, -1)

    def _tag_rows(self) -> tuple[np.ndarray, ...]:
        """Per type, where each element's tag rows start (the rows are sorted by type, then element)."""
        with self._lock:
            kept: tuple[np.ndarray, ...] | None = self._cache.get("rows")
            if kept is None:
                made = []
                for kind in (NODE, WAY, RELATION):
                    lo, hi = np.searchsorted(self.tag_type, [kind, kind + 1])
                    made.append(lo + np.searchsorted(self.tag_index[lo:hi], np.arange(self.count(kind) + 1)))
                kept = tuple(made)
                self._cache["rows"] = kept
            return kept

    def tags(self, kind: int, index: int) -> dict[str, str]:
        starts = self._tag_rows()[kind]
        lo, hi = int(starts[index]), int(starts[index + 1])
        return {str(self.keys[k]): str(self.values[v]) for k, v in zip(self.tag_key[lo:hi], self.tag_value[lo:hi])}

    def key_id(self, key: str) -> int:
        """A key's word id, -1 for a key no element holds."""
        with self._lock:
            lookup = self._cache.get("keys")
            if lookup is None:
                lookup = {str(k): i for i, k in enumerate(self.keys.tolist())}
                self._cache["keys"] = lookup
        return int(lookup.get(key, -1))

    def value_id(self, value: str) -> int:
        with self._lock:
            lookup = self._cache.get("values")
            if lookup is None:
                lookup = {str(v): i for i, v in enumerate(self.values.tolist())}
                self._cache["values"] = lookup
        return int(lookup.get(value, -1))

    # -- places

    def node_degrees(self, index: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        index = np.asarray(index, dtype=np.int64)
        return self.node_lat[index] * 1e-7, self.node_lon[index] * 1e-7

    def way_nodes(self) -> np.ndarray:
        """Each way reference's node index, -1 for a node past the box: one array beside `way_ref`."""
        with self._lock:
            found = self._cache.get("way_nodes")
        if found is None:
            found = self.index_of(NODE, self.way_ref)
            with self._lock:
                self._cache["way_nodes"] = found
        return found

    def way_degrees(self, index: int) -> np.ndarray:
        """A way's known nodes as (lat, lon) rows, in order."""
        lo, hi = int(self.way_start[index]), int(self.way_start[index + 1])
        nodes = self.way_nodes()[lo:hi]
        nodes = nodes[nodes >= 0]
        lat, lon = self.node_degrees(nodes)
        return np.stack([lat, lon], axis=1)

    def way_whole(self, index: int) -> bool:
        lo, hi = int(self.way_start[index]), int(self.way_start[index + 1])
        return bool((self.way_nodes()[lo:hi] >= 0).all())

    def way_closed(self, index: int) -> bool:
        lo, hi = int(self.way_start[index]), int(self.way_start[index + 1])
        return hi - lo >= 4 and self.way_ref[lo] == self.way_ref[hi - 1]

    def members(self, index: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """A relation's members: types, ids, roles (role ids into `roles`)."""
        lo, hi = int(self.rel_start[index]), int(self.rel_start[index + 1])
        return self.mem_type[lo:hi], self.mem_ref[lo:hi], self.mem_role[lo:hi]

    def role(self, role_id: int) -> str:
        return str(self.roles[role_id]) if 0 <= role_id < len(self.roles) else ""

    # -- areas

    def areas(self) -> list[Area]:
        """The area elements Overpass would derive from what the box holds whole (made once)."""
        with self._lock:
            found = self._cache.get("areas")
        if found is not None:
            return found
        from . import pack  # pack reads this module

        made: list[Area] = []
        for index in range(self.count(WAY)):
            if not self.way_closed(index) or not self.way_whole(index):
                continue
            if not pack._is_area(list(self.tags(WAY, index).items()), True):
                continue
            ring = self.way_degrees(index)
            made.append(Area(int(self.way_id[index]) + WAY_AREA, WAY, index, [ring], [], _box([ring])))
        for index in range(self.count(RELATION)):
            said = self.tags(RELATION, index)
            if said.get("type") not in ("multipolygon", "boundary"):
                continue
            kinds, refs, roles = self.members(index)
            outer: list[np.ndarray] = []
            inner: list[np.ndarray] = []
            whole = True
            for kind, ref, role in zip(kinds.tolist(), refs.tolist(), roles.tolist()):
                if kind != WAY:
                    continue
                way = int(self.index_of(WAY, np.array([ref]))[0])
                if way < 0 or not self.way_whole(way):
                    whole = False
                    break
                lo, hi = int(self.way_start[way]), int(self.way_start[way + 1])
                (inner if self.role(role) == "inner" else outer).append(self.way_ref[lo:hi])
            if not whole or not outer:
                continue
            outers = [self._ring(ring) for ring in osmpbf.join_rings(outer)]
            inners = [self._ring(ring) for ring in osmpbf.join_rings(inner)]
            if outers:
                made.append(Area(int(self.rel_id[index]) + RELATION_AREA, RELATION, index, outers, inners,
                                 _box(outers)))
        with self._lock:
            self._cache["areas"] = made
        return made

    def _ring(self, refs: np.ndarray) -> np.ndarray:
        lat, lon = self.node_degrees(self.index_of(NODE, refs))
        return np.stack([lat, lon], axis=1)

    # -- the ground laid flat round the box, for distances

    def metres(self, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        south, west, north, east = self.box
        lat0, lon0 = (south + north) / 2, (west + east) / 2
        return (np.asarray(lon) - lon0) * _K * math.cos(math.radians(lat0)), (np.asarray(lat) - lat0) * _K


def _box(rings: Sequence[np.ndarray]) -> tuple[float, float, float, float]:
    points = np.concatenate(rings)
    return float(points[:, 0].min()), float(points[:, 1].min()), float(points[:, 0].max()), float(points[:, 1].max())


# -- made from a reading ----------------------------------------------------------------------------


def build(found: Sequence[osmpbf.Found], box: tuple[float, float, float, float], packs: Sequence[str]) -> OsmArea:
    """The area's model from one reading per pack, what two packs both hold kept once."""
    every_id = np.concatenate([f.node_ids for f in found]) if found else np.zeros(0, dtype=np.int64)
    every_lat = np.concatenate([f.node_lat for f in found]) if found else np.zeros(0, dtype=np.int32)
    every_lon = np.concatenate([f.node_lon for f in found]) if found else np.zeros(0, dtype=np.int32)
    unique = np.unique(every_id, return_index=True)
    node_id: np.ndarray = unique[0]
    node_lat, node_lon = every_lat[unique[1]], every_lon[unique[1]]

    ways: dict[int, tuple[np.ndarray, osmpbf.Tags]] = {}
    for f in found:
        for ident, refs in f.members.items():
            ways.setdefault(ident, (refs, []))
        for ident, tags, refs in f.ways:
            ways[ident] = (refs, tags)
    relations: dict[int, osmpbf.Relation] = {}
    for f in found:
        for relation in f.relations:
            relations.setdefault(relation[0], relation)
    node_tags: dict[int, osmpbf.Tags] = {}
    for f in found:
        for ident, _lat, _lon, tags in f.nodes:
            node_tags.setdefault(ident, tags)

    keys: dict[str, int] = {}
    values: dict[str, int] = {}
    roles: dict[str, int] = {}
    rows: list[tuple[int, int, int, int]] = []

    def tag(kind: int, index: int, tags: osmpbf.Tags) -> None:
        for k, v in tags:
            rows.append((kind, index, keys.setdefault(k, len(keys)), values.setdefault(v, len(values))))

    tagged = np.array(sorted(node_tags), dtype=np.int64)
    at = np.searchsorted(node_id, tagged)
    for ident, index in zip(tagged.tolist(), at.tolist()):
        if index < len(node_id) and node_id[index] == ident:
            tag(NODE, index, node_tags[ident])
    way_id = np.array(sorted(ways), dtype=np.int64)
    way_refs = [ways[int(ident)][0] for ident in way_id]
    for index, ident in enumerate(way_id.tolist()):
        tag(WAY, index, ways[ident][1])
    rel_id = np.array(sorted(relations), dtype=np.int64)
    mem_type: list[np.ndarray] = []
    mem_ref: list[np.ndarray] = []
    mem_role: list[np.ndarray] = []
    for index, ident in enumerate(rel_id.tolist()):
        _ident, tags, kinds, refs, names = relations[ident]
        tag(RELATION, index, tags)
        mem_type.append(kinds.astype(np.uint8))
        mem_ref.append(refs.astype(np.int64))
        mem_role.append(np.array([roles.setdefault(name, len(roles)) for name in names], dtype=np.int32))
    table = np.array(rows, dtype=np.int64).reshape(-1, 4)
    order = np.lexsort((table[:, 1], table[:, 0])) if len(table) else np.zeros(0, dtype=np.int64)
    table = table[order]

    def offsets(parts: list[np.ndarray]) -> np.ndarray:
        return np.concatenate([[0], np.cumsum([len(part) for part in parts])]).astype(np.int64)

    def joined(parts: list[np.ndarray], dtype: Any) -> np.ndarray:
        return np.concatenate(parts).astype(dtype) if parts else np.zeros(0, dtype=dtype)

    return OsmArea(
        node_id=node_id.astype(np.int64), node_lat=node_lat.astype(np.int32), node_lon=node_lon.astype(np.int32),
        way_id=way_id, way_start=offsets(way_refs), way_ref=joined(way_refs, np.int64),
        rel_id=rel_id, rel_start=offsets(mem_ref), mem_type=joined(mem_type, np.uint8),
        mem_ref=joined(mem_ref, np.int64), mem_role=joined(mem_role, np.int32),
        roles=np.array(list(roles), dtype=str), tag_type=table[:, 0].astype(np.uint8),
        tag_index=table[:, 1].astype(np.int32), tag_key=table[:, 2].astype(np.int32),
        tag_value=table[:, 3].astype(np.int32), keys=np.array(list(keys), dtype=str),
        values=np.array(list(values), dtype=str), box=tuple(float(v) for v in box),  # type: ignore[arg-type]
        truncated=any(f.truncated for f in found), packs=tuple(packs),
    )


_FIELDS = ("node_id", "node_lat", "node_lon", "way_id", "way_start", "way_ref", "rel_id", "rel_start", "mem_type",
           "mem_ref", "mem_role", "roles", "tag_type", "tag_index", "tag_key", "tag_value", "keys", "values")


def save(path: Path, area: OsmArea) -> None:
    """Kept beside the pack's index, written aside and moved in."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.stem}.{os.getpid()}.{threading.get_ident()}.part.npz")
    try:
        np.savez_compressed(part, version=np.array(VERSION), box=np.array(area.box), truncated=np.array(area.truncated),  # type: ignore[arg-type]
                            packs=np.array(area.packs, dtype=str), **{name: getattr(area, name) for name in _FIELDS})
        dirswap.replace_file(part, path)
    except OSError:
        pass
    finally:
        part.unlink(missing_ok=True)


def load(path: Path) -> OsmArea | None:
    """A kept model; None for one that is not there, of another version, or does not read."""
    try:
        with np.load(path, allow_pickle=False) as kept:
            if int(kept["version"]) != VERSION:
                return None
            parts = {name: np.asarray(kept[name]) for name in _FIELDS}
            box = tuple(float(v) for v in kept["box"])
            area = OsmArea(**parts, box=box, truncated=bool(kept["truncated"]),  # type: ignore[arg-type]
                           packs=tuple(str(p) for p in kept["packs"]))
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile, TypeError):
        return None
    if len(area.way_start) != len(area.way_id) + 1 or len(area.rel_start) != len(area.rel_id) + 1 \
            or int(area.way_start[-1]) != len(area.way_ref) or int(area.rel_start[-1]) != len(area.mem_ref):
        return None
    return area
