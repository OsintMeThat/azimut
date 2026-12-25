"""Server-sent events: the app hears about things that happen behind its back.

The capture extension files screenshots through /api/ingest while the app tab
just sits there — without a push channel the user would have to reload to see
their own capture. This is that channel: an in-process pub/sub (no broker, no
persistence — spec §4) streamed over SSE. Same-origin only, so it stays inside
the local-first rule: the browser talks to its own backend, nothing else.

Events are advisory nudges ("case X gained a capture"), never the data itself:
a consumer reacts by re-fetching through the normal API, so a missed event
costs a refresh, not correctness.

There are now three kinds of listener — the app's own tab, a second app tab, and
every map panel the extension has open over someone else's map — and one file
each of them writes to. So the vocabulary is fixed here rather than left to the
producers. Every event carries ``case_id``; the rest is what a consumer needs to
decide whether the nudge is about the thing it is holding:

``capture``       the extension filed a screenshot (``path``, ``title``, ``site``)
``bookmark``      the extension filed a page (``entity_id``, ``title``, ``url``)
``place``         the extension filed a point (``entity_id``, ``title``, ``site``)
``saved``         the app's own saved work changed: a point, a capture, a deletion
``grid``          a search grid was created or replaced (``name``, ``title``, ``revision``)
``grid-marks``    cells were marked on a grid (``name``, ``revision``)
``grid-removed``  a grid was discarded (``name``)
``geolocating``    the scene being geolocated changed: started, ended, or a capture
                  attached (``video`` and ``draft``, both null once it ended; a capture
                  attached adds ``capture``, its path, and ``captures``, the count now)
``scenes``        a file's scenes to prove changed: an Inspect save that moved them, a
                  proof's time stated or a proof saved (``video``, null for a proof
                  saved), a scene marked, abandoned or restored
``changed``       a program wrote to the case through the API: the MCP server, a
                  plugin, an analyst's agent (`server.ProgramWrites`). The tab reads
                  the case again, once for a burst

``online``        what is saved of a case changed: a save ended, or its saves are no longer
                  followed (`api/saves.py`)

The first three are the ones the analyst cannot see happening, so the app says so
out loud when they arrive; the rest are quiet and only refresh what they name. The
grid pair carries the file's ``revision`` because a surface that has just written
it hears its own nudge back, and a revision it already holds is how it tells that
apart from someone else's mark.

Two channels, one bus: the app reads ``/api/events`` same-origin, and the
extension reads ``/api/ingest/events`` with the pairing token — a content script's
own fetch carries the *map site's* origin, which the local guard refuses, so the
panel never opens this itself. Its background worker holds one stream for every
panel (``extension/background.js``).
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

router = APIRouter(prefix="/api", tags=["events"])

# One queue per connected listener. Bounded so one stuck consumer can't grow
# memory — events are droppable nudges (see module docstring), so a full queue
# just loses a refresh hint, never data.
_subscribers: set[asyncio.Queue] = set()
_QUEUE_SIZE = 64
# The loop each stream waits on, so a stream can be ended from another thread.
_loops: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}
_END = None  # put on a queue, it ends that stream


def subscribe() -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=_QUEUE_SIZE)
    _subscribers.add(q)
    try:
        _loops[q] = asyncio.get_running_loop()
    except RuntimeError:
        pass  # subscribed outside a loop (tests); ended by a plain put
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    _subscribers.discard(q)
    _loops.pop(q, None)


def _put_end(q: asyncio.Queue) -> None:
    try:
        q.put_nowait(_END)
    except asyncio.QueueFull:
        q.get_nowait()  # the oldest nudge gives way; the end must get through
        q.put_nowait(_END)


def end_streams() -> None:
    """End every open stream, so a server asked to stop can: uvicorn waits for open
    responses before it lets go, and a stream only ends when its listener leaves.
    Install and restart calls this (engine/selfupdate.py); the listeners reconnect
    to whichever Azimut answers next."""
    for q in list(_subscribers):
        loop = _loops.get(q)
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(_put_end, q)
        else:
            _put_end(q)


def _put(q: asyncio.Queue, event: dict[str, Any]) -> None:
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:
        pass  # a saturated listener misses a nudge, nothing more


def _on_loop(loop: asyncio.AbstractEventLoop) -> bool:
    try:
        return asyncio.get_running_loop() is loop
    except RuntimeError:
        return False


def publish(event: dict[str, Any]) -> None:
    """Fan an event out to every listener. Non-blocking by design: called from
    request handlers that must never wait on a slow consumer. From another thread (a
    route run in the thread pool, a job) it is handed to the stream's own loop, which
    a queue needs to wake its reader at once rather than at the next ping."""
    for q in list(_subscribers):
        loop = _loops.get(q)
        if loop is None or loop.is_closed() or _on_loop(loop):
            _put(q, event)
            continue
        try:
            loop.call_soon_threadsafe(_put, q, event)
        except RuntimeError:
            pass  # the loop closed meanwhile: its stream is gone with it


#: What a plugin's panel adds to the writes it sends through its host
#: (`lib/plugins/host.svelte.js`).
PLUGIN_HEADER = "x-azimut-plugin"


def from_program(header_names: Any) -> bool:
    """Whether a request came from a program rather than from a page of the app: it
    carries neither ``Origin`` nor ``Sec-Fetch-Site``, which a browser sends on every
    write a page makes, or it is a plugin's panel saying so. Takes the request's header
    names, in lower case."""
    names = set(header_names)
    return PLUGIN_HEADER in names or not ({"origin", "sec-fetch-site"} & names)


def program_changed(case_id: str) -> None:
    """A program changed this case: every tab showing it reads it again."""
    publish({"type": "changed", "case_id": case_id})


# How long the stream waits for an event before emitting a keepalive comment.
# The ping doubles as the disconnect probe: a closed client is only noticed at
# a write, so this bounds how long a dead connection can linger. Tests shrink it.
_PING_SECONDS = 15.0


async def sse_stream(q: asyncio.Queue, is_disconnected):
    """The SSE generator, separated from the route so it is testable without
    a live transport (TestClient deadlocks on infinite streams). One `data:`
    line per event; `: ping` comments double as keepalive and as the moment a
    dead connection gets noticed (a closed client only fails at a write)."""
    try:
        # an immediate comment line lets EventSource settle the connection
        yield ": connected\n\n"
        while not await is_disconnected():
            try:
                event = await asyncio.wait_for(q.get(), timeout=_PING_SECONDS)
            except asyncio.TimeoutError:
                yield ": ping\n\n"
                continue
            if event is _END:
                return
            yield f"data: {json.dumps(event)}\n\n"
    finally:
        unsubscribe(q)


@router.get("/events")
async def events(request: Request) -> StreamingResponse:
    return StreamingResponse(
        sse_stream(subscribe(), request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
