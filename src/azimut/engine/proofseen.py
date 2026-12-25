"""Who or what a proof shows, and what it says of them.

Geo Proof lists the people, the units, the vehicles and the models seen in a proof. Each
one gets a `mentions` link from the proof, and a model or a vehicle may say whose it is,
how many and in what state: that is a Claim citing the proof and carrying its date, the
same one the Wall counts a unit's losses from.

**The graph is the truth and the proof's spec only remembers what the proof filed.** The
list is read back from the links and the Claims each time a proof opens, so what was
corrected or taken off anywhere else shows here. A save writes the difference between
what the analyst was shown and what they left: a Claim corrected in Details meanwhile
keeps its correction, one taken off stays off (``seen_left``), and what somebody else
filed about the same proof is listed and never written over.

``seen`` names entities by id, and each of them holds a link or a Claim to the proof, so
a delete's preview (``engine/uses.py``) reads them from the graph and needs no reader here.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import entities, statements
from . import links as link_engine
from . import merge as merge_engine

if TYPE_CHECKING:
    from ..workspace import Case

BY = "proof-composer"

#: The spec's two fields: the list, and the rows taken off elsewhere since they were filed.
SEEN = "seen"
LEFT = "seen_left"

#: What binds a Claim to the proof and the row that filed it: the proof's entity, which a
#: rename does not change, and the row's own key.
SEEN_IN = "seen_in"
SEEN_KEY = "seen_key"

MAX_ROWS = 60
_MAX_LEFT = 200
_KEY = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
#: A row read from a link or a Claim this proof did not file: shown, and never written.
_HELD = "held-"

_ACTORS = entities.types_in(entities.ACTOR)
_ASSETS = entities.types_in(entities.ASSET)
_MODELS = entities.types_in(entities.CLASS)
#: Whose a model may be: a Claim that counts one is about a unit or a company.
_UNITS = frozenset({"organization"})
SHOWN = _ACTORS | _ASSETS | _MODELS

_CONDITIONS = frozenset(value for value, _ in entities.ASSET_CONDITIONS)
_FIELDS = ("entity", "of", "model", "count", "condition")


class BadSeen(ValueError):
    """A list no proof can hold, with the sentence that says why."""


@dataclass
class Filed:
    """What a save did, for the composer to say."""

    rows: list[dict[str, Any]] = field(default_factory=list)
    filed: int = 0
    dated: int = 0
    trashed: int = 0


@dataclass(frozen=True)
class _Said:
    """One Claim a row makes. ``uses`` and ``equipped-with`` tie two things; no ``states``
    is a plain Claim about what was seen."""

    states: str
    about: tuple[str, ...]
    joins: tuple[str, ...]
    count: int | None
    condition: str
    label: str

    def kept(self) -> dict[str, Any]:
        return {
            "states": self.states, "about": list(self.about), "joins": list(self.joins),
            "count": self.count, "condition": self.condition, "label": self.label,
        }


# -- what a body may hold ------------------------------------------------------


def clean(raw: Any) -> list[dict[str, Any]]:
    """The list a save sends, in its one shape, or :class:`BadSeen`."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_ROWS:
        raise BadSeen(f"a proof lists at most {MAX_ROWS} people, units and things seen")
    rows: list[dict[str, Any]] = []
    keys: set[str] = set()
    for one in raw:
        if not isinstance(one, dict) or not isinstance(one.get("key"), str) or not _KEY.match(one["key"]):
            raise BadSeen("a row of what the proof shows has no key")
        if one["key"] in keys:
            raise BadSeen("two rows of what the proof shows have the same key")
        keys.add(one["key"])
        row = _shape(one)
        if not row["entity"]:
            raise BadSeen("a row of what the proof shows names nothing")
        was = one.get("was")
        if isinstance(was, dict):
            row["was"] = _shape(was)
        same = one.get("same")
        if isinstance(same, str) and same:
            row["same"] = same[:64]
        rows.append({"key": one["key"], **row})
    return rows


def _shape(raw: Mapping[str, Any]) -> dict[str, Any]:
    count = raw.get("count")
    if count is not None and (
        isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= entities.MAX_COUNT
    ):
        raise BadSeen("how many is a whole number, 1 or more")
    condition = raw.get("condition") or ""
    if condition not in _CONDITIONS | {""}:
        raise BadSeen("that is not a condition")
    out: dict[str, Any] = {"count": count, "condition": condition}
    for name in ("entity", "of", "model"):
        value = raw.get(name)
        if value is not None and (not isinstance(value, str) or len(value) > 64):
            raise BadSeen("a row of what the proof shows names nothing the case can hold")
        out[name] = value or None
    return out


def stored(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The rows a spec on disk remembers. A hand-edited one that does not read is left out."""
    held = spec.get(SEEN)
    rows = []
    for one in held if isinstance(held, list) else []:
        try:
            row = clean([one])[0]
        except BadSeen:
            continue
        filed = one.get("filed")
        row["filed"] = filed if isinstance(filed, dict) else {}
        rows.append(row)
    return rows


def left_of(spec: Mapping[str, Any]) -> list[str]:
    held = spec.get(LEFT)
    return [key for key in held if isinstance(key, str)] if isinstance(held, list) else []


# -- what the case says --------------------------------------------------------


@dataclass
class _Case:
    """What the graph holds of one proof, read once."""

    case: Case
    proof: str
    #: By the entity mentioned.
    mentions: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: By row key and slot: what this proof filed.
    ours: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    #: The other Claims resting on the proof that count equipment.
    others: list[dict[str, Any]] = field(default_factory=list)
    ends: dict[str, dict[str, list[dict[str, Any]]]] = field(default_factory=dict)
    known: dict[str, dict[str, Any]] = field(default_factory=dict)

    def entity(self, ident: Any) -> dict[str, Any] | None:
        """An entity the proof may show, followed through a merge, or None once it is gone."""
        if not isinstance(ident, str) or not ident:
            return None
        if ident not in self.known:
            found = self.case.get_entity(ident)
            if found is None:
                target, merged = merge_engine.resolve(self.case, ident)
                found = self.case.get_entity(target) if merged else None
            if found is None or found["type"] not in SHOWN:
                return None
            self.known[ident] = found
        return self.known[ident]


def _look(case: Case, proof_id: str, rows: Sequence[Mapping[str, Any]]) -> _Case:
    """``rows`` are the ones the spec remembers: a Claim back from the Trash after its row
    was taken off belongs to none of them, and is listed as somebody else's."""
    held = _Case(case, proof_id)
    keys = {row["key"] for row in rows}
    links = case.links_of(proof_id)
    for link in links:
        if link["type"] == link_engine.MENTIONS and link["from"] == proof_id:
            held.mentions[link["to"]] = link
    resting = [link["from"] for link in links if link["type"] == link_engine.CITES and link["to"] == proof_id]
    for claim in case.entities_by_ids(resting):
        attrs = claim.get("attrs") or {}
        if claim["type"] != "claim" or claim["provenance"]["status"] == "suggested":
            continue
        held.ends[claim["id"]] = statements.ends_of(case, claim["id"])
        if _said_by(held, claim) is None:
            continue  # it says something else now, which is nobody's but the analyst's
        key, _, slot = str(attrs.get(SEEN_KEY) or "").partition(".")
        if attrs.get(SEEN_IN) == proof_id and key in keys:
            held.ours[(key, slot)] = claim
        elif attrs.get(statements.STATES) == "equipped-with":
            held.others.append(claim)
    return held


def _said_by(held: _Case, claim: Mapping[str, Any]) -> dict[str, Any] | None:
    """A Claim as the row it reads as, or None once it says something else altogether."""
    ends = held.ends[claim["id"]]
    attrs = claim.get("attrs") or {}
    about, joins = ends["about"], ends["joins"]
    states = attrs.get(statements.STATES)
    if len(about) != 1 or bool(states) != bool(joins) or states not in (None, "", "uses", "equipped-with"):
        return None
    thing, of = (joins[0], about[0]) if states else (about[0], None)
    if thing["type"] not in _ASSETS | _MODELS:
        return None
    count, condition = attrs.get("count"), attrs.get("condition")
    return {
        "entity": thing["id"],
        "of": of["id"] if of else None,
        "count": count if isinstance(count, int) and not isinstance(count, bool) else None,
        "condition": condition if condition in _CONDITIONS else "",
    }


def _model_of(case: Case, thing: Mapping[str, Any]) -> str | None:
    """The model a vehicle is known to be, by its own tie."""
    if thing["type"] not in _ASSETS:
        return None
    return next(
        (str(link["to"]) for link in case.links_of(str(thing["id"]))
         if link["type"] == link_engine.INSTANCE_OF and link["from"] == thing["id"]
         and link["provenance"]["status"] != "suggested"),
        None,
    )


def _as_now(held: _Case, row: Mapping[str, Any]) -> dict[str, Any] | None:
    """One filed row as the graph has it, or None once the graph let go of it."""
    entity = held.entity(row["entity"])
    out: dict[str, Any] = {"of": None, "count": None, "condition": ""}
    said = None
    for slot in ("", "kit"):
        claim = held.ours.get((row["key"], slot))
        said = _said_by(held, claim) if claim is not None else None
        if said is not None:
            break
    if said is not None:
        thing = held.entity(said["entity"])
        # The Claim may name another model now. A named vehicle's second Claim is about its
        # model, and the row stays the vehicle's, which counts as one.
        if thing is not None and (entity is None or thing["type"] == entity["type"]):
            entity = thing
        out = {name: said[name] for name in ("of", "count", "condition")}
    if entity is None or (said is None and entity["id"] not in held.mentions):
        return None
    if entity["type"] not in _MODELS:
        out["count"] = None
    return {"key": row["key"], "entity": entity["id"], "model": _model_of(held.case, entity), **out}


def _held_rows(held: _Case, rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """What the case says of the proof and this list did not file."""
    named = {row["entity"] for row in rows}
    out: list[dict[str, Any]] = []
    for claim in held.others:
        said = _said_by(held, claim)
        if said is not None:
            out.append({"key": f"{_HELD}{claim['id']}", "model": None, **said, "mine": False})
            named.add(said["entity"])
    for ident, link in held.mentions.items():
        entity = held.entity(ident)
        if ident not in named and entity is not None and link["provenance"]["status"] != "suggested":
            out.append({
                "key": f"{_HELD}{link['id']}", "entity": ident, "model": _model_of(held.case, entity),
                "of": None, "count": None, "condition": "", "mine": False,
            })
    return out


def read(case: Case, proof_id: str, spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """What a proof shows, as the case says it now: the spec only keeps the order.

    ``dated`` is the date a row's Claim takes from the proof, absent once somebody dated it
    themselves, so the composer can say what moving the proof's date moves.
    """
    remembered = stored(spec)
    held = _look(case, proof_id, remembered)
    rows = []
    for row in remembered:
        now = _as_now(held, row)
        if now is not None:
            rows.append({**now, "mine": True, **_dated(held, row)})
    return rows + _held_rows(held, rows)


def _dated(held: _Case, row: Mapping[str, Any]) -> dict[str, Any]:
    for slot, note in _notes(row).items():
        claim = held.ours.get((row["key"], slot))
        if claim is not None and _follows(claim, note):
            return {"dated": note.get("when") or None}
    return {}


def _notes(row: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """What a stored row remembers filing, by slot."""
    says = (row.get("filed") or {}).get("says")
    return {slot: note for slot, note in says.items() if isinstance(note, dict)} if isinstance(says, dict) else {}


def _follows(claim: Mapping[str, Any], note: Mapping[str, Any]) -> bool:
    """Whether a Claim still carries the date the proof gave it."""
    return ((claim.get("attrs") or {}).get("when") or "") == (note.get("when") or "")


# -- what a save files ---------------------------------------------------------


@dataclass
class _Save:
    held: _Case
    done: Filed
    when: str
    zone: str | None
    #: Sends a Claim to the Trash.
    drop: Callable[[str], object]
    #: What a row only adds this proof to: listed from the Claim it joined.
    joined: set[str] = field(default_factory=set)


def save(
    case: Case,
    proof_id: str,
    before: Mapping[str, Any],
    asked: Sequence[Mapping[str, Any]] | None,
    *,
    when: str,
    zone: str | None,
    drop: Callable[[str], object],
) -> tuple[dict[str, Any], Filed]:
    """File what the list says, and answer with the spec's own fields and what was done.

    ``before`` is the spec on disk and ``asked`` the list the save brings, None when it
    names none: then only the date can move.
    """
    remembered = stored(before)
    held = _look(case, proof_id, remembered)
    this = _Save(held, Filed(), when, zone, drop)
    known = {row["key"]: row for row in remembered}
    left = left_of(before)
    kept: list[dict[str, Any]] = []
    for row in remembered if asked is None else asked:
        if row["key"].startswith(_HELD) or row["key"] in left:
            continue
        filed = _file_row(this, row, known.get(row["key"]))
        if filed is not None:
            kept.append(filed)
        elif row["key"] in known and not row.get("same"):
            left.append(row["key"])
    still = {row["key"] for row in kept}
    named = {row["entity"] for row in kept} | this.joined
    for row in remembered:
        if row["key"] not in still and row["key"] not in left:
            _take_off(this, row, named)
    out: dict[str, Any] = {SEEN: kept}
    if left:
        out[LEFT] = left[-_MAX_LEFT:]
    this.done.rows = read(case, proof_id, out)
    return out, this.done


def _file_row(
    this: _Save, asked: Mapping[str, Any], known: Mapping[str, Any] | None
) -> dict[str, Any] | None:
    """Bring the graph to one row, or None when the row is not this proof's to keep."""
    held = this.held
    row = {name: asked.get(name) for name in _FIELDS}
    if known is not None:
        now = _as_now(held, known)
        if now is None:
            return None
        # What the analyst was shown and did not change is what the case says now.
        base = asked.get("was") or known
        for name in _FIELDS:
            if row[name] == base.get(name):
                row[name] = now[name]
    entity = held.entity(row["entity"])
    if entity is None:
        return None
    of = held.entity(row["of"])
    owners = _UNITS if entity["type"] in _MODELS else _ACTORS
    row.update(entity=entity["id"], of=of["id"] if of is not None and of["type"] in owners else None)
    if entity["type"] in _ACTORS:
        row.update(of=None, model=None, count=None, condition="")
    elif entity["type"] in _MODELS:
        row["model"] = None
    else:
        row.update(count=None, model=_name_model(held, entity, row["model"]))
    says = _says(held, row)
    counted = _add_source(this, asked.get("same"), says)
    if counted is None and known is None and any(_stated_elsewhere(held, said) for said in says.values()):
        return None
    _mention(this, entity["id"], known)
    if counted == "":
        this.joined.add(entity["id"])
        return None

    notes = _notes(known or {})
    kept: dict[str, Any] = {}
    if counted is not None:
        # counted by the other Claim: remembered, so that the next save does not file it either
        kept[counted] = says.pop(counted).kept()
    for slot in dict.fromkeys([*says, *notes]):
        said, claim, note = says.get(slot), held.ours.get((asked["key"], slot)), notes.get(slot)
        if said is None:
            if claim is not None:
                _let_go(this, claim)
        elif claim is not None:
            kept[slot] = _restate(this, claim, said, note or {})
        elif note is not None and _same(note, said):
            kept[slot] = note  # taken off elsewhere: never filed again by itself
        elif not _stated_elsewhere(held, said):
            kept[slot] = _state(this, asked["key"], slot, said)
            this.done.filed += 1
    return {"key": asked["key"], **row, "filed": {"says": kept}}


def _add_source(this: _Save, claim_id: Any, says: Mapping[str, _Said]) -> str | None:
    """Rest a loss the unit already counts on this proof too, rather than count it twice.

    Answers the slot it stands for, or None when that Claim no longer says the same: the
    row then files its own.
    """
    if not isinstance(claim_id, str):
        return None
    held = this.held
    claim = held.case.get_entity(claim_id)
    if claim is None or claim["type"] != "claim":
        return None
    ends = statements.ends_of(held.case, claim_id)
    for slot, said in says.items():
        if said.states != "equipped-with" or not said.condition:
            continue
        if (claim.get("attrs") or {}).get(statements.STATES) != said.states:
            continue
        if _ids(ends["about"]) != list(said.about) or _ids(ends["joins"]) != list(said.joins):
            continue
        if not any(link["type"] == link_engine.CITES and link["to"] == held.proof for link in held.case.links_of(claim_id)):
            link_engine.add_relation(held.case, claim_id, held.proof, link_engine.CITES, by=BY)
            this.done.filed += 1
        return slot
    return None


def _mention(this: _Save, entity_id: str, known: Mapping[str, Any] | None) -> None:
    """File the proof's link to what it shows. One taken off elsewhere stays off."""
    held = this.held
    link = held.mentions.get(entity_id)
    if link is None and known is not None and known["entity"] == entity_id:
        return
    if link is None:
        held.mentions[entity_id] = link_engine.add_relation(
            held.case, held.proof, entity_id, link_engine.MENTIONS, by=BY
        )
        this.done.filed += 1
    elif link["provenance"]["status"] == "suggested":
        held.mentions[entity_id] = link_engine.confirm_relation(held.case, str(link["id"]))


def _name_model(held: _Case, thing: Mapping[str, Any], model: Any) -> str | None:
    """A vehicle's model as the case has it, stated here only when it has none."""
    known = _model_of(held.case, thing)
    found = held.entity(model)
    if known or found is None or found["type"] not in _MODELS:
        return known
    link_engine.add_relation(held.case, str(thing["id"]), found["id"], link_engine.INSTANCE_OF, by=BY)
    return str(found["id"])


def _says(held: _Case, row: Mapping[str, Any]) -> dict[str, _Said]:
    """The Claims a row makes. A named vehicle in a bad state is two: whose it is, and one
    more of its model among what the unit lost."""
    thing, of = held.entity(row["entity"]), held.entity(row["of"])
    count, condition = row["count"], row["condition"] or ""
    if thing is None or thing["type"] in _ACTORS or not (of or count or condition):
        return {}
    if of is None:
        label = _many(thing, count) + (f", {condition}" if condition else "")
        return {"": _Said("", (thing["id"],), (), count, condition, label)}
    if thing["type"] in _MODELS:
        return {"": _kit(of, thing, count, condition)}
    out = {"": _Said(
        "uses", (of["id"],), (thing["id"],), None, condition,
        _reading("uses", of, thing),
    )}
    model = held.entity(row["model"])
    if model is not None and condition and of["type"] in _UNITS:
        out["kit"] = _kit(of, model, 1, condition)
    return out


def _many(thing: Mapping[str, Any], count: int | None) -> str:
    return f"{count} × {thing['label']}" if count else str(thing["label"])


def _reading(
    states: str, one: Mapping[str, Any], other: Mapping[str, Any], condition: str = "", count: int | None = None
) -> str:
    entry = statements.statement_type(states)
    assert entry is not None
    return statements.reading(entry, str(one["label"]), str(other["label"]), condition, count=count)


def _kit(unit: Mapping[str, Any], model: Mapping[str, Any], count: int | None, condition: str) -> _Said:
    return _Said(
        "equipped-with", (str(unit["id"]),), (str(model["id"]),), count, condition,
        _reading("equipped-with", unit, model, condition, count),
    )


def _ids(ends: Sequence[Mapping[str, Any]]) -> list[str]:
    return [str(one["id"]) for one in ends]


def _stated_elsewhere(held: _Case, said: _Said) -> bool:
    """Whether another Claim resting on this proof already counts the same thing."""
    return said.states == "equipped-with" and any(
        _ids(held.ends[claim["id"]]["about"]) == list(said.about)
        and _ids(held.ends[claim["id"]]["joins"]) == list(said.joins)
        and ((claim.get("attrs") or {}).get("condition") or "") == said.condition
        for claim in held.others
    )


def _same(note: Mapping[str, Any], said: _Said) -> bool:
    kept = said.kept()
    return all(note.get(name) == kept[name] for name in ("states", "about", "joins", "count", "condition"))


def _check(held: _Case, attrs: Mapping[str, Any], said: _Said, claim_id: str = "") -> None:
    def ends(idents: Sequence[str]) -> list[dict[str, Any]]:
        return [one for one in (held.entity(ident) for ident in idents) if one is not None]

    statements.check_claim(
        held.case, attrs, {"about": ends(said.about), "joins": ends(said.joins)}, claim_id=claim_id
    )


def _with(attrs: Mapping[str, Any], **changed: Any) -> dict[str, Any]:
    """``attrs`` with these fields set, or gone where there is nothing to set."""
    return {
        **{name: value for name, value in attrs.items() if name not in changed},
        **{name: value for name, value in changed.items() if value},
    }


def _state(this: _Save, key: str, slot: str, said: _Said) -> dict[str, Any]:
    held = this.held
    attrs = _with(
        {}, states=said.states, count=said.count, condition=said.condition,
        when=this.when, when_zone=this.zone if this.when else None, time_role="observed",
        **{SEEN_IN: held.proof, SEEN_KEY: f"{key}.{slot}" if slot else key},
    )
    _check(held, attrs, said)
    held.case.save_temporal_claim(
        entity_id=None, label=said.label, attrs=attrs, by=BY,
        connectors={"about": list(said.about), "joins": list(said.joins), "at": [], "cites": [held.proof]},
    )
    return {**said.kept(), "when": this.when, "zone": this.zone}


def _restate(
    this: _Save, claim: Mapping[str, Any], said: _Said, note: Mapping[str, Any]
) -> dict[str, Any]:
    """Write what the row changed, and the date while the Claim still takes the proof's."""
    held = this.held
    was = dict(claim.get("attrs") or {})
    attrs = _with(was, states=said.states, count=said.count, condition=said.condition)
    dated = {"when": note.get("when") or "", "zone": note.get("zone")}
    if _follows(claim, note):
        if this.when != dated["when"] or (this.when and this.zone != dated["zone"]):
            attrs = _with(attrs, when=this.when, when_zone=this.zone if this.when else None)
            this.done.dated += this.when != dated["when"]
        dated = {"when": this.when, "zone": this.zone}
    ends = held.ends[claim["id"]]
    moved = {
        name: list(wanted) for name, wanted in (("about", said.about), ("joins", said.joins))
        if _ids(ends[name]) != list(wanted)
    }
    # Reworded by hand, it is the analyst's sentence. A name corrected since rewrote ours.
    ours = claim["label"] in (note.get("label"), statements.sentence(was, ends))
    label = said.label if ours else str(claim["label"])
    if attrs != was or moved or label != claim["label"]:
        _check(held, attrs, said, claim["id"])
        held.case.save_temporal_claim(
            entity_id=claim["id"], label=label, attrs=attrs, connectors=moved, by=BY,
        )
    return {**said.kept(), **dated, **({} if ours else {"label": note.get("label")})}


def _let_go(this: _Save, claim: Mapping[str, Any]) -> None:
    """Take a Claim back: to the Trash, or only off this proof when it rests on something else too."""
    case = this.held.case
    cites = [
        link for link in case.links_of(claim["id"])
        if link["type"] == link_engine.CITES and link["from"] == claim["id"]
    ]
    if all(link["to"] == this.held.proof for link in cites):
        this.drop(claim["id"])
        this.done.trashed += 1
        return
    for link in cites:
        if link["to"] == this.held.proof:
            case.remove_link(link["id"])
    case.update_entity(claim["id"], {"attrs": {SEEN_IN: None, SEEN_KEY: None}})


def _take_off(this: _Save, row: Mapping[str, Any], named: set[str]) -> None:
    """Undo what a row filed: its Claims, and its link unless another row still names it."""
    held = this.held
    for slot in ("", "kit"):
        claim = held.ours.get((row["key"], slot))
        if claim is not None:
            _let_go(this, claim)
    entity = held.entity(row["entity"])
    link = held.mentions.get(entity["id"]) if entity is not None else None
    if link is not None and link["to"] not in named and link["provenance"]["by"] == BY:
        held.case.remove_link(link["id"])
