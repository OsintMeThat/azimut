"""What a wall shows of its case: `POST /walls/scene`, with no day applied.

A wall names a few entities: the cards put on it, the forces at the top of its order of
battle, the people its family trees start from. This module reads the rest from the case in
one answer: the units under those forces with who leads them, where they are based and what
they have, the relatives of those people, the ties and the dated statements between all of
them, and the sources those statements rest on. The browser works out any day from it
(`frontend/src/lib/wall/day.js`), so moving the day asks for nothing more.

A statement is a Claim whose `states` names a tie: `about` one thing, `joins` or `at` the
other end, or a `value`. One that says there is no other end is an answer too, and is kept.
A tie between two people may also say `at` which place it happened: that is no end of it, so it
is given with its couple, and its `at` may name a place the answer does not hold.

**What it reads is bounded by the wall, not by the case.** Each level of a tree is a few reads
over the whole level, never one per unit, and nothing walks the entities the wall is not about.
Past `MAX_ENTITIES` the answer stops and says `truncated`: units first, then who leads them,
their bases and models, and the people of a unit last.

**What is not on the wall still decides.** Somebody with no card may have taken a unit over since,
and a wall that did not know would say the first still leads it. `beyond` holds what the case says
of the things on the wall with those that are not, one step out and apart from the rest: it is
read, never drawn, and never leaves with a wall that is sent.

An id that was merged since is followed (`moved` says to what), and one that was deleted is
left out: a wall naming either still opens.
"""

from __future__ import annotations

import calendar
import re
from bisect import bisect_left
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, TypeVar

from ..workspace import CaseError
from . import graph
from . import statements as statement_engine
from . import links as link_engine
from .echelon import fold
from .temporal import TemporalError, parse_temporal

if TYPE_CHECKING:
    from ..workspace import Case

#: The entities one answer holds. The browser stays smooth well past a wall of 500 units.
MAX_ENTITIES = 3000
#: What a caller may name at once, of each kind.
MAX_ASKED = 5000
#: How many of the things tied to one entity are named at once.
MAX_AROUND = 200
#: The heaviest file of the library a card draws as it is rather than by its thumbnail.
_CREST_BYTES = 1024 * 1024

PART_OF, MEMBER_OF, ASSOCIATED_WITH = link_engine.PART_OF, link_engine.MEMBER_OF, link_engine.ASSOCIATED_WITH
LEADS, BASED_AT, PARENT_OF, PARTNER_OF, NAMED = "leads", "based-at", "parent-of", "partner-of", "named"
#: What a claim says it of, and the other end of what it says.
ABOUT, JOINS, AT = link_engine.ABOUT, "joins", link_engine.AT

#: Attributes the wall never shows and that can run to thousands of points.
_HEAVY = ("footprint", "_retained_fields")
RULED_OUT = link_engine.REFUTED

Ties = dict[str, list[dict[str, Any]]]
_End = TypeVar("_End")


def drawn_types() -> list[str]:
    """The ties a wall draws: what an analyst states about the world, never how a file was made
    nor what a claim is built of."""
    return [entry.type for entry in link_engine.RELATION_TYPES if entry.action == "relation" and entry.manual]


# -- when ------------------------------------------------------------------------------

_DATE = re.compile(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?")


def _civil(raw: str, *, last: bool = False) -> str:
    """The civil day a stated date opens on, or closes on."""
    match = _DATE.match(raw)
    assert match is not None  # `parse_temporal` read it already
    year, month, day = match.groups()
    month = month or ("12" if last else "01")
    day = day or (f"{calendar.monthrange(int(year), int(month))[1]}" if last else "01")
    return date(int(year), int(month), int(day)).isoformat()


def when_of(raw: Any, *, ends: bool = False, moment: bool = False) -> dict[str, Any] | None:
    """A stated date as the wall reads it: the civil day it starts on, and the one it ends on.

    One day holds from then on, so it has no `end`. A month or a year starts on its first day
    and, closing an interval, ends on its last. The days are the ones written, in whatever zone
    they were stated: a wall is read by the day, not by the hour, which stays in `raw`.

    `ends` is said of a tie known only by the day it stopped: it has no `start`, and its `end`
    is the last day of what was written. `moment` is a sighting, which holds on no day after its
    own: "2026-02" is all of February.
    """
    try:
        value = parse_temporal(raw)
        start = None if ends else _civil(value.start.raw)
        last = value.end or (value.start if ends or moment else None)
        end = _civil(last.raw, last=True) if last is not None else None
    except (TemporalError, ValueError):
        return None
    coarse = any(one.precision in ("month", "year") for one in (value.start, value.end) if one is not None)
    return {"raw": value.raw, "start": start, "end": end, "approx": value.approximate or value.uncertain or coarse}


# -- reading ---------------------------------------------------------------------------


def status_of(row: dict[str, Any]) -> str:
    return str((row.get("provenance") or {}).get("status") or "confirmed")


def _by(row: dict[str, Any]) -> Any:
    return (row.get("provenance") or {}).get("by")


@dataclass
class Said:
    """One claim as its connectors build it: what it is about and the other end."""

    entity: dict[str, Any]
    about: list[str] = field(default_factory=list)
    joins: list[str] = field(default_factory=list)
    at: list[str] = field(default_factory=list)

    @property
    def attrs(self) -> dict[str, Any]:
        return self.entity.get("attrs") or {}

    @property
    def states(self) -> str:
        return str(self.attrs.get("states") or "")

    @property
    def filed(self) -> tuple[str, str]:
        return str((self.entity.get("provenance") or {}).get("at") or ""), self.entity["id"]


class Reader:
    """The case's ties and claims, read a level at a time and each only once."""

    def __init__(self, case: Case) -> None:
        self.case = case
        self.links: dict[str, dict[str, Any]] = {}
        self.said: dict[str, Said] = {}
        #: The claims naming each entity read so far.
        self.claims_of: dict[str, set[str]] = {}
        self._asked: set[str] = set()

    def level(self, ids: Iterable[str], types: list[str]) -> list[dict[str, Any]]:
        """The ties of these types touching the ids, and every claim naming one of them.
        An id read once is not read again, so one reader keeps to one list of types."""
        fresh = [ident for ident in dict.fromkeys(ids) if ident not in self._asked]
        self._asked.update(fresh)
        found = self.case.links_touching(fresh, types=[*types, ABOUT, JOINS, AT]) if fresh else []
        claims: list[str] = []
        ties = []
        for link in found:
            if link["type"] in (ABOUT, JOINS, AT):
                self.claims_of.setdefault(link["to"], set()).add(link["from"])
                claims.append(link["from"])
            else:
                self.links[link["id"]] = link
                ties.append(link)
        self.take(claims)
        return ties

    def take(self, claims: Iterable[str]) -> None:
        """Read these claims with their ends, those already read left as they are."""
        ids = [ident for ident in dict.fromkeys(claims) if ident not in self.said]
        for entity in self.case.entities_by_ids(ids):
            if entity["type"] == "claim":
                self.said[entity["id"]] = Said(entity)
        stating = [ident for ident in ids if ident in self.said and self.said[ident].states]
        for link in self.case.links_touching(stating, types=[ABOUT, JOINS, AT]) if stating else []:
            if link["from"] in self.said:
                said = self.said[link["from"]]
                {ABOUT: said.about, JOINS: said.joins, AT: said.at}[link["type"]].append(link["to"])

    def stated(self, ident: str) -> list[Said]:
        """The claims of the wall's own kind naming this entity, in the order they were filed."""
        rows = [self.said[one] for one in self.claims_of.get(ident, ()) if one in self.said and self.said[one].states]
        return sorted(rows, key=lambda said: said.filed)


def counts(link: dict[str, Any]) -> bool:
    return link.get("confidence") != RULED_OUT


def _below(reader: Reader, unit: str, ties: Ties) -> Iterable[str]:
    """The units under one, by a tie or a statement at any date."""
    for link in ties.get(unit, ()):
        if link["type"] == PART_OF and link["to"] == unit and counts(link):
            yield link["from"]
    for said in reader.stated(unit):
        if said.states == PART_OF and unit in said.joins:
            yield from said.about[:1]


def _kin(reader: Reader, person: str, ties: Ties) -> Iterable[str]:
    """The parents, children and partners of one person, by a tie or a statement, and the
    brothers and sisters a tie's own words name."""
    for link in ties.get(person, ()):
        if (link["type"] in (PARENT_OF, PARTNER_OF) or _sibling(link["type"], link.get("nature"))) and counts(link):
            yield link["to"] if link["from"] == person else link["from"]
    for said in reader.stated(person):
        if said.states in (PARENT_OF, PARTNER_OF) or _sibling(said.states, said.attrs.get("value")):
            yield from (one for one in [*said.about[:1], *said.joins[:1]] if one != person)


#: What a tie's own words call a brother or a sister (`lib/wall/familyTree.js` holds the same).
SIBLINGS = frozenset(map(fold, """
  brother brothers sister sisters sibling siblings twin twins halfbrother halfsister
  frere freres soeur soeurs jumeau jumelle jumeaux demifrere demisoeur hermano hermana hermanos hermanas gemelo gemela
  bruder schwester geschwister zwilling halbbruder halbschwester fratello sorella fratelli gemello gemella irmao irma irmaos
  brat siostra broer zus tweeling брат сестра братья сестры близнец брати близнюк اخ اخت شقيق شقيقة شقيقه توام אח אחות
""".split()))
_BY_MARRIAGE = re.compile(r"in[- ]law|beau|belle|cunad|schwag|schwieger|cognat|cunhad|step|stief|сводн")


def sibling_words(words: Any) -> bool:
    """Whether a tie's words say brother or sister, a half one included and one by marriage not."""
    said = re.sub(r"(half|demi)[- ]", r"\1", fold(words).replace("œ", "oe"))
    return not _BY_MARRIAGE.search(said) and not SIBLINGS.isdisjoint(re.findall(r"[^\W\d_]+", said))


def _sibling(tie: str, words: Any) -> bool:
    return tie == ASSOCIATED_WITH and bool(words) and sibling_words(words)


Step = Callable[[Reader, str, Ties], Iterable[str]]


def _walk(reader: Reader, starts: list[str], types: list[str], step: Step, room: int) -> tuple[dict[str, list[str]], bool]:
    """Everything a step reaches from `starts`, level by level: each with what it reached,
    and whether the room ran out."""
    reached: dict[str, list[str]] = {ident: [] for ident in starts[:room]}
    level, cut = list(reached), len(starts) > room
    while level:
        reader.level(level, types)
        ties: Ties = {ident: [] for ident in level}
        for link in reader.links.values():
            for ident in {link["from"], link["to"]} & ties.keys():
                ties[ident].append(link)
        following: list[str] = []
        for ident in level:
            for other in step(reader, ident, ties):
                reached[ident].append(other)
                if other in reached:
                    continue
                if len(reached) >= room:
                    cut = True
                    continue
                reached[other] = []
                following.append(other)
        level = following
    return reached, cut


#: What a reader needs first of what is off the wall, when there is no room for all of it.
_FIRST = {PART_OF: 0, LEADS: 1, "led-by": 1, BASED_AT: 2}
#: What many things share. Who else is at a place, or has a model, is asked of a card put on the
#: wall, not of one an order of battle brought to draw its units with.
_SHARED = ("place", "equipment-type")
#: The ties a thing has one of at a time, by what a statement of them states: the tie, and which
#: end of it that thing is.
_ONE = {entry.states: (entry.link, entry.subject) for entry in statement_engine.STATEMENT_TYPES if entry.one and entry.link and entry.subject}


def _off(case: Case, reader: Reader, near: set[str], present: set[str], room: int) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], list[Said], bool]:
    """What is said of the things on the wall with those that are not: these by id, the ties and
    the claims, and whether there was no room for all of them."""
    links = [link for link in reader.links.values() if _reaches((link["from"], link["to"]), near, present)]
    claims = [said for said in reader.said.values() if said.states and said.about and _reaches(ends_of(said), near, present)]
    wanted: dict[str, None] = {}
    rows = [(link["type"], (link["from"], link["to"])) for link in links] + [(said.states, ends_of(said)) for said in claims]
    for _, ends in sorted(rows, key=lambda row: _FIRST.get(row[0], 3)):
        wanted.update(dict.fromkeys(end for end in ends if end not in present))
    taken = list(wanted)[:max(room, 0)]
    entities = {row["id"]: row for row in case.entities_by_ids(taken)} if taken else {}
    held = present.union(entities)
    return (entities, [link for link in links if held.issuperset((link["from"], link["to"]))],
            sorted((said for said in claims if held.issuperset(ends_of(said))), key=lambda one: one.filed), len(wanted) > len(taken))


def _reaches(ends: tuple[str, ...], near: set[str], present: set[str]) -> bool:
    return not present.issuperset(ends) and not near.isdisjoint(ends)


def _since(case: Case, off: Mapping[str, Any], links: list[dict[str, Any]], claims: list[Said]) -> Reader:
    """What tells whether a unit off the wall is still led by somebody on it, or still under or
    based where the wall says: what else is said of that unit in the same words, and what each
    of these is called. Whoever else that names is not read: it is another, and that is enough."""
    asked = {(said.states, said.about[0]) for said in claims if said.states in _ONE and said.about[0] in off}
    for states, (verb, end) in _ONE.items():
        asked |= {(states, link[end]) for link in links if link["type"] == verb and link[end] in off}
    later = Reader(case)
    # only what is said *of* them: a place they are at may be one of a thousand's
    later.take([link["from"] for link in case.links_touching(list(off), types=[ABOUT]) if link["to"] in off] if off else [])
    had = {said.entity["id"] for said in claims}
    later.said = {ident: said for ident, said in later.said.items() if ident not in had and said.about and _holds(said)
                  and ((said.states, said.about[0]) in asked or said.states == NAMED)}
    subjects = list({ident for _, ident in asked})
    held = {link["id"] for link in links}
    for link in case.links_touching(subjects, types=[verb for verb, _ in _ONE.values()]) if subjects else []:
        if link["id"] not in held and status_of(link) == "confirmed" and counts(link) \
                and any(link["type"] == verb and (states, link[end]) in asked for states, (verb, end) in _ONE.items()):
            later.links[link["id"]] = link
    return later


def _moved(case: Case, ids: list[str]) -> dict[str, str]:
    return {old: str(row["id"]) for old, row in case.entity_redirects(ids).items()} if ids else {}


def sizes(case: Case, walls: dict[str, dict[str, list[str]]]) -> dict[str, dict[str, int]]:
    """How many units and relatives each wall draws, for the list: one walk for all of them."""
    out = {name: {"units": 0, "family": 0} for name in walls}
    kinds: tuple[tuple[str, str, list[str], Step], ...] = (
        ("units", "organization", [PART_OF], _below), ("family", "person", [PARENT_OF, PARTNER_OF, ASSOCIATED_WITH], _kin))
    for key, type_, types, step in kinds:
        wanted = list(dict.fromkeys(ident for asked in walls.values() for ident in asked[key]))
        if not wanted:
            continue
        moved = _moved(case, wanted)
        live = {row["id"] for row in case.entities_by_ids([moved.get(ident, ident) for ident in wanted]) if row["type"] == type_}
        starts = [ident for ident in dict.fromkeys(moved.get(one, one) for one in wanted) if ident in live]
        reached, _ = _walk(Reader(case), starts, types, step, MAX_ENTITIES * 2)
        for name, asked in walls.items():
            seen: set[str] = set()
            stack = [moved.get(ident, ident) for ident in asked[key]]
            while stack:
                ident = stack.pop()
                if ident in seen or ident not in reached:
                    continue
                seen.add(ident)
                stack.extend(reached[ident])
            out[name][key] = len(seen)
    return out


# -- the scene -------------------------------------------------------------------------


def scene(
    case: Case, members: Iterable[str] = (), roots: Iterable[str] = (), family: Iterable[str] = (),
    *, limit: int = MAX_ENTITIES,
) -> dict[str, Any]:
    """Everything a wall shows, with no day applied. The shape is the wall's contract."""
    asked = [list(dict.fromkeys(ids)) for ids in (members, roots, family)]
    moved = _moved(case, [ident for ids in asked for ident in ids])
    members, roots, family = ([moved.get(ident, ident) for ident in ids] for ids in asked)
    entities = {row["id"]: row for row in case.entities_by_ids([*members, *roots, *family])}
    wanted = [ident for ident in dict.fromkeys(members) if ident in entities]
    truncated = len(wanted) > limit
    scope: dict[str, None] = dict.fromkeys(wanted[:limit])
    reader = Reader(case)
    ties = drawn_types()

    def take(ids: Iterable[str]) -> None:
        nonlocal truncated
        for ident in ids:
            if ident in scope:
                continue
            if len(scope) >= limit:
                truncated = True
                return
            scope[ident] = None

    def walked(starts: list[str], step: Step) -> list[str]:
        nonlocal truncated
        reached, cut = _walk(reader, [ident for ident in dict.fromkeys(starts) if ident in entities], ties, step, limit)
        truncated = truncated or cut
        take(reached)
        return list(reached)

    units = walked(list(roots), _below)
    walked(list(family), _kin)
    take(_beside(reader, units))
    # the cards themselves, and whoever the trees brought with them: their own ties and claims
    reader.level(list(scope), ties)

    entities.update({row["id"]: row for row in case.entities_by_ids([ident for ident in scope if ident not in entities])})
    held = [ident for ident in scope if ident in entities]
    present = set(held)
    outside: dict[str, set[str]] = {}

    def beyond(ends: tuple[str, ...]) -> None:
        for ident in present.intersection(ends):
            outside.setdefault(ident, set()).update(other for other in ends if other not in present)

    links: list[dict[str, Any]] = []
    #: How many of the wall's own ties and statements come before one that is not of the wall: of
    #: two as good, the last filed is the one read.
    order: dict[str, int] = {}
    for link in reader.links.values():
        ends: tuple[str, ...] = (link["from"], link["to"])
        order[link["id"]] = len(links)
        if present.issuperset(ends):
            links.append(tie_row(link))
        elif status_of(link) == "confirmed" and counts(link):
            beyond(ends)

    statements = []
    for said in sorted(reader.said.values(), key=lambda one: one.filed):
        if not said.states or not said.about:
            continue
        ends = ends_of(said)
        if present.issuperset(ends):
            statements.append(said)
        elif _holds(said):
            beyond(ends)

    cites, against = rests_on(case, reader)
    shown = {said.entity["id"] for said in statements}
    cited = list(dict.fromkeys(ident for said in statements for ident in cites.get(said.entity["id"], ())))

    put = set(wanted)
    near = {ident for ident in held if ident in put or entities[ident]["type"] not in _SHARED}
    off, off_links, off_said, cut = _off(case, reader, near, present, limit - len(held))
    truncated = truncated or cut
    later = _since(case, off, off_links, off_said)
    later_cites, later_against = rests_on(case, later)
    filed = [said.filed for said in statements]
    said_too = [*off_said, *sorted(later.said.values(), key=lambda one: one.filed)]
    everywhere = shown.union(said.entity["id"] for said in said_too)
    proofs = _proofs(case, reader, held, cites)
    cites, against = {**later_cites, **cites}, {**later_against, **against}
    # one of the wall's own that denies one of these is given again here, saying so
    denying = [said for said in statements if any(one in everywhere and one not in shown for one in against.get(said.entity["id"], ()))]
    off_cited = [ident for ident in dict.fromkeys(ident for said in off_said for ident in cites.get(said.entity["id"], ())) if ident not in cited]

    sources = {row["id"]: row for row in case.entities_by_ids([*cited, *off_cited])}
    pictures = _pictures(case, list({**entities, **off, **sources}.values()))
    return {
        "entities": {ident: _card(entities[ident], pictures.get(ident), proofs.get(ident, 0)) for ident in held},
        "links": links,
        "statements": [statement_row(said, cites, against, shown) for said in statements],
        "sources": {ident: _source(sources[ident], pictures.get(ident)) for ident in cited if ident in sources},
        "outside": {ident: len(others) for ident, others in outside.items()},
        "beyond": {
            "entities": {ident: _card(row, pictures.get(ident), None) for ident, row in off.items()},
            "links": [{**tie_row(link), "after": order.get(link["id"], len(links))} for link in [*off_links, *later.links.values()]],
            "statements": [*(statement_row(said, cites, against, everywhere) for said in denying),
                           *({**statement_row(said, cites, against, everywhere), "after": bisect_left(filed, said.filed)} for said in said_too)],
            "sources": {ident: _source(sources[ident], pictures.get(ident)) for ident in off_cited if ident in sources},
        },
        "moved": moved,
        "truncated": truncated,
    }


def around(case: Case, entity_id: str, *, limit: int = MAX_AROUND) -> dict[str, Any] | None:
    """What one entity is tied to, by a tie or a statement: what `outside` counts, named.
    None when there is no such entity; the claims themselves are not items."""
    ident = _moved(case, [entity_id]).get(entity_id, entity_id)
    if not case.entities_by_ids([ident]):
        return None
    reader = Reader(case)
    others = {other for link in reader.level([ident], drawn_types()) if status_of(link) == "confirmed" and counts(link)
              for other in (link["from"], link["to"])}
    for said in reader.stated(ident):
        if _holds(said) and ident in (ends := ends_of(said)):
            others.update(ends)
    others.discard(ident)
    rows = sorted(case.entities_by_ids(list(others)), key=lambda row: (str(row["label"]).casefold(), row["id"]))
    shown = rows[:limit]
    ids = [row["id"] for row in shown]
    reader.level(ids, drawn_types())
    cites, _ = rests_on(case, reader)
    pictures, proofs = _pictures(case, shown), _proofs(case, reader, ids, cites)
    return {"items": [_card(row, pictures.get(row["id"]), proofs.get(row["id"], 0)) for row in shown],
            "truncated": len(rows) > limit}


def other_end(states: Any, joins: _End, at: _End) -> _End:
    """Which of the two holds a statement's other end. A place is one only of a tie to a place: of
    a wedding it says where it was, and the couple is on the wall whether that place is or not."""
    entry = statement_engine.statement_type(states)
    return at if entry is not None and entry.target == AT else joins


def ends_of(said: Said) -> tuple[str, ...]:
    """What a statement is about, and its other end when it names one."""
    return (*said.about[:1], *other_end(said.states, said.joins, said.at)[:1])


def _holds(said: Said) -> bool:
    return status_of(said.entity) == "confirmed" and said.attrs.get("confidence") != "refuted"


def _beside(reader: Reader, units: list[str]) -> list[str]:
    """What a unit's own drawing needs beside the units: who leads it, its bases, its models,
    the units it was under or merged into outside these forces, where it was seen, and last its
    people."""
    found: dict[str, list[str]] = {"leader": [], "base": [], "model": [], "above": [], "seen": [], "people": []}
    inside = set(units)
    for link in reader.links.values():
        kind, start, end = link["type"], link["from"], link["to"]
        if not counts(link):
            continue
        if kind == LEADS and end in inside:
            found["leader"].append(start)
        elif kind == BASED_AT and start in inside:
            found["base"].append(end)
        elif kind == PART_OF and start in inside:
            found["above"].append(end)
        elif kind == MEMBER_OF and end in inside:
            found["people"].append(start)
    for unit in units:
        for said in reader.stated(unit):
            if unit not in said.about[:1]:
                if said.states == MEMBER_OF:
                    found["people"] += said.about[:1]
            elif said.states == "led-by":
                found["leader"] += said.joins[:1]
            elif said.states == BASED_AT:
                found["base"] += said.at[:1]
            elif said.states == "seen-at":
                found["seen"] += said.at[:1]
            elif said.states == "equipped-with":
                found["model"] += said.joins[:1]
            elif said.states in (PART_OF, "ended"):  # and what it was merged into
                found["above"] += said.joins[:1]
    return list(dict.fromkeys(ident for ids in found.values() for ident in ids))


def rests_on(case: Case, reader: Reader) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """What each claim read cites, and the claims it contradicts."""
    cites: dict[str, list[str]] = {}
    against: dict[str, list[str]] = {}
    for link in case.links_touching(list(reader.said), types=[link_engine.CITES, link_engine.CONTRADICTS]) if reader.said else []:
        if link["from"] in reader.said:
            held = cites if link["type"] == link_engine.CITES else against
            held.setdefault(link["from"], []).append(link["to"])
    return cites, against


def _pictures(case: Case, rows: list[dict[str, Any]]) -> dict[str, str]:
    """The small picture of each entity that has one: its own photo's or its file's. A photo
    whose thumbnail is not made yet answers itself, so a face is never missing, and so does a
    small file of the library that may be a crest: its thumbnail is a JPEG, black behind it."""
    found = graph._previews(case, rows)
    faced = [row["id"] for row in rows if row["type"] not in ("media", "capture")]
    photos = [image for image in case.entity_images_touching(faced) if image["primary"]]
    files = {row["id"]: (row.get("attrs") or {}).get("path")
             for row in case.entities_by_ids([image["media_id"] for image in photos if image["media_id"]])}
    for image in photos:
        path = image["path"] or files.get(image["media_id"])
        if path and (image["entity_id"] not in found or (not image["path"] and _may_be_clear(case, path))):
            found[image["entity_id"]] = path
    return found


def _may_be_clear(case: Case, rel: str) -> bool:
    """Whether a picture of the library may have no ground of its own, and is light enough to be
    drawn as it is."""
    if not rel.casefold().endswith((".png", ".webp", ".gif")):
        return False
    try:
        return case.resolve_inside(rel).stat().st_size <= _CREST_BYTES
    except (CaseError, OSError):
        return False


def _proofs(case: Case, reader: Reader, held: list[str], cites: dict[str, list[str]]) -> dict[str, int]:
    """How many proofs show each entity: tied to it, or cited by a claim that names it."""
    found: dict[str, set[str]] = {}
    inside = set(held)
    for link in case.links_touching(held, end_types=["proof"]):
        if link["type"] in link_engine.CHAIN_TYPES or not counts(link) or status_of(link) != "confirmed":
            continue
        for ident, other in ((link["from"], link["to"]), (link["to"], link["from"])):
            if ident in inside:
                found.setdefault(ident, set()).add(other)
    named = list({ident for targets in cites.values() for ident in targets})
    shows = {row["id"] for row in case.entities_by_ids(named) if row["type"] == "proof"}
    for ident in held:
        for claim in reader.claims_of.get(ident, ()):
            if claim in reader.said and status_of(reader.said[claim].entity) == "confirmed":
                found.setdefault(ident, set()).update(shows.intersection(cites.get(claim, ())))
    return {ident: len(proofs) for ident, proofs in found.items()}


def _point(entity: dict[str, Any]) -> dict[str, float] | None:
    attrs = entity.get("attrs") or {}
    try:
        lat, lon = float(attrs["lat"]), float(attrs["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    return {"lat": lat, "lon": lon} if -90 <= lat <= 90 and -180 <= lon <= 180 else None


def _card(entity: dict[str, Any], picture: str | None, proofs: int | None) -> dict[str, Any]:
    """One entity as its card reads it, `proofs` None where nobody counted them."""
    return {
        "id": entity["id"],
        "type": entity["type"],
        "label": entity["label"],
        "attrs": {key: value for key, value in (entity.get("attrs") or {}).items() if key not in _HEAVY},
        "status": status_of(entity),
        "by": _by(entity),
        "picture": picture,
        "point": _point(entity),
        # a proof's own ties are what it shows, not proofs of it
        "proofs": 0 if entity["type"] == "proof" else proofs,
    }


def tie_row(link: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": link["id"],
        "type": link["type"],
        "from": link["from"],
        "to": link["to"],
        "confidence": link.get("confidence"),
        "nature": link.get("nature"),
        "status": status_of(link),
        "by": _by(link),
    }


def stated_when(attrs: Mapping[str, Any]) -> dict[str, Any] | None:
    """When a claim says it was, as the wall reads it."""
    entry = statement_engine.statement_type(attrs.get("states"))
    when = when_of(attrs.get("when"), ends=bool(attrs.get("ends")), moment=bool(entry and entry.moment))
    if when and entry and entry.moment and when["end"] == when["start"]:
        when["end"] = None
    return when


def statement_row(said: Said, cites: dict[str, list[str]], against: dict[str, list[str]], shown: set[str]) -> dict[str, Any]:
    ident, attrs = said.entity["id"], said.attrs
    return {
        "id": ident,
        "label": said.entity["label"],
        "states": said.states,
        "about": said.about[0],
        "joins": said.joins[0] if said.joins else None,
        "at": said.at[0] if said.at else None,
        "value": attrs.get("value"),
        "when": stated_when(attrs),
        "when_zone": attrs.get("when_zone"),
        "count": attrs.get("count"),
        "condition": attrs.get("condition"),
        "confidence": attrs.get("confidence"),
        "method": attrs.get("method"),
        "verbatim": attrs.get("verbatim"),
        "cites": cites.get(ident, []),
        "contradicts": [one for one in against.get(ident, ()) if one in shown],
        "status": status_of(said.entity),
        "by": _by(said.entity),
    }


def _source(entity: dict[str, Any], picture: str | None) -> dict[str, Any]:
    """What a statement rests on, as its card shows it: who said it, when, what it is worth."""
    attrs = entity.get("attrs") or {}
    return {
        "id": entity["id"],
        "type": entity["type"],
        "label": entity["label"],
        "by": attrs.get("author") or attrs.get("uploader") or attrs.get("publisher"),
        "at": attrs.get("published_at") or attrs.get("when") or attrs.get("year"),
        "reliability": attrs.get("reliability"),
        "url": attrs.get("url") or attrs.get("source_url") or attrs.get("posted_url"),
        "picture": picture,
    }
