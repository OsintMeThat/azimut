"""The saves in progress: one at a time per case, each in a thread of its own.

Not the case's job queue (`engine/workqueue.py`): that queue is one worker for every case, and a
large first save would hold every thumbnail of the workspace behind it. A run is not durable
either, on purpose: a restart sends nothing by itself, and the next press takes up where the cut
one stopped (`saving` keeps what was already sent).
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ... import errors
from .format import SaveError

logger = logging.getLogger(__name__)

#: How many finished runs stay readable, so a tab that comes back learns how one ended.
_KEPT = 50


class Cancelled(Exception):
    """The analyst stopped the run."""


class Busy(SaveError):
    def __init__(self) -> None:
        super().__init__("a save of this case is already running")


@dataclass
class Run:
    kind: str  # save | share | bring | get | join
    case_id: str = ""
    #: Where it sends, in words: a share goes elsewhere than where the case still stands.
    to: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    state: str = "running"  # running | done | failed | cancelled
    #: What it is doing: reading, sending, checking, fetching, opening, applying.
    stage: str = "reading"
    done: int = 0
    total: int = 0
    error: str = ""
    result: dict[str, Any] = field(default_factory=dict)
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)
    _ended: threading.Event = field(default_factory=threading.Event, repr=False)

    def step(self, stage: str, total: int = 0) -> None:
        self.check()
        self.stage, self.done, self.total = stage, 0, total

    def add(self, count: int) -> None:
        """The `Progress` a store is handed."""
        self.check()
        self.done += count

    def check(self) -> None:
        if self._stop.is_set():
            raise Cancelled()

    def said(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "case_id": self.case_id, "to": self.to, "state": self.state,
                "stage": self.stage, "done": self.done, "total": self.total, "error": self.error,
                "result": self.result}


_lock = threading.Lock()
_runs: dict[str, Run] = {}


def start(kind: str, work: Callable[[Run], dict[str, Any]], *, case_id: str = "", to: str = "") -> Run:
    """Run ``work`` in the background. `Busy` when one is already running on that case."""
    run = Run(kind=kind, case_id=case_id, to=to)
    with _lock:
        if case_id and any(one.case_id == case_id and one.state == "running" for one in _runs.values()):
            raise Busy()
        _runs[run.id] = run
        for old in [one.id for one in _runs.values() if one.state != "running"][:-_KEPT]:
            del _runs[old]
    threading.Thread(target=_go, args=(run, work), name=f"azimut-saves-{run.id[:8]}", daemon=True).start()
    return run


def _go(run: Run, work: Callable[[Run], dict[str, Any]]) -> None:
    try:
        run.result = work(run) or {}
        run.state = "done"
    except Cancelled:
        run.state = "cancelled"
    except Exception as exc:
        if not isinstance(exc, SaveError):
            logger.warning("the %s run failed", run.kind, exc_info=True)
        run.error = errors.explain(exc)
        run.state = "failed"
    finally:
        run._ended.set()


def get(run_id: str) -> Run | None:
    with _lock:
        return _runs.get(run_id)


def of_case(case_id: str) -> Run | None:
    """The run of a case still going, else the last one that ended."""
    with _lock:
        found = [one for one in _runs.values() if one.case_id == case_id]
    return next((one for one in found if one.state == "running"), found[-1] if found else None)


def cancel(run: Run) -> None:
    run._stop.set()


def wait(run: Run, timeout: float = 60.0) -> bool:
    return run._ended.wait(timeout)


def settle(case_id: str, timeout: float = 30.0) -> bool:
    """Stop the run of a case about to be moved or deleted, wait for it to let go, and say whether
    it did: one that is writing in the case finishes that first."""
    run = of_case(case_id)
    if run is None or run.state != "running":
        return True
    cancel(run)
    return wait(run, timeout)


def settle_all(timeout: float = 30.0) -> bool:
    with _lock:
        going = [one for one in _runs.values() if one.state == "running"]
    for run in going:
        cancel(run)
    return all([wait(run, timeout) for run in going])
