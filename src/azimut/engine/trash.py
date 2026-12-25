"""Deleting an artifact stops being final.

The live graph keeps hard-deleting. What a delete leaves behind is a journal
row holding the recipe to undo it, and the files moved aside into
``.trash/<group_id>/`` under numbered slots. Nothing else in the app learns that
a trash exists — no catalog query, no search, no picker, no future tool has to
remember to filter out deleted rows. That is the whole reason a journal was
chosen over a ``trashed`` status.

**Slots, not mirrored paths.** The group directory used to reproduce each
artifact's case-relative path under itself, which stacked two case trees on top
of each other and made the trash the longest path the app could produce — enough
to break the 260-character Windows limit on its own. The journal already records
where every file came from, so the directory holds ``0``, ``1``, ``2`` and the
payload's ``slots`` list says which is which.

One row is one **delete action**, not one entity: deleting a video takes its
Inspect work with it in a single group, and restoring it brings the whole
cascade back at once.

What travels: everything the artifact registry says an entity owns. What does
not: thumbnails, which are a shared content-addressed cache — moving one aside
would blank a surviving row, so a delete drops it as before and a restore
re-queues it.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from .. import layout
from ..workspace import Case, CaseError, _new_id, ensure_dir
from . import artifacts as artifact_engine
from . import entity_images as entity_image_engine
from . import inspectwork
from . import links as link_engine
from . import statements as statement_engine
from . import thumbnails as thumbnail_engine


def _group_dir(case: Case, group_id: str) -> Path:
    """The directory one delete action's files wait in.

    Resolved through the case so a group id from a request can never address
    anything outside it.
    """
    if not group_id or "/" in group_id or "\\" in group_id or group_id.startswith("."):
        raise CaseError(f"invalid trash group '{group_id}'")
    return case.resolve_inside(f"{layout.TRASH_DIR}/{group_id}")


def slots_for(files: list[str]) -> list[str]:
    """The in-group name each file waits under. Positional, so the payload's
    ``files`` and ``slots`` lists line up index for index."""
    return [str(index) for index, _ in enumerate(files)]


def _moved(payload: dict[str, Any]) -> list[tuple[str, str]]:
    """(case-relative path, slot) pairs for one group.

    A group written before the slots existed is not readable here — the schema-4
    migration flattens every one of them on open, so a payload without ``slots``
    means the migration did not run and silence would restore nothing.
    """
    files: list[str] = list(payload.get("files") or [])
    if not files:
        return []
    slots: list[str] = list(payload.get("slots") or [])
    if len(slots) != len(files):
        raise CaseError("trash group predates numbered slots and was not migrated")
    # A slot is only ever the number `slots_for` gives: anything else would name a
    # place outside the group.
    if slots != slots_for(files):
        raise CaseError("trash group names a slot the Trash never gives")
    return list(zip(files, slots))


def _dir_size(path: Path) -> int:
    if not path.is_dir():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _move(src: Path, dst: Path) -> None:
    """Move one path without ever overwriting an unrelated artifact."""
    ensure_dir(dst.parent)
    if dst.exists():
        raise CaseError(f"'{dst}' already exists")
    shutil.move(str(src), str(dst))


def collect_links(case: Case, entity_ids: set[str]) -> list[dict[str, Any]]:
    """Every link incident to the group, deduped — chain edges *and* relations.

    Relations are the loss nothing else records: a derivation leaves a tombstone
    on the survivor, but "this photo was recorded at this place" vanishes without a
    trace. So the payload carries all of them, and a restore puts back whichever
    still has both ends.
    """
    seen: dict[str, dict[str, Any]] = {}
    for entity_id in entity_ids:
        for link in case.links_of(entity_id):
            seen[link["id"]] = link
    return list(seen.values())


def _travelling_files(case: Case, entities: list[dict[str, Any]]) -> list[str]:
    """Return existing owned paths without children already covered by a folder."""
    paths = list(
        dict.fromkeys(
            rel
            for entity in entities
            for rel in artifact_engine.owned(case, entity)
        )
    )
    kept: list[str] = []
    for rel in sorted(paths, key=lambda value: len(Path(value).parts)):
        parts = Path(rel).parts
        if any(parts[: len(Path(parent).parts)] == Path(parent).parts for parent in kept):
            continue
        kept.append(rel)
    return kept


def send(
    case: Case,
    entities: list[dict[str, Any]],
    tombstones: list[dict[str, Any]],
    also: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Journal a delete before changing files, indexes or graph rows.

    ``also`` is links between survivors that the delete takes back with it (a deleted
    proof's point posed on footage that stays): journalled with the group, so a
    restore puts them back with everything else.
    """
    with case.lock:
        group_id = _new_id("t")
        root = _group_dir(case, group_id)
        ids = {e["id"] for e in entities}
        links = collect_links(case, ids)
        known = {link["id"] for link in links}
        links += [link for link in also or [] if link["id"] not in known]
        entity_images = case.entity_images_touching(list(ids))
        files = _travelling_files(case, entities)
        target = entities[0]
        payload = {
            "entities": entities,
            "links": links,
            "entity_images": entity_images,
            "files": files,
            "slots": slots_for(files),
            "tombstones": tombstones,
            # Whose words follow the names in them: an end renamed or merged while the
            # Claim waits here is named as it is on the day it comes back.
            "written": case.own_sentences([e["id"] for e in entities if statement_engine.stated_by(e)]),
        }
        group = case.add_trash_group(
            group_id,
            label=str(target.get("label") or target.get("id")),
            type_=str(target.get("type") or ""),
            item_count=len(entities),
            size_bytes=0,
            payload=payload,
            state="preparing",
        )
        try:
            for entity in entities:
                artifact_engine.unfile(case, entity)
            for rel, slot in _moved(payload):
                source = case.resolve_inside(rel)
                if source.exists():
                    _move(source, root / slot)
                case.prune_note_dirs(rel)
            entity_image_engine.prune_empty_dirs(case)
            return case.update_trash_group(group_id, size_bytes=_dir_size(root))
        except Exception:
            _rollback_delete(case, group)
            raise


def send_analysis_view(case: Case, view: dict[str, Any]) -> dict[str, Any]:
    """Journal the deletion of one saved reading.

    A view owns no file and is not an entity, but it is still case state the analyst
    named. Keeping it in the same Trash journal gives the deletion the same way back
    without polluting the semantic graph with presentation records.
    """
    with case.lock:
        group_id = _new_id("t")
        return case.add_trash_group(
            group_id,
            label=str(view.get("name") or view.get("id") or "Analysis view"),
            type_="analysis-view",
            item_count=1,
            size_bytes=0,
            payload={
                "entities": [],
                "links": [],
                "entity_images": [],
                "analysis_views": [view],
                "files": [],
                "slots": [],
                "tombstones": [],
            },
            state="preparing",
        )


def commit(case: Case, group_id: str) -> dict[str, Any]:
    """Publish a fully completed delete in the user-visible trash."""
    with case.lock:
        return case.update_trash_group(group_id, state="ready")


def rollback(case: Case, group_id: str) -> None:
    """Undo a delete that did not reach its durable ready state."""
    with case.lock:
        group = case.get_trash_group(group_id)
        if group is not None:
            _rollback_delete(case, group)


def restore(case: Case, group_id: str) -> dict[str, Any]:
    """Put one delete action back, all of it or none.

    In this order, because the order is the correctness:

    1. every destination is checked free, then the files move back — a restore
       that would overwrite something refuses instead, naming the path, rather
       than renaming an artifact behind the analyst;
    2. the entities come back with their original ids, since the delete freed
       them and every recorded path still points at them;
    3. image galleries and links come back where both ends survived; losses are
       counted rather than hidden;
    4. the tombstones this delete wrote on survivors are lifted;
    5. restored media are filed in the browse index again and their thumbnails
       re-queued, because a thumbnail was dropped rather than moved.
    """
    with case.lock:
        group = case.get_trash_group(group_id)
        if group is None or group.get("state") != "ready":
            raise CaseError(f"trash group '{group_id}' not found")
        payload = group.get("payload") or {}
        root = _group_dir(case, group_id)
        occupied = [
            rel for rel, slot in _moved(payload)
            if (root / slot).exists() and case.resolve_inside(rel).exists()
        ]
        if occupied:
            raise CaseError(
                f"'{occupied[0]}' is back in the case; rename or delete it before restoring"
            )
        behind = _areas_in_the_trash(case, payload, root)
        if behind:
            raise CaseError(
                f"this routine draws on an area that is in the Trash; restore '{behind[0]}' first"
            )
        behind = _ends_in_the_trash(case, payload)
        if behind:
            raise CaseError(
                f"this claim ties two things and one is in the Trash; restore '{behind[0]}' first"
            )
        group = case.update_trash_group(group_id, state="restoring")
        return _finish_restore(case, group)


def _areas_in_the_trash(case: Case, payload: dict[str, Any], root: Path) -> list[str]:
    """The Trash groups holding a Detect area a routine being restored draws on.

    A routine reads its areas by reference, so restored alone it would come back
    as a file Detect cannot open. An area deleted for good is not asked for: the
    routine then opens without it, saying so, and can be given another.
    """
    moved = dict(_moved(payload))
    wanted: set[str] = set()
    for entity in payload.get("entities") or []:
        if entity.get("type") != "analysis-follow-up":
            continue
        slot = moved.get(str((entity.get("attrs") or {}).get("spec") or ""))
        try:
            spec = json.loads((root / slot).read_text(encoding="utf-8")) if slot else {}
        except (OSError, ValueError):
            continue
        for pair in spec.get("area_dates") or []:
            rel = f"{layout.ANALYSIS_DIR}/areas-{pair.get('area_id')}.json"
            try:
                present = case.resolve_inside(rel).exists()
            except CaseError:
                continue
            if rel not in moved and not present:
                wanted.add(rel)
    if not wanted:
        return []
    labels = []
    for listed in case.list_trash():  # listed without payloads, to stay bounded
        group = case.get_trash_group(listed["id"]) or {}
        if any(rel in wanted for rel, _slot in _moved(group.get("payload") or {})):
            labels.append(listed["label"])
    return labels


def _ends_in_the_trash(case: Case, payload: dict[str, Any]) -> list[str]:
    """The Trash groups holding an end of a tie a restored Claim states.

    Back without it, *is part of 41st Brigade* would read as *is under no known
    organization* (`engine/statements.py`). An end deleted for good is not asked for:
    the Claim then comes back stating no tie (`_untie_the_lost`).
    """
    wanted = {end for ends in _lost_ends(case, payload).values() for end in ends}
    if not wanted:
        return []
    wanted |= {moved["id"] for moved in case.entity_redirects(list(wanted)).values()}
    return [
        listed["label"] for listed in case.list_trash()
        if any(
            entity.get("id") in wanted
            for entity in ((case.get_trash_group(listed["id"]) or {}).get("payload") or {}).get("entities") or []
        )
    ]


def _lost_ends(case: Case, payload: dict[str, Any]) -> dict[str, list[str]]:
    entities = list(payload.get("entities") or [])
    returning = {entity["id"] for entity in entities}

    def held(entity_id: str) -> bool:
        if entity_id in returning or case.get_entity(entity_id) is not None:
            return True
        # Merged into another since: its connectors land on the survivor.
        moved = case.entity_redirects([entity_id]).get(entity_id)
        return moved is not None and case.get_entity(moved["id"]) is not None

    return statement_engine.lost_ends(entities, list(payload.get("links") or []), held)


def _untie_the_lost(case: Case, entities: list[dict[str, Any]], lost: set[str]) -> int:
    """Leave as an ordinary Claim one whose tie no longer stands: an end is gone for good,
    was merged into the other, or was retyped. Returns how many."""
    untied = 0
    for entity in entities:
        if statement_engine.stated_by(entity) is None:
            continue
        if entity["id"] in lost or not statement_engine.fits(case, entity):
            statement_engine.untie(case, str(entity["id"]))
            untied += 1
    return untied


def purge(case: Case, group_id: str) -> None:
    """Drop one group for good. The entity left the graph when it was deleted,
    so this is a directory and a row, never a second trip through the delete
    chokepoint."""
    with case.lock:
        group = case.get_trash_group(group_id)
        if group is None or group.get("state") != "ready":
            raise CaseError(f"trash group '{group_id}' not found")
        _drop_dir(case, group_id)
        case.remove_trash_group(group_id)
        # Gone for good now: the redirects to these entities and the merges they took
        # in go with them, as they would have with a case that never held them.
        gone = [
            str(entity["id"])
            for entity in (group.get("payload") or {}).get("entities") or []
            if entity.get("id")
        ]
        if gone:
            case.forget_merges_of(gone)
        inspectwork.forget_legacy(case)


def empty(case: Case) -> int:
    """Purge every group. Returns how many were dropped."""
    with case.lock:
        ids = [group["id"] for group in case.list_trash()]
        for group_id in ids:
            purge(case, group_id)
        return len(ids)


def recover(case: Case) -> None:
    """Resolve interrupted filesystem operations whenever a case is opened."""
    with case.lock:
        for group in case.list_incomplete_trash():
            state = group.get("state")
            if state == "restoring":
                _finish_restore(case, group)
                continue
            if state != "preparing":
                raise CaseError(
                    f"trash group '{group['id']}' has an unknown state '{state}'"
                )
            entities = list((group.get("payload") or {}).get("entities") or [])
            views = list((group.get("payload") or {}).get("analysis_views") or [])
            if (
                any(case.get_entity(entity["id"]) is not None for entity in entities)
                or any(
                    case.get_analysis_view(str(view.get("id") or "")) is not None
                    for view in views
                )
            ):
                _rollback_delete(case, group)
            else:
                case.update_trash_group(group["id"], state="ready")


def _restore_files(case: Case, group: dict[str, Any]) -> None:
    payload = group.get("payload") or {}
    root = _group_dir(case, group["id"])
    for rel, slot in _moved(payload):
        source = root / slot
        destination = case.resolve_inside(rel)
        if source.exists():
            _move(source, destination)
        elif not destination.exists():
            raise CaseError(f"trash artifact '{rel}' is missing")


def _restore_records(case: Case, group: dict[str, Any]) -> dict[str, int]:
    payload = group.get("payload") or {}
    entities: list[dict[str, Any]] = list(payload.get("entities") or [])
    lost = set(_lost_ends(case, payload))
    result = case.reinsert(entities, list(payload.get("links") or []))
    result["claims_untied"] = _untie_the_lost(case, entities, lost)
    if payload.get("written"):
        case.write_sentences(payload["written"])
    result.update(case.reinsert_entity_images(list(payload.get("entity_images") or [])))
    result["analysis_views"] = case.reinsert_analysis_views(
        list(payload.get("analysis_views") or [])
    )
    for scar in payload.get("tombstones") or []:
        link_engine.remove_tombstone(case, scar["entity"], scar["path"])
    for entity in entities:
        refiled = artifact_engine.refile(case, entity)
        if refiled:
            thumbnail_engine.enqueue(case, refiled)
    return result


def _finish_restore(case: Case, group: dict[str, Any]) -> dict[str, Any]:
    _restore_files(case, group)
    result = _restore_records(case, group)
    _drop_dir(case, group["id"])
    case.remove_trash_group(group["id"])
    # A file keeps one Inspect work. Bringing back an older one, or a session from
    # before 0.3.1, next to the work done since merges them rather than leaving two.
    entities = (group.get("payload") or {}).get("entities") or []
    if any(entity.get("type") == inspectwork.WORK_TYPE for entity in entities):
        inspectwork.normalize(case)
    return {"status": "restored", **result, "group": group["id"]}


def _rollback_delete(case: Case, group: dict[str, Any]) -> None:
    _restore_files(case, group)
    _restore_records(case, group)
    _drop_dir(case, group["id"])
    case.remove_trash_group(group["id"])


def _drop_dir(case: Case, group_id: str) -> None:
    """Remove one group's directory, and the trash root once it holds nothing —
    an emptied trash leaves a case exactly as it was born."""
    group = _group_dir(case, group_id)
    if group.exists():
        shutil.rmtree(group)
    root = case.trash_dir
    if root.is_dir() and not any(root.iterdir()):
        root.rmdir()
