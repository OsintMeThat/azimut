"""The places this computer can save cases to, and the one the analyst chose."""

from __future__ import annotations

from typing import Any

from ... import config
from .stores import Place

#: How long the reminder waits, in days; 0 never reminds.
REMIND = (3, 7, 0)
MAX_NAME = 60


def chosen() -> Place | None:
    return Place.read(config.load_settings().get("saves_place"))


def choose(place: Place) -> None:
    def write(settings: dict[str, Any]) -> None:
        settings["saves_place"] = place.said()

    config.update_settings(write)


def my_name() -> str:
    """What the analyst signs their saves with, "" for nothing."""
    return str(config.load_settings().get("saves_name") or "")[:MAX_NAME]


def remind_days() -> int:
    days = config.load_settings().get("saves_remind")
    return days if days in REMIND else REMIND[0]


def label(place: Place) -> str:
    """A place in the analyst's words: "Google Drive", "GitHub", or the folder's own name."""
    if place.kind == "github":
        return "GitHub"
    return place.path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] or place.path


def where(place: Place) -> str:
    return place.repo if place.kind == "github" else place.path
