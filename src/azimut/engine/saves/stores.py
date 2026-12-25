"""Where the sealed files go, behind one contract.

A `Store` holds vaults, a vault holds files by name, and a file is only ever added: nothing here
renames, rewrites or deletes one, but for what a crash left half written (`FolderStore._sweep`).
`FolderStore` keeps each vault in a folder of its own, inside the folder the analyst chose;
`github.GitHubStore` keeps it in the releases of a private repository.

A drive's own app may still be sending or receiving a file, so what a listing says is what is there
now, and the caller compares sizes before it trusts a save to be whole (`history.arrived`).
"""

from __future__ import annotations

import os
import re
import shutil
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NamedTuple, Protocol

from ...workspace import _replace_with_retry
from ..bundles import disk_reserve
from .format import PACK_SUFFIX, SAVE_SUFFIX, VAULT_ID, SaveError

#: Told how many bytes have gone or come since the last call. It may raise to stop the transfer.
Progress = Callable[[int], None]

COPY = 1024 * 1024
#: What a file of a vault is called; anything else in the folder is none of ours.
STORED = re.compile(rf"^(?:[0-9a-f]{{12}}{re.escape(SAVE_SUFFIX)}|[0-9a-f]{{20}}{re.escape(PACK_SUFFIX)})$")
#: A file on its way into a folder, and how old one is before it is taken for a crash's.
PART = re.compile(r"^~[0-9a-f]{32}\.part$")
LEFT = 86_400
#: A drive's app and a file manager both show the folder; this says what it is.
README = "What these are.txt"
README_TEXT = """These folders hold cases saved from Azimut. Each one is a case, locked with
its own password: no name and no file can be read here without it.

To open one, use "Bring a case back" in Azimut, on any computer.
Do not rename, edit or delete a file in here: a later save may rest on it.
"""


@dataclass(frozen=True)
class Place:
    """Where a case is saved: `folder` with its path, or `github` with `owner/name`."""

    kind: str
    path: str = ""
    repo: str = ""

    def said(self) -> dict[str, str]:
        return {"kind": self.kind, "path": self.path} if self.kind == "folder" else {
            "kind": self.kind, "repo": self.repo}

    @classmethod
    def read(cls, value: Any) -> "Place | None":
        if not isinstance(value, dict):
            return None
        kind, path, repo = value.get("kind"), value.get("path"), value.get("repo")
        if kind == "folder" and isinstance(path, str) and path:
            return cls("folder", path=path)
        if kind == "github" and isinstance(repo, str) and repo.count("/") == 1:
            return cls("github", repo=repo)
        return None


class Stored(NamedTuple):
    size: int
    #: When it landed there, as the place says it (UTC, ISO), "" when it says nothing.
    at: str


class PlaceGone(SaveError):
    """The place cannot be reached now: a disk unplugged, a folder moved, a repository renamed."""


class Store(Protocol):
    place: Place
    #: What the analyst should know of the place though it answers, "" for nothing.
    notice: str

    def vaults(self) -> dict[str, dict[str, Stored]]:
        """Every vault of the place with its files."""

    def listing(self, vault: str) -> dict[str, Stored]:
        """A vault's files by name, whole ones only; empty when there is none yet."""

    def put(self, vault: str, name: str, source: Path, progress: Progress | None = None) -> None:
        """Add one file. It is in the listing once this returns, and never before it is whole.
        A record (`.azs`) is always the last file of its save."""

    def get(self, vault: str, name: str, target: Path, progress: Progress | None = None) -> None:
        """Copy one file here, over ``target``."""

    def read(self, vault: str, name: str, limit: int) -> bytes:
        """A small file whole, refused past ``limit``."""

    def close(self) -> None:
        """Give back what the store holds open."""


def _when(stamp: float) -> str:
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class FolderStore:
    """A folder on this computer, which a drive's own app may send on."""

    notice = ""

    def __init__(self, place: Place) -> None:
        self.place = place
        self.root = Path(place.path)
        if not self.root.is_dir():
            raise PlaceGone(f"the folder {self.root} is not there; plug its disk in, or choose where to save again")

    def _vault(self, vault: str) -> Path:
        if not VAULT_ID.match(vault):
            raise SaveError("that is not a case's folder")
        return self.root / vault

    def _file(self, vault: str, name: str) -> Path:
        if not STORED.match(name):
            raise SaveError("that is not a file of a save")
        return self._vault(vault) / name

    def vaults(self) -> dict[str, dict[str, Stored]]:
        try:
            names = [entry.name for entry in self.root.iterdir() if VAULT_ID.match(entry.name)]
        except OSError as exc:
            raise PlaceGone(f"the folder {self.root} cannot be read") from exc
        return {name: files for name in sorted(names) if (files := self.listing(name))}

    def listing(self, vault: str) -> dict[str, Stored]:
        folder = self._vault(vault)
        out: dict[str, Stored] = {}
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if STORED.match(entry.name) and entry.is_file(follow_symlinks=False):
                        status = entry.stat(follow_symlinks=False)
                        out[entry.name] = Stored(status.st_size, _when(status.st_mtime))
        except FileNotFoundError:
            return {}
        except OSError as exc:
            raise PlaceGone(f"the folder {self.root} cannot be read") from exc
        return out

    def _explain(self) -> None:
        readme = self.root / README
        if not readme.exists():
            try:
                readme.write_text(README_TEXT, encoding="utf-8")
            except OSError:
                pass  # a note for whoever opens the folder, never a reason to refuse a save

    def _sweep(self, folder: Path) -> None:
        """Take away what a save cut by a crash left half written. One left a day ago is nobody's."""
        for part in folder.glob("~*.part"):
            try:
                if PART.match(part.name) and time.time() - part.stat().st_mtime > LEFT:
                    part.unlink()
            except OSError:
                continue

    def put(self, vault: str, name: str, source: Path, progress: Progress | None = None) -> None:
        target = self._file(vault, name)
        size = source.stat().st_size
        try:
            target.parent.mkdir(exist_ok=True)
            self._sweep(target.parent)
            usage = shutil.disk_usage(target.parent)
            if usage.total and size + disk_reserve(usage.total) > usage.free:
                raise SaveError(f"there is not enough room left in {self.root}")
            self._explain()
            temporary = target.with_name(f"~{uuid.uuid4().hex}.part")
            try:
                with source.open("rb") as src, temporary.open("xb") as dst:
                    _copy(src, dst, progress)
                    dst.flush()
                    os.fsync(dst.fileno())
                if temporary.stat().st_size != size:
                    raise SaveError(f"a file did not reach {self.root} whole")
                _replace_with_retry(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
        except OSError as exc:
            if not self.root.is_dir():
                raise PlaceGone(f"the folder {self.root} is not there any more") from exc
            raise

    def get(self, vault: str, name: str, target: Path, progress: Progress | None = None) -> None:
        with self._file(vault, name).open("rb") as src, target.open("wb") as dst:
            _copy(src, dst, progress)

    def read(self, vault: str, name: str, limit: int) -> bytes:
        with self._file(vault, name).open("rb") as src:
            data = src.read(limit + 1)
        if len(data) > limit:
            raise SaveError("a file of this save is larger than it should be")
        return data

    def close(self) -> None:
        return None


def _copy(src: Any, dst: Any, progress: Progress | None) -> None:
    while chunk := src.read(COPY):
        dst.write(chunk)
        if progress is not None:
            progress(len(chunk))


def open_store(place: Place, *, writing: bool = False) -> Store:
    """The store of a place. Nothing is sent by opening one; ``writing`` refuses at once a place a
    save would be refused by, a repository that is public."""
    if place.kind == "folder":
        return FolderStore(place)
    from .github import GitHubStore

    return GitHubStore(place, writing=writing)
