"""Where a thing was already seen, and a loss already counted.

Two questions asked while something is being filed or read: *which proofs show this unit*,
for its Details and its card on a Wall, and *is this loss another source of one the unit
already counts*, before Geo Proof counts it twice. Both read the links and the Claims and
file nothing.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from . import links as link_engine
from . import satellite, statements
from .temporal import TemporalEndpoint, TemporalError, parse_temporal

if TYPE_CHECKING:
    from ..workspace import Case

#: How many days apart two reports of one loss may be.
SAME_LOSS_DAYS = 7
_LOST = frozenset({"destroyed", "damaged", "abandoned"})
_NAMES = (link_engine.ABOUT, link_engine.JOINS, link_engine.AT)
_RULED_OUT = -1


def _kept(row: dict[str, Any]) -> bool:
    return (row.get("provenance") or {}).get("status") != "suggested" and row.get("confidence") != _RULED_OUT


def proofs_of(case: Case, entity_id: str) -> list[dict[str, Any]]:
    """The proofs a thing is seen in, the last first, each with its day and its place.

    ``seen`` is true for one that names it as seen, and false for one that only supports
    something said of it: a Claim's source shows the claim, not always the thing.
    """
    touching = case.links_touching([entity_id])
    named = {
        link["from"] for link in touching
        if link["type"] in (link_engine.MENTIONS, link_engine.DEPICTS) and link["to"] == entity_id and _kept(link)
    }
    claims = [link["from"] for link in touching if link["type"] in _NAMES and link["to"] == entity_id]
    said = [row["id"] for row in case.entities_by_ids(claims) if row["type"] == "claim" and _kept(row)]
    cited = {link["to"] for link in case.links_touching(said, types=[link_engine.CITES], end_types=["proof"])} if said else set()
    proofs = [row for row in case.entities_by_ids([*named, *cited]) if row["type"] == "proof"]
    places = _places(case, [row["id"] for row in proofs])
    out = []
    for row in proofs:
        attrs = row.get("attrs") or {}
        out.append({
            "id": row["id"], "type": "proof", "label": row["label"],
            "attrs": {"spec": attrs.get("spec"), "thumb": attrs.get("thumb")},
            "when": attrs.get("when") or None, "places": places.get(row["id"], []), "seen": row["id"] in named,
        })
    return sorted(out, key=lambda one: (str(one["when"] or ""), one["label"]), reverse=True)


def _places(case: Case, proofs: list[str]) -> dict[str, list[dict[str, Any]]]:
    links = [
        link for link in (case.links_touching(proofs, types=list(satellite.PLACE_VERBS), end_types=["place"]) if proofs else [])
        if _kept(link)
    ]
    labels = {row["id"]: row["label"] for row in case.entities_by_ids([link["to"] for link in links])}
    out: dict[str, list[dict[str, Any]]] = {}
    for link in links:
        one = {"id": link["to"], "label": labels.get(link["to"], "")}
        if one["label"] and one not in out.setdefault(link["from"], []):
            out[link["from"]].append(one)
    return out


def _days(raw: Any) -> tuple[date, date] | None:
    """The first and the last civil day a stated date may mean: a month is all its days."""
    try:
        value = parse_temporal(raw)
        return _civil(value.start)[0], _civil(value.end or value.start)[1]
    except (TemporalError, ValueError):
        return None


def _civil(end: TemporalEndpoint) -> tuple[date, date]:
    """The days one end of a date covers, in whatever zone it was written."""
    if end.zone != "date-only" or end.earliest is None or end.latest is None:
        day = date.fromisoformat(end.raw[:10])
        return day, day
    return date.fromisoformat(end.earliest[:10]), date.fromisoformat(end.latest[:10]) - timedelta(days=1)


def _apart(one: tuple[date, date] | None, other: tuple[date, date] | None) -> int | None:
    """Days between two dates, 0 when they meet or when neither is known."""
    if one is None or other is None:
        return 0 if one is other else None
    return max(0, (other[0] - one[1]).days, (one[0] - other[1]).days)


def losses_near(case: Case, unit: str, model: str, when: str, *, but: str | None = None) -> list[dict[str, Any]]:
    """What the unit already lost of that model within a week, the nearest first.

    ``but`` is the proof asking: a loss that rests on it already is its own.
    """
    about = [link["from"] for link in case.links_touching([unit], types=[link_engine.ABOUT]) if link["to"] == unit]
    counts = {
        row["id"]: row for row in case.entities_by_ids(about)
        if row["type"] == "claim" and _kept(row)
        and (row.get("attrs") or {}).get(statements.STATES) == "equipped-with"
        and (row.get("attrs") or {}).get("condition") in _LOST
        and (row.get("attrs") or {}).get("confidence") != "refuted"
    }
    if not counts:
        return []
    of_model: set[str] = set()
    cites: dict[str, list[str]] = {}
    for link in case.links_touching(list(counts), types=[link_engine.JOINS, link_engine.CITES]):
        if link["from"] not in counts:
            continue
        if link["type"] == link_engine.CITES:
            cites.setdefault(link["from"], []).append(link["to"])
        elif link["to"] == model:
            of_model.add(link["from"])
    asked = _days(when) if when else None
    near = []
    for ident in of_model:
        if but in cites.get(ident, []):
            continue
        attrs = counts[ident]["attrs"]
        far = _apart(asked, _days(attrs["when"]) if attrs.get("when") else None)
        if far is not None and far <= SAME_LOSS_DAYS:
            near.append((far, ident, attrs))
    first = {ident: cites[ident][0] for _, ident, _ in near if cites.get(ident)}
    labels = {row["id"]: row["label"] for row in case.entities_by_ids(list(first.values()))}
    return [
        {
            "id": ident, "count": attrs.get("count"), "condition": attrs["condition"],
            "when": attrs.get("when") or None, "from": labels.get(first.get(ident, "")),
        }
        for _, ident, attrs in sorted(near, key=lambda one: (one[0], one[1]))
    ]
