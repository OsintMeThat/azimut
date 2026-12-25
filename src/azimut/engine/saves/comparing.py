"""Two people's states of a case put together from the one both started from.

`join` is a pure function: three `Side`s and the analyst's answers in, one `Side`, the questions
left and the names that had to change out. Nothing is written here, so it is asked once to say what
is to be chosen, and again under the case's lock to say what to write (`joining`). The rules are
told in `joining`; this is where each is kept.

The order matters. First which entities are one thing (`_one_thing`), then what each is called
(`_naming`), so that the three states can be said in the same names (`carrying`). Only then is it
known who changed what, hence what stays (`_staying`), and each thing is put together
(`_together`) with its relations and photos. Two different things left under one file name send the
whole round again with one of them renamed (`_shared_names`).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import unquote

from ... import layout
from ...store.folders import ancestors
from ...workspace import CaseError
from .. import artifacts, bundles, horizon_finds, renames, satellite, statements
from .. import links as link_engine
from . import records
from .asking import Choice, shown, told
from .carrying import Name, carried
from .format import SaveError
from .sides import RECORDS, Blobs, Held, Row, Side, main_of, owned, restated
from .threeway import ABSENT, Clash, Meet, same

MINE, THEIRS = "mine", "theirs"
_OTHER = {MINE: THEIRS, THEIRS: MINE}

#: What Azimut writes on an entity by itself: a preview's path, the country of a point.
MACHINE = frozenset({"thumb", "geo"})
#: The fields that say one thing together, so one side's never go with the other's.
_POSITION = ("lat", "lon")
_WITH_POSITION = (*_POSITION, satellite.COORD_KEY, "plus_code", "coords", "geo")
_GROUPS = (("when", "when_zone"), ("states", "value", "ends"))
#: The records two people can write in at once (`records`), and the composed ones whose second
#: version can stand beside the first.
WOVEN = frozenset({"inspect-session", "wall", "library", "map-layer"})
COPIED = frozenset(
    {
        "note",
        "sheet",
        "proof",
        "post",
        "collage",
        "compare-session",
        "horizon-view",
        "map-plate",
        "map-layer",
        "wall",
        "landmark-search",
    }
)
#: The files named by a stem drawn at random or by what they were taken from, never by a title.
_UNTITLED = frozenset(
    {
        "library",
        "analysis-zones",
        "analysis-area",
        "analysis-follow-up",
        "analysis-run",
        "social-post",
        "horizon-find",
    }
)
#: What an entity rests on: a lineage, and the ends a claim ties.
_RESTS_ON = (*link_engine.CHAIN_TYPES, *link_engine.CLAIM_CONNECTION_TYPES)
#: The label of a claim that nobody typed: it is written again from its fields.
_ITS_OWN = "\x00its own words"

NOTES = f"{layout.TOOL_DIR}/notes.md"
_GRIDS = f"{layout.TOOL_DIR}/{layout.SEARCH_DIR}/"
_BENCH = f"{layout.TOOL_DIR}/{layout.horizon_work_rel()}"
_PICTURES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".bmp")
#: What a record names another thing by: an id, or a quoted path.
_ID = re.compile(r"\b[a-z]{1,3}_[0-9a-f]{10,16}\b")
_QUOTED = re.compile(r'"((?:[^"\\]|\\.)*)"')


@dataclass
class Joined:
    side: Side
    choices: list[Choice]
    renamed: list[dict[str, str]]


def join(
    start: Side,
    mine: Side,
    theirs: Side,
    blobs: Blobs,
    *,
    later: str,
    answers: Mapping[str, str] | None = None,
    who: str = "",
    me: str = "",
    virtual: bool = False,
) -> Joined:
    """``later`` is whose save came last, ``who`` and ``me`` the names they go by. ``virtual`` puts
    two older saves together to serve as a start: nothing is asked, what both changed is marked."""
    names: dict[str, Name] = {}
    paths: dict[str, str] = {}
    tries: dict[str, int] = {}
    for _ in range(50):
        work = _Joining(
            start, mine, theirs, blobs, later, dict(answers or {}), names, paths, who, me, virtual
        )
        out = work.run()
        if virtual or not work.shared_names(out, tries):
            return Joined(
                out, sorted(work.choices, key=lambda one: (one.type, one.name, one.id)), work.renamed(out)
            )
    raise SaveError(
        "two things of this case keep asking for one file name; rename one of them, then try again"
    )


class _Joining:
    def __init__(
        self,
        start: Side,
        mine: Side,
        theirs: Side,
        blobs: Blobs,
        later: str,
        answers: dict[str, str],
        names: dict[str, Name],
        paths: dict[str, str],
        who: str,
        me: str,
        virtual: bool,
    ) -> None:
        self.start, self.blobs, self.later, self.answers = start, blobs, later, answers
        self.sides = {MINE: mine, THEIRS: theirs}
        #: As they were read, before anything is carried over: what an entity was called.
        self.read = dict(self.sides)
        #: The names given so far to what shared one, and the files nobody owns that moved aside:
        #: each round adds to them.
        self.names, self.paths = names, paths
        self.who, self.me, self.virtual = who, me, virtual
        self.meets: dict[str, Meet] = {}
        self.choices: list[Choice] = []
        #: Entities made apart on both sides that are one file, and whose name stands.
        self.fused: dict[str, str] = {}
        #: An id that is gone -> the one everything of it stands on, and those of a fused pair.
        self.absorbed: dict[str, str] = {}
        self.followed: dict[str, str] = {}
        #: A composition both changed -> the side whose version stands.
        self.taken: dict[str, str] = {}
        #: Something one side deleted that stays -> that side.
        self.kept: dict[str, str] = {}
        #: Mine kept as a second thing -> the thing it is another version of.
        self.copies: dict[str, str] = {}
        self.was_named: dict[str, str] = {}
        #: The picture each side made of a composition both changed.
        self.pictures: dict[str, dict[str, Held]] = {}
        self._tied: dict[str, dict[str, list[Row]]] = {}
        self._known: dict[str, dict[str, str]] = {}

    def run(self) -> Side:
        self._one_thing()
        self._naming()
        self._staying()
        out = Side(manifest=self._manifest(), mark=self._mark())
        for ident in self._idents():
            if ident in self.stay:
                self._together(ident, out)
        self._links(out)
        self._images(out)
        self._around(out)
        self._loose(out)
        self._claims(out)
        self._finish(out)
        return out

    def meet(self, key: str) -> Meet:
        if key not in self.meets:
            answer = self.answers.get(key)
            self.meets[key] = Meet(
                answer=THEIRS if answer == "both" else answer, later=self.later, virtual=self.virtual
            )
        return self.meets[key]

    def _idents(self) -> list[str]:
        first, second = (MINE, THEIRS) if self.later == THEIRS else (THEIRS, MINE)
        return list(dict.fromkeys([*self.sides[first].entities, *self.sides[second].entities]))

    # -- one thing under two ids -------------------------------------------------------------

    def _one_thing(self) -> None:
        """Two entities that are one: folded together by the analyst on one side, or one file
        brought in by both. Every state names it by the same id from here on."""
        mine, theirs = self.sides[MINE], self.sides[THEIRS]
        same_as: dict[str, str] = {}

        def root(ident: str) -> str:
            while ident in same_as:
                ident = same_as[ident]
            return ident

        folded: dict[str, set[str]] = {}
        for by, side in self.sides.items():
            other = self.sides[_OTHER[by]]
            for old, row in side.redirects.items():
                if old in side.entities or old not in other.entities or old not in self.start.entities:
                    continue
                if self._row_changed(old, other) and self.answers.get(old) != by:
                    continue  # the other one worked on it: it is asked about, and stands until then
                if (one := root(old)) != (two := root(row["new_id"])):
                    same_as[one] = two
                folded.setdefault(by, set()).add(old)
        pairs = self._twins()
        for here, there in pairs:
            if (one := root(here)) != (two := root(there)):
                same_as[one] = two
        works = {root(subject): ident for ident, subject in self._works(mine).items()}
        for ident, subject in self._works(theirs).items():
            work = works.get(root(subject), ident)
            if work != ident and work not in theirs.entities and ident not in mine.entities:
                pairs.append((work, ident))
                if (one := root(work)) != (two := root(ident)):
                    same_as[one] = two
        if not same_as:
            return
        groups: dict[str, list[str]] = {}
        for ident in {*same_as, *same_as.values()}:
            groups.setdefault(root(ident), []).append(ident)
        fused = {ident for pair in pairs for ident in pair}
        known: dict[str, str] = {}
        for group in groups.values():
            alive = [ident for ident in group if ident in mine.entities or ident in theirs.entities]
            if not alive:
                continue

            def rank(ident: str) -> tuple[Any, ...]:
                rows = [side.entities[ident] for side in (mine, theirs) if ident in side.entities]
                gone = sum(ident in said for said in folded.values())
                return (
                    gone,
                    ident not in self.start.entities,
                    min(str(row["prov_at"]) for row in rows),
                    ident,
                )

            stands = min(alive, key=rank)
            for ident in group:
                if ident != stands:
                    known[ident] = stands
            if any(ident in fused for ident in group):
                self.fused[stands] = MINE if stands in mine.entities else THEIRS
        self.absorbed = known
        self.followed = {old: new for old, new in known.items() if old in fused}
        self.start = self._by(self.start, known, None)
        self.sides = {by: self._by(side, known, by) for by, side in self.sides.items()}
        self.fused = {
            ident: by
            for ident, by in self.fused.items()
            if all(ident in side.entities for side in self.sides.values())
            and ident not in self.start.entities
        }

    def _twins(self) -> list[tuple[str, str]]:
        """What both brought in apart: one media by its bytes, one kept post by its address."""

        def keyed(side: Side) -> dict[tuple[str, str], str]:
            out: dict[tuple[str, str], str] = {}
            for ident, row in side.entities.items():
                if (
                    row["type"] == "media"
                    and row["attrs"].get("sha256")
                    and "main" in side.parts.get(ident, {})
                ):
                    out.setdefault(("media", side.parts[ident]["main"].sha), ident)
                elif row["type"] == "social-post" and main_of(row):
                    out.setdefault(("social-post", main_of(row)), ident)
            return out

        mine, theirs = self.sides[MINE], self.sides[THEIRS]
        here, there = keyed(mine), keyed(theirs)
        return [
            (ident, there[key])
            for key, ident in here.items()
            if key in there
            and there[key] != ident
            and ident not in theirs.entities
            and there[key] not in mine.entities
        ]

    def _works(self, side: Side) -> dict[str, str]:
        """The notes taken on a file, of which a file has one: the work -> the file."""
        paths = {
            main_of(row): ident for ident, row in side.entities.items() if row["type"] in ("media", "capture")
        }
        out = {}
        for ident, row in side.entities.items():
            if row["type"] == "inspect-session":
                record = self.blobs.record(side.parts.get(ident, {}).get("main"))
                source = record.get("source") if isinstance(record, dict) else None
                subject = paths.get(str(source.get("path"))) if isinstance(source, dict) else None
                if subject is not None:
                    out[ident] = subject
        return out

    def _by(self, side: Side, known: dict[str, str], by: str | None) -> Side:
        """``side`` with the ids of ``known`` gone, everything that named them on the ones that stand."""
        out = side.copy()
        for old, new in known.items():
            row = out.entities.pop(old, None)
            if row is None:
                continue
            parts = out.parts.pop(old, {})
            into = by is not None and side.redirects.get(new, {}).get("new_id") == old
            if new not in out.entities and (old in self.followed or into):
                out.entities[new] = row
                out.parts[new] = parts
        out.links = {}
        for ident, link in side.links.items():
            ends = {end: known.get(link[end], link[end]) for end in ("from_id", "to_id")}
            if ends["from_id"] != ends["to_id"] or link["from_id"] == link["to_id"]:
                out.links[ident] = {**link, **ends}
        out.images = {}
        for (owner, image), one in side.images.items():
            out.images.setdefault(
                (known.get(owner, owner), image),
                {**one, "media_id": known.get(one["media_id"], one["media_id"])},
            )
        out.pins = {}
        for (owner, lens), place in side.pins.items():
            out.pins.setdefault((known.get(owner, owner), lens), place)
        return out

    # -- what each is called -----------------------------------------------------------------

    def _naming(self) -> None:
        """The name and the file every entity goes by, and the three states said in them."""
        mine, theirs = self.sides[MINE], self.sides[THEIRS]
        names: dict[str, Name] = {}
        for ident in {**self.start.entities, **mine.entities, **theirs.entities}:
            was, here, there = (side.entities.get(ident) for side in (self.start, mine, theirs))
            row = here or there or was
            assert row is not None
            if not any(one is not None and main_of(one) for one in (was, here, there)):
                continue
            if ident in self.names:
                names[ident] = self.names[ident]
                self.was_named[ident] = str(row["label"])
            else:
                names[ident] = self._name(ident, was, here, there)
        ids = self.followed
        self.called = names
        self.start_read = self.start
        self.start = carried(self.start, names, ids, self.blobs)
        self.renames = {
            by: {
                ident
                for ident, row in side.entities.items()
                if main_of(row)
                and ident in self.start_read.entities
                and (row["label"], main_of(row))
                != (self.start_read.entities[ident]["label"], main_of(self.start_read.entities[ident]))
            }
            for by, side in self.sides.items()
        }
        self.worded = {by: _own_words(side) for by, side in (("start", self.start), *self.sides.items())}
        self.sides = {by: carried(side, names, ids, self.blobs) for by, side in self.sides.items()}

    def _name(self, ident: str, was: Row | None, here: Row | None, there: Row | None) -> Name:
        if ident in self.fused:
            stands = here if self.fused[ident] == MINE else there
            assert stands is not None
            return Name(stands["label"], main_of(stands))
        if here is None or there is None or was is None:
            one = here or there or was
            assert one is not None
            if (
                here is not None and there is not None
            ):  # one id made on both sides: only through an older save
                return self._both_named(ident, None, here, there)
            return Name(one["label"], main_of(one))
        return self._both_named(ident, was, here, there)

    def _both_named(self, ident: str, was: Row | None, here: Row, there: Row) -> Name:
        meet = self.meet(ident)
        if here["type"] != "note":
            said = meet.value(
                ABSENT if was is None else [was["label"], main_of(was), {}],
                [here["label"], main_of(here), {}],
                [there["label"], main_of(there), {}],
                "name",
            )
            return (
                Name(str(said[0]), str(said[1]))
                if isinstance(said, list)
                else Name(here["label"], main_of(here))
            )
        label = meet.value(ABSENT if was is None else was["label"], here["label"], there["label"], "name")
        folder = meet.value(
            ABSENT if was is None else _folder(was),
            _folder(here),
            _folder(there),
            "folder",
            quiet=lambda _: True,
        )
        for one in (here, there):
            if (one["label"], _folder(one)) == (label, folder):
                return Name(str(label), main_of(one))
        source = there if label == there["label"] else here
        return Name(str(label), layout.note_rel(str(folder), PurePosixPath(main_of(source)).stem))

    # -- what stays --------------------------------------------------------------------------

    def _staying(self) -> None:
        """What is in the case in the end. One side deleted something: it goes, unless the other
        changed it, which is asked, or rests something new on it, which keeps it."""
        mine, theirs = self.sides[MINE], self.sides[THEIRS]
        self.stay = {
            ident
            for ident in {**mine.entities, **theirs.entities}
            if ident not in self.start.entities or (ident in mine.entities and ident in theirs.entities)
        }
        lost = {
            ident: by
            for by, side in self.sides.items()
            for ident in self.sides[_OTHER[by]].entities
            if ident in self.start.entities and ident not in side.entities
        }
        if not lost:
            return
        needed: list[str] = []
        for by in (MINE, THEIRS):
            needed += [ident for ident in self._leant_on(by) if lost.get(ident) == _OTHER[by]]
        self._keep(needed, lost)
        asked = [
            ident for ident, by in lost.items() if ident not in self.kept and self._changed(ident, _OTHER[by])
        ]
        self._keep([ident for ident in asked if self.answers.get(ident) != lost[ident]], lost)
        for ident in asked if not self.virtual else ():
            row = self.sides[_OTHER[lost[ident]]].entities[ident]
            self.choices.append(
                Choice(
                    ident,
                    row["type"],
                    str(row["label"]),
                    [MINE, THEIRS],
                    {"kind": "removed", "by": lost[ident]},
                )
            )

    def _keep(self, idents: Iterable[str], lost: dict[str, str]) -> None:
        """Keep things one side deleted, with what they rest on and what cannot stand without them."""
        queue = list(idents)
        while queue:
            ident = queue.pop()
            if ident in self.kept or ident not in lost:
                continue
            self.kept[ident] = lost[ident]
            self.stay.add(ident)
            keeper = _OTHER[lost[ident]]
            side = self.sides[keeper]
            queue += self._refs(keeper, ident)
            for link in self._ties(keeper).get(ident, ()):
                if link["from_id"] == ident and link["type"] in _RESTS_ON:
                    queue.append(link["to_id"])
                elif link["to_id"] == ident and _stands_on(link, side.entities.get(link["from_id"])):
                    queue.append(link["from_id"])

    def _ties(self, by: str) -> dict[str, list[Row]]:
        held = self._tied
        if by not in held:
            out: dict[str, list[Row]] = {}
            for link in self.sides[by].links.values():
                out.setdefault(link["from_id"], []).append(link)
                out.setdefault(link["to_id"], []).append(link)
            held[by] = out
        return held[by]

    def _leant_on(self, by: str) -> set[str]:
        """What the work one side did since the start rests on."""
        side, out = self.sides[by], set()
        for ident, link in side.links.items():
            if not _proposed(link) and self.start.links.get(ident) != link:
                out |= {link["from_id"], link["to_id"]}
        for key, image in side.images.items():
            if self.start.images.get(key) != image:
                out |= {key[0], str(image["media_id"] or "")}
        out |= {key[0] for key, place in side.pins.items() if self.start.pins.get(key) != place}
        for ident, row in side.entities.items():
            was = self.start.entities.get(ident)
            if was is None:
                out |= self._refs(by, ident)
            elif row["attrs"] != was["attrs"] or side.parts.get(ident) != self.start.parts.get(ident):
                # a composition made again was made of all it shows; in a list only what is new counts
                whole = row["type"] in COPIED - WOVEN - {"note", "sheet"} and side.parts.get(
                    ident
                ) != self.start.parts.get(ident)
                out |= self._refs(by, ident) - (set() if whole else self._refs("start", ident))
        for path in (NOTES, _BENCH):
            if (held := side.loose.get(path)) != self.start.loose.get(path):
                out |= self._named_in(by, self.blobs.text(held) or "") - self._named_in(
                    "start", self.blobs.text(self.start.loose.get(path)) or ""
                )
        return out

    def _refs(self, by: str, ident: str) -> set[str]:
        """The entities an entity's fields and records name, by id or by file."""
        side = self.start if by == "start" else self.sides[by]
        row = side.entities.get(ident)
        if row is None:
            return set()
        out = self._named_in(by, json.dumps(row["attrs"], ensure_ascii=False))
        for role, held in side.parts.get(ident, {}).items():
            if role != "side" and side.path(ident, role).endswith(RECORDS) and held.size <= 8 * 1024 * 1024:
                out |= self._named_in(by, self.blobs.text(held) or "")
        out.discard(ident)
        return out

    def _named_in(self, by: str, text: str) -> set[str]:
        side = self.start if by == "start" else self.sides[by]
        held = self._known
        if by not in held:
            held[by] = {ident: ident for ident in side.entities}
            for ident, row in side.entities.items():
                if main := main_of(row):
                    held[by] |= {rel: ident for rel in owned(ident, row["type"], main).values()}
        known = held[by]
        found = {known[word] for word in _words(text) if word in known}
        return found

    def _row_changed(self, ident: str, side: Side) -> bool:
        was, now = self.start.entities[ident], side.entities[ident]
        return _said(was) != _said(now) or any(
            self.start.images.get(key) != side.images.get(key)
            for key in {*self.start.images, *side.images}
            if key[0] == ident
        )

    def _changed(self, ident: str, by: str) -> bool:
        """Whether one side changed an entity, by itself rather than by what Azimut adds to it or by
        where it is filed."""
        side = self.sides[by]
        was, now = self.start.entities[ident], side.entities[ident]
        if ident in self.renames[by] or _said(was, self.worded["start"].get(ident)) != _said(
            now, self.worded[by].get(ident)
        ):
            return True
        begun, held = self.start.parts.get(ident, {}), side.parts.get(ident, {})
        for role in {*begun, *held}:
            one, two = begun.get(role), held.get(role)
            if one == two:
                continue
            if role != "side":
                return True
            before, after = (records.said_of_media(self.blobs.record(each)) for each in (one, two))
            if {**before, "folder": ""} != {**after, "folder": ""}:
                return True
        return False

    # -- one entity --------------------------------------------------------------------------

    def _together(self, ident: str, out: Side) -> None:
        here, there = (side.entities.get(ident) for side in self.sides.values())
        if here is None or there is None:
            by = THEIRS if here is None else MINE
            out.entities[ident] = self.sides[by].entities[ident]
            self._take_parts(ident, by, out)
            return
        was = self.start.entities.get(ident)
        meet = self.meet(ident)
        meet.fused = ident in self.fused
        parts = self._parts(ident, here, meet)
        row = self._row(ident, was, here, there, meet)
        if meet.clashes and self.answers.get(ident) == "both" and self._copies(ident, meet):
            self._copy(ident, out)
        out.entities[ident], out.parts[ident] = row, parts
        if meet.clashes and not self.virtual:
            self.choices.append(self._choice(ident, row, here, there, meet))

    def _take_parts(self, ident: str, by: str, out: Side) -> None:
        parts = self.sides[by].parts.get(ident)
        if parts:
            out.parts[ident] = {
                role: held for role, held in parts.items() if not role.startswith(("photo:", "small:"))
            }

    def _row(self, ident: str, was: Row | None, here: Row, there: Row, meet: Meet) -> Row:
        begun: Row = was or {}
        out: Row = {}
        for column in ("type", "prov_by", "prov_at", "prov_source"):
            out[column] = meet.value(
                begun.get(column, ABSENT), here[column], there[column], column, quiet=lambda _: True
            )
        one, two = here["prov_status"], there["prov_status"]
        out["prov_status"] = (
            one
            if one == two
            else two
            if one == begun.get("prov_status")
            else one
            if two == begun.get("prov_status")
            else "confirmed"
        )
        begun_label, ours, others = (
            self._label(by, ident, row) for by, row in (("start", was), (MINE, here), (THEIRS, there))
        )
        out["label"] = (
            here["label"] if ident in self.called else meet.value(begun_label, ours, others, "name")
        )
        out["attrs"] = self._attrs(
            ident, begun.get("attrs", {}), here["attrs"], there["attrs"], out["type"], meet
        )
        return out

    def _label(self, by: str, ident: str, row: Row | None) -> Any:
        return ABSENT if row is None else _ITS_OWN if ident in self.worded[by] else row["label"]

    def _attrs(self, ident: str, was: Row, here: Row, there: Row, type_: str, meet: Meet) -> dict[str, Any]:
        out: dict[str, Any] = {}
        tied = self.taken.get(ident)
        with_file = {"path", "thumb", "sha256", "kind"} - {
            artifacts.KINDS[type_].path_attr if type_ in artifacts.KINDS else ""
        }
        groups = {key: _WITH_POSITION for key in _WITH_POSITION} | {
            key: group for group in _GROUPS for key in group
        }
        done: set[str] = set()
        for key in dict.fromkeys([*here, *there]):
            if key in done:
                continue
            if tied and key in with_file:
                found = self.sides[tied].entities[ident]["attrs"].get(key, ABSENT)
            elif key in groups and any(group in here and group in there for group in groups[key][:2]):
                group = groups[key]
                done |= set(group)
                out |= self._group(group, was, here, there, meet)
                continue
            elif key == "folder" or key in MACHINE:
                found = meet.value(
                    was.get(key, ABSENT),
                    here.get(key, ABSENT),
                    there.get(key, ABSENT),
                    key,
                    quiet=lambda _: True,
                )
            else:
                found = meet.value(was.get(key, ABSENT), here.get(key, ABSENT), there.get(key, ABSENT), key)
            if found is not ABSENT:
                out[key] = found
        return out

    def _group(self, group: tuple[str, ...], was: Row, here: Row, there: Row, meet: Meet) -> dict[str, Any]:
        """Fields that go together: the point with its country, a date with its zone."""
        said = 2 if group is _WITH_POSITION else len(group)
        begun, ours, others = ([one.get(key, ABSENT) for key in group[:said]] for one in (was, here, there))
        if same(ours, others):
            return {
                key: found
                for key in group
                if (
                    found := meet.value(
                        was.get(key, ABSENT),
                        here.get(key, ABSENT),
                        there.get(key, ABSENT),
                        key,
                        quiet=lambda _: group is _WITH_POSITION,
                    )
                )
                is not ABSENT
            }
        if same(ours, begun):
            taken = there
        elif same(others, begun):
            taken = here
        elif meet.fused:
            taken = here if meet.later == THEIRS else there
        else:
            kind = "position" if group is _WITH_POSITION else "value"
            both = [{key: one.get(key) for key in group[:said]} for one in (here, there)]
            marked = meet.clash(group[0], both[0], both[1], kind=kind)
            if self.virtual:
                return {**{key: here[key] for key in group if key in here}, group[0]: marked}
            taken = there if meet.answer == THEIRS else here
        return {key: taken[key] for key in group if key in taken}

    # -- its files ---------------------------------------------------------------------------

    def _parts(self, ident: str, here: Row, meet: Meet) -> dict[str, Held]:
        begun, ours, others = (
            {
                role: held
                for role, held in side.parts.get(ident, {}).items()
                if not role.startswith(("photo:", "small:"))
            }
            for side in (self.start, self.sides[MINE], self.sides[THEIRS])
        )
        if ours == others or others == begun:
            return ours
        if ours == begun:
            return others
        type_ = here["type"]
        if type_ in ("media", "capture"):
            return self._media_parts(ident, begun, ours, others, meet)
        if type_ == "social-post" and meet.fused:
            return others if self.later == THEIRS else ours
        woven: dict[str, Held] | None = None
        if type_ == "note":
            woven = self._note_parts(begun, ours, others, meet)
        elif type_ == "sheet":
            woven = self._sheet_parts(begun, ours, others, meet)
        elif type_ in WOVEN:
            woven = self._woven_parts(ident, type_, begun, ours, others, meet)
        if woven is not None:
            return woven
        return self._whole(ident, type_, ours, others, meet)

    def _whole(
        self, ident: str, type_: str, ours: dict[str, Held], others: dict[str, Held], meet: Meet
    ) -> dict[str, Held]:
        """A composition both changed: one of the two, with the picture made of it."""
        picture = {
            by: held
            for by, parts in ((MINE, ours), (THEIRS, others))
            if (held := self._picture(ident, parts)) is not None
        }
        words = [told(parts.get("main"), self.blobs) for parts in (ours, others)]
        marked = meet.clash(
            "version",
            words[0],
            words[1],
            kind="picture" if len(picture) == 2 and picture[MINE] != picture[THEIRS] else "whole",
        )
        if self.virtual:
            return {role: self.blobs.put(f"{marked}/{role}".encode()) for role in {**ours, **others}}
        self.taken[ident] = THEIRS if meet.answer == THEIRS else MINE
        self.pictures[ident] = picture
        return others if self.taken[ident] == THEIRS else ours

    def _picture(self, ident: str, parts: dict[str, Held]) -> Held | None:
        for role, held in parts.items():
            if (
                "/" not in role
                and role != "own"
                and self.sides[MINE].path(ident, role).lower().endswith(_PICTURES)
            ):
                return held
        return None

    def _media_parts(
        self, ident: str, begun: dict[str, Held], ours: dict[str, Held], others: dict[str, Held], meet: Meet
    ) -> dict[str, Held]:
        out = {role: held for role, held in ours.items() if role != "side"}
        main = ""
        if ours.get("main") != others.get("main"):
            if others.get("main") == begun.get("main"):
                main = MINE
            elif ours.get("main") == begun.get("main"):
                main = THEIRS
            else:
                self._whole(ident, "media", ours, others, meet)
                main = self.taken.get(ident, MINE)
            out["main"] = (ours if main == MINE else others).get("main") or ours.get("main") or others["main"]
            self.taken[ident] = main
        start, mine, theirs = (self.blobs.record(one.get("side")) or {} for one in (begun, ours, others))
        if (
            ours.get("side") == others.get("side")
            or not isinstance(mine, dict)
            or not isinstance(theirs, dict)
        ):
            side = ours.get("side") or others.get("side")
        else:
            # the entity says the same words and is asked about them, so they are not asked twice
            quiet = Meet(answer=meet.answer, later=meet.later, fused=meet.fused, virtual=meet.virtual)
            side = self._stated(
                records.sidecar(quiet, start, mine, theirs, main),
                ours.get("side"),
                others.get("side"),
                mine,
                theirs,
            )
        if side is not None:
            out["side"] = side
        return out

    def _stated(self, data: Any, ours: Held | None, others: Held | None, mine: Any, theirs: Any) -> Held:
        """A record's new bytes, or the ones of the side that already says all of it."""
        if ours is not None and same(data, mine):
            return ours
        if others is not None and same(data, theirs):
            return others
        return self.blobs.put(restated(data, self.blobs.text(ours) or "{\n\n"))

    def _note_parts(
        self, begun: dict[str, Held], ours: dict[str, Held], others: dict[str, Held], meet: Meet
    ) -> dict[str, Held] | None:
        texts = [self.blobs.text(one.get("main")) for one in (begun, ours, others)]
        if texts[1] is None or texts[2] is None:
            return None
        out = self._union(begun, ours, others)
        merged = meet.text(texts[0] or "", texts[1], texts[2], "text")
        out["main"] = (
            self.blobs.put(merged.encode("utf-8"))
            if merged not in texts[1:]
            else ours["main"]
            if merged == texts[1]
            else others["main"]
        )
        return out

    def _union(
        self, begun: dict[str, Held], ours: dict[str, Held], others: dict[str, Held]
    ) -> dict[str, Held]:
        """The files beside a record: what either added, less what either dropped."""
        out = {}
        for role in {**ours, **others}:
            was, here, there = begun.get(role), ours.get(role), others.get(role)
            if here is None or there is None:
                left = here or there
                if left is not None and left != was:
                    out[role] = left
            else:
                out[role] = (
                    here if there in (here, was) else there if here == was or self.later == THEIRS else here
                )
        return out

    def _sheet_parts(
        self, begun: dict[str, Held], ours: dict[str, Held], others: dict[str, Held], meet: Meet
    ) -> dict[str, Held] | None:
        out = self._union(begun, ours, others)
        asked = len(meet.clashes)
        if ours.get("main") not in (others.get("main"), begun.get("main")) and others.get(
            "main"
        ) != begun.get("main"):
            here, there = self.blobs.text(ours.get("main")), self.blobs.text(others.get("main"))
            table = (
                records.sheet(meet, self.blobs.text(begun.get("main")), here, there)
                if here is not None and there is not None
                else None
            )
            if table is None:
                del meet.clashes[asked:]
                return None
            out["main"] = self.blobs.put(table)
        role = next((one for one in out if one.startswith("named")), None)
        if (
            role is not None
            and ours.get(role) not in (others.get(role), begun.get(role))
            and others.get(role) != begun.get(role)
        ):
            mine, theirs = self.blobs.record(ours.get(role)), self.blobs.record(others.get(role))
            grid = records.grid_of_sheet(meet, self.blobs.record(begun.get(role)), mine, theirs)
            if grid is not None:
                out[role] = self._stated(grid, ours.get(role), others.get(role), mine, theirs)
        return out

    def _woven_parts(
        self,
        ident: str,
        type_: str,
        begun: dict[str, Held],
        ours: dict[str, Held],
        others: dict[str, Held],
        meet: Meet,
    ) -> dict[str, Held] | None:
        out = self._union(begun, ours, others)
        if ours.get("main") in (others.get("main"), begun.get("main")) or others.get("main") == begun.get(
            "main"
        ):
            return out
        mine, theirs = self.blobs.record(ours.get("main")), self.blobs.record(others.get("main"))
        together = records.put_together(type_, meet, self.blobs.record(begun.get("main")), mine, theirs)
        if together is None:
            return None
        out["main"] = self._stated(together, ours.get("main"), others.get("main"), mine, theirs)
        icons = PurePosixPath(layout.layer_icons_rel("x")).suffix
        for role, held in out.items():
            here, there = ours.get(role), others.get(role)
            if (
                type_ == "map-layer"
                and here is not None
                and there is not None
                and here != there
                and self.sides[MINE].path(ident, role).endswith(icons)
            ):
                both = records.icons(self.blobs.bytes(here) or b"", self.blobs.bytes(there) or b"")
                out[role] = self.blobs.put(both) if both is not None else held
        return out

    # -- the questions -----------------------------------------------------------------------

    def _copies(self, ident: str, meet: Meet) -> bool:
        """Whether a thing's two versions can stand beside each other: a record with a name, whose
        content is what both changed."""
        type_ = self.sides[MINE].entities[ident]["type"]
        return type_ in COPIED and any(
            clash.kind in ("text", "picture", "whole") or "/" in clash.field or " · " in clash.field
            for clash in meet.clashes
        )

    def _copy(self, ident: str, out: Side) -> None:
        """Mine kept as a second one, beside theirs which keeps the name and what names it."""
        mine = self.sides[MINE]
        row = mine.entities[ident]
        copy = f"e_{hashlib.sha256(f'{ident} {self.later}'.encode()).hexdigest()[:10]}"
        while copy in self.sides[MINE].entities or copy in self.sides[THEIRS].entities:
            copy = f"e_{hashlib.sha256(copy.encode()).hexdigest()[:10]}"
        name = self.names.get(copy) or _renamed(row, self.me, 1)
        alone = Side(entities={copy: row}, parts={copy: dict(mine.parts.get(ident, {}))})
        # a note's kept public texts stay with the note
        alone.parts[copy] = {
            role: held
            for role, held in alone.parts[copy].items()
            if not role.startswith(("photo:", "small:", "own"))
        }
        said = carried(alone, {copy: name}, {}, self.blobs)
        out.entities[copy], out.parts[copy] = said.entities[copy], said.parts[copy]
        self.copies[copy] = ident

    def _choice(self, ident: str, row: Row, here: Row, there: Row, meet: Meet) -> Choice:
        options = [MINE, THEIRS, "both"] if self._copies(ident, meet) else [MINE, THEIRS]
        show, pictures = shown(
            meet.clashes,
            row["type"],
            self.blobs,
            self.pictures.get(ident),
            self.sides[MINE].parts.get(ident, {}).get("main"),
        )
        return Choice(
            ident,
            row["type"],
            str(here["label"] if row["label"] == _ITS_OWN else row["label"]),
            options,
            show,
            pictures,
        )

    # -- relations ---------------------------------------------------------------------------

    def _links(self, out: Side) -> None:
        mine, theirs = self.sides[MINE].links, self.sides[THEIRS].links
        first, second = (mine, theirs) if self.later == THEIRS else (theirs, mine)
        for ident in dict.fromkeys([*first, *second]):
            was, here, there = self.start.links.get(ident), mine.get(ident), theirs.get(ident)
            link = here or there
            assert link is not None
            if link["from_id"] not in out.entities or link["to_id"] not in out.entities:
                continue
            if here is None or there is None:
                gone_from = MINE if here is None else THEIRS
                taken_with = gone_from in (self.kept.get(link["from_id"]), self.kept.get(link["to_id"]))
                if was is not None and was == link and not taken_with:
                    continue
            else:
                meet = self.meet(ident)
                link = {}
                for column in here:
                    link[column] = meet.value(
                        (was or {}).get(column, ABSENT),
                        here[column],
                        there[column],
                        column,
                        quiet=lambda name: name.startswith("prov_"),
                    )
                if meet.clashes and not self.virtual:
                    self.choices.append(
                        Choice(
                            ident,
                            "link",
                            self._tie(here, out),
                            [MINE, THEIRS],
                            shown(meet.clashes, "link", self.blobs)[0],
                        )
                    )
            # a composition's lineage is what the version that stands was made of
            taken = self.taken.get(link["from_id"])
            if (
                taken is not None
                and link["type"] in (*link_engine.CHAIN_TYPES, link_engine.MENTIONS)
                and ident not in self.sides[taken].links
                and link["to_id"] not in self.kept
            ):
                continue
            out.links[ident] = link
        for copy, ident in self.copies.items():
            for key, link in mine.items():
                if link["from_id"] == ident and link["to_id"] in out.entities:
                    made = f"l_{hashlib.sha256(f'{copy} {key}'.encode()).hexdigest()[:10]}"
                    out.links[made] = {**link, "from_id": copy}
        self._twin_links(out)
        if not self.virtual:
            self._circles(out)

    def _tie(self, link: Row, out: Side) -> str:
        spec = link_engine.relation_type(link["type"])
        one, two = (str(out.entities[link[end]]["label"]) for end in ("from_id", "to_id"))
        return f"{one[:60]}, {(spec.label if spec else link['type']).lower()}, {two[:60]}"

    def _twin_links(self, out: Side) -> None:
        """One relation stated by both, apart: one is enough."""
        held: dict[tuple[Any, ...], str] = {}

        def rank(ident: str) -> tuple[Any, ...]:
            return (ident not in self.start.links, str(out.links[ident]["prov_at"]), ident)

        for ident in sorted(out.links, key=rank):
            link = out.links[ident]
            key = (link["from_id"], link["to_id"], link["type"], link["nature"] or "")
            first = held.setdefault(key, ident)
            if first == ident or (ident in self.start.links and first in self.start.links):
                continue
            if self._made_by(ident) == self._made_by(first):
                continue  # one person's own two: theirs to sort out
            stands = out.links[first]
            out.links[first] = {
                **stands,
                "confidence": stands["confidence"]
                if stands["confidence"] is not None
                else link["confidence"],
                "prov_status": "confirmed"
                if "confirmed" in (stands["prov_status"], link["prov_status"])
                else stands["prov_status"],
            }
            del out.links[ident]

    def _made_by(self, ident: str) -> tuple[bool, ...]:
        return tuple(ident in side.links for side in (self.start, *self.sides.values()))

    def _circles(self, out: Side) -> None:
        """*A is part of B* here and *B is part of A* there: the two cannot stand together."""
        for ident in [
            one for one in out.links if one not in self.sides[MINE].links and one in self.sides[THEIRS].links
        ]:
            link = out.links.get(ident)
            if link is None or link["type"] not in link_engine.CYCLE_TYPES:
                continue
            came: dict[str, str] = {}
            queue = [link["to_id"]]
            seen = {link["to_id"]}
            onward: dict[str, list[str]] = {}
            for key, one in out.links.items():
                if one["type"] == link["type"] and key != ident:
                    onward.setdefault(one["from_id"], []).append(key)
            while queue and link["from_id"] not in seen:
                for key in onward.get(queue.pop(0), ()):
                    end = out.links[key]["to_id"]
                    if end not in seen:
                        seen.add(end)
                        came[end] = key
                        queue.append(end)
            if link["from_id"] not in seen:
                continue
            path, at = [], link["from_id"]
            while at != link["to_id"]:
                path.append(came[at])
                at = out.links[came[at]]["from_id"]
            only_mine = [key for key in path if key not in self.sides[THEIRS].links]
            if not only_mine:
                del out.links[ident]
                continue
            other = only_mine[0]
            self.choices.append(
                Choice(
                    ident,
                    "link",
                    self._tie(link, out),
                    [MINE, THEIRS],
                    {
                        "kind": "values",
                        "rows": [
                            {
                                "field": "Says",
                                "mine": self._tie(out.links[other], out),
                                "theirs": self._tie(link, out),
                            }
                        ],
                    },
                )
            )
            del out.links[other if self.answers.get(ident) == THEIRS else ident]

    # -- photos, layout, the case itself -------------------------------------------------------

    def _images(self, out: Side) -> None:
        by_owner = [_by_owner(side.images) for side in (self.start, *self.sides.values())]
        for owner in dict.fromkeys([*by_owner[1], *by_owner[2]]):
            if owner not in out.entities:
                continue
            was, here, there = (one.get(owner, {}) for one in by_owner)
            if owner not in self.sides[MINE].entities or here == was:
                shown = there if owner in self.sides[THEIRS].entities else here
            elif owner not in self.sides[THEIRS].entities or there in (was, here):
                shown = here
            else:
                shown = self._photos(owner, was, here, there)
            shown = {
                key: row
                for key, row in shown.items()
                if row["media_id"] is None or row["media_id"] in out.entities
            }
            seen: set[str] = set()
            for key, row in list(shown.items()):
                if row["media_id"] is not None and row["media_id"] in seen:
                    del shown[key]
                seen.add(str(row["media_id"]))
            if shown and not any(row["is_primary"] for row in shown.values()):
                key = next(iter(shown))
                shown[key] = {**shown[key], "is_primary": 1}
            for key, row in shown.items():
                out.images[(owner, key)] = row
                for role in (f"photo:{key}", f"small:{key}"):
                    for by in (MINE, THEIRS):
                        held = self.sides[by].parts.get(owner, {}).get(role)
                        if held is not None:
                            out.parts.setdefault(owner, {}).setdefault(role, held)

    def _photos(
        self, owner: str, was: dict[str, Row], here: dict[str, Row], there: dict[str, Row]
    ) -> dict[str, Row]:
        meet = Meet(later=self.later)
        shown = meet.things(
            [{"key": key, **row} for key, row in was.items()],
            [{"key": key, **row} for key, row in here.items()],
            [{"key": key, **row} for key, row in there.items()],
            "key",
            owner,
            quiet=lambda _: True,
        )
        begun, ours, others = (
            next((key for key, row in side.items() if row["is_primary"]), "") for side in (was, here, there)
        )
        first = meet.value(begun, ours, others, owner, quiet=lambda _: True)
        out = {}
        for number, row in enumerate(shown):
            key = row.pop("key")
            out[key] = {**row, "position": number, "is_primary": int(key == first)}
        return out

    def _around(self, out: Side) -> None:
        """The layout pins, the saved views, the folders, the case's settings and the merged ids."""
        mine, theirs = self.sides[MINE], self.sides[THEIRS]
        quiet = Meet(later=self.later)
        out.pins = {
            key: place
            for key in dict.fromkeys([*mine.pins, *theirs.pins])
            if key[0] in out.entities
            and (
                place := quiet.value(
                    self.start.pins.get(key, ABSENT),
                    mine.pins.get(key, ABSENT),
                    theirs.pins.get(key, ABSENT),
                    "",
                    quiet=lambda _: True,
                )
            )
            is not ABSENT
        }
        for ident in dict.fromkeys([*mine.views, *theirs.views]):
            self._view(ident, out)
        filed = {path for row in out.entities.values() for path in ancestors(_folder(row)) if _folder(row)}
        kept = quiet.words(self.start.folders, mine.folders, theirs.folders)
        out.folders = sorted({*kept, *filed})
        for key in dict.fromkeys([*mine.settings, *theirs.settings]):
            was, here, there = (side.settings.get(key, ABSENT) for side in (self.start, mine, theirs))
            found = (
                here if there in (was, here) else there if here == was else self._setting(was, here, there)
            )
            if found is not ABSENT:
                out.settings[key] = found
        for by in (_OTHER[self.later], self.later):
            for old, row in self.read[by].redirects.items():
                out.redirects[old] = {**row, "new_id": self.absorbed.get(row["new_id"], row["new_id"])}
        for old, new in self.absorbed.items():
            if old not in out.redirects:
                row = next(side.entities[old] for side in self.read.values() if old in side.entities)
                out.redirects[old] = {
                    "new_id": new,
                    "old_label": str(row["label"]),
                    "old_key": None,
                    "at": row["prov_at"],
                }
        out.redirects = {
            old: row
            for old, row in out.redirects.items()
            if old not in out.entities and row["new_id"] in out.entities
        }

    def _setting(self, was: Any, here: Any, there: Any) -> Any:
        if here is ABSENT or there is ABSENT:
            return there if here is ABSENT else here
        try:
            begun, ours, others = (ABSENT if one is ABSENT else json.loads(one) for one in (was, here, there))
        except ValueError:
            return there if self.later == THEIRS else here
        return json.dumps(
            Meet(later=self.later).value(begun, ours, others, "", quiet=lambda _: True), ensure_ascii=False
        )

    def _view(self, ident: str, out: Side) -> None:
        was, here, there = (side.views.get(ident) for side in (self.start, *self.sides.values()))
        if here is None or there is None:
            left = here or there
            if left is None or (was is not None and _view_said(left) == _view_said(was)):
                return
            if was is not None and not self.virtual:
                by = MINE if here is None else THEIRS
                self.choices.append(
                    Choice(
                        ident,
                        "analysis-view",
                        str(left["name"]),
                        [MINE, THEIRS],
                        {"kind": "removed", "by": by},
                    )
                )
                if self.answers.get(ident) == by:
                    return
            out.views[ident] = left
            return
        meet = self.meet(ident)
        if was is not None and _view_said(here) == _view_said(was):
            out.views[ident] = there
        elif _view_said(there) in (_view_said(here), _view_said(was) if was is not None else None):
            out.views[ident] = here
        else:
            meet.clash(
                "version",
                {"Name": here["name"], "Last changed": here["updated_at"][:16].replace("T", " ")},
                {"Name": there["name"], "Last changed": there["updated_at"][:16].replace("T", " ")},
                kind="whole",
            )
            out.views[ident] = there if meet.answer == THEIRS else here
            if self.virtual:
                out.views[ident] = {**here, "name": "\x00both"}
            else:
                self.choices.append(
                    Choice(
                        ident,
                        "analysis-view",
                        str(here["name"]),
                        [MINE, THEIRS],
                        shown(meet.clashes, "analysis-view", self.blobs)[0],
                    )
                )

    def _manifest(self) -> dict[str, Any]:
        was, here, there = (side.manifest for side in (self.start, *self.sides.values()))
        if same(there, was) or same(here, there):
            return here
        if same(here, was):
            return there
        quiet = Meet(later=self.later)
        out = quiet.fields(
            {key: value for key, value in was.items() if key != "todos"},
            {k: v for k, v in here.items() if k != "todos"},
            {k: v for k, v in there.items() if k != "todos"},
            quiet=lambda _: True,
        )
        out["azimut"] = here.get("azimut")
        if not self.virtual and here.get("name") != was.get("name"):
            out["name"] = here.get("name")
        if (todos := self._todos(*(one.get("todos") for one in (was, here, there)))) is not None:
            out["todos"] = todos
        return out

    def _mark(self) -> dict[str, Any] | None:
        """The pass that proposes relations goes on from the later of the two, and reads again what
        either had asked it to."""
        marks = [side.mark for side in self.sides.values() if side.mark is not None]
        if len(marks) < 2 or marks[0] == marks[1]:
            return marks[0] if marks else None
        again = sorted({str(ident) for one in marks for ident in one.get("again") or []})
        latest = max(marks, key=lambda one: str(one.get("at") or ""))
        return {**latest, "again": again} if again else latest

    def _todos(self, was: Any, here: Any, there: Any) -> Any:
        if same(there, was) or same(here, there) or not isinstance(there, dict):
            return here
        if same(here, was) or not isinstance(here, dict):
            return there
        meet = Meet(later=self.later)
        out = meet.value(was or {}, here, there, "", quiet=lambda _: True)
        ours, others, begun = (_tasks(one) for one in (here, there, was))
        for group in out.get("lists") or []:
            tasks = []
            for task in group.get("tasks") or []:
                tasks.append(task)
                one, two, before = (side.get(task["id"]) for side in (ours, others, begun))
                texts = [
                    each["text"]
                    for each in (one, two)
                    if each and each["text"] not in (task["text"], (before or {}).get("text"))
                ]
                for text in texts:  # reworded by both: each wording is a task
                    tasks.append(
                        {
                            **task,
                            "id": f"{task['id']}-{hashlib.sha256(text.encode()).hexdigest()[:6]}"[-64:],
                            "text": text,
                        }
                    )
            group["tasks"] = tasks
        out["revision"] = max(int(here.get("revision") or 0), int(there.get("revision") or 0)) + 1
        return out

    # -- files nobody owns ---------------------------------------------------------------------

    def _loose(self, out: Side) -> None:
        start, mine, theirs = self.start.loose, self.sides[MINE].loose, self.sides[THEIRS].loose
        for path in dict.fromkeys([*mine, *theirs]):
            was, here, there = start.get(path), mine.get(path), theirs.get(path)
            if here is None or there is None:
                self._one_loose(path, was, here, there, out)
            elif there in (here, was):
                out.loose[path] = here
            elif here == was:
                out.loose[path] = there
            else:
                self._both_loose(path, was, here, there, out)
        for path, target in self.paths.items():
            if (held := out.loose.get(path)) is None:
                continue
            if path in mine and path in theirs and mine[path] != theirs[path]:
                out.loose[path], out.loose[target] = mine[path], theirs[path]
            elif path in theirs and path not in mine:
                out.loose[target] = held
                del out.loose[path]

    def _one_loose(
        self, path: str, was: Held | None, here: Held | None, there: Held | None, out: Side
    ) -> None:
        left, by = (there, MINE) if here is None else (here, THEIRS)
        if left is None or left == was:
            return
        if was is not None and not self.virtual and path != _BENCH:
            ident = _path_id(path)
            self.choices.append(
                Choice(ident, "file", _file_name(path), [MINE, THEIRS], {"kind": "removed", "by": by})
            )
            if self.answers.get(ident) == by:
                return
        out.loose[path] = left

    def _both_loose(self, path: str, was: Held | None, here: Held, there: Held, out: Side) -> None:
        ident = _path_id(path)
        answer = self.answers.get(ident)
        meet = self.meet(ident)
        out.loose[path] = (
            there if (self.later if path in (_BENCH, layout.README_NAME) else answer) == THEIRS else here
        )
        if path in (_BENCH, layout.README_NAME):
            return
        if path == NOTES:
            texts = [self.blobs.text(one) for one in (was, here, there)]
            if texts[1] is not None and texts[2] is not None:
                merged = meet.text(texts[0] or "", texts[1], texts[2], "text")
                if answer == "both":  # the case notes have no second file: both wordings, one after the other
                    ours = Meet(answer=MINE, later=self.later).text(
                        texts[0] or "", texts[1], texts[2], "text"
                    )
                    merged = _wordings(ours, merged)
                out.loose[path] = self.blobs.put(merged.encode("utf-8"))
        elif path.startswith(_GRIDS):
            grid = records.put_together(
                "grid",
                meet,
                self.blobs.record(was),
                mine := self.blobs.record(here),
                theirs := self.blobs.record(there),
            )
            if grid is not None and (was is not None or same(mine.get("aoi"), theirs.get("aoi"))):
                out.loose[path] = self._stated(grid, here, there, mine, theirs)
            else:
                meet.clashes.clear()
                meet.clash("version", {}, {}, kind="whole")
        else:
            meet.clash(
                "version", {"Size": f"{here.size:,} bytes"}, {"Size": f"{there.size:,} bytes"}, kind="whole"
            )
        if self.virtual:
            if meet.answer is None and path != NOTES and not path.startswith(_GRIDS):
                out.loose[path] = self.blobs.put(f"\x00both {here.sha} {there.sha}".encode())
            return
        if not meet.clashes:
            return
        if was is None and path != NOTES and any(clash.kind == "whole" for clash in meet.clashes):
            self.paths.setdefault(
                path, _beside(path, self.who, 1)
            )  # two files made apart: both, with no question
            return
        pictures = {MINE: here, THEIRS: there} if path.lower().endswith(_PICTURES) else {}
        show, pictures = (
            ({"kind": "picture"}, pictures)
            if pictures
            else shown(meet.clashes, "file", self.blobs, record=here)
        )
        self.choices.append(Choice(ident, "file", _file_name(path), [MINE, THEIRS, "both"], show, pictures))
        if answer == "both" and path != NOTES:
            out.loose[path] = here
            self.paths.setdefault(path, _beside(path, self.who, 1))

    # -- what is said again --------------------------------------------------------------------

    def _claims(self, out: Side) -> None:
        """A dated tie both changed has to say one thing: its verb and its two ends go together."""
        if self.virtual:
            return
        ends = [_ends(side) for side in (self.start, *self.sides.values())]
        for ident, row in list(out.entities.items()):
            if row["type"] != "claim" or not all(ident in side.entities for side in self.sides.values()):
                continue
            was, here, there = (one.get(ident, frozenset()) for one in ends)
            said = [_states(side.entities[ident]) for side in self.sides.values()]
            begun = _states(self.start.entities[ident]) if ident in self.start.entities else None
            if (here, said[0]) in ((there, said[1]), (was, begun)) or (there, said[1]) == (was, begun):
                continue
            try:
                statements.check(row["attrs"], _tied(ident, out))
                continue
            except CaseError:
                pass
            meet = self.meet(ident)
            taken = THEIRS if meet.answer == THEIRS else MINE
            side = self.sides[taken]
            words = [self._sentence(ident, one) for one in self.sides.values()]
            self.choices = [one for one in self.choices if one.id != ident]
            meet.clashes = [
                Clash("states", "value", *words),
                *(one for one in meet.clashes if one.field != "states"),
            ]
            for key in [
                key for key, link in out.links.items() if link["from_id"] == ident and link["type"] in _ENDS
            ]:
                if key not in side.links:
                    del out.links[key]
            for key, link in side.links.items():
                if link["from_id"] == ident and link["type"] in _ENDS and link["to_id"] in out.entities:
                    out.links[key] = link
            kept = {key: value for key, value in row["attrs"].items() if key not in _GROUPS[1]}
            out.entities[ident] = row = {
                **row,
                "attrs": {
                    **kept,
                    **{
                        key: value
                        for key, value in side.entities[ident]["attrs"].items()
                        if key in _GROUPS[1]
                    },
                },
            }
            self.choices.append(
                self._choice(
                    ident, row, self.sides[MINE].entities[ident], self.sides[THEIRS].entities[ident], meet
                )
            )

    def _sentence(self, ident: str, side: Side) -> str:
        row = side.entities[ident]
        return statements.sentence(row["attrs"], _tied(ident, side)) or str(row["label"])

    def _finish(self, out: Side) -> None:
        paths = {main_of(row) for row in out.entities.values() if main_of(row)}
        for ident, row in list(out.entities.items()):
            by = THEIRS if ident in self.worded[THEIRS] else MINE
            if row["label"] == _ITS_OWN or (
                row["type"] == "claim"
                and ident in self.worded[by]
                and self._label(by, ident, row) == _ITS_OWN
                and row["label"] == self.sides[by].entities.get(ident, {}).get("label")
            ):
                said = statements.sentence(row["attrs"], _tied(ident, out))
                row = out.entities[ident] = {
                    **row,
                    "label": said or str(self.sides[by].entities[ident]["label"]),
                }
            if ident in self.kept or link_engine.LOST in row["attrs"]:
                # a source that stays is not lost
                lost = [
                    one
                    for one in row["attrs"].get(link_engine.LOST) or []
                    if not (isinstance(one, dict) and one.get("path") in paths)
                ]
                if lost != (row["attrs"].get(link_engine.LOST) or []) and self.kept:
                    out.entities[ident] = {**row, "attrs": {**row["attrs"], link_engine.LOST: lost}}
            if row["type"] == horizon_finds.TYPE:
                self._settle_find(ident, out)

    def _settle_find(self, ident: str, out: Side) -> None:
        """A search somebody else had running has nobody to run it here (`horizon_finds.settle_carried`)."""
        held = out.parts.get(ident, {}).get("main")
        record = self.blobs.record(held)
        if held == self.sides[MINE].parts.get(ident, {}).get("main") or not isinstance(record, dict):
            return
        if record.get("status") in (*horizon_finds.ACTIVE, horizon_finds.STOPPING):
            out.parts[ident]["main"] = self.blobs.put(
                restated({**record, "status": "cancelled"}, self.blobs.text(held) or "")
            )

    # -- one file name for two things ------------------------------------------------------------

    def shared_names(self, out: Side, tries: dict[str, int]) -> bool:
        """Rename one of any two things under one file name, for the round to come. Theirs, since
        nothing here has it open or points at it yet."""
        taken: dict[str, tuple[str, str]] = {}
        found = False
        wanted: list[tuple[str, str, str]] = [("", path, path) for path in out.loose]
        for ident, row in out.entities.items():
            wanted += [(ident, path, ident) for role, path in out.anchors(ident).items()]
        #: what stands here under that very name goes first, so that it keeps it
        wanted.sort(key=lambda one: (not self._stood(one[0], one[1]), one[0] in self.copies, one[1], one[0]))
        folders: dict[str, tuple[str, str]] = {}
        moved: set[str] = set()
        for ident, path, mark in wanted:
            if mark in moved:
                continue
            key = _key(path)
            above = [_key(parent.as_posix()) for parent in PurePosixPath(path).parents][:-1]
            other = (
                taken.get(key)
                or next((taken[one] for one in above if one in taken and taken[one][0] != ident), None)
                or folders.get(key)
            )
            if other is not None and other != (ident, mark):
                moved.add(mark)
                found = True
                tries[mark] = tries.get(mark, 0) + 1
                if ident:
                    row = {
                        **out.entities[ident],
                        "label": self.was_named.get(ident, out.entities[ident]["label"]),
                    }
                    row["attrs"] = {
                        **row["attrs"],
                        artifacts.KINDS[row["type"]].path_attr: main_of(self._as_read(ident) or row),
                    }
                    self.names[ident] = _renamed(
                        row, self.me if ident in self.copies else self.who, tries[mark]
                    )
                else:
                    self.paths[path] = _beside(path, self.who, tries[mark])
                continue
            taken[key] = (ident, mark)
            for one in above:
                folders.setdefault(one, (ident, mark))
        return found

    def _stood(self, ident: str, path: str) -> bool:
        if not ident:
            return path in self.read[MINE].loose
        return ident in self.read[MINE].entities and any(
            _key(one) == _key(path) for one in self.read[MINE].anchors(ident).values()
        )

    def _as_read(self, ident: str) -> Row | None:
        ident = self.copies.get(ident, ident)
        return self.read[THEIRS].entities.get(ident) or self.read[MINE].entities.get(ident)

    def renamed(self, out: Side) -> list[dict[str, str]]:
        """The names that had to change, as the page tells them."""
        said = []
        for ident, name in self.names.items():
            row = out.entities.get(ident)
            if (
                row is not None
                and ident not in self.copies
                and name.label != self.was_named.get(ident, name.label)
            ):
                said.append({"type": str(row["type"]), "from": self.was_named[ident], "to": name.label})
        for path, target in self.paths.items():
            if target in out.loose and _path_id(path) not in self.answers:
                said.append({"type": "file", "from": _file_name(path), "to": _file_name(target)})
        return said


def worked_on(start: Side, now: Side, said_before: Mapping[str, Any], said_now: Mapping[str, Any]) -> bool:
    """Whether somebody worked on the case since ``start``, its manifest aside: what Azimut adds by
    itself, a preview, a country, a relation it proposes, does not count. The last two are what each
    media's sidecar says of it, by the sidecar's path."""
    if start.entities.keys() != now.entities.keys() or any(
        (_said(start.entities[ident]), _folder(start.entities[ident])) != (_said(row), _folder(row))
        for ident, row in now.entities.items()
    ):
        return True
    ties = {ident: link for ident, link in now.links.items() if ident in start.links or not _proposed(link)}
    if (start.links, start.images, start.pins, start.folders, start.settings) != (
        ties,
        now.images,
        now.pins,
        now.folders,
        now.settings,
    ):
        return True
    if {ident: _view_said(view) for ident, view in start.views.items()} != {
        ident: _view_said(view) for ident, view in now.views.items()
    }:
        return True
    before, after = start.files(), now.files()
    return any(
        before.get(path) != after.get(path) and said_before.get(path, 0) != said_now.get(path, 1)
        for path in {*before, *after}
    )


# -- small readings ------------------------------------------------------------------------------

_ENDS = (link_engine.ABOUT, link_engine.JOINS, link_engine.AT)


def _folder(row: Row) -> str:
    return str(row["attrs"].get("folder") or "")


def _said(row: Row, own: str | None = None) -> tuple[Any, ...]:
    """What a person says with an entity: not what Azimut adds to it, nor where it is filed."""
    attrs = {
        key: value
        for key, value in row["attrs"].items()
        if key not in MACHINE and key != "folder" and value not in (None, "")
    }
    return (
        row["type"],
        own if own is not None else row["label"],
        row["prov_status"],
        json.dumps(attrs, sort_keys=True, ensure_ascii=False),
    )


def _proposed(link: Row) -> bool:
    """A relation Azimut suggests and nobody has looked at yet."""
    return bool(link["prov_status"] == "suggested" and link["prov_by"] != "user")


def _own_words(side: Side) -> dict[str, str]:
    """The claims whose label is the sentence their fields make (`store/sentences.py`)."""
    ends: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for link in side.links.values():
        if link["type"] in _ENDS and link["to_id"] in side.entities:
            ends.setdefault(link["from_id"], {}).setdefault(link["type"], []).append(
                {"label": side.entities[link["to_id"]]["label"]}
            )
    return {
        ident: _ITS_OWN
        for ident, row in side.entities.items()
        if row["type"] == "claim"
        and row["attrs"].get("states")
        and statements.sentence(row["attrs"], ends.get(ident, {})) == row["label"]
    }


def _tied(ident: str, side: Side) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for link in side.links.values():
        if link["from_id"] == ident and link["type"] in _ENDS and link["to_id"] in side.entities:
            row = side.entities[link["to_id"]]
            out.setdefault(link["type"], []).append(
                {"id": link["to_id"], "type": row["type"], "label": row["label"]}
            )
    return out


def _ends(side: Side) -> dict[str, frozenset[tuple[str, str]]]:
    out: dict[str, set[tuple[str, str]]] = {}
    for link in side.links.values():
        if link["type"] in _ENDS:
            out.setdefault(link["from_id"], set()).add((link["type"], link["to_id"]))
    return {ident: frozenset(held) for ident, held in out.items()}


def _states(row: Row) -> tuple[Any, ...]:
    return tuple(json.dumps(row["attrs"].get(key)) for key in _GROUPS[1])


def _stands_on(link: Row, holder: Row | None) -> bool:
    """Whether deleting what a link points at takes its holder too (`links.plan_delete_many`)."""
    return holder is not None and (
        link["type"] in link_engine.CASCADE_TYPES or link_engine._ends_a_tie(link, holder)
    )


def _by_owner(images: Mapping[tuple[str, str], Row]) -> dict[str, dict[str, Row]]:
    out: dict[str, dict[str, Row]] = {}
    for (owner, image), row in sorted(
        images.items(), key=lambda one: (one[0][0], one[1]["position"], one[0][1])
    ):
        out.setdefault(owner, {})[image] = row
    return out


def _view_said(view: Row) -> tuple[Any, ...]:
    return tuple(view[key] for key in ("name", "mode", "surface", "spec_json"))


def _tasks(todos: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(todos, dict):
        return {}
    return {task["id"]: task for group in todos.get("lists") or [] for task in group.get("tasks") or []}


def _words(text: str) -> set[str]:
    """What a record or a note may name: ids, and quoted strings such as a path."""
    out = set(_ID.findall(text))
    out |= {_unquoted(one) for one in _QUOTED.findall(text)}
    if "/files/" in text:
        out |= {unquote(match.group(2)) for match in renames._FILE_ADDRESS.finditer(text)}
    return out


def _unquoted(text: str) -> str:
    try:
        return str(json.loads(f'"{text}"')) if "\\" in text else text
    except ValueError:
        return text


def _key(path: str) -> str:
    return bundles._portable_member_key(path)


def _path_id(path: str) -> str:
    return f"f-{hashlib.sha256(path.encode('utf-8', 'surrogatepass')).hexdigest()[:16]}"


def _file_name(path: str) -> str:
    return PurePosixPath(path).name


def _wordings(ours: str, theirs: str) -> str:
    """Two versions of a text with both wordings of what differs, mine first."""
    here, there = ours.split("\n"), theirs.split("\n")
    out: list[str] = []
    for tag, a, b, c, d in SequenceMatcher(None, here, there, autojunk=False).get_opcodes():
        out += here[a:b] if tag != "insert" else []
        out += there[c:d] if tag in ("insert", "replace") else []
    return "\n".join(out)


def _suffixed(who: str, number: int) -> str:
    if who:
        return f" ({who[:24]})" if number == 1 else f" ({who[:24]} {number})"
    return f" ({number + 1})"


def _renamed(row: Row, who: str, number: int) -> Name:
    """The name a thing takes beside another that has its own: "Proof 3 (Heron)"."""
    main = PurePosixPath(main_of(row))
    suffix = _suffixed(who.strip(), number)
    label = str(row["label"])
    if row["type"] in _UNTITLED:
        return Name(
            label, (main.parent / f"{main.stem[: layout.MAX_SLUG - 4]}-{number + 1}{main.suffix}").as_posix()
        )
    limit = (
        (layout.MAX_MEDIA_NAME - len(main.suffix)) if row["type"] in ("media", "capture") else layout.MAX_SLUG
    )
    stem = layout.slugify(
        f"{layout.slugify(label, 'Untitled', limit=limit)[: limit - len(suffix)]}{suffix}",
        "Untitled",
        limit=limit,
    )
    path = (main.parent / f"{stem}{main.suffix}").as_posix()
    if row["type"] in ("note", "map-layer"):  # titles of their own, which their files are named after
        return Name(f"{label[: 200 - len(suffix)]}{suffix}", path)
    return Name(stem, path)


def _beside(path: str, who: str, number: int) -> str:
    at = PurePosixPath(path)
    suffix = _suffixed(who.strip(), number)
    return (
        at.parent / f"{at.stem[: layout.MAX_MEDIA_NAME - len(suffix) - len(at.suffix)]}{suffix}{at.suffix}"
    ).as_posix()
