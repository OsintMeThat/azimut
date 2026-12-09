"""A query pasted from Overpass Turbo, read for what Landmarks can search: each statement asking for things by
their tags becomes a thing (`filters.py`), `around` between two of them a Pattern pair, and the rest is
said, never dropped in silence. The query is read by the one Overpass parser (`ql.read_parts`), part by
part, so a part that does not read is said and the rest still maps.

What maps:

- `node`, `way`, `relation` (`rel`), `nwr`, `nw`, `wr`, `nr` with tag filters, the `if:` comparisons of a tag
  with a number (`(if: t["height"] > 20)`, `number(t["building:levels"]) >= 3`), and the sets they are put
  in (`->.a`, and `.a;` naming one again); a union's statements of the same tags on several elements merge
  into one thing;
- `(around.a:300)` (or `(around:300)`, round the statement before): the two things within 300 m, a pair;
- `{{bbox}}`, `(area.x)`, `area[...]`, `{{geocodeArea:...}}`: the area the query looks in, said as a note
  (the analyst draws the area on the map).

What is said and set aside (`skipped`, each with why): settings (`[out:json][timeout:25]`), `out`, recursions
(`>`, `<`), differences, the statements that compute rather than ask (`foreach`, `make`...), filters
Landmarks has no use for (ids, polygons, `around` a point, any other `if:`), and what does not read, with
the parser's own words (a user, a date: what a public extract cannot answer).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import filters, ql

#: A pasted query, its statements and the things it gives, at most.
TEXT_MAX = 20_000
STATEMENTS_MAX = 200
THINGS_MAX = 30


@dataclass
class _Mapped:
    things: list[dict[str, Any]] = field(default_factory=list)
    filters_of: list[filters.Filter] = field(default_factory=list)
    pairs: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    sets: dict[str, list[int]] = field(default_factory=dict)

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def skip(self, text: str, why: str) -> None:
        self.skipped.append({"text": text.strip()[:300], "why": why})


def _statement(statement: Any, text: str, mapped: _Mapped) -> list[int] | None:
    """One statement mapped: the things it leaves in its set, or None for one that leaves the sets as they
    were (an output, a recursion)."""
    if isinstance(statement, ql.Out):
        if statement.input != "_":
            mapped.skip(text, "names a set again: the things are already listed")
        else:
            mapped.skip(text, "prints what was found: the map shows it instead")
        return None
    if isinstance(statement, ql.Recurse):
        mapped.skip(text, "adds the members or parents of what was found: each thing is read whole")
        return None
    if isinstance(statement, ql.Item):
        found = list(mapped.sets.get(statement.name, []))
    elif isinstance(statement, ql.Query):
        found = _query(statement, text, mapped)
    elif isinstance(statement, ql.Union):
        found = []
        for part in statement.body:
            for index in _statement(part, text, mapped) or []:
                if index not in found:
                    found.append(index)
    elif isinstance(statement, ql.Difference):
        mapped.skip(text, "a difference of sets: Landmarks searches what stands, not what is left out")
        found = []
    else:
        mapped.skip(text, "computes rather than asks for things: run the whole query to see what it gives")
        found = []
    into = getattr(statement, "into", "_")
    mapped.sets[into] = found
    mapped.sets["_"] = found
    return found


def _query(query: ql.Query, text: str, mapped: _Mapped) -> list[int]:
    """`node[...]`, `way(around.a:300)[...]` and the like: a thing, and the pair its `around` makes."""
    if query.geocode is not None:
        mapped.note(f"The query looks in the area named {query.geocode[1].strip()}: draw that area on the map.")
        return []
    if "area" in query.types:
        named = next((f.clause.value for f in query.filters if isinstance(f, ql.TagFilter)
                      and f.clause.op == "eq" and f.clause.key.split(":")[0] == "name"), None)
        place = f" named {named.strip()}" if named else ""
        mapped.note(f"The query looks in an area{place}: draw that area on the map.")
        return []
    if "derived" in query.types:
        mapped.skip(text, "reads what the query made, not things on the map")
        return []
    if query.inputs:
        mapped.note(f"{text[:60]} reads from the set .{query.inputs[0]}: Landmarks reads the whole area instead.")
    clauses: list[filters.Clause] = []
    around: tuple[str, float] | None = None
    for item in query.filters:
        if isinstance(item, ql.TagFilter):
            clauses.append(item.clause)
        elif isinstance(item, ql.DrawnFilter):
            mapped.note("The query's {{bbox}} is the area drawn on the map.")
        elif isinstance(item, ql.BBoxFilter):
            mapped.note("The query's box in numbers is left out: draw the area on the map.")
        elif isinstance(item, (ql.AreaFilter, ql.PivotFilter)):
            continue  # the area's own note says it
        elif isinstance(item, ql.AroundFilter):
            if item.points:
                mapped.skip(text, "around a point given in numbers: put a pin and draw the area round it instead")
            else:
                around = (item.set or "_", float(item.radius))
        elif isinstance(item, ql.IfFilter) and (clause := ql.number_clause(item.expr)) is not None:
            clauses.append(clause)
        else:
            mapped.skip(_written(item), "a filter Landmarks has no use for (ids, polygons, members, other if:)")
    element = next(word for word, elements in ql.TYPE_WORDS.items() if elements == query.types)
    if not clauses:
        mapped.skip(text, f"asks for every {element} there: name what to look for")
        return []
    try:
        found = filters.parse(element + "".join(clause.text() for clause in clauses))
    except filters.FilterError as exc:
        mapped.skip(text, str(exc))
        return []
    index = _thing(found, mapped)
    if index is None:
        mapped.skip(text, f"past the {THINGS_MAX} things a search holds")
        return []
    if around is not None:
        _pair(around, index, text, mapped)
    return [index]


def _written(item: Any) -> str:
    """A filter written back, as the analyst would recognise it in the query."""
    if isinstance(item, ql.IdFilter):
        return f"(id:{','.join(str(i) for i in item.ids)})"
    if isinstance(item, ql.PolyFilter):
        return '(poly:"' + " ".join(f"{lat:g} {lon:g}" for lat, lon in item.points) + '")'
    if isinstance(item, ql.RecurseFilter):
        role = f":{filters.quoted(item.role)}" if item.role is not None else ""
        return f"({item.kind}{'' if item.set == '_' else '.' + item.set}{role})"
    if isinstance(item, ql.IfFilter):
        return "(if: ...)"
    return f"({type(item).__name__})"


def _thing(found: filters.Filter, mapped: _Mapped) -> int | None:
    """The thing for a filter: one already listed with the same clauses takes its elements too."""
    for index, known in enumerate(mapped.filters_of):
        if known.clauses == found.clauses:
            if not found.elements <= known.elements:
                merged = filters.with_elements(known, known.elements | found.elements)
                mapped.filters_of[index] = merged
                mapped.things[index] = _said(merged, mapped.things[index]["id"])
            return index
    if len(mapped.things) >= THINGS_MAX:
        return None
    mapped.filters_of.append(found)
    mapped.things.append(_said(found, f"q{len(mapped.things) + 1}"))
    return len(mapped.things) - 1


def _said(found: filters.Filter, ident: str) -> dict[str, Any]:
    checked = filters.check(found.text)
    return {"id": ident, "filter": checked["filter"], "name": checked["name"], "tag": checked["tag"],
            "kind": checked["kind"], "geometry": checked["geometry"], "needs_pack": checked["needs_pack"],
            "label": filters.plural(found.text), "says": checked["says"]}


def _pair(around: tuple[str, float], index: int, text: str, mapped: _Mapped) -> None:
    name, metres = around
    others = [other for other in mapped.sets.get(name, []) if other != index]
    if not others:
        mapped.skip(text, f"around {'the statement before' if name == '_' else 'the set ' + name}, which holds "
                          "no thing Landmarks reads")
        return
    if len(others) > 1:
        mapped.note(f"{mapped.things[index]['id']} is paired with {mapped.things[others[0]]['id']} only: a pair "
                    "joins two things.")
    pair = {"a": mapped.things[others[0]]["id"], "b": mapped.things[index]["id"], "within_m": metres}
    if pair not in mapped.pairs:
        mapped.pairs.append(pair)


def parse_query(text: str) -> dict[str, Any]:
    """A pasted Overpass query mapped: `{things, pairs, notes, skipped}` (`ValueError` past `TEXT_MAX`, or
    for a Turbo shortcut the parser does not know).

    - `things`: `{id, filter, name, tag, kind, geometry, needs_pack, label, says}` each (`filters.check`);
    - `pairs`: `{a, b, within_m}`, two things' ids;
    - `notes`: what the analyst does instead (draw the area the query names);
    - `skipped`: `{text, why}` for each part not mapped.
    """
    if len(text) > TEXT_MAX:
        raise ValueError(f"a query is {TEXT_MAX:,} characters at most")
    try:
        parts, _notes = ql.read_parts(text)
    except ql.QLError as exc:
        raise ValueError(str(exc)) from exc
    if len(parts) > STATEMENTS_MAX:
        raise ValueError(f"a query holds {STATEMENTS_MAX} statements at most")
    mapped = _Mapped()
    for part in parts:
        if part.error is not None:
            mapped.skip(part.text, f"does not read: {part.error}")
        elif isinstance(part.statement, ql.Settings):
            mapped.skip(part.text, "a setting of the query: Landmarks reads its own way")
        else:
            _statement(part.statement, part.text, mapped)
    return {"things": mapped.things, "pairs": mapped.pairs, "notes": mapped.notes, "skipped": mapped.skipped}
