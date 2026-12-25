"""The files of a case that travel, and their hashes.

A save carries the case folder, the analyst's own files beside ``azimut/`` included, minus what
`NOT_SAVED` names. A folder of ``azimut/`` this version does not know travels too (an old release's
leftovers, or a newer one's work): a save leaves nothing out without saying so.

The database travels as the bundle's cleaned copy (`bundles._clean_database`: no job, no Trash row,
no merge undo), and the manifest without its `updated_at`, which every write moves.

Hashes are kept by path, size and time, so a case of any size is read once and then only stat-ed.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import stat
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple

from ... import layout
from ...workspace import _OS_JUNK, CaseError, ensure_dir, write_text_atomic
from .. import bundles, horizon_finds
from . import link
from .format import MAX_FILES, SaveError

if TYPE_CHECKING:
    from ...workspace import Case

#: What stays on this computer, by path under ``azimut/``, and why.
NOT_SAVED: dict[str, str] = {
    **bundles.NOT_BUNDLED,
    "exports": "a rendered export is made again from the case, and the owner keeps the sent ones",
}

MANIFEST = f"{layout.TOOL_DIR}/case.json"
#: How far the pass that proposes relations has read (`engine/proposals.py`). It moves in the manifest
#: with no work of the analyst's, so a save carries it in its database, where it is not compared.
MARK = "link_pass"
DATABASE = f"{layout.TOOL_DIR}/{layout.DATA_DIR}/case.db"

#: A file written this recently may change again under the same time stamp, so its hash is not kept.
_SETTLED_NS = 2_000_000_000


class Found(NamedTuple):
    source: Path
    size: int
    sha256: str


_LEFT = tuple(bundles._portable_member_key(left) for left in NOT_SAVED)


def travels(rel: str) -> bool:
    """Whether a path under ``azimut/`` is part of a save, by the name Windows and macOS give it."""
    key = bundles._portable_member_key(rel)
    return not any(key == left or key.startswith(left + "/") for left in _LEFT)


def junk(name: str) -> bool:
    """What a system drops in any folder it shows, which is nobody's work."""
    return name.casefold() in _OS_JUNK


def _walk(entries: Iterable[Path], base: Path, keep: Callable[[str], bool]) -> Iterator[tuple[str, Path, Any]]:
    for entry in sorted(entries):
        rel = entry.relative_to(base).as_posix()
        # a write in flight stands under a dotted `.tmp` name beside its target (`write_text_atomic`)
        if not keep(rel) or junk(entry.name) or (entry.name.startswith(".") and entry.name.endswith(".tmp")):
            continue
        status = bundles._live_read(entry.lstat)
        if status is None:
            continue
        if stat.S_ISDIR(status.st_mode):
            yield from _walk(bundles._live_read(lambda: bundles._listing(entry)) or [], base, keep)
        elif stat.S_ISREG(status.st_mode):
            yield rel, entry, status
        else:
            raise SaveError(f"'{rel}' is a link to another place, not a file; move it out of the case, then save")


def travelling(case: "Case") -> Iterator[tuple[str, Path, Any]]:
    """Every file a save carries but the manifest and the database: its path under the case folder,
    where it is, and its stat."""
    apart = {MANIFEST, DATABASE}
    tool = case.tool_root
    for rel, path, status in _walk(bundles._listing(tool), tool, travels):
        if (name := f"{layout.TOOL_DIR}/{rel}") not in apart:
            yield name, path, status
    free = {*case.free_entries(), *case.free_entries()}
    for entry in free:
        if layout.is_tool_dir(entry.name):
            raise SaveError(f"'{entry.name}' is Azimut's own folder on Windows and macOS; rename it, then save")
    yield from _walk(free, case.path, lambda _rel: True)


def check_names(names: Iterable[str]) -> None:
    """Refuse, by name, what another computer could not hold."""
    seen: dict[str, str] = {}
    count = 0
    for name in names:
        count += 1
        if count > MAX_FILES:
            raise SaveError(f"a save carries at most {MAX_FILES} files")
        if not bundles._safe_member(name):
            raise SaveError(f"'{name}' has a name Windows cannot hold; rename it, then save")
        key = bundles._portable_member_key(name)
        if key in seen:
            raise SaveError(f"'{seen[key]}' and '{name}' are one file on Windows and macOS; rename one, then save")
        seen[key] = name


# -- hashes ----------------------------------------------------------------------------------


def _hashes(case: "Case") -> dict[str, list[Any]]:
    try:
        data = json.loads((link.folder(case) / "hashes.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _keep_hashes(case: "Case", known: dict[str, list[Any]]) -> None:
    ensure_dir(link.folder(case))
    write_text_atomic(link.folder(case) / "hashes.json", json.dumps(known, ensure_ascii=False, separators=(",", ":")))


def digest(path: Path, progress: Callable[[int], None] | None = None) -> tuple[str, int]:
    """A file's SHA-256 and how many bytes it was taken over."""
    taken, size = hashlib.sha256(), 0
    with path.open("rb") as src:
        while chunk := src.read(1024 * 1024):
            taken.update(chunk)
            size += len(chunk)
            if progress is not None:
                progress(len(chunk))
    return taken.hexdigest(), size


def seed(case: "Case", taken: dict[str, str]) -> None:
    """Keep the hashes of files just written here, by path under the case folder."""
    known = _hashes(case)
    for rel, sha in taken.items():
        try:
            status = (case.path / rel).stat()
        except OSError:
            continue
        known[rel] = [status.st_size, status.st_mtime_ns, sha]
    _keep_hashes(case, known)


def files(case: "Case", step: Callable[[int], None] | None = None) -> dict[str, Found]:
    """Every travelling file with its hash; only those whose size or time moved are read again."""
    known, kept, out = _hashes(case), {}, {}
    now = time.time_ns()
    for rel, path, status in travelling(case):
        held = known.get(rel)
        if isinstance(held, list) and held[:2] == [status.st_size, status.st_mtime_ns]:
            sha, size = str(held[2]), status.st_size
        else:
            found = bundles._live_read(lambda: digest(path, step))
            if found is None:
                continue
            sha, size = found
        out[rel] = Found(path, size, sha)
        if now - status.st_mtime_ns > _SETTLED_NS and size == status.st_size:
            kept[rel] = [size, status.st_mtime_ns, sha]
    if kept != known:
        _keep_hashes(case, kept)
    return out


# -- the whole case at one moment --------------------------------------------------------------


def mark(database: Path) -> dict[str, Any] | None:
    """The `MARK` a save's database carries."""
    with closing(sqlite3.connect(database)) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (MARK,)).fetchone()
    found = json.loads(row[0]) if row is not None else None
    return found if isinstance(found, dict) else None


def _carry_mark(database: Path, found: dict[str, Any] | None) -> None:
    """Written in the copy a save sends, never in the live database."""
    with closing(sqlite3.connect(database)) as conn, conn:
        conn.execute("DELETE FROM meta WHERE key = ?", (MARK,))
        if found is not None:
            conn.execute("INSERT INTO meta(key, value) VALUES(?, ?)", (MARK, json.dumps(found, sort_keys=True)))


def named(case: "Case") -> tuple[str, str] | None:
    """The case's name in its saves and here, while nobody renamed it here."""
    held = link.read(case)
    return held.named if held is not None and held.named and case.read().get("name") == held.named[1] else None


def manifest(case: "Case") -> bytes:
    """The manifest as it is saved: without what is written in it with no work of the analyst's."""
    data = {key: value for key, value in case.read().items() if key not in ("updated_at", MARK)}
    if (names := named(case)) is not None:
        data["name"] = names[0]
    return (json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")


def _stopped(case: "Case", work: Path) -> dict[str, Found]:
    """The searches under way, saved as stopped with what they had found: they run on this computer
    alone, and one nobody can stop would come back with the case."""
    held = [path for path in (case.tool_root / layout.HORIZON_DIR / layout.HORIZON_FINDS_DIR).glob("*.json")
            if horizon_finds.under_way(path)]
    ensure_dir(work)
    for path in held:
        shutil.copyfile(path, work / path.name)
    horizon_finds.settle_carried(work)
    said = {path.relative_to(case.path).as_posix(): work / path.name for path in held}
    return {rel: Found(path, size, sha) for rel, path in said.items() for sha, size in [digest(path)]}


def snapshot(case: "Case", work: Path, step: Callable[[int], None] | None = None) -> dict[str, Found]:
    """What a save carries, every file with its hash: the database and the manifest are the copies
    written in ``work``."""
    if case.pending_merge_work():
        raise SaveError("a merge still needs to update a sheet; reopen the case once the sheet is writable")
    database, said = work / "database", work / "manifest"
    try:
        # The database first: a file written meanwhile is then newer than its row, never missing.
        bundles._clean_database(case.db_path, database)
        _carry_mark(database, case.link_pass())
        said.write_bytes(manifest(case))
        out = {**files(case, step), **_stopped(case, work / "finds")}
    except CaseError as exc:
        raise exc if isinstance(exc, SaveError) else SaveError(str(exc)) from exc
    for name, path in ((DATABASE, database), (MANIFEST, said)):
        sha, size = digest(path)
        out[name] = Found(path, size, sha)
    check_names(out)
    return out
