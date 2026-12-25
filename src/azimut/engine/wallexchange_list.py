"""A list somebody pasted, read by its indents, on its way into the case.

The browser reads the list (`frontend/src/lib/wall/lines.js`), as it does in the first box of a
wall, and hands over its lines: what each is, and which line it stands under. Here it becomes a
parcel like a table's, so that it is compared with the case before any of it is written.

What an indent says depends on what stands there. A unit is part of the nearest one above it, and
somebody belongs to it. Somebody under somebody else is their child only in a list pasted on a
family: anywhere else it may as well be who reports to whom, and nobody said which.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

from . import links as link_engine
from .wallexchange import ExchangeError, Parcel

FORMAT = "azimut-list"
#: What a list with several tops is called; one with a single top is named after it.
TITLE = "Pasted list"
_HEAD = re.compile(rb'\{\s*"format"\s*:\s*"' + FORMAT.encode() + rb'"')
_UNIT, _PERSON = "organization", "person"


def is_one(head: bytes) -> bool:
    return bool(_HEAD.match(head))


def read(data: bytes) -> Parcel:
    """The parcel a list makes: `{format, family, lines: [{label, type, attrs, under}]}`, `under`
    the place in it of an earlier line, or none."""
    try:
        body = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise ExchangeError("this list cannot be read") from exc
    lines = body.get("lines") if isinstance(body, dict) else None
    if not isinstance(lines, list) or not lines:
        raise ExchangeError("this list is empty")
    parcel = Parcel("list")
    #: By line, the thing it is, if it could be one, and the line it stands under.
    held: list[tuple[str, int | None]] = []
    for at, one in enumerate(lines):
        one = one if isinstance(one, dict) else {}
        attrs, under, ident = one.get("attrs"), one.get("under"), f"l{at}"
        above = under if isinstance(under, int) and not isinstance(under, bool) and 0 <= under < at else None
        made = parcel.add_thing(ident, str(one.get("type") or ""), one.get("label"), attrs if isinstance(attrs, dict) else {})
        held.append((ident if made else "", above))
        if made and above is not None:
            _tie(parcel, ident, list(_over(held, above)), body.get("family") is True)
    tops = [parcel.things[ident]["label"] for ident, above in held if ident and above is None]
    parcel.title = f"{tops[0]}, pasted list" if len(tops) == 1 else TITLE
    return parcel


def _over(held: list[tuple[str, int | None]], at: int | None) -> Iterator[str]:
    """What stands over a line, the nearest first."""
    while at is not None:
        ident, at = held[at]
        if ident:
            yield ident


def _tie(parcel: Parcel, ident: str, over: list[str], family: bool) -> None:
    things = parcel.things
    type_ = things[ident]["type"]
    unit = next((one for one in over if things[one]["type"] == _UNIT), None)
    if type_ == _UNIT and unit:
        parcel.add_tie(link_engine.PART_OF, ident, unit)
    elif type_ == _PERSON and unit:
        parcel.add_tie(link_engine.MEMBER_OF, ident, unit)
    elif family and type_ == _PERSON and over and things[over[0]]["type"] == _PERSON:
        parcel.add_tie(link_engine.PARENT_OF, over[0], ident)
    else:
        parcel.left["indents that say no tie"] += 1
