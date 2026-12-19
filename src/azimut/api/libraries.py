"""Libraries: the analyst's own arrangements of a case's notes, shelf by shelf (`engine/libraries.py`).

The Notebook reads every library of the case at once (they are small: shelves and note ids),
saves one whole on each change the analyst makes while arranging, and deletes one to the
Trash. A library only ever names notes; saving one writes no note.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator

from ..engine import libraries
from .cases import get_case
from .cases.common import delete_entity_deep

router = APIRouter(prefix="/api", tags=["notebook"])

#: A library's save: shelves and note ids, at most `libraries.MAX_NOTE_REFS` of them.
MAX_LIBRARY_BODY_BYTES = 2_000_000

#: An entity's id as the case writes it, and a shelf's own id as the Notebook draws it.
EntityId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
ShelfId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,40}$")]
Colour = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]


class ShelfIn(BaseModel):
    """One shelf: its notes by hand, or the folder it follows, and the shelves inside it."""

    id: ShelfId
    name: str = Field(min_length=1, max_length=libraries.MAX_TITLE)
    colour: Colour = libraries.DEFAULT_COLOUR
    #: The folder whose notes stand on the shelf with no one filing them; None for none.
    follows: str | None = Field(default=None, max_length=libraries.MAX_FOLDER)
    notes: list[EntityId] = Field(default_factory=list)
    #: The followed folder's notes taken off this shelf.
    hidden: list[EntityId] = Field(default_factory=list)
    shelves: list["ShelfIn"] = Field(default_factory=list)


class LibraryIn(BaseModel):
    title: str = Field(min_length=1, max_length=libraries.MAX_TITLE)
    description: str = Field(default="", max_length=libraries.MAX_DESCRIPTION)
    edition: Literal["internal", "public"] = "internal"
    #: Notes written since the library was made and kept out of it on purpose.
    left_out: list[EntityId] = Field(default_factory=list)
    shelves: list[ShelfIn] = Field(default_factory=list)

    @model_validator(mode="after")
    def _bounded(self) -> "LibraryIn":
        count = 0
        refs = len(self.left_out)
        ids: set[str] = set()
        stack = [(shelf, 0) for shelf in self.shelves]
        while stack:
            shelf, depth = stack.pop()
            count += 1
            refs += len(shelf.notes) + len(shelf.hidden)
            if depth >= libraries.MAX_DEPTH:
                raise ValueError(f"shelves nest {libraries.MAX_DEPTH} deep at most")
            if shelf.id in ids:
                raise ValueError("two shelves share one id")
            ids.add(shelf.id)
            stack.extend((inner, depth + 1) for inner in shelf.shelves)
        if count > libraries.MAX_SHELVES:
            raise ValueError(f"a library holds {libraries.MAX_SHELVES} shelves at most")
        if refs > libraries.MAX_NOTE_REFS:
            raise ValueError(f"a library names {libraries.MAX_NOTE_REFS} notes at most")
        return self

    def fields(self) -> dict[str, Any]:
        def shelf(item: ShelfIn) -> dict[str, Any]:
            return {
                "id": item.id,
                "name": " ".join(item.name.split()),
                "colour": item.colour.lower(),
                "follows": item.follows.strip("/") if item.follows and item.follows.strip("/") else None,
                "notes": list(dict.fromkeys(item.notes)),
                "hidden": list(dict.fromkeys(item.hidden)),
                "shelves": [shelf(inner) for inner in item.shelves],
            }

        return {
            "title": self.title,
            "description": " ".join(self.description.split()),
            "edition": self.edition,
            "left_out": list(dict.fromkeys(self.left_out)),
            "shelves": [shelf(item) for item in self.shelves],
        }


def _spec(case: Any, library_id: str) -> str:
    rel = libraries.spec_of(case.get_entity(library_id))
    if rel is None or libraries.read(case, rel) is None:
        raise HTTPException(status_code=404, detail="No such library in the case.")
    return rel


@router.get("/cases/{case_id}/libraries")
def list_libraries(case_id: str) -> dict[str, Any]:
    """Every library of the case, its shelves whole, the most recently saved first."""
    return {"items": libraries.listing(get_case(case_id))}


@router.post("/cases/{case_id}/libraries")
def new_library(case_id: str, body: LibraryIn) -> dict[str, Any]:
    """Make a library. The notes it will offer to file are those written from now on."""
    case = get_case(case_id)
    with case.lock:
        _, record, entity = libraries.save(case, None, body.fields())
    return libraries.view(entity, record)


@router.put("/cases/{case_id}/libraries/{library_id}")
def save_library(case_id: str, library_id: str, body: LibraryIn) -> dict[str, Any]:
    """Keep a library as the Notebook has it now, whole. Its title is its entity's label too."""
    case = get_case(case_id)
    with case.lock:
        rel = _spec(case, library_id)
        _, record, entity = libraries.save(case, rel, body.fields())
    return libraries.view(entity, record)


@router.delete("/cases/{case_id}/libraries/{library_id}")
def delete_library(case_id: str, library_id: str) -> dict[str, Any]:
    """Delete a library to the Trash. Its notes stay where they are, in every other library too."""
    case = get_case(case_id)
    with case.lock:
        _spec(case, library_id)
        return delete_entity_deep(case, library_id)
