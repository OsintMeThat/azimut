"""Create, list and open case and scratch workspaces.

A case is a plain directory (spec §4). What sits inside it is `layout.py`'s
answer, not this module's: `Case` owns creation, locking and traversal guards,
and asks `layout` where each file goes.

One-shot mode uses the same layout under ``.azimut/scratch/`` and can be
promoted into a permanent case at the workspace root (spec §3.3).
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Collection

from . import config, layout
from .caselayout import (
    _follow_hidden_dirs,
    _normalize_case_layout,
    _prune_empty_note_dirs,
    _wrap_case_folder,
    ensure_dir,
    write_readme,
)
from .casestore import CaseStore
from .engine.textfold import fold_text
from .layout import MAX_CASE_SLUG
from .repository import EntityStatus

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from .repository import CaseRepository
    from .sqlite_backend import SqliteCase

# On-disk schema. Older cases migrate on open; newer schemas are refused.
# Bump CASE_SCHEMA with every migration.
#
# A case migrates in three passes, because the three kinds of change need
# different tools:
#
#   1..JSON_SCHEMA   field reshapes inside case.json          CASE_MIGRATIONS
#   ..STORAGE_SCHEMA the graph moves into case.db             _activate_sqlite
#   ..CASE_SCHEMA    the case *folder* changes shape          FOLDER_MIGRATIONS
#
# The third pass reshapes the case tree. Folder migrations declare their target
# schema explicitly: several green implementation checkpoints may collapse into
# one public jump before release, rather than becoming compatibility contracts
# nobody has on disk.
JSON_SCHEMA = 2
STORAGE_SCHEMA = 3
#: The last folder shape before Inspect gave each file one work (0.3.0 wrote it).
LAYOUT_SCHEMA = 9
#: One Inspect work per file, before kept Detect pins stated when they were seen
#: and saved comparisons stood on the map.
WORK_SCHEMA = 10
CASE_SCHEMA = 11

#: The manifest key holding the case's OSA id (`Case.osa_id`), also kept in its database
#: as the case setting of that name, and the shape OSA gives an id: a lowercase RFC 9562
#: UUID (`engine/osa.py` reads ids by it too).
OSA_ID_KEY = "osa_id"
OSA_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


def _osa_uuid(value: Any) -> str | None:
    """``value`` as an OSA id, lowercased, or None when it is not one."""
    return value.lower() if isinstance(value, str) and OSA_UUID.fullmatch(value.lower()) else None

# from_version -> function(data) returning data reshaped for from_version + 1.
# The runner (Case.migrate) owns stamping the new schema number, so a migration
# only rewrites fields.
CASE_MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {
    1: lambda data: data,
}


@dataclass(frozen=True)
class FolderMigration:
    """One folder-shape migration, which may jump over unreleased schemas."""

    target: int
    migrate: Callable[["Case"], None]


# from_version -> migration to a declared later version. Populated below the
# class, once `Case` exists.
FOLDER_MIGRATIONS: dict[int, FolderMigration] = {}


def _case_schema(data: dict[str, Any]) -> int:
    """The schema a loaded case.json declares. Legacy/untagged files predate the
    tag and are treated as the first schema."""
    meta = data.get("azimut")
    if isinstance(meta, dict) and isinstance(meta.get("schema"), int):
        return meta["schema"]
    return 1


# Empty scratch sessions older than this are reaped at startup (spec §9).
SCRATCH_MAX_AGE_DAYS = 14

# One lock per case directory, shared across every Case instance that points
# at it (a fresh instance is constructed per request). Without it, concurrent
# read-modify-write of case.json — e.g. several media downloads from the
# multi-item picker finishing at once — silently drop each other's entity or
# crash on the tmp-file rename (spec §6 honest output requires none lost).
#
# Reentrant on purpose: every read() and every write goes through it, and a
# mutator (add_entity, …) reads *inside* its own locked section, so the same
# thread has to be able to re-take the lock it already holds. It also serialises
# reads against writes — required on Windows, where os.replace() cannot rename
# over a case.json another thread still has open, and open() cannot read one
# mid-replace (both surface as PermissionError; POSIX has neither problem).
_case_locks_guard = threading.Lock()
_case_locks: dict[str, threading.RLock] = {}


def _case_lock(path: Path) -> threading.RLock:
    key = str(path)
    with _case_locks_guard:
        lock = _case_locks.get(key)
        if lock is None:
            lock = threading.RLock()
            _case_locks[key] = lock
        return lock


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _free_case_path(parent: Path, name: str) -> Path:
    """A directory in ``parent`` for a case called ``name``, guaranteed free.

    The folder carries the analyst's own name (`layout.case_folder_name`), and a
    name that lands on a folder already there is numbered rather than refused.
    Two cases may not share a *name* — the routes refuse that, in the name's own
    words — but the folder is the tool's business, and different names can
    perfectly well reduce to one: "Kyiv, 4 June" and "Kyiv — 4 June" do, and so
    did every pair of names written in a script the old ASCII slug could not
    spell, which left both of them on the folder `case` and the second case
    impossible to create at all.

    Never answers with a path that exists, so a case is never born over one.
    """
    base = layout.case_folder_name(name)
    candidate = parent / base
    index = 2
    while candidate.exists():
        suffix = f" {index}"
        stem = base[: MAX_CASE_SLUG - len(suffix)].rstrip(" .") or "case"
        candidate = parent / f"{stem}{suffix}"
        index += 1
    return candidate


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _replace_with_retry(src: Path, dst: Path) -> None:
    """``src.replace(dst)`` with a brief retry for a transient Windows
    ``PermissionError``. The case lock already keeps our own threads off the
    destination during a rename, but on Windows an external handle (a virus
    scanner or the search indexer opening the freshly written file) can still
    make os.replace() fail for a few milliseconds. POSIX rename is atomic and
    never hits this, so the loop is a no-op there.
    """
    for attempt in range(20):
        try:
            src.replace(dst)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.01)


def write_text_atomic(path: Path, text: str) -> None:
    """Replace a file's text whole: a reader, or a crash, sees the old or the new.

    `write_text` truncates first, so a process killed or a disk filling half way
    leaves an empty or cut file, which for a note is the analyst's text gone and
    for a spec is one that no longer parses. The scratch file sits beside the
    target so the rename never crosses a filesystem.
    """
    ensure_dir(path.parent)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        _replace_with_retry(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


class CaseError(Exception):
    """Raised for invalid case operations; maps to HTTP 4xx in the API layer."""


_UNSET: Any = object()


def _parse_cursor(cursor: str | None) -> int:
    """Parse an opaque pagination cursor to its integer key (0 when absent).

    The cursor is the SQLite backend's ``rowid`` keyset token, round-tripped
    through the API as a string. A malformed one is a client error, surfaced as
    `CaseError` (HTTP 400)."""
    if cursor is None:
        return 0
    try:
        return int(cursor)
    except (TypeError, ValueError):
        raise CaseError(f"invalid cursor '{cursor}'") from None


class Case(CaseStore):
    """Handle over one case directory.

    The filesystem shell (manifest, notes, media, lifecycle, path resolution)
    lives here. Graph operations — entities, links, folders — are the
    `CaseRepository` contract, delegated to a `SqliteCase` over `case.db`. A
    legacy json case (schema ≤ `JSON_SCHEMA`) is converted to sqlite on open
    (`migrate`), so every live handle is sqlite-backed.

    That delegation is `CaseStore` (`casestore.py`), inherited rather than written
    out here: it is a seam, not behaviour, and the methods that only forward were
    burying the ones that also have a folder to keep in step. What stays below is
    the half that has both.
    """

    def __init__(self, path: Path):
        self.path = path
        self._lock = _case_lock(path)
        # Resolved lazily from the manifest on first graph access, then cached.
        self._sqlite_cache: Any = _UNSET

    @property
    def lock(self) -> threading.RLock:
        """The per-case reentrant lock guarding read-modify-write of the case's
        files. Public because the media sidecars need the same serialisation the
        case database already gets: two background handlers can patch different
        fields of one sidecar, and an unguarded read-modify-write loses one of
        them."""
        return self._lock

    @property
    def _sqlite(self) -> "SqliteCase | None":
        """The SQLite graph backend if this case is on the sqlite storage
        format, else None (a legacy json case handled in-file).

        The manifest's ``azimut.storage`` field is the discriminator — not the
        presence of ``case.db`` — so a crash mid-migration (db written, manifest
        not yet flipped) still opens as json and the orphan db is rebuilt.
        """
        if self._sqlite_cache is _UNSET:
            self._sqlite_cache = self._resolve_sqlite()
        return self._sqlite_cache

    def _forget_store(self) -> None:
        """Drop the cached backend handle so the next graph access re-resolves it
        from the manifest. Called after the database moves on disk or the manifest
        changes storage format."""
        self._sqlite_cache = _UNSET

    def _resolve_sqlite(self) -> "SqliteCase | None":
        from .sqlite_backend import SqliteCase

        try:
            meta = json.loads(self.json_path.read_text(encoding="utf-8")).get("azimut", {})
        except (OSError, json.JSONDecodeError):
            return None
        if isinstance(meta, dict) and meta.get("storage") == "sqlite":
            # `.open` (not the bare constructor) so an older `case.db` schema is
            # upgraded in place on first access — the storage-format equivalent
            # of `Case.migrate` for the manifest. The media directory is passed
            # in because the backend must not have to guess the case layout.
            # A released schema-3 case still keeps `case.db` at the tool root
            # after the wrapper pre-step. The final layout moves it into
            # `.data/`, but the normalizer needs the graph before that move to
            # flatten its trash. Resolve current-then-legacy during migration.
            return SqliteCase.open(
                layout.extracted_database(self.path),
                media_dir=self.media_dir,
            )
        return None

    # -- identity ---------------------------------------------------------

    @property
    def id(self) -> str:
        return self.path.name

    @property
    def is_scratch(self) -> bool:
        return self.path.parent == config.scratch_dir()

    # -- creation / loading ------------------------------------------------

    @classmethod
    def create(cls, name: str, *, scratch: bool = False) -> "Case":
        """Create a new case. Every case is born on the SQLite backend; a legacy
        json case only ever arrives from disk and is converted on open.

        Whether the *name* is free is the caller's question, and the routes ask it
        (`api/cases/lifecycle._ensure_name_free`) so the analyst hears about their
        own case rather than about a folder. This only picks a folder to put it
        in, and picks one nothing is in.
        """
        parent = config.scratch_dir() if scratch else config.cases_dir()
        parent.mkdir(parents=True, exist_ok=True)
        # A scratch folder is a generated id, so nothing has to be dodged; the
        # `mkdir` below is the check, and a uuid collision would be the one to
        # hear about.
        path = parent / _new_id("scratch") if scratch else _free_case_path(parent, name)
        path.mkdir()
        return cls._born(path, name)

    @classmethod
    def adopt(cls, name: str) -> "Case":
        """Make a case out of a folder the analyst put in the workspace.

        The whole feature is that the folder is not moved, renamed or read: a
        case is a directory holding `azimut/`, so filling that one directory in
        is all adoption is. Whatever was already there stays in the analyst's
        half of the case (`free_entries`), exactly as if they had dropped it in
        after the fact — the app does not import it, and the README that lands
        beside it says so.

        Refuses a folder that already holds the tool's files. An `azimut/` with
        content and no manifest is a case that lost it, not a folder waiting to
        become one, and being born over it would write a new database on top of
        the work. `restore_manifest` is that folder's path back.
        """
        _require_case_folder_name(name)
        path = config.cases_dir() / name
        if not path.is_dir():
            raise CaseError(f"folder '{name}' is not in the workspace")
        if layout.is_case(path):
            raise CaseError(f"folder '{name}' is already a case")
        if tool_dir_holds_content(path):
            raise CaseError(f"folder '{name}' holds a case that lost its manifest")
        return cls._born(path, name)

    @classmethod
    def _born(cls, path: Path, name: str) -> "Case":
        """Give an existing directory everything a case is born with.

        Shared by `create` and `adopt` so an adopted folder is a case in the
        same sense as one made in the app, down to the birth state the artifact
        registry is gated on (`tests/test_artifacts.py`). Two spellings of it
        would drift the day a tool adds a directory.
        """
        from .sqlite_backend import SqliteCase

        ensure_dir(layout.tool_root(path))
        for directory in layout.content_dirs(path):
            ensure_dir(directory)  # `ensure_dir`, so a dot-directory is hidden
        ensure_dir(layout.data_dir(path))
        write_readme(path)
        case = cls(path)
        case._sqlite_cache = SqliteCase.create(case.db_path, name=name)
        case._write_json(
            {
                "azimut": {"schema": CASE_SCHEMA, "storage": "sqlite"},
                "name": name,
                "created_at": _now(),
                "updated_at": _now(),
            }
        )
        case.notes_path.write_text(f"# {name}\n\n", encoding="utf-8")
        return case

    @classmethod
    def locate(cls, case_id: str) -> "Case":
        """Find a case from its manifest without opening its database.

        Normal callers want :meth:`open`. The Case Doctor deliberately needs a
        weaker primitive: a missing ``case.db`` is one of the failures it must
        be able to inspect and repair.

        The id names a folder in the workspace and nothing else. It arrives from
        a URL path segment, which cannot hold a ``/`` but can hold a ``\\`` — a
        separator on Windows — so the containment rule is stated here rather than
        left to the caller: every case route resolves through this one method,
        and one of them is the delete that removes the folder.
        """
        if not layout.names_one_child(case_id):
            raise CaseError(f"case '{case_id}' not found")
        for parent in (config.cases_dir(), config.scratch_dir()):
            path = parent / case_id
            if layout.is_case(path):
                return cls(path)
        raise CaseError(f"case '{case_id}' not found")

    @classmethod
    def open(cls, case_id: str) -> "Case":
        case = cls.locate(case_id)
        from .engine.saves import applying

        # before anything is read: a joining that was cut is half in until it is finished
        applying.recover(case)
        case.migrate()
        _follow_hidden_dirs(case.path)
        from .engine import renames
        from .engine import trash as trash_engine

        renames.recover(case)
        trash_engine.recover(case)
        from .engine import merge as merge_engine

        merge_engine.recover(case)
        return case

    def migrate(self) -> dict[str, Any]:
        """Bring case.json up to ``CASE_SCHEMA`` on open, and return the data.

        A case written by the same schema is returned untouched (the common
        path, so today this never rewrites anything). An older one is upgraded
        in order, backing the file up once before the first rewrite so a bad
        migration is recoverable. A *newer* one is refused: an old Azimut must
        not silently drop fields it was never taught, so the user is told to
        update instead (spec §7).
        """
        with self._lock:
            # Before anything can be read: an unwrapped case keeps its manifest
            # at the case root, so `self.read()` would not find it at all.
            _wrap_case_folder(self)
            data = self.read()
            version = _case_schema(data)
            if version == CASE_SCHEMA:
                return data
            if version > CASE_SCHEMA:
                raise CaseError(
                    f"case '{self.id}' was made with a newer Azimut "
                    f"(schema {version} > {CASE_SCHEMA}); update Azimut to open it"
                )
            storage = data.get("azimut", {}).get("storage")
            self._backup(f"pre-migrate-v{version}")
            # 1) json-shape migrations, up to the last json-storage schema.
            # A released SQLite case starts at schema 3, so it skips this whole
            # write: its manifest is stamped only once, after the final folder
            # layout is valid.
            if version <= JSON_SCHEMA:
                for step in range(version, min(CASE_SCHEMA, JSON_SCHEMA)):
                    migrate = CASE_MIGRATIONS.get(step)
                    if migrate is None:
                        raise CaseError(f"no migration for case schema {step}")
                    data = migrate(data)
                    data.setdefault("azimut", {})["schema"] = step + 1
                self._materialize_note_content(data)
                self._write_json(data)
            # 2) storage activation: json graph -> sqlite (case.db), manifest last.
            if storage != "sqlite":
                self._activate_sqlite(self.read())
            # 3) folder-shape steps, on a case that is now on sqlite.
            self._migrate_folder()
            return self.snapshot()

    def _migrate_folder(self) -> None:
        """Run folder-shape migrations up to `CASE_SCHEMA`.

        A migration declares its target rather than implicitly advancing by one.
        This lets unreleased implementation checkpoints share one idempotent
        normalizer and one final stamp. If a process stops during that work, the
        old schema remains in the manifest and the same normalizer resumes.
        """
        while True:
            data = self.read()
            version = _case_schema(data)
            if version >= CASE_SCHEMA:
                return
            migration = FOLDER_MIGRATIONS.get(version)
            if migration is None:
                raise CaseError(f"no migration for case schema {version}")
            if not version < migration.target <= CASE_SCHEMA:
                raise CaseError(f"invalid folder migration {version} -> {migration.target}")
            migration.migrate(self)
            data = self.read()
            data.setdefault("azimut", {})["schema"] = migration.target
            self._write_json(data)

    def _activate_sqlite(self, data: dict[str, Any]) -> None:
        """Convert a note-materialized json case (schema JSON_SCHEMA) into the
        sqlite format: build case.db, then flip case.json to the small manifest.

        The conversion is atomic and the manifest changes last, so a crash
        before the flip leaves the legacy json case active (the pre-migrate
        backup is already taken by the caller). Media, proofs and note files are
        untouched.
        """
        from .sqlite_backend import convert_json_to_sqlite

        ensure_dir(self.db_path.parent)
        convert_json_to_sqlite(data, self.db_path)
        self._write_json(
            {
                "azimut": {"schema": STORAGE_SCHEMA, "storage": "sqlite"},
                "name": data.get("name", self.id),
                "created_at": data.get("created_at"),
                "updated_at": data.get("updated_at") or _now(),
            }
        )
        self._forget_store()  # re-resolve against the new manifest

    def _backup(self, tag: str) -> None:
        """Copy case.json aside once, under a ``tag``. Never overwrites an
        existing backup — a re-run of the same migration keeps the first copy."""
        dst = self.json_path.with_name(f"case.{tag}.json")
        if not dst.exists():
            shutil.copy2(self.json_path, dst)

    @staticmethod
    def _holds_content(path: Path) -> bool:
        """Whether a case directory holds any file the analyst would miss.

        Debris does not count. A sidecar write goes through a scratch file it
        renames into place (``engine/media._write_sidecar``); a power cut in that
        window strands one, and treating it as content would keep an otherwise
        empty scratch case alive forever.

        The trash does count. What is in it was content a moment ago and can be
        brought back, so reaping the case around it would delete recoverable work
        without anyone asking.
        """
        trash = layout.trash(path)
        if trash.is_dir() and any(trash.iterdir()):
            return True
        # a plugin's scripts, outputs and memory of the case are work too, kept by the plugin for the analyst
        for directory in (*layout.content_dirs(path), layout.plugins_dir(path)):
            if not directory.is_dir():
                continue
            for candidate in directory.rglob("*"):
                if not candidate.is_file():
                    continue
                name = candidate.name
                if name.startswith(".") and name.endswith(".tmp"):
                    continue
                return True
        return False

    @classmethod
    def migrate_all(cls) -> list[tuple[str, str]]:
        """Upgrade every discovered permanent and scratch case in place.

        Workspace startup calls this before scratch cleanup. One damaged case
        is reported and skipped rather than preventing every healthy case from
        opening; the future doctor can then handle the isolated failure.
        """
        failures: list[tuple[str, str]] = []
        from .engine import trash as trash_engine
        from .engine.saves import applying

        for parent in (config.cases_dir(), config.scratch_dir()):
            if not parent.is_dir():
                continue
            for path in sorted(parent.iterdir(), key=lambda candidate: candidate.name):
                if not layout.is_case(path) or layout.is_import_scaffold(path):
                    continue
                case = cls(path)
                try:
                    applying.recover(case)
                    case.migrate()
                    trash_engine.recover(case)
                except Exception as exc:
                    failures.append((case.id, str(exc)))
                    logger.warning("could not migrate case %s: %s", case.id, exc)
        return failures

    @classmethod
    def cleanup_scratch(cls, max_age_days: int = SCRATCH_MAX_AGE_DAYS) -> int:
        """Delete scratch cases that hold nothing and haven't been touched in
        ``max_age_days``. Returns how many were removed.

        "Nothing" means no entities, no links and no files under the case
        subdirs — a scratch with any content is never touched (promote or
        delete it deliberately). Closes the spec §9 question: one-shot
        sessions and unpicked extension captures stop accumulating forever.
        """
        parent = config.scratch_dir()
        if not parent.is_dir():
            return 0
        cutoff = datetime.now(timezone.utc).timestamp() - max_age_days * 86400
        removed = 0
        for path in list(parent.iterdir()):
            if not layout.is_case(path):
                continue
            case = cls(path)
            try:
                data = case.read()
                has_graph = bool(case.list_entities() or case.list_links())
            except (OSError, json.JSONDecodeError, sqlite3.Error):
                continue
            if has_graph or data.get("todos", {}).get("lists"):
                continue
            stamp = data.get("updated_at") or data.get("created_at") or ""
            try:
                when = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                continue
            if when.replace(tzinfo=timezone.utc).timestamp() > cutoff:
                continue
            if cls._holds_content(path):
                continue
            try:
                case.delete()
                removed += 1
            except OSError:
                continue  # a file may be open elsewhere (Windows) — next start
        return removed

    @classmethod
    def name_taken(cls, name: str, *, exclude_id: str | None = None) -> bool:
        """Whether another case already answers to ``name``.

        Matched on the trimmed name, case-insensitively, because that name is how
        the analyst tells two cases apart in the switcher — "Kyiv" and "kyiv " are
        one case to a person and must be one to the app. Scratch cases are skipped
        (they are all "Scratch session" until promoted), and ``exclude_id`` lets a
        rename keep the name it already has.

        The rule lives here rather than in the route because the import
        destination needs the same answer (`engine/bundles.create_import_case`),
        and two spellings of "already taken" would drift.
        """
        wanted = name.strip().casefold()
        # An import under way holds its name too, or a second import of the same
        # bundle would take it while the first is still unpacking.
        for case in cls.list_all(scaffolds=True):
            if case.get("scratch") or case["id"] == exclude_id:
                continue
            if str(case.get("name", "")).strip().casefold() == wanted:
                return True
        return False

    @classmethod
    def list_all(
        cls, *, q: str | None = None, limit: int | None = None, scaffolds: bool = False
    ) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        terms = fold_text(q or "").split()
        for parent, scratch in ((config.cases_dir(), False), (config.scratch_dir(), True)):
            if not parent.is_dir():
                continue
            for path in sorted(parent.iterdir()):
                if not layout.is_case(path):
                    continue
                # What a bundle import is building is not a case until it lands.
                if not scaffolds and layout.is_import_scaffold(path):
                    continue
                case = cls(path)
                health = "ok"
                try:
                    data = case.read()
                except (OSError, json.JSONDecodeError):
                    # An unreadable manifest must not cost the whole list: this
                    # is the switcher, and it is also what `_ensure_name_free`
                    # calls, so one corrupt case.json would otherwise block
                    # opening *and* creating every other case.
                    data = {}
                    health = "needs-attention"
                if not isinstance(data, dict):
                    data = {}
                    health = "needs-attention"
                name = data.get("name", case.id)
                if terms and not all(term in fold_text(str(name)) for term in terms):
                    continue
                updated_at = data.get("updated_at")
                try:
                    if case._sqlite is not None:
                        updated_at = case._sqlite.updated_at() or updated_at
                    entity_count: int | None = case.entity_count()
                except (CaseError, OSError, sqlite3.Error):
                    # Keep a damaged case reachable from the switcher. Opening
                    # it normally may fail, but the Doctor still locates it from
                    # the manifest and can offer a repair.
                    health = "needs-attention"
                    entity_count = None
                out.append(
                    {
                        "id": case.id,
                        "name": name,
                        "scratch": scratch,
                        "created_at": data.get("created_at"),
                        "updated_at": updated_at,
                        "entity_count": entity_count,
                        "health": health,
                    }
                )
        out.sort(key=lambda c: c.get("updated_at") or "", reverse=True)
        if limit is not None:
            out = out[: max(0, limit)]
        return out

    # -- json io -----------------------------------------------------------

    @property
    def tool_root(self) -> Path:
        """The directory Azimut owns. `self.path` is the case folder, whose
        other contents belong to the analyst and are never touched."""
        return layout.tool_root(self.path)

    @property
    def json_path(self) -> Path:
        return layout.manifest(self.path)

    @property
    def db_path(self) -> Path:
        return layout.database(self.path)

    @property
    def media_dir(self) -> Path:
        return layout.media(self.path)

    def free_entries(self) -> list[Path]:
        """What the analyst keeps beside `azimut/`, in the half they own.

        Azimut never looks inside these. The one thing it does with them is
        carry them in a bundle, so that a case travels whole rather than
        travelling as the part the tool happened to author. Listed here so
        "everything that is not `azimut/`" has a single definition.
        """
        return sorted(entry for entry in self.path.iterdir() if entry.name != layout.TOOL_DIR)

    def read(self) -> dict[str, Any]:
        # Under the lock so a concurrent write can't be replacing case.json
        # while we open it — on Windows that open() raises PermissionError
        # (the file is momentarily unopenable mid-rename).
        with self._lock:
            return json.loads(self.json_path.read_text(encoding="utf-8"))

    def _write_json(self, data: dict[str, Any]) -> None:
        # Under the lock so no reader has case.json open when we rename over it:
        # Windows' os.replace() refuses a destination another handle holds open
        # ("Access is denied"). A unique tmp name keeps two writers' scratch
        # files apart even though the lock already serialises them.
        with self._lock:
            data["updated_at"] = _now()
            tmp = self.json_path.with_suffix(f".{uuid.uuid4().hex}.tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            _replace_with_retry(tmp, self.json_path)

    def read_todos(self) -> dict[str, Any]:
        return self.read().get("todos", {
            "revision": 0,
            "lists": [{"id": "default", "name": "Tasks", "tasks": []}],
        })

    def write_todos(self, todos: dict[str, Any]) -> dict[str, Any]:
        """Write case metadata atomically; it owns no separate artifact files."""
        with self._lock:
            data = self.read()
            saved = {**todos, "revision": todos["revision"] + 1}
            data["todos"] = saved
            self._write_json(data)
            return saved

    # -- graph reads (CaseRepository boundary) ------------------------------
    #
    # The one way engine and API code reads the graph: no caller reaches into
    # the raw case.json shape. The SQLite backend answers these without
    # materialising the manifest. `read()` above stays the JSON implementation
    # detail used internally and by storage tests.

    def _graph(self) -> "SqliteCase":
        """The SQLite graph backend. Every opened case is on the sqlite storage
        format — a legacy json case is converted on open (`migrate`) — so this is
        always set for a live handle; it raises only if a graph op is attempted on
        an unmigrated case, which `open`/`create` never hand out."""
        backend = self._sqlite
        if backend is None:
            raise CaseError(f"case '{self.id}' has no sqlite graph (unmigrated)")
        return backend

    def snapshot(self) -> dict[str, Any]:
        """Full case view (manifest + graph) in one consistent read: the small
        manifest joined to the graph assembled from `case.db`."""
        manifest = self.read()
        graph = self._graph().snapshot()
        return {
            **manifest,  # manifest owns name, created_at and the storage/schema tag
            # ...but the db tracks last-activity, bumped by every graph mutation.
            "updated_at": graph.get("updated_at") or manifest.get("updated_at"),
            "folders": graph["folders"],
            "entities": graph["entities"],
            "links": graph["links"],
        }

    def overview(self) -> dict[str, Any]:
        """The case-open view without the graph arrays (Step 5).

        Returns the manifest and the folder list — everything the shell needs to
        open a case — but not the ``entities``/``links`` arrays, which load through
        the bounded catalog endpoints. ``snapshot()`` still returns the full graph
        for internal callers (delete planning, export, migration checks).
        """
        return {**self.read(), "folders": self._graph().list_folders()}


    # -- notes -------------------------------------------------------------

    @property
    def notes_path(self) -> Path:
        return layout.notes_file(self.path)

    def read_notes(self) -> str:
        try:
            return self.notes_path.read_text(encoding="utf-8")
        except OSError:
            return ""

    def write_notes(self, text: str) -> None:
        write_text_atomic(self.notes_path, text)

    @property
    def note_dir(self) -> Path:
        return layout.notes(self.path)

    def _note_entity(self, entity_id: str) -> dict[str, Any]:
        entity = self.get_entity(entity_id)
        if entity is None or entity.get("type") != "note":
            raise CaseError(f"note '{entity_id}' not found")
        return entity

    def _note_path(self, entity: dict[str, Any]) -> Path:
        path = entity.get("attrs", {}).get("path")
        if not isinstance(path, str):
            raise CaseError(f"note '{entity['id']}' has no file")
        return self.resolve_inside(path)

    def _materialize_note_content(self, data: dict[str, Any]) -> None:
        """Move legacy note bodies out of case.json before writing a migration."""
        for entity in data.get("entities", []):
            if entity.get("type") != "note":
                continue
            attrs = entity.setdefault("attrs", {})
            content = attrs.pop("content", None)
            path = attrs.setdefault("path", f"notes/{entity['id']}.md")
            note_path = self.resolve_inside(path)
            if content is not None or not note_path.exists():
                note_path.parent.mkdir(parents=True, exist_ok=True)
                note_path.write_text(str(content or ""), encoding="utf-8")

    def prune_note_dirs(self, rel: str) -> None:
        """Drop the mirrored folder directories a removed note left empty.

        Called wherever a note's file stops being there — a delete, or a move
        into the trash. A mirror that keeps every directory a note ever lived in
        stops being a mirror, and the birth-state gate counts each one.
        """
        if not rel.startswith("notes/"):
            return
        _prune_empty_note_dirs(self.note_dir, self.resolve_inside(rel).parent)

    def note_target(
        self, folder: str, label: str, *, taken_by: str | None = None, existing: bool = False
    ) -> str:
        """A free case-relative path for a note called `label` in `folder`.

        The name is the filename, as it already is for proofs, sessions and
        drafts. Uniqueness is scoped to the folder, so "Summary" can exist under
        two different videos — the whole reason the tree is mirrored on disk.

        A name already used in that folder gets a numbered suffix rather than a
        refusal: a note is the most frequent thing an analyst creates, and the
        front already proposes free names (`lib/naming.js`, `uniqueName`).
        `taken_by` is the note being renamed, which does not collide with itself.
        ``existing`` is a label the note already goes by, read by `layout.existing_stem`.
        """
        stem = (layout.existing_stem if existing else layout.slugify)(label, "note")
        candidate = layout.note_rel(folder, stem)
        directory = self.resolve_inside(candidate).parent
        occupied = (
            {
                path.name.casefold()
                for path in directory.iterdir()
                if taken_by is None or path != self.resolve_inside(taken_by)
            }
            if directory.is_dir()
            else set()
        )
        index = 2
        while True:
            if Path(candidate).name.casefold() not in occupied:
                return candidate
            candidate = layout.note_rel(folder, f"{stem}-{index}")
            index += 1

    def create_note(
        self,
        label: str,
        folder: str,
        content: str = "",
        *,
        by: str = "user",
        status: EntityStatus = "confirmed",
        source: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            # the title as typed, its file named after it with what a file name cannot hold replaced
            title = layout.clean_title(label, "Note")
            # The graph row goes to case.db; the body stays a file on the shell.
            graph = self._graph()
            entity = graph.add_entity(
                "note", title, {"folder": folder}, by=by, status=status, source=source
            )
            rel = self.note_target(folder, title)
            note_path = self.resolve_inside(rel)
            write_text_atomic(note_path, content)
            return graph.update_entity(entity["id"], {"attrs": {"path": rel}})

    def read_note(self, entity_id: str) -> str:
        entity = self._note_entity(entity_id)
        try:
            return self._note_path(entity).read_text(encoding="utf-8")
        except OSError:
            return ""

    def write_note(self, entity_id: str, text: str) -> None:
        entity = self._note_entity(entity_id)
        write_text_atomic(self._note_path(entity), text)

    # -- lifecycle -----------------------------------------------------------

    def rename(self, name: str) -> None:
        with self._lock:
            data = self.read()
            data["name"] = name
            self._write_json(data)

    @staticmethod
    def _settle_background_work() -> None:
        """Let the shared worker finish before this case's directory moves.

        Background jobs write inside the case folder — a thumbnail, and
        enrichment's sidecar — and a directory cannot be moved or removed from
        under a thread writing into it: POSIX raises ``Directory not empty`` when
        a file appears between the walk and the ``rmdir``, and Windows refuses
        outright while a handle is open. Enrichment made the window wide enough to
        hit, since reading EXIF or probing a video takes far longer than writing a
        thumbnail.

        Bounded, and it never interrupts work in flight. Nothing re-wakes the
        worker for a case afterwards, because the only thing that queues work is a
        request against that case — and this one is on its way out.
        """
        from .engine import workqueue

        workqueue.wait_until_idle()

    def _settle_saves(self) -> None:
        """Stop a save of this case in progress: it reads the folder about to move, and the
        next press takes up where it stopped."""
        from .engine.saves import runs

        if not runs.settle(self.id):
            raise CaseError("a save of this case is still being written; try again in a moment")

    def promote(self, name: str) -> "Case":
        """Move a scratch case to the workspace root under a proper name."""
        if not self.is_scratch:
            raise CaseError("only scratch cases can be promoted")
        parent = config.cases_dir()
        parent.mkdir(parents=True, exist_ok=True)
        dest = _free_case_path(parent, name)
        self._settle_saves()
        self._settle_background_work()
        shutil.move(str(self.path), str(dest))
        promoted = Case(dest)
        promoted.rename(name)
        return promoted

    def delete(self) -> None:
        self._settle_saves()
        self._settle_background_work()
        shutil.rmtree(self.path)

    # -- entities & links (spec §5) -----------------------------------------

    def add_entity(
        self,
        type_: str,
        label: str,
        attrs: dict[str, Any] | None = None,
        *,
        by: str,
        status: EntityStatus = "confirmed",
        source: str | None = None,
    ) -> dict[str, Any]:
        attrs = self.in_work_folder(type_, attrs)
        if type_ == "note":
            note_attrs = attrs or {}
            return self.create_note(
                label,
                str(note_attrs.get("folder", "")),
                str(note_attrs.get("content", "")),
                by=by,
                status=status,
                source=source,
            )
        entity = self._graph().add_entity(type_, label, attrs, by=by, status=status, source=source)
        from .engine import proposals

        proposals.on_filed(self, type_)
        return entity

    def update_entity(self, entity_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        from .engine import proposals

        with self._lock:
            self._follow_note_rename(entity_id, patch)
            self._follow_named_artifact_rename(entity_id, patch)
            before = self.get_entity(entity_id) if proposals.may_change_reading(patch) else None
            entity = self._graph().update_entity(entity_id, patch)
        if before is not None:
            proposals.on_changed(self, before, entity)
        return entity


    def _follow_named_artifact_rename(self, entity_id: str, patch: dict[str, Any]) -> None:
        """Keep named tool files aligned with a label edited from Details.

        Tool-specific saves already carry their old filename and perform the
        same move. This hook closes the other route: the shared Details editor
        patches an entity directly. Explicitly supplying the path attribute
        means the caller already owns the move, so this does nothing.

        The move is `engine/renames.py`'s: the files named after the record go
        with it, and everything naming any of them follows, journalled.
        """
        entity = self.get_entity(entity_id)
        if entity is None or "label" not in patch:
            return
        rules: dict[str, tuple[str, Callable[[str], str], str]] = {
            "proof": ("spec", layout.proof_spec_rel, "Proof"),
            "inspect-session": ("spec", layout.session_rel, "Inspect"),
            "collage": ("spec", layout.collage_rel, "Collage"),
            "compare-session": ("spec", layout.compare_session_rel, "Comparison"),
            "horizon-view": ("spec", layout.horizon_view_rel, "View"),
            "map-plate": ("spec", layout.map_plate_rel, "Map plate"),
            "landmark-search": ("spec", layout.landmark_search_rel, "Landmarks search"),
            "wall": ("spec", layout.wall_rel, "Wall"),
            "post": ("draft", layout.draft_rel, "Post"),
            "sheet": ("path", layout.sheet_rel, "Sheet"),
        }
        rule = rules.get(str(entity.get("type") or ""))
        if rule is None:
            return
        attribute, build, fallback = rule
        incoming = patch.get("attrs") or {}
        if attribute in incoming:
            return
        current = (entity.get("attrs") or {}).get(attribute)
        if not isinstance(current, str):
            return

        from .engine import renames

        # A name given is cleaned of invisible characters; the one the record already goes
        # by, restated, is kept, so restating it moves nothing.
        label = str(patch["label"])
        canonical = (layout.existing_stem if label == entity.get("label") else layout.slugify)(label, fallback)
        target = build(canonical)
        patch["label"] = canonical
        if target == current:
            renames.title_record(self, current)
            return
        source_path = self.resolve_inside(current)
        target_path = self.resolve_inside(target)
        occupied = {
            path.name.casefold() for path in target_path.parent.iterdir() if path != source_path
        } if target_path.parent.is_dir() else set()
        if target_path.name.casefold() in occupied:
            raise CaseError(f"another {entity['type']} already uses that name")
        renames.rename_record(self, str(entity["type"]), current, target)
        patch.setdefault("attrs", {})[attribute] = target

    def _follow_note_rename(self, entity_id: str, patch: dict[str, Any]) -> None:
        """Move a note's file when its title or its folder changes.

        The file is named after the title, so renaming a note in the notebook moves
        the markdown on disk — the same rule proofs, sessions and drafts follow, and
        the reason `notes/` is worth keeping visible at all. The patch is
        completed with the new path, so the graph row and the file never
        disagree.

        The title is the analyst's own and is kept as typed (`layout.clean_title`):
        `Map: the front by day` files as `Map_ the front by day.md` and keeps its
        colon. A save that does not rename the note never touches its title, so a
        later look or folder change cannot turn it back into its file's name.
        """
        entity = self.get_entity(entity_id)
        if entity is None or entity.get("type") != "note":
            return
        attrs = entity.get("attrs") or {}
        incoming = patch.get("attrs") or {}
        kept = entity.get("label")
        if "label" in patch:
            # a name restated as the note already goes by stays as it is
            given = str(patch["label"])
            patch["label"] = given if given == kept else layout.clean_title(given, "Note")
        if incoming.get("path"):
            return  # the caller is stating where the file is, not renaming it
        label = patch.get("label", kept)
        folder = incoming.get("folder", attrs.get("folder") or "")
        current = attrs.get("path")
        if not isinstance(current, str):
            return
        # refiled or restated, the note's file keeps its name; renamed, the new one is cleaned
        target = self.note_target(str(folder), str(label), taken_by=current, existing=label == kept)
        if target == current:
            return
        source = self.resolve_inside(current)
        destination = self.resolve_inside(target)
        if source.exists():
            ensure_dir(destination.parent)
            shutil.move(str(source), str(destination))
            _prune_empty_note_dirs(self.note_dir, source.parent)
        patch.setdefault("attrs", {})["path"] = target


    # -- folders (nested organisational buckets for entities) ----------------
    #
    # Folders form a tree encoded as ``/``-separated paths, e.g.
    # ``Sources/Telegram``. An entity's ``attrs.folder`` holds the full path of
    # the node it is filed under. The stored list always contains every
    # ancestor of every leaf, so the tree is well-formed on its own.

    @staticmethod
    def _normalize_folder(name: str, *, existing: bool = False) -> str:
        parts = [p.strip() for p in str(name).split("/")]
        parts = [p for p in parts if p]
        if not parts:
            raise CaseError("folder name is required")
        # "." and ".." mirror onto a slug that is not their label, and both land on
        # the same directory as their parent. A folder made before this rule can
        # still be renamed away, so only a new name is held to it.
        if not existing and any(not p.strip(".") for p in parts):
            raise CaseError("a folder name needs a letter or a digit")
        # Folders nest, so without a bound the deepest path in a case is
        # unbounded too — and note files will mirror this tree on disk.
        if len(parts) > layout.MAX_FOLDER_DEPTH:
            raise CaseError(f"a folder nests at most {layout.MAX_FOLDER_DEPTH} deep")
        path = "/".join(parts)
        if len(path) > layout.MAX_FOLDER_PATH:
            raise CaseError(f"a folder path is at most {layout.MAX_FOLDER_PATH} characters")
        return path

    def rename_folder(self, old: str, new: str) -> list[str]:
        """Rename a folder, carrying its subfolders, its items and their files.

        Refused onto a name another folder already has, ignoring case: two
        folders a letter's case apart would mirror onto one directory of notes
        on Windows and macOS.
        """
        from .engine import libraries
        from .store import folders as folder_store

        source = self._normalize_folder(old, existing=True)
        target = self._normalize_folder(new)
        with self._lock:
            existing = self.list_folders()
            if source not in existing:
                raise CaseError(f"folder '{source}' not found")
            if target == source:
                return existing
            if folder_store.in_subtree(target, source):
                raise CaseError("a folder cannot move inside itself")
            outside = {p.casefold() for p in existing if not folder_store.in_subtree(p, source)}
            if target.casefold() in outside:
                raise CaseError("another folder already has that name")
            for path in existing:
                if folder_store.in_subtree(path, source):
                    self._normalize_folder(folder_store.moved(path, source, target), existing=True)
            inside = self._graph().entities_in_folder(source)
            folders = self._graph().rename_folder(source, target)
            self._follow_refiled(inside)
            libraries.follow_folder(self, source, target)
            current = self.work_folder()
            if current and folder_store.in_subtree(current, source):
                self._store_work_folder(folder_store.moved(current, source, target))
            return folders

    def remove_folder(self, name: str) -> list[str]:
        """Drop a folder and its subfolders. Items inside are unfiled, not deleted."""
        from .engine import libraries
        from .store import folders as folder_store

        with self._lock:
            inside = self._graph().entities_in_folder(name)
            folders = self._graph().remove_folder(name)
            self._follow_refiled(inside)
            libraries.follow_folder(self, name, None, inside)
            current = self.work_folder()
            if current and folder_store.in_subtree(current, name):
                self._store_work_folder(None)
            return folders

    def _follow_refiled(self, entities: list[dict[str, Any]]) -> None:
        """Bring the files beside refiled rows in line with where the rows now are.

        A note's markdown mirrors its folder on disk, and a media's sidecar and
        browse index carry a copy of it. The rows have already moved; without
        this a removed folder stayed in the Media Library's folder filter.
        """
        from .engine import media as media_engine

        for entity in entities:
            current = self.get_entity(entity["id"])
            if current is None:
                continue
            folder = (current.get("attrs") or {}).get("folder") or ""
            path = (current.get("attrs") or {}).get("path")
            if current["type"] == "note":
                # An empty patch: the note rename hook reads the folder off the
                # row and moves the markdown to match.
                self.update_entity(current["id"], {})
            elif current["type"] in ("media", "capture") and isinstance(path, str):
                try:
                    media_engine.update_media(self, path, {"folder": folder})
                except (ValueError, CaseError, OSError):
                    continue  # a file gone from disk keeps only its row, already moved

    # -- the work folder ---------------------------------------------------
    #
    # The folder the analyst is working in, kept in the manifest. New files and
    # saved work land in it when nothing else was chosen, so filing needs no
    # second pass. A rename carries it and a removal clears it.

    def work_folder(self) -> str | None:
        folder = self.read().get("work_folder")
        return folder if isinstance(folder, str) and folder else None

    def set_work_folder(self, folder: str | None) -> str | None:
        with self._lock:
            path = self._normalize_folder(folder) if folder else None
            if path:
                self.add_folder(path)
            self._store_work_folder(path)
            return path

    def _store_work_folder(self, path: str | None) -> None:
        with self._lock:
            data = self.read()
            if path:
                data["work_folder"] = path
            else:
                data.pop("work_folder", None)
            self._write_json(data)

    def in_work_folder(
        self, type_: str, attrs: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """`attrs` filed into the work folder, when this type is one it takes and
        the caller named no folder. An empty folder is a choice and is kept."""
        from .engine import entities as entity_engine

        if type_ not in entity_engine.WORK_FOLDER_TYPES or "folder" in (attrs or {}):
            return attrs
        folder = self.work_folder()
        return {**(attrs or {}), "folder": folder} if folder else attrs

    # -- proposed links ------------------------------------------------------
    #
    # How far `engine/proposals` has read the case, kept in the manifest so it travels
    # with a bundle: `{"at": <newest filing moment read>, "read": [ids filed then],
    # "again": [ids an edit asked to be read again]}`.
    # A pass reads only past it, which is what keeps a dropped proposal from coming back.

    def link_pass(self) -> dict[str, Any] | None:
        mark = self.read().get("link_pass")
        return mark if isinstance(mark, dict) and isinstance(mark.get("at"), str) else None

    def set_link_pass(self, mark: dict[str, Any]) -> None:
        with self._lock:
            data = self.read()
            data["link_pass"] = mark
            self._write_json(data)

    def revisit_links(self, entity_id: str) -> bool:
        """Name an entity the next pass reads again although it was filed before the
        mark, because an edit gave it something to read. False when no pass has run
        yet: the first one reads everything anyway."""
        with self._lock:
            data = self.read()
            mark = data.get("link_pass")
            if not isinstance(mark, dict) or not isinstance(mark.get("at"), str):
                return False
            again = list(mark.get("again") or [])
            if entity_id not in again:
                data["link_pass"] = {**mark, "again": [*again, entity_id]}
                self._write_json(data)
            return True

    # -- its OSA identity -----------------------------------------------------
    #
    # The id an OSA export gives the case (`engine/osa.py`). The case's own id is its
    # folder name, which a move changes, so a random UUID is minted by the first export
    # that succeeds. It is kept twice: in the manifest, which a bundle carries, and in the
    # database, from which `restore_manifest` writes a lost manifest back.

    def osa_id(self) -> str | None:
        """The case's OSA id, or None before its first export. Reads only: the manifest's
        copy, else the database's, which is what a bundle and the switcher read first."""
        return _osa_uuid(self.read().get(OSA_ID_KEY)) or _osa_uuid(self.get_setting(OSA_ID_KEY))

    def keep_osa_id(self, minted: str) -> str:
        """Keep the case's OSA id in both its copies, and answer it: the one either copy
        holds, else ``minted``. Only a copy that lacks it is written, so a manifest written
        back before the database kept the id, or a database the Doctor rebuilt, gets it
        back from the other, and the next loss of either still leaves it. Two that disagree
        keep the manifest's."""
        with self._lock:
            data = self.read()
            in_manifest = _osa_uuid(data.get(OSA_ID_KEY))
            in_database = _osa_uuid(self.get_setting(OSA_ID_KEY))
            kept = in_manifest or in_database or minted
            if in_manifest != kept:
                data[OSA_ID_KEY] = kept
                self._write_json(data)
            if in_database != kept:
                self.set_setting(OSA_ID_KEY, kept)
            return kept


    @property
    def trash_dir(self) -> Path:
        """Where deleted artifacts wait. Hidden, at the case root, and never a
        `CASE_SUBDIRS` member: nothing that walks a case's content should walk
        into it."""
        return layout.trash(self.path)


    # -- helpers -------------------------------------------------------------

    def trashed_stems(self, directory: str) -> set[str]:
        """Casefolded names of the specs in `directory` that a delete moved to the Trash.

        A new artifact must not take one: the restore would find its path occupied
        and refuse, and anything that pointed at the old one by name (a kept image,
        a layer's files) would attach itself to the newcomer.
        """
        prefix = f"{directory}/"
        out = set()
        for head in self.list_trash():
            group = self.get_trash_group(head["id"]) or {}
            for rel in (group.get("payload") or {}).get("files") or []:
                rel = str(rel)
                if rel.startswith(prefix) and rel.endswith(".json") and "/" not in rel[len(prefix):]:
                    out.add(Path(rel).stem.casefold())
        return out

    def subdir(self, name: str) -> Path:
        try:
            directory = layout.subdir(self.path, name)
        except layout.LayoutError as exc:
            raise CaseError(str(exc)) from exc
        return ensure_dir(directory)

    def resolve_inside(self, relative: str) -> Path:
        """Resolve a case-relative path, refusing traversal outside the case.

        Relative means relative to what the tool owns, not to the case folder:
        `media/x.png` is what the graph, the sidecars and the bundles all say,
        and it kept meaning that when the `azimut/` wrapper arrived. The guard
        is against the tool root too, so a doctored path cannot climb out into
        the analyst's own files sitting beside it.
        """
        root = self.tool_root
        candidate = (root / relative).resolve()
        if not candidate.is_relative_to(root.resolve()):
            raise CaseError("path escapes the case directory")
        return candidate

    def on_disk(self, relatives: Collection[str]) -> set[str]:
        """Which of these case files are there, each folder read once: a list of seven hundred
        media asks it of every thumbnail, and they all stand in one folder. A name the folder
        does not list as it is written is asked for by itself, so a filesystem that ignores
        case or writes accents its own way answers as `exists` would."""
        listed: dict[str, set[str]] = {}
        found = set()
        for relative in dict.fromkeys(relatives):
            folder, _, name = relative.rpartition("/")
            if folder not in listed:
                try:
                    listed[folder] = set(os.listdir(self.resolve_inside(folder)))
                except OSError:
                    listed[folder] = set()
            if name in listed[folder] or self.resolve_inside(relative).exists():
                found.add(relative)
        return found


# -- folders in the workspace that are not cases yet --------------------------
#
# Cases are found by their manifest, so a folder someone creates in `~/Azimut`
# from their file manager is invisible to `Case.list_all` — which is correct
# until they made it *to be* a case. Rather than ask them to recreate it in the
# app, the switcher offers what is already on disk, and a click fills it in.
#
# Three answers, because two of them must not lead to the same move: a folder
# with nothing of ours in it can be born into (`new`), one whose name a case
# folder cannot carry has to be renamed first (`unusable-name`), and one holding
# the tool's files without a manifest is damaged goods (`broken`) that only
# `restore_manifest` may touch.

FOLDER_NEW = "new"
FOLDER_UNUSABLE_NAME = "unusable-name"
FOLDER_BROKEN = "broken"

#: Files an operating system drops into any folder someone opens. A folder
#: holding only these was never filled by the analyst, so they do not make an
#: `azimut/` directory look inhabited.
_OS_JUNK = frozenset({".ds_store", "thumbs.db", "desktop.ini"})


def _require_case_folder_name(name: str) -> None:
    """Refuse a folder name no case can live under, and say what to do instead.

    The remedy is always the same and it is not Azimut's to apply: the folder is
    the analyst's, so it is renamed in their file manager, not behind their back.
    """
    if not layout.usable_case_name(name):
        raise CaseError(
            f"'{name}' cannot name a case folder. Rename it: {MAX_CASE_SLUG} characters "
            f"at most, and none of {layout.UNUSABLE_NAME_CHARS}"
        )


def tool_dir_holds_content(root: Path) -> bool:
    """Whether this folder's `azimut/` holds anything the tool wrote.

    Deliberately generous about what counts: the question is only ever asked to
    decide whether it is safe to create a case here, and the cost of a false
    "empty" is someone's database written over.
    """
    tool = layout.tool_root(root)
    if not tool.is_dir():
        return False
    return any(
        path.is_file() and path.name.casefold() not in _OS_JUNK for path in tool.rglob("*")
    )


def folder_state(root: Path) -> str:
    """What Azimut can do with a workspace folder that is not a case.

    The name is checked first: a folder Windows could not hold a case in has to
    be renamed whether it is empty or damaged, so saying so once is clearer than
    offering a repair that would then refuse.
    """
    if not layout.usable_case_name(root.name):
        return FOLDER_UNUSABLE_NAME
    if tool_dir_holds_content(root):
        return FOLDER_BROKEN
    return FOLDER_NEW


def list_workspace_folders() -> list[dict[str, Any]]:
    """Every folder sitting in the workspace that is not a case, with its state.

    Dotted names are skipped: `.azimut/` is the workspace's own machinery, and
    nothing else hidden was put there to be seen. Files are skipped too — a case
    is a directory.
    """
    parent = config.cases_dir()
    if not parent.is_dir():
        return []
    return [
        {"name": path.name, "state": folder_state(path)}
        for path in sorted(parent.iterdir(), key=lambda item: item.name.casefold())
        if path.is_dir()
        and not path.name.startswith(".")
        and not layout.is_case(path)
        and not layout.is_import_scaffold(path)
    ]


def restore_manifest(name: str) -> "Case":
    """Give a case folder back the manifest it lost.

    Without `case.json` a folder is not a case to anything: the switcher, the
    startup migration and the Doctor all walk past it, and adoption must refuse
    it, so a whole investigation can sit in the workspace unreachable. Writing
    the manifest is what puts it back in everyone's view, and it is deliberately
    the smallest possible move — the name and the dates come from the database
    when it can be read, and every other repair stays where it belongs, in the
    Doctor, on a case that is now openable.

    Stamped at `STORAGE_SCHEMA` rather than the current schema. The folder was
    shaped by whichever Azimut wrote it, and claiming it is already current
    would skip the folder migrations that make it so.
    """
    from .sqlite_backend import read_meta

    _require_case_folder_name(name)
    path = config.cases_dir() / name
    if not path.is_dir():
        raise CaseError(f"folder '{name}' is not in the workspace")
    if layout.is_case(path):
        raise CaseError(f"folder '{name}' already holds a case")
    if not tool_dir_holds_content(path):
        raise CaseError(f"folder '{name}' holds no case to recover")
    meta = read_meta(layout.extracted_database(path))
    case = Case(path)
    case._write_json(
        {
            "azimut": {"schema": STORAGE_SCHEMA, "storage": "sqlite"},
            "name": meta.get("name") or name,
            "created_at": meta.get("created_at") or _now(),
            "updated_at": meta.get("updated_at") or _now(),
            # what OSA exports called the case, so a receiver still updates rather than duplicates
            **({OSA_ID_KEY: osa} if OSA_UUID.fullmatch(osa := meta.get(f"setting:{OSA_ID_KEY}") or "") else {}),
        }
    )
    write_readme(path)
    # The link pass keeps its mark in the manifest that was lost, and its proposals in
    # the database that was not. A case showing a pass ran gets a mark dated now, or
    # the next pass would read it all again and bring back every proposal dropped.
    from .engine import proposals

    ran = bool(case.list_jobs(kind=proposals.KIND, state="ready")) or any(
        (link.get("provenance") or {}).get("by") == proposals.BY for link in case.list_links()
    )
    if ran:
        at = _now()
        same_second = [e["id"] for e in case.list_entities() if (e.get("provenance") or {}).get("at") == at]
        case.set_link_pass({"at": at, "read": sorted(same_second)})
    return case



def open_workspace() -> None:
    """Bring the workspace at the current root into a state routes can serve.

    Startup does this once, and so does anything that changes where the root is
    — adopting a folder or finishing a move lands on cases this process has
    never looked at, which may have been written by an older Azimut. Each step
    is best-effort on purpose: housekeeping must never be the reason the app
    won't open.

    Imports are local because the modules below sit above this one; calling them
    at import time would close the circle.
    """
    from .engine import bundles, reviewexport, scrapers, terrain, tilecache, turncache, workqueue
    from .engine.buildings import service as buildings_service
    from .engine.landmarks import data as landmarks_data
    from .engine.landmarks import pack as landmarks_pack

    config.ensure_workspace()
    scrapers.activate()
    Case.migrate_all()
    for housekeeping in (
        bundles.sweep_scaffolds, Case.cleanup_scratch, bundles.cleanup_uploads, reviewexport.sweep_staging,
        workqueue.recover_all,
    ):
        try:
            housekeeping()
        except Exception:  # noqa: BLE001 - see the docstring
            logger.warning("workspace housekeeping step failed", exc_info=True)
    # Off the startup path: a cache months of Detect sweeps filled is a long walk.
    threading.Thread(target=tilecache.sweep, name="tile-cache-sweep", daemon=True).start()
    threading.Thread(target=terrain.sweep, name="terrain-cache-sweep", daemon=True).start()
    threading.Thread(target=turncache.sweep, name="turn-cache-sweep", daemon=True).start()
    threading.Thread(target=buildings_service.sweep, name="buildings-cache-sweep", daemon=True).start()
    threading.Thread(target=landmarks_data.sweep, name="landmarks-cache-sweep", daemon=True).start()
    threading.Thread(target=landmarks_pack.sweep, name="landmarks-pack-sweep", daemon=True).start()
    # Last: the plugins this workspace switches on, the last one's stopped. Every open
    # comes through here (startup, a lock let go, Take it anyway, Use this folder, the
    # default folder, a move), so a workspace never runs another's plugins.
    from . import plugins

    plugins.workspace_opened()


def _one_work_per_file(case: Case) -> None:
    """Merge each file's Inspect sessions into one work, and lift the collages out.

    Imported here rather than at the top: the engine imports this module.
    """
    from .engine import inspectwork

    inspectwork.migrate_case(case)


def _dated_and_placed_work(case: Case) -> None:
    """State when each kept Detect pin was seen, and stand each saved comparison
    on the map, as a pin kept or a comparison saved today does."""
    from .engine import analysis_dating, comparisons

    analysis_dating.backfill(case)
    comparisons.backfill(case)


def _one_work_then_dated_work(case: Case) -> None:
    _one_work_per_file(case)
    _dated_and_placed_work(case)


_FINAL_LAYOUT_MIGRATION = FolderMigration(LAYOUT_SCHEMA, _normalize_case_layout)
FOLDER_MIGRATIONS.update(
    {version: _FINAL_LAYOUT_MIGRATION for version in range(STORAGE_SCHEMA, LAYOUT_SCHEMA)}
)
# Schema 10 was never released: a 0.3.0 case takes both steps in one stamp, and
# only a case a development build already moved to 10 runs the second alone.
FOLDER_MIGRATIONS[LAYOUT_SCHEMA] = FolderMigration(CASE_SCHEMA, _one_work_then_dated_work)
FOLDER_MIGRATIONS[WORK_SCHEMA] = FolderMigration(CASE_SCHEMA, _dated_and_placed_work)


if TYPE_CHECKING:
    # `Case` conforms to `CaseRepository` (it delegates the graph to `SqliteCase`).
    # This fails type-check if a graph method ever drifts from the boundary
    # contract (a missing method, a changed signature).
    def _case_conforms(case: Case) -> "CaseRepository":
        return case
