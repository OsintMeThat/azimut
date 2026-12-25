"""Where cases are saved: the drives of this computer, the place chosen, and the GitHub token.

Nothing here reaches the network but `POST /api/saves/github/check`, the analyst's press. The rest
reads and writes settings on this machine; the token is kept apart (`engine/publishsecrets.py`) and
only ever said by its last characters.

A program is refused all of it, reading included: choosing where a case goes is the analyst's, and
a drive's folder can be named after their account.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from ..engine import publishsecrets
from ..engine.saves import github, places
from ..engine.saves.format import SaveError
from ..engine.saves.stores import Place
from .saves import PRESS, refused

router = APIRouter(prefix="/api/saves", tags=["saves"], dependencies=PRESS)


class Choice(BaseModel):
    kind: str = Field(pattern="^(folder|github)$")
    path: str = Field(default="", max_length=places.MAX_PATH)
    repo: str = Field(default="", max_length=300)


class Preferences(BaseModel):
    """A field left out stays as it is."""

    me: str | None = Field(default=None, max_length=200)
    remind: int | None = None

    @field_validator("remind")
    @classmethod
    def offered(cls, value: int | None) -> int | None:
        if value is not None and value not in places.REMIND:
            raise ValueError("choose after how many days to be reminded")
        return value


class Token(BaseModel):
    token: str = Field(max_length=publishsecrets.MAX_SECRET + 20)


class Repository(BaseModel):
    repo: str = Field(max_length=300)


@router.get("/places")
def read_places() -> dict[str, Any]:
    return places.said()


@router.put("/place")
def choose_place(body: Choice) -> dict[str, Any]:
    """Where cases go from now on. A case already saved goes on where it is."""
    try:
        places.choose(places.folder(body.path) if body.kind == "folder"
                      else Place("github", repo=github.repository_of(body.repo)))
    except SaveError as exc:
        raise refused(exc) from exc
    return places.said()


@router.put("/preferences")
def set_preferences(body: Preferences) -> dict[str, Any]:
    places.prefer(me=body.me, remind=body.remind)
    return places.said()


@router.put("/github/token")
def keep_token(body: Token) -> dict[str, Any]:
    """Keep the token, or forget it when it is empty."""
    try:
        publishsecrets.write(github.SECRET, body.token)
    except publishsecrets.SecretError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return places.said()


@router.post("/github/check")
def check_repository(body: Repository) -> dict[str, Any]:
    """Ask GitHub whether cases can be saved there. Nothing is written."""
    ok, sentence = github.check(body.repo)
    return {"ok": ok, "sentence": sentence}
