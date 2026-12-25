"""An end for what a file would say still holds, where the case knows it does not.

A thing has one leader, one command, one base at a time: the newer answer ends the older, and
nobody writes that end down. When the newer one stays (its card is not on the wall, or is kept
back), the file would hold the first leader alone, leading with no end. So the older statement
leaves with its end, the day before the newer one began, as closely as that day is known, and
nothing says who came after. The case's own statement is not touched.

An older answer the case comes back to, after somebody stood in, keeps its days: the file then
only leaves its table without an answer on the days of the one it does not name (`elsewhere`).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from . import wallday, wallscene
from .statements import StatementType

if TYPE_CHECKING:
    from .wallexchange import Parcel


def settle(parcel: Parcel, shown: Mapping[str, Any], ties: Mapping[str, dict[str, Any]]) -> None:
    """Give what leaves the ends the case knows. `ties` is the undated ties sent, by their id."""
    facts, today = wallday.read_facts(shown), parcel.on()
    said = {one["id"]: one for one in parcel.statements}
    for states, subject in dict.fromkeys((*facts.said, *facts.base)):
        rule = wallday.STATES[states]
        if not rule.one or subject not in parcel.things:
            continue
        for kind in (*(one.value for one in rule.kinds if one.one), None):
            _series(parcel, facts, rule, subject, kind, said, ties, today)


def _of(answer: Any) -> str:
    """What an answer rests on: its statement, or its tie."""
    return str(answer["statement"] or answer["link"]) if isinstance(answer, Mapping) else str(answer.statement or answer.link)


def _series(parcel: Parcel, facts: wallday.Facts, rule: StatementType, subject: str, kind: str | None,
            said: Mapping[str, dict[str, Any]], ties: Mapping[str, dict[str, Any]], today: int) -> None:
    """One question a thing has one answer to at a time, read through all its days."""
    of_kind = wallday._lane(rule.states, kind)
    dated = [one for one in facts.said.get((rule.states, subject), ()) if of_kind(one)]
    held = [*dated, *(one for one in facts.base.get((rule.states, subject), ()) if of_kind(one))]
    sent = {ident for one in held if (ident := _of(one)) in said or ident in ties}
    if len(sent) == len(held):
        return  # all of it leaves, and says so by itself
    now = wallday._one(facts, rule.states, subject, today, kind)
    if now is not None and now["target"] and _of(now) not in sent:
        parcel.elsewhere.add((rule.states, subject))
    days = wallday._turns(facts, dated)
    if not sent or not days:
        return
    answers = [wallday._one(facts, rule.states, subject, day, kind) for day in (days[0] - 1, *days)]
    by_day = [_of(one) if one else "" for one in answers]
    for one in held:
        ident = _of(one)
        if ident not in sent or one.confidence == -1:
            continue
        # the first day it no longer answers for good, or that something it was never weighed against began
        stood = max((at for at, answer in enumerate(by_day) if answer == ident), default=None)
        later = [at for at in range(1, len(by_day)) if by_day[at] and by_day[at] not in sent and one.holds(days[at - 1])
                 and (one.start is None or one.start < days[at - 1]) and at > (stood or 0)]
        if not later:
            continue
        at = later[0] if stood is None else stood + 1
        newer = answers[at]
        if newer is not None and one.holds(days[at - 1]):
            _end(parcel, rule, subject, one, _eve(facts, newer, days[at - 1]), days[at - 1] - 1, said, ties)


def _eve(facts: wallday.Facts, newer: Mapping[str, Any], day: int) -> str:
    """The day before a newer answer began, said as closely as that one is: before "2026-02", "2026-01"."""
    before = wallday.iso_of(day - 1)
    raw = str(((facts.claims.get(newer["statement"] or "") or {}).get("when") or {}).get("raw") or "").partition("/")[0]
    found = re.fullmatch(r"(\d{4}(?:-\d\d){0,2})([~?%]?)", raw)
    if found is None or newer["since"] != day:
        return before
    return before[:len(found[1])] + found[2]


def _end(parcel: Parcel, rule: StatementType, subject: str, one: Any, eve: str, last: int,
         said: Mapping[str, dict[str, Any]], ties: Mapping[str, dict[str, Any]]) -> None:
    """Write the end on what leaves: on the statement, or, for an undated tie, as the day it stopped."""
    if one.statement:
        mine = said[one.statement]
        start = str(mine["when"] or "").partition("/")[0]
        day = wallday.iso_of(last)
        for when, stopped in [(f"{start}/{eve}", None), (f"{start}/{day}", None), (f"{start[:10]}/{day}", None)] if start else [(eve, True)]:
            read = wallscene.when_of(when, ends=bool(stopped))
            if read is not None and read["end"] == day and (not stopped or rule.stopped):
                mine.update(when=when, ends=stopped)
                parcel.closed.add(mine["id"])
                return
        return
    tie = ties[one.link]
    if parcel.add_statement(rule.states, subject, one.target, value=tie["nature"], when=eve, ends=True, confidence=_WORDS.get(tie["confidence"])):
        parcel.ties.remove(tie)
        parcel.closed.add(parcel.statements[-1]["id"])


#: A tie's sureness as a statement says it.
_WORDS = {number: word for word, number in wallday._RATED.items()}
