"""What a save is, byte for byte.

A case has one **vault** in a place, named by twelve random hex digits. In it:

- `<save id>.azs`, one per save: a short plain header (the vault, the save, when, with which
  Azimut, and the case key locked by the password), then the sealed record: the case's name, who
  saved it, the saves it came from, what changed, a few small previews, and where its file list is;
- `<pack id>.azp`: sealed bytes, up to `PACK_SIZE` each. Files stand in them end to end, so
  neither their names, their number nor their sizes are readable from outside.

The **file list** (`Tree`) is itself an object in a pack. It names every file of the case at that
moment with its size, its SHA-256 and the stretches of packs that hold it, whichever save sent
them: a save is whole on its own, and sends only what no earlier one did.

**Keys.** A vault has one random 256-bit case key. Each record carries it wrapped by a key drawn
from the password (scrypt, 128 MiB), so any single record opens the vault, and a new password only
changes the next records. A record and a pack are each sealed under a key of their own, drawn from
the case key and a random salt (HKDF-SHA256), with AES-256-GCM; a pack is sealed in chunks bound to
their place in it, so one can be read without the rest and none can be moved, cut or swapped.

Nothing here touches a case or a network.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import struct
import unicodedata
import uuid
import zlib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from ... import __version__
from ...workspace import CaseError
from .. import updates

FORMAT = 1
SAVE_SUFFIX = ".azs"
PACK_SUFFIX = ".azp"
SAVE_MAGIC = b"AZIMUT-SAVE\0"
PACK_MAGIC = b"AZIMUT-PACK\0"

VAULT_ID = re.compile(r"^[0-9a-f]{12}$")
SAVE_ID = re.compile(r"^[0-9a-f]{12}$")
PACK_ID = re.compile(r"^[0-9a-f]{20}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_VERSION = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,39}$")

CHUNK = 1024 * 1024
#: How much of a case one pack holds. Small enough that a cut connection sends little again,
#: and far under what a GitHub release (2 GiB) or a FAT disk (4 GiB) takes in one file.
PACK_SIZE = 256 * 1024 * 1024
MAX_HEADER = 64 * 1024
#: A whole record: its header, its previews and its counts.
MAX_RECORD = 8 * 1024 * 1024
MAX_TREE = 256 * 1024 * 1024
MAX_FILES = 100_000
MAX_NAME = 120
MIN_PASSWORD = 8
MAX_PASSWORD = 1024

SCRYPT_LOG_N = 17
SCRYPT_R = 8
SCRYPT_P = 1
_SCRYPT_MAXMEM = 256 * 1024 * 1024

_SAVE_HEAD = struct.Struct(">12sHI")
_PACK_HEAD = struct.Struct(">12sHI12s20s16s")


class SaveError(CaseError):
    """A save cannot be made, read or brought back, said for the analyst in one sentence."""


class WrongPassword(SaveError):
    def __init__(self) -> None:
        super().__init__("that is not this case's password")


class NewerSave(SaveError):
    """A save from a newer Azimut than this one, which it cannot read."""

    def __init__(self, version: str = "") -> None:
        named = f"Azimut {version}" if _VERSION.match(version) else "a newer Azimut"
        super().__init__(f"this save was made with {named}; update Azimut to open it")
        self.version = version


def new_vault() -> str:
    return uuid.uuid4().hex[:12]


def new_save() -> str:
    return uuid.uuid4().hex[:12]


def new_pack() -> str:
    return uuid.uuid4().hex[:20]


def save_name(save: str) -> str:
    return f"{save}{SAVE_SUFFIX}"


def pack_name(pack: str) -> str:
    return f"{pack}{PACK_SUFFIX}"


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(value: Any, length: int | None = None) -> bytes:
    try:
        data = base64.b64decode(str(value), validate=True)
    except ValueError as exc:
        raise SaveError("this save is damaged") from exc
    if length is not None and len(data) != length:
        raise SaveError("this save is damaged")
    return data


# -- the case key ----------------------------------------------------------------------------


def new_key() -> bytes:
    return os.urandom(32)


def check_password(password: str) -> str:
    """The password as it is used: composed, so one typed on macOS opens on Windows."""
    value = unicodedata.normalize("NFC", password)
    if len(value) < MIN_PASSWORD:
        raise SaveError(f"a password needs at least {MIN_PASSWORD} characters")
    if len(value) > MAX_PASSWORD:
        raise SaveError("that password is too long")
    return value


def _password_key(password: str, salt: bytes) -> bytes:
    value = unicodedata.normalize("NFC", password).encode("utf-8")
    try:
        return hashlib.scrypt(value, salt=salt, n=1 << SCRYPT_LOG_N, r=SCRYPT_R, p=SCRYPT_P,
                              maxmem=_SCRYPT_MAXMEM, dklen=32)
    except (ValueError, OSError, MemoryError) as exc:
        raise SaveError("this computer could not work out the key") from exc


def lock_key(key: bytes, password: str, vault: str) -> dict[str, Any]:
    """The case key locked by ``password``, as a record's header carries it."""
    salt, nonce = os.urandom(16), os.urandom(12)
    locked = AESGCM(_password_key(check_password(password), salt)).encrypt(nonce, key, vault.encode())
    return {"kdf": "scrypt", "n": SCRYPT_LOG_N, "r": SCRYPT_R, "p": SCRYPT_P,
            "salt": _b64(salt), "nonce": _b64(nonce), "locked": _b64(locked)}


def unlock_key(lock: dict[str, Any], password: str, vault: str) -> bytes:
    """The case key, or `WrongPassword`. The cost asked of this computer is this format's own,
    never one the file names."""
    if (lock.get("kdf"), lock.get("n"), lock.get("r"), lock.get("p")) != (
            "scrypt", SCRYPT_LOG_N, SCRYPT_R, SCRYPT_P):
        raise NewerSave()
    salt, nonce = _unb64(lock.get("salt"), 16), _unb64(lock.get("nonce"), 12)
    try:
        return AESGCM(_password_key(password, salt)).decrypt(nonce, _unb64(lock.get("locked"), 48), vault.encode())
    except InvalidTag as exc:
        raise WrongPassword() from exc


def _own_key(key: bytes, salt: bytes, use: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=f"azimut {use} 1".encode()).derive(key)


# -- the record ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Header:
    """What anyone can read of a save: no name, no file, no person."""

    vault: str
    save: str
    at: str
    azimut: str
    lock: dict[str, Any]


@dataclass(frozen=True)
class Record:
    header: Header
    #: The sealed half, as `saving` wrote it: `case_name`, `by`, `device`, `parents`, `db_schema`,
    #: `case_schema`, `contents`, `changes`, `things`, `size`, `files`, `sent`, `cover`, `news`, `packs`, `tree`.
    data: dict[str, Any]

    @property
    def id(self) -> str:
        return self.header.save

    @property
    def at(self) -> str:
        return self.header.at

    @property
    def parents(self) -> list[str]:
        found = self.data.get("parents")
        return [one for one in found if isinstance(one, str) and SAVE_ID.match(one)] if isinstance(found, list) else []

    @property
    def packs(self) -> dict[str, int]:
        """The packs this save needs, whichever save sent them, with their size in the place."""
        found = self.data.get("packs")
        if not isinstance(found, dict):
            raise SaveError("this save is damaged")
        out = {}
        for name, size in found.items():
            if not PACK_ID.match(str(name)) or not _size(size):
                raise SaveError("this save is damaged")
            out[str(name)] = int(size)
        return out


def _size(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def seal_record(key: bytes, header: Header, data: dict[str, Any]) -> bytes:
    said = json.dumps({"vault": header.vault, "save": header.save, "at": header.at, "azimut": header.azimut,
                       "lock": header.lock}, sort_keys=True).encode("utf-8")
    plain = _SAVE_HEAD.pack(SAVE_MAGIC, FORMAT, len(said)) + said
    salt, nonce = os.urandom(16), os.urandom(12)
    body = zlib.compress(json.dumps(data, ensure_ascii=False).encode("utf-8"), 6)
    sealed = AESGCM(_own_key(key, salt, "record")).encrypt(nonce, body, plain + salt)
    out = plain + salt + nonce + sealed
    if len(out) > MAX_RECORD:
        raise SaveError("this case has too much to say in one save")
    return out


def _split(raw: bytes) -> tuple[Header, int]:
    if len(raw) < _SAVE_HEAD.size or len(raw) > MAX_RECORD:
        raise SaveError("this save is damaged")
    magic, version, length = _SAVE_HEAD.unpack_from(raw)
    if magic != SAVE_MAGIC:
        raise SaveError("this is not a save of Azimut")
    end = _SAVE_HEAD.size + length
    if length > MAX_HEADER or end > len(raw):
        raise SaveError("this save is damaged")
    try:
        said = json.loads(raw[_SAVE_HEAD.size:end])
    except (UnicodeDecodeError, ValueError) as exc:
        raise SaveError("this save is damaged") from exc
    said = said if isinstance(said, dict) else {}
    # Read before the version is judged, so a refusal can name the Azimut to update to.
    if version > FORMAT:
        raise NewerSave(str(said.get("azimut") or ""))
    vault, save, at, azimut, lock = (said.get(name) for name in ("vault", "save", "at", "azimut", "lock"))
    if not (isinstance(vault, str) and VAULT_ID.match(vault) and isinstance(save, str) and SAVE_ID.match(save)
            and isinstance(at, str) and len(at) <= 40 and isinstance(azimut, str) and _VERSION.match(azimut)
            and isinstance(lock, dict)):
        raise SaveError("this save is damaged")
    return Header(vault=vault, save=save, at=at, azimut=azimut, lock=lock), end


def read_header(raw: bytes) -> Header:
    """What a save says without its password."""
    return _split(raw)[0]


def open_record(raw: bytes, key: bytes) -> Record:
    header, end = _split(raw)
    salt, nonce, sealed = raw[end:end + 16], raw[end + 16:end + 28], raw[end + 28:]
    try:
        body = AESGCM(_own_key(key, salt, "record")).decrypt(nonce, sealed, raw[:end] + salt)
    except (InvalidTag, ValueError) as exc:
        raise SaveError("this save is damaged, or locked with another case's key") from exc
    inflate = zlib.decompressobj()
    try:
        data = json.loads(inflate.decompress(body, 4 * MAX_RECORD))
    except (zlib.error, UnicodeDecodeError, ValueError) as exc:
        raise SaveError("this save is damaged") from exc
    if not isinstance(data, dict):
        raise SaveError("this save is damaged")
    return Record(header=header, data=data)


def readable(record: Record, *, db_schema: int, case_schema: int) -> bool:
    """Whether this Azimut can open the case the save holds."""
    db, case = record.data.get("db_schema"), record.data.get("case_schema")
    return (isinstance(db, int) and 1 <= db <= db_schema
            and isinstance(case, int) and 1 <= case <= case_schema)


def made_by_newer(record: Record) -> bool:
    return updates.is_newer(record.header.azimut, __version__)


# -- the packs -------------------------------------------------------------------------------


def _aad(head: bytes, index: int, final: bool) -> bytes:
    return hashlib.sha256(head).digest() + index.to_bytes(8, "big") + bytes([final])


class PackWriter:
    """One pack, sealed while its bytes arrive."""

    def __init__(self, path: Path, key: bytes, vault: str) -> None:
        self.id = new_pack()
        self.path = path
        self.length = 0
        salt = os.urandom(16)
        self._head = _PACK_HEAD.pack(PACK_MAGIC, FORMAT, CHUNK, vault.encode(), self.id.encode(), salt)
        self._cipher = AESGCM(_own_key(key, salt, "pack"))
        self._buffer = bytearray()
        self._index = 0
        self._raw: BinaryIO = path.open("wb")
        self._raw.write(self._head)

    @property
    def room(self) -> int:
        return PACK_SIZE - self.length

    def write(self, data: bytes) -> None:
        self._buffer += data
        self.length += len(data)
        while len(self._buffer) > CHUNK:
            self._seal(bytes(self._buffer[:CHUNK]), final=False)
            del self._buffer[:CHUNK]

    def _seal(self, chunk: bytes, *, final: bool) -> None:
        self._raw.write(self._cipher.encrypt(self._index.to_bytes(12, "big"), chunk,
                                             _aad(self._head, self._index, final)))
        self._index += 1

    def finish(self) -> int:
        """Close the pack and answer its size on disk."""
        self._seal(bytes(self._buffer), final=True)
        self._buffer.clear()
        self._raw.flush()
        os.fsync(self._raw.fileno())
        self._raw.close()
        return self.path.stat().st_size

    def abandon(self) -> None:
        self._raw.close()
        self.path.unlink(missing_ok=True)


class PackReader:
    """A pack read a stretch at a time, opening only the chunks a stretch crosses."""

    def __init__(self, path: Path, key: bytes, vault: str, pack: str) -> None:
        self._raw: BinaryIO = path.open("rb")
        try:
            head = self._raw.read(_PACK_HEAD.size)
            if len(head) != _PACK_HEAD.size:
                raise SaveError("a file of this save is cut short")
            magic, version, chunk, said_vault, said_pack, salt = _PACK_HEAD.unpack(head)
            if magic != PACK_MAGIC or said_vault != vault.encode() or said_pack != pack.encode():
                raise SaveError("a file of this save is not the one it names")
            if version > FORMAT or chunk != CHUNK:
                raise NewerSave()
            sealed = path.stat().st_size - _PACK_HEAD.size
            full = CHUNK + 16
            self._chunks = max(1, -(-sealed // full))
            last = sealed - (self._chunks - 1) * full
            if last < 16:
                raise SaveError("a file of this save is cut short")
            self._size = (self._chunks - 1) * CHUNK + last - 16
        except BaseException:
            self._raw.close()
            raise
        self._head = head
        self._cipher = AESGCM(_own_key(key, salt, "pack"))
        self._kept: tuple[int, bytes] = (-1, b"")

    def _chunk(self, index: int) -> bytes:
        if self._kept[0] != index:
            self._raw.seek(_PACK_HEAD.size + index * (CHUNK + 16))
            sealed = self._raw.read(CHUNK + 16)
            try:
                data = self._cipher.decrypt(index.to_bytes(12, "big"), sealed,
                                            _aad(self._head, index, index == self._chunks - 1))
            except InvalidTag as exc:
                raise SaveError("a file of this save is damaged") from exc
            self._kept = (index, data)
        return self._kept[1]

    def read(self, offset: int, length: int) -> Iterator[bytes]:
        if offset < 0 or length < 0 or offset + length > self._size:
            raise SaveError("a file of this save is cut short")
        while length:
            index, start = divmod(offset, CHUNK)
            data = self._chunk(index)[start:start + length]
            if not data:
                raise SaveError("a file of this save is cut short")
            yield data
            offset += len(data)
            length -= len(data)

    def close(self) -> None:
        self._raw.close()

    def __enter__(self) -> "PackReader":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


# -- the file list ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Stretch:
    pack: str
    offset: int
    length: int


@dataclass(frozen=True)
class SavedFile:
    size: int
    sha256: str
    #: Deflated before it was sealed.
    packed: bool
    at: tuple[Stretch, ...]


@dataclass
class Tree:
    """Every file of a case at one save, by its path under the case folder (`azimut/media/x.png`,
    `my scans/list.pdf`), the cleaned database and the manifest among them."""

    files: dict[str, SavedFile] = field(default_factory=dict)
    #: Each pack the files stand in, with its size in the place.
    packs: dict[str, int] = field(default_factory=dict)

    def dump(self) -> bytes:
        used = sorted({stretch.pack for one in self.files.values() for stretch in one.at})
        rank = {pack: index for index, pack in enumerate(used)}
        body = {
            "packs": [[pack, self.packs[pack]] for pack in used],
            "files": {path: [one.size, one.sha256, int(one.packed),
                             [[rank[s.pack], s.offset, s.length] for s in one.at]]
                      for path, one in sorted(self.files.items())},
        }
        return json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    @classmethod
    def load(cls, raw: bytes) -> "Tree":
        try:
            body = json.loads(raw)
            packs = [(str(pack), size) for pack, size in body["packs"]]
            if any(not PACK_ID.match(pack) or not _size(size) for pack, size in packs):
                raise ValueError("pack")
            files: dict[str, SavedFile] = {}
            if len(body["files"]) > MAX_FILES:
                raise ValueError("files")
            for path, (size, sha, packed, at) in body["files"].items():
                if not _size(size) or not isinstance(sha, str) or not _SHA.match(sha):
                    raise ValueError("file")
                stretches = []
                for rank, offset, length in at:
                    if not (_size(rank) and _size(offset) and _size(length)):
                        raise ValueError("stretch")
                    stretches.append(Stretch(packs[rank][0], offset, length))
                files[path] = SavedFile(size=size, sha256=sha, packed=bool(packed), at=tuple(stretches))
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
            raise SaveError("this save's file list is damaged") from exc
        return cls(files=files, packs=dict(packs))
