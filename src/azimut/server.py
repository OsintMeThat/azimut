"""FastAPI application: API routers + built frontend served as static files."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__, config, errors
from .engine import workspacelock, workspacemove
from .workspace import Case, CaseError

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"

#: What a program driving Azimut (its MCP server, an analyst's agent) may probe for,
#: one short name per optional capability, answered sorted by ``/api/health``. Between
#: releases `main` still reads the last version, so the version cannot say which
#: routes this build has. A name is added with the code that provides it, and never
#: removed while a released MCP server may read it. `tests/test_health_features.py`
#: pins the list and finds each name in the app's own routes; docs/PROGRAMS.md says
#: what each one offers.
FEATURES = (
    "capture-locate-option",
    "dated-ties",
    "fit-check",
    "measure-scene",
    "osa-export",
    "osa-import",
    "plugins",
    "proof-seen",
    "road-sweep",
    "skyline-rank",
    "tiles-no-climb",
    "walls",
)

#: The port this run serves on, set by `launcher.serve` before the app is built.
#: Only used to name ourselves in the workspace lock, so another instance can
#: say *which* Azimut has the folder rather than only that one does.
SERVE_PORT: int | None = None

# The server binds localhost only, but that alone doesn't stop a web page the
# browser has open from reaching it. A page can hit 127.0.0.1 directly, or point
# a name it controls at 127.0.0.1 (DNS rebinding, where the Host header becomes
# that name). The Host must be a loopback name, which defeats rebinding. A
# cross-origin web Origin is turned away on every route except the token-gated
# ingest island, which opens itself to browser-extension origins on purpose.
# Origin alone is not enough: an <img>, a <script> or a link sends none on a GET,
# and a GET here can spend a provider's allowance or reach another host. The
# browser's `Sec-Fetch-Site` names the page that asked, so the API and the case
# files refuse one that is not this app's own (or a navigation typed by hand).
LOCAL_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})

#: `Sec-Fetch-Site` values naming another page: another site, or another port
#: or name of this machine.
FOREIGN_SITES = frozenset({"cross-site", "same-site"})
#: What a foreign page may not reach. The SPA itself stays open to a link, and
#: the ingest island answers only to its pairing token. A plugin's files are the
#: analyst's, so no other site loads them either.
FENCED_PREFIXES = ("/api/", "/files/", "/plugins/")
UNFENCED_PREFIXES = ("/api/ingest/",)
#: Who may frame the app's page: itself, and a browser extension's own page, which
#: is how the extension's notes panel shows a note beside any site. A web page may
#: not, since inside its frame the app's own calls are same-origin and a hidden one
#: could turn the analyst's clicks into deletes.
FRAME_ANCESTORS = "frame-ancestors 'self' chrome-extension: moz-extension: safari-web-extension:"


class BulkBodyLimit:
    """Bound routes that carry browser-assembled files or documents before parsing.

    Each route owns its number, so the limit stays beside the code that knows what the
    payload contains. This covers JSON documents, images and multipart comparison frames.
    """

    #: `(method, tail, module, attribute)`, where the tail is the path segments after
    #: `/api/cases/{case_id}/`. `*` stands for one segment of any value and a trailing
    #: `...` for any number of further segments — which is what every road out of a
    #: sheet's promotion needs, since each of them posts the whole table and each has a
    #: `/preview` beside it. Spelling those out one by one is how `promote/preview` went
    #: unbounded while `promote` was bounded, and then how `move/undo`, `proofs`, `parse`
    #: and `meta` went the same way — and then how the composer's own save, the route this
    #: middleware most obviously exists for, was never on the list at all. Which is why the
    #: gate is a test rather than this list: `test_hardening.py` enumerates every router the
    #: app mounts and fails on a body that can carry a table or a picture and answers no
    #: limit.
    ANY = "..."
    ROUTES: tuple[tuple[str, tuple[str, ...], str, str], ...] = (
        ("POST", ("notes", "pdf"), "notes", "MAX_PDF_BODY_BYTES"),
        ("POST", ("notes", "preview"), "notes", "MAX_PREVIEW_BODY_BYTES"),
        ("POST", ("notes", "html"), "notes", "MAX_PDF_BODY_BYTES"),
        ("POST", ("notes", "html", "preview"), "notes", "MAX_PREVIEW_BODY_BYTES"),
        # The note itself, on the three roads that write one. Declared after `notes/pdf`
        # so the export keeps its own, larger number.
        ("POST", ("notes",), "notes", "MAX_NOTE_BODY_BYTES"),
        ("PUT", ("notes",), "notes", "MAX_NOTE_BODY_BYTES"),
        ("PUT", ("notes", "*"), "notes", "MAX_NOTE_BODY_BYTES"),
        # and the one that reads a note unsaved, for Post
        ("POST", ("notes", "*", "pieces"), "notes", "MAX_NOTE_BODY_BYTES"),
        # a library, saved whole on each change made while arranging it
        ("POST", ("libraries",), "libraries", "MAX_LIBRARY_BODY_BYTES"),
        ("PUT", ("libraries", "*"), "libraries", "MAX_LIBRARY_BODY_BYTES"),
        # and its export for reading, with the diagrams the browser drew for every page
        ("POST", ("libraries", "*", "export"), "libraries", "MAX_EXPORT_BODY_BYTES"),
        # and the one that sends it to WordPress, with the diagrams the browser drew
        ("POST", ("notes", "*", "wordpress"), "notes", "MAX_PDF_BODY_BYTES"),
        # and the one that publishes its web folder to GitHub Pages
        ("POST", ("notes", "*", "github"), "notes", "MAX_PDF_BODY_BYTES"),
        ("POST", ("plates",), "plates", "MAX_PLATE_BODY_BYTES"),
        ("POST", ("analysis-views", "figure"), "analysis_views", "MAX_FIGURE_BODY_BYTES"),
        ("POST", ("map-plates", "export"), "mapplates", "MAX_EXPORT_BODY_BYTES"),
        ("POST", ("map-plates", "export", "pictures"), "mapplates", "MAX_PICTURES_BODY_BYTES"),
        ("POST", ("map-plates", "*", "figure"), "mapplates", "MAX_EXPORT_BODY_BYTES"),
        ("POST", ("map-plates",), "mapplates", "MAX_PLATE_BODY_BYTES"),
        ("POST", ("walls",), "walls", "MAX_WALL_BODY_BYTES"),
        ("POST", ("walls", "scene"), "walls", "MAX_SCENE_BODY_BYTES"),
        ("POST", ("walls", "hide"), "walls", "MAX_HIDE_BODY_BYTES"),
        ("PUT", ("walls", "*", "thumb"), "walls", "MAX_THUMB_BODY_BYTES"),
        ("POST", ("walls", "*", "figure"), "walls", "MAX_FIGURE_BODY_BYTES"),
        ("POST", ("walls", "bring"), "wallexchange", "MAX_BRING_BODY_BYTES"),
        ("POST", ("walls", "bring", "plan"), "wallexchange", "MAX_BRING_BODY_BYTES"),
        ("POST", ("walls", "bring", "redo"), "wallexchange", "MAX_BRING_BODY_BYTES"),
        ("POST", ("walls", "bring", "undo"), "wallexchange", "MAX_UNDO_BODY_BYTES"),
        ("POST", ("landmarks",), "landmarks", "MAX_SEARCH_BODY_BYTES"),
        ("PUT", ("landmarks", "*"), "landmarks", "MAX_SEARCH_BODY_BYTES"),
        ("POST", ("compare", "gif"), "compare", "MAX_GIF_BODY_BYTES"),
        ("POST", ("compare", "sequence"), "compare", "MAX_SEQUENCE_BODY_BYTES"),
        ("POST", ("compare", "sessions", "*", "preview"), "compare", "MAX_GIF_BODY_BYTES"),
        ("POST", ("compare", "sessions", "*", "images"), "compare", "MAX_KEEP_BODY_BYTES"),
        ("POST", ("compare", "sessions", "*", "evolution"), "compare", "MAX_SEQUENCE_BODY_BYTES"),
        ("POST", ("proofs",), "proofs", "MAX_PROOF_BODY_BYTES"),
        ("PUT", ("proofs", "*", "picture"), "proofs", "MAX_PROOF_BODY_BYTES"),
        ("POST", ("sheets",), "sheets", "MAX_SHEET_BODY_BYTES"),
        ("POST", ("sheets", "import"), "sheets", "MAX_SHEET_BODY_BYTES"),
        ("POST", ("sheets", "parse"), "sheets", "MAX_SHEET_BODY_BYTES"),
        ("POST", ("sheets", "*", "promote", ANY), "sheets", "MAX_SHEET_BODY_BYTES"),
        ("POST", ("sheets", "*", "move", ANY), "sheets", "MAX_SHEET_BODY_BYTES"),
        ("POST", ("sheets", "*", "proofs", ANY), "sheets", "MAX_SHEET_BODY_BYTES"),
        ("POST", ("sheets", "*", "points"), "sheets", "MAX_SHEET_BODY_BYTES"),
        ("POST", ("sheets", "*", "refresh"), "sheets", "MAX_SHEET_BODY_BYTES"),
        ("POST", ("sheets", "*", "csv"), "sheets", "MAX_SHEET_BODY_BYTES"),
        ("PUT", ("sheets", "*", ANY), "sheets", "MAX_SHEET_BODY_BYTES"),
    )

    #: The same, for the few app-wide routes outside a case: the tail is what follows
    #: `/api/`. A template's preview carries a whole note and its diagrams.
    APP_ROUTES: tuple[tuple[str, tuple[str, ...], str, str], ...] = (
        ("POST", ("templates", "note", "preview"), "templates", "MAX_PREVIEW_BODY_BYTES"),
        # a plugin's zip, refused by size before the form is parsed and spooled
        ("POST", ("plugins", "install"), "plugins", "MAX_INSTALL_BODY_BYTES"),
    )

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    @classmethod
    def _matches(cls, tail: tuple[str, ...], route: tuple[str, ...]) -> bool:
        open_ended = route[-1:] == (cls.ANY,)
        wanted = route[:-1] if open_ended else route
        if len(tail) < len(wanted) or (not open_ended and len(tail) != len(wanted)):
            return False
        return all(want in ("*", have) for want, have in zip(wanted, tail))

    @classmethod
    def _limit(cls, scope: Scope) -> int | None:
        method = str(scope.get("method", ""))
        parts = str(scope.get("path", "")).strip("/").split("/")
        if len(parts) < 2 or parts[0] != "api":
            return None
        if parts[1] == "cases":
            if len(parts) < 4:
                return None
            tail, routes = tuple(parts[3:]), cls.ROUTES
        else:
            tail, routes = tuple(parts[1:]), cls.APP_ROUTES
        for want_method, route, module_name, attribute in routes:
            if method != want_method or not cls._matches(tail, route):
                continue
            # Imported lazily so each route owns its limit and a test can lower it
            # without rebuilding the application.
            from importlib import import_module

            module = import_module(f".api.{module_name}", package=__package__)
            return int(getattr(module, attribute))
        return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        limit = self._limit(scope) if scope["type"] == "http" else None
        if limit is None:
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        raw_length = headers.get(b"content-length", b"")
        try:
            content_length = int(raw_length) if raw_length else None
        except ValueError:
            content_length = None
        if content_length is not None and content_length > limit:
            await JSONResponse(
                {"detail": "request body too large"}, status_code=413
            )(scope, receive, send)
            return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":
                break
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                await JSONResponse(
                    {"detail": "request body too large"}, status_code=413
                )(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        sent = False

        async def replay() -> Message:
            nonlocal sent
            if sent:
                # past the body, the page is there until it says otherwise
                return await receive()
            sent = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)


class CaseGate:
    """A page's write to a case waits while a save is brought into it, and is refused when the page
    read the case before that (`engine/saves/gate.py`, which says why)."""

    #: A page's upload may be long; past this one waiting gives up and says so.
    PATIENCE = 180.0
    SAID = ("another save was brought into this case since this window read it; "
            "reload the window, then do this again")

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    @staticmethod
    def case_of(scope: Scope) -> str | None:
        """The case a write goes into, or None when this is no write to a case."""
        if scope["type"] != "http" or scope.get("method") not in ProgramWrites.METHODS:
            return None
        parts = str(scope.get("path", "")).strip("/").split("/")
        if len(parts) < 3 or parts[:2] != ["api", "cases"] or not parts[2]:
            return None
        if len(parts) == 3:  # its name; deleting the case stops what is brought into it
            return parts[2] if scope["method"] == "PATCH" else None
        # its saves are what closes the gate, and a read is nothing to refuse
        return None if parts[3] == "online" or ProgramWrites.only_reads(scope["method"], parts) else parts[2]

    @staticmethod
    def _outdated(case_id: str, given: str) -> bool:
        from .engine.saves import gate

        try:
            return gate.outdated(Case.locate(case_id), given)
        except CaseError:
            return False  # the route says there is no such case

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        from .engine.saves import gate

        case_id = self.case_of(scope)
        if case_id is None:
            await self.app(scope, receive, send)
            return
        until = time.monotonic() + self.PATIENCE
        while not gate.enter(case_id):
            if time.monotonic() > until:
                refusal = JSONResponse(status_code=409, content={"detail": "a save is being brought into this case"})
                await refusal(scope, receive, send)
                return
            await asyncio.sleep(0.05)
        try:
            given = next((value.decode("latin-1") for name, value in scope.get("headers", [])
                          if name.lower() == gate.HEADER), None)
            if given is not None and await run_in_threadpool(self._outdated, case_id, given):
                await JSONResponse(status_code=412, content={"detail": self.SAID})(scope, receive, send)
                return
            await self.app(scope, receive, send)
        finally:
            gate.leave(case_id)


class ProgramWrites:
    """A program's write to a case says so on the event bus (`api/events.py` ``changed``).

    The tab refreshes what its own writes touch, and a few writes say what they changed
    for the other surfaces (``saved``, ``scenes``, ``geolocating``). A program writing
    through the API, the official MCP server, a plugin's Python or an analyst's agent,
    is heard by neither: what it filed waited for a reload. So a write that no page of
    this app sent is told to every tab, which reads that case again.

    A program is a request with no ``Origin`` and no ``Sec-Fetch-Site``, which every
    browser sends on a write from a page, or one carrying ``X-Azimut-Plugin``, which a
    plugin's panel sends through its host (`lib/plugins/host.svelte.js`). Only a write
    answered 2xx under ``/api/cases/{case_id}/`` counts, and not one that only reads
    (`READS`): a program reading frames one by one must not have every tab read its
    case again for each of them.
    """

    METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
    #: The last segment of a POST that changes nothing in the case: a render, a preview,
    #: a check, a reading. The other methods end in a name the analyst chose.
    READS = frozenset({
        "render-preview", "suggest", "overview", "analyze", "preview", "check",
        "reveal", "parse", "counts", "delete-impact", "metadata", "missing",
        "describe", "kinds", "rows", "steps", "auto-stitch", "panorama-frames",
    })
    #: Where the same words write: a comparison's preview files its picture, and a
    #: Horizon search's check is kept with it.
    WRITE_ANYWAY = frozenset({"compare", "horizon"})
    #: Reading POSTs whose last word is too common to be told by it alone, as the path
    #: after the case, ``*`` standing for an id.
    READ_PATHS = (
        ("entities", "redirects"), ("catalog", "events"), ("scenes", "ties"),
        ("notes", "*", "editions", "compare"), ("notes", "pdf", "diagrams"),
        ("notes", "figure"), ("notes", "infographic"),
        ("sheets", "*", "media"), ("sheets", "*", "pictures"), ("sheets", "*", "points"),
        # what a wall shows, read from the case, what its picture hides, and a file compared with it
        ("walls", "scene"), ("walls", "hide"), ("walls", "bring", "plan"),
        # a file for somebody else, as an export is: the case is as it was
        ("walls", "*", "send"),
        # computing only, nothing kept in the case (docs/PROGRAMS.md)
        ("horizon", "finds", "try"), ("horizon", "finds", "rank"), ("horizon", "finds", "rank", "estimate"),
        ("horizon", "finds", "rank", "*", "cancel"),
        ("inspect", "measure-scene"),
        # a library's export for reading writes its zip as an export, never case state
        ("libraries", "*", "export"), ("libraries", "*", "export", "*", "cancel"),
    )

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    @classmethod
    def only_reads(cls, method: str, parts: list[str]) -> bool:
        """Whether a write method at `/api/cases/{case_id}/…`, split, changes nothing."""
        if method != "POST":
            return False
        tail = parts[3:]
        if any(
            len(tail) == len(read) and all(want in ("*", have) for want, have in zip(read, tail))
            for read in cls.READ_PATHS
        ):
            return True
        return parts[-1] in cls.READS and parts[3] not in cls.WRITE_ANYWAY

    @classmethod
    def case_written(cls, scope: Scope) -> str | None:
        """The case a program's write names, or None when this is not one."""
        from .api import events

        if scope["type"] != "http" or scope.get("method") not in cls.METHODS:
            return None
        parts = str(scope.get("path", "")).strip("/").split("/")
        if len(parts) < 4 or parts[:2] != ["api", "cases"] or not parts[2]:
            return None
        if cls.only_reads(scope["method"], parts):
            return None
        names = (bytes(name).decode("latin-1").lower() for name, _ in scope.get("headers", []))
        return parts[2] if events.from_program(names) else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        case_id = self.case_written(scope)
        if case_id is None:
            await self.app(scope, receive, send)
            return
        status = 0

        async def sending(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        await self.app(scope, receive, sending)
        if 200 <= status < 300:
            from .api import events

            events.program_changed(case_id)


def _hostname(value: str) -> str:
    """The bare host of a Host or Origin header — no scheme, path or port."""
    host = value.strip().lower()
    if "://" in host:
        host = host.split("://", 1)[1]
    host = host.split("/", 1)[0]
    if host.startswith("["):  # bracketed IPv6, e.g. [::1]:8477 -> [::1]
        return host.split("]", 1)[0] + "]"
    return host.split(":", 1)[0]


def _is_local(hostname: str) -> bool:
    return hostname in LOCAL_HOSTNAMES or hostname.endswith(".localhost")


def install_local_guard(app: FastAPI) -> None:
    """Reject requests that don't originate from this machine's own loopback.

    Added last so it runs first (outermost middleware): a bad Host or a
    cross-origin web Origin is refused before any router — or the ingest CORS
    layer — sees it. Extension origins are still allowed, but only on the
    ingest routes they're scoped to.
    """
    from .api.ingest import EXTENSION_ORIGIN_SCHEMES

    @app.middleware("http")
    async def local_guard(request: Request, call_next):
        if not _is_local(_hostname(request.headers.get("host", ""))):
            return PlainTextResponse("invalid host header", status_code=400)
        path = request.url.path
        if (
            request.headers.get("sec-fetch-site", "").lower() in FOREIGN_SITES
            and path.startswith(FENCED_PREFIXES)
            and not path.startswith(UNFENCED_PREFIXES)
        ):
            return PlainTextResponse("cross-site request refused", status_code=403)
        origin = request.headers.get("origin")
        if origin and not _is_local(_hostname(origin)):
            ingest_extension = request.url.path.startswith(
                "/api/ingest/"
            ) and origin.startswith(EXTENSION_ORIGIN_SCHEMES)
            if not ingest_extension:
                return PlainTextResponse("cross-origin request refused", status_code=403)
        response = await call_next(request)
        # A page elsewhere may still link to the app, but never frame it. The app's
        # page says who may (`FRAME_ANCESTORS`), which supersedes X-Frame-Options, so
        # it carries that alone: two rules would leave each browser to pick one.
        # Everything else, a case file that brings its own policy included, keeps
        # SAMEORIGIN.
        html = response.headers.get("content-type", "").startswith("text/html")
        if html and "content-security-policy" not in response.headers:
            response.headers["content-security-policy"] = FRAME_ANCESTORS
        else:
            response.headers.setdefault("x-frame-options", "SAMEORIGIN")
        return response


#: Reachable while the workspace is not: everything the stop screen and the
#: recovery dialog need, and nothing that would touch a case.
ALWAYS_AVAILABLE = ("/api/health", "/api/settings/workspace")

_opening = threading.Lock()


def open_workspace_if_free() -> dict[str, Any] | None:
    """Hold the workspace and open it, or say who has it instead.

    Asked on the way into every case request, and cheap once it has succeeded —
    holding the lock is a fact in memory. Retrying matters because the answer
    changes without this process restarting: someone closes the other Azimut,
    presses reload, and the tab has to come back to life. Until then nothing is
    served, because a workspace this process never opened is one whose
    migrations never ran.
    """
    if workspacelock.held():
        return None
    with _opening:
        if workspacelock.held():
            return None
        try:
            workspacelock.acquire(SERVE_PORT)
        except workspacelock.WorkspaceBusy as busy:
            return busy.holder or {}
        from .workspace import open_workspace

        open_workspace()
    return None


def install_availability_guard(app: FastAPI) -> None:
    """Refuse case work while there is no workspace to do it in.

    Three states share one answer. A configured folder that is gone must never
    be silently recreated — that is the fastest way to make someone believe they
    lost everything. A workspace being copied to a new volume must not be
    written to half way through. And a workspace another Azimut holds is not
    ours to touch. All three leave the recovery routes reachable, so the browser
    can show what happened and offer the way out.
    """

    @app.middleware("http")
    async def guard(request, call_next):  # type: ignore[no-untyped-def]
        path = request.url.path
        if path.startswith("/api/") and not path.startswith(ALWAYS_AVAILABLE):
            if config.workspace_missing():
                return JSONResponse(
                    {"detail": "the workspace folder is not available", "workspace": "missing"},
                    status_code=503,
                )
            if workspacemove.in_progress():
                return JSONResponse(
                    {"detail": "the workspace is being moved", "workspace": "moving"},
                    status_code=503,
                )
            # Opening runs the migrations and starts the plugins switched on, whose code
            # must not hold up the event loop: off it, in a worker, once and only while
            # the workspace is not held yet. Held, the answer is a fact in memory.
            busy = None if workspacelock.held() else await run_in_threadpool(open_workspace_if_free)
            if busy is not None:
                return JSONResponse(
                    {"detail": workspacelock.describe(busy), "workspace": "locked"},
                    status_code=503,
                )
        return await call_next(request)


def create_app() -> FastAPI:
    # Start keeping the tail of the warning log, so "Report an issue" has
    # something to say about a run that already went wrong (engine/diagnostics).
    from .engine import diagnostics

    diagnostics.install()

    # A configured folder that is gone stops here: no skeleton is created, no
    # case is migrated, and the browser gets the stop screen instead of an empty
    # workspace that looks like lost work.
    #
    # The lock comes before the housekeeping for the same reason it exists: two
    # processes running the case migrations at once is renames racing over the
    # same directories. A workspace another Azimut holds is left exactly as it
    # is, and the tab that opens explains who has it.
    if not config.workspace_missing() and (busy := open_workspace_if_free()):
        logger.warning("workspace not opened: %s", workspacelock.describe(busy))

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        # Each plugin's on_stop first, so a process one started ends with Azimut.
        from . import plugins

        await run_in_threadpool(plugins.stop_all)
        # Give the workspace back on the way out. The OS would drop the lock
        # when the process dies anyway; releasing it here clears the payload, so
        # the next run has nothing to judge the staleness of, and closes the
        # handle, which is what lets Windows delete the folder afterwards.
        workspacelock.release()

    # No /docs, /redoc or /openapi.json: the docs page pulls Swagger UI from a CDN,
    # and that script would run on this origin with the whole API in reach.
    app = FastAPI(
        title="Azimut", version=__version__, lifespan=lifespan,
        docs_url=None, redoc_url=None, openapi_url=None,
    )

    from .api import (
        analysis_views, analyzers, cases, compare, drafts, events, figures, files, folders, fonts, horizon,
        horizon_buildings, horizon_finds, horizon_views, horizon_work, icons, impact, ingest, inspect, landmarks, mapplates,
        maplayers, media,
        notecharts, noteinfographics, notemaps, notes, notes_archive, osaimports, plates, postclips,
        proofimports, proofs, publishing,
        proposals, satellite, savejoin, saveplaces, saves, settings, sheetproofs, sheets, socialposts, templates, terrain,
    )
    from .api import osa as osa_api
    from .engine import sheets as sheet_engine

    app.include_router(cases.router)
    app.include_router(cases.workspace_router)
    app.include_router(impact.router)
    app.include_router(analysis_views.router)
    app.include_router(notemaps.router)
    app.include_router(notecharts.router)
    app.include_router(noteinfographics.router)
    app.include_router(notes.router)
    # Archive every link: the one note road that reaches the Internet Archive.
    app.include_router(notes_archive.router)
    from .api import libraries  # the analyst's own orders to read the notes in, shelf by shelf

    app.include_router(libraries.router)
    app.include_router(notes.fonts_router)
    app.include_router(plates.router)
    app.include_router(mapplates.router)
    app.include_router(figures.router)
    from .api import wallexchange, walls  # the people, the forces and the families of a case, read at a day

    app.include_router(wallexchange.router)  # its fixed words before the names of `walls`
    app.include_router(walls.router)
    app.include_router(sheets.router)
    # The one sheet road that fetches bytes, so its own module and its own job.
    app.include_router(sheetproofs.router)
    app.include_router(media.router)
    app.include_router(inspect.router)
    app.include_router(compare.router)
    app.include_router(analyzers.router)
    app.include_router(satellite.router)
    app.include_router(maplayers.router)
    app.include_router(maplayers.geoconfirmed_router)
    app.include_router(terrain.router)
    app.include_router(horizon.router)
    app.include_router(horizon_buildings.router)
    app.include_router(horizon_views.router)
    app.include_router(horizon_finds.router)
    app.include_router(horizon_work.router)
    # Map data for an area loads only on the analyst's press (`/landmarks/prepare`).
    app.include_router(landmarks.router)
    from .api import landmarks_closer  # where each clue should stand, for the analyst's eye

    app.include_router(landmarks_closer.router)
    from .api import landmarks_above  # a frame seen from above, found on the map as a map

    app.include_router(landmarks_above.router)
    from .api import landmarks_trace  # tracing assist from a case picture's own edges, on a stroke

    app.include_router(landmarks_trace.router)
    from .api import landmarks_pattern  # places ranked by the things round them, no camera

    app.include_router(landmarks_pattern.router)
    from .api import landmarks_sweep  # every road of a province read against a scene, on a program's ask

    app.include_router(landmarks_sweep.router)
    from .api import fitcheck  # a measured layout held against the ground, in metres

    app.include_router(fitcheck.router)
    app.include_router(proofs.router)
    app.include_router(postclips.router)
    app.include_router(proofimports.router)
    # OSA: a proof or the case as the exchange format other geolocation tools read.
    app.include_router(osa_api.router)
    app.include_router(osaimports.router)
    app.include_router(proposals.router)
    app.include_router(drafts.router)
    # `/post` in a note: the one road that reads a post from X or Bluesky, on a press.
    app.include_router(socialposts.router)
    app.include_router(files.router)
    app.include_router(folders.router)
    app.include_router(settings.router)
    app.include_router(publishing.router)
    app.include_router(saves.case_router)
    app.include_router(savejoin.router)
    app.include_router(saveplaces.router)
    app.include_router(saves.router)
    app.include_router(ingest.router)
    app.include_router(events.router)
    app.include_router(templates.router)
    app.include_router(icons.router)
    app.include_router(fonts.router)
    # Plugins: the list and what Settings does with them, then each loaded plugin's own
    # routes under its id, mounted here so every guard below stands in front of them,
    # and its folder at /plugins/<id>/ for the tab to import its UI from.
    from . import plugins as plugin_registry
    from .api import plugins as plugins_api

    app.include_router(plugins_api.router)
    app.mount("/api/plugins", plugin_registry.REGISTRY.routes)
    app.include_router(plugins_api.files_router)
    # A sheet's CSV that the filesystem would not take. Handled once for the app rather
    # than at each of the ten routes that write one: the failure is the same wherever it
    # happens — a spreadsheet holding the file open on Windows, a read-only folder — and
    # its answer does not depend on which route hit it. A route added later cannot forget
    # this, which a per-route `except` could.
    @app.exception_handler(sheet_engine.SheetUnwritable)
    async def _sheet_unwritable(_: Request, exc: sheet_engine.SheetUnwritable) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    # A body the schema refused, said as a form would say it ("Name is too long (80
    # characters at most)") rather than as pydantic's list of locations and types.
    @app.exception_handler(RequestValidationError)
    async def _refused(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422, content={"detail": errors.validation_sentence(list(exc.errors()))}
        )

    # extension-origin CORS, /api/ingest/* only (see ingest.install_cors)
    ingest.install_cors(app)
    # Inside the local guard: a request that isn't allowed to reach the app at
    # all should not learn whether the workspace is there.
    install_availability_guard(app)
    # Bound picture-carrying JSON before FastAPI/Pydantic materialises it.
    app.add_middleware(BulkBodyLimit)
    # A program's write to a case tells the open tabs to read it again.
    app.add_middleware(ProgramWrites)
    # A save being brought into a case holds the writes to it.
    app.add_middleware(CaseGate)
    # last, so it wraps everything: refuse non-loopback Host / cross-origin web
    install_local_guard(app)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "features": sorted(FEATURES)}

    # Registered after every router, so it only catches an /api path nothing serves.
    # Without it the SPA fallback below answers 200 with index.html, and a tab left
    # open across an update that retired a route reads "Unexpected token '<'".
    @app.api_route(
        "/api/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def unknown_api(rest: str) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})

    # Built frontend (frontend/ builds into src/azimut/static/).
    if (STATIC_DIR / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):  # SPA fallback: serve index.html for app routes
            candidate = (STATIC_DIR / path).resolve()
            if path and candidate.is_file() and candidate.is_relative_to(STATIC_DIR.resolve()):
                return FileResponse(candidate)
            # Asked for again on every visit: it names this build's hashed
            # bundles, and a copy kept past an update names ones that are gone.
            return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    else:  # dev without a built frontend: make it obvious, not broken

        @app.get("/", include_in_schema=False)
        def no_frontend() -> JSONResponse:
            return JSONResponse(
                {
                    "azimut": __version__,
                    "hint": "frontend not built; run `npm run build` in frontend/ "
                    "or use the Vite dev server (npm run dev)",
                }
            )

    return app
