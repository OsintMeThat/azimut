"""An Overpass query (`ql.py`) run on the analyst's machine over an area's OpenStreetMap (`osmarea.py`, read
from a country pack), as Overpass Turbo would run it on the Overpass API, with no network.

**Supported** as the language guide says:
- settings `[out:json]`, `[out:csv(...)]`, `[out:xml]` (answered as json), `[timeout:]` (`TIMEOUT_MAX` at
  most), `[maxsize:]` (read; the run keeps its own bounds), `[bbox:]`;
- queries on `node`, `way`, `rel`, `nwr`, `nw`, `wr`, `nr`, `area` and `derived`, with input sets (`.a`,
  `.a.b` for both), every tag filter (`filters.py`), `(s,w,n,e)`, `(around:r)`, `(around.set:r)`,
  `(around:r,lat,lon,...)`, `(poly:"...")`, `(id:...)`, `(area)`, `(area.set)`, `(pivot)`, `(if: ...)`, and
  the recursion filters `(r)`, `(w)`, `(bn)`, `(bw)`, `(br)`, with an input set and a role;
- statements: union `( ... );`, difference `( a; - b; );`, sets `->.name` and `.name`, recursion `>`,
  `>>`, `<`, `<<`, `is_in`, `map_to_area`, `foreach`, `for (...)`, `if (...) { } else { }`, `make`,
  `convert`, and `out` with `ids`, `skel`, `body`, `tags`, `meta`, `geom`, `center`, `bb`, `count`, `qt`,
  `asc` and a limit;
- evaluators: `t["k"]`, `is_tag`, `keys`, `id`, `type`, `count_tags`, `count_members`,
  `count_distinct_members`, `count_by_role`, `number`, `is_number`, `suffix`, `date`, `is_date`, `length`,
  `area`, `is_closed`, `lat`, `lon`, `geom`, `center`, `hull`, `gcat`, the list functions `lrs_in`,
  `lrs_isect`, `lrs_union`, `lrs_min`, `lrs_max`, the aggregators `count`, `u`, `set`, `min`, `max`, `sum`
  over a set (`.a.u(...)`), a loop's `.val`, and arithmetic, comparison, logic, `?:` and text joined by `+`.

`{{bbox}}` is the box the area's map was read in detail, the area drawn and its ring round it, as the tag
counts count, and `{{center}}` the area's middle.

**Approximated**, each said in `unsupported` (`{line, col, construct, why}`, a construct read otherwise than
Overpass reads it) where a query meets it; what is said of the whole run is `says`:
- `qt` orders as `asc`, and an element two `out`s give is given once (the map draws it once);
- `meta` adds nothing to `body`: a public extract carries no versions, dates or users, so `::user`,
  `::timestamp` and the like are empty in csv;
- `(around)` measures a way by its nodes and points every half radius along it, not by its exact segments;
- an area is only one the box holds whole, and `is_in` reads a set's nodes;
- `{{geocodeArea:Name}}` is the pack's own boundary or place of that name round the area, else the area
  drawn on the map, said with why: a boundary of that name reaching past the area (a country's), or none
  round it. Turbo asks Nominatim instead, which would only name a boundary whose whole outline Landmarks
  does not hold past the area.

**Impossible locally**, refused by name (`ql.REFUSED`): `[date:]`, `[diff:]`, `[adiff:]`, `retro`,
`compare`, `timeline` (an extract has no history), `(newer:)`, `(changed:)`, `(user:)`, `(uid:)` (no edit
metadata), and `complete` and `local`.

**On the map tiles alone**, before a pack is on the disk, a query whose statements are tag queries the tiles
answer (`filters.tile_plan`), unions, sets, `>` and `out` runs over the tiles' features: no ids, no telling a
node from a way (a wizard's `node`, `way` and `relation` of one tag read the same features, given once), the
shapes whole (`>` adds no nodes). `way[building][height>20]` and the like read the area's building
footprints and their heights (`filters.footprints`). Anything else says it needs the pack (`needs_pack`) and
offers it.

**Bounded.** One query runs at a time (`_one`), from a route, a score's clue or the map's eye, each stopped
by `cancel` (`all` for every one). A run stops past its time (`[timeout:]`, `TIMEOUT_MAX` at most), past
`STEPS_MAX` steps (each element a filter or an evaluator reads), past `AROUND_POINTS_MAX` points laid along
lines, past `VALUE_MAX` characters in one value or `MADE_MAX` built by `make` and `convert`, and gives
`ELEMENTS_MAX` elements and `POINTS_MAX` coordinates at most, the cut said (`truncated`, `CUT_SAY`). A tag
clause keeps only the elements it names, `CLAUSES_KEPT_BYTES` of them kept for a run. No `eval`: evaluators
are read by `ql.py` (known by name and arity, nesting `ql.EXPR_DEPTH_MAX` deep at most) and computed here;
regexes carry `filters.py`'s caps.

**As a thing.** A clue or a Pattern item may hold a query (`query:` and its text, `NAME_PREFIX`): what its
`out` statements give is read as the clue's kind, points, lines or areas (`view`), kept by the area, the
query and the pack's reading.
"""

from __future__ import annotations

import csv as csv_module
import functools
import io
import math
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from . import data, filters, ql
from . import grid as g
from . import osmarea as oa
from . import tags as t

NAME_PREFIX = "query:"
#: A query a clue or a Pattern item holds, at most (one typed or pasted in the More panel may be longer).
THING_TEXT_MAX = 8_000
TIMEOUT_DEFAULT = 25.0
TIMEOUT_MAX = 60.0
STEPS_MAX = 30_000_000
ELEMENTS_MAX = 20_000
POINTS_MAX = 250_000
#: Points an `(around)` lays along a way, every this share of the radius.
AROUND_STEP = 0.5
#: Reference points few enough for an `(around)` to measure only the ways whose box comes near them.
NEAR_BOXES_MAX = 2_000
#: Points an `(around)` may lay along lines in one run.
AROUND_POINTS_MAX = 4_000_000
#: Pairs an `(around)` may weigh at once before it says the area is too dense for it.
AROUND_PAIRS_MAX = 4_000_000
#: The derived elements one run makes at most.
DERIVED_MAX = 100_000
#: A value an evaluator makes, at most (characters), and all the tags and shapes one run makes (characters
#: and coordinates): what `make`, `convert`, `set()` and `+` may build before the run stops.
VALUE_MAX = 10_000
MADE_MAX = 4_000_000
#: The bytes of tag clauses a run keeps read (`clause_hits`), the oldest let go past it.
CLAUSES_KEPT_BYTES = 32 * 2**20
_K = math.radians(1) * 6_371_008.8
#: Overpass's numeric type codes, for csv's `::otype`.
OTYPE = {"node": 1, "way": 2, "relation": 3, "area": 4}


class Refused(ValueError):
    """What a query asks that cannot be run here, and where."""

    def __init__(self, message: str, at: ql.At | None = None) -> None:
        super().__init__(message)
        self.at = at

    def json(self) -> dict[str, Any]:
        return {"line": self.at.line if self.at else 0, "col": self.at.col if self.at else 0, "message": str(self)}


class Budget:
    """A run's time, steps and cancel switch."""

    def __init__(self, seconds: float, steps: int = STEPS_MAX, cancel: threading.Event | None = None) -> None:
        self.until = time.monotonic() + seconds
        self.left = steps
        self.cancel = cancel or threading.Event()

    def tick(self, steps: int = 1) -> None:
        self.left -= steps
        if self.left < 0:
            raise Refused(f"the query takes more than {STEPS_MAX:,} steps here: narrow it")
        if time.monotonic() > self.until:
            raise Refused("the query ran past its time: narrow it, or give it a longer [timeout:]")
        if self.cancel.is_set():
            raise Refused("the query was stopped")


# -- sets ----------------------------------------------------------------------------------------


@dataclass
class Derived:
    type: str
    id: int
    tags: dict[str, str]
    geometry: list[Any] | None = None


_EMPTY = np.zeros(0, dtype=np.int64)


@dataclass
class ESet:
    """An Overpass set: element indices by type (into the area's arrays, sorted), areas, derived elements."""

    nodes: np.ndarray = field(default_factory=lambda: _EMPTY)
    ways: np.ndarray = field(default_factory=lambda: _EMPTY)
    rels: np.ndarray = field(default_factory=lambda: _EMPTY)
    areas: np.ndarray = field(default_factory=lambda: _EMPTY)
    derived: list[Derived] = field(default_factory=list)

    def of(self, kind: int) -> np.ndarray:
        return (self.nodes, self.ways, self.rels)[kind]

    def with_kind(self, kind: int, indices: np.ndarray) -> ESet:
        parts = [self.nodes, self.ways, self.rels]
        parts[kind] = indices
        return ESet(parts[0], parts[1], parts[2], self.areas, self.derived)

    def union(self, other: ESet) -> ESet:
        seen = {d.id for d in self.derived}
        return ESet(np.union1d(self.nodes, other.nodes), np.union1d(self.ways, other.ways),
                    np.union1d(self.rels, other.rels), np.union1d(self.areas, other.areas),
                    self.derived + [d for d in other.derived if d.id not in seen])

    def minus(self, other: ESet) -> ESet:
        gone = {d.id for d in other.derived}
        return ESet(np.setdiff1d(self.nodes, other.nodes), np.setdiff1d(self.ways, other.ways),
                    np.setdiff1d(self.rels, other.rels), np.setdiff1d(self.areas, other.areas),
                    [d for d in self.derived if d.id not in gone])

    def size(self) -> int:
        return len(self.nodes) + len(self.ways) + len(self.rels) + len(self.areas) + len(self.derived)

    def counts(self) -> dict[str, int]:
        return {"nodes": len(self.nodes), "ways": len(self.ways), "relations": len(self.rels),
                "areas": len(self.areas), "derived": len(self.derived), "total": self.size()}


#: An element as an evaluator sees it: ("node"|"way"|"relation"|"area", index) or a derived element.
Element = tuple[str, int] | Derived
_KIND = {"node": oa.NODE, "way": oa.WAY, "relation": oa.RELATION}


# -- a run ----------------------------------------------------------------------------------------


@dataclass
class Result:
    elements: list[dict[str, Any]] = field(default_factory=list)
    counts: list[dict[str, Any]] = field(default_factory=list)
    csv_rows: list[list[str]] = field(default_factory=list)
    unsupported: list[dict[str, Any]] = field(default_factory=list)
    #: What is said of the whole run, sentence by sentence (where it was read from, and how).
    says: list[str] = field(default_factory=list)
    outs: int = 0
    truncated: bool = False


class Run:
    """One query run over an area's model."""

    def __init__(self, osm: oa.OsmArea, script: ql.Script, budget: Budget,
                 drawn: Sequence[tuple[float, float]] | None = None) -> None:
        self.osm, self.script, self.budget = osm, script, budget
        self.drawn = list(drawn or [])
        self.sets: dict[str, ESet] = {"_": ESet()}
        self.values: dict[str, str] = {}  # a for loop's value, by its set
        self.result = Result()
        self.derived_ids = 0
        self._hits: OrderedDict[tuple[Any, ...], tuple[np.ndarray, bool]] = OrderedDict()
        self._made = 0  # characters and coordinates `make` and `convert` made so far
        self._seen_out: set[tuple[str, int]] = set()
        self._points = 0
        self._noted: set[str] = set()
        self._laid = 0  # points `around` laid along lines so far
        self._drawn_area: oa.Area | None = None

    @functools.cached_property
    def _node_metres(self) -> tuple[np.ndarray, np.ndarray]:
        """Every node in metres round the box, made the first time a query measures (`around`)."""
        x, y = self.osm.metres(self.osm.node_lat * 1e-7, self.osm.node_lon * 1e-7)
        return np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)

    @property
    def nx(self) -> np.ndarray:
        return self._node_metres[0]

    @property
    def ny(self) -> np.ndarray:
        return self._node_metres[1]

    @functools.cached_property
    def _areas(self) -> list[oa.Area]:
        """The model's areas, made the first time a query reads one."""
        return self.osm.areas()

    # -- notes

    def note(self, construct: str, why: str, at: ql.At | None) -> None:
        if construct in self._noted:
            return
        self._noted.add(construct)
        self.result.unsupported.append({"line": at.line if at else 0, "col": at.col if at else 0,
                                        "construct": construct, "why": why})

    # -- statements

    def run(self) -> Result:
        for statement in self.script.body:
            self.statement(statement)
            if not isinstance(statement, ql.Out):
                kept = self.sets.get(getattr(statement, "into", "_"), ESet())
                at = statement.at
                self.result.counts.append({"line": at.line, "col": at.col, "statement": type(statement).__name__.lower(),
                                           **kept.counts()})
        if not self.result.outs:  # a query without out: what it last found
            self.out(ql.Out("_", "body", None, False, "asc", None, None, ql.At(0, 0)), quiet=True)
        return self.result

    def set(self, name: str, at: ql.At | None = None) -> ESet:
        return self.sets.get(name, ESet())

    def statement(self, statement: Any) -> None:
        try:
            self.step(statement)
        except Refused as exc:
            if exc.at is None:  # said where: the innermost statement it stopped in
                exc.at = getattr(statement, "at", None)
            raise

    def step(self, statement: Any) -> None:
        self.budget.tick()
        if isinstance(statement, ql.Query):
            self.sets[statement.into] = self.query(statement)
        elif isinstance(statement, ql.Union):
            found = ESet()
            for part in statement.body:
                self.statement(part)
                found = found.union(self.sets[getattr(part, "into", "_")]) if not isinstance(part, ql.Out) else found
            self.sets[statement.into] = found
        elif isinstance(statement, ql.Difference):
            self.statement(statement.left)
            left = self.sets[getattr(statement.left, "into", "_")]
            self.statement(statement.right)
            right = self.sets[getattr(statement.right, "into", "_")]
            self.sets[statement.into] = left.minus(right)
        elif isinstance(statement, ql.Item):
            self.sets[statement.into] = self.set(statement.name)
        elif isinstance(statement, ql.Recurse):
            self.sets[statement.into] = self.recurse(statement.op, self.set(statement.input))
        elif isinstance(statement, ql.IsIn):
            self.sets[statement.into] = self.is_in(statement)
        elif isinstance(statement, ql.MapToArea):
            self.sets[statement.into] = self.map_to_area(self.set(statement.input))
        elif isinstance(statement, ql.Foreach):
            for element in list(self.elements(self.set(statement.input))):
                self.budget.tick()
                self.sets[statement.var] = self.single(element)
                for inner in statement.body:
                    self.statement(inner)
        elif isinstance(statement, ql.ForLoop):
            groups: dict[str, list[Element]] = {}
            source = self.set(statement.input)
            for element in self.elements(source):
                self.budget.tick()
                groups.setdefault(_text(self.eval(statement.expr, element, source)), []).append(element)
            for value in sorted(groups):
                self.sets[statement.var] = self.gather(groups[value])
                self.values[statement.var] = value
                for inner in statement.body:
                    self.statement(inner)
        elif isinstance(statement, ql.IfBlock):
            chosen = statement.body if _truthy(self.eval(statement.test, None, self.set("_"))) else statement.otherwise
            for inner in chosen:
                self.statement(inner)
        elif isinstance(statement, ql.Make):
            self.sets[statement.into] = ESet(derived=[self.make(statement)])
        elif isinstance(statement, ql.Convert):
            self.sets[statement.into] = ESet(derived=self.convert(statement))
        elif isinstance(statement, ql.Out):
            self.out(statement)
        else:  # the parser reads nothing else
            raise Refused(f"{type(statement).__name__} is not run here", getattr(statement, "at", None))

    # -- the elements of a set

    def elements(self, found: ESet) -> Iterator[Element]:
        for name, kind in (("node", oa.NODE), ("way", oa.WAY), ("relation", oa.RELATION)):
            for index in found.of(kind).tolist():
                yield name, index
        for index in found.areas.tolist():
            yield "area", index
        yield from found.derived

    def single(self, element: Element) -> ESet:
        return self.gather([element])

    def gather(self, elements: Sequence[Element]) -> ESet:
        parts: dict[str, list[int]] = {"node": [], "way": [], "relation": [], "area": []}
        derived = []
        for element in elements:
            if isinstance(element, Derived):
                derived.append(element)
            else:
                parts[element[0]].append(element[1])
        nodes, ways, rels, areas = (np.array(sorted(parts[name]), dtype=np.int64)
                                    for name in ("node", "way", "relation", "area"))
        return ESet(nodes, ways, rels, areas, derived)

    # -- queries

    def query(self, query: ql.Query) -> ESet:
        if query.geocode is not None:
            return self.geocode(query)
        inputs = [self.set(name, query.at) for name in query.inputs]
        found = ESet()
        settings_box = self.script.settings.bbox
        extra = (ql.BBoxFilter(*settings_box),) if settings_box is not None and not query.inputs else ()
        ordered = sorted((*query.filters, *extra), key=_cost)
        for name in sorted(query.types):
            if name in _KIND:
                kind = _KIND[name]
                if inputs:
                    candidates = inputs[0].of(kind)
                    for other in inputs[1:]:
                        candidates = np.intersect1d(candidates, other.of(kind))
                else:
                    candidates = np.arange(self.osm.count(kind), dtype=np.int64)
                for item in ordered:
                    if not len(candidates):
                        break
                    candidates = self.apply(item, kind, candidates, query.at)
                found = found.with_kind(kind, np.unique(candidates))
            elif name == "area":
                found = ESet(found.nodes, found.ways, found.rels, self.query_areas(query, inputs, ordered), found.derived)
            else:  # derived
                derived = [d for source in inputs for d in source.derived] if inputs else []
                derived = [d for d in derived if all(self.derived_holds(item, d, query.at) for item in ordered)]
                found = ESet(found.nodes, found.ways, found.rels, found.areas, derived)
        return found

    def apply(self, item: Any, kind: int, candidates: np.ndarray, at: ql.At) -> np.ndarray:
        self.budget.tick(len(candidates))
        if isinstance(item, ql.TagFilter):
            hits, positive = self.clause_hits(kind, item.clause)
            inside = np.isin(candidates, hits)
            return candidates[inside if positive else ~inside]
        if isinstance(item, ql.IdFilter):
            return candidates[np.isin(self.osm.ids(kind)[candidates], np.array(item.ids, dtype=np.int64))]
        if isinstance(item, ql.BBoxFilter):
            inside = self.node_box(item)
            return candidates[self.any_of(kind, inside)[candidates]]
        if isinstance(item, ql.PolyFilter):
            inside = self.node_polygons([[np.array(item.points, dtype=np.float64)]])
            return candidates[self.any_of(kind, inside)[candidates]]
        if isinstance(item, ql.AreaFilter):
            areas = self.set(item.set).areas
            inside = self.node_polygons([self.area_rings(int(a)) for a in areas.tolist()])
            return candidates[self.any_of(kind, inside)[candidates]]
        if isinstance(item, ql.PivotFilter):
            sources = [self.area_of(int(a)) for a in self.set(item.set).areas.tolist()]
            wanted = np.array([area.index for area in sources if area.source == kind], dtype=np.int64)
            return candidates[np.isin(candidates, wanted)]
        if isinstance(item, ql.AroundFilter):
            return self.around(item, kind, candidates, at)
        if isinstance(item, ql.RecurseFilter):
            return candidates[np.isin(candidates, self.recurse_filter(item, kind, at))]
        if isinstance(item, ql.IfFilter):
            name = oa.TYPES[kind]
            keep = [index for index in candidates.tolist()
                    if _truthy(self.eval(item.expr, (name, index), self.set("_")))]
            return np.array(keep, dtype=np.int64)
        raise Refused(f"{type(item).__name__} is not a filter run here", at)

    def query_areas(self, query: ql.Query, inputs: list[ESet], ordered: Sequence[Any]) -> np.ndarray:
        candidates = (np.intersect1d(inputs[0].areas, inputs[-1].areas) if inputs
                      else np.arange(len(self._areas), dtype=np.int64))
        keep = []
        for index in candidates.tolist():
            self.budget.tick()
            area = self.area_of(index)
            if all(self.area_holds(item, area, index, query.at) for item in ordered):
                keep.append(index)
        return np.array(keep, dtype=np.int64)

    def area_holds(self, item: Any, area: oa.Area, index: int, at: ql.At) -> bool:
        if isinstance(item, ql.TagFilter):
            if area.index < 0:
                return False
            hits, positive = self.clause_hits(area.source, item.clause)
            at_ = int(np.searchsorted(hits, area.index))
            return (at_ < len(hits) and int(hits[at_]) == area.index) == positive
        if isinstance(item, ql.IdFilter):
            return area.id in item.ids
        if isinstance(item, ql.IfFilter):
            return _truthy(self.eval(item.expr, ("area", index), self.set("_")))
        if isinstance(item, ql.BBoxFilter):
            south, west, north, east = area.box
            return not (south > item.north or north < item.south or west > item.east or east < item.west)
        raise Refused(f"{type(item).__name__} on areas is not run here", at)

    def derived_holds(self, item: Any, element: Derived, at: ql.At) -> bool:
        if isinstance(item, ql.TagFilter):
            return _clause_on_tags(item.clause, element.tags)
        if isinstance(item, ql.IfFilter):
            return _truthy(self.eval(item.expr, element, self.set("_")))
        if isinstance(item, ql.IdFilter):
            return element.id in item.ids
        raise Refused(f"{type(item).__name__} on derived elements is not run here", at)

    # -- tags

    def clause_hits(self, kind: int, clause: filters.Clause) -> tuple[np.ndarray, bool]:
        """The elements of a type (sorted indices) a tag clause names, and whether it holds on them or on
        every other element (`[!key]`, `!=`, `!~`): only the elements holding the tag are kept, never a mask
        over every element, and a run keeps `CLAUSES_KEPT_BYTES` of them at most."""
        key = (kind, clause)
        found = self._hits.get(key)
        if found is not None:
            self._hits.move_to_end(key)
            return found
        osm = self.osm
        lo, hi = np.searchsorted(osm.tag_type, [kind, kind + 1])
        index, keys, values = osm.tag_index[lo:hi], osm.tag_key[lo:hi], osm.tag_value[lo:hi]
        self.budget.tick(int(hi - lo) // 64 + 1)

        def mark(rows: np.ndarray) -> np.ndarray:
            return np.unique(index[rows]).astype(np.int64)

        def values_matching(rows: np.ndarray, test: Callable[[str], bool]) -> np.ndarray:
            ids = np.unique(values[rows]).tolist()
            kept: list[int] = []
            for start in range(0, len(ids), 4_096):  # the clock read between every few thousand values
                self.budget.tick(min(4_096, len(ids) - start))
                kept += [v for v in ids[start:start + 4_096] if test(str(osm.values[v]))]
            return rows & np.isin(values, np.array(kept, dtype=values.dtype))

        key_id = osm.key_id(clause.key) if clause.op != "kre" else -1
        by_key = keys == key_id
        if clause.op in ("has", "not"):
            hit = mark(by_key)
        elif clause.op in ("eq", "ne"):
            hit = mark(by_key & (values == osm.value_id(clause.value)))
        elif clause.op in ("re", "nre"):
            regex = filters.pattern(clause.value, clause.icase)
            hit = mark(values_matching(by_key, lambda v: bool(regex.search(v))))
        elif clause.op == "kre":
            key_regex, value_regex = filters.pattern(clause.key, clause.icase), filters.pattern(clause.value, clause.icase)
            wanted = [i for i, k in enumerate(osm.keys.tolist()) if key_regex.search(k)]
            rows = np.isin(keys, np.array(wanted, dtype=keys.dtype))
            hit = mark(values_matching(rows, lambda v: bool(value_regex.search(v))))
        else:
            bound = float(clause.value)

            def compares(value: str) -> bool:
                said = filters.number(value)
                return said is not None and math.isfinite(said) and _compare(clause.op, said, bound)

            hit = mark(values_matching(by_key, compares))
        found = (hit, clause.positive)
        self._hits[key] = found
        while len(self._hits) > 1 and sum(h.nbytes for h, _p in self._hits.values()) > CLAUSES_KEPT_BYTES:
            self._hits.popitem(last=False)
        return found

    def tags_of(self, element: Element) -> dict[str, str]:
        if isinstance(element, Derived):
            return element.tags
        name, index = element
        if name == "area":
            area = self.area_of(index)
            return self.osm.tags(area.source, area.index) if area.index >= 0 else {"name": "drawn area"}
        return self.osm.tags(_KIND[name], index)

    # -- places

    def node_box(self, box: ql.BBoxFilter) -> np.ndarray:
        lat, lon = self.osm.node_lat * 1e-7, self.osm.node_lon * 1e-7
        return (lat >= box.south) & (lat <= box.north) & (lon >= box.west) & (lon <= box.east)

    @functools.cached_property
    def _by_lat(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Every node sorted by latitude (its index, lat, lon), so a polygon reads only its own band."""
        lat = self.osm.node_lat * 1e-7
        order = np.argsort(lat, kind="stable")
        return order, lat[order], self.osm.node_lon[order] * 1e-7

    def node_polygons(self, polygons: Sequence[Sequence[np.ndarray]]) -> np.ndarray:
        """Which nodes lie inside any polygon (outer ring then holes, (lat, lon) rows), even-odd."""
        order, slat, slon = self._by_lat
        out = np.zeros(len(order), dtype=bool)
        for rings in polygons:
            if not len(rings):
                continue
            every = np.concatenate([np.asarray(ring, dtype=np.float64).reshape(-1, 2) for ring in rings])
            lo = int(np.searchsorted(slat, every[:, 0].min(), side="left"))  # every outline's band, not the first's
            hi = int(np.searchsorted(slat, every[:, 0].max(), side="right"))
            self.budget.tick((hi - lo) // 64 + 1)
            band_lon = slon[lo:hi]
            keep = (band_lon >= every[:, 1].min()) & (band_lon <= every[:, 1].max())
            if not keep.any():
                continue
            idx, lat, lon = order[lo:hi][keep], slat[lo:hi][keep], band_lon[keep]
            inside = np.zeros(len(idx), dtype=bool)
            for ring in rings:
                inside ^= _in_ring(ring, lat, lon, self.budget)
            out[idx[inside]] = True
        return out

    def any_of(self, kind: int, node_mask: np.ndarray) -> np.ndarray:
        """Which elements of a type hold a node the mask holds (a way by its nodes, a relation by its
        members, a member way by its nodes)."""
        if kind == oa.NODE:
            return node_mask
        osm = self.osm
        refs = osm.way_nodes()
        on = np.zeros(len(refs), dtype=bool)
        known = refs >= 0
        on[known] = node_mask[refs[known]]
        ways = _reduce_any(on, osm.way_start)
        if kind == oa.WAY:
            return ways
        member_nodes = osm.index_of(oa.NODE, osm.mem_ref)
        member_ways = osm.index_of(oa.WAY, osm.mem_ref)
        hit = np.zeros(len(osm.mem_ref), dtype=bool)
        is_node = (osm.mem_type == oa.NODE) & (member_nodes >= 0)
        is_way = (osm.mem_type == oa.WAY) & (member_ways >= 0)
        hit[is_node] = node_mask[member_nodes[is_node]]
        hit[is_way] = ways[member_ways[is_way]]
        return _reduce_any(hit, osm.rel_start)

    def element_points(self, kind: int, indices: np.ndarray, step: float | None = None) -> tuple[np.ndarray, np.ndarray,
                                                                                             np.ndarray]:
        """Points (metres) standing for elements, and which element each is: a node itself, a way's nodes
        (and points every `step` metres between them), a relation's members'."""
        osm = self.osm
        xs: list[np.ndarray] = []
        ys: list[np.ndarray] = []
        owner: list[np.ndarray] = []
        if kind == oa.NODE:
            return self.nx[indices], self.ny[indices], np.arange(len(indices))
        if kind == oa.WAY:
            refs = osm.way_nodes()
            for n, index in enumerate(indices.tolist()):
                lo, hi = int(osm.way_start[index]), int(osm.way_start[index + 1])
                nodes = refs[lo:hi]
                nodes = nodes[nodes >= 0]
                px, py = self.densify(self.nx[nodes], self.ny[nodes], step)
                xs.append(px)
                ys.append(py)
                owner.append(np.full(len(px), n))
        else:
            for n, index in enumerate(indices.tolist()):
                kinds, refs_of, _roles = osm.members(index)
                nodes = osm.index_of(oa.NODE, refs_of[kinds == oa.NODE])
                nodes = nodes[nodes >= 0]
                part_x, part_y = [self.nx[nodes]], [self.ny[nodes]]
                ways = osm.index_of(oa.WAY, refs_of[kinds == oa.WAY])
                for way in ways[ways >= 0].tolist():
                    wx, wy, _ = self.element_points(oa.WAY, np.array([way]), step)
                    part_x.append(wx)
                    part_y.append(wy)
                cx, cy = np.concatenate(part_x), np.concatenate(part_y)
                xs.append(cx)
                ys.append(cy)
                owner.append(np.full(len(cx), n))
        if not xs:
            return np.zeros(0), np.zeros(0), np.zeros(0, dtype=np.int64)
        return np.concatenate(xs), np.concatenate(ys), np.concatenate(owner).astype(np.int64)

    def around(self, item: ql.AroundFilter, kind: int, candidates: np.ndarray, at: ql.At) -> np.ndarray:
        radius = float(item.radius)
        step = max(radius * AROUND_STEP, 1.0)
        if item.points:
            lat = np.array([p[0] for p in item.points])
            lon = np.array([p[1] for p in item.points])
            rx, ry = self.osm.metres(lat, lon)
            rx, ry = self.densify(np.asarray(rx, dtype=np.float64), np.asarray(ry, dtype=np.float64), step)
        else:
            source = self.set(item.set or "_")
            parts = [self.element_points(k, source.of(k), step)[:2] for k in (oa.NODE, oa.WAY, oa.RELATION)]
            rx = np.concatenate([p[0] for p in parts]) if parts else np.zeros(0)
            ry = np.concatenate([p[1] for p in parts]) if parts else np.zeros(0)
            for derived in source.derived:
                if derived.geometry:
                    dx, dy = self.geometry_points(derived.geometry, step)
                    rx, ry = np.concatenate([rx, dx]), np.concatenate([ry, dy])
            if len(source.areas):
                self.note("around an area", "an area is measured from its outline's points", at)
                for a in source.areas.tolist():
                    for ring in self.area_rings(a):
                        ax, ay = self.osm.metres(ring[:, 0], ring[:, 1])
                        ax, ay = self.densify(np.asarray(ax), np.asarray(ay), step)
                        rx, ry = np.concatenate([rx, ax]), np.concatenate([ry, ay])
        if not len(rx):
            return _EMPTY
        if kind != oa.NODE:
            self.note("around a way", "a way is measured by its nodes and points every half radius along it", at)
        if kind == oa.WAY and len(rx) <= NEAR_BOXES_MAX:
            candidates = candidates[self.boxes_near(candidates, rx, ry, radius)]
        cx, cy, owner = self.element_points(kind, candidates, step)
        near = _near(cx, cy, rx, ry, radius, self.budget)
        hit = np.zeros(len(candidates), dtype=bool)
        hit[owner[near]] = True
        return candidates[hit]

    @functools.cached_property
    def _way_boxes(self) -> np.ndarray:
        """Each way's box in metres (min x, min y, max x, max y) by its known nodes; NaN for none known."""
        refs = self.osm.way_nodes()
        known = refs >= 0
        x = np.where(known, self.nx[np.maximum(refs, 0)], np.nan)
        y = np.where(known, self.ny[np.maximum(refs, 0)], np.nan)
        starts = self.osm.way_start
        boxes = np.full((len(starts) - 1, 4), np.nan)
        filled = np.flatnonzero(np.diff(starts) > 0)
        if len(filled):
            at = starts[filled]
            with np.errstate(invalid="ignore"):
                boxes[filled, 0] = np.fmin.reduceat(x, at)[: len(filled)]
                boxes[filled, 1] = np.fmin.reduceat(y, at)[: len(filled)]
                boxes[filled, 2] = np.fmax.reduceat(x, at)[: len(filled)]
                boxes[filled, 3] = np.fmax.reduceat(y, at)[: len(filled)]
        return boxes

    def boxes_near(self, ways: np.ndarray, rx: np.ndarray, ry: np.ndarray, radius: float) -> np.ndarray:
        """Which ways' boxes, grown by the radius, hold a reference point: only those are measured."""
        boxes = self._way_boxes[ways]
        keep = np.zeros(len(ways), dtype=bool)
        self.budget.tick(len(ways) * len(rx) // 64 + 1)
        with np.errstate(invalid="ignore"):
            for x, y in zip(rx.tolist(), ry.tolist()):
                keep |= ((boxes[:, 0] - radius <= x) & (x <= boxes[:, 2] + radius)
                         & (boxes[:, 1] - radius <= y) & (y <= boxes[:, 3] + radius))
        return keep

    def densify(self, x: np.ndarray, y: np.ndarray, step: float | None) -> tuple[np.ndarray, np.ndarray]:
        """A line's points with points laid between them (`_densify`), counted against `AROUND_POINTS_MAX`."""
        px, py = _densify(x, y, step, most=AROUND_POINTS_MAX - self._laid)
        self._laid += len(px)
        self.budget.tick(len(px) // 64 + 1)
        return px, py

    def geometry_points(self, geometry: list[Any], step: float) -> tuple[np.ndarray, np.ndarray]:
        xs, ys = [], []
        for shape in geometry:
            rows = np.atleast_2d(np.asarray(shape[1] if shape[0] != "polygon" else shape[1][0], dtype=np.float64))
            x, y = self.osm.metres(rows[:, 0], rows[:, 1])
            x, y = self.densify(np.asarray(x), np.asarray(y), step)
            xs.append(x)
            ys.append(y)
        return (np.concatenate(xs), np.concatenate(ys)) if xs else (np.zeros(0), np.zeros(0))

    # -- recursion

    def recurse_filter(self, item: ql.RecurseFilter, kind: int, at: ql.At) -> np.ndarray:
        osm = self.osm
        source = self.set(item.set)
        if item.kind == "w":
            if kind != oa.NODE:
                raise Refused("(w) finds the nodes of ways: use it on node", at)
            return self.way_node_set(source.ways)
        if item.kind == "r":
            out = []
            for rel in source.rels.tolist():
                kinds, refs, roles = osm.members(rel)
                keep = kinds == kind
                if item.role is not None:
                    keep &= np.array([osm.role(r) == item.role for r in roles.tolist()], dtype=bool)
                found = osm.index_of(kind, refs[keep])
                out.append(found[found >= 0])
            return np.unique(np.concatenate(out)) if out else _EMPTY
        wanted = {"bn": oa.NODE, "bw": oa.WAY, "br": oa.RELATION}[item.kind]
        held = source.of(wanted)
        if kind == oa.WAY and wanted == oa.NODE:
            mask = np.zeros(osm.count(oa.NODE), dtype=bool)
            mask[held] = True
            return np.flatnonzero(self.any_of(oa.WAY, mask))
        if kind == oa.RELATION:
            return self.parents(wanted, held, item.role)
        raise Refused(f"({item.kind}) does not lead to {oa.TYPES[kind]}s", at)

    def way_node_set(self, ways: np.ndarray) -> np.ndarray:
        refs = self.osm.way_nodes()
        parts = [refs[int(self.osm.way_start[w]):int(self.osm.way_start[w + 1])] for w in ways.tolist()]
        found = np.concatenate(parts) if parts else _EMPTY
        return np.unique(found[found >= 0])

    def parents(self, kind: int, held: np.ndarray, role: str | None = None) -> np.ndarray:
        """The relations having one of `held` (of a type) as a member, with a role when given."""
        osm = self.osm
        if not len(held):
            return _EMPTY
        ids = osm.ids(kind)[held]
        hit = (osm.mem_type == kind) & np.isin(osm.mem_ref, ids)
        if role is not None:
            hit &= np.array([osm.role(r) == role for r in osm.mem_role.tolist()], dtype=bool)
        return np.flatnonzero(_reduce_any(hit, osm.rel_start))

    def recurse(self, op: str, source: ESet) -> ESet:
        osm = self.osm
        if op in (">", ">>"):
            rels = source.rels
            if op == ">>":
                seen = set(rels.tolist())
                frontier = rels
                while len(frontier):
                    self.budget.tick(len(frontier))
                    found = []
                    for rel in frontier.tolist():
                        kinds, refs, _ = osm.members(rel)
                        sub = osm.index_of(oa.RELATION, refs[kinds == oa.RELATION])
                        found += [int(r) for r in sub[sub >= 0] if int(r) not in seen]
                    seen.update(found)
                    frontier = np.array(found, dtype=np.int64)
                rels = np.array(sorted(seen), dtype=np.int64)
            member_nodes, member_ways = [], []
            for rel in rels.tolist():
                kinds, refs, _ = osm.members(rel)
                nodes = osm.index_of(oa.NODE, refs[kinds == oa.NODE])
                ways = osm.index_of(oa.WAY, refs[kinds == oa.WAY])
                member_nodes.append(nodes[nodes >= 0])
                member_ways.append(ways[ways >= 0])
            ways = np.unique(np.concatenate([source.ways, *member_ways])) if op == ">>" else \
                np.unique(np.concatenate([_EMPTY, *member_ways]))
            all_ways = np.union1d(source.ways, ways)
            nodes = np.unique(np.concatenate([self.way_node_set(all_ways), *member_nodes]))
            if op == ">":
                return ESet(nodes, ways, _EMPTY)
            return ESet(np.union1d(source.nodes, nodes), all_ways, rels, source.areas, source.derived)
        # up: < and <<
        mask = np.zeros(osm.count(oa.NODE), dtype=bool)
        mask[source.nodes] = True
        ways = np.flatnonzero(self.any_of(oa.WAY, mask)) if len(source.nodes) else _EMPTY
        all_ways = np.union1d(source.ways, ways)
        rels = np.union1d(self.parents(oa.NODE, source.nodes), self.parents(oa.WAY, all_ways))
        if op == "<":
            return ESet(_EMPTY, ways, rels)
        seen = set(rels.tolist()) | set(source.rels.tolist())
        frontier = np.array(sorted(seen), dtype=np.int64)
        while len(frontier):
            self.budget.tick(len(frontier))
            found = [int(r) for r in self.parents(oa.RELATION, frontier).tolist() if int(r) not in seen]
            seen.update(found)
            frontier = np.array(found, dtype=np.int64)
        return ESet(source.nodes, all_ways, np.array(sorted(seen), dtype=np.int64), source.areas, source.derived)

    # -- areas

    def area_of(self, index: int) -> oa.Area:
        if index == len(self._areas):
            assert self._drawn_area is not None
            return self._drawn_area
        return self._areas[index]

    def area_rings(self, index: int) -> list[np.ndarray]:
        area = self.area_of(index)
        return [*area.outers, *area.inners]

    def drawn_area(self) -> int:
        """The area drawn on the map, as an area element (its index past the model's own)."""
        if self._drawn_area is None:
            ring = np.array(self.drawn or [], dtype=np.float64).reshape(-1, 2)
            if len(ring) < 3:
                south, west, north, east = self.osm.box
                ring = np.array([(south, west), (south, east), (north, east), (north, west)], dtype=np.float64)
            self._drawn_area = oa.Area(0, -1, -1, [ring], [], oa._box([ring]))
        return len(self._areas)

    def geocode(self, query: ql.Query) -> ESet:
        assert query.geocode is not None
        shortcut, name = query.geocode
        wanted = name.strip().casefold()
        found = []
        for index, area in enumerate(self._areas):
            said = self.osm.tags(area.source, area.index)
            names = {v.casefold() for k, v in said.items() if k == "name" or k.startswith("name:")}
            if wanted in names:
                found.append(index)
        if found:
            return ESet(areas=np.array(found, dtype=np.int64))
        named, _positive = self.clause_hits(oa.RELATION, filters.Clause("eq", "name", name.strip()))
        if len(named):
            why = (f"{name}'s boundary reaches past the area loaded, so it is not whole here: the area drawn on the "
                   "map, which it holds, is read instead")
        else:
            why = (f"no boundary named {name} round the area: the area drawn on the map is read instead (Turbo "
                   "would ask Nominatim)")
        self.note(f"{{{{{shortcut}:{name}}}}}", why, query.at)
        return ESet(areas=np.array([self.drawn_area()], dtype=np.int64))

    def is_in(self, statement: ql.IsIn) -> ESet:
        if statement.point is not None:
            lat, lon = np.array([statement.point[0]]), np.array([statement.point[1]])
        else:
            source = self.set(statement.input)
            if len(source.ways) or len(source.rels):
                self.note("is_in", "is_in reads the set's nodes, as Overpass does", statement.at)
            lat, lon = self.osm.node_degrees(source.nodes)
        out = []
        for index in range(len(self._areas)):
            self.budget.tick(len(lat))
            rings = self.area_rings(index)
            inside = np.zeros(len(lat), dtype=bool)
            for ring in rings:
                inside ^= _in_ring(ring, lat, lon, self.budget)
            if inside.any():
                out.append(index)
        return ESet(areas=np.array(out, dtype=np.int64))

    def map_to_area(self, source: ESet) -> ESet:
        held = {oa.WAY: set(source.ways.tolist()), oa.RELATION: set(source.rels.tolist())}
        out = [index for index, area in enumerate(self._areas) if area.index in held.get(area.source, ())]
        return ESet(areas=np.array(out, dtype=np.int64))

    # -- make and convert

    def next_id(self) -> int:
        self.derived_ids += 1
        if self.derived_ids > DERIVED_MAX:
            raise Refused(f"the query makes more than {DERIVED_MAX:,} elements")
        return self.derived_ids

    def make(self, statement: ql.Make) -> Derived:
        context = self.set("_")
        made = Derived(statement.name, self.next_id(), {})
        for assign in statement.assigns:
            self.assign(made, assign, None, context, statement.at)
        return made

    def convert(self, statement: ql.Convert) -> list[Derived]:
        source = self.set(statement.input)
        out = []
        for element in self.elements(source):
            self.budget.tick()
            made = Derived(statement.name, self.next_id(), {})
            for assign in statement.assigns:
                self.assign(made, assign, element, source, statement.at)
            out.append(made)
        return out

    def assign(self, made: Derived, assign: ql.Assign, element: Element | None, context: ESet, at: ql.At) -> None:
        if assign.copy:
            if element is None:
                raise Refused("::=:: copies an element's tags: use it in convert", at)
            copied = self.tags_of(element)
            self.made(sum(len(k) + len(v) for k, v in copied.items()), at)
            made.tags.update(copied)
        elif assign.remove:
            made.tags.pop(assign.key, None)
        elif assign.key == "::id":
            value = self.eval(assign.expr, element, context)
            number = _number(value)
            if math.isfinite(number):
                made.id = int(number)
        elif assign.key == "::geom":
            value = self.eval(assign.expr, element, context)
            made.geometry = value if isinstance(value, list) else None
            self.made(_shape_points(made.geometry or []), at)
        else:
            said = _text(self.eval(assign.expr, element, context))
            self.made(len(said) + len(assign.key), at)
            made.tags[assign.key] = said

    def made(self, amount: int, at: ql.At) -> None:
        """Count what `make` and `convert` build; `Refused` past `MADE_MAX`."""
        self._made += amount
        if self._made > MADE_MAX:
            raise Refused(f"make and convert build more than {MADE_MAX:,} characters and points here: narrow "
                          "the set they read", at)

    # -- out

    def out(self, statement: ql.Out, quiet: bool = False) -> None:
        source = self.set(statement.input)
        self.result.outs += 0 if quiet else 1
        if statement.count:
            counts = source.counts()
            self.result.counts.append({"line": statement.at.line, "col": statement.at.col, "statement": "out count",
                                       **counts})
            self.csv_count(counts)
            return
        if statement.verbosity == "meta":
            self.note("out meta", "a public extract carries no versions, dates or users: meta is body", statement.at)
        if statement.sort == "qt":
            self.note("out qt", "qt orders as asc here", statement.at)
        box = ql.BBoxFilter(*statement.bbox) if statement.bbox is not None else None
        left = max(0, statement.limit) if statement.limit is not None else None
        for element in self.elements(source):  # read as given, never listed whole: a set may be the country
            if left is not None and left <= 0:
                break
            self.budget.tick()
            if box is not None and not _feature_in({"geometry": self.geojson(element)}, box):
                continue
            if not self.emit(element, statement):
                return
            if left is not None:
                left -= 1

    def emit(self, element: Element, statement: ql.Out) -> bool:
        """Give an element (once); False once the caps are reached, said as `truncated`."""
        key = (element.type, element.id) if isinstance(element, Derived) else element
        if key in self._seen_out:
            return True
        if len(self.result.elements) >= ELEMENTS_MAX or self._points >= POINTS_MAX:
            self.result.truncated = True
            return False
        feature = self.feature(element, statement)
        points = _coordinate_count(feature["geometry"])
        if self._points + points > POINTS_MAX:  # a shape past what is left (a coastline) stops the output
            self.result.truncated = True
            return False
        self._seen_out.add(key)
        self._points += points
        self.result.elements.append(feature)
        self.csv_row(element, feature)
        return True

    def feature(self, element: Element, statement: ql.Out) -> dict[str, Any]:
        name, ident = self.identity(element)
        properties: dict[str, Any] = {"type": name, "id": ident}
        if statement.verbosity not in ("ids", "skel"):
            properties["tags"] = self.tags_of(element)
        geometry = self.geojson(element)
        if statement.geometry == "center" and geometry is not None:
            properties["center"] = _center(geometry)
        if statement.geometry == "bb" and geometry is not None:
            properties["bounds"] = _bounds(geometry)
        if isinstance(element, tuple) and element[0] == "relation":
            kinds, refs, roles = self.osm.members(element[1])
            properties["members"] = [{"type": oa.TYPES[k], "ref": int(r), "role": self.osm.role(int(role))}
                                     for k, r, role in zip(kinds.tolist(), refs.tolist(), roles.tolist())][:2000]
        return {"type": "Feature", "id": f"{name}/{ident}", "geometry": geometry, "properties": properties}

    def identity(self, element: Element) -> tuple[str, int]:
        if isinstance(element, Derived):
            return element.type, element.id
        name, index = element
        if name == "area":
            return "area", self.area_of(index).id
        return name, int(self.osm.ids(_KIND[name])[index])

    def geojson(self, element: Element) -> dict[str, Any] | None:
        if isinstance(element, Derived):
            return _geojson(element.geometry) if element.geometry else None
        return _geojson(self.geometry(element))

    def geometry(self, element: Element) -> list[Any]:
        """An element's shapes: ("point", (lat, lon)), ("line", rows) or ("polygon", [outer, *holes])."""
        if isinstance(element, Derived):
            return element.geometry or []
        name, index = element
        osm = self.osm
        if name == "node":
            lat, lon = osm.node_degrees(np.array([index]))
            return [("point", (float(lat[0]), float(lon[0])))]
        if name == "way":
            rows = osm.way_degrees(index)
            if len(rows) < 2:
                return [("point", (float(rows[0, 0]), float(rows[0, 1])))] if len(rows) else []
            from . import pack  # pack reads this module's neighbours

            if osm.way_closed(index) and osm.way_whole(index) and pack._is_area(list(osm.tags(oa.WAY, index).items()), True):
                return [("polygon", [rows])]
            return [("line", rows)]
        if name == "area":
            area = self.area_of(index)
            return [("polygon", [outer, *area.inners]) for outer in area.outers]
        for area in self._areas:
            if area.source == oa.RELATION and area.index == index:
                return [("polygon", [outer, *area.inners]) for outer in area.outers]
        shapes: list[Any] = []
        kinds, refs, _ = osm.members(index)
        for kind, ref in zip(kinds.tolist(), refs.tolist()):
            found = int(osm.index_of(kind, np.array([ref]))[0]) if kind != oa.RELATION else -1
            if found >= 0:
                shapes += self.geometry((oa.TYPES[kind], found))
            if len(shapes) > 2000:
                break
        return shapes

    # -- csv

    def csv_row(self, element: Element, feature: dict[str, Any]) -> None:
        spec = self.script.settings.csv
        if spec is None:
            return
        tags = self.tags_of(element)
        name, ident = self.identity(element)
        center = _center(feature["geometry"]) if feature["geometry"] else None
        row = []
        for field_name in spec.fields:
            if field_name == "::id":
                row.append(str(ident))
            elif field_name == "::type":
                row.append(name)
            elif field_name == "::otype":
                row.append(str(OTYPE.get(name, 5)))
            elif field_name == "::lat":
                row.append(f"{center[0]:.7f}" if center else "")
            elif field_name == "::lon":
                row.append(f"{center[1]:.7f}" if center else "")
            elif field_name.startswith("::"):
                row.append("")  # ::user, ::timestamp, ::version...: an extract carries none
            else:
                row.append(tags.get(field_name, ""))
        self.result.csv_rows.append(row)

    def csv_count(self, counts: dict[str, int]) -> None:
        spec = self.script.settings.csv
        if spec is None:
            return
        row = []
        for field_name in spec.fields:
            said = {"::count": counts["total"], "::count:nodes": counts["nodes"], "::count:ways": counts["ways"],
                    "::count:relations": counts["relations"], "::count:areas": counts["areas"]}.get(field_name)
            row.append("" if said is None else str(said))
        self.result.csv_rows.append(row)

    # -- evaluators

    def eval(self, expr: Any, element: Element | None, context: ESet) -> Any:
        """An evaluator's value: text (`VALUE_MAX` characters at most) or shapes (`POINTS_MAX` coordinates)."""
        value = self._eval(expr, element, context)
        if isinstance(value, str) and len(value) > VALUE_MAX:
            raise Refused(f"a value grows past {VALUE_MAX:,} characters: the query builds too much text")
        if isinstance(value, list) and _shape_points(value) > POINTS_MAX:
            raise Refused(f"a shape grows past {POINTS_MAX:,} points: the query gathers too much")
        return value

    def _eval(self, expr: Any, element: Element | None, context: ESet) -> Any:
        self.budget.tick()
        if isinstance(expr, ql.Num):
            return _fmt(expr.value)
        if isinstance(expr, ql.Str):
            return expr.value
        if isinstance(expr, ql.TagRef):
            if element is None:
                raise Refused(f't["{expr.key}"] reads an element: use it where one is read (if:, convert, for)')
            return self.tags_of(element).get(expr.key, "")
        if isinstance(expr, ql.Unary):
            value = self.eval(expr.arg, element, context)
            if expr.op == "!":
                return "0" if _truthy(value) else "1"
            return _fmt(-_number(value))
        if isinstance(expr, ql.Cond):
            return self.eval(expr.yes if _truthy(self.eval(expr.test, element, context)) else expr.no, element, context)
        if isinstance(expr, ql.Binary):
            return self.binary(expr, element, context)
        if isinstance(expr, ql.Call):
            return self.call(expr, element, context)
        raise Refused("an evaluator that is not one")

    def binary(self, expr: ql.Binary, element: Element | None, context: ESet) -> Any:
        if expr.op == "&&":
            return "1" if _truthy(self.eval(expr.left, element, context)) and _truthy(
                self.eval(expr.right, element, context)) else "0"
        if expr.op == "||":
            return "1" if _truthy(self.eval(expr.left, element, context)) or _truthy(
                self.eval(expr.right, element, context)) else "0"
        left, right = self.eval(expr.left, element, context), self.eval(expr.right, element, context)
        a, b = _number(left), _number(right)
        numeric = math.isfinite(a) and math.isfinite(b)
        if expr.op == "+":
            return _fmt(a + b) if numeric else _text(left) + _text(right)
        if expr.op in ("-", "*", "/"):
            if not numeric:
                return "NaN"
            if expr.op == "/":
                return _fmt(a / b) if b else "NaN"
            return _fmt(a - b if expr.op == "-" else a * b)
        if expr.op in ("==", "!="):
            same = a == b if numeric else _text(left) == _text(right)
            return "1" if same == (expr.op == "==") else "0"
        if numeric:
            return "1" if _compare({"<": "lt", "<=": "le", ">": "gt", ">=": "ge"}[expr.op], a, b) else "0"
        x, y = _text(left), _text(right)
        return "1" if {"<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y}[expr.op] else "0"

    def call(self, call: ql.Call, element: Element | None, context: ESet) -> Any:
        name = call.name
        if call.set is not None:
            if name == "val":
                return self.values.get(call.set, "")
            return self.aggregate(name, call.args, self.set(call.set))
        if name in _AGGREGATORS and (element is None or name == "count"):
            return self.aggregate(name, call.args, context)
        args = [self.eval(arg, element, context) for arg in call.args]
        if name in _PURE:
            return _PURE[name](*args)
        if element is None:
            raise Refused(f"{name}() reads an element: use it where one is read (if:, convert, for)")
        return self.element_function(name, args, element)

    def element_function(self, name: str, args: list[Any], element: Element) -> Any:
        tags = self.tags_of(element)
        if name == "is_tag":
            return "1" if _text(args[0]) in tags else "0"
        if name == "keys":
            return ";".join(sorted(tags))
        if name == "id":
            return str(self.identity(element)[1])
        if name == "type":
            return self.identity(element)[0]
        if name == "count_tags":
            return str(len(tags))
        if name in ("count_members", "count_distinct_members", "count_by_role", "count_distinct_by_role"):
            if not (isinstance(element, tuple) and element[0] == "relation"):
                return "0"
            kinds, refs, roles = self.osm.members(element[1])
            if name.endswith("by_role"):
                keep = np.array([self.osm.role(r) == _text(args[0]) for r in roles.tolist()], dtype=bool)
                kinds, refs = kinds[keep], refs[keep]
            if "distinct" in name:
                return str(len({(int(k), int(r)) for k, r in zip(kinds, refs)}))
            return str(len(refs))
        geometry = self.geometry(element)
        if name == "geom":
            return geometry
        if name in ("lat", "lon"):
            found = _center(_geojson(geometry)) if geometry else None
            return "" if found is None else _fmt(found[0] if name == "lat" else found[1])
        if name == "length":
            return _fmt(_length(geometry))
        if name == "area":
            return _fmt(_area(geometry))
        if name == "is_closed":
            if isinstance(element, tuple) and element[0] == "way":
                return "1" if self.osm.way_closed(element[1]) else "0"
            return "0"
        raise Refused(f"{name}() is not an evaluator Landmarks knows")

    def aggregate(self, name: str, args: tuple[Any, ...], source: ESet) -> Any:
        if name == "count":
            word = args[0].value if args and isinstance(args[0], ql.Str) else "nwr"
            counts = source.counts()
            said = {"nodes": counts["nodes"], "ways": counts["ways"], "relations": counts["relations"],
                    "areas": counts["areas"], "deriveds": counts["derived"],
                    "nwr": counts["nodes"] + counts["ways"] + counts["relations"],
                    "nw": counts["nodes"] + counts["ways"], "wr": counts["ways"] + counts["relations"],
                    "nr": counts["nodes"] + counts["relations"]}
            if word not in said:
                raise Refused(f"count({word}) counts nodes, ways, relations, areas, deriveds or nwr")
            return str(said[word])
        if not args:
            raise Refused(f"{name}() aggregates an evaluator over a set: give it one")
        # read element by element, never listed whole: a set may be the country, its values long
        shapes: list[Any] = []
        distinct: set[str] = set()
        length = 0
        total, numeric = 0.0, True
        low = high = math.nan  # numbers' least and most
        first: str | None = None  # texts' least and most, for values that are not all numbers
        last: str | None = None
        for element in self.elements(source):
            value = self.eval(args[0], element, source)
            if name == "gcat":
                if isinstance(value, list):
                    shapes += value
                    if _shape_points(shapes) > POINTS_MAX:
                        raise Refused(f"gcat() gathers more than {POINTS_MAX:,} points: narrow the set")
                continue
            text = _text(value)
            if text == "":
                continue
            if name in ("u", "set"):
                if text not in distinct:
                    distinct.add(text)
                    length += len(text) + 1
                    if name == "u" and len(distinct) > 1:
                        return "< multiple values found >"
                    if length > VALUE_MAX:
                        raise Refused(f"{name}() gathers more than {VALUE_MAX:,} characters: narrow the set")
                continue
            number = _number(text)
            numeric = numeric and math.isfinite(number)
            if math.isfinite(number):
                total += number
                low = number if math.isnan(low) else min(low, number)
                high = number if math.isnan(high) else max(high, number)
            first = text if first is None else min(first, text)
            last = text if last is None else max(last, text)
        if name == "gcat":
            return shapes
        if name == "u":
            return distinct.pop() if distinct else ""
        if name == "set":
            return ";".join(sorted(distinct))
        if name == "sum":
            return _fmt(total)
        if name in ("min", "max"):
            if first is None:
                return ""
            if numeric:
                return _fmt(low if name == "min" else high)
            return first if name == "min" else last
        raise Refused(f"{name}() is not an aggregator Landmarks knows")


_AGGREGATORS = frozenset({"count", "u", "set", "sum", "min", "max", "gcat"})


# -- values ----------------------------------------------------------------------------------------


def _fmt(value: float) -> str:
    if not math.isfinite(value):
        return "NaN"
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.10g}"


def _text(value: Any) -> str:
    if isinstance(value, list):
        return "geometry"
    return "" if value is None else str(value)


def _number(value: Any) -> float:
    if isinstance(value, list):
        return math.nan
    try:
        return float(str(value).strip())
    except ValueError:
        return math.nan


def _truthy(value: Any) -> bool:
    if isinstance(value, list):
        return bool(value)
    text = _text(value).strip()
    if text == "":
        return False
    number = _number(text)
    return number != 0 if math.isfinite(number) else True


def _compare(op: str, left: float, right: float) -> bool:
    return {"gt": left > right, "ge": left >= right, "lt": left < right, "le": left <= right}[op]


def _clause_on_tags(clause: filters.Clause, tags: dict[str, str]) -> bool:
    if clause.op == "kre":
        key_regex, value_regex = filters.pattern(clause.key, clause.icase), filters.pattern(clause.value, clause.icase)
        return any(key_regex.search(k) and value_regex.search(v) for k, v in tags.items())
    value = tags.get(clause.key)
    if clause.op == "has":
        return value is not None
    if clause.op == "not":
        return value is None
    if clause.op == "eq":
        return value == clause.value
    if clause.op == "ne":
        return value != clause.value
    if clause.op in ("re", "nre"):
        hit = value is not None and bool(filters.pattern(clause.value, clause.icase).search(value))
        return hit if clause.op == "re" else not hit
    said = filters.number(value) if value is not None else None
    return said is not None and _compare(clause.op, said, float(clause.value))


def _date(value: Any) -> str:
    """A date as Overpass's `date()` gives it: a number that orders dates (years, months as twelfths, days
    as 31sts), "NaN" for no date."""
    found = re.match(r"\s*(-?\d{1,4})(?:-(\d{1,2})(?:-(\d{1,2}))?)?", _text(value))
    if found is None:
        return "NaN"
    year = int(found.group(1))
    month = int(found.group(2) or 1)
    day = int(found.group(3) or 1)
    return _fmt(year + (month - 1) / 12 + (day - 1) / 372)


def _suffix(value: Any) -> str:
    found = re.match(r"\s*-?\d+(?:[.,]\d+)?\s*(.*)$", _text(value))
    return found.group(1) if found else ""


def _lrs(value: Any) -> list[str]:
    return [part for part in _text(value).split(";") if part != ""]


def _lrs_pick(values: list[str], pick: Callable[..., Any]) -> str:
    numbers = [_number(v) for v in values]
    if values and all(math.isfinite(n) for n in numbers):
        return _fmt(pick(numbers))
    return pick(values) if values else ""


def _leading(value: Any) -> str:
    """Overpass's `number()`: the number a value starts with (`20 m` is 20), NaN for one that starts with none."""
    plain = _number(value)
    if math.isfinite(plain):
        return _fmt(plain)
    said = filters.number(_text(value))
    return "NaN" if said is None else _fmt(said)


_PURE: dict[str, Callable[..., Any]] = {
    "number": _leading,
    "is_number": lambda x: "0" if _leading(x) == "NaN" else "1",
    "suffix": _suffix,
    "date": _date,
    "is_date": lambda x: "0" if _date(x) == "NaN" else "1",
    "lrs_in": lambda x, y: "1" if _text(x) in _lrs(y) else "0",
    "lrs_isect": lambda x, y: ";".join(sorted(set(_lrs(x)) & set(_lrs(y)))),
    "lrs_union": lambda x, y: ";".join(sorted(set(_lrs(x)) | set(_lrs(y)))),
    "lrs_min": lambda x: _lrs_pick(_lrs(x), min),
    "lrs_max": lambda x: _lrs_pick(_lrs(x), max),
    "center": lambda geom: [("point", _center(_geojson(geom)))] if isinstance(geom, list) and geom else [],
    "hull": lambda geom: _hull(geom) if isinstance(geom, list) else [],
}


# -- geometry ----------------------------------------------------------------------------------------


def _shape_points(geometry: list[Any]) -> int:
    """How many coordinates shapes hold."""
    total = 0
    for kind, rows in geometry:
        if kind == "point":
            total += 1
        elif kind == "line":
            total += len(rows)
        else:
            total += sum(len(ring) for ring in rows)
    return total


def _reduce_any(values: np.ndarray, starts: np.ndarray) -> np.ndarray:
    """Whether any value in each run `starts[i]:starts[i + 1]` holds."""
    count = len(starts) - 1
    out = np.zeros(count, dtype=bool)
    if not len(values) or count <= 0:
        return out
    lengths = np.diff(starts)
    filled = lengths > 0
    out[filled] = np.logical_or.reduceat(values, starts[:-1][filled])
    return out


def _densify(x: np.ndarray, y: np.ndarray, step: float | None,
             most: int | None = None) -> tuple[np.ndarray, np.ndarray]:
    """A line's points with points every `step` metres between them; `Refused` past `most` points."""
    if step is None or len(x) < 2:
        return x, y
    dx, dy = np.diff(x), np.diff(y)
    inner = np.minimum(np.hypot(dx, dy) // step, 10_000).astype(np.int64)  # points laid inside each segment
    if most is not None and int(inner.sum()) + len(x) > most:
        raise Refused("this around measures from too many long lines at this radius: narrow it, or widen the "
                      "radius")
    counts = inner + 1  # with its start
    segment = np.repeat(np.arange(len(dx)), counts)
    share = _ramp(counts) / (inner[segment] + 1)
    return (np.append(x[:-1][segment] + dx[segment] * share, x[-1]),
            np.append(y[:-1][segment] + dy[segment] * share, y[-1]))


def _near(cx: np.ndarray, cy: np.ndarray, rx: np.ndarray, ry: np.ndarray, radius: float,
          budget: Budget) -> np.ndarray:
    """Which candidate points stand within `radius` of a reference point: cells a radius wide, each
    candidate against the nine cells round it."""
    out = np.zeros(len(cx), dtype=bool)
    if not len(cx) or not len(rx):
        return out
    cell = max(radius, 1e-3)
    rkx, rky = np.floor(rx / cell).astype(np.int64), np.floor(ry / cell).astype(np.int64)
    rkeys = rkx * 4_000_003 + rky
    order = np.argsort(rkeys, kind="stable")
    rkeys, rxs, rys = rkeys[order], rx[order], ry[order]
    ckx, cky = np.floor(cx / cell).astype(np.int64), np.floor(cy / cell).astype(np.int64)
    weighed = 0
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            keys = (ckx + dx) * 4_000_003 + (cky + dy)
            lo = np.searchsorted(rkeys, keys, side="left")
            hi = np.searchsorted(rkeys, keys, side="right")
            spans = hi - lo
            weighed += int(spans.sum())
            if weighed > AROUND_PAIRS_MAX:
                raise Refused("this around holds too many things here to measure: narrow it")
            budget.tick(int(spans.sum()) // 64 + 1)
            have = np.flatnonzero((spans > 0) & ~out)
            if not len(have):
                continue
            who = np.repeat(have, spans[have])
            at = np.concatenate([np.arange(lo[i], hi[i]) for i in have]) if len(have) < 50_000 else \
                (np.repeat(lo[have], spans[have]) + _ramp(spans[have]))
            close = np.hypot(cx[who] - rxs[at], cy[who] - rys[at]) <= radius
            out[who[close]] = True
    return out


def _ramp(spans: np.ndarray) -> np.ndarray:
    """0, 1, ..., n-1 for each span, end to end."""
    starts = np.cumsum(spans) - spans
    return np.arange(int(spans.sum())) - np.repeat(starts, spans)


def _in_ring(ring: np.ndarray, lat: np.ndarray, lon: np.ndarray, budget: Budget | None = None) -> np.ndarray:
    """Even-odd: which points (lat, lon) a ring (lat, lon rows) holds. The points are sorted by latitude so
    each edge reads only those in its band: the work is the points times the edges crossing a parallel,
    not times every edge."""
    order = np.argsort(lat, kind="stable")
    slat, slon = lat[order], lon[order]
    flipped = np.zeros(len(lat), dtype=bool)
    ay, ax = ring[:, 0], ring[:, 1]
    by, bx = np.roll(ay, -1), np.roll(ax, -1)
    keep = ay != by
    ay, ax, by, bx = ay[keep], ax[keep], by[keep], bx[keep]
    low, high = np.minimum(ay, by), np.maximum(ay, by)
    starts = np.searchsorted(slat, low, side="left")
    ends = np.searchsorted(slat, high, side="left")
    if budget is not None:
        budget.tick(int((ends - starts).sum()) // 64 + len(ay))
    for i in np.flatnonzero(ends > starts).tolist():
        lo, hi = int(starts[i]), int(ends[i])
        band = slat[lo:hi]
        at = ax[i] + (band - ay[i]) * (bx[i] - ax[i]) / (by[i] - ay[i])
        flipped[lo:hi] ^= slon[lo:hi] < at
    out = np.zeros(len(lat), dtype=bool)
    out[order] = flipped
    return out


def _metres_of(rows: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    lat0 = float(np.mean(rows[:, 0]))
    return rows[:, 1] * _K * math.cos(math.radians(lat0)), rows[:, 0] * _K


def _length(geometry: list[Any]) -> float:
    total = 0.0
    for kind, rows in geometry:
        if kind == "line":
            x, y = _metres_of(np.asarray(rows))
            total += float(np.hypot(np.diff(x), np.diff(y)).sum())
        elif kind == "polygon":
            for ring in rows:
                x, y = _metres_of(np.asarray(ring))
                total += float(np.hypot(np.diff(x), np.diff(y)).sum())
    return total


def _area(geometry: list[Any]) -> float:
    total = 0.0
    for kind, rows in geometry:
        if kind != "polygon":
            continue
        for n, ring in enumerate(rows):
            x, y = _metres_of(np.asarray(ring))
            size = abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2
            total += size if n == 0 else -size
    return max(total, 0.0)


def _hull(geometry: list[Any]) -> list[Any]:
    points = [np.atleast_2d(np.asarray(rows if kind != "polygon" else rows[0], dtype=np.float64))
              if kind != "point" else np.array([rows], dtype=np.float64) for kind, rows in geometry]
    if not points:
        return []
    every = np.concatenate(points)
    if len(every) < 3:
        return [("point", (float(every[0, 0]), float(every[0, 1])))]
    hull = cv2.convexHull(every[:, ::-1].astype(np.float32)).reshape(-1, 2)[:, ::-1].astype(np.float64)
    return [("polygon", [np.vstack([hull, hull[:1]])])]


def _geojson(geometry: list[Any] | None) -> dict[str, Any] | None:
    if not geometry:
        return None

    def ring(rows: np.ndarray) -> list[list[float]]:
        rows = np.asarray(rows, dtype=np.float64)
        out = np.round(rows[:, ::-1], 7).tolist()
        if out and out[0] != out[-1]:
            out.append(out[0])
        return out

    shapes = []
    for kind, rows in geometry:
        if kind == "point":
            shapes.append({"type": "Point", "coordinates": [round(rows[1], 7), round(rows[0], 7)]})
        elif kind == "line":
            shapes.append({"type": "LineString", "coordinates": np.round(np.asarray(rows)[:, ::-1], 7).tolist()})
        else:
            shapes.append({"type": "Polygon", "coordinates": [ring(part) for part in rows]})
    if len(shapes) == 1:
        return shapes[0]
    if all(shape["type"] == "Polygon" for shape in shapes):
        return {"type": "MultiPolygon", "coordinates": [shape["coordinates"] for shape in shapes]}
    return {"type": "GeometryCollection", "geometries": shapes}


def _flat(geometry: dict[str, Any] | None) -> list[list[float]]:
    if geometry is None:
        return []
    if geometry["type"] == "GeometryCollection":
        return [point for part in geometry["geometries"] for point in _flat(part)]
    coords = geometry["coordinates"]
    if geometry["type"] == "Point":
        return [coords]
    if geometry["type"] in ("LineString", "MultiPoint"):
        return coords
    if geometry["type"] in ("Polygon", "MultiLineString"):
        return [point for ring in coords for point in ring]
    return [point for polygon in coords for ring in polygon for point in ring]


def _coordinate_count(geometry: dict[str, Any] | None) -> int:
    return len(_flat(geometry))


def _center(geometry: dict[str, Any] | None) -> tuple[float, float] | None:
    points = _flat(geometry)
    if not points:
        return None
    lons = [p[0] for p in points]
    lats = [p[1] for p in points]
    return (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2


def _bounds(geometry: dict[str, Any] | None) -> list[float] | None:
    points = _flat(geometry)
    if not points:
        return None
    lons = [p[0] for p in points]
    lats = [p[1] for p in points]
    return [min(lats), min(lons), max(lats), max(lons)]


def _cost(item: Any) -> int:
    """Cheap filters first: ids and tags narrow what the dear ones (around, if) read."""
    order = (ql.IdFilter, ql.TagFilter, ql.BBoxFilter, ql.PivotFilter, ql.RecurseFilter, ql.PolyFilter,
             ql.AreaFilter, ql.AroundFilter, ql.IfFilter)
    return next((n for n, kind in enumerate(order) if isinstance(item, kind)), len(order))


# -- the map tiles alone -----------------------------------------------------------------------------


Plan = filters.TilePlan | filters.Footprints


#: A statement as a query writes it, for what is said of it.
_STATEMENT_WORDS = {"Foreach": "foreach", "ForLoop": "for", "IfBlock": "if", "IsIn": "is_in", "MapToArea": "map_to_area",
                    "Make": "make", "Convert": "convert", "Difference": "a difference", "Recurse": "< or <<"}
#: Where the analyst gets a country pack, as the panel names it.
PACK_SECTION = "Map data"


def needs_said(area: Sequence[tuple[float, float]] | None, why: str) -> str:
    """What a query the tiles can't answer needs, and where to get it: "Needs the Yemen pack (Map data): the
    map tiles answer tags alone, not around, poly, id, if: or members."."""
    from . import pack

    return f"Needs {pack.offer(area, sized=False)} ({PACK_SECTION}): {why}."


def tile_plan(script: ql.Script) -> tuple[list[tuple[Any, Plan]] | None, str]:
    """Whether the map tiles alone answer a query: its statements tag queries they answer
    (`filters.tile_plan`, or the building footprints for heights, `filters.footprints`), unions, sets and
    outs; the plans, or None and why not."""
    plans: list[tuple[Any, Plan]] = []

    def walk(body: Sequence[Any]) -> str:
        for statement in body:
            if isinstance(statement, ql.Union):
                why = walk(statement.body)
                if why:
                    return why
            elif isinstance(statement, ql.Query):
                if statement.geocode is not None or statement.inputs or "area" in statement.types \
                        or "derived" in statement.types:
                    return "the map tiles hold no ids, sets or areas"
                # tags, and an if: comparing one tag with a number read as the bracket it is (the footprints'
                # heights answer it with [building], `filters.footprints`)
                read = [f.clause if isinstance(f, ql.TagFilter) else ql.number_clause(f.expr)
                        for f in statement.filters if isinstance(f, (ql.TagFilter, ql.IfFilter))]
                clauses = [clause for clause in read if clause is not None]
                if len(clauses) != len([f for f in statement.filters if not isinstance(f, ql.BBoxFilter)]):
                    return "the map tiles answer tags alone, not around, poly, id, if: or members"
                if not clauses:
                    return "the map tiles list things by their tags, and this query names none"
                try:
                    found = filters.Filter(frozenset(statement.types), tuple(clauses))
                except filters.FilterError as exc:
                    return str(exc)
                plan, why = filters.tile_plan(found)
                if plan is None and found.elements != filters.ELEMENTS:
                    # the tiles don't tell a node from a way or a relation: what they hold of it is read
                    plan = filters.tile_plan(filters.with_elements(found, filters.ELEMENTS))[0]
                chosen: Plan | None = plan if plan is not None else filters.footprints(found)
                if chosen is None:
                    return why
                plans.append((statement, chosen))
            elif isinstance(statement, (ql.Out, ql.Item)):
                continue
            elif isinstance(statement, ql.Recurse) and statement.op in (">", ">>"):
                continue  # the tiles hold shapes whole: down adds nothing (`run_tiles`)
            else:
                said = _STATEMENT_WORDS.get(type(statement).__name__, type(statement).__name__.lower())
                return f"the map tiles hold no ids or members, which {said} reads"
        return ""

    why = walk(script.body)
    return (None, why) if why else (plans, "")


def run_tiles(prepared_id: str, script: ql.Script, plans: list[tuple[Any, Plan]], budget: Budget) -> Result:
    """A query the tiles answer, run over their features: each query's things, sets, unions and outs; no
    ids (the tiles carry none)."""
    from . import features  # features reads this module's neighbours

    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        raise t.NotRead(prepared_id)
    plan_of = {id(statement): plan for statement, plan in plans}
    sets: dict[str, list[dict[str, Any]]] = {"_": []}
    result = Result()

    def things(statement: ql.Query) -> list[dict[str, Any]]:
        plan = plan_of[id(statement)]
        properties = {"kind": None, "tag": None}
        out = []
        if isinstance(plan, filters.Footprints):
            stack = data.stack(prepared_id)
            if FOOTPRINTS_SAY not in result.says:
                result.says.append(FOOTPRINTS_SAY)
            out = plan.features(stack, properties) if stack is not None else []
        for group in plan.groups if isinstance(plan, filters.TilePlan) else ():
            if group.entry.read is None:
                continue
            near = features.Near(tiles_of.grid)
            found = features._from_base(tiles_of, near, group.entry.read, group.geometry, dict(properties),
                                        group.where_base) \
                if group.overture else features._from_tiles(tiles_of, near, group.entry.read, group.geometry,
                                                            {**properties, "source": features.TILES}, group.where)
            for _distance, _size, make in found:
                budget.tick()
                out.append(make())
                if len(out) > ELEMENTS_MAX:
                    result.truncated = True
                    return out
        boxes = [f for f in statement.filters if isinstance(f, ql.BBoxFilter)]
        if boxes:
            out = [feature for feature in out if all(_feature_in(feature, box) for box in boxes)]
        return out

    def run(body: Sequence[Any]) -> None:
        for statement in body:
            if isinstance(statement, ql.Query):
                sets[statement.into] = things(statement)
                result.counts.append({"line": statement.at.line, "col": statement.at.col, "statement": "query",
                                      "total": len(sets[statement.into])})
            elif isinstance(statement, ql.Union):
                gathered: list[dict[str, Any]] = []
                for part in statement.body:
                    run([part])
                    if not isinstance(part, ql.Out):
                        gathered += sets.get(getattr(part, "into", "_"), [])
                sets[statement.into] = _distinct(gathered)
            elif isinstance(statement, ql.Item):
                sets[statement.into] = sets.get(statement.name, [])
            elif isinstance(statement, ql.Recurse):
                sets[statement.into] = []  # a way's nodes: the tiles hold its shape whole, already given
            elif isinstance(statement, ql.Out):
                found = sets.get(statement.input, [])
                if statement.count:
                    result.counts.append({"line": statement.at.line, "col": statement.at.col,
                                          "statement": "out count", "total": len(found)})
                    if script.settings.csv is not None:
                        result.csv_rows.append([str(len(found)) if name == "::count" else ""
                                                for name in script.settings.csv.fields])
                    continue
                result.outs += 1
                for feature in found[:statement.limit] if statement.limit is not None else found:
                    if len(result.elements) >= ELEMENTS_MAX:
                        result.truncated = True
                        break
                    emit(feature)

    def emit(feature: dict[str, Any]) -> None:
        said = feature["properties"]
        tags = said.get("tags") or ({"name": said["name"]} if said.get("name") else {})
        result.elements.append({**feature, "id": None, "properties": {**said, "type": None, "id": None, "tags": tags}})
        spec = script.settings.csv
        if spec is not None:
            middle = _center(feature["geometry"])
            row = []
            for name in spec.fields:
                if name in ("::lat", "::lon") and middle is not None:
                    row.append(f"{middle[0] if name == '::lat' else middle[1]:.7f}")
                else:
                    row.append("" if name.startswith("::") else str(tags.get(name, "")))
            result.csv_rows.append(row)

    run(script.body)
    if not result.outs:
        for feature in sets.get("_", [])[:ELEMENTS_MAX]:
            emit(feature)
    result.says.insert(0, TILES_SAY)
    return result


#: What a run over the map tiles alone says of itself.
TILES_SAY = ("Read from the map tiles, before a country pack: no ids, no telling a node from a way, values merged "
             "as the tiles hold them, names on points of interest only, and shapes whole.")
FOOTPRINTS_SAY = f"{filters.FOOTPRINT_SOURCE[:1].upper()}{filters.FOOTPRINT_SOURCE[1:]}."


def _distinct(features_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out = []
    for feature in features_list:
        key = repr(feature["geometry"])
        if key not in seen:
            seen.add(key)
            out.append(feature)
    return out


def _feature_in(feature: dict[str, Any], box: ql.BBoxFilter) -> bool:
    return any(box.south <= lat <= box.north and box.west <= lon <= box.east for lon, lat in _flat(feature["geometry"]))


# -- running a query for the routes --------------------------------------------------------------------


_runs: dict[str, Budget] = {}
_runs_lock = threading.Lock()
#: Held by the one query running, from a route, a score or the map's eye; a route's waits this long, then
#: is told, a score's as long as a run may take.
_one = threading.Lock()
ONE_WAIT_S = 2.0
#: The run id that stops every running query (`cancel`).
ALL_RUNS = "all"
#: What is said of a query whose things were cut at `ELEMENTS_MAX` or `POINTS_MAX`.
CUT_SAY = (f"Only the first {ELEMENTS_MAX:,} things the query gives are read (or {POINTS_MAX:,} points): narrow "
           "it to read them all.")


def cancel(run_id: str) -> bool:
    """Stop a run by the id its caller gave it, or every run with `all` (a clue's or an item's query a score
    reads included); whether one was running."""
    with _runs_lock:
        budgets = list(_runs.values()) if run_id == ALL_RUNS else [b for b in [_runs.get(run_id)] if b is not None]
    for budget in budgets:
        budget.cancel.set()
    return bool(budgets)


def _drawn(prepared_id: str) -> tuple[list[tuple[float, float]], tuple[float, float, float, float],
                                       tuple[float, float]]:
    """The area drawn, `{{bbox}}` (the box its map was read in detail: the area and its ring, as the tag counts
    count) and `{{center}}` (the area's middle)."""
    area = data.area_of(prepared_id) or []
    lats = [p[0] for p in area]
    lons = [p[1] for p in area]
    tiles_of = data.area_tiles(prepared_id)
    box = tiles_of.detail_box if tiles_of is not None else (min(lats), min(lons), max(lats), max(lons))
    middle = ((min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2)
    return list(area), (float(box[0]), float(box[1]), float(box[2]), float(box[3])), middle


def check(text: str) -> dict[str, Any]:
    """A query read for its syntax as it is typed: `{ok, errors: [{line, col, message}], statements, settings,
    style, tiles}` (`tiles`: whether the map tiles alone may answer it)."""
    try:
        script = ql.parse(text, bbox=(0.0, 0.0, 0.0, 0.0), center=(0.0, 0.0))
    except ql.QLError as exc:
        return {"ok": False, "errors": [exc.json()], "statements": 0, "settings": None, "style": [], "tiles": False,
                "tiles_why": ""}
    plans, why = tile_plan(script)
    settings = script.settings
    return {"ok": True, "errors": [], "statements": ql._count(script.body),
            "settings": {"out": settings.out, "timeout": settings.timeout, "bbox": settings.bbox,
                         "csv": None if settings.csv is None else list(settings.csv.fields)},
            "style": script.style, "tiles": plans is not None, "tiles_why": needs_said(None, why) if why else ""}


def run(prepared_id: str, text: str, *, run_id: str | None = None) -> dict[str, Any]:
    """A query run over a read area: `{ok, elements, counts, style, csv, errors, unsupported, needs_pack,
    says, truncated, took_s}`. Over the pack's whole model when read, else over the tiles when they answer
    it, else `needs_pack` and why. `t.NotRead` for an area not read."""
    from . import pack

    started = time.monotonic()
    if data.area_tiles(prepared_id) is None:
        raise t.NotRead(prepared_id)
    drawn, box, center = _drawn(prepared_id)
    answer: dict[str, Any] = {"ok": False, "source": None, "elements": [], "counts": [], "style": [], "csv": None,
                              "errors": [], "unsupported": [], "needs_pack": False, "says": "", "truncated": False,
                              "took_s": 0.0}
    try:
        script = ql.parse(text, bbox=box, center=center)
    except ql.QLError as exc:
        answer["errors"] = [exc.json()]
        return answer
    answer["style"] = script.style
    timeout = min(script.settings.timeout or TIMEOUT_DEFAULT, TIMEOUT_MAX)
    budget = Budget(timeout)
    if not _one.acquire(timeout=ONE_WAIT_S):  # one query at a time: a whole map is heavy
        answer["errors"] = [{"line": 0, "col": 0, "message": "Another query is running: stop it, or run this one "
                                                             "when it ends."}]
        return answer
    run_key = run_id or f"route-{id(budget)}"  # `cancel("all")` reaches a run given no id too
    with _runs_lock:
        _runs[run_key] = budget
    try:
        state = pack.area_state(prepared_id, retry=True)
        osm = pack.area_osm(prepared_id) if state["state"] == "ready" else None
        if osm is not None:
            result = Run(osm, script, budget, drawn).run()
            answer["source"] = t.PACK
        else:
            plans, why = tile_plan(script)
            if plans is None:
                answer["needs_pack"] = True
                answer["says"] = (pack.unready(state, "run it again") if state["state"] in ("reading", "failed")
                                  else needs_said(data.area_of(prepared_id), why))
                return answer
            result = run_tiles(prepared_id, script, plans, budget)
            answer["source"] = t.TILES
    except Refused as exc:
        answer["errors"] = [exc.json()]
        return answer
    except filters.FilterError as exc:
        answer["errors"] = [{"line": 0, "col": 0, "message": str(exc)}]
        return answer
    finally:
        _one.release()
        with _runs_lock:
            _runs.pop(run_key, None)
        answer["took_s"] = round(time.monotonic() - started, 2)
    said = [*result.says, *script.notes]
    if script.settings.out == "xml":
        said.append("[out:xml] is answered as json: the map reads GeoJSON.")
    answer.update(ok=True, elements=result.elements, counts=result.counts, unsupported=result.unsupported,
                  truncated=result.truncated, says=" ".join(said))
    if script.settings.csv is not None:
        answer["csv"] = _csv_text(script.settings.csv, result.csv_rows)
    return answer


def _csv_text(spec: ql.Csv, rows: list[list[str]]) -> str:
    buffer = io.StringIO()
    writer = csv_module.writer(buffer, delimiter=spec.sep[:1] or "\t", lineterminator="\n")
    if spec.header:
        writer.writerow(["@" + name[2:] if name.startswith("::") else name for name in spec.fields])
    writer.writerows(rows)
    return buffer.getvalue()


# -- a query as a thing ----------------------------------------------------------------------------


def is_query(name: str) -> bool:
    return name.startswith(NAME_PREFIX)


def name_of(text: str) -> str:
    """What a clue holding a query is named by: the prefix and its text, trimmed. QLError for a text that
    does not read, read once for every clue and item naming it (`_misread`)."""
    trimmed = text.strip()
    error = _misread(trimmed)
    if error is not None:
        raise ql.QLError(str(error), error.line, error.col)
    return NAME_PREFIX + trimmed


@functools.lru_cache(maxsize=256)
def _misread(text: str) -> ql.QLError | None:
    try:
        ql.parse(text, bbox=(0.0, 0.0, 0.0, 0.0), center=(0.0, 0.0))
    except ql.QLError as exc:
        return exc
    return None


@functools.lru_cache(maxsize=256)
def needs(name: str) -> str | None:
    """What a query a clue names needs past the tiles every area reads (as `data._tag_needs` says it):
    nothing when the tiles answer it, Overture's base theme when its tags are there, else the pack."""
    try:
        script = ql.parse(name[len(NAME_PREFIX):], bbox=(0.0, 0.0, 0.0, 0.0), center=(0.0, 0.0))
    except ql.QLError:
        return "pack"
    plans, _why = tile_plan(script)
    if plans is None:
        return "pack"
    return "base" if any(group.overture for _statement, plan in plans if isinstance(plan, filters.TilePlan)
                         for group in plan.groups) else None


#: How a query a clue holds is named in a sentence (`tags.phrases`, `tags.plural`).
PLURAL = "Things the query finds"


def phrases(name: str) -> tuple[str, str, str]:
    return "Something the query finds", "thing the query finds", "thing the query finds"


def view(prepared_id: str, stack: g.MapStack, name: str, kind: str) -> t.View:
    """What a clue holding a query reads, as `kind`: what its `out` statements give, over the pack's whole
    model when read, else over the tiles when they answer it; nothing, and why, otherwise."""
    from . import pack

    text = name[len(NAME_PREFIX):]
    geometry: t.Geometry = "point" if kind in g.POINT_KINDS else "line" if kind in t.LINE_READ else "area"
    shown = t.Tag(name, "Thing the query finds", "Other", None, geometry, (), t.PACK, (name,), kind, False,
                  plural=PLURAL)
    nothing = t.TagLayer(np.zeros((0, 2)), None, [], data.OSM, False)
    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        raise t.NotRead(prepared_id)
    state = pack.area_state(prepared_id, retry=True)
    osm = pack.area_osm(prepared_id) if state["state"] == "ready" else None
    try:
        script = parse_for(prepared_id, text)
    except ql.QLError as exc:
        return t.View(t.stack_of(stack, shown, nothing), f"The query does not read: {exc}", "error")

    reading = osm.key if osm is not None else f"tiles-{tiles_of.generation}"

    def make(tiles: data.AreaTiles) -> t.TagLayer:
        elements, _source, said = elements_of(prepared_id, script, state, osm)
        _keep_said((prepared_id, reading, name, kind), said if CUT_SAY in said else "")
        return lay([feature["geometry"] for feature in elements], tiles.grid, kind, data.OSM)

    if osm is None and tile_plan(script)[0] is None:
        _elements, _source, said = elements_of(prepared_id, script, state, osm)
        return t.View(t.stack_of(stack, shown, nothing), said, state["state"])
    try:
        if osm is not None:
            key = (osm.key, name, kind)
            with pack._lock:
                made = pack._layers.get(key)
            if made is None:
                made = make(tiles_of)
                with pack._lock:
                    pack._layers[key] = made
                    while len(pack._layers) > 1 and len(pack._layers) > t.LAYERS_KEPT:
                        pack._layers.popitem(last=False)
        else:
            made = t.kept_layer(prepared_id, f"{name}|{kind}", make)
    except (Refused, filters.FilterError) as exc:
        return t.View(t.stack_of(stack, shown, nothing), f"The query could not run here: {exc}", "error")
    said = _said_of((prepared_id, reading, name, kind))
    return t.View(t.stack_of(stack, shown, made), version=reading if osm is not None else "tiles", says=said)


#: What was said of the last query things laid (a cut), kept beside their layers.
_said: OrderedDict[tuple[str, str, str, str], str] = OrderedDict()
_said_lock = threading.Lock()


def _keep_said(key: tuple[str, str, str, str], said: str) -> None:
    with _said_lock:
        _said[key] = said
        while len(_said) > 4 * t.LAYERS_KEPT:
            _said.popitem(last=False)


def _said_of(key: tuple[str, str, str, str]) -> str:
    with _said_lock:
        return _said.get(key, "")


def parse_for(prepared_id: str, text: str) -> ql.Script:
    """A query read for a read area: its `{{bbox}}` and `{{center}}` are the area's (`_drawn`)."""
    _area, box, center = _drawn(prepared_id)
    return ql.parse(text, bbox=box, center=center)


def elements_of(prepared_id: str, script: ql.Script, state: dict[str, Any], osm: oa.OsmArea | None, *,
                wait_s: float = TIMEOUT_MAX) -> tuple[list[dict[str, Any]], str | None, str]:
    """What a query gives over a read area, as a clue's view and the map's eye read it: (its GeoJSON
    features, where they were read from, what is said, `CUT_SAY` when its things were cut). Over the pack's
    whole model when read, else over the tiles when they answer it, else nothing and why (the pack being
    read, or the one to offer). One query at a time (`_one`, waited for `wait_s`), stopped by
    `cancel("all")`. `Refused` or `FilterError` for a run that stops."""
    from . import pack

    plans, why = tile_plan(script) if osm is None else (None, "")
    if osm is None and plans is None:
        said = (pack.unready(state, "what it holds comes") if state["state"] in ("reading", "failed")
                else needs_said(data.area_of(prepared_id), why))
        return [], None, said
    budget = Budget(min(script.settings.timeout or TIMEOUT_DEFAULT, TIMEOUT_MAX))
    if not _one.acquire(timeout=wait_s):
        raise Refused("another query is running: stop it, or ask again when it ends")
    run_id = f"thing-{id(budget)}"
    with _runs_lock:
        _runs[run_id] = budget
    try:
        if osm is not None:
            result = Run(osm, script, budget, _drawn(prepared_id)[0]).run()
        else:
            assert plans is not None
            result = run_tiles(prepared_id, script, plans, budget)
    finally:
        with _runs_lock:
            _runs.pop(run_id, None)
        _one.release()
    told = [*result.says, *([CUT_SAY] if result.truncated else [])]
    return result.elements, t.PACK if osm is not None else t.TILES, " ".join(told)


#: A point a query gives under a kind read as areas (an address node, a café drawn as a node) stands for a
#: thing of that kind there: laid as a square this wide about it, an outline like any other.
POINT_AREA_M = 8.0


def lay(geometries: Sequence[dict[str, Any] | None], grid: g.Grid, kind: str, origin: int) -> t.TagLayer:
    """GeoJSON geometries laid on a grid as a tag of `kind` reads them: points (any shape by its middle),
    lines (an area by its outline) or areas (filled; their outlines kept, a point a square POINT_AREA_M
    wide about it)."""
    if kind in g.POINT_KINDS:
        points = []
        for geometry in geometries:
            middle = _center(geometry)
            if middle is not None:
                x, y = grid.xy(np.array(middle[0]), np.array(middle[1]))
                points.append((float(x), float(y)))
        return t.TagLayer(t.one_a_cell(grid, points), None, [], origin, True)
    ss = 2
    rect = (0, grid.height, 0, grid.width)
    painter = data.Painter(grid, grid.bounds())
    canvas = np.zeros((grid.height * ss, grid.width * ss), dtype=np.uint8)
    lines = kind in t.LINE_READ
    from . import pack  # pack reads this module's neighbours

    thickness = max(1, round(pack.LINE_WIDTH_M / (grid.res_m / ss)))
    outlines: list[np.ndarray] = []
    for geometry in geometries:
        for form, coordinates in _shapes(geometry):
            rows = np.asarray(coordinates, dtype=np.float64).reshape(-1, 2)  # (lon, lat)
            if form == "point":
                if lines or not len(rows):
                    continue  # a point is no line
                form, rows = "polygon", _square(rows[0], grid)
            if len(rows) < 2:
                continue
            pixels, metres = painter.on_patch(rows[:, 1], rows[:, 0], rect, ss)
            if form == "polygon" and not lines:
                cv2.fillPoly(canvas, [pixels], 255, cv2.LINE_8, painter.shift)
                if len(outlines) < t.OUTLINES_MAX and len(metres) >= 3:
                    outlines.append(metres.astype(np.float32))
            elif lines:
                cv2.polylines(canvas, [pixels], False, 255, thickness, cv2.LINE_8, painter.shift)
    return t.TagLayer(np.zeros((0, 2)), painter.share(canvas, rect, ss, False), outlines, origin, True)


def _square(at: np.ndarray, grid: g.Grid) -> np.ndarray:
    """A square POINT_AREA_M wide about a point (lon, lat), its corners as (lon, lat) rows."""
    x, y = grid.xy(np.array(at[1]), np.array(at[0]))
    half = POINT_AREA_M / 2
    xs = float(x) + np.array([-half, half, half, -half])
    ys = float(y) + np.array([-half, -half, half, half])
    lat, lon = grid.latlon(xs, ys)
    return np.stack([lon, lat], axis=1)


def _shapes(geometry: dict[str, Any] | None) -> Iterator[tuple[str, list[list[float]]]]:
    if geometry is None:
        return
    kind = geometry["type"]
    if kind == "GeometryCollection":
        for part in geometry["geometries"]:
            yield from _shapes(part)
    elif kind == "Point":
        yield "point", [geometry["coordinates"]]
    elif kind == "MultiPoint":
        for point in geometry["coordinates"]:
            yield "point", [point]
    elif kind == "LineString":
        yield "line", geometry["coordinates"]
    elif kind == "Polygon":
        yield "polygon", geometry["coordinates"][0]
    elif kind == "MultiPolygon":
        for polygon in geometry["coordinates"]:
            yield "polygon", polygon[0]

