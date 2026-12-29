"""What the button beside a case's name says.

Read from this computer alone, but for the saves of a folder, which are files on this computer too.
A place on the network is only asked on a press (`look`), or when the case opens if the analyst
ticked that for it (`Link.watch`); until then the last answer stands.
"""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from ..filescreen import VIDEO_SUFFIXES
from . import bringing, changes, history, keys, link, places, runs, saving, scan
from .format import SaveError
from .link import Link
from .stores import Place, open_store

if TYPE_CHECKING:
    from ...workspace import Case

_turn = threading.Lock()
#: What the last look in a case's place found, by case: `theirs` and why it failed, if it did.
_looked: dict[str, dict[str, Any]] = {}


def place_said(place: Place | None) -> dict[str, Any] | None:
    return None if place is None else places.shown(place)


def look(case: "Case") -> dict[str, Any]:
    """Ask the place for the saves this case does not hold yet, and keep the answer."""
    held = link.read(case)
    if held is None:
        return {"theirs": None, "error": ""}
    try:
        theirs, notice = _theirs(case, held)
        found = {"theirs": theirs, "error": notice}
    except (SaveError, OSError) as exc:
        found = {"theirs": None, "error": str(exc) if isinstance(exc, SaveError) else "the place could not be read"}
    with _turn:
        _looked[case.id] = found
    return found


def _theirs(case: "Case", held: Link) -> tuple[dict[str, Any] | None, str]:
    """The latest save this case does not hold, and what its place has to say."""
    key = keys.read(held.vault)
    if key is None:
        raise SaveError("this computer does not hold this case's key any more; give its password again")
    store = open_store(held.place)
    try:
        listing = store.listing(held.vault)
        held = saving.landed_late(case, held.place, key, store, listing) or held
        cache = link.folder(case) / "records"
        raws = history.raw_records(store, held.vault, listing, cache)
        records = history.opened(raws, held.vault, key, cache)
    finally:
        store.close()
    tip = history.ahead(records, held.parents)
    if tip is None:
        newer = bringing.newer_said(raws, listing)
        return ({**newer[0], "saves": len(newer), "apart": True} if newer else None), store.notice
    between = history.since(records, tip, held.parents)
    made = changes.merged([one.data.get("things") or [] for one in between]).said()
    pictures: list[str] = []
    for one in reversed(between):
        shown = one.data.get("news")
        pictures += [f"data:image/jpeg;base64,{image}" for image in shown if isinstance(image, str)] if isinstance(
            shown, list) else []
    return {
        **bringing.said(tip, listing),
        "changes": {**made, "pictures": pictures[: changes.MAX_PICTURES]},
        "saves": len(between),
        # it did not start from the save this case stands on: both sides have work of their own
        "apart": held.base not in history.ancestry(records, [tip.id]),
    }, store.notice


def looked(case_id: str) -> dict[str, Any]:
    with _turn:
        return dict(_looked.get(case_id) or {"theirs": None, "error": ""})


def forget(case_id: str) -> None:
    with _turn:
        _looked.pop(case_id, None)


def state(case: "Case", *, ask: bool = False, opened: bool = False) -> dict[str, Any]:
    """Everything the button and its panel show. ``ask`` reaches a place on the network too, and so
    does ``opened``, the case having just been opened, where the analyst ticked it."""
    held = link.read(case)
    run = runs.of_case(case.id)
    said: dict[str, Any] = {
        "linked": held is not None,
        "place": place_said(held.place if held is not None else places.chosen()),
        "me": places.my_name(),
        "run": run.said() if run is not None else None,
        "last": None, "due": None, "theirs": None, "error": "", "watch": False, "remind": False,
        "contents": None,
        # put together from two people's saves, and not saved since
        "together": False,
    }
    if run is not None and run.state == "running":
        return said  # the case is being read or written already; the rest is asked again once it ends
    if held is None:
        said["contents"] = contents(case)
        return said
    around = look(case) if ask or (opened and held.watch) or held.place.kind == "folder" else looked(case.id)
    held = link.read(case) or held  # a save it did not hear of may have been found there
    said["last"] = {"id": held.base, "at": held.base_at, "by": held.base_by, "mine": held.base_mine}
    said["watch"] = held.watch
    said["together"] = len(held.parents) > 1
    try:
        found = saving.unsaved(case, held)
        # None is a save whose own list was lost here: nothing can be counted, and all of it is due
        said["due"] = changes.Changes(other=True).said() if found is None else found.said() if found else None
    except (SaveError, OSError) as exc:
        said["error"] = str(exc)
    if said["due"] is None and said["together"]:
        said["due"] = changes.Changes(other=True).said()
    said["remind"] = said["due"] is not None and overdue(held.base_at)
    said["theirs"] = around["theirs"]
    said["error"] = said["error"] or around["error"]
    return said


def contents(case: "Case") -> dict[str, Any]:
    """What a whole save of the case holds, how much it weighs, and how much of that is videos,
    which are most of a large one and shrink no more."""
    size = videos = 0
    try:
        size = case.db_path.stat().st_size
        for name, _, status in scan.travelling(case):
            size += status.st_size
            videos += status.st_size if PurePosixPath(name).suffix.lower() in VIDEO_SUFFIXES else 0
    except (SaveError, OSError):
        size = videos = 0
    return {"entries": changes.contents(case.db_path), "bytes": size, "videos": videos}


def overdue(at: str) -> bool:
    days = places.remind_days()
    if not days:
        return False
    try:
        then = datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return (datetime.now(timezone.utc) - then).days >= days
