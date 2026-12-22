"""Overpass QL read into statements (engine/landmarks/ql.py): queries shaped as Overpass Turbo's wizard and
the Overpass wiki write them parse as they are, Turbo's shortcuts expand, what no local run can answer is
refused by name, and a text that does not read says where. No network."""

from __future__ import annotations

import datetime as dt
import math
import time

import pytest

from azimut.engine.landmarks import ql, qlrun

BOX = (13.5, 43.9, 13.7, 44.1)
CENTER = (13.6, 44.0)


def _parse(text: str) -> ql.Script:
    return ql.parse(text, bbox=BOX, center=CENTER)


#: Queries as Turbo's wizard writes them and as the Overpass wiki's examples do.
CORPUS = {
    "wizard": """[out:json][timeout:25];
// gather results
(
  node["amenity"="drinking_water"]({{bbox}});
  way["amenity"="drinking_water"]({{bbox}});
  relation["amenity"="drinking_water"]({{bbox}});
);
// print results
out body;
>;
out skel qt;""",
    "nwr geom": '[out:json][timeout:25];\nnwr["tourism"="museum"]({{bbox}});\nout geom;',
    "geocodeArea": '[out:json][timeout:25];\n{{geocodeArea:Berlin}}->.searchArea;\n'
                   'nwr["amenity"="cafe"](area.searchArea);\nout center;',
    "geocodeId": "{{geocodeId:Yemen}}->.a;\nnode(area.a)[place=city];\nout;",
    "area by name": 'area[name="Sanaa"][admin_level=4]->.a;\nnode(area.a)[amenity=place_of_worship];\nout;',
    "around a set": "node[amenity=pharmacy]({{bbox}})->.p;\nnode(around.p:200)[amenity=hospital];\nout;",
    "around a point": "node(around:500,{{center}})[amenity];\nout;",
    "count in csv": '[out:csv(::count, ::"count:nodes", ::"count:ways")];\nnwr[building]({{bbox}});\nout count;',
    "csv": '[out:csv(::id, ::lat, ::lon, name; true; ";")];\nnode[amenity=cafe]({{bbox}});\nout;',
    "if length": "way[highway](if: length() > 1000)({{bbox}});\nout geom;",
    "make stat": 'way[building]({{bbox}});\nmake stat count=count(ways), levels=sum(t["building:levels"]);\nout;',
    "for": 'nwr[amenity]({{bbox}});\nfor (t["amenity"]) {\n  make stat amenity=_.val, count=count(nwr);\n  out;\n}',
    "foreach": "rel[boundary=administrative][admin_level=8]({{bbox}});\nforeach -> .r {\n  .r out center;\n"
               '  node(r.r:"admin_centre");\n  out;\n}',
    "is_in": "is_in(48.856,2.352)->.a;\narea.a[admin_level=8];\nout;",
    "map_to_area": 'rel[name="Old pit"];\nmap_to_area->.a;\nnode(area.a);\nout;',
    "convert": 'way[highway=primary]({{bbox}});\nconvert road ::id = id(), name = t["name"], length = length();\nout;',
    "difference": "(\n  way[highway]({{bbox}});\n  - way[highway=footway]({{bbox}});\n);\nout geom;",
    "key regex": 'node[~"^name:.*$"~"."]({{bbox}});\nout;',
    "style": "node[amenity=cafe]({{bbox}});\nout;\n{{style:\nnode[amenity=cafe] { color: red; fill-color: #ff0000; }\n}}",
    "poly": 'node(poly:"50.7 7.1 50.7 7.2 50.75 7.15")[amenity];\nout;',
    "up twice": "node(id:1);\n<<;\nout;",
    "out modifiers": "node[amenity]({{bbox}});\nout body geom qt 10;\nout ids;\nout tags center;",
    "union down": "way[highway=primary]({{bbox}});\n(._;>;);\nout;",
    "named down": "way[highway]({{bbox}})->.a;\n.a > ->.b;\n.b out skel;",
    "bn": "node[amenity=fuel]({{bbox}})->.f;\nway(bn.f);\nrel(bn);\nout;",
    "if else": "node[amenity=cafe]({{bbox}});\nif (count(nodes) > 0) {\n  out;\n} else {\n"
               "  way[amenity=cafe]({{bbox}});\n  out center;\n}",
    "evaluators": 'node[name](if: is_number(t["ele"]) && number(t["ele"]) > 1000);\nout;',
    "bbox setting": "[bbox:13.5,43.9,13.7,44.1];\nnode[amenity];\nout;",
    "xml": "[out:xml][maxsize:1073741824][timeout:90];\nway[building](around:100,{{center}});\nout bb;",
    "date": 'node[amenity]({{bbox}});\nmake x when="{{date}}", before="{{date:3 days}}";\nout;',
    "define": "{{tag=amenity}}\nnode[{{tag}}=cafe]({{bbox}});\nout;",
    "ternary": 'way[building]({{bbox}});\nconvert b h = is_tag("height") ? number(t["height"]) '
               ': 3 * number(t["building:levels"]);\nout;',
    "set aggregators": 'node[amenity]({{bbox}})->.a;\nmake s names=a.set(t["name"]), n=a.count(nodes), '
                       'top=a.max(number(t["ele"]));\nout;',
    "lrs": 'node[cuisine]({{bbox}});\nconvert c pizza=lrs_in("pizza", t["cuisine"]);\nout;',
    "pivot": 'area[name="Sanaa"]->.a;\nrel(pivot.a);\nout geom;',
    "members by role": 'rel[type=route][route=bus]({{bbox}});\nway(r:"forward");\nout geom;',
    "bw br": "way[highway=primary]({{bbox}});\nrel(bw);\nrel(br);\nout;",
    "ids": "node(id:1,2,3);\nway(100);\nout;",
    "comments": "/* a comment */\nnode[amenity=cafe]({{bbox}}); // trailing\nout;",
    "down twice": "rel[type=multipolygon]({{bbox}});\n>>;\nout skel;",
}


@pytest.mark.parametrize("name", sorted(CORPUS))
def test_a_turbo_query_parses_as_it_is(name):
    script = _parse(CORPUS[name])
    assert script.body and ql._count(script.body) >= 2


def test_what_a_query_reads_into():
    script = _parse(CORPUS["wizard"])
    union, out, down, skel = script.body
    assert isinstance(union, ql.Union) and [q.types for q in union.body] == [
        frozenset({"node"}), frozenset({"way"}), frozenset({"relation"})]
    bbox = union.body[0].filters[1]
    assert isinstance(bbox, ql.BBoxFilter) and (bbox.south, bbox.west, bbox.north, bbox.east) == BOX
    assert isinstance(out, ql.Out) and out.verbosity == "body"
    assert isinstance(down, ql.Recurse) and down.op == ">"
    assert isinstance(skel, ql.Out) and (skel.verbosity, skel.sort) == ("skel", "qt")
    assert script.settings.timeout == 25 and script.settings.out == "json"
    around = _parse(CORPUS["around a set"]).body[1].filters
    assert any(isinstance(f, ql.AroundFilter) and f.set == "p" and f.radius == 200 for f in around)
    point = next(f for f in _parse(CORPUS["around a point"]).body[0].filters if isinstance(f, ql.AroundFilter))
    assert point.points == (CENTER,) and point.radius == 500
    query = _parse(CORPUS["geocodeArea"]).body[0]
    assert isinstance(query, ql.Query) and query.geocode == ("geocodeArea", "Berlin") and query.into == "searchArea"
    out = _parse(CORPUS["out modifiers"]).body[1]
    assert (out.verbosity, out.geometry, out.sort, out.limit) == ("body", "geom", "qt", 10)
    role = _parse(CORPUS["foreach"]).body[1].body[1].filters[0]
    assert isinstance(role, ql.RecurseFilter) and (role.kind, role.set, role.role) == ("r", "r", "admin_centre")


def test_settings_and_csv_columns_are_read():
    csv = _parse(CORPUS["csv"]).settings.csv
    assert csv == ql.Csv(("::id", "::lat", "::lon", "name"), True, ";")
    counted = _parse(CORPUS["count in csv"]).settings.csv
    assert counted is not None and counted.fields == ("::count", "::count:nodes", "::count:ways")
    xml = _parse(CORPUS["xml"]).settings
    assert (xml.out, xml.maxsize, xml.timeout) == ("xml", 1073741824, 90)
    assert _parse(CORPUS["bbox setting"]).settings.bbox == BOX


def test_turbo_s_shortcuts_expand():
    now = dt.datetime(2026, 1, 10, 12, 0, tzinfo=dt.timezone.utc)
    text, css, notes = ql.expand('a({{bbox}}) b({{center}}) "{{date}}" "{{date:2 days}}"', bbox=BOX, center=CENTER,
                                 now=now)
    assert text == ('a(13.5000000,43.9000000,13.7000000,44.1000000) b(13.6000000,44.0000000) '
                    '"2026-01-10T12:00:00Z" "2026-01-08T12:00:00Z"')
    assert css == [] and notes
    defined = _parse(CORPUS["define"]).body[0]
    assert defined.filters[0].clause.key == "amenity"
    style = _parse(CORPUS["style"]).style
    assert style == [{"selector": "node[amenity=cafe]", "color": "red", "fill_color": "#ff0000"}] or (
        style[0]["color"] == "red" and style[0]["fill_color"] == "#ff0000")
    with pytest.raises(ql.QLError, match="not a Turbo shortcut"):
        _parse("node({{nothing}});out;")
    with pytest.raises(ql.QLError, match="needs an area drawn"):
        ql.parse("node({{bbox}});out;", bbox=None, center=None)


@pytest.mark.parametrize(("text", "said"), [
    ('[date:"2015-01-01T00:00:00Z"];\nnode[amenity];\nout;', "[date:] cannot be answered locally"),
    ('[diff:"2015-01-01T00:00:00Z"];\nnode[amenity];\nout;', "no history"),
    ('[adiff:"2015-01-01T00:00:00Z"];\nnode[amenity];\nout;', "no history"),
    ('node(newer:"2020-01-01T00:00:00Z")[amenity];\nout;', "no edit dates"),
    ('node(changed:"2020-01-01T00:00:00Z");\nout;', "no history of changes"),
    ('node(user:"someone")[amenity];\nout;', "no user names"),
    ("node(uid:42);\nout;", "no user ids"),
    ("node(id:1);\ncomplete { way(bn); }\nout;", "complete cannot be run locally"),
    ('retro("2020-01-01T00:00:00Z") { node(id:1); out; }', "retro cannot be run locally"),
    ('timeline(node, 1);\nout;', "timeline cannot be run locally"),
])
def test_what_no_local_run_can_answer_is_refused_by_name(text, said):
    with pytest.raises(ql.QLError, match=said.replace("[", r"\[").replace("]", r"\]")):
        _parse(text)


@pytest.mark.parametrize(("text", "line", "col"), [
    ("node[amenity=cafe]\nout;", 2, 1),
    ("node[amenity=cafe;\nout;", 1, 18),
    ("node(around:abc)[amenity];", 1, 13),
    ("nodes[amenity];", 1, 1),
    ("node[amenity]; out wrong;", 1, 20),
    ("(node[a];\nway[b];\nout;", 3, 5),
])
def test_a_text_that_does_not_read_says_where(text, line, col):
    with pytest.raises(ql.QLError) as caught:
        _parse(text)
    assert caught.value.json()["line"] == line
    assert abs(caught.value.json()["col"] - col) <= 2, caught.value.json()


def test_the_text_and_its_nesting_are_bounded():
    with pytest.raises(ql.QLError, match="characters at most"):
        _parse("node;" * (ql.TEXT_MAX // 5 + 1))
    with pytest.raises(ql.QLError, match="statements"):
        _parse("node[a];" * (ql.STATEMENTS_MAX + 1))
    with pytest.raises(ql.QLError, match="deep"):
        _parse("(" * (ql.DEPTH_MAX + 1) + "node[a];" + ");" * (ql.DEPTH_MAX + 1))
    with pytest.raises(ql.QLError, match="deep"):
        _parse("node(if: " + "(" * 200 + "1" + ")" * 200 + ");out;")
    with pytest.raises(ql.QLError, match="deep"):
        _parse("node(if: " + "!" * 200 + "1);out;")
    with pytest.raises(ql.QLError, match="split its chain"):
        _parse("node(if: 1" + " + 1" * 300 + ");out;")
    assert _parse("node(if: 1" + " + 1" * 30 + ");out;")  # a long sum that still reads


def test_a_query_is_checked_as_it_is_typed():
    said = qlrun.check(CORPUS["wizard"])
    assert said == {"ok": True, "errors": [], "statements": 7,
                    "settings": {"out": "json", "timeout": 25.0, "bbox": None, "csv": None}, "style": [],
                    "tiles": True, "tiles_why": ""}
    wrong = qlrun.check("node[amenity=cafe]\nout;")
    assert wrong["ok"] is False and wrong["errors"][0]["line"] == 2 and wrong["errors"][0]["message"]
    assert set(wrong) == set(said)
    needs = qlrun.check("node(id:1);\nout;")
    assert needs["ok"] and needs["tiles"] is False
    assert needs["tiles_why"] == ("Needs an OpenStreetMap country pack (Map data): the map tiles answer tags alone, "
                                  "not around, poly, id, if: or members.")
    assert qlrun.check("way[building][height>20];\nout;")["tiles"]  # the footprints' heights


def test_a_pasted_query_is_read_part_by_part():
    parts, _notes = ql.read_parts('[out:json];\nnode[shop]({{bbox}});\nnode(user:"x");\nway(around:9,{{center}})[a]')
    assert [part.text for part in parts] == ["[out:json]", "node[shop]({{bbox}})", 'node(user:"x")',
                                             "way(around:9,{{center}})[a]"]
    settings, drawn, refused, last = parts
    assert isinstance(settings.statement, ql.Settings) and settings.statement.out == "json"
    assert isinstance(drawn.statement.filters[1], ql.DrawnFilter)
    assert refused.statement is None and "no user names" in str(refused.error)
    assert last.error is None and math.isnan(last.statement.filters[0].points[0][0])  # no ; at the end
    with pytest.raises(ql.QLError, match="needs an area drawn"):
        ql.parse("node({{bbox}});out;")  # a run always has its area


@pytest.mark.parametrize(("text", "said"), [
    ("(.a; - .b; .c;);\nout;", "nothing may follow"),
    ("(.a; .c; - .b;);\nout;", "two parts"),
    ("node(id:1e400);\nout;", "past the numbers"),
    ("node(id:" + "9" * 30 + ");\nout;", "past the numbers"),
    ("node(1.5);\nout;", "whole number"),
    ("node[a];\nout 1e300;", "past the numbers"),
    ("node(around:1e400);\nout;", "past the numbers"),
    ("node(if: number());\nout;", "number() takes 1 value, not 0"),
    ("node(if: lrs_in(1));\nout;", "takes 2 values"),
    ("node(if: frobnicate(1));\nout;", "not an evaluator"),
    ("node[a]->.a;\nmake x v=.a.foo;\nout;", "not a set's value"),
    ('make x d="{{date:99999999999999 days}}";\nout;', "past the calendar"),
    ("[maxsize:1e400];\nnode[a];\nout;", "past the numbers"),
])
def test_what_would_have_crashed_or_been_dropped_is_refused_by_name(text, said):
    with pytest.raises(ql.QLError, match=said.replace("(", r"\(").replace(")", r"\)")):
        _parse(text)


def test_shortcuts_cannot_grow_the_query_past_its_size():
    bomb = "{{a=" + "x" * 2_000 + "}}\n" + "node[{{a}}];\n" * 2_000
    started = time.perf_counter()
    with pytest.raises(ql.QLError, match="Turbo shortcuts expanded"):
        _parse(bomb)
    assert time.perf_counter() - started < 1.0


def test_a_long_query_is_read_in_one_pass():
    lines = "".join(f"node[k{i}](around:10)->.s{i};\n" for i in range(499))
    started = time.perf_counter()
    script = _parse(lines + "out;")
    assert len(script.body) == 500 and time.perf_counter() - started < 1.0
    with pytest.raises(ql.QLError) as caught:
        _parse(lines + "node[a];\nnode[b];\nout;")  # the 501st statement, said where it stands
    assert caught.value.json()["line"] == 501 and "500 statements" in str(caught.value)
    late = "\n" * 300 + "node[a\nout;"
    with pytest.raises(ql.QLError) as caught:
        _parse(late)
    assert caught.value.json()["line"] in (301, 302)


@pytest.mark.parametrize("text", [
    '<osm-script output="json">\n  <query type="node"><has-kv k="amenity" v="cafe"/></query>\n  <print/>\n</osm-script>',
    '\n  <?xml version="1.0" encoding="UTF-8"?>\n<osm-script/>',
    '<union><query type="way"><has-kv k="shop"/></query></union><print/>',
])
def test_overpass_xml_is_said_not_misread(text):
    with pytest.raises(ql.QLError, match="Overpass XML isn't read: paste the QL form"):
        _parse(text)
    with pytest.raises(ql.QLError, match="Overpass XML"):
        ql.read_parts(text)
