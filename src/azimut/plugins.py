"""Plugins: modules of the analyst's choosing that Azimut loads once they are
installed and switched on, and that change nothing while they are not.

A plugin is a folder holding ``plugin.json``::

    {"id": "hello", "name": "Hello", "version": "0.1.0", "api": 1,
     "description": "Says hello.", "python": "hello_plugin", "ui": "ui/hello.js"}

or a pip package declaring an ``azimut.plugins`` entry point, whose name is the
plugin's id and whose value is a top-level package exposing ``register(host)`` and a
``PLUGIN`` dict of the same keys (``python`` aside: the package is the Python).
Its ``PLUGIN`` is read from the package's source, or from a ``plugin.json`` beside
its ``__init__.py``, so a plugin that is not switched on never runs.

Either one runs only signed by a key Azimut trusts (`pluginsign.py`): every file of
it listed with its hash in ``plugin-files.json``, signed in ``plugin.sig``. An
unsigned plugin, a signature from another key, or a file added, removed or changed
since are refused at the install, in the list, at every load and when a file is
served, with the reason in Settings › Plugins. Its Python runs from the bytes that
were checked, through a finder of its own on `sys.meta_path`, never from the disk
again nor from a ``.pyc``.

- ``id``: 2 to 40 lowercase letters, digits or dashes, starting with a letter.
- ``api``: the plugin API it was written for (`API_VERSIONS`). Any other is
  listed with the reason and never loaded.
- ``python`` (optional): a module inside the folder, a ``.py`` file or a package
  folder, run under that name, whose ``register(host)`` receives a `PluginHost`.
- ``ui`` (optional): a prebuilt ES module inside the folder, which the tab imports
  and mounts (``frontend/src/lib/plugins/host.svelte.js``).

Where they come from: folders under ``config.plugins_dir()``, one per id, which
Settings › Plugins fills from a zip (`install`); and pip packages in the
environment Azimut runs in. Which ones run: the ids in the ``plugins_enabled``
setting, and no other.

A loaded plugin's routes answer at ``/api/plugins/<id>/…``, mounted from
`Registry.routes` inside the app, so the Host/Origin guard and the workspace guard
stand in front of them as in front of every route. Its folder is served at
``/plugins/<id>/<version>/…`` (`api/plugins.py`).

Switching a plugin on loads it there and then, and switching it off stops it there
and then: its routes and files go, its ``on_stop`` functions run, and the tab unmounts
its UI. Python cannot unload a module, so one that was imported stays imported until
Azimut stops: a plugin switched off and on again comes back as it was, and one
replaced, removed or signed again after its Python ran waits for a restart, which its
``restart`` flag says. A workspace runs its own plugins: every open goes through
`workspace_opened`, which stops the plugins it does not switch on and loads those it
does (`Registry.settle_workspace`).

A plugin that cannot load is listed with the reason, and the app runs on: a
manifest it cannot read, an API this Azimut does not speak, an import or a
``register`` that raised.
"""

from __future__ import annotations

import ast
import importlib
import importlib.abc
import importlib.metadata
import importlib.util
import json
import logging
import os
import re
import shutil
import sys
import threading
import unicodedata
import zipfile
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from importlib.machinery import ModuleSpec
from pathlib import Path
from types import ModuleType
from typing import IO, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter
from starlette.routing import BaseRoute, Mount, Router

from . import __version__, config, layout, pluginsign
from .engine import dirswap

logger = logging.getLogger(__name__)

#: The plugin API versions this Azimut speaks, oldest first. A plugin states the one
#: it was written for, and is refused, listed with the reason, under any other.
API_VERSIONS: tuple[int, ...] = (1,)
#: The one `PluginHost` and the tab's host give a plugin.
API_VERSION = API_VERSIONS[-1]

ENTRY_POINT_GROUP = "azimut.plugins"
MANIFEST = "plugin.json"

ID_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
MODULE_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
VERSION_PATTERN = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+-]{0,39}$")
NAME_MAX = 80
DESCRIPTION_MAX = 300
#: The longest line a plugin may say of itself in the list (`PluginHost.on_status`).
STATUS_MAX = 200
UI_PATH_MAX = 200
UI_SUFFIXES = (".js", ".mjs")
MANIFEST_MAX_BYTES = 64 * 1024

#: A zip larger than this is refused before it is read (`server.BulkBodyLimit`).
MAX_ZIP_BYTES = 50 * 1024 * 1024
#: What a zip may unpack to. Read from its directory, which is also as far as
#: `zipfile` reads a member, so a member claiming less than it holds fails its CRC.
MAX_UNPACKED_BYTES = 200 * 1024 * 1024
MAX_MEMBERS = 5000
#: What the archivers of macOS and Windows slip into a zip, and what Python and file
#: managers leave beside a plugin, left out of it: a signature lists none of them
#: (`pluginsign.IGNORED_DIRS`, `IGNORED_NAMES`), so the folder installed is exactly
#: the one that was signed.
SKIPPED_ROOTS = frozenset({"__MACOSX"})
SKIPPED_DIRS = pluginsign.IGNORED_DIRS
SKIPPED_NAMES = pluginsign.IGNORED_NAMES
#: A name one of the three systems cannot hold (a colon is an NTFS stream).
UNPORTABLE = re.compile(r'[<>:"|?*\\\x00-\x1f]')
WINDOWS_RESERVED = re.compile(
    r"^(con|prn|aux|nul|com[0-9\u00b9\u00b2\u00b3]|lpt[0-9\u00b9\u00b2\u00b3]|conin\$|conout\$)(\..*)?$",
    re.IGNORECASE,
)


def valid_id(plugin_id: object) -> bool:
    """Whether this is a plugin id: 2 to 40 lowercase letters, digits or dashes, starting with a letter, and no
    name Windows reserves (`con`, `nul`, `com1`...), which no folder there can take."""
    return isinstance(plugin_id, str) and bool(ID_PATTERN.match(plugin_id)) and not WINDOWS_RESERVED.match(plugin_id)


#: What a zip that is damaged, or packed in a way `zipfile` cannot read, raises on a
#: read: a CRC that fails, a broken deflate or LZMA stream, a method or an encryption
#: it lacks, a member cut short.
DAMAGED: tuple[type[BaseException], ...] = (
    zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, EOFError, ValueError,
)
try:
    import lzma

    DAMAGED += (lzma.LZMAError,)
except ImportError:  # pragma: no cover - a Python built without lzma reads no LZMA zip
    pass
#: The leftovers an install or a remove can leave when Windows holds a file.
LEFTOVER_PREFIXES = (".incoming-", ".trash-")

SECRET_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SECRET_MAX_BYTES = 64 * 1024

#: The type each file of a plugin is served as. Written out rather than asked of
#: `mimetypes`, which reads the Windows registry, where `.js` can be `text/plain`
#: and a browser then refuses to run the module.
MEDIA_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".map": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".wasm": "application/wasm",
    ".html": "text/html; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
}


class PluginError(Exception):
    """A plugin refused, with a reason fit to put in front of the analyst."""


class PluginMissing(PluginError):
    """No plugin of that id is installed."""


class PluginExists(PluginError):
    """An install met a plugin of the same id, and replacing it was not asked for.
    ``plugin_id``, ``installed`` and ``offered`` say which, and the two versions."""

    def __init__(self, said: str, *, plugin_id: str = "", installed: str = "", offered: str = "") -> None:
        super().__init__(said)
        self.plugin_id = plugin_id
        self.installed = installed
        self.offered = offered


@dataclass(frozen=True)
class Manifest:
    """What a plugin says of itself (``plugin.json``, or a pip module's ``PLUGIN``)."""

    id: str
    name: str
    version: str
    api: int
    description: str = ""
    python: str | None = None
    ui: str | None = None


def _relative_file(value: Any, what: str) -> str:
    """A path inside a plugin's folder, written with ``/``, that leaves nothing to resolve."""
    if not isinstance(value, str) or not value or len(value) > UI_PATH_MAX:
        raise PluginError(f"its {what} must be a path inside its folder")
    parts = value.split("/")
    if any(
        part in ("", ".", "..") or part.startswith(".") or UNPORTABLE.search(part)
        for part in parts
    ):
        raise PluginError(f"its {what} must be a path inside its folder, such as ui/plugin.js")
    return value


def parse_manifest(raw: Any, *, pip: bool = False) -> Manifest:
    """A manifest checked field by field. Keys it does not know are left for later APIs."""
    if not isinstance(raw, dict):
        raise PluginError("its manifest is not a JSON object")
    plugin_id = raw.get("id")
    if not isinstance(plugin_id, str) or not ID_PATTERN.match(plugin_id):
        raise PluginError(
            "its id must be 2 to 40 lowercase letters, digits or dashes, starting with a letter"
        )
    if not valid_id(plugin_id):
        raise PluginError(f"its id {plugin_id!r} is a name Windows reserves, which no folder there can take")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > NAME_MAX or "\n" in name:
        raise PluginError(f"its name must be one line of {NAME_MAX} characters at most")
    version = raw.get("version")
    if not isinstance(version, str) or not VERSION_PATTERN.match(version):
        raise PluginError("its version must be written like 1.0.0")
    api = raw.get("api")
    if isinstance(api, bool) or not isinstance(api, int):
        raise PluginError("its api must be a whole number")
    description = raw.get("description", "")
    if not isinstance(description, str) or len(description) > DESCRIPTION_MAX:
        raise PluginError(f"its description must be {DESCRIPTION_MAX} characters at most")
    python = raw.get("python")
    if python is not None and (not isinstance(python, str) or not MODULE_PATTERN.match(python)):
        raise PluginError("its python must name one module, such as hello_plugin")
    ui = raw.get("ui")
    if ui is not None:
        ui = _relative_file(ui, "ui")
        if not ui.lower().endswith(UI_SUFFIXES):
            raise PluginError("its ui must be a .js file")
    return Manifest(
        id=plugin_id,
        name=name.strip(),
        version=version,
        api=api,
        description=description.strip(),
        python=None if pip else python,
        ui=ui,
    )


def api_refusal(api: int) -> str:
    """Why a plugin written for another API does not load."""
    spoken = ", ".join(str(version) for version in API_VERSIONS)
    if api > API_VERSIONS[-1]:
        return f"it needs plugin API {api}, and this Azimut has {spoken}: update Azimut"
    return f"it was written for plugin API {api}, which this Azimut no longer has ({spoken})"


def name_problem(paths: Iterable[str]) -> str | None:
    """Why a plugin's file names would not survive one of Windows, macOS or Linux, or
    None: a character or a name one of them cannot hold, a name ending in a dot or a
    space, a name in decomposed Unicode (macOS may write it composed, and the signature
    then names a file that is not there), or two paths that differ only in case, which
    a case-blind disk folds into one. Run at install and at signing alike, so a plugin
    signed on Linux installs everywhere."""
    folded: dict[str, str] = {}
    for path in paths:
        parts = path.split("/")
        for part in parts:
            if UNPORTABLE.search(part) or WINDOWS_RESERVED.match(part) or part.endswith((" ", ".")):
                return f"a name a system cannot hold ({path})"
            if unicodedata.normalize("NFC", part) != part:
                return f"a name in decomposed Unicode, which macOS and Windows read apart ({path})"
        for depth in range(1, len(parts) + 1):
            prefix = "/".join(parts[:depth])
            known = folded.setdefault(prefix.casefold(), prefix)
            if known != prefix:
                return f"two names that differ only in case ({known}, {prefix})"
    return None


def _read_json(path: Path) -> Any:
    try:
        if path.stat().st_size > MANIFEST_MAX_BYTES:
            raise PluginError("its plugin.json is too large")
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PluginError("its folder holds no plugin.json") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PluginError("its plugin.json is not valid JSON") from exc


def _literal_plugin(source: str) -> Any:
    """A pip module's ``PLUGIN``, read from its source without running it."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise PluginError("its module does not parse") from exc
    for node in tree.body:
        value: ast.expr | None = None
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "PLUGIN" for target in node.targets
        ):
            value = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "PLUGIN"
        ):
            value = node.value
        if value is None:
            continue
        try:
            return ast.literal_eval(value)
        except ValueError as exc:
            raise PluginError("its PLUGIN must be a dict written out in full") from exc
    raise PluginError("its module has no PLUGIN dict")


def _pip_package(module: str) -> tuple[Path, Any]:
    """A pip plugin's package directory and its ``PLUGIN``, from ``plugin.json`` beside
    its ``__init__.py`` or from that file's source, found without importing anything.

    A package, so the files its signature lists are a folder of their own.
    """
    if not MODULE_PATTERN.match(module):
        raise PluginError("its entry point must name a top-level package")
    try:
        spec = importlib.util.find_spec(module)
    except (ImportError, ValueError) as exc:
        raise PluginError(f"its package {module} cannot be found") from exc
    if spec is None or not spec.origin:
        raise PluginError(f"its package {module} cannot be found")
    locations = list(spec.submodule_search_locations or ())
    origin = Path(spec.origin)
    if len(locations) != 1 or origin.name != "__init__.py":
        raise PluginError(f"its module {module} must be a package, a folder with __init__.py")
    root = Path(locations[0])
    return root, package_manifest(root)


def package_manifest(root: Path) -> Any:
    """A pip plugin package's ``PLUGIN``: its ``plugin.json``, else the dict its
    ``__init__.py`` writes out, read from the source rather than run."""
    if (root / MANIFEST).is_file():
        return _read_json(root / MANIFEST)
    try:
        return _literal_plugin((root / "__init__.py").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise PluginError("its module cannot be read") from exc


def _signature_error(root: Path, manifest: Manifest) -> str | None:
    """Why a plugin's signature does not hold, read cheaply for the list, or None."""
    try:
        pluginsign.check_listing(root, manifest.id, manifest.version)
    except pluginsign.SignatureRefused as exc:
        return str(exc)
    return None


@dataclass
class Found:
    """A plugin as discovery saw it, readable or not."""

    id: str
    source: Literal["folder", "pip"]
    manifest: Manifest | None = None
    error: str | None = None
    #: Its files: a folder plugin's folder, a pip plugin's package directory.
    root: Path | None = None
    #: A pip plugin's package, as its entry point names it.
    module: str | None = None


def _read_folder(folder: Path) -> Found:
    item = Found(id=folder.name, source="folder", root=folder)
    try:
        manifest = parse_manifest(_read_json(folder / MANIFEST))
    except PluginError as exc:
        item.error = str(exc)
        return item
    item.manifest = manifest
    if manifest.id != folder.name:
        item.error = f"its folder is named {folder.name} and its id is {manifest.id}"
    else:
        item.error = _signature_error(folder, manifest)
    return item


def _folder_plugins() -> list[Found]:
    """One per folder of `config.plugins_dir()` named like an id. A leftover of an
    install or a remove starts with a dot, and so is never one."""
    try:
        entries = sorted(config.plugins_dir().iterdir())
    except OSError:
        return []
    return [
        _read_folder(entry)
        for entry in entries
        if valid_id(entry.name) and entry.is_dir()
    ]


def _entry_points() -> Any:
    """The ``azimut.plugins`` entry points of the environment Azimut runs in. A frozen
    binary carries none."""
    return importlib.metadata.entry_points(group=ENTRY_POINT_GROUP)


def _pip_plugins() -> list[Found]:
    try:
        points = _entry_points()
    except Exception:  # noqa: BLE001 - a broken distribution must not stop the app
        logger.warning("could not read the %s entry points", ENTRY_POINT_GROUP, exc_info=True)
        return []
    found = []
    for point in points:
        if not valid_id(point.name):
            logger.warning("plugin entry point %r is not a plugin id, skipped", point.name)
            continue
        item = Found(id=point.name, source="pip", module=point.module)
        try:
            if point.attr:
                raise PluginError("its entry point must name a package, with no :attribute")
            item.root, raw = _pip_package(point.module)
            manifest = parse_manifest(raw, pip=True)
            item.manifest = manifest
            if manifest.id != point.name:
                raise PluginError(f"its entry point is named {point.name} and its id is {manifest.id}")
            item.error = _signature_error(item.root, manifest)
        except PluginError as exc:
            item.error = str(exc)
        found.append(item)
    return found


def discover() -> dict[str, Found]:
    """Every plugin installed, by id: folders first, then pip packages.

    An id found twice is listed once, with a reason and loaded from neither, since
    which of the two was meant is the analyst's to say.
    """
    found: dict[str, Found] = {}
    for item in [*_folder_plugins(), *_pip_plugins()]:
        first = found.get(item.id)
        if first is None:
            found[item.id] = item
            continue
        how = (
            "twice with pip"
            if first.source == item.source == "pip"
            else "as a folder and with pip"
        )
        first.error = f"it is installed {how}: remove one"
    return found


class PluginHost:
    """What a plugin's ``register(host)`` receives. Plugin API 1.

    - ``router``: an ``APIRouter`` the plugin adds its routes to. They answer at
      ``/api/plugins/<id>/…``, behind the same Host/Origin guard as the app's own.
    - ``data_dir``: a folder of the plugin's own, created on first use, kept when
      the plugin is replaced or removed, never in the settings backup.
    - ``read_secret(name)`` / ``write_secret(name, value)``: a key or a token kept
      in a file readable by this user alone (0600) in ``data_dir``, never in the
      settings nor the backup. ``None`` reads as no secret, and writing ``None``
      deletes it.
    - ``case_dir(case_id)``: a folder of the plugin's own inside a case, created on first ask: it lives and dies
      with the case, and no bundle carries it.
    - ``on_stop(fn)``: ``fn()`` is called each time the plugin stops (`on_stop`).
    - ``on_status(fn)``: ``fn()`` answers the line Settings › Plugins shows of it (`on_status`).
    - ``id``, ``api_version``, ``app_version``.

    A plugin reaches nothing else of Azimut through it. Its Python can import what
    it likes, Azimut's own modules included, but nothing outside this object is a
    contract, and the next release may move it.
    """

    api_version = API_VERSION

    def __init__(self, plugin_id: str) -> None:
        self.id = plugin_id
        self.app_version = __version__
        self.router = APIRouter()
        self._stops: list[Callable[[], Any]] = []
        self._status: Callable[[], Any] | None = None

    def on_stop(self, fn: Callable[[], Any]) -> Callable[[], Any]:
        """Call ``fn()`` each time the plugin stops: switched off, removed, replaced,
        left out of a workspace opened since, or Azimut quitting. The place to end the
        processes and threads it started. It may run more than once in a run, since a
        plugin switched on again is not registered again: start lazily, stop here. An
        error it raises is logged and stops nothing else. Answers ``fn``, so it can
        decorate."""
        if not callable(fn):
            raise TypeError("on_stop takes a function")
        self._stops.append(fn)
        return fn

    def on_status(self, fn: Callable[[], Any]) -> Callable[[], Any]:
        """Call ``fn()`` each time Settings › Plugins lists the plugin while it is loaded:
        it answers one short line shown under the plugin's name, its licence and the days
        left on it say, or ``None`` for no line. Asked on every listing, so it answers from
        what it holds. The last function given is the one asked."""
        if not callable(fn):
            raise TypeError("on_status takes a function")
        self._status = fn
        return fn

    def status(self) -> str | None:
        """The plugin's line, on one line and bounded; none when it raises or answers anything else."""
        if self._status is None:
            return None
        try:
            said = self._status()
        except (Exception, SystemExit):  # noqa: BLE001 - a plugin never breaks the list
            logger.warning("plugin %s: its status function failed", self.id, exc_info=True)
            return None
        if not isinstance(said, str):
            return None
        # half a surrogate pair has no JSON, and would take the whole list with it
        said = said.encode("utf-8", "replace").decode("utf-8")
        return " ".join(said.split())[:STATUS_MAX] or None

    @property
    def data_dir(self) -> Path:
        """``.azimut/plugin-data/<id>/``, owner-only. Read on each use, so a workspace
        moved while Azimut runs takes the plugin's data with it."""
        path = config.plugin_data_dir() / self.id
        path.mkdir(parents=True, exist_ok=True)
        for directory in (path.parent, path):
            _owner_only(directory, 0o700)
        return path

    def case_dir(self, case_id: str) -> Path:
        """``<case>/azimut/.plugins/<id>/``, created on first ask: the plugin's scripts, outputs and memory of one
        case. It goes with the case when the case is deleted, no bundle or export carries it, and deleting the
        case's entities leaves it. ``ValueError`` for a case that is not there, or a folder that would lie
        outside the case (a link pointing away)."""
        from .workspace import Case, CaseError, ensure_dir

        if not isinstance(case_id, str):
            raise ValueError("a case id is a string")
        try:
            case = Case.locate(case_id)
            folder = case.resolve_inside(layout.PLUGINS_DIR)
            path = case.resolve_inside(f"{layout.PLUGINS_DIR}/{self.id}")
        except CaseError as exc:
            raise ValueError(f"no folder for this plugin in case {case_id!r}: {exc}") from exc
        if path.parent != folder or folder != layout.plugins_dir(case.path).resolve():
            raise ValueError("a plugin's folder stays inside the case")
        return ensure_dir(path)

    def _secret_path(self, name: str) -> Path:
        if not isinstance(name, str) or not SECRET_NAME.match(name):
            raise ValueError("a secret's name is 1 to 64 letters, digits, dashes or underscores")
        return self.data_dir / "secrets" / name

    def read_secret(self, name: str) -> str | None:
        """The secret of that name, or ``None`` when none was written."""
        try:
            return self._secret_path(name).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None

    def write_secret(self, name: str, value: str | None) -> None:
        """Keep ``value`` under ``name``, owner-only and whole; ``None`` deletes it."""
        path = self._secret_path(name)
        if value is None:
            path.unlink(missing_ok=True)
            return
        if not isinstance(value, str):
            raise TypeError("a secret is a string")
        data = value.encode("utf-8")
        if len(data) > SECRET_MAX_BYTES:
            raise ValueError(f"a secret is {SECRET_MAX_BYTES // 1024} KB at most")
        config.write_private(path, data)


def _stop_hosts(hosts: Iterable[PluginHost | None]) -> None:
    """Call each stopped plugin's ``on_stop`` functions, outside the registry's lock:
    one may take a moment to end a process."""
    for host in hosts:
        if host is None:
            continue
        for fn in list(host._stops):
            try:
                fn()
            except (Exception, SystemExit):  # noqa: BLE001 - one plugin never stops another
                logger.warning("plugin %s: a stop function failed", host.id, exc_info=True)


def _owner_only(path: Path, mode: int) -> None:
    """chmod, where the platform has it (Windows scopes the user's folder by ACL)."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


@dataclass
class Loaded:
    """A plugin serving: its routes mounted, its signed files served."""

    found: Found
    #: Its manifest, read from the bytes its signature was checked against.
    manifest: Manifest
    host: PluginHost
    #: Where its files are served from: its folder, or a pip plugin's package.
    root: Path
    #: The list its files were checked against when it loaded.
    signed: pluginsign.Signed
    #: Whether its Python ran, which is what makes a replacement wait for a restart.
    imported: bool
    #: The disk identity each file had when its bytes last matched the signature, by
    #: path, which lets a browser keep its copy without the file being read again.
    verified: dict[str, tuple[int, ...]] = field(default_factory=dict)


class _SignedSource(importlib.abc.Loader):
    """Runs a module from the bytes its plugin's signature was checked against, never
    from the disk again, and never from a ``.pyc``."""

    def __init__(self, source: bytes, origin: Path) -> None:
        self.source = source
        self.origin = origin

    def create_module(self, spec: ModuleSpec) -> ModuleType | None:
        return None

    def exec_module(self, module: ModuleType) -> None:
        code = compile(self.source, str(self.origin), "exec", dont_inherit=True)
        exec(code, module.__dict__)  # noqa: S102 - a signed plugin's own module


class _SignedFinder(importlib.abc.MetaPathFinder):
    """Finds a plugin's modules among its checked sources, first on `sys.meta_path`.

    A name under the plugin's package that the signature does not list is no module:
    the import stops here rather than looking for one on disk.
    """

    def __init__(self, name: str, base: Path, sources: dict[str, bytes]) -> None:
        self.name = name
        self.base = base
        self.sources = sources

    def find_spec(
        self, fullname: str, path: Any = None, target: ModuleType | None = None
    ) -> ModuleSpec | None:
        if fullname != self.name and not fullname.startswith(f"{self.name}."):
            return None
        parts = fullname.split(".")
        package = "/".join([*parts, "__init__.py"])
        single = "/".join(parts) + ".py"
        if package in self.sources:
            relative, is_package = package, True
        elif single in self.sources:
            relative, is_package = single, False
        else:
            raise ModuleNotFoundError(
                f"No module named {fullname!r} among the plugin's signed files", name=fullname
            )
        origin = self.base.joinpath(*relative.split("/"))
        spec = ModuleSpec(
            fullname, _SignedSource(self.sources[relative], origin), origin=str(origin),
            is_package=is_package,
        )
        spec.has_location = True
        if is_package:
            spec.submodule_search_locations = [str(origin.parent)]
        return spec


class Registry:
    """The plugins this process loaded, and the routes they answer on.

    One for the process, like the workspace it serves, held under a lock: loading
    checks a plugin's signature, imports and runs its code, and Settings may switch
    one while a request to another is being answered. A plugin's ``on_stop``
    functions run once the lock is let go.
    """

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.loaded: dict[str, Loaded] = {}
        #: Switched off since they loaded: their Python stays imported, and switching
        #: them on again mounts them as they were, once their files check out again.
        self.resting: dict[str, Loaded] = {}
        #: Why each plugin that was asked to load did not.
        self.errors: dict[str, str] = {}
        #: The module each plugin's Python was imported as in this run, the files it
        #: was imported from, and the finder that serves its signed sources.
        self.imported: dict[str, ModuleType] = {}
        self.imported_files: dict[str, dict[str, tuple[str, int]]] = {}
        self.finders: dict[str, _SignedFinder] = {}
        #: Replaced or removed after their Python ran: they wait for a restart.
        self.stale: set[str] = set()
        #: Mounted at ``/api/plugins`` (`server.create_app`): one mount per plugin
        #: loaded, swapped whole so a request never sees a list half changed.
        self.routes = Router()

    def _remount(self) -> None:
        mounts: list[BaseRoute] = [
            Mount(f"/{plugin_id}", app=item.host.router)
            for plugin_id, item in sorted(self.loaded.items())
        ]
        self.routes.routes = mounts

    def load(self, plugin_id: str, found: Found | None = None) -> None:
        """Load a plugin found on disk, or say why not in `errors`. Never raises.

        Its files are checked against its signature every time, a plugin switched off
        and on again included: a file edited since is caught here.
        """
        with self.lock:
            if plugin_id in self.loaded or plugin_id in self.stale:
                return
            self.errors.pop(plugin_id, None)
            item = found if found is not None else discover().get(plugin_id)
            if item is None:
                return
            try:
                if plugin_id in self.resting:
                    # left resting when its files fail the check, so a copy put back as
                    # it was signed wakes the same Python rather than registering it again
                    self.loaded[plugin_id] = self._wake(item, self.resting[plugin_id])
                    del self.resting[plugin_id]
                else:
                    self.loaded[plugin_id] = self._start(item)
            except PluginError as exc:
                self.errors[plugin_id] = str(exc)
            except (Exception, SystemExit) as exc:  # noqa: BLE001 - the app runs on
                logger.warning("plugin %s did not load", plugin_id, exc_info=True)
                self.errors[plugin_id] = f"{type(exc).__name__}: {exc}"[:500]
            self._remount()

    def _checked(self, item: Found) -> tuple[Manifest, Path, pluginsign.Snapshot]:
        """The plugin's files checked against its signature, and its manifest read again
        from the bytes that were checked: nothing read before the check decides what
        loads."""
        if item.error or item.manifest is None or item.root is None:
            raise PluginError(item.error or "its manifest cannot be read")
        if item.manifest.api not in API_VERSIONS:
            raise PluginError(api_refusal(item.manifest.api))
        try:
            snapshot = pluginsign.check_folder(item.root, item.manifest.id, item.manifest.version)
        except pluginsign.SignatureRefused as exc:
            raise PluginError(str(exc)) from exc
        manifest = verified_manifest(snapshot, pip=item.source == "pip")
        if (manifest.id, manifest.version) != (item.manifest.id, item.manifest.version):
            raise PluginError("its manifest changed while it was read")
        if manifest.api not in API_VERSIONS:
            raise PluginError(api_refusal(manifest.api))
        if manifest.ui and manifest.ui not in snapshot.signed.files:
            raise PluginError(f"its ui file {manifest.ui} is missing")
        return manifest, item.root, snapshot

    def _wake(self, item: Found, resting: Loaded) -> Loaded:
        """A plugin switched on again: the same Python, if its files are still the ones
        it was loaded from, wherever they are now (a workspace opened since, a move)."""
        manifest, root, snapshot = self._checked(item)
        if snapshot.signed.files != resting.signed.files:
            self.stale.add(item.id)
            raise PluginError(RESTART)
        resting.found = item
        resting.root = root
        resting.signed = snapshot.signed
        resting.manifest = manifest
        resting.verified.clear()
        return resting

    def _start(self, item: Found) -> Loaded:
        manifest, root, snapshot = self._checked(item)
        module: ModuleType | None = None
        if item.source == "pip" and item.module:
            module = self._import_signed(
                item.id, item.module, root.parent, snapshot, prefix=f"{item.module}/"
            )
        elif manifest.python:
            module = self._import_signed(item.id, manifest.python, root, snapshot)
        host = PluginHost(manifest.id)
        if module is not None:
            register = getattr(module, "register", None)
            if not callable(register):
                raise PluginError("its module has no register(host)")
            register(host)
        return Loaded(
            found=item, manifest=manifest, host=host, root=root, signed=snapshot.signed,
            imported=module is not None,
        )

    def _import_signed(
        self,
        plugin_id: str,
        name: str,
        base: Path,
        snapshot: pluginsign.Snapshot,
        prefix: str = "",
    ) -> ModuleType:
        """The plugin's module, run from its checked sources under its own name.

        A folder plugin's name must be free: importing over Azimut's own modules, a
        library's or another plugin's would replace them for everyone. A pip plugin's
        is its package's, which must not have been imported already, unchecked. A
        module this run imported already is used again only while its files are the
        ones it was imported from; a plugin signed again since waits for a restart.
        """
        known = self.imported.get(plugin_id)
        if known is not None:
            if self.imported_files.get(plugin_id) != snapshot.signed.files:
                self.stale.add(plugin_id)
                raise PluginError(RESTART)
            return known
        sources = {prefix + path: data for path, data in snapshot.sources.items()}
        if f"{name}/__init__.py" not in sources and f"{name}.py" not in sources:
            raise PluginError(f"its module {name} is not in its folder")
        if prefix and name in sys.modules:
            raise PluginError(f"its package {name} was imported before its signature was checked")
        if not prefix and _module_taken(name):
            raise PluginError(f"its module name {name} is already taken: rename the module")
        finder = _SignedFinder(name, base, sources)
        sys.meta_path.insert(0, finder)
        try:
            module = importlib.import_module(name)
        except BaseException:
            sys.meta_path.remove(finder)
            _drop_module(name)
            raise
        self.imported[plugin_id] = module
        self.imported_files[plugin_id] = snapshot.signed.files
        self.finders[plugin_id] = finder
        return module

    def _unload_locked(self, plugin_id: str) -> PluginHost | None:
        item = self.loaded.pop(plugin_id, None)
        self.errors.pop(plugin_id, None)
        if item is None:
            return None
        if item.imported:
            self.resting[plugin_id] = item
        self._remount()
        return item.host

    def _forget_locked(self, plugin_id: str) -> PluginHost | None:
        item = self.loaded.pop(plugin_id, None)
        self.resting.pop(plugin_id, None)
        self.errors.pop(plugin_id, None)
        if plugin_id in self.imported:
            self.stale.add(plugin_id)
        self._remount()
        return item.host if item is not None else None

    def unload(self, plugin_id: str) -> None:
        """Stop serving a plugin. Its Python, if it ran, rests until it is switched on."""
        with self.lock:
            host = self._unload_locked(plugin_id)
        _stop_hosts([host])

    def refuse(self, plugin_id: str, reason: str, instance: Loaded) -> None:
        """Stop serving ``instance``, whose file no longer matches its signature, saying
        why. Only that instance: a copy installed in the meantime keeps serving."""
        with self.lock:
            if self.loaded.get(plugin_id) is not instance:
                return
            host = self._unload_locked(plugin_id)
            self.errors[plugin_id] = reason
        _stop_hosts([host])

    def forget(self, plugin_id: str) -> None:
        """A plugin's files were replaced or removed: stop serving them, and have a
        plugin whose Python already ran wait for a restart."""
        with self.lock:
            host = self._forget_locked(plugin_id)
        _stop_hosts([host])

    def settle_workspace(self, found: dict[str, Found], enabled: list[str]) -> None:
        """Serve the plugins of the workspace just opened, and stop the last one's.

        A plugin the workspace does not switch on stops, as does a folder plugin loaded
        from another workspace's folder, unless the workspace opened holds the very same
        files (a move carried them): that one runs on from there without stopping. Then
        the plugins it switches on load: one whose Python already ran wakes if its files
        are the ones it ran from, and waits for a restart otherwise.
        """
        hosts: list[PluginHost | None] = []
        with self.lock:
            base = config.plugins_dir()
            # the reasons belonged to the last workspace's copies
            self.errors.clear()
            for plugin_id in list(self.loaded):
                item = self.loaded[plugin_id]
                moved = item.found.source == "folder" and not _inside(item.root, base)
                if plugin_id in enabled and (not moved or self._rebase(item, found.get(plugin_id))):
                    continue
                hosts.append(self._unload_locked(plugin_id))
        _stop_hosts(hosts)
        for plugin_id in enabled:
            if plugin_id in found:
                self.load(plugin_id, found[plugin_id])

    def _rebase(self, item: Loaded, fresh: Found | None) -> bool:
        """Point ``item`` at ``fresh``, the copy of it in the workspace just opened, when
        every file there is one it was loaded from."""
        if fresh is None or fresh.source != "folder" or fresh.error or fresh.root is None:
            return False
        try:
            manifest, root, snapshot = self._checked(fresh)
        except PluginError:
            return False
        if snapshot.signed.files != item.signed.files:
            return False
        item.found = fresh
        item.root = root
        item.manifest = manifest
        item.signed = snapshot.signed
        item.verified.clear()
        self._remount()
        return True

    def stop_all(self) -> None:
        """Azimut is quitting: every plugin serving stops, its ``on_stop`` called."""
        with self.lock:
            hosts = [self._unload_locked(plugin_id) for plugin_id in list(self.loaded)]
        _stop_hosts(hosts)

    def served(self, plugin_id: str) -> Loaded | None:
        """A loaded plugin, whose files may be served, None for any other."""
        return self.loaded.get(plugin_id)

    def _reset_for_tests(self) -> None:
        """Back to a process that loaded nothing, for tests. Imported modules leave
        `sys.modules` and their finders `sys.meta_path`; the router stays the one every
        app mounted. No ``on_stop`` runs."""
        with self.lock:
            for module in self.imported.values():
                _drop_module(module.__name__)
            for finder in self.finders.values():
                if finder in sys.meta_path:
                    sys.meta_path.remove(finder)
            self.loaded.clear()
            self.resting.clear()
            self.errors.clear()
            self.imported.clear()
            self.imported_files.clear()
            self.finders.clear()
            self.stale.clear()
            self._remount()


#: Why a plugin whose Python already ran from other files does not load again.
RESTART = "its files changed since it last ran: restart Azimut"


def _inside(path: Path, base: Path) -> bool:
    try:
        return path.resolve().is_relative_to(base.resolve())
    except OSError:
        return False


def verified_manifest(snapshot: pluginsign.Snapshot, *, pip: bool) -> Manifest:
    """The manifest read from the bytes a signature was checked against: the plugin's
    ``plugin.json``, else a pip package's ``PLUGIN`` in its ``__init__.py``."""
    try:
        if snapshot.manifest is not None:
            raw = json.loads(snapshot.manifest.decode("utf-8"))
        elif pip and "__init__.py" in snapshot.sources:
            raw = _literal_plugin(snapshot.sources["__init__.py"].decode("utf-8"))
        else:
            raise PluginError("its plugin.json is not among its signed files")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PluginError("its plugin.json is not valid JSON") from exc
    return parse_manifest(raw, pip=pip)


def _drop_module(name: str) -> None:
    """A module and its submodules out of `sys.modules`."""
    for key in [key for key in sys.modules if key == name or key.startswith(f"{name}.")]:
        del sys.modules[key]


def _module_taken(name: str) -> bool:
    if name in sys.modules:
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return True


REGISTRY = Registry()


# -- what Settings › Plugins and `/api/plugins` read and do ----------------------


def enabled_ids() -> list[str]:
    """The ids the analyst switched on, as settings.json holds them."""
    raw = config.load_settings().get("plugins_enabled")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if valid_id(item)]


def _set_enabled(plugin_id: str, on: bool) -> None:
    def mutate(settings: dict[str, Any]) -> None:
        raw = settings.get("plugins_enabled")
        ids = [item for item in raw if isinstance(item, str)] if isinstance(raw, list) else []
        ids = [item for item in ids if item != plugin_id]
        if on:
            ids.append(plugin_id)
        settings["plugins_enabled"] = ids

    config.update_settings(mutate)


def ui_address(loaded: Loaded) -> str | None:
    """Where the tab imports a loaded plugin's UI from: under its version, so a
    replacement never runs beside the modules the browser kept of the copy before."""
    manifest = loaded.manifest
    if not manifest.ui:
        return None
    return f"/plugins/{loaded.found.id}/{quote(manifest.version)}/{quote(manifest.ui)}"


def _entry(item: Found, enabled: set[str]) -> dict[str, Any]:
    manifest = item.manifest
    loaded = REGISTRY.loaded.get(item.id)
    stale = item.id in REGISTRY.stale
    # Waiting for a restart is said by `restart`; what is wrong with the copy on disk
    # (unsigned, say), which a restart would not mend, is still said here.
    error = item.error or (None if stale else REGISTRY.errors.get(item.id))
    if error is None and manifest is not None and manifest.api not in API_VERSIONS:
        error = api_refusal(manifest.api)
    return {
        "id": item.id,
        "name": manifest.name if manifest else item.id,
        "version": manifest.version if manifest else "",
        "api": manifest.api if manifest else None,
        "description": manifest.description if manifest else "",
        "source": item.source,
        "enabled": item.id in enabled,
        "loaded": loaded is not None,
        "error": None if loaded is not None else error,
        "restart": stale,
        "status": loaded.host.status() if loaded is not None else None,
        "ui": ui_address(loaded) if loaded is not None else None,
    }


def listing() -> dict[str, Any]:
    """Every plugin installed, switched on or not, and the API versions this Azimut has."""
    enabled = set(enabled_ids())

    def by_name(item: Found) -> tuple[str, str]:
        return ((item.manifest.name if item.manifest else item.id).lower(), item.id)

    ordered = sorted(discover().values(), key=by_name)
    return {
        "api_versions": list(API_VERSIONS),
        "plugins": [_entry(item, enabled) for item in ordered],
    }


def installed_versions() -> dict[str, str]:
    """The version of each plugin installed, on or off, by its id."""
    return {item.id: item.manifest.version for item in discover().values() if item.manifest and item.manifest.version}


def enable(plugin_id: str) -> dict[str, Any]:
    """Switch a plugin on, and load it now. One that cannot load stays on, listed
    with its error, so replacing it with a working copy is all it takes."""
    item = discover().get(plugin_id)
    if item is None:
        raise PluginMissing(f"no plugin {plugin_id} is installed")
    if item.error or item.manifest is None:
        raise PluginError(item.error or "its manifest cannot be read")
    if item.manifest.api not in API_VERSIONS:
        raise PluginError(api_refusal(item.manifest.api))
    _set_enabled(plugin_id, True)
    REGISTRY.load(plugin_id, item)
    return listing()


def disable(plugin_id: str) -> dict[str, Any]:
    """Switch a plugin off, and stop serving it now."""
    _set_enabled(plugin_id, False)
    REGISTRY.unload(plugin_id)
    return listing()


def remove(plugin_id: str) -> dict[str, Any]:
    """Delete a folder plugin. What it saved in its data folder stays, for a reinstall.

    The folder is renamed aside first, which Windows allows while a file of it is open
    and refuses otherwise: a refusal changes nothing, and the plugin serves on.
    """
    item = discover().get(plugin_id)
    if item is None:
        raise PluginMissing(f"no plugin {plugin_id} is installed")
    if item.source != "folder" or item.root is None:
        raise PluginError("it was installed with pip: uninstall it with pip")
    try:
        dirswap.discard(item.root)
    except OSError as exc:
        raise PluginError(f"its folder could not be removed ({exc.strerror or exc})") from exc
    REGISTRY.forget(plugin_id)
    _set_enabled(plugin_id, False)
    return listing()


def workspace_opened() -> None:
    """Serve the plugins the workspace just opened switches on, and stop the others.

    Called by `workspace.open_workspace`, which every open goes through: startup, a
    lock another Azimut let go, Take it anyway, Use this folder, the default folder
    and a move. A plugin that fails is listed with its error, and nothing here stops
    the workspace from opening.
    """
    try:
        _sweep_leftovers()
        REGISTRY.settle_workspace(discover(), enabled_ids())
    except Exception:  # noqa: BLE001 - plugins never stop a workspace from opening
        logger.warning("plugins were not loaded", exc_info=True)


def stop_all() -> None:
    """Azimut is quitting: each plugin's ``on_stop`` runs (`server.create_app`)."""
    try:
        REGISTRY.stop_all()
    except Exception:  # noqa: BLE001 - quitting goes on
        logger.warning("plugins were not all stopped", exc_info=True)


def _sweep_leftovers() -> None:
    """Delete what an install or a remove left when Windows held a file."""
    try:
        entries = list(config.plugins_dir().iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.name.startswith(LEFTOVER_PREFIXES) and entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry, ignore_errors=True)


# -- installing from a zip ---------------------------------------------------------


def _member_parts(info: zipfile.ZipInfo) -> list[str] | None:
    """A member's path as its parts, None for one left out (what archivers, Python and
    file managers add), refused when it could land outside the plugin's folder or on a
    name a system cannot hold."""
    name = info.filename.replace("\\", "/")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise PluginError(f"the zip holds an absolute path ({info.filename})")
    parts = [part for part in name.split("/") if part]
    if not parts:
        return None
    if parts[0] in SKIPPED_ROOTS or parts[-1] in SKIPPED_NAMES or SKIPPED_DIRS & set(parts):
        return None
    if any(part in (".", "..") for part in parts):
        raise PluginError(f"the zip holds a path that climbs out of its folder ({info.filename})")
    if (problem := name_problem(["/".join(parts)])) is not None:
        raise PluginError(f"the zip holds {problem}")
    mode = (info.external_attr >> 16) & 0o170000
    if mode == 0o120000:
        raise PluginError(f"the zip holds a link ({info.filename})")
    # bit 0 is classic encryption, bit 6 the strong kind; zipfile reads neither here
    if info.flag_bits & 0x41:
        raise PluginError("the zip is encrypted")
    return parts


def _damaged(where: str) -> PluginError:
    return PluginError(f"the zip is damaged, or packed in a way Azimut cannot read ({where})")


def _read_zip(
    archive: zipfile.ZipFile,
) -> tuple[list[tuple[zipfile.ZipInfo, list[str]]], Manifest]:
    """Each member to write, by its path inside the plugin's folder, and the manifest.

    The zip holds one folder, the plugin, or the plugin's files at its top.
    """
    infos = archive.infolist()
    if len(infos) > MAX_MEMBERS:
        raise PluginError(f"the zip holds more than {MAX_MEMBERS} files")
    members = [(info, parts) for info in infos if (parts := _member_parts(info)) is not None]
    if not members:
        raise PluginError("the zip is empty")
    if (problem := name_problem("/".join(parts) for _, parts in members)) is not None:
        raise PluginError(f"the zip holds {problem}")
    if sum(info.file_size for info, _ in members) > MAX_UNPACKED_BYTES:
        raise PluginError(f"the zip unpacks to more than {MAX_UNPACKED_BYTES // 2**20} MB")
    at_top = [info for info, parts in members if parts == [MANIFEST] and not info.is_dir()]
    if at_top:
        strip = 0
        manifest_info = at_top[0]
    else:
        tops = {parts[0] for _, parts in members}
        nested = [
            info for info, parts in members if len(parts) == 2 and parts[1] == MANIFEST and not info.is_dir()
        ]
        if len(tops) != 1 or not nested:
            raise PluginError("the zip must hold one plugin folder, or plugin.json at its top")
        strip = 1
        manifest_info = nested[0]
    if manifest_info.file_size > MANIFEST_MAX_BYTES:
        raise PluginError("its plugin.json is too large")
    try:
        data = archive.read(manifest_info)
    except DAMAGED as exc:
        raise _damaged(MANIFEST) from exc
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PluginError("its plugin.json is not valid JSON") from exc
    manifest = parse_manifest(raw)
    kept = [(info, parts[strip:]) for info, parts in members if parts[strip:]]
    return kept, manifest


def _unpack(
    archive: zipfile.ZipFile, members: list[tuple[zipfile.ZipInfo, list[str]]], into: Path
) -> None:
    """Write the members into a new folder, refusing a second member of one name."""
    into.mkdir()
    for info, parts in members:
        target = into.joinpath(*parts)
        where = "/".join(parts)
        try:
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise PluginError(f"the zip could not be unpacked at {where}") from exc
        try:
            with archive.open(info) as source, open(target, "xb") as out:
                shutil.copyfileobj(source, out, 1024 * 1024)
        except FileExistsError as exc:
            raise PluginError(f"the zip holds {where} twice") from exc
        except DAMAGED as exc:
            raise _damaged(where) from exc
        except OSError as exc:
            raise PluginError(f"the zip could not be unpacked at {where}") from exc


#: One install puts its copy in place at a time, so what it checked of the copy there holds.
_INSTALLING = threading.Lock()


def install(
    file: IO[bytes],
    *,
    replace: bool = False,
    enable: bool = False,
    only: str | None = None,
    accept: Callable[[Found | None, Manifest], None] | None = None,
) -> dict[str, Any]:
    """Install a plugin from a zip into ``plugins/<id>/``, and switch it on if asked.
    ``only`` names the one id the zip may hold, for a zip fetched under that name.
    ``accept`` is given the copy in place, read again just before it would be replaced,
    and the one on its way; it raises to refuse.

    Every member is checked before anything is written: no absolute path, no path
    that climbs out, no link, no name one of the three systems cannot hold, within
    the size caps. It unpacks into a new folder beside the others, where its
    signature is checked byte for byte and its manifest read from the bytes checked,
    before it takes any place. An installed plugin of the same id is replaced only
    when ``replace`` says so, by renaming it aside, moving the new one in and
    deleting the old one last, which Windows allows while it still holds a file of
    it. Until that swap succeeds nothing has changed: a refused one leaves the
    installed copy serving.
    """
    try:
        archive = zipfile.ZipFile(file)
    except (zipfile.BadZipFile, OSError) as exc:
        raise PluginError("this file is not a zip") from exc
    with archive:
        members, manifest = _read_zip(archive)
        if only is not None and manifest.id != only:
            raise PluginError(f"the zip holds {manifest.id}, not {only}")
        if manifest.api not in API_VERSIONS:
            raise PluginError(api_refusal(manifest.api))
        if any(item.id == manifest.id for item in _pip_plugins()):
            raise PluginError(f"a plugin installed with pip already has the id {manifest.id}")
        known = discover().get(manifest.id)
        base = config.plugins_dir()
        base.mkdir(parents=True, exist_ok=True)
        _owner_only(base, 0o700)
        target = base / manifest.id
        if target.exists() and not replace:
            installed = known.manifest if known is not None else None
            named = f"{installed.name} {installed.version}" if installed else manifest.id
            raise PluginExists(
                f"{named} is installed already", plugin_id=manifest.id,
                installed=installed.version if installed else "", offered=manifest.version,
            )
        staging = base / f".incoming-{manifest.id}-{os.urandom(4).hex()}"
        try:
            _unpack(archive, members, staging)
            try:
                snapshot = pluginsign.check_folder(staging, manifest.id, manifest.version)
            except pluginsign.SignatureRefused as exc:
                raise PluginError(str(exc)) from exc
            if verified_manifest(snapshot, pip=False) != manifest:
                raise PluginError("its plugin.json changed while it was read")
            _check_files(snapshot, manifest)
            with _INSTALLING:
                if accept is not None:
                    accept(_read_folder(target) if target.exists() else None, manifest)
                try:
                    dirswap.swap_in(staging, target)
                except OSError as exc:
                    raise PluginError(
                        "the installed copy could not be replaced, something holds one of its files"
                    ) from exc
        finally:
            if staging.exists():
                dirswap.rmtree(staging)
    # the copy it was serving is gone: its Python, if it ran, waits for a restart
    REGISTRY.forget(manifest.id)
    if enable:
        _set_enabled(manifest.id, True)
    if manifest.id in enabled_ids():
        REGISTRY.load(manifest.id)
    return {**listing(), "installed": manifest.id}


def _check_files(snapshot: pluginsign.Snapshot, manifest: Manifest) -> None:
    files = snapshot.signed.files
    if manifest.python and f"{manifest.python}.py" not in files and (
        f"{manifest.python}/__init__.py" not in files
    ):
        raise PluginError(f"its module {manifest.python} is not in the zip")
    if manifest.ui and manifest.ui not in files:
        raise PluginError(f"its ui file {manifest.ui} is not in the zip")


# -- serving a plugin's files ----------------------------------------------------------


@dataclass(frozen=True)
class Served:
    """A file of a loaded plugin to answer with: its ETag, the SHA-256 it was signed
    with, and its bytes, or None when the browser's copy, of that ETag, is current."""

    etag: str
    data: bytes | None


def _identity(stat: os.stat_result) -> tuple[int, ...]:
    """What changes when a file is written: its size, its times, and the inode it is."""
    return (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino, stat.st_dev)


def _etag_matches(header: str | None, etag: str) -> bool:
    if not header:
        return False
    tags = [tag.strip().removeprefix("W/") for tag in header.split(",")]
    return "*" in tags or etag in tags


def served_file(
    plugin_id: str, version: str, path: str, if_none_match: str | None = None
) -> Served | None:
    """A file of a loaded plugin, as it was signed, or None: nothing hidden, nothing
    outside its folder, nothing its signature does not list, nothing of a plugin that
    is not loaded, nothing under another version than the one loaded.

    Bytes sent are read once and checked against the signature first, so a file edited
    after the plugin loaded is never served: that instance stops, and Settings ›
    Plugins says why. A browser holding the copy of the signed hash (its ETag) hears
    304 while the file keeps the identity it had when its bytes last matched, so it is
    neither read nor hashed again.
    """
    loaded = REGISTRY.served(plugin_id)
    if loaded is None or not path or version != loaded.manifest.version:
        return None
    parts = path.split("/")
    if any(
        part in ("", ".", "..") or part.startswith(".") or part in SKIPPED_DIRS or UNPORTABLE.search(part)
        for part in parts
    ):
        return None
    signed = loaded.signed.files.get(path)
    if signed is None:
        return None
    etag = f'"{signed[0]}"'
    try:
        base = loaded.root.resolve()
        candidate = base.joinpath(*parts).resolve()
        if not candidate.is_relative_to(base) or not candidate.is_file():
            return None
        before = _identity(candidate.stat())
        if _etag_matches(if_none_match, etag) and loaded.verified.get(path) == before:
            return Served(etag=etag, data=None)
        data = candidate.read_bytes()
        after = _identity(candidate.stat())
    except (OSError, RuntimeError):
        return None
    if not pluginsign.matches(loaded.signed, path, data):
        REGISTRY.refuse(plugin_id, f"a file changed after it was signed ({path})", loaded)
        return None
    if after == before:
        loaded.verified[path] = after
    return Served(etag=etag, data=data)


def media_type(path: str) -> str:
    return MEDIA_TYPES.get(Path(path).suffix.lower(), "application/octet-stream")
