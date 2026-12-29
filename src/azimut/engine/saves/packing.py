"""Files into packs, and back.

`Packer` seals files one after the other into packs in a work folder and hands each full pack to
the store, so a case of any size needs a pack's worth of free disk. `Unpacker` writes files back
from their stretches and checks each against the size and the hash its file list gives.
"""

from __future__ import annotations

import hashlib
import json
import zlib
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from ...workspace import write_text_atomic
from .. import bundles
from . import format as fmt
from .format import SavedFile, SaveError, Stretch, Tree
from .runs import Run
from .stores import Place, Store

#: Files that deflating makes no smaller.
_PRECOMPRESSED = bundles._PRECOMPRESSED


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sent_vault(path: Path, place: Place) -> str:
    """The vault an interrupted save was filling in ``place``, "" when there is none. One on its way
    to another place is left alone: its password may be known there, and it would open this one."""
    try:
        said = json.loads(path.read_text(encoding="utf-8"))
        vault, where = said.get("vault"), said.get("place")
    except (OSError, ValueError, AttributeError):
        return ""
    return vault if isinstance(vault, str) and fmt.VAULT_ID.match(vault) and where == place.said() else ""


class Sent:
    """What an interrupted save had already sent, kept until one goes through: the next press
    sends the rest."""

    def __init__(self, path: Path, vault: str, place: Place) -> None:
        self.path, self.vault, self.place = path, vault, place
        self.files: dict[str, SavedFile] = {}
        self.packs: dict[str, int] = {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("vault") == vault:
                tree = Tree.load(json.dumps(data["tree"]).encode("utf-8"))
                self.packs = tree.packs
                self.files = {one.sha256: one for one in tree.files.values()}
        except (OSError, ValueError, KeyError, AttributeError, SaveError):
            pass

    def keep(self) -> None:
        # only what stands whole in packs already sent
        whole = {name: one for name, one in self.files.items() if all(s.pack in self.packs for s in one.at)}
        tree = json.loads(Tree(files=whole, packs=self.packs).dump())
        write_text_atomic(self.path, json.dumps({"vault": self.vault, "place": self.place.said(), "tree": tree}))


class Packer:
    def __init__(self, store: Store, vault: str, key: bytes, work: Path, run: Run, sent: Sent) -> None:
        self.store, self.vault, self.key, self.work, self.run, self.sent = store, vault, key, work, run, sent
        self.packs: dict[str, int] = {}
        self.bytes = 0
        self._pack: fmt.PackWriter | None = None
        self._weight = 0  # bytes of the files the open pack stands for, for the progress shown

    def add(self, source: Path, name: str) -> SavedFile | None:
        """Seal one file, or None when it has gone since it was listed."""
        opened = bundles._live_read(lambda: source.open("rb"))
        if opened is None:
            return None
        squeeze = zlib.compressobj(6) if PurePosixPath(name).suffix.lower() not in _PRECOMPRESSED else None
        taken, size = hashlib.sha256(), 0
        at: list[Stretch] = []
        with opened as src:
            while chunk := src.read(fmt.CHUNK):
                self.run.check()
                taken.update(chunk)
                size += len(chunk)
                self._weight += len(chunk)
                self._put(squeeze.compress(chunk) if squeeze else chunk, at)
        if squeeze:
            self._put(squeeze.flush(), at)
        saved = SavedFile(size=size, sha256=taken.hexdigest(), packed=squeeze is not None, at=tuple(at))
        self.sent.files[saved.sha256] = saved
        return saved

    def add_bytes(self, data: bytes) -> SavedFile:
        at: list[Stretch] = []
        self._put(zlib.compress(data, 6), at)
        return SavedFile(size=len(data), sha256=sha(data), packed=True, at=tuple(at))

    def _put(self, data: bytes, at: list[Stretch]) -> None:
        while data:
            if self._pack is not None and not self._pack.room:
                self._close()
            if self._pack is None:
                self._pack = fmt.PackWriter(self.work / "pack.part", self.key, self.vault)
            pack = self._pack
            part, data = data[: pack.room], data[pack.room:]
            if at and at[-1].pack == pack.id and at[-1].offset + at[-1].length == pack.length:
                at[-1] = Stretch(pack.id, at[-1].offset, at[-1].length + len(part))
            else:
                at.append(Stretch(pack.id, pack.length, len(part)))
            pack.write(part)

    def _close(self) -> None:
        pack, self._pack = self._pack, None
        if pack is None:
            return
        size = pack.finish()
        share, gone = self._weight / max(1, size), 0.0

        def progress(count: int) -> None:
            nonlocal gone
            gone += count * share
            self.run.add(int(gone))
            gone -= int(gone)

        self.store.put(self.vault, fmt.pack_name(pack.id), pack.path, progress)
        pack.path.unlink(missing_ok=True)
        self._weight = 0
        self.bytes += size
        self.packs[pack.id] = self.sent.packs[pack.id] = size
        self.sent.keep()

    def finish(self) -> None:
        self._close()

    def abandon(self) -> None:
        if self._pack is not None:
            self._pack.abandon()
            self._pack = None


class Unpacker:
    """Reads files of a save back, fetching each pack once and dropping it when it is done with."""

    def __init__(self, store: Store, vault: str, key: bytes, work: Path, run: Run) -> None:
        self.store, self.vault, self.key, self.work, self.run = store, vault, key, work, run
        self._open: dict[str, fmt.PackReader] = {}
        self._here: dict[str, Path] = {}

    def _pack(self, pack: str) -> fmt.PackReader:
        reader = self._open.get(pack)
        if reader is None:
            path = self._here.get(pack)
            if path is None:
                path = self.work / fmt.pack_name(pack)
                self.store.get(self.vault, fmt.pack_name(pack), path, lambda _count: self.run.check())
                self._here[pack] = path
            reader = self._open[pack] = fmt.PackReader(path, self.key, self.vault, pack)
        return reader

    def drop(self, pack: str) -> None:
        reader = self._open.pop(pack, None)
        if reader is not None:
            reader.close()
        path = self._here.pop(pack, None)
        if path is not None:
            path.unlink(missing_ok=True)

    def write(self, one: SavedFile, target: Path, step: Callable[[int], None] | None = None) -> None:
        """One file, whole and checked, or nothing at ``target``."""
        inflate = zlib.decompressobj() if one.packed else None
        taken, size = hashlib.sha256(), 0
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("wb") as dst:
                def land(data: bytes) -> None:
                    nonlocal size
                    size += len(data)
                    if size > one.size:
                        raise SaveError("a file of this save is larger than it says")
                    taken.update(data)
                    dst.write(data)
                    if step is not None:
                        step(len(data))

                for stretch in one.at:
                    for data in self._pack(stretch.pack).read(stretch.offset, stretch.length):
                        if inflate is None:
                            land(data)
                            continue
                        # bounded, so a few bytes cannot inflate into a full disk
                        while data:
                            land(inflate.decompress(data, fmt.CHUNK))
                            data = inflate.unconsumed_tail
                if inflate is not None:
                    land(inflate.flush())
            if size != one.size or taken.hexdigest() != one.sha256:
                raise SaveError("a file of this save is damaged")
        except zlib.error as exc:
            target.unlink(missing_ok=True)
            raise SaveError("a file of this save is damaged") from exc
        except BaseException:
            target.unlink(missing_ok=True)
            raise

    def all(self, files: Iterable[tuple[str, SavedFile]], root: Path, step: Callable[[int], None] | None = None) -> None:
        """Several files under ``root``, in the order they stand in the packs."""
        wanted = sorted(files, key=lambda one: [(s.pack, s.offset) for s in one[1].at])
        left = Counter(stretch.pack for _, one in wanted for stretch in one.at)
        for name, one in wanted:
            self.write(one, root / PurePosixPath(name), step)
            for stretch in one.at:
                left[stretch.pack] -= 1
                if not left[stretch.pack]:
                    self.drop(stretch.pack)

    def tree(self, record: fmt.Record) -> Tree:
        """A save's file list."""
        said: Any = record.data.get("tree")
        try:
            one = SavedFile(size=said["size"], sha256=said["sha256"], packed=True,
                            at=tuple(Stretch(str(pack), int(offset), int(length)) for pack, offset, length in said["at"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise SaveError("this save is damaged") from exc
        if one.size > fmt.MAX_TREE:
            raise SaveError("this save's file list is too long")
        target = self.work / "tree.json"
        self.write(one, target)
        tree = Tree.load(target.read_bytes())
        target.unlink(missing_ok=True)
        if any(record.packs.get(pack) != size for pack, size in tree.packs.items()):
            raise SaveError("this save's file list is damaged")
        return tree

    def close(self) -> None:
        for pack in list(self._here):
            self.drop(pack)
