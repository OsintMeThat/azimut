"""Where cases are saved: the drives of this computer, the place chosen, and the GitHub tokens.

Nothing here reaches the network but `POST /api/saves/place/check` for a repository, the analyst's
press. The rest reads and writes settings on this machine; the tokens, one per account or
organisation, are kept apart (`engine/publishsecrets.py`) and only ever said by their last characters.

A program is refused all of it, reading included: choosing where a case goes is the analyst's, and
a drive's folder can be named after their account.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator

from ..engine import publishsecrets
from ..engine.saves import github, places
from ..engine.saves.format import SaveError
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
    owner: str = Field(max_length=100)
    token: str = Field(max_length=publishsecrets.MAX_SECRET + 20)


class Check(Choice):
    #: For the repository's owner, kept once GitHub answers with it.
    token: str = Field(default="", max_length=publishsecrets.MAX_SECRET + 20)
    #: Only to look at what is saved there, which asks for less than saving does.
    reading: bool = False


@router.get("/places")
def read_places() -> dict[str, Any]:
    return places.said()


@router.put("/place")
def choose_place(body: Choice) -> dict[str, Any]:
    """Where cases go from now on. A case already saved goes on where it is."""
    try:
        places.choose(places.asked(body.kind, body.path, body.repo))
    except SaveError as exc:
        raise refused(exc) from exc
    return places.said()


@router.post("/place/check")
def check_place(body: Check) -> dict[str, Any]:
    """Whether cases can be saved there, or only looked for (`reading`), for a place the analyst is
    about to use. It is not chosen for that: one case can go there alone, or come from there. A
    repository is asked on GitHub, and nothing is written."""
    sentence = ""
    try:
        place = places.asked(body.kind, body.path, body.repo, reading=body.reading)
        if place.kind == "github":
            ok, sentence = github.check(place.repo, body.token, reading=body.reading)
            if not ok:
                raise SaveError(sentence)
            if body.token.strip():
                github.keep_token(github.owner_of(place.repo), body.token)
    except SaveError as exc:
        raise refused(exc) from exc
    return {"place": places.shown(place), "sentence": sentence, "tokens": github.tokens()}


@router.put("/preferences")
def set_preferences(body: Preferences) -> dict[str, Any]:
    places.prefer(me=body.me, remind=body.remind)
    return places.said()


@router.put("/github/token")
def keep_token(body: Token) -> dict[str, Any]:
    """Keep the token of an account or an organisation, or forget it when it is empty."""
    try:
        github.keep_token(body.owner, body.token)
    except SaveError as exc:
        raise refused(exc) from exc
    return places.said()
