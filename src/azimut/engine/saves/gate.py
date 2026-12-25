"""A page that read the case before another save was brought into it cannot write its old copy back.

An editor sends a whole note, a whole composition: one written from what the case held before a
joining would undo what came in, without a word. So a case has a **stamp**, given with the case
when a page opens it and changed each time a save is brought in. Every write of a page names the
stamp it holds (`HEADER`), and one from before is refused; the page then reads the case again.

`closed` keeps the two apart while the case is being written: the writes already under way finish
first, and the others wait at the door, where their stamp is checked once it opens. Without it, one
checked before could land after. A write that names no stamp, a program's, waits as well and then
goes through, onto the joined case.

The door is the server's (`server.CaseGate`), since what a page writes goes through some fifty routes.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from ...workspace import ensure_dir, write_text_atomic
from . import link
from .format import SaveError

if TYPE_CHECKING:
    from ...workspace import Case

HEADER = b"x-azimut-case-stamp"
#: What a page sends for a case no save was ever brought into.
NONE = "none"
#: How long the writes under way are waited for: an export or a large import is one of them.
PATIENCE = 60.0
_POLL = 0.05

_turn = threading.Lock()
_writing: dict[str, int] = {}
_closed: set[str] = set()


def stamp(case: "Case") -> str:
    """The case's stamp, "" while no save was brought into it."""
    try:
        return (link.folder(case) / "stamp").read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        return ""


def restamp(case: "Case") -> None:
    ensure_dir(link.folder(case))
    write_text_atomic(link.folder(case) / "stamp", uuid.uuid4().hex)


def outdated(case: "Case", given: str) -> bool:
    """Whether a page holding the stamp ``given`` read the case before the last save brought in, or
    while one was half in, which reading the case again finishes. One that stopped following its saves
    has no stamp any more, and refuses nobody."""
    from . import applying

    if applying.pending(case):
        return True
    now = stamp(case)
    return bool(now) and given != now


def enter(case_id: str) -> bool:
    """Begin a write, or False while the case is closed. `leave` once it is answered."""
    with _turn:
        if case_id in _closed:
            return False
        _writing[case_id] = _writing.get(case_id, 0) + 1
        return True


def leave(case_id: str) -> None:
    with _turn:
        left = _writing.get(case_id, 0) - 1
        if left > 0:
            _writing[case_id] = left
        else:
            _writing.pop(case_id, None)


@contextmanager
def closed(case_id: str, check: Callable[[], None]) -> Iterator[None]:
    """Hold every other write to a case. ``check`` raises when the analyst gives up waiting for the
    ones under way."""
    with _turn:
        if case_id in _closed:
            raise SaveError("another save is being brought into this case")
        _closed.add(case_id)
    try:
        until = time.monotonic() + PATIENCE
        while True:
            with _turn:
                if not _writing.get(case_id):
                    break
            check()
            if time.monotonic() > until:
                raise SaveError("something is still being written in this case; try again once it is done")
            time.sleep(_POLL)
        yield
    finally:
        with _turn:
            _closed.discard(case_id)
