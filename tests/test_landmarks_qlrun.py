"""An Overpass query run on the analyst's machine (engine/landmarks/qlrun.py): every statement family over a
small town written as a country pack here, the evaluators, the outputs and csv, what is refused and the
run's bounds; then over the made-up world's tiles alone, over a pack read for an area, and as a clue's or a
Pattern item's thing. No network."""

from __future__ import annotations

import math
import re
import threading

import numpy as np
import pytest

import landmarksworld as world
import test_landmarks_filters as filtersworld
import test_landmarks_tags as tagged_world
import test_landmarks_tags_pack as packworld
from azimut.engine import mvt, peaks
from azimut.engine.landmarks import data, features, filters, pack, pattern, ql, qlrun, score
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import tags as t
from azimut.engine.landmarks.above import Cache

BOX = packworld.BOX
CENTER = ((BOX[0] + BOX[2]) / 2, (BOX[1] + BOX[3]) / 2)


def town(path):
    """Two cafes, a pharmacy and a hospital in the old town (a boundary of two untagged ways, its admin
    centre the first cafe), a hospital and two peaks past it, a main road and a footway on a bus route that a
    network holds, two buildings, one 25 m tall on 8 levels, one on 2 levels, and a country's boundary that
    reaches far past the area."""
    nodes = [
        (1, 13.6000, 44.0000, {"amenity": "cafe", "name": "Cafe Nur", "cuisine": "coffee;cake"}),
        (2, 13.6010, 44.0020, {"amenity": "cafe", "name": "Blue"}),
        (3, 13.6005, 44.0003, {"amenity": "pharmacy"}),
        (4, 13.6010, 44.0010, {"amenity": "hospital", "name": "Near"}),
        (5, 13.6100, 44.0100, {"amenity": "hospital", "name": "Far"}),
        (6, 13.6120, 44.0120, {"natural": "peak", "ele": "1250", "name": "Jabal"}),
        (7, 13.6110, 44.0110, {"natural": "peak", "ele": "800 m"}),
        (10, 13.5980, 43.9980, {}), (11, 13.5980, 44.0040, {}), (12, 13.5980, 44.0100, {}),
        (13, 13.6020, 44.0040, {}),
        (20, 13.6030, 44.0060, {}), (21, 13.6030, 44.0062, {}), (22, 13.6032, 44.0062, {}),
        (23, 13.6032, 44.0060, {}),
        (24, 13.6040, 44.0070, {}), (25, 13.6040, 44.0072, {}), (26, 13.6042, 44.0072, {}),
        (27, 13.6042, 44.0070, {}),
        (30, 13.5990, 43.9990, {}), (31, 13.5990, 44.0035, {}), (32, 13.6035, 44.0035, {}),
        (33, 13.6035, 43.9990, {}),
        (34, 13.6060, 44.0080, {}), (35, 13.7000, 44.0080, {}), (36, 13.7000, 44.1000, {}),
    ]
    ways = [
        (200, [10, 11, 12], {"highway": "primary", "name": "Main Road"}),
        (201, [11, 13], {"highway": "footway"}),
        (300, [20, 21, 22, 23, 20], {"building": "yes", "height": "25", "building:levels": "8"}),
        (301, [24, 25, 26, 27, 24], {"building": "yes", "building:levels": "2"}),
        (400, [30, 31, 32], {}),
        (401, [32, 33, 30], {}),
        (402, [34, 35, 36, 34], {}),
    ]
    relations = [
        (900, [(1, 400, "outer"), (1, 401, "outer"), (0, 1, "admin_centre")],
         {"type": "boundary", "boundary": "administrative", "admin_level": "8", "name": "Old Town"}),
        (901, [(1, 200, "forward"), (1, 201, "")], {"type": "route", "route": "bus", "name": "Line 1"}),
        (902, [(2, 901, "")], {"type": "network", "name": "Buses"}),
        (903, [(1, 402, "outer")], {"type": "boundary", "boundary": "administrative", "admin_level": "2",
                                    "name": "Yemen"}),
    ]
    return packworld.write_pbf(path, nodes, ways, relations=relations)


@pytest.fixture(scope="module")
def osm(tmp_path_factory):
    path = town(tmp_path_factory.mktemp("town") / "town.osm.pbf")
    return pack.read_area([("testland", path)], BOX)[1]


def run(osm, text, *, budget=None, drawn=None):
    script = ql.parse(text, bbox=BOX, center=CENTER)
    return qlrun.Run(osm, script, budget or qlrun.Budget(20), drawn).run()


def ids(result):
    return [feature["id"] for feature in result.elements]


def tags_of(result):
    return [feature["properties"]["tags"] for feature in result.elements]


# -- queries -------------------------------------------------------------------------------------


def test_a_query_gives_geojson_features_with_ids_and_tags(osm):
    found = run(osm, "node[amenity=cafe];\nout;")
    assert ids(found) == ["node/1", "node/2"]
    assert found.elements[0] == {
        "type": "Feature", "id": "node/1", "geometry": {"type": "Point", "coordinates": [44.0, 13.6]},
        "properties": {"type": "node", "id": 1,
                       "tags": {"amenity": "cafe", "name": "Cafe Nur", "cuisine": "coffee;cake"}}}
    assert found.counts[0] == {"line": 1, "col": 1, "statement": "query", "nodes": 2, "ways": 0, "relations": 0,
                               "areas": 0, "derived": 0, "total": 2}


@pytest.mark.parametrize(("text", "found"), [
    ('nwr[name~"^(Main|Line)"];out;', ["way/200", "relation/901"]),
    ("(node[amenity=hospital]; way[highway=primary];);out;", ["node/4", "node/5", "way/200"]),
    ("node[amenity][!name];out;", ["node/3"]),
    ('node[~"^ame"~"cafe|pharm"];out;', ["node/1", "node/2", "node/3"]),
    ('node[amenity!=cafe][amenity];out;', ["node/3", "node/4", "node/5"]),
    ("node[name~'^b',i];out;", ["node/2"]),
    ("node(id:4,5,99);out;", ["node/4", "node/5"]),
    ("way(300);out;", ["way/300"]),
    ("node(13.5995,43.9995,13.6006,44.0005)[amenity];out;", ["node/1", "node/3"]),
    ('node(poly:"13.599 43.999 13.599 44.0025 13.6015 44.0025 13.6015 43.999")[amenity];out;',
     ["node/1", "node/2", "node/3", "node/4"]),
    ("[bbox:13.5995,43.9995,13.6006,44.0005];node[amenity];out;", ["node/1", "node/3"]),
    ("(node[amenity]; - node[amenity=cafe];);out;", ["node/3", "node/4", "node/5"]),
    ("node[amenity=cafe]->.c;node[amenity=hospital]->.h;(.c;.h;);out;", ["node/1", "node/2", "node/4", "node/5"]),
    ("node[amenity]->.a;node.a[name~'a'];out;", ["node/1", "node/4", "node/5"]),
    ("nwr[highway];out;", ["way/200", "way/201"]),
])
def test_every_filter_and_set_statement_picks_its_elements(osm, text, found):
    assert ids(run(osm, text)) == found


def test_numbers_and_building_heights_read_the_pack_s_tags(osm):
    assert ids(run(osm, "node[ele>1000];out;")) == ["node/6"]
    assert ids(run(osm, "node[ele>500];out;")) == ["node/6", "node/7"]  # 800 m starts with its number
    assert ids(run(osm, 'node[natural=peak](if: number(t["ele"]) > 900);out;')) == ["node/6"]
    assert ids(run(osm, "way[building][height>20];out;")) == ["way/300"]
    assert ids(run(osm, 'way[building]["building:levels">=2];out;')) == ["way/300", "way/301"]
    assert ids(run(osm, 'way[building](if: number(t["building:levels"]) * 3 >= 20);out;')) == ["way/300"]
    assert ids(run(osm, 'way[building](if: !is_tag("height"));out;')) == ["way/301"]


# -- recursion -----------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "found"), [
    ("way(id:200);>;out;", ["node/10", "node/11", "node/12"]),
    ("way(id:200);(._;>;);out;", ["node/10", "node/11", "node/12", "way/200"]),
    ("node(id:11);<;out;", ["way/200", "way/201", "relation/901"]),
    ("node(id:11);<<;out;", ["node/11", "way/200", "way/201", "relation/901", "relation/902"]),
    ("rel(id:902);>>;out;", ["node/10", "node/11", "node/12", "node/13", "way/200", "way/201", "relation/901",
                             "relation/902"]),
    ('rel(id:901);way(r:"forward");out;', ["way/200"]),
    ("rel(id:901);way(r);out;", ["way/200", "way/201"]),
    ("way(id:201);rel(bw);out;", ["relation/901"]),
    ('way(id:200);rel(bw:"forward");out;', ["relation/901"]),
    ('way(id:200);rel(bw:"backward");out;', []),
    ("way(id:200);node(w);out;", ["node/10", "node/11", "node/12"]),
    ("node(id:13);way(bn);out;", ["way/201"]),
    ("rel(id:901);rel(br);out;", ["relation/902"]),
    ('rel(id:900);node(r:"admin_centre");out;', ["node/1"]),
    ("node(id:1);rel(bn);out;", ["relation/900"]),
])
def test_recursion_walks_members_and_parents(osm, text, found):
    assert ids(run(osm, text)) == found


# -- places --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "found"), [
    ("node[amenity=pharmacy]->.p;node(around.p:200)[amenity=hospital];out;", ["node/4"]),
    ("node[amenity=pharmacy]->.p;node(around.p:50)[amenity=hospital];out;", []),
    ("node(around:120,13.6005,44.0003)[amenity];out;", ["node/1", "node/3", "node/4"]),
    ("node(id:13);way(around:10);out;", ["way/201"]),
    # 56 m off the main road, 330 m from its nearest node: measured along the way, not at its nodes
    ("way(around:60,13.5985,44.007)[highway];out;", ["way/200"]),
    ("way(around:40,13.5985,44.007)[highway];out;", []),
])
def test_around_measures_from_a_set_or_points(osm, text, found):
    assert ids(run(osm, text)) == found


def test_areas_are_derived_found_and_searched_in(osm):
    old_town = ["node/1", "node/2", "node/3", "node/4"]
    assert ids(run(osm, 'rel[name="Old Town"];map_to_area->.a;node(area.a)[amenity];out;')) == old_town
    by_name = run(osm, "{{geocodeArea:Old Town}}->.a;node(area.a)[amenity];out;")
    assert ids(by_name) == old_town and by_name.unsupported == []
    inside = run(osm, "is_in(13.600,44.001);out;")
    assert ids(inside) == ["area/3600000900"]
    assert inside.elements[0]["properties"]["tags"]["name"] == "Old Town"
    assert inside.elements[0]["geometry"]["type"] == "Polygon"
    assert ids(run(osm, "node(id:5);is_in;out;")) == []
    read = run(osm, "(node(id:2); way(id:201););is_in;out;")
    assert ids(read) == ["area/3600000900"] and read.unsupported[0]["construct"] == "is_in"
    assert ids(run(osm, "node(id:2);is_in->.a;area.a[admin_level=8];out;")) == ["area/3600000900"]
    assert ids(run(osm, 'area[name="Old Town"]->.a;rel(pivot.a);out;')) == ["relation/900"]
    assert ids(run(osm, "way[building];map_to_area;out;")) == ["area/2400000300", "area/2400000301"]


def test_an_area_no_boundary_names_is_the_area_drawn_and_said(osm):
    drawn = [(13.5995, 43.9995), (13.5995, 44.0015), (13.6015, 44.0015), (13.6015, 43.9995)]
    found = run(osm, "{{geocodeArea:Atlantis}}->.a;node(area.a)[amenity];out;", drawn=drawn)
    assert ids(found) == ["node/1", "node/3", "node/4"]
    assert found.unsupported[0]["construct"] == "{{geocodeArea:Atlantis}}"
    assert "Nominatim" in found.unsupported[0]["why"]
    country = run(osm, "{{geocodeArea:Yemen}}->.a;node(area.a)[amenity];out;", drawn=drawn)
    assert ids(country) == ["node/1", "node/3", "node/4"] and "reaches past the area" in country.unsupported[0]["why"]
    assert ids(run(osm, "rel[name=Yemen];out;")) == ["relation/903"]  # the relation is there, not its area
    assert ids(run(osm, "area[name=Yemen];out;")) == []


# -- evaluators, blocks and derived elements -----------------------------------------------------------


def test_if_filters_read_geometry_and_tags(osm):
    assert ids(run(osm, "way(if: length() > 1000);out;")) == ["way/200"]
    # closed by its references, as Overpass says it, even with nodes past the box
    assert ids(run(osm, "way(if: is_closed());out;")) == ["way/300", "way/301", "way/402"]
    assert ids(run(osm, "way[building](if: area() > 300 && area() < 600);out;")) == ["way/300", "way/301"]
    assert ids(run(osm, 'node(if: count_tags() >= 3 || t["name"] == "Far");out;')) == ["node/1", "node/5", "node/6"]
    assert ids(run(osm, 'rel(if: count_members() == 3 && count_by_role("outer") == 2);out;')) == ["relation/900"]
    assert ids(run(osm, 'node(if: id() == 3 || type() == "way");out;')) == ["node/3"]


def test_convert_and_make_compute_their_tags(osm):
    made = run(osm, 'node[amenity=cafe];convert cafe ::id=id(), name=t["name"], keys=keys(), '
                    'coffee=lrs_in("coffee", t["cuisine"]), n=number("20 m") + 1, s=suffix("20 m"), '
                    'is=is_number("x"), d=date("2020-07-01") > date("2020-01-01"), up=t["name"] + "!";out;')
    assert ids(made) == ["cafe/1", "cafe/2"]
    assert tags_of(made)[0] == {"name": "Cafe Nur", "keys": "amenity;cuisine;name", "coffee": "1", "n": "21",
                                "s": "m", "is": "0", "d": "1", "up": "Cafe Nur!"}
    copied = run(osm, 'way(id:300);convert b ::=::, ::geom=geom(), extra=is_closed() ? "closed" : "open";out geom;')
    assert tags_of(copied) == [{"building": "yes", "height": "25", "building:levels": "8", "extra": "closed"}]
    assert copied.elements[0]["geometry"]["type"] == "Polygon"
    assert run(osm, "way(id:300);convert c ::geom=center(geom());out;").elements[0]["geometry"]["type"] == "Point"
    stats = run(osm, 'node[natural=peak]->.p;make s total=p.count(nodes), top=p.max(number(t["ele"])), '
                     'names=p.set(t["name"]), one=p.u(t["natural"]), all=p.sum(number(t["ele"]));out;')
    assert tags_of(stats) == [{"total": "2", "top": "1250", "names": "Jabal", "one": "peak", "all": "2050"}]


def test_loops_and_blocks_run_each_part(osm):
    grouped = run(osm, 'node[amenity];for (t["amenity"]) { make stat amenity=_.val, n=count(nodes); out; }')
    assert tags_of(grouped) == [{"amenity": "cafe", "n": "2"}, {"amenity": "hospital", "n": "2"},
                                {"amenity": "pharmacy", "n": "1"}]
    named = run(osm, 'node[amenity=cafe];for->.it (t["name"]) { make k name=it.val; out; }')
    assert tags_of(named) == [{"name": "Blue"}, {"name": "Cafe Nur"}]
    each = run(osm, "node[amenity=hospital];foreach->.h { .h out ids; .h is_in; out ids; }")
    assert ids(each) == ["node/4", "area/3600000900", "node/5"]
    chosen = run(osm, "node[amenity=cafe];if (count(nodes) == 2) { make yes n=1; out; } else { make no; out; }")
    assert ids(chosen) == ["yes/1"]
    other = run(osm, "node[amenity=bar];if (count(nodes) > 0) { out; } else { make none; out; }")
    assert ids(other) == ["none/1"]


# -- outputs -----------------------------------------------------------------------------------------


def test_out_modes_shape_each_feature(osm):
    skel = run(osm, "way(id:300);out skel;").elements[0]
    assert "tags" not in skel["properties"] and skel["geometry"]["type"] == "Polygon"
    ring = skel["geometry"]["coordinates"][0]
    assert ring[0] == ring[-1] and len(ring) == 5
    center = run(osm, "way(id:300);out center;").elements[0]["properties"]["center"]
    assert center == pytest.approx((13.6031, 44.0061))
    bounds = run(osm, "way(id:300);out bb;").elements[0]["properties"]["bounds"]
    assert bounds == pytest.approx([13.603, 44.006, 13.6032, 44.0062])
    assert len(run(osm, "node[amenity];out 2;").elements) == 2
    route = run(osm, "rel(id:901);out;").elements[0]
    assert route["properties"]["members"] == [{"type": "way", "ref": 200, "role": "forward"},
                                              {"type": "way", "ref": 201, "role": ""}]
    assert route["geometry"]["type"] == "GeometryCollection"
    noted = run(osm, "node[amenity=cafe];out meta qt;")
    assert {note["construct"] for note in noted.unsupported} == {"out meta", "out qt"}
    counted = run(osm, "node[amenity];out count;")
    assert counted.elements == [] and counted.counts[-1]["statement"] == "out count" and counted.counts[-1]["total"] == 5
    boxed = run(osm, "node[amenity];out geom(13.5995,43.9995,13.6006,44.0005);")
    assert ids(boxed) == ["node/1", "node/3"]


def test_csv_follows_the_columns_asked(osm):
    rows = run(osm, '[out:csv(::id,::type,name,::lat,::user;true;",")];node[amenity=hospital];out;').csv_rows
    assert rows == [["4", "node", "Near", "13.6010000", ""], ["5", "node", "Far", "13.6100000", ""]]
    counted = run(osm, '[out:csv(::count,::"count:nodes",::"count:ways")];node[amenity];out count;').csv_rows
    assert counted == [["5", "5", "0"]]
    assert qlrun._csv_text(ql.Csv(("::id", "name"), True, ","), [["4", "Near"]]) == "@id,name\n4,Near\n"
    assert qlrun._csv_text(ql.Csv(("name",), False, ","), [["Near"]]) == "Near\n"


# -- refusals and bounds ---------------------------------------------------------------------------------


def test_what_cannot_run_is_refused_with_where(osm):
    with pytest.raises(qlrun.Refused, match="reads an element") as caught:
        run(osm, 'node[amenity];\nmake x a=t["name"];out;')
    assert caught.value.json()["line"] == 2
    with pytest.raises(ql.QLError, match="not an evaluator"):  # refused as it is read, before any run
        run(osm, "node(if: frobnicate());out;")
    with pytest.raises(ql.QLError, match="for ever"):
        run(osm, 'node[name~"(a+)+"];out;')


def test_a_run_stops_past_its_time_its_steps_or_when_stopped(osm, monkeypatch):
    with pytest.raises(qlrun.Refused, match="past its time"):
        run(osm, "node[amenity];out;", budget=qlrun.Budget(-1))
    with pytest.raises(qlrun.Refused, match="steps"):
        run(osm, "node[amenity];out;", budget=qlrun.Budget(20, steps=3))
    stop = threading.Event()
    stop.set()
    with pytest.raises(qlrun.Refused, match="stopped"):
        run(osm, "node[amenity];out;", budget=qlrun.Budget(20, cancel=stop))
    monkeypatch.setattr(qlrun, "ELEMENTS_MAX", 2)
    capped = run(osm, "node;out;")
    assert len(capped.elements) == 2 and capped.truncated


# -- over a read area: the tiles alone, a pack, a clue's thing -----------------------------------------------


tiled = filtersworld.tiled
packworld_area = filtersworld.packworld_area
geofabrik = packworld.geofabrik

WORSHIP = 'nwr[amenity=place_of_worship][name~"^Al-"];\nout;'


def test_the_tiles_answer_what_they_hold_and_say_what_needs_a_pack(tiled, monkeypatch):
    prepared, stack = tiled
    found = qlrun.run(prepared, WORSHIP)
    assert found["ok"] and found["source"] == t.TILES and len(found["elements"]) == 1
    point = found["elements"][0]
    assert point["id"] is None and point["geometry"]["type"] == "Point"
    lon, lat = point["geometry"]["coordinates"]
    assert math.hypot(lat - world.MOSQUE[0], lon - world.MOSQUE[1]) < 3e-4
    assert found["unsupported"] == [] and found["says"] == qlrun.TILES_SAY  # said of the run, not of a line
    wizard = qlrun.run(prepared, "(\n  node[amenity=place_of_worship];\n  way[amenity=place_of_worship];\n"
                                 "  relation[amenity=place_of_worship];\n);\nout body;\n>;\nout skel qt;")
    assert wizard["ok"] and len(wizard["elements"]) >= 2
    needs = qlrun.run(prepared, "node(id:1);\nout;")
    assert needs["ok"] is False and needs["needs_pack"]
    assert needs["says"] == ("Needs an OpenStreetMap country pack (Map data): the map tiles answer tags alone, "
                             "not around, poly, id, if: or members.")  # the need, and where to get it
    qlrun._one.acquire()
    try:
        monkeypatch.setattr(qlrun, "ONE_WAIT_S", 0.01)
        busy = qlrun.run(prepared, WORSHIP)
    finally:
        qlrun._one.release()
    assert busy["ok"] is False and "Another query is running" in busy["errors"][0]["message"]
    wrong = qlrun.run(prepared, "node[amenity\nout;")
    assert wrong["ok"] is False and wrong["errors"][0]["line"] >= 1
    assert set(wrong) == set(found) and wrong["source"] is None


def test_a_query_is_a_clue_s_thing_scored_and_searched(tiled):
    prepared, stack = tiled
    area = data.area_of(prepared)
    name = qlrun.name_of(WORSHIP)
    assert name == qlrun.NAME_PREFIX + WORSHIP and t.named(name)
    assert t.phrases(name)[0] == "Something the query finds" and t.plural(name) == qlrun.PLURAL
    assert data._tag_needs(name) is None and data._tag_needs(qlrun.name_of("node(id:1);out;")) == "pack"
    view = t.view(prepared, stack, name, "worship")
    points = view.stack.points["worship"]
    mx, my = stack.grid.xy(np.array(world.MOSQUE[0]), np.array(world.MOSQUE[1]))
    assert len(points) == 1 and math.hypot(points[0, 0] - mx, points[0, 1] - my) < 30
    clue = g.Clue("c1", "worship", bearing=0.0, band="near", tag=name)
    result = score.score(stack, area, [clue], tags={(name, "worship"): view})
    line = result["spots"][0]["clues"][0]
    assert line["state"] == "found"
    found = pattern.search(stack, area, [pattern.Item("a", "worship", name)], 300.0, cache=Cache(),
                           views={(name, "worship"): view})
    assert found["spots"]
    unread = t.view(prepared, stack, qlrun.name_of("node(id:1);out;"), "worship")
    assert len(unread.stack.points["worship"]) == 0 and "pack" in unread.unread


def test_a_query_runs_over_a_pack_read_for_the_area(packworld_area):
    prepared, stack = packworld_area
    pack.area_state(prepared)
    assert pack.wait_idle(10)
    assert re.fullmatch(r"Needs the .+ pack \(Map data\): why\.", qlrun.needs_said(packworld.AREA, "why"))
    found = qlrun.run(prepared, 'node[man_made=mast](if: number(t["height"]) > 30);\nout;')
    assert found["ok"] and found["source"] == t.PACK and [f["id"] for f in found["elements"]] == ["node/1"]
    up = qlrun.run(prepared, "way(id:104);<;\nout ids;")
    assert [f["id"] for f in up["elements"]] == ["relation/900"]
    view = t.view(prepared, stack, qlrun.name_of("node[man_made=mast];out;"), "tower")
    assert len(view.stack.points["tower"]) == 1 and view.version


def test_footprint_heights_answer_before_a_pack():
    stack = g.MapStack(grid=g.Grid(13.6, 44.0, 10.0, 0.0, 0.0, 10, 10),
                       footprints=[np.array([[0, 0], [10, 0], [10, 10], [0, 10]], dtype=np.float64)] * 3,
                       footprint_height_m=np.array([30, np.nan, 6], dtype=np.float32),
                       footprint_min_height_m=np.array([0, np.nan, 0], dtype=np.float32),
                       footprint_floors=np.array([9, np.nan, np.nan], dtype=np.float32))
    rule = filters.footprints(filters.parse("way[building][height>20]"))
    assert rule is not None and rule.keep(stack).tolist() == [0]
    assert filters.footprints(filters.parse("[building][height]")).keep(stack).tolist() == [0, 2]
    assert filters.footprints(filters.parse('[building]["building:levels">=3]')).keep(stack).tolist() == [0]
    assert filters.footprints(filters.parse("[building][height<10]")).keep(stack).tolist() == [2]
    shown = rule.features(stack, {})[0]
    assert shown["properties"]["tags"] == {"building": "yes", "height": "30", "building:levels": "9"}
    assert "Overture" in shown["properties"]["source"]
    for text in ("[building]", "node[building][height>20]", "[building][height>20][name=x]", "[height>20]"):
        assert filters.footprints(filters.parse(text)) is None


def test_a_height_filter_reads_the_area_s_footprints_until_a_pack_is_read(tiled):
    prepared, stack = tiled
    heights = np.asarray(stack.footprint_height_m, dtype=np.float64)
    told = int(np.isfinite(heights).sum())
    assert stack.footprints and told, "the made-up world's buildings say their heights"
    from azimut.engine.landmarks import features

    shown = features.features(prepared, stack, filter_text="way[building][height>0]")
    assert shown["count"] == told and shown["source"] == filters.FOOTPRINT_SOURCE
    assert shown["features"][0]["properties"]["tags"]["building"] == "yes"
    view = t.view(prepared, stack, "way[building][height>0]", "buildings")
    assert view.version == "footprints" and view.stack.presence["buildings"].any()
    ran = qlrun.run(prepared, "way[building][height>0];\nout;")
    assert ran["ok"] and len(ran["elements"]) == told and qlrun.FOOTPRINTS_SAY in ran["says"]
    check = filters.check("[building][height>20]")  # the checker says what the run does
    assert check["needs_pack"] is False and check["kind"] == "buildings" and "footprints" in check["says"]
    assert data._tag_needs("[building][height>20]") is None


# -- the tiles' points of interest, as the tag counts find them ------------------------------------------------


SHOP_IN = (13.6050, 44.0020)
SHOP_RING = (13.6125, 44.0050)  # past the area drawn, inside its detail ring
#: Shops OpenMapTiles files under other classes than `shop`, and a library that is no bookshop.
FILED = [((13.6020, 44.0030), {"class": "grocery", "subclass": "supermarket"}),
         ((13.6025, 44.0035), {"class": "clothing_store", "subclass": "clothes"}),
         ((13.6030, 44.0040), {"class": "alcohol_shop", "subclass": "wine"}),
         ((13.6035, 44.0045), {"class": "library", "subclass": "books"}),
         ((13.6040, 44.0050), {"class": "library", "subclass": "library"})]


def poi_tile(z, x, y):
    """The made-up world's tile (`test_landmarks_tags.tile`) with two shops besides, one named in the area,
    one in its detail ring past it."""
    key = (z, x, y)
    roads, waterways = mvt.Layer("transportation"), mvt.Layer("waterway")
    water, landcover = mvt.Layer("water"), mvt.Layer("landcover")
    buildings, poi = mvt.Layer("building"), mvt.Layer("poi")
    world._line(roads, world.ROAD, key, {"class": "primary", "surface": "paved"})
    world._line(waterways, world.RIVER, key, {"class": "river"})
    world._box(water, world.LAKE, key, {"class": "lake"})
    if z == data.DETAIL_ZOOM:
        world._box(buildings, world.HOUSE, key, {"render_height": 5})
        world._point(poi, *world.MOSQUE, key, {"class": "place_of_worship", "subclass": "muslim", "name": "Al-Nur"})
        world._point(poi, *tagged_world.CHURCH, key, {"class": "place_of_worship", "subclass": "christian"})
        world._point(poi, *SHOP_IN, key, {"class": "shop", "subclass": "mobile_phone", "name": "Souq Nur"})
        world._point(poi, *SHOP_RING, key, {"class": "shop", "subclass": "convenience"})
        for where, said in FILED:
            world._point(poi, *where, key, said)
    return mvt.encode([roads, waterways, water, landcover, buildings, poi])


@pytest.fixture()
def poi_world(tmp_workspace, monkeypatch):
    data.forget()
    t.forget()
    features.forget()
    pack.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    monkeypatch.setattr(peaks, "fetch_vector_tile", lambda z, x, y: (poi_tile(z, x, y), world.TEMPLATE))
    monkeypatch.setattr(data, "_base_fetch", tagged_world.base)
    prepared, stack = world.built()
    world.offline(monkeypatch)
    yield prepared, stack
    data.forget()
    t.forget()
    features.forget()
    pack.forget()


@pytest.mark.parametrize(("tag", "query"), [
    ("amenity=place_of_worship", 'nwr["amenity"="place_of_worship"]({{bbox}});\nout center;'),
    ("religion=muslim", 'nwr["religion"="muslim"]({{bbox}});\nout;'),
    ("shop=*", "nwr[shop]({{bbox}});\nout center;"),
    ("shop=*", 'nwr["shop"]({{bbox}});\nout;'),
    ("shop=convenience", "nwr[shop=convenience]({{bbox}});\nout;"),
    ("shop=clothes", 'node["shop"="clothes"]({{bbox}});\nout;'),
    ("shop=books", "nwr[shop=books];\nout;"),
    ("amenity=library", "nwr[amenity=library];\nout;"),
])
def test_a_tiles_query_finds_what_the_tag_counts_find(poi_world, tag, query):
    prepared, _stack = poi_world
    counted = {row["tag"]: row["count"] for row in t.counts(prepared)["tags"]}
    found = qlrun.run(prepared, "[out:json];\n" + query)
    assert found["ok"] and found["source"] == t.TILES
    assert counted[tag] >= 1 and len(found["elements"]) == counted[tag], (counted, found["says"])
    assert found["unsupported"] == [] and found["says"].startswith("Read from the map tiles")


def test_bbox_is_the_box_the_area_was_read_in(poi_world):
    prepared, _stack = poi_world
    shops = qlrun.run(prepared, "nwr[shop=convenience]({{bbox}});\nout;")
    where = [round(f["geometry"]["coordinates"][1], 4) for f in shops["elements"]]
    assert where == [SHOP_RING[0]]  # the one in the ring too, as the counts count it
    every = qlrun.run(prepared, "nwr[shop]({{bbox}});\nout;")
    assert len(every["elements"]) == 6  # a phone shop, a convenience store and the four filed elsewhere
    named = qlrun.run(prepared, 'nwr[shop][name~"nur",i];\nout;')
    assert len(named["elements"]) == 1 and named["elements"][0]["properties"]["tags"] == {"name": "Souq Nur"}
    south, west, north, east = data.area_tiles(prepared).detail_box
    inner = qlrun.run(prepared, f"nwr[shop]({SHOP_IN[0] - 0.001},{west},{SHOP_IN[0] + 0.001},{east});\nout;")
    assert len(inner["elements"]) == 1


REAL_TILES = tagged_world.REAL_TILES


@pytest.mark.skipif(REAL_TILES is None or not (REAL_TILES / ".azimut/cache/landmarks/openfreemap/14").is_dir(),
                    reason="real tiles are kept only on a machine that loaded them (AZIMUT_REAL_TILES)")
def test_real_tiles_answer_a_query_as_their_tag_counts(monkeypatch):
    assert REAL_TILES is not None
    monkeypatch.setenv("AZIMUT_HOME", str(REAL_TILES))
    t.forget()
    cache = REAL_TILES / ".azimut/cache/landmarks/openfreemap"
    osm = tuple(sorted((14, int(f.parent.name), int(f.name.split(".")[0])) for f in (cache / "14").rglob("*.pbf.gz")))
    boxes = [t.box_of(key) for key in osm]
    detail = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
    area = [(detail[0], detail[1]), (detail[0], detail[3]), (detail[2], detail[3]), (detail[2], detail[1])]
    tiles_of = data.AreaTiles(g.Grid.around(area, data.RES_M, 2000.0), detail, osm, (), (), 1)
    monkeypatch.setattr(data, "area_tiles", lambda prepared: tiles_of)
    monkeypatch.setattr(data, "area_of", lambda prepared: area)
    monkeypatch.setattr(pack, "area_state", lambda prepared, retry=False: {"state": "none", "packs": [], "reason": None})
    counted = {row["tag"]: row["count"] for row in t.counts("real")["tags"]}
    for tag, query in (("amenity=place_of_worship", 'nwr["amenity"="place_of_worship"]({{bbox}});out center;'),
                       ("religion=muslim", 'nwr[religion=muslim]({{bbox}});out;'),
                       ("shop=*", "nwr[shop]({{bbox}});out;")):
        if counted.get(tag):
            assert len(qlrun.run("real", query)["elements"]) == counted[tag], tag
    t.forget()


# -- what a run may cost, bounded --------------------------------------------------------------------


def test_a_value_built_by_doubling_stops_at_its_size(osm):
    text = 'make x a="xxxxxxxxxx";\n' + 'convert x a=t["a"] + t["a"];\n' * 12 + "out;"
    with pytest.raises(qlrun.Refused, match="grows past 10,000 characters"):
        run(osm, text)
    assert isinstance(qlrun.Refused("x"), ValueError)  # a 422 wherever it is caught as one


def test_make_and_convert_and_set_stop_at_what_they_build(osm, monkeypatch):
    monkeypatch.setattr(qlrun, "MADE_MAX", 40)
    with pytest.raises(qlrun.Refused, match="build more than 40"):
        run(osm, "node[amenity];\nconvert x ::=::;\nout;")
    monkeypatch.setattr(qlrun, "VALUE_MAX", 12)
    with pytest.raises(qlrun.Refused, match="gathers more than 12"):
        run(osm, 'node[name];\nmake x n=set(t["name"]);\nout;')
    assert tags_of(run(osm, 'node[amenity=cafe];\nmake x n=u(t["amenity"]);\nout;')) == [{"n": "cafe"}]


def test_a_tag_clause_keeps_only_the_elements_it_names(osm, monkeypatch):
    script = ql.parse("node[amenity];\nnode[!name];\nnode[natural=peak];\nout;", bbox=BOX, center=CENTER)
    ran = qlrun.Run(osm, script, qlrun.Budget(20))
    ran.run()
    kept = list(ran._hits.values())
    assert kept and all(len(hits) < osm.count(0) for hits, _positive in kept)  # never a mask over every node
    assert ran._hits[(0, filters.Clause("not", "name"))][1] is False
    monkeypatch.setattr(qlrun, "CLAUSES_KEPT_BYTES", 1)
    bounded = qlrun.Run(osm, script, qlrun.Budget(20))
    bounded.run()
    assert len(bounded._hits) == 1


def two_parts(path):
    """A multipolygon of two outer squares far apart, a cafe in each and one between them."""
    nodes = [(1, 13.6000, 44.0000, {"amenity": "cafe"}), (2, 13.6100, 44.0100, {"amenity": "cafe"}),
             (3, 13.6050, 44.0050, {"amenity": "cafe"}),
             (10, 13.5990, 43.9990, {}), (11, 13.5990, 44.0010, {}), (12, 13.6010, 44.0010, {}),
             (13, 13.6010, 43.9990, {}),
             (20, 13.6090, 44.0090, {}), (21, 13.6090, 44.0110, {}), (22, 13.6110, 44.0110, {}),
             (23, 13.6110, 44.0090, {})]
    ways = [(100, [10, 11, 12, 13, 10], {}), (101, [20, 21, 22, 23, 20], {})]
    relations = [(900, [(1, 100, "outer"), (1, 101, "outer")],
                  {"type": "multipolygon", "landuse": "military", "name": "Two parts"})]
    return packworld.write_pbf(path, nodes, ways, relations=relations)


def test_an_area_of_several_outlines_holds_what_each_holds(tmp_path):
    whole = pack.read_area([("testland", two_parts(tmp_path / "two.osm.pbf"))], BOX)[1]
    found = run(whole, "rel[name='Two parts'];\nmap_to_area->.a;\nnode(area.a)[amenity];\nout;")
    assert ids(found) == ["node/1", "node/2"]  # the second outline's cafe too, not the one between


def test_every_query_running_can_be_stopped_at_once():
    first, second = qlrun.Budget(20), qlrun.Budget(20)
    qlrun._runs.update({"route-1": first, "thing-2": second})
    try:
        assert qlrun.cancel("all") and first.cancel.is_set() and second.cancel.is_set()
    finally:
        qlrun._runs.pop("route-1", None)
        qlrun._runs.pop("thing-2", None)
    assert qlrun.cancel("all") is False


def test_a_clue_s_query_is_read_once_for_every_clue_naming_it():
    text = "node[amenity=cafe];\nout;  "
    qlrun._misread.cache_clear()
    for _ in range(3):
        assert qlrun.name_of(text) == qlrun.NAME_PREFIX + text.strip()
    assert qlrun._misread.cache_info().misses == 1
    with pytest.raises(ql.QLError, match="number"):
        qlrun.name_of("node(if: number());out;")
    with pytest.raises(ql.QLError):
        qlrun.name_of("node(if: number());out;")


def test_a_query_thing_cut_at_its_caps_says_so_and_waits_its_turn(poi_world, monkeypatch):
    prepared, stack = poi_world
    name = qlrun.name_of("nwr[amenity=place_of_worship];\nout;")
    monkeypatch.setattr(qlrun, "ELEMENTS_MAX", 1)
    view = t.view(prepared, stack, name, "worship")
    assert len(view.stack.points["worship"]) == 1 and qlrun.CUT_SAY in view.says
    shown = features.features(prepared, stack, query_text="nwr[amenity=place_of_worship];\nout;")
    assert shown["truncated"] and qlrun.CUT_SAY in shown["note"]
    script = qlrun.parse_for(prepared, "nwr[shop];\nout;")
    qlrun._one.acquire()
    try:
        with pytest.raises(qlrun.Refused, match="another query is running"):
            qlrun.elements_of(prepared, script, {"state": "none"}, None, wait_s=0.01)
    finally:
        qlrun._one.release()


@pytest.mark.parametrize("query", [
    'way[building](if: number(t["building:levels"]) >= 5);\nout;',
    'nwr[building](if: t["height"] > 20);\nout;',
    'way[building](if: 2 <= number(t["min_height"]))(if: number(t["building:levels"]) < 9);\nout;',
    'way[building](if: number(t["building:levels"]) == 3);\nout;',
    'way[building]["building:levels">=5];\nout;',
])
def test_a_storeys_test_over_buildings_needs_no_pack(query):
    assert qlrun.check(query)["tiles"] is True


@pytest.mark.parametrize("query", [
    'node[building](if: number(t["building:levels"]) >= 5);\nout;',  # a node holds no footprint
    'way(if: number(t["building:levels"]) >= 5);\nout;',  # no [building]
    'way[building=yes](if: number(t["building:levels"]) >= 5);\nout;',  # a value, not the key there
    'way[building][name](if: number(t["height"]) > 1);\nout;',  # another tag beside
    'way[building](if: number(t["roof:levels"]) > 1);\nout;',  # a key the footprints don't say
    'way[building](if: number(t["building:levels"]) >= 5 && number(t["height"]) > 10);\nout;',  # two tests in one
    'way[building](if: number(t["building:levels"]) * 3 > 10);\nout;',  # arithmetic
    'way[building](if: is_tag("height"));\nout;',  # another evaluator
    'node[man_made=mast](if: number(t["height"]) > 20);\nout;',  # a mast's height: only a pack holds it
])
def test_a_number_test_past_those_limits_needs_the_pack(query):
    checked = qlrun.check(query)
    assert checked["tiles"] is False and checked["tiles_why"].startswith("Needs an OpenStreetMap country pack")


def test_a_storeys_test_reads_the_footprints_of_the_area(tiled):
    prepared, stack = tiled
    told = int(np.isfinite(np.asarray(stack.footprint_height_m, dtype=np.float64)).sum())
    ran = qlrun.run(prepared, 'way[building](if: number(t["height"]) > 0);\nout;')
    assert ran["ok"] and ran["source"] == t.TILES and len(ran["elements"]) == told
    assert qlrun.FOOTPRINTS_SAY in ran["says"]
    assert ql.number_clause(ql.parse('node(if: 3 <= number(t["k"]));out;').body[0].filters[0].expr) == \
        filters.Clause("ge", "k", "3")


def test_a_querys_points_under_an_area_kind_are_small_things_of_it_and_no_line() -> None:
    """An address node or a café drawn as a node, a query's point read as buildings, is a house there: a
    square POINT_AREA_M wide, an outline the pattern counts; read as roads it is nothing, as a tower a point."""
    from azimut.engine.landmarks import grid as g

    area = [(13.60, 44.00), (13.60, 44.01), (13.61, 44.01), (13.61, 44.00)]
    grid = g.Grid.around(area, 12.5, margin_m=200.0)
    lat, lon = grid.latlon(np.array([100.0, -150.0]), np.array([50.0, 80.0]))
    points = [{"type": "Point", "coordinates": [float(lon[0]), float(lat[0])]},
              {"type": "MultiPoint", "coordinates": [[float(lon[1]), float(lat[1])]]}]
    houses = qlrun.lay(points, grid, "buildings", data.OSM)
    assert len(houses.outlines) == 2
    middles = np.array([o.mean(axis=0) for o in houses.outlines])
    assert np.allclose(sorted(middles[:, 0]), [-150.0, 100.0], atol=0.5)
    sides = [float(np.ptp(o[:, 0])) for o in houses.outlines]
    assert np.allclose(sides, qlrun.POINT_AREA_M, atol=0.5)
    assert houses.presence is not None and houses.presence.max() > 0
    assert not qlrun.lay(points, grid, "road", data.OSM).outlines
    assert len(qlrun.lay(points, grid, "tower", data.OSM).points) == 2
