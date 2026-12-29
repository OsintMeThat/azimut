"""One save of a case: what is new sealed and sent, then the record that names everything.

The record goes last. Until it is there the save does not exist for anybody, so a cut in the middle
leaves the place as it was, and `packing.Sent` lets the next press send only the rest. The case is
never locked while files go: a file written meanwhile is saved as it was read, and counts as changed
at the next look only if it moved again.
"""

from __future__ import annotations

import base64
import io
import shutil
import time
from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from PIL import Image

from ... import __version__
from ...sqlite_backend import SQLITE_SCHEMA
from ...workspace import CASE_SCHEMA, _now, ensure_dir
from .. import enrich, proposals
from . import changes as change_engine
from . import format as fmt
from . import history, keys, link, packing, scan
from .changes import Changes, State
from .format import SavedFile, SaveError, Tree
from .link import Link
from .runs import Run
from .stores import Place, Store, Stored, open_store

if TYPE_CHECKING:
    from ...workspace import Case

#: Seconds a save waits for what filing a picture starts, so its facts go with it.
FILING = 10.0
#: What an interrupted save had sent, in the case's own place and on its way to another.
SENT, SHARED = "sent.json", "share.json"
COVER_PICTURES = 5
COVER_SIDE = 240


def state_of(files: dict[str, scan.Found]) -> State:
    return State(database=files[scan.DATABASE].source, files={path: (one.sha256, one.size) for path, one in files.items()})


def base_state(case: "Case", held: Link) -> State | None:
    """The save the case stands on, as `changes.between` reads it."""
    tree, database = link.base_tree(case, held), link.base_database(case, held)
    if tree is None or database is None:
        return None
    return State(database=database, files={path: (one.sha256, one.size) for path, one in tree.files.items()})


def unsaved(case: "Case", held: Link) -> Changes | None:
    """What changed here since the save the case stands on, read from this computer alone. None when
    that save's own list was lost, so everything is to be compared by the next one."""
    before = base_state(case, held)
    if before is None:
        return None
    found = scan.files(case)
    now = {path: (one.sha256, one.size) for path, one in found.items()}
    said = scan.manifest(case)
    now[scan.MANIFEST] = (packing.sha(said), len(said))
    return change_engine.between(before, State(database=case.db_path, files=now))


def cover(case: "Case", thumbs: list[str] | None = None) -> list[str]:
    """A few small previews: of the case, so it can be told from another once its password is
    given, or of ``thumbs``, what a save brings, for whoever shares the case."""
    if thumbs is None:
        thumbs = [str(item["thumbnail"]) for item in reversed(case.list_media_items()) if item.get("thumbnail")]
    out: list[str] = []
    for thumb in thumbs:
        if len(out) == COVER_PICTURES:
            break
        try:
            with Image.open(case.resolve_inside(thumb)) as image:
                small = image.convert("RGB")
                small.thumbnail((COVER_SIDE, COVER_SIDE))
                kept = io.BytesIO()
                small.save(kept, "JPEG", quality=70)
        except Exception:  # a preview is never a reason to refuse a save
            continue
        out.append(base64.b64encode(kept.getvalue()).decode("ascii"))
    return out


def _filed(case: "Case", run: Run) -> None:
    """Wait a little for what is being read in the files just added."""
    until = time.monotonic() + FILING
    while time.monotonic() < until and any(
            case.list_jobs(kind=kind, state=state) for kind in (enrich.ENRICH_KIND, proposals.KIND)
            for state in ("queued", "running")):
        run.check()
        time.sleep(0.1)


def save(case: "Case", run: Run, *, place: Place | None = None, password: str | None = None,
         by: str = "", anew: bool = False) -> dict[str, Any]:
    """Save a case. The first time names the ``place`` and the ``password``; later ones follow the
    case's own link. ``anew`` shares a case that has one: it goes whole to ``place`` under a key of
    its own, so its password opens none of the saves made so far, and the case follows it from there.
    Until that save is whole the case stands where it stood."""
    held = None if anew else link.read(case)
    work = link.work(case)
    if held is not None:
        vault, where, lock = held.vault, held.place, held.lock
        found = keys.read(vault)
        if found is None:
            raise SaveError("this computer does not hold this case's key any more; give its password again")
        key = found
    else:
        if place is None:
            raise SaveError("choose where to save first")
        vault, key, lock = _start(case, password or "", place, SHARED if anew else SENT)
        where = place
    store = open_store(where, writing=True)
    sent = packing.Sent(link.folder(case) / (SHARED if anew else SENT), vault, where)
    packer: packing.Packer | None = None
    try:
        run.step("reading")
        listing = store.listing(vault)
        late = landed_late(case, where, key, store, listing)
        if late is not None:
            held = replace(late, lock=lock)
            link.write(case, held)
        _filed(case, run)
        files = scan.snapshot(case, work, run.add)
        before = base_state(case, held) if held is not None else None
        changed = change_engine.between(before, state_of(files)) if before is not None else None
        # one that arrived unheard is locked with the password typed then: another one now needs its record
        relock = late is not None and password is not None and not _opens(late.lock, password, vault)
        if held is not None and changed is not None and not changed and len(held.parents) == 1 and not relock:
            if late is None:
                raise SaveError("everything is saved already")
            sent.path.unlink(missing_ok=True)
            return {"save": late.base, "at": late.base_at, "files": len(files), "expected": len(files), "sent": 0,
                    "size": sum(one.size for one in files.values())}

        known = _known(case, held, sent, listing)
        fresh = {path: one for path, one in files.items() if one.sha256 not in known}
        weight = {one.sha256: one.size for one in fresh.values()}
        run.step("sending", sum(weight.values()))
        packer = packing.Packer(store, vault, key, work, run, sent)
        tree = Tree()
        for path, one in files.items():
            saved: SavedFile | None = known.get(one.sha256)
            if saved is None:
                saved = packer.add(one.source, path)
                if saved is None:
                    continue  # gone since it was listed
                # by what was read, never by what was listed: it may have changed in between
                known[saved.sha256] = saved
            tree.files[path] = saved
        packer.finish()

        tree.packs = _packs(tree, listing, packer.packs)
        listed = packer.add_bytes(tree.dump())
        packer.finish()
        record_id, at, named = fmt.new_save(), _now(), scan.named(case)
        database = files[scan.DATABASE].source
        things = [[kind, ident, how] for (kind, ident), how in changed.things.items()] if changed is not None else []
        data = {
            "case_name": str((named or [case.read().get("name")])[0] or case.id)[: fmt.MAX_NAME],
            "by": by, "device": keys.device(),
            "parents": held.parents if held is not None else [],
            "db_schema": SQLITE_SCHEMA, "case_schema": CASE_SCHEMA,
            "contents": change_engine.contents(database),
            "changes": {**changed.said(), "pictures": []} if changed is not None else None,
            "things": things[: change_engine.MAX_THINGS],
            "size": sum(one.size for one in tree.files.values()), "files": len(tree.files), "sent": packer.bytes,
            "cover": cover(case), "news": cover(case, changed.pictures) if changed is not None else [],
            "packs": {**tree.packs, **{s.pack: packer.packs[s.pack] for s in listed.at}},
            "tree": {"size": listed.size, "sha256": listed.sha256, "at": [[s.pack, s.offset, s.length] for s in listed.at]},
        }
        header = fmt.Header(vault=vault, save=record_id, at=at, azimut=__version__, lock=lock)
        record = work / fmt.save_name(record_id)
        record.write_bytes(fmt.seal_record(key, header, data))

        run.step("checking")
        opened = fmt.open_record(record.read_bytes(), key)
        # kept before the record goes: it may arrive though nobody hears of it (`landed_late`)
        made = Link(vault=vault, place=where, lock=lock, base=record_id, base_at=at, base_by=by, base_mine=True,
                    watch=held.watch if held is not None else False, named=named)
        link.expect(case, made, tree, database)
        store.put(vault, record.name, record)
        listing = store.listing(vault)
        if record.name not in listing or not history.arrived(opened, listing):
            raise SaveError("the save did not reach its place whole; press Save again")

        cache = link.folder(case) / "records"
        ensure_dir(cache)
        shutil.copyfile(record, cache / record.name)
        link.settle(case, made)
        sent.path.unlink(missing_ok=True)
        return {"save": record_id, "at": at, "files": len(tree.files), "expected": len(files),
                "sent": packer.bytes, "size": data["size"]}
    finally:
        if packer is not None:
            packer.abandon()
        store.close()
        shutil.rmtree(work, ignore_errors=True)


def landed_late(case: "Case", place: Place, key: bytes, store: Store, listing: Mapping[str, Stored]) -> Link | None:
    """Stand on a save of this case that reached its place though Azimut did not hear of it: the
    network went down on its answer, or the computer did. None when there is no such save."""
    late = link.expected(case, place)
    if late is None or fmt.save_name(late.base) not in listing:
        return None
    try:
        record = fmt.open_record(history.raw_record(store, late.vault, late.base), key)
    except SaveError:
        return None
    if not history.arrived(record, listing):
        return None
    link.settle(case, late)
    return late


def _start(case: "Case", password: str, place: Place, cut: str) -> tuple[str, bytes, dict[str, Any]]:
    """The vault and the key of a case saved for the first time in ``place``: those of a save there
    that was cut, kept in ``cut``, so what it sent serves, under the password typed now."""
    sent = link.folder(case) / cut
    vault = packing.sent_vault(sent, place)
    key = keys.read(vault) if vault else None
    if not vault or key is None:
        vault, key = fmt.new_vault(), fmt.new_key()
    lock = fmt.lock_key(key, password, vault)
    keys.keep(vault, key)
    return vault, key, lock


def _opens(lock: dict[str, Any], password: str, vault: str) -> bool:
    try:
        fmt.unlock_key(lock, password, vault)
    except SaveError:
        return False
    return True


def _known(case: "Case", held: Link | None, sent: packing.Sent, listing: Mapping[str, Stored]) -> dict[str, SavedFile]:
    """The files already in the place, by hash. A pack that is not there whole any more counts for
    nothing, so what it held is sent again."""
    out: dict[str, SavedFile] = {}
    tree = link.base_tree(case, held) if held is not None else None
    sources = [(tree.files.values(), tree.packs)] if tree is not None else []
    sources.append((sent.files.values(), sent.packs))
    for files, packs in sources:
        whole = {pack for pack, size in packs.items()
                 if (found := listing.get(fmt.pack_name(pack))) is not None and found.size == size}
        for one in files:
            if all(stretch.pack in whole for stretch in one.at):
                out[one.sha256] = one
    return out


def _packs(tree: Tree, listing: Mapping[str, Stored], made: dict[str, int]) -> dict[str, int]:
    used = {stretch.pack for one in tree.files.values() for stretch in one.at}
    return {pack: made[pack] if pack in made else listing[fmt.pack_name(pack)].size for pack in used}


def change_password(case: "Case", password: str) -> None:
    """Lock the next saves with another password. The ones already made keep theirs, and the key
    this computer holds is what allows it without the old one."""
    held = link.read(case)
    key = keys.read(held.vault) if held is not None else None
    if held is None or key is None:
        raise SaveError("this case is not saved from this computer")
    link.change(case, lock=fmt.lock_key(key, password, held.vault))

