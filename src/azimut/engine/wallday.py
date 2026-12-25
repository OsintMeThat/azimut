"""Who stood where on one day, worked out from what the case says.

The Python half of ``frontend/src/lib/wall/day.js``, for what the server writes by
itself: an export, a figure, a sheet of an order of battle. Its header gives the rules a
day is read by; this follows it function for function, and ``day.fixture.json`` holds the
two to one reading (``tests/test_wallday.py``). A rule changes in both, with its row in
the fixture.

It reads a **scene** (``engine/wallscene.py``), never the case. Days are whole numbers,
UTC days since 1970, and what a function answers carries the same keys as the front's.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from .statements import STATEMENT_TYPES

_EPOCH = date(1970, 1, 1)
_RATED = {"certain": 3, "probable": 2, "possible": 1, "refuted": -1}
_RULED_OUT = -1
_LOSSES = ("destroyed", "damaged", "abandoned")

#: What each statement keeps where, as ``day.js`` lists it (`STATES`).
STATES = {entry.states: entry for entry in STATEMENT_TYPES}


def day_of(iso: Any) -> int | None:
    """A ``YYYY-MM-DD`` day as a number, None for anything else."""
    try:
        return (date.fromisoformat(str(iso or "")[:10]) - _EPOCH).days
    except ValueError:
        return None


def iso_of(day: int) -> str:
    """A day number as ``YYYY-MM-DD``."""
    return (_EPOCH + timedelta(days=day)).isoformat()


def sureness(confidence: Any) -> int:
    """A confidence as one number, whichever of the case's two spellings it came in."""
    if isinstance(confidence, int) and not isinstance(confidence, bool):
        return confidence
    return _RATED.get(confidence, 0) if isinstance(confidence, str) else 0


@dataclass(frozen=True, eq=False)
class _Entry:
    """One answer the case gives: a tie, or a statement with its days."""

    target: str | None
    start: int | None
    end: int | None
    confidence: int
    link: str | None = None
    statement: str | None = None
    claim: Mapping[str, Any] | None = None

    def toward(self, target: str) -> "_Entry":
        """The same tie read from its other end."""
        return _Entry(target, self.start, self.end, self.confidence, self.link, self.statement, self.claim)

    def holds(self, day: int) -> bool:
        return self.begun(day) and self.confidence != _RULED_OUT and (self.end is None or day <= self.end)

    def begun(self, day: int) -> bool:
        return self.start is None or self.start <= day


_Key = tuple[str, str]


@dataclass
class Facts:
    """A scene read once (:func:`read_facts`), ready to answer for any day.

    ``waiting`` keeps what a program proposed and nobody confirmed; it is never part of
    an answer.
    """

    scene: Mapping[str, Any]
    base: dict[_Key, list[_Entry]] = field(default_factory=dict)
    said: dict[_Key, list[_Entry]] = field(default_factory=dict)
    against: dict[str, list[_Entry]] = field(default_factory=dict)
    #: Each statement that counts, by its id.
    claims: dict[str, Mapping[str, Any]] = field(default_factory=dict)
    #: Every unit that has a parent at some date, in the order the scene names them.
    units: dict[str, None] = field(default_factory=dict)
    waiting: dict[str, list[Mapping[str, Any]]] = field(
        default_factory=lambda: {"links": [], "statements": []}
    )


def read_facts(scene: Mapping[str, Any]) -> Facts:
    facts = Facts(scene)
    ties = [rule for rule in STATES.values() if rule.link]
    for link in scene.get("links") or ():
        if link.get("status") == "suggested":
            facts.waiting["links"].append(link)
            continue
        for rule in ties:
            if rule.link != link["type"]:
                continue
            subject, other = (link["from"], link["to"]) if rule.subject == "from" else (link["to"], link["from"])
            entry = _Entry(other, None, None, sureness(link.get("confidence")), link=link["id"])
            facts.base.setdefault((rule.states, subject), []).append(entry)
            if rule.both:
                facts.base.setdefault((rule.states, other), []).append(entry.toward(subject))
            if rule.states == "part-of":
                facts.units[link["from"]] = None
    by_id: dict[str, _Entry] = {}
    for claim in scene.get("statements") or ():
        rule_ = STATES.get(str(claim.get("states")))
        about = claim.get("about")
        if rule_ is None or not about:
            continue
        if claim.get("status") == "suggested":
            facts.waiting["statements"].append(claim)
            continue
        when = claim.get("when") or {}
        entry = _Entry(
            claim.get(rule_.target), day_of(when.get("start")), day_of(when.get("end")),
            sureness(claim.get("confidence")), statement=claim["id"], claim=claim,
        )
        by_id[claim["id"]] = entry
        facts.claims[claim["id"]] = claim
        facts.said.setdefault((rule_.states, about), []).append(entry)
        if rule_.both and entry.target:
            facts.said.setdefault((rule_.states, entry.target), []).append(entry.toward(about))
        if rule_.states == "part-of":
            facts.units[about] = None
    for entry in by_id.values():
        assert entry.claim is not None and entry.statement is not None
        for ident in entry.claim.get("contradicts") or ():
            other_entry = by_id.get(ident)
            if other_entry is None:
                continue
            facts.against.setdefault(entry.statement, []).append(other_entry)
            facts.against.setdefault(ident, []).append(entry)
    return facts


def _clashing(facts: Facts, entry: _Entry) -> list[_Entry]:
    """What contradicts a statement, whichever of the two said so."""
    return facts.against.get(entry.statement, []) if entry.statement else []


def _starts_last(entry: _Entry) -> tuple[float, int]:
    """The latest start first, then the surer: a sort key, since a sort is stable."""
    return (-entry.start if entry.start is not None else float("inf"), -entry.confidence)


def _standing(facts: Facts, entries: Iterable[_Entry], day: int) -> list[_Entry]:
    return [
        entry for entry in entries
        if entry.holds(day) and not any(
            other.holds(day) and other.confidence > entry.confidence for other in _clashing(facts, entry)
        )
    ]


def _rival(entry: _Entry, subject: str | None = None) -> dict[str, Any]:
    return {
        "subject": subject if subject is not None else (entry.claim or {}).get("about"),
        "target": entry.target, "statement": entry.statement, "link": entry.link,
        "confidence": entry.confidence,
    }


def held_at(facts: Facts, states: str, subject: str, day: int) -> dict[str, Any] | None:
    """The one answer for a tie a thing has one of, or None when the case says nothing.

    A None ``target`` is an answer too: the case says there is none from that day.
    """
    key = (states, subject)
    held = sorted(reversed(_standing(facts, facts.said.get(key, ()), day)), key=_starts_last)
    if not held:
        held = sorted(
            (entry for entry in facts.base.get(key, ()) if entry.confidence != _RULED_OUT),
            key=lambda entry: -entry.confidence,
        )
    if not held:
        return None
    first, rest = held[0], held[1:]
    clashing = {other.statement for other in _clashing(facts, first)}
    rivals = [
        _rival(entry, subject) for entry in rest
        if entry.target != first.target
        and ((entry.statement is not None and entry.statement in clashing) or entry.start == first.start)
    ]
    # The statements about something else that contradict this one, and that it does not outweigh.
    rivals += [
        _rival(other) for other in _clashing(facts, first)
        if (other.claim or {}).get("about") != (first.claim or {}).get("about")
        and other.holds(day) and other.confidence >= first.confidence
    ]
    return {
        "target": first.target, "since": first.start, "until": first.end,
        "confidence": first.confidence, "statement": first.statement, "link": first.link,
        "disputed": bool(rivals), "rivals": rivals,
    }


def held_all(facts: Facts, states: str, subject: str, day: int) -> list[dict[str, Any]]:
    """Every tie of a kind a thing may have several of, on that day.

    A pair the case dates answers by its dates; one it only ties holds always.
    """
    key = (states, subject)
    claims = facts.said.get(key, [])
    dated = {entry.target for entry in claims}
    out: dict[str | None, _Entry] = {}
    for entry in sorted(_standing(facts, claims, day), key=_starts_last):
        out.setdefault(entry.target, entry)
    for entry in facts.base.get(key, ()):
        if entry.confidence != _RULED_OUT and entry.target not in dated:
            out.setdefault(entry.target, entry)
    rows = []
    for entry in out.values():
        rivals = [
            _rival(other) for other in _clashing(facts, entry)
            if other.holds(day) and other.confidence >= entry.confidence
        ]
        rows.append({
            "target": entry.target, "since": entry.start, "until": entry.end,
            "confidence": entry.confidence, "statement": entry.statement, "link": entry.link,
            "disputed": bool(rivals), "rivals": rivals,
        })
    return rows


def end_at(facts: Facts, subject: str, day: int) -> dict[str, Any] | None:
    """How a unit or a company ended by that day, or None while it lasts: ``held_at`` with
    ``how``, destroyed, merged (``into`` another) or disbanded."""
    at = held_at(facts, "ended", subject, day)
    if at is None:
        return None
    destroyed = facts.claims.get(at["statement"] or "", {}).get("condition") == "destroyed"
    how = "destroyed" if destroyed else "merged" if at["target"] else "disbanded"
    return {**at, "how": how, "into": at["target"]}


def _turns(facts: Facts, entries: Iterable[_Entry]) -> list[int]:
    """The days on which a tie's answer may change, in order."""
    days: set[int] = set()
    for own in entries:
        for entry in (own, *_clashing(facts, own)):
            if entry.confidence == _RULED_OUT:
                continue
            if entry.start is not None:
                days.add(entry.start)
            if entry.end is not None:
                days.add(entry.end + 1)
    return sorted(days)


_NOTHING: dict[str, Any] = {
    "target": None, "since": None, "until": None, "confidence": 0,
    "statement": None, "link": None, "disputed": False, "rivals": [],
}


def history_of(facts: Facts, states: str, subject: str) -> list[dict[str, Any]]:
    """A one-at-a-time tie through time: ``held_at`` with the days it runs ``from`` and
    ``to``, ``from`` None before any date and ``to`` None for what still holds."""
    days = _turns(facts, facts.said.get((states, subject), ()))
    out: list[dict[str, Any]] = []

    def add(start: int | None, at: dict[str, Any] | None) -> None:
        now = {**_NOTHING, **(at or {}), "nothing": at is None, "from": start, "to": None}
        if out:
            last = out[-1]
            if all(last[key] == now[key] for key in ("target", "statement", "link")):
                return
            assert start is not None
            last["to"] = start - 1
        out.append(now)

    add(None, held_at(facts, states, subject, days[0] - 1 if days else 0))
    for day in days:
        add(day, held_at(facts, states, subject, day))
    if len(out) > 1:
        return out[1:] if out[0]["nothing"] else out
    return [entry for entry in out if not entry["nothing"]]


def name_at(facts: Facts, entity_id: str, day: int) -> str:
    """What a thing was called that day: its label, unless a dated name says otherwise."""
    held = held_at(facts, "named", entity_id, day)
    if held and held["target"]:
        return str(held["target"])
    return str(((facts.scene.get("entities") or {}).get(entity_id) or {}).get("label") or "")


def tree_at(facts: Facts, day: int) -> tuple[dict[str, dict[str, Any]], dict[str, list[str]]]:
    """The chain of command that day: ``(parent of each unit, units under each parent)``.

    A unit that would end up above itself is left without a parent and marked ``loop``.
    """
    parent: dict[str, dict[str, Any]] = {}
    for unit in facts.units:
        at = held_at(facts, "part-of", unit, day)
        if at:
            parent[unit] = at
    for unit in list(parent):
        seen = {unit}
        up = parent[unit]["target"]
        while up and up not in seen:
            seen.add(up)
            up = (parent.get(up) or {}).get("target")
        if up == unit:
            parent[unit] = {**parent[unit], "target": None, "loop": True}
    children: dict[str, list[str]] = {}
    for unit, at in parent.items():
        if at["target"]:
            children.setdefault(at["target"], []).append(unit)
    return parent, children


def kit_at(facts: Facts, unit: str, day: int) -> list[dict[str, Any]]:
    """A unit's own equipment that day, by model: what was last seen, what was lost since
    the start. A count is a floor: a loss nobody counted adds one. ``seen`` is None when no
    statement counts it."""
    claims = [entry for entry in facts.said.get(("equipped-with", unit), ()) if entry.begun(day)]
    counted = [
        entry for entry in claims
        if entry.confidence != _RULED_OUT and not any(
            other.begun(day) and other.confidence > entry.confidence for other in _clashing(facts, entry)
        )
    ]
    rows: dict[str, dict[str, Any]] = {}
    for entry in sorted(counted, key=lambda one: float("-inf") if one.start is None else one.start):
        if not entry.target or entry.claim is None:
            continue
        row = rows.setdefault(entry.target, {
            "type": entry.target, "seen": None, "destroyed": 0, "damaged": 0, "abandoned": 0,
            "lost": 0, "statements": [],
        })
        condition, count = entry.claim.get("condition"), entry.claim.get("count")
        if condition in _LOSSES:
            row[condition] += count if count is not None else 1
            if condition != "damaged":
                row["lost"] += count if count is not None else 1
        elif count is not None:
            row["seen"] = count
        row["statements"].append(entry.statement)
    return list(rows.values())


def turns_of(facts: Facts, only: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """Every dated turn the scene holds, in order:
    ``[{day, statement, states, subject, target, ends}]``."""
    wanted = None if only is None else set(only)
    out: list[dict[str, Any]] = []
    for claim in facts.scene.get("statements") or ():
        if claim.get("status") == "suggested" or sureness(claim.get("confidence")) == _RULED_OUT:
            continue
        rule = STATES.get(str(claim.get("states")))
        if rule is None or (wanted is not None and claim.get("about") not in wanted):
            continue
        row = {
            "statement": claim["id"], "states": rule.states, "subject": claim.get("about"),
            "target": claim.get(rule.target),
        }
        when = claim.get("when") or {}
        start, end = day_of(when.get("start")), day_of(when.get("end"))
        if start is not None:
            out.append({"day": start, **row, "ends": False})
        if end is not None and end != start:
            out.append({"day": end + 1, **row, "ends": True})
    return sorted(out, key=lambda turn: turn["day"])
