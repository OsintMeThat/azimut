"""A plugin's signature: which files it is made of, and whether to believe it.

Azimut runs only a plugin signed by a key it trusts (`TRUSTED_KEYS`). A signed plugin
carries two files beside its own:

- ``plugin-files.json``, every file of the plugin by its path inside the plugin's
  folder (pip: its package's), with its SHA-256 and size, and the plugin's id and
  version. These bytes are what is signed, read as they are, never re-serialised.
- ``plugin.sig``, the Ed25519 signature of those bytes, base64, as the release
  manifests carry theirs (`engine/releasesign.py`, whose key reader this shares).

Every file of the folder must be listed, with its hash, and nothing else may be there:
a file added, removed or changed after signing refuses the plugin. Two things are
left out on both sides, the signer's and the reader's: ``__pycache__`` folders, since
pip writes them on install and Azimut never runs one (`plugins.py` imports a plugin's
Python from the bytes checked here), and the litter of ``.DS_Store``, ``Thumbs.db`` and
``desktop.ini`` a file manager drops.

`check_listing` is the cheap reading, for the list in Settings: the signature, the
names and the sizes. `check_folder` reads every byte, at an install and at every load,
and hands back the verified Python sources so nothing is read twice.

``scripts/sign_plugin.py`` makes the key and signs a plugin with it. The private key
stays off the repository, as the release key does. Azimut is AGPL, so a fork can drop
this check: it keeps a plugin nobody vouched for off a user's machine and marks the
official ones. It is not DRM.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from cryptography.exceptions import InvalidSignature

from .engine import releasesign

FILES = "plugin-files.json"
SIGNATURE = "plugin.sig"
MANIFEST = "plugin.json"
FORMAT = 1
KIND = "azimut-plugin-files"

#: The public halves of the keys whose plugins this Azimut runs: base64 of the 32 raw
#: bytes, as ``scripts/sign_plugin.py public-key`` prints them, one line each with its
#: id and the day it was made, as `releasesign.TRUSTED_KEYS` writes them. Empty, every
#: plugin is refused, said in Settings › Plugins. The maintainer's plugin key goes here.
TRUSTED_KEYS: tuple[str, ...] = (
    "diCG4DpzfMEgu3leWFc7X9ch2F9ZDvipSZWGGZVbEXg=",  # id bdafd917, made 2026-12-13
)

#: Left out on both sides: what pip writes on install and what file managers drop.
IGNORED_DIRS = frozenset({"__pycache__"})
IGNORED_NAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})

FILES_LIMIT = 4 * 1024 * 1024
SIGNATURE_LIMIT = 1024
MAX_FILES = 5000
_SHA256 = re.compile(r"[0-9a-f]{64}")


class SignatureRefused(ValueError):
    """A plugin whose files cannot be believed, with a reason to show as it is."""


def entries(root: Path) -> list[str]:
    """Every file of a plugin by its path inside ``root``, with ``/``, sorted: what a
    signature lists, the two signature files and the left-out ones aside. A link
    inside the folder is refused, since what it points at is no file of the plugin."""
    found: list[str] = []
    for directory, subdirs, names in os.walk(root, followlinks=False):
        here = Path(directory)
        for name in subdirs:
            if (here / name).is_symlink():
                raise SignatureRefused(f"it holds a link ({_relative(root, here / name)})")
        subdirs[:] = sorted(name for name in subdirs if name not in IGNORED_DIRS)
        for name in names:
            path = here / name
            if path.is_symlink():
                raise SignatureRefused(f"it holds a link ({_relative(root, path)})")
            relative = _relative(root, path)
            if relative in (FILES, SIGNATURE) or name in IGNORED_NAMES:
                continue
            found.append(relative)
        if len(found) > MAX_FILES:
            raise SignatureRefused(f"it holds more than {MAX_FILES} files")
    return sorted(found)


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def build(plugin_id: str, version: str, files: dict[str, tuple[str, int]]) -> bytes:
    """The bytes a signature covers: the id, the version, and each file's hash and size."""
    body = {
        "format": FORMAT,
        "kind": KIND,
        "id": plugin_id,
        "version": version,
        "files": {path: {"sha256": digest, "size": size} for path, (digest, size) in sorted(files.items())},
    }
    return (json.dumps(body, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _signature(text: bytes) -> bytes:
    if len(text) > SIGNATURE_LIMIT:
        raise SignatureRefused("its signature is not readable")
    try:
        raw = base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SignatureRefused("its signature is not readable") from exc
    if len(raw) != 64:
        raise SignatureRefused("its signature is not readable")
    return raw


def authenticate(listed: bytes, signature: bytes, keys: Iterable[str] | None = None) -> str:
    """The id of the trusted key that signed ``listed``, or SignatureRefused."""
    trusted = list(TRUSTED_KEYS if keys is None else keys)
    if not trusted:
        raise SignatureRefused("this copy of Azimut trusts no plugin signing key yet")
    if len(listed) > FILES_LIMIT:
        raise SignatureRefused("its list of files is too large to be one")
    raw = _signature(signature)
    for encoded in trusted:
        try:
            releasesign.public_key(encoded).verify(raw, listed)
            return releasesign.key_id(encoded)
        except InvalidSignature:
            continue
    raise SignatureRefused("its signature is not from a key this Azimut trusts")


@dataclass(frozen=True)
class Signed:
    """A plugin's signed list, believed: each file's hash and size, and who signed it."""

    key: str
    files: dict[str, tuple[str, int]]


@dataclass
class Snapshot:
    """A plugin folder whose every byte was checked against its signature."""

    signed: Signed
    #: Each ``.py`` file as it was hashed, for `plugins.py` to run from.
    sources: dict[str, bytes] = field(default_factory=dict)
    #: ``plugin.json`` at the plugin's top as it was hashed, which `plugins.py` reads
    #: the manifest from again; None when there is none (a pip plugin's ``PLUGIN``).
    manifest: bytes | None = None


def _parse(listed: bytes, plugin_id: str, version: str) -> dict[str, tuple[str, int]]:
    try:
        body: Any = json.loads(listed.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise SignatureRefused("its list of files is not readable") from exc
    if not isinstance(body, dict) or body.get("kind") != KIND:
        raise SignatureRefused("its list of files is not readable")
    fmt = body.get("format")
    if fmt != FORMAT or isinstance(fmt, bool):
        raise SignatureRefused("its list of files needs a newer Azimut")
    if body.get("id") != plugin_id or body.get("version") != version:
        raise SignatureRefused("its signature is for another plugin or another version")
    files = body.get("files")
    if not isinstance(files, dict) or not files:
        raise SignatureRefused("its list of files is not readable")
    parsed: dict[str, tuple[str, int]] = {}
    for path, entry in files.items():
        if not isinstance(entry, dict):
            raise SignatureRefused("its list of files is not readable")
        digest, size = entry.get("sha256"), entry.get("size")
        parts = path.split("/") if isinstance(path, str) else []
        if (
            not parts
            or any(part in ("", ".", "..") or "\\" in part for part in parts)
            or not isinstance(digest, str)
            or not _SHA256.fullmatch(digest)
            or not isinstance(size, int)
            or isinstance(size, bool)
            or size < 0
        ):
            raise SignatureRefused("its list of files is not readable")
        parsed[path] = (digest, size)
    return parsed


def _read(root: Path, name: str, limit: int) -> bytes:
    path = root / name
    try:
        if path.stat().st_size > limit:
            raise SignatureRefused(f"its {name} is too large to be one")
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise SignatureRefused("it is not signed") from exc
    except OSError as exc:
        raise SignatureRefused(f"its {name} cannot be read") from exc


def _signed(root: Path, plugin_id: str, version: str, keys: Iterable[str] | None) -> Signed:
    listed = _read(root, FILES, FILES_LIMIT)
    signature = _read(root, SIGNATURE, SIGNATURE_LIMIT)
    key = authenticate(listed, signature, keys)
    return Signed(key=key, files=_parse(listed, plugin_id, version))


def _same_names(root: Path, signed: Signed) -> list[str]:
    present = entries(root)
    added = sorted(set(present) - set(signed.files))
    if added:
        raise SignatureRefused(f"a file was added after it was signed ({added[0]})")
    gone = sorted(set(signed.files) - set(present))
    if gone:
        raise SignatureRefused(f"a file it was signed with is gone ({gone[0]})")
    return present


def check_listing(
    root: Path, plugin_id: str, version: str, keys: Iterable[str] | None = None
) -> Signed:
    """The signature, the names and the sizes: enough for the list, read in a moment.
    A change that keeps a file's size is caught by `check_folder`, at the next load."""
    signed = _signed(root, plugin_id, version, keys)
    for path in _same_names(root, signed):
        try:
            size = (root / path).stat().st_size
        except OSError as exc:
            raise SignatureRefused(f"a file it was signed with cannot be read ({path})") from exc
        if size != signed.files[path][1]:
            raise SignatureRefused(f"a file changed after it was signed ({path})")
    return signed


def check_folder(
    root: Path, plugin_id: str, version: str, keys: Iterable[str] | None = None
) -> Snapshot:
    """Every byte of the plugin against its signature, at an install and every load.

    Each file is read once: its hash is taken from the bytes kept, so the Python
    `plugins.py` runs is the Python that was checked, whatever happens on disk after.
    """
    snapshot = Snapshot(signed=_signed(root, plugin_id, version, keys))
    for path in _same_names(root, snapshot.signed):
        try:
            data = (root / path).read_bytes()
        except OSError as exc:
            raise SignatureRefused(f"a file it was signed with cannot be read ({path})") from exc
        digest, size = snapshot.signed.files[path]
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise SignatureRefused(f"a file changed after it was signed ({path})")
        if path.endswith(".py"):
            snapshot.sources[path] = data
        elif path == MANIFEST:
            snapshot.manifest = data
    return snapshot


def matches(signed: Signed, path: str, data: bytes) -> bool:
    """Whether ``data`` is the file ``path`` the plugin was signed with."""
    entry = signed.files.get(path)
    return entry is not None and len(data) == entry[1] and hashlib.sha256(data).hexdigest() == entry[0]
