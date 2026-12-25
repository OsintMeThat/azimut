"""Who stood where on one day, worked out from what the case says.

The Python half of ``frontend/src/lib/wall/day.js``, for what the server writes by
itself: an export, a figure, a sheet of an order of battle. Its header gives the rules a
day is read by; this follows it function for function, and ``day.fixture.json`` with
``day.scenes.json`` hold the two to one reading (``tests/test_wallday.py``). A rule changes
in both, with its row in the fixture.

It reads a **scene** (``engine/wallscene.py``), never the case. Days are whole numbers,
UTC days since 1970, and what a function answers carries the same keys as the front's.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Any

from .statements import STATEMENT_TYPES, StatementType

_EPOCH = date(1970, 1, 1)
_RATED = {"certain": 3, "probable": 2, "possible": 1, "refuted": -1}
_RULED_OUT = -1
_LOSSES = ("destroyed", "damaged", "abandoned")

#: What each statement keeps where, as ``day.js`` lists it (`STATES`).
STATES = {entry.states: entry for entry in STATEMENT_TYPES}


_DAY = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_HOUR = re.compile(r"T([0-9]{2}:[0-9]{2}(?::[0-9]{2})?)")


def day_of(iso: Any) -> int | None:
    """A ``YYYY-MM-DD`` day as a number, None for anything else, a day no calendar has included."""
    at = _DAY.match(str(iso or ""))
    try:
        return (date(*map(int, at.groups())) - _EPOCH).days if at else None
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
    #: What it is, in the case's words: the statement's `value`, the link's `nature`.
    value: str | None = None
    #: It happened (`StatementType.moment`): it holds between its two days, and on none without one.
    moment: bool = False

    def toward(self, target: str) -> "_Entry":
        """The same tie read from its other end."""
        return replace(self, target=target)

    def holds(self, day: int) -> bool:
        end = self.start if self.moment and self.end is None else self.end
        return self.begun(day) and self.confidence != _RULED_OUT and (end is None or day <= end)

    def begun(self, day: int) -> bool:
        return self.start <= day if self.start is not None else not self.moment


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


def _threaded(own: Sequence[Mapping[str, Any]], far: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The wall's rows with those from beyond it, each in its turn. One of the wall's given again
    takes its own place."""
    ids = {row["id"] for row in own}
    again = {row["id"]: row for row in far if row["id"] in ids}
    rest = sorted((row for row in far if row["id"] not in ids), key=lambda row: int(row["after"]))
    out: list[Mapping[str, Any]] = []
    for at, row in enumerate(own):
        while rest and rest[0]["after"] <= at:
            out.append(rest.pop(0))
        out.append(again.get(row["id"], row))
    return [*out, *rest]


def _words(rule: StatementType, value: Any) -> str | None:
    """What a tie says it is: a kind of place is one of the list, or none."""
    if rule.target == "value" or (rule.kinds and rule.kind(value) is None):
        return None
    return value or None


def read_facts(scene: Mapping[str, Any]) -> Facts:
    """The scene read. What it holds of things not on the wall (``beyond``) decides like the rest,
    for what is said of a thing on it: it adds no unit and nothing that waits."""
    facts = Facts(scene)
    ties = [rule for rule in STATES.values() if rule.link]
    beyond = scene.get("beyond") or {}
    links, statements = (_threaded(scene.get(key) or (), beyond.get(key) or ()) for key in ("links", "statements"))
    own = {row["id"] for key in ("links", "statements") for row in scene.get(key) or ()} if beyond else None
    here = scene.get("entities") or {}

    def drawn(ident: str, row: Mapping[str, Any]) -> bool:
        return own is None or row["id"] in own or ident in here

    for link in links:
        mine = own is None or link["id"] in own
        if link.get("status") == "suggested":
            if mine:
                facts.waiting["links"].append(link)
            continue
        for rule in ties:
            if rule.link != link["type"]:
                continue
            subject, other = (link["from"], link["to"]) if rule.subject == "from" else (link["to"], link["from"])
            entry = _Entry(
                other, None, None, sureness(link.get("confidence")), link=link["id"],
                value=_words(rule, link.get("nature")),
            )
            if drawn(subject, link):
                facts.base.setdefault((rule.states, subject), []).append(entry)
            if rule.both and drawn(other, link):
                facts.base.setdefault((rule.states, other), []).append(entry.toward(subject))
            if rule.states == "part-of" and mine:
                facts.units[link["from"]] = None
    by_id: dict[str, _Entry] = {}
    for claim in statements:
        mine = own is None or claim["id"] in own
        rule_ = STATES.get(str(claim.get("states")))
        about = claim.get("about")
        if rule_ is None or not about:
            continue
        if claim.get("status") == "suggested":
            if mine:
                facts.waiting["statements"].append(claim)
            continue
        when = claim.get("when") or {}
        entry = _Entry(
            claim.get(rule_.target) or None, day_of(when.get("start")), day_of(when.get("end")),
            sureness(claim.get("confidence")), statement=claim["id"], claim=claim,
            value=_words(rule_, claim.get("value")), moment=rule_.moment,
        )
        by_id[claim["id"]] = entry
        facts.claims[claim["id"]] = claim
        if drawn(about, claim):
            facts.said.setdefault((rule_.states, about), []).append(entry)
        if rule_.both and entry.target and drawn(entry.target, claim):
            facts.said.setdefault((rule_.states, entry.target), []).append(entry.toward(about))
        if rule_.states == "part-of" and mine:
            facts.units[about] = None
    for entry in by_id.values():
        assert entry.claim is not None and entry.statement is not None
        for ident in entry.claim.get("contradicts") or ():
            other_entry = by_id.get(ident)
            if other_entry is None or other_entry in facts.against.get(entry.statement, ()):
                continue  # each filed against the other is one quarrel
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


def _denied(entries: Iterable[_Entry]) -> set[str | None]:
    """The other ends whose undated tie these statements put an end to: one ruled out never
    held, and one said to have stopped, with no start, holds until that day and no longer."""
    return {
        entry.target for entry in entries
        if entry.confidence == _RULED_OUT or (entry.start is None and entry.end is not None)
    }


def _lane(states: str, kind: str | None) -> Callable[[_Entry], bool]:
    """Which entries answer together: one kind of place, or everything a tie says. What a
    tie is in words tells no two ties apart."""
    return (lambda entry: entry.value == kind) if STATES[states].kinds else (lambda entry: True)


def _rival(entry: _Entry, subject: str | None = None) -> dict[str, Any]:
    return {
        "subject": subject if subject is not None else (entry.claim or {}).get("about"),
        "target": entry.target, "statement": entry.statement, "link": entry.link,
        "confidence": entry.confidence,
    }


def _answer(entry: _Entry, rivals: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "target": entry.target, "since": entry.start, "until": entry.end, "value": entry.value,
        "confidence": entry.confidence, "statement": entry.statement, "link": entry.link,
        "disputed": bool(rivals), "rivals": rivals,
    }


def _foremost(held: Sequence[_Entry]) -> _Entry | None:
    """The one drawn among those holding, the last to start: what was filed against another
    as sure, of its own day, comes after it."""
    first: _Entry | None = None
    after = held[0] if held else None
    passed: list[_Entry] = []
    while after is not None and after not in passed:
        first = after
        passed.append(first)
        denied = (first.claim or {}).get("contradicts") or ()
        after = next(
            (entry for entry in held
             if entry.start == first.start and entry.confidence == first.confidence and entry.statement in denied),
            None,
        )
    return first


def _one(facts: Facts, states: str, subject: str, day: int, kind: str | None) -> dict[str, Any] | None:
    """The answer of one series: a tie a thing has one of, or one kind of its places."""
    key, mine = (states, subject), _lane(states, kind)
    claims = [entry for entry in facts.said.get(key, ()) if mine(entry)]
    denied = _denied(claims)
    undated = sorted(
        (entry for entry in facts.base.get(key, ())
         if mine(entry) and entry.confidence != _RULED_OUT and entry.target not in denied),
        key=lambda entry: -entry.confidence,
    )
    held = sorted(reversed(_standing(facts, claims, day)), key=_starts_last)
    first = _foremost(held) or next(iter(undated), None)
    if first is None:
        return None
    rest = [entry for entry in (*held, *undated) if entry is not first]
    clashing = {other.statement for other in _clashing(facts, first)}
    rivals = [
        _rival(entry, subject) for entry in rest
        if entry.target != first.target and (
            (entry.statement is not None and entry.statement in clashing)
            or (entry.start == first.start and bool(entry.link) == bool(first.link))
            # A later word that is less sure than what it replaces is drawn, and said to be.
            or 0 < first.confidence < entry.confidence
        )
    ]
    # The statements about something else that contradict this one, and that it does not outweigh.
    rivals += [
        _rival(other) for other in _clashing(facts, first)
        if (other.claim or {}).get("about") != (first.claim or {}).get("about")
        and other.holds(day) and other.confidence >= first.confidence
    ]
    return _answer(first, rivals)


def held_at(facts: Facts, states: str, subject: str, day: int) -> dict[str, Any] | None:
    """The one answer for a tie a thing has one of, or None when the case says nothing.

    A None ``target`` is an answer too: the case says there is none from that day. Somebody
    with a home and a base is answered with the one that started last; :func:`places_at`
    gives both.
    """
    rule = STATES[states]
    lanes = [kind.value for kind in rule.kinds if kind.one] + [None]
    held = [at for kind in lanes if (at := _one(facts, states, subject, day, kind)) is not None]
    return max(held, key=lambda at: float("-inf") if at["since"] is None else at["since"], default=None)


def held_all(
    facts: Facts, states: str, subject: str, day: int, kind: str | None = None
) -> list[dict[str, Any]]:
    """Every tie of a kind a thing may have several of, on that day.

    A pair the case dates answers by its dates; one it only ties holds always. ``kind``
    asks one kind of place alone.
    """
    key, mine = (states, subject), _lane(states, kind) if kind is not None else lambda entry: True
    claims = [entry for entry in facts.said.get(key, []) if mine(entry)]
    dated = {entry.target for entry in claims}
    out: dict[str | None, _Entry] = {}
    for entry in sorted(_standing(facts, claims, day), key=_starts_last):
        out.setdefault(entry.target, entry)
    for entry in facts.base.get(key, ()):
        if mine(entry) and entry.confidence != _RULED_OUT and entry.target not in dated:
            out.setdefault(entry.target, entry)
    return [
        _answer(entry, [
            _rival(other) for other in _clashing(facts, entry)
            if other.holds(day) and other.confidence >= entry.confidence
        ])
        for entry in out.values()
    ]


def places_at(facts: Facts, entity_id: str, day: int) -> list[dict[str, Any]]:
    """Every place somebody is based at that day, each with what it is to them (``value``):
    the home, the base, then the workplaces and the sites, of which they may have several."""
    out: list[dict[str, Any]] = []
    kinds: list[tuple[str | None, bool]] = [(kind.value, kind.one) for kind in STATES["based-at"].kinds]
    for kind, one in sorted([*kinds, (None, True)], key=lambda row: not row[1]):
        if one:
            at = _one(facts, "based-at", entity_id, day, kind)
            out += [at] if at is not None and at["target"] else []
        else:
            out += held_all(facts, "based-at", entity_id, day, kind)
    return out


def sightings_of(facts: Facts, entity_id: str) -> list[dict[str, Any]]:
    """Everywhere it was seen, newest first and the last filed first within an hour, those
    with no day last: what :func:`held_all` answers, with ``day`` and ``raw``, the date as filed.

    Two that contradict each other are rarely of one day, so the surer one wins whatever
    their days, and two as sure as each other are both ``disputed``.
    """
    rows = []
    for entry in reversed(facts.said.get(("seen-at", entity_id), ())):
        if not entry.target:
            continue
        against = [other for other in _clashing(facts, entry) if other.confidence != _RULED_OUT]
        if entry.confidence == _RULED_OUT or any(other.confidence > entry.confidence for other in against):
            continue
        rivals = [_rival(other) for other in against if other.confidence == entry.confidence]
        raw = str(((entry.claim or {}).get("when") or {}).get("raw") or "")
        rows.append({**_answer(entry, rivals), "day": entry.start, "raw": raw})

    def moment(row: Mapping[str, Any]) -> tuple[float, str]:
        hour = _HOUR.search(row["raw"])
        return (float("-inf") if row["day"] is None else row["day"], hour[1] if hour else "")

    return sorted(rows, key=moment, reverse=True)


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
            last = entry.start if entry.moment and entry.end is None else entry.end
            if last is not None:
                days.add(last + 1)
    return sorted(days)


_NOTHING: dict[str, Any] = {
    "target": None, "since": None, "until": None, "value": None, "confidence": 0,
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
    """What a thing was called that day: its label, unless a dated name says otherwise. Nothing
    for one that is not on the wall."""
    entity = (facts.scene.get("entities") or {}).get(entity_id)
    if entity is None:
        return ""
    held = held_at(facts, "named", entity_id, day)
    return str((held or {}).get("target") or entity.get("label") or "")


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
    """A unit's own equipment that day, by model: what was last ``seen``, on which day
    (``seenOn``), and what was lost in all. ``seen`` is None when no statement counts it.

    ``since`` holds the losses that came after that count, all of them when nothing was
    counted: what was counted after a loss was not among the lost. A count is a floor: a
    loss nobody counted adds one.
    """
    def loss_of(entry: _Entry) -> str:
        condition = str((entry.claim or {}).get("condition") or "")
        return condition if condition in _LOSSES else ""

    claims = [entry for entry in facts.said.get(("equipped-with", unit), ()) if entry.begun(day)]
    counted = [
        entry for entry in claims
        if entry.confidence != _RULED_OUT and not any(
            other.begun(day) and other.confidence > entry.confidence for other in _clashing(facts, entry)
        )
    ]
    rows: dict[str, dict[str, Any]] = {}
    # Of one day, the count is what stood that morning.
    for entry in sorted(counted, key=lambda one: (float("-inf") if one.start is None else one.start, bool(loss_of(one)))):
        if not entry.target or entry.claim is None:
            continue
        row = rows.setdefault(entry.target, {
            "type": entry.target, "seen": None, "seenOn": None, **_no_loss(),
            "since": _no_loss(), "statements": [],
        })
        condition, count = loss_of(entry), entry.claim.get("count")
        if condition:
            for tally in (row, row["since"]):
                tally[condition] += 1 if count is None else count
                if condition != "damaged":
                    tally["lost"] += 1 if count is None else count
        elif count is not None:
            row.update(seen=count, seenOn=entry.start, since=_no_loss())
        row["statements"].append(entry.statement)
    return list(rows.values())


def _no_loss() -> dict[str, int]:
    return {"destroyed": 0, "damaged": 0, "abandoned": 0, "lost": 0}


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
            "target": claim.get(rule.target) or None,
        }
        when = claim.get("when") or {}
        start, end = day_of(when.get("start")), day_of(when.get("end"))
        if start is not None:
            out.append({"day": start, **row, "ends": False})
        if end is not None and end != start and not rule.moment:
            out.append({"day": end + 1, **row, "ends": True})
    return sorted(out, key=lambda turn: turn["day"])
