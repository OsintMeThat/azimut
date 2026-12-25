"""A wall as FollowTheMoney entities, out and in: the format Aleph and OpenSanctions share.

One JSON object a line, each an entity `{id, schema, properties}` whose every property is a list
of texts. People, organizations, vehicles, accounts and addresses are things; a tie is an entity
of its own naming both ends, which is where its dates and its source go.

FollowTheMoney has no word for a unit under another, for a base or a sighting, or for how sure
one is. Those ties leave as the nearest schema with the case's own word in `role`, which is what
brings them back whole; what a tie says of itself ("accountant") goes there too, where the schema
already says the rest. The confidence is left out: the preview says so. In, a schema this knows no
counterpart for is counted and left out, and its kin are read by their parent: a `Company` and a
`PublicBody` are organizations.

The model's own rules (which properties a schema has, how a country is coded) were followed from
its published schemata; a file is not checked against the library itself, which is no dependency
of Azimut.
"""

from __future__ import annotations

import json
import re
from typing import Any

from . import links as link_engine
from . import statements
from .countries import COUNTRY_NAMES_EN, name_for
from .wallexchange import STATED, ExchangeError, Parcel, line, name_of, temporal, web
from .wallexchange_table import state, taken, tie_words

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_LINES = 60_000
MAX_VALUES = 200
LOSES = "People, organizations and their ties. No pictures or layout, nor how sure you are."

_CODES = {name.casefold(): code for code, name in COUNTRY_NAMES_EN.items()}

#: `{type: (schema, {attribute: property})}`
_OUT: dict[str, tuple[str, dict[str, str]]] = {
    "person": ("Person", {"born": "birthDate", "died": "deathDate", "role": "position", "nationality": "nationality"}),
    "organization": ("Organization", {"country": "country", "echelon": "classification"}),
    "vehicle": ("Vehicle", {"plate": "registrationNumber", "make": "make", "model": "model"}),
    "vessel": ("Vessel", {"imo": "imoNumber", "mmsi": "mmsi", "flag": "flag", "kind": "type"}),
    "aircraft": ("Airplane", {"registration": "registrationNumber", "icao24": "icaoCode", "model": "model"}),
    "structure": ("RealEstate", {"address": "address", "kind": "propertyType"}),
    "account": ("UserAccount", {"platform": "service", "url": "sourceUrl"}),
    "phone": ("UserAccount", {}),
    "email": ("UserAccount", {}),
    "place": ("Address", {}),
}
#: What the label is, where it is not a name.
_NAMED = {"account": "username", "phone": "number", "email": "email", "place": "full"}
_COUNTRY = ("nationality", "country", "flag")
_DATES = ("born", "died")
#: Schemas read as a type of the case, the parents of the ones that inherit from them included.
_IN = {
    "Person": "person", "Organization": "organization", "Company": "organization", "PublicBody": "organization",
    "LegalEntity": "organization", "Vehicle": "vehicle", "Vessel": "vessel", "Airplane": "aircraft",
    "RealEstate": "structure", "Address": "place", "UserAccount": "account",
}
#: Ties: `{schema: (from property, to property, verb)}`, the ends as the case's verb runs.
_TIED = {
    "Ownership": ("owner", "asset", link_engine.OWNS),
    "Directorship": ("director", "organization", link_engine.LEADS),
    "Membership": ("member", "organization", link_engine.MEMBER_OF),
    "Employment": ("employee", "employer", link_engine.MEMBER_OF),
    "Family": ("relative", "person", link_engine.PARENT_OF),
    "Associate": ("person", "associate", link_engine.ASSOCIATED_WITH),
    "UnknownLink": ("subject", "object", link_engine.ASSOCIATED_WITH),
}
_SCHEMA = {link_engine.OWNS: "Ownership", link_engine.LEADS: "Directorship", link_engine.MEMBER_OF: "Membership",
           link_engine.PART_OF: "Membership", link_engine.PARENT_OF: "Family", link_engine.PARTNER_OF: "Family"}
_PARENTS = ("parent", "mother", "father", "mere", "pere")
_COUPLES = ("spouse", "husband", "wife", "partner", "married", "epoux", "epouse")
_CHILDREN = ("child", "son", "daughter", "fils", "fille")


# -- out ---------------------------------------------------------------------------------


def _day(raw: str) -> str:
    return raw.rstrip("~?%")[:10]


def _hour(raw: str) -> str:
    return raw.rstrip("~?%") if "T" in raw else _day(raw)


#: Ties whose schema says what they are, so that `role` is free for the tie's own words.
_SAID_BY_SCHEMA = (link_engine.OWNS, link_engine.LEADS, link_engine.MEMBER_OF, link_engine.PARENT_OF, link_engine.PARTNER_OF)


def _role(verb: str, words: str | None) -> str:
    """What a tie's `role` says: its own words, or the case's word for a tie no schema has."""
    if verb in _SAID_BY_SCHEMA or (verb == link_engine.ASSOCIATED_WITH and words):
        return words or ""
    entry, spec = STATED.get(verb) or statements.statement_type(verb), link_engine.relation_type(verb)
    kind = entry.kind(words) if entry else None
    said = kind or spec or entry
    return said.label if said else ""


def _properties(given: dict[str, Any]) -> dict[str, list[str]]:
    return {key: [str(one) for one in (value if isinstance(value, list) else [value]) if one not in ("", None)]
            for key, value in given.items() if value not in ("", None, [])}


def write(parcel: Parcel) -> bytes:
    rows: list[dict[str, Any]] = []
    owned = {tie["to"] for tie in parcel.ties if tie["type"] == link_engine.OWNS}
    owned |= {one["joins"] for one in parcel.statements if one["states"] == link_engine.OWNS}
    for ident, thing in parcel.things.items():
        known = _OUT.get(thing["type"])
        if known is None:
            parcel.left["things FollowTheMoney has no kind for"] += 1
            continue
        schema, fields = known
        # an organization can be owned only as a company, which is an asset as well
        given: dict[str, Any] = {_NAMED.get(thing["type"], "name"): thing["label"]}
        for key, prop in fields.items():
            value = thing["attrs"].get(key)
            if value and key in _DATES:
                value = _day(str(value).split("/")[0])
            elif value and key in _COUNTRY:
                value = value.lower() if name_for(value) else _CODES.get(str(value).casefold())
            given[prop] = value
        if thing["attrs"].get("aliases"):
            given["alias"] = [part.strip() for part in re.split(r"[;,\n]", str(thing["attrs"]["aliases"])) if part.strip()]
        if thing["type"] == "place":
            given |= {"latitude": thing["attrs"].get("lat"), "longitude": thing["attrs"].get("lon")}
        given["notes"] = thing["attrs"].get("notes")
        rows.append({"id": ident, "schema": "Company" if thing["type"] == "organization" and ident in owned else schema,
                     "properties": _properties(given)})
    sent = {row["id"] for row in rows}

    def tie(ident: str, verb: str, start: str, end: str, words: str, since: str, until: str, cites: list[str], text: str = "") -> None:
        if start not in sent or end not in sent:
            parcel.left["ties to things FollowTheMoney has no kind for"] += 1
            return
        schema = _SCHEMA.get(verb, "UnknownLink")
        first, last, _ = _TIED[schema]
        said = [parcel.sources[one] for one in cites]
        given: dict[str, Any] = {first: start, last: end, "startDate": since, "endDate": until, "summary": text,
                                 "publisher": [one["by"] or one["label"] or "A source" for one in said],
                                 "sourceUrl": [one["url"] for one in said if one["url"]]}
        share = re.fullmatch(r"(\d{1,3}(?:[.,]\d+)?)\s*%", words)
        if schema == "Family":
            given["relationship"] = "parent" if verb == link_engine.PARENT_OF else words or "partner"
        elif schema == "Ownership" and share:
            given["percentage"] = share[1].replace(",", ".")
        else:
            given["role"] = words
        rows.append({"id": ident, "schema": schema, "properties": _properties(given)})

    for at, one in enumerate(parcel.ties, 1):
        if one["confidence"] == -1:
            parcel.left["ties ruled out"] += 1
            continue
        tie(f"tie-{at}", one["type"], one["from"], one["to"], _role(one["type"], one["nature"]), "", "", one["cites"])
    for one in parcel.statements:
        end = parcel.end_of(one)
        if one["confidence"] == "refuted" or end is None or one["states"] == "equipped-with":
            parcel.left["statements FollowTheMoney has no kind for"] += 1
            continue
        lead = one["states"] == "led-by"
        verb = link_engine.LEADS if lead else one["states"]
        since, _, until = (one["when"] or "").partition("/")
        if one["ends"]:
            since, until = "", since
        # an hour is only of a sighting; the day is what every other tie is dated by
        day = _hour if one["states"] == "seen-at" else _day
        first, second = (end, one["about"]) if lead else (one["about"], end)
        tie(one["id"], verb, first, second, _role(verb, one["value"]), day(since), day(until), one["cites"], one["verbatim"] or "")
    if not rows:
        raise ExchangeError("this wall holds nothing FollowTheMoney has a kind for")
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows).encode("utf-8")


# -- in ----------------------------------------------------------------------------------


def _entities(data: bytes) -> list[dict[str, Any]]:
    """The entities of a file: one a line, a list of them, or an object holding one."""
    try:
        words = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ExchangeError("this is not a FollowTheMoney file") from exc
    held: list[Any] = []
    lines = words.splitlines()
    try:
        held = [json.loads(row) for row in lines if row.strip()]
    except (ValueError, RecursionError):
        try:
            whole = json.loads(words)
        except (ValueError, RecursionError) as exc:
            raise ExchangeError("this is not a FollowTheMoney file") from exc
        held = [whole]
    if len(held) == 1 and isinstance(held[0], list):
        held = held[0]
    elif len(held) == 1 and isinstance(held[0], dict) and "schema" not in held[0]:
        held = next((value for key in ("entities", "results") if isinstance(value := held[0].get(key), list)), [])
    if len(held) > MAX_LINES:
        raise ExchangeError("this file holds more than a wall can", 413)
    found = [{**one, "id": name_of(one["id"])} for one in held if isinstance(one, dict) and isinstance(one.get("schema"), str)
             and isinstance(one.get("properties"), dict) and isinstance(one.get("id"), str)]
    if not found:
        raise ExchangeError("this is not a FollowTheMoney file")
    return found


def _values(entity: dict[str, Any], key: str) -> list[str]:
    """A property's texts. An entity written whole inside another is named by its id."""
    held = entity["properties"].get(key)
    out = []
    for one in (held if isinstance(held, list) else [held])[:MAX_VALUES]:
        if isinstance(one, dict):
            one = one.get("id")
        if isinstance(one, (str, int, float)) and not isinstance(one, bool) and str(one).strip():
            out.append(str(one).strip())
    return out


def _first(entity: dict[str, Any], *keys: str) -> str:
    return next((value for key in keys for value in _values(entity, key)), "")


def read(data: bytes, filename: str = "") -> Parcel:
    parcel = Parcel("ftm", title=line(re.sub(r"(\.ftm)?\.(json|jsonl|ijson)$", "", filename, flags=re.IGNORECASE), 120))
    held = _entities(data)
    ties = []
    for entity in held:
        schema = entity["schema"]
        if schema in _TIED:
            ties.append(entity)
        elif schema in _IN:
            _thing(parcel, entity)
        else:
            parcel.left[f"entries of a kind not read here ({line(schema, 40)})"] += 1
    for entity in ties:
        _tie(parcel, entity)
    if not parcel.things:
        raise ExchangeError("this file names nobody a wall can show")
    return parcel


def _thing(parcel: Parcel, entity: dict[str, Any]) -> None:
    type_ = _IN[entity["schema"]]
    if type_ == "account" and not _values(entity, "username"):
        type_ = "phone" if _values(entity, "number") else "email" if _values(entity, "email") else type_
    label = _first(entity, _NAMED.get(type_, "name"), "name", "full", "username", "registrationNumber")
    fields = _OUT[type_][1]
    attrs: dict[str, Any] = {}
    for key, prop in fields.items():
        value = _first(entity, prop)
        attrs[key] = (name_for(value) or value) if key in _COUNTRY else temporal(value) or "" if key in _DATES else value
    names = [one for one in (*_values(entity, "name")[1:], *_values(entity, "alias")) if one != label]
    attrs["aliases"] = "; ".join(dict.fromkeys(names))[:2000]
    attrs["notes"] = "\n".join((*_values(entity, "notes"), *_values(entity, "summary")))[:2000]
    if type_ == "place":
        try:
            attrs |= {"lat": float(_first(entity, "latitude")), "lon": float(_first(entity, "longitude"))}
        except ValueError:
            pass
    parcel.add_thing(entity["id"], type_, label, attrs)


def _tie(parcel: Parcel, entity: dict[str, Any]) -> None:
    schema = entity["schema"]
    first, last, verb = _TIED[schema]
    start, end = name_of(_first(entity, first)), name_of(_first(entity, last))
    words, nature = _first(entity, "relationship", "role"), ""
    if schema == "Ownership" and not words and (share := _first(entity, "percentage")):
        words = f"{share.rstrip(' %')} %"
    said = words.casefold()
    if schema == "Family":
        if any(one in said for one in _COUPLES):
            verb, nature = link_engine.PARTNER_OF, "" if said in ("partner", "spouse") else words
        elif any(re.search(rf"\b{one}\b", said) for one in _CHILDREN):
            start, end = end, start
        elif not any(re.search(rf"\b{one}\b", said) for one in _PARENTS):
            verb, nature = link_engine.ASSOCIATED_WITH, words
    elif meant := tie_words(words) if words else None:
        verb, nature = meant[0], meant[2]
        if meant[1] == "to":
            start, end = end, start
    else:
        nature = words
    cites = []
    addresses, publishers = _values(entity, "sourceUrl"), _values(entity, "publisher")
    for at in range(max(len(addresses), len(publishers))):
        url, by = (web(addresses[at]) if at < len(addresses) else ""), (publishers[at] if at < len(publishers) else "")
        if url or by:
            ident = f"said:{url or by}"
            parcel.add_source(ident, by or url, by=by if url else "", url=url)
            cites.append(ident)
    # an owner that owns a unit, or a tie the case cannot state so, is still a tie between two things
    near, far = taken(verb)
    one, two = parcel.things.get(start), parcel.things.get(end)
    if one and two and (one["type"] not in near or two["type"] not in far):
        verb, nature = link_engine.ASSOCIATED_WITH, nature or words or _role(verb, "") or schema.lower()
    state(parcel, verb, start, end, nature=nature, since=temporal(_first(entity, "startDate", "date")), until=temporal(_first(entity, "endDate")),
          cites=cites, verbatim=_first(entity, "summary"))
