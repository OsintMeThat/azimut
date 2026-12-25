"""A joined state written into the live case, whole or not at all.

The case folder cannot be swapped for another: on Windows a video being watched would hold it. So
everything is written beside the case first, in ``.data/saves/join/``, checked, and named in one
plan; from then on a cut is finished rather than undone:

    apply/new/<n>     each file to put in place, whole and checked
    apply/old/<n>     each file taken out of the way, until the end
    apply/base.*      the save the case will stand on, for `link.stand_on`
    apply/plan.json   what goes where, every row to write, and the link; written last

1. The files that change or go are renamed into ``old/`` (`_clear`), then ``cleared`` is marked.
2. Those of ``new/`` are renamed to their places, the manifest last (`_place`).
3. The rows are written in one transaction, with the plan's id beside them (`_rows`): that commit
   is what makes the case the joined one.
4. The case stands on the other save (`link.stand_on`), and the plan is dropped.

A failure before the commit, a file open in another program on Windows for one, puts back what had
moved and drops the plan: the case is as it was. A cut leaves the plan, and so does a file that
cannot even be put back: `recover`, called by every opening of the case, goes on from the step it
was at. Each step may be run again.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import uuid
from collections.abc import Callable, Mapping
from contextlib import closing
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from ... import layout
from ...sqlite_backend import SqliteCase
from ...store.rows import _entity_search_text, _folder_of
from ...store.temporal import _rebuild_temporal_projection_conn
from ...workspace import _now, _replace_with_retry, ensure_dir, write_text_atomic
from . import gate, link, scan
from .changes import open_read
from .format import SaveError, Tree
from .link import Link
from .sides import IMAGE, LINK, REDIRECT, ROW, VIEW, Blobs, Held, Row, Side, main_of

if TYPE_CHECKING:
    from ...workspace import Case

#: The tables a joining writes, and their keys, in the order their rows can be put in. The others
#: are this computer's own: its jobs, its Trash, what undoes a merge, its schema.
TABLES: dict[str, tuple[str, ...]] = {
    "entities": ("id",),
    "links": ("id",),
    "folders": ("path",),
    "graph_pins": ("entity_id", "lens"),
    "entity_images": ("entity_id", "image_id"),
    "analysis_views": ("id",),
    "entity_redirects": ("old_id",),
    "media_items": ("path",),
    "temporal_items": ("id",),
    "meta": ("key",),
}
#: Of `meta`, the case's own settings.
_SETTINGS = "setting:%"
#: Rows written over rather than taken out and put back: others hold on to them, or this computer
#: keeps something of its own in them.
_KEPT_ROWS = ("entities", "links", "entity_redirects")
#: What a save leaves out of a row, so a joining never writes it.
_LOCAL_COLUMNS = {"entity_redirects": {"merge_id"}}
#: The `meta` row that says which plan's rows are written.
_MARK = "joining"

_PLAN = "plan.json"
#: Beside the plan: every file that goes is out of the way.
_CLEARED = "cleared"


def home(case: "Case") -> Path:
    """Where a joining keeps what it fetched and what it is about to write."""
    return link.folder(case) / "join"


def _folder(case: "Case") -> Path:
    return home(case) / "apply"


def pending(case: "Case") -> bool:
    return (_folder(case) / _PLAN).is_file()


# -- the database to come --------------------------------------------------------------------------


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    local = _LOCAL_COLUMNS.get(table, set())
    return [str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})") if row[1] not in local]  # noqa: S608


def _put(conn: sqlite3.Connection, table: str, columns: list[str], values: list[Any]) -> None:
    """One row, over the one of that key where there is one."""
    keys = TABLES[table]
    rest = ", ".join(f"{name} = excluded.{name}" for name in columns if name not in keys)
    conn.execute(
        f"INSERT INTO {table}({', '.join(columns)}) VALUES({', '.join('?' * len(columns))})"  # noqa: S608
        f" ON CONFLICT({', '.join(keys)}) DO {f'UPDATE SET {rest}' if rest else 'NOTHING'}",
        values,
    )


def _drop(conn: sqlite3.Connection, table: str, key: Any) -> None:
    where = " AND ".join(f"{name} = ?" for name in TABLES[table])
    conn.execute(f"DELETE FROM {table} WHERE {where}", key if isinstance(key, (tuple, list)) else (key,))  # noqa: S608


def write_database(database: Path, mine: Side, out: Side, blobs: Blobs, *, source: Path) -> None:
    """Write the joined database from ``source``, a clean copy of the live one: what is derived from
    its rows and from the sidecars is made again by the app's own functions, and it is checked whole."""
    shutil.copyfile(source, database)
    with closing(sqlite3.connect(database, isolation_level=None)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("PRAGMA defer_foreign_keys = ON")
        _write_side(conn, mine, out)
        _write_media(conn, mine, out, blobs)
        _rebuild_temporal_projection_conn(conn)
        conn.execute("COMMIT")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise SaveError("the two cases could not be put together without breaking a relation")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SaveError("the joined case's database failed its check")


def _write_side(conn: sqlite3.Connection, mine: Side, out: Side) -> None:
    def rows(
        table: str, before: Mapping[Any, Any], after: Mapping[Any, Any], said: Callable[[Any, Any], Row]
    ) -> None:
        for key in before:
            if key not in after or (table not in _KEPT_ROWS and before[key] != after[key]):
                _drop(conn, table, key)
        for key, value in after.items():
            if key not in before or before[key] != value:
                row = said(key, value)
                _put(conn, table, list(row), list(row.values()))

    def entity(ident: str, row: Row) -> Row:
        attrs = row["attrs"]
        return {
            "id": ident,
            **{name: row[name] for name in ROW},
            "attrs_json": json.dumps(attrs, ensure_ascii=False),
            "folder": _folder_of(attrs),
            "search_text": _entity_search_text(row["type"], row["label"], attrs),
        }

    rows("links", {key: row for key, row in mine.links.items() if key not in out.links}, {}, lambda *_: {})
    rows("entities", mine.entities, out.entities, entity)
    rows(
        "links", mine.links, out.links, lambda ident, row: {"id": ident, **{name: row[name] for name in LINK}}
    )
    rows("folders", dict.fromkeys(mine.folders), dict.fromkeys(out.folders), lambda path, _: {"path": path})
    rows(
        "graph_pins",
        mine.pins,
        out.pins,
        lambda key, at: {"entity_id": key[0], "lens": key[1], "x": at[0], "y": at[1]},
    )
    rows(
        "entity_images",
        mine.images,
        out.images,
        lambda key, row: {"entity_id": key[0], "image_id": key[1], **{name: row[name] for name in IMAGE}},
    )
    rows(
        "analysis_views",
        mine.views,
        out.views,
        lambda ident, row: {"id": ident, **{name: row[name] for name in VIEW}},
    )
    rows(
        "entity_redirects",
        mine.redirects,
        out.redirects,
        lambda ident, row: {"old_id": ident, **{name: row[name] for name in REDIRECT}},
    )
    rows("meta", mine.settings, out.settings, lambda key, value: {"key": key, "value": value})


def _write_media(conn: sqlite3.Connection, mine: Side, out: Side, blobs: Blobs) -> None:
    """The browse index of the media that came or changed, read from the sidecars as the app does."""
    before, after = _sidecars(mine), _sidecars(out)
    left = out.files()
    for path in mine.files():
        if path.startswith(f"{layout.TOOL_DIR}/media/") and path not in left:
            _drop(conn, "media_items", path.removeprefix(f"{layout.TOOL_DIR}/"))
    conn.execute(
        "DELETE FROM media_items WHERE entity_id IS NOT NULL AND entity_id NOT IN (SELECT id FROM entities)"
    )
    for path in before:
        if after.get(path) != before[path]:
            _drop(conn, "media_items", path)
    for path, (ident, side) in after.items():
        if before.get(path) != (ident, side):
            item = blobs.record(side)
            if isinstance(item, dict):
                SqliteCase._upsert_media_conn(conn, {**item, "path": path}, entity_id=ident)


def _sidecars(side: Side) -> dict[str, tuple[str | None, Held]]:
    """The media that say something of themselves: path under ``azimut/`` -> entity and sidecar."""
    out: dict[str, tuple[str | None, Held]] = {}
    files = side.files()
    for ident, row in side.entities.items():
        main = main_of(row)
        if main.startswith("media/") and f"{layout.TOOL_DIR}/{main}" in files:
            if (held := files.get(f"{layout.TOOL_DIR}/{layout.sidecar_rel(main)}")) is not None:
                out.setdefault(main, (ident, held))
    for path, held in side.loose.items():
        rel = path.removeprefix(f"{layout.TOOL_DIR}/")
        if PurePosixPath(rel).parent.as_posix() == f"media/{layout.META_DIR}" and rel.endswith(".json"):
            main = f"media/{PurePosixPath(rel).stem}"
            if f"{layout.TOOL_DIR}/{main}" in files:
                out.setdefault(main, (None, held))
    return out


def _all(conn: sqlite3.Connection, table: str, columns: list[str]) -> dict[Any, list[Any]]:
    said = f"SELECT {', '.join(columns)} FROM {table}"  # noqa: S608 - our own names
    rows = conn.execute(
        f"{said} WHERE key LIKE ?" if table == "meta" else said, (_SETTINGS,) if table == "meta" else ()
    )
    keys = [columns.index(name) for name in TABLES[table]]
    return {tuple(row[at] for at in keys): list(row) for row in rows}


def row_changes(before: Path, after: Path) -> dict[str, Any]:
    """Every row to write and to take out for one database to become the other."""
    out: dict[str, Any] = {}
    with closing(open_read(before)) as was, closing(open_read(after)) as now:
        for table in TABLES:
            columns = _columns(now, table)
            held, holds = _all(was, table, columns), _all(now, table, columns)
            put = [row for key, row in holds.items() if held.get(key) != row]
            drop = [list(key) for key in held if key not in holds]
            if put or drop:
                out[table] = {"columns": columns, "put": put, "drop": drop}
    return out


# -- the plan --------------------------------------------------------------------------------------


def sync(path: Path) -> None:
    """The file on the disk for good, before a plan counts on it."""
    with path.open("rb+") as held:
        os.fsync(held.fileno())


def stamps(case: "Case") -> dict[str, tuple[int, int]]:
    """The size and the time of every file, taken before they are read: one that moved since is
    never written over."""
    return {path: (status.st_size, status.st_mtime_ns) for path, _, status in scan.travelling(case)}


def write_plan(
    case: "Case",
    mine: Side,
    out: Side,
    blobs: Blobs,
    *,
    stamped: Mapping[str, tuple[int, int]],
    before: Path,
    after: Path,
    base: Link,
    tree: Tree,
    database: Path,
) -> str:
    """Write everything beside the case, then the plan that says it is all there. ``before`` and
    ``after`` are the clean database and the joined one, ``database`` the other save's own."""
    folder = _folder(case)
    shutil.rmtree(folder, ignore_errors=True)
    ensure_dir(folder / "new")
    ensure_dir(folder / "old")
    was, now = mine.files(), out.files()
    clear = [path for path in was if now.get(path) != was[path]]
    #: The live files on their way out whose bytes go in somewhere else: they are only renamed.
    leaving: dict[str, list[int]] = {}
    for number, path in enumerate(clear):
        leaving.setdefault(was[path].sha, []).append(number)
    place: list[dict[str, Any]] = []
    for path, held in now.items():
        if was.get(path) == held:
            continue
        if numbers := leaving.get(held.sha):
            place.append({"path": path, "old": numbers.pop()})
            continue
        number = len(place)
        _stage(folder / "new" / str(number), held, blobs)
        place.append({"path": path, "new": number})
    manifest = (
        {**out.manifest, "updated_at": _now()}
        if (out.manifest, out.mark) != (mine.manifest, mine.mark)
        else None
    )
    if manifest is not None and out.mark is not None:
        manifest[scan.MARK] = out.mark
    if manifest is not None and base.named is not None:
        manifest["name"] = base.named[1]
    plan = {
        "id": uuid.uuid4().hex,
        "clear": [[path, *stamped.get(path, (-1, -1))] for path in clear],
        "place": place,
        "manifest": manifest,
        "rows": row_changes(before, after),
        "link": {
            "base": base.base,
            "base_at": base.base_at,
            "base_by": base.base_by,
            "base_mine": base.base_mine,
            "also": list(base.also),
            "lock": base.lock,
            "named": base.named,
        },
    }
    (folder / "base.json").write_bytes(tree.dump())
    shutil.copyfile(database, folder / "base.db")
    for path_ in (folder / "base.json", folder / "base.db"):
        sync(path_)
    said = folder / f"{_PLAN}.part"
    said.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    sync(said)
    _replace_with_retry(said, folder / _PLAN)
    return str(plan["id"])


def _stage(target: Path, held: Held, blobs: Blobs) -> None:
    source = blobs.path(held.sha)
    if source is None:
        data = blobs.bytes(held)
        if data is None:
            raise SaveError("a file of the other save is missing; try again")
        target.write_bytes(data)
    elif source.parent.name == "blobs":
        _link_or_copy(source, target)
    else:
        shutil.copyfile(source, target)
        if scan.digest(target)[0] != held.sha:
            raise _moved(source.name)
    sync(target)


def _link_or_copy(source: Path, target: Path) -> None:
    """A fetched file keeps its place until the plan has gone through, so a press after a failure has
    nothing to fetch again; a second name for it costs nothing where the disk allows one."""
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)


def _read(case: "Case") -> dict[str, Any] | None:
    try:
        data = json.loads((_folder(case) / _PLAN).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:
        data = None
    if not isinstance(data, dict):  # written whole or not at all, so the disk itself lost it
        raise SaveError(
            "a joining of this case was cut and its plan is damaged; bring the case back from its last save"
        )
    return data


# -- writing it --------------------------------------------------------------------------------------


def _live(case: "Case", path: str) -> Path:
    """A path of the plan in the case. The plan is this computer's own and its names were checked,
    but a folder of the case may since have become a link to somewhere else."""
    target = case.path / PurePosixPath(path)
    if not target.parent.resolve().is_relative_to(case.path.resolve()):
        raise SaveError(f"'{path}' leads out of the case")
    return target


def _moved(name: str) -> SaveError:
    return SaveError(f"'{PurePosixPath(name).name}' changed while the two cases were put together; try again")


def _rename(source: Path, target: Path, name: str, then: str = "then try again") -> None:
    try:
        _replace_with_retry(source, target)
    except PermissionError as exc:
        raise SaveError(f"'{PurePosixPath(name).name}' is open in another program; close it, {then}") from exc


#: What to do once the plan is to be finished rather than undone, which any opening of the case does.
_FINISHES = "then open this case again to finish putting the two together"


#: The renames made so far, to undo them: where the file is now, where it was, its name in the case.
#: A run that finishes a cut one has no way back, and is handed None.
_Done = list[tuple[Path, Path, str]]


def _clear(case: "Case", plan: dict[str, Any], done: _Done | None) -> None:
    folder = _folder(case)
    if (folder / _CLEARED).is_file():
        return
    then = "then try again" if done is not None else _FINISHES
    used = {one["old"] for one in plan["place"] if "old" in one}
    for number, (path, size, stamp) in enumerate(plan["clear"]):
        kept, live = folder / "old" / str(number), _live(case, path)
        if kept.exists() or not live.exists():
            continue
        status = live.stat()
        if (status.st_size, status.st_mtime_ns) != (size, stamp):
            if done is not None:
                raise _moved(path)
            if number not in used:  # written in between the cut and now: it stays, beside what comes in
                _rename(live, _beside(live), path, then)
                continue
        _rename(live, kept, path, then)
        if done is not None:
            done.append((kept, live, path))
    (folder / _CLEARED).write_bytes(b"")
    sync(folder / _CLEARED)


def _place(case: "Case", plan: dict[str, Any], done: _Done | None) -> None:
    folder = _folder(case)
    then = "then try again" if done is not None else _FINISHES
    for one in plan["place"]:
        source = folder / "old" / str(one["old"]) if "old" in one else folder / "new" / str(one["new"])
        live = _live(case, one["path"])
        if not source.exists():
            continue  # already there
        if live.is_dir():  # a folder whose files all went, where a file now stands
            _drop_emptied(
                case,
                [f"{one['path']}/{inside.relative_to(live).as_posix()}/x" for inside in live.rglob("*")]
                + [f"{one['path']}/x"],
            )
        if live.exists():  # nothing stood there when the plan was made
            if done is not None:
                raise _moved(one["path"])
            _rename(live, _beside(live), one["path"], then)
        live.parent.mkdir(parents=True, exist_ok=True)
        _rename(source, live, one["path"], then)
        if done is not None:
            done.append((live, source, one["path"]))


def _beside(path: Path) -> Path:
    number = 2
    while (found := path.with_name(f"{path.stem} ({number}){path.suffix}")).exists():
        number += 1
    return found


def _manifest(case: "Case", plan: dict[str, Any]) -> None:
    if plan["manifest"] is not None:
        write_text_atomic(case.json_path, json.dumps(plan["manifest"], indent=2, ensure_ascii=False) + "\n")


def _connect(case: "Case") -> sqlite3.Connection:
    # `rw`, never `rwc`: a missing database is the doctor's to find, not to be made empty here
    conn = sqlite3.connect(f"{case.db_path.resolve().as_uri()}?mode=rw", uri=True, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


def _written(case: "Case", plan: dict[str, Any]) -> bool:
    with closing(_connect(case)) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (_MARK,)).fetchone()
    return row is not None and row[0] == plan["id"]


def _rows(case: "Case", plan: dict[str, Any]) -> None:
    """Every row in one transaction. Rows are only ever named one by one, so what the live database
    holds beside them, its Trash and its jobs, is not looked at."""
    with closing(_connect(case)) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("PRAGMA defer_foreign_keys = ON")
            changed = plan["rows"]
            for table in reversed(TABLES):
                said = changed.get(table)
                if said is None:
                    continue
                at = [said["columns"].index(name) for name in TABLES[table]]
                again = [] if table in _KEPT_ROWS else [[row[k] for k in at] for row in said["put"]]
                for key in [*said["drop"], *again]:
                    _drop(conn, table, key)
            for table in TABLES:
                for row in (said := changed.get(table) or {}).get("put", ()):
                    _put(conn, table, said["columns"], row)
            if plan["manifest"] is not None:
                conn.execute(
                    "UPDATE meta SET value = ? WHERE key = 'name'", (str(plan["manifest"].get("name") or ""),)
                )
            conn.execute("UPDATE meta SET value = ? WHERE key = 'updated_at'", (_now(),))
            conn.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (_MARK, plan["id"]),
            )
            if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise SaveError("the two cases could not be put together without breaking a relation")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def _stand(case: "Case", plan: dict[str, Any]) -> None:
    """The case follows the other save from here on, and its files are no longer to be written."""
    held = link.read(case)
    folder = _folder(case)
    said = plan["link"]
    if held is None or (held.base, held.parents) == (said["base"], [said["base"], *said["also"]]):
        return  # done already, or the analyst stopped following
    database = folder / "base.db"
    if not database.is_file():  # moved by a run that was cut right after
        database = link.folder(case) / f"{said['base']}.db"
    link.stand_on(
        case,
        Link(
            vault=held.vault,
            place=held.place,
            watch=held.watch,
            lock=said["lock"],
            base=said["base"],
            base_at=said["base_at"],
            base_by=said["base_by"],
            base_mine=said["base_mine"],
            also=tuple(said["also"]),
            named=tuple(said["named"]) if said["named"] else None,
        ),
        Tree.load((folder / "base.json").read_bytes()),
        database,
    )


def _finish(case: "Case") -> None:
    (_folder(case) / _PLAN).unlink(missing_ok=True)
    with closing(_connect(case)) as conn:
        conn.execute("DELETE FROM meta WHERE key = ?", (_MARK,))
    shutil.rmtree(home(case), ignore_errors=True)


def apply(case: "Case") -> None:
    """Carry the plan out, under the case's lock. Raises with the case as it was, or not at all once
    the rows are in."""
    plan = _read(case)
    if plan is None:
        raise SaveError("nothing is ready to be put in this case")
    done: _Done = []
    before = case.json_path.read_bytes()
    try:
        _clear(case, plan, done)
        _place(case, plan, done)
        _manifest(case, plan)
        _rows(case, plan)
    except BaseException:
        _put_back(case, done, before)
        raise
    _after(case, plan)


def _put_back(case: "Case", done: _Done, manifest: bytes) -> None:
    """Undo the renames, the last first, and drop the plan. A file that cannot be moved back leaves
    the plan standing, so the next opening of the case finishes it instead."""
    out = _folder(case) / "old"
    for now, before, name in reversed(done):
        if now.parent == out:
            # nothing that came in is in place any more: from here the plan starts from its first step
            # again, or it would take a file put back for one written since, and keep both
            (_folder(case) / _CLEARED).unlink(missing_ok=True)
            if before.exists():  # written by another program meanwhile: that one keeps the name
                before = _beside(before)
        before.parent.mkdir(parents=True, exist_ok=True)
        _rename(now, before, name, _FINISHES)
    if case.json_path.read_bytes() != manifest:
        write_text_atomic(case.json_path, manifest.decode("utf-8"))
    (_folder(case) / _PLAN).unlink(missing_ok=True)
    _drop_emptied(case, [name for _, _, name in done])


def _after(case: "Case", plan: dict[str, Any]) -> None:
    gate.restamp(case)  # a page that read the case before this may not write over it
    _stand(case, plan)
    touched = [*(path for path, *_ in plan["clear"]), *(one["path"] for one in plan["place"])]
    _drop_emptied(case, touched)
    for path in touched:
        at = PurePosixPath(path)
        if at.parent.as_posix() == f"{layout.TOOL_DIR}/{layout.LAYERS_DIR}" and at.suffix == ".json":
            # a followed layer's parsed copy is not checked against what it was read from
            (case.tool_root / layout.layer_cache_rel(at.stem)).unlink(missing_ok=True)
    _finish(case)


def _drop_emptied(case: "Case", paths: list[str]) -> None:
    """Remove the folders these files left empty, but for the ones a case is born with."""
    born = {case.path, case.tool_root, layout.data_dir(case.path), *layout.content_dirs(case.path)}
    parents = {parent for path in paths for parent in PurePosixPath(path).parents if parent.as_posix() != "."}
    for parent in sorted(parents, key=lambda one: len(one.parts), reverse=True):
        live = case.path / parent
        try:
            if live not in born and live.is_dir() and not any(live.iterdir()):
                live.rmdir()
        except OSError:
            continue


def recover(case: "Case") -> None:
    """Finish a joining that was cut. Called at each opening of a case, before anything reads it."""
    if not pending(case):
        return
    with case.lock:
        plan = _read(case)  # another request may have finished it while this one waited
        if plan is None:
            return
        if not _written(case, plan):
            _clear(case, plan, None)
            _place(case, plan, None)
            _manifest(case, plan)
            _rows(case, plan)
        _after(case, plan)
        settled(case)


def settled(case: "Case") -> None:
    """What the app keeps beside the files, asked for again: the previews of media that came in."""
    from .. import thumbnails

    for item in case.list_media_items():
        path = item.get("path")
        shown = item.get("thumbnail")
        if (
            item.get("kind") in thumbnails.THUMBNAILED_KINDS
            and path
            and not (shown and case.resolve_inside(str(shown)).is_file())
        ):
            thumbnails.enqueue(case, str(path))
