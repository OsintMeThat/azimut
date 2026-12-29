"""Which saves a case on this computer follows, and what the last one held.

``.data/saves/`` in the case, which no save and no bundle carries:

    link.json          the vault, the place, the locked key the next record repeats, the save this
                       case stands on (`base`) and any other save it was put together from (`also`)
    <save id>.json     that save's file list (`format.Tree`)
    <save id>.db       that save's database, so what changed is said without asking the place
    next.json          the link once the save on its way is known to be in its place, with the saves
                       the case stood on when it left (`after`)
    records/           the records already read, sealed as they are, so each is fetched once
    hashes.json        the hashes already taken, by path, size and time
    sent.json          what an interrupted save had already sent (`saving`), share.json for one on
                       its way to another place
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
from ...workspace import _replace_with_retry, ensure_dir, write_text_atomic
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
    #: The case's name in its saves and the one it goes by here, where another case had it already.
    named: tuple[str, str] | None = None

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
    return _read(folder(case) / "link.json")[0]


def _read(path: Path) -> tuple[Link | None, dict[str, Any]]:
    """A link and all its file says."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, {}
    return (_link(data), data) if isinstance(data, dict) else (None, {})


def _link(data: dict[str, Any]) -> Link | None:
    place = Place.read(data.get("place"))
    vault, base, lock = data.get("vault"), data.get("base"), data.get("lock")
    if (place is None or not isinstance(vault, str) or not VAULT_ID.match(vault) or not isinstance(base, str)
            or not SAVE_ID.match(base) or not isinstance(lock, dict)):
        return None
    also, named = data.get("also"), data.get("named")
    return Link(vault=vault, place=place, lock=lock, base=base, base_at=str(data.get("base_at") or ""),
                base_by=str(data.get("base_by") or ""), base_mine=data.get("base_mine") is not False,
                also=tuple(one for one in also if isinstance(one, str) and SAVE_ID.match(one))
                if isinstance(also, list) else (), watch=data.get("watch") is True,
                named=(str(named[0]), str(named[1])) if isinstance(named, list) and len(named) == 2 else None)


def write(case: "Case", link: Link) -> None:
    ensure_dir(folder(case))
    _write(folder(case) / "link.json", link)


def _write(path: Path, link: Link, **more: Any) -> None:
    said = {"vault": link.vault, "place": link.place.said(), "lock": link.lock, "base": link.base,
            "base_at": link.base_at, "base_by": link.base_by, "base_mine": link.base_mine,
            "also": list(link.also), "watch": link.watch, "named": link.named, **more}
    write_text_atomic(path, json.dumps(said, indent=2) + "\n")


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
    expect(case, link, tree, database)
    settle(case, link)


def expect(case: "Case", link: Link, tree: Tree, database: Path) -> None:
    """Get ``link`` ready for `settle`, which waits until its save is known to be in its place: the
    case stands where it stood until then. ``database`` is moved."""
    home, held = folder(case), read(case)
    ensure_dir(home)
    write_text_atomic(home / f"{link.base}.json", tree.dump().decode("utf-8"))
    shutil.move(str(database), str(home / f"{link.base}.db"))
    _write(home / "next.json", link, after=held.parents if held is not None else [])


def expected(case: "Case", place: Place) -> Link | None:
    """The save that left for ``place`` and was never heard of again, unless the case stands
    elsewhere since."""
    held = read(case)
    link, said = _read(folder(case) / "next.json")
    if link is None or link.place != place or said.get("after") != (held.parents if held is not None else []):
        return None
    return link if held is None or held.vault != link.vault else replace(link, lock=held.lock, watch=held.watch)


def settle(case: "Case", link: Link) -> None:
    """Stand on the save that was expected. Done twice, by the save itself and by a look that found it
    first, it changes nothing. On another vault than before, what was kept of the old one goes: its
    records, what was on its way there, and what a joining had read."""
    home, held = folder(case), read(case)
    _write(home / "next.json", link)
    _replace_with_retry(home / "next.json", home / "link.json")
    base = _read(home / "link.json")[0]
    for path in home.iterdir():
        if path.suffix in (".json", ".db") and SAVE_ID.match(path.stem) and base is not None and path.stem != base.base:
            path.unlink(missing_ok=True)
    if held is not None and base is not None and held.vault != base.vault:
        (home / "sent.json").unlink(missing_ok=True)
        shutil.rmtree(home / "join", ignore_errors=True)
        for path in (home / "records").glob("*"):
            if path.stem != base.base:
                path.unlink(missing_ok=True)


def base_tree(case: "Case", link: Link) -> Tree | None:
    try:
        return Tree.load((folder(case) / f"{link.base}.json").read_bytes())
    except OSError:
        return None


def base_database(case: "Case", link: Link) -> Path | None:
    path = folder(case) / f"{link.base}.db"
    return path if path.is_file() else None
