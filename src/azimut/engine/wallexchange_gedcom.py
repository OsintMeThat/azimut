"""A family as GEDCOM, out and in: the file every family tree program reads.

**Out**, version 5.5.1 (the one most programs read) or 7.0. A family record is a couple, or the
known parents of the same children, made from the parent and partner ties. Nothing says who is
the husband: the case holds no sex, so the two are written in the order they are known, and no
``SEX`` line is. A wedding is written only where the case says the couple is married; another
couple's date goes under an event named for what it is. A home is a residence, with its dates.

**In**, both versions, and what programs write in practice: any line ending, a missing space, a
file in ANSEL (the old library encoding) or UTF-16, lines this reader does not know. People,
couples, children, births, deaths, occupations, notes and the sources each fact names come in.
GEDCOM's own dates become the case's: ``ABT`` and ``EST`` are about, ``BET … AND …`` and ``FROM
… TO …`` are intervals, and ``BEF`` or ``AFT`` is a date about that one with the words kept in
the person's notes, since the case has no open date.

Nothing here follows a multimedia link or an address.
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from io import BytesIO
from typing import Any

from .. import __version__
from . import links as link_engine
from .temporal import parse_temporal
from .wallexchange import RATED, ExchangeError, Parcel, line, temporal, text, web
from .wallhidden import HOME
from .wallexchange_table import state

MAX_FILE_BYTES = 40 * 1024 * 1024
MAX_LINES = 1_500_000
MAX_LEVEL = 40
VERSIONS = ("5.5.1", "7.0")
#: Its name inside the zip a program may send it in.
ZIPPED = "gedcom.ged"
LOSES = "The family only: its people, couples, children and homes. No other ties, pictures or layout."

MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
#: How sure a source is said to be, 3 the surest.
_QUAY = {"certain": "3", "probable": "2", "possible": "1", "refuted": "0"}
_SURE = {"3": "certain", "2": "probable", "1": "possible", "0": "possible"}
_MARRIED = re.compile(r"\b(?:marri|spouse|wife|husband|wed)", re.IGNORECASE)


# -- out ---------------------------------------------------------------------------------


def _date_out(raw: str) -> str:
    """One end of a date as GEDCOM writes it: `14 MAR 1951`, `ABT 1951`."""
    value = parse_temporal(raw).start
    year, month, day = [*value.raw.rstrip("~?%")[:10].split("-"), "", ""][:3]
    words = " ".join(part for part in (str(int(day)) if day else "", MONTHS[int(month) - 1] if month else "", year) if part)
    return f"ABT {words}" if value.approximate else f"EST {words}" if value.uncertain else words


def _when_out(raw: str | None) -> str:
    """A whole date: a day, or the two ends of what is not known closer."""
    start, _, end = (raw or "").partition("/")
    if not start:
        return ""
    return f"BET {_date_out(start)} AND {_date_out(end)}" if end else _date_out(start)


@dataclass
class _Family:
    partners: tuple[str, ...]
    children: dict[str, dict[str, Any]] = field(default_factory=dict)
    couple: dict[str, Any] | None = None


def _dates(one: dict[str, Any]) -> tuple[str, str]:
    """When a statement began and when it stopped, each as written."""
    since, _, until = (one["when"] or "").partition("/")
    return ("", since) if one["ends"] else (since, until)


def _lived(parcel: Parcel) -> dict[str, list[tuple[str, str, str]]]:
    """Where each person lived, `(place, since, until)`, by the word that says it is their home."""
    out: dict[str, list[tuple[str, str, str]]] = {}
    for tie in parcel.ties:
        if tie["type"] == link_engine.BASED_AT and tie["nature"] == HOME and tie["confidence"] != -1:
            out.setdefault(tie["from"], []).append((tie["to"], "", ""))
    for one in parcel.statements:
        if one["states"] == link_engine.BASED_AT and one["value"] == HOME and one["at"] and one["confidence"] != "refuted":
            out.setdefault(one["about"], []).append((one["at"], *_dates(one)))
    return out


def _families(parcel: Parcel) -> list[_Family]:
    """The couples and the known parents of each child, each a family once."""
    parents: dict[str, dict[str, dict[str, Any]]] = {}
    couples: dict[frozenset[str], dict[str, Any]] = {}

    def couple(one: str, two: str, said: dict[str, Any]) -> None:
        held = couples.setdefault(frozenset((one, two)), {"pair": (one, two), "nature": "", "since": "", "until": "", "cites": [], "confidence": None})
        held.update({key: value for key, value in said.items() if value})

    for tie in parcel.ties:
        if tie["confidence"] == -1:
            continue
        if tie["type"] == link_engine.PARENT_OF:
            parents.setdefault(tie["to"], {})[tie["from"]] = {"cites": tie["cites"], "confidence": RATED.get(tie["confidence"])}
        elif tie["type"] == link_engine.PARTNER_OF:
            couple(tie["from"], tie["to"], {"nature": tie["nature"], "cites": tie["cites"], "confidence": RATED.get(tie["confidence"])})
    for one in parcel.statements:
        if one["confidence"] == "refuted" or not one["joins"]:
            continue
        since, until = _dates(one)
        said = {"since": since, "until": until, "cites": one["cites"], "confidence": one["confidence"]}
        if one["states"] == link_engine.PARENT_OF:
            parents.setdefault(one["joins"], {})[one["about"]] = said
        elif one["states"] == link_engine.PARTNER_OF:
            couple(one["about"], one["joins"], {**said, "nature": one["value"]})

    families: dict[frozenset[str], _Family] = {key: _Family(held["pair"], couple=held) for key, held in couples.items()}
    for child, known in parents.items():
        pairs = [key for key in couples if key <= known.keys()]
        rest = [parent for parent in known if not any(parent in key for key in pairs)]
        # two parents nobody says are a couple are still one family of the child's
        pairs += [frozenset(rest[at:at + 2]) for at in range(0, len(rest), 2)]
        for key in pairs:
            home = families.setdefault(key, _Family(tuple(parent for parent in known if parent in key)))
            home.children[child] = {"cites": [one for parent in key for one in known[parent]["cites"]],
                                    "confidence": next((known[parent]["confidence"] for parent in key if known[parent]["confidence"]), None)}
    return list(families.values())


def _name_out(label: str) -> str:
    """A name with its last word as the surname, which is how a program sorts it."""
    clean = label.replace("/", " ").split()
    return f"{' '.join(clean[:-1])} /{clean[-1]}/" if len(clean) > 1 else " ".join(clean)


def family(parcel: Parcel) -> Parcel:
    """What of a parcel this writes: its families, or its people when it has none."""
    families = _families(parcel)
    known = {ident for home in families for ident in (*home.partners, *home.children)}
    kin = (link_engine.PARENT_OF, link_engine.PARTNER_OF)
    cited = {one for home in families for said in (*home.children.values(), *([home.couple] if home.couple else ())) for one in said["cites"]}
    people = {ident for ident, thing in parcel.things.items() if thing["type"] == "person" and (ident in known or not families)}
    lived = {place for ident, homes in _lived(parcel).items() if ident in people for place, _, _ in homes}
    ties = [tie for tie in parcel.ties if tie["type"] in kin or (tie["from"] in people and tie["to"] in lived)]
    return replace(
        parcel, pictures={}, spec=None, sources={ident: said for ident, said in parcel.sources.items() if ident in cited},
        things={ident: thing for ident, thing in parcel.things.items() if ident in people or ident in lived}, ties=ties,
        statements=[one for one in parcel.statements if one["states"] in kin or (one["about"] in people and one["at"] in lived)],
    )


def write(parcel: Parcel, version: str = VERSIONS[0]) -> bytes:
    if version not in VERSIONS:
        raise ExchangeError("GEDCOM is written as 5.5.1 or 7.0")
    seven = version == "7.0"
    parcel = family(parcel)
    families, lived = _families(parcel), _lived(parcel)
    people = [ident for ident, thing in parcel.things.items() if thing["type"] == "person"]
    if not people:
        raise ExchangeError("this wall holds no family to write")
    xref = {ident: f"@I{at}@" for at, ident in enumerate(people, 1)}
    source = {ident: f"@S{at}@" for at, ident in enumerate(parcel.sources, 1)}
    out: list[str] = []

    def put(level: int, tag: str, value: str = "", *, ref: str = "", to: str = "") -> None:
        """One line, broken as the version breaks it: a new line with CONT, and in 5.5.1 a long one with CONC."""
        if to:
            out.append(f"{level} {tag} {to}")
            return
        head = f"{level} {ref + ' ' if ref else ''}{tag}"
        for at, words in enumerate(value.split("\n")):
            words = re.sub(r"^@", "@@", words) if seven else words.replace("@", "@@")
            lead = head if at == 0 else f"{level + 1} CONT"
            pieces = [words] if seven else [words[start:start + 200] for start in range(0, len(words), 200)] or [""]
            for n, piece in enumerate(pieces):
                out.append(f"{lead if n == 0 else f'{level + 1} CONC'} {piece}".rstrip(" ") if piece else lead)

    def cite(level: int, said: dict[str, Any]) -> None:
        for ident in dict.fromkeys(said["cites"]):
            put(level, "SOUR", to=source[ident])
            if said["confidence"]:
                put(level + 1, "QUAY", _QUAY[said["confidence"]])

    put(0, "HEAD")
    if seven:
        put(1, "GEDC")
        put(2, "VERS", "7.0")
    put(1, "SOUR", "AZIMUT")
    put(2, "VERS", __version__)
    put(2, "NAME", "Azimut")
    put(1, "DATE", _date_out(datetime.now(timezone.utc).date().isoformat()))
    put(1, "SUBM", to="@U1@")
    if not seven:
        put(1, "GEDC")
        put(2, "VERS", "5.5.1")
        put(2, "FORM", "LINEAGE-LINKED")
        put(1, "CHAR", "UTF-8")
    put(0, "SUBM", ref="@U1@")
    put(1, "NAME", parcel.sender or "Unknown")
    homes = [(f"@F{at}@", home) for at, home in enumerate(families, 1)]
    for ident in people:
        thing = parcel.things[ident]
        attrs = thing["attrs"]
        put(0, "INDI", ref=xref[ident])
        put(1, "NAME", _name_out(thing["label"]))
        for alias in _aliases(attrs):
            put(1, "NAME", _name_out(alias))
            put(2, "TYPE", "AKA" if seven else "aka")
        for tag, key in (("BIRT", "born"), ("DEAT", "died")):
            if attrs.get(key):
                put(1, tag)
                put(2, "DATE", _when_out(attrs[key]))
        if attrs.get("role"):
            put(1, "OCCU", attrs["role"])
        for place, since, until in lived.get(ident, ()):
            put(1, "RESI")
            if since or until:
                put(2, "DATE", " ".join(f"{word} {_date_out(raw)}" for word, raw in (("FROM", since), ("TO", until)) if raw))
            put(2, "PLAC", parcel.things[place]["label"])
        if attrs.get("notes"):
            put(1, "NOTE", attrs["notes"])
        for ref, home in homes:
            if ident in home.children:
                put(1, "FAMC", to=ref)
            if ident in home.partners:
                put(1, "FAMS", to=ref)
    for ref, home in homes:
        put(0, "FAM", ref=ref)
        for tag, partner in zip(("HUSB", "WIFE"), home.partners):
            put(1, tag, to=xref[partner])
        for child in home.children:
            put(1, "CHIL", to=xref[child])
        if home.couple:
            start, end = home.couple["since"], home.couple["until"]
            married = bool(_MARRIED.search(home.couple["nature"] or ""))
            put(1, "MARR" if married else "EVEN", "Y" if married and not start else "")
            if not married:
                put(2, "TYPE", home.couple["nature"] or "Partners")
            if start:
                put(2, "DATE", _date_out(start))
            cite(2, home.couple)
            if end:
                put(1, "DIV" if married else "EVEN")
                if not married:
                    put(2, "TYPE", "End of the couple")
                put(2, "DATE", _date_out(end))
        cite(1, {"cites": [one for said in home.children.values() for one in said["cites"]],
                 "confidence": next((said["confidence"] for said in home.children.values() if said["confidence"]), None)})
    for ident, ref in source.items():
        held = parcel.sources[ident]
        put(0, "SOUR", ref=ref)
        put(1, "TITL", held["label"] or "A source")
        if held["by"]:
            put(1, "AUTH", held["by"])
        if held["url"]:
            put(1, "PUBL", held["url"])
    put(0, "TRLR")
    return ("\ufeff" + "\n".join(out) + "\n").encode("utf-8")


def _aliases(attrs: dict[str, Any]) -> list[str]:
    return [part.strip() for part in re.split(r"[;,\n]", str(attrs.get("aliases") or "")) if part.strip()][:20]


# -- in ----------------------------------------------------------------------------------


@dataclass
class _Record:
    tag: str
    value: str = ""
    ref: str = ""
    under: list["_Record"] = field(default_factory=list)
    #: The lines that carry its value on, joined once they are all read.
    more: list[str] = field(default_factory=list)

    def all(self, *tags: str) -> list["_Record"]:
        return [one for one in self.under if one.tag in tags]

    def one(self, *tags: str) -> str:
        found = self.all(*tags)
        return found[0].value if found else ""


#: ANSEL's letters past ASCII, and its accents, which come before the letter they sit on.
_ANSEL = dict(zip(range(0xA1, 0xA8), "ŁØĐÞÆŒʹ")) | {0xAA: "®", 0xAB: "±", 0xAC: "Ơ", 0xAD: "Ư", 0xAE: "ʼ"} \
    | dict(zip(range(0xB0, 0xB7), "ʻłøđþæœ")) | {0xB7: "ʺ", 0xB8: "ı", 0xB9: "£", 0xBA: "ð", 0xBC: "ơ", 0xBD: "ư", 0xC0: "°", 0xC2: "℗", 0xC3: "©", 0xCF: "ß"}
_ACCENTS = dict(zip(range(0xE0, 0xEB), "\u0309\u0300\u0301\u0302\u0303\u0304\u0306\u0307\u0308\u030c\u030a")) \
    | {0xED: "\u0315", 0xEE: "\u030b", 0xEF: "\u0310", 0xF0: "\u0327", 0xF1: "\u0328", 0xF2: "\u0323", 0xF3: "\u0324", 0xF4: "\u0325",
       0xF5: "\u0333", 0xF6: "\u0332", 0xF7: "\u0326", 0xF8: "\u031c", 0xF9: "\u032e"}


def _ansel(data: bytes) -> str:
    out: list[str] = []
    waiting = ""
    for byte in data:
        if byte in _ACCENTS:
            waiting = _ACCENTS[byte] + waiting
            continue
        out.append((chr(byte) if byte < 0x80 else _ANSEL.get(byte, "\ufffd")) + waiting)
        waiting = ""
    return unicodedata.normalize("NFC", "".join(out))


def _decoded(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if data[1:2] == b"\0" or data[:1] == b"\0":
        return data.decode("utf-16-le" if data[1:2] == b"\0" else "utf-16-be", errors="replace")
    stated = re.search(rb"[\r\n]\s*1\s+CHAR\s+([A-Za-z0-9-]+)", data[:8000])
    name = stated[1].decode("ascii").upper() if stated else "UTF-8"
    if name == "ANSEL":
        try:
            return data.decode("utf-8-sig")  # said to be ANSEL, and written as Unicode all the same
        except UnicodeDecodeError:
            return _ansel(data)
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


_LINE = re.compile(r"^\s*(\d{1,2})\s+(?:(@[^@]+@)\s*)?([A-Za-z0-9_]+)(?: (.*))?$")


def _records(words: str) -> list[_Record]:
    """The file's records. A line that is none continues the one before: programs break notes so."""
    top: list[_Record] = []
    every: list[_Record] = []
    stack: list[tuple[int, _Record]] = []
    lines = re.split(r"\r\n|\n|\r", words)
    if len(lines) > MAX_LINES:
        raise ExchangeError("this family file is larger than this can read", 413)
    for raw in lines:
        found = _LINE.match(raw)
        if found is None:
            if stack and raw.strip():
                stack[-1][1].more += ("\n", raw.strip())
            continue
        level, tag = int(found[1]), found[3].upper()
        value = found[4] or ""
        if not re.fullmatch(r"@[^@\s]+@", value.strip()):  # not a pointer to a record
            value = value.replace("@@", "@")
        while stack and stack[-1][0] >= level:
            stack.pop()
        if level > MAX_LEVEL or (level and not stack):
            continue
        if tag in ("CONT", "CONC") and stack:
            stack[-1][1].more += ("\n" if tag == "CONT" else "", value)
            continue
        record = _Record(tag, value, found[2] or "")
        (stack[-1][1].under if stack else top).append(record)
        every.append(record)
        stack.append((level, record))
    for record in every:
        record.value = "".join((record.value, *record.more))
    return top


_WORD = re.compile(r"^(ABT|ABOUT|EST|CAL|BEF|AFT|INT|FROM|TO|BET)\.?\s+", re.IGNORECASE)
_PLAIN = re.compile(r"^(?:(\d{1,2})\s+)?(?:([A-Z]{3})[A-Z]*\.?\s+)?(\d{3,4})(?:/\d{1,4})?$", re.IGNORECASE)


def _one_date(words: str) -> str | None:
    """`14 MAR 1951`, `MAR 1951` or `1951` as the case writes it."""
    words = re.sub(r"@#DGREGORIAN@|\bGREGORIAN\b", "", words, flags=re.IGNORECASE).strip()
    found = _PLAIN.match(words)
    if found is None:
        return temporal(words)
    day, month, year = found[1], (found[2] or "").upper(), found[3]
    if month and month not in MONTHS:
        return None
    raw = year.zfill(4) + (f"-{MONTHS.index(month) + 1:02d}" if month else "") + (f"-{int(day):02d}" if day and month else "")
    return temporal(raw)


def date_in(value: str) -> tuple[str | None, bool]:
    """A GEDCOM date as the case holds one, and whether some of what it said is lost: a date in
    another calendar, a phrase, or the open side of "before" and "after"."""
    words = re.sub(r"\(.*", "", value).strip()
    if not words:
        return None, bool(value.strip())
    pair = re.match(r"^(?:BET\.?|FROM)\s+(.+?)\s+(?:AND|TO)\s+(.+)$", words, re.IGNORECASE)
    if pair:
        start, end = _side(pair[1])[0], _side(pair[2])[0]
        if start and end:
            return temporal(f"{start}/{end}") or start, False
        return start or end, True
    return _side(words)


def _side(words: str) -> tuple[str | None, bool]:
    """One date with the word before it, a range inside a range being none."""
    lead = _WORD.match(words)
    found = _one_date(words[lead.end():] if lead else words)
    if found is None:
        return None, True
    kind = lead[1].upper() if lead else ""
    if kind in ("", "FROM", "INT"):
        return found, kind == "INT"
    return found if found[-1] in "~?%" else f"{found}~", kind in ("BEF", "AFT", "TO")


def _name_in(value: str) -> str:
    return " ".join(value.replace("/", " ").split())


def _text(data: bytes) -> str:
    """The file's words. GEDCOM 7 also travels zipped with its pictures: the family is read, they are not."""
    if data[:4] != b"PK\x03\x04":
        return _decoded(data)
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive, archive.open(ZIPPED) as stream:
            held = stream.read(MAX_FILE_BYTES + 1)
    except (zipfile.BadZipFile, OSError, KeyError, NotImplementedError, RuntimeError, EOFError, ValueError) as exc:
        raise ExchangeError("this family file cannot be opened") from exc
    if len(held) > MAX_FILE_BYTES:
        raise ExchangeError("this family file is larger than this can read", 413)
    return _decoded(held)


def read(data: bytes, filename: str = "") -> Parcel:
    records = _records(_text(data))
    if not records or records[0].tag != "HEAD":
        raise ExchangeError("this is not a GEDCOM file")
    parcel = Parcel("gedcom", title=line(filename.rsplit(".", 1)[0], 120))
    shared = {one.ref: one for one in records if one.ref}
    submitter = shared.get(records[0].one("SUBM"))
    if submitter is not None and submitter.one("NAME").strip().lower() != "unknown":
        parcel.sender = _name_in(line(submitter.one("NAME"), 120))

    def cites(under: _Record) -> tuple[list[str], str | None]:
        """The sources one fact names, and the surest any is said to be."""
        out, sure = [], []
        for one in under.all("SOUR"):
            held = shared.get(one.value.strip())
            title = (held.one("TITL", "ABBR") or held.one("TEXT")) if held else one.value
            if not title.strip():
                continue
            ident = one.value.strip() if held else f"said:{title[:200]}"
            parcel.add_source(ident, title, by=held.one("AUTH") if held else "", url=_address(held) if held else "")
            out.append(ident)
            sure.append(one.one("QUAY").strip()[:1])
        return out, _SURE.get(max(sure, default=""))

    for record in records:
        if record.tag == "INDI":
            _person(parcel, record, shared)
    for record in records:
        if record.tag == "FAM":
            _family(parcel, record, cites)
    if not parcel.things:
        raise ExchangeError("this family file names nobody")
    return parcel


def _address(source: _Record) -> str:
    found = re.search(r"https?://[^\s<>\"]+", " ".join((source.one("PUBL"), source.one("NOTE"), source.one("WWW"))))
    return web(found[0]) if found else ""


def _person(parcel: Parcel, record: _Record, shared: dict[str, _Record]) -> None:
    names = [_name_in(one.value) or _name_in(f"{one.one('GIVN')} {one.one('SURN')}") for one in record.all("NAME")]
    names = [name for name in names if name]
    notes = []
    attrs: dict[str, Any] = {"aliases": "; ".join(dict.fromkeys(names[1:])), "role": record.one("OCCU", "TITL")}
    for tag, key, said in (("BIRT", "born", "Birth"), ("DEAT", "died", "Death")):
        event = next((one for one in record.all(tag) if one.one("DATE")), None)
        if event is None:
            continue
        attrs[key], lost = date_in(event.one("DATE"))
        if lost:
            notes.append(f"{said}, as the file says it: {event.one('DATE')}")
        if place := event.one("PLAC"):
            notes.append(f"{said} place: {place}")
    for lived in record.all("RESI"):
        if place := lived.one("PLAC", "ADDR"):
            notes.append(f"Lived at: {place}{f', {when}' if (when := lived.one('DATE')) else ''}")
    if record.one("RESN"):
        parcel.left["people their file marks as private"] += 1
    for note in record.all("NOTE", "SNOTE"):
        held = shared.get(note.value.strip())
        notes.append(held.value if held else note.value)
    parcel.add_thing(record.ref, "person", names[0] if names else "", {**attrs, "notes": text("\n".join(notes))})


def _family(parcel: Parcel, record: _Record, cites: Any) -> None:
    partners = [one.value.strip() for one in record.all("HUSB", "WIFE") if one.value.strip() in parcel.things][:2]
    children = [one.value.strip() for one in record.all("CHIL") if one.value.strip() in parcel.things]
    quoted, sure = cites(record)
    for parent in partners:
        for child in children:
            if parent != child:
                state(parcel, link_engine.PARENT_OF, parent, child, confidence=sure, cites=quoted)
    if len(partners) < 2 or partners[0] == partners[1]:
        return
    wed = next(iter(record.all("MARR")), None)
    other = [one for one in record.all("EVEN") if one.one("TYPE")]
    ended = next(iter(record.all("DIV", "ANUL")), None) or next((one for one in other if one.one("TYPE") == "End of the couple"), None)
    began = wed or next((one for one in other if one is not ended), None)
    since = date_in(began.one("DATE"))[0] if began else None
    until = date_in(ended.one("DATE"))[0] if ended else None
    named, how = cites(began) if began else ([], None)
    nature = "married" if wed or (ended and ended.tag != "EVEN") else line(began.one("TYPE"), 120) if began else ""
    if ended and not until and not since:
        parcel.left["couples that ended on an unknown date"] += 1
        nature = f"{nature}, ended".lstrip(", ")
    # a date that is itself an interval gives its near end: an interval inside another is not a date
    state(parcel, link_engine.PARTNER_OF, partners[0], partners[1], nature="" if nature == "Partners" else nature,
          since=(since or "").split("/")[0] or None, until=(until or "").split("/")[-1] or None,
          confidence=how or sure, cites=named or quoted)
