"""The tags a clue may name past its kind (engine/landmarks/tags.py): the catalogue, what an area's tiles
hold, a tag laid on the grid, a tagged clue scored on its tag alone, and the things shown on the map
(engine/landmarks/features.py). No network: the made-up world serves every tile, and the real tiles of
Taiz are read only where a previous load left them on this machine."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np
import pytest

import landmarksworld as world
from azimut.engine import mvt, peaks
from azimut.engine.landmarks import data, explain, features, pack, score
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import tags as t

CHURCH = (13.6020, 44.0060)
TRACK = [(13.5990, 44.0015), (13.6110, 44.0015)]
WADI = [(13.6085, 43.9990), (13.6085, 44.0110)]
WATER_TOWER = (13.6030, 44.0020)
WIND = (13.6080, 44.0080)
POWER_LINE = [(13.5990, 44.0025), (13.6110, 44.0025)]


def tile(z: int, x: int, y: int) -> bytes:
    """The made-up world's tile, with a church, an unpaved track and a dry wadi besides."""
    key = (z, x, y)
    roads, waterways = mvt.Layer("transportation"), mvt.Layer("waterway")
    water, landcover = mvt.Layer("water"), mvt.Layer("landcover")
    buildings, poi = mvt.Layer("building"), mvt.Layer("poi")
    world._line(roads, world.ROAD, key, {"class": "primary", "surface": "paved"})
    world._line(roads, TRACK, key, {"class": "track", "surface": "unpaved"})
    world._line(waterways, world.RIVER, key, {"class": "river"})
    world._line(waterways, WADI, key, {"class": "stream", "intermittent": 1})
    world._box(water, world.LAKE, key, {"class": "lake"})
    world._box(landcover, world.WOOD, key, {"class": "wood", "subclass": "forest"})
    world._box(landcover, world.FARM, key, {"class": "farmland", "subclass": "farmland"})
    if z == data.DETAIL_ZOOM:
        world._box(buildings, world.HOUSE, key, {"render_height": 5})
        world._point(poi, *world.MOSQUE, key, {"class": "place_of_worship", "subclass": "muslim", "name": "Al-Nur"})
        world._point(poi, *CHURCH, key, {"class": "place_of_worship", "subclass": "christian"})
    return mvt.encode([roads, waterways, water, landcover, buildings, poi])


def base(z: int, x: int, y: int) -> bytes:
    key = (z, x, y)
    layer = mvt.Layer(data.BASE_LAYER)
    world._point(layer, *world.TOWER, key, {"subtype": "power", "class": "power_tower"})
    world._point(layer, *world.MOSQUE, key, {"subtype": "tower", "class": "minaret"})
    world._point(layer, *WATER_TOWER, key, {"subtype": "utility", "class": "water_tower"})
    world._point(layer, *WIND, key, {"subtype": "power", "class": "generator",
                                     "source_tags": json.dumps({"power": "generator", "generator:source": "wind"})})
    world._point(layer, *world.LAMP, key, {"subtype": "transportation", "class": "street_lamp"})
    world._line(layer, POWER_LINE, key, {"subtype": "power", "class": "power_line"})
    return mvt.encode([layer])


@pytest.fixture()
def served(tmp_workspace, monkeypatch):
    """The made-up world, with this module's tiles, on every source; nothing kept from another test."""
    data.forget()
    t.forget()
    features.forget()
    pack.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    monkeypatch.setattr(peaks, "fetch_vector_tile", lambda z, x, y: (tile(z, x, y), world.TEMPLATE))
    monkeypatch.setattr(data, "_base_fetch", base)
    yield
    data.forget()
    t.forget()
    features.forget()
    pack.forget()


def _metres(stack: g.MapStack, points: np.ndarray, lat: float, lon: float) -> float:
    x, y = stack.grid.xy(np.array(lat), np.array(lon))
    return float(np.min(np.hypot(points[:, 0] - x, points[:, 1] - y))) if len(points) else math.inf


# -- the catalogue ---------------------------------------------------------------------------


def test_the_catalogue_is_whole_and_says_each_tag_once():
    every = [*t.CATALOGUE, *pack.DICTIONARY]
    assert len({entry.tag for entry in every}) == len(every)
    assert len(t.CATALOGUE) >= 120
    for entry in every:
        assert t.valid(entry.tag), entry.tag
        assert entry.label and entry.label[0].isupper(), entry.tag
        assert entry.group in t.GROUPS, entry.tag
        assert entry.geometry in ("point", "line", "area"), entry.tag
        assert entry.reads_as in g.KINDS, entry.tag
        assert entry.kind is None or entry.kind == entry.reads_as, entry.tag
        assert not entry.trusted or entry.kind is not None, entry.tag
        assert entry.osm and entry.plural, entry.tag
        json.dumps(entry.json())
    for entry in t.CATALOGUE:
        assert entry.source in (t.TILES, t.OVERTURE) and entry.read is not None, entry.tag
        if entry.read.overture:
            held = data.BASE_THINGS if entry.geometry == "point" else data.BASE_LINES
            assert entry.read.classes and entry.read.classes <= held, entry.tag
        assert entry.reads_as not in g.POINT_KINDS or entry.geometry == "point", entry.tag
    for entry in pack.DICTIONARY:
        assert entry.source == t.PACK and entry.read is None and not entry.trusted, entry.tag
    listed = t.catalogue()
    assert listed["groups"] == list(t.GROUPS)
    groups = [t.GROUPS.index(row["group"]) for row in listed["tags"]]
    assert groups == sorted(groups)


def test_a_tag_is_said_by_its_name():
    assert explain.found("man_made=water_tower", 640, 205) == "A water tower 640 m away at 205°"
    assert explain.found("amenity=atm", 50, 10).startswith("An ATM ")
    assert explain.none_there("natural=sand", 100, 400).startswith("No sand on the map that way")
    assert explain.found("craft=blacksmith", 300, 90) == "Something tagged craft=blacksmith 300 m away at 90°"
    assert explain.unloaded("man_made=water_tower").startswith("No water towers in the map data")
    assert explain.worth("religion=muslim", 0.9).endswith("give its distance to say more.")
    assert t.plural("place_of_worship=x") == "place_of_worship=x"
    assert t.get("amenity=place_of_worship").plural == "Places of worship"
    assert t.get("intermittent=yes").plural == "Dry riverbeds (wadi)"


def test_a_tag_is_named_key_equals_value_or_any_value():
    assert t.valid("man_made=mast") and t.valid("military=*") and t.valid("name:en=Al Nur mosque")
    for bad in ("man_made", "=mast", "man made=mast", "a=b=c", "k=" + "v" * 200, "k=\n"):
        assert not t.valid(bad), bad


# -- what an area's tiles hold -----------------------------------------------------------------


def test_the_counts_say_what_the_area_holds_from_the_disk_alone(served, monkeypatch):
    prepared, stack = world.built()
    world.offline(monkeypatch)
    said = t.counts(prepared)
    by = {row["tag"]: row for row in said["tags"]}
    assert by["religion=muslim"]["count"] == 1 and by["religion=christian"]["count"] == 1
    assert by["amenity=place_of_worship"]["count"] == 2
    assert "religion=jewish" not in by
    assert by["surface=unpaved"]["km"] > 0.5 and by["highway=track"]["geometry"] == "line"
    assert by["intermittent=yes"]["km"] > 0.5
    assert "waterway=stream" not in by  # the wadi runs dry: not water in a photo
    assert by["water=lake"]["km2"] > 0
    assert by["power=tower"]["count"] == 1 and by["tower:type=minaret"]["count"] == 1
    assert by["man_made=water_tower"]["count"] == 1 and by["generator:source=wind"]["count"] == 1
    assert by["power=line"]["km"] > 0.5
    assert said["unread"] == [] and said["note"] == t.NOTE
    groups = [t.GROUPS.index(row["group"]) for row in said["tags"]]
    assert groups == sorted(groups)
    assert t.counts(prepared) is said  # kept for the area


def test_a_tag_is_laid_on_demand_and_kept_under_its_bound(served, monkeypatch):
    prepared, stack = world.built()
    world.offline(monkeypatch)
    mosque = t.layer(prepared, "religion=muslim")
    assert mosque.presence is None and len(mosque.points) == 1 and mosque.read
    assert _metres(stack, mosque.points, *world.MOSQUE) < 20
    water_tower = t.layer(prepared, "man_made=water_tower")
    assert water_tower.origin == data.OVERTURE and _metres(stack, water_tower.points, *WATER_TOWER) < 20
    track = t.layer(prepared, "highway=track")
    assert track.presence is not None and track.presence.shape == stack.grid.shape
    row, col = world.cell(stack, 13.6050, TRACK[0][1])
    assert track.presence[row, col] > 0
    line = t.layer(prepared, "power=line")
    assert line.presence is not None and line.presence[world.cell(stack, 13.6050, POWER_LINE[0][1])] > 0
    assert t.layer(prepared, "religion=muslim") is mosque
    monkeypatch.setattr(t, "LAYERS_KEPT", 2)
    t.layer(prepared, "water=lake")
    assert t.kept_layers() == 2
    monkeypatch.setattr(t, "LAYER_BYTES", 1)
    t.layer(prepared, "natural=wood")
    assert t.kept_layers() == 1  # the last one stays, whatever it weighs


def test_an_area_not_read_is_said(served):
    with pytest.raises(t.NotRead):
        t.counts("nope")
    with pytest.raises(t.NotRead):
        t.layer("nope", "religion=muslim")


#: A workspace home whose Landmarks cache holds Taiz's tiles, named by whoever loaded them; unset, the test is skipped.
REAL_TILES = Path(os.environ.get("AZIMUT_REAL_TILES", "")) if os.environ.get("AZIMUT_REAL_TILES") else None


@pytest.mark.skipif(REAL_TILES is None or not (REAL_TILES / ".azimut/cache/landmarks/openfreemap/14").is_dir(),
                    reason="the tiles of Taiz are kept only on a machine that loaded them (AZIMUT_REAL_TILES)")
def test_the_real_tiles_of_taiz_hold_their_mosques_and_tracks(monkeypatch):
    assert REAL_TILES is not None
    root = REAL_TILES
    monkeypatch.setenv("AZIMUT_HOME", str(root))
    t.forget()
    cache = root / ".azimut/cache/landmarks/openfreemap"
    osm = tuple(sorted((14, int(f.parent.name), int(f.name.split(".")[0])) for f in (cache / "14").rglob("*.pbf.gz")))
    far = tuple(sorted((12, int(f.parent.name), int(f.name.split(".")[0])) for f in (cache / "12").rglob("*.pbf.gz")))
    boxes = [t.box_of(key) for key in osm]
    detail = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    area = [(detail[0], detail[1]), (detail[0], detail[3]), (detail[2], detail[3]), (detail[2], detail[1])]
    tiles_of = data.AreaTiles(g.Grid.around(area, data.RES_M, 2000.0), detail, osm, far, (), 1)
    monkeypatch.setattr(data, "area_tiles", lambda prepared: tiles_of)
    said = t.counts("taiz")
    by = {row["tag"]: row for row in said["tags"]}
    assert by["religion=muslim"]["count"] >= 50
    assert by["highway=track"]["km"] > 10 and by["landuse=cemetery"]["count"] > 0
    assert said["unread"] == ["Overture's infrastructure"] or said["unread"] == []
    mosques = t.layer("taiz", "religion=muslim")
    assert len(mosques.points) >= 50
    t.forget()


# -- a tagged clue, scored on its tag ----------------------------------------------------------


def _hand_map() -> tuple[g.MapStack, list[tuple[float, float]]]:
    """A 600 m area with a mosque 700 m east of its middle and a church 700 m west, both places of worship."""
    lat0, lon0 = 45.0, 5.0
    k = math.radians(1) * 6_371_008.8
    d_lat, d_lon = 300 / k, 300 / (k * math.cos(math.radians(lat0)))
    area = [(lat0 - d_lat, lon0 - d_lon), (lat0 - d_lat, lon0 + d_lon), (lat0 + d_lat, lon0 + d_lon),
            (lat0 + d_lat, lon0 - d_lon)]
    grid = g.Grid.around(area, 25.0, margin_m=3000.0)
    stack = g.MapStack(grid)
    for kind in g.KINDS:
        stack.presence[kind] = np.zeros(grid.shape, np.float32)
        stack.known[kind] = np.ones(grid.shape, np.float32)
        stack.origin[kind] = np.ones(grid.shape, np.uint8)
    stack.points["worship"] = np.array([[700.0, 0.0], [-700.0, 0.0]])
    stack.points["tower"] = np.zeros((0, 2))
    return stack, area


def _tag_view(stack: g.MapStack, tag: str, points: list[tuple[float, float]]) -> t.View:
    made = t.TagLayer(np.asarray(points, dtype=np.float64).reshape(-1, 2), None, [], data.OSM, True)
    return t.View(t.stack_of(stack, t.get(tag), made))


@pytest.mark.parametrize(("tag", "east"), [("religion=muslim", True), ("religion=christian", False)])
def test_a_tagged_clue_reads_its_tag_alone(tag, east):
    stack, area = _hand_map()
    clue = g.Clue("c1", "worship", bearing=0.0, slack=3.0, band="mid", tag=tag)
    views = {(tag, "worship"): _tag_view(stack, tag, [(700.0, 0.0)] if east else [(-700.0, 0.0)])}
    result = score.score(stack, area, [clue], tags=views)
    best = result["spots"][0]
    line = best["clues"][0]
    assert line["state"] == "found"
    x, y = stack.grid.xy(np.array(line["at"][0]), np.array(line["at"][1]))
    assert math.hypot(float(x) - (700.0 if east else -700.0), float(y)) < 30
    assert line["why"].startswith("A mosque" if east else "A church")
    # the family clue finds either one
    plain = score.score(stack, area, [g.Clue("c1", "worship", bearing=0.0, band="mid")])
    assert plain["spots"][0]["clues"][0]["why"].startswith("A place of worship")


def test_a_tag_the_map_lacks_here_counts_against_where_its_family_is_trusted():
    stack, area = _hand_map()
    clue = g.Clue("c1", "worship", bearing=0.0, band="mid", tag="religion=jewish")
    views = {("religion=jewish", "worship"): _tag_view(stack, "religion=jewish", [])}
    result = score.score(stack, area, [clue], tags=views)
    assert result["unloaded"] == [] and all(level["matched"] == 0 for level in result["levels"])
    shop = g.Clue("c2", "tower", bearing=0.0, band="mid", tag="shop=*")
    untrusted = {("shop=*", "tower"): _tag_view(stack, "shop=*", [])}
    left = score.score(stack, area, [shop], tags=untrusted)
    assert left["unloaded"][0]["says"].startswith("No shops in the map data round this area")


def test_a_tag_with_no_reading_is_refused():
    stack, area = _hand_map()
    with pytest.raises(ValueError, match="no map was read for the tag"):
        score.score(stack, area, [g.Clue("c1", "worship", bearing=0.0, tag="religion=muslim")])


def test_the_mirror_and_the_cache_keep_a_tag_apart_from_its_kind():
    stack, area = _hand_map()
    cache = score.Cache()
    views = {("religion=muslim", "worship"): _tag_view(stack, "religion=muslim", [(700.0, 0.0)])}
    tagged = g.Clue("c1", "worship", bearing=0.0, band="mid", tag="religion=muslim")
    assert tagged.mirrored().tag == "religion=muslim"
    first = score.score(stack, area, [tagged], cache=cache, tags=views)
    plain = score.score(stack, area, [g.Clue("c1", "worship", bearing=0.0, band="mid")], cache=cache)
    assert first["spots"][0]["clues"][0]["why"].startswith("A mosque")
    assert plain["spots"][0]["clues"][0]["why"].startswith("A place of worship")


# -- the things shown on the map ---------------------------------------------------------------


def test_the_map_shows_a_kind_s_things_as_the_engine_reads_them(served, monkeypatch):
    prepared, stack = world.built()
    world.offline(monkeypatch)
    roads = features.features(prepared, stack, kind="road")
    assert roads["type"] == "FeatureCollection" and roads["count"] >= 2 and not roads["truncated"]
    assert {f["geometry"]["type"] for f in roads["features"]} == {"LineString"}
    assert {f["properties"]["source"] for f in roads["features"]} == {features.TILES}
    towers = features.features(prepared, stack, kind="tower")
    assert towers["count"] == 2  # the pylon and the water tower
    assert {f["properties"]["source"] for f in towers["features"]} == {"Overture"}
    trees = features.features(prepared, stack, kind="trees")
    assert trees["count"] >= 1 and trees["features"][0]["geometry"]["type"] == "Polygon"
    assert trees["features"][0]["properties"]["source"] == features.CELLS
    houses = features.features(prepared, stack, kind="buildings")
    assert houses["count"] >= 1
    assert features.features(prepared, stack, kind="road") is roads


def test_the_map_shows_a_tag_s_things_with_their_names(served, monkeypatch):
    prepared, stack = world.built()
    world.offline(monkeypatch)
    mosques = features.features(prepared, stack, tag="religion=muslim")
    assert mosques["count"] == 1
    thing = mosques["features"][0]
    assert thing["geometry"]["type"] == "Point" and thing["properties"]["name"] == "Al-Nur"
    lon, lat = thing["geometry"]["coordinates"]
    assert abs(lat - world.MOSQUE[0]) < 1e-4 and abs(lon - world.MOSQUE[1]) < 1e-4
    lines = features.features(prepared, stack, tag="power=line")
    assert lines["count"] >= 1 and lines["features"][0]["properties"]["source"] == "Overture"
    nothing = features.features(prepared, stack, tag="religion=jewish")
    assert nothing["count"] == 0 and nothing["note"] == "None on the map here."
    wanting = features.features(prepared, stack, tag="man_made=mast")
    assert wanting["count"] == 0 and wanting["note"].startswith("Masts aren't in the map tiles")


#: A track winding east-west across the area, 6 m either side of its line every 40 m (about 0.00036° apart).
WINDING = [(13.6035 + (0.000054 if i % 2 else -0.000054), 44.0010 + 0.00036 * i) for i in range(20)]


def test_the_map_shows_a_winding_road_as_the_tiles_hold_it(served, monkeypatch):
    """A road bending every 40 m is drawn through its bends, not as one straight chord: only points within a
    metre or so of a straight line between their neighbours are left out."""

    def winding(z: int, x: int, y: int) -> bytes:
        roads = mvt.Layer("transportation")
        world._line(roads, WINDING, (z, x, y), {"class": "track"})
        return mvt.encode([roads])

    monkeypatch.setattr(peaks, "fetch_vector_tile", lambda z, x, y: (winding(z, x, y), world.TEMPLATE))
    prepared, stack = world.built(("road",))
    world.offline(monkeypatch)
    roads = features.features(prepared, stack, kind="road")
    assert roads["count"] >= 1 and not roads["truncated"]
    drawn = [np.asarray(f["geometry"]["coordinates"]) for f in roads["features"]]
    middle = [(lat, lon) for lat, lon in WINDING[1:-1]]
    kept = sum(1 for lat, lon in middle
               if any(np.hypot(line[:, 1] - lat, line[:, 0] - lon).min() < 0.00001 for line in drawn))
    assert kept == len(middle), f"{kept} of {len(middle)} bends kept"


def test_the_map_shows_the_nearest_first_under_its_caps(served, monkeypatch):
    prepared, stack = world.built()
    world.offline(monkeypatch)
    monkeypatch.setattr(features, "FEATURES_MAX", 1)
    roads = features.features(prepared, stack, kind="road")
    assert roads["truncated"] and len(roads["features"]) == 1 and roads["count"] >= 2
    with pytest.raises(ValueError):
        features.features(prepared, stack, kind="lamp")
    with pytest.raises(ValueError):
        features.features(prepared, stack, kind="road", tag="religion=muslim")


def test_the_map_shows_every_house_meeting_its_view_and_none_beyond(served, monkeypatch):
    """Houses are many: those meeting the part of the area the map shows are given, each one, nearest the
    view's middle first, and those off it only counted."""
    prepared, stack = world.built()
    world.offline(monkeypatch)
    houses = features.features(prepared, stack, kind="buildings")
    south, west, north, east = world.HOUSE
    near = (south - 0.0003, west - 0.0003, north + 0.0003, east + 0.0003)
    here = features.features(prepared, stack, kind="buildings", view=near)
    assert here["count"] == houses["count"] >= 1
    assert 1 <= here["in_view"] == len(here["features"]) and not here["truncated"]
    away = features.features(prepared, stack, kind="buildings", view=(10.0, 40.0, 10.01, 40.01))
    assert away["features"] == [] and away["in_view"] == 0 and away["count"] == houses["count"]
    # the middles are read once and kept for the next view
    assert features._middles(stack) is features._middles(stack)
    for bad in ((13.61, 44.0, 13.6, 44.01), (13.6, 44.0, 13.61, float("nan")), (91.0, 0.0, 92.0, 1.0)):
        with pytest.raises(ValueError):
            features.features(prepared, stack, kind="buildings", view=bad)


def test_an_old_infrastructure_cache_is_read_again(served, monkeypatch):
    """The base cache before tags held towers alone: its folder is not this one, so the next load reads anew."""
    plan = data._plan(world.AREA, [])
    key = next(job.key for job in plan.jobs if job.source == "base")
    assert "overture-infrastructure" in str(data._base_path(key))
    prepared, stack = world.built()
    kept = data.kept_base(key)
    assert kept is not None and {p[0] for p in kept["points"]} >= {"power_tower", "minaret", "water_tower"}
    assert "street_lamp" not in {p[0] for p in kept["points"]}
    assert any(line[0] == "power_line" for line in kept["lines"])
    assert any(p[0] == "generator" and p[1] == "wind" for p in kept["points"])
    os.utime(data._base_path(key), (0, 0))
    assert data.kept_base(key) is None  # stale past its age
