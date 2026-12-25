"""What a wall sent to somebody keeps back, and what would give it away.

A file that has left cannot be called back. So the numbers that single somebody out (phones,
plates, accounts), the places people live and the names of those who told something stay in the
case unless the sender lets them out, each by its own switch, in every format: this is asked
before a parcel is filled, and a format only ever writes a parcel.

**A thing kept back takes its traces with it.** A quote holding the phone's number, a note naming
the street, a source titled after the account or the photo of the car would say what the card no
longer does. Each such words or picture is left out whole, never blanked in the middle, and
counted. What counts as one is decided in `wallhidden`, for a picture of the wall too: every phone,
plate, account and home of the case, since a quote on the wall may name one that is not on it, and
anything written like a phone number, an e-mail address or a bank account, known here or not.

**A witness is numbered**, "Witness 1", so that a reader still counts how many people a statement
rests on. Somebody with a card of their own keeps it: what stays is that they are who told it, in
the words of what cites them. Of anybody else, the name is looked for everywhere, in the wall's
title and on every card, and a photo of them stays. That is everybody the case cites, since what
rests on them may stay home and a title still name them.

**A birth date is a day like another**, so it is also what a parent was told by, a first name's
date and "born on 8 July" in a quote.

It errs towards keeping: a person said to be based somewhere, with no word on whether they live or
work there, counts as at home.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import wallhidden
from .wallhidden import NUMBERED, NUMBERS, Homes, Span, Traces

if TYPE_CHECKING:
    from ..workspace import Case


@dataclass(frozen=True)
class Keep:
    """What the sender keeps back."""

    sources: bool = False
    witnesses: bool = True
    notes: bool = True
    births: bool = True
    identifiers: bool = True
    homes: bool = True


@dataclass
class Withheld:
    """What stays in the case, and how it is recognised in what leaves."""

    #: The cards left out whole.
    cards: set[str] = field(default_factory=set)
    #: The cards whose picture shows it, though the card itself leaves.
    unpictured: set[str] = field(default_factory=set)
    #: Every home of the case, on the wall or not, and what says who lives there.
    homes: Homes = field(default_factory=Homes)
    #: The people cited as a source, by what each is called instead.
    witnesses: dict[str, str] = field(default_factory=dict)
    #: When each of the living was born.
    births: dict[str, list[Span]] = field(default_factory=dict)
    #: What was kept back, by the words it is said in: fed as the parcel is filled.
    left: Counter[str] = field(default_factory=Counter)
    #: What no words of the file may hold.
    traces: Traces = field(default_factory=Traces)
    #: Each part of the name of a witness the file has no card of, which a card may bear too.
    _absent: Traces = field(default_factory=Traces)
    #: What each witness may be called in what they told.
    _called: dict[str, Traces] = field(default_factory=dict)
    _unnamed: Counter[str] = field(default_factory=Counter)

    def tells(self, words: Any, cited: Iterable[str] = ()) -> bool:
        """Whether a text holds something kept back. `cited` is what the statement it belongs to
        rests on: its words may not name who told it, card or not."""
        return any(one.tells(words) for one in (self.traces, self._absent, *(self._called[ident] for ident in cited if ident in self._called)))

    def born(self, ident: str | None, when: Any) -> bool:
        """Whether a date is the one somebody living was born on, or the month or year of it."""
        told = self.births.get(ident or "")
        span = wallhidden.opens(when) if told else None
        return span is not None and any(span[0] <= last and first <= span[1] for first, last in told or ())

    # -- what is asked as the parcel is filled

    def words(self, value: Any, cited: Iterable[str] = ()) -> Any:
        """A text as it may leave: itself, or nothing."""
        if not self.tells(value, cited):
            return value
        self.left["words that would give one away"] += 1
        return ""

    def label(self, name: str, kind: str) -> str:
        """A name as it may leave: itself, or what kind of thing it is, numbered."""
        if not self.traces.tells(name):
            return name
        self.left["names that would give one away"] += 1
        self._unnamed[kind] += 1
        return f"{kind} {self._unnamed[kind]}"

    def attrs(self, type_: str, given: Mapping[str, Any]) -> dict[str, Any]:
        """A form's fields as they may leave."""
        kept = dict(given)
        for key in NUMBERS.get(type_, ()) if self.traces.numbers else ():
            if kept.pop(key, None):
                self.left["phones, plates and account numbers"] += 1
        return {key: self.words(value) if isinstance(value, str) else value for key, value in kept.items()}


def withheld(case: Case, keep: Keep, shown: Mapping[str, Any]) -> Withheld:
    """What of a wall's scene stays, read once over the case."""
    out = Withheld()
    cards = shown["entities"]
    secret: set[str] = set()
    if keep.identifiers:
        secret |= wallhidden.numbers(case, out.traces)
        numbered = {ident for ident, card in cards.items() if card["type"] in NUMBERED}
        out.cards |= numbered
        out.left["phones, plates and account numbers"] += len(numbered)
        # the photo of a car shows its plate
        out.unpictured |= (secret & set(cards)) | {ident for ident, card in cards.items() if out.traces.tells(card["label"])}
        secret |= numbered
    if keep.homes:
        out.homes = wallhidden.lived_in(case, out.traces)
        lived = out.homes.places & set(cards)
        out.cards |= lived
        out.left["homes"] += len(lived)
        secret |= out.homes.places
    if keep.witnesses:
        secret |= _unheard(case, out, cards)
    titled = wallhidden.titled(cards.values(), out.tells)
    if keep.births:
        out.births = wallhidden.births(case, out.traces, shown)
    faces = wallhidden.faces(case, cards, wallhidden.pictures_of(case, secret, out.homes.ties) | titled) - out.cards
    showing = {ident for ident in faces if cards[ident]["type"] in wallhidden.PICTURES}
    out.cards |= showing
    out.left["photos that would show one"] += len(showing)
    out.unpictured |= faces - showing
    return out


def _unheard(case: Case, out: Withheld, cards: Mapping[str, Mapping[str, Any]]) -> set[str]:
    """Look for the names of everybody the case cites. Answers those with no card in the file: the
    name of one who has a card is on it already."""
    told = wallhidden.tellers(case)
    later = wallhidden.later_names(case, told)
    on = {ident: card for ident, card in cards.items() if card["type"] == "person" and card["status"] == "confirmed"}
    # a surname alone may be that of somebody on the wall
    theirs = {word for card in on.values() for word in wallhidden.words_of(card["label"])}
    for row in case.entities_by_ids(told):
        names = wallhidden.names_of(row, later)
        out._called[row["id"]] = Traces()
        out._called[row["id"]].called(names)
        if row["id"] not in on:
            out.traces.called(names, parts=False)
            out._absent.called(names, but=theirs)
    return set(told) - set(on)


def number_witnesses(out: Withheld, told: Iterable[str]) -> None:
    """Number the people the statements that leave were told by, in the order they come."""
    for ident in told:
        out.witnesses[ident] = f"Witness {len(out.witnesses) + 1}"
    out.left["names of witnesses"] += len(out.witnesses)
