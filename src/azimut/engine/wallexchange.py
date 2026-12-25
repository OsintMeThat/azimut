"""What of a wall leaves the case, and what a file brings: one shape for every format.

A **parcel** is a wall's facts out of any case: the people, units and things on it, the ties
and the dated statements between them, the sources they rest on, and for Azimut's own file the
layout and the pictures. `pack` makes one from a wall. Each format writes a parcel and reads one
back (`wallexchange_file`, `_table`, `_gedcom`, `_ftm`), and what was read is compared with the
case before anything is written (`wallexchange_compare`, `wallexchange_land`). So a rule about
what leaves, or about what a file may bring, is written once: here, and in `wallexchange_keep`
for what stays home whatever the wall shows.

**What leaves is chosen, never everything.** Only what the wall shows, only the fields a form
declares, never a folder, a file's path or who filed it, and nothing a program proposed that
nobody kept. `Keep` names what the sender keeps back on top: the names of the sources, the
private notes, the birth dates of the living, the numbers that single somebody out and the
places people live. What was left out is counted, to be shown before the file is made.

**What arrives is somebody else's file.** `Parcel.add_thing` and the others are the one door in:
every text is cut to a length, every type and verb is one the vocabulary knows, every end is a
thing the file holds, and every count is bounded. What does not fit is left out and counted,
never an error half way.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from io import BytesIO
from typing import TYPE_CHECKING, Any

from PIL import Image

from ..workspace import CaseError
from . import entities as entity_engine
from . import links as link_engine
from . import statements, wallday, wallhidden, walls, wallscene
from .entity_images import upright
from .media import is_address
from .statements import StatementType
from .temporal import TemporalError, parse_temporal
from .wallexchange_ends import settle
from .wallexchange_keep import Keep, Withheld, number_witnesses, withheld

if TYPE_CHECKING:
    from ..workspace import Case

#: What one file may hold. A wall of 3,000 cards is the most a wall draws.
MAX_THINGS = 5_000
MAX_FACTS = 20_000
MAX_SOURCES = 5_000
#: A picture as it travels: enough for a card and its details, never the original.
PICTURE_SIDE = 1024
MAX_PICTURE_BYTES = 8 * 1024 * 1024
MAX_LABEL = 300
MAX_VALUE = 4_000

#: Cards that travel as their picture: the file they stand for stays in its case.
PICTURED = ("media", "capture", "proof")
#: What no file carries, declared or not: a shape of thousands of points.
_LEFT = ("footprint",)
CONFIDENCES = ("certain", "probable", "possible", "refuted")
#: The case's two spellings of how sure one is: a tie's number, a statement's word.
RATED = {3: "certain", 2: "probable", 1: "possible", -1: "refuted"}
RATING = {word: number for number, word in RATED.items()}
#: Checked and eliminated, in both spellings: whoever says so of a tie does not say the tie.
RULED_OUT = ("refuted", link_engine.REFUTED)
RELIABILITY = tuple(key for key, _ in entity_engine.RELIABILITY_GRADES)
CONDITIONS = tuple(key for key, _ in entity_engine.ASSET_CONDITIONS)

#: What a witness is called in a file that keeps their name back.
WITNESS = re.compile(r"Witness \d+")

#: What a statement says besides its two ends, by the claim's own fields.
SAID = ("states", "value", "when", "ends", "when_zone", "time_role", "count", "condition", "confidence", "method", "verbatim")

#: The statement that says the same as a tie, by the tie's verb.
STATED = {entry.link: entry for entry in statements.STATEMENT_TYPES if entry.link}


class ExchangeError(Exception):
    """A file that cannot be made or read, in a sentence fit to show."""

    def __init__(self, detail: str, status: int = 422) -> None:
        super().__init__(detail)
        self.status = status


# -- small readings ----------------------------------------------------------------------


def text(value: Any, limit: int = MAX_VALUE) -> str:
    """A text from a file: cut, with no control character but the line break."""
    if not isinstance(value, str):
        return ""
    clean = "".join(char for char in value.replace("\r\n", "\n").replace("\r", "\n") if char == "\n" or char >= " ")
    return clean.encode("utf-8", "ignore").decode("utf-8").strip()[:limit].strip()


def line(value: Any, limit: int = MAX_LABEL) -> str:
    """A name from a file: one line."""
    return " ".join(text(value, limit * 2).split())[:limit].strip()


#: An hour written without its seconds, which the case's own dates carry.
_TO_THE_MINUTE = re.compile(r"(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d)(?=$|/|Z|[+-]\d\d:)")


def temporal(value: Any) -> str | None:
    """A date the case can hold, as written, or None."""
    raw = _TO_THE_MINUTE.sub(r"\1T\2:00", line(value, 80))
    try:
        return parse_temporal(raw).raw if raw else None
    except TemporalError:
        return None


def name_of(value: Any) -> str:
    """An id from a file, as it can be written again: half a letter is spelled out."""
    return str(value or "").encode("utf-8", "backslashreplace").decode("utf-8")


def crowded(data: bytes, most: int = 10_000) -> bool:
    """Whether a zip lists more files than anything read here has. Counted in its bytes: opening it
    would build every entry first, and the number it gives of them is its writer's."""
    return data.count(b"PK\x01\x02") > most


def web(value: Any) -> str:
    """An address worth keeping as a link, or empty."""
    raw = line(value, 2000)
    try:
        return raw if raw and is_address(raw) else ""
    except ValueError:
        return ""


def number(value: Any, low: float, high: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value) if low <= value <= high else None


def travels(type_: str) -> bool:
    """Whether a card of this type leaves as itself: what an analyst makes by hand, and a place."""
    entry = entity_engine.entity_type(type_)
    return bool(entry and (entry.manual or type_ == "place") and type_ not in ("claim", "publication"))


# -- the parcel --------------------------------------------------------------------------


@dataclass
class Parcel:
    """A wall's facts, out of any case. Its ids are its own: they join its parts, nothing else."""

    #: What it was read from: `wall`, `gedcom`, `ftm`, a pasted `list`, or a table of `units` or `ties`.
    kind: str
    title: str = ""
    sender: str = ""
    #: The sender's word to the reader.
    word: str = ""
    day: str | None = None
    #: `{id: {type, label, attrs}}`
    things: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: `[{type, from, to, confidence, nature, cites}]`, `type` a verb of the case.
    ties: list[dict[str, Any]] = field(default_factory=list)
    #: The shape of a scene's statements, `when` as written.
    statements: list[dict[str, Any]] = field(default_factory=list)
    #: `{id: {label, by, at, reliability, url, witness}}`; one whose name was kept back has no
    #: label, and a `witness` is somebody who told it: `who` is their card in this file, if any.
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: The layout, only in Azimut's own file (`walls.WallSpec`).
    spec: dict[str, Any] | None = None
    #: `{thing id: picture}`, each opened and written again.
    pictures: dict[str, bytes] = field(default_factory=dict)
    #: Whose side each unit is on, where the file says.
    sides: dict[str, str] = field(default_factory=dict)
    #: `{(states, thing)}` whose answer on the wall's day does not leave. The one before it is
    #: past, and a file read as it stands that day must not say it holds.
    elsewhere: set[tuple[str, str]] = field(default_factory=set)
    #: The statements given an end because the case knows what came after (`wallexchange_ends`).
    closed: set[str] = field(default_factory=set)
    #: What was not read or not sent, by the words it is said in.
    left: Counter[str] = field(default_factory=Counter)

    def add_thing(self, ident: str, type_: str, label: Any, attrs: Mapping[str, Any] | None = None) -> bool:
        """Take one person, unit or thing in. False when it cannot be one."""
        name = line(label)
        if not name or (not travels(type_) and type_ not in PICTURED):
            self.left["cards of a kind that cannot be brought in" if name else "cards with no name"] += 1
            return False
        if ident in self.things:
            return True
        if len(self.things) >= MAX_THINGS:
            raise ExchangeError(f"this file holds more than {MAX_THINGS:,} people and things")
        self.things[ident] = {"type": type_, "label": name, "attrs": self._attrs(type_, attrs or {})}
        return True

    def _attrs(self, type_: str, given: Mapping[str, Any]) -> dict[str, Any]:
        kept: dict[str, Any] = {}
        for key, value in declared(type_, given).items():
            if isinstance(value, str):
                value = text(value)
            if value in ("", None):
                continue
            try:
                entity_engine.check_attrs(type_, {key: value})
            except CaseError:
                self.left["fields the case could not read"] += 1
                continue
            kept[key] = value
        if type_ == "place":
            lat, lon = number(given.get("lat"), -90, 90), number(given.get("lon"), -180, 180)
            if lat is not None and lon is not None:
                kept.update(lat=lat, lon=lon)
        notes = text(given.get("notes"))
        return {**kept, "notes": notes} if notes else kept

    def add_source(self, ident: str, label: Any, **said: Any) -> bool:
        if ident in self.sources:
            return True
        if len(self.sources) >= MAX_SOURCES:
            raise ExchangeError(f"this file holds more than {MAX_SOURCES:,} sources")
        grade, name = line(said.get("reliability"), 1).upper(), line(label)
        self.sources[ident] = {
            "label": name, "by": line(said.get("by")), "at": temporal(said.get("at")) or "",
            "reliability": grade if grade in RELIABILITY else "", "url": web(said.get("url")),
            # a table or a family says so by the name alone
            "witness": bool(name) and (said.get("witness") is True or bool(WITNESS.fullmatch(name))),
            "who": line(said.get("who"), 64),
        }
        return True

    def _room(self) -> None:
        if len(self.ties) + len(self.statements) >= MAX_FACTS:
            raise ExchangeError(f"this file states more than {MAX_FACTS:,} ties")

    def _cited(self, ids: Any) -> list[str]:
        return [ident for ident in dict.fromkeys(ids or ()) if ident in self.sources]

    def add_tie(self, type_: str, start: str, end: str, *, confidence: Any = None, nature: Any = "",
                cites: Iterable[str] = ()) -> bool:
        """An undated tie between two things of the file. False when it cannot be stated.
        `nature` is its own words, or what kind of place it is, where the tie takes them."""
        self._room()
        spec = link_engine.relation_type(type_)
        ends = self.things.get(start), self.things.get(end)
        if spec is None or type_ not in wallscene.drawn_types() or None in ends or start == end \
                or ends[0]["type"] not in spec.from_types or ends[1]["type"] not in spec.to_types:  # type: ignore[index]
            self.left["ties between things that cannot be tied so"] += 1
            return False
        self.ties.append({
            "type": type_, "from": start, "to": end, "confidence": confidence if type(confidence) is int and confidence in RATED else None,
            "nature": self._words(STATED.get(type_), nature, ends[0]), "cites": self._cited(cites),
        })
        return True

    @staticmethod
    def _words(entry: StatementType | None, given: Any, subject: Mapping[str, Any] | None) -> str:
        """What a tie says of itself, where it says anything: a name, a kind of place, free words."""
        if entry is None or subject is None or not statements.takes_words(entry.states):
            return ""
        words = line(given, MAX_LABEL if entry.target == "value" else link_engine.MAX_QUALIFIER)
        if entry.kinds:
            kind = entry.kind(words.casefold())
            return kind.value if kind and subject["type"] in kind.about else ""
        return words

    def add_statement(self, states: str, about: str, other: str | None = None, *, value: Any = None, when: Any = None,
                      ends: Any = False, count: Any = None, condition: Any = None, confidence: Any = None,
                      method: Any = None, verbatim: Any = None, when_zone: Any = None, time_role: Any = None,
                      cites: Iterable[str] = (), contradicts: Iterable[str] = (), ident: str = "", label: Any = "") -> bool:
        """A dated, counted or sourced tie. `other` None says there is none from that day, and
        `ends` that `when` is the day it stopped."""
        self._room()
        entry = statements.statement_type(states)
        subject, end = self.things.get(about), self.things.get(other) if other else None
        whole = number(count, 1, entity_engine.MAX_COUNT)
        attrs = {
            "states": states, "value": self._words(entry, value, subject), "when": temporal(when) or "",
            "ends": True if ends is True else None, "when_zone": line(when_zone, 64), "time_role": line(time_role, 20),
            "count": int(whole) if whole is not None and whole == int(whole) else None,
            "condition": condition if isinstance(condition, str) and condition in CONDITIONS else "",
            "confidence": confidence if isinstance(confidence, str) and confidence in CONFIDENCES else "",
            "method": text(method), "verbatim": text(verbatim),
        }
        attrs = {key: held for key, held in attrs.items() if held not in ("", None)}
        lost = other is not None and end is None
        try:
            if entry is None or subject is None or lost:
                raise CaseError("one of its ends is not in the file")
            entity_engine.check_attrs("claim", attrs)
            held = [{**end, "id": other}] if end is not None else []
            statements.check(attrs, {"about": [{**subject, "id": about}],
                                     "joins": held if entry.target == "joins" else [],
                                     "at": held if entry.target == "at" else []})
        except CaseError:
            self.left["statements the case could not read"] += 1
            return False
        self.statements.append({
            "id": ident or f"s{len(self.statements) + 1}", "label": line(label), "about": about,
            "joins": other if entry.target == "joins" else None, "at": other if entry.target == "at" else None,
            "cites": self._cited(cites), "contradicts": [one for one in dict.fromkeys(contradicts)],
            **{key: attrs.get(key) for key in SAID},
        })
        return True

    def on(self) -> int:
        """The day it is read at: the wall's own, or today for one left on today."""
        today = wallday.day_of(datetime.now(timezone.utc).date().isoformat())
        day = wallday.day_of(self.day)
        assert today is not None
        return today if day is None else day

    def end_of(self, statement: Mapping[str, Any]) -> str | None:
        return statement.get("joins") or statement.get("at")

    def scene(self) -> dict[str, Any]:
        """The parcel as `engine/wallday.py` reads a day from it."""
        return {
            "entities": self.things,
            "links": [{**tie, "id": f"tie{at}", "status": "confirmed"} for at, tie in enumerate(self.ties)],
            "statements": [{**one, "when": wallscene.stated_when(one), "status": "confirmed"} for one in self.statements],
        }


def declared(type_: str, attrs: Mapping[str, Any]) -> dict[str, Any]:
    """Of an entity's attributes, those a form declares: the rest is a tool's own bookkeeping."""
    entry = entity_engine.entity_type(type_)
    if entry is None or type_ in PICTURED:
        return {}
    return {one.key: attrs[one.key] for one in entry.attrs if one.editable and one.key in attrs and one.key not in _LEFT}


def redrawn(data: bytes, side: int = PICTURE_SIDE) -> bytes | None:
    """A picture opened and written again as WebP: turned upright, made smaller, and without
    whatever else its file said (a position, a camera, a name). None when it is no picture."""
    if len(data) > MAX_PICTURE_BYTES:
        return None
    try:
        with Image.open(BytesIO(data)) as opened:
            picture = upright(opened)
            picture.thumbnail((side, side), Image.Resampling.LANCZOS)
            out = BytesIO()
            picture.save(out, "WEBP", quality=86)
            return out.getvalue()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return None


# -- what leaves -------------------------------------------------------------------------


def pack(case: Case, name: str, keep: Keep) -> Parcel:
    """One wall's parcel: what it shows, less what is kept back. `left` says how much that is."""
    saved = walls.read(case, name)
    if saved is None:
        raise ExchangeError("this wall is no longer in the case", 404)
    spec = walls.followed(case, saved["spec"])
    shown = wallscene.scene(case, *walls.asks(spec))
    home = withheld(case, keep, shown)
    parcel = Parcel("wall", day=spec.get("day"), sides=dict(spec["orbat"]["sides"]), left=home.left)
    if shown["truncated"]:
        parcel.left["cards past the first 3,000"] += 1

    going, pictures = _going(case, parcel, shown, home)
    said = _leaving(parcel, shown, home, going)
    cited = {ident: shown["sources"][ident] for one in said for ident in one["cites"] if ident in shown["sources"]}
    if keep.witnesses:
        number_witnesses(home, [ident for ident, source in cited.items() if source["type"] == "person"])
    parcel.title = home.words(str(saved.get("title") or walls.stem_of(name))) or "Wall"
    for ident, entity in going.items():
        attrs = dict(entity["attrs"])
        if keep.births and entity["type"] == "person" and attrs.get("born") and wallhidden.living(attrs, attrs["born"]):
            del attrs["born"]
            parcel.left["birth dates of the living"] += 1
        if keep.notes and attrs.pop("notes", None):
            parcel.left["private notes"] += 1
        if keep.sources:  # how a place was found can name who found it
            attrs = {key: value for key, value in attrs.items() if key not in ("method", "verbatim")}
        kind = entity_engine.entity_type(entity["type"])
        parcel.add_thing(ident, entity["type"], home.label(entity["label"], kind.label if kind else "Card"), home.attrs(entity["type"], attrs))
        if ident in pictures and ident in parcel.things:
            parcel.pictures[ident] = pictures[ident]

    names = _named(parcel, cited, keep, home)
    ties: dict[str, dict[str, Any]] = {}
    for tie in shown["links"]:
        if tie["status"] != "confirmed":
            parcel.left["suggestions nobody kept yet"] += 1
        elif tie["from"] in parcel.things and tie["to"] in parcel.things:
            if tie["id"] in home.homes.ties:
                parcel.left["homes"] += 1
            elif parcel.add_tie(tie["type"], tie["from"], tie["to"], confidence=tie["confidence"], nature=home.words(tie["nature"])):
                ties[tie["id"]] = parcel.ties[-1]
    told = {row["id"]: row for row in case.entities_by_ids([one["id"] for one in said])}
    for one in said:
        # a quote or a method can name what the switch keeps back, and so can the claim's own words
        own, cites = told[one["id"]]["attrs"], one["cites"]
        words = {} if keep.sources else {key: home.words(one[key], cites) for key in ("method", "verbatim")}
        if not keep.sources and one["label"] != statements.sentence(own, _ends(one, shown["entities"])):
            words["label"] = home.words(one["label"], cites)  # another writes itself, under the reader's own names
        dated = {key: own.get(key) for key in ("when", "ends", "when_zone", "time_role")}
        child = shown["entities"][one["joins"]]["attrs"] if one["states"] == link_engine.PARENT_OF and one["joins"] else None
        if keep.births and child is not None and wallhidden.living(child, own.get("when") or child.get("born")):
            # the day somebody became a parent is the day the child was born, and the words may say which
            told_of = [key for key, value in words.items() if re.search(r"\d", str(value or ""))]
            parcel.left["birth dates of the living"] += len(told_of)
            words.update(dict.fromkeys(told_of, ""))
        if any(home.born(ident, own.get("when")) for ident in (one["about"], one["joins"])):
            dated = {}  # as is the day of a first name
            parcel.left["birth dates of the living"] += 1
        parcel.add_statement(
            one["states"], one["about"], wallscene.other_end(one["states"], one["joins"], one["at"]), ident=one["id"],
            cites=[names[ident] for ident in cites if ident in names], contradicts=[ident for ident in one["contradicts"] if ident in told],
            **{key: own.get(key) for key in ("count", "condition", "confidence")}, **dated,
            value=home.words(own.get("value"), cites), **words,
        )
    settle(parcel, shown, ties)
    parcel.spec = _layout(spec, parcel, keep, home)
    return parcel


def _going(case: Case, parcel: Parcel, shown: Mapping[str, Any], home: Withheld) -> tuple[dict[str, dict[str, Any]], dict[str, bytes]]:
    """The cards that leave, and the picture of each that has one to show."""
    going: dict[str, dict[str, Any]] = {}
    pictures: dict[str, bytes] = {}
    for ident, entity in shown["entities"].items():
        if ident in home.cards:
            continue
        if entity["status"] != "confirmed":
            parcel.left["suggestions nobody kept yet"] += 1
            continue
        picture = _picture(case, entity["picture"])
        if picture is not None and ident in home.unpictured:
            picture = None
            parcel.left["photos that would show one"] += 1
        if not travels(entity["type"]) and (entity["type"] not in PICTURED or picture is None):
            parcel.left["cards that only open in this case"] += 1
            continue
        going[ident] = entity
        if picture is not None:
            pictures[ident] = picture
    return going, pictures


def _leaving(parcel: Parcel, shown: Mapping[str, Any], home: Withheld, going: Collection[str]) -> list[dict[str, Any]]:
    """The statements that leave: those of which every end does."""
    out = []
    for one in shown["statements"]:
        if one["status"] != "confirmed":
            parcel.left["suggestions nobody kept yet"] += 1
        elif all(end in going for end in (one["about"], wallscene.other_end(one["states"], one["joins"], one["at"])) if end):
            if one["id"] in home.homes.ties:
                parcel.left["homes"] += 1
            else:
                out.append(one)
    return out


def _named(parcel: Parcel, sources: Mapping[str, Mapping[str, Any]], keep: Keep, home: Withheld) -> dict[str, str]:
    """Put in the sources of what leaves, and no other: `{id in the case: id in the file}`."""
    people = [ident for ident, source in sources.items() if source["type"] == "person"]
    names: dict[str, str] = {}
    for at, (ident, source) in enumerate(sources.items(), 1):
        names[ident] = f"q{at}"
        if ident in home.witnesses:
            parcel.add_source(names[ident], home.witnesses[ident], witness=True)
        elif ident in people:
            parcel.add_source(names[ident], home.words(source["label"]), witness=True, who=ident if ident in parcel.things else "")
        else:
            said = {} if keep.sources else {"by": home.words(source["by"]), "at": source["at"], "url": home.words(source["url"])}
            parcel.add_source(names[ident], "" if keep.sources else home.words(source["label"]), reliability=source["reliability"], **said)
    if keep.sources:
        parcel.left["names of sources"] += len(sources) - len(people)
    return names


def _ends(one: Mapping[str, Any], things: Mapping[str, Any]) -> dict[str, list[Mapping[str, Any]]]:
    """A statement's ends as `statements.sentence` reads them. Where it happened may have no card."""
    return {key: [things[one[key]]] for key in ("about", "joins", "at") if one[key] in things}


def _picture(case: Case, rel: str | None) -> bytes | None:
    if not rel:
        return None
    try:
        path = case.resolve_inside(rel)
        return redrawn(path.read_bytes()) if path.stat().st_size <= MAX_PICTURE_BYTES else None
    except (CaseError, OSError):
        return None


def _layout(spec: dict[str, Any], parcel: Parcel, keep: Keep, home: Withheld) -> dict[str, Any]:
    """The wall's layout with only what leaves in it. The camera is the sender's screen."""
    held = parcel.things
    people, orbat, family = spec["people"], spec["orbat"], spec["family"]
    free, lines, groups = people["free"], people["lines"], people["groups"]
    pinned, beside = orbat["notes"], family["notes"]
    if keep.notes:
        parcel.left["notes on the wall"] += len(free) + len(lines) + len(pinned) + len(beside)
        free, lines, pinned, beside = [], [], [], []
        # who is framed together is the layout; what the analyst calls them is a note
        parcel.left["names of groups"] += sum(bool(group["name"]) for group in groups)
        groups = [{**group, "name": ""} for group in groups]
    free = [card for card in free if home.words(card["text"]) or not card["text"]]
    # one about somebody who stays behind says who they are by its words: it stays with them
    pinned, beside = ([note for note in notes if home.words(note["text"]) and note["on"] in (None, *held)] for notes in (pinned, beside))
    lines = [{**one, "text": home.words(one["text"])} for one in lines]
    ends = {*held, *(card["id"] for card in free)}

    def only(ids: Iterable[str]) -> list[str]:
        return [ident for ident in ids if ident in ends]

    # its switches: a program can write anything else there, and nothing says what
    show: dict[str, Any] = {key: value for key, value in spec["show"].items() if isinstance(value, (int, float, str)) and not home.tells(value)}
    if isinstance(apart := spec["show"].get("apart"), list):  # pairs of sightings, by the ids of the two
        said = {one["id"] for one in parcel.statements}
        show["apart"] = [pair for pair in apart if said.issuperset(str(pair).split())]
    return {
        **spec, "show": show,
        "people": {
            "cards": {ident: card for ident, card in people["cards"].items() if ident in held},
            "groups": [{**group, "name": home.words(group["name"]), "of": only(group["of"])} for group in groups if only(group["of"])],
            "free": free, "lines": [one for one in lines if {one["from"], one["to"]} <= ends], "hidden": [],
        },
        "orbat": {
            "roots": only(orbat["roots"]), "hidden": only(orbat["hidden"]), "loose": only(orbat["loose"]),
            "sides": {ident: side for ident, side in orbat["sides"].items() if ident in held},
            "folds": {ident: fold for ident, fold in orbat["folds"].items() if ident in held},
            "order": {ident: only(units) for ident, units in orbat["order"].items() if ident in held},
            "notes": pinned,
        },
        "family": {"roots": only(family["roots"]), "folds": {ident: fold for ident, fold in family["folds"].items() if ident in held}, "notes": beside},
        "camera": {},
    }


#: The kinds of thing a parcel counts by name, in the order they are listed.
_KINDS = (("person", "person", "people"), ("organization", "unit or organization", "units and organizations"),
          ("place", "place", "places"))


def inside(parcel: Parcel) -> list[dict[str, Any]]:
    """What a parcel holds, to be read before it leaves: each kind counted, and named."""
    rows: list[dict[str, Any]] = []

    def row(one: str, many: str, names: list[str], count: int | None = None) -> None:
        total = len(names) if count is None else count
        if total:
            rows.append({"count": total, "what": one if total == 1 else many, "names": names[:500]})

    listed = {type_ for type_, _, _ in _KINDS}
    for type_, one, many in _KINDS:
        row(one, many, [thing["label"] for thing in parcel.things.values() if thing["type"] == type_])
    row("other thing", "other things", [thing["label"] for thing in parcel.things.values() if thing["type"] not in listed])
    row("tie", "ties", [], len(parcel.ties))
    row("dated or sourced statement", "dated or sourced statements", [], len(parcel.statements))
    named = [source["label"] for source in parcel.sources.values() if source["label"]]
    row("source", "sources", named, len(parcel.sources))
    row("picture", "pictures", [], len(parcel.pictures))
    if parcel.spec:
        people = parcel.spec["people"]
        notes = (*people["free"], *parcel.spec["orbat"]["notes"], *parcel.spec["family"]["notes"])
        row("note on the wall", "notes on the wall", [note["text"] for note in notes])
        row("line drawn on the wall", "lines drawn on the wall", [one["text"] for one in people["lines"] if one["text"]], len(people["lines"]))
        row("group of cards", "groups of cards", [group["name"] for group in people["groups"] if group["name"]], len(people["groups"]))
    return rows
