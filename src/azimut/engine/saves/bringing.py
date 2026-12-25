"""The saves of a place, and one of them brought back as a case.

A case brought back is always a new case beside the others: nothing here writes into one that is
already on this computer. It follows its saves from then on, unless this computer already has a case
that does or an older save was asked for; then it is a plain copy.

Every file is checked against the save's own list before the case appears, the way an import checks
a bundle, and the database goes through the import's own checks (`bundles.land`). Nothing is left
out: only somebody with the case's password can have written a save.
"""

from __future__ import annotations

import json
import shutil
import threading
import uuid
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from ... import config, layout
from ...sqlite_backend import SQLITE_SCHEMA
from ...workspace import CASE_SCHEMA, Case, CaseError
from .. import bundles
from . import format as fmt
from . import history, keys, link, packing, scan
from .format import NewerSave, Record, SaveError, Tree, WrongPassword
from .link import Link
from .runs import Run
from .stores import Place, Stored, open_store


@dataclass
class Vault:
    """A vault opened with its password, until the analyst brings a save back or leaves."""

    place: Place
    key: bytes
    lock: dict[str, Any]
    records: dict[str, Record]
    listing: Mapping[str, Stored]


_opened: OrderedDict[str, Vault] = OrderedDict()
_turn = threading.Lock()


def followed(vault: str) -> list[str]:
    """The cases on this computer that follow a vault."""
    out = []
    for row in Case.list_all():
        try:
            held = link.read(Case.locate(row["id"]))
        except CaseError:
            continue
        if held is not None and held.vault == vault:
            out.append(str(row["id"]))
    return out


def look(place: Place) -> list[dict[str, Any]]:
    """The cases saved in a place, the latest first. One whose key this computer holds says its
    name; another says only how many saves it has and when the last one landed."""
    store = open_store(place)
    try:
        out = []
        for vault, listing in store.vaults().items():
            saves = history.record_ids(listing)
            if not saves:
                continue
            last = max(listing[fmt.save_name(save)].at for save in saves)
            row: dict[str, Any] = {"vault": vault, "saves": len(saves), "last_at": last, "known": False,
                                   "name": "", "by": "", "cases": followed(vault)}
            key = keys.read(vault)
            if key is not None:
                # The one that landed last, by the place's clock: only `unlock` reads them all. Two
                # that landed in one second are both read, and what each came from tells them apart.
                newest = {name: one for save in saves if (one := listing[name := fmt.save_name(save)]).at == last}
                records = history.records(store, vault, key, newest)
                if records:
                    record = history.latest_first(records)[0]
                    row.update(known=True, name=_name(record), by=str(record.data.get("by") or ""), last_at=record.at)
            out.append(row)
        return sorted(out, key=lambda row: str(row["last_at"]), reverse=True)
    finally:
        store.close()


def _name(record: Record) -> str:
    name = record.data.get("case_name")
    return name.strip()[: fmt.MAX_NAME] if isinstance(name, str) and name.strip() else "Case"


def unlock(place: Place, vault: str, password: str | None) -> dict[str, Any]:
    """Open a vault with its password, or with the key this computer holds when none is given."""
    store = open_store(place)
    try:
        listing = store.listing(vault)
        read = history.raw_records(store, vault, listing)
        raws = list(read.values())
        if not raws:
            raise SaveError("there is no save of this case here any more")
        headers = sorted((fmt.read_header(raw) for raw in raws if _readable_header(raw)), key=lambda one: one.at,
                         reverse=True)
        if not headers:
            raise _newest_refusal(raws)
        key = keys.read(vault) if not password else None
        if key is None:
            key = _open_locks(headers, password or "", vault)
        records = {}
        for raw in raws:
            try:
                record = fmt.open_record(raw, key)
            except SaveError:
                continue
            if record.header.vault == vault:
                records[record.id] = record
        if not records:
            raise WrongPassword()
        with _turn:
            # the lock of a save this key opened: a file put there by somebody else has its own say
            lock = history.latest_first(records)[0].header.lock
            _opened[vault] = Vault(place=place, key=key, lock=lock, records=records, listing=listing)
            _opened.move_to_end(vault)
            while len(_opened) > 8:
                _opened.popitem(last=False)
        said_ = describe(records, listing)
        said_["saves"] = [*newer_said(read, listing), *said_["saves"]]
        return said_
    finally:
        store.close()


def _readable_header(raw: bytes) -> bool:
    try:
        fmt.read_header(raw)
    except SaveError:
        return False
    return True


def _newest_refusal(raws: list[bytes]) -> SaveError:
    refusal = SaveError("the saves of this case cannot be read")
    for raw in raws:
        try:
            fmt.read_header(raw)
        except NewerSave as exc:
            return exc
        except SaveError as exc:
            refusal = exc
    return refusal


def _open_locks(headers: list[fmt.Header], password: str, vault: str) -> bytes:
    """Try the password on each different lock: one changed since still opens with either."""
    tried: set[str] = set()
    for header in headers:
        mark = str(header.lock.get("locked"))
        if mark in tried or len(tried) >= 8:
            continue
        tried.add(mark)
        try:
            return fmt.unlock_key(header.lock, password, vault)
        except WrongPassword:
            continue
    raise WrongPassword()


def said(record: Record, listing: Mapping[str, Stored]) -> dict[str, Any]:
    """One save as a list shows it."""
    data = record.data
    changes = data.get("changes")
    return {
        "id": record.id, "at": record.at, "by": str(data.get("by") or ""), "mine": data.get("device") == keys.device(),
        "azimut": record.header.azimut, "readable": fmt.readable(record, db_schema=SQLITE_SCHEMA, case_schema=CASE_SCHEMA),
        "arrived": history.arrived(record, listing), "parents": record.parents,
        "contents": data.get("contents") if isinstance(data.get("contents"), dict) else {},
        "changes": changes if isinstance(changes, dict) else None,
        "files": data.get("files") or 0, "size": data.get("size") or 0, "sent": data.get("sent") or 0,
    }


def newer_said(raws: Mapping[str, bytes], listing: Mapping[str, Stored]) -> list[dict[str, Any]]:
    """The saves only a newer Azimut reads, as `said` shows the others, the latest first: whoever
    follows the case has to be told there is one, and which Azimut opens it."""
    found: list[dict[str, Any]] = [{
        "id": save, "at": listing[fmt.save_name(save)].at, "by": "", "mine": False, "azimut": version,
        "readable": False, "arrived": True, "parents": [], "contents": {}, "changes": None,
        "files": 0, "size": 0, "sent": 0,
    } for save, version in history.newer(raws).items()]
    return sorted(found, key=lambda one: str(one["at"]), reverse=True)


def describe(records: Mapping[str, Record], listing: Mapping[str, Stored]) -> dict[str, Any]:
    ordered = history.latest_first(records)
    latest = ordered[0]
    cover = latest.data.get("cover")
    return {"name": _name(latest), "cover": [f"data:image/jpeg;base64,{one}" for one in cover
                                             if isinstance(one, str)] if isinstance(cover, list) else [],
            "saves": [said(record, listing) for record in ordered]}


def opened(vault: str) -> Vault:
    with _turn:
        found = _opened.get(vault)
    if found is None:
        raise SaveError("give this case's password again")
    return found


def pictures(vault: str, save: str) -> list[str]:
    """The small previews of what one save brought, or of the whole case for one that brought it whole."""
    record = opened(vault).records.get(save)
    if record is None:
        return []  # one only a newer Azimut reads
    data = record.data
    shown = data.get("news" if data.get("changes") else "cover")
    return [f"data:image/jpeg;base64,{one}" for one in shown if isinstance(one, str)] if isinstance(shown, list) else []


def check_tree(tree: Tree) -> None:
    """Refuse a file list that names something a case does not hold, or that this computer cannot."""
    scan.check_names(tree.files)
    for path in tree.files:
        parts = PurePosixPath(path).parts
        inside = len(parts) > 1 and parts[0] == layout.TOOL_DIR
        if (inside and not scan.travels("/".join(parts[1:]))) or (not inside and layout.is_tool_dir(parts[0])):
            raise SaveError("this save's file list is damaged")
    if scan.MANIFEST not in tree.files or scan.DATABASE not in tree.files:
        raise SaveError("this save does not hold a complete case")


def check_readable(record: Record, listing: Mapping[str, Stored]) -> None:
    if not fmt.readable(record, db_schema=SQLITE_SCHEMA, case_schema=CASE_SCHEMA):
        raise NewerSave(record.header.azimut)
    if not history.arrived(record, listing):
        raise SaveError("this save has not finished arriving; let the drive catch up, then try again")


def bring(run: Run, vault: str, save: str, *, name: str = "", follow: bool = True) -> dict[str, Any]:
    """Bring one save back as a new case. ``name`` names it, else the case's own name does."""
    held = opened(vault)
    record = held.records.get(save)
    if record is None:
        raise SaveError("that save is not there any more")
    check_readable(record, held.listing)
    latest = not history.since(held.records, history.tips(held.records)[0], [save])
    follow = follow and latest and not followed(vault)

    case = bundles.create_import_case(name or _name(record), as_is=True)
    with bundles._secret_lock:  # keeps the startup sweep off this shell while it is built
        bundles._building[case.id] = {}
    staging = case.path.with_name(f"{case.id}.incoming")
    old = case.path.with_name(f"{case.id}.import-shell-{uuid.uuid4().hex}")
    store = open_store(held.place)
    unpacker: packing.Unpacker | None = None
    landed: Case | None = None
    try:
        staging.mkdir()
        layout.mark_import_scaffold(staging)
        work = staging / ".fetch"
        work.mkdir()
        unpacker = packing.Unpacker(store, vault, held.key, work, run)
        run.step("opening")
        tree = unpacker.tree(record)
        check_tree(tree)
        total = sum(one.size for one in tree.files.values())
        usage = shutil.disk_usage(config.cases_dir())
        if usage.total and total + bundles.disk_reserve(usage.total) > usage.free:
            raise SaveError("there is not enough room left on this disk to bring the case back")
        run.step("fetching", total)
        unpacker.all(tree.files.items(), staging, run.add)
        unpacker.close()
        shutil.rmtree(work)
        kept = config.internal_dir() / f".save-{uuid.uuid4().hex}.db"
        shutil.copyfile(staging / scan.DATABASE, kept)
        try:
            run.step("opening")
            said = json.loads((staging / scan.MANIFEST).read_text(encoding="utf-8"))
            if (mark := scan.mark(kept)) is not None:
                (staging / scan.MANIFEST).write_text(json.dumps({**said, scan.MARK: mark}), encoding="utf-8")
            landed = bundles.land(case, staging, old, name=str(case.read().get("name")), origin_case_id="",
                                  declared_schema=int(record.data["db_schema"]), received=False)
            scan.seed(landed, {path: one.sha256 for path, one in tree.files.items()
                               if path not in (scan.MANIFEST, scan.DATABASE)})
            if follow:
                keys.keep(vault, held.key)
                here = str(landed.read().get("name"))
                link.stand_on(landed, Link(
                    vault=vault, place=held.place, lock=held.lock, base=record.id, base_at=record.at,
                    base_by=str(record.data.get("by") or ""), base_mine=record.data.get("device") == keys.device(),
                    named=(str(said.get("name")), here) if said.get("name") != here else None,
                ), tree, kept)
        finally:
            kept.unlink(missing_ok=True)
        return {"case_id": landed.id, "name": str(landed.read().get("name")), "files": len(tree.files),
                "follows": follow}
    except BaseException:
        if unpacker is not None:
            unpacker.close()
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(old, ignore_errors=True)
        if landed is None:  # once it has landed the case is whole, whatever came after
            shutil.rmtree(case.path, ignore_errors=True)
        raise
    finally:
        store.close()
        with bundles._secret_lock:
            bundles._building.pop(case.id, None)
