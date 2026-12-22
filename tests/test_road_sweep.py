"""The road sweep (engine/landmarks/sweep.py, roadbook.py, api/landmarks_sweep.py): a small country pack written
here, the terrain and the land cover made up, and never the network."""

from __future__ import annotations

import hashlib
import json
import math
import time

import numpy as np
import pytest

from azimut import jobs
from azimut.engine import terrain
from azimut.engine.landmarks import data, osmpbf, pack, roadbook, sweep
from azimut.engine.landmarks import grid as g
from fakerelief import Peak, Relief
from pbffixture import write_pbf

MIDDLE = (13.60, 44.00)
HALF = 6_000.0


def at(x: float, y: float) -> tuple[float, float]:
    lat, lon = g.from_local(*MIDDLE, np.array(x), np.array(y))
    return float(lat), float(lon)


AREA = [at(-HALF, -HALF), at(HALF, -HALF), at(HALF, HALF), at(-HALF, HALF)]


class World:
    """A straight gravel track in the west with a village and a stream, a winding dirt track in the east on
    a wooded hill with a few houses and a mast, an asphalt road along the south."""

    def __init__(self) -> None:
        self.nodes: list[tuple[int, float, float, dict[str, str]]] = []
        self.ways: list[tuple[int, list[int], dict[str, str]]] = []

    def node(self, x: float, y: float, tags: dict[str, str] | None = None) -> int:
        ident = len(self.nodes) + 1
        self.nodes.append((ident, *at(x, y), tags or {}))
        return ident

    def way(self, points: list[tuple[float, float]], tags: dict[str, str]) -> None:
        self.ways.append((10_000 + len(self.ways), [self.node(x, y) for x, y in points], tags))

    def house(self, x: float, y: float) -> None:
        corners = [self.node(x + dx, y + dy) for dx, dy in ((-5, -5), (5, -5), (5, 5), (-5, 5))]
        self.ways.append((10_000 + len(self.ways), [*corners, corners[0]], {"building": "yes"}))


def little_country(path):
    world = World()
    world.way([(-3_000.0, y) for y in np.arange(-5_000, 5_001, 100)], {"highway": "track", "surface": "gravel"})
    world.way([(2_000 + 90 * math.sin(y / 45), y) for y in np.arange(-5_000, 5_001, 20)],
              {"highway": "track", "tracktype": "grade4"})
    world.way([(x, -5_500.0) for x in np.arange(-5_800, 5_801, 200)], {"highway": "primary", "surface": "asphalt"})
    world.way([(-3_000.0, -100.0), (-3_000.0, -101.0)], {"highway": "footway"})
    for k in range(40):
        world.house(-3_060 + 15 * (k % 8), 1_400 + 15 * (k // 8))
    for k in range(6):
        world.house(2_150 + 20 * k, 3_000)
    world.way([(x, 0.0) for x in np.arange(-4_000, -1_999, 100)], {"waterway": "stream"})
    world.node(2_200, 3_050, {"man_made": "mast"})
    write_pbf(path, world.nodes, world.ways)
    return path


@pytest.fixture()
def country(tmp_workspace, monkeypatch):
    """The little country kept as Geofabrik's pack would be, its outline round the area."""
    folder = pack._folder("little")
    folder.mkdir(parents=True)
    path = little_country(folder / f"{folder.name}.osm.pbf")
    wide = [at(-20_000, -20_000), at(20_000, -20_000), at(20_000, 20_000), at(-20_000, 20_000)]
    (folder / "pack.json").write_text(json.dumps({
        "id": "little", "name": "Little", "md5": hashlib.md5(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size,
        "data_date": 1.79e9, "outline": [[[[lon, lat] for lat, lon in [*wide, wide[0]]]]],
    }))
    monkeypatch.setattr(pack, "check", _no_network)
    monkeypatch.setattr(terrain, "tile", _no_network)
    monkeypatch.setattr(data, "_range_reader", _no_network)
    monkeypatch.setattr(data, "_read_job", lambda job, reading: data._Got(job, error="not on the disk", not_kept=True))
    terrain.forget_decoded()
    yield pack.kept("little")
    terrain.forget_decoded()


def _no_network(*args, **kwargs):
    raise AssertionError("the sweep reached the network unasked")


@pytest.fixture()
def lands(country, monkeypatch):
    """A wooded hill under the winding track, fields elsewhere, Overture's houses beside it: the sweep's
    downloads, served here."""
    hill = Peak(*at(2_300, 3_000), height=350.0, radius=900.0)
    monkeypatch.setattr(terrain, "tile", Relief(peaks=(hill,), plain=200.0, ripple=0.5))
    monkeypatch.setattr(pack, "check", lambda area: pack.lookup(area))

    def cover(box, download, files, counted):
        per = sweep.WC_PER_DEGREE
        r0, r1 = math.floor((90 - box[2]) * per), math.ceil((90 - box[0]) * per)
        c0, c1 = math.floor((box[1] + 180) * per), math.ceil((box[3] + 180) * per)
        lons = (np.arange(c0, c1) + 0.5) / per - 180
        trees = lons > at(500, 0)[1]
        return np.repeat(np.where(trees, 10, 40)[None].astype(np.uint8), r1 - r0, axis=0), r0, c0, 0

    monkeypatch.setattr(sweep, "_worldcover", cover)

    def overture(job, reading):
        lat, lon = at(2_150, 3_020)
        ring = np.array([[lon, lat], [lon + 1e-4, lat], [lon + 1e-4, lat + 1e-4], [lon, lat + 1e-4]])
        points = np.concatenate([ring + [2e-4 * k, 0] for k in range(7)])
        packed = (points, np.full(7, 4, dtype=np.int32), np.ones(7, dtype=np.int32), np.full((7, 3), np.nan, dtype=np.float32))
        return data._Got(job, packed)

    monkeypatch.setattr(data, "_read_job", overture)
    return country


WINDING = {"road": {"shape": "winding", "surface": "unpaved"}, "relief": {"kind": "hills"}, "trees": "dense",
           "buildings": {"min": 4, "max": 12, "within_m": 150}}


def _run(scene, download=True, limit=10):
    return sweep.run(AREA, sweep.Scene.of(scene), limit, download, lambda progress: None, lambda: False)


# -- the road book ---------------------------------------------------------------------------------


def test_a_pack_is_read_once_into_its_roads_water_and_houses(country):
    book = roadbook.book(country)
    (part,) = book.parts
    kinds = [roadbook.CLASSES[k] for k in part["kind"]]
    assert sorted(kinds) == ["primary", "track", "track"]  # the footway is no road a camera follows
    surfaces = {roadbook.SURFACES[s] for s in part["surface"]}
    assert surfaces == {"surface=gravel", "tracktype=grade4", "surface=asphalt"}
    assert len(part["houses"]) == 46 and len(part["water"]) == 1
    assert roadbook.is_read(country)
    # read again from the disk, not the pack
    again = roadbook.book(country)
    assert np.array_equal(np.asarray(again.parts[0]["points"]), np.asarray(part["points"]))


def test_a_book_read_in_several_passes_holds_the_same(country, monkeypatch):
    # read out and let go: Windows deletes no file still mapped
    ways = sorted(roadbook.book(country).parts[0]["way"].tolist())
    roadbook._book_path(country).unlink()
    monkeypatch.setattr(roadbook, "REFS_BATCH", 50)
    split = roadbook.book(country)
    assert len(split.parts) > 1
    roads = roadbook.roads_in([split], sweep._box(AREA))
    assert sorted(roads.way.tolist()) == ways
    assert sum(len(p["houses"]) for p in split.parts) == 46


def test_two_readings_of_one_pack_at_once_both_end_on_its_book(country, monkeypatch):
    """Windows moves nothing over a file the other reading holds open: the second takes the first's."""
    replace, finished = roadbook.os.replace, []

    def held(source, target):
        if finished:
            raise PermissionError(13, "used by another process")
        replace(source, target)
        finished.append(target)

    monkeypatch.setattr(roadbook.os, "replace", held)
    first = roadbook.book(country)
    monkeypatch.setattr(roadbook, "_open", lambda path, real=roadbook._open, asked=[]: asked.append(path) or (real(path) if len(asked) > 1 else None))
    assert roadbook.book(country).parts[0]["way"].tolist() == first.parts[0]["way"].tolist()
    assert [path.suffix for path in roadbook._folder().iterdir()] == [".roads"]


def test_a_book_that_does_not_read_is_read_again_and_a_stop_leaves_none(country):
    roadbook.book(country)
    roadbook._book_path(country).write_bytes(b"AZROADS1 cut short")
    assert len(roadbook.book(country).parts[0]["way"]) == 3
    roadbook._book_path(country).unlink()
    with pytest.raises(InterruptedError):
        roadbook.book(country, cancelled=lambda: True)
    assert not roadbook.is_read(country)


def test_the_things_a_scene_names_are_read_by_their_tag(country):
    found = roadbook.things(country, ["man_made=mast", "power=tower"])
    assert len(found["man_made=mast"].parts[0]["start"]) - 1 == 1
    assert len(found["power=tower"].parts[0]["start"]) - 1 == 0


def test_a_file_s_blocks_are_found_by_kind(tmp_path):
    blocks = osmpbf.Blocks(little_country(tmp_path / "x.osm.pbf"))
    assert [len(blocks.span(kind)) for kind in (osmpbf.NODES, osmpbf.WAYS, osmpbf.RELATIONS)] == [1, 1, 0]


# -- reading a road ---------------------------------------------------------------------------------


def _roads(*lines):
    points = [np.round(np.array([at(x, y) for x, y in line]) * 1e7).astype(np.int32) for line in lines]
    start = np.concatenate([[0], np.cumsum([len(p) for p in points])])
    count = len(lines)
    return roadbook.Roads(np.arange(count), np.zeros(count, dtype=np.uint8), np.zeros(count, dtype=np.uint8),
                          np.zeros((count, 2), dtype=np.int64), start, np.concatenate(points))


def test_a_piece_s_bends_and_bearing_are_read_off_its_road():
    straight = [(x, 0.5 * x) for x in np.arange(0, 2_001, 50)]
    winding = [(4_000 + 60 * math.sin(y / 30), y) for y in np.arange(0, 2_001, 10)]
    found = sweep.pieces(_roads(straight, winding), *MIDDLE, 300.0)
    first = found.x < 3_000
    assert np.all(found.sinuosity[first] < 1.01) and np.all(found.turning[first] < 1)
    assert np.allclose(found.bearing[first], math.degrees(math.atan2(1, 0.5)), atol=0.5)
    middle = ~first & (found.y > 300) & (found.y < 1_700)
    assert np.all(found.sinuosity[middle] > sweep.WINDING_OVER)
    # a place every SPACING_M along each road
    assert first.sum() == pytest.approx(math.hypot(2_000, 1_000) / sweep.SPACING_M, abs=2)


# -- the sweep -------------------------------------------------------------------------------------


def test_the_winding_track_on_the_wooded_hill_comes_first(lands):
    found = _run(WINDING)
    best = found["candidates"][0]
    x, y = g.local(*MIDDLE, np.array(best["lat"]), np.array(best["lon"]))
    assert abs(float(x) - 2_000) < 200
    assert best["against"] == [] and len(best["for"]) == 5
    assert best["score"] == pytest.approx(1.0)
    assert {"lat", "lon", "road_bearing_deg", "road", "score", "for", "against", "unknown", "elevation_m"} <= set(best)
    assert len(best["road"]) >= 5 and best["road_class"] == "track"
    # the asphalt road and the straight track are ranked under it, said why
    for other in found["candidates"]:
        ox, oy = g.local(*MIDDLE, np.array(other["lat"]), np.array(other["lon"]))
        if abs(float(ox) + 3_000) < 50:
            assert any(line.startswith("shape") for line in other["against"])
        if abs(float(oy) + 5_500) < 50:
            assert any(line.startswith("surface: asphalt") for line in other["against"])
    # neighbours on the same bend do not fill the list
    spots = [g.local(*MIDDLE, np.array(c["lat"]), np.array(c["lon"])) for c in found["candidates"]]
    assert min(math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))
               for i, a in enumerate(spots) for b in spots[i + 1:]) >= sweep.APART_M - 1
    scores = [c["score"] for c in found["candidates"]]
    assert scores == sorted(scores, reverse=True)
    assert found["coverage"]["roads"]["packs"][0]["id"] == "little"
    assert found["coverage"]["buildings"]["overture"]["read"]


def test_what_the_map_lacks_is_unknown_and_what_it_holds_counts(lands):
    found = _run({"road": {"shape": "winding"}, "water": {"within_m": 300}, "things": [{"tag": "man_made=mast", "within_m": 300}],
                  "buildings": {"min": 1, "max": 3, "within_m": 150}}, limit=60)
    for one in found["candidates"]:
        # no stream runs near the winding track: never against it
        assert not any(line.startswith("water") for line in one["against"])
        assert not any(line.startswith("man_made=mast") for line in one["against"])
    near_mast = [one for one in found["candidates"] if any("man_made=mast: " in line and "away" in line for line in one["for"])]
    assert near_mast, [one["for"] + one["against"] for one in found["candidates"]][:8]
    # buildings: more than the scene says count against, fewer are unknown (the map may lack them)
    for one in found["candidates"]:
        for state, lines in (("against", one["against"]), ("unknown", one["unknown"]), ("for", one["for"])):
            for line in lines:
                if line.startswith("buildings: "):
                    count = int(line.split()[1])
                    assert state == ("against" if count > 3 else "for" if count >= 1 else "unknown"), line



def test_without_download_nothing_is_fetched_and_the_sweep_says_what_it_lacked(country):
    found = _run(WINDING, download=False)
    assert found["candidates"]
    best = found["candidates"][0]
    assert any(line.startswith("relief: the terrain was not read") for line in best["unknown"])
    assert any(line.startswith("trees: WorldCover was not read") for line in best["unknown"])
    assert "elevation_m" not in best
    coverage = found["coverage"]
    assert coverage["terrain"]["tiles_missing"] > 0 and coverage["thin"]
    assert coverage["buildings"]["overture"] == {"tiles": coverage["buildings"]["overture"]["tiles"],
                                                 "missing": coverage["buildings"]["overture"]["tiles"], "read": False}


def test_an_area_no_pack_covers_is_refused(country):
    far = [(10.0, 30.0), (10.0, 30.5), (10.5, 30.5), (10.5, 30.0)]
    with pytest.raises(sweep.Refused, match="No OpenStreetMap pack"):
        sweep.run(far, sweep.Scene.of(WINDING), 5, False, lambda p: None, lambda: False)
    said = sweep.estimate(far, sweep.Scene.of(WINDING), 5)
    assert said["refused"] and said["download_mb"] > 0


@pytest.mark.parametrize(("area", "why"), [
    ([(0.0, 0.0), (0.0, 0.001), (0.001, 0.001)], "too small"),
    ([(10.0, 10.0), (10.0, 15.0), (15.0, 15.0), (15.0, 10.0)], "km² at the most"),
    ([(10.0, 179.0), (10.0, -179.0), (11.0, -179.0), (11.0, 179.0)], "antimeridian"),
])
def test_an_area_out_of_bounds_is_refused(area, why):
    with pytest.raises(sweep.Refused, match=why):
        sweep.check_area(area)


def test_the_estimate_says_what_is_on_the_disk_and_what_a_download_brings(country):
    said = sweep.estimate(AREA, sweep.Scene.of(WINDING), 20)
    assert said["refused"] is None
    assert said["packs"][0]["on_disk"] and not said["packs"][0]["read"]
    assert said["terrain"]["tiles"] > 0 and said["terrain"]["on_disk"] == 0
    assert said["trees"]["blocks"] > 0 and said["buildings"]["overture_tiles_at_most"] == 40
    assert said["download_mb"] > 0 and "tiles.mapterhorn.com" in said["hosts"]
    roadbook.book(country)
    assert sweep.estimate(AREA, sweep.Scene.of(WINDING), 20)["packs"][0]["read"]


def test_the_estimate_counts_the_terrain_only_where_the_sweep_reads_it(country, monkeypatch):
    """A chunk with no road is never read: counted, its terrain stood as a download the sweep never makes, so a
    program was told to fetch something after every sweep that had fetched all it needed."""
    wide = [at(-19_000, -19_000), at(19_000, -19_000), at(19_000, 19_000), at(-19_000, 19_000)]
    scene = sweep.Scene.of({"road": {"shape": "winding"}, "relief": {"kind": "hills"}})
    before = sweep.estimate(wide, scene, 5)["terrain"]["tiles"]
    roadbook.book(country)
    read_boxes = []
    real = sweep._relief

    def relief(box, *args, **kwargs):
        read_boxes.append(box)
        return real(box, *args, **kwargs)

    monkeypatch.setattr(sweep, "_relief", relief)
    sweep.run(wide, scene, 5, False, lambda progress: None, lambda: False)
    asked = {key for box in read_boxes for key in sweep._terrain_keys(box)}
    said = sweep.estimate(wide, scene, 5)
    assert len(sweep.chunks(wide)) > len(read_boxes) > 0, "the area holds chunks with no road"
    assert said["terrain"]["tiles"] == len(asked) < before


def test_worldcover_s_blocks_kept_are_laid_on_one_raster(tmp_workspace):
    box = (13.55, 43.95, 13.65, 44.05)
    keys = sweep._wc_keys(box)
    for name, row, column in keys:
        path = sweep._wc_path(name, row, column)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, c=np.full((data.WORLDCOVER_BLOCK, data.WORLDCOVER_BLOCK), 10 + column, dtype=np.uint8))
    raster, _r0, _c0, missing = sweep._worldcover(box, False, {}, [0])
    assert missing == 0 and raster.shape[0] > 300 and (raster > 0).all()
    keys_missing = sweep._worldcover((20.0, 20.0, 20.1, 20.1), False, {}, [0])[3]
    assert keys_missing > 0


# -- the routes ----------------------------------------------------------------------------------


def _wait(client, started, timeout=120):
    deadline = time.monotonic() + timeout
    while True:
        said = client.get(f"/api/landmarks/sweep/{started['id']}").json()
        if said["status"] != "running" or time.monotonic() > deadline:
            return said
        time.sleep(0.1)


def test_the_routes_run_a_sweep_and_hold_their_bounds(client, lands, monkeypatch):
    body = {"area": [list(p) for p in AREA], "scene": WINDING, "limit": 5, "download": True}
    assert client.post("/api/landmarks/sweep/estimate", json=body).json()["refused"] is None
    started = client.post("/api/landmarks/sweep", json=body).json()
    assert started["status"] == "running"
    done = _wait(client, started)
    assert done["status"] == "done", done
    assert len(done["candidates"]) <= 5 and done["coverage"]["roads"]["places_read"] > 0
    assert client.get("/api/landmarks/sweep/0123456789ab").status_code == 404
    assert client.get("/api/landmarks/sweep/nope").status_code == 422

    def refused(change):
        return client.post("/api/landmarks/sweep", json={**body, **change}).status_code == 422

    assert refused({"scene": {}})
    assert refused({"scene": {"trees": "any"}})
    assert refused({"limit": 301})
    assert refused({"area": [[10, 10], [10, 15], [15, 15], [15, 10]]})
    assert refused({"area": [[95, 0], [0, 1], [1, 1]]})
    assert refused({"scene": {"things": [{"tag": "not a tag", "within_m": 100}]}})
    assert refused({"scene": {"buildings": {"min": 5, "max": 2}}})
    assert refused({"scene": {"things": [{"tag": "building=*", "within_m": 100}]}})
    assert refused({"download": {}})
    with jobs.heavy("a skyline rank"):
        busy = client.post("/api/landmarks/sweep", json=body)
    assert busy.status_code == 409 and "skyline rank is running" in busy.json()["detail"]


def test_a_sweep_is_stopped_and_one_that_cannot_run_says_why(client, country, monkeypatch):
    read = roadbook.book

    def until_stopped(meta, told=lambda share: None, cancelled=lambda: False):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if cancelled():
                raise InterruptedError("cancelled")
            time.sleep(0.05)
        return read(meta, told, cancelled)  # never stopped: the sweep runs on, and the test fails below

    monkeypatch.setattr(roadbook, "book", until_stopped)
    body = {"area": [list(p) for p in AREA], "scene": WINDING, "limit": 5}
    started = client.post("/api/landmarks/sweep", json=body).json()
    client.post(f"/api/landmarks/sweep/{started['id']}/cancel")
    stopped = _wait(client, started)
    assert stopped["status"] == "cancelled" and "candidates" not in stopped
    monkeypatch.setattr(roadbook, "book", read)
    far = {**body, "area": [[10.0, 30.0], [10.0, 30.5], [10.5, 30.5], [10.5, 30.0]]}
    failed = _wait(client, client.post("/api/landmarks/sweep", json=far).json())
    assert failed["status"] == "failed" and "No OpenStreetMap pack" in failed["message"]


# -- the packs a sweep needs ---------------------------------------------------------------------


def _box_ring(south, west, north, east):
    return [[[west, south], [east, south], [east, north], [west, north], [west, south]]]


def _middle_lon():
    return at(0, 0)[1]


SIZES = {"westland/hills": 2_000_000, "westland": 5_000_000, "eastland": 3_000_000, "twinlands": 1_000_000}


def europe_list():
    """Geofabrik's list as it is shaped: a continent, two countries meeting in the middle of the area, a region of
    the first, and an extract spanning both (as Alps or DACH do), the smallest of all."""
    south, west = at(-20_000, -20_000)
    north, east = at(20_000, 20_000)
    middle = _middle_lon()

    def region(ident, name, parent, rings):
        return {"type": "Feature", "properties": {"id": ident, "name": name, "parent": parent,
                                                  "urls": {"pbf": f"https://{pack.HOST}/europe/{ident}-latest.osm.pbf"}},
                "geometry": {"type": "MultiPolygon", "coordinates": [rings]}}

    return json.dumps({"type": "FeatureCollection", "features": [
        region("europe", "Europe", None, _box_ring(south - 5, west - 5, north + 5, east + 5)),
        region("westland", "Westland", "europe", _box_ring(south, west, north, middle)),
        region("westland/hills", "Westland Hills", "westland", _box_ring(south, west, north, middle)),
        region("eastland", "Eastland", "europe", _box_ring(south, middle, north, east)),
        region("twinlands", "Twinlands", "europe", _box_ring(south, west, north, east)),
    ]}).encode()


class Europe:
    """A fake Geofabrik serving that list, each pack's size on a HEAD, its checksum and its bytes."""

    def __init__(self, body: bytes) -> None:
        self.body = body
        self.failing: set[str] = set()
        self.asked: list[str] = []

    def handler(self, request):
        import httpx

        path = request.url.path
        self.asked.append(f"{request.method} {path}")
        if path == "/index-v1.json":
            return httpx.Response(200, content=europe_list())
        for ident, size in SIZES.items():
            latest = f"/europe/{ident}-latest.osm.pbf"
            if path == latest + ".md5":
                return httpx.Response(200, text=f"{hashlib.md5(self.body).hexdigest()}  x.osm.pbf\n")
            if path == latest and request.method == "HEAD":
                if ident in self.failing:
                    return httpx.Response(500)
                return httpx.Response(200, headers={"content-length": str(size)})
            if path == latest:
                return httpx.Response(200, headers={"content-length": str(len(self.body))}, content=self.body)
        return httpx.Response(404)


@pytest.fixture()
def europe(tmp_workspace, monkeypatch, tmp_path):
    import httpx

    pack.forget()
    fake = Europe(little_country(tmp_path / "little.osm.pbf").read_bytes())
    monkeypatch.setattr(pack, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake.handler),
                                                              follow_redirects=False))
    monkeypatch.setattr(terrain, "tile", Relief(peaks=(), plain=200.0, ripple=0.5))
    monkeypatch.setattr(data, "_read_job", lambda job, reading: data._Got(job, error="not on the disk", not_kept=True))
    yield fake
    pack.forget()


def test_single_countries_come_before_an_extract_spanning_several_even_a_smaller_one(europe):
    said = sweep.estimate(AREA, sweep.Scene.of(WINDING), 5, check=True)
    assert said["packs_to_download"] == ["eastland", "westland/hills"]
    assert said["packs_unknown_size"] == [] and said["refused"] is not None  # nothing on the disk: name the packs
    assert "eastland" in said["refused"] and said["download_mb"] >= 5
    ok = sweep.estimate(AREA, sweep.Scene.of(WINDING), 5, {"packs": ["westland/hills", "eastland"]})
    assert ok["refused"] is None
    # from the disk alone the next time: nothing more is asked of Geofabrik
    asked = len(europe.asked)
    assert sweep.estimate(AREA, sweep.Scene.of(WINDING), 5)["packs_to_download"] == ["eastland", "westland/hills"]
    assert len(europe.asked) == asked


def test_no_choice_is_made_while_a_size_is_not_said(europe):
    europe.failing.add("eastland")
    said = sweep.estimate(AREA, sweep.Scene.of(WINDING), 5, check=True)
    assert said["packs_to_download"] == [] and said["packs_unknown_size"] == ["Eastland"]
    assert "did not say the size of Eastland" in said["refused"]
    with pytest.raises(sweep.Refused, match="did not say the size of Eastland"):
        _run(WINDING, download={"packs": ["eastland", "westland/hills"]})
    assert not any(line.startswith("GET /europe/") and line.endswith(".osm.pbf") for line in europe.asked)


def test_a_sweep_downloads_only_the_packs_named_and_refuses_another_choice(europe):
    with pytest.raises(sweep.Refused, match="needs are eastland, westland/hills, not twinlands"):
        _run(WINDING, download={"packs": ["twinlands"]})
    with pytest.raises(sweep.Refused, match="past the 1 MB allowed"):
        _run(WINDING, download={"max_mb": 1})
    assert not any(line.startswith("GET /europe/") and line.endswith(".osm.pbf") for line in europe.asked)
    found = _run(WINDING, download={"packs": ["eastland", "westland/hills"]})
    fetched = sorted(line for line in europe.asked if line.startswith("GET /europe/") and line.endswith(".osm.pbf"))
    assert fetched == ["GET /europe/eastland-latest.osm.pbf", "GET /europe/westland/hills-latest.osm.pbf"]
    assert {one["id"] for one in found["coverage"]["roads"]["packs"]} == {"eastland", "westland/hills"}
    assert found["candidates"] and found["coverage"]["packs_lacking"] == []
    # with the packs in, true fetches the terrain alone and never a pack
    again = _run(WINDING, download=True)
    assert again["candidates"]


def test_a_pack_meeting_only_the_area_s_box_is_not_read(country):
    folder = pack._folder("corner")
    folder.mkdir(parents=True)
    (folder / f"{folder.name}.osm.pbf").write_bytes(b"")
    corner = [at(4_000, -6_000), at(6_000, -6_000), at(6_000, -4_000), at(4_000, -4_000)]
    (folder / "pack.json").write_text(json.dumps({
        "id": "corner", "name": "Corner", "md5": "0" * 32,
        "outline": [[[[lon, lat] for lat, lon in [*corner, corner[0]]]]],
    }))
    triangle = [at(-6_000, -6_000), at(-6_000, 6_000), at(6_000, 6_000)]
    assert [meta["id"] for meta in pack._area_packs(sweep._box(triangle))] == ["corner", "little"]
    assert [meta["id"] for meta in sweep.area_packs(triangle)] == ["little"]


# -- the things a scene names, and the road books ---------------------------------------------------


def test_one_budget_holds_the_things_of_every_tag_and_a_key_alone_is_refused(country, monkeypatch):
    with pytest.raises(ValueError, match="not a key alone"):
        roadbook.things(country, ["highway=*"])
    with pytest.raises(sweep.Refused, match="not by a key alone"):
        _run({"things": [{"tag": "building=*", "within_m": 100}]}, download=False)
    monkeypatch.setattr(roadbook, "THINGS_MAX", 2)
    found = roadbook.things(country, ["man_made=mast", "highway=track", "waterway=stream"])
    held = {tag: len(kept.parts[0]["start"]) - 1 for tag, kept in found.items()}
    # the ways are read first: the two tracks take the budget, the stream and the mast find none left
    assert held == {"man_made=mast": 0, "highway=track": 2, "waterway=stream": 0}
    assert sorted(tag for tag, kept in found.items() if kept.about["cut"]) == ["man_made=mast", "waterway=stream"]


def test_the_sweep_says_which_tags_were_cut(lands, monkeypatch):
    monkeypatch.setattr(roadbook, "THINGS_MAX", 0)
    found = _run({"road": {"shape": "winding"}, "things": [{"tag": "man_made=mast", "within_m": 300}]})
    assert found["coverage"]["things"] == [{"tag": "man_made=mast", "things": 0, "cut": True}]


def test_a_book_in_use_is_touched_and_a_removed_or_replaced_pack_takes_its_book(country):
    import os

    kept = roadbook.book(country)
    path = roadbook._book_path(country)
    os.utime(path, (1_000_000, 1_000_000))
    del kept
    roadbook.book(country)
    assert path.stat().st_mtime > 1_000_000
    roadbook.things(country, ["man_made=mast"])
    older = roadbook._book_path({**country, "md5": "f" * 32})
    older.write_bytes(b"stale")
    roadbook.forget("little", keep_md5=country["md5"])
    assert not older.exists() and path.exists()
    pack.remove("little")
    assert not any(roadbook._folder().glob("little-*"))


# -- reading and ranking places ---------------------------------------------------------------------


def test_fewest_against_first_and_unknowns_never_lower_a_place():
    F, H, A, U = sweep.FOR, sweep.HALF, sweep.AGAINST, sweep.UNKNOWN
    unmapped = {"surface": H, "shape": U, "relief": F, "trees": F, "buildings": U, "water": U, "thing0": U}
    contradicted = {"surface": A, "shape": F, "relief": F, "trees": F, "buildings": F, "water": F, "thing0": F}
    first, second = (sweep.score_of({k: np.array([v]) for k, v in one.items()}, 7)[0] for one in (unmapped, contradicted))
    assert first > second
    # an unknown more or less changes nothing
    alike = dict(unmapped, shape=U)
    assert sweep.score_of({k: np.array([v]) for k, v in alike.items()}, 7)[0] == first


def test_flat_ground_is_no_ridge_slope_nor_valley():
    scene = sweep.Scene.of({"relief": {"on": "slope"}})
    places = sweep.Pieces(*(np.zeros(2) for _ in range(12)))
    n = {"relief_had": np.array([True, True]), "position": np.array([np.nan, 0.5]), "relief_m": np.array([3.0, 60.0])}
    states = sweep._states(scene, places, n)["on"]
    assert states.tolist() == [sweep.UNKNOWN, sweep.FOR]
    assert sweep._words("on", sweep.UNKNOWN, scene, n, 0).startswith("on flat ground")


def test_no_building_mapped_is_unknown_whatever_was_asked():
    states = sweep.buildings_state(np.array([0, 0, 3, 6]), (0, 5))
    assert states.tolist() == [sweep.UNKNOWN, sweep.UNKNOWN, sweep.FOR, sweep.AGAINST]
    assert sweep.buildings_state(np.array([0]), (0, 0)).tolist() == [sweep.UNKNOWN]


def test_an_area_is_measured_as_it_is_swept():
    square = [(44.0, 2.0), (44.0, 3.0), (45.0, 3.0), (45.0, 2.0)]
    assert sweep.area_km2(square) == pytest.approx(111.3 * 79.4, rel=0.02)
    # a bow tie's lobes add up, as the sweep reads them: the shoelace would subtract them
    from azimut.engine import finder

    bowtie = [(44.0, 2.0), (47.0, 6.0), (47.0, 2.0), (44.0, 8.5)]
    lat, lon = np.meshgrid(np.linspace(44, 47, 400), np.linspace(2, 8.5, 400))
    cell = (3 / 399 * 111.32) * (6.5 / 399 * 111.32 * math.cos(math.radians(45.5)))
    swept = finder.inside(bowtie, lat.ravel(), lon.ravel()).sum() * cell
    assert sweep.area_km2(bowtie) == pytest.approx(swept, rel=0.03)
    with pytest.raises(sweep.Refused, match="km² at the most"):
        sweep.check_area([(42.0, 2.0), (47.5, 8.0), (47.5, 2.0), (42.0, 9.5)])  # the shoelace says 36,000


def test_places_are_spread_apart_in_time_that_grows_with_them():
    rng = np.random.default_rng(0)
    x, y = rng.uniform(0, 30_000, 4_000), rng.uniform(0, 30_000, 4_000)
    order = np.arange(len(x))
    fast = sweep.spread(order, x, y, 300, 1_000.0)
    slow: list[int] = []
    for i in order.tolist():
        if all(math.hypot(x[i] - x[j], y[i] - y[j]) >= 1_000.0 for j in slow):
            slow.append(i)
            if len(slow) == 300:
                break
    assert fast == slow
    big = rng.uniform(0, 300_000, (2, 300_000))
    started = time.monotonic()
    sweep.spread(np.arange(300_000), big[0], big[1], 900, 1_000.0)
    assert time.monotonic() - started < 5


def test_only_the_road_inside_the_area_is_counted_and_a_piece_is_13_points(lands):
    strip = [at(-3_500, -2_000), at(-2_500, -2_000), at(-2_500, 2_000), at(-3_500, 2_000)]
    found = sweep.run(strip, sweep.Scene.of({"road": {"shape": "straight", "length_m": 2_000}}), 10, True,
                      lambda progress: None, lambda: False)
    assert found["coverage"]["roads"]["km"] == 4
    assert found["candidates"] and all(len(one["road"]) <= sweep.PIECE_POINTS for one in found["candidates"])
