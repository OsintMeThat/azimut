"""Which save came from which, and what somebody else saved since.

Each record names the saves it was made from (`parents`), so a vault's saves are a small graph and
no file has to say which one is the latest: two people saving at once leave two tips, and a save
that puts them together names both.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ...workspace import ensure_dir
from . import format as fmt
from .format import NewerSave, Record, SaveError
from .stores import Store, Stored

logger = logging.getLogger(__name__)

#: How many records are read at once: each is small, and a long history is two requests a save.
AT_ONCE = 6


def record_ids(listing: Mapping[str, Stored]) -> list[str]:
    return [name[: -len(fmt.SAVE_SUFFIX)] for name in listing if name.endswith(fmt.SAVE_SUFFIX)]


def raw_record(store: Store, vault: str, save: str, cache: Path | None = None) -> bytes:
    """A record as it stands in the place, kept beside the case once read: it never changes."""
    kept = cache / fmt.save_name(save) if cache is not None else None
    if kept is not None:
        try:
            return kept.read_bytes()
        except OSError:
            pass
    raw = store.read(vault, fmt.save_name(save), fmt.MAX_RECORD)
    try:
        if fmt.read_header(raw).save != save:
            raise SaveError("a save in this place is not the one its name says")
    except NewerSave:
        return raw  # whoever opens it says which Azimut to update to
    if kept is not None:
        ensure_dir(kept.parent)
        kept.write_bytes(raw)
    return raw


def raw_records(store: Store, vault: str, listing: Mapping[str, Stored],
                cache: Path | None = None) -> dict[str, bytes]:
    """Every record of a vault that can be read, by save."""
    def one(save: str) -> bytes | None:
        try:
            return raw_record(store, vault, save, cache)
        except SaveError as exc:
            logger.info("a save could not be read: %s", exc)
            return None

    saves = record_ids(listing)
    with ThreadPoolExecutor(AT_ONCE, thread_name_prefix="saves-read") as pool:
        return {save: raw for save, raw in zip(saves, pool.map(one, saves), strict=True) if raw is not None}


def records(store: Store, vault: str, key: bytes, listing: Mapping[str, Stored],
            cache: Path | None = None) -> dict[str, Record]:
    """Every save of a vault this key opens."""
    return opened(raw_records(store, vault, listing, cache), vault, key, cache)


def newer(raws: Mapping[str, bytes]) -> dict[str, str]:
    """The saves made with an Azimut whose saves this one cannot read, and which Azimut that is."""
    out: dict[str, str] = {}
    for save, raw in raws.items():
        try:
            fmt.read_header(raw)
        except NewerSave as exc:
            out[save] = exc.version
        except SaveError:
            continue
    return out


def opened(raws: Mapping[str, bytes], vault: str, key: bytes, cache: Path | None = None) -> dict[str, Record]:
    """Those this key opens. One that is damaged, half there or from a newer Azimut is left out here
    and never hides the others; `newer` says when one asks for an update."""
    out: dict[str, Record] = {}
    for save, raw in raws.items():
        try:
            record = fmt.open_record(raw, key)
        except SaveError as exc:
            # A copy cut while it was being synced is read again next time.
            if cache is not None:
                (cache / fmt.save_name(save)).unlink(missing_ok=True)
            logger.info("a save could not be read: %s", exc)
            continue
        if record.header.vault == vault:
            out[save] = record
    return out


def arrived(record: Record, listing: Mapping[str, Stored]) -> bool:
    """Whether every file the save needs is in the place, whole. A drive's own app may send the
    record before the rest."""
    return all((found := listing.get(fmt.pack_name(pack))) is not None and found.size == size
               for pack, size in record.packs.items())


def ancestry(records_: Mapping[str, Record], start: Iterable[str]) -> set[str]:
    """``start`` and every save they came from."""
    seen: set[str] = set()
    queue = list(start)
    while queue:
        save = queue.pop()
        if save in seen:
            continue
        seen.add(save)
        if save in records_:
            queue += records_[save].parents
    return seen


def latest_first(records_: Mapping[str, Record]) -> list[Record]:
    """Every save, the latest first by its time, and none before one made from it: two computers'
    clocks may differ, and two saves may share a second."""
    def when(record: Record) -> tuple[str, int]:
        behind = ancestry(records_, [record.id]) & set(records_)
        return max(records_[save].at for save in behind), len(behind)

    return sorted(records_.values(), key=when, reverse=True)


def tips(records_: Mapping[str, Record]) -> list[Record]:
    """The saves nothing came from yet, the latest first."""
    behind: set[str] = set()
    for record in records_.values():
        behind.update(record.parents)
    return sorted((one for one in records_.values() if one.id not in behind), key=lambda one: one.at, reverse=True)


def ahead(records_: Mapping[str, Record], held: Iterable[str]) -> Record | None:
    """The latest save that a case holding ``held`` does not hold yet, or None when it holds them all."""
    known = ancestry(records_, held)
    return next((tip for tip in tips(records_) if tip.id not in known), None)


def since(records_: Mapping[str, Record], tip: Record, held: Iterable[str]) -> list[Record]:
    """The saves between what a case holds and ``tip``, the oldest first."""
    known = ancestry(records_, held)
    missing = ancestry(records_, [tip.id]) - known
    return sorted((records_[save] for save in missing if save in records_), key=lambda one: one.at)

