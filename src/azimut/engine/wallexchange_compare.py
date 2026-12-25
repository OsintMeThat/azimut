"""What a file brought in would change, line by line, before any of it is written.

Each thing of the file is matched with one of the case, or is new; each tie and dated statement
is then one the case already holds (`same`), one it does not (`new`), or one it says otherwise
(`clash`). The analyst reads that list, undoes a match or makes one by hand, chooses a side
where the two disagree, and only then does `wallexchange_land` write.

**A match says why, and doubts aloud.** A shared number, plate, handle or position settles it. A
name does when nothing speaks against it: another year of birth, or a unit under another command
(every brigade has a 1st Battalion), makes it a question the analyst answers. Two likely matches
are a question too. Nothing is matched across types.

**What counts as a disagreement** follows how a day is read (`engine/wallday.py`). Where a thing
has one at a time (its command, its leader, its base, their home, its name), the two clash when
they answer differently on the day the file speaks of, unless the file also tells what the case
holds and then says it changed, which is news. A date is another when neither is only a closer
reading of the other, and a closer one is news too. Two counts of one model on one day clash as
well: added up, they would count it twice. A sighting never clashes: it speaks of its own moment.
What one side rules out is no answer: it stands only against the same tie held by the other.

The answer's `digest` stands for all of it. Landing asks for it back, so a case that changed
meanwhile is compared again rather than written over.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import echelon, entity_images, statements, wallday, wallscene
from . import entities as entity_engine
from . import links as link_engine
from .wallexchange import PICTURED, RATED, RULED_OUT, SAID, STATED, ExchangeError, Parcel
from .wallhidden import NEAR_M, NUMBERS, Point, handle_of, metres, point_of

if TYPE_CHECKING:
    from ..workspace import Case

#: How far apart two places of one name are not one.
FAR_M = 2_000.0
#: Fields two sources may disagree on. The others only fill what the case left empty.
_WEIGHED = ("born", "died", "echelon", "arm", "role", "nationality", "country", "plate", "make", "model", "colour",
            "imo", "mmsi", "flag", "registration", "icao24", "platform", "condition", "kind", "address", "category")
_DATED = ("born", "died")
#: "AB 12-34" and "ab1234" are one plate.
_NUMBERED = frozenset(key for keys in NUMBERS.values() for key in keys)
_SMALL = {"of", "the", "de", "du", "des", "la", "le", "und", "der", "a", "st", "nd", "rd", "th", "e", "eme", "er"}


# -- the case's side ---------------------------------------------------------------------


@dataclass
class Mine:
    """What the case holds of the things a file names."""

    rows: dict[str, dict[str, Any]]
    facts: wallday.Facts
    #: Its plain ties, by verb and by either end: those no statement says are only held so.
    plain: dict[tuple[str, str], list[dict[str, Any]]]
    #: Every tie of theirs with its status: a program may have proposed one.
    links: dict[str, str]
    #: The sources each statement cites, by name.
    cites: dict[str, list[str]]
    #: Those that already have a photo of their own.
    faced: set[str]


def _names(row: Mapping[str, Any]) -> list[str]:
    """Every name a thing goes by, folded."""
    held = [str(row["label"]), *re.split(r"[;,\n]", str((row.get("attrs") or {}).get("aliases") or ""))]
    return [name for name in dict.fromkeys(echelon.fold(one) for one in held) if name]


Sign = tuple[tuple[str, ...], str, tuple[str, ...]]


def _sign(row: Mapping[str, Any]) -> Sign | None:
    """A unit by its numbers, its size and what else its name says: "41st Bde" and "41 Brigade" are one."""
    attrs = row.get("attrs") or {}
    size = echelon.read_echelon(attrs.get("echelon")) or echelon.read_echelon(row["label"])
    words = echelon.fold(row["label"]).split()
    numbers = tuple(found[0] for word in words if (found := re.match(r"\d+", word)))
    rest = tuple(word for word in words if not word[:1].isdigit() and word not in _SMALL and len(word) > 1
                 and echelon.read_echelon(word) is None and echelon.read_arm(word) is None)
    return (numbers, size, rest) if size and (numbers or rest) else None


class _Index:
    """The case's things of the types a file names, by every way one can be recognised."""

    def __init__(self, rows: Iterable[dict[str, Any]]) -> None:
        self.rows = {row["id"]: row for row in rows}
        self.by: dict[tuple[str, str, Any], list[str]] = defaultdict(list)
        self.placed: dict[tuple[int, int], list[str]] = defaultdict(list)
        for ident, row in self.rows.items():
            for key in self.keys(row):
                self.by[key].append(ident)
            if row["type"] == "place" and (point := point_of(row["attrs"])):
                self.placed[(int(point[0] * 100), int(point[1] * 100))].append(ident)

    @staticmethod
    def keys(row: Mapping[str, Any]) -> list[tuple[str, str, Any]]:
        type_, attrs = row["type"], row.get("attrs") or {}
        out: list[tuple[str, str, Any]] = [(type_, "name", name) for name in _names(row)]
        identity = handle_of(str(row["label"])) if type_ == "account" else entity_engine.identity_key(type_, str(row["label"]))
        if identity:
            out.append((type_, "identity", identity))
        out += [(type_, field_, echelon.fold(attrs[field_]).replace(" ", "")) for field_ in NUMBERS.get(type_, ()) if attrs.get(field_)]
        if type_ == "organization" and (sign := _sign(row)):
            out.append((type_, "sign", sign))
        if type_ == "person" and len(words := echelon.fold(row["label"]).split()) > 1:
            out.append((type_, "surname", (words[-1], words[0][0])))
        return out

    def near(self, point: Point) -> list[tuple[float, str]]:
        at = int(point[0] * 100), int(point[1] * 100)
        found = [(metres(point, point_of(self.rows[ident]["attrs"]) or point), ident)
                 for lat in (-1, 0, 1) for lon in (-1, 0, 1) for ident in self.placed.get((at[0] + lat, at[1] + lon), ())]
        return sorted(one for one in found if one[0] <= NEAR_M)


# -- matching ----------------------------------------------------------------------------


@dataclass
class Match:
    ours: str | None
    why: str = ""
    sure: bool = True


def _years(one: Any, two: Any) -> bool | None:
    """Whether two dates of birth can be one person's; None when either is not known."""
    first, second = (re.match(r"\d{4}", str(value or "")) for value in (one, two))
    return None if first is None or second is None else abs(int(first[0]) - int(second[0])) <= 1


def _commands(parcel: Parcel) -> dict[str, set[str]]:
    """The units each unit of the file is under, at any date."""
    over: dict[str, set[str]] = defaultdict(set)
    for tie in parcel.ties:
        if tie["type"] == link_engine.PART_OF and tie["confidence"] not in RULED_OUT:
            over[tie["from"]].add(tie["to"])
    for one in parcel.statements:
        if one["states"] == link_engine.PART_OF and one["joins"] and one["confidence"] not in RULED_OUT:
            over[one["about"]].add(one["joins"])
    return over


def _candidates(index: _Index, thing: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """What a thing may be in the case, the strongest reason first."""
    found: list[tuple[str, list[str]]] = []
    for type_, kind, key in _Index.keys(thing):
        if held := index.by.get((type_, kind, key)):
            found.append((kind, held))
    return found


def match(case: Case, parcel: Parcel, by_hand: Mapping[str, str | None]) -> tuple[dict[str, Match], _Index]:
    """Each thing of the file with the one of the case it is, if any, and why."""
    types = {thing["type"] for thing in parcel.things.values()} - set(PICTURED)
    index = _Index(case.entities_by_ids([ident for type_ in sorted(types) for ident, _ in case.labels_of_type(type_)]))
    moved = {old: row["id"] for old, row in case.entity_redirects(list(parcel.things)).items()} if parcel.things else {}
    over = _commands(parcel)
    out: dict[str, Match] = {}
    likely: dict[str, list[tuple[str, list[str]]]] = {}
    for ident, thing in parcel.things.items():
        if ident in by_hand:
            chosen = by_hand[ident]
            if chosen is not None and (index.rows.get(chosen) or {}).get("type") != thing["type"]:
                raise ExchangeError(f"“{thing['label']}” cannot be matched with that")
            out[ident] = Match(chosen, "You chose it" if chosen else "", True)
        elif (held := index.rows.get(moved.get(ident, ident))) and held["type"] == thing["type"]:
            out[ident] = Match(held["id"], "It came from this case")
        elif thing["type"] in PICTURED:
            out[ident] = Match(None)
        else:
            likely[ident] = _candidates(index, thing)
    above = _above(case, likely, parcel)
    for ident, found in likely.items():
        out[ident] = _judge(index, parcel, ident, found, over, above)
    # one of the case's things answers for one of the file's: a second claimant is a question
    taken: dict[str, str] = {}
    for ident, one in out.items():
        ours = one.ours
        if ours is None:
            continue
        if ours in taken and ident not in by_hand:
            out[ident] = Match(ours, f"Same as {parcel.things[taken[ours]]['label']} in this file", False)
        taken.setdefault(ours, ident)
    return {ident: out[ident] for ident in parcel.things}, index


def _above(case: Case, likely: Mapping[str, list[tuple[str, list[str]]]], parcel: Parcel) -> dict[str, list[dict[str, Any]]]:
    """The commands of every unit of the case that may be one of the file's, in one reading."""
    units = {one for ident, found in likely.items() if parcel.things[ident]["type"] == "organization" for _, held in found for one in held}
    if not units:
        return {}
    reader = wallscene.Reader(case)
    ties = reader.level(units, [link_engine.PART_OF])
    pairs = [(tie["from"], tie["to"]) for tie in ties if tie["from"] in units and wallscene.counts(tie)]
    pairs += [(unit, said.joins[0]) for unit in units for said in reader.stated(unit)
              if said.states == link_engine.PART_OF and said.about[:1] == [unit] and said.joins and said.attrs.get("confidence") not in RULED_OUT]
    rows = {row["id"]: row for row in case.entities_by_ids([end for _, end in pairs])}
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for unit, end in pairs:
        if end in rows:
            out[unit].append(rows[end])
    return out


def _alike(one: Mapping[str, Any], two: Mapping[str, Any]) -> bool:
    return bool(set(_names(one)) & set(_names(two))) or ((sign := _sign(one)) is not None and sign == _sign(two))


def _judge(index: _Index, parcel: Parcel, ident: str, found: list[tuple[str, list[str]]],
           over: Mapping[str, set[str]], above: Mapping[str, list[dict[str, Any]]]) -> Match:
    thing = parcel.things[ident]
    attrs, reasons = thing["attrs"], dict(found)
    for kind, why in (("identity", "Same handle" if thing["type"] == "account" else "Same number" if thing["type"] == "phone" else "Same address"),
                      *((key, f"Same {'registration' if key in ('plate', 'registration') else key.upper()}") for key in NUMBERS.get(thing["type"], ()))):
        if held := reasons.get(kind):
            return Match(held[0], why, len(held) == 1)
    if thing["type"] == "place" and (point := point_of(attrs)):
        if near := index.near(point):
            return Match(near[0][1], f"{max(1, round(near[0][0]))} m from yours")
        same = [one for one in reasons.get("name", ()) if not (at := point_of(index.rows[one]["attrs"])) or metres(point, at) <= FAR_M]
        return Match(same[0], "Same name", len(same) == 1) if same else Match(None)
    if thing["type"] == "organization":
        commands = [parcel.things[one] for one in over.get(ident, ()) if one in parcel.things]

        def under(one: str) -> bool | None:
            """Whether both are said to be under the same unit; None when either says nothing."""
            held = above.get(one)
            return any(_alike(mine, theirs) for mine in held for theirs in commands) if held and commands else None

        for kind, why in (("name", "Same name"), ("sign", "Same number and size")):
            held = reasons.get(kind, [])
            together = [one for one in held if under(one)]
            if together:
                return Match(together[0], f"{why}, same command", len(together) == 1)
            if held:
                apart = under(held[0]) is False
                return Match(held[0], f"{why}, another command" if apart else why, len(held) == 1 and not apart)
        return Match(None)
    if held := reasons.get("name"):
        if thing["type"] != "person":
            return Match(held[0], "Same name", len(held) == 1)
        agree = [one for one in held if _years(attrs.get("born"), index.rows[one]["attrs"].get("born"))]
        if agree:
            return Match(agree[0], "Same name, same year of birth", len(agree) == 1)
        apart = _years(attrs.get("born"), index.rows[held[0]]["attrs"].get("born")) is False
        return Match(held[0], "Same name, another year of birth" if apart else "Same name", len(held) == 1 and not apart)
    if held := reasons.get("surname"):
        close = [one for one in held if _years(attrs.get("born"), index.rows[one]["attrs"].get("born")) is not False
                 and _initials(thing["label"], index.rows[one]["label"])]
        if close:
            return Match(close[0], "Same surname, first names that agree", False)
    return Match(None)


def _initials(one: str, two: str) -> bool:
    """Whether two full names can be one person's: "R. Vescar" and "Radko Vescar", "Ilse M. Corvane" and "Ilse Corvane"."""
    first, second = echelon.fold(one).split()[:-1], echelon.fold(two).split()[:-1]
    if not first or not second:
        return False
    short, long = sorted((first[0], second[0]), key=len)
    return short == long or (len(short) == 1 and long.startswith(short))


# -- the lines ---------------------------------------------------------------------------


@dataclass
class Said:
    """One tie or statement of the file, whichever way it was written."""

    at: str
    states: str
    about: str
    other: str | None
    #: False for a tie the case can only hold as a plain one.
    stated: bool
    one: Mapping[str, Any]
    #: It as a sentence, under the names the case knows.
    text: str = ""


@dataclass
class Plan:
    lines: list[dict[str, Any]]
    matches: dict[str, Match]
    said: dict[str, Said]
    mine: Mine
    parcel: Parcel
    digest: str = ""
    #: What each line that clashes is set against: a field, a tie or a statement of the case.
    against: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: The case's own statement of what the file also says, by the file's id for it.
    known: dict[str, str] = field(default_factory=dict)
    #: By line, what the case holds of the same tie with no end, where the file says when it ended.
    open: dict[str, list[Any]] = field(default_factory=dict)


def _said(parcel: Parcel) -> list[Said]:
    """The file's ties and statements, one each. An undated tie a statement of the file already
    dates says nothing more, unless it has words of its own."""
    out: list[Said] = []
    dated: dict[tuple[str, str, str | None], set[str]] = defaultdict(set)
    for at, one in enumerate(parcel.statements):
        entry, other = statements.statement_type(one["states"]), parcel.end_of(one)
        out.append(Said(f"s{at}", one["states"], one["about"], other, True, one))
        dated[(one["states"], one["about"], other)].add(one["value"] or "")
        if entry and entry.both and other:
            dated[(one["states"], other, one["about"])].add(one["value"] or "")
    for at, tie in enumerate(parcel.ties):
        entry = STATED.get(tie["type"])
        about, other = (tie["from"], tie["to"]) if entry is None or entry.subject == "from" else (tie["to"], tie["from"])
        beside = dated.get((entry.states, about, other), set()) if entry else set()
        if beside and (not tie["nature"] or tie["nature"] in beside):
            continue
        one = {**dict.fromkeys(SAID), "states": entry.states if entry else tie["type"], "value": tie["nature"] or None,
               "confidence": RATED.get(tie["confidence"]), "cites": tie["cites"], "contradicts": [], "id": "", "label": ""}
        out.append(Said(f"t{at}", one["states"], about, other, entry is not None, one))
    return out


def _held(case: Case, ids: list[str]) -> Mine:
    """The case's own ties and statements of these things, with their other ends."""
    reader = wallscene.Reader(case)
    reader.level(ids, wallscene.drawn_types())
    links = [wallscene.tie_row(link) for link in reader.links.values()]
    cites, against = wallscene.rests_on(case, reader)
    said = [one for one in reader.said.values() if one.states and one.about]
    ends = {end for link in links for end in (link["from"], link["to"])} | {end for one in said for end in wallscene.ends_of(one)}
    rows = {row["id"]: row for row in case.entities_by_ids([*ids, *ends])}
    shown = {one.entity["id"] for one in said}
    spoken = [wallscene.statement_row(one, cites, against, shown) for one in sorted(said, key=lambda one: one.filed)]
    names = {row["id"]: str(row["label"]) for row in case.entities_by_ids([one for held in cites.values() for one in held])}
    facts = wallday.read_facts({"entities": rows, "links": links, "statements": spoken})
    plain: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for link in links:
        if link["status"] == "confirmed" and link["type"] not in STATED:
            for end in (link["from"], link["to"]):
                plain[(link["type"], end)].append(link)
    return Mine(rows, facts, plain, {link["id"]: link["status"] for link in links},
                {claim: [names[one] for one in held if one in names] for claim, held in cites.items()},
                {image["entity_id"] for image in case.entity_images_touching(ids)})


def _bare(raw: str | None) -> list[str]:
    return re.sub(r"[~?%]", "", raw or "").split("/")


def _agree(one: str | None, two: str | None) -> bool:
    """Whether two dates can be one: the same, or one only a closer reading of the other."""
    return all(a.startswith(b) or b.startswith(a) for a, b in zip(_bare(one), _bare(two)))


def _closer(one: str | None, two: str | None) -> bool:
    """Whether the first is the second told more closely: a day of that month, an end as well."""
    first, second = _bare(one), _bare(two)
    return _agree(one, two) and (len(first), sum(map(len, first))) > (len(second), sum(map(len, second)))


def plan(case: Case, parcel: Parcel, by_hand: Mapping[str, str | None] | None = None) -> Plan:
    matches, index = match(case, parcel, by_hand or {})
    mine = _held(case, [held.ours for held in matches.values() if held.ours])
    mine.rows.update({ident: index.rows[ident] for held in matches.values() if (ident := held.ours)})
    said = _said(parcel)
    out = Plan([], matches, {one.at: one for one in said}, mine, parcel)
    for ident, held in matches.items():
        out.lines += _thing_lines(out, ident, held)
    telling: dict[tuple[str, str], list[Said]] = defaultdict(list)
    for one in said:
        telling[(one.states, one.about)].append(one)
    out.lines += [_fact_line(out, one, telling) for one in said]
    rank = {"clash": 0, "unsure": 1, "new": 2, "same": 3}
    out.lines.sort(key=lambda line: rank["unsure" if line["unsure"] else line["state"]])
    out.digest = hashlib.sha256(json.dumps([out.lines, parcel.title], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]
    return out


def _line(ident: str, kind: str, state: str, title: str, **more: Any) -> dict[str, Any]:
    return {"id": ident, "kind": kind, "state": state, "title": title, "text": "", "why": "", "unsure": False,
            "yours": None, "theirs": None, "choices": [], "pick": None, "needs": [], "when": None, **more}


def field_name(type_: str, key: str) -> str:
    """What a form calls a field."""
    entry = entity_engine.entity_type(type_)
    return next((one.label for one in entry.attrs if one.key == key), key.capitalize()) if entry else key.capitalize()


def shown(type_: str, key: str, value: Any) -> str:
    """A field's value as it reads, a choice by its label."""
    entry = entity_engine.entity_type(type_)
    spec = next((one for one in entry.attrs if one.key == key), None) if entry else None
    return dict(spec.options).get(value, str(value)) if spec and spec.options else str(value)


def noted(type_: str, key: str, value: Any) -> str:
    """A field's other value as the note says it."""
    return f"{field_name(type_, key)}: {shown(type_, key, value)}"


def _thing_lines(plan_: Plan, ident: str, held: Match) -> list[dict[str, Any]]:
    thing = plan_.parcel.things[ident]
    type_, attrs = thing["type"], thing["attrs"]
    if held.ours is None:
        told = [f"{field_name(type_, key)}: {shown(type_, key, value)}" for key, value in attrs.items() if key in _WEIGHED][:3]
        return [_line(f"thing:{ident}", "thing", "new", thing["label"], type=type_, thing=ident, text=", ".join(told),
                      choices=["add", "leave"], pick="add", picture=ident in plan_.parcel.pictures)]
    row = plan_.mine.rows[held.ours]
    own, adds, lines = row.get("attrs") or {}, {}, []
    for key, value in attrs.items():
        mine = own.get(key)
        if key in ("lat", "lon"):
            continue  # one place has one point: the case's
        if key == "aliases":
            known = set(_names(row))
            fresh = [part.strip() for part in re.split(r"[;,\n]", value) if part.strip() and echelon.fold(part) not in known]
            if fresh:
                adds[key] = "; ".join(fresh)
        elif mine in (None, "") or (key in _DATED and _closer(value, mine)):
            adds[key] = value
        elif key == "notes":
            if value not in mine:
                adds[key] = value
        elif key in _WEIGHED and not (_agree(value, mine) if key in _DATED else _same_words(key, value, mine)):
            if noted(type_, key, value) in str(own.get("notes") or ""):
                continue  # decided once already: the note holds theirs
            line = f"field:{ident}:{key}"
            plan_.against[line] = {"entity": held.ours, "field": key, "value": mine, "theirs": value}
            lines.append(_line(
                line, "field", "clash", _question_field(type_, key, row["label"]), thing=ident, needs=[ident], choices=["mine", "theirs"],
                text="The other one is kept in the note",
                yours={"text": shown(type_, key, mine), "when": None, "sources": [], "confidence": None},
                theirs={"text": shown(type_, key, value), "when": None, "sources": [], "confidence": None},
            ))
    if echelon.fold(thing["label"]) not in _names(row):
        adds["aliases"] = "; ".join(part for part in (thing["label"], adds.get("aliases")) if part)
    if ident in plan_.parcel.pictures and held.ours not in plan_.mine.faced and entity_images.supports(type_):
        adds["picture"] = ""
    words = [("a picture" if key == "picture" else "their note" if key == "notes" else field_name(type_, key).lower()) for key in adds]
    lines.append(_line(
        f"thing:{ident}", "thing", "same", thing["label"], type=type_, thing=ident, ours={"id": held.ours, "label": row["label"]},
        why=held.why, unsure=not held.sure, adds=adds, text=f"Adds {', '.join(words)}" if adds else "Nothing new",
        choices=["add", "leave"] if adds else [], pick="add" if adds else None,
    ))
    return lines


def _same_words(key: str, one: Any, two: Any) -> bool:
    if key == "echelon" and (size := echelon.read_echelon(one)) and size == echelon.read_echelon(two):
        return True
    first, second = echelon.fold(one), echelon.fold(two)
    return first == second or (key in _NUMBERED and first.replace(" ", "") == second.replace(" ", ""))


def _question_field(type_: str, key: str, label: str) -> str:
    if key == "born":
        return f"When {label} was born"
    if key == "died":
        return f"When {label} died"
    return f"{field_name(type_, key)} of {label}"


def _question(said: Said, who: str, what: str) -> str:
    """What two answers disagree about, as a heading."""
    if said.states == "based-at" and said.one["value"]:
        return f"Where {who} lives"
    return {
        "part-of": f"Where {who} belongs", "led-by": f"Who leads {who}", "based-at": f"Where {who} is based",
        "named": f"What {who} is called", "ended": f"What became of {who}", "member-of": f"When {who} joined {what}",
        "partner-of": f"When {who} and {what} were a couple",
        "equipped-with": f"How many {what} {who} {'lost' if said.one['condition'] else 'had'}",
    }.get(said.states, f"{who} and {what}")


def reads(said: Said, who: str, what: str) -> str:
    """A tie of the file as a sentence, in the words the case files it under."""
    entry, one = statements.statement_type(said.states), said.one
    if entry is not None:
        return statements.reading(entry, who, what, one["condition"] or "", value=one["value"] or "", count=one["count"], ends=bool(one["ends"]))
    spec = link_engine.relation_type(said.states)
    return f"{who} {spec.label if spec else 'is tied to'} {what}"


def _fact_line(plan_: Plan, said: Said, telling: Mapping[tuple[str, str], list[Said]]) -> dict[str, Any]:
    parcel, mine, one = plan_.parcel, plan_.mine, said.one
    entry = statements.statement_type(said.states)
    about = plan_.matches[said.about].ours
    other = plan_.matches[said.other].ours if said.other else None
    who = mine.rows[about]["label"] if about else parcel.things[said.about]["label"]
    named = one["value"] if entry and entry.target == "value" else ""
    what = named or (mine.rows[other]["label"] if other else parcel.things[said.other]["label"] if said.other else "")
    needs = [ident for ident in (said.about, said.other) if ident]
    when = wallscene.stated_when(one)
    text = reads(said, who, what)
    theirs = {"text": _answer(said.states, what, one), "when": when, "confidence": one["confidence"],
              "sources": [parcel.sources[ident]["label"] or "A source" for ident in one["cites"]]}
    said.text = text
    line = _line(f"fact:{said.at}", "fact", "new", text, states=said.states, needs=needs, when=when, theirs=theirs, choices=["add", "leave"], pick="add")
    every = _entries(mine, said, about) if about else []
    if not every:
        return line

    def matches(entry: Any) -> bool:
        if named:
            return echelon.fold(entry.target) == echelon.fold(named)
        return entry.target == other and (other is not None or said.other is None)

    def beside(held: Any) -> bool:
        """Whether the two are one statement, so that ruling it out on one side answers the other."""
        claim = held.claim or {}
        raw, words = (claim.get("when") or {}).get("raw"), (held.value, one["value"])
        return (raw is None or one["when"] is None or (_agree(raw, one["when"]) and (held.start is None) == bool(one["ends"]))) \
            and (named or not all(words) or echelon.fold(words[0]) == echelon.fold(words[1])) \
            and all((claim.get(key) or None) == (one[key] or None) for key in ("condition", "count"))

    entries, out = ([held for held in every if (held.confidence in RULED_OUT) is ruled] for ruled in (False, True))
    if one["confidence"] in RULED_OUT:
        if held := next((held for held in entries if matches(held) and beside(held)), None):
            clash = _clash(line, plan_, said, held, who, what)
            return {**clash, "title": f"Whether {text}", "text": "Theirs marks yours as ruled out", "yours": {**clash["yours"], "text": "Yes"},
                    "theirs": {**theirs, "text": "Ruled out", "confidence": None}}
        if held := next((held for held in out if matches(held) and beside(held)), None):
            return _known(line, plan_, said, held)
        return line
    if not any(map(matches, entries)) and any(matches(held) and beside(held) for held in out):
        return {**line, "why": "You ruled this out", "pick": "leave"}
    same = [held for held in entries if matches(held)]
    if said.states == "equipped-with":
        same = [held for held in same if held.claim and (held.claim["condition"] or None) == (one["condition"] or None)
                and (held.claim["when"] or {}).get("start") == (when or {}).get("start")]
        if not same:
            return line
        held = next((held for held in same if one["count"] is None or held.claim["count"] == one["count"]), None)
        return _known(line, plan_, said, held) if held else _clash(line, plan_, said, same[0], who, what)
    if same and entry and not named and one["value"]:
        # the case has the tie, and maybe not what the file says it is
        worded = [held for held in same if echelon.fold(held.value) == echelon.fold(one["value"])]
        if not worded:
            return {**line, "why": f"You have it as “{same[0].value}”" if same[0].value else "You have it, without saying which"}
        same = worded
    if same:
        # said to have stopped then, and said to have begun then, are two facts
        dates = [(((held.claim or {}).get("when") or {}).get("raw"), held.start is None) for held in same]
        alike = [(held, raw) for held, (raw, stopped) in zip(same, dates) if raw and stopped == bool(one["ends"])]
        if one["when"] is None:
            return _known(line, plan_, said, same[0])
        held = next((held for held, raw in alike if _agree(raw, one["when"]) and not _closer(one["when"], raw)), None)
        if held:
            return _known(line, plan_, said, held)
        open_ = [] if entry and entry.moment else [held for held, (raw, _) in zip(same, dates) if _unended(held, raw, one, when)]
        if over := next((held for held in open_ if _over(mine, said, str(about), held, when)), None):
            return _known(line, plan_, said, over)
        agreed = any(_agree(raw, one["when"]) for _, raw in alike)
        if alike and not agreed and not one["ends"] and not (entry and entry.moment):
            return _clash(line, plan_, said, alike[0][0], who, what)
        if open_:
            plan_.open[line["id"]] = open_
            return {**line, "why": "They say when it ended"}
        if agreed:
            return {**line, "why": "A closer date than yours"}
        return line if one["ends"] or (entry and entry.moment) else {**line, "why": "You have it with no date"}
    kind = one["value"] if entry and entry.kinds else None
    if entry is None or one["ends"] or not entry.is_one(kind):
        return line
    day = wallday.day_of((when or {}).get("start"))
    at = _held_on(mine, said.states, str(about), day if day is not None else 10**7, kind)
    if at is None:
        return line
    earlier = [plan_.matches[one_.other].ours if one_.other else None for one_ in telling[(said.states, said.about)]
               if one_ is not said and one_.one["confidence"] not in RULED_OUT]
    if at["target"] is not None and at["target"] in earlier:
        return {**line, "why": "They have what you hold, then this change"}
    held = next((held for held in entries if (held.statement, held.link) == (at["statement"], at["link"])), None)
    return _clash(line, plan_, said, held, who, what) if held else line


def _unended(held: Any, raw: str | None, one: Mapping[str, Any], when: Mapping[str, Any] | None) -> bool:
    """Whether the case holds this with no end where the file, of the same beginning, gives one."""
    if held.end is not None or not when or not when["end"] or not (one["ends"] or "/" in one["when"]):
        return False
    return raw is None or one["ends"] or _agree(raw, one["when"])


def _over(mine: Mine, said: Said, about: str, held: Any, when: Mapping[str, Any] | None) -> bool:
    """Whether the case, which gives it no end, has it answered by another the day after the
    file's: a file sent from this very case says so of who came before (`wallexchange_ends`)."""
    entry, end = statements.statement_type(said.states), wallday.day_of((when or {}).get("end"))
    kind = said.one["value"] if entry and entry.kinds else None
    if entry is None or end is None or not entry.is_one(kind):
        return False
    last, after = (_held_on(mine, said.states, about, day, kind) for day in (end, end + 1))
    return last is not None and after is not None and last["target"] == held.target != after["target"]


def _held_on(mine: Mine, states: str, about: str, day: int, kind: str | None) -> dict[str, Any] | None:
    """What the case answers that day, a home by the home and a base by the base."""
    if states == link_engine.BASED_AT:
        return wallday._one(mine.facts, states, about, day, kind)  # one at a time, "no known base" included
    return wallday.held_at(mine.facts, states, about, day)


def _entries(mine: Mine, said: Said, about: str) -> list[Any]:
    """What the case holds of the same kind about the same thing, what it ruled out included."""
    key = (said.states, about)
    if said.stated:
        return [*mine.facts.said.get(key, ()), *mine.facts.base.get(key, ())]
    spec = link_engine.relation_type(said.states)
    return [wallday._Entry(link["to"] if link["from"] == about else link["from"], None, None, link["confidence"] or 0, link=link["id"]) for link in mine.plain[(said.states, about)]
            if link["from"] == about or (spec is not None and spec.symmetric)]


def _known(line: dict[str, Any], plan_: Plan, said: Said, held: Any) -> dict[str, Any]:
    """The case has it already: nothing to add."""
    if held.statement and said.one["id"]:
        plan_.known[said.one["id"]] = held.statement
    return {**line, "state": "same", "choices": [], "pick": None}


def _answer(states: str, what: str, one: Mapping[str, Any]) -> str:
    if states == "equipped-with":
        return str(one["count"] or "Not counted")
    entry = statements.statement_type(states)
    if not what:
        return entry.none.capitalize() if entry and entry.none else "None"
    return f"{what}, {one['value']}" if entry and entry.words and one.get("value") else what


def _clash(line: dict[str, Any], plan_: Plan, said: Said, held: Any, who: str, what: str) -> dict[str, Any]:
    claim = held.claim or {}
    target = plan_.mine.rows.get(held.target or "")
    theirs = wallday.day_of(((line["when"] or {})).get("start"))
    plan_.against[line["id"]] = {"statement": held.statement, "link": held.link, "target": held.target, "start": held.start,
                                 "theirs": theirs, "same": said.one["confidence"] in RULED_OUT or held.target is not None and held.target == (plan_.matches[said.other].ours if said.other else None)}
    entry = statements.statement_type(said.states)
    named = (claim.get("value") if entry and entry.target == "value" else "") or (target["label"] if target else "")
    # only a statement can stand beside the one it contradicts
    choices = ["mine", "theirs", "both"] if said.stated else ["mine", "theirs"]
    return {
        **line, "state": "clash", "title": _question(said, who, what), "choices": choices, "pick": None,
        "yours": {"text": _answer(said.states, named, claim or {"value": held.value, "count": None}), "when": claim.get("when"),
                  "confidence": RATED.get(held.confidence), "sources": plan_.mine.cites.get(held.statement or "", [])},
    }
