"""Which saves a case on this computer follows, and what the last one held.

``.data/saves/`` in the case, which no save and no bundle carries:

    link.json          the vault, the place, the locked key the next record repeats, the save this
                       case stands on (`base`) and any other save it was put together from (`also`)
    <save id>.json     that save's file list (`format.Tree`)
    <save id>.db       that save's database, so what changed is said without asking the place
    records/           the records already read, sealed as they are, so each is fetched once
    hashes.json        the hashes already taken, by path, size and time
    sent.json          what an interrupted save had already sent (`saving`)
    work/              files on their way, emptied at each run

`link.json` is written last and names the pair it goes with, so a cut leaves the previous one whole.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ... import layout
from ...workspace import ensure_dir, write_text_atomic
from .format import SAVE_ID, VAULT_ID, Tree
from .stores import Place

if TYPE_CHECKING:
    from ...workspace import Case


@dataclass(frozen=True)
class Link:
    vault: str
    place: Place
    #: The case key locked by the password, as the next record repeats it.
    lock: dict[str, Any]
    #: The save this case stands on: what it held is what "since" is counted from.
    base: str
    base_at: str
    base_by: str = ""
    #: Whether this computer made that save.
    base_mine: bool = True
    #: Other saves the case here already holds, put together with `base`: the next save names them.
    also: tuple[str, ...] = field(default_factory=tuple)
    #: Look in the place when the case opens, for a place that is not on this computer.
    watch: bool = False

    @property
    def parents(self) -> list[str]:
        return list(dict.fromkeys([self.base, *self.also]))


def folder(case: "Case") -> Path:
    return layout.data_dir(case.path) / layout.SAVES_DIR


def work(case: "Case") -> Path:
    """An empty folder for files on their way."""
    path = folder(case) / "work"
    shutil.rmtree(path, ignore_errors=True)
    ensure_dir(path)
    return path


def read(case: "Case") -> Link | None:
    try:
        data = json.loads((folder(case) / "link.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    place = Place.read(data.get("place"))
    vault, base, lock = data.get("vault"), data.get("base"), data.get("lock")
    if (place is None or not isinstance(vault, str) or not VAULT_ID.match(vault) or not isinstance(base, str)
            or not SAVE_ID.match(base) or not isinstance(lock, dict)):
        return None
    also = data.get("also")
    return Link(vault=vault, place=place, lock=lock, base=base, base_at=str(data.get("base_at") or ""),
                base_by=str(data.get("base_by") or ""), base_mine=data.get("base_mine") is not False,
                also=tuple(one for one in also if isinstance(one, str) and SAVE_ID.match(one))
                if isinstance(also, list) else (), watch=data.get("watch") is True)


def write(case: "Case", link: Link) -> None:
    ensure_dir(folder(case))
    said = {"vault": link.vault, "place": link.place.said(), "lock": link.lock, "base": link.base,
            "base_at": link.base_at, "base_by": link.base_by, "base_mine": link.base_mine,
            "also": list(link.also), "watch": link.watch}
    write_text_atomic(folder(case) / "link.json", json.dumps(said, indent=2) + "\n")


def change(case: "Case", **fields: Any) -> Link | None:
    link = read(case)
    if link is None:
        return None
    link = replace(link, **fields)
    write(case, link)
    return link


def forget(case: "Case") -> None:
    """Stop following. What was saved stays in its place."""
    shutil.rmtree(folder(case), ignore_errors=True)


def stand_on(case: "Case", link: Link, tree: Tree, database: Path) -> None:
    """Make ``link.base`` the save this case stands on, with its file list and its database.
    ``database`` is moved."""
    home = folder(case)
    ensure_dir(home)
    write_text_atomic(home / f"{link.base}.json", tree.dump().decode("utf-8"))
    shutil.move(str(database), str(home / f"{link.base}.db"))
    write(case, link)
    for path in home.iterdir():
        if path.suffix in (".json", ".db") and SAVE_ID.match(path.stem) and path.stem != link.base:
            path.unlink(missing_ok=True)


def base_tree(case: "Case", link: Link) -> Tree | None:
    try:
        return Tree.load((folder(case) / f"{link.base}.json").read_bytes())
    except OSError:
        return None


def base_database(case: "Case", link: Link) -> Path | None:
    path = folder(case) / f"{link.base}.db"
    return path if path.is_file() else None
