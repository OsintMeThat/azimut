"""Somebody else's save brought into this case, beside the analyst's own work.

Three states are compared, thing by thing, an entity with every file it owns being one thing:
*mine* (the live case, saved first), *theirs* (the latest save this case does not hold) and the
*start* both came from. `prepare` fetches and compares and changes nothing; `apply` writes, once
every question is answered; `get` does both when only the other side worked. What is written is
written whole or not at all (`applying`).

**What decides** (`comparing`, over `threeway`):

- Only one side changed it: that is taken. Both made the same change: nothing to do.
- Both changed different fields of an entity, different passages of a note, different rows or
  columns of a sheet, different cards of a wall, entries of a library, marks of an Inspect work,
  features of a drawn layer, cells of a search grid: both changes are kept, with no question.
- Both changed one field, one passage, or one composition with its picture (a proof, a collage, a
  post, a comparison, a plate, a skyline…): a question. *Both* is offered for what has a name of its
  own; mine is then a second one beside theirs.
- One side deleted what the other changed: a question. One side deleted what the other's new work
  rests on (a relation, a photo, a pin, a record naming it): it stays, with what it rests on itself.
- Two things made apart under one file name are both kept, theirs renamed: *Proof 3 (Heron)*.
  Everything that names it follows as in the app's own rename, and nothing here has it open yet.
- One file imported by both, one post kept by both, one file's Inspect work begun by both: one
  thing in the end, with the notes and relations of the two. The older id stands and the other
  answers for it (`entity_redirects`). A merge made on one side is followed.
- One relation stated by both is kept once. Two that cannot stand together (*A is part of B* and
  *B is part of A*), or the two halves of one dated tie: a question.

**Where nobody is asked**, the later of the two saves stands: the folder a thing is filed in, the
order of its photos and which one leads, the places on the graph and on a wall, the saved cameras,
the case's settings. So the two sides joining each other's work end up alike.

**The case itself**: its name stays unless only the other side changed it. Its tasks are joined one
by one, and one reworded on both sides becomes two. Folders are joined, and one that still holds
something stays. The case notes are joined passage by passage, *both* keeping the two wordings one
after the other. The analyst's own files beside ``azimut/``, and a folder of ``azimut/`` this version
does not know, are compared file by file: changed on both sides is a question with *both* offered,
made apart is both kept. Horizon's bench and the README follow the later save.

**What stays on this computer** is never looked at: the Trash, the jobs, what undoes a merge, the
exports, the plugins' folders, the caches. What Azimut writes by itself after a save (a preview, a
country, a proposed relation) is nobody's work: it neither asks to be saved first nor makes a
question.

Several common saves (two people who each put the other's work in theirs) are first put together
themselves, so a question answered once is not asked again.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
from collections.abc import Iterable, Mapping
from contextlib import closing
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

from ... import layout
from ...sqlite_backend import SQLITE_SCHEMA, SqliteCase
from ...workspace import CASE_SCHEMA, _replace_with_retry, ensure_dir, write_text_atomic
from .. import bundles, workqueue
from . import applying, bringing, changes, history, keys, link, packing, places, saving, scan
from .changes import State
from .comparing import MINE, THEIRS, Joined, join, worked_on
from .format import Record, SavedFile, SaveError, Tree
from .link import Link
from .records import said_of_media
from .runs import Run
from .sides import MAX_RECORD, RECORDS, Blobs, Held, Side, read
from .stores import Store, Stored, open_store

if TYPE_CHECKING:
    from ...workspace import Case

#: How long the case's own background work is waited for before anything is compared.
PATIENCE = 60.0
#: How far back saves that crossed each other are put together. Past it the latest one serves.
DEPTH = 3

_PREPARED = "prepared.json"


class Outdated(SaveError):
    """What was prepared no longer is what the case and its place hold."""

    def __init__(self) -> None:
        super().__init__("the case changed since; look at what comes in again")


# -- which save both came from -----------------------------------------------------------------------


def meetings(
    records: Mapping[str, Record], held: Iterable[str], other: str, listing: Mapping[str, Stored]
) -> list[str]:
    """The latest saves both sides came from, the oldest first. More than one when each put the
    other's work in theirs. A save that cannot be read back whole gives way to the one before it."""
    shared = {
        save
        for save in history.ancestry(records, held) & history.ancestry(records, [other])
        if save in records
        and records[save].data.get("case_schema") == CASE_SCHEMA
        and bringing.said(records[save], listing)["readable"]
        and history.arrived(records[save], listing)
    }
    behind: set[str] = set()
    for save in shared:
        behind |= history.ancestry(records, records[save].parents)
    return sorted(shared - behind, key=lambda save: (records[save].at, save))


def _recipe(
    records: Mapping[str, Record], saves: list[str], listing: Mapping[str, Stored], depth: int = 0
) -> Any:
    """How the start is made: nothing, one save, or several put together, each pair from its own start."""
    if not saves:
        return None
    if len(saves) == 1 or depth >= DEPTH:
        return saves[-1]
    made: Any = saves[0]
    for at, save in enumerate(saves[1:], 1):
        begun = _recipe(records, meetings(records, saves[:at], save, listing), listing, depth + 1)
        made = [begun, made, save]
    return made


def _named(recipe: Any) -> set[str]:
    if recipe is None:
        return set()
    return {recipe} if isinstance(recipe, str) else set().union(*map(_named, recipe))


# -- what was fetched --------------------------------------------------------------------------------


@dataclass
class _Shelf:
    """The saves and the files a joining needs, kept beside the case until it has gone through."""

    case: "Case"

    @property
    def home(self) -> Path:
        return applying.home(self.case)

    def blob(self, sha: str) -> Path:
        return self.home / "blobs" / sha

    def tree(self, save: str) -> Tree:
        return Tree.load((self.home / "saves" / f"{save}.json").read_bytes())

    def database(self, save: str) -> Path:
        return self.home / "saves" / f"{save}.db"

    def has(self, save: str) -> bool:
        return self.database(save).is_file() and (self.home / "saves" / f"{save}.json").is_file()

    def keep(self, save: str, tree: Tree, database: Path) -> None:
        """A save whose database was checked. Both files whole, or neither counts (`has`)."""
        ensure_dir(self.home / "saves")
        write_text_atomic(self.home / "saves" / f"{save}.json", tree.dump().decode("utf-8"))
        part = self.home / "saves" / f"{save}.part"
        shutil.copyfile(database, part)
        _replace_with_retry(part, self.database(save))

    def side(self, save: str, blobs: Blobs) -> Side:
        """One of these saves, as `comparing` reads it."""
        tree = self.tree(save)
        files = {path: Held(one.sha256, one.size) for path, one in tree.files.items()}
        for held in files.values():
            if self.blob(held.sha).is_file():
                blobs.at(held.sha, self.blob(held.sha))
        database = self.database(save)
        with closing(changes.open_read(database)) as conn:
            version = int(conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()[0])
        if version < SQLITE_SCHEMA:
            now = self.home / "saves" / f"{save}.now"
            if not now.is_file():
                part = now.with_suffix(".part")
                shutil.copyfile(database, part)
                SqliteCase.open(part)
                _replace_with_retry(part, now)
            database = now
        return read(database, files, blobs)

    def start(self, recipe: Any, blobs: Blobs) -> Side:
        if recipe is None:
            return Side()
        if isinstance(recipe, str):
            return self.side(recipe, blobs)
        begun, one, other = (self.start(each, blobs) for each in recipe)
        return join(begun, one, other, blobs, later=THEIRS, virtual=True).side

    def prune(self, kept: set[str], shas: set[str]) -> None:
        """Drop what an earlier look fetched and this one does not need."""
        for path in (self.home / "saves").glob("*"):
            if path.stem not in kept:
                path.unlink(missing_ok=True)
        for path in (self.home / "blobs").glob("*"):
            if path.name not in shas:
                path.unlink(missing_ok=True)

    def prepared(self) -> dict[str, Any] | None:
        try:
            data = json.loads((self.home / _PREPARED).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None


def _check_database(path: Path, record: Record) -> None:
    """The checks an import does (`bundles._prepare_import_database`), before a row is read."""
    try:
        with closing(sqlite3.connect(path)) as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
            sound = (
                not bundles._foreign_objects(conn)
                and row is not None
                and int(row[0]) == record.data.get("db_schema")
                and conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                and conn.execute("PRAGMA foreign_key_check").fetchone() is None
            )
    except (sqlite3.DatabaseError, ValueError, TypeError) as exc:
        raise SaveError("the other save's database is damaged") from exc
    if not sound:
        raise SaveError("the other save's database is damaged")


# -- looking -----------------------------------------------------------------------------------------


@dataclass
class _Here:
    """The live case, read at one moment."""

    side: Side
    state: State
    stamped: dict[str, tuple[int, int]]


def _read_here(case: "Case", work: Path, blobs: Blobs, run: Run | None = None) -> _Here:
    stamped = applying.stamps(case)
    found = scan.snapshot(case, work, run.add if run is not None else None)
    for one in found.values():
        blobs.at(one.sha256, one.source)
    side = read(
        found[scan.DATABASE].source, {path: Held(one.sha256, one.size) for path, one in found.items()}, blobs
    )
    return _Here(side, saving.state_of(found), stamped)


def _said_of_media(database: Path) -> dict[str, Any]:
    """What each media's sidecar says of it, by the sidecar's path. The base's own sidecars are in
    their place, not here, but its database repeats them."""
    with closing(changes.open_read(database)) as conn:
        return {
            f"{layout.TOOL_DIR}/{layout.sidecar_rel(str(path))}": said_of_media(json.loads(item))
            for path, item in conn.execute("SELECT path, item_json FROM media_items")
        }


def _saved_first(case: "Case", held: Link, here: _Here, blobs: Blobs) -> None:
    """Refuse to touch work that is in no save yet: a mistake in a joining must always be undoable."""
    if len(held.parents) > 1:
        raise SaveError("this case was put together and not saved since; save it first")
    tree, database = link.base_tree(case, held), link.base_database(case, held)
    if tree is not None and database is not None:
        files = {path: Held(one.sha256, one.size) for path, one in tree.files.items()}
        if files[scan.MANIFEST].sha == here.state.files[scan.MANIFEST][0] and not worked_on(
            read(database, files, blobs),
            here.side,
            _said_of_media(database),
            _said_of_media(here.state.database),
        ):
            return
    raise SaveError("save your own work first, then bring in the other one's")


def _settle_work(case: "Case") -> None:
    """Let what runs in the background for this case end: a preview being made, a country looked up."""
    workqueue.wait_until_idle(PATIENCE)
    if case.list_jobs(state="running"):
        raise SaveError("Azimut is still working on this case in the background; try again once it is done")


def _check_tip(tip: Record, listing: Mapping[str, Stored]) -> None:
    bringing.check_readable(tip, listing)
    if tip.data["case_schema"] < CASE_SCHEMA:
        who = str(tip.data.get("by") or "") or "whoever made it"
        raise SaveError(
            f"the latest save was made with an older Azimut; {who} has to update Azimut and save again first"
        )


def _fetch(
    case: "Case",
    held: Link,
    key: bytes,
    store: Store,
    listing: Mapping[str, Stored],
    records: Mapping[str, Record],
    tip: Record,
    recipe: Any,
    here: _Here,
    work: Path,
    run: Run,
) -> None:
    """Bring beside the case the saves compared and every file it will need, checked."""
    shelf = _Shelf(case)
    has = {sha for sha, _ in here.state.files.values()}
    unpacker = packing.Unpacker(store, held.vault, key, work, run)
    try:
        run.step("opening")
        saves = [tip.id, *sorted(_named(recipe) - {tip.id})]
        trees = {}
        for save in saves:
            if shelf.has(save):
                trees[save] = shelf.tree(save)
                continue
            tree, database = (
                (link.base_tree(case, held), link.base_database(case, held))
                if save == held.base
                else (None, None)
            )
            if tree is None or database is None:
                tree, database = unpacker.tree(records[save]), work / "other.db"
                bringing.check_tree(tree)
                unpacker.write(tree.files[scan.DATABASE], database)
                _check_database(database, records[save])
            shelf.keep(save, tree, database)
            trees[save] = tree
        wanted: dict[str, SavedFile] = {}
        for save, tree in trees.items():
            for path, one in tree.files.items():
                # a start is only compared: the text of its records is all it takes
                needed = (
                    save == tip.id
                    or path == scan.MANIFEST
                    or (path.endswith(RECORDS) and one.size <= MAX_RECORD)
                )
                if needed and path != scan.DATABASE and one.sha256 not in has:
                    wanted[one.sha256] = one
        shelf.prune(set(trees), set(wanted))
        missing = [(sha, one) for sha, one in wanted.items() if not shelf.blob(sha).is_file()]
        total = sum(one.size for _, one in missing)
        usage = shutil.disk_usage(case.path)
        if usage.total and total + bundles.disk_reserve(usage.total) > usage.free:
            raise SaveError("there is not enough room left on this disk to bring this in")
        run.step("fetching", total)
        ensure_dir(shelf.home / "blobs")
        landed = work / "blobs"
        unpacker.all(missing, landed, run.add)
        for sha, _ in missing:
            applying.sync(landed / sha)
            _replace_with_retry(landed / sha, shelf.blob(sha))
    finally:
        unpacker.close()


def _news(records: Mapping[str, Record], tip: Record, held: Link) -> list[str]:
    """The small previews the other side's saves carry of what they brought."""
    out: list[str] = []
    for one in reversed(history.since(records, tip, held.parents)):
        shown = one.data.get("news")
        if isinstance(shown, list):
            out += [f"data:image/jpeg;base64,{image}" for image in shown if isinstance(image, str)]
    return out[: changes.MAX_PICTURES]


def _prepare(case: "Case", run: Run, *, alone: bool) -> tuple[dict[str, Any], Joined, dict[str, Any]]:
    """Fetch, compare, and keep what `apply` needs. ``alone`` is for a case that has nothing of its
    own to put beside what comes."""
    held = link.read(case)
    if held is None:
        raise SaveError("this case is not saved online")
    key = keys.read(held.vault)
    if key is None:
        raise SaveError("this computer does not hold this case's key any more; give its password again")
    _settle_work(case)
    work, shelf = link.work(case), _Shelf(case)
    store = open_store(held.place)
    try:
        run.step("reading")
        listing = store.listing(held.vault)
        held = saving.landed_late(case, held.place, key, store, listing) or held
        records = history.records(store, held.vault, key, listing, link.folder(case) / "records")
        tip = history.ahead(records, held.parents)
        if tip is None:
            raise SaveError("there is nothing new to bring in")
        _check_tip(tip, listing)
        blobs = Blobs()
        here = _read_here(case, work, blobs, run)
        _saved_first(case, held, here, blobs)
        starts = meetings(records, held.parents, tip.id, listing)
        behind = history.ancestry(records, [tip.id])
        if alone and starts != [held.base]:
            raise SaveError("you both saved since; look at what comes in first")
        recipe = held.base if starts == [held.base] else _recipe(records, starts, listing)
        _fetch(case, held, key, store, listing, records, tip, recipe, here, work, run)
    finally:
        store.close()
    run.step("opening")
    me, by = places.my_name(), str(tip.data.get("by") or "")
    own = records.get(held.base)
    prepared: dict[str, Any] = {
        "plan": uuid.uuid4().hex,
        "base": held.base,
        "theirs": tip.id,
        "at": tip.at,
        "by": by,
        "made_here": tip.data.get("device") == keys.device(),
        "recipe": recipe,
        "later": THEIRS if (tip.at, tip.id) > (held.base_at, held.base) else MINE,
        "who": "" if by == me else by,
        "me": me,
        "also": [save for save in held.parents if save not in behind],
        # a password changed there since is the one that locks the next saves, unless it changed here too
        "lock": tip.header.lock if own is not None and own.header.lock == held.lock else held.lock,
        "news": _news(records, tip, held),
    }
    joined = _join(shelf, prepared, here, blobs, {})
    said = _coming(case, here, joined, blobs, work)
    prepared["choices"] = {choice.id: choice.options for choice in joined.choices}
    prepared["pictures"] = {
        choice.id: {
            side: _where(case, held_, blobs, shelf.tree(tip.id)) for side, held_ in choice.pictures.items()
        }
        for choice in joined.choices
        if choice.pictures
    }
    since = records[max(starts, key=lambda save: records[save].at)].at if starts else None
    write_text_atomic(shelf.home / _PREPARED, json.dumps(prepared, ensure_ascii=False))
    return prepared, joined, {"since": since, "coming": {**said, "pictures": prepared["news"]}}


def _join(
    shelf: _Shelf, prepared: dict[str, Any], here: _Here, blobs: Blobs, answers: Mapping[str, str]
) -> Joined:
    theirs = shelf.side(prepared["theirs"], blobs)
    start = shelf.start(prepared["recipe"], blobs)
    joined = join(
        start,
        here.side,
        theirs,
        blobs,
        later=prepared["later"],
        answers=answers,
        who=prepared["who"],
        me=prepared["me"],
    )
    name, given = here.side.manifest.get("name"), joined.side.manifest.get("name")
    if given != name and shelf.case.name_taken(str(given), exclude_id=shelf.case.id):
        joined.side.manifest = {**joined.side.manifest, "name": name}  # another case here goes by theirs
    return joined


def _coming(case: "Case", here: _Here, joined: Joined, blobs: Blobs, work: Path) -> dict[str, Any]:
    """What the case gains, said by the function that says what a save holds. The joined database is
    written and checked for it, so a joining that could not land is refused before any question."""
    after = work / "joined"
    applying.write_database(after, here.side, joined.side, blobs, source=here.state.database)
    files = {path: (held.sha, held.size) for path, held in joined.side.files().items()}
    if joined.side.manifest != here.side.manifest:
        files[scan.MANIFEST] = ("", 0)
    else:
        files[scan.MANIFEST] = here.state.files[scan.MANIFEST]
    return changes.between(here.state, State(database=after, files=files)).said()


def _where(case: "Case", held: Held, blobs: Blobs, tree: Tree) -> dict[str, str]:
    """Where a picture shown in a question stands, and the kind its name says it is."""
    source = blobs.path(held.sha)
    if source is not None and source.is_relative_to(case.path) and source.parent.name != "blobs":
        rel = source.relative_to(case.path).as_posix()
        return {"file": rel, "suffix": PurePosixPath(rel).suffix.lower()}
    named = next((path for path, one in tree.files.items() if one.sha256 == held.sha), "")
    return {"blob": held.sha, "suffix": PurePosixPath(named).suffix.lower()}


def prepare(case: "Case", run: Run) -> dict[str, Any]:
    """What comes in, what had to be renamed for it and what is to be chosen. Nothing is changed."""
    try:
        prepared, joined, said = _prepare(case, run, alone=False)
    finally:
        shutil.rmtree(link.folder(case) / "work", ignore_errors=True)
    return {
        "plan": prepared["plan"],
        "by": prepared["by"],
        **said,
        "renamed": joined.renamed,
        "choices": [choice.said() for choice in joined.choices],
    }


def get(case: "Case", run: Run) -> dict[str, Any]:
    """Bring in what the other side saved, where only they worked since."""
    try:
        prepared, joined, _ = _prepare(case, run, alone=True)
        if joined.choices:
            raise SaveError("something changed here as well; look at what comes in first")
        return _apply(case, run, prepared, {})
    finally:
        shutil.rmtree(link.folder(case) / "work", ignore_errors=True)


# -- writing -----------------------------------------------------------------------------------------


def apply(case: "Case", run: Run, plan: str, answers: Mapping[str, str]) -> dict[str, Any]:
    """Write what `prepare` showed, with the analyst's answers."""
    prepared = _Shelf(case).prepared()
    if prepared is None or prepared.get("plan") != plan:
        raise Outdated()
    asked = prepared["choices"]
    if missing := [ident for ident in asked if answers.get(ident) not in asked[ident]]:
        raise SaveError(
            "one thing is left to choose"
            if len(missing) == 1
            else f"{len(missing)} things are left to choose"
        )
    try:
        return _apply(case, run, prepared, {ident: answers[ident] for ident in asked})
    finally:
        shutil.rmtree(link.folder(case) / "work", ignore_errors=True)


def _apply(case: "Case", run: Run, prepared: dict[str, Any], answers: Mapping[str, str]) -> dict[str, Any]:
    _settle_work(case)
    run.step("applying")
    shelf, work = _Shelf(case), link.work(case)
    with case.lock:
        held = link.read(case)
        if held is None or held.base != prepared["base"] or not shelf.has(prepared["theirs"]):
            raise Outdated()
        blobs = Blobs()
        here = _read_here(case, work, blobs)
        try:
            _saved_first(case, held, here, blobs)
        except SaveError as exc:
            raise SaveError(
                "the case changed since; save your work, then look at what comes in again"
            ) from exc
        joined = _join(shelf, prepared, here, blobs, answers)
        if any(choice.id not in answers for choice in joined.choices):
            raise Outdated()
        said = _coming(case, here, joined, blobs, work)
        run.check()
        applying.write_plan(
            case,
            here.side,
            joined.side,
            blobs,
            stamped=here.stamped,
            before=here.state.database,
            after=work / "joined",
            tree=shelf.tree(prepared["theirs"]),
            database=shelf.database(prepared["theirs"]),
            base=replace(
                held,
                base=prepared["theirs"],
                base_at=prepared["at"],
                base_by=prepared["by"],
                base_mine=prepared["made_here"],
                also=tuple(prepared["also"]),
                lock=prepared["lock"],
            ),
        )
        applying.apply(case)
        # hashed when they were fetched or a moment ago
        scan.seed(case, {path: one.sha for path, one in joined.side.files().items()})
    applying.settled(case)
    return {"applied": True, "changes": {**said, "pictures": prepared["news"]}}


def picture(case: "Case", plan: str, choice: str, side: str) -> tuple[Path, str]:
    """The file of a picture a question shows, and its suffix."""
    prepared = _Shelf(case).prepared()
    if prepared is None or prepared.get("plan") != plan:
        raise Outdated()
    found = prepared["pictures"].get(choice, {}).get(side)
    if found is None:
        raise SaveError("that question shows no picture")
    path = _Shelf(case).blob(found["blob"]) if "blob" in found else case.path / PurePosixPath(found["file"])
    if not path.is_file():
        raise Outdated()
    return path, str(found["suffix"])
