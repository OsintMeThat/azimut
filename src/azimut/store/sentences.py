"""The words of a dated tie, following the names they are made of.

A Claim that states a tie and was given no sentence of its own carries the one its fields
make (``engine/statements.py`` ``sentence``): *Radko Vescar leads 3rd Battalion*. Every
surface shows that label, so a name corrected in Details, a merge, or a count changed on
the Claim has to reach it. One somebody typed is left as typed, and the two are told apart
by comparing: a label that is exactly the sentence was never touched. The Trash notes which
is which at the delete, since a name corrected meanwhile leaves nothing to compare.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from ..engine import links as link_engine
from ..engine import statements as statement_engine
from .rows import _entity_search_text
from .sql import _chunks, _marks, _quoted
from .temporal import _entity_for_projection, _sync_entity_temporal

_ENDS = _quoted((link_engine.ABOUT, link_engine.JOINS, link_engine.AT))
#: The Claims a write to these entities may reach: the ones that name them as an end.
_NAMING = (
    "SELECT DISTINCT claim.id FROM links JOIN entities AS claim ON claim.id = links.from_id"
    f" WHERE links.to_id IN ({{}}) AND links.type IN ({_ENDS}) AND claim.type = 'claim'"
    " AND COALESCE(json_extract(claim.attrs_json, '$.states'), '') != ''"
)


def _sentences(conn: sqlite3.Connection, claim_ids: list[str]) -> dict[str, tuple[sqlite3.Row, str]]:
    """Each Claim's row with the sentence its fields and its two ends make today."""
    out: dict[str, tuple[sqlite3.Row, str]] = {}
    for chunk in _chunks(claim_ids):
        rows = conn.execute(
            f"SELECT * FROM entities WHERE id IN ({_marks(chunk)}) AND type = 'claim'", chunk
        ).fetchall()
        ends: dict[str, dict[str, list[dict[str, Any]]]] = {}
        for end in conn.execute(
            "SELECT links.from_id, links.type, entities.label FROM links"
            " JOIN entities ON entities.id = links.to_id"
            f" WHERE links.from_id IN ({_marks(chunk)}) AND links.type IN ({_ENDS}) ORDER BY links.rowid",
            chunk,
        ):
            ends.setdefault(end["from_id"], {}).setdefault(end["type"], []).append({"label": end["label"]})
        for row in rows:
            out[row["id"]] = (row, statement_engine.sentence(json.loads(row["attrs_json"]), ends.get(row["id"], {})))
    return out


def own(conn: sqlite3.Connection, claim_ids: Iterable[str]) -> list[str]:
    """Which of these Claims carry the sentence their fields make, rather than a typed one."""
    asked = list(dict.fromkeys(claim_ids))
    return [claim_id for claim_id, (row, said) in _sentences(conn, asked).items() if said and row["label"] == said]


def write(conn: sqlite3.Connection, claim_ids: Iterable[str]) -> None:
    """Give these Claims the sentence their fields and their two ends make today."""
    for claim_id, (row, said) in _sentences(conn, list(dict.fromkeys(claim_ids))).items():
        if not said or said == row["label"]:
            continue
        attrs = json.loads(row["attrs_json"])
        conn.execute(
            "UPDATE entities SET label = ?, search_text = ? WHERE id = ?",
            (said, _entity_search_text("claim", said, attrs), claim_id),
        )
        _sync_entity_temporal(conn, {**_entity_for_projection(row), "label": said})


@contextmanager
def following(
    conn: sqlite3.Connection, *, ends: Iterable[str] = (), claims: Iterable[str] = ()
) -> Iterator[None]:
    """Write again, once the block is done, the sentences it changed the words of.

    ``ends`` are entities about to be renamed or merged, ``claims`` Claims about to be
    changed. Nothing is written when the block raises.
    """
    named = list(dict.fromkeys(ends))
    asked = dict.fromkeys(claims)
    if named:
        asked.update(dict.fromkeys(row["id"] for row in conn.execute(_NAMING.format(_marks(named)), named)))
    untouched = own(conn, asked)
    yield
    write(conn, untouched)
