"""Overpass tag filters for clues and Pattern things (engine/landmarks/filters.py) and pasted Overpass Turbo
queries (engine/landmarks/overpassql.py): the language, the patterns refused, the evaluation on a country
pack written here and on the made-up world's tiles, and a filtered clue scored and searched by pattern.
No network."""

from __future__ import annotations

import math

import numpy as np
import pytest

import landmarksworld as world
import test_landmarks_tags as tagged_world
import test_landmarks_tags_pack as packworld
from azimut.engine import peaks
from azimut.engine.landmarks import data, explain, features, filters, overpassql, pack, pattern, score
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import tags as t
from azimut.engine.landmarks.above import Cache

# -- the language --------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "clauses"), [
    ("[shop]", [("has", "shop", "", False)]),
    ("[!shop]['amenity']", [("not", "shop", "", False), ("has", "amenity", "", False)]),
    ("[shop=bakery]", [("eq", "shop", "bakery", False)]),
    ('["shop"!="bakery"][shop]', [("ne", "shop", "bakery", False), ("has", "shop", "", False)]),
    ('[name~"^BLA"]', [("re", "name", "^BLA", False)]),
    ('[name~"^bla",i]', [("re", "name", "^bla", True)]),
    ("[name!~'BLI$', I][shop]", [("nre", "name", "BLI$", True), ("has", "shop", "", False)]),
    ('[~"^name"~"BLA",i]', [("kre", "^name", "BLA", True)]),
    ("[height>20]", [("gt", "height", "20", False)]),
    ("[building:levels>=3]", [("ge", "building:levels", "3", False)]),
    ("[ele<-1.5]", [("lt", "ele", "-1.5", False)]),
    ("[width<=4]", [("le", "width", "4", False)]),
    ('["name:en"="Al \\"Nur\\""]', [("eq", "name:en", 'Al "Nur"', False)]),
    (r'["a b"="tab\there"]', [("eq", "a b", "tab\there", False)]),
    ("  [ shop ] [ name ~ 'x' ]  ", [("has", "shop", "", False), ("re", "name", "x", False)]),
])
def test_every_bracket_form_reads(text, clauses):
    found = filters.parse(text)
    assert [(c.op, c.key, c.value, c.icase) for c in found.clauses] == clauses
    assert found.elements == filters.ELEMENTS
    again = filters.parse(found.text)  # written back, it reads the same
    assert again == found


@pytest.mark.parametrize(("text", "elements", "written"), [
    ("node[shop]", {"node"}, "node[shop]"),
    ("way[highway]", {"way"}, "way[highway]"),
    ("relation[landuse]", {"relation"}, "relation[landuse]"),
    ("rel[landuse]", {"relation"}, "relation[landuse]"),
    ("nwr[shop]", {"node", "way", "relation"}, "[shop]"),
    ("NW[shop]", {"node", "way"}, "nw[shop]"),
    ("wr[shop]", {"way", "relation"}, "wr[shop]"),
    ("nr[shop]", {"node", "relation"}, "nr[shop]"),
])
def test_an_element_type_narrows_what_is_read(text, elements, written):
    found = filters.parse(text)
    assert found.elements == frozenset(elements) and found.text == written


def test_a_filter_that_is_one_tag_is_named_as_the_tag():
    assert filters.parse("[religion=muslim]").tag == "religion=muslim"
    assert filters.parse("[shop]").tag == "shop=*"
    assert filters.parse("node[shop]").tag is None and filters.parse("[shop][name]").tag is None
    assert filters.name_of("[religion=muslim]") == "religion=muslim"
    assert filters.name_of('[shop][name~"^BLA"]') == '[shop][name~"^BLA"]'
    assert filters.is_filter('[shop][name~"^BLA"]') and not filters.is_filter("shop=bakery")
    assert not filters.is_filter("road") and not filters.is_filter("[shop")


@pytest.mark.parametrize(("text", "said"), [
    ("", "one [bracket]"),
    ("shops[x]", "not an element"),  # a bare `shop` reads as [shop] (`filters.typed`)
    ("area[name=Yemen]", "draw it on the map"),
    ("[shop", "closing ]"),
    ("[shop=", "a value is missing"),
    ('[name="open', "never closes"),
    ("[!shop]", "not only what it lacks"),
    ("[name~x,j]", "the only flag is i"),
    ("[height>tall]", "compares with a number"),
    ("[shop] x", "[brackets]"),
    ("[k]" * 13, "12 brackets"),
    ("[k=" + "v" * 600 + "]", "500 characters"),
    ('[name~"(a+)+b"]', "could take for ever"),
    ('[name~"(a|ab)*c"]', "could take for ever"),
    ('[name~"((ab)*)+"]', "could take for ever"),
    ('[name~"(?=x)y"]', "look ahead or behind"),
    ('[name~"(?<!x)y"]', "look ahead or behind"),
    ('[name~"(a)\\\\1"]', "refer back"),
    ('[name~"a{2000}"]', "100 times"),
    ('[name~"a{0,1000}"]', "100 times"),
    ('[name~"a.*b.*c.*d.*"]', "2 repetitions"),
    ('[name~"a*a*a*b"]', "2 repetitions"),
    # nested repetitions, an optional one included: each holds the server for seconds to ages
    ('[name~"(?:a?){30}a{30}"]', "could take for ever"),
    ('[name~"(\\w+\\s?)*$"]', "could take for ever"),
    ('[name~"(.*a){20}"]', "could take for ever"),
    ('[name~"(x?)?y"]', "could take for ever"),
    ('[name~"a{99999999999}"]', "is not a pattern"),
    ("[name=" + "x" * 300 + "]", "255 characters"),
    ("[height>" + "9" * 40 + "]", "30 digits"),
    ('[name~"(unclosed"]', "is not a pattern"),
    ("[~x~y][~\"\"~y]", "1 to 200"),
])
def test_a_filter_that_does_not_read_or_could_run_away_is_refused(text, said):
    with pytest.raises(filters.FilterError, match=said.replace("[", r"\[").replace("(", r"\(")):
        filters.parse(text)
    checked = filters.check(text)
    assert checked["ok"] is False and said.split()[0].strip("[(") in checked["error"]


def test_safe_patterns_pass():
    for text in ('[name~"^(Al|El) "]', '[name~"[A-Z]+ [0-9]{1,3}$"]', '[name~"(ab)+"]', '[name~"^BLA|BLI$",i]'):
        filters.parse(text)


def test_a_value_starts_with_its_number():
    assert filters.number("20") == 20 and filters.number("20.5 m") == 20.5 and filters.number("3,5") == 3.5
    assert filters.number("tall") is None and filters.number(" -4") == -4


# -- a country pack ------------------------------------------------------------------------------


SHOPS = (13.6040, 44.0050)


def shops_world(path):
    """Shops named BLAxx, xxBLI, bla-lower and Other, a nameless shop, a fuel station drawn as a way, tall
    buildings and a military relation, all in the made-up area."""
    lat, lon = SHOPS
    nodes = [
        (1, lat, lon, {"shop": "bakery", "name": "BLAnc Pain"}),
        (2, lat + 0.0005, lon, {"shop": "convenience", "name": "Chez BLI"}),
        (3, lat + 0.0010, lon, {"shop": "clothes", "name": "blaze"}),
        (4, lat + 0.0015, lon, {"shop": "bakery", "name": "Other"}),
        (5, lat + 0.0020, lon, {"shop": "kiosk"}),
        (6, lat + 0.0025, lon, {"amenity": "fuel", "name": "BLA fuel"}),
        (10, lat, lon + 0.001, {}), (11, lat, lon + 0.0012, {}), (12, lat + 0.0002, lon + 0.0012, {}),
        (13, lat + 0.0002, lon + 0.001, {}),
        (20, lat - 0.001, lon, {}), (21, lat - 0.001, lon + 0.0003, {}), (22, lat - 0.0008, lon + 0.0003, {}),
        (23, lat - 0.0008, lon, {}),
        (30, lat - 0.002, lon, {}), (31, lat - 0.002, lon + 0.0003, {}), (32, lat - 0.0018, lon + 0.0003, {}),
        (33, lat - 0.0018, lon, {}),
        (40, lat - 0.003, lon, {}), (41, lat - 0.003, lon + 0.001, {}), (42, lat - 0.0025, lon + 0.001, {}),
    ]
    ways = [
        (100, [10, 11, 12, 13, 10], {"amenity": "fuel", "name": "Big BLI fuel"}),
        (101, [20, 21, 22, 23, 20], {"building": "yes", "height": "25 m", "building:levels": "8"}),
        (102, [30, 31, 32, 33, 30], {"building": "yes", "height": "6", "building:levels": "2"}),
        (103, [40, 41, 42, 40], {}),
    ]
    relations = [(900, [(1, 103, "outer")], {"type": "multipolygon", "landuse": "military", "name": "Camp BLA"})]
    return packworld.write_pbf(path, nodes, ways, relations=relations)


@pytest.fixture()
def shops(tmp_path):
    return pack.index_area([("testland", shops_world(tmp_path / "shops.osm.pbf"))], packworld.BOX)


def _names(found, things):
    names = np.flatnonzero(found.keys == "name")
    out = []
    for i in things.tolist():
        rows = (found.tag_thing == i) & (found.tag_key == int(names[0]))
        out.append(str(found.values[found.tag_value[rows][0]]) if rows.any() else None)
    return sorted(out, key=str)


@pytest.mark.parametrize(("text", "names"), [
    ('[shop][name~"^BLA"]', ["BLAnc Pain"]),
    ('[shop][name~"BLI$"]', ["Chez BLI"]),
    ('[shop][name~"^BLA|BLI$"]', ["BLAnc Pain", "Chez BLI"]),
    ('[shop][name~"^bla",i]', ["BLAnc Pain", "blaze"]),
    ("[shop][!name]", [None]),
    ("[shop=bakery][name!=Other]", ["BLAnc Pain"]),
    ('[shop][name!~"^BLA"]', [None, "Chez BLI", "Other", "blaze"]),
    ('[~"^na"~"BLI"]', ["Big BLI fuel", "Chez BLI"]),
    ('node[amenity=fuel]', ["BLA fuel"]),
    ('way[amenity=fuel]', ["Big BLI fuel"]),
    ('[amenity=fuel][name~"BLA|BLI"]', ["BLA fuel", "Big BLI fuel"]),
    ("relation[landuse=military]", ["Camp BLA"]),
    ("way[landuse=military]", []),
])
def test_a_filter_picks_its_things_from_a_pack(shops, text, names):
    assert _names(shops, filters.select(shops, filters.parse(text))) == sorted(names, key=str)


def test_numbers_compare_where_a_value_starts_with_one(shops):
    tall = filters.select(shops, filters.parse("[height>20]"))
    assert len(tall) == 1 and shops.kind[tall[0]] == 2
    assert len(filters.select(shops, filters.parse("[building:levels>=2]"))) == 2
    assert len(filters.select(shops, filters.parse("[building:levels<2]"))) == 0
    assert len(filters.select(shops, filters.parse("[height<=6]"))) == 1


def test_a_reading_past_its_time_stops_with_a_reason(shops):
    with pytest.raises(filters.FilterError, match="too long"):
        filters.select(shops, filters.parse('[shop][name~"BLA"]'), budget_s=-1.0)


# -- tiles or pack -------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "tiles", "why"), [
    ('[shop][name~"^BLA"]', True, ""),
    ('[amenity=place_of_worship][name~"^Al"]', True, ""),
    ('[highway~"primary|secondary"]', True, ""),
    ('[name~"^BLA"]', True, ""),
    ("[man_made=mast]", False, "don't carry man_made"),
    ("[shop=jewelry]", True, ""),  # OpenMapTiles' poi layer holds every shop value it maps
    ("[shop=pawnbroker]", False, "don't carry shop as asked"),  # and none it does not
    ('way[highway=primary][name~"Taiz"]', False, "names on points of interest"),
    ("[shop][!name]", True, ""),
    ("[amenity][!shop]", False, "has no shop"),
    ("[height>20]", False, "no height to compare"),
    ("relation[landuse=military]", False, "relation from a way"),
    ('[power=tower][name~"x"]', False, "names on points of interest"),
])
def test_the_tiles_answer_what_they_carry_and_the_pack_the_rest(text, tiles, why):
    plan, said = filters.tile_plan(filters.parse(text))
    assert (plan is not None) == tiles
    assert why in said
    checked = filters.check(text)
    assert checked["needs_pack"] == (not tiles)


def test_a_filter_suggests_the_kind_it_reads_as():
    assert filters.suggest(filters.parse("[religion=muslim][name~x]")) == "worship"
    assert filters.suggest(filters.parse('[shop][name~"x"]')) == "tower"
    assert filters.suggest(filters.parse("[man_made=mast]")) == "tower"
    assert filters.suggest(filters.parse("way[height>3]")) == "road"
    assert filters.suggest(filters.parse("relation[height>3]")) == "field"
    assert filters.suggest(filters.parse("[height>3]")) is None


def test_a_filter_is_said_by_what_it_names():
    assert explain.found('[shop][name~"^BLA",i]', 300, 90) == 'A shop with [name~"^BLA",i] 300 m away at 90°'
    assert explain.found("[height>20]", 50, 10) == "Something matching [height>20] 50 m away at 10°"
    assert explain.unloaded('[amenity=fuel][name~"x"]') == (
        'No fuel stations with [name~"x"] in the map data round this area: it counts neither way.')
    assert t.plural("[height>20]") == "Things matching [height>20]"
    assert t.named('[shop][name~"x"]') and not t.named("road")


# -- on the made-up world's tiles ----------------------------------------------------------------


@pytest.fixture()
def tiled(tmp_workspace, monkeypatch):
    data.forget()
    t.forget()
    features.forget()
    pack.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    monkeypatch.setattr(peaks, "fetch_vector_tile", lambda z, x, y: (tagged_world.tile(z, x, y), world.TEMPLATE))
    monkeypatch.setattr(data, "_base_fetch", tagged_world.base)
    prepared, stack = world.built()
    world.offline(monkeypatch)
    yield prepared, stack
    data.forget()
    t.forget()
    features.forget()
    pack.forget()


def test_a_tile_filter_keeps_the_mosque_by_its_name(tiled):
    prepared, stack = tiled
    named = t.view(prepared, stack, '[amenity=place_of_worship][name~"^Al-"]', "worship")
    points = named.stack.points["worship"]
    x, y = stack.grid.xy(np.array(world.MOSQUE[0]), np.array(world.MOSQUE[1]))
    assert len(points) == 1 and math.hypot(points[0, 0] - x, points[0, 1] - y) < 20
    unnamed = t.view(prepared, stack, "[amenity=place_of_worship][!name]", "worship")
    cx, cy = stack.grid.xy(np.array(tagged_world.CHURCH[0]), np.array(tagged_world.CHURCH[1]))
    church = unnamed.stack.points["worship"]
    assert len(church) == 1 and math.hypot(church[0, 0] - cx, church[0, 1] - cy) < 20
    roads = t.view(prepared, stack, '[highway~"primary|track"]', "road")
    assert roads.stack.presence["road"].any() and roads.version == ""


def test_counts_and_the_map_read_a_filter(tiled):
    prepared, stack = tiled
    shown = features.features(prepared, stack, filter_text='[religion][name~"nur",i]')
    assert shown["count"] == 1 and shown["filter"] == '[religion][name~"nur",i]' and shown["source"] == "OpenStreetMap tiles"
    assert shown["features"][0]["properties"]["filter"] == '[religion][name~"nur",i]'
    one_tag = features.features(prepared, stack, filter_text="[religion=christian]")
    assert one_tag["count"] == 1 and one_tag["tag"] == "religion=christian"  # read as the tag
    wanting = features.features(prepared, stack, filter_text="[man_made=mast][height>20]")
    assert wanting["count"] == 0 and "an OpenStreetMap country pack has them" in wanting["note"]
    with pytest.raises(ValueError):
        features.features(prepared, stack, filter_text="[shop")


def test_a_filtered_clue_is_scored_on_what_it_keeps(tiled):
    prepared, stack = tiled
    area = data.area_of(prepared)
    name = filters.name_of('[amenity=place_of_worship][name~"^Al-"]')
    clue = g.Clue("c1", "worship", bearing=0.0, band="near", tag=name)
    result = score.score(stack, area, [clue], tags={(name, "worship"): t.view(prepared, stack, name, "worship")})
    line = result["spots"][0]["clues"][0]
    assert line["state"] == "found" and line["why"].startswith("A place of worship with [name~")
    x, y = stack.grid.xy(np.array(line["at"][0]), np.array(line["at"][1]))
    mx, my = stack.grid.xy(np.array(world.MOSQUE[0]), np.array(world.MOSQUE[1]))
    assert math.hypot(float(x - mx), float(y - my)) < 30


def test_a_filtered_item_is_searched_by_pattern(tiled):
    prepared, stack = tiled
    area = data.area_of(prepared)
    name = filters.name_of('[amenity=place_of_worship][name~"^Al-"]')
    items = [pattern.Item("a", "worship", name)]
    result = pattern.search(stack, area, items, 300.0, cache=Cache(),
                            views={(name, "worship"): t.view(prepared, stack, name, "worship")})
    assert result["spots"] and result["unloaded"] == []
    best = result["spots"][0]
    x, y = stack.grid.xy(np.array(best["lat"]), np.array(best["lon"]))
    mx, my = stack.grid.xy(np.array(world.MOSQUE[0]), np.array(world.MOSQUE[1]))
    assert math.hypot(float(x - mx), float(y - my)) <= 300


def test_a_filter_the_tiles_cannot_answer_reads_a_pack(packworld_area):
    prepared, stack = packworld_area
    pack.area_state(prepared)
    assert pack.wait_idle(10)
    view = t.view(prepared, stack, '[man_made=mast][name~"^tower",i]', "tower")
    assert view.unread == "" and len(view.stack.points["tower"]) == 1 and view.version
    none = t.view(prepared, stack, '[man_made=mast][name~"^nothing"]', "tower")
    assert len(none.stack.points["tower"]) == 0
    assert features.features(prepared, stack, filter_text="[height>20]")["count"] == 1
    assert features.features(prepared, stack, filter_text="[height>50]")["count"] == 0


@pytest.fixture()
def packworld_area(geofabrik, monkeypatch):
    data.forget()
    t.forget()
    features.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    pack.check(packworld.AREA)
    pack.start("testland/west")
    assert pack.wait_idle(10)
    prepared, stack = world.built()
    world.offline(monkeypatch)
    yield prepared, stack
    data.forget()
    t.forget()
    features.forget()


geofabrik = packworld.geofabrik


# -- a pasted Overpass Turbo query ------------------------------------------------------------------


TURBO = """
/*
This has been generated by the overpass-turbo wizard.
*/
[out:json][timeout:25];
{{geocodeArea:Yemen}}->.searchArea;
(
  node["amenity"="fuel"](area.searchArea);
  way["amenity"="fuel"](area.searchArea);
  relation["amenity"="fuel"](area.searchArea);
)->.fuel;
node(around.fuel:300)["man_made"="water_tower"];
nwr["shop"]["name"~"^BLA|BLI$",i]({{bbox}});
way(if: number(t["building:levels"]) >= 3)["building"];
node(id:123,456);
node(around:50.5)["amenity"="atm"];
node(around:200,13.6,44.0)["amenity"="bank"];
out body;
>;
out skel qt;
"""


def test_a_pasted_turbo_query_maps_to_things_and_pairs():
    said = overpassql.parse_query(TURBO)
    things = {thing["id"]: thing for thing in said["things"]}
    assert things["q1"]["filter"] == "[amenity=fuel]" and things["q1"]["tag"] == "amenity=fuel"
    assert things["q2"]["filter"] == "node[man_made=water_tower]" and things["q2"]["kind"] == "tower"
    assert things["q3"]["filter"] == '[shop][name~"^BLA|BLI$",i]' and things["q3"]["needs_pack"] is False
    # building floors are read from the area's footprints (Overture's num_floors) before a pack
    assert things["q4"]["filter"] == "way[building:levels>=3][building]" and things["q4"]["needs_pack"] is False
    assert things["q4"]["kind"] == "buildings"
    assert things["q5"]["filter"] == "node[amenity=atm]"
    # around with no set is round the statement just before, here node(id:...), which maps to no thing
    assert said["pairs"] == [{"a": "q1", "b": "q2", "within_m": 300.0}]
    assert any("named Yemen" in note for note in said["notes"])
    assert any("{{bbox}}" in note for note in said["notes"])
    whys = {item["text"]: item["why"] for item in said["skipped"]}
    assert "setting" in whys["[out:json][timeout:25]"]
    assert "prints" in whys["out body"] and "prints" in whys["out skel qt"] and "members" in whys[">"]
    assert "(id:123,456)" in whys and "around a point" in whys['node(around:200,13.6,44.0)["amenity"="bank"]']
    assert "the statement before" in whys['node(around:50.5)["amenity"="atm"]']
    assert len(said["things"]) == 6 and things["q6"]["filter"] == "node[amenity=bank]"  # its point is set aside
    paired = overpassql.parse_query('node[amenity=fuel];node(around:50)[amenity=atm];')
    assert paired["pairs"] == [{"a": "q1", "b": "q2", "within_m": 50.0}]


def test_a_pasted_query_s_parts_that_do_not_map_are_said():
    # read by the one Overpass parser (ql.read_parts): what does not read is said in its words
    for query, said in (('node(user:"someone");', "cannot be answered locally"), ("way[highway;", "is missing"),
                        ("foo bar;", "does not read"), ("( node[a]; - node[b]; );", "difference"),
                        ("node;", "name what to look for"), ("way(1,2,3,4)[a]; .b out;", "names a set again"),
                        ("node[a];\nmake x n=1;", "computes rather than asks"),
                        ("node(around:100,{{center}})[shop];", "around a point")):
        mapped = overpassql.parse_query(query)
        assert any(said in item["why"] for item in mapped["skipped"]), query
    assert overpassql.parse_query('node[amenity=fuel]')["things"][0]["filter"] == "node[amenity=fuel]"
    # a part that does not read leaves the rest mapped, and a set named again is the statement before
    kept = overpassql.parse_query('node(uid:1);\nnode[amenity=fuel]->.f;\n.f;\nway(around:30)[highway];')
    assert [thing["filter"] for thing in kept["things"]] == ["node[amenity=fuel]", "way[highway]"]
    assert kept["pairs"] == [{"a": "q1", "b": "q2", "within_m": 30.0}]
    assert kept["skipped"][0]["text"] == "node(uid:1)"
    flipped = overpassql.parse_query('way(if: 3 <= number(t["building:levels"]))[building];')
    assert flipped["things"][0]["filter"] == "way[building:levels>=3][building]"
    with pytest.raises(ValueError):
        overpassql.parse_query("x" * (overpassql.TEXT_MAX + 1))


@pytest.mark.parametrize(("typed", "written"), [
    ("amenity=cafe", "[amenity=cafe]"),
    ("shop=bakery", "[shop=bakery]"),
    ("shop~bak", '[shop~"bak"]'),
    ("name~^Al", '[name~"^Al"]'),
    ("amenity", "[amenity]"),
    ("highway=*", "[highway]"),
    ("amenity==cafe", "[amenity=cafe]"),
    ("shop=bakery and name~Bla", '[shop=bakery][name~"Bla"]'),
    ("node amenity=cafe", "node[amenity=cafe]"),
    ('"name:en"="Al Nur"', '[name:en="Al Nur"]'),
    ("shop and !name", "[shop][!name]"),
    ("[shop=bakery]", "[shop=bakery]"),
])
def test_a_turbo_wizard_s_bare_tags_are_read_as_brackets(typed, written):
    checked = filters.check(typed)
    assert checked["ok"], checked
    assert checked["filter"] == filters.parse(written).text


@pytest.mark.parametrize(("typed", "said"), [
    ("name=Al Nur", 'Put it in brackets: [name="Al Nur"]'),
    ("amenity=cafe or amenity=bar", "Put it in brackets"),
    ("!name=x", "Put it in brackets: [name=x] or [!name]"),
    ("amenity!=cafe", "one thing it looks for"),  # the caps still hold
    ("name~(a+)+", "could take for ever"),
])
def test_a_bare_form_read_two_ways_says_how_to_write_it(typed, said):
    checked = filters.check(typed)
    assert checked["ok"] is False and said in checked["error"]


def test_bare_words_stay_kinds_where_a_clue_names_them():
    assert filters.is_filter("road") is False and t.named("road") is False
    assert filters.name_of("amenity=cafe") == "amenity=cafe" and filters.name_of("shop~bak") == '[shop~"bak"]'
    assert filters.reads_as("amenity=place_of_worship") == "worship"
