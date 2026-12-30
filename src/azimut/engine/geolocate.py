"""Geolocating a scene: the one the analyst is looking for on the map, and the captures it gathers.

A scene still to prove (a draft in its video's Inspect work, `engine/scenes.py`) reads
**To geolocate** until a capture is attached to it, **In progress** while it holds one,
and **Abandoned** once the analyst gives up on it, with a word if they like. A proof
citing it makes it **Proved**, and from then on the proof is what the case shows. In
progress asserts nothing: a capture is where somebody looked, not where the place is.

**The scene being geolocated belongs to the session.** It is held here in memory, one
per case, and never saved: a restart ends it, as it ends the reference window it came
with. While it lasts, every capture filed in the case is attached to it on the server
(`attach`), from the app's map tools or from the extension over Google Maps, so no
client has to remember which scene it is working for. It ends when the analyst says
so, when a proof takes the scene up, when the scene is abandoned, and when the scene
is no longer there to attach to.

What a scene gathers is written by `inspectwork.update_scene` alone. Inspect saves its
scenes whole and never sends ``captures`` or ``abandoned``, and a save keeps them
(`inspectwork.SCENE_STATE`).
"""

from __future__ import annotations

import json
import math
import threading
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import layout
from ..casestore import one_reading
from ..workspace import CaseError, _new_id
from . import inspectwork
from . import scenes as scenes_engine
from .scenes import draft_row as scene_row

if TYPE_CHECKING:
    from ..workspace import Case

#: Captures one scene keeps. Past it the oldest stay and the newest are not attached.
MAX_CAPTURES = 100
MAX_REASON = 200

_lock = threading.Lock()
# case id -> {"video": path, "draft": scene id, "since": iso time}
_active: dict[str, dict[str, str]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _taken(specs: list[tuple[str, dict[str, Any]]]) -> set[str]:
    """The drafts a proof in the case takes up: those are Proved, and no longer here."""
    taken: set[str] = set()
    for _name, spec in specs:
        taken |= scenes_engine.cited_drafts(scenes_engine.stated_scene(spec))
    return taken


def _holders(specs: list[tuple[str, dict[str, Any]]], draft_id: str) -> list[tuple[str, dict[str, Any]]]:
    """The proofs that hold this scene, name and spec: those that took it up, else those
    citing it among the others they gave back. A proof made from the scene is the one at
    work on it, whatever an older one restored from the Trash still cites."""
    stated = [(name, spec, scenes_engine.stated_scene(spec)) for name, spec in specs]
    took = [(name, spec) for name, spec, scene in stated if scene and scene["draft"] == draft_id]
    return took or [(name, spec) for name, spec, scene in stated if draft_id in scenes_engine.cited_drafts(scene)]


def _settled(specs: list[tuple[str, dict[str, Any]]], path: str, draft_id: str, kind: str) -> bool:
    """Whether geolocating a scene is over: a proof of it states a place someone checked.

    A proof that took the scene up and states no place yet leaves it going: what the
    map captures meanwhile joins that proof, which the pill opens, and its leads stay
    until the place is set."""
    if kind == "image":
        return any(scenes_engine.states_place(spec) for _name, spec in scenes_engine.laid_out_by(specs, path))
    return any(scenes_engine.states_place(spec) for _name, spec in _holders(specs, draft_id))


def _kinds(case: Case, paths: list[str]) -> dict[str, str]:
    """Each file's kind, `video` or `image`, as the media index holds it."""
    return {item["path"]: str(item.get("kind") or "") for item in case.media_items_by_paths(paths) if item.get("path")}


def _proved(specs: list[tuple[str, dict[str, Any]]], taken: set[str], path: str, draft_id: str, kind: str) -> bool:
    """A scene of a video leaves the queue once a proof cites it, the proof standing in
    its place there until it states a place (`scenes.unplaced_proofs`); a picture marked
    to geolocate, once a proof that states a place lays it out."""
    if kind == "image":
        return any(scenes_engine.states_place(spec) for _name, spec in scenes_engine.laid_out_by(specs, path))
    return draft_id in taken


def _orders(case: Case, videos: list[str], proofs: Any = None, specs: Any = None) -> dict[tuple[str, str], int]:
    """Each draft's place among its video's scenes, proofs included, in clip order:
    what Inspect colours a scene by (`lib/scenes.js`, sceneList), so the queue, the
    pill and the reference window draw it in the same colour. A file that is not a
    video has no bar, and its scenes no place."""
    proofs = proofs if proofs is not None else scenes_engine.read_proofs(case)
    # every work read once, and the order taken from the times alone
    return scenes_engine.scene_places(case, videos, proofs, specs if specs is not None else inspectwork.subject_specs(case))


def _placed(row: dict[str, Any], places: dict[tuple[str, str], int]) -> dict[str, Any]:
    return {**row, "order": places.get((row["video"], row["id"]), 0)}


def _work_draft(case: Case, video: str, draft_id: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """One scene of a file's work, or None, and the work it was read from."""
    spec = (inspectwork.find_work(case, video) or {}).get("spec") or {}
    for scene in spec.get("scenes") or []:
        if isinstance(scene, dict) and scene.get("id") == draft_id:
            return scene, spec
    return None, spec


def _draft(case: Case, video: str, draft_id: str) -> dict[str, Any] | None:
    return _work_draft(case, video, draft_id)[0]


def _in_case(case: Case, path: str) -> dict[str, Any] | None:
    entity = case.find_entity(attr="path", value=path)
    return entity if entity is not None and entity.get("type") in ("media", "capture") else None


def _collage_of(case: Case, item: dict[str, Any]) -> str | None:
    """The collage that exported this picture, by the name its entity keeps."""
    source = item.get("source")
    if not isinstance(source, dict) or source.get("op") != scenes_engine.COLLAGE_OP:
        return None
    entity_id = item.get("entity_id")
    entity = case.get_entity(entity_id) if isinstance(entity_id, str) and entity_id else None
    name = ((entity or {}).get("attrs") or {}).get("collage")
    return name if isinstance(name, str) and name else None


def _present(case: Case, paths: list[str]) -> dict[str, dict[str, Any]]:
    """The files still in the case, by path, from the media index: one query, where a
    lookup per file scans every entity of a large case."""
    unique = list(dict.fromkeys(p for p in paths if p))
    found: dict[str, dict[str, Any]] = {}
    for at in range(0, len(unique), 500):
        for item in case.media_items_by_paths(unique[at : at + 500]):
            if item.get("path"):
                found[item["path"]] = item
    return found


# -- the scene being geolocated -------------------------------------------------------


def current(
    case: Case, proofs: Any = None, specs: Any = None, collages: dict[str, list[list[float]]] | None = None
) -> dict[str, Any] | None:
    """The scene the case is geolocating, read afresh, or None.

    One that left meanwhile (deleted in Inspect, proved by a proof stating its place,
    abandoned, its video sent to the Trash) ends here, so nothing is attached to a scene
    that is gone. One a proof took up with no place yet carries that proof's name
    (``proof``), for the pill to open it rather than make another.
    What a caller already read for the whole case is given rather than read twice: the
    proofs (`scenes.read_proofs`), every file's work (`inspectwork.subject_specs`) and
    each video's collages (`scenes.collage_times`).
    """
    with _lock:
        held = dict(_active.get(case.id) or {})
    if not held:
        return None
    video = held["video"]
    item = _present(case, [video]).get(video)
    draft, spec = _work_draft(case, video, held["draft"]) if item is not None else (None, {})
    proofs = proofs if proofs is not None else scenes_engine.read_proofs(case)
    kind = str((item or {}).get("kind") or "") or "video"
    if draft is None or draft.get("abandoned") or _settled(proofs[0], video, draft["id"], kind):
        stop(case, held["draft"])
        return None
    footage = None
    if kind != "image":
        times = (collages if collages is not None else scenes_engine.collage_times(case)).get(video, [])
        footage = scenes_engine.Footage(scenes_engine.strip_times(spec, video), times)
    row = _placed(scene_row(case, video, draft, kind, footage), _orders(case, [video], proofs, specs))
    holders = _holders(proofs[0], draft["id"]) if kind != "image" else []
    if holders:
        row["proof"] = holders[0][0]
    # what the case calls its file, which the pill names
    return {**row, "file_title": scenes_engine.file_title(item, video), "since": held["since"]}


def settle(case: Case) -> bool:
    """Read the scene being geolocated again after something that may have proved it,
    a proof laying its picture out: True when that ended it."""
    with _lock:
        if case.id not in _active:
            return False
    return current(case) is None


def start(case: Case, video: str, draft_id: str) -> dict[str, Any]:
    """Geolocate one scene to prove, in place of any other the case was geolocating."""
    if _in_case(case, video) is None:
        raise CaseError("that file is not in the case")
    draft = _draft(case, video, draft_id)
    if draft is None:
        raise CaseError("that scene is no longer in its file's work")
    proofs = scenes_engine.read_proofs(case)
    kind = _kinds(case, [video]).get(video, "video")
    if _settled(proofs[0], video, draft_id, kind):
        raise CaseError("a proof already geolocates that scene")
    if draft.get("abandoned"):
        raise CaseError("that scene was abandoned: bring it back first")
    since = _now()
    with _lock:
        _active[case.id] = {"video": video, "draft": draft_id, "since": since}
    row = _placed(scene_row(case, video, draft, kind), _orders(case, [video], proofs))
    title = scenes_engine.file_title(_present(case, [video]).get(video), video)
    return {**row, "file_title": title, "since": since}


def stop(case: Case, draft_id: str | None = None) -> bool:
    """End the geolocating, or only when it is about ``draft_id``. True if it ended."""
    with _lock:
        held = _active.get(case.id)
        if held is None or (draft_id is not None and held["draft"] != draft_id):
            return False
        del _active[case.id]
    return True


def repath(case: Case, old: str, new: str, draft_ids: set[str]) -> bool:
    """Follow a scene being geolocated to the file its mark moved to. True if it did."""
    with _lock:
        held = _active.get(case.id)
        if held is None or held["video"] != old or held["draft"] not in draft_ids:
            return False
        held["video"] = new
    return True


def attach(case: Case, path: str) -> dict[str, Any] | None:
    """Attach a capture just filed to the scene being geolocated, if there is one, and
    answer with that scene (``video``, ``id``, ``label``) so the capture can say so."""
    with _lock:
        held = dict(_active.get(case.id) or {})
    if not held:
        return None

    def gather(scene: dict[str, Any]) -> None:
        held_paths = [p for p in scene.get("captures") or [] if isinstance(p, str)]
        if path not in held_paths and len(held_paths) < MAX_CAPTURES:
            held_paths.append(path)
        scene["captures"] = held_paths

    try:
        scene = inspectwork.update_scene(case, held["video"], held["draft"], gather)
    except CaseError:
        stop(case, held["draft"])
        return None
    gathered = scene.get("captures") or []
    return {
        "video": held["video"],
        "id": held["draft"],
        "label": str(scene.get("label") or ""),
        # how many the scene now holds, so the pills count it without asking again
        "captures": len(gathered),
    }


# -- leads ---------------------------------------------------------------------------
#
# A lead is a spot dropped on a map while a scene is geolocated, from the app or the
# extension: a candidate, "maybe here", drawn in the scene's colour with its number. It
# is kept on the scene like its captures (`inspectwork.SCENE_STATE`), never as a place
# of the case, and it goes with the scene: abandoning it or a proof taking it up erases
# them (`forget_leads`). A proof takes its point from its capture, as it always did.


def _held_scene(case: Case) -> dict[str, str]:
    """The scene being geolocated, as held: leads are only ever its."""
    with _lock:
        held = dict(_active.get(case.id) or {})
    if not held:
        raise CaseError("no scene is being geolocated")
    return held


def _on_held(case: Case, change: Any) -> dict[str, Any]:
    held = _held_scene(case)
    try:
        return inspectwork.update_scene(case, held["video"], held["draft"], change)
    except CaseError:
        # gone meanwhile: the geolocating ends with it
        if _draft(case, held["video"], held["draft"]) is None:
            stop(case, held["draft"])
        raise


def add_lead(case: Case, lat: float, lon: float) -> dict[str, Any]:
    """Drop a lead for the scene being geolocated. Answers with it."""
    made: dict[str, Any] = {}

    def drop(scene: dict[str, Any]) -> None:
        leads = inspectwork.clean_leads(scene.get("leads"))
        if len(leads) >= inspectwork.MAX_LEADS:
            raise CaseError(f"a scene keeps at most {inspectwork.MAX_LEADS} leads")
        number = max((p["n"] for p in leads), default=0) + 1
        made.update(id=_new_id("ld"), n=number, lat=float(lat), lon=float(lon))
        scene["leads"] = [*leads, dict(made)]

    _on_held(case, drop)
    return made


def move_lead(case: Case, lead_id: str, lat: float, lon: float) -> dict[str, Any]:
    """Move one lead of the scene being geolocated. Answers with it."""
    moved: dict[str, Any] = {}

    def move(scene: dict[str, Any]) -> None:
        leads = inspectwork.clean_leads(scene.get("leads"))
        one = next((p for p in leads if p["id"] == lead_id), None)
        if one is None:
            raise CaseError("that lead is no longer there")
        one.update(lat=float(lat), lon=float(lon))
        moved.update(one)
        scene["leads"] = leads

    _on_held(case, move)
    return moved


def remove_lead(case: Case, lead_id: str) -> None:
    """Delete one lead of the scene being geolocated; the others keep their numbers."""

    def drop(scene: dict[str, Any]) -> None:
        leads = inspectwork.clean_leads(scene.get("leads"))
        left = [p for p in leads if p["id"] != lead_id]
        if len(left) == len(leads):
            raise CaseError("that lead is no longer there")
        if left:
            scene["leads"] = left
        else:
            scene.pop("leads", None)

    _on_held(case, drop)


def forget_leads(case: Case, video: str, draft_id: str) -> bool:
    """Erase a scene's leads, once it is proved or given up on. True if it held some."""
    draft = _draft(case, video, draft_id)
    if draft is None or "leads" not in draft:
        return False
    try:
        inspectwork.update_scene(case, video, draft_id, lambda scene: scene.pop("leads", None))
    except CaseError:
        return False
    return True


def settle_leads(case: Case, paths: list[str]) -> None:
    """Erase the leads of the scenes of these files whose geolocating is over: a proof
    of the scene now states a checked place (`_settled`), which a save says. A proof
    with no place yet keeps them, for its point to be set on one."""
    worked = [(path, drafts) for path in dict.fromkeys(paths) if (drafts := [d for d in _drafts(case, path) if "leads" in d])]
    if not worked:
        return
    specs = scenes_engine.proof_specs(case)
    kinds = _kinds(case, [path for path, _drafts in worked])
    for path, drafts in worked:
        for draft in drafts:
            if _settled(specs, path, draft["id"], kinds.get(path, "video")):
                forget_leads(case, path, draft["id"])


def draft_leads(case: Case, video: str, draft_id: str) -> dict[str, Any]:
    """The leads a scene holds, taken up by a proof or not: what the proof's point map
    offers to set its point on, with the geolocations imported onto it (``osa``, when it
    has some), whose proof pictures the map shows beside their leads."""
    draft = _draft(case, video, draft_id)
    if draft is None:
        raise CaseError("that scene is no longer in its file's work")
    answer: dict[str, Any] = {"leads": inspectwork.leads_of(draft)}
    if cards := imported(case, video, draft):
        answer["osa"] = cards
    return answer


def imported(case: Case, video: str, draft: dict[str, Any]) -> list[dict[str, Any]]:
    """The geolocations imported onto a scene, as somebody else made them
    (`engine/osaimport.py`), or none."""
    if not inspectwork.clean_osa(draft.get("osa")):
        return []
    # imported here rather than at the top: the import reads this module's rules
    from . import osaimport

    return osaimport.cards(case, video, draft)


# -- what the scene gathered, for its pill ----------------------------------------------


def _thumb(case: Case, item: dict[str, Any] | None) -> str | None:
    rel = (item or {}).get("thumbnail")
    return scenes_engine._existing(case, rel) if isinstance(rel, str) else None


def _in_moments(times: list[float], moments: Sequence[Mapping[str, Any]]) -> bool:
    """Whether a collage counts in a scene, by the rule its count uses (`scenes.Footage`)."""
    if not moments:
        return True
    step = 1 / scenes_engine.DEFAULT_FPS
    return any(scenes_engine.frame_in_moment(t, m["start"], m["end"], step) for t in times for m in moments)


def gathered(case: Case) -> dict[str, Any]:
    """What the scene being geolocated gathered, as its pill lists it: the leads dropped
    for it, the map captures attached to it, and what its file gives it, the frames of the
    video's Inspect strip and its collages inside the scene's moments, or the picture
    itself. Each with the thumbnail the case keeps for it, if any, and a frame with the
    edits Inspect keeps for it. ``geolocating`` is None when no scene is."""
    held = current(case)
    if held is None:
        return {"geolocating": None}
    video, draft_id = held["video"], held["id"]
    draft = _draft(case, video, draft_id) or {}
    answer: dict[str, Any] = {"geolocating": held, "leads": inspectwork.leads_of(draft)}
    if cards := imported(case, video, draft):
        answer["osa"] = cards
    joins: list[str] = []
    if held.get("file_kind") == "image":
        frames: list[dict[str, Any]] = []
        collages: list[dict[str, Any]] = []
    else:
        # a frame never saved keeps Inspect's edits, for the list to draw it as Inspect would save it
        frames = [
            {k: f[k] for k in ("id", "time", "path", "thumb", "edits")}
            for f in scenes_engine.draft_frames(case, video, draft_id)
        ]
        moments = inspectwork.scene_moments(draft)
        # every one the count holds, one never exported included: it has no picture yet
        rows = [row for row in scenes_engine.video_collages(case, video) if _in_moments(row["times"], moments)]
        collages = [
            {"name": row["collage"], "title": row["title"], "path": row.get("export") or None}
            for row in rows
        ]
        joins = _joining(case, video, moments, frames, rows)
    captures = list(held.get("captures") or [])
    present = _present(case, [*captures, *(c["path"] for c in collages if c["path"]), *joins, video])
    answer["captures"] = [
        {"path": p, "title": scenes_engine.file_title(present.get(p), p), "thumb": _thumb(case, present.get(p))}
        for p in captures if p in present
    ]
    answer["frames"] = frames
    answer["collages"] = [{**c, "thumb": _thumb(case, present.get(c["path"]))} for c in collages]
    answer["joins"] = [path for path in joins if path in present]
    if held.get("file_kind") == "image":
        answer["picture"] = {"path": video, "title": held.get("file_title") or video, "thumb": _thumb(case, present.get(video))}
    return answer


def _joining(
    case: Case, video: str, moments: Sequence[Mapping[str, Any]], frames: list[dict[str, Any]], collages: list[dict[str, Any]]
) -> list[str]:
    """The case files a proof open on the scene takes in as they come
    (`tools/proof/gatheredJoin.js`): its frames saved and its collages exported inside a
    passage of it, or anywhere in a scene about the whole video, in clip order. An instant
    gives none, its one frame being the proof's already."""
    passages = [m for m in moments if m.get("end") is not None]
    if moments and not passages:
        return []
    length = scenes_engine.frame_length(case, video) if passages else 0.0

    def inside(time: Any, step: float) -> bool:
        if not moments:
            return True
        if not isinstance(time, (int, float)) or isinstance(time, bool):
            return False
        return any(scenes_engine.frame_in_moment(float(time), m["start"], m["end"], step) for m in passages)

    paths = [f["path"] for f in frames if f.get("path") and inside(f.get("time"), length)]
    step = 1 / scenes_engine.DEFAULT_FPS
    paths += [
        row["export"] for row in collages
        if row.get("export") and (not moments or any(inside(t, step) for t in row.get("times") or []))
    ]
    return list(dict.fromkeys(paths))


def gathered_capture(case: Case, path: str) -> str:
    """A capture the scene being geolocated gathered, checked before it is deleted from
    its pill: nothing else is reached from there."""
    held = current(case)
    if held is None:
        raise CaseError("no scene is being geolocated")
    if path not in (held.get("captures") or []):
        raise CaseError("that capture is not one this scene gathered")
    return path


def remove_gathered_frame(case: Case, frame_id: str) -> dict[str, Any]:
    """Take a frame of the scene being geolocated off its video's Inspect strip, as
    Inspect's × does: only one inside the scene, the rest of the strip untouched. A frame
    saved to the case stays in Media. Answers with the video and the frame."""
    held = current(case)
    if held is None:
        raise CaseError("no scene is being geolocated")
    if held.get("file_kind") == "image":
        raise CaseError("a picture has no frames")
    video = held["video"]
    if not any(f["id"] == frame_id for f in scenes_engine.draft_frames(case, video, held["id"])):
        raise CaseError("that frame is not one of this scene's")
    inspectwork.remove_frame(case, video, frame_id)
    return {"video": video, "frame": frame_id}


def gathered_thumb(case: Case, path: str) -> Path | None:
    """The thumbnail file the case keeps for one of its files, or None."""
    rel = _thumb(case, _present(case, [path]).get(path))
    return case.resolve_inside(rel) if rel else None


def gathered_paths(case: Case) -> set[str]:
    """Every case file the pill of the scene being geolocated shows, for a thumbnail
    asked by path to be one of them."""
    found = gathered(case)
    if found.get("geolocating") is None:
        return set()
    paths = {c["path"] for c in found["captures"]} | {c["path"] for c in found["collages"] if c.get("path")}
    paths |= {f["path"] for f in found["frames"] if f.get("path")}
    if found.get("picture"):
        paths.add(found["picture"]["path"])
    return paths


# -- the same place -------------------------------------------------------------------


def _follow(case: Case, video: str, was: str, now: str) -> bool:
    """Move the scene being geolocated from one draft of a video to another. True if it did."""
    with _lock:
        held = _active.get(case.id)
        if held is None or held["video"] != video or held["draft"] != was:
            return False
        held["draft"] = now
    return True


def join(case: Case, video: str, draft_id: str, into: str) -> dict[str, Any]:
    """Join a scene to prove to another of its video that shows the same place
    (`inspectwork.join_scenes`): one scene, its moments together, or two about the whole
    video, as an older case may hold, made one. The scene being geolocated, if it was
    either, is the joined one. Answers with its row, what an Undo hands back (`unjoin`),
    and whether the scene being geolocated moved."""
    proofs = scenes_engine.read_proofs(case)
    if {draft_id, into} & _taken(proofs[0]):
        raise CaseError("a proof already geolocates that scene")
    done = inspectwork.join_scenes(case, video, draft_id, into, MAX_CAPTURES)
    moved = _follow(case, video, draft_id, into)
    kind = _kinds(case, [video]).get(video, "video")
    row = _placed(scene_row(case, video, done["scene"], kind), _orders(case, [video], proofs))
    return {
        "scene": row,
        "undo": {"kept": done["kept"], "gone": done["gone"], "geolocating": draft_id if moved else None},
        "moved": moved,
    }


def unjoin(case: Case, video: str, kept: Any, gone: Any, geolocating: Any = None) -> dict[str, Any]:
    """Put two joined scenes back as they were (`inspectwork.unjoin_scenes`), the one
    that was being geolocated geolocated again while the joined one still is. Answers
    with both rows and whether the scene being geolocated moved."""
    done = inspectwork.unjoin_scenes(case, video, kept, gone, MAX_CAPTURES)
    back = done["gone"]["id"]
    moved = geolocating == back and _follow(case, video, done["scene"]["id"], back)
    kind = _kinds(case, [video]).get(video, "video")
    places = _orders(case, [video])
    rows = [_placed(scene_row(case, video, one, kind), places) for one in (done["scene"], done["gone"])]
    return {"scenes": rows, "moved": moved}


# -- abandoning -----------------------------------------------------------------------


def abandon(case: Case, video: str, draft_id: str, reason: Any = "") -> dict[str, Any]:
    """Give up on a scene to prove, with a word if the analyst has one. It stays where
    it is, and `restore` brings it back as it was, captures and all, though not the
    leads dropped for it, which go with the search."""
    if reason is not None and not isinstance(reason, str):
        raise CaseError("the reason is text")
    word = (reason or "").strip()[:MAX_REASON]

    def leave(scene: dict[str, Any]) -> None:
        scene["abandoned"] = {"reason": word, "at": _now()}
        # its leads go with it: a scene taken up again starts its search anew
        scene.pop("leads", None)

    scene = inspectwork.update_scene(case, video, draft_id, leave)
    stop(case, draft_id)
    return scene_row(case, video, scene, _kinds(case, [video]).get(video, "video"))


def restore(case: Case, video: str, draft_id: str) -> dict[str, Any]:
    """Take an abandoned scene up again."""
    scene = inspectwork.update_scene(case, video, draft_id, lambda one: one.pop("abandoned", None))
    return scene_row(case, video, scene, _kinds(case, [video]).get(video, "video"))


def _proof_entity(case: Case, name: str) -> dict[str, Any]:
    entity = case.find_entity(attr="spec", value=layout.proof_spec_rel(name))
    if entity is None or entity.get("type") != "proof":
        raise CaseError("no such proof in the case")
    return entity


def _proof_spec(case: Case, name: str) -> dict[str, Any]:
    try:
        spec = json.loads(case.resolve_inside(layout.proof_spec_rel(name)).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CaseError("that proof cannot be read") from exc
    return spec if isinstance(spec, dict) else {}


def _proof_video(spec: dict[str, Any]) -> str | None:
    stated = scenes_engine.stated_scene(spec)
    return stated["video"] if stated else None


def abandon_proof(case: Case, name: str, reason: Any = "") -> dict[str, Any]:
    """Give up on a proof that states no place, as on a scene still to prove: it stays
    as it is, greyed among the abandoned, and `restore_proof` takes it up again. One
    that states a place is Proved, and refused."""
    if reason is not None and not isinstance(reason, str):
        raise CaseError("the reason is text")
    entity = _proof_entity(case, name)
    spec = _proof_spec(case, name)
    if scenes_engine.states_place(spec):
        raise CaseError("this proof states a place: it is proved")
    word = (reason or "").strip()[:MAX_REASON]
    abandoned = {"reason": word, "at": _now()}
    case.update_entity(entity["id"], {"attrs": {"abandoned": abandoned}})
    return {"proof": name, "video": _proof_video(spec), "state": scenes_engine.ABANDONED, "abandoned": abandoned}


def restore_proof(case: Case, name: str) -> dict[str, Any]:
    """Take an abandoned proof up again."""
    entity = _proof_entity(case, name)
    if (entity.get("attrs") or {}).get("abandoned") is not None:
        case.update_entity(entity["id"], {"attrs": {"abandoned": None}})
    return {"proof": name, "video": _proof_video(_proof_spec(case, name)), "state": scenes_engine.PROGRESS, "abandoned": None}


# -- marking a whole file -------------------------------------------------------------


def mark(case: Case, path: str, label: Any = "", start: Any = None, end: Any = None) -> dict[str, Any]:
    """Mark a picture or a video to geolocate from outside Inspect, and answer with its scene.

    A picture is marked whole. A video is marked whole, or over ``start``–``end`` (an
    instant without an end), the scene already there at that time if there is one, a
    live one before one given up on. A video is one place or several: a time marked on
    one whose only live scene is still to prove and about the whole video goes to that
    scene (`whole_taker`), as Inspect's S does, and marking whole one that already
    holds passages is refused. Marked whole, a video with a live scene about the whole
    of it answers that scene, never a second. A time marked on one an older case left
    with several scenes about the whole video and none at a time is refused until they
    are joined, since either could take it. A collage composed from one video's frames belongs to that
    video: marking it marks the video, over the same time. A frame Inspect cut belongs
    to its video's scenes and a capture is an answer, not a question: neither is marked.
    """
    if label is not None and not isinstance(label, str):
        raise CaseError("a scene label must be text")
    entity = case.find_entity(attr="path", value=path)
    if entity is None or entity.get("type") != "media":
        raise CaseError("only a file of the case's media is marked to geolocate")
    kind = _kinds(case, [path]).get(path)
    if kind not in ("image", "video"):
        raise CaseError("only a picture or a video is marked to geolocate")
    if kind == "image":
        origin = scenes_engine.frame_origins(case, [path]).get(path)
        if origin is not None:
            if not _composed(case, path):
                raise CaseError("a frame cut from a video belongs to its video's scenes")
            path, kind = origin[0], "video"
    at = scenes_engine._seconds(start) if start is not None else None
    until = scenes_engine._seconds(end) if end is not None and at is not None else None
    if start is not None and at is None:
        raise CaseError("a scene's start is a time in seconds")
    if kind == "image" and at is not None:
        raise CaseError("a picture is marked whole")
    if until is not None and at is not None and until <= at:
        raise CaseError("a scene must end after it starts")
    word = (label or "").strip()[: inspectwork.MAX_SCENE_LABEL]

    # the scene holding that one moment, a live one first: one holding further moments
    # is another scene
    def held() -> dict[str, Any] | None:
        found = [
            s for s in _drafts(case, path)
            if _same(s.get("start"), at) and _same(s.get("end"), until) and not s.get("more")
        ]
        return next((s for s in found if not s.get("abandoned")), found[0] if found else None)

    # the whole of a video that already holds passages is not one place; a whole scene
    # still standing beside them, an older case's, is only answered
    if at is None and kind == "video":
        standing = held()
        if (standing is None or standing.get("abandoned")) and holds_passages(case, path):
            raise CaseError("scenes already hold passages of this video, so the whole of it is not one place")

    # an older case's several scenes about the whole video, nothing at a time: either could
    # take the time, so they are joined first
    if at is not None and kind == "video" and held() is None:
        live = [row for row in _rows(case, path)["scenes"] if not row.get("abandoned")]
        if sum(row["kind"] == "draft" and row["start"] is None for row in live) > 1 and not any(map(_timed, live)):
            raise CaseError("this video has several scenes about the whole of it: join them in Inspect first")
    whole = whole_taker(case, path) if at is not None and held() is None else None
    if whole is not None:
        inspectwork.retime_scene(case, path, whole["id"], at, until)
        return scene_row(case, path, _draft(case, path, whole["id"]) or whole, kind)
    inspectwork.add_scenes(case, path, [{"start": at, "end": until, "label": word}])
    scene = held()
    if scene is None:
        raise CaseError("that file holds as many scenes as it can")
    return scene_row(case, path, scene, kind)


def _rows(case: Case, video: str) -> dict[str, Any]:
    """The video's scenes as `scenes.video_scenes` lists them, without reading its collages,
    which only count what a scene gathers."""
    return scenes_engine.video_scenes(case, video, collages=[])


def _timed(row: dict[str, Any]) -> bool:
    return row["start"] is not None if row["kind"] == "draft" else bool(row.get("moments"))


def holds_passages(case: Case, video: str) -> bool:
    """Whether a live scene of this video, still to prove or a proof's, states passages."""
    return any(not row.get("abandoned") and _timed(row) for row in _rows(case, video)["scenes"])


#: What `barred` answers, in the words a refusal says.
BARRED = {
    "whole": "another scene of this video is already about the whole video",
    "timed": "other scenes of this video already hold passages, so the whole of it is not one place",
}


def barred(rows: list[dict[str, Any]], but: str | None = None) -> str:
    """Why a scene still to prove may not be about the whole video, or '' when it may: as
    the video's one live scene still to prove, with no scene holding passages beside it.
    ``whole`` when another live one is about the whole video already, ``timed`` when a
    live scene holds passages, a proof's included. ``but`` is the scene asking, left out.
    A proof about the whole video is an answer, not a question, and bars nothing
    (`lib/scenes.js`, wholeBarred)."""
    others = [r for r in rows if not r.get("abandoned") and not (r["kind"] == "draft" and r.get("id") == but)]
    if any(r["kind"] == "draft" and r["start"] is None for r in others):
        return "whole"
    return "timed" if any(_timed(r) for r in others) else ""


def retime(case: Case, video: str, draft_id: str, start: Any, end: Any, more: Any = None) -> dict[str, Any]:
    """Give a scene to prove a new time (`inspectwork.retime_scene`), the whole video only
    as the video's one live scene still to prove with no passages beside it (`barred`).
    Answers with the time it had."""
    if start is None and end is None and _kinds(case, [video]).get(video) == "video":
        why = barred(_rows(case, video)["scenes"], draft_id)
        if why:
            raise CaseError(BARRED[why])
    return inspectwork.retime_scene(case, video, draft_id, start, end, more)


def save_work(case: Case, subject: str, spec: Any) -> dict[str, Any]:
    """Inspect's save of a file's work (`inspectwork.save_work`), which keeps a video one
    place or several going forward and stays lenient for what an older case holds.

    A scene the work held with a time and the save makes the whole video, beside another
    live scene about it or scenes holding passages (`barred`, read off the save itself
    and the proofs), keeps the time it had rather than the save being refused, which
    would leave the rest of the work unsaved. Inspect never sends one; an Undo stepping
    back over such a change can. ``kept`` names each with its time and why, and Inspect
    takes the time back. Scenes the save adds, and the ones it leaves as they were, are
    kept as sent, whatever the case already held.
    """
    return inspectwork.save_work(case, subject, spec, lambda scenes, stored: _keep_times(case, subject, scenes, stored))


def _keep_times(case: Case, subject: str, scenes: list[dict[str, Any]], stored: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Give back their stored time to the scenes a save would make the whole video where
    the video is several places or one already, in place, and answer them."""
    before = {s["id"]: s for s in stored if isinstance(s.get("id"), str)}
    turned = [s for s in scenes if s["start"] is None and inspectwork.scene_moments(before.get(s["id"]) or {})]
    # most saves turn nothing, and read nothing more
    if not turned or _kinds(case, [subject]).get(subject) != "video":
        return []
    proofs = scenes_engine.read_proofs(case)
    hidden = _taken(proofs[0])
    listed = scenes_engine.video_scenes(case, subject, proofs, works={subject: {}}, collages=[])
    # the proofs as listed, and the scenes still to prove as the save states them
    rows = [row for row in listed["scenes"] if row["kind"] == "proof"]
    rows += [
        {"kind": "draft", "id": s["id"], "start": s["start"], "abandoned": (before.get(s["id"]) or {}).get("abandoned")}
        for s in scenes if s["id"] not in hidden
    ]
    kept = []
    for scene in turned:
        why = barred(rows, scene["id"])
        if not why:
            continue
        time = inspectwork.scene_time(inspectwork.scene_moments(before[scene["id"]]))
        scene.update(start=time["start"], end=time["end"])
        if "more" in time:
            scene["more"] = time["more"]
        kept.append({"id": scene["id"], **time, "why": why})
    return kept


def whole_taker(case: Case, video: str) -> dict[str, Any] | None:
    """The scene about the whole video that a time marked on it goes to, or None: the
    video's one live scene still to prove, about the whole video, with no live proof
    stating passages beside it (`lib/scenes.js`, wholeTaker). It keeps its label, its
    captures and its geolocating. One among other scenes still to prove, an older
    case's, is left as it is, and a proof about the whole video is an answer, not a
    question, so it lets the scene take the time. A save never hands a scene a time on
    its own: only a mark asks."""
    if _kinds(case, [video]).get(video) != "video":
        return None
    rows = _rows(case, video)["scenes"]
    live = [row for row in rows if not row.get("abandoned")]
    drafts = [row for row in live if row["kind"] == "draft"]
    if len(drafts) != 1 or drafts[0]["start"] is not None:
        return None
    if any(row["kind"] == "proof" and row.get("moments") for row in live):
        return None
    return _draft(case, video, drafts[0]["id"])


def _composed(case: Case, path: str) -> bool:
    items = case.media_items_by_paths([path])
    source = (items[0].get("source") if items else None) or {}
    return isinstance(source, dict) and source.get("op") == scenes_engine.COLLAGE_OP


def _same(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 1e-6


def _drafts(case: Case, path: str) -> list[dict[str, Any]]:
    work = inspectwork.find_work(case, path)
    return [s for s in ((work or {}).get("spec") or {}).get("scenes") or [] if isinstance(s, dict) and isinstance(s.get("id"), str)]



# -- the queue ------------------------------------------------------------------------


@one_reading
def queue(case: Case, with_proofs: bool = False) -> dict[str, Any]:
    """Every scene still to prove in the case, grouped by its file, the file most
    recently worked on first and each file's scenes in clip order, the whole video
    first. Those a proof took up are Proved and left out; the abandoned stay, marked.

    ``with_proofs`` adds, under ``proofs`` beside a file's scenes, the proofs made for
    a scene of it that state no place yet: the app's To-do lists them, while the
    extension, which only geolocates scenes, reads the queue without them."""
    proofs = scenes_engine.read_proofs(case)
    taken = _taken(proofs[0])
    # every file's work read once, for its scenes, their order and what the video gives them
    specs = inspectwork.subject_specs(case)
    works = [(subject, drafts) for subject, _touched, drafts in inspectwork.scene_works(case, specs)]
    unplaced = scenes_engine.unplaced_proofs(case, proofs) if with_proofs else {}
    # a video whose only scenes left are proofs with no place has no draft in the queue
    worked = {subject for subject, _drafts in works}
    works += [(video, []) for video in unplaced if video not in worked]
    kinds = _kinds(case, [subject for subject, _drafts in works])
    places = _orders(case, [subject for subject, _drafts in works if kinds.get(subject) == "video"], proofs, specs)
    present = _present(case, [subject for subject, _drafts in works])
    # what each video gives its scenes: its strip's frames, and its collages read in one pass
    collages = scenes_engine.collage_times(case) if any(kinds.get(s) == "video" and d for s, d in works) else {}
    files = []
    for subject, drafts in works:
        item = present.get(subject)
        kind = kinds.get(subject, "video")
        if item is None:
            continue
        footage = (
            scenes_engine.Footage(scenes_engine.strip_times(specs.get(subject), subject), collages.get(subject, []))
            if kind == "video" else None
        )
        rows = [
            _placed(scene_row(case, subject, d, kind, footage), places)
            for d in drafts
            if not _proved(proofs[0], taken, subject, d["id"], kind)
        ]
        open_proofs = unplaced.get(subject, [])
        if not rows and not open_proofs:
            continue
        rows.sort(key=lambda r: (-math.inf, -math.inf) if r["start"] is None else (r["start"], r["end"] or r["start"]))
        title = scenes_engine.file_title(item, subject)
        row: dict[str, Any] = {"video": subject, "title": str(title), "kind": kind, "scenes": rows}
        if with_proofs:
            row["proofs"] = [
                _placed(proof, places)
                for proof in sorted(open_proofs, key=lambda r: math.inf if r["start"] is None else r["start"])
            ]
        # a picture a collage exported names it, so its row opens the collage
        made_by = _collage_of(case, item)
        if made_by:
            row["collage"] = made_by
        files.append(row)
    return {"files": files, "geolocating": current(case, proofs, specs, collages if collages else None)}
