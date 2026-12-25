"""Two versions of one thing put together from the version both started from.

Nothing here knows what a case is: values, lists, texts and tables, each with its *start*, *mine*
and *theirs*. What one side alone changed is taken, what both changed the same way is taken once,
and the rest is a `Clash`, settled by the answer the analyst gave (`Meet.answer`).

- An object is read key by key, and a list of objects by the key each one carries (`IDENTS`). One a
  side took out and the other changed stays: taking it out again is one press, and it could not be
  written again.
- A list of words is read as a set with an order.
- A text is read line by line, which in a note is paragraph by paragraph. Two passages added at one
  spot are both kept, the earlier save's first.
- A *quiet* value is one nobody would want to be asked about: a camera, a width, a pin. The later
  save's is taken.

`Meet.fused` is a thing both made apart and that is one all the same (the same file imported
twice): there is no start, what one left empty the other fills, and nothing is asked.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, NamedTuple


class _Absent:
    def __repr__(self) -> str:
        return "ABSENT"


ABSENT: Any = _Absent()

#: What tells one object of a list from another, the first one all of them carry.
IDENTS = ("id", "key", "path", "url")


class Clash(NamedTuple):
    """One place where both changed the same thing: ``kind`` is value, text or position."""

    field: str
    kind: str
    mine: Any
    theirs: Any
    before: str = ""
    after: str = ""


def same(one: Any, other: Any) -> bool:
    """Equal as JSON is: ``1`` and ``1.0`` are, ``1`` and ``true`` are not."""
    if isinstance(one, bool) is not isinstance(other, bool):
        return False
    if isinstance(one, dict) and isinstance(other, dict):
        return one.keys() == other.keys() and all(same(one[key], other[key]) for key in one)
    if isinstance(one, list) and isinstance(other, list):
        return len(one) == len(other) and all(map(same, one, other))
    return bool(one == other)


def empty(value: Any) -> bool:
    return value is ABSENT or value is None or value == "" or value == [] or value == {}


@dataclass
class Meet:
    """The two versions of one thing met, and what had to be asked on the way."""

    #: "mine" or "theirs" for what both changed; None before the analyst has answered.
    answer: str | None = None
    #: Whose save is the later one: its value is taken where nothing is asked.
    later: str = "theirs"
    fused: bool = False
    #: While a start is put together out of two older saves: a clash is marked, so that whatever
    #: each side made of it since counts as a change.
    virtual: bool = False
    clashes: list[Clash] = field(default_factory=list)

    def clash(
        self, name: str, mine: Any, theirs: Any, *, kind: str = "value", before: str = "", after: str = ""
    ) -> Any:
        if self.virtual:
            said = json.dumps([_plain(mine), _plain(theirs)], ensure_ascii=False, sort_keys=True, default=str)
            return "\x00both " + hashlib.sha256(said.encode()).hexdigest()
        self.clashes.append(Clash(name, kind, _plain(mine), _plain(theirs), before, after))
        return theirs if self.answer == "theirs" else mine

    def quiet(self, mine: Any, theirs: Any) -> Any:
        return theirs if self.later == "theirs" else mine

    def value(
        self, start: Any, mine: Any, theirs: Any, name: str, *, quiet: Callable[[str], bool] = lambda _: False
    ) -> Any:
        """One value, whatever it is. ``name`` is where it stands (``frames/f_1/label``)."""
        if same(mine, theirs):
            return mine
        if same(mine, start):
            return theirs
        if same(theirs, start):
            return mine
        if self.fused and (empty(mine) or empty(theirs)):
            return theirs if empty(mine) else mine
        if isinstance(mine, dict) and isinstance(theirs, dict):
            return self.fields(start if isinstance(start, dict) else {}, mine, theirs, name, quiet=quiet)
        if isinstance(mine, list) and isinstance(theirs, list):
            begun = start if isinstance(start, list) else []
            if (key := _ident(begun, mine, theirs)) is not None:
                return self.things(begun, mine, theirs, key, name, quiet=quiet)
            if all(isinstance(one, str) for one in [*begun, *mine, *theirs]) and all(
                len(set(side)) == len(side) for side in (begun, mine, theirs)
            ):
                return self.words(begun, mine, theirs)
        if isinstance(mine, str) and isinstance(theirs, str) and _written(name, start, mine, theirs):
            return self.text(start if isinstance(start, str) else "", mine, theirs, name)
        if self.fused or quiet(name):
            return self.quiet(mine, theirs)
        return self.clash(name, mine, theirs)

    def fields(
        self,
        start: dict[str, Any],
        mine: dict[str, Any],
        theirs: dict[str, Any],
        name: str = "",
        *,
        quiet: Callable[[str], bool] = lambda _: False,
    ) -> dict[str, Any]:
        first, second = (mine, theirs) if self.later == "theirs" else (theirs, mine)
        out: dict[str, Any] = {}
        for key in dict.fromkeys([*first, *second]):
            found = self.value(
                start.get(key, ABSENT),
                mine.get(key, ABSENT),
                theirs.get(key, ABSENT),
                f"{name}/{key}" if name else str(key),
                quiet=quiet,
            )
            if found is not ABSENT:
                out[key] = found
        return out

    def things(
        self,
        start: list[Any],
        mine: list[Any],
        theirs: list[Any],
        key: str,
        name: str,
        *,
        quiet: Callable[[str], bool] = lambda _: False,
    ) -> list[Any]:
        was, ours, others = ({one[key]: one for one in side} for side in (start, mine, theirs))
        kept: dict[Any, Any] = {}
        for ident in dict.fromkeys([*ours, *others]):
            begun, here, there = was.get(ident, ABSENT), ours.get(ident, ABSENT), others.get(ident, ABSENT)
            if here is ABSENT or there is ABSENT:
                left = there if here is ABSENT else here
                if begun is ABSENT or not same(begun, left):
                    kept[ident] = left
            else:
                kept[ident] = self.value(begun, here, there, f"{name}/{ident}", quiet=quiet)
        return [kept[ident] for ident in self.order(list(was), list(ours), list(others)) if ident in kept]

    def words(self, start: list[str], mine: list[str], theirs: list[str]) -> list[str]:
        was, ours, others = set(start), set(mine), set(theirs)
        gone = (was - ours) | (was - others)
        return [one for one in self.order(start, mine, theirs) if one not in gone]

    def order(self, start: Sequence[Any], mine: Sequence[Any], theirs: Sequence[Any]) -> list[Any]:
        """Every item of either side: in the order of the one that moved them, each new one after
        what it followed where it was put."""
        first, second = (mine, theirs) if self.later == "theirs" else (theirs, mine)
        shared = set(start) & set(first) & set(second)
        begun = [one for one in start if one in shared]
        moved = [one for one in second if one in shared] != begun
        lead, other = (second, first) if moved else (first, second)
        out = list(dict.fromkeys(lead))
        held, theirs_too, before = set(out), set(other), None
        for one in dict.fromkeys(other):
            if one not in held:
                at = out.index(before) + 1 if before is not None else 0
                # two runs put at the same spot: the one already standing there first
                while at < len(out) and out[at] not in theirs_too:
                    at += 1
                out.insert(at, one)
                held.add(one)
            before = one
        return out

    # -- texts ---------------------------------------------------------------------------------

    def text(self, start: str, mine: str, theirs: str, name: str = "") -> str:
        if mine == theirs or theirs == start:
            return mine
        if mine == start:
            return theirs
        if self.fused:
            return "\n\n".join(dict.fromkeys(part for part in (mine.strip(), theirs.strip()) if part))
        ended = not all(one.endswith("\n") for one in (start, mine, theirs) if one)
        was, ours, others = (_lines(one) for one in (start, mine, theirs))
        out: list[str] = []
        clashed: tuple[list[str], list[str], int, int] | None = None
        for begun, here, there, at in _regions(was, ours, others):
            if here == there or there == begun:
                out += here
            elif here == begun:
                out += there
            elif (kept := self._both(begun, here, there)) is not None:
                out += kept
            else:
                if clashed is None:
                    clashed = (here, there, at, at + len(begun))
                if self.virtual:
                    out.append(self.clash(name, "".join(here), "".join(there), kind="text") + "\n")
                else:
                    out += there if self.answer == "theirs" else here
        if clashed is not None and not self.virtual:
            here, there, start_at, end_at = clashed
            self.clash(
                name,
                "".join(here),
                "".join(there),
                kind="text",
                before="".join(was[max(0, start_at - 3) : start_at]),
                after="".join(was[end_at : end_at + 3]),
            )
        merged = "".join(out)
        return merged.removesuffix("\n") if ended else merged

    def _both(self, start: list[str], mine: list[str], theirs: list[str]) -> list[str] | None:
        """Two changes of one passage that do not touch each other: a side that only wrote before
        or after it, or each its own lines. None when they do."""
        first, second = (mine, theirs) if self.later == "theirs" else (theirs, mine)
        if not start:  # two passages put at one spot
            return first + second
        for here, there in ((mine, theirs), (theirs, mine)):
            if here[: len(start)] == start:
                return there + here[len(start) :]
            if here[-len(start) :] == start:
                return here[: -len(start)] + there
        if len(start) == len(mine) == len(theirs):
            lines = [
                there if here == begun else here if there == begun or here == there else None
                for begun, here, there in zip(start, mine, theirs, strict=True)
            ]
            if all(line is not None for line in lines):
                return [line for line in lines if line is not None]
        return None


def _plain(value: Any) -> Any:
    return None if value is ABSENT else value


def _ident(*sides: list[Any]) -> str | None:
    if not any(sides) or not all(isinstance(one, dict) for side in sides for one in side):
        return None
    for key in IDENTS:
        held = [[one.get(key) for one in side] for side in sides]
        if all(
            all(isinstance(one, (str, int)) for one in side) and len(set(side)) == len(side) for side in held
        ):
            return key
    return None


def _written(name: str, start: Any, mine: str, theirs: str) -> bool:
    """Whether a value is prose, read passage by passage, rather than a word."""
    return name.rpartition("/")[2] == "notes" or any(
        "\n" in one for one in (start, mine, theirs) if isinstance(one, str)
    )


def _lines(text: str) -> list[str]:
    lines = [line + "\n" for line in text.replace("\r\n", "\n").split("\n")]
    if lines[-1] == "\n":
        lines.pop()
    return lines


def _regions(
    start: list[str], mine: list[str], theirs: list[str]
) -> Iterable[tuple[list[str], list[str], list[str], int]]:
    """The three texts cut where all three agree: the lines of each between two such places, and
    where the start's stand. Lines all three share come as one region of their own."""
    here = _matches(start, mine)
    there = _matches(start, theirs)
    at = ours = others = 0
    line = 0
    while line < len(start):
        if line in here and line in there and here[line] >= ours and there[line] >= others:
            if line > at or here[line] > ours or there[line] > others:
                yield start[at:line], mine[ours : here[line]], theirs[others : there[line]], at
            yield [start[line]], [start[line]], [start[line]], line
            at, ours, others = line + 1, here[line] + 1, there[line] + 1
        line += 1
    if at < len(start) or ours < len(mine) or others < len(theirs):
        yield start[at:], mine[ours:], theirs[others:], at


def _matches(start: list[str], other: list[str]) -> dict[int, int]:
    found: dict[int, int] = {}
    for block in SequenceMatcher(None, start, other, autojunk=False).get_matching_blocks():
        for step in range(block.size):
            found[block.a + step] = block.b + step
    return found


# -- tables --------------------------------------------------------------------------------------


@dataclass
class Table:
    """A CSV whose rows are told apart by a column of keys."""

    columns: list[str]
    #: key -> column -> cell
    rows: dict[str, dict[str, str]]

    @classmethod
    def read(cls, text: str, key: Callable[[list[str]], int]) -> "Table | None":
        """None when the rows cannot be told apart, or two columns share a name."""
        try:
            lines = [row for row in csv.reader(io.StringIO(text.removeprefix("\ufeff"))) if row]
        except csv.Error:
            return None
        if not lines or len(set(lines[0])) != len(lines[0]):
            return None
        columns, at = lines[0], key(lines[0])
        if at >= len(columns):
            return None
        rows = {
            row[at] if at < len(row) else "": {
                column: row[n] if n < len(row) else "" for n, column in enumerate(columns)
            }
            for row in lines[1:]
        }
        return cls(columns, rows) if len(rows) == len(lines) - 1 and "" not in rows else None


def tables(meet: Meet, start: Table, mine: Table, theirs: Table) -> Table:
    """Row by row and column by column. A row or a column a side took out stays when the other one
    wrote in it."""
    columns: list[str] = []
    for column in meet.order(start.columns, mine.columns, theirs.columns):
        if column in start.columns and (column not in mine.columns or column not in theirs.columns):
            side = theirs if column not in mine.columns else mine
            if column not in side.columns or not any(
                key not in start.rows or start.rows[key].get(column, "") != row.get(column, "")
                for key, row in side.rows.items()
                if row.get(column)
            ):
                continue
        columns.append(column)
    rows: dict[str, dict[str, str]] = {}
    for key in meet.order(list(start.rows), list(mine.rows), list(theirs.rows)):
        was, here, there = start.rows.get(key), mine.rows.get(key), theirs.rows.get(key)
        if here is None or there is None:
            left = here if there is None else there
            if left is not None and (was is None or left != was):
                rows[key] = {column: left.get(column, "") for column in columns}
            continue
        said = {}
        for column in columns:
            begun, ours, others = ((one or {}).get(column, "") for one in (was, here, there))
            # a cell of a column a side does not have is one it never wrote
            ours = ours if column in mine.columns else begun
            others = others if column in theirs.columns else begun
            said[column] = str(meet.value(begun, ours, others, f"{_row_name(here, key)} · {column}"))
        rows[key] = said
    return Table(columns, rows)


def _row_name(row: dict[str, str], key: str) -> str:
    return next((cell for column, cell in row.items() if cell and cell != key), key)[:60]
