"""The places this computer can save cases to, and the one the analyst chose.

A drive is found by the folder its own app keeps on this disk: a few names and files looked at when
the analyst opens the list, nothing sent and no account asked. What is offered is
`<that folder>/Azimut cases`, made only once chosen. A drive kept in a folder of the analyst's own
naming may be missed; they point at it with *Another folder*, which works the same.

Where each drive's app keeps its files, and how that is known. None of it could be tried: this was
written on Linux, against made-up folders (`tests/test_saves_places.py`). Read on 2026-12-25:

- **Google Drive**: a page of Google's says `~/Library/CloudStorage` for macOS 12.1 and later and
  `/Volumes/GoogleDrive` before (support.google.com/drive/answer/12178485), another that Windows
  shows a drive letter "like G." the analyst may change (…/16631477), or a folder of their choice,
  and that `My Drive` and `Shared drives` stand in it (…/10838124). *Not on a page*: the folder's
  name on macOS (`GoogleDrive-<account>`, seen in Google's own forum), the volume's name on Windows,
  the names `My Drive` takes in other languages, where a mirrored copy stands (looked for in the
  home folder), and that a folder somebody shared stands under `.shortcut-targets-by-id/<id>/`
  (all from memory).
- **OneDrive**: a page of Microsoft's says `~/Library/CloudStorage/OneDrive-…` for macOS
  (techcommunity.microsoft.com, "Inside the new Files On-Demand Experience on macOS"). *Not on a
  page of its documentation*: the variables `OneDrive`, `OneDriveConsumer` and
  `OneDriveCommercial`, which answers on learn.microsoft.com name.
- **Dropbox**: `info.json` and where it stands are documented (help.dropbox.com/installs/
  locate-dropbox-folder), and `~/Library/CloudStorage/Dropbox…` is used on
  help.dropbox.com/installs/advanced-reinstall and …/fix-domain-conflict-on-mac.
- **iCloud Drive**: Apple says `C:\\Users\\<name>\\iCloud Drive` (support.apple.com/guide/
  icloud-windows, "Set up iCloud Drive"); the folder is known to be written `iCloudDrive` too, so
  both are looked for. *Not on a page*: the folder on macOS, named in Apple's forum only.
- **kDrive**: a folder named `kDrive`, `kDrive2`… is documented (infomaniak.com/en/support/faq/2456);
  that it stands in the home folder is *not*.
- **Nextcloud**: where `nextcloud.cfg` stands is documented (docs.nextcloud.com/server/stable/
  user_manual/en/desktop/configfile.html); its `localPath` lines are *not*.
- **pCloud**: *nothing on a page* names `~/pCloudDrive`, nor what the volume is called on Windows.
  It is offered only while mounted: a file written under it otherwise would stay on this disk.
- **rclone** (Linux): what is mounted is read from the system's own list, and none of it is touched.

GNOME's online accounts are left out: files stand there under codes rather than names, and a file
cannot be put in place whole by renaming it (from memory, not on a page).

On macOS the system may ask the analyst whether Azimut may look in a drive's folder the first time.
A folder's name can hold the account's address: it is for the analyst's own screen, and
`diagnostics.scrub` takes it out of a report.
"""

from __future__ import annotations

import json
import os
import re
import sys
import unicodedata
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ... import config, layout
from .. import exportdir
from .format import SAVE_SUFFIX, VAULT_ID, SaveError
from .stores import Place

FOLDER_NAME = "Azimut cases"
#: How long the reminder waits, in days; 0 never reminds.
REMIND = (3, 7, 0)
MAX_NAME = 60
MAX_PATH = 1000

GOOGLE, ONEDRIVE, DROPBOX, ICLOUD = "Google Drive", "OneDrive", "Dropbox", "iCloud Drive"
KDRIVE, NEXTCLOUD, PCLOUD, RCLONE = "kDrive", "Nextcloud", "pCloud", "rclone"
#: Said to be missing when they are, on the systems their own app exists for.
_USUAL = {"win32": (GOOGLE, ONEDRIVE), "darwin": (GOOGLE, ICLOUD)}

#: What Google Drive calls the analyst's own folder, which is where a new one can be made: the
#: folders beside it (shared drives, other computers) are Google's.
MY_DRIVE = frozenset({
    "My Drive", "Mon Drive", "Meine Ablage", "Mi unidad", "Il mio Drive", "Meu Drive", "O meu disco", "Mijn Drive",
    "Mijn schijf", "Mój dysk", "Мой диск", "Мій диск", "Můj disk", "Drive'ım", "Min enhet", "Mit drev", "Oma Drive",
    "マイドライブ", "내 드라이브", "我的云端硬盘", "我的雲端硬碟", "Drive của tôi", "Drive Saya",
})
_SHARED = ".shortcut-targets-by-id"
#: macOS keeps every drive that goes through it in one folder, each named by its app.
_CLOUD_STORAGE = {"GoogleDrive": GOOGLE, "OneDrive": ONEDRIVE, "Dropbox": DROPBOX, "Nextcloud": NEXTCLOUD,
                  "kDrive": KDRIVE}
MAX_LOOKED = 2000


# -- what this computer is -----------------------------------------------------------------------


def _volumes() -> list[tuple[Path, str]]:
    """The volumes of this computer with their names, but for the ones on a network: asking a share
    that is not there takes long."""
    if sys.platform == "win32":
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.SetErrorMode(1)  # an empty card reader answers instead of opening a window
        found, held = [], kernel.GetLogicalDrives()
        for index in range(26):
            root = f"{chr(65 + index)}:\\"
            # 2 a stick, 3 a disk; a network share is 4 and a CD 5
            if not held & (1 << index) or kernel.GetDriveTypeW(root) not in (2, 3):
                continue
            name = ctypes.create_unicode_buffer(261)
            if kernel.GetVolumeInformationW(root, name, len(name), None, None, None, None, 0):
                found.append((Path(root), name.value))
        return found
    if sys.platform == "darwin":
        return [(Path("/Volumes/GoogleDrive"), GOOGLE)]
    return []


def _mounts() -> str:
    try:
        return Path("/proc/self/mounts").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


@dataclass(frozen=True)
class Computer:
    """What finding a drive asks of a computer, so that one system can be told on another."""

    system: str = sys.platform
    home: Path = field(default_factory=Path.home)
    env: Mapping[str, str] = field(default_factory=lambda: os.environ)
    volumes: Callable[[], list[tuple[Path, str]]] = _volumes
    #: What `/proc/self/mounts` says, on Linux.
    mounts: Callable[[], str] = _mounts
    mounted: Callable[[Path], bool] = os.path.ismount


@dataclass(frozen=True)
class Drive:
    name: str
    root: Path


def _folders(folder: Path) -> list[Path]:
    """The folders in one, hidden ones left out. Empty when it cannot be looked in."""
    out = []
    try:
        with os.scandir(folder) as entries:
            for count, entry in enumerate(entries):
                if count >= MAX_LOOKED:
                    break
                if not entry.name.startswith((".", "$")) and entry.is_dir():
                    out.append(Path(entry.path))
    except OSError:
        return []
    return sorted(out)


def _is_folder(path: Path) -> bool:
    try:
        return path.is_dir()
    except (OSError, ValueError):
        return False


def _my_drive(root: Path, *, sure: bool) -> Path | None:
    """The analyst's own folder at the top of a Google Drive. ``sure`` that it is one, the only
    folder there is it, whatever its language calls it."""
    inside = _folders(root)
    known = [one for one in inside if unicodedata.normalize("NFC", one.name) in MY_DRIVE]
    if known:
        return known[0]
    return inside[0] if sure and len(inside) == 1 else None


def _google(computer: Computer) -> Iterator[Path]:
    tops = [(folder, True) for folder in _cloud_storage(computer, "GoogleDrive")]
    tops += [(root, GOOGLE.lower() in name.lower()) for root, name in computer.volumes()]
    for top, sure in tops:
        if (mine := _my_drive(top, sure=sure)) is not None:
            yield mine
            # somebody's `Azimut cases` shared with this account is not in its own folder
            yield from (one for one in _folders(top / _SHARED) if _is_folder(one / FOLDER_NAME))
    if computer.system in ("win32", "darwin"):  # a mirrored copy
        yield from (one for one in _folders(computer.home) if unicodedata.normalize("NFC", one.name) in MY_DRIVE)


def _cloud_storage(computer: Computer, prefix: str) -> list[Path]:
    if computer.system != "darwin":
        return []
    return [one for one in _folders(computer.home / "Library" / "CloudStorage")
            if one.name == prefix or one.name.startswith(f"{prefix}-")]


def _onedrive(computer: Computer) -> Iterator[Path]:
    for name in ("OneDriveConsumer", "OneDriveCommercial", "OneDrive"):
        if computer.system == "win32" and (value := computer.env.get(name)):
            yield Path(value)
    yield from _cloud_storage(computer, "OneDrive")


def _dropbox(computer: Computer) -> Iterator[Path]:
    if computer.system == "win32":
        homes = [Path(value) / "Dropbox" for name in ("APPDATA", "LOCALAPPDATA") if (value := computer.env.get(name))]
    else:
        homes = [computer.home / ".dropbox"]
    for home in homes:
        try:
            said = json.loads((home / "info.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for account in (said.values() if isinstance(said, dict) else ()):
            path = account.get("path") if isinstance(account, dict) else None
            if isinstance(path, str) and path:
                yield Path(path)
    yield from _cloud_storage(computer, "Dropbox")


def _icloud(computer: Computer) -> Iterator[Path]:
    if computer.system == "darwin":
        yield computer.home / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
    elif computer.system == "win32":
        yield computer.home / "iCloudDrive"
        yield computer.home / "iCloud Drive"


def _kdrive(computer: Computer) -> Iterator[Path]:
    yield from (one for one in _folders(computer.home) if re.fullmatch(r"kDrive\d*", one.name, re.IGNORECASE))
    yield from _cloud_storage(computer, "kDrive")


def _nextcloud(computer: Computer) -> Iterator[Path]:
    if computer.system == "win32":
        homes = [Path(value) / "Nextcloud" for name in ("APPDATA",) if (value := computer.env.get(name))]
    elif computer.system == "darwin":
        homes = [computer.home / "Library/Containers/com.nextcloud.desktopclient/Data/Library/Preferences/Nextcloud",
                 computer.home / "Library/Preferences/Nextcloud"]
    else:
        homes = [computer.home / ".config" / "Nextcloud"]
    for home in homes:
        try:
            said = (home / "nextcloud.cfg").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in said.splitlines():
            key, _, value = line.partition("=")
            if key.strip().lower().endswith("\\localpath") and value.strip():
                yield Path(value.strip().strip('"'))
    yield from _cloud_storage(computer, "Nextcloud")
    yield computer.home / "Nextcloud"


def _pcloud(computer: Computer) -> Iterator[Path]:
    yield from (root for root, name in computer.volumes() if "pcloud" in name.lower())
    if computer.system != "win32" and computer.mounted(computer.home / "pCloudDrive"):
        yield computer.home / "pCloudDrive"


def _rclone(computer: Computer) -> Iterator[Path]:
    if computer.system in ("win32", "darwin"):
        return
    for line in computer.mounts().splitlines():
        said = line.split(" ")
        if len(said) > 3 and said[2] == "fuse.rclone" and "ro" not in said[3].split(","):
            # a space in a path is written \040 there
            yield Path(re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), said[1]))


_FINDERS: tuple[tuple[str, Callable[[Computer], Iterable[Path]]], ...] = (
    (GOOGLE, _google), (ONEDRIVE, _onedrive), (DROPBOX, _dropbox), (ICLOUD, _icloud), (KDRIVE, _kdrive),
    (NEXTCLOUD, _nextcloud), (PCLOUD, _pcloud), (RCLONE, _rclone),
)


def drives(computer: Computer | None = None) -> list[Drive]:
    """The drives whose own app keeps a folder on this computer, each folder once."""
    computer = computer or Computer()
    out: list[Drive] = []
    seen: set[str] = set()
    for name, find in _FINDERS:
        for root in find(computer):
            # one mounted by rclone may be slow or gone, and the system already says it is there
            if name != RCLONE and not _is_folder(root):
                continue
            mark = str(root) if name == RCLONE else _real(root)
            if mark not in seen:
                seen.add(mark)
                out.append(Drive(name, root))
    return out


def _real(path: Path) -> str:
    try:
        return os.path.normcase(path.resolve())
    except (OSError, RuntimeError):
        return os.path.normcase(path)


def offered(computer: Computer | None = None) -> list[dict[str, Any]]:
    """What the list of places shows: a folder in each drive found, and the usual drives that are not
    here. Of two of the same name, one that has cases already comes first."""
    computer = computer or Computer()
    found = drives(computer)
    order = [name for name, _ in _FINDERS]
    found.sort(key=lambda one: (order.index(one.name), one.name != RCLONE and not _is_folder(one.root / FOLDER_NAME)))
    out: list[dict[str, Any]] = []
    for drive in found:
        ident, count = _ident(drive.name), sum(1 for one in out if one["name"] == drive.name)
        out.append({"id": f"{ident}-{count + 1}" if count else ident, "name": drive.name,
                    "path": str(drive.root / FOLDER_NAME), "found": True})
    for name in _USUAL.get(computer.system, ()):
        if not any(drive.name == name for drive in found):
            out.append({"id": _ident(name), "name": name, "path": "", "found": False})
    return out


def _ident(name: str) -> str:
    return name.lower().replace(" ", "-")


# -- the one chosen --------------------------------------------------------------------------------


def chosen() -> Place | None:
    return Place.read(config.load_settings().get("saves_place"))


def choose(place: Place) -> None:
    def write(settings: dict[str, Any]) -> None:
        settings["saves_place"] = place.said()

    config.update_settings(write)


def asked(kind: str, path: str = "", repo: str = "", *, reading: bool = False) -> Place:
    """A place as the analyst gave it, once it can be one. GitHub is not asked. ``reading`` only
    looks at what is saved there: a folder shared without the right to write will do."""
    if kind == "folder" and reading:
        target = _typed(path)
        if not _is_folder(target):
            raise SaveError(f"the folder {target} is not there")
        return Place("folder", path=str(target))
    if kind == "folder":
        return folder(path)
    from . import github

    return Place("github", repo=github.repository_of(repo))


def _typed(raw: str) -> Path:
    text = raw.strip()
    if not text or len(text) > MAX_PATH or any(ord(char) < 32 for char in text):
        raise SaveError("choose a folder")
    target = Path(os.path.normpath(os.path.expanduser(text)))
    if not target.is_absolute():
        raise SaveError("give the whole path of the folder, from the disk it is on")
    return target


def folder(raw: str, computer: Computer | None = None) -> Place:
    """The folder the analyst chose, as a place, or why it cannot be one. `Azimut cases` is made when
    the folder it goes in is there; any other has to exist."""
    target = _typed(raw)
    try:
        _outside(target)
        if not target.exists() and target.name == FOLDER_NAME and target.parent.is_dir():
            target.mkdir(exist_ok=True)
        if not target.exists():
            raise SaveError(f"the folder {target} is not there")
        if not target.is_dir():
            raise SaveError(f"{target} is a file; choose a folder")
        if VAULT_ID.match(target.name) and any(target.glob(f"*{SAVE_SUFFIX}")):
            raise SaveError("that folder is one saved case; choose the one it is in")
    except OSError as exc:
        raise SaveError(f"Azimut cannot use the folder {target}") from exc
    if not exportdir._writable(target):
        raise SaveError(f"Azimut may not write in {target}; choose another folder")
    return Place("folder", path=str(target))


def _outside(target: Path) -> None:
    """Refuse a folder of Azimut's own: a case saved inside a case, or lost with the workspace."""
    root = config.workspace_root().expanduser()
    for above in (target, *target.parents, *Path(_real(target)).parents):
        if _same(above, root):
            raise SaveError("that folder is inside Azimut's own; choose one outside it")
        if layout.manifest(above).is_file():
            raise SaveError("that folder is inside a case; choose one outside it")


def same(one: Place, other: Place) -> bool:
    """Whether two places are one, however each was typed. GitHub tells no capitals apart."""
    if one.kind != other.kind:
        return False
    return one.repo.lower() == other.repo.lower() if one.kind == "github" else _same(Path(one.path), Path(other.path))


def _same(one: Path, other: Path) -> bool:
    try:
        return os.path.samefile(one, other)
    except OSError:
        return os.path.normcase(one) == os.path.normcase(other)


def ready(place: Place) -> str:
    """Why this place cannot be used now, "" when nothing here says so. A repository is not asked."""
    if place.kind == "github":
        from . import github

        return "" if github.token_for(place.repo) else f"Azimut holds no GitHub token for {github.owner_of(place.repo)}; paste one"
    return "" if _is_folder(Path(place.path)) else (
        f"the folder {place.path} is not there; plug its disk in, or choose where to save again")


# -- the name and the reminder -----------------------------------------------------------------------


def clean_name(value: str) -> str:
    """A name fit for one line of somebody else's screen."""
    shown = "".join(char if char.isprintable() else " " for char in value)
    return " ".join(shown.split())[:MAX_NAME].strip()


def prefer(*, me: str | None = None, remind: int | None = None) -> None:
    def write(settings: dict[str, Any]) -> None:
        if me is not None:
            settings["saves_name"] = clean_name(me)
        if remind in REMIND:
            settings["saves_remind"] = remind

    config.update_settings(write)


def my_name() -> str:
    """What the analyst signs their saves with, "" for nothing."""
    return clean_name(str(config.load_settings().get("saves_name") or ""))


def remind_days() -> int:
    days = config.load_settings().get("saves_remind")
    return days if days in REMIND else REMIND[0]


# -- a place in the analyst's words --------------------------------------------------------------------


def _parts(path: str) -> list[str]:
    return [part for part in path.replace("\\", "/").split("/") if part]


def label(place: Place) -> str:
    """"Google Drive", a repository, or the folder's own name. Read from the path alone: this is asked
    at every look at a case, and a drive's folder may be slow to answer."""
    if place.kind == "github":
        return place.repo
    return service(place) or next(reversed(_parts(place.path)), place.path)


def service(place: Place) -> str:
    """The drive a place is in, "" for a folder of no drive Azimut knows."""
    if place.kind == "github":
        return "GitHub"
    parts = _parts(place.path)
    for index, part in enumerate(parts):
        name = unicodedata.normalize("NFC", part)
        if name == "CloudStorage" and index + 1 < len(parts):
            known = _CLOUD_STORAGE.get(parts[index + 1].split("-", 1)[0])
            if known:
                return known
        if name in MY_DRIVE or name in ("GoogleDrive", _SHARED):
            return GOOGLE
        if name == "com~apple~CloudDocs" or name in ("iCloudDrive", ICLOUD):
            return ICLOUD
        if name == ONEDRIVE or name.startswith(f"{ONEDRIVE} - "):
            return ONEDRIVE
        if re.fullmatch(r"Dropbox(?: \(.+\))?", name):
            return DROPBOX
        if re.fullmatch(r"kDrive\d*", name, re.IGNORECASE):
            return KDRIVE
        if name == NEXTCLOUD:
            return NEXTCLOUD
        if name == "pCloudDrive":
            return PCLOUD
    return ""


def where(place: Place) -> str:
    return place.repo if place.kind == "github" else place.path


def shown(place: Place) -> dict[str, Any]:
    return {**place.said(), "name": label(place), "where": where(place)}


def said() -> dict[str, Any]:
    """Everything the choice of a place shows, read on this computer alone."""
    from . import github

    place = chosen()
    refusal = ready(place) if place is not None else ""
    return {
        "places": offered(),
        "chosen": None if place is None else {**shown(place), "ready": not refusal, "error": refusal},
        "me": my_name(), "remind": remind_days(), "folder_name": FOLDER_NAME,
        "github": {"repo": place.repo if place is not None else "", "tokens": github.tokens()},
    }
