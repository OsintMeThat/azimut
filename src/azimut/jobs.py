"""Tiny in-memory job registry for long-running work (downloads, …).

POST endpoints start a job in a thread and return its id; the UI polls
GET /api/jobs/{id}. Local single-user app — no persistence needed.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Callable

from . import errors

logger = logging.getLogger(__name__)

_jobs: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()

# Finished jobs kept for late polls; older ones are dropped when a new job
# starts, so a long session doesn't grow the registry without bound.
MAX_FINISHED = 100


def _evict_finished() -> None:
    """Drop the oldest finished jobs past MAX_FINISHED. Call under _lock."""
    finished = [jid for jid, job in _jobs.items() if job["status"] != "running"]
    for jid in finished[: max(0, len(finished) - MAX_FINISHED)]:
        del _jobs[jid]


def start(kind: str, work: Callable[..., Any], *, stoppable: bool = False) -> str:
    """Run `work(set_progress)` in a thread; returns the job id.

    ``stoppable`` calls it as ``work(set_progress, stopping)`` instead, where
    ``stopping()`` answers whether somebody has pressed cancel. A job that takes
    it is promising to check between units of work and to leave the unit it was
    part-way through unwritten — which is the only kind of cancellation this
    registry can offer, since a thread cannot be interrupted from outside.
    """
    job_id = uuid.uuid4().hex[:12]
    with _lock:
        _evict_finished()
        _jobs[job_id] = {"id": job_id, "kind": kind, "status": "running", "progress": {}}

    def set_progress(progress: dict[str, Any]) -> None:
        with _lock:
            if job_id in _jobs:
                _jobs[job_id]["progress"] = progress

    def stopping() -> bool:
        return cancelled(job_id)

    def runner() -> None:
        try:
            result = work(set_progress, stopping) if stoppable else work(set_progress)
            with _lock:
                _jobs[job_id].update(status="done", result=result)
        except Exception as exc:  # surfaced to the UI, not swallowed
            logger.warning("job %s (%s) failed: %r", job_id, kind, exc)
            with _lock:
                _jobs[job_id].update(status="error", error=errors.explain(exc))

    threading.Thread(target=runner, daemon=True).start()
    return job_id


def running() -> list[str]:
    """The kinds of the jobs still at work, oldest first."""
    with _lock:
        return [job["kind"] for job in _jobs.values() if job["status"] == "running"]


def cancel(job_id: str) -> bool:
    """Ask a running job to stop at its next safe point. Answers whether it heard.

    A flag, never a kill: the work decides where stopping is safe, and for the one
    job that takes it that is between two rows.
    """
    with _lock:
        job = _jobs.get(job_id)
        if not job or job["status"] != "running":
            return False
        job["cancelled"] = True
        return True


def cancelled(job_id: str) -> bool:
    with _lock:
        return bool((_jobs.get(job_id) or {}).get("cancelled"))


def get(job_id: str) -> dict[str, Any] | None:
    with _lock:
        job = _jobs.get(job_id)
        return dict(job) if job else None


def told(job_id: str, kind: str) -> dict[str, Any] | None:
    """A job of this kind as a program reads it: `{id, status, progress, message?}` and what it answered once
    done. `status` is running, done, failed or cancelled (a job asked to stop, whatever it ended on). None
    for no job of that kind under that id."""
    job = get(job_id)
    if job is None or job["kind"] != kind:
        return None
    status = job["status"]
    out: dict[str, Any] = {"id": job_id, "progress": job.get("progress") or {}}
    if job.get("cancelled") and status != "running":
        out["status"] = "cancelled"
    elif status == "error":
        out.update(status="failed", message=job.get("error") or errors.UNEXPECTED)
    else:
        out["status"] = status
    if status == "done" and isinstance(job.get("result"), dict):
        out.update(job["result"])
    return out


# -- one heavy computation at a time --------------------------------------------------------------
#
# A road sweep, a skyline rank and a scene measured from a video each hold a few hundred MB and the
# processor for seconds to minutes: they share one gate, light on the analyst's machine. Checked and
# taken under one lock, so two asks at once never both start.

_heavy_lock = threading.Lock()
#: What holds the gate, by its token, said as a sentence names it ("a road sweep").
_heavy: dict[str, str] = {}


class Busy(Exception):
    """Another heavy computation holds the gate: what it is."""


def _take(what: str) -> str:
    with _heavy_lock:
        if _heavy:
            raise Busy(f"{next(iter(_heavy.values())).capitalize()} is running: wait for it, or stop it.")
        token = uuid.uuid4().hex
        _heavy[token] = what
        return token


def _give_back(token: str) -> None:
    with _heavy_lock:
        _heavy.pop(token, None)


def start_heavy(kind: str, what: str, work: Callable[[Any, Any], Any]) -> str:
    """`start(kind, work, stoppable=True)` once the heavy gate is taken, given back when the work ends however it
    ends. `Busy` when another heavy computation holds it."""
    token = _take(what)

    def held(set_progress: Any, stopping: Any) -> Any:
        try:
            return work(set_progress, stopping)
        finally:
            _give_back(token)

    try:
        return start(kind, held, stoppable=True)
    except BaseException:
        _give_back(token)
        raise


@contextmanager
def heavy(what: str) -> Iterator[None]:
    """Hold the heavy gate while a computation the request waits for runs; `Busy` at once when it is held."""
    token = _take(what)
    try:
        yield
    finally:
        _give_back(token)
