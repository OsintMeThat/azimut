"""Write what the analyst accepted from a file, all of it or none, and take it back in one press.

`wallexchange_compare.plan` said line by line what the file would change. This writes the lines
kept, once every disagreement has an answer and every doubtful match is settled, and only if the
case is still the one that was compared.

**The sender is a source.** Everything stated here cites the file, filed as a report under the
sender's name, beside the sources the file names itself. A second file from the same person is a
second source; the same file brought in again is the same one.

**Nothing of the case is written over unseen.** Where the two disagree on a tie and the analyst
kept both, the two become statements that contradict each other; where theirs was chosen, what the
case held is ruled out rather than deleted. A field of the form holds one value, so the other goes
in the note, with where it came from.

**One press takes it back** (`undo`): what was made goes to the Trash as one group, and what was
changed is put back, except where somebody changed it again since. `redo` is the same press the
other way, with the file read again for the pictures.
"""

from __future__ import annotations

import contextlib
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from functools import cached_property
from io import BytesIO
from typing import TYPE_CHECKING, Any

from ..workspace import CaseError
from . import echelon, entity_images, media, satellite, statements, trash, wallscene
from . import links as link_engine
from .wallexchange import PICTURED, RATED, RATING, RULED_OUT, SAID, WITNESS, ExchangeError, Parcel, temporal
from .wallexchange_compare import Plan, Said, noted, plan
from .walls import MAX_ROOTS

if TYPE_CHECKING:
    from ..workspace import Case

#: Who filed it, in the provenance of everything a file brought.
BY = "wall-import"
#: The attribute naming the file a source stands for, by its SHA-256.
FILE = "wall_file"
_PARENT, _PARTNER, _PART_OF = link_engine.PARENT_OF, link_engine.PARTNER_OF, link_engine.PART_OF


class _Landing:
    """One file being written. `receipt` is all an undo needs."""

    def __init__(self, case: Case, held: Plan, choices: Mapping[str, str], sha: str, year: str) -> None:
        self.case, self.plan, self.parcel, self.sha, self.year = case, held, held.parcel, sha, year
        self.pick = {line["id"]: choices.get(line["id"], line["pick"]) for line in held.lines}
        self.adds = {line["thing"]: line["adds"] for line in held.lines if line.get("adds")}
        #: What each thing of the file is in the case.
        self.ids: dict[str, str] = {ident: one.ours for ident, one in held.matches.items() if one.ours}
        self.made: list[str] = []
        #: The ties made, in order: a dict to look one up in.
        self.links: dict[str, None] = {}
        self.fields: dict[str, dict[str, list[Any]]] = defaultdict(dict)
        #: What changed on a tie the case already had: `{tie: {field: [before, after]}}`.
        self.rated: dict[str, dict[str, list[Any]]] = defaultdict(dict)
        #: The statement each of the file's became.
        self.said: dict[str, str] = dict(held.known)
        self.images: list[list[str]] = []
        self.skipped: Counter[str] = Counter()
        self.cited: dict[str, str] = {}
        self.source = ""
        self.stated = 0
        self.closed = _closed(case, held, self.pick)

    # -- the pieces

    def _made(self, type_: str, label: str, attrs: Mapping[str, Any]) -> str:
        said = {key: value for key, value in attrs.items() if value not in (None, "")}
        if type_ == "place" and "lat" in said:
            entity = satellite.save_place(self.case, said.pop("lat"), said.pop("lon"), title=label, by=BY, extra_attrs=said)
        else:
            entity = self.case.add_entity(type_, label, attrs=said, by=BY)
        self.made.append(entity["id"])
        return str(entity["id"])

    def sender(self) -> str:
        """The file itself, as the source of what it says: filed once, when something first cites it."""
        if not self.source:
            filed = self.case.find_entity(attr=FILE, value=self.sha)
            self.source = filed["id"] if filed else self._made("publication", self.parcel.title or "A wall brought in", {
                "author": self.parcel.sender, "year": self.year, "medium": "Report", "notes": self.parcel.word, FILE: self.sha})
        return self.source

    def _source(self, ident: str) -> str | None:
        """A source the file names, as one of the case: the one it already has, or a new one."""
        if ident not in self.cited:
            said = self.parcel.sources[ident]
            if said["witness"]:
                if (told := self._witness(ident, said)) is None:
                    return None
                self.cited[ident] = told
                return told
            if not said["label"] and not said["url"]:
                return None  # its name was kept back: the sender answers for it
            type_, known = ("bookmark", said["url"]) if said["url"] else ("publication", said["label"])
            if (type_, known) not in self.filed:
                self.filed[(type_, known)] = self._made(type_, said["label"] or said["url"], {
                    "url": said["url"], "author": said["by"], "published_at": said["at"], "reliability": said["reliability"],
                } if said["url"] else {"author": said["by"], "year": said["at"][:4]})
            self.cited[ident] = self.filed[(type_, known)]
        return self.cited[ident]

    def _witness(self, ident: str, said: Mapping[str, Any]) -> str | None:
        """Who told it, as a person of the case: the one on their card, the only one of that name,
        or a new one. One the file does not name is this file's own, so that "Witness 1" of two
        files are two."""
        if said["who"] in self.parcel.things:
            return self.ids.get(said["who"])  # none when their card was left out: the sender answers for it
        name = str(said["label"])
        if WITNESS.fullmatch(name):
            known = f"{self.sha}:{ident}"
            filed = self.case.find_entity(attr=FILE, value=known)
            return filed["id"] if filed else self._made("person", f"{name} ({self.parcel.title or 'a file'})", {FILE: known})
        same = self.people.setdefault(echelon.fold(name), [])
        if len(same) != 1:
            same[:] = [self._made("person", name, {})]
        return same[0]

    @cached_property
    def people(self) -> dict[str, list[str]]:
        """The people of the case by name."""
        out: dict[str, list[str]] = defaultdict(list)
        for ident, label in self.case.labels_of_type("person"):
            out[echelon.fold(label)].append(ident)
        return out

    @cached_property
    def filed(self) -> dict[tuple[str, str], str]:
        """The case's own sources a file may name again: a page by its address, a report by its title.
        Read once: a file cites thousands."""
        pages = self.case.entities_by_ids([ident for ident, _ in self.case.labels_of_type("bookmark")])
        out = {("bookmark", str(row["attrs"]["url"])): str(row["id"]) for row in reversed(pages) if (row.get("attrs") or {}).get("url")}
        return out | {("publication", label): ident for ident, label in reversed(self.case.labels_of_type("publication"))}

    def _patch(self, entity_id: str, key: str, before: Any, after: Any) -> None:
        self.case.update_entity(entity_id, {"attrs": {key: after}})
        # changed twice in one landing, it still goes back to what it was before the first
        first = self.fields[entity_id].get(key, [before])[0]
        self.fields[entity_id][key] = [first, after]

    def _claim(self, label: str, attrs: Mapping[str, Any], about: str, other: tuple[str, str] | None = None,
               cites: Iterable[str] = (), *, theirs: bool = True) -> str:
        """One statement, citing the file and what the file cites; or the case's own, said again."""
        sources = [self.sender(), *(held for ident in cites if (held := self._source(ident)))] if theirs else []
        claim = self.case.save_temporal_claim(
            entity_id=None, label=label[:300], attrs={key: value for key, value in attrs.items() if value not in (None, "")},
            connectors={"about": [about], **({other[0]: [other[1]]} if other else {}), "cites": list(dict.fromkeys(sources))}, by=BY)["entity"]
        self.made.append(claim["id"])
        self.stated += theirs
        return str(claim["id"])

    def _against(self, one: str, two: str) -> None:
        # a line between two of the case's own goes with either end; between one made here and one
        # that was there, it goes with the one made here
        self.case.add_link(one, two, link_engine.CONTRADICTS, by=BY, unique=True)

    # -- the lines

    def things(self) -> None:
        for ident, thing in self.parcel.things.items():
            keep = self.pick.get(f"thing:{ident}") == "add"
            ours = self.ids.get(ident)
            if ours is None:
                if keep and thing["type"] not in PICTURED:
                    self.ids[ident] = self._made(thing["type"], thing["label"], thing["attrs"])
                continue
            row = self.plan.mine.rows[ours]
            own = row.get("attrs") or {}
            for key, value in (self.adds.get(ident) or {}).items() if keep else ():
                if key == "picture":
                    continue
                if key in ("aliases", "notes") and own.get(key):
                    value = f"{own[key]}{'; ' if key == 'aliases' else chr(10)}{value}"
                self._patch(ours, key, own.get(key), value)

    def fields_said(self) -> None:
        """Where a field of the form differs: the value chosen, and the other one in the note."""
        for ident, held in self.plan.against.items():
            pick = self.pick.get(ident)
            if "field" not in held or pick not in ("mine", "theirs"):
                continue
            entity_id, key = held["entity"], held["field"]
            row = self.plan.mine.rows[entity_id]
            other = held["theirs"]
            said = f"in “{self.parcel.title}”{f', from {self.parcel.sender}' if self.parcel.sender else ''}"
            if pick == "theirs":
                self._patch(entity_id, key, held["value"], other)
                other, said = held["value"], f"here, before “{self.parcel.title}”"
            before = self.fields.get(entity_id, {}).get("notes", [None, (row.get("attrs") or {}).get("notes")])[1]
            told = f"{noted(row['type'], key, other)} {said}."
            self._patch(entity_id, "notes", before, f"{before}\n{told}" if before else told)

    def _kept(self, pictured: bool) -> list[tuple[str, Said, str]]:
        """The ties and statements to write, those of a photo card or the others."""
        return [(at, said, pick) for at, said in self.plan.said.items() if (pick := self.pick.get(f"fact:{at}")) in ("add", "theirs", "both")
                and any(self.parcel.things[end]["type"] in PICTURED for end in (said.about, said.other) if end) == pictured]

    def facts(self, pictured: bool) -> None:
        """The ties and statements, those of a photo card once the photo is filed."""
        for at, said, pick in self._kept(pictured):
            if not all(end in self.ids for end in (said.about, said.other) if end):
                self.skipped["ties to something left out"] += 1
            elif at in self.closed:
                self.skipped["ties that would make somebody their own ancestor"] += 1
            else:
                self._fact(said, pick, self.plan.against.get(f"fact:{at}"))

    def _fact(self, said: Said, pick: str, against: Mapping[str, Any] | None) -> None:
        about, other, one = self.ids[said.about], self.ids[said.other] if said.other else None, said.one
        if about == other:
            self.skipped["ties of a thing to itself"] += 1
            return
        if not said.stated:
            assert other is not None  # a verb with no statement of its own always has two ends
            self._tie(said.states, about, other, one["confidence"], against)
            return
        entry = statements.statement_type(said.states)
        assert entry is not None
        # words nobody typed are written again, under the case's own names
        claim = self._claim(one["label"] or said.text, {key: one[key] for key in SAID}, about,
                            (entry.target, other) if other else None, one["cites"])
        if one["id"]:
            self.said[one["id"]] = claim
        if against is None:
            self._stopped(said, about, other)
            return
        ours = against["statement"]
        if pick == "both":
            self._against(claim, ours or self._restated(said, about, against["target"], against["link"]))
        elif against["same"] or _starts(against["start"]) >= _starts(against["theirs"]):
            # theirs begins no later, so the case's would still answer: it is ruled out, not deleted
            if ours:
                self._patch(ours, "confidence", self.plan.mine.facts.claims[ours].get("confidence"), "refuted")
                self._against(claim, ours)
            else:
                self._rate(against["link"], link_engine.REFUTED)

    def _rate(self, link: str, sure: int | None) -> None:
        """How sure a tie of the case is, changed: twice in one landing, it still goes back to the first."""
        before = self.rated[link].get("confidence", [(self.case.get_link(link) or {}).get("confidence")])[0]
        self.case.update_link(link, {"confidence": sure})
        self.rated[link]["confidence"] = [before, sure]

    def _stopped(self, said: Said, about: str, other: str | None) -> None:
        """Theirs says when it ended and the case's own does not: without that day the case's
        would go on answering after it."""
        one, entry = said.one, statements.statement_type(said.states)
        assert entry is not None
        for held in self.plan.open.get(f"fact:{said.at}", ()):
            end = str(one["when"]).rpartition("/")[2]
            if held.link:
                if not one["ends"] and other:  # dated, theirs leaves the undated tie answering beside it
                    attrs = {"states": said.states, "value": one["value"], "when": end, "ends": True, "confidence": one["confidence"]}
                    rows = {**self.plan.mine.rows, **{row["id"]: row for row in self.case.entities_by_ids([about, other])}}
                    self._claim(statements.sentence(attrs, {"about": [rows[about]], entry.target: [rows[other]]}), attrs, about,
                                (entry.target, other), one["cites"])
                continue
            raw = (held.claim["when"] or {}).get("raw")
            if raw is None and entry.stopped:
                self._patch(held.statement, "ends", None, True)
                self._patch(held.statement, "when", None, end)
            elif raw is None:  # a name has no word for the day it stopped: theirs says from when as well
                self._patch(held.statement, "when", None, one["when"])
            elif closed := temporal(f"{raw}/{end}"):
                self._patch(held.statement, "when", raw, closed)

    def _restated(self, said: Said, about: str, target: str, link: str) -> str:
        """An undated tie of the case as a statement, so that another can contradict it."""
        entry = statements.statement_type(said.states)
        assert entry is not None
        rows = self.plan.mine.rows
        row = self.case.get_link(link) or {}
        attrs = {"states": said.states, "value": row.get("nature"), "confidence": RATED.get(row.get("confidence") or 0, "")}
        return self._claim(statements.sentence(attrs, {"about": [rows[about]], entry.target: [rows[target]]}),
                           attrs, about, (entry.target, target), theirs=False)

    def _tie(self, type_: str, start: str, end: str, confidence: Any, against: Mapping[str, Any] | None) -> None:
        """A tie no statement says: what a photo shows, what stands where."""
        if against is not None:  # they ruled out what the case holds
            self._rate(against["link"], link_engine.REFUTED)
            return
        try:
            link = link_engine.add_relation(self.case, start, end, type_, by=BY)
        except CaseError:
            self.skipped["ties the case could not read"] += 1
            return
        had = self.plan.mine.links.get(link["id"])
        if had == "suggested":  # a program had proposed it, and the file bears it out
            self.rated[link["id"]]["status"] = [had, "confirmed"]
        if had == "confirmed" and link.get("confidence") in RULED_OUT and confidence not in RULED_OUT:
            self._rate(link["id"], RATING.get(confidence))
        if had is not None or link["id"] in self.links:
            return
        self.links[link["id"]] = None
        if sure := RATING.get(confidence):
            self.case.update_link(link["id"], {"confidence": sure})

    def disputes(self) -> None:
        """What the file's own statements contradict among themselves, the case's words for them
        included. Two the case already held stay as they were: an undo would not find that line."""
        made = set(self.made)
        for one in self.parcel.statements:
            for other in one["contradicts"]:
                pair = self.said.get(one["id"]), self.said.get(other)
                if pair[0] and pair[1] and pair[0] != pair[1] and not made.isdisjoint(pair):
                    self._against(pair[0], pair[1])

    def pictures(self) -> None:
        """The pictures, once the rest stands: one that cannot be written is counted, and loses
        nothing else. The case is not held: drawing 1,500 of them takes a minute."""
        made = set(self.made)
        for ident, data in self.parcel.pictures.items():
            thing, new = self.parcel.things[ident], ident not in self.ids
            if self.pick.get(f"thing:{ident}") != "add":
                continue
            try:
                if thing["type"] in PICTURED and new:
                    source = {"type": "upload", "original_name": thing["label"]}
                    self.ids[ident] = media.import_rendered_bytes(self.case, data, thing["label"], ".webp", source, by=BY)["entity"]["id"]
                    self.made.append(self.ids[ident])
                elif thing["type"] not in PICTURED and entity_images.supports(thing["type"]) \
                        and (self.ids[ident] in made or "picture" in (self.adds.get(ident) or {})):
                    images = entity_images.import_photo(self.case, self.ids[ident], BytesIO(data), thing["label"])["images"]
                    if self.ids[ident] not in made:
                        self.images.append([self.ids[ident], images[-1]["id"], ident])
            except Exception:  # whatever it is, the facts are in, and only the receipt takes them back
                self.skipped["pictures that could not be written"] += 1

    def pictured(self) -> dict[str, Any]:
        """The ties of the pictures, and the receipt of the whole: without them where they cannot be written."""
        stood, stated, source = self.receipt(), self.stated, self.source
        if not any(thing["type"] in PICTURED for thing in self.parcel.things.values()):
            return stood
        try:
            with self.case.lock, self.case.batch():
                self.facts(pictured=True)
        except Exception:  # as above
            self.skipped["ties of pictures that could not be written"] += len(self._kept(pictured=True))
            self.stated, self.source = stated, source
            return stood
        return self.receipt()

    def receipt(self) -> dict[str, Any]:
        return {"made": list(self.made), "links": list(self.links), "fields": {ident: dict(held) for ident, held in self.fields.items() if held},
                "rated": {ident: dict(held) for ident, held in self.rated.items() if held}, "images": list(self.images)}


def _starts(day: int | None) -> float:
    return float("-inf") if day is None else day


def _closed(case: Case, held: Plan, pick: Mapping[str, Any]) -> set[str]:
    """The parent ties of the file that would close a line of descent on itself.

    Read once over the file and what the case holds of the same people, rather than walked per
    tie: whoever has no child cannot be on a loop, nor whoever then has none, and so on up, and
    the same from the top down. What is left turns in circles, and none of it is written.
    """
    ends = {ident: one.ours or f"new:{ident}" for ident, one in held.matches.items()}
    mine = [(at, ends[said.about], ends[str(said.other)]) for at, said in held.said.items()
            if said.states == _PARENT and said.one["confidence"] not in RULED_OUT and pick.get(f"fact:{at}") in ("add", "theirs", "both")]
    edges = {(start, end) for _, start, end in mine}
    reader, asked = wallscene.Reader(case), set()
    frontier = {end for pair in edges for end in pair if not end.startswith("new:")}
    while frontier:
        asked |= frontier
        ties = reader.level(frontier, [_PARENT])
        below = {(tie["from"], tie["to"]) for tie in ties if tie["from"] in frontier and wallscene.counts(tie)}
        below |= {(one.about[0], one.joins[0]) for ident in frontier for one in reader.stated(ident)
                  if one.states == _PARENT and one.about[:1] == [ident] and one.joins and one.attrs.get("confidence") not in RULED_OUT}
        edges |= below
        frontier = {child for _, child in below} - asked
    for one, two in ((0, 1), (1, 0)):
        while True:
            still = {edge[one] for edge in edges}
            kept = {edge for edge in edges if edge[two] in still}
            if len(kept) == len(edges):
                break
            edges = kept
    return {at for at, start, end in mine if (start, end) in edges}


def land(case: Case, parcel: Parcel, *, matches: Mapping[str, str | None], choices: Mapping[str, str], digest: str,
         sha: str, year: str) -> dict[str, Any]:
    """Write the lines kept, in one transaction, then the pictures. Once the first is written the
    receipt always comes back: without it nothing could be undone."""
    with case.lock:
        held = plan(case, parcel, matches)
        if held.digest != digest:
            raise ExchangeError("the case changed since this was compared; look at it again before bringing it in", 409)
        open_ = [line for line in held.lines if line["unsure"] or (line["state"] == "clash" and choices.get(line["id"]) not in line["choices"])]
        if open_:
            raise ExchangeError(f"{len(open_)} {'line is' if len(open_) == 1 else 'lines are'} still to be decided")
        landing = _Landing(case, held, choices, sha, year)
        with case.batch():
            landing.things()
            landing.fields_said()
            landing.facts(pictured=False)
            landing.disputes()
    landing.pictures()
    receipt = landing.pictured()
    made = set(receipt["made"])
    return {
        "source": landing.source or None, "layout": layout_of(landing), "receipt": receipt,
        "counts": {"things": sum(1 for ident, one in landing.ids.items() if one in made), "facts": landing.stated + len(receipt["links"]),
                   "matched": sum(1 for one in held.matches.values() if one.ours)},
        "skipped": [{"what": what, "count": count} for what, count in landing.skipped.most_common()],
    }


# -- where it goes on the wall --------------------------------------------------------------


def view_of(parcel: Parcel) -> str:
    """The reading of a wall a file is best seen in."""
    if parcel.spec is not None:
        return str(parcel.spec["view"])
    if parcel.kind == "list":
        if all(thing["type"] == "organization" for thing in parcel.things.values()):
            return "orbat"
        return "family" if any(tie["type"] == _PARENT for tie in parcel.ties) else "people"
    return {"units": "orbat", "gedcom": "family"}.get(parcel.kind, "people")


def layout_of(landing: _Landing) -> dict[str, Any]:
    """The part of a wall's layout this file fills, under the case's ids. Cards the file gives no
    place for are named in `place`: the browser finds them one."""
    parcel, ids = landing.parcel, landing.ids
    if parcel.spec is not None:
        return _their_layout(parcel, ids)
    units = [ident for ident, thing in parcel.things.items() if ident in ids and thing["type"] == "organization"]
    commands = [(one["about"], one["joins"]) for one in parcel.statements if one["states"] == _PART_OF and one["confidence"] not in RULED_OUT]
    commands += [(tie["from"], tie["to"]) for tie in parcel.ties if tie["type"] == _PART_OF and tie["confidence"] not in RULED_OUT]
    under, over = {unit for unit, above in commands if above in ids}, {above for _, above in commands}
    forces = parcel.kind == "units" or (parcel.kind == "list" and view_of(parcel) == "orbat")
    tops = [ident for ident in units if ident not in under and (forces or ident in over)]
    families = _families(parcel, ids)
    cards = [] if forces or parcel.kind == "gedcom" else [ident for ident in parcel.things if ident in ids]
    return {
        "view": view_of(parcel), "day": None, "cards": {},
        "place": list(dict.fromkeys(ids[ident] for ident in cards)), "groups": [], "free": [], "lines": [],
        "roots": list(dict.fromkeys(ids[ident] for ident in tops))[:MAX_ROOTS], "loose": [],
        "sides": {ids[ident]: side for ident, side in parcel.sides.items() if ident in ids}, "folds": {}, "order": {},
        "pinned": [], "beside": [],
        "family": list(dict.fromkeys(ids[ident] for ident in families))[:MAX_ROOTS],
    }


def _families(parcel: Parcel, ids: Mapping[str, str]) -> list[str]:
    """One person of each family of the file, the first it names: the tree is drawn from there."""
    near: dict[str, set[str]] = defaultdict(set)
    pairs = [(tie["from"], tie["to"]) for tie in parcel.ties if tie["type"] in (_PARENT, _PARTNER) and tie["confidence"] not in RULED_OUT]
    pairs += [(one["about"], one["joins"]) for one in parcel.statements if one["states"] in (_PARENT, _PARTNER) and one["confidence"] not in RULED_OUT]
    for start, end in pairs:
        if start in ids and end in ids:
            near[start].add(end)
            near[end].add(start)
    seen: set[str] = set()
    out: list[str] = []
    for ident in parcel.things:
        if ident not in near or ident in seen:
            continue
        out.append(ident)
        frontier = [ident]
        while frontier:
            current = frontier.pop()
            if current not in seen:
                seen.add(current)
                frontier += near[current]
    return out


def _their_layout(parcel: Parcel, ids: Mapping[str, str]) -> dict[str, Any]:
    """The sender's arrangement under the case's ids. Their notes and lines get names of their
    own, which cannot be those of a note already on the wall."""
    assert parcel.spec is not None
    people, orbat, family = parcel.spec["people"], parcel.spec["orbat"], parcel.spec["family"]
    own = {card["id"]: f"n{uuid.uuid4().hex[:12]}" for card in people["free"]}
    held = {**ids, **own}

    def only(idents: Iterable[str]) -> list[str]:
        return list(dict.fromkeys(held[ident] for ident in idents if ident in held))

    def keyed(values: Mapping[str, Any], to: Callable[[Any], Any] = lambda value: value) -> dict[str, Any]:
        return {ids[ident]: to(value) for ident, value in values.items() if ident in ids}

    def about(notes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [{**note, "id": f"n{uuid.uuid4().hex[:12]}", "on": ids.get(note["on"])} for note in notes if note["on"] is None or note["on"] in ids]

    return {
        "view": view_of(parcel), "day": parcel.spec["day"], "cards": keyed(people["cards"]), "place": [],
        "groups": [{**group, "id": f"g{uuid.uuid4().hex[:12]}", "of": only(group["of"])} for group in people["groups"] if only(group["of"])],
        "free": [{**card, "id": own[card["id"]]} for card in people["free"]],
        "lines": [{**one, "id": f"l{uuid.uuid4().hex[:12]}", "from": held[one["from"]], "to": held[one["to"]]}
                  for one in people["lines"] if one["from"] in held and one["to"] in held],
        "roots": only(orbat["roots"]), "loose": only(orbat["loose"]), "sides": keyed(orbat["sides"]), "folds": keyed(orbat["folds"]),
        "order": keyed(orbat["order"], only), "family": only(family["roots"]),
        "pinned": about(orbat["notes"]), "beside": about(family["notes"]),
    }


# -- one press back, and forward ------------------------------------------------------------


def _swap(case: Case, receipt: Mapping[str, Any], back: bool) -> int:
    """Put each changed field, rating and status to its other value, where nobody changed it since."""
    kept = 0
    for ident, fields in receipt["fields"].items():
        entity = case.get_entity(ident)
        if entity is None:
            continue
        for key, (before, after) in fields.items():
            now, then = (after, before) if back else (before, after)
            if (entity["attrs"].get(key) or None) == (now or None):
                case.update_entity(ident, {"attrs": {key: then}})
            else:
                kept += 1
    for ident, fields in receipt["rated"].items():
        link = case.get_link(ident)
        if link is None:
            continue
        for key, (before, after) in fields.items():
            now, then = (after, before) if back else (before, after)
            if (link["provenance"]["status"] if key == "status" else link.get(key)) == now:
                case.update_link(ident, {key: then})
            else:
                kept += 1
    return kept


def undo(case: Case, receipt: Mapping[str, Any], delete: Callable[[Case, list[str]], dict[str, Any]]) -> dict[str, Any]:
    """Take one landing back: what it made to the Trash, what it changed as it was.

    `delete` is the door every delete goes through. Only what a file brought in goes by it: a
    receipt that names anything else is answered as if it did not.
    """
    with case.lock:
        rows = {row["id"]: row for row in case.entities_by_ids(list(receipt["made"]))}
        made = [ident for ident in receipt["made"] if (rows.get(ident) or {}).get("provenance", {}).get("by") == BY]
        links = [link for ident in receipt["links"] if (link := case.get_link(ident)) and link["provenance"]["by"] == BY]
        with case.batch():
            for link in links:
                case.remove_link(link["id"])
            kept = _swap(case, receipt, back=True)
        for entity_id, image_id, _ in receipt["images"]:
            with contextlib.suppress(CaseError):
                entity_images.detach(case, entity_id, image_id)
        group = delete(case, made)["trash"] if made else None
    return {"trash": group, "links": links, "kept": kept}


def redo(case: Case, parcel: Parcel, receipt: Mapping[str, Any], group: str | None, links: list[dict[str, Any]]) -> dict[str, Any]:
    """Bring back what `undo` took: the Trash group with its ids, the ties and the changes."""
    with case.lock:
        if group:
            trash.restore(case, group)
        with case.batch():
            case.reinsert([], [link for link in links if link["type"] in wallscene.drawn_types() and (link.get("provenance") or {}).get("by") == BY])
            _swap(case, receipt, back=False)
    images = []
    for entity_id, image_id, ident in receipt["images"]:
        if ident in parcel.pictures and case.get_entity(entity_id) is not None:
            with contextlib.suppress(Exception):  # the rest is back, and the receipt with it
                again = entity_images.import_photo(case, entity_id, BytesIO(parcel.pictures[ident]), parcel.things[ident]["label"])
                image_id = again["images"][-1]["id"]
        images.append([entity_id, image_id, ident])
    return {"receipt": {**receipt, "images": images}}
