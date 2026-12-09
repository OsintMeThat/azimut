"""Overpass's tag filters, for a clue or a Pattern thing: "a shop whose name starts with BLA or ends with BLI"
is `[shop][name~"^BLA|BLI$",i]`.

**The language.** What Overpass QL's tag filters say, all of it, several ANDed:

- `[key]` the key is there, `[!key]` it is not;
- `[key=value]`, `[key!=value]` (`!=` also holds where the key is absent, as in Overpass);
- `[key~regex]`, `[key!~regex]`, and `[~keyregex~valueregex]` for a key matched by a pattern, each with `,i`
  for any case;
- keys and values bare (`name:en`, `place_of_worship`) or quoted, `"..."` or `'...'`, with `\\"`, `\\'`, `\\\\`,
  `\\n` and `\\t` escapes;
- before them, the element type: `node` (a point), `way` (a line or an area), `relation` (or `rel`: an area,
  a multipolygon read from a country pack), `nw`, `wr`, `nr`, or `nwr` and nothing for any.

One extension, for what Overpass users write as `(if: t["height"] > 20)`: `[height>20]`, `[building:levels>=3]`
(`>`, `>=`, `<`, `<=`), holding where the value starts with that number (`20`, `20.5`, `20 m`).

A regex is Python's on the value (Overpass's are POSIX: the common forms read alike), searched anywhere in
it. `re` cannot be stopped mid-match and holds the server while it runs, so a pattern that could take long
is refused before it is ever run: no repetition of anything that itself repeats, even optionally
(`(a+)+`, `(?:a?){30}`), nor of a group with alternatives (`(a|ab)*`), no backreference or lookaround
(Overpass has neither), at most `VARYING_MAX` repetitions of varying length and none past `REPEAT_MAX`, in
`REGEX_MAX` characters; a value is at most `VALUE_MAX` characters; and a whole reading stops past
`BUDGET_S`.

**Where a filter is read.** From the map tiles when every clause is one they answer (`tile_plan`): a key
and value the tiles hold (`tags.entries`, each tag the tiles' own rendering of an OpenStreetMap `key=value`:
the tiles merge some values, a residential and an unclassified road are one minor road; a point of
interest's tag is exact, `[shop]` every shop whatever class OpenMapTiles files it under, `omt_poi.py`), and
`name` on points of interest and peaks (the tiles carry no other names). Everything else is read from an
OpenStreetMap country pack, which holds every tag (`pack.py`): a key the tiles don't carry, a negated key, a
number, a name on a road, a relation. A filter the tiles cannot answer and no read pack holds says so, and
which pack would (`pack.wanting`).

**Building heights without a pack.** `[building]` with `height`, `min_height` or `building:levels` asked
for or compared (`way[building][height>20]`) reads the footprints the area loaded (`footprints`), under
those OpenStreetMap keys: Overture's `height`, `min_height` and `num_floors`, else the tiles' `render_height`
and `render_min_height` (no floors there). A footprint whose source says no height holds no `height`, as a
building untagged would not in OpenStreetMap (the tiles' 5 m fill is read as nothing said). A pack read for
the area answers it from the tags themselves.

**Read as a kind.** A filtered thing is read as a tag is (`tags.View`): as the kind the clue gives, its first
equality tag's (`suggest`) when it has none. It is never trusted to be complete: a miss counts against a
place only when the analyst says it is surely mapped.
"""

from __future__ import annotations

import functools
import importlib
import math
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

import numpy as np

from .. import mvt
from . import data
from . import grid as g
from . import tags as t

Op = Literal["has", "not", "eq", "ne", "re", "nre", "kre", "lt", "le", "gt", "ge"]
Element = Literal["node", "way", "relation"]
ELEMENTS: frozenset[str] = frozenset({"node", "way", "relation"})
#: The words a filter may start with, and the elements each means.
ELEMENT_WORDS: dict[str, frozenset[str]] = {
    "node": frozenset({"node"}), "way": frozenset({"way"}), "relation": frozenset({"relation"}),
    "rel": frozenset({"relation"}), "nwr": ELEMENTS, "nw": frozenset({"node", "way"}),
    "wr": frozenset({"way", "relation"}), "nr": frozenset({"node", "relation"}),
}
#: A filter's text and clauses, at most.
TEXT_MAX = 500
CLAUSES_MAX = 12
#: A regex's length, its repetitions of varying length (`?`, `*`, `+`, `{n,m}`) and its largest repeat
#: count, at most: two varying repetitions over a 255-character value stay within milliseconds; a third
#: reaches a second, a fourth twenty.
REGEX_MAX = 200
VARYING_MAX = 2
REPEAT_MAX = 100
#: A value compared whole, at most (OpenStreetMap's own limit).
VALUE_MAX = 255
#: Seconds one reading of a pack by a filter may take, its regexes included.
BUDGET_S = 5.0
_BARE = re.compile(r"[A-Za-z0-9_:.\-]+")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_LEADING_NUMBER = re.compile(r"\s*(-?\d+(?:[.,]\d+)?)")
_NUMBER_OPS = {">": "gt", ">=": "ge", "<": "lt", "<=": "le"}
_NUMBER_SAID = {"gt": ">", "ge": ">=", "lt": "<", "le": "<="}
#: Synthetic entries for a filter that names only a name: every point of interest and every peak.
_ANY_POI = t.define("poi=*", "Point of interest", "Other", None, "point", t.Read("poi"))
_ANY_PEAK = t.define("natural=peak", "Peak", "Other", None, "point", t.Read("mountain_peak", far=True))
#: The tiles' layers that carry a name.
NAMED_LAYERS = frozenset({"poi", "mountain_peak"})


class FilterError(ValueError):
    """A filter that is not one, or one refused; `at` is where in the text, when known."""

    def __init__(self, message: str, at: int | None = None) -> None:
        super().__init__(message)
        self.at = at


@dataclass(frozen=True)
class Clause:
    """One bracket: an operation on a key (for `kre`, a key's pattern) and a value, a pattern or a number."""

    op: Op
    key: str
    value: str = ""
    icase: bool = False

    @property
    def positive(self) -> bool:
        """Whether it says what is there, rather than what is not."""
        return self.op not in ("not", "ne", "nre")

    def text(self) -> str:
        key = quoted(self.key)
        flag = ",i" if self.icase else ""
        if self.op == "has":
            return f"[{key}]"
        if self.op == "not":
            return f"[!{key}]"
        if self.op == "eq":
            return f"[{key}={quoted(self.value)}]"
        if self.op == "ne":
            return f"[{key}!={quoted(self.value)}]"
        if self.op == "re":
            return f"[{key}~{_always_quoted(self.value)}{flag}]"
        if self.op == "nre":
            return f"[{key}!~{_always_quoted(self.value)}{flag}]"
        if self.op == "kre":
            return f"[~{_always_quoted(self.key)}~{_always_quoted(self.value)}{flag}]"
        return f"[{key}{_NUMBER_SAID[self.op]}{self.value}]"


@dataclass(frozen=True)
class Filter:
    """What a thing must hold: the elements it may be drawn as, and its clauses, all of them."""

    elements: frozenset[str]
    clauses: tuple[Clause, ...]

    @property
    def text(self) -> str:
        """The filter written back in one way: the element word when not any, then each clause."""
        word = next((w for w, e in ELEMENT_WORDS.items() if e == self.elements and w != "rel"), "nwr")
        return ("" if self.elements == ELEMENTS else word) + "".join(c.text() for c in self.clauses)

    @property
    def tag(self) -> str | None:
        """The one tag it amounts to (`key=value`, `key=*`), when it is no more than that."""
        if self.elements != ELEMENTS or len(self.clauses) != 1:
            return None
        clause = self.clauses[0]
        said = f"{clause.key}={clause.value}" if clause.op == "eq" else f"{clause.key}=*" if clause.op == "has" else ""
        return said if said and t.valid(said) else None


def quoted(word: str) -> str:
    """A key or value as a filter writes it: bare when it can be, quoted otherwise."""
    return word if _BARE.fullmatch(word) else _always_quoted(word)


def _always_quoted(word: str) -> str:
    escaped = word.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    return f'"{escaped}"'


# -- reading the text ---------------------------------------------------------------------------


class _Reader:
    """A filter's text, read a token at a time."""

    def __init__(self, text: str) -> None:
        self.s = text
        self.i = 0

    def ws(self) -> None:
        while self.i < len(self.s) and self.s[self.i].isspace():
            self.i += 1

    def peek(self, token: str) -> bool:
        self.ws()
        return self.s.startswith(token, self.i)

    def eat(self, token: str) -> bool:
        if self.peek(token):
            self.i += len(token)
            return True
        return False

    def expect(self, token: str, what: str) -> None:
        if not self.eat(token):
            raise FilterError(f"{what} is missing", self.i)

    def word(self, what: str) -> str:
        """A key or a value: quoted, or bare letters, digits and `_:.-`."""
        self.ws()
        if self.i < len(self.s) and self.s[self.i] in "\"'":
            quote = self.s[self.i]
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
                raise FilterError(f"{what} opens a quote it never closes", self.i)
            self.i += 1
            return "".join(out)
        found = _BARE.match(self.s, self.i)
        if found is None:
            raise FilterError(f"{what} is missing", self.i)
        self.i = found.end()
        return found.group()

    def flag(self) -> bool:
        if self.eat(","):
            self.ws()
            if self.s[self.i:self.i + 1] in ("i", "I"):
                self.i += 1
                return True
            raise FilterError("the only flag is i, for any case", self.i)
        return False


def _clause(reader: _Reader) -> Clause:
    """One bracket's inside, the `[` read already."""
    if reader.eat("!"):
        return Clause("not", _key(reader.word("a key"), reader))
    if reader.eat("~"):
        key = reader.word("a key's pattern")
        reader.expect("~", "the value's pattern after ~")
        value = reader.word("a value's pattern")
        icase = reader.flag()
        return Clause("kre", key, value, icase)
    key = _key(reader.word("a key"), reader)
    for token, op in ((">=", "ge"), ("<=", "le"), (">", "gt"), ("<", "lt")):
        if reader.eat(token):
            reader.ws()
            found = _NUMBER.match(reader.s, reader.i)
            if found is None or len(found.group()) > 30:
                raise FilterError(f"{token} compares with a number of 30 digits at most", reader.i)
            reader.i = found.end()
            return Clause(op, key, found.group())  # type: ignore[arg-type]
    for token, op in (("!=", "ne"), ("!~", "nre"), ("=", "eq"), ("~", "re")):
        if reader.eat(token):
            value = reader.word("a value")
            if len(value) > VALUE_MAX:
                raise FilterError(f"a value is {VALUE_MAX} characters at most", reader.i)
            icase = reader.flag() if op in ("re", "nre") else False
            return Clause(op, key, value, icase)  # type: ignore[arg-type]
    return Clause("has", key)


def read_clause(text: str, at: int) -> tuple[Clause, int]:
    """One `[...]` bracket of a longer text (an Overpass query) read from `at` (its `[`): the clause, and
    where its `]` ends. FilterError with where, as `parse` says it."""
    reader = _Reader(text)
    reader.i = at
    reader.expect("[", "the opening [")
    clause = _clause(reader)
    reader.expect("]", "the closing ]")
    if clause.op in ("re", "nre"):
        pattern(clause.value, clause.icase)
    elif clause.op == "kre":
        pattern(clause.key, clause.icase)
        pattern(clause.value, clause.icase)
    return clause, reader.i


def _key(key: str, reader: _Reader) -> str:
    if not key or len(key) > 64:
        raise FilterError("a key is 1 to 64 characters", reader.i)
    return key


@functools.lru_cache(maxsize=512)
def parse(text: str) -> Filter:
    """A filter's text read into its clauses, every regex checked (`FilterError` with where, and why)."""
    if len(text) > TEXT_MAX:
        raise FilterError(f"a filter is {TEXT_MAX} characters at most")
    reader = _Reader(text)
    reader.ws()
    elements = ELEMENTS
    found = re.match(r"[A-Za-z]+", text[reader.i:])
    if found is not None:
        word = found.group().lower()
        if word == "area":
            raise FilterError("area names the query's area: draw it on the map instead", reader.i)
        if word not in ELEMENT_WORDS:
            raise FilterError(f"{found.group()} is not an element: node, way, relation or nwr", reader.i)
        elements = ELEMENT_WORDS[word]
        reader.i += len(found.group())
    clauses: list[Clause] = []
    while True:
        reader.ws()
        if reader.i >= len(text):
            break
        if not reader.eat("["):
            raise FilterError("each filter stands in [brackets]", reader.i)
        clauses.append(_clause(reader))
        reader.expect("]", "the closing ]")
        if len(clauses) > CLAUSES_MAX:
            raise FilterError(f"a filter holds {CLAUSES_MAX} brackets at most")
    if not clauses:
        raise FilterError("a filter needs one [bracket] at least")
    if not any(clause.positive for clause in clauses):
        raise FilterError("a filter needs one thing it looks for, not only what it lacks")
    for clause in clauses:
        if clause.op in ("re", "nre"):
            pattern(clause.value, clause.icase)
        elif clause.op == "kre":
            pattern(clause.key, clause.icase)
            pattern(clause.value, clause.icase)
    return Filter(elements, tuple(clauses))


_BARE_CLAUSE = re.compile(
    r"""(?P<not>!)?(?P<key>"[^"]*"|'[^']*'|[A-Za-z0-9_:.\-]+)"""
    r"""(?:(?P<op>==|!=|!~|=|~)(?P<value>"[^"]*"|'[^']*'|[^\s"'\[\]]+))?""")


def typed(text: str) -> str:
    """A filter as the analyst types it, a Turbo wizard's bare tags read as the brackets they mean:
    `amenity=cafe` is `[amenity=cafe]`, `shop=bakery and name~Bla` two brackets, `key=*` the key there,
    `node amenity=cafe` a node. A text with brackets is the text. FilterError, saying how to write it, for a
    bare form that could be read two ways."""
    stripped = text.strip()
    if not stripped or "[" in stripped or "]" in stripped or len(stripped) > TEXT_MAX:
        return text
    element = ""
    head, _, rest = stripped.partition(" ")
    if head.lower() in ELEMENT_WORDS and rest.strip():
        element, stripped = head.lower(), rest.strip()
    if re.search(r"\s+or\s+", stripped, re.IGNORECASE):
        raise FilterError('Put it in brackets: a filter holds every bracket, so one or another is a pattern, '
                          '[amenity~"^(cafe|bar)$"]')
    brackets = []
    for part in re.split(r"\s+and\s+", stripped, flags=re.IGNORECASE):
        found = _BARE_CLAUSE.fullmatch(part.strip())
        if found is None:
            key, op, value = re.match(r"\s*([^=~!\s]*)\s*(!=|!~|==|=|~)?\s*(.*)", part).groups()  # type: ignore[union-attr]
            said = f'[{key}{op}"{value.strip()}"]' if op and value.strip() else f"[{part.strip()}]"
            raise FilterError(f"Put it in brackets: {said}")
        key, op, value = found.group("key"), found.group("op"), found.group("value")
        if found.group("not"):
            if op is not None:
                raise FilterError(f"Put it in brackets: [{part.strip().lstrip('!')}] or [!{key}]")
            brackets.append(f"[!{key}]")
        elif op is None or (value == "*" and op in ("=", "==")):
            brackets.append(f"[{key}]")
        elif value == "*" and op == "!=":
            brackets.append(f"[!{key}]")
        else:
            said = value if value[:1] in "\"'" else quoted(value)  # `^Al` as `"^Al"`, a bare word as it is
            brackets.append(f"[{key}{'=' if op == '==' else op}{said}]")
    return element + "".join(brackets)


def is_filter(text: str) -> bool:
    """Whether a text is a filter this module reads (a tag `key=value` is not: `tags.valid`)."""
    if not text or t.valid(text):
        return False
    try:
        parse(text)
    except FilterError:
        return False
    return True


def name_of(text: str) -> str:
    """What a clue holding this filter is named by: the one tag it amounts to, else its text written back.
    `FilterError` for a text that is not a filter. A Turbo wizard's bare tags read as brackets (`typed`)."""
    found = parse(typed(text))
    return found.tag or found.text


# -- what a regex may be ------------------------------------------------------------------------


def _parser() -> Any:
    return importlib.import_module("re._parser")


def _walk(items: Any, said: dict[str, int]) -> None:
    """Look through a parsed regex for what could make it run for ever; FilterError when it could."""
    for op, av in items:
        name = str(op)
        if name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            low, high, body = av
            if (high != _parser().MAXREPEAT and high > REPEAT_MAX) or low > REPEAT_MAX:
                raise FilterError(f"a pattern repeats {REPEAT_MAX} times at most")
            if high != low:
                said["varying"] += 1
            if _repeats(body) or (high > 1 and _branches(body)):
                raise FilterError("a pattern may not repeat what itself repeats or has alternatives: "
                                  "it could take for ever")
            _walk(body, said)
        elif name in ("ASSERT", "ASSERT_NOT"):
            raise FilterError("a pattern may not look ahead or behind (Overpass's cannot either)")
        elif name.startswith("GROUPREF"):
            raise FilterError("a pattern may not refer back to a group (Overpass's cannot either)")
        elif name == "SUBPATTERN":
            _walk(av[-1], said)
        elif name == "ATOMIC_GROUP":
            _walk(av, said)
        elif name == "BRANCH":
            for branch in av[1]:
                _walk(branch, said)


def _repeats(items: Any) -> bool:
    """Whether a regex's part holds any repetition, an optional `?` included, at any depth."""
    for op, av in items:
        name = str(op)
        if name in ("MAX_REPEAT", "MIN_REPEAT", "POSSESSIVE_REPEAT"):
            return True
        if name == "SUBPATTERN" and _repeats(av[-1]):
            return True
        if name == "ATOMIC_GROUP" and _repeats(av):
            return True
        if name == "BRANCH" and any(_repeats(branch) for branch in av[1]):
            return True
    return False


def _branches(items: Any) -> bool:
    """Whether a regex's part holds alternatives, at any depth."""
    for op, av in items:
        name = str(op)
        if name == "BRANCH":
            return True
        if name == "SUBPATTERN" and _branches(av[-1]):
            return True
        if name == "ATOMIC_GROUP" and _branches(av):
            return True
    return False


@functools.lru_cache(maxsize=512)
def pattern(text: str, icase: bool) -> re.Pattern[str]:
    """A filter's regex, compiled once it is known not to run away; FilterError for one that could, or
    that is not a regex."""
    if not text or len(text) > REGEX_MAX:
        raise FilterError(f"a pattern is 1 to {REGEX_MAX} characters")
    try:
        parsed = _parser().parse(text, re.IGNORECASE if icase else 0)
    except re.error as exc:
        raise FilterError(f"{text} is not a pattern ({exc.msg})") from exc
    except (OverflowError, RecursionError) as exc:
        raise FilterError(f"{text} is not a pattern this reads (a number or a nesting too large)") from exc
    said = {"varying": 0}
    _walk(parsed, said)
    if said["varying"] > VARYING_MAX:
        raise FilterError(f"a pattern holds {VARYING_MAX} repetitions of varying length at most "
                          "(?, *, + or {n,m}): it could take too long")
    try:
        return re.compile(text, re.IGNORECASE if icase else 0)
    except (re.error, OverflowError, RecursionError) as exc:
        raise FilterError(f"{text} is not a pattern this reads") from exc


def number(value: str) -> float | None:
    """The number a value starts with (`20`, `20.5`, `20 m`, `3,5`), None when it starts with none."""
    found = _LEADING_NUMBER.match(value)
    if found is None:
        return None
    try:
        return float(found.group(1).replace(",", "."))
    except ValueError:
        return None


def _compare(op: str, left: float, right: float) -> bool:
    return {"gt": left > right, "ge": left >= right, "lt": left < right, "le": left <= right}[op]


# -- what a filter amounts to -------------------------------------------------------------------


def _entries(clause: Clause) -> tuple[t.Tag, ...]:
    """The tiles' tags (`tags.entries`) a positive clause on a key other than `name` names: its key and
    value (`key=*` for any value) matched as the clause says. A key's points of interest are read through its
    `key=*` (every class OpenMapTiles files its values under), a value through its own tag."""
    if clause.op == "eq":
        named = t.get(f"{clause.key}={clause.value}")
        return (named,) if named is not None and named.read is not None else ()
    star = t.get(f"{clause.key}=*") if clause.op == "has" else None
    out = [star] if star is not None and star.read is not None and star.read.pairs is not None else []
    starred = bool(out)
    for entry in t.entries():
        if starred and entry.read is not None and entry.read.layer == "poi":
            continue  # the key's `key=*` holds its every point of interest
        key, _, value = entry.tag.partition("=")
        if clause.op == "has":
            hit = key == clause.key
        elif clause.op == "eq":
            hit = key == clause.key and value == clause.value
        elif clause.op == "re":
            hit = key == clause.key and value != "*" and bool(pattern(clause.value, clause.icase).search(value))
        elif clause.op == "kre":
            hit = (bool(pattern(clause.key, clause.icase).search(key)) and value != "*"
                   and bool(pattern(clause.value, clause.icase).search(value)))
        else:
            hit = False
        if hit:
            out.append(entry)
    return tuple(out)


def suggest(found: Filter) -> str | None:
    """The kind a filter reads as when the clue gives none: its first equality tag's (the tiles' catalogue
    or the pack's dictionary), else the one every tag its first other clause names reads as, else its
    element's (a node as a point, a way as a line, a relation as an area); None for any element."""
    from . import pack  # pack reads `tags`, which this module reads

    for clause in found.clauses:
        if clause.op == "eq":
            entry = t.described(f"{clause.key}={clause.value}")
            if entry is not None:
                return entry.reads_as
    for clause in found.clauses:
        if clause.positive and clause.key != "name" and clause.op in ("has", "re", "kre"):
            kinds = {entry.reads_as for entry in _entries(clause)}
            kinds |= {entry.reads_as for entry in pack.DICTIONARY if _dictionary_hit(clause, entry.tag)}
            if len(kinds) == 1:
                return kinds.pop()
            break
    if found.elements == frozenset({"node"}):
        return "tower"
    if found.elements == frozenset({"way"}):
        return "road"
    if found.elements == frozenset({"relation"}):
        return "field"
    return None


def _dictionary_hit(clause: Clause, tag: str) -> bool:
    key, _, value = tag.partition("=")
    if clause.op == "has":
        return key == clause.key
    if clause.op == "re":
        return key == clause.key and bool(pattern(clause.value, clause.icase).search(value))
    if clause.op == "kre":
        return bool(pattern(clause.key, clause.icase).search(key)) and bool(
            pattern(clause.value, clause.icase).search(value))
    return False


def reads_as(text: str) -> str | None:
    """The kind a filter's text reads as (`suggest`); None for one that says none, or is not a filter."""
    try:
        return suggest(parse(typed(text)))
    except FilterError:
        return None


def _head(found: Filter) -> tuple[t.Tag | None, tuple[Clause, ...]]:
    """The catalogue tag a filter is named after (its first equality, or the first key a tag names whole),
    and the clauses left to say beside it."""
    for i, clause in enumerate(found.clauses):
        if clause.op in ("eq", "has"):
            tag = f"{clause.key}={clause.value}" if clause.op == "eq" else f"{clause.key}=*"
            entry = t.described(tag)
            if entry is not None:
                return entry, found.clauses[:i] + found.clauses[i + 1:]
    return None, found.clauses


def phrases(text: str) -> tuple[str, str, str]:
    """How a filter is named in a sentence (`tags.phrases`): "A shop with [name~"^BLA",i]"."""
    found = parse(text)
    entry, rest = _head(found)
    said = "".join(clause.text() for clause in rest)
    if entry is None:
        noun = f"thing matching {found.text}"
        return f"Something matching {found.text}", noun, noun
    noun = t.lowered(entry.label) + (f" with {said}" if said else "")
    article = entry.article or ("an" if noun[:1] in "aeiou" else "a")
    return (noun[:1].upper() + noun[1:] if entry.mass else f"{article.capitalize()} {noun}"), noun, noun


def plural(text: str) -> str:
    """A filter named as a whole: "Shops with [name~"^BLA",i]", "Things matching [height>20]"."""
    found = parse(text)
    entry, rest = _head(found)
    said = "".join(clause.text() for clause in rest)
    if entry is None:
        return f"Things matching {found.text}"
    return entry.plural + (f" with {said}" if said else "")


# -- the tiles -----------------------------------------------------------------------------------


def _name_holds(clause: Clause, name: object) -> bool:
    """A `name` clause on a tile feature's name (None when it has none)."""
    said = name if isinstance(name, str) and name else None
    if clause.op == "has":
        return said is not None
    if clause.op == "not":
        return said is None
    if said is None:
        return clause.op in ("ne", "nre")
    if clause.op == "eq":
        return said == clause.value
    if clause.op == "ne":
        return said != clause.value
    hit = bool(pattern(clause.value, clause.icase).search(said))
    return hit if clause.op == "re" else not hit


@dataclass(frozen=True)
class Group:
    """The tile features a filter reads in one layer and geometry: laid as `entry` (its whole layer), kept
    by `where` (or `where_base`, for Overture's infrastructure)."""

    entry: t.Tag
    geometry: t.Geometry
    overture: bool
    where: t.Where
    where_base: t.WhereBase


@dataclass(frozen=True)
class TilePlan:
    """How the tiles answer a filter: the groups of features read, and the catalogue tags it names."""

    groups: tuple[Group, ...]


def _geometry_wanted(kind: str | None) -> str | None:
    if kind is None:
        return None
    return "point" if kind in g.POINT_KINDS else "line" if kind in t.LINE_READ else "area"


def tile_plan(found: Filter, kind: str | None = None) -> tuple[TilePlan | None, str]:
    """How the map tiles answer a filter, read as `kind` (any geometry when None); None and why when they
    cannot, which a country pack then answers."""
    if "relation" in found.elements and len(found.elements) == 1:
        return None, "the map tiles don't tell a relation from a way"
    resolved: dict[int, tuple[t.Tag, ...]] = {}
    named = False
    for i, clause in enumerate(found.clauses):
        if clause.op in ("lt", "le", "gt", "ge"):
            return None, f"the map tiles hold no {clause.key} to compare"
        if clause.key == "name" and clause.op != "kre":
            named = True
            continue
        if not clause.positive:
            return None, f"the map tiles can't say a thing has no {clause.key}"
        entries = _entries(clause)
        if not entries:
            what = clause.key if clause.op != "kre" else f"a key matching {clause.key}"
            return None, f"the map tiles don't carry {what}" + ("" if clause.op == "has" else " as asked")
        resolved[i] = entries
    if resolved:
        driver = min(resolved, key=lambda i: len(resolved[i]))
        candidates = resolved[driver]
    else:
        candidates = (_ANY_POI, _ANY_PEAK)
    geometries = {"point"} if found.elements == frozenset({"node"}) else (
        {"line", "area"} if "node" not in found.elements else {"point", "line", "area"})
    wanted = _geometry_wanted(kind)
    groups: dict[tuple[str, str, bool], list[t.Tag]] = {}
    for entry in candidates:
        assert entry.read is not None
        if entry.geometry not in geometries or (wanted is not None and entry.geometry != wanted):
            continue
        groups.setdefault((entry.read.layer, entry.geometry, entry.read.overture), []).append(entry)
    if named and any(layer not in NAMED_LAYERS or overture for layer, _geometry, overture in groups):
        return None, "the map tiles carry names on points of interest and peaks only"
    if not groups:
        if wanted is not None:
            return None, f"the map tiles hold it as no {wanted}"
        return None, "the map tiles hold no such thing"
    plan = []
    for (layer, geometry, overture), members in groups.items():
        far = any(entry.read is not None and entry.read.far for entry in members)
        plan.append(_group(found, resolved, layer, geometry, overture, far))  # type: ignore[arg-type]
    return TilePlan(tuple(plan)), ""


#: What the area's building footprints say under OpenStreetMap's keys (`grid.MapStack`'s `footprint_*`).
FOOTPRINT_KEYS = {"height": "footprint_height_m", "min_height": "footprint_min_height_m",
                  "building:levels": "footprint_floors"}
#: Where the footprints' heights come from, said beside what they give.
FOOTPRINT_SOURCE = ("building heights from the footprints the area loaded: Overture's height, min_height and "
                    "num_floors, else the map tiles' render_height (no floors there)")


@dataclass(frozen=True)
class Footprints:
    """How the area's building footprints answer a filter: the clauses on their heights and floors."""

    clauses: tuple[Clause, ...]

    def keep(self, stack: g.MapStack) -> np.ndarray:
        """The footprints (indices into `stack.footprints`) every clause holds on; unknown holds none."""
        count = len(stack.footprints)
        mask = np.ones(count, dtype=bool)
        for clause in self.clauses:
            values = np.asarray(getattr(stack, FOOTPRINT_KEYS[clause.key]), dtype=np.float64)
            if len(values) != count:
                values = np.full(count, np.nan)
            known = np.isfinite(values) & (values > 0 if clause.key != "min_height" else values >= 0)
            if clause.op == "has":
                mask &= known
                continue
            bound = float(clause.value)
            said = np.where(known, values, 0.0)
            compared = {"lt": said < bound, "le": said <= bound, "gt": said > bound, "ge": said >= bound,
                        "eq": said == bound}[clause.op]
            mask &= known & compared
        return np.flatnonzero(mask)

    def features(self, stack: g.MapStack, properties: dict[str, Any]) -> list[dict[str, Any]]:
        """The footprints kept, as GeoJSON polygons with what they say under OpenStreetMap's keys."""
        grid = stack.grid
        out = []
        for i in self.keep(stack).tolist():
            pts = np.asarray(stack.footprints[i], dtype=np.float64)
            lat, lon = grid.latlon(pts[:, 0], pts[:, 1])
            ring = np.round(np.stack([lon, lat], axis=1), 7).tolist()
            if ring and ring[0] != ring[-1]:
                ring.append(ring[0])
            said = {"building": "yes"}
            for key, field_name in FOOTPRINT_KEYS.items():
                values = getattr(stack, field_name)
                value = float(values[i]) if i < len(values) else math.nan
                if math.isfinite(value) and value > 0:
                    said[key] = f"{value:g}"
            out.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
                        "properties": {**properties, "tags": said, "source": FOOTPRINT_SOURCE}})
        return out


def footprints(found: Filter) -> Footprints | None:
    """Whether the area's building footprints answer a filter: `[building]` on ways, with `height`,
    `min_height` or `building:levels` asked for or compared and nothing else. None otherwise (plain
    `[building]` is the buildings kind)."""
    if "way" not in found.elements:
        return None
    rest = tuple(clause for clause in found.clauses if not (clause.op == "has" and clause.key == "building"))
    if len(rest) == len(found.clauses) or not rest:
        return None
    for clause in rest:
        if clause.key not in FOOTPRINT_KEYS or clause.op not in ("has", "lt", "le", "gt", "ge", "eq"):
            return None
        if clause.op == "eq" and _NUMBER.fullmatch(clause.value) is None:
            return None  # `[height=tall]` is no number the footprints say
    return Footprints(rest)


def _group(found: Filter, resolved: dict[int, tuple[t.Tag, ...]], layer: str, geometry: t.Geometry, overture: bool,
           far: bool) -> Group:
    def where(properties: dict[str, mvt.Value]) -> bool:
        for i, clause in enumerate(found.clauses):
            if i in resolved:
                if not any(e.read is not None and e.read.layer == layer and not e.read.overture
                           and e.geometry == geometry and t.holds(e.read, properties) for e in resolved[i]):
                    return False
            elif not _name_holds(clause, properties.get("name")):
                return False
        return True

    def where_base(kept_class: str, sub: str) -> bool:
        for i, clause in enumerate(found.clauses):
            if i in resolved:
                if not any(e.read is not None and e.read.overture and e.geometry == geometry
                           and t.base_holds(e.read, kept_class, sub) for e in resolved[i]):
                    return False
            elif not _name_holds(clause, None):
                return False
        return True

    read = t.Read(data.BASE_LAYER) if overture else t.Read(layer, far=far)
    entry = t.define(f"{layer}=*", layer, "Other", None, geometry, read)
    return Group(entry, geometry, overture, where, where_base)


def _lay_plan(plan: TilePlan, tiles_of: data.AreaTiles) -> t.TagLayer:
    """A filter's tile features laid on the grid: each group as a tag is (`tags._lay`), merged."""
    layers = [t.lay_entry(group.entry, tiles_of, group.where, group.where_base) for group in plan.groups]
    points = [layer.points for layer in layers if len(layer.points)]
    rasters = [layer.presence for layer in layers if layer.presence is not None]
    presence = None
    if rasters:
        presence = rasters[0].copy()
        for raster in rasters[1:]:
            np.maximum(presence, raster, out=presence)
    every = np.concatenate(points) if points else np.zeros((0, 2), dtype=np.float64)
    origin = data.OSM if any(not group.overture for group in plan.groups) else data.OVERTURE
    return t.TagLayer(every, presence, [o for layer in layers for o in layer.outlines], origin,
                      any(layer.read for layer in layers))


# -- a country pack ------------------------------------------------------------------------------


class _Budget:
    def __init__(self, seconds: float) -> None:
        self.until = time.monotonic() + seconds

    def check(self) -> None:
        if time.monotonic() > self.until:
            raise FilterError("this filter takes too long to read here: make its patterns plainer")


def _rows_of(found_pack: Any, key: str) -> np.ndarray:
    ids = np.flatnonzero(found_pack.keys == key)
    if not len(ids):
        return np.zeros(len(found_pack.tag_key), dtype=bool)
    return found_pack.tag_key == int(ids[0])


def _values_matching(found_pack: Any, rows: np.ndarray, test: Callable[[str], bool], budget: _Budget) -> np.ndarray:
    """The rows (among `rows`) whose value passes a test, each distinct value tested once."""
    ids = np.unique(found_pack.tag_value[rows])
    kept = []
    for n, value_id in enumerate(ids.tolist()):
        if n % 256 == 0:
            budget.check()
        if test(str(found_pack.values[value_id])):
            kept.append(value_id)
    return rows & np.isin(found_pack.tag_value, np.array(kept, dtype=found_pack.tag_value.dtype))


def _mask(found_pack: Any, rows: np.ndarray) -> np.ndarray:
    out = np.zeros(len(found_pack.kind), dtype=bool)
    out[found_pack.tag_thing[rows]] = True
    return out


def select(found_pack: Any, found: Filter, budget_s: float = BUDGET_S) -> np.ndarray:
    """The things of a country pack's reading (`pack.AreaPack`) a filter holds, by index."""
    budget = _Budget(budget_s)
    n = len(found_pack.kind)
    origin = found_pack.origin if len(found_pack.origin) == n else np.zeros(n, dtype=np.uint8)
    allowed = [code for code, element in enumerate(("node", "way", "relation")) if element in found.elements]
    keep = np.isin(origin, allowed)
    for clause in found.clauses:
        if not keep.any():
            break
        if clause.op in ("has", "not"):
            hit = _mask(found_pack, _rows_of(found_pack, clause.key))
        elif clause.op in ("eq", "ne"):
            rows = _rows_of(found_pack, clause.key)
            values = np.flatnonzero(found_pack.values == clause.value)
            rows &= found_pack.tag_value == (int(values[0]) if len(values) else -1)
            hit = _mask(found_pack, rows)
        elif clause.op in ("re", "nre"):
            regex = pattern(clause.value, clause.icase)
            hit = _mask(found_pack, _values_matching(found_pack, _rows_of(found_pack, clause.key),
                                                     lambda value: bool(regex.search(value)), budget))
        elif clause.op == "kre":
            key_regex, value_regex = pattern(clause.key, clause.icase), pattern(clause.value, clause.icase)
            keys = [i for i, key in enumerate(found_pack.keys.tolist()) if key_regex.search(key)]
            rows = np.isin(found_pack.tag_key, np.array(keys, dtype=found_pack.tag_key.dtype))
            hit = _mask(found_pack, _values_matching(found_pack, rows, lambda value: bool(value_regex.search(value)),
                                                     budget))
        else:
            bound = float(clause.value)

            def compares(value: str, op: str = clause.op, bound: float = bound) -> bool:
                said = number(value)
                return said is not None and math.isfinite(said) and _compare(op, said, bound)

            hit = _mask(found_pack, _values_matching(found_pack, _rows_of(found_pack, clause.key), compares, budget))
        keep &= ~hit if not clause.positive else hit
        budget.check()
    return np.flatnonzero(keep).astype(np.int64)


# -- what a filtered clue reads -------------------------------------------------------------------


def entry_of(found: Filter, kind: str, tiles: bool) -> t.Tag:
    """The entry a filtered clue is read under: its text, as `kind`, never trusted to be complete."""
    geometry = _geometry_wanted(kind) or "point"
    said = plural(found.text)
    return t.Tag(found.text, said, "Other", None, geometry, (), t.TILES if tiles else t.PACK, (found.text,),  # type: ignore[arg-type]
                 kind, False, plural=said)


def wanting(found: Filter, why: str, area: Sequence[tuple[float, float]] | None) -> str:
    """What is said of a filter the tiles can't answer and no read pack holds here."""
    from . import pack

    return f"{plural(found.text)}: {why}; {pack.offer(area)} has them."


def view(prepared_id: str, stack: g.MapStack, text: str, kind: str) -> t.View:
    """What a clue holding a filter reads, as `kind`: the tiles' features when they answer it (`tile_plan`),
    else what a read country pack holds (`pack.view`), the area's building footprints for heights asked
    before a pack is read (`footprints`). `NotRead` for an area not read; FilterError for a text that is not
    a filter."""
    from . import pack, qlrun

    found = parse(text)
    if found.tag is not None:
        return t.view(prepared_id, stack, found.tag, kind)
    plan, why = tile_plan(found, kind)
    if plan is not None:
        made = t.kept_layer(prepared_id, f"{found.text}|{kind}", lambda tiles_of: _lay_plan(plan, tiles_of))
        return t.View(t.stack_of(stack, entry_of(found, kind, True), made))
    rule = footprints(found)
    if rule is not None and stack.footprints and pack.area_state(prepared_id)["state"] != "ready":
        made = t.kept_layer(prepared_id, f"{found.text}|{kind}|footprints", lambda tiles_of: qlrun.lay(
            [feature["geometry"] for feature in rule.features(stack, {})], tiles_of.grid, kind, data.OSM))
        return t.View(t.stack_of(stack, entry_of(found, kind, False), made), version="footprints")
    return pack.view(prepared_id, stack, found.text, kind, shown=entry_of(found, kind, False),
                     select=lambda kept: select(kept, found), wants=wanting(found, why, data.area_of(prepared_id)))


def check(text: str) -> dict[str, Any]:
    """A filter as the analyst types it, checked: `{ok, filter, name, tag, kind, geometry, needs_pack, says}`
    when it reads, `{ok: false, error, at}` when it does not. A Turbo wizard's bare tags read as brackets
    (`typed`)."""
    try:
        found = parse(typed(text))
    except FilterError as exc:
        return {"ok": False, "error": str(exc), "at": exc.at}
    kind = suggest(found)
    plan, why = tile_plan(found)
    rule = footprints(found) if plan is None else None
    if rule is not None:
        kind = "buildings"  # as the footprints are read (`view`, `features`)
    geometry = _geometry_wanted(kind)
    if plan is not None and geometry is None:
        shapes = {group.geometry for group in plan.groups}
        geometry = shapes.pop() if len(shapes) == 1 else None
    if plan is not None:
        says = "Read from the map tiles, which merge some values and keep names on points of interest only."
    elif rule is not None:
        says = (f"{FOOTPRINT_SOURCE[:1].upper()}{FOOTPRINT_SOURCE[1:]}; an OpenStreetMap country pack reads "
                "the tags themselves.")
    else:
        says = f"{why[:1].upper()}{why[1:]}: an OpenStreetMap country pack does."
    return {"ok": True, "filter": found.text, "name": name_of(text), "tag": found.tag, "kind": kind,
            "geometry": geometry, "needs_pack": plan is None and rule is None, "says": says}


def with_elements(found: Filter, elements: frozenset[str]) -> Filter:
    """The same clauses on other elements (a pasted union of a node and a way query)."""
    return replace(found, elements=elements)
