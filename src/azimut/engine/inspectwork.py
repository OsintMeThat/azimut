"""Inspect's saved work, and the collages laid out from it.

Two artifacts with two lifetimes.

**Work** belongs to one file: the frames cut from a video or an image and the edits
over them. It is saved as it is made, one spec per file, and it depends on that file
(ONTOLOGY §3), so deleting the file deletes the work. A file never has more than one,
which is what lets opening a file simply reopen what was done to it.

**A collage** lays out pieces from any number of files. Each piece is a recipe (path,
instant, ops) frozen when it was placed, so a collage is a document of its own: a lost
source leaves a gap in the layout rather than voiding it, and the picture it exports is
media.

Before 0.3.1 both lived in a "session", saved by hand under a name, as many per file as
the analyst liked, with the collages inside. `normalize` turns that shape into this one
and is the migration for it: the sessions of one file merge into its work, every
collage becomes a collage document, and nothing the analyst typed is dropped. It is
idempotent and restartable, because it runs on open and again after a restore from the
Trash, which can bring an old session back into a case that has moved on. The merge
cannot be taken back, so every session it rewrites is first copied, byte for byte, to
`.inspect/.v1/`.
"""

from __future__ import annotations

import io
import json
import math
import re
import shutil
import warnings
from datetime import datetime, timezone
from pathlib import Path
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, Callable, TypedDict

from PIL import Image

from .. import layout
from ..workspace import CaseError, _new_id
from . import links as link_engine
from . import media as media_engine
from .sheets import replace_atomic

if TYPE_CHECKING:
    from ..workspace import Case

#: The spec shapes. A work spec is stamped `azimut_inspect: 2`; version 1 is the
#: pre-0.3.1 session, which only `normalize` still reads.
WORK_VERSION = 2
LEGACY_VERSION = 1
COLLAGE_VERSION = 1

#: Bounds on what a save may write. A work or a collage is recipes, never pixels, so
#: these are far above anything a real one reaches and only stop a runaway client.
MAX_SPEC_BYTES = 2_000_000
MAX_FRAMES = 500
MAX_MARKS = 500
MAX_MARK_LABEL = 200
#: Scenes waiting for a proof: the stretches of one video where something happens
#: somewhere still to be found. A proved scene is the proof's, not the work's.
MAX_SCENES = 200
MAX_SCENE_LABEL = 200
#: The most moments one scene still to prove holds, as many as a proof states
#: (`engine/scenes.MAX_MOMENTS`): one place often comes back in several extracts of a clip.
MAX_SCENE_MOMENTS = 20
#: The leads one scene keeps: candidate spots dropped on a map while it is geolocated.
MAX_LEADS = 50
MAX_PIECES = 200
#: The collage list's preview: the browser draws it no wider than this, and a
#: larger one is shrunk rather than stored.
THUMB_EDGE = 480
MAX_THUMB_BYTES = 4_000_000
MAX_THUMB_PIXELS = 1024 * 1024

WORK_TYPE = "inspect-session"
COLLAGE_TYPE = "collage"
PRODUCER = "inspect"

#: What a frame and a piece hold. Anything else a client sends is dropped rather
#: than stored, so the format on disk stays the one documented here.
_FRAME_KEYS = (
    "id", "path", "time", "adjust", "crop", "sourceOps", "rotation", "w", "h", "filed",
)
_MARK_KEYS = ("id", "time", "label")
#: A scene's first moment is its own `start` and `end`, so a scene of one moment is
#: written as it always was; `more` holds the moments after it, only when there are some.
_SCENE_KEYS = ("id", "start", "end", "label", "more")
#: What a scene to prove holds that only the server writes (`engine/geolocate.py`): the
#: captures gathered while it was being geolocated, the leads dropped for it on a map,
#: the word it was abandoned with, and the geolocations imported onto it
#: (`engine/osaimport.py`). Inspect saves its scenes whole and never sends these, so a
#: save keeps them.
SCENE_STATE = ("captures", "leads", "abandoned", "osa")
#: What an imported lead says it is: the place its authors concluded on, or one of the
#: points their proof names (`engine/osaimport.py`). The analyst's own leads say nothing.
LEAD_ROLES = ("location", "camera", "landmark", "candidate")
#: The widest circle a lead may say its place lies in: half the Earth's circumference.
MAX_LEAD_RADIUS = 20_000_000.0
#: How many geolocations one scene may hold: the events imported onto it, joined ones included.
MAX_SCENE_EVENTS = 50
#: Where a work remembers the imported events whose scene the analyst deleted, so a
#: re-import offers them unticked rather than bringing them back unasked, and how many.
OSA_DELETED = "osa_deleted"
MAX_OSA_DELETED = 500
_PIECE_KEYS = ("id", "frameId", "save", "w", "h", "quad", "frameOps", "crop", "exclude")
#: The areas painted on a piece that auto-stitch must not match on (Collage's brush):
#: strokes of points normalised 0–1 in the picture the stitch receives (the piece as
#: `pinholeOps` renders it, crop included), each with a radius as a fraction of its width.
MAX_EXCLUDE_STROKES = 200
MAX_EXCLUDE_POINTS = 400
#: How far a collage's cut (Collage → Cut, `clip: {x, y, w, h}` in canvas pixels) may
#: reach: a frame round pieces a canvas of at most 8192 pixels holds, with room for
#: pieces dragged off it, and never a runaway number.
MAX_CLIP = 100_000
_RIGHT_ANGLES = (-180, -90, 0, 90, 180)

#: Names the app hands out before the analyst types one. They describe nothing, so a
#: merge prefers any typed name over them.
_DEFAULT_SESSION = re.compile(r"^Inspect \d+$")
_DEFAULT_COLLAGE = re.compile(r"^Collage \d+$")


class NameTaken(CaseError):
    """A rename onto a name another collage already holds."""


def _now() -> str:
    """UTC, to the millisecond: a merge keeps the most recently saved work, and two
    saves inside one second must still be told apart."""
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write(path: Path, data: dict[str, Any]) -> None:
    media_engine.write_json_atomic(path, data)


def _check_size(spec: dict[str, Any]) -> None:
    if len(json.dumps(spec, ensure_ascii=False)) > MAX_SPEC_BYTES:
        raise CaseError("that is too large to save")


def _stems(case: "Case", directory: str) -> set[str]:
    folder = case.tool_root / directory
    if not folder.is_dir():
        return set()
    return {path.stem.casefold() for path in folder.glob("*.json")}


def _taken(case: "Case", directory: str) -> set[str]:
    return _stems(case, directory) | case.trashed_stems(directory)


def _describes_nothing(name: str, file_label: str) -> bool:
    """Whether a session's name is one the app made up rather than the analyst.

    "Inspect 3" was the old default; a work is born under its file's name, numbered
    when that name was taken. Neither tells anyone anything the file does not. The
    name is the file's label as `layout.free_stem` wrote it: a long label is cut to fit
    a filename and a character Windows forbids is replaced.
    """
    if _DEFAULT_SESSION.match(name):
        return True
    if not file_label:
        return False
    base = layout.slugify(file_label, "Inspect")
    if name in (file_label, base):
        return True
    numbered = re.fullmatch(r".+( \d+)", name)
    if numbered is None:
        return False
    suffix = numbered.group(1)
    cut = layout.slugify(f"{base[: layout.MAX_SLUG - len(suffix)]}{suffix}", "Inspect")
    return name in (f"{file_label}{suffix}", cut)


# -- work ---------------------------------------------------------------------


def _work_specs(case: "Case") -> list[tuple[str, dict[str, Any]]]:
    """Every readable Inspect spec, current or legacy, as (case path, spec)."""
    folder = case.tool_root / layout.INSPECT_DIR
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("*.json")):
        spec = _read(path)
        if spec is None or spec.get("azimut_inspect") not in (WORK_VERSION, LEGACY_VERSION):
            continue
        out.append((layout.session_rel(path.stem), spec))
    return out


def _subject(spec: dict[str, Any]) -> str | None:
    source = spec.get("source")
    path = source.get("path") if isinstance(source, dict) else None
    return path if isinstance(path, str) and path else None


def _group(case: "Case", subject: str) -> list[tuple[str, dict[str, Any]]]:
    return [(rel, spec) for rel, spec in _work_specs(case) if _subject(spec) == subject]


def _work_row(rel: str, spec: dict[str, Any]) -> dict[str, Any]:
    source = spec.get("source") or {}
    # The name is the filename stem, which a rename from Details moves without
    # rewriting the spec, so the stem is what is true.
    return {
        "name": Path(rel).stem,
        "title": Path(rel).stem,
        "source": source.get("path"),
        "kind": source.get("kind"),
        "frames": len(spec.get("frames") or []),
        "marks": len(spec.get("marks") or []),
        "scenes": len(spec.get("scenes") or []),
        "updated_at": spec.get("updated_at"),
    }


def list_works(case: "Case") -> list[dict[str, Any]]:
    """One row per file that has work, most recently touched first."""
    rows = [
        _work_row(rel, spec)
        for rel, spec in _work_specs(case)
        if spec.get("azimut_inspect") == WORK_VERSION and _subject(spec)
    ]
    rows.sort(key=lambda row: row.get("updated_at") or "", reverse=True)
    return rows


def _answer(rel: str, spec: dict[str, Any]) -> dict[str, Any]:
    return {"name": Path(rel).stem, "title": Path(rel).stem, "spec": spec}


def find_work(case: "Case", subject: str) -> dict[str, Any] | None:
    """The work saved for one file, or None when nothing was done to it yet."""
    with case.lock:
        found = _settle(case, subject)
    return _answer(*found) if found else None


def load_work(case: "Case", name: str) -> dict[str, Any] | None:
    """The work saved under one name: how the sidebar reopens it."""
    rel = layout.session_rel(layout.existing_stem(name, "Inspect"))
    spec = _read(case.resolve_inside(rel))
    if spec is None or spec.get("azimut_inspect") != WORK_VERSION:
        return None
    return _answer(rel, spec)


def _settle(case: "Case", subject: str) -> tuple[str, dict[str, Any]] | None:
    """The one current spec for a file, merging any others found beside it.

    There should never be two, but a restore from the Trash can bring back an older
    work, or a pre-0.3.1 session, next to the one the analyst has been adding to since.
    """
    group = _group(case, subject)
    if not group:
        return None
    if len(group) == 1 and group[0][1].get("azimut_inspect") == WORK_VERSION:
        return group[0]
    return _merge_subject(case, subject, group, _migrated_collages(case))


def _subject_entity(case: "Case", subject: str) -> dict[str, Any]:
    entity = case.find_entity(attr="path", value=subject)
    if entity is None or entity.get("type") not in ("media", "capture"):
        raise CaseError("that file is not in the case")
    item = media_engine.read_item(case, subject) or {}
    kind = item.get("kind") or (entity.get("attrs") or {}).get("kind")
    if kind not in ("image", "video"):
        raise CaseError("only images and videos can be inspected")
    return {**entity, "kind": kind}


def _pick(value: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: value[key] for key in keys if key in value}


def _clean_frames(frames: Any, subject: str) -> list[dict[str, Any]]:
    if not isinstance(frames, list):
        raise CaseError("frames must be a list")
    if len(frames) > MAX_FRAMES:
        raise CaseError(f"a file holds at most {MAX_FRAMES} frames")
    out = []
    for frame in frames:
        if not isinstance(frame, dict) or not isinstance(frame.get("id"), str):
            raise CaseError("every frame needs an id")
        # Every frame is cut from the file the work belongs to. One naming another
        # file would be work that outlives the file it silently depends on.
        if frame.get("path") != subject:
            raise CaseError("a frame must come from the file it is saved with")
        out.append(_pick(frame, _FRAME_KEYS))
    return out


def _clean_marks(marks: Any) -> list[dict[str, Any]]:
    """Timecoded notes on the video: an id, a moment in seconds and a short label."""
    if marks is None:
        return []
    if not isinstance(marks, list):
        raise CaseError("marks must be a list")
    if len(marks) > MAX_MARKS:
        raise CaseError(f"a file holds at most {MAX_MARKS} marks")
    out = []
    for mark in marks:
        if not isinstance(mark, dict) or not isinstance(mark.get("id"), str):
            raise CaseError("every mark needs an id")
        moment = mark.get("time")
        if isinstance(moment, bool) or not isinstance(moment, (int, float)):
            raise CaseError("a mark needs a time in seconds")
        if not math.isfinite(moment) or moment < 0:
            raise CaseError("a mark time must be zero or more")
        label = mark.get("label", "")
        if not isinstance(label, str):
            raise CaseError("a mark label must be text")
        out.append({"id": mark["id"], "time": moment, "label": label.strip()[:MAX_MARK_LABEL]})
    return sorted(out, key=lambda m: m["time"])


def _seconds(value: Any) -> float | None:
    """A moment in the file, or None when it is not one."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        seconds = float(value)
    except OverflowError:  # an integer past any float is no moment
        return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return seconds


def _scene_order(scene: dict[str, Any]) -> tuple[float, float]:
    """Clip order, a scene about the whole video first."""
    start = scene["start"]
    if start is None:
        return (-math.inf, -math.inf)
    return (start, scene["end"] if scene["end"] is not None else start)


# -- a scene's moments ---------------------------------------------------------------
# A scene still to prove holds one moment, an instant or a passage, or none for the
# whole video. The same place often shows again further on, so it may hold several:
# its own `start` and `end` are the first in clip order, and `more` the rest, written
# only when there are some. Every reader that knows one moment still reads the first.


class Moment(TypedDict):
    """One moment of a scene: an instant (no end) or a passage."""

    start: float
    end: float | None


def _moment_order(moment: Any) -> tuple[float, float]:
    return (moment["start"], moment["end"] if moment["end"] is not None else moment["start"])


def _moment(value: Any) -> Moment:
    """One moment as a request states it: a start, and an end after it or none."""
    if not isinstance(value, dict):
        raise CaseError("a scene's moment is a start, and an end or none")
    start = _seconds(value.get("start"))
    if start is None:
        raise CaseError("a scene needs a start in seconds, or no time at all")
    if value.get("end") is None:
        return {"start": start, "end": None}
    end = _seconds(value.get("end"))
    if end is None:
        raise CaseError("a scene's end is a time in seconds")
    if end <= start:
        raise CaseError("a scene must end after it starts")
    return {"start": start, "end": end}


def moments_clash(moments: Sequence[Mapping[str, Any]]) -> str:
    """What is wrong between moments each right on its own, or '' for nothing: two
    passages that overlap, or one instant said twice. A proof's rule
    (`scenes._stated_moments`): two passages that touch, or an instant inside a passage,
    are fine."""
    passages = sorted((m["start"], m["end"]) for m in moments if m["end"] is not None)
    if any(after[0] < before[1] for before, after in zip(passages, passages[1:])):
        return "two passages of one scene overlap"
    instants = [m["start"] for m in moments if m["end"] is None]
    if len(instants) != len(set(instants)):
        return "one scene holds the same instant twice"
    return ""


def join_moments(moments: Sequence[Mapping[str, Any]]) -> list[Moment]:
    """Moments said of one place as a scene holds them: passages that overlap become
    one, an instant said twice is said once, all in clip order."""
    fused: list[list[float]] = []
    for start, end in sorted((m["start"], m["end"]) for m in moments if m["end"] is not None):
        if fused and start < fused[-1][1]:
            fused[-1][1] = max(fused[-1][1], end)
        else:
            fused.append([start, end])
    out: list[Moment] = [{"start": t, "end": None} for t in {m["start"] for m in moments if m["end"] is None}]
    out += [{"start": start, "end": end} for start, end in fused]
    return sorted(out, key=_moment_order)


def scene_moments(scene: dict[str, Any]) -> list[Moment]:
    """Every moment a scene still to prove holds, in clip order: none for the whole
    video. Read as stored, so a moment that does not read as one is left out rather
    than guessed at, and moments that clash are read as one."""
    start = _seconds(scene.get("start"))
    if start is None:
        return []
    end = _seconds(scene.get("end"))
    held: list[Moment] = [{"start": start, "end": end if end is not None and end > start else None}]
    further = scene.get("more")
    for value in further[: MAX_SCENE_MOMENTS - 1] if isinstance(further, list) else []:
        try:
            held.append(_moment(value))
        except CaseError:
            continue
    return join_moments(held)[:MAX_SCENE_MOMENTS]


def scene_time(moments: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Moments as a scene writes them: the first as its own `start` and `end`, the rest
    under `more` only when there are some; both null for the whole video."""
    ordered = sorted(moments, key=_moment_order)
    if not ordered:
        return {"start": None, "end": None}
    first, *rest = ordered
    time: dict[str, Any] = {"start": first["start"], "end": first["end"]}
    if rest:
        time["more"] = [{"start": m["start"], "end": m["end"]} for m in rest]
    return time


def _scene_time(scene: dict[str, Any]) -> dict[str, Any]:
    """A scene's time as a request states it, checked: its moments in clip order, none
    clashing and no more than a scene holds."""
    start = _seconds(scene.get("start"))
    whole = scene.get("start") is None and scene.get("end") is None
    if start is None and not whole:
        raise CaseError("a scene needs a start in seconds, or no time at all")
    further = scene.get("more")
    if further is not None and not isinstance(further, list):
        raise CaseError("a scene's further moments are a list")
    if whole:
        if further:
            raise CaseError("a scene about the whole video holds no moment")
        return {"start": None, "end": None}
    moments = [_moment({"start": scene.get("start"), "end": scene.get("end")})]
    moments += [_moment(value) for value in further or []]
    if len(moments) > MAX_SCENE_MOMENTS:
        raise CaseError(f"a scene holds at most {MAX_SCENE_MOMENTS} moments")
    clash = moments_clash(moments)
    if clash:
        raise CaseError(clash)
    return scene_time(moments)


def _clean_scenes(scenes: Any) -> list[dict[str, Any]]:
    """Scenes still to prove: an id, a start in seconds, an end or none, a short label,
    and the further moments of a scene that holds several.

    A scene is an instant until it is given an end, and then a stretch whose end
    comes after its start. One with neither is about the whole video. The video's
    length is not checked here: the player is what knows it, and a scene set a frame
    past the end of a clip whose length was misread is still the analyst's.
    """
    if scenes is None:
        return []
    if not isinstance(scenes, list):
        raise CaseError("scenes must be a list")
    if len(scenes) > MAX_SCENES:
        raise CaseError(f"a file holds at most {MAX_SCENES} scenes")
    out = []
    seen: set[str] = set()
    for scene in scenes:
        if not isinstance(scene, dict) or not isinstance(scene.get("id"), str) or not scene["id"]:
            raise CaseError("every scene needs an id")
        if scene["id"] in seen:
            raise CaseError("two scenes share one id")
        seen.add(scene["id"])
        time = _scene_time(scene)
        label = scene.get("label", "")
        if not isinstance(label, str):
            raise CaseError("a scene label must be text")
        cleaned = {"id": scene["id"], "start": time["start"], "end": time["end"], "label": label.strip()[:MAX_SCENE_LABEL]}
        if "more" in time:
            cleaned["more"] = time["more"]
        out.append(cleaned)
    return sorted(out, key=_scene_order)


#: What a save may do to the scenes it writes, given the ones stored before it, in place:
#: answers what it changed (`geolocate.save_work`).
SceneGuard = Callable[[list[dict[str, Any]], list[dict[str, Any]]], list[dict[str, Any]]]


def save_work(case: "Case", subject: str, spec: dict[str, Any], guard: SceneGuard | None = None) -> dict[str, Any]:
    """Write one file's work, filing its entity the first time.

    The first save is named after the file, numbered past any work already holding
    that name. Later saves keep whatever name the entity carries, including one the
    analyst gave it from Details. ``guard`` sees the scenes before they are written,
    beside the ones stored, and what it answers comes back under ``kept``.
    """
    if not isinstance(spec, dict):
        raise CaseError("the work must be an object")
    _check_size(spec)
    frames = _clean_frames(spec.get("frames", []), subject)
    marks = _clean_marks(spec.get("marks"))
    scenes = _clean_scenes(spec.get("scenes"))
    rotation = spec.get("videoRotation", 0)
    if rotation not in _RIGHT_ANGLES:
        raise CaseError("video rotation must be a right angle")
    adjust = spec.get("videoAdjust") or {}
    if not isinstance(adjust, dict):
        raise CaseError("video adjustments must be an object")

    with case.lock:
        entity = _subject_entity(case, subject)
        found = _settle(case, subject)
        if found:
            rel, previous = found
            title = Path(rel).stem
            created = previous.get("created_at") or _now()
        else:
            label = str(entity.get("label") or Path(subject).stem)
            title = layout.free_stem(_taken(case, layout.INSPECT_DIR), label, "Inspect")
            rel = layout.session_rel(title)
            created = _now()
        kept = guard(scenes, [s for s in previous.get("scenes") or [] if isinstance(s, dict)]) if guard and found else []
        if kept:
            scenes.sort(key=_scene_order)
        # what the scenes show moved too: a frame added to the strip or taken off counts
        # in them (`scenes.Footage`), so the pill and the To-do read their counts again,
        # and one saved to the case is a picture a proof of its scene can take in
        before = previous.get("frames") if found else None
        moved = _scene_lines(previous.get("scenes") if found else None) != _scene_lines(scenes) or bool(
            scenes and (_instants(before) != _instants(frames) or _filed(before) != _filed(frames))
        )
        if found:
            _keep_scene_state(scenes, previous.get("scenes"))
        active = spec.get("activeFrameId")
        written = {
            "azimut_inspect": WORK_VERSION,
            "title": title,
            "created_at": created,
            "updated_at": _now(),
            "source": {"path": subject, "kind": entity["kind"]},
            "videoAdjust": adjust,
            "videoRotation": rotation,
            "videoFiled": spec.get("videoFiled") if isinstance(spec.get("videoFiled"), dict) else None,
            "frames": frames,
            "marks": marks,
            "scenes": scenes,
            "activeFrameId": active if any(f["id"] == active for f in frames) else None,
        }
        if found and previous.get("merged_from"):
            written["merged_from"] = previous["merged_from"]
        if found:
            kept_ids = {scene["id"] for scene in scenes}
            gone = [s for s in previous.get("scenes") or [] if isinstance(s, dict) and s.get("id") not in kept_ids]
            deleted = osa_deleted([previous]) + [record["id"] for scene in gone for record in clean_osa(scene.get("osa"))]
            if deleted:
                written[OSA_DELETED] = list(dict.fromkeys(deleted))[-MAX_OSA_DELETED:]
        case.subdir(layout.INSPECT_DIR)
        _write(case.resolve_inside(rel), written)
        if found:
            # a scene the analyst deleted takes the pictures only its imports kept
            drop_osa_pictures(case, rel, osa_pictures(previous.get("scenes")) - osa_pictures(scenes))
        filed = case.find_entity(attr="spec", value=rel)
        if filed is None:
            filed = case.add_entity(WORK_TYPE, title, attrs={"spec": rel}, by=PRODUCER)
        link_engine.sync(case, filed["id"], link_engine.DEPENDS_ON, [subject], by=PRODUCER)
    saved = {"name": Path(rel).stem, "title": title, "scenes_moved": moved}
    return {**saved, "kept": kept} if kept else saved


def _scene_lines(scenes: Any) -> list[tuple[Any, ...]]:
    """What a save can change about a file's scenes, to tell one that did from the many
    autosaves that did not. The server's own fields (`SCENE_STATE`) are not among it."""
    return [tuple(s.get(key) for key in _SCENE_KEYS) for s in scenes or [] if isinstance(s, dict)]


def _filed(frames: Any) -> list[tuple[str, str]]:
    """The strip's frames saved to the case and the picture each was saved as, sorted."""
    return sorted(
        (str(frame.get("id")), str(filed.get("path")))
        for frame in frames or []
        if isinstance(frame, dict) and isinstance(filed := frame.get("filed"), dict) and filed.get("path")
    )


def _instants(frames: Any) -> list[float]:
    """The instants of a strip's frames, sorted: what the strip gives a video's scenes."""
    return sorted(
        float(time) for frame in frames or []
        if isinstance(frame, dict) and isinstance(time := frame.get("time"), (int, float)) and not isinstance(time, bool)
    )


def osa_deleted(specs: Any) -> list[str]:
    """The imported events whose scene the analyst deleted, as these works remember them."""
    out: list[str] = []
    for spec in specs:
        listed = spec.get(OSA_DELETED) if isinstance(spec, dict) else None
        out += [one for one in listed if isinstance(one, str) and 0 < len(one) <= 64] if isinstance(listed, list) else []
    return list(dict.fromkeys(out))


def osa_pictures(scenes: Any) -> set[str]:
    """The proof pictures the geolocations imported onto these scenes keep, by file name
    in the work's own folder (`layout.session_osa_rel`)."""
    names: set[str] = set()
    for scene in scenes or []:
        records = scene.get("osa") if isinstance(scene, dict) else None
        for record in records if isinstance(records, list) else []:
            kept = record.get("pictures") if isinstance(record, dict) else None
            names |= {name for name in kept if isinstance(name, str) and name} if isinstance(kept, list) else set()
    return names


#: What a kept proof picture is called: its own hash, cut, and the format it was kept in.
OSA_PICTURE_NAME = re.compile(r"^[0-9a-f]{16}\.(?:png|jpg|webp)$")


def osa_folder(case: "Case", rel: str) -> Path:
    """Where a work keeps the proof pictures of the geolocations imported onto its scenes."""
    return case.resolve_inside(layout.session_osa_rel(Path(rel).stem))


def drop_osa_pictures(case: "Case", rel: str, names: set[str]) -> None:
    """Delete these pictures from a work's folder, and the folder once it is empty."""
    if not names:
        return
    folder = osa_folder(case, rel)
    for name in names:
        if OSA_PICTURE_NAME.match(name):
            try:
                (folder / name).unlink(missing_ok=True)
            except OSError:
                continue  # held open elsewhere, as Windows refuses: left unnamed, never a failed save
    try:
        folder.rmdir()
    except OSError:
        pass  # pictures still kept, or no folder at all


def _keep_scene_state(scenes: list[dict[str, Any]], stored: Any) -> None:
    """Carry what the server keeps on each scene over a save that never sends it."""
    held = {s["id"]: s for s in stored or [] if isinstance(s, dict) and isinstance(s.get("id"), str)}
    for scene in scenes:
        for key in SCENE_STATE:
            if key in held.get(scene["id"], {}):
                scene[key] = held[scene["id"]][key]


def update_scene(
    case: "Case", subject: str, scene_id: str, change: Callable[[dict[str, Any]], None], *, bounded: bool = False
) -> dict[str, Any]:
    """Change one scene to prove in a file's work, and answer with it as written.

    For what the server keeps on a scene (`SCENE_STATE`): the rest of the work is
    written back as it was read, so nothing Inspect holds is touched.
    """
    with case.lock:
        found = _settle(case, subject)
        if not found:
            raise CaseError("that file has no scenes")
        rel, previous = found
        scenes = [dict(s) for s in previous.get("scenes") or [] if isinstance(s, dict)]
        target = next((s for s in scenes if s.get("id") == scene_id), None)
        if target is None:
            raise CaseError("that scene is no longer in its file's work")
        change(target)
        written = {**previous, "scenes": scenes, "updated_at": _now()}
        # only what grows a work by a whole record is held to its bound: a lead dropped or a
        # scene abandoned is never refused for what the imports beside it weigh
        if bounded:
            _check_size(written)
        _write(case.resolve_inside(rel), written)
    return target


def remove_frame(case: "Case", subject: str, frame_id: str) -> dict[str, Any]:
    """Take one frame off a file's Inspect strip, the rest of the work written back as it
    was read: what Inspect's × on a frame does, asked from the pill of the scene being
    geolocated. A frame saved to the case stays in Media. Answers with the frame."""
    with case.lock:
        found = _settle(case, subject)
        if not found:
            raise CaseError("that file has no Inspect work")
        rel, previous = found
        frames = [f for f in previous.get("frames") or [] if isinstance(f, dict)]
        gone = next((f for f in frames if f.get("id") == frame_id), None)
        if gone is None:
            raise CaseError("that frame is no longer in the strip")
        left = [f for f in frames if f is not gone]
        active = previous.get("activeFrameId")
        _write(
            case.resolve_inside(rel),
            {**previous, "frames": left, "activeFrameId": None if active == frame_id else active, "updated_at": _now()},
        )
    return gone


def retime_scene(
    case: "Case", subject: str, scene_id: str, start: Any, end: Any, more: Any = None
) -> dict[str, Any]:
    """Give one scene to prove a new time, the rest of the work untouched: Collage
    changing the moment its collage was marked over, without saving the work whole
    over an Inspect save that may land meanwhile. Answers with the time it had, its
    further moments (`more`) only when it held some."""
    checked = _scene_time({"start": start, "end": end, "more": more})
    before: dict[str, Any] = {}

    def move(scene: dict[str, Any]) -> None:
        before.update(start=scene.get("start"), end=scene.get("end"))
        if scene.get("more"):
            before["more"] = scene["more"]
        scene["start"], scene["end"] = checked["start"], checked["end"]
        _set_more(scene, checked.get("more"))

    update_scene(case, subject, scene_id, move)
    return before


def _set_more(scene: dict[str, Any], more: Any) -> None:
    """Give a stored scene its further moments, kept right after its label, or none."""
    if not more:
        scene.pop("more", None)
        return
    if "more" in scene:
        scene["more"] = more
        return
    after = dict(scene)
    scene.clear()
    for key, value in after.items():
        scene[key] = value
        if key == "label":
            scene["more"] = more
    scene.setdefault("more", more)


def _coordinate(value: Any, bound: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and -bound <= number <= bound else None


def clean_leads(value: Any) -> list[dict[str, Any]]:
    """A scene's leads as stored, ``{id, n, lat, lon}`` each, anything else left out.

    A lead is a spot the analyst dropped on a map while geolocating the scene: a
    candidate, which asserts nothing. ``n`` is the number it is drawn with, kept when
    another is deleted so a lead never changes its name.

    A lead imported with a geolocation (`engine/osaimport.py`) also says what it is
    (``role``, `LEAD_ROLES`), its name in their proof (``label``), how wide its place is
    (``radius_m``) and which point of which event it came from (``osa``: ``event``,
    ``key``), each kept only when it reads as one."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for one in value if isinstance(value, list) else []:
        if not isinstance(one, dict):
            continue
        pid, n = one.get("id"), one.get("n")
        lat, lon = _coordinate(one.get("lat"), 90), _coordinate(one.get("lon"), 180)
        if not isinstance(pid, str) or not pid or len(pid) > 64 or pid in seen:
            continue
        if isinstance(n, bool) or not isinstance(n, int) or n < 1 or lat is None or lon is None:
            continue
        seen.add(pid)
        lead: dict[str, Any] = {"id": pid, "n": n, "lat": lat, "lon": lon}
        lead.update(_imported_lead(one))
        out.append(lead)
    return out[:MAX_LEADS]


def _imported_lead(one: dict[str, Any]) -> dict[str, Any]:
    """What an imported lead says about itself, as far as it reads."""
    said: dict[str, Any] = {}
    if one.get("role") in LEAD_ROLES:
        said["role"] = one["role"]
    label = one.get("label")
    if isinstance(label, str) and label.strip():
        said["label"] = label.strip()[:MAX_SCENE_LABEL]
    radius = _coordinate(one.get("radius_m"), MAX_LEAD_RADIUS)
    if radius is not None and radius > 0:
        said["radius_m"] = radius
    origin = one.get("osa")
    if isinstance(origin, dict):
        event, key = origin.get("event"), origin.get("key")
        if isinstance(event, str) and 0 < len(event) <= 64 and isinstance(key, str) and 0 < len(key) <= 256:
            said["osa"] = {"event": event, "key": key}
    return said


def leads_of(scene: dict[str, Any]) -> list[dict[str, Any]]:
    """A scene's leads as every surface draws them: an imported one still where its
    geolocation put it says so (``theirs``), drawn hollow until the analyst moves it, and
    the place of an event its own authors ruled out says that (``refuted``)."""
    leads = clean_leads(scene.get("leads"))
    said: dict[tuple[str, str], tuple[Any, Any]] = {}
    ruled_out: set[str] = set()
    for record in clean_osa(scene.get("osa")):
        points = (record.get("said") or {}).get("points") if isinstance(record.get("said"), dict) else None
        for point in points if isinstance(points, list) else []:
            if isinstance(point, dict):
                said[(record["id"], str(point.get("key")))] = (point.get("lat"), point.get("lon"))
        event = record.get("event")
        location = event.get("location") if isinstance(event, dict) else None
        if isinstance(location, dict) and location.get("confidence") == "refuted":
            ruled_out.add(record["id"])
    for lead in leads:
        origin = lead.get("osa")
        at = said.get((origin["event"], origin["key"])) if origin else None
        if at is not None and _coordinate(at[0], 90) == lead["lat"] and _coordinate(at[1], 180) == lead["lon"]:
            lead["theirs"] = True
        # the place its own authors ruled out says so wherever the lead is named
        if origin and origin["key"] == "location" and origin["event"] in ruled_out:
            lead["refuted"] = True
    return leads


def clean_osa(value: Any) -> list[dict[str, Any]]:
    """The geolocations imported onto a scene, as stored: one record per event, each
    found by its ``id`` (`engine/osaimport.py`). Read as a list of objects with an id,
    the first of each id kept; what each holds is the import's to read."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for record in value if isinstance(value, list) else []:
        ident = record.get("id") if isinstance(record, dict) else None
        if isinstance(ident, str) and 0 < len(ident) <= 64 and ident not in seen:
            seen.add(ident)
            out.append(record)
    return out[:MAX_SCENE_EVENTS]


def _joined_leads(target: Any, source: Any) -> list[dict[str, Any]]:
    """The leads of two scenes joined: the ones joined into as they are, the other's
    numbered on after them."""
    kept, given = clean_leads(target), clean_leads(source)
    after = max((p["n"] for p in kept), default=0)
    taken = {p["id"] for p in kept}
    moved = [{**p, "n": after + at} for at, p in enumerate((p for p in given if p["id"] not in taken), start=1)]
    return [*kept, *moved][:MAX_LEADS]


def _undo_record(value: Any, max_captures: int) -> dict[str, Any]:
    """A scene as a join answered it, handed back to be put back: checked as a save
    checks one, with what only the server writes on it (`SCENE_STATE`)."""
    if not isinstance(value, dict):
        raise CaseError("a scene is an object")
    [record] = _clean_scenes([value])
    captures = value.get("captures")
    if captures is not None:
        if not isinstance(captures, list) or len(captures) > max_captures:
            raise CaseError("a scene's captures are a list of files")
        record["captures"] = list(dict.fromkeys(p for p in captures if isinstance(p, str) and p))
    leads = value.get("leads")
    if leads is not None:
        if not isinstance(leads, list) or len(leads) > MAX_LEADS:
            raise CaseError("a scene's leads are a list of points")
        if kept_leads := clean_leads(leads):
            record["leads"] = kept_leads
    abandoned = value.get("abandoned")
    if abandoned is not None:
        if not isinstance(abandoned, dict):
            raise CaseError("an abandoned scene says why in an object")
        record["abandoned"] = {
            "reason": str(abandoned.get("reason") or "")[:MAX_SCENE_LABEL], "at": str(abandoned.get("at") or ""),
        }
    imported = value.get("osa")
    if imported is not None:
        if not isinstance(imported, list):
            raise CaseError("a scene's imported geolocations are a list")
        if kept_records := clean_osa(imported):
            record["osa"] = kept_records
    return record


def _joined_osa(target: Any, source: Any, *, limit: bool = True) -> list[dict[str, Any]]:
    """The geolocations imported onto two scenes joined, the ones joined into first."""
    out: dict[str, dict[str, Any]] = {}
    for record in [*clean_osa(target), *clean_osa(source)]:
        out.setdefault(record["id"], record)
    joined = list(out.values())
    return joined[:MAX_SCENE_EVENTS] if limit else joined


def _joined_label(theirs: Any, mine: Any) -> str:
    """The label of two scenes joined: the one joined into, and the other after it
    unless it says the same."""
    kept, other = str(theirs or "").strip(), str(mine or "").strip()
    if not kept or not other or kept.casefold() == other.casefold():
        return kept or other
    return f"{kept} / {other}"[:MAX_SCENE_LABEL]


def join_scenes(case: "Case", subject: str, scene_id: str, into: str, max_captures: int) -> dict[str, Any]:
    """Say that two scenes still to prove of one file show the same place: ``scene_id``
    joins ``into``, in one write. The moments come together (`join_moments`), the label
    joined into is kept with the other's after it, and the captures gathered for either
    stay with the scene, the first ones first. Answers with the scene as written, and
    both as they were (``kept``, ``gone``) for an Undo (`unjoin_scenes`).

    A scene about the whole video already holds every moment, so it joins no scene with a
    time; two about the whole video, the same question an older case asked twice, join
    into one about the whole video. An abandoned one is brought back first.
    """
    if scene_id == into:
        raise CaseError("a scene is already the same place as itself")
    with case.lock:
        found = _settle(case, subject)
        if not found:
            raise CaseError("that file has no scenes")
        rel, previous = found
        scenes = [dict(s) for s in previous.get("scenes") or [] if isinstance(s, dict)]
        source = next((s for s in scenes if s.get("id") == scene_id), None)
        target = next((s for s in scenes if s.get("id") == into), None)
        if source is None or target is None:
            raise CaseError("that scene is no longer in its file's work")
        if source.get("abandoned") or target.get("abandoned"):
            raise CaseError("an abandoned scene is brought back before it is joined")
        if len(_joined_osa(target.get("osa"), source.get("osa"), limit=False)) > MAX_SCENE_EVENTS:
            raise CaseError("those two scenes hold more geolocations than one scene keeps")
        theirs, mine = scene_moments(target), scene_moments(source)
        if bool(theirs) != bool(mine):
            raise CaseError("a scene about the whole video already holds every moment")
        moments = join_moments(theirs + mine)
        if len(moments) > MAX_SCENE_MOMENTS:
            raise CaseError(f"a scene holds at most {MAX_SCENE_MOMENTS} moments")
        kept, gone = json.loads(json.dumps(target)), json.loads(json.dumps(source))
        time = scene_time(moments)
        label = _joined_label(target.get("label"), source.get("label"))
        joined: dict[str, Any] = {"id": into, "start": time["start"], "end": time["end"], "label": label}
        if "more" in time:
            joined["more"] = time["more"]
        held = [p for p in [*(target.get("captures") or []), *(source.get("captures") or [])] if isinstance(p, str) and p]
        captures = list(dict.fromkeys(held))[:max_captures]
        if captures:
            joined["captures"] = captures
        leads = _joined_leads(target.get("leads"), source.get("leads"))
        if leads:
            joined["leads"] = leads
        imported = _joined_osa(target.get("osa"), source.get("osa"))
        if imported:
            joined["osa"] = imported
        scenes = [joined if s is target else s for s in scenes if s is not source]
        _write(case.resolve_inside(rel), {**previous, "scenes": sorted(scenes, key=_stored_order), "updated_at": _now()})
    return {"scene": joined, "kept": kept, "gone": gone}


def unjoin_scenes(case: "Case", subject: str, kept: Any, gone: Any, max_captures: int) -> dict[str, Any]:
    """Undo a join: the scene joined into back as it was (``kept``) and the other one
    beside it again (``gone``), ids, time, label, captures and all, as `join_scenes`
    answered them. A capture gathered for the joined scene since stays with it.
    Answers with both as written."""
    held, given = _undo_record(kept, max_captures), _undo_record(gone, max_captures)
    if held["id"] == given["id"]:
        raise CaseError("two scenes share one id")
    _check_size({"kept": held, "gone": given})
    with case.lock:
        found = _settle(case, subject)
        if not found:
            raise CaseError("that file has no scenes")
        rel, previous = found
        scenes = [dict(s) for s in previous.get("scenes") or [] if isinstance(s, dict)]
        joined = next((s for s in scenes if s.get("id") == held["id"]), None)
        if joined is None:
            raise CaseError("that scene is no longer in its file's work")
        if any(s.get("id") == given["id"] for s in scenes):
            raise CaseError("that scene is back already")
        before = set(held.get("captures") or []) | set(given.get("captures") or [])
        since = [p for p in joined.get("captures") or [] if isinstance(p, str) and p not in before]
        if since:
            held["captures"] = [*(held.get("captures") or []), *since][:max_captures]
        # a lead dropped on the joined scene since stays with it, numbered on
        known = {p["id"] for p in [*clean_leads(held.get("leads")), *clean_leads(given.get("leads"))]}
        dropped = [p for p in clean_leads(joined.get("leads")) if p["id"] not in known]
        if dropped:
            held["leads"] = _joined_leads(held.get("leads"), dropped)
        # a geolocation imported onto the joined scene since stays with it
        imported = {r["id"] for r in [*clean_osa(held.get("osa")), *clean_osa(given.get("osa"))]}
        arrived = [r for r in clean_osa(joined.get("osa")) if r["id"] not in imported]
        if arrived:
            held["osa"] = _joined_osa(held.get("osa"), arrived)
        scenes = [held if s is joined else s for s in scenes] + [given]
        _write(case.resolve_inside(rel), {**previous, "scenes": sorted(scenes, key=_stored_order), "updated_at": _now()})
    return {"scene": held, "gone": given}


def _stored_order(scene: dict[str, Any]) -> tuple[float, float]:
    """Clip order for a scene as stored, which a save always sorts by."""
    start = _seconds(scene.get("start"))
    if start is None:
        return (-math.inf, -math.inf)
    end = _seconds(scene.get("end"))
    return (start, end if end is not None else start)


def scene_works(
    case: "Case", specs: dict[str, dict[str, Any]] | None = None
) -> list[tuple[str, str | None, list[dict[str, Any]]]]:
    """Every file whose work holds scenes to prove: (file, last touched, scenes),
    most recently touched first. ``specs`` are the works as `subject_specs` read them,
    when the caller holds them already."""
    if specs is None:
        pairs = [(_subject(spec), spec) for _rel, spec in _work_specs(case) if spec.get("azimut_inspect") == WORK_VERSION]
    else:
        pairs = list(specs.items())
    rows = []
    for subject, spec in pairs:
        scenes = [s for s in spec.get("scenes") or [] if isinstance(s, dict) and isinstance(s.get("id"), str)]
        if subject and scenes:
            rows.append((subject, spec.get("updated_at"), scenes))
    rows.sort(key=lambda row: row[1] or "", reverse=True)
    return rows


def subject_specs(case: "Case") -> dict[str, dict[str, Any]]:
    """Each file's work as it stands, read once for a pass over many files. It settles
    nothing: `find_work` is the read that merges a file's stray works."""
    return {
        subject: spec
        for _rel, spec in _work_specs(case)
        if (subject := _subject(spec)) and spec.get("azimut_inspect") == WORK_VERSION
    }


def scene_ids(case: "Case") -> set[str]:
    """The id of every scene still to prove, in every file's work."""
    return {
        scene["id"]
        for _rel, spec in _work_specs(case)
        for scene in spec.get("scenes") or []
        if isinstance(scene, dict) and isinstance(scene.get("id"), str)
    }


def remove_scenes(
    case: "Case", ids: set[str], *, by_analyst: bool = False,
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Take these scenes to prove out of whichever file's work holds them, the rest of
    each work written back as it was read: a proof deleted with its scene (Geo Proof's
    delete, `api/proofs.delete_proof`). Answers with each file and the scenes taken from
    it, as they were stored, for `put_back_scenes`.

    ``by_analyst`` remembers the events imported onto them as deleted (`OSA_DELETED`), as
    a save without the scene does, so sending one again offers it unticked rather than
    bringing it back; their pictures go once the delete went through
    (`drop_taken_pictures`). An import undoing its own landing leaves that list alone, and
    `put_back_scenes` does too: an event on a scene is never offered as deleted."""
    wanted = {i for i in ids if isinstance(i, str) and i}
    if not wanted:
        return []
    taken: list[tuple[str, list[dict[str, Any]]]] = []
    with case.lock:
        subjects = [
            subject for _rel, spec in _work_specs(case)
            if (subject := _subject(spec))
            and any(isinstance(s, dict) and s.get("id") in wanted for s in spec.get("scenes") or [])
        ]
        for subject in dict.fromkeys(subjects):
            found = _settle(case, subject)
            if not found:
                continue
            rel, previous = found
            scenes = [dict(s) for s in previous.get("scenes") or [] if isinstance(s, dict)]
            gone = [s for s in scenes if s.get("id") in wanted]
            if not gone:
                continue
            kept = [s for s in scenes if s.get("id") not in wanted]
            written = {**previous, "scenes": kept, "updated_at": _now()}
            if by_analyst:
                deleted = osa_deleted([previous]) + [record["id"] for scene in gone for record in clean_osa(scene.get("osa"))]
                if deleted:
                    written[OSA_DELETED] = list(dict.fromkeys(deleted))[-MAX_OSA_DELETED:]
            _write(case.resolve_inside(rel), written)
            taken.append((subject, gone))
    return taken


def put_back_scenes(case: "Case", taken: list[tuple[str, list[dict[str, Any]]]]) -> None:
    """Undo `remove_scenes`: each scene back in its file's work, as it was, unless one by
    its id is there again."""
    with case.lock:
        for subject, gone in taken:
            found = _settle(case, subject)
            if not found:
                continue
            rel, previous = found
            scenes = [dict(s) for s in previous.get("scenes") or [] if isinstance(s, dict)]
            held = {s.get("id") for s in scenes}
            back = [s for s in gone if s.get("id") not in held]
            if back:
                merged = sorted(scenes + back, key=_stored_order)
                _write(case.resolve_inside(rel), {**previous, "scenes": merged, "updated_at": _now()})


def drop_taken_pictures(case: "Case", taken: list[tuple[str, list[dict[str, Any]]]]) -> None:
    """Once a delete that took these scenes went through, the proof pictures only they
    kept go, as a save without them drops them: `put_back_scenes` needs them until then."""
    with case.lock:
        for subject, gone in taken:
            found = _settle(case, subject)
            if found:
                rel, spec = found
                drop_osa_pictures(case, rel, osa_pictures(gone) - osa_pictures(spec.get("scenes")))


def _same_time(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 1e-6


def _same_moments(a: Sequence[Mapping[str, Any]], b: Sequence[Mapping[str, Any]]) -> bool:
    return len(a) == len(b) and all(
        _same_time(x["start"], y["start"]) and _same_time(x["end"], y["end"]) for x, y in zip(a, b)
    )


def add_scenes(case: "Case", subject: str, scenes: list[dict[str, Any]]) -> list[str]:
    """Add scenes to prove to a file's work, filing the work if it has none yet, and
    answer with the ids of those added.

    A scene already there at the same time, every moment of it, is not added twice,
    and the work keeps no more than it ever holds: past the limit the rest are left
    out. Each scene is ``{start, end, label}``, with ``more`` for a scene holding
    several moments, given an id here.
    """
    with case.lock:
        found = _settle(case, subject)
        spec = dict(found[1]) if found else {"frames": []}
        held = [s for s in spec.get("scenes") or [] if isinstance(s, dict)]
        taken = {s.get("id") for s in held}
        added: list[str] = []
        for scene in scenes:
            if len(held) >= MAX_SCENES:
                break
            wanted = scene_moments(scene)
            if any(_same_moments(scene_moments(s), wanted) for s in held):
                continue
            scene_id = _new_id("sc")
            while scene_id in taken:
                scene_id = _new_id("sc")
            taken.add(scene_id)
            entry = {"id": scene_id, "start": scene["start"], "end": scene["end"], "label": scene["label"]}
            if scene.get("more"):
                entry["more"] = scene["more"]
            held.append(entry)
            added.append(scene_id)
        if added:
            save_work(case, subject, {**spec, "scenes": held})
        return added


def follow_file_rename(case: "Case", subject: str, old_labels: list[str], label: str) -> None:
    """Carry a work named after its file over to the file's new name.

    A name the analyst typed stays as it is. Replayed by an interrupted media
    rename, so a second run finds the name already moved and does nothing.
    """
    with case.lock:
        found = _settle(case, subject)
        if not found:
            return
        rel = found[0]
        entity = case.find_entity(attr="spec", value=rel)
        if entity is None:
            return
        current = str(entity.get("label") or Path(rel).stem)
        if not any(_describes_nothing(current, old) for old in old_labels if old):
            return
        stem = Path(rel).stem.casefold()
        wanted = layout.free_stem(_taken(case, layout.INSPECT_DIR) - {stem}, label, "Inspect")
        if wanted != current:
            case.update_entity(entity["id"], {"label": wanted})


def work_rel(case: "Case", subject: str) -> str | None:
    """Where one file's work is saved, for the route that deletes it."""
    with case.lock:
        found = _settle(case, subject)
    return found[0] if found else None


# -- collages -----------------------------------------------------------------


def _collage_specs(case: "Case") -> list[tuple[str, dict[str, Any]]]:
    folder = case.tool_root / layout.COLLAGE_DIR
    if not folder.is_dir():
        return []
    out = []
    for path in sorted(folder.glob("*.json")):
        spec = _read(path)
        if spec is not None and spec.get("azimut_collage") == COLLAGE_VERSION:
            out.append((layout.collage_rel(path.stem), spec))
    return out


def _pieces(spec: dict[str, Any]) -> list[tuple[Any, Any]]:
    """Each piece of a collage document as (file, instant), in the order it lays them out."""
    nodes = [n for n in spec.get("nodes") or [] if isinstance(n, dict)]
    return [((n.get("save") or {}).get("path"), (n.get("save") or {}).get("time")) for n in nodes]


def _exported_path(spec: dict[str, Any]) -> str | None:
    exported = spec.get("exported")
    path = exported.get("path") if isinstance(exported, dict) else None
    return path if isinstance(path, str) and path else None


def collage_pieces(case: "Case") -> list[dict[str, Any]]:
    """Every collage with each piece's file and instant, and the picture it last
    exported: what reads a collage back to the video its pieces were cut from."""
    out = []
    titles = _collage_titles(case)
    for rel, spec in _collage_specs(case):
        out.append({
            "name": Path(rel).stem,
            "title": titles.get(rel) or Path(rel).stem,
            "pieces": _pieces(spec),
            "export": _exported_path(spec),
            "current": _export_current(case, spec),
        })
    return out


def collage_layouts(case: "Case") -> list[dict[str, Any]]:
    """Every collage's pieces and the picture it last exported, with no title and no
    check of the export: one pass over the documents, for a read over many files."""
    return [{"pieces": _pieces(spec), "export": _exported_path(spec)} for _rel, spec in _collage_specs(case)]


def collage_exports(case: "Case") -> dict[str, list[tuple[Any, Any]]]:
    """The pieces of every collage by the picture it last exported: how a picture filed
    before the pieces' instants were recorded on it finds them again."""
    return {layout["export"]: layout["pieces"] for layout in collage_layouts(case) if layout["export"]}


def _collage_titles(case: "Case") -> dict[str, str]:
    """Each collage's name as the case shows it, by its document, in one pass: a lookup
    per collage scans every entity of a large case."""
    titles: dict[str, str] = {}
    cursor: str | None = None
    while True:
        page = case.page_entities(limit=500, cursor=cursor, types=[COLLAGE_TYPE])
        for entity in page.get("items", []):
            rel = (entity.get("attrs") or {}).get("spec")
            if isinstance(rel, str) and rel:
                titles[rel] = str(entity.get("label") or "")
        cursor = page.get("next_cursor")
        if not cursor:
            return titles


def collage_export(case: "Case", name: str) -> str | None:
    """The picture a collage last exported, as its document records it."""
    spec = _read(case.resolve_inside(layout.collage_rel(layout.existing_stem(name, "Collage"))))
    exported = (spec or {}).get("exported")
    path = exported.get("path") if isinstance(exported, dict) else None
    return path if isinstance(path, str) and path else None


def _merge_into(fields: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
    def merge(scene: dict[str, Any]) -> None:
        scene.update(fields)

    return merge


def move_scenes(case: "Case", old: str, new: str) -> list[dict[str, Any]]:
    """Carry the whole-picture scenes of one file to another, with what the server keeps
    on them: a collage saved again, its mark following the new picture. Answers with
    the scenes moved."""
    with case.lock:
        found = _settle(case, old)
        if not found:
            return []
        rel, spec = found
        scenes = [s for s in spec.get("scenes") or [] if isinstance(s, dict)]
        moving = [s for s in scenes if s.get("start") is None and s.get("end") is None]
        if not moving:
            return []
        _write(case.resolve_inside(rel), {**spec, "scenes": [s for s in scenes if s not in moving], "updated_at": _now()})
        there = _settle(case, new)
        target = dict(there[1]) if there else {"frames": []}
        held = [s for s in target.get("scenes") or [] if isinstance(s, dict)]
        if any(s.get("start") is None and s.get("end") is None for s in held):
            return []  # the new picture is marked already: the old mark has nothing to add
        save_work(case, new, {**target, "scenes": held + [{k: s.get(k) for k in _SCENE_KEYS} for s in moving]})
        for scene in moving:
            kept = {k: scene[k] for k in SCENE_STATE if k in scene}
            if kept:
                update_scene(case, new, scene["id"], _merge_into(kept))
        # the pictures their imports kept follow the records naming them
        into = work_rel(case, new)
        named = osa_pictures(moving)
        if into is not None and named:
            staying = osa_pictures([s for s in scenes if s not in moving])
            _carry_osa_pictures(case, rel, into, named - staying)
            _carry_osa_pictures(case, rel, into, named & staying, keep=True)
    return moving


def list_collages(case: "Case") -> list[dict[str, Any]]:
    rows = []
    for rel, spec in _collage_specs(case):
        stem = Path(rel).stem
        row: dict[str, Any] = {
            "name": stem,
            "title": stem,
            "pieces": len(spec.get("nodes") or []),
            "updated_at": spec.get("updated_at"),
            "filed": _export_current(case, spec),
        }
        thumb = case.resolve_inside(layout.collage_thumb_rel(stem))
        # Emptied since it was drawn, the preview would show pieces no longer there.
        if row["pieces"] and thumb.is_file():
            # The route revalidates by ETag, so the version only has to change
            # the URL the list hands out when the picture changed.
            row["thumb"] = layout.collage_thumb_rel(stem)
            row["thumb_v"] = thumb.stat().st_mtime_ns
        else:
            row["outline"] = _outline(spec)
        rows.append(row)
    rows.sort(key=lambda row: row.get("updated_at") or "", reverse=True)
    return rows


def _export_current(case: "Case", spec: dict[str, Any]) -> bool:
    """Whether the picture last exported is still in the case and still this layout.

    The signature is the browser's JSON of each piece's recipe and corners, so it is
    compared parsed rather than as text: the two sides need not print a number alike.
    """
    exported = spec.get("exported")
    if not isinstance(exported, dict):
        return False
    path, signature = exported.get("path"), exported.get("signature")
    if not isinstance(path, str) or not isinstance(signature, str):
        return False
    try:
        recorded = json.loads(signature)
    except ValueError:
        return False
    nodes = [n for n in spec.get("nodes") or [] if isinstance(n, dict)]
    pieces = [[n.get("save"), n.get("quad")] for n in nodes]
    # a cut collage signs its frame beside its pieces (frontend lib/inspectWork.svelte.js)
    clip = spec.get("clip")
    if recorded != ({"nodes": pieces, "clip": clip} if isinstance(clip, dict) else pieces):
        return False
    try:
        return media_engine.read_item(case, path) is not None
    except (CaseError, OSError, ValueError):
        return False


def _outline(spec: dict[str, Any]) -> dict[str, Any] | None:
    """The pieces' corners trimmed to their bounds, for a collage with no preview yet."""
    quads = []
    for node in spec.get("nodes") or []:
        quad = node.get("quad") if isinstance(node, dict) else None
        if not isinstance(quad, list):
            continue
        try:
            quads.append([(float(x), float(y)) for x, y in quad])
        except (TypeError, ValueError):
            continue
    if not quads:
        return None
    xs = [x for quad in quads for x, _ in quad]
    ys = [y for quad in quads for _, y in quad]
    x0, y0 = min(xs), min(ys)
    return {
        "width": round(max(xs) - x0, 1),
        "height": round(max(ys) - y0, 1),
        "quads": [[[round(x - x0, 1), round(y - y0, 1)] for x, y in quad] for quad in quads],
    }


def _cut_box(spec: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """What a cut collage's picture shows, canvas pixels (left, top, right, bottom): its
    pieces' bounds within its frame. None for a collage with no cut, or nothing in it."""
    clip = spec.get("clip")
    if not isinstance(clip, dict):
        return None
    try:
        points = [
            (float(x), float(y))
            for node in spec.get("nodes") or [] if isinstance(node, dict) and isinstance(node.get("quad"), list)
            for x, y in node["quad"]
        ]
        x, y, w, h = (float(clip[key]) for key in ("x", "y", "w", "h"))
        left, top = max(x, min(p[0] for p in points)), max(y, min(p[1] for p in points))
        right, bottom = min(x + w, max(p[0] for p in points)), min(y + h, max(p[1] for p in points))
    except (KeyError, TypeError, ValueError):
        return None
    return (left, top, right, bottom) if right > left and bottom > top else None


def strip_of(case: "Case", path: str) -> dict[str, Any] | None:
    """How many degrees of turn a picture exported from a stitched collage spans.

    The export is the pieces trimmed to their bounds, so its width is the
    layout's in canvas pixels, however sharply it was drawn: the stitch's scale
    (`stitch.strip_scale`) turns that into degrees. Only for the picture the
    collage last exported while it is still that layout; None for any other.
    Returns ``{"degrees", "stitched", "by_hand", "warp", "collage"}``.
    """
    from . import stitch

    for rel, spec in _collage_specs(case):
        exported = spec.get("exported")
        if not isinstance(exported, dict) or exported.get("path") != path or not _export_current(case, spec):
            continue
        nodes = [n for n in spec.get("nodes") or [] if isinstance(n, dict)]
        scale = stitch.strip_scale(nodes)
        outline = _outline(spec)
        if scale is None or outline is None or not outline["width"] > 0:
            return None
        # a cut collage's picture is as wide as its frame keeps of the pieces
        cut = _cut_box(spec)
        width = cut[2] - cut[0] if cut else outline["width"]
        return {
            "degrees": round(width / scale["per_degree"], 2),
            "stitched": scale["stitched"],
            "by_hand": scale["by_hand"],
            "warp": scale["warp"],
            "collage": Path(rel).stem,
        }
    return None


def _frame_size(case: "Case", path: str) -> tuple[float, float] | None:
    """A collage piece's source picture as filmed or shot, width and height in pixels."""
    item = media_engine.read_item(case, path)
    if not isinstance(item, dict):
        return None
    meta = item.get("video_metadata")
    if isinstance(meta, dict):
        for index in range(8):
            prefix = f"streams {index} · "
            if meta.get(prefix + "codec type") not in (None, "video"):
                continue
            try:
                width, height = float(meta[prefix + "width"]), float(meta[prefix + "height"])
            except (KeyError, TypeError, ValueError):
                continue
            turned = any("rotation" in key and str(meta[key]).lstrip("-") in ("90", "270") for key in meta if key.startswith(prefix))
            return (height, width) if turned else (width, height)
        return None
    try:
        with Image.open(case.resolve_inside(path)) as image:
            return float(image.width), float(image.height)
    except (OSError, CaseError):
        return None


def frames_of(case: "Case", path: str) -> tuple[Any, dict[str, Any]] | None:
    """A picture exported from a Collage document read as its frames (engine/frames.py).

    Only for the picture the collage last exported while it is still that layout, and not
    once the analyst straightened it by hand: the stitch's rotations are what bent it, so
    the straightened picture is read as one.
    Returns the frames' model and what the tool says of it: `{ collage, frames,
    stitched, lens, span, export }`, `lens` the frames' lens the stitch gives (None
    when no frame was stitched), `span` how many degrees the picture spans read so
    and `export` the outline the picture shows, in the collage's canvas pixels.
    """
    from . import frames

    for rel, spec in _collage_specs(case):
        exported = spec.get("exported")
        if not isinstance(exported, dict) or exported.get("path") != path or not _export_current(case, spec):
            continue
        if spec.get("straightened") is True:
            return None
        nodes = [n for n in spec.get("nodes") or [] if isinstance(n, dict)]
        sources = {}
        for node in nodes:
            source = str((node.get("save") or {}).get("path") or "")
            if source and source not in sources:
                size = _frame_size(case, source)
                if size is not None:
                    sources[source] = size
        # a cut collage's picture is its frame over the pieces, read from the frame's corner
        cut = _cut_box(spec)
        pieces = frames.pieces_of(spec, sources, origin=cut[:2] if cut else None)
        if len(pieces) < 2:
            return None
        # the export is the pieces trimmed to their bounds: the plane's middle and width are the outline's,
        # in canvas pixels, however sharply the picture was drawn
        export = (cut[2] - cut[0], cut[3] - cut[1]) if cut else (
            float(max(piece.quad[:, 0].max() for piece in pieces)),
            float(max(piece.quad[:, 1].max() for piece in pieces)),
        )
        model = frames.Model(pieces)
        lens = frames.lens_of(model)
        span = frames.strip(model, None, export, lens)[1] if lens is not None else None
        return model, {
            "collage": Path(rel).stem,
            "frames": len(pieces),
            "stitched": sum(1 for piece in pieces if piece.stitched),
            "lens": None if lens is None else round(lens, 2),
            "span": None if span is None else round(span, 2),
            "export": [export[0], export[1]],
        }
    return None


def load_collage(case: "Case", name: str) -> dict[str, Any] | None:
    rel = layout.collage_rel(layout.existing_stem(name, "Collage"))
    spec = _read(case.resolve_inside(rel))
    if spec is None or spec.get("azimut_collage") != COLLAGE_VERSION:
        return None
    return {"name": Path(rel).stem, "title": Path(rel).stem, "spec": spec}


def _unit(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def clean_exclude(strokes: Any) -> list[dict[str, Any]]:
    """A piece's painted exclusions, checked at the edge: never exported, read by the
    auto-stitch only. An empty list or null clears them."""
    if strokes is None:
        return []
    if not isinstance(strokes, list) or len(strokes) > MAX_EXCLUDE_STROKES:
        raise CaseError(f"a piece holds at most {MAX_EXCLUDE_STROKES} painted strokes")
    out = []
    for stroke in strokes:
        if not isinstance(stroke, dict):
            raise CaseError("a painted stroke is an object")
        radius = _unit(stroke.get("radius"))
        if radius is None or not 0 < radius <= 1:
            raise CaseError("a stroke's radius is a fraction of the piece's width, above 0 and up to 1")
        points = stroke.get("points")
        if not isinstance(points, list) or not points or len(points) > MAX_EXCLUDE_POINTS:
            raise CaseError(f"a stroke holds 1 to {MAX_EXCLUDE_POINTS} points")
        kept = []
        for point in points:
            if not isinstance(point, list) or len(point) != 2:
                raise CaseError("a stroke's point is [x, y]")
            x, y = _unit(point[0]), _unit(point[1])
            if x is None or y is None or not (0 <= x <= 1 and 0 <= y <= 1):
                raise CaseError("a stroke's points lie within the piece, 0 to 1")
            kept.append([round(x, 4), round(y, 4)])
        out.append({"points": kept, "radius": round(radius, 4)})
    return out


def clean_clip(clip: Any) -> dict[str, float] | None:
    """A collage's cut, checked at the edge: a frame `{x, y, w, h}` in canvas pixels,
    at least a pixel each way and within :data:`MAX_CLIP`. Null is no cut."""
    if clip is None:
        return None
    if not isinstance(clip, dict):
        raise CaseError("a cut is a frame, {x, y, w, h}")
    x, y, w, h = (_unit(clip.get(key)) for key in ("x", "y", "w", "h"))
    if x is None or y is None or w is None or h is None:
        raise CaseError("a cut's x, y, w and h are numbers")
    if w < 1 or h < 1:
        raise CaseError("a cut is at least a pixel wide and high")
    if max(abs(x), abs(y), w, h) > MAX_CLIP:
        raise CaseError(f"a cut stays within {MAX_CLIP} pixels of the canvas")
    return {"x": x, "y": y, "w": w, "h": h}


def _clean_collage(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise CaseError("the collage must be an object")
    _check_size(spec)
    nodes = spec.get("nodes", [])
    if not isinstance(nodes, list):
        raise CaseError("pieces must be a list")
    if len(nodes) > MAX_PIECES:
        raise CaseError(f"a collage holds at most {MAX_PIECES} pieces")
    pieces = []
    for node in nodes:
        save = node.get("save") if isinstance(node, dict) else None
        if not isinstance(save, dict) or not isinstance(save.get("path"), str):
            raise CaseError("every piece needs the file it was cut from")
        quad = node.get("quad")
        if not isinstance(quad, list) or len(quad) != 4:
            raise CaseError("every piece needs four corners")
        piece = _pick(node, _PIECE_KEYS)
        if "exclude" in piece:
            cleaned = clean_exclude(piece["exclude"])
            if cleaned:
                piece["exclude"] = cleaned
            else:
                piece.pop("exclude")
        pieces.append(piece)
    out = {
        "width": spec.get("width"),
        "height": spec.get("height"),
        "background": spec.get("background"),
        "transparent": bool(spec.get("transparent", True)),
        "nodes": pieces,
    }
    if isinstance(spec.get("exported"), dict):
        out["exported"] = spec["exported"]
    # cut to a frame (Collage → Cut): its picture keeps what lies inside, its pieces stay whole
    clip = clean_clip(spec.get("clip"))
    if clip is not None:
        out["clip"] = clip
    # bent by hand along a level line (frontend lib/straighten.js): its stitch is what bent it
    if spec.get("straightened") is True:
        out["straightened"] = True
    return out


def save_collage(
    case: "Case", name: str | None, title: str, spec: dict[str, Any]
) -> dict[str, Any]:
    """Write a collage, filing it the first time and renaming it when asked.

    `name` is the stem the tool has it open under, absent for one never saved. A new
    collage takes the next free name; a rename lands on a free name or not at all,
    since two entities pointing at one file cannot be merged sensibly.

    ``pieces_moved`` holds the pieces before and after when the save changed them, for
    the video they come from to say its scenes' counts moved, and is empty otherwise.
    """
    body = _clean_collage(spec)
    with case.lock:
        case.subdir(layout.COLLAGE_DIR)
        if name is None:
            final = layout.free_stem(_taken(case, layout.COLLAGE_DIR), title, "Collage")
            old_rel = None
        else:
            current = layout.existing_stem(name, "Collage")
            final = layout.slugify(title, "Collage")
            old_rel = layout.collage_rel(current) if final != current else None
            taken = _stems(case, layout.COLLAGE_DIR)
            if old_rel and final.casefold() in taken and final.casefold() != current.casefold():
                raise NameTaken("another collage already uses that name")
        rel = layout.collage_rel(final)
        if old_rel and case.resolve_inside(old_rel).is_file():
            # A rename lands first, on its own, a change of case included: the collage
            # and its preview move, and its exported picture and whatever else names
            # them follow (`engine/renames.py`). The save then writes onto the new name.
            from . import renames

            renames.rename_record(case, COLLAGE_TYPE, old_rel, rel)
        previous = _read(case.resolve_inside(rel)) or {}
        # the files and instants it lays out, before and after: a video's scenes count it
        before, after = _pieces(previous), _pieces(body)
        written = {
            "azimut_collage": COLLAGE_VERSION,
            "title": final,
            "created_at": previous.get("created_at") or _now(),
            "updated_at": _now(),
            **body,
        }
        if previous.get("migrated_from"):
            written["migrated_from"] = previous["migrated_from"]
        _write(case.resolve_inside(rel), written)
        if case.find_entity(attr="spec", value=rel) is None:
            case.add_entity(COLLAGE_TYPE, final, attrs={"spec": rel}, by=PRODUCER)
    return {"name": final, "title": final, "pieces_moved": [before, after] if before != after else []}


def _preview_image(raw: bytes) -> "Image.Image":
    """A PNG the browser drew, checked by its header before a pixel is decoded."""
    if len(raw) > MAX_THUMB_BYTES:
        raise CaseError("that preview is too large")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            opened = Image.open(io.BytesIO(raw))
            if opened.format != "PNG" or opened.width * opened.height > MAX_THUMB_PIXELS:
                raise ValueError("not a preview")
            image = opened.convert("RGBA")
    except Exception as exc:
        raise CaseError("that preview is not a picture the list can show") from exc
    image.thumbnail((THUMB_EDGE, THUMB_EDGE), Image.Resampling.LANCZOS)
    return image


def preview_webp(raw: bytes) -> bytes:
    """A preview the browser drew, as the WebP a case keeps: pixels this side
    re-encoded, whatever arrived. A saved Horizon view's preview is kept the same way."""
    image = _preview_image(raw)
    buf = io.BytesIO()
    image.save(buf, "WEBP", quality=80)
    return buf.getvalue()


def save_collage_thumb(case: "Case", name: str, raw: bytes) -> dict[str, Any] | None:
    """File the preview of a saved collage, or None when no collage has that name.

    Written as WebP whatever arrived, so what sits in the case is always pixels this
    side re-encoded, and the entity points at it for the graph and the Timeline.
    """
    data = preview_webp(raw)
    stem = layout.existing_stem(name, "Collage")
    rel = layout.collage_rel(stem)
    thumb = layout.collage_thumb_rel(stem)
    with case.lock:
        if not case.resolve_inside(rel).is_file():
            return None
        replace_atomic(case.resolve_inside(thumb), data)
        entity = case.find_entity(attr="spec", value=rel)
        if entity and (entity.get("attrs") or {}).get("thumb") != thumb:
            case.update_entity(entity["id"], {"attrs": {"thumb": thumb}})
    return {"thumb": thumb}


# -- 0.3.1: one work per file, collages on their own ------------------------------


def _migrated_collages(case: "Case") -> set[tuple[str, str]]:
    """The (session, collage) pairs already carried out, so a rerun makes none twice."""
    out = set()
    for _rel, spec in _collage_specs(case):
        marker = spec.get("migrated_from")
        if isinstance(marker, dict):
            out.add((str(marker.get("session")), str(marker.get("collage"))))
    return out


def _legacy_collages(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """A pre-0.3.1 session's collages: an array, or once a single `collage`."""
    collages = spec.get("collages")
    if isinstance(collages, list):
        return [c for c in collages if isinstance(c, dict)]
    single = spec.get("collage")
    return [single] if isinstance(single, dict) else []


def _collage_title(session: str, collage: str, count: int) -> str | None:
    """What a collage carried out of a session is called, or None for "next free".

    A name the analyst typed on the collage wins. Otherwise the session's name is the
    best description of the collage there is, since a session was usually named for
    what it was building; with several collages it prefixes theirs.
    """
    if collage and not _DEFAULT_COLLAGE.match(collage):
        return collage
    if _DEFAULT_SESSION.match(session):
        return None
    return session if count == 1 else f"{session} · {collage or 'Collage'}"


def _keep_legacy(case: "Case", rel: str) -> None:
    """Copy a session aside, unchanged, before the merge rewrites or removes it.

    The first copy stands: a resumed merge must not overwrite it with a spec the
    interrupted run already changed.
    """
    source = case.resolve_inside(rel)
    target = case.resolve_inside(layout.legacy_session_rel(Path(rel).stem))
    if target.exists() or not source.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def forget_legacy(case: "Case") -> int:
    """Drop the 0.3.0 copies of sessions on a file that is gone for good.

    `_keep_legacy` keeps a session as it was, in case the merge ever needs undoing
    by hand. That need ends with the file: once it is neither in the case nor in the
    Trash, its work is gone, and a copy nothing shows would keep the notes and names
    the analyst deleted. Returns how many copies went.
    """
    folder = case.tool_root / layout.INSPECT_DIR / ".v1"
    if not folder.is_dir():
        return 0
    with case.lock:
        waiting: set[str] = set()
        for head in case.list_trash():
            group = case.get_trash_group(head["id"]) or {}
            waiting.update(str(rel) for rel in (group.get("payload") or {}).get("files") or [])
        dropped = 0
        for path in sorted(folder.glob("*.json")):
            subject = _subject(_read(path) or {})
            if not subject or subject in waiting:
                continue
            try:
                present = case.resolve_inside(subject).exists()
            except CaseError:
                present = False
            if not present:
                path.unlink(missing_ok=True)
                dropped += 1
    return dropped


def _extract_collages(
    case: "Case",
    rel: str,
    spec: dict[str, Any],
    session: str,
    folder: str | None,
    done: set[tuple[str, str]],
) -> None:
    collages = [c for c in _legacy_collages(spec) if c.get("nodes")]
    for collage in collages:
        marker = (rel, str(collage.get("id") or ""))
        if marker in done:
            continue
        wanted = _collage_title(session, str(collage.get("name") or ""), len(collages))
        taken = _taken(case, layout.COLLAGE_DIR)
        if wanted is None:
            n = 1
            while f"collage {n}" in taken:
                n += 1
            wanted = f"Collage {n}"
        title = layout.free_stem(taken, wanted, "Collage")
        body = {
            "width": collage.get("width"),
            "height": collage.get("height"),
            "background": collage.get("background"),
            "transparent": bool(collage.get("transparent", False)),
            "nodes": [_pick(n, _PIECE_KEYS) for n in collage["nodes"] if isinstance(n, dict)],
        }
        case.subdir(layout.COLLAGE_DIR)
        target = layout.collage_rel(title)
        _write(case.resolve_inside(target), {
            "azimut_collage": COLLAGE_VERSION,
            "title": title,
            "created_at": spec.get("created_at") or _now(),
            "updated_at": spec.get("updated_at") or _now(),
            **body,
            "migrated_from": {"session": marker[0], "collage": marker[1]},
        })
        # Explicit even when empty: a migration keeps where the work was filed,
        # and the folder being worked in today is not where it was.
        attrs: dict[str, Any] = {"spec": target, "folder": folder or ""}
        case.add_entity(COLLAGE_TYPE, title, attrs=attrs, by=PRODUCER)
        done.add(marker)


def _survivor(group: list[tuple[str, dict[str, Any]]]) -> tuple[str, dict[str, Any]]:
    """The spec the others merge into.

    A current work wins, so a merge interrupted after it wrote the survivor resumes
    into the same one. Otherwise the most recently saved session, whose adjustments are
    the analyst's latest intent.
    """
    def key(item: tuple[str, dict[str, Any]]) -> tuple[int, str, str]:
        rel, spec = item
        return (int(spec.get("azimut_inspect") == WORK_VERSION), str(spec.get("updated_at") or ""), rel)

    return max(group, key=key)


def _merged_notes(notes: str, merged: list[tuple[str, str, bool]]) -> str:
    """The survivor's notes, with what each merged session said kept under its name.

    `merged` is (title, notes, typed) per session folded in. A typed name nobody wrote
    notes under is still named, so the analyst can see where it went. Each addition is
    skipped when already present, which is what makes a resumed merge write it once.
    """
    parts = [notes.strip()] if notes.strip() else []
    named = [f"“{title}”" for title, text, typed in merged if typed and not text.strip()]
    if named:
        line = f"Merged with {', '.join(named)}."
        if line not in notes:
            parts.append(line)
    for title, text, _typed in merged:
        block = f"“{title}”: {text.strip()}"
        if text.strip() and block not in notes:
            parts.append(block)
    return "\n\n".join(parts)


def _repoint_links(case: "Case", old_id: str, new_id: str) -> None:
    """Carry an entity's relations over to another, keeping how sure each one is."""
    for link in case.links_of(old_id):
        if link["type"] in link_engine.CHAIN_TYPES:
            continue
        start = new_id if link["from"] == old_id else link["from"]
        end = new_id if link["to"] == old_id else link["to"]
        if start == end:
            continue
        prov = link.get("provenance") or {}
        moved = case.add_link(
            start, end, link["type"],
            by=str(prov.get("by") or PRODUCER),
            status="suggested" if prov.get("status") == "suggested" else "confirmed",
            unique=True,
        )
        rating: dict[str, Any] = {key: link[key] for key in ("confidence", "nature") if key in link}
        if rating:
            case.update_link(moved["id"], rating)
        case.remove_link(link["id"])


def _carry_osa_pictures(case: "Case", rel: str, into: str, named: set[str], *, keep: bool = False) -> None:
    """Carry the proof pictures one work kept, those ``named`` by the records now in the
    other's scenes, into the other's folder; a picture already there is the same bytes,
    since each is named by its own hash. ``keep`` copies, for a work whose own scenes still
    name them; otherwise the rest go with the folder, no record naming them any more."""
    folder = osa_folder(case, rel)
    if not folder.is_dir():
        return
    target = osa_folder(case, into)
    for name in named:
        path = folder / name
        if not OSA_PICTURE_NAME.match(name) or not path.is_file() or (target / name).exists():
            continue
        target.mkdir(parents=True, exist_ok=True)
        if keep:
            shutil.copy2(str(path), str(target / name))
        else:
            shutil.move(str(path), str(target / name))
    if not keep:
        shutil.rmtree(folder, ignore_errors=True)


def _merge_subject(
    case: "Case",
    subject: str,
    group: list[tuple[str, dict[str, Any]]],
    done: set[tuple[str, str]],
) -> tuple[str, dict[str, Any]]:
    """Fold every spec of one file into a single current work.

    In this order, because the order is what makes an interrupted merge resume rather
    than repeat: collages are carried out first (each marked, so none is made twice),
    then the survivor is written with every frame (merged by id), and only then are
    the others' notes and relations moved and the others removed.
    """
    entities = {rel: case.find_entity(attr="spec", value=rel) for rel, _spec in group}
    owner = case.find_entity(attr="path", value=subject)
    file_label = str((owner or {}).get("label") or Path(subject).stem)
    # What the analyst sees a session as: its entity's label, which a rename from
    # Details moves without rewriting the spec, else the file it is saved under.
    names = {
        rel: str((entities.get(rel) or {}).get("label") or Path(rel).stem) for rel, _spec in group
    }

    def folder_of(rel: str) -> str | None:
        attrs = (entities.get(rel) or {}).get("attrs") or {}
        folder = attrs.get("folder")
        return folder if isinstance(folder, str) and folder else None

    for rel, spec in group:
        if spec.get("azimut_inspect") == LEGACY_VERSION:
            _keep_legacy(case, rel)
            _extract_collages(case, rel, spec, names[rel], folder_of(rel), done)

    rel, base = _survivor(group)
    others = [(r, s) for r, s in group if r != rel]
    frames = [f for f in base.get("frames") or [] if isinstance(f, dict)]
    seen = {f.get("id") for f in frames}
    for _r, spec in others:
        for frame in spec.get("frames") or []:
            if isinstance(frame, dict) and frame.get("id") not in seen:
                frames.append(frame)
                seen.add(frame.get("id"))
    marks: list[dict[str, Any]] = []
    seen_marks: set[Any] = set()
    for _r, spec in [(rel, base), *others]:
        for mark in spec.get("marks") or []:
            if (
                isinstance(mark, dict) and isinstance(mark.get("id"), str)
                and isinstance(mark.get("time"), (int, float)) and mark["id"] not in seen_marks
            ):
                marks.append(_pick(mark, _MARK_KEYS))
                seen_marks.add(mark["id"])
    scenes: list[dict[str, Any]] = []
    seen_scenes: set[Any] = set()
    for _r, spec in [(rel, base), *others]:
        for scene in spec.get("scenes") or []:
            if not isinstance(scene, dict) or not isinstance(scene.get("id"), str):
                continue
            start, end = _seconds(scene.get("start")), _seconds(scene.get("end"))
            whole = scene.get("start") is None and scene.get("end") is None
            if (start is None and not whole) or (start is not None and end is not None and end <= start):
                continue
            if scene["id"] in seen_scenes:
                continue
            entry = {**_pick(scene, _SCENE_KEYS), "start": start, "end": end if start is not None else None}
            # the further moments as they read, the whole scene written the way a save writes it
            entry.pop("more", None)
            time = scene_time(scene_moments(scene))
            if "more" in time:
                entry.update(time)
                entry = {**_pick(entry, _SCENE_KEYS)}
            # and what only the server writes on it, which a merge is no reason to lose
            entry.update(_pick(scene, SCENE_STATE))
            scenes.append(entry)
            seen_scenes.add(scene["id"])
    merged_from = list(base.get("merged_from") or [])
    for r, _spec in others:
        if names[r] not in merged_from:
            merged_from.append(names[r])
    survivor = {
        "azimut_inspect": WORK_VERSION,
        "title": Path(rel).stem,
        "created_at": min(
            [str(s.get("created_at")) for _r, s in group if s.get("created_at")] or [_now()]
        ),
        "updated_at": base.get("updated_at") or _now(),
        "source": base.get("source") or {"path": subject},
        "videoAdjust": base.get("videoAdjust") or {},
        "videoRotation": base.get("videoRotation") if base.get("videoRotation") in _RIGHT_ANGLES else 0,
        "videoFiled": base.get("videoFiled"),
        "frames": [_pick(f, _FRAME_KEYS) for f in frames],
        "marks": sorted(marks, key=lambda m: m.get("time", 0))[:MAX_MARKS],
        "scenes": sorted(scenes, key=_scene_order)[:MAX_SCENES],
        "activeFrameId": base.get("activeFrameId"),
    }
    if merged_from:
        survivor["merged_from"] = merged_from
    deleted = osa_deleted([base, *(spec for _r, spec in others)])
    if deleted:
        survivor[OSA_DELETED] = deleted[-MAX_OSA_DELETED:]
    _write(case.resolve_inside(rel), survivor)

    entity = entities.get(rel)
    if entity is None:
        entity = case.add_entity(WORK_TYPE, Path(rel).stem, attrs={"spec": rel}, by=PRODUCER)
    attrs = entity.get("attrs") or {}
    patch: dict[str, Any] = {}
    notes = str(attrs.get("notes") or "")
    folded = []
    for r, _spec in others:
        other_notes = str(((entities.get(r) or {}).get("attrs") or {}).get("notes") or "")
        folded.append((names[r], other_notes, not _describes_nothing(names[r], file_label)))
    joined = _merged_notes(notes, folded)
    if joined != notes:
        patch["notes"] = joined
    if not folder_of(rel):
        folder = next((folder_of(r) for r, _s in others if folder_of(r)), None)
        if folder:
            patch["folder"] = folder
    if patch:
        entity = case.update_entity(entity["id"], {"attrs": patch})

    for r, _spec in others:
        other = entities.get(r)
        if other is not None and case.get_entity(other["id"]) is not None:
            _repoint_links(case, other["id"], entity["id"])
            case.remove_entity(other["id"])
        _carry_osa_pictures(case, r, rel, osa_pictures(survivor["scenes"]))
        case.resolve_inside(r).unlink(missing_ok=True)

    # A name the app made up says nothing about the work; the file's own name does,
    # and a typed name on one of the merged sessions is the analyst's, so that is
    # the one the work keeps.
    label = str(entity.get("label") or survivor["title"])
    if _describes_nothing(label, file_label):
        newest_first = sorted(others, key=lambda i: str(i[1].get("updated_at") or ""), reverse=True)
        typed = next(
            (names[r] for r, _s in newest_first if not _describes_nothing(names[r], file_label)),
            None,
        )
        wanted = typed or file_label
        taken = _taken(case, layout.INSPECT_DIR) - {Path(rel).stem.casefold()}
        title = layout.free_stem(taken, wanted, "Inspect")
        if title != Path(rel).stem:
            entity = case.update_entity(entity["id"], {"label": title})
            rel = str((entity.get("attrs") or {}).get("spec") or rel)
            survivor["title"] = title
            _write(case.resolve_inside(rel), survivor)
    link_engine.sync(case, entity["id"], link_engine.DEPENDS_ON, [subject], by=PRODUCER)
    return rel, survivor


def normalize(case: "Case") -> dict[str, int]:
    """Give every file one work and every collage its own document.

    The 0.3.1 case migration, and what a restore from the Trash runs so an older
    session brought back into a current case lands the same way. A spec whose file
    cannot be named is left as it is: there is nothing to merge it into.
    """
    with case.lock:
        groups: dict[str, list[tuple[str, dict[str, Any]]]] = {}
        for rel, spec in _work_specs(case):
            subject = _subject(spec)
            if subject:
                groups.setdefault(subject, []).append((rel, spec))
        done = _migrated_collages(case)
        before = len(done)
        merged = 0
        for subject, group in groups.items():
            if len(group) == 1 and group[0][1].get("azimut_inspect") == WORK_VERSION:
                continue
            _merge_subject(case, subject, group, done)
            merged += len(group) - 1
    return {"merged": merged, "collages": len(done) - before}


def migrate_case(case: "Case") -> None:
    """The first half of folder migration 9 → 11 (`workspace.FOLDER_MIGRATIONS`)."""
    normalize(case)
