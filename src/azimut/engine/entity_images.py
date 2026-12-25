"""Presentation images attached to hand-made case entities.

An image chosen from the Media Library stays a reference to that existing
media. An image added from the computer is different: it is normalized into a
private presentation file owned by the entity and never enters the Media
Library or the media browse index. It is written as JPEG, or as WebP when part
of it is transparent: a crest has no ground of its own, and stands on the wall's.
"""

from __future__ import annotations

import uuid
from io import BytesIO
from pathlib import Path
from typing import Any, BinaryIO

from PIL import Image, ImageOps, UnidentifiedImageError

from .. import errors, layout
from ..repository import CaseRepository
from ..workspace import Case, CaseError, _new_id, _replace_with_retry, ensure_dir
from . import entities

IMAGE_TYPES = frozenset({"media", "capture"})
PHOTO_MAX = 2048
THUMB_MAX = 512


def supports(type_: str) -> bool:
    entry = entities.entity_type(type_)
    return bool(entry and entry.image_gallery)


def _target(case: CaseRepository, entity_id: str) -> dict[str, Any]:
    entity = case.get_entity(entity_id)
    if entity is None:
        raise CaseError(f"entity '{entity_id}' not found")
    if not supports(str(entity.get("type") or "")):
        raise CaseError("this entity type does not have a photo gallery")
    return entity


def _media(case: CaseRepository, media_ids: list[str]) -> list[str]:
    unique = list(dict.fromkeys(media_ids))
    kinds = case.media_kinds(unique)
    for media_id in unique:
        entity = case.get_entity(media_id)
        if entity is None:
            raise CaseError(f"entity '{media_id}' not found")
        if entity.get("type") not in IMAGE_TYPES:
            raise CaseError("only case images can be added to a photo gallery")
        kind = kinds.get(media_id) or (entity.get("attrs") or {}).get("kind")
        if kind != "image":
            raise CaseError("only images can be added to a photo gallery")
    return unique


def _title(filename: str | None) -> str:
    name = Path(filename or "").name
    return (Path(name).stem.strip() or "Photo")[:300]


def upright(opened: Image.Image) -> Image.Image:
    """An opened picture turned the way it is looked at, in RGBA when part of it is
    transparent and in RGB otherwise."""
    photo = ImageOps.exif_transpose(opened)
    if photo.has_transparency_data:
        clear = photo.convert("RGBA")
        least = clear.getchannel("A").getextrema()[0]
        if isinstance(least, (int, float)) and least < 255:
            return clear
    return photo.convert("RGB")


def _read_photo(source: BinaryIO) -> Image.Image:
    try:
        with Image.open(source) as opened:
            photo = upright(opened)
            photo.thumbnail((PHOTO_MAX, PHOTO_MAX), Image.Resampling.LANCZOS)
            return photo
    except (
        OSError,
        SyntaxError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
    ) as exc:
        raise CaseError("the selected file is not a readable image") from exc


def _suffix(photo: Image.Image) -> str:
    return ".webp" if photo.mode == "RGBA" else ".jpg"


def _drawn(photo: Image.Image) -> tuple[bytes, bytes]:
    """The photo and its small copy as they are written."""
    thumb = photo.copy()
    thumb.thumbnail((THUMB_MAX, THUMB_MAX), Image.Resampling.LANCZOS)
    out = []
    for picture, quality in ((photo, 90), (thumb, 82)):
        held = BytesIO()
        if picture.mode == "RGBA":
            picture.save(held, "WEBP", quality=quality)
        else:
            picture.save(held, "JPEG", quality=quality, optimize=True)
        out.append(held.getvalue())
    return out[0], out[1]


def _write_photo(drawn: tuple[bytes, bytes], photo_path: Path, thumb_path: Path) -> None:
    """The photo and its small copy, both or neither."""
    tmps = [path.with_name(f".{uuid.uuid4().hex}.tmp{path.suffix}") for path in (photo_path, thumb_path)]
    try:
        for data, tmp in zip(drawn, tmps):
            tmp.write_bytes(data)
        for tmp, path in zip(tmps, (photo_path, thumb_path)):
            _replace_with_retry(tmp, path)
    except BaseException as exc:
        for path in (*tmps, photo_path, thumb_path):
            path.unlink(missing_ok=True)
        if isinstance(exc, OSError):
            raise CaseError(f"the photo could not be written: {errors.explain(exc)}") from exc
        raise


def import_photo(
    case: Case,
    entity_id: str,
    source: BinaryIO,
    filename: str | None,
) -> dict[str, Any]:
    """Store a bounded private photo without creating a Media entity or row. It is drawn before
    the case is held, so that a hundred of them do not stop everything else."""
    _target(case, entity_id)
    photo = _read_photo(source)
    drawn = _drawn(photo)
    with case.lock:
        _target(case, entity_id)
        image_id = _new_id("i")
        photo_rel = layout.entity_image_rel(image_id, _suffix(photo))
        thumb_rel = layout.entity_image_thumb_rel(image_id, _suffix(photo))
        ensure_dir(layout.entity_images(case.path))
        ensure_dir(layout.entity_image_thumbs(case.path))
        photo_path = case.resolve_inside(photo_rel)
        thumb_path = case.resolve_inside(thumb_rel)
        _write_photo(drawn, photo_path, thumb_path)
        try:
            case.add_entity_image_file(
                entity_id, image_id, photo_rel, thumb_rel, _title(filename)
            )
        except BaseException:
            photo_path.unlink(missing_ok=True)
            thumb_path.unlink(missing_ok=True)
            prune_empty_dirs(case)
            raise
        return {"added": 1, "images": case.entity_images(entity_id)}


def prune_empty_dirs(case: Case) -> None:
    """Remove the lazy gallery directories once their last private file is gone."""
    for directory in (layout.entity_image_thumbs(case.path), layout.entity_images(case.path)):
        try:
            directory.rmdir()
        except OSError:
            pass


def list_images(case: CaseRepository, entity_id: str) -> list[dict[str, Any]]:
    _target(case, entity_id)
    return case.entity_images(entity_id)


def attach(
    case: CaseRepository, entity_id: str, media_ids: list[str]
) -> dict[str, Any]:
    _target(case, entity_id)
    images = _media(case, media_ids)
    added = case.add_entity_images(entity_id, images)
    return {"added": added, "images": case.entity_images(entity_id)}


def set_primary(
    case: CaseRepository, entity_id: str, image_id: str
) -> list[dict[str, Any]]:
    _target(case, entity_id)
    case.set_primary_entity_image(entity_id, image_id)
    return case.entity_images(entity_id)


def detach(case: Case, entity_id: str, image_id: str) -> list[dict[str, Any]]:
    """Remove a reference, or delete the private files owned by a direct photo."""
    with case.lock:
        _target(case, entity_id)
        image = next(
            (item for item in case.entity_images(entity_id) if item["id"] == image_id),
            None,
        )
        if image is None:
            raise CaseError("that image is not attached to this entity")
        staged: list[tuple[Path, Path]] = []
        if image.get("direct"):
            for rel in (image.get("path"), image.get("thumbnail")):
                if not isinstance(rel, str) or not rel:
                    continue
                path = case.resolve_inside(rel)
                if path.exists():
                    temporary = path.with_name(f".{uuid.uuid4().hex}.remove")
                    _replace_with_retry(path, temporary)
                    staged.append((path, temporary))
        try:
            case.remove_entity_image(entity_id, image_id)
        except BaseException:
            for original, temporary in reversed(staged):
                if temporary.exists():
                    _replace_with_retry(temporary, original)
            raise
        for _original, temporary in staged:
            temporary.unlink(missing_ok=True)
        prune_empty_dirs(case)
        return case.entity_images(entity_id)
