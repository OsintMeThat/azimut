"""A wall kept in the case: which cards stand where, what is folded, whose side is whose.

A **wall** is a way of looking at the people and forces of a case: a free wall of cards tied
to each other, an order of battle, a family tree, at one day. It holds no fact. Who leads a
unit, where it was based and what it lost are the case's entities, ties and dated statements
(`engine/wallscene.py` reads them for a wall), so a correction shows on every wall and nothing
here can disagree with the case. What a wall holds is the analyst's arrangement: the cards put
on it and where, the forces and families it draws, folds, sides, notes and lines of its own.

One file per wall, `.walls/<name>.json`, beside the small preview its list shows, filed as a
`wall` entity: the Trash, a bundle and the delete preview answer for it as for any saved work.
Its name follows its title, on Windows and macOS too.

**Its revision** counts its saves. A save naming another one than the current is refused: the
same wall open in two tabs, or changed by a program, never writes over the other unseen.

**A wall names entities by id.** One that was merged since is followed to the entity it became
when the wall is read; one that was deleted keeps its place, where nothing is drawn, and comes
back there if the Trash gives it back.

`frontend/src/lib/wall/spec.js` holds the same shape, field by field.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Annotated, Any, Iterator, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator

from .. import __version__, layout
from . import renames
from .media import write_json_atomic
from .sheets import replace_atomic

if TYPE_CHECKING:
    from ..workspace import Case

TYPE = "wall"
PRODUCER = "wall"
VERSION = 1
#: What a wall is called when its title gives a file nothing to be named by.
FALLBACK = "Wall"

#: The cards one wall holds, the units it names, and the notes, lines and groups of its own.
MAX_CARDS = 3000
MAX_UNITS = 5000
MAX_FREE = 1000
MAX_LINES = 3000
MAX_GROUPS = 300
#: The words of a note, a line or a group of the wall's own.
MAX_WORDS = 2000
#: The forces an order of battle draws, or the families a tree does.
MAX_ROOTS = 300
#: How far a card may lie from the wall's centre.
MAX_AT = 1_000_000.0
#: A wall of 3,000 cards is a few hundred kilobytes; the bound keeps a doctored one out.
MAX_SPEC_CHARS = 1_500_000
#: What `show` and `camera` hold at most, together: a few switches and three positions.
MAX_LOOK_CHARS = 8000

Ident = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
At = Annotated[FiniteFloat, Field(ge=-MAX_AT, le=MAX_AT)]
Size = Annotated[FiniteFloat, Field(gt=0, le=10_000)]
#: A tint: a theme's name for one, or a colour.
Tint = Annotated[str, Field(max_length=24, pattern=r"^[A-Za-z0-9#_-]*$")]


class Kept(BaseModel):
    """A part of a layout. A field it does not know is left out, never refused: a newer page
    saving to an older server loses that field alone, not the save."""

    model_config = ConfigDict(extra="ignore")


class Placed(Kept):
    """What lies on the People wall. One filed with no place, by a program, is laid out by its
    ties when the wall is next opened."""

    x: At | None = None
    y: At | None = None

    @model_validator(mode="after")
    def _both(self) -> Placed:
        if (self.x is None) != (self.y is None):
            raise ValueError("a place on a wall is an x and a y")
        return self


class Card(Placed):
    #: Placed by the app rather than by hand, so tidying the wall may move it.
    auto: bool = False


class Group(Kept):
    id: Ident
    name: str = Field(default="", max_length=MAX_WORDS)
    #: The cards it holds, by the entity's id or a free card's own.
    of: list[Ident] = Field(default_factory=list, max_length=MAX_CARDS)
    tint: Tint | None = None


class Free(Placed):
    """A card that is only the wall's: a note, a theory. Never a fact of the case."""

    id: Ident
    kind: Literal["note", "theory"] = "note"
    text: str = Field(default="", max_length=MAX_WORDS)
    w: Size | None = None
    #: Where a theory stands with the analyst; a note has none.
    state: Literal["open", "leading", "dropped"] | None = None


class Pinned(Kept):
    """A note of the order of battle: beside the unit or the force it is about (`on`), or apart from them."""

    id: Ident
    text: str = Field(default="", max_length=MAX_WORDS)
    on: Ident | None = None


class Beside(Pinned):
    """A note of the family tree, `x` and `y` from the card of who it is about, or from the tree's own start."""

    x: At = 0.0
    y: At = 0.0


class Line(Kept):
    """A line that is only the wall's: 1 speaks for, -1 against, 0 neither."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True, serialize_by_alias=True)

    id: Ident
    #: `from` is a word of the language, so the field goes by it as an alias, in and out.
    from_: Ident = Field(alias="from")
    to: Ident
    text: str = Field(default="", max_length=MAX_WORDS)
    side: Literal[-1, 0, 1] = 0


class People(Kept):
    cards: dict[Ident, Card] = Field(default_factory=dict, max_length=MAX_CARDS)
    groups: list[Group] = Field(default_factory=list, max_length=MAX_GROUPS)
    free: list[Free] = Field(default_factory=list, max_length=MAX_FREE)
    lines: list[Line] = Field(default_factory=list, max_length=MAX_LINES)
    #: Ties of the case left undrawn on this wall, by their id.
    hidden: list[Ident] = Field(default_factory=list, max_length=MAX_UNITS)


class Orbat(Kept):
    roots: list[Ident] = Field(default_factory=list, max_length=MAX_ROOTS)
    sides: dict[Ident, Literal["friend", "hostile", "neutral", "unknown"]] = Field(default_factory=dict, max_length=MAX_UNITS)
    folds: dict[Ident, bool] = Field(default_factory=dict, max_length=MAX_UNITS)
    hidden: list[Ident] = Field(default_factory=list, max_length=MAX_UNITS)
    loose: list[Ident] = Field(default_factory=list, max_length=MAX_UNITS)
    #: A parent's units in the order they were set by hand.
    order: dict[Ident, list[Ident]] = Field(default_factory=dict, max_length=MAX_UNITS)
    notes: list[Pinned] = Field(default_factory=list, max_length=MAX_FREE)

    @model_validator(mode="after")
    def _ordered(self) -> Orbat:
        if sum(len(units) for units in self.order.values()) > MAX_UNITS:
            raise ValueError(f"a wall orders {MAX_UNITS} units at most")
        return self


class Family(Kept):
    roots: list[Ident] = Field(default_factory=list, max_length=MAX_ROOTS)
    folds: dict[Ident, bool] = Field(default_factory=dict, max_length=MAX_UNITS)
    notes: list[Beside] = Field(default_factory=list, max_length=MAX_FREE)


def _small(value: Any, depth: int = 0) -> None:
    """Refuse what a switch or a position never is: deep, or a number JSON has no word for."""
    if depth > 4:
        raise ValueError("nested too deep")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("not a number")
    for inner in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        _small(inner, depth + 1)


class WallSpec(Kept):
    """A wall's layout, as the browser keeps it."""

    view: Literal["people", "orbat", "family"] = "people"
    #: The day the wall is read at; none follows today.
    day: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")] | None = None
    people: People = Field(default_factory=People)
    orbat: Orbat = Field(default_factory=Orbat)
    family: Family = Field(default_factory=Family)
    #: What is shown and where the camera stands: the browser's own switches, kept as they come.
    show: dict[str, Any] = Field(default_factory=dict)
    camera: dict[str, Any] = Field(default_factory=dict)

    @field_validator("day")
    @classmethod
    def _a_day(cls, value: str | None) -> str | None:
        if value is not None:
            date.fromisoformat(value)
        return value

    @model_validator(mode="after")
    def _look(self) -> WallSpec:
        for part in (self.show, self.camera):
            _small(part)
            if len(json.dumps(part)) > MAX_LOOK_CHARS:
                raise ValueError("what the wall shows is too large to keep")
        return self


class WallError(Exception):
    """A wall that cannot be saved as asked: `status` is the answer's own."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stem_of(name: str) -> str:
    """The file a wall's name stands for."""
    return layout.existing_stem(name, FALLBACK)


def read(case: Case, name: str) -> dict[str, Any] | None:
    """A wall's record as the case keeps it, or None when there is none by that name."""
    from ..workspace import CaseError

    try:
        saved = json.loads(case.resolve_inside(layout.wall_rel(name)).read_text(encoding="utf-8"))
    except (CaseError, OSError, ValueError):
        return None
    if not isinstance(saved, dict) or saved.get("azimut_wall") != VERSION or not isinstance(saved.get("spec"), dict):
        return None
    return saved


def names(case: Case) -> Iterator[str]:
    for path in sorted(case.subdir(layout.WALLS_DIR).glob("*.json")):
        if not path.name.startswith("."):
            yield path.stem


def thumb_of(case: Case, name: str) -> str | None:
    rel = layout.wall_thumb_rel(name)
    return rel if case.resolve_inside(rel).is_file() else None


def _follow(ids: list[str], moved: dict[str, str]) -> list[str]:
    return list(dict.fromkeys(moved.get(ident, ident) for ident in ids))


def _follow_keys(held: dict[str, Any], moved: dict[str, str]) -> dict[str, Any]:
    """The same values under the ids that answer now. What the survivor already holds wins."""
    out = {ident: value for ident, value in held.items() if ident not in moved}
    for ident, value in held.items():
        if ident in moved:
            out.setdefault(moved[ident], value)
    return out


def followed(case: Case, spec: dict[str, Any]) -> dict[str, Any]:
    """A wall's layout with each merged entity under the id it answers to now."""
    full = WallSpec.model_validate(spec).model_dump(mode="json")
    people, orbat, family = full["people"], full["orbat"], full["family"]
    # every id a layout may hold, a folded or hidden unit's included: one read of the redirects
    ids = {*people["cards"], *orbat["roots"], *orbat["sides"], *orbat["folds"], *orbat["hidden"], *orbat["loose"],
           *orbat["order"], *family["roots"], *family["folds"]}
    ids |= {unit for units in orbat["order"].values() for unit in units}
    pinned = [note for note in (*orbat["notes"], *family["notes"]) if note["on"]]
    ids |= {note["on"] for note in pinned}
    moved = {old: row["id"] for old, row in case.entity_redirects(sorted(ids)).items()} if ids else {}
    if not moved:
        return full
    people["cards"] = _follow_keys(people["cards"], moved)
    for group in people["groups"]:
        group["of"] = _follow(group["of"], moved)
    for line in people["lines"]:
        line["from"], line["to"] = moved.get(line["from"], line["from"]), moved.get(line["to"], line["to"])
    for note in pinned:
        note["on"] = moved.get(note["on"], note["on"])
    for part, keys in ((orbat, ("sides", "folds", "order")), (family, ("folds",))):
        for key in keys:
            part[key] = _follow_keys(part[key], moved)
    orbat["order"] = {parent: _follow(units, moved) for parent, units in orbat["order"].items()}
    for part, keys in ((orbat, ("roots", "hidden", "loose")), (family, ("roots",))):
        for key in keys:
            part[key] = _follow(part[key], moved)
    return full


def _place(case: Case, title: str, name: str | None) -> tuple[str, str | None]:
    """The stem a save lands on, and the record it renames there, if it does."""
    folder = case.subdir(layout.WALLS_DIR)
    wanted = layout.slugify(title, FALLBACK)
    live = {path.stem for path in folder.glob("*.json")}
    trashed = case.trashed_stems(layout.WALLS_DIR)
    if name is None:
        return layout.free_stem({stem.casefold() for stem in live} | trashed, wanted, FALLBACK), None
    old = stem_of(name)
    if read(case, old) is None:
        raise WallError(404, "this wall is no longer in the case")
    if wanted == old:
        return old, None
    if any(stem.casefold() == wanted.casefold() and stem != old for stem in live):
        raise WallError(409, "another wall already uses that name")
    if wanted.casefold() in trashed and wanted.casefold() != old.casefold():
        raise WallError(409, "a wall in the Trash uses that name")
    return wanted, layout.wall_rel(old)


def save(case: Case, title: str, spec: dict[str, Any], *, name: str | None = None, revision: int | None = None) -> dict[str, Any]:
    """Keep a wall and file it: a new one under the next free name, or the one called `name`.

    `spec` is a `WallSpec` already checked. A title that is not the wall's own renames it.
    """
    if len(json.dumps(spec)) > MAX_SPEC_CHARS:
        raise WallError(413, "this wall is too large to keep")
    with case.lock:
        stem, rename = _place(case, title, name)
        before = read(case, stem_of(name)) if name is not None else None
        held = int((before or {}).get("revision") or 0)
        if before is not None and revision is not None and revision != held:
            raise WallError(409, "this wall changed since it was opened here; open it again to see it as it is now")
        rel = layout.wall_rel(stem)
        # A rename lands first, on its own: the wall and its preview move, and what names them
        # follows (`engine/renames.py`). The save then writes onto the new name like any other.
        if rename is not None:
            renames.rename_record(case, TYPE, rename, rel)
        stamp = now()
        record = {
            "azimut_wall": VERSION,
            "title": stem,
            "created_at": (before or {}).get("created_at") or stamp,
            "updated_at": stamp,
            "revision": held + 1,
            "app_version": __version__,
            "spec": spec,
        }
        write_json_atomic(case.resolve_inside(rel), record)
        entity = case.find_entity(attr="spec", value=rel)
        if entity is None:
            entity = case.add_entity(TYPE, stem, attrs={"spec": rel}, by=PRODUCER)
    return {"name": stem, "title": stem, "revision": record["revision"], "updated_at": stamp, "spec_path": rel,
            "id": entity["id"]}


def keep_thumb(case: Case, name: str, data: bytes) -> str:
    """The preview the lists show for a wall, as the WebP it was read again into."""
    stem = stem_of(name)
    rel, thumb = layout.wall_rel(stem), layout.wall_thumb_rel(stem)
    with case.lock:
        if read(case, stem) is None:
            raise WallError(404, "no such wall in the case")
        replace_atomic(case.resolve_inside(thumb), data)
        entity = case.find_entity(attr="spec", value=rel)
        if entity and (entity.get("attrs") or {}).get("thumb") != thumb:
            case.update_entity(entity["id"], {"attrs": {"thumb": thumb}})
    return thumb


def duplicate(case: Case, name: str) -> dict[str, Any]:
    """A copy under the next free name, its preview with it: a theory tried without breaking the first."""
    stem = stem_of(name)
    with case.lock:
        saved = read(case, stem)
        if saved is None:
            raise WallError(404, "no such wall in the case")
        answer = save(case, f"{stem} copy", saved["spec"])
        source = case.resolve_inside(layout.wall_thumb_rel(stem))
        if source.is_file():
            keep_thumb(case, answer["name"], source.read_bytes())
    return answer


def rows(case: Case) -> list[dict[str, Any]]:
    """The case's walls as their list shows them, the last changed first."""
    from . import wallscene

    kept = [(name, saved) for name in names(case) if (saved := read(case, name)) is not None]
    asked = {name: asks(saved["spec"]) for name, saved in kept}
    trees = wallscene.sizes(case, {name: {"units": roots, "family": family} for name, (_, roots, family) in asked.items()})
    out = [{
        "name": name,
        "title": saved.get("title") or name,
        "view": saved["spec"].get("view") or "people",
        "cards": len(asked[name][0]),
        "units": trees[name]["units"],
        "family": trees[name]["family"],
        "updated_at": saved.get("updated_at"),
        "revision": int(saved.get("revision") or 0),
        "thumb": thumb_of(case, name),
    } for name, saved in kept]
    out.sort(key=lambda row: (str(row["updated_at"] or ""), str(row["name"])), reverse=True)
    return out


def asks(spec: dict[str, Any]) -> tuple[list[str], list[str], list[str]]:
    """What a wall reads of the case: its cards, its forces and its family.

    A tree nobody chose the start of is read from the cards while it is the one on screen, as
    the browser asks for it (`sceneAsk`, `lib/wall/spec.js`).
    """
    cards = _ids(spec, "people", "cards")
    roots = list(dict.fromkeys([*_ids(spec, "orbat", "roots"), *_ids(spec, "orbat", "loose")]))
    family = _ids(spec, "family", "roots")
    return cards, roots or (cards if spec.get("view") == "orbat" else []), family or (cards if spec.get("view") == "family" else [])


def _ids(spec: dict[str, Any], part: str, key: str) -> list[str]:
    held = (spec.get(part) or {}).get(key)
    return [ident for ident in held if isinstance(ident, str)] if isinstance(held, (list, dict)) else []
