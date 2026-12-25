"""A wall as a table, out and in: one line per unit, or one line per tie.

**Out**, the units as they stand on the wall's day (`engine/wallday.py`), or every tie of its
people and things. The writer is the Sheets one, with what a spreadsheet would run as a formula
written as text: a name starting with ``=`` is a name.

**In**, any spreadsheet: CSV or TSV with any delimiter and in any encoding, or a workbook's tab.
Each column is guessed from its heading, in several languages, then from its cells, and the
analyst corrects the guess before anything is compared. Cells are read as their writer wrote
them: a day in any language (`engine/cellread.py`), a size and a kind of unit in any army's words
(`engine/echelon.py`), "4 x T-72B3; 2 BMP-2" as two models. What a cell says that the case has no
word for stays as written, or is counted as not read.

**A number is a count only where nothing else explains it**: "2S19 Msta" and "120 mm mortar" are
models. **A column writes its days in one order**: a date with a 15 in it says which, and where
none does the analyst is asked, the day first until they answer.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from . import echelon, sheetxlsx, sheets, statements, wallday
from . import entities as entity_engine
from . import links as link_engine
from .cellread import read_day
from .wallexchange import RATED, RATING, STATED, ExchangeError, Parcel, line, temporal, web

UNITS, TIES = "units", "ties"

#: What a column may be, by the kind of table: `(role, what it is called)`, in the order written out.
ROLES: dict[str, tuple[tuple[str, str], ...]] = {
    UNITS: (("name", "Name"), ("arm", "Arm"), ("echelon", "Echelon"), ("side", "Side"), ("parent", "Part of"),
            ("leader", "Leader"), ("seen", "Seen"), ("lost", "Lost"), ("since", "Since"), ("sure", "How sure"),
            ("base", "Based at"), ("aliases", "Other names"), ("source", "Source")),
    TIES: (("name", "Name"), ("type", "Type"), ("tie", "Tie"), ("other", "Other end"), ("other_type", "Type of the other end"),
           ("words", "Detail"), ("since", "Since"), ("until", "Until"), ("sure", "How sure"), ("source", "Source")),
}
#: What the units' table writes: the rest is only read.
_WRITTEN = tuple(role for role, _ in ROLES[UNITS][:10])
#: What a table loses, said before it is saved.
LOSES = {UNITS: "Keeps the units as they stand on the wall's day. No sources, pictures or layout.",
         TIES: "One line per tie. No pictures, equipment or layout."}

_HEADINGS: dict[str, str] = {
    "name": "name unit nom nombre nombre_unidad unite einheit название имя подразделение часть назва підрозділ الاسم الوحدة from person",
    "arm": "arm kind arme branch род_войск тип_войск рід_військ kind_of_unit speciality specialite waffengattung",
    "echelon": "echelon size level taille escalon groesse grosse размер уровень эшелон рівень",
    "side": "side camp faction affiliation bando seite сторона الجانب",
    "parent": "part_of parent under higher_unit subordinate_to rattachee_a subordonnee_a parent_unit подчинение подчинена командование у_складі depende_de unterstellt",
    "leader": "leader commander commanding_officer chef commandant comandante kommandeur командир القائد led_by",
    "seen": "seen equipment held vus materiel equipement техника озброєння",
    "lost": "lost losses pertes perdus perdidas verluste потери втрати الخسائر",
    "since": "since from_date start depuis desde seit с_даты дата з_дати منذ start_date date joined",
    "until": "until to_date end jusqu_a hasta bis по_дату до end_date left",
    "sure": "how_sure confidence certainty confiance fiabilite confianza sicherheit достоверность",
    "base": "based_at base location lieu garrison garnison ubicacion standort место_дислокации дислокация القاعدة",
    "aliases": "aliases other_names also_known_as alias autres_noms псевдоним",
    "source": "source sources url link lien fuente quelle источник джерело المصدر",
    "type": "type sort тип",
    "tie": "tie link_type relation relationship lien_avec связь nature role relacion beziehung",
    "words": "detail details role_in_it position function fonction precision подробности",
    "other": "other_end other to with avec person_b target",
    "other_type": "type_of_the_other_end other_type to_type",
}
_SIDES = {"friend": "friend friendly own ally allied blue ami allie свои союзник", "hostile": "hostile enemy red foe ennemi hostil противник враг ворог",
          "neutral": "neutral green neutre neutro нейтральный", "unknown": "unknown inconnu desconocido неизвестно"}
_SURE = {"certain": "certain sure confirmed certaine confirme confirmado подтверждено", "probable": "probable likely vraisemblable вероятно",
         "possible": "possible maybe doubtful unconfirmed douteux возможно", "refuted": "refuted ruled_out false refute faux опровергнуто"}
_SIDE_WORDS = {"friend": "Friendly", "hostile": "Hostile", "neutral": "Neutral", "unknown": "Unknown"}
_SURE_WORDS = {"certain": "Certain", "probable": "Probable", "possible": "Possible", "refuted": "Ruled out"}

#: Ties by the words a table says them in: `(verb, the end the line's name is, what it says of itself)`.
_FAMILY = {
    "parent of": (link_engine.PARENT_OF, "from", ""), "mother of": (link_engine.PARENT_OF, "from", ""),
    "father of": (link_engine.PARENT_OF, "from", ""), "mere de": (link_engine.PARENT_OF, "from", ""),
    "pere de": (link_engine.PARENT_OF, "from", ""), "child of": (link_engine.PARENT_OF, "to", ""),
    "son of": (link_engine.PARENT_OF, "to", ""), "daughter of": (link_engine.PARENT_OF, "to", ""),
    "fils de": (link_engine.PARENT_OF, "to", ""), "fille de": (link_engine.PARENT_OF, "to", ""),
    "married to": (link_engine.PARTNER_OF, "from", "married"), "marie a": (link_engine.PARTNER_OF, "from", "married"),
    "mariee a": (link_engine.PARTNER_OF, "from", "married"), "husband of": (link_engine.PARTNER_OF, "from", "married"),
    "wife of": (link_engine.PARTNER_OF, "from", "married"), "engaged to": (link_engine.PARTNER_OF, "from", "engaged"),
    "partner of": (link_engine.PARTNER_OF, "from", ""), "member of": (link_engine.MEMBER_OF, "from", ""),
    "membre de": (link_engine.MEMBER_OF, "from", ""), "works for": (link_engine.MEMBER_OF, "from", ""),
    "leads": (link_engine.LEADS, "from", ""), "commands": (link_engine.LEADS, "from", ""), "dirige": (link_engine.LEADS, "from", ""),
    "part of": (link_engine.PART_OF, "from", ""), "owns": (link_engine.OWNS, "from", ""), "uses": (link_engine.USES, "from", ""),
}
_TYPES = {
    "person": "person people man woman personne persona человек личность individu", "organization": "organization organisation unit company firm organisme unite societe подразделение организация empresa entreprise group",
    "place": "place location address lieu adresse место адрес", "vehicle": "vehicle car vehicule voiture автомобиль", "account": "account profile compte аккаунт",
    "phone": "phone telephone телефон", "email": "email mail", "equipment-type": "equipment_type model modele",
}

#: The encodings offered when a table's letters come out wrong, the first being what was found.
ENCODINGS = (("utf-8", "Any alphabet"), ("cp1252", "Western Europe"), ("cp1250", "Central Europe"), ("cp1251", "Cyrillic"),
             ("koi8-r", "Cyrillic, older"), ("cp1253", "Greek"), ("cp1254", "Turkish"), ("cp1255", "Hebrew"), ("cp1256", "Arabic"),
             ("shift_jis", "Japanese"), ("gb18030", "Chinese"), ("euc_kr", "Korean"), ("utf-16", "Any alphabet, older"))
_COMMON = {"cp1251": "оеаинтсрвлкмд", "koi8-r": "оеаинтсрвлкмд", "cp1256": "ابلمنتريوهد", "cp1253": "αειοντσρκλ", "cp1255": "יוהלאמרבת"}

#: What a spreadsheet runs instead of showing.
_FORMULA = ("=", "+", "-", "@", "\t", "\r")


# -- out ---------------------------------------------------------------------------------


def safe(cell: Any) -> str:
    """A cell as text, one a spreadsheet would run as a formula marked as text."""
    value = "" if cell is None else str(cell)
    return f"'{value}" if value.startswith(_FORMULA) else value


def rows(parcel: Parcel, kind: str) -> tuple[list[str], list[list[str]]]:
    """The table as it reads, before a formula is marked."""
    return _units(parcel) if kind == UNITS else _ties(parcel)


def write(parcel: Parcel, kind: str) -> bytes:
    columns, body = rows(parcel, kind)
    return sheets.to_csv(columns, [[safe(cell) for cell in row] for row in body]).encode(sheets.CSV_ENCODING)


def _units(parcel: Parcel) -> tuple[list[str], list[list[str]]]:
    facts, day = wallday.read_facts(parcel.scene()), parcel.on()
    arms = dict(entity_engine.UNIT_ARMS)

    def named(ident: str | None) -> str:
        return wallday.name_at(facts, ident, day) if ident else ""

    def held(states: str, ident: str) -> dict[str, Any]:
        """The answer that day, none when it names something that is not in this file."""
        return {} if (states, ident) in parcel.elsewhere else wallday.held_at(facts, states, ident, day) or {}

    def models(kit: Iterable[Mapping[str, Any]], key: str) -> str:
        # "3 155 howitzer" would not be read back as three of them
        listed = [f"{row[key]} {'× ' if name[:1].isdigit() else ''}{name}" for row in kit if row[key] and (name := named(row["type"]))]
        cell = "; ".join(listed)
        return cell if len(_models(cell)) == len(listed) else f"{cell};"

    def side(ident: str) -> str:
        """Its own, or that of the nearest unit above with one, as the wall colours it."""
        seen: set[str] = set()
        above: str | None = ident
        while above and above not in seen and above not in parcel.sides:
            seen.add(above)
            above = held("part-of", above).get("target")
        return _SIDE_WORDS.get(parcel.sides.get(above or "", ""), "")

    def since(over: Mapping[str, Any]) -> str:
        """The date as it was stated, a month as a month."""
        raw = ((facts.claims.get(over["statement"] or "") or {}).get("when") or {}).get("raw")
        return str(raw).partition("/")[0] if raw and over["since"] is not None else ""

    out = []
    for ident, thing in parcel.things.items():
        if thing["type"] != "organization" or ("ended", ident) in parcel.elsewhere or held("ended", ident):
            continue
        over = held("part-of", ident)
        kit, attrs = wallday.kit_at(facts, ident, day), thing["attrs"]
        cells = {
            "name": named(ident), "arm": arms.get(attrs.get("arm"), ""), "echelon": attrs.get("echelon") or "",
            "side": side(ident), "parent": named(over.get("target")),
            "leader": named(held("led-by", ident).get("target")), "seen": models(kit, "seen"), "lost": models(kit, "lost"),
            "since": since(over) if over else "",
            "sure": _SURE_WORDS.get(RATED.get(over.get("confidence") or 0, ""), ""),
        }
        out.append([cells[role] for role in _WRITTEN])
    return [label for role, label in ROLES[UNITS] if role in _WRITTEN], out


def _ties(parcel: Parcel) -> tuple[list[str], list[list[str]]]:
    things = parcel.things
    kinds = {entry.type: entry.label for entry in entity_engine.ENTITY_TYPES}
    out, tied = [], set()

    def add(start: str, verb: str, end: str | None, words: str, since: str, until: str, sure: str | None, cites: list[str], value: str = "") -> None:
        tied.update({start, end})
        other = things.get(end or "")
        out.append([
            things[start]["label"], kinds.get(things[start]["type"], ""), verb, other["label"] if other else value,
            kinds.get(other["type"], "") if other else "", words, since, until, _SURE_WORDS.get(sure or "", ""),
            "; ".join(dict.fromkeys(parcel.sources[one]["label"] or "A source" for one in cites)),
        ])

    for tie in parcel.ties:
        spec = link_engine.relation_type(tie["type"])
        assert spec is not None
        kind = STATED[tie["type"]].kind(tie["nature"]) if tie["type"] in STATED else None
        add(tie["from"], kind.label if kind else spec.label, tie["to"], "" if kind else tie["nature"], "", "", RATED.get(tie["confidence"]), tie["cites"])
    for one in parcel.statements:
        entry = statements.statement_type(one["states"])
        assert entry is not None
        if one["states"] == "equipped-with":
            continue
        since, _, until = (one["when"] or "").partition("/")
        if one["ends"]:
            since, until = "", since
        end, named = parcel.end_of(one), one["value"] if entry.target == "value" else ""
        form = entry.kind(one["value"]) or entry
        add(one["about"], form.label if end or named else form.none or form.label, end, "" if named or form is not entry else one["value"] or "",
            since, until, one["confidence"], one["cites"], named)
    for ident, thing in things.items():
        if ident not in tied:
            out.append([thing["label"], kinds.get(thing["type"], ""), *[""] * 8])
    return [label for _, label in ROLES[TIES]], out


# -- in ----------------------------------------------------------------------------------


def decoded(data: bytes, encoding: str = "") -> tuple[str, str]:
    """A file's text and the encoding it was read in: the one asked for, or the likeliest."""
    if encoding:
        if encoding not in dict(ENCODINGS):
            raise ExchangeError("that is not an encoding this can read")
        return data.decode(encoding, errors="replace"), encoding
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace"), "utf-16"
    if len(data) > 3 and data[1::2][:400].count(0) * 2 > len(data[1::2][:400]):
        return data.decode("utf-16-le", errors="replace"), "utf-16"
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        pass
    # mostly letters past ASCII is another alphabet: the one whose commonest letters come out the most
    sample = data[:40_000]
    past, plain = sum(byte > 0x7F for byte in sample), sum(chr(byte).isalpha() for byte in sample if byte < 0x80)
    found = "cp1252"
    if past > plain:
        found = max(_COMMON, key=lambda name: sum(char in _COMMON[name] for char in sample.decode(name, errors="replace")))
    return data.decode(found, errors="replace"), found


def _grid(data: bytes, filename: str, asked: Mapping[str, Any]) -> tuple[list[str], list[list[str]], dict[str, Any]]:
    """The heading and body of the table a file holds, and how it was read."""
    if data[:4] == b"PK\x03\x04":
        try:
            tabs = [tab for tab in sheetxlsx.read_book(data)["tabs"] if tab["columns"] and tab["rows"]]
        except sheets.SheetError as exc:
            raise ExchangeError(str(exc)) from exc
        if not tabs:
            raise ExchangeError("this workbook has no table in it")
        chosen = next((tab for tab in tabs if tab["title"] == asked.get("tab")), tabs[0])
        columns, body, how = chosen["columns"], chosen["rows"], {"tab": chosen["title"], "tabs": [tab["title"] for tab in tabs]}
    else:
        words, encoding = decoded(data, str(asked.get("encoding") or ""))
        how = {"encoding": encoding, "encodings": [{"id": key, "label": label} for key, label in ENCODINGS]}
        try:
            columns, body = sheets.parse_csv(words)
        except sheets.SheetError as exc:
            raise ExchangeError(str(exc)) from exc
        first = next(iter(words.lstrip("\ufeff").splitlines()), "")
        if columns and columns[0] == sheets.ID_COLUMN and not first.strip().strip("\"'").casefold().startswith(sheets.ID_COLUMN):
            columns, body = columns[1:], [row[1:] for row in body]  # the key a sheet of the case would need
    if not columns or not body:
        raise ExchangeError("this table is empty")
    return columns, [[_plain(cell) for cell in row] for row in body], how


def _plain(cell: str) -> str:
    """A cell without the mark that kept a spreadsheet from running it."""
    return cell[1:] if cell[:1] == "'" and cell[1:2] in _FORMULA else cell


def _word(value: str, words: Mapping[str, str]) -> str:
    """The key whose words hold this one, folded and written with underscores."""
    asked = echelon.fold(value).replace(" ", "_")
    return next((key for key, listed in words.items() if asked and asked in {echelon.fold(word).replace(" ", "_") for word in listed.split()}), "")


def guess(columns: list[str], body: list[list[str]], kind: str = "") -> tuple[str, list[str]]:
    """The kind of table and what each column is: by its heading, then by what its cells read as."""
    named = [_word(heading, _HEADINGS) for heading in columns]
    if kind not in ROLES:
        kind = TIES if {"tie", "other"} & set(named) and not {"parent", "echelon", "arm"} & set(named) else UNITS
    known, roles = {role for role, _ in ROLES[kind]}, [""] * len(columns)
    for at, role in enumerate(named):
        if role in known and role not in roles:
            roles[at] = role
    for at in range(len(columns)):
        cells = [row[at] for row in body[:60] if row[at].strip()]
        if roles[at] or not cells:
            continue
        for role, reads in (("echelon", echelon.read_echelon), ("since", _day)):
            if role in known and role not in roles and sum(reads(cell) is not None and len(cell) < 40 for cell in cells) * 3 > len(cells) * 2:
                roles[at] = role
                break
    if "name" not in roles:
        spare = next((at for at, role in enumerate(roles) if not role), 0)
        roles[spare] = "name"
    return kind, roles


_ABOUT = re.compile(r"(?:about|around|circa|ca?\.?|abt\.?|vers|env\.?|около|~)\s*(?=\d)", re.IGNORECASE)
#: A day in digits whose year comes last: what "about" it opens with, then its two numbers.
_NUMERIC = re.compile(rf"((?:{_ABOUT.pattern})?)(\d{{1,2}})([/.-])(\d{{1,2}})\3(\d{{4}})", re.IGNORECASE)


def _month_first(cells: Iterable[str]) -> bool | None:
    """Whether a column writes the month first, by the dates only one order can read. None when
    none says it, or when they say both. Dates with dots are day first wherever they are written."""
    dates = [(int(found[2]), found[3], int(found[4])) for cell in cells if (found := _NUMERIC.fullmatch(cell.strip()))]
    said = {second > 12 for first, _, second in dates if (first > 12) != (second > 12)}
    if len(said) == 1:
        return said.pop()
    return None if said or any(sign != "." and first != second for first, sign, second in dates) else False


def _turned(cell: str) -> str:
    """A date written month first, in the one order nobody reads two ways."""
    found = _NUMERIC.fullmatch(cell.strip())
    if found is None or int(found[2]) > 12:
        return cell
    return f"{found[1]}{found[5]}-{int(found[2]):02d}-{int(found[4]):02d}"


def _day(cell: str) -> str | None:
    """A cell's date as the case writes one, `~` after one said to be about."""
    value = cell.strip()
    if held := temporal(value):
        return held
    about = _ABOUT.match(value)
    found = read_day(value[about.end():] if about else value)
    if found is None or not found.year:
        return None
    raw = found.day.isoformat()[: {"year": 4, "month": 7}.get(found.precision, 10)]
    return f"{raw}~" if about else raw


#: "4 T-72B3", "4x T-72B3", "4 × 155 howitzer". The x of "4 Xenon" is a letter; the last two are Cyrillic.
_COUNTED = re.compile(r"(\d{1,6})(?:(\s*[×*]|\s*[xXхХ](?=\s)|[xXхХ](?![^\W\d_A-ZА-Я]))\s*|\s+)(\S.*)")
#: "BMP-2 x4", "BMP-2: 4", and not "Lynx 2".
_COUNTED_AFTER = re.compile(r"(.*\S)\s*(?:[×*:]|(?<![^\W\d_])[xXхХ])\s*(\d{1,6})")
#: The driven wheels of a vehicle: "4x4 jeep", "KrAZ 6 x 6".
_WHEELS = re.compile(r"(?<![\w-])(4|6|8|10|12)(\s?)[xX×хХ]\2(2|4|6|8|10|12)(?!\w)")
_UNITS = "mm|cm|km|kg|lbs?|ft|foot|inch|tons?|tonnes?|hp|kw|cal|caliber|calibre|wheel(?:ed|s)?|axles?|мм|см|км|кг"
#: What the number before it measures: "120 mm mortar", "3 t truck". "2 FT 17" and "2 T-72" are models.
_MEASURE = re.compile(rf"(?:{_UNITS})(?=[\s./-]|$)|(?i:{_UNITS})(?=\.?\s+[^\W\d]|\.?$)|[mtмт](?=\s+[^\W\d])")
#: A model that opens with a number of its own: "2S19 Msta", "120 mm mortar", "7.62 mm rifle".
_NUMBERED = re.compile(rf"\d+[^\W\d]|\d+(?:[.,]\d+)?[\s-]*(?:{_MEASURE.pattern})")


def _model(part: str) -> tuple[str, int | None]:
    """A model and its count, none where the number may be the model's own."""
    if part.isdigit():
        return "", None
    wheels = _WHEELS.search(part)
    driven = part[wheels.start():wheels.end()] if wheels and int(wheels[3]) <= int(wheels[1]) else ""
    if (found := _COUNTED.fullmatch(part)) and not (driven and part.startswith(driven)):
        count, sign, name = found.groups()
        # "4 × 155 howitzer" says which number counts; "4 155 howitzer" may be one number
        if sign or (_NUMBERED.match(name) if name[0].isdigit() else not _MEASURE.match(name)):
            return name, int(count)
    if (found := _COUNTED_AFTER.fullmatch(part)) and not (driven and part.endswith(driven)):
        return found[1], int(found[2])
    return part, None


def _parted(part: str) -> list[str]:
    """The models one part of a cell holds. A comma parts two only where a count follows it, and is
    left in "7,62 mm", in "1,200 rifles" and before a day."""
    out = [""]
    for at, piece in enumerate(part.split(",")):
        in_a_number = not piece[:1].isspace() and re.search(r"(?<![\w-])\d+$", out[-1])
        if at and not in_a_number and _model(piece.strip())[1] is not None and read_day(piece) is None:
            out.append(piece)
        else:
            out[-1] += f",{piece}" if at else piece
    return out


def _models(cell: str) -> list[tuple[str, int | None]]:
    """The models a cell names, each with its count when it gives one. One that ends with a
    semicolon has no other mark between them: a comma there is a model's own."""
    parts = re.split(r"[;\n]", cell)
    if parts[-1].strip():
        parts = [one for part in parts for one in _parted(part)]
    return [_model(part.strip()) for part in parts if part.strip()]


def read(data: bytes, filename: str, asked: Mapping[str, Any]) -> tuple[Parcel, dict[str, Any]]:
    """The parcel a table makes, and the table as it was understood, to be corrected.

    ``asked`` is what the analyst corrected: `kind`, `roles` (one per column), `encoding`, `tab`,
    and `day_first` for the dates that can be read two ways, answered as it was read when there are any.
    """
    columns, body, how = _grid(data, filename, asked)
    kind, roles = guess(columns, body, str(asked.get("kind") or ""))
    given = asked.get("roles")
    if isinstance(given, list) and len(given) == len(columns):
        known = {role for role, _ in ROLES[kind]}
        roles = [role if role in known and role not in given[:at] else "" for at, role in enumerate(given)]
    parcel = Parcel(kind, title=line(filename.rsplit(".", 1)[0], 120))
    orders = {at: _month_first(row[at] for row in body) for at, role in enumerate(roles) if role in ("since", "until")}
    given = asked.get("day_first")
    day_first = given if isinstance(given, bool) else True not in orders.values()
    turned = {at for at, month in orders.items() if (not day_first if month is None else month)}
    cells = [{role: (_turned(row[at]) if at in turned else row[at]).strip() for at, role in enumerate(roles) if role} for row in body]
    (_read_units if kind == UNITS else _read_ties)(parcel, cells)
    return parcel, {
        "kind": kind, "columns": [{"name": name, "role": role} for name, role in zip(columns, roles)],
        "roles": [{"id": role, "label": label} for role, label in ROLES[kind]], "rows": body[:6], "total": len(body),
        "day_first": day_first if None in orders.values() else None, **how,
    }


def _thing(parcel: Parcel, type_: str, label: str, attrs: Mapping[str, Any] | None = None) -> str:
    """One thing of the table by its name: the same name of one type is one thing."""
    ident = f"{type_}:{echelon.fold(label) or label.casefold()}"
    if ident in parcel.things:
        parcel.things[ident]["attrs"].update({key: value for key, value in (attrs or {}).items() if value})
        return ident
    return ident if parcel.add_thing(ident, type_, label, attrs) else ""


def _cites(parcel: Parcel, cell: str) -> list[str]:
    out = []
    for part in re.split(r"[;\n]", cell):
        if part := part.strip():
            ident = f"source:{part.casefold()}"
            parcel.add_source(ident, part, url=web(part))
            out.append(ident)
    return out


def _read_units(parcel: Parcel, body: list[dict[str, str]]) -> None:
    under: dict[str, str] = {}
    for row in body:
        if not row.get("name"):
            continue
        arm = echelon.read_arm(row.get("arm")) or ""
        if row.get("arm") and not arm:
            parcel.left["kinds of unit with no symbol here"] += 1
        unit = _thing(parcel, "organization", row["name"], {"arm": arm, "echelon": row.get("echelon", ""), "aliases": row.get("aliases", "")})
        if not unit:
            continue
        if side := _word(row.get("side", ""), _SIDES):
            parcel.sides[unit] = side
        since, sure, cites = _day(row.get("since", "")), _word(row.get("sure", ""), _SURE) or None, _cites(parcel, row.get("source", ""))
        if row.get("since") and since is None:
            parcel.left["dates that could not be read"] += 1
        if row.get("parent") and (over := _thing(parcel, "organization", row["parent"])) and over != unit:
            under[unit] = over
            parcel.add_statement("part-of", unit, over, when=since, confidence=sure, cites=cites)
        if row.get("leader") and (leader := _thing(parcel, "person", row["leader"])):
            parcel.add_statement("led-by", unit, leader, cites=cites)
        if row.get("base") and (base := _thing(parcel, "place", row["base"])):
            parcel.add_statement("based-at", unit, base, cites=cites)
        for role, condition in (("seen", None), ("lost", "destroyed")):
            for model, count in _models(row.get(role, "")):
                if not model:
                    parcel.left["counts with no model"] += 1
                elif held := _thing(parcel, "equipment-type", model):
                    parcel.add_statement("equipped-with", unit, held, count=count, condition=condition, cites=cites)
    # a side its command already gives is not one of its own
    given = dict(parcel.sides)
    parcel.sides = {unit: side for unit, side in given.items() if given.get(under.get(unit, "")) != side}


def tie_words(words: str) -> tuple[str, str, str] | None:
    """The verb a tie's words name, which end the line's first name is, and what is left to say:
    `(verb, "from" | "to", nature)`. None for words the case has no verb for. A tie no undated
    one says, a sighting, answers by what a statement calls it."""
    said = echelon.fold(re.sub(r"^(?:is|was|are)\s+(?:an?|the)?\s*", "", words.strip(), flags=re.IGNORECASE))
    if said in _FAMILY:
        return _FAMILY[said]
    for spec in link_engine.RELATION_TYPES:
        if spec.action == "relation" and spec.manual:
            for label, end in ((spec.label, "from"), (spec.type, "from"), (spec.inverse_label, "to")):
                if said and said == echelon.fold(re.sub(r"^(?:is|was)\s+(?:an?|the)?\s*", "", label)):
                    return spec.type, end, ""
    for entry in statements.STATEMENT_TYPES:
        if (entry.link or entry.moment) and said == echelon.fold(re.sub(r"^(?:is|was)\s+(?:an?|the)?\s*", "", entry.label)):
            return entry.link or entry.states, entry.subject or "from", ""
        for kind in entry.kinds:
            if entry.link and said == echelon.fold(kind.label):
                return entry.link, entry.subject or "from", kind.value
    return None


def taken(verb: str) -> tuple[frozenset[str], frozenset[str]]:
    """The types a verb of :func:`tie_words` joins, first and other end."""
    spec, entry = link_engine.relation_type(verb), statements.statement_type(verb)
    return (spec.from_types, spec.to_types) if spec else (entry.about, entry.to) if entry else (frozenset(), frozenset())


def _read_ties(parcel: Parcel, body: list[dict[str, str]]) -> None:
    for row in body:
        if not row.get("name"):
            continue
        meant = tie_words(row.get("tie", ""))
        near, far = taken(meant[0]) if meant else (frozenset(), frozenset())
        if meant and meant[1] == "to":
            near, far = far, near

        def typed(cell: str, taken: frozenset[str]) -> str:
            """The type a cell names; without one, a person where the tie allows it."""
            if said := _word(cell, _TYPES) or next((entry.type for entry in entity_engine.ENTITY_TYPES
                                                    if echelon.fold(entry.label) == echelon.fold(cell)), ""):
                return said
            return "person" if not taken or "person" in taken else sorted(taken)[0]

        start = _thing(parcel, typed(row.get("type", ""), near), row["name"])
        if not start or not row.get("other"):
            continue
        end = _thing(parcel, typed(row.get("other_type", ""), far), row["other"])
        if not end:
            continue
        since, until = _day(row.get("since", "")), _day(row.get("until", ""))
        if (row.get("since") and not since) or (row.get("until") and not until):
            parcel.left["dates that could not be read"] += 1
        verb, first_end, nature = meant or (link_engine.ASSOCIATED_WITH, "from", row.get("tie", ""))
        words = nature or row.get("words", "")
        if meant is None and row.get("words"):
            words = f"{nature}, {row['words']}".strip(", ")
        state(parcel, verb, *((start, end) if first_end == "from" else (end, start)), nature=words, since=since, until=until,
              confidence=_word(row.get("sure", ""), _SURE) or None, cites=_cites(parcel, row.get("source", "")))


def state(parcel: Parcel, verb: str, start: str, end: str, *, nature: str = "", since: str | None = None, until: str | None = None,
          confidence: str | None = None, cites: Iterable[str] = (), verbatim: str = "") -> None:
    """A tie said by a file: an undated one, or a statement when it has a date or a source. Known
    only by its end, it says the day it stopped."""
    entry, cites = STATED.get(verb) or statements.statement_type(verb), list(cites)
    if entry is None or (entry.link and not (since or until or cites or verbatim)):
        parcel.add_tie(verb, start, end, confidence=RATING.get(confidence or ""), nature=nature, cites=cites)
        return
    stopped = bool(until and not since and entry.stopped and "/" not in until)
    when = until if not since else temporal(f"{since}/{until}") or since if until else since
    about, other = (start, end) if entry.subject != "to" else (end, start)
    parcel.add_statement(entry.states, about, other, value=nature, when=when, ends=stopped, confidence=confidence, cites=cites, verbatim=verbatim)

