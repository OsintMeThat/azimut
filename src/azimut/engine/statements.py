"""What a Claim may state between two things, so a day can be read from it.

A tie with no date is a relation (``engine/links.py``). The same tie with a date, a
source or a count is a Claim whose ``states`` names it: *3rd Battalion is part of 41st
Brigade, from 14 March, says this video*. No verb carries a date (ONTOLOGY §3), and
this is how a dated one is held instead: the Claim is ``about`` the battalion and
``joins`` the brigade, and everything a Claim already has says when and why.

One registry, read by the claim routes, by a change of type, a merge and a delete, and
served to the front (``GET /api/cases/statement-types``). ``frontend/src/lib/wall/
day.js`` keeps the half a day is read with, and ``tests/test_wallday.py`` holds the two
together.

**A missing other end is an answer**, where a thing has one at a time: *no known leader
from that day*. Anywhere else it is a mistake, and refused. So a statement never loses
an end by accident: it leaves with either of the two things it ties, as a relation does
(``links.plan_delete_many``), and an end is changed by restating it, never by taking the
connector off.

**Its words write themselves.** A tie filed with no sentence of its own is given the one
its fields make (:func:`reading`), and that sentence follows them: a name corrected
anywhere is corrected in it (``store/sentences.py``). One somebody typed is theirs.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..workspace import CaseError
from . import entities
from . import links as link_engine

if TYPE_CHECKING:
    from ..repository import CaseRepository

#: The Claim fields: the tie, its own words (a new name, a kind of place, what somebody
#: does there), and whether the date is the day it stopped.
STATES = "states"
VALUE = "value"
ENDS = "ends"

#: Longest a Claim's sentence may be, typed or written here.
MAX_SENTENCE = 300

#: The one that says how a thing finished, and the only condition it may carry.
ENDED = "ended"
DESTROYED = "destroyed"

_ACTORS = entities.types_in(entities.ACTOR)
_ORGANIZATION = frozenset({"organization"})
_PERSON = frozenset({"person"})


@dataclass(frozen=True)
class PlaceKind:
    """What a place is to whoever is based there: the ``value`` that says so, and how it
    reads. ``one`` when they have one at a time, so a later home replaces the home and
    leaves the base, while somebody works in several places until it is said they left."""

    value: str
    label: str
    stopped: str
    about: frozenset[str]
    none: str = ""

    @property
    def one(self) -> bool:
        return bool(self.none)


@dataclass(frozen=True)
class StatementType:
    """One tie a Claim may state.

    ``label`` completes *"<subject> … <other end>"*. ``target`` is where the other end
    is kept: the ``joins`` or ``at`` connector, or the ``value`` field. ``to`` is the
    types it may be, empty for a value.

    ``one`` is whether a thing has one at a time, so a later statement replaces an
    earlier one, and only then does ``none`` say how it reads with no other end.

    ``link`` is the relation saying the same with no date, and ``subject`` which of its
    ends the Claim's subject is. ``both`` when the tie reads the same from either end.

    ``name`` is what a picker calls it, where the sentence does not name it, and
    ``inverse`` how it reads from its other end, where no ``link`` says it.

    ``stopped`` is how it reads on the day it stopped, for a Claim that ``ends`` it: what
    has no such day has none. ``words`` is whether ``value`` says what the tie is, in the
    analyst's words (*accountant*, *brother*, *60 %*); ``kinds`` closes that list instead.
    ``moment`` is for what holds on its own day alone: somewhere it was seen.
    """

    states: str
    label: str
    hint: str
    about: frozenset[str]
    target: str
    to: frozenset[str] = frozenset()
    one: bool = False
    none: str = ""
    link: str | None = None
    subject: str | None = None
    both: bool = False
    name: str = ""
    inverse: str = ""
    stopped: str = ""
    words: bool = False
    kinds: tuple[PlaceKind, ...] = ()
    moment: bool = False

    @property
    def called(self) -> str:
        return self.name or self.label

    def kind(self, value: Any) -> PlaceKind | None:
        return next((kind for kind in self.kinds if kind.value == value), None)

    def is_one(self, value: Any = "") -> bool:
        """Whether a thing has one of these at a time, for this kind of place."""
        kind = self.kind(value)
        return kind.one if kind else self.one


def _of(verb: str, end: str) -> frozenset[str]:
    """The types a relation takes at one end: a dated tie joins what the undated one does."""
    spec = link_engine.relation_type(verb)
    assert spec is not None
    return spec.from_types if end == "from" else spec.to_types


#: The kinds of place, worded as the undated link's (`links.PLACE_KINDS`) are.
_STOPPED = {"home": "stopped living at", "work": "stopped working at", "site": "left its site at"}
_PLACES = tuple(
    PlaceKind(value, label, _STOPPED[value], about, none="has no known home" if value == "home" else "")
    for value, label, about in link_engine.PLACE_KINDS
)


#: In the order a picker offers them.
STATEMENT_TYPES: tuple[StatementType, ...] = (
    StatementType(
        "part-of", "is part of", "the unit or company it sits inside, from that day",
        about=_ORGANIZATION, target="joins", to=_ORGANIZATION,
        one=True, none="is under no known organization", stopped="stopped being part of",
        link=link_engine.PART_OF, subject="from",
    ),
    StatementType(
        "led-by", "is led by", "who commands or runs it, from that day",
        about=_ORGANIZATION, target="joins", to=_PERSON,
        one=True, none="has no known leader", stopped="stopped being led by", words=True,
        link=link_engine.LEADS, subject="to",
    ),
    StatementType(
        "based-at", "is based at", "its barracks, office, home or yard, from that day",
        about=_of(link_engine.BASED_AT, "from"), target="at", to=_of(link_engine.BASED_AT, "to"),
        one=True, none="has no known base", stopped="stopped being based at", kinds=_PLACES,
        link=link_engine.BASED_AT, subject="from",
    ),
    # One sighting, which says nothing of the day after: the only tie that never holds on.
    StatementType(
        "seen-at", "was seen at", "one sighting: that day or that hour, and no other",
        about=_ACTORS | entities.types_in(entities.ASSET), target="at", to=_of(link_engine.BASED_AT, "to"),
        inverse="has a sighting of", moment=True,
    ),
    StatementType(
        "named", "is called", "a new name, from that day",
        about=_ACTORS, target="value", one=True,
    ),
    # What became of it, which being under nobody does not say: a unit taken out of its
    # brigade still fights, and one disbanded was not destroyed.
    StatementType(
        ENDED, "was merged into", "disbanded, destroyed or merged into another, that day",
        about=_ORGANIZATION, target="joins", to=_ORGANIZATION,
        one=True, none="was disbanded", name="ended", inverse="took in",
    ),
    StatementType(
        "member-of", "is a member of", "it belongs there, among others",
        about=_ACTORS, target="joins", to=_ORGANIZATION,
        stopped="stopped being a member of", words=True,
        link=link_engine.MEMBER_OF, subject="from",
    ),
    StatementType(
        "parent-of", "is a parent of", "one line of the family tree",
        about=_PERSON, target="joins", to=_PERSON, stopped="stopped being a parent of",
        link=link_engine.PARENT_OF, subject="from",
    ),
    StatementType(
        "partner-of", "is the partner of", "a couple, married or not",
        about=_PERSON, target="joins", to=_PERSON,
        stopped="stopped being the partner of", words=True,
        link=link_engine.PARTNER_OF, subject="from", both=True,
    ),
    StatementType(
        "associated-with", "is associated with", "a tie of any other kind between two of them",
        about=_ACTORS, target="joins", to=_ACTORS,
        stopped="stopped being associated with", words=True,
        link=link_engine.ASSOCIATED_WITH, subject="from", both=True,
    ),
    StatementType(
        "owns", "owns", "ownership rather than use",
        about=_ACTORS, target="joins", to=_of(link_engine.OWNS, "to"),
        stopped="stopped owning", words=True,
        link=link_engine.OWNS, subject="from",
    ),
    StatementType(
        "uses", "uses", "drives, runs or carries it, whoever owns it",
        about=_ACTORS, target="joins", to=_of(link_engine.USES, "to"),
        stopped="stopped using", words=True,
        link=link_engine.USES, subject="from",
    ),
    StatementType(
        "equipped-with", "is equipped with", "a model it was seen with, or lost",
        about=_ORGANIZATION, target="joins", to=entities.types_in(entities.CLASS), inverse="equips",
    ),
)

_BY_STATES = {entry.states: entry for entry in STATEMENT_TYPES}

#: What a count on the statement counts: the model, never the unit holding it.
COUNTS_ITS_OTHER_END = frozenset({"equipped-with"})


def statement_type(states: Any) -> StatementType | None:
    """The registry entry for what a Claim states, or None when it states no tie."""
    return _BY_STATES.get(states) if isinstance(states, str) else None


def stated_by(entity: Mapping[str, Any] | None) -> StatementType | None:
    """The tie this entity states, when it is a Claim that states one."""
    if not entity or entity.get("type") != "claim":
        return None
    return statement_type((entity.get("attrs") or {}).get(STATES))


#: Words of a tie that already lead to its other end, "brother of", and those that are a verb, "works with".
_LEADING_ON = re.compile(r"\s(?:of|to|with|by|for|at|in|from|near)$", re.IGNORECASE)
_A_VERB = re.compile(r"[^\W\d_]+(?<!s)s(?:$|\s(?!of\b))", re.IGNORECASE)
#: Where one word alone is taken for a verb, "knows", and those of them that are not.
_ONE_WORD = frozenset({link_engine.ASSOCIATED_WITH, "led-by", link_engine.USES})
_PLURAL = re.compile(
    r"(?:friends|cousins|colleagues|partners|associates|siblings|brothers|sisters|twins|neighbou?rs|rivals"
    r"|lovers|relatives|allies|enemies|acquaintances|contacts|[^\W\d_]*mates|sweethearts|spouses|exes)$",
    re.IGNORECASE,
)


def _own_reading(states: str, subject: str, other: str, value: str) -> str:
    """A tie in the words somebody typed for it, or ``""`` when they do not lead to a name.

    "Radko Vescar, brother of Oren Falk", "Ilen Corin knows Oren Falk". Who leads is named
    before what is led. The front has the same in ``lib/wall/words.js`` (`ownReading`).
    """
    verb = bool(_A_VERB.match(value)) and not _PLURAL.match(value)
    alone = verb and states in _ONE_WORD and " " not in value
    if not (_LEADING_ON.search(value) or alone):
        return ""
    first, last = (other, subject) if states == "led-by" else (subject, other)
    return f"{first}{'' if verb else ','} {value} {last}"


#: What became of a model it was seen with, around how many.
_LOST = {"destroyed": "lost {}", "damaged": "had {} damaged", "abandoned": "abandoned {}"}


def reading(
    entry: StatementType, subject: str, other: str, condition: str = "", *,
    value: str = "", count: int | None = None, ends: bool = False,
) -> str:
    """The statement as a sentence, in the words every surface uses.

    ``frontend/src/lib/relations.svelte.js`` writes the same one while a form is filled
    (`statementReading`), held to these by ``statementReading.fixture.json``.
    """
    if entry.states == ENDED and condition == DESTROYED:
        return f"{subject} was destroyed"
    if entry.states in COUNTS_ITS_OTHER_END and other:
        what = f"{count} × {other}" if count else other
        return f"{subject} {_LOST.get(condition, 'is equipped with {}').format(what)}"
    form: StatementType | PlaceKind = entry.kind(value) or entry
    if not other:
        return f"{subject} {form.none or form.label}"
    own = _own_reading(entry.states, subject, other, value) if entry.words and not ends else ""
    if own:
        return own
    words = f", {value}" if entry.words and value else ""
    return f"{subject} {form.stopped if ends and form.stopped else form.label} {other}{words}"


def sentence(attrs: Mapping[str, Any], ends: Mapping[str, Sequence[Mapping[str, Any]]]) -> str:
    """The sentence a Claim's fields and its two ends make, or ``""`` when it states no tie.

    ``ends`` as :func:`check` takes it, each entity with its ``label``.
    """
    entry = statement_type(attrs.get(STATES))
    about = ends.get("about") or ()
    if entry is None or not about:
        return ""
    value = str(attrs.get(VALUE) or "").strip()
    held = () if entry.target == "value" else ends.get(entry.target) or ()
    other = value if entry.target == "value" else str(held[0]["label"]) if held else ""
    count = attrs.get("count")
    return reading(
        entry, str(about[0]["label"]), other, str(attrs.get("condition") or ""),
        value=value, count=int(count) if count else None, ends=bool(attrs.get(ENDS)),
    )[:MAX_SENTENCE]


# -- what may be stated -------------------------------------------------------


def check(attrs: Mapping[str, Any], ends: Mapping[str, Sequence[Mapping[str, Any]]]) -> None:
    """Refuse a statement whose ends do not fit, in a sentence saying what does.

    ``ends`` holds the entities each connector names: ``about``, ``joins`` and ``at``,
    each entity with its ``type``, ``label`` and ``id``. A Claim that states no tie is
    any other Claim, and only refused for holding a field or an end that would then mean
    nothing.
    """
    about = list(ends.get("about") or ())
    joins = list(ends.get("joins") or ())
    places = list(ends.get("at") or ())
    value = str(attrs.get(VALUE) or "").strip()
    states = attrs.get(STATES)
    if states in (None, ""):
        if joins:
            raise CaseError(
                "say what the claim states between its two ends, or name the other one"
                " among its subjects"
            )
        if value or attrs.get(ENDS):
            raise CaseError("say what the claim states: those words are of a tie between two things")
        return
    entry = statement_type(states)
    if entry is None:
        raise CaseError(f"'{states}' is not something a claim can state")
    said = f"“{entry.called}”"
    if len(about) != 1:
        raise CaseError(
            f"a claim that states {said} is about one {_named(entry.about)}, and this one names"
            f" {'none' if not about else len(about)}"
        )
    subject = about[0]
    if subject.get("type") not in entry.about:
        if entry.states == ENDED and subject.get("type") in _PERSON:
            raise CaseError("a person does not end: the day goes in their “Died” field")
        raise CaseError(f"{said} is said of {_one_of(entry.about)}, and {_is(subject)}")

    if entry.states == ENDED and attrs.get("condition") not in (None, "", DESTROYED):
        raise CaseError(f"{said} says it was destroyed, or gives no condition")
    _check_words(entry, value, subject)
    if entry.target != "joins" and joins:
        kept = "its place" if entry.target == "at" else "the new name"
        raise CaseError(f"the other end of {said} is {kept}, not a second subject")
    held = joins if entry.target == "joins" else places
    if attrs.get(ENDS):
        _check_ends(entry, attrs.get("when"), bool(held))
    if entry.target == "value":
        if not value:
            raise CaseError("say the new name the claim gives")
        return
    if not held:
        if entry.is_one(value):
            return  # there is none from that day, which is a finding
        kind = entry.kind(value)
        raise CaseError(f"{f'“{kind.label}”' if kind else said} needs its other end, {_one_of(entry.to)}")
    if len(held) > 1:
        raise CaseError(f"{said} has one other end, and this claim names {len(held)}")
    other = held[0]
    if other.get("type") not in entry.to:
        raise CaseError(f"{said} ends at {_one_of(entry.to)}, and {_is(other)}")
    if other.get("id") and other.get("id") == subject.get("id"):
        raise CaseError("a claim cannot tie a thing to itself")


def _check_words(entry: StatementType, value: str, subject: Mapping[str, Any]) -> None:
    """What ``value`` may hold beside this tie: a name, a kind of place, its own words."""
    if entry.target == "value" or not value:
        return
    if entry.kinds:
        link_engine.check_kind(link_engine.PLACE_KINDS, value, subject)
    elif not entry.words:
        raise CaseError(f"“{entry.called}” takes no words of its own")
    elif len(value) > link_engine.MAX_QUALIFIER:
        raise CaseError(f"what the tie is takes at most {link_engine.MAX_QUALIFIER} characters")


def _check_ends(entry: StatementType, when: Any, other: bool) -> None:
    """A tie said to have stopped names what stopped, and the one day it did."""
    if not entry.stopped:
        raise CaseError(f"“{entry.called}” is not something that stops")
    if not other:
        raise CaseError("say what it stopped: the claim names no other end")
    if not when:
        raise CaseError("say the day it stopped")
    if "/" in str(when):
        raise CaseError("it stopped on one day: an interval already says when it began")


def takes_words(states: Any) -> bool:
    """Whether a Claim that states this keeps a ``value``."""
    entry = statement_type(states)
    return entry is not None and (entry.words or bool(entry.kinds) or entry.target == "value")


def ends_of(case: "CaseRepository", claim_id: str) -> dict[str, list[dict[str, Any]]]:
    """The entities a Claim's connectors name, by connector."""
    out: dict[str, list[dict[str, Any]]] = {"about": [], "joins": [], "at": []}
    for link in case.links_of(claim_id):
        if link["from"] != claim_id or link["type"] not in out:
            continue
        entity = case.get_entity(link["to"])
        if entity is not None:
            out[link["type"]].append(entity)
    return out


def check_claim(
    case: "CaseRepository",
    attrs: Mapping[str, Any],
    ends: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    claim_id: str = "",
    status: str = "confirmed",
) -> None:
    """:func:`check`, and what only the whole case can refuse: somebody who would end up
    their own ancestor. ``claim_id`` is the Claim being edited, which does not stand in
    its own way."""
    check(attrs, ends)
    if attrs.get(STATES) != link_engine.PARENT_OF:
        return
    if status == "suggested" or attrs.get("confidence") == "refuted":
        return  # neither counts, so neither closes anything
    link_engine.check_descent(
        case, str(ends["about"][0]["id"]), str(ends["joins"][0]["id"]), ignore=claim_id
    )


#: The connectors a tie reads its two ends from.
_ENDS = (link_engine.ABOUT, link_engine.JOINS, link_engine.AT)


def check_patched(
    case: "CaseRepository", claim: Mapping[str, Any], attrs: Mapping[str, Any], status: str | None
) -> None:
    """:func:`check_claim` for a Claim changed by the entity route, which writes its fields
    and its status and never its ends."""
    if status is None and not {STATES, VALUE, ENDS, "when", "confidence", "condition"} & set(attrs):
        return
    claim_id = str(claim["id"])
    check_claim(
        case, {**(claim.get("attrs") or {}), **attrs}, ends_of(case, claim_id), claim_id=claim_id,
        status=status or str((claim.get("provenance") or {}).get("status") or "confirmed"),
    )


def check_connector(case: "CaseRepository", from_id: str, to_id: str, type_: str) -> None:
    """Refuse a connector that would leave a Claim's tie with an end that does not fit.

    Asked when one is added by itself. A Claim that states no tie takes subjects and
    places as it always did, and no other end.
    """
    claim = case.get_entity(from_id)
    target = case.get_entity(to_id)
    if type_ not in _ENDS or claim is None or target is None or claim.get("type") != "claim":
        return
    ends = ends_of(case, from_id)
    if all(held["id"] != to_id for held in ends[type_]):
        ends[type_].append(target)
    check_claim(
        case, claim.get("attrs") or {}, ends, claim_id=from_id,
        status=str(claim["provenance"]["status"]),
    )


def check_kept(case: "CaseRepository", link: Mapping[str, Any]) -> None:
    """Refuse to take off one of the two ends a Claim ties, or to reword it.

    Without its other end a tie reads as *there is none from that day*, which is a
    finding of its own: nobody states one by taking a connector off.
    """
    if link["type"] not in _ENDS:
        return
    entry = stated_by(case.get_entity(link["from"]))
    if entry is None or link["type"] not in (link_engine.ABOUT, entry.target):
        return
    raise CaseError(
        f"the claim states “{entry.called}” between its two ends: change what it states,"
        " or delete the claim"
    )


def lost_ends(
    entities_: Sequence[Mapping[str, Any]], connectors: Sequence[Mapping[str, Any]], held: Callable[[str], bool]
) -> dict[str, list[str]]:
    """Per Claim that states a tie, the ends its connectors name and the case lacks.

    What the Trash asks before it puts one back: ``entities_`` and ``connectors`` are what
    comes back, ``held`` whether the case holds an entity.
    """
    out: dict[str, list[str]] = {}
    for claim in entities_:
        entry = stated_by(claim)
        if entry is None:
            continue
        gone = [
            str(link["to"]) for link in connectors
            if link["from"] == claim["id"] and link["type"] in (link_engine.ABOUT, entry.target)
            and not held(str(link["to"]))
        ]
        if gone:
            out[str(claim["id"])] = gone
    return out


def untie(case: "CaseRepository", claim_id: str) -> None:
    """Leave a Claim whose tie cannot stand as the ordinary Claim it also is.

    Its words, dates and sources stay; what it was about and its other end are both its
    subjects.
    """
    joined = [
        link for link in case.links_of(claim_id)
        if link["from"] == claim_id and link["type"] == link_engine.JOINS
    ]
    about = {str(end["id"]) for end in ends_of(case, claim_id)["about"]}
    case.update_entity(claim_id, {"attrs": {STATES: None, VALUE: None, ENDS: None}})
    for link in joined:
        case.remove_link(link["id"])
        if link["to"] not in about:
            case.add_link(
                claim_id, link["to"], link_engine.ABOUT,
                by=link["provenance"]["by"], status=link["provenance"]["status"],
            )


def fits(case: "CaseRepository", claim: Mapping[str, Any]) -> bool:
    """Whether a Claim read back from the case still ties two things that can be tied."""
    claim_id = str(claim["id"])
    try:
        check_claim(
            case, claim.get("attrs") or {}, ends_of(case, claim_id), claim_id=claim_id,
            status=str((claim.get("provenance") or {}).get("status") or "confirmed"),
        )
    except CaseError:
        return False
    return True


def _label(type_: str) -> str:
    entry = entities.entity_type(type_)
    return entry.label.lower() if entry else type_


def _a(word: str) -> str:
    return f"{'an' if word[:1] in 'aeiou' else 'a'} {word}"


def _named(types: frozenset[str]) -> str:
    return " or ".join(sorted(_label(type_) for type_ in types))


def _one_of(types: frozenset[str]) -> str:
    """The types an end takes, as a reason is read: *a person or an organization*."""
    words = [_a(_label(type_)) for type_ in sorted(types, key=_label)]
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} or {words[-1]}"


def _is(entity: Mapping[str, Any]) -> str:
    return f"“{entity.get('label') or entity.get('id')}” is {_a(_label(str(entity.get('type'))))}"
