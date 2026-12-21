"""Roads seen from space (engine/landmarks/mlroads.py): Meta's tiles read and cleaned, Microsoft's converted
country read from the disk, both laid on an area's map under OpenStreetMap and never against a place. Meta's
archive is served from recorded made-up tiles: no network."""

from __future__ import annotations

import json
import math
import shutil

import numpy as np
import pytest

import landmarksworld as world
from azimut.engine import mvt, tiles
from azimut.engine.landmarks import conflate, data, features, mlroads
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import score as sc

# a track Meta saw that the world's map lacks, east to west across the area
TRACK = [(13.6040, 44.0010), (13.6040, 44.0095)]
# Meta's copy of the world's primary road, 5 m east of it: the map holds it
COPY = [(13.5950, 44.005046), (13.6150, 44.005046)]
# a two-point fragment 20 m long
STUB = [(13.6070, 44.0070), (13.60718, 44.0070)]


def meta_tile(key: tuple[int, int, int], roads: list[tuple[list[tuple[float, float]], str]],
              copies: int = 1) -> bytes:
    layer = mvt.Layer(mlroads.LAYER)
    for points, highway in roads:
        tags = json.dumps({"highway": highway, "source": "maxar", "import": "yes"})
        geometry = world.line_geometry([world._px(lat, lon, key) for lat, lon in points])
        for _ in range(copies):
            layer.features.append((2, geometry, {"way_tags": tags}))
    return mvt.encode([layer])


def serve_meta(monkeypatch, roads=((TRACK, "track"), (COPY, "residential"))) -> list[tuple[int, int, int]]:
    asked: list[tuple[int, int, int]] = []

    def fetch(z: int, x: int, y: int) -> bytes:
        asked.append((z, x, y))
        return meta_tile((z, x, y), list(roads), copies=2)

    monkeypatch.setattr(mlroads, "fetch_meta", fetch)
    return asked


@pytest.fixture()
def served(tmp_workspace, monkeypatch):
    data.forget()
    features.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    asked = world.serve(monkeypatch)
    yield asked
    data.forget()
    features.forget()


def _key_of(lat: float, lon: float) -> tuple[int, int, int]:
    x, y = tiles.project(lat, lon, mlroads.ZOOM)
    return mlroads.ZOOM, int(x), int(y)


# -- Meta's tiles ---------------------------------------------------------------------------------


def test_meta_s_tile_reads_each_road_once_and_leaves_fragments_out():
    key = _key_of(*TRACK[0])
    body = meta_tile(key, [(TRACK, "track"), (STUB, "residential"), (COPY, "residential")], copies=3)
    roads, cut = mlroads.meta_roads(body, key)
    assert not cut
    tracks = [track for _lonlat, track in roads]
    assert tracks.count(True) == 1  # three copies of the track, read once
    assert len(roads) == 2  # the stub is a fragment
    lonlat, _ = next(r for r in roads if r[1])
    assert lonlat[:, 1].tolist() == pytest.approx([13.6040, 13.6040], abs=1e-5)


def test_a_road_past_its_tile_is_cut_at_the_edge():
    key = _key_of(*TRACK[0])
    south, west, north, east = mlroads._tile_box(key)
    long_road = [((south + north) / 2, west - 0.01), ((south + north) / 2, east + 0.01)]
    (lonlat, _), = mlroads.meta_roads(meta_tile(key, [(long_road, "track")]), key)[0]
    assert lonlat[0, 0] == pytest.approx(west, abs=1e-7) and lonlat[-1, 0] == pytest.approx(east, abs=1e-7)


def test_clipping_keeps_the_parts_inside_the_tile():
    parts = mlroads._clip(np.array([[-0.5, 0.5], [0.5, 0.5], [0.5, 1.5], [0.7, 0.5], [0.9, 0.5]]))
    assert [part.tolist() for part in parts] == [[[0.0, 0.5], [0.5, 0.5], [0.5, 1.0]],
                                                  [[0.6, 1.0], [0.7, 0.5], [0.9, 0.5]]]
    assert mlroads._clip(np.array([[1.2, 0.0], [1.5, 0.5]])) == []


def test_meta_s_archive_is_read_with_each_read_capped(monkeypatch):
    opened: list[dict] = []
    monkeypatch.setattr(mlroads.pmtiles, "Archive", lambda url, **kw: opened.append({"url": url, **kw}) or
                        type("A", (), {"tile": lambda self, z, x, y: None})())
    mlroads.forget()
    try:
        assert mlroads.fetch_meta(14, 1, 2) is None
        assert opened == [{"url": mlroads.ARCHIVE, "read": mlroads._capped_read}]
    finally:
        mlroads.forget()

    def asked(url: str, offset: int, length: int) -> bytes:
        return b"x" * length

    monkeypatch.setattr(mlroads.pmtiles, "_http_read", asked)
    assert mlroads._capped_read("u", 0, 100) == b"x" * 100

    def never(url: str, offset: int, length: int) -> bytes:
        raise AssertionError("the network was asked")

    monkeypatch.setattr(mlroads.pmtiles, "_http_read", never)
    with pytest.raises(mlroads.TooBig):  # a directory naming a tile past what one may weigh
        mlroads._capped_read("u", 0, mlroads.READ_MAX + 1)
    assert issubclass(mlroads.TooBig, mlroads.pmtiles.PMTilesUnavailable)  # one tile not read, said


def test_a_tile_gives_its_most_roads_and_no_more(monkeypatch):
    monkeypatch.setattr(mlroads, "TILE_ROADS_MAX", 3)
    key = _key_of(*TRACK[0])
    lat0, lon0 = TRACK[0]
    roads = [([(lat0 + 0.0005 * i, lon0), (lat0 + 0.0005 * i, lon0 + 0.005)], "track") for i in range(6)]
    kept, cut = mlroads.meta_roads(meta_tile(key, roads), key)
    assert len(kept) == 3 and cut
    assert mlroads.meta_roads(meta_tile(key, roads[:3]), key)[1] is False  # three, all given


def test_a_tile_holding_more_roads_than_it_gives_is_said(served, monkeypatch):
    serve_meta(monkeypatch)
    monkeypatch.setattr(mlroads, "TILE_ROADS_MAX", 1)
    prepared, _stack = world.built(("road",))
    assert f"{data.LABELS['meta']} (part of the area: too many in a tile)" in data.status(prepared)["missing"]


# -- Microsoft's converted country -------------------------------------------------------------------


def write_microsoft(country: str, roads: dict[int, list[tuple[float, float]]]) -> None:
    folder = mlroads.microsoft_root() / country
    lons = [lon for road in roads.values() for _lat, lon in road]
    lats = [lat for road in roads.values() for lat, _lon in road]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pack.json").write_text(json.dumps({"country": country, "bbox": [min(lons), min(lats), max(lons),
                                                  max(lats)]}))
    filed: dict[tuple[int, int], list[int]] = {}
    for ident, road in roads.items():
        for lat, lon in road:
            x, y = tiles.project(lat, lon, mlroads.MICROSOFT_ZOOM)
            filed.setdefault((int(x), int(y)), [])
            if ident not in filed[(int(x), int(y))]:
                filed[(int(x), int(y))].append(ident)
    for (x, y), ids in filed.items():
        path = folder / str(mlroads.MICROSOFT_ZOOM) / str(x) / f"{y}.npz"
        path.parent.mkdir(parents=True, exist_ok=True)
        lonlat = np.concatenate([np.rint(np.array(roads[i])[:, ::-1] * mlroads.DEGREES_SCALE) for i in ids])
        np.savez(path, ids=np.array(ids, dtype=np.int64), sizes=np.array([len(roads[i]) for i in ids], dtype=np.int32),
                 lonlat=lonlat.astype(np.int32))


def test_microsoft_s_country_is_read_from_the_disk(tmp_workspace):
    assert mlroads.microsoft_packs() == [] and mlroads.microsoft_keys((13.6, 44.0, 13.61, 44.01)) == []
    write_microsoft("YEM", {7: TRACK})
    keys = mlroads.microsoft_keys((13.6, 44.0, 13.61, 44.01))
    assert keys and all(key[0] == mlroads.MICROSOFT_ZOOM for key in keys)
    found = [road for key in keys for road in mlroads.read_microsoft(key)]
    assert {(country, ident) for country, ident, _ in found} == {("YEM", 7)}
    assert found[0][2][:, 1].tolist() == pytest.approx([13.6040, 13.6040], abs=1e-6)
    assert mlroads.microsoft_keys((40.0, 2.0, 40.1, 2.1)) == []  # no country there


# -- on the area's map ---------------------------------------------------------------------------------


def test_the_track_the_map_lacks_joins_the_roads_and_the_copy_goes(served, monkeypatch):
    asked = serve_meta(monkeypatch)
    prepared, stack = world.built(("road",))
    assert asked and all(key[0] == mlroads.ZOOM for key in asked)
    lines = stack.detected["road"]
    assert len(lines) == 1 and stack.detected_origin["road"] == [mlroads.META] and stack.detected_track["road"] == [True]
    lat, lon = stack.grid.latlon(lines[0][:, 0].astype(float), lines[0][:, 1].astype(float))
    assert np.allclose(lat, 13.6040, atol=1e-4)
    # drawn on the road layer under OpenStreetMap's, said by Meta, and absent from the map's own layer
    r, c = world.cell(stack, 13.6040, 44.0030)
    assert stack.presence["road"][r, c] > 0 and stack.origin["road"][r, c] == data.META_ORIGIN
    assert stack.mapped["road"][r, c] == 0
    r, c = world.cell(stack, 13.6040, world.ROAD[0][1])  # the crossing: OpenStreetMap's road there
    assert stack.origin["road"][r, c] == data.OSM
    assert mlroads.CREDITS[mlroads.META] in stack.credits
    said = data.status(prepared)["seen"]
    assert said.startswith("Roads seen from space: +") and "km that OpenStreetMap lacks (Meta about 2020)" in said


def test_switched_off_metas_roads_are_neither_asked_nor_searched_and_an_area_read_with_them_is_not_reused(served, monkeypatch, client):
    asked = serve_meta(monkeypatch)
    assert client.get("/api/settings").json()["landmarks_meta_roads"] is True
    before, _ = world.built(("road",))
    assert asked
    asked.clear()
    assert client.put("/api/settings/prefs", json={"landmarks_meta_roads": False}).json()["landmarks_meta_roads"] is False
    said = data.estimate(world.AREA, ("road",))
    assert "meta_roads" not in said["sources"] and said["cached"] == said["tiles"]  # the rest is on the disk already
    without, stack = world.built(("road",))
    assert without != before and not asked and not stack.detected.get("road")
    assert mlroads.CREDITS[mlroads.META] not in stack.credits and data.status(without)["seen"] == ""
    off = {kinds: data._plan(world.AREA, kinds) for kinds in (("road",), ("water",))}
    client.put("/api/settings/prefs", json={"landmarks_meta_roads": True})
    on = data._plan(world.AREA, ("road", "water"))
    assert not data._covers(on, off[("road",)])
    assert data._covers(on, off[("water",)])  # with no road clue, an area read with them is as good as any
    again, stack = world.built(("road",))
    assert again == before and stack.detected["road"]


def test_a_detected_road_never_changes_how_far_the_map_is_trusted(served, monkeypatch):
    _, plain = world.built(("road",))
    data.forget()
    shutil.rmtree(data.cache_dir() / "mlroads")  # the empty tiles the plain world kept
    serve_meta(monkeypatch)
    _, seen = world.built(("road",))
    assert np.array_equal(plain.known["road"], seen.known["road"])
    assert np.array_equal(plain.presence["road"], seen.mapped["road"])


def test_meta_s_tiles_are_kept_and_read_again_from_the_disk(served, monkeypatch):
    serve_meta(monkeypatch)
    prepared, first = world.built(("road",))
    data.forget()
    world.offline(monkeypatch)
    again = data.prepare(world.AREA, ["road"])
    assert data.wait_idle() and data.stack(again) is not None
    assert len(data.stack(again).detected["road"]) == len(first.detected["road"])


def test_a_window_lays_the_detected_roads_again_from_the_disk(served, monkeypatch):
    serve_meta(monkeypatch)
    prepared, stack = world.built(("road",))
    south, west = 13.6020, 44.0010
    laid = data.window(prepared, (south, west, south + 0.004, west + 0.006), 10.0)
    assert laid is not None and laid.detected.get("road") and laid.mapped.get("road") is not None


def test_meta_out_of_reach_is_said_and_the_rest_is_read(served, monkeypatch):
    def down(z: int, x: int, y: int) -> bytes:
        raise mlroads.pmtiles.PMTilesUnavailable("refused")

    monkeypatch.setattr(mlroads, "fetch_meta", down)
    prepared, stack = world.built(("road",))
    assert stack.detected == {} and stack.mapped == {}
    assert data.status(prepared)["missing"] == [data.LABELS["meta"]]


def test_roads_are_not_asked_of_meta_for_other_kinds(served, monkeypatch):
    asked = serve_meta(monkeypatch)
    world.built(("water", "rail"))
    assert asked == []


def test_microsoft_and_meta_seeing_the_same_track_make_one_road(served, monkeypatch):
    serve_meta(monkeypatch)
    write_microsoft("YEM", {3: [(13.60402, 44.0012), (13.60402, 44.0093)]})
    prepared, stack = world.built(("road",))
    assert stack.detected_origin["road"] == [conflate.BOTH]
    assert mlroads.CREDITS[mlroads.MICROSOFT] in stack.credits
    assert "Meta about 2020, Microsoft 2025" in data.status(prepared)["seen"]
    said = data.estimate(world.AREA, ["road"])["sources"]
    assert said["microsoft_roads"]["megabytes"] == 0.0 and said["microsoft_roads"]["cached"] == said["microsoft_roads"]["tiles"]


def test_a_road_clue_s_eye_shows_the_roads_seen_from_space_apart(served, monkeypatch):
    serve_meta(monkeypatch)
    prepared, stack = world.built(("road",))
    found = features.features(prepared, stack, kind="road")
    seen = [f for f in found["features"] if f["properties"].get("seen")]
    assert len(seen) == 1 and seen[0]["properties"]["origin"] == mlroads.META
    assert seen[0]["properties"]["class"] == "track"
    assert seen[0]["properties"]["source"] == mlroads.WHO[mlroads.META]
    assert any(not f["properties"].get("seen") for f in found["features"])  # the map's own roads too


def test_painting_weighs_one_detector_below_both_and_both_below_the_map():
    grid = g.Grid(0.0, 0.0, 25.0, -500.0, -500.0, 40, 40)
    presence = np.zeros(grid.shape, np.float32)
    origin = np.zeros(grid.shape, np.uint8)
    one = np.array([[-400.0, 100.0], [400.0, 100.0]])
    both = np.array([[-400.0, -100.0], [400.0, -100.0]])
    mlroads._paint(grid, presence, origin, one, mlroads.DETECTED_WIDTH_M * mlroads.WEIGHT[mlroads.META], 4)
    mlroads._paint(grid, presence, origin, both, mlroads.DETECTED_WIDTH_M * mlroads.WEIGHT[mlroads.BOTH], 4)
    r_one = int(grid.cell(np.array([0.0]), np.array([100.0]))[1][0])
    r_both = int(grid.cell(np.array([0.0]), np.array([-100.0]))[1][0])
    # a 25 m cell crossed straight: its length times the width over its area
    assert presence[r_one, 20] == pytest.approx(25 * 2.0 / 625, rel=1e-3)
    assert presence[r_both, 20] == pytest.approx(25 * 3.0 / 625, rel=1e-3)
    assert 25 * 3.0 / 625 < 25 * data.ROAD_WIDTH_M["track"] / 625
    origin[r_one, 5] = data.OSM
    mlroads._paint(grid, presence, origin, one, 2.0, 5)
    assert origin[r_one, 5] == data.OSM and origin[r_one, 6] == 4  # the lower code keeps its cell


def test_the_map_s_layer_is_capped_in_roads_and_in_points():
    grid = g.Grid(0.0, 0.0, 25.0, -500.0, -500.0, 40, 40)
    lines = [np.array([[10.0 * i, 0.0], [10.0 * i, 50.0], [10.0 * i, 100.0]], np.float32) for i in range(1, 6)]
    found = mlroads.geojson(grid, lines, [mlroads.META] * 5, [False] * 5, most=10, points_most=100)
    assert len(found["features"]) == 5 and found["count"] == 5 and not found["truncated"]
    by_points = mlroads.geojson(grid, lines, [mlroads.META] * 5, [False] * 5, most=10, points_most=7)
    assert len(by_points["features"]) == 2 and by_points["truncated"]  # the nearest two, 6 points
    by_lines = mlroads.geojson(grid, lines, [mlroads.META] * 5, [False] * 5, most=3, points_most=100)
    assert len(by_lines["features"]) == 3 and by_lines["truncated"]


def test_roads_left_out_for_their_number_are_said(served, monkeypatch):
    serve_meta(monkeypatch)
    monkeypatch.setattr(mlroads, "MAX_POINTS", 2)  # the track alone has two points: the copy is cut
    prepared, stack = world.built(("road",))
    assert "Roads seen from space (part of the area: too many to keep)" in data.status(prepared)["missing"]
    assert "Roads seen from space (part of the area: too many to keep)" in stack.missing


def test_an_area_too_big_for_meta_s_tiles_is_read_without_them_and_says_so(served, monkeypatch):
    asked = serve_meta(monkeypatch)
    monkeypatch.setattr(data, "MAX_TILES", {**data.MAX_TILES, "meta": 0})
    prepared, stack = world.built(("road",))
    assert asked == [] and stack.detected == {}
    assert f"{data.LABELS['meta']} (the area is too big for them)" in data.status(prepared)["missing"]


def test_microsoft_tiles_past_the_most_are_said(served, monkeypatch):
    write_microsoft("YEM", {3: [(13.60402, 44.0012), (13.60402, 44.0093)]})
    monkeypatch.setattr(data, "MAX_TILES", {**data.MAX_TILES, "microsoft": 0})
    prepared, _stack = world.built(("road",))
    assert f"{data.LABELS['microsoft']} (part of the area)" in data.status(prepared)["missing"]


def test_the_budgets_count_the_road_layer_kept_as_the_map_drew_it():
    roads = data._plan(world.AREA, ["road"])
    rail = data._plan(world.AREA, ["rail"])
    cells = roads.grid.width * roads.grid.height
    assert roads.nbytes - rail.nbytes == cells * data._CELL_BYTES_MAPPED


def test_what_the_detections_added_is_said_in_one_line():
    laid = mlroads.Laid(read_m={mlroads.META: 5000.0, mlroads.MICROSOFT: 0.0},
                        kept_m={mlroads.META: 412_300.0, mlroads.MICROSOFT: 0.0, mlroads.BOTH: 0.0})
    assert mlroads.said(laid) == "Roads seen from space: +412 km that OpenStreetMap lacks (Meta about 2020)."
    laid.kept_m = {mlroads.META: 0.0}
    assert mlroads.said(laid) == "Roads seen from space: none that OpenStreetMap lacks (Meta about 2020)."
    assert mlroads.said(mlroads.Laid(read_m={mlroads.META: 0.0})) == ""


# -- the search ------------------------------------------------------------------------------------------


def _scene(as_detected: bool) -> dict:
    """The planted scene, with a road nearer than c4's (in front of it) and one behind the camera where a clue
    says none: drawn by the map, or seen only from space. Read at the planted camera alone."""
    from test_landmarks_score import EYE, HEADING, Map, around, planted, toward

    m = Map()
    clues = planted(m)
    mapped = m.stack.presence["road"].copy()
    front = (toward(EYE, HEADING - 85, 80), toward(EYE, HEADING - 55, 80))  # nearer than c4 is looked for
    behind = (toward(EYE, HEADING + 160, 700), toward(EYE, HEADING + 200, 700))
    for p, q in (front, behind):
        m.line("road", p, q)
    clues.append(g.Clue("c6", "road", side="behind", band="mid", seen=False))
    if as_detected:
        m.stack.mapped["road"] = mapped
        m.stack.origin["road"][m.stack.presence["road"] > mapped] = data.META_ORIGIN
    return sc.score(m.stack, around(m, EYE), clues)["spots"][0]


def test_a_road_seen_from_space_never_counts_against_a_place():
    mapped, seen = _scene(False), _scene(True)
    assert seen["against"] == 0 and seen["matched"] == 6
    assert all(clue["ok"] for clue in seen["clues"])
    # drawn by the map, the same roads hide c4's and belie c6: the camera reads worse
    assert (mapped["against"], -mapped["matched"]) > (seen["against"], -seen["matched"])


def test_a_road_only_a_detector_saw_finds_a_clue_and_says_so():
    from test_landmarks_score import EYE, HEADING, Map, around, planted, toward

    m = Map()
    m.noise(seed=11)
    clues = planted(m)
    m.stack.mapped["road"] = m.stack.presence["road"].copy()
    p, q = toward(EYE, HEADING + 105, 700), toward(EYE, HEADING + 135, 700)
    m.line("road", p, q)
    m.stack.origin["road"][m.stack.presence["road"] > m.stack.mapped["road"]] = data.META_ORIGIN
    clues.append(g.Clue("c6", "road", bearing=120, slack=5, band="mid"))
    spot = sc.score(m.stack, around(m, EYE), clues)["spots"][0]
    assert spot["matched"] == 6 and spot["clues"][5]["ok"]
    assert spot["clues"][5]["origin"] == mlroads.SAID[mlroads.META]


def test_the_junctions_join_the_map_s_lines_and_the_detected_ones():
    stack = g.MapStack(g.Grid(0.0, 0.0, 25.0, -500.0, -500.0, 40, 40))
    stack.presence["road"] = np.zeros(stack.grid.shape, np.float32)
    stack.lines["road"] = [np.array([[-400.0, 0.0], [400.0, 0.0]], np.float32)]
    assert len(sc._crossings(stack, "road").x) == 0
    stack.detected["road"] = [np.array([[0.0, 0.0], [0.0, 300.0]], np.float32)]  # laid on the road: a T
    found = sc._crossings(stack, "road")
    assert len(found.x) == 1 and math.hypot(found.x[0], found.y[0]) < 3


# -- the map's layer ----------------------------------------------------------------------------------


def test_the_map_s_layer_gives_the_roads_seen_from_space_with_their_credits(client, monkeypatch):
    data.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    serve_meta(monkeypatch)
    try:
        assert client.get("/api/landmarks/seen/0123456789ab").status_code == 409
        prepared, _stack = world.built(("road",))
        answer = client.get(f"/api/landmarks/seen/{prepared}")
        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert body["count"] == 1 and not body["truncated"]
        feature = body["features"][0]
        assert feature["geometry"]["type"] == "LineString"
        assert feature["properties"] == {"origin": mlroads.META, "track": True}
        assert [round(lat, 3) for _lon, lat in feature["geometry"]["coordinates"][:1]] == [13.604]
        assert body["credits"] == [mlroads.CREDITS[mlroads.META]]
        assert set(body) == {"type", "features", "count", "truncated", "credits"}
        # the part of the area the map shows: the road meeting it, or none far off, counted all the same
        here = client.get(f"/api/landmarks/seen/{prepared}", params={"view": "13.6,44.0,13.61,44.01"}).json()
        assert here["in_view"] == 1 and len(here["features"]) == 1 and here["count"] == 1
        away = client.get(f"/api/landmarks/seen/{prepared}", params={"view": "10.0,40.0,10.01,40.01"}).json()
        assert away["in_view"] == 0 and away["features"] == [] and away["count"] == 1 and not away["truncated"]
        assert client.get(f"/api/landmarks/seen/{prepared}", params={"view": "1,2,3"}).status_code == 422
    finally:
        data.forget()
