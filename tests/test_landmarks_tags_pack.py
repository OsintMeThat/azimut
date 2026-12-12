"""OpenStreetMap country packs (engine/landmarks/pack.py, osmpbf.py): a tiny .osm.pbf written here, read
round an area; Geofabrik's list and a pack's download served by a fake HTTP, never the network; a pack's
tag laid and scored as the tiles' are."""

from __future__ import annotations

import hashlib
import json
import struct
import threading
import zlib
from collections.abc import Sequence
from pathlib import Path

import httpx
import numpy as np
import pytest

import landmarksworld as world
from azimut.engine import mvt
from azimut.engine.landmarks import data, features, osmpbf, pack, score
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import tags as t

MAST = (13.6040, 44.0050)  # inside the made-up world's area
FAR_MAST = (13.9000, 44.5000)  # far outside it
CHIMNEY = (13.6060, 44.0030)


def _varint_field(number: int, value: int) -> bytes:
    return mvt._varint(number << 3) + mvt._varint(value)


def _packed(values: Sequence[int]) -> bytes:
    return b"".join(mvt._varint(v) for v in values)


def _zz(value: int) -> int:
    return (value << 1) ^ (value >> 63)


def _blob(kind: bytes, payload: bytes, raw: bool = False) -> bytes:
    body = mvt._field(1, payload) if raw else _varint_field(2, len(payload)) + mvt._field(3, zlib.compress(payload))
    header = mvt._field(1, kind) + _varint_field(3, len(body))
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
        ids.append(_zz(ident - last[0]))
        lats.append(_zz(raw_lat - last[1]))
        lons.append(_zz(raw_lon - last[2]))
        last = (ident, raw_lat, raw_lon)
        for k, v in tags.items():
            kv += [index[k], index[v]]
        kv.append(0)
    dense = mvt._field(1, _packed(ids)) + mvt._field(8, _packed(lats)) + mvt._field(9, _packed(lons)) \
        + mvt._field(10, _packed(kv))
    node_block = table + mvt._field(2, mvt._field(2, dense)) + _varint_field(17, 100)
    way_messages = b""
    for ident, refs, tags in ways:
        deltas = [_zz(b - a) for a, b in zip([0, *refs[:-1]], refs)]
        way = _varint_field(1, ident) + mvt._field(2, _packed([index[k] for k in tags])) \
            + mvt._field(3, _packed([index[v] for v in tags.values()])) + mvt._field(8, _packed(deltas))
        way_messages += mvt._field(3, way)
    way_block = table + mvt._field(2, way_messages)
    relation_messages = b""
    for ident, members, tags in relations:
        ids = [ref for _, ref, _ in members]
        deltas = [_zz(b - a) for a, b in zip([0, *ids[:-1]], ids)]
        relation = _varint_field(1, ident) + mvt._field(2, _packed([index[k] for k in tags])) \
            + mvt._field(3, _packed([index[v] for v in tags.values()])) \
            + mvt._field(8, _packed([index[role] for _, _, role in members])) + mvt._field(9, _packed(deltas)) \
            + mvt._field(10, _packed([kind for kind, _, _ in members]))
        relation_messages += mvt._field(4, relation)
    header = mvt._field(4, b"OsmSchema-V0.6") + mvt._field(4, b"DenseNodes")
    blocks = _blob(b"OSMHeader", header) + _blob(b"OSMData", node_block, raw) + _blob(b"OSMData", way_block, raw)
    if relations:
        blocks += _blob(b"OSMData", table + mvt._field(2, relation_messages), raw)
    path.write_bytes(blocks)
    return path


def little_world(path: Path) -> Path:
    """A mast and a chimney in the area, a mast far off, a fence round the mast, a plain building, a
    military area whose outline leaves the box, and a quarry drawn as a multipolygon of two untagged ways."""
    nodes = [
        (1, *MAST, {"man_made": "mast", "name": "Tower One", "height": "40"}),
        (2, *FAR_MAST, {"man_made": "mast"}),
        (3, *CHIMNEY, {"man_made": "chimney"}),
        (10, 13.6038, 44.0048, {}), (11, 13.6042, 44.0048, {}), (12, 13.6042, 44.0052, {}),
        (13, 13.6038, 44.0052, {}),
        (20, 13.6050, 44.0060, {}), (21, 13.6052, 44.0060, {}), (22, 13.6052, 44.0062, {}),
        (30, 13.6070, 44.0070, {}), (31, 13.9070, 44.0070, {}), (32, 13.9070, 44.0170, {}),
        (40, 13.6010, 44.0010, {}), (41, 13.6010, 44.0040, {}),
        (50, 13.6080, 44.0080, {}), (51, 13.6080, 44.0090, {}), (52, 13.6090, 44.0090, {}),
        (53, 13.6090, 44.0080, {}),
    ]
    ways = [
        (100, [10, 11, 12, 13, 10], {"barrier": "fence"}),
        (101, [20, 21, 22, 20], {"building": "yes"}),
        (102, [30, 31, 32, 30], {"landuse": "military", "source": "survey"}),
        (103, [40, 41], {"natural": "tree_row"}),
        (104, [50, 51, 52], {}), (105, [52, 53, 50], {}),
    ]
    relations = [(900, [(1, 104, "outer"), (1, 105, "outer")], {"type": "multipolygon", "landuse": "quarry",
                                                                  "name": "Old pit"})]
    return write_pbf(path, nodes, ways, relations=relations)


BOX = (13.595, 43.995, 13.615, 44.015)


# -- the reader --------------------------------------------------------------------------------


def test_the_reader_keeps_what_falls_in_the_box(tmp_path):
    path = little_world(tmp_path / "w.osm.pbf")
    found = osmpbf.read(path, BOX, 0.001, keep=pack._sift, most=1000, nodes_most=1000, refs_most=1000)
    assert [n[0] for n in found.nodes] == [1, 3]
    mast = found.nodes[0]
    assert abs(mast[1] - MAST[0]) < 1e-7 and abs(mast[2] - MAST[1]) < 1e-7
    assert ("name", "Tower One") in mast[3] and ("man_made", "mast") in mast[3]  # names are kept for filters
    assert [w[0] for w in found.ways] == [100, 102, 103]  # the plain building is the stack's already
    fence = osmpbf.lay(found, found.ways[0][2])
    assert fence.shape == (5, 2)
    military = osmpbf.lay(found, found.ways[1][2])
    assert len(military) == 2  # its nodes past the widened box are left out
    assert found.ways[1][1] == [("landuse", "military")]


def test_the_reader_takes_raw_blocks_and_stops_at_its_cap(tmp_path):
    path = write_pbf(tmp_path / "raw.osm.pbf", [(1, *MAST, {"man_made": "mast"}), (2, *CHIMNEY, {"man_made": "chimney"})],
                     [], raw=True)
    found = osmpbf.read(path, BOX, 0.001, keep=pack._sift, most=1, nodes_most=1000, refs_most=1000)
    assert len(found.nodes) == 1 and found.truncated


@pytest.mark.parametrize("damage", ["cut", "header", "lzma", "huge"])
def test_the_reader_refuses_what_it_does_not_take(tmp_path, damage):
    path = little_world(tmp_path / "w.osm.pbf")
    body = path.read_bytes()
    if damage == "cut":
        body = body[:-7]
    elif damage == "header":
        body = struct.pack(">I", 1 << 20) + body[4:]
    elif damage == "lzma":
        payload = b"x" * 10
        blob = _varint_field(2, 10) + mvt._field(4, payload)
        header = mvt._field(1, b"OSMData") + _varint_field(3, len(blob))
        body = body + struct.pack(">I", len(header)) + header + blob
    else:
        header = mvt._field(1, b"OSMData") + _varint_field(3, osmpbf.BLOB_MAX + 1)
        body = body + struct.pack(">I", len(header)) + header
    path.write_bytes(body)
    with pytest.raises(osmpbf.PbfError):
        osmpbf.read(path, BOX, 0.001, keep=pack._sift, most=1000, nodes_most=1000, refs_most=1000)


def test_varints_are_read_as_protobuf_writes_them():
    values = [0, 1, 127, 128, 300, 2**35, 2**63 - 1]
    assert osmpbf.varints(_packed(values)).tolist() == values
    assert osmpbf.zigzag(osmpbf.varints(_packed([_zz(v) for v in (-5, 0, 7, -(2**40))]))).tolist() == [-5, 0, 7, -(2**40)]
    with pytest.raises(osmpbf.PbfError):
        osmpbf.varints(b"\x80\x80")


def test_an_area_s_index_holds_every_tag_but_free_text_names_included(tmp_path):
    path = little_world(tmp_path / "w.osm.pbf")
    found = pack.index_area([("testland", path)], BOX)
    assert len(found.holding("man_made=mast")) == 1 and len(found.holding("man_made=*")) == 2
    assert len(found.holding("height=40")) == 1 and len(found.holding("name=Tower One")) == 1
    assert len(found.holding("source=*")) == 0  # free text that says nothing a filter asks
    assert len(found.holding("barrier=fence")) == 1
    military = found.holding("landuse=military")
    assert found.kind[military[0]] == 1  # its ring is broken by the box: a line, not an area
    fence = found.holding("barrier=fence")
    assert found.kind[fence[0]] == 1  # a closed fence is a line
    assert not found.truncated
    twice = pack.index_area([("a", path), ("b", path)], BOX)
    assert len(twice.kind) == len(found.kind)  # a thing both packs hold is kept once


def test_a_closed_way_is_an_area_by_its_tags():
    assert pack._is_area([("landuse", "military")], True)
    assert not pack._is_area([("landuse", "military")], False)
    assert not pack._is_area([("natural", "tree_row")], True)
    assert not pack._is_area([("highway", "pedestrian")], True)
    assert pack._is_area([("highway", "pedestrian"), ("area", "yes")], True)
    assert not pack._is_area([("building", "yes"), ("area", "no")], True)


# -- Geofabrik's list, the lookup and the download -------------------------------------------------


def _square(south: float, west: float, north: float, east: float) -> list:
    return [[[west, south], [east, south], [east, north], [west, north], [west, south]]]


def geofabrik_list() -> bytes:
    """Two countries meeting at 44.006 east inside the area, and a region of the first covering all of it."""
    def region(ident: str, name: str, parent: str | None, rings: list, path: str) -> dict:
        return {"type": "Feature", "properties": {"id": ident, "name": name, "parent": parent,
                                                  "urls": {"pbf": f"https://{pack.HOST}/{path}-latest.osm.pbf"}},
                "geometry": {"type": "MultiPolygon", "coordinates": [rings]}}

    return json.dumps({"type": "FeatureCollection", "features": [
        region("asia", "Asia", None, _square(0, 30, 40, 60), "asia"),
        region("testland", "Testland", "asia", _square(13.0, 43.0, 14.0, 44.006), "asia/testland"),
        region("testland/west", "West Testland", "testland", _square(13.0, 43.0, 14.0, 44.006), "asia/testland/west"),
        region("otherland", "Otherland", "asia", _square(13.0, 44.006, 14.0, 45.0), "asia/otherland"),
        # an island state across the antimeridian: two polygons, one each side, as Geofabrik draws Fiji
        {"type": "Feature", "properties": {"id": "fijiland", "name": "Fijiland", "parent": "asia",
                                           "urls": {"pbf": f"https://{pack.HOST}/asia/fijiland-latest.osm.pbf"}},
         "geometry": {"type": "MultiPolygon", "coordinates": [_square(-20.0, 175.0, -15.0, 180.0),
                                                              _square(-20.0, -180.0, -15.0, -178.0)]}},
        region("bad", "Bad", "asia", _square(13.0, 44.0, 14.0, 45.0), "x") | {"properties": {
            "id": "bad", "name": "Bad", "urls": {"pbf": "https://example.org/bad.osm.pbf"}}},
    ]}).encode()


class Geofabrik:
    """A fake Geofabrik: its list, its sizes, its checksums and its packs (latest sent to a dated file over
    plain HTTP, as it does), counting what was asked."""

    def __init__(self, packs: dict[str, bytes]) -> None:
        self.packs = packs
        self.asked: list[str] = []
        self.gate: threading.Event | None = None
        self.checksum: dict[str, str] = {}
        self.redirect_to = pack.HOST
        #: The pack's stream drops after this many bytes; the list's when `list_drops`.
        self.drop_after: int | None = None
        self.list_drops = False
        #: Where the checksum is sent to read, when not where it is asked.
        self.checksum_to: str | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.asked.append(f"{request.method} {path}")
        if path == "/index-v1.json":
            listed = geofabrik_list()
            if self.list_drops:
                return httpx.Response(200, content=_dropping(listed, 100))
            return httpx.Response(200, content=listed)
        for name, body in self.packs.items():
            latest = f"/asia/{name}-latest.osm.pbf"
            dated = f"/asia/{name}-261203.osm.pbf"
            if path == latest + ".md5" and self.checksum_to is not None and request.url.scheme == "https":
                return httpx.Response(302, headers={"location": f"{self.checksum_to}{path}"})
            if path == latest + ".md5":
                return httpx.Response(200, text=f"{self.checksum.get(name, hashlib.md5(body).hexdigest())}  x.osm.pbf\n")
            if path == latest:
                return httpx.Response(307, headers={"location": f"http://{self.redirect_to}{dated}"})
            if path == dated:
                headers = {"content-length": str(len(body)), "last-modified": "Fri, 04 Dec 2026 01:55:50 GMT"}
                if request.method == "HEAD":
                    return httpx.Response(200, headers=headers)
                gate = self.gate
                if self.drop_after is not None:
                    return httpx.Response(200, headers=headers, content=_dropping(body, self.drop_after))

                def chunks():
                    for i in range(0, len(body), 64):
                        if gate is not None:
                            gate.wait(5)
                        yield body[i:i + 64]

                return httpx.Response(200, headers=headers, content=chunks())
        return httpx.Response(404)


def _dropping(body: bytes, after: int):
    """A body whose connection drops after `after` bytes, as a mobile link does mid-download."""
    yield body[:after]
    raise httpx.ReadError("connection dropped")


@pytest.fixture()
def geofabrik(tmp_workspace, monkeypatch, tmp_path):
    pack.forget()
    body = little_world(tmp_path / "pack.osm.pbf").read_bytes()
    fake = Geofabrik({"testland/west": body, "testland": body, "otherland": body, "fijiland": body})
    monkeypatch.setattr(pack, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake.handler),
                                                              follow_redirects=False))
    yield fake
    pack.forget()


AREA = [(13.600, 44.000), (13.600, 44.010), (13.610, 44.010), (13.610, 44.000)]


def test_the_lookup_reads_nothing_until_asked(geofabrik):
    said = pack.lookup(AREA)
    assert said == {"host": pack.HOST, "list": {"kept": False, "age_days": None}, "packs": []}
    assert geofabrik.asked == []


def test_an_area_across_a_border_names_both_countries_biggest_first(geofabrik):
    said = pack.check(AREA)
    assert [p["id"] for p in said["packs"]] == ["testland/west", "otherland"]  # West Testland covers its part
    first, second = said["packs"]
    assert first["name"] == "West Testland" and first["share"] == pytest.approx(0.6, abs=0.03)
    assert second["share"] == pytest.approx(0.4, abs=0.03)
    assert first["state"] == "none" and first["megabytes"] is not None and not first["too_big"]
    assert "GET /index-v1.json" in geofabrik.asked
    asked = len(geofabrik.asked)
    assert pack.lookup(AREA)["packs"] == said["packs"]
    pack.check(AREA)  # the list and sizes are fresh: nothing read again
    assert len(geofabrik.asked) == asked


def test_a_pack_downloads_on_a_press_checked_and_swapped_in(geofabrik):
    pack.check(AREA)
    state = pack.start("testland/west")
    assert state["state"] in ("downloading", "kept")
    assert pack.wait_idle()
    after = pack.pack_state("testland/west")
    assert after["state"] == "kept" and after["data_date"] == "2026-12-04" and after["age_days"] is not None
    kept = pack.kept("testland/west")
    assert kept is not None and kept["path"].is_file()
    assert kept["outline"] == [[[[43.0, 13.0], [44.006, 13.0], [44.006, 14.0], [43.0, 14.0], [43.0, 13.0]]]]
    assert not any(p.name.startswith(".staging") for p in pack.packs_dir().iterdir())
    # pressed again: downloaded afresh and swapped in whole
    first = kept["path"].read_bytes()
    geofabrik.packs["testland/west"] = first + b""
    pack.start("testland/west")
    assert pack.wait_idle()
    assert pack.kept("testland/west")["path"].read_bytes() == first
    assert not any(p.name.startswith((".staging", ".trash")) for p in pack.packs_dir().iterdir())


def test_a_pack_that_does_not_match_its_checksum_is_thrown_away(geofabrik):
    pack.check(AREA)
    geofabrik.checksum["testland/west"] = "0" * 32
    pack.start("testland/west")
    assert pack.wait_idle()
    state = pack.pack_state("testland/west")
    assert state["state"] == "failed" and "checksum" in state["reason"]
    assert pack.kept("testland/west") is None


def test_a_pack_pointed_off_geofabrik_is_refused(geofabrik):
    pack.check(AREA)
    geofabrik.redirect_to = "example.org"
    pack.start("testland/west")
    assert pack.wait_idle()
    assert pack.pack_state("testland/west")["state"] == "failed"
    assert not any("example.org" in asked for asked in geofabrik.asked)


def test_a_download_can_be_stopped(geofabrik):
    pack.check(AREA)
    geofabrik.gate = threading.Event()
    pack.start("testland/west")
    assert pack.pack_state("testland/west")["state"] == "downloading"
    pack.cancel("testland/west")
    geofabrik.gate.set()
    assert pack.wait_idle()
    assert pack.kept("testland/west") is None
    assert not any(p.name.startswith(".staging") for p in pack.packs_dir().iterdir())


def test_a_download_is_refused_before_anything_is_read(geofabrik, monkeypatch):
    with pytest.raises(pack.Refused, match="Look the packs up"):
        pack.start("testland/west")
    pack.check(AREA)
    with pytest.raises(pack.Refused, match="Look the packs up"):
        pack.start("nowhere")
    monkeypatch.setattr(pack, "PACK_MAX_BYTES", 10)
    with pytest.raises(pack.Refused, match="weighs"):
        pack.start("testland/west")
    monkeypatch.setattr(pack, "PACK_MAX_BYTES", 2**30)
    monkeypatch.setattr(pack.shutil, "disk_usage", lambda path: type("U", (), {"free": 10})())
    with pytest.raises(pack.Refused, match="free"):
        pack.start("testland/west")
    assert not any("pbf" in asked and "HEAD" not in asked for asked in geofabrik.asked)


def test_a_list_that_is_not_geofabrik_s_is_refused(geofabrik, monkeypatch):
    monkeypatch.setattr(Geofabrik, "handler", lambda self, request: httpx.Response(200, content=b"[1, 2]"))
    with pytest.raises(pack.Unavailable):
        pack.check(AREA)
    assert pack.regions() is None
    known = pack._parse(geofabrik_list())
    assert "bad" not in known and known["testland/west"].depth == 2


def test_a_pack_area_is_read_from_a_query():
    assert pack.pack_area("1,2,3,4,5,6") == [(1, 2), (3, 4), (5, 6)]
    for bad in ("1,2,3", "1,2,3,4", "a,b,c,d,e,f", "91,0,0,0,0,0", "nan,0,0,1,1,1"):
        with pytest.raises(ValueError):
            pack.pack_area(bad)
    assert not pack.valid_id("a/../b") and pack.valid_id("us/california")


# -- a pack's tag, read for an area ------------------------------------------------------------------


@pytest.fixture()
def area_with_pack(geofabrik, monkeypatch):
    data.forget()
    t.forget()
    features.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    pack.check(AREA)
    pack.start("testland/west")
    assert pack.wait_idle()
    prepared, stack = world.built()
    world.offline(monkeypatch)
    yield prepared, stack
    data.forget()
    t.forget()
    features.forget()


def test_a_kept_pack_is_read_for_the_area_and_merged_into_its_tags(area_with_pack):
    prepared, stack = area_with_pack
    assert pack.area_state(prepared, start_reading=False)["state"] == "unread"
    assert pack.area_state(prepared)["state"] == "reading"
    assert pack.wait_idle()
    state = pack.area_state(prepared)
    assert state["state"] == "ready" and state["packs"] == ["West Testland"]
    listed = {row["tag"]: row for row in pack.listing(prepared)}
    assert listed["man_made=mast"]["count"] == 1 and listed["man_made=mast"]["source"] == t.PACK
    assert listed["man_made=mast"]["label"] == "Mast" and listed["man_made=mast"]["reads_as"] == "tower"
    assert "landuse=military" not in listed and "barrier=fence" not in listed  # the tiles carry them
    assert listed["natural=tree_row"]["reads_as"] == "road" and listed["natural=tree_row"]["label"] == "Row of trees"
    assert listed["man_made=chimney"]["geometry"] == "point"
    assert "height=40" not in listed  # a key not listed, still nameable
    # read again from the disk after a restart
    pack._indexes.clear()
    assert pack.area_state(prepared)["state"] == "ready"


def test_a_score_made_while_the_pack_is_read_says_so_and_finds_it_once_read(client, area_with_pack):
    """The screen searches again while a pack is read for the area (`reading`): what it holds comes then."""
    prepared, _stack = area_with_pack
    assert pack.area_state(prepared, start_reading=False)["state"] == "unread"
    clue = {"id": "c1", "kind": "tower", "bearing": 0, "slack": 4, "band": "near", "tag": "man_made=mast"}
    body = {"prepared": prepared, "area": [list(corner) for corner in world.AREA], "clues": [clue]}
    first = client.post("/api/landmarks/score", json=body)
    assert first.status_code == 200, first.text
    assert first.json()["reading"] is True
    assert pack.wait_idle()
    then = client.post("/api/landmarks/score", json=body).json()
    assert then["reading"] is False
    assert then["spots"] and then["spots"][0]["clues"][0]["why"].startswith("A mast")


def test_a_tagged_clue_reads_a_pack_s_mast(area_with_pack):
    prepared, stack = area_with_pack
    pack.area_state(prepared)
    assert pack.wait_idle()
    view = t.view(prepared, stack, "man_made=mast", "tower")
    assert view.unread == ""
    points = view.stack.points["tower"]
    x, y = stack.grid.xy(np.array(MAST[0]), np.array(MAST[1]))
    assert len(points) == 1 and np.hypot(points[0, 0] - x, points[0, 1] - y) < 20
    clue = g.Clue("c1", "tower", bearing=0.0, band="near", tag="man_made=mast")
    result = score.score(stack, data.area_of(prepared), [clue], tags={("man_made=mast", "tower"): view})
    assert result["spots"] and result["spots"][0]["clues"][0]["why"].startswith("A mast")
    shown = features.features(prepared, stack, tag="man_made=mast")
    assert shown["count"] == 1 and shown["features"][0]["properties"]["source"] == t.PACK
    trees = t.view(prepared, stack, "natural=tree_row", "road")
    assert trees.unread == "" and trees.stack.presence["road"].any()


def test_a_tag_no_pack_holds_here_says_which_pack_would(geofabrik, monkeypatch):
    data.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    pack.check(AREA)
    prepared, stack = world.built()
    view = t.view(prepared, stack, "man_made=mast", "tower")
    assert view.unread.startswith("Masts aren't in the map tiles: the West Testland pack (")
    raw = t.view(prepared, stack, "craft=blacksmith", "tower")
    assert raw.unread.startswith("Things tagged craft=blacksmith aren't in the map tiles")
    result = score.score(stack, data.area_of(prepared), [g.Clue("c1", "tower", bearing=0.0, tag="man_made=mast")],
                         tags={("man_made=mast", "tower"): view})
    assert result["unloaded"] == [{"id": "c1", "says": view.unread}]
    data.forget()


# -- what the review of V3 asked for ---------------------------------------------------------------


def test_a_download_whose_connection_drops_fails_and_frees_the_next(geofabrik):
    pack.check(AREA)
    geofabrik.drop_after = 100
    pack.start("testland/west")
    assert pack.wait_idle(10)
    state = pack.pack_state("testland/west")
    assert state["state"] == "failed" and state["reason"].startswith("The connection to Geofabrik dropped")
    assert pack.kept("testland/west") is None
    assert not any(p.name.startswith(".staging") for p in pack.packs_dir().iterdir())
    geofabrik.drop_after = None
    pack.start("otherland")  # another pack is not refused as if the first still ran
    assert pack.wait_idle(10) and pack.pack_state("otherland")["state"] == "kept"


def test_a_list_cut_short_is_said_not_raised(geofabrik):
    geofabrik.list_drops = True
    with pytest.raises(pack.Unavailable, match="cut short"):
        pack.check(AREA)
    assert pack.regions() is None


def test_a_checksum_sent_over_plain_http_is_refused(geofabrik):
    pack.check(AREA)
    geofabrik.checksum_to = f"http://{pack.HOST}"
    pack.start("testland/west")
    assert pack.wait_idle(10)
    state = pack.pack_state("testland/west")
    assert state["state"] == "failed" and "cannot be trusted" in state["reason"]
    assert not any(asked.startswith("GET /asia/testland/west-261203") for asked in geofabrik.asked)


def test_a_pack_sent_to_another_port_is_refused(geofabrik):
    pack.check(AREA)
    geofabrik.redirect_to = f"{pack.HOST}:8080"
    pack.start("testland/west")
    assert pack.wait_idle(10)
    assert pack.pack_state("testland/west")["state"] == "failed"
    assert pack.kept("testland/west") is None


def test_a_pack_across_the_antimeridian_is_read_only_where_its_outline_is(geofabrik, monkeypatch):
    known = pack._parse(geofabrik_list())
    assert len(known["fijiland"].boxes) == 2 and all(box[3] - box[1] < 10 for box in known["fijiland"].boxes)
    pack.check(AREA)
    pack._measure(pack._client(), ["fijiland"], known)
    pack.start("fijiland")
    assert pack.wait_idle(10) and pack.kept("fijiland") is not None
    assert pack._area_packs((13.59, 43.99, 13.62, 44.02)) == []  # Yemen-like ground, far from Fiji
    assert [m["id"] for m in pack._area_packs((-18.0, 179.5, -17.0, 180.0))] == ["fijiland"]
    assert [m["id"] for m in pack._area_packs((-18.0, -179.9, -17.0, -179.5))] == ["fijiland"]


def test_a_kept_pack_is_removed_on_a_press_and_never_while_it_downloads(geofabrik):
    pack.check(AREA)
    pack.start("testland/west")
    assert pack.wait_idle(10)
    removed = pack.remove("testland/west")
    assert removed["state"] == "none" and removed["freed_mb"] >= 0 and pack.kept("testland/west") is None
    assert not (pack.packs_dir() / "testland--west").exists()
    geofabrik.gate = threading.Event()
    pack.start("otherland")
    with pytest.raises(pack.Refused, match="downloading"):
        pack.remove("otherland")
    pack.cancel("otherland")
    geofabrik.gate.set()
    assert pack.wait_idle(10)


def test_the_sweep_clears_leftovers_and_holds_the_packs_under_their_budget(geofabrik):
    import os

    pack.check(AREA)
    for ident in ("testland/west", "otherland"):
        pack.start(ident)
        assert pack.wait_idle(10)
    older = pack.packs_dir() / "testland--west" / "pack.json"
    meta = json.loads(older.read_text())
    older.write_text(json.dumps({**meta, "downloaded_at": meta["downloaded_at"] - 86400}))
    stale = pack.packs_dir() / ".staging-x-1234"
    stale.mkdir()
    (stale / "half.osm.pbf").write_bytes(b"x" * 10)
    os.utime(stale, (0, 0))
    fresh = pack.packs_dir() / ".staging-y-5678"
    fresh.mkdir()  # a download running now: left alone
    (pack.packs_dir() / ".trash-old-abcd").mkdir()
    freed = pack.sweep(budget=1)
    assert freed > 0
    assert not stale.exists() and fresh.exists() and not (pack.packs_dir() / ".trash-old-abcd").exists()
    assert pack.kept("testland/west") is None  # the oldest downloaded went first
    assert pack.kept("otherland") is not None  # the newest is always kept
    assert pack.sweep() == 0  # under the real budget: nothing more goes


def test_opening_the_workspace_sweeps_the_packs(tmp_workspace, monkeypatch):
    from azimut import workspace

    swept = threading.Event()
    monkeypatch.setattr(pack, "sweep", lambda: swept.set())
    workspace.open_workspace()
    assert swept.wait(5)


def _crafted(tmp_path: Path, block: bytes) -> Path:
    header = mvt._field(4, b"OsmSchema-V0.6") + mvt._field(4, b"DenseNodes")
    path = tmp_path / "bad.osm.pbf"
    path.write_bytes(_blob(b"OSMHeader", header) + _blob(b"OSMData", block))
    return path


def test_bytes_that_do_not_decode_are_refused_as_such(tmp_path):
    table = mvt._field(1, mvt._field(1, b"") + mvt._field(1, b"k") + mvt._field(1, b"v"))
    dense = mvt._field(1, mvt._varint(_zz(1))) + mvt._field(8, mvt._varint(_zz(int(13.6 * 1e7)))) \
        + mvt._field(9, mvt._varint(_zz(int(44.0 * 1e7))))
    box = (13.5, 43.9, 13.7, 44.1)
    cut_way = table + mvt._field(2, mvt._field(2, dense)) + _varint_field(17, 100) + mvt._field(2, mvt._field(3, b"\x08"))
    huge_offset = table + mvt._field(2, mvt._field(2, dense)) + mvt._varint(19 << 3) + b"\xff" * 9 + b"\x7f"
    huge_grain = table + mvt._field(2, mvt._field(2, dense)) + _varint_field(17, 2**62)
    for block in (cut_way, huge_offset, huge_grain):
        with pytest.raises(osmpbf.PbfError):
            osmpbf.read(_crafted(tmp_path, block), box, 0.01, keep=lambda tags: tags, most=100, nodes_most=100,
                        refs_most=100)


def test_a_box_too_dense_stops_the_reading(tmp_path):
    path = little_world(tmp_path / "w.osm.pbf")
    with pytest.raises(osmpbf.TooDense):
        osmpbf.read(path, BOX, 0.001, keep=pack._sift, most=1000, nodes_most=3, refs_most=1000)


def test_a_multipolygon_s_outer_ring_is_an_area(tmp_path):
    path = little_world(tmp_path / "w.osm.pbf")
    found = pack.index_area([("testland", path)], BOX)
    quarry = found.holding("landuse=quarry")
    assert len(quarry) == 1 and found.kind[quarry[0]] == 2
    assert len(found.points_of(int(quarry[0]))) == 5
    assert len(found.holding("type=multipolygon")) == 0 and quarry[0] in found.holding("name=Old pit")
    assert osmpbf.join_rings([np.array([1, 2, 3]), np.array([1, 4, 3])]) != []
    assert osmpbf.join_rings([np.array([1, 2]), np.array([3, 4])]) == []


@pytest.fixture()
def area_and_list(geofabrik, monkeypatch):
    """The made-up world loaded, Geofabrik's list read, no pack yet."""
    data.forget()
    t.forget()
    features.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    pack.check(AREA)
    prepared, stack = world.built()
    yield prepared, stack
    data.forget()
    t.forget()
    features.forget()


def test_the_map_answers_anew_once_a_pack_is_read(area_and_list):
    prepared, stack = area_and_list
    before = features.features(prepared, stack, tag="man_made=mast")
    assert before["count"] == 0 and before["note"].startswith("Masts aren't in the map tiles")
    pack.start("testland/west")
    assert pack.wait_idle(10)
    reading = features.features(prepared, stack, tag="man_made=mast")
    assert reading["note"].startswith("The West Testland pack is being read") or reading["count"] == 1
    assert pack.wait_idle(10)
    after = features.features(prepared, stack, tag="man_made=mast")
    assert after["count"] == 1 and after["note"] == ""


def test_a_reading_that_fails_is_said_and_tried_again_on_the_next_press(area_and_list, monkeypatch):
    prepared, stack = area_and_list
    pack.start("testland/west")
    assert pack.wait_idle(10)
    real = pack.read_area
    calls = []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OSError("the disk went away")
        return real(*args, **kwargs)

    monkeypatch.setattr(pack, "read_area", flaky)
    assert pack.area_state(prepared)["state"] == "reading"
    assert pack.wait_idle(10)
    failed = pack.area_state(prepared)
    assert failed["state"] == "failed" and failed["reason"] == "The West Testland pack could not be read just now."
    assert pack.area_state(prepared)["state"] == "failed"  # a listing does not try again on its own
    shown = features.features(prepared, stack, tag="man_made=mast")  # a press does
    assert "has them" not in shown["note"]
    assert pack.wait_idle(10)
    assert pack.area_state(prepared)["state"] == "ready" and len(calls) == 2
    assert features.features(prepared, stack, tag="man_made=mast")["count"] == 1


def test_a_pack_that_does_not_read_ends_its_reading_with_a_reason(area_and_list):
    prepared, stack = area_and_list
    pack.start("testland/west")
    assert pack.wait_idle(10)
    kept = pack.kept("testland/west")
    kept["path"].write_bytes(kept["path"].read_bytes()[:40] + b"\x00" * 40)
    pack.area_state(prepared)
    assert pack.wait_idle(10)
    failed = pack.area_state(prepared)
    assert failed["state"] == "failed" and "download it again" in failed["reason"]
    shown = features.features(prepared, stack, tag="man_made=mast")
    assert shown["count"] == 0 and "download it again" in shown["note"]


def test_a_kept_reading_that_does_not_read_is_read_again(area_with_pack):
    prepared, stack = area_with_pack
    pack.area_state(prepared)
    assert pack.wait_idle(10)
    saved = [path for path in pack._index_dir().glob("*.npz") if not path.name.endswith(".osm.npz")]
    assert len(saved) == 1
    saved[0].write_bytes(saved[0].read_bytes()[:30])
    pack._indexes.clear()
    assert pack.area_state(prepared)["state"] == "reading"  # thrown away and read again, never a 500
    assert pack.wait_idle(10) and pack.area_state(prepared)["state"] == "ready"


def test_the_map_makes_only_the_features_it_shows(area_with_pack, monkeypatch):
    prepared, stack = area_with_pack
    made = []
    real = features._feature

    def counted(geometry, properties):
        made.append(1)
        return real(geometry, properties)

    monkeypatch.setattr(features, "_feature", counted)
    monkeypatch.setattr(features, "FEATURES_MAX", 1)
    roads = features.features(prepared, stack, kind="road")
    assert roads["count"] >= 2 and roads["truncated"] and len(roads["features"]) == 1 and len(made) == 1
