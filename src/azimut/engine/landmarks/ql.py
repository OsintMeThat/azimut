"""Overpass QL read into statements, for a query run on the analyst's machine (`qlrun.py`).

Everything the Overpass API's language guide writes is read here, so a query pasted from Overpass Turbo
parses as it is: settings, every statement, every filter and every evaluator. What `qlrun` cannot answer
locally is refused there, by name and why, never dropped. A text that does not read is a `QLError` with its
line and column.

**Turbo's shortcuts** are expanded first (`expand`): `{{bbox}}` is the box given (a run gives the box the
area's map was read in, `qlrun._drawn`), `{{center}}` the area's middle,
`{{date}}` and `{{date:3 days}}` now and a while ago, `{{name=value}}` defines a shortcut `{{name}}` used
after it, and `{{style: ... }}` is MapCSS for the map, lifted out and read for its colours and widths
(`style`). `{{geocodeArea:Name}}` and `{{geocodeId:Name}}` stand where a statement does: an area found by
its name (`Query.geocode`). A shortcut that changes the text's length shifts the columns of what follows on
its line; the text expanded stays under `TEXT_MAX`, read in one pass, `STATEMENTS_MAX` statements at most,
every number finite and every id whole.

**A pasted query read part by part** (`read_parts`, for `overpassql.py`): each top-level statement read on
its own, one that does not read kept with why while the rest is read, the last `;` optional, and
`{{bbox}}` and `{{center}}` kept as written (`DrawnFilter`, a point of NaNs) since no area is drawn yet.
"""

from __future__ import annotations

import bisect
import datetime as dt
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from . import filters

#: A query's text and statements, at most.
TEXT_MAX = 50_000
STATEMENTS_MAX = 500
DEPTH_MAX = 20
#: The numbers a query may hold: a whole one (an id), and any one (a radius, a coordinate).
INTEGER_MAX = 10**18
NUMBER_MAX = 1e15
#: How deep an evaluator nests, at most (parentheses, `!`, `?:`, and operators chained), so its run is too.
EXPR_DEPTH_MAX = 40

#: The element types a query names, and what each word means.
TYPE_WORDS: dict[str, frozenset[str]] = {
    "node": frozenset({"node"}), "way": frozenset({"way"}), "rel": frozenset({"relation"}),
    "relation": frozenset({"relation"}), "area": frozenset({"area"}), "derived": frozenset({"derived"}),
    "nwr": frozenset({"node", "way", "relation"}), "nw": frozenset({"node", "way"}),
    "wr": frozenset({"way", "relation"}), "nr": frozenset({"node", "relation"}),
}
OUT_VERBOSITY = ("ids", "skel", "body", "tags", "meta")
OUT_GEOMETRY = ("geom", "bb", "center")
OUT_SORT = ("qt", "asc")
#: What a query may never ask locally, and why (said as the refusal).
REFUSED = {
    "date": "a public extract holds the map as it is now, no history to look back at",
    "diff": "a public extract holds the map as it is now, no history to compare with",
    "adiff": "a public extract holds the map as it is now, no history to compare with",
    "newer": "a public extract carries no edit dates",
    "changed": "a public extract carries no history of changes",
    "user": "a public extract carries no user names",
    "uid": "a public extract carries no user ids",
    "user_touched": "a public extract carries no user names",
    "uid_touched": "a public extract carries no user ids",
    "complete": "a loop till nothing changes is not run locally",
    "retro": "a public extract holds the map as it is now, no history to look back at",
    "compare": "a public extract holds the map as it is now, no history to compare with",
    "timeline": "a public extract holds the map as it is now, no history to look back at",
    "local": "local geometry statements are not run locally",
}


class QLError(ValueError):
    """A query that does not read: where (line, column, from 1) and why."""

    def __init__(self, message: str, line: int = 0, col: int = 0) -> None:
        super().__init__(message)
        self.line, self.col = line, col

    def json(self) -> dict[str, Any]:
        return {"line": self.line, "col": self.col, "message": str(self)}


# -- the evaluators --------------------------------------------------------------------------


@dataclass(frozen=True)
class Num:
    value: float


@dataclass(frozen=True)
class Str:
    value: str


@dataclass(frozen=True)
class TagRef:
    """`t["key"]`."""

    key: str


@dataclass(frozen=True)
class Call:
    """`name(args)`, or `set.name(args)` for an aggregator over a named set."""

    name: str
    args: tuple[Any, ...] = ()
    set: str | None = None


@dataclass(frozen=True)
class Unary:
    op: str
    arg: Any


@dataclass(frozen=True)
class Binary:
    op: str
    left: Any
    right: Any


@dataclass(frozen=True)
class Cond:
    test: Any
    yes: Any
    no: Any


# -- the filters -------------------------------------------------------------------------------


@dataclass(frozen=True)
class TagFilter:
    clause: filters.Clause


@dataclass(frozen=True)
class BBoxFilter:
    south: float
    west: float
    north: float
    east: float


@dataclass(frozen=True)
class AroundFilter:
    """Within `radius` metres of a set's elements, or of points (a line through them, when several)."""

    radius: float
    set: str | None = None
    points: tuple[tuple[float, float], ...] = ()


@dataclass(frozen=True)
class PolyFilter:
    points: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class IdFilter:
    ids: tuple[int, ...]


@dataclass(frozen=True)
class AreaFilter:
    set: str


@dataclass(frozen=True)
class PivotFilter:
    set: str


@dataclass(frozen=True)
class IfFilter:
    expr: Any


@dataclass(frozen=True)
class RecurseFilter:
    """`(r)`, `(w)`, `(bn)`, `(bw)`, `(br)`, with an input set and a role."""

    kind: str
    set: str
    role: str | None = None


@dataclass(frozen=True)
class DrawnFilter:
    """`({{bbox}})` kept as written (`read_parts`): the area drawn on the map, not drawn yet."""


#: `{{center}}` kept as written in an `around`'s points (`read_parts`).
DRAWN_CENTER = (math.nan, math.nan)


# -- the statements ----------------------------------------------------------------------------


@dataclass(frozen=True)
class At:
    line: int
    col: int


@dataclass(frozen=True)
class Query:
    types: frozenset[str]
    inputs: tuple[str, ...]
    filters: tuple[Any, ...]
    into: str
    at: At
    geocode: tuple[str, str] | None = None  # (shortcut, name)


@dataclass(frozen=True)
class Union:
    body: tuple[Any, ...]
    into: str
    at: At


@dataclass(frozen=True)
class Difference:
    left: Any
    right: Any
    into: str
    at: At


@dataclass(frozen=True)
class Item:
    name: str
    into: str
    at: At


@dataclass(frozen=True)
class Recurse:
    op: str
    input: str
    into: str
    at: At


@dataclass(frozen=True)
class IsIn:
    input: str
    point: tuple[float, float] | None
    into: str
    at: At


@dataclass(frozen=True)
class MapToArea:
    input: str
    into: str
    at: At


@dataclass(frozen=True)
class Foreach:
    input: str
    var: str
    body: tuple[Any, ...]
    at: At


@dataclass(frozen=True)
class ForLoop:
    input: str
    var: str
    expr: Any
    body: tuple[Any, ...]
    at: At


@dataclass(frozen=True)
class IfBlock:
    test: Any
    body: tuple[Any, ...]
    otherwise: tuple[Any, ...]
    at: At


@dataclass(frozen=True)
class Assign:
    """A derived element's tag: `key=expr`, `::id=expr`, `::geom=expr`, `::=::` (all of them, `copy`), or
    `!key` (removed)."""

    key: str
    expr: Any = None
    remove: bool = False
    copy: bool = False


@dataclass(frozen=True)
class Make:
    name: str
    assigns: tuple[Assign, ...]
    into: str
    at: At


@dataclass(frozen=True)
class Convert:
    name: str
    input: str
    assigns: tuple[Assign, ...]
    into: str
    at: At


@dataclass(frozen=True)
class Out:
    input: str
    verbosity: str
    geometry: str | None
    count: bool
    sort: str
    limit: int | None
    bbox: tuple[float, float, float, float] | None
    at: At


@dataclass(frozen=True)
class Csv:
    fields: tuple[str, ...]
    header: bool = True
    sep: str = "\t"


@dataclass(frozen=True)
class Settings:
    out: str = "json"
    csv: Csv | None = None
    timeout: float | None = None
    maxsize: int | None = None
    bbox: tuple[float, float, float, float] | None = None


@dataclass
class Script:
    settings: Settings
    body: tuple[Any, ...]
    style: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# -- Turbo's shortcuts ---------------------------------------------------------------------------


_SHORTCUT = re.compile(r"\{\{\s*([A-Za-z_][\w]*)\s*(?::\s*([^}]*?))?\s*\}\}")
_DEFINE = re.compile(r"\{\{\s*([A-Za-z_][\w]*)\s*=\s*([^}]*?)\s*\}\}")
_UNITS = {"second": 1, "seconds": 1, "minute": 60, "minutes": 60, "hour": 3600, "hours": 3600, "day": 86400,
          "days": 86400, "week": 604800, "weeks": 604800, "month": 2592000, "months": 2592000,
          "year": 31536000, "years": 31536000}


def _style_block(text: str) -> tuple[str, str | None]:
    """The text without its `{{style: ... }}` (kept as blank lines, so lines still count), and the MapCSS."""
    start = text.find("{{style:")
    if start < 0:
        return text, None
    depth = 0
    i = start + len("{{style:")
    while i < len(text):
        if text.startswith("}}", i) and depth == 0:
            body = text[start + len("{{style:"):i]
            blank = "".join("\n" if c == "\n" else " " for c in text[start:i + 2])
            return text[:start] + blank + text[i + 2:], body
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth = max(0, depth - 1)
        i += 1
    raise QLError("{{style: never closes", *_where(text, start))


def style(css: str | None) -> list[dict[str, Any]]:
    """MapCSS's common properties, rule by rule, for the map to draw the result with: `{selector, color,
    width, fill_color, opacity, fill_opacity}`; anything else (icons, labels, zoom ranges) is not kept."""
    if not css:
        return []
    rules = []
    for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        said: dict[str, Any] = {"selector": " ".join(selector.split())}
        for name, value in re.findall(r"([\w-]+)\s*:\s*([^;]+);?", body):
            key = name.strip().lower().replace("-", "_")
            value = value.strip()
            if key in ("color", "fill_color", "casing_color"):
                said[key] = value
            elif key in ("width", "opacity", "fill_opacity", "casing_width"):
                try:
                    said[key] = float(value)
                except ValueError:
                    continue
        rules.append(said)
    return rules


def expand(text: str, *, bbox: tuple[float, float, float, float] | None,
           center: tuple[float, float] | None, now: dt.datetime | None = None,
           keep_drawn: bool = False) -> tuple[str, list[dict[str, Any]], list[str]]:
    """Turbo's shortcuts replaced: (the text, its MapCSS rules, notes). `{{geocodeArea:...}}` and
    `{{geocodeId:...}}` are left for the statements to read, and `{{bbox}}` and `{{center}}` too with
    `keep_drawn`."""
    now = now or dt.datetime.now(dt.timezone.utc)
    text, css = _style_block(text)
    notes: list[str] = []
    defined: dict[str, str] = {}

    def define(found: re.Match[str]) -> str:
        defined[found.group(1)] = found.group(2)
        return ""

    text = _DEFINE.sub(define, text)
    grown = [len(text)]  # the expanded text's length so far, held under `TEXT_MAX` as it grows

    def replace(found: re.Match[str]) -> str:
        said = _replace(found)
        grown[0] += len(said) - len(found.group(0))
        if grown[0] > TEXT_MAX:
            raise QLError(f"a query is {TEXT_MAX:,} characters at most, its Turbo shortcuts expanded",
                          *_where(text, found.start()))
        return said

    def _replace(found: re.Match[str]) -> str:
        name, arg = found.group(1), found.group(2)
        if name in ("geocodeArea", "geocodeId", "geocodeBbox", "geocodeCoords") or (
                keep_drawn and name in ("bbox", "center")):
            return found.group(0)
        if name == "bbox":
            if bbox is None:
                raise QLError("{{bbox}} needs an area drawn on the map", *_where(text, found.start()))
            return ",".join(f"{v:.7f}" for v in bbox)
        if name == "center":
            if center is None:
                raise QLError("{{center}} needs an area drawn on the map", *_where(text, found.start()))
            return f"{center[0]:.7f},{center[1]:.7f}"
        if name == "date":
            when = now
            if arg:
                amount = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([a-z]+)\s*", arg)
                if amount is None or amount.group(2) not in _UNITS:
                    raise QLError(f"{{{{date:{arg}}}}} is not a span (3 days, 1 week)", *_where(text, found.start()))
                try:
                    when = now - dt.timedelta(seconds=float(amount.group(1)) * _UNITS[amount.group(2)])
                except (OverflowError, ValueError) as exc:
                    raise QLError(f"{{{{date:{arg}}}}} reaches past the calendar", *_where(text, found.start())) from exc
            said = "{{date}} is the analyst's clock; the pack's data is as old as the pack."
            if said not in notes:
                notes.append(said)
            return when.strftime("%Y-%m-%dT%H:%M:%SZ")
        if name in defined:
            return defined[name]
        if name == "data":
            raise QLError("{{data:...}} reads from elsewhere: Landmarks reads the area's own data",
                          *_where(text, found.start()))
        raise QLError(f"{{{{{name}}}}} is not a Turbo shortcut Landmarks knows", *_where(text, found.start()))

    text = _SHORTCUT.sub(replace, text)
    return text, style(css), notes


def _where(text: str, i: int) -> tuple[int, int]:
    line = text.count("\n", 0, i) + 1
    return line, i - (text.rfind("\n", 0, i) + 1) + 1


# -- the reader ---------------------------------------------------------------------------------


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


class _Reader:
    def __init__(self, text: str, paste: bool = False) -> None:
        self.s = text
        self.i = 0
        self.depth = 0
        self.nesting = 0
        self.statements = 0
        #: Where each line starts, so a position is said in a step, not by counting the text again.
        self._lines = [0] + [found.end() for found in re.finditer("\n", text)]
        #: Read part by part (`read_parts`): the last `;` optional, `{{bbox}}` and `{{center}}` kept.
        self.paste = paste

    # -- position and errors

    def where(self, i: int) -> tuple[int, int]:
        line = bisect.bisect_right(self._lines, i)
        return line, i - self._lines[line - 1] + 1

    def at(self) -> At:
        return At(*self.where(self.i))

    def fail(self, message: str, i: int | None = None) -> QLError:
        return QLError(message, *self.where(self.i if i is None else i))

    # -- tokens

    def ws(self) -> None:
        while self.i < len(self.s):
            if self.s[self.i].isspace():
                self.i += 1
            elif self.s.startswith("//", self.i):
                end = self.s.find("\n", self.i)
                self.i = len(self.s) if end < 0 else end
            elif self.s.startswith("/*", self.i):
                end = self.s.find("*/", self.i + 2)
                if end < 0:
                    raise self.fail("a comment never closes")
                self.i = end + 2
            else:
                return

    def peek(self, token: str) -> bool:
        self.ws()
        return self.s.startswith(token, self.i)

    def eat(self, token: str) -> bool:
        if self.peek(token):
            self.i += len(token)
            return True
        return False

    def expect(self, token: str, what: str | None = None) -> None:
        if not self.eat(token):
            raise self.fail(f"{what or repr(token)} expected here")

    def word(self) -> str | None:
        """An identifier, when one stands here (not eaten otherwise)."""
        self.ws()
        found = _IDENT.match(self.s, self.i)
        if found is None:
            return None
        self.i = found.end()
        return found.group()

    def peek_word(self) -> str | None:
        self.ws()
        found = _IDENT.match(self.s, self.i)
        return None if found is None else found.group()

    def number(self, what: str = "a number") -> float:
        self.ws()
        found = _NUMBER.match(self.s, self.i)
        if found is None:
            raise self.fail(f"{what} expected here")
        value = float(found.group())
        if not math.isfinite(value) or abs(value) > NUMBER_MAX:
            raise self.fail(f"{found.group()[:20]} is past the numbers a query may hold")
        self.i = found.end()
        return value

    def integer(self, what: str) -> int:
        """A whole number (an id, a limit, a size): `number`, with no fraction."""
        start = self.i
        value = self.number(what)
        if value != int(value) or abs(value) > INTEGER_MAX:
            raise self.fail(f"{what} is a whole number of 18 digits at most", start)
        return int(value)

    def string(self, what: str = "a quoted text") -> str:
        self.ws()
        if self.i >= len(self.s) or self.s[self.i] not in "\"'":
            raise self.fail(f"{what} expected here")
        quote = self.s[self.i]
        start = self.i
        self.i += 1
        out = []
        while self.i < len(self.s) and self.s[self.i] != quote:
            char = self.s[self.i]
            if char == "\\" and self.i + 1 < len(self.s):
                self.i += 1
                char = {"n": "\n", "t": "\t"}.get(self.s[self.i], self.s[self.i])
            out.append(char)
            self.i += 1
        if self.i >= len(self.s):
            raise self.fail("a quoted text never closes", start)
        self.i += 1
        return "".join(out)

    def word_or_string(self, what: str) -> str:
        self.ws()
        if self.i < len(self.s) and self.s[self.i] in "\"'":
            return self.string(what)
        found = re.compile(r"[A-Za-z0-9_:.\-]+").match(self.s, self.i)
        if found is None:
            raise self.fail(f"{what} expected here")
        self.i = found.end()
        return found.group()

    def set_name(self) -> str | None:
        """`.name` when one stands here (`._` for the default set)."""
        self.ws()
        if self.s.startswith(".", self.i) and _IDENT.match(self.s, self.i + 1):
            self.i += 1
            found = _IDENT.match(self.s, self.i)
            assert found is not None
            self.i = found.end()
            return found.group()
        return None

    def into(self) -> str:
        """`->.name`, else the default set `_`."""
        if self.eat("->"):
            name = self.set_name()
            if name is None:
                raise self.fail("a set name (.name) expected after ->")
            return name
        return "_"


# -- settings -----------------------------------------------------------------------------------


def _settings(reader: _Reader) -> Settings:
    found: dict[str, Any] = {}
    seen = False
    while reader.peek("[") and re.match(r"\[\s*[A-Za-z_]+\s*:", reader.s[reader.i:]):
        seen = True
        reader.expect("[")
        name = reader.word()
        assert name is not None
        reader.expect(":")
        if name in ("date", "diff", "adiff"):
            raise reader.fail(f"[{name}:] cannot be answered locally: {REFUSED[name]}")
        if name == "out":
            kind = reader.word()
            if kind not in ("json", "xml", "csv", "custom", "popup"):
                raise reader.fail("[out:] is json, xml or csv")
            found["out"] = kind
            if kind == "csv":
                found["csv"] = _csv(reader)
        elif name == "timeout":
            found["timeout"] = reader.number("seconds")
        elif name == "maxsize":
            found["maxsize"] = reader.integer("bytes")
        elif name == "bbox":
            values = [reader.number()]
            for _ in range(3):
                reader.expect(",")
                values.append(reader.number())
            found["bbox"] = tuple(values)
        else:
            raise reader.fail(f"[{name}:] is not a setting Overpass knows")
        reader.expect("]")
    if seen:
        reader.expect(";", "the ; ending the settings")
    return Settings(**found)


def _csv_field(reader: _Reader) -> str:
    """A csv column: a key, or `::` and a property, bare or quoted (`::"count:nodes"`)."""
    reader.ws()
    if reader.eat("::"):
        return "::" + reader.word_or_string("a property")
    return reader.word_or_string("a field")


def _csv(reader: _Reader) -> Csv:
    reader.expect("(")
    names = [_csv_field(reader)]
    header, sep = True, "\t"
    while reader.eat(","):
        names.append(_csv_field(reader))
    if reader.eat(";"):
        flag = reader.word()
        if flag not in ("true", "false"):
            raise reader.fail("the csv header is true or false")
        header = flag == "true"
        if reader.eat(";"):
            sep = reader.string("the separator")
    reader.expect(")")
    return Csv(tuple(names), header, sep)


# -- statements ----------------------------------------------------------------------------------


def parse(text: str, *, bbox: tuple[float, float, float, float] | None = None,
          center: tuple[float, float] | None = None, now: dt.datetime | None = None) -> Script:
    """A query read whole: settings, statements, MapCSS and notes. `QLError` with line and column."""
    if len(text) > TEXT_MAX:
        raise QLError(f"a query is {TEXT_MAX:,} characters at most", 1, 1)
    _not_xml(text)
    expanded, rules, notes = expand(text, bbox=bbox, center=center, now=now)
    reader = _Reader(expanded)
    settings = _settings(reader)
    body = _block(reader, closing=None)
    return Script(settings, tuple(body), rules, notes)


@dataclass(frozen=True)
class Part:
    """One top-level part of a pasted query (`read_parts`): its text, and what it reads as (`Settings` or a
    statement), or why it does not read."""

    text: str
    statement: Any = None
    error: QLError | None = None


def read_parts(text: str, *, now: dt.datetime | None = None) -> tuple[list[Part], list[str]]:
    """A pasted query read part by part: (its parts, the notes its shortcuts gave). A part that does not
    read is kept with its error and the reading goes on after its `;`. `QLError` past `TEXT_MAX`, or for a
    shortcut Turbo does not know."""
    if len(text) > TEXT_MAX:
        raise QLError(f"a query is {TEXT_MAX:,} characters at most", 1, 1)
    _not_xml(text)
    expanded, _rules, notes = expand(text, bbox=None, center=None, now=now, keep_drawn=True)
    reader = _Reader(expanded, paste=True)
    parts: list[Part] = []
    first = True
    while True:
        try:
            reader.ws()
        except QLError as exc:  # a comment that never closes ends the text
            parts.append(Part(expanded[reader.i:].strip()[:300], error=exc))
            break
        if reader.i >= len(expanded):
            break
        start = reader.i
        try:
            if first and reader.peek("["):
                said: Any = _settings(reader)
            else:
                said = _statement(reader)
        except QLError as exc:
            reader.i, reader.depth, reader.nesting = _past_statement(expanded, start), 0, 0
            parts.append(Part(_part_text(expanded, start, reader.i), error=exc))
        else:
            if said is not None:
                parts.append(Part(_part_text(expanded, start, reader.i), said))
        first = False
    return parts, notes


def _part_text(text: str, start: int, end: int) -> str:
    return text[start:end].strip().removesuffix(";").strip()[:300]


def _past_statement(text: str, start: int) -> int:
    """Where the statement starting at `start` ends: past its `;` outside quotes and brackets, else the
    text's end."""
    depth, quote, i = 0, "", start
    while i < len(text):
        char = text[i]
        if quote:
            if char == "\\":
                i += 2
                continue
            if char == quote:
                quote = ""
        elif char in "\"'":
            quote = char
        elif char in "([{":
            depth += 1
        elif char in ")]}":
            depth = max(0, depth - 1)
        elif char == ";" and depth == 0:
            return i + 1
        i += 1
    return len(text)


_XML = re.compile(r"\s*(?:<\?xml|<osm-script|<query|<union|<print|<id-query|<bbox-query|<recurse|<area-query|"
                  r"<around|<has-kv|<item|<foreach|<difference|<make|<convert|<!--)", re.IGNORECASE)


def _not_xml(text: str) -> None:
    """Overpass XML (`<osm-script>`, `<query type="node">`) refused in words: only the QL form is read."""
    found = _XML.match(text)
    if found is not None:
        at = found.end() - len(found.group().lstrip())
        raise QLError("Overpass XML isn't read: paste the QL form", *_where(text, at))


_COMPARED: dict[str, filters.Op] = {">": "gt", ">=": "ge", "<": "lt", "<=": "le", "==": "eq"}


def number_clause(expr: Any) -> filters.Clause | None:
    """An `if:` that compares one tag with a number, as the bracket it amounts to: `t["k"] > 20`,
    `number(t["k"]) >= 3`, or the number first (`3 <= number(t["k"])`); None for any other evaluator (two
    comparisons, arithmetic, another function)."""
    if not isinstance(expr, Binary) or expr.op not in _COMPARED:
        return None
    left, right, op = expr.left, expr.right, expr.op
    if isinstance(left, Num):  # 20 < t["k"]
        left, right = right, left
        op = {">": "<", ">=": "<=", "<": ">", "<=": ">=", "==": "=="}[op]
    if isinstance(left, Call) and left.name == "number" and left.set is None and len(left.args) == 1:
        left = left.args[0]
    if not (isinstance(left, TagRef) and isinstance(right, Num) and math.isfinite(right.value)):
        return None
    value = f"{right.value:.10f}".rstrip("0").rstrip(".") if right.value != int(right.value) else str(int(right.value))
    return filters.Clause(_COMPARED[op], left.key, value)


def _count(body: Sequence[Any]) -> int:
    total = 0
    for statement in body:
        total += 1
        for part in ("body", "otherwise"):
            total += _count(getattr(statement, part, ()))
    return total


def _block(reader: _Reader, closing: str | None) -> list[Any]:
    reader.depth += 1
    if reader.depth > DEPTH_MAX:
        raise reader.fail(f"blocks nest {DEPTH_MAX} deep at most")
    out = []
    while True:
        reader.ws()
        if reader.i >= len(reader.s):
            if closing is not None:
                raise reader.fail(f"the block's {closing!r} is missing")
            break
        if closing is not None and reader.peek(closing):
            break
        statement = _statement(reader)
        if statement is not None:
            out.append(statement)
    reader.depth -= 1
    return out


def _end(reader: _Reader) -> None:
    if reader.paste and not reader.peek(";") and reader.i >= len(reader.s):
        return  # a pasted query's last statement
    reader.expect(";", "the ; ending the statement")


def _statement(reader: _Reader) -> Any:
    at = reader.at()
    if reader.eat(";"):
        return None
    reader.statements += 1
    if reader.statements > STATEMENTS_MAX:
        raise reader.fail(f"a query holds {STATEMENTS_MAX} statements at most")
    if reader.peek("{{"):
        return _geocode(reader, at)
    if reader.peek("("):
        return _union(reader, at)
    for op in (">>", "<<", ">", "<"):
        if reader.peek(op):
            reader.i += len(op)
            into = reader.into()
            _end(reader)
            return Recurse(op, "_", into, at)
    if reader.peek("."):
        name = reader.set_name()
        if name is None:
            raise reader.fail("a set name expected after .")
        return _after_set(reader, name, at)
    word = reader.peek_word()
    if word is None:
        raise reader.fail("a statement expected here")
    if word in REFUSED:
        raise reader.fail(f"{word} cannot be run locally: {REFUSED[word]}")
    if word in TYPE_WORDS:
        return _query(reader, at)
    start = reader.i
    reader.word()
    if word == "out":
        return _out(reader, "_", at)
    if word in ("foreach", "for"):
        return _loop(reader, word, at)
    if word == "if":
        return _if(reader, at)
    if word == "make":
        return _make(reader, at)
    if word == "convert":
        return _convert(reader, "_", at)
    if word == "is_in":
        return _is_in(reader, "_", at)
    if word == "map_to_area":
        into = reader.into()
        _end(reader)
        return MapToArea("_", into, at)
    raise reader.fail(f"{word} is not a statement Overpass knows", start)


def _after_set(reader: _Reader, name: str, at: At) -> Any:
    """What follows `.name`: an item, an output, a recursion, is_in, map_to_area, a conversion."""
    for op in (">>", "<<", ">", "<"):
        if reader.peek(op):
            reader.i += len(op)
            into = reader.into()
            _end(reader)
            return Recurse(op, name, into, at)
    word = reader.peek_word()
    if word == "out":
        reader.word()
        return _out(reader, name, at)
    if word == "is_in":
        reader.word()
        return _is_in(reader, name, at)
    if word == "map_to_area":
        reader.word()
        into = reader.into()
        _end(reader)
        return MapToArea(name, into, at)
    if word == "convert":
        reader.word()
        return _convert(reader, name, at)
    into = reader.into()
    _end(reader)
    return Item(name, into, at)


def _geocode(reader: _Reader, at: At) -> Query:
    found = re.compile(r"\{\{\s*(geocodeArea|geocodeId|geocodeBbox|geocodeCoords)\s*:\s*([^}]*?)\s*\}\}").match(
        reader.s, reader.i)
    if found is None:
        raise reader.fail("a Turbo shortcut stands here that Landmarks does not know")
    reader.i = found.end()
    if found.group(1) in ("geocodeBbox", "geocodeCoords"):
        raise reader.fail(f"{{{{{found.group(1)}}}}} stands in a filter, not a statement")
    into = reader.into()
    _end(reader)
    return Query(frozenset({"area"}), (), (), into, at, geocode=(found.group(1), found.group(2)))


def _union(reader: _Reader, at: At) -> Any:
    reader.expect("(")
    reader.depth += 1
    if reader.depth > DEPTH_MAX:
        raise reader.fail(f"blocks nest {DEPTH_MAX} deep at most")
    parts: list[Any] = []
    minus: Any = None
    while True:
        reader.ws()
        if reader.peek(")"):
            break
        if reader.i >= len(reader.s):
            raise reader.fail("the union's ) is missing")
        if reader.eat("-"):
            if minus is not None or len(parts) != 1:
                raise reader.fail("a difference is ( one statement; - another; ): two parts, no more")
            minus = _statement(reader)
            continue
        if minus is not None:
            raise reader.fail("a difference is ( one statement; - another; ): nothing may follow the part taken "
                              "away")
        statement = _statement(reader)
        if statement is not None:
            parts.append(statement)
    reader.depth -= 1
    reader.expect(")")
    into = reader.into()
    _end(reader)
    if minus is not None:
        return Difference(parts[0], minus, into, at)
    return Union(tuple(parts), into, at)


def _query(reader: _Reader, at: At) -> Query:
    word = reader.word()
    assert word is not None
    types = TYPE_WORDS[word]
    inputs: list[str] = []
    while True:
        name = reader.set_name()
        if name is None:
            break
        inputs.append(name)
    found: list[Any] = []
    while True:
        reader.ws()
        if reader.peek("["):
            try:
                clause, end = filters.read_clause(reader.s, reader.i)
            except filters.FilterError as exc:
                raise reader.fail(str(exc), exc.at) from exc
            reader.i = end
            found.append(TagFilter(clause))
        elif reader.peek("("):
            found.append(_paren(reader))
        else:
            break
    into = reader.into()
    _end(reader)
    return Query(types, tuple(inputs), tuple(found), into, at)


_DRAWN = re.compile(r"\{\{\s*bbox\s*\}\}")
_CENTER = re.compile(r"\{\{\s*center\s*\}\}")


def _paren(reader: _Reader) -> Any:
    reader.expect("(")
    reader.ws()
    start = reader.i
    drawn = _DRAWN.match(reader.s, reader.i) if reader.paste else None
    if drawn is not None:
        reader.i = drawn.end()
        reader.expect(")")
        return DrawnFilter()
    word = reader.peek_word()
    if word is None:
        numbers = [reader.number()]
        while reader.eat(","):
            numbers.append(reader.number())
        reader.expect(")")
        if len(numbers) == 4:
            return BBoxFilter(*numbers)
        if any(n != int(n) or abs(n) > INTEGER_MAX for n in numbers):
            raise reader.fail("an id is a whole number of 18 digits at most", start)
        return IdFilter(tuple(int(n) for n in numbers))
    reader.word()
    if word in REFUSED:
        raise reader.fail(f"({word}:) cannot be answered locally: {REFUSED[word]}", start)
    if word == "around":
        set_name = reader.set_name()
        reader.expect(":")
        radius = reader.number("a radius in metres")
        points = []
        while reader.eat(","):
            reader.ws()
            center = _CENTER.match(reader.s, reader.i) if reader.paste else None
            if center is not None:
                reader.i = center.end()
                points.append(DRAWN_CENTER)
                continue
            lat = reader.number("a latitude")
            reader.expect(",")
            points.append((lat, reader.number("a longitude")))
        reader.expect(")")
        if radius < 0:
            raise reader.fail("a radius is metres, 0 or more", start)
        return AroundFilter(radius, set_name if set_name is not None else (None if points else "_"), tuple(points))
    if word == "poly":
        reader.expect(":")
        said = reader.string("the polygon's \"lat lon lat lon ...\"")
        reader.expect(")")
        values = said.split()
        if len(values) < 6 or len(values) % 2:
            raise reader.fail("a polygon is three points or more, each lat lon", start)
        try:
            numbers = [float(v) for v in values]
        except ValueError as exc:
            raise reader.fail("a polygon is numbers, lat lon lat lon ...", start) from exc
        return PolyFilter(tuple((numbers[i], numbers[i + 1]) for i in range(0, len(numbers), 2)))
    if word == "id":
        reader.expect(":")
        ids = [reader.integer("an id")]
        while reader.eat(","):
            ids.append(reader.integer("an id"))
        reader.expect(")")
        return IdFilter(tuple(ids))
    if word in ("area", "pivot"):
        set_name = reader.set_name() or "_"
        reader.expect(")")
        return AreaFilter(set_name) if word == "area" else PivotFilter(set_name)
    if word == "if":
        reader.expect(":")
        expr = _expr(reader)
        reader.expect(")")
        return IfFilter(expr)
    if word in ("r", "w", "bn", "bw", "br"):
        set_name = reader.set_name() or "_"
        role = None
        if reader.eat(":"):
            role = reader.word_or_string("a role")
        reader.expect(")")
        return RecurseFilter(word, set_name, role)
    raise reader.fail(f"({word}) is not a filter Overpass knows", start)


def _out(reader: _Reader, name: str, at: At) -> Out:
    verbosity, geometry, count, sort, limit, box = "body", None, False, "asc", None, None
    while True:
        reader.ws()
        if reader.peek(";") or reader.i >= len(reader.s):
            break
        word = reader.peek_word()
        if word is not None:
            start = reader.i
            reader.word()
            if word in OUT_VERBOSITY:
                verbosity = word
            elif word in OUT_GEOMETRY:
                geometry = word
            elif word in OUT_SORT:
                sort = word
            elif word == "count":
                count = True
            elif word == "noids":
                continue
            else:
                reader.i = start
                raise reader.fail(f"{word} is not an out mode (ids, skel, body, tags, meta, geom, center, bb, "
                                  "count, qt, asc)")
            if word == "geom" and reader.peek("("):
                reader.expect("(")
                values = [reader.number()]
                for _ in range(3):
                    reader.expect(",")
                    values.append(reader.number())
                reader.expect(")")
                box = (values[0], values[1], values[2], values[3])
            continue
        limit = reader.integer("an out mode or a limit")
    _end(reader)
    return Out(name, verbosity, geometry, count, sort, limit, box, at)


def _loop(reader: _Reader, word: str, at: At) -> Any:
    name = reader.set_name() or "_"
    var = reader.into()
    expr = None
    if word == "for":
        reader.expect("(")
        expr = _expr(reader)
        reader.expect(")")
    reader.expect("{")
    body = _block(reader, "}")
    reader.expect("}")
    reader.eat(";")
    if word == "for":
        return ForLoop(name, var, expr, tuple(body), at)
    return Foreach(name, var, tuple(body), at)


def _if(reader: _Reader, at: At) -> IfBlock:
    reader.expect("(")
    test = _expr(reader)
    reader.expect(")")
    reader.expect("{")
    body = _block(reader, "}")
    reader.expect("}")
    otherwise: list[Any] = []
    if reader.peek_word() == "else":
        reader.word()
        reader.expect("{")
        otherwise = _block(reader, "}")
        reader.expect("}")
    reader.eat(";")
    return IfBlock(test, tuple(body), tuple(otherwise), at)


def _assigns(reader: _Reader) -> tuple[Assign, ...]:
    out: list[Assign] = []
    while True:
        reader.ws()
        if reader.peek(";") or reader.peek("->"):
            break
        if out:
            reader.expect(",")
        if reader.eat("::="):
            reader.expect("::")
            out.append(Assign("", copy=True))
            continue
        if reader.eat("!"):
            out.append(Assign(reader.word_or_string("a key"), remove=True))
            continue
        if reader.eat("::"):
            special = reader.word()
            if special not in ("id", "geom"):
                raise reader.fail("::id or ::geom expected")
            key = f"::{special}"
        else:
            key = reader.word_or_string("a key")
        reader.expect("=")
        out.append(Assign(key, _expr(reader)))
    return tuple(out)


def _make(reader: _Reader, at: At) -> Make:
    name = reader.word()
    if name is None:
        raise reader.fail("the derived element's type (a word) expected after make")
    assigns = _assigns(reader)
    into = reader.into()
    _end(reader)
    return Make(name, assigns, into, at)


def _convert(reader: _Reader, input_set: str, at: At) -> Convert:
    name = reader.word()
    if name is None:
        raise reader.fail("the derived element's type (a word) expected after convert")
    assigns = _assigns(reader)
    into = reader.into()
    _end(reader)
    return Convert(name, input_set, assigns, into, at)


def _is_in(reader: _Reader, input_set: str, at: At) -> IsIn:
    point = None
    if reader.eat("("):
        lat = reader.number("a latitude")
        reader.expect(",")
        point = (lat, reader.number("a longitude"))
        reader.expect(")")
    into = reader.into()
    _end(reader)
    return IsIn(input_set, point, into, at)


# -- evaluators ------------------------------------------------------------------------------------


_BINARY = [("||",), ("&&",), ("==", "!="), ("<=", ">=", "<", ">"), ("+", "-"), ("*", "/")]


def _expr(reader: _Reader) -> Any:
    reader.nesting += 1
    if reader.nesting > EXPR_DEPTH_MAX:
        raise reader.fail(f"an evaluator nests {EXPR_DEPTH_MAX} deep at most")
    test = _binary(reader, 0)
    if reader.eat("?"):
        yes = _expr(reader)
        reader.expect(":")
        test = Cond(test, yes, _expr(reader))
    reader.nesting -= 1
    if reader.nesting == 0 and _tree_depth(test) > EXPR_DEPTH_MAX:
        raise reader.fail(f"an evaluator nests {EXPR_DEPTH_MAX} deep at most: split its chain of operators")
    return test


def _tree_depth(expr: Any) -> int:
    """How deep an evaluator's tree goes, counted without recursion."""
    deepest, stack = 0, [(expr, 1)]
    while stack:
        node, depth = stack.pop()
        deepest = max(deepest, depth)
        if isinstance(node, Binary):
            stack += [(node.left, depth + 1), (node.right, depth + 1)]
        elif isinstance(node, Unary):
            stack.append((node.arg, depth + 1))
        elif isinstance(node, Cond):
            stack += [(node.test, depth + 1), (node.yes, depth + 1), (node.no, depth + 1)]
        elif isinstance(node, Call):
            stack += [(arg, depth + 1) for arg in node.args]
    return deepest


def _binary(reader: _Reader, level: int) -> Any:
    if level == len(_BINARY):
        return _unary(reader)
    left = _binary(reader, level + 1)
    while True:
        reader.ws()
        op = next((op for op in _BINARY[level] if reader.s.startswith(op, reader.i)
                   and not (op in ("<", ">") and reader.s.startswith(op * 2, reader.i))), None)
        if op is None:
            return left
        reader.i += len(op)
        left = Binary(op, left, _binary(reader, level + 1))


def _unary(reader: _Reader) -> Any:
    reader.ws()
    op = "!" if reader.peek("!") and not reader.peek("!=") else "-" if (
        reader.s.startswith("-", reader.i) and not _NUMBER.match(reader.s, reader.i)) else None
    if op is None:
        return _primary(reader)
    reader.i += 1
    reader.nesting += 1
    if reader.nesting > EXPR_DEPTH_MAX:
        raise reader.fail(f"an evaluator nests {EXPR_DEPTH_MAX} deep at most")
    found = Unary(op, _unary(reader))
    reader.nesting -= 1
    return found


def _primary(reader: _Reader) -> Any:
    reader.ws()
    if reader.i >= len(reader.s):
        raise reader.fail("an evaluator expected here")
    char = reader.s[reader.i]
    if char in "\"'":
        return Str(reader.string())
    if char == "(":
        reader.expect("(")
        inner = _expr(reader)
        reader.expect(")")
        return inner
    if _NUMBER.match(reader.s, reader.i) and (char.isdigit() or char in "-+."):
        return Num(reader.number())
    set_name = None
    if char == ".":
        set_name = reader.set_name()
        reader.expect(".")
    word = reader.word()
    if word is None:
        raise reader.fail("an evaluator expected here")
    if word == "t" and reader.peek("[") and set_name is None:
        reader.expect("[")
        key = reader.word_or_string("a key")
        reader.expect("]")
        return TagRef(key)
    if reader.peek(".") and set_name is None and not reader.peek(".."):
        # `name.u(...)`: an aggregator over a named set; `_.val`: a loop's value
        save = reader.i
        reader.i += 1
        inner = reader.word()
        if inner is not None and (reader.peek("(") or inner == "val"):
            set_name, word = word, inner
        else:
            reader.i = save
    if not reader.eat("("):
        if set_name is not None:
            if word != "val":
                raise reader.fail(f".{set_name}.{word} is not a set's value: write .{set_name}.val or call "
                                  f"{word}()")
            return Call(word, (), set_name)  # `.it.val`: a set's own value
        return Str(word)  # a bare word: a type for count(nodes), a set name
    start = reader.i
    args: list[Any] = []
    if not reader.peek(")"):
        args.append(_expr(reader))
        while reader.eat(","):
            args.append(_expr(reader))
    reader.expect(")")
    _arity(reader, word, len(args), set_name is not None, start)
    return Call(word, tuple(args), set_name)


#: The evaluators a query may call, and how many values each takes (least, most).
FUNCTIONS: dict[str, tuple[int, int]] = {
    "is_tag": (1, 1), "keys": (0, 0), "id": (0, 0), "type": (0, 0), "count_tags": (0, 0),
    "count_members": (0, 0), "count_distinct_members": (0, 0), "count_by_role": (1, 1),
    "count_distinct_by_role": (1, 1), "geom": (0, 0), "lat": (0, 0), "lon": (0, 0), "length": (0, 0),
    "area": (0, 0), "is_closed": (0, 0), "number": (1, 1), "is_number": (1, 1), "suffix": (1, 1), "date": (1, 1),
    "is_date": (1, 1), "lrs_in": (2, 2), "lrs_isect": (2, 2), "lrs_union": (2, 2), "lrs_min": (1, 1),
    "lrs_max": (1, 1), "center": (1, 1), "hull": (1, 1),
}
#: Those that read a whole set (`count(nodes)`, `u(t["name"])`, `.a.max(...)`).
AGGREGATORS: dict[str, tuple[int, int]] = {
    "count": (0, 1), "u": (1, 1), "set": (1, 1), "sum": (1, 1), "min": (1, 1), "max": (1, 1), "gcat": (1, 1),
}


def _arity(reader: _Reader, name: str, given: int, on_set: bool, at: int) -> None:
    """A call checked as it is read: an evaluator this reads, with as many values as it takes."""
    known = AGGREGATORS if on_set else {**FUNCTIONS, **AGGREGATORS}
    if name not in known:
        raise reader.fail(f"{name}() is not an evaluator this reads" + (" on a set" if on_set else ""), at)
    least, most = known[name]
    if not least <= given <= most:
        takes = f"{least}" if least == most else f"{least} or {most}"
        raise reader.fail(f"{name}() takes {takes} value{'' if most == 1 else 's'}, not {given}", at)
