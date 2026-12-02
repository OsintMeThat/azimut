"""The analyst's own typefaces, kept app-wide so every case's proofs can use them.

A font is imported once, in Settings → Fonts, and the font menus of Geo Proof and
of the proof template editor offer it from then on. The library lives beside
settings.json, as the icon library does. A proof keeps only the id of the family it
is set in (`own:<slug>`, built from the family's own name), never the font, so a
proof opened where that family is missing draws in the fallback face and comes back
to it once the font is imported there, by hand or with the settings backup.

A file is kept as it came, under the hash of its bytes, so the same file imported
twice is one face. It is taken only once fontTools has read its tables: a TrueType
or OpenType file alone, never a collection or a web font, within `MAX_FILE_BYTES`.
The browser's own font sanitizer reads it again before it draws a word with it.

Faces are grouped by family, the typographic family name (name ID 16) before the
legacy one (ID 1), and each carries the weight and the style the browser registers
it under, so a family shows once in a menu and its bold is the real one.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import tempfile
import threading
import unicodedata
from collections.abc import Iterable
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

from .. import config

#: What one font file may weigh. A large script's family (CJK) runs to a dozen MB a face.
MAX_FILE_BYTES = 20 * 1024 * 1024
#: How many faces the library holds, and what they may weigh together. The settings
#: backup carries every one as base64 in a JSON file, which these keep to a size that
#: can be read back whole.
MAX_FACES = 200
MAX_LIBRARY_BYTES = 100 * 1024 * 1024
MAX_NAME = 80
#: How long the readable part of a family's id may be.
MAX_SLUG = 48
KEY_LENGTH = 16
_KEY = re.compile(r"^[0-9a-f]{16}$")
#: A proof's font id for one of the analyst's families: `own:` and the family's name
#: as lower-case words joined by hyphens (`frontend/src/lib/proofFonts.js`).
FAMILY_ID_PATTERN = r"^own:[a-z0-9]+(?:-[a-z0-9]+)*$"
_FAMILY_ID = re.compile(FAMILY_ID_PATTERN)
FAMILY_ID_MAX = len("own:") + MAX_SLUG
#: The two kinds of file taken, by their first four bytes, and how each is served.
FORMATS = {"ttf": "font/ttf", "otf": "font/otf"}
STYLES = ("normal", "italic")

_lock = threading.Lock()


class FontError(ValueError):
    """A font that cannot be taken, said in one sentence the tab can show."""


def library_dir() -> Path:
    return config.settings_dir() / "fonts"


def _manifest_path() -> Path:
    return library_dir() / "fonts.json"


def _face_path(key: str, fmt: str) -> Path:
    if not _KEY.match(key) or fmt not in FORMATS:
        raise FontError("that is not a font of your library")
    return library_dir() / f"{key}.{fmt}"


def is_key(value: Any) -> bool:
    return isinstance(value, str) and bool(_KEY.match(value))


def is_family_id(value: Any) -> bool:
    return isinstance(value, str) and len(value) <= FAMILY_ID_MAX and bool(_FAMILY_ID.match(value))


def key_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:KEY_LENGTH]


def family_id(family: str) -> str:
    """"Source Serif 4" → `own:source-serif-4`: the same on every machine the font is on.

    A name with no Latin letter in it (a family named in its own script) takes a
    hash of the name instead, as stable and as unique.
    """
    folded = unicodedata.normalize("NFKD", family).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", folded).strip("-")[:MAX_SLUG].strip("-")
    return f"own:{slug or hashlib.sha256(family.casefold().encode('utf-8')).hexdigest()[:12]}"


# ---------------------------------------------------------------------------
# Reading a file
# ---------------------------------------------------------------------------


def _text(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _format_of(raw: bytes) -> str:
    """The kind of file by its first four bytes, or the sentence that refuses it."""
    head = raw[:4]
    if head == b"OTTO":
        return "otf"
    if head in (b"\x00\x01\x00\x00", b"true"):
        return "ttf"
    if head == b"ttcf":
        raise FontError("a font collection (.ttc) is not taken, import its fonts one by one")
    if head in (b"wOF2", b"wOFF"):
        raise FontError("a web font (WOFF) is not taken, import the .ttf or .otf it was made from")
    raise FontError("this file is not a TrueType or OpenType font")


def read_face(raw: bytes) -> dict[str, Any]:
    """What a font file is: its family, its weight and style, and its format.

    `FontError` when it is empty, too heavy, not a TrueType or OpenType file, or
    one fontTools cannot read the tables of.
    """
    if not raw:
        raise FontError("this file is empty")
    if len(raw) > MAX_FILE_BYTES:
        raise FontError(f"a font file weighs at most {MAX_FILE_BYTES // (1024 * 1024)} MB")
    fmt = _format_of(raw)
    from fontTools.ttLib import TTFont

    try:
        font = TTFont(BytesIO(raw), lazy=True)
        names = font["name"]
        family = _text(names.getDebugName(16) or names.getDebugName(1), MAX_NAME)
        subfamily = _text(names.getDebugName(17) or names.getDebugName(2), MAX_NAME)
        head = font["head"]
        os2 = font["OS/2"] if "OS/2" in font else None
        if not font["cmap"].tables:
            raise FontError("this font maps no characters to its glyphs")
        if not any(table in font for table in ("glyf", "CFF ", "CFF2")):
            raise FontError("this font has no glyphs in it")
        weight = int(os2.usWeightClass) if os2 is not None else 400
        weights = [weight, weight]
        if "fvar" in font:
            for axis in font["fvar"].axes:
                if axis.axisTag == "wght":
                    weights = [int(axis.minValue), int(axis.maxValue)]
        italic = bool(
            (os2 is not None and int(os2.fsSelection) & 0b10_0000_0001)
            or int(head.macStyle) & 0b10
            or re.search(r"italic|oblique", subfamily, re.IGNORECASE)
        )
    except FontError:
        raise
    except Exception as exc:  # fontTools raises whatever a broken table trips over
        raise FontError("this file is not a font the app can read") from exc
    if not family:
        raise FontError("this font has no family name")
    low, high = (max(1, min(1000, value)) for value in weights)
    return {
        "family": family,
        "id": family_id(family),
        "subfamily": subfamily or "Regular",
        "weight": [min(low, high), max(low, high)],
        "style": "italic" if italic else "normal",
        "format": fmt,
    }


# ---------------------------------------------------------------------------
# The library
# ---------------------------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _entry(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not is_key(raw.get("key")) or raw.get("format") not in FORMATS:
        return None
    family = _text(raw.get("family"), MAX_NAME)
    weight = raw.get("weight")
    if not family or not isinstance(weight, list) or len(weight) != 2 \
            or not all(isinstance(value, int) and 1 <= value <= 1000 for value in weight):
        return None
    size = raw.get("bytes")
    return {
        "key": raw["key"],
        "family": family,
        "id": family_id(family),
        "subfamily": _text(raw.get("subfamily"), MAX_NAME) or "Regular",
        "weight": [min(weight), max(weight)],
        "style": raw.get("style") if raw.get("style") in STYLES else "normal",
        "format": raw["format"],
        "bytes": size if isinstance(size, int) and 0 < size <= MAX_FILE_BYTES else MAX_FILE_BYTES,
        "added": str(raw.get("added") or "")[:40],
    }


def _load() -> list[dict[str, Any]]:
    try:
        data = json.loads(_manifest_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    entries, seen = [], set()
    for raw in (data.get("faces") if isinstance(data, dict) else None) or []:
        entry = _entry(raw)
        if entry and entry["key"] not in seen and _face_path(entry["key"], entry["format"]).is_file():
            seen.add(entry["key"])
            entries.append(entry)
    return entries[:MAX_FACES]


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    config._restrict(path.parent, 0o700)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        config._restrict(temporary, 0o600)
        config._replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _save(entries: list[dict[str, Any]]) -> None:
    payload = json.dumps({"version": 1, "faces": entries}, indent=2, ensure_ascii=False) + "\n"
    _write_atomic(_manifest_path(), payload.encode("utf-8"))


def _sweep(entries: list[dict[str, Any]]) -> None:
    """Delete the font files the index no longer names: a removed family's, a replaced
    face's. Windows will not delete a file the browser is still being sent, so one that
    stays goes at the next sweep; it is never served, being in no index."""
    held = {f"{face['key']}.{face['format']}" for face in entries}
    for path in library_dir().glob("*.?tf"):
        if path.suffix in (".ttf", ".otf") and path.name not in held:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                continue


def _public(face: dict[str, Any]) -> dict[str, Any]:
    return {field: face[field] for field in ("key", "subfamily", "weight", "style", "format")}


def families(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Faces grouped by family, in the order each family was first imported, its
    faces upright before italic and light before bold."""
    grouped: dict[str, dict[str, Any]] = {}
    for face in entries:
        family = grouped.setdefault(face["id"], {"id": face["id"], "family": face["family"], "faces": []})
        family["faces"].append(_public(face))
    for family in grouped.values():
        family["faces"].sort(key=lambda face: (face["style"] != "normal", face["weight"]))
    return list(grouped.values())


def listing() -> dict[str, Any]:
    with _lock:
        return {"families": families(_load())}


def face_file(key: str) -> tuple[Path, str]:
    """Where a face of the library is on disk and its media type, or `FontError`."""
    if not is_key(key):
        raise FontError("that is not a font of your library")
    with _lock:
        face = next((held for held in _load() if held["key"] == key), None)
    if face is None:
        raise FontError("this font is no longer in your library")
    return _face_path(key, face["format"]), FORMATS[face["format"]]


def _put(entries: list[dict[str, Any]], raw: bytes) -> tuple[dict[str, Any], bool]:
    """File one font under its own hash, or answer the face already holding it.

    A face of a family already here with the same weight and style is an update of
    it, so it takes the old one's place rather than standing beside it unchosen.
    """
    key = key_of(raw)
    held = next((face for face in entries if face["key"] == key), None)
    if held is not None:
        return held, False
    face = read_face(raw)
    replaced = next((one for one in entries if (one["id"], one["weight"], one["style"])
                     == (face["id"], face["weight"], face["style"])), None)
    others = [one for one in entries if one is not replaced]
    if len(others) >= MAX_FACES:
        raise FontError(f"your library holds at most {MAX_FACES} fonts")
    if sum(one["bytes"] for one in others) + len(raw) > MAX_LIBRARY_BYTES:
        raise FontError(f"your fonts weigh at most {MAX_LIBRARY_BYTES // (1024 * 1024)} MB together")
    _write_atomic(_face_path(key, face["format"]), raw)
    added = _entry({**face, "key": key, "bytes": len(raw), "added": _now()})
    assert added is not None
    if replaced is not None:
        entries[entries.index(replaced)] = added
    else:
        entries.append(added)
    return added, True


def name_of(filename: str) -> str:
    """The file's own name, without its folder, to say which one a refusal is about."""
    return _text(str(filename or "").replace("\\", "/").rsplit("/", 1)[-1], MAX_NAME) or "Font"


def add_files(files: Iterable[tuple[str, bytes]]) -> dict[str, Any]:
    """Imported files, `(filename, bytes)` each, filed one by one.

    One that cannot be taken is skipped with its reason rather than refusing the
    rest: a family is a folder of a dozen files, and one stray file in it is no
    reason to have none. Read lazily, so a request holds one file at a time.
    """
    added: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    already = 0
    with _lock:
        entries = _load()
        for filename, raw in files:
            try:
                face, new = _put(entries, raw)
            except FontError as exc:
                skipped.append({"name": name_of(filename), "reason": str(exc)})
                continue
            if new:
                added.append({**_public(face), "family": face["family"], "id": face["id"]})
            else:
                already += 1
        _save(entries)
        _sweep(entries)
        return {"added": added, "already": already, "skipped": skipped, "families": families(entries)}


def remove(ids: list[str]) -> dict[str, Any]:
    """Families out of the library, every face of each. Proofs set in one keep its
    id and draw in the fallback face until it is imported again."""
    gone = {value for value in ids if is_family_id(value)}
    with _lock:
        entries = _load()
        kept = [face for face in entries if face["id"] not in gone]
        _save(kept)
        _sweep(kept)
        removed = len({face["id"] for face in entries} & gone)
        return {"removed": removed, "families": families(kept)}


# ---------------------------------------------------------------------------
# Settings backup
# ---------------------------------------------------------------------------

#: The longest base64 a backed-up face may be: a font file at the cap, encoded.
MAX_BACKUP_B64 = (MAX_FILE_BYTES * 4) // 3 + 4


def backup() -> list[dict[str, Any]]:
    """Every face's file, base64-encoded, for `GET /settings/export`. What it is
    (family, weight, style) is read again from the file when it comes back."""
    out = []
    with _lock:
        entries = _load()
    for face in entries:
        try:
            data = _face_path(face["key"], face["format"]).read_bytes()
        except OSError:
            continue
        out.append({"font_base64": base64.b64encode(data).decode("ascii")})
    return out


def restore(items: list[dict[str, Any]]) -> int:
    """Faces out of a backup, each read again as an import reads it; how many are new."""
    with _lock:
        entries = _load()
        count = 0
        for item in items:
            try:
                _, new = _put(entries, base64.b64decode(str(item.get("font_base64") or ""), validate=True))
            except (FontError, ValueError, binascii.Error):
                continue
            count += int(new)
        _save(entries)
        _sweep(entries)
    return count
