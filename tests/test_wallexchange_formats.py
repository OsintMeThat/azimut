"""A wall in the formats other programs read and write: tables, GEDCOM and FollowTheMoney
(`engine/wallexchange_table.py`, `_gedcom.py`, `_ftm.py`). Each is written, read back, and read as
another program writes it. None was tried against the real programs, only against the formats."""

from __future__ import annotations

import csv
import io
import json
import time
import zipfile

import openpyxl
import pytest

from azimut.engine import wallexchange_ftm as ftm
from azimut.engine import wallexchange_gedcom as gedcom
from azimut.engine import wallexchange_table as table
from azimut.engine.wallexchange import ExchangeError, Parcel


def force() -> Parcel:
    """A brigade as a wall sends it: a battalion moved, its leader, its equipment."""
    parcel = Parcel("wall", title="Front north", day="2026-03-20", sides={"brigade": "hostile", "battalion": "hostile"})
    for ident, type_, label, attrs in (
        ("brigade", "organization", "41st Brigade", {"echelon": "Brigade", "arm": "mechanized"}),
        ("other", "organization", "12th Brigade", {"echelon": "Brigade"}),
        ("battalion", "organization", "3rd Battalion", {"echelon": "Battalion", "arm": "infantry"}),
        ("radko", "person", "Radko Vescar", {}), ("oren", "person", "Oren Falk", {}), ("bmp", "equipment-type", "BMP-2", {}),
        ("merrow", "place", "Merrow", {"lat": 48.1, "lon": 11.5}),
    ):
        parcel.add_thing(ident, type_, label, attrs)
    parcel.add_source("s1", "The parade, filmed", url="https://example.org/parade", by="@merrow")
    parcel.add_statement("part-of", "battalion", "other", when="2025-05-01")
    parcel.add_statement("part-of", "battalion", "brigade", when="2026-03-14", confidence="probable", cites=["s1"])
    parcel.add_statement("led-by", "battalion", "radko", when="2026-02")
    parcel.add_statement("equipped-with", "battalion", "bmp", when="2026-03-01", count=12)
    parcel.add_statement("equipped-with", "battalion", "bmp", when="2026-03-14", count=4, condition="destroyed")
    parcel.add_tie("associated-with", "radko", "oren", confidence=2, nature="cousin")
    return parcel


def said(parcel: Parcel) -> set[tuple]:
    """Every statement by the names at its ends."""
    name = {ident: thing["label"] for ident, thing in parcel.things.items()}
    return {(one["states"], name[one["about"]], name.get(parcel.end_of(one) or ""), one["when"], one["confidence"]) for one in parcel.statements}


def ties(parcel: Parcel) -> set[tuple]:
    name = {ident: thing["label"] for ident, thing in parcel.things.items()}
    return {(name[tie["from"]], tie["type"], name[tie["to"]], tie["nature"]) for tie in parcel.ties}


def worded(parcel: Parcel) -> set[tuple]:
    """Every statement by the names at its ends, its own words, when, and whether that is its end."""
    name = {ident: thing["label"] for ident, thing in parcel.things.items()}
    return {(one["states"], name[one["about"]], name.get(parcel.end_of(one) or "", ""), one["value"] or "", one["when"], bool(one["ends"]))
            for one in parcel.statements}


def grid(data: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"))))


# -- tables, out -------------------------------------------------------------------------


def test_the_units_are_written_as_they_stand_on_the_wall_s_day():
    columns, *rows = grid(table.write(force(), "units"))
    assert columns == ["Name", "Arm", "Echelon", "Side", "Part of", "Leader", "Seen", "Lost", "Since", "How sure"]
    held = {row[0]: dict(zip(columns, row)) for row in rows}
    battalion = held["3rd Battalion"]
    assert (battalion["Part of"], battalion["Leader"], battalion["Since"], battalion["How sure"], battalion["Side"]) == (
        "41st Brigade", "Radko Vescar", "2026-03-14", "Probable", "Hostile")
    assert "BMP-2" in battalion["Seen"] and battalion["Lost"] == "4 BMP-2"
    before = force()
    before.day = "2025-06-01"
    columns, *rows = grid(table.write(before, "units"))
    assert {row[0]: row[4] for row in rows}["3rd Battalion"] == "12th Brigade"


def test_a_name_a_spreadsheet_would_run_is_written_as_a_name():
    parcel = Parcel("wall")
    parcel.add_thing("a", "organization", '=HYPERLINK("http://example.org";"41st")', {"echelon": "+1", "arm": "infantry"})
    parcel.add_thing("b", "organization", "-1st Company")
    parcel.add_tie("part-of", "b", "a")
    for kind in ("units", "ties"):
        data = table.write(parcel, kind)
        for row in grid(data)[1:]:
            assert not any(cell.startswith(("=", "+", "-", "@")) for cell in row), row
        # and read back as the name it was
        assert "-1st Company" in {thing["label"] for thing in table.read(data, "units.csv", {})[0].things.values()}


def test_a_units_table_comes_back_as_it_went():
    parcel, told = table.read(table.write(force(), "units"), "Front north units.csv", {})
    assert told["kind"] == "units" and all(column["role"] for column in told["columns"]) and told["total"] == 3
    assert ("part-of", "3rd Battalion", "41st Brigade", "2026-03-14", "probable") in said(parcel)
    assert ("led-by", "3rd Battalion", "Radko Vescar", None, None) in said(parcel)
    assert set(parcel.sides.values()) == {"hostile"}
    assert {(one["count"], one["condition"]) for one in parcel.statements if one["states"] == "equipped-with"} >= {(4, "destroyed")}


def test_a_side_and_a_month_are_written_as_the_wall_reads_them():
    parcel = force()
    parcel.sides = {"brigade": "hostile", "other": "neutral"}
    parcel.add_thing("company", "organization", "2nd Company")
    parcel.add_statement("part-of", "company", "battalion", when="2026-02", confidence="possible")
    data = table.write(parcel, "units")
    held = {row[0]: dict(zip(grid(data)[0], row)) for row in grid(data)[1:]}
    # under a hostile brigade, two steps down
    assert (held["2nd Company"]["Side"], held["2nd Company"]["Since"]) == ("Hostile", "2026-02")
    read = table.read(data, "units.csv", {})[0]
    # and back, only what a command does not already give is a side of its own
    assert {read.things[ident]["label"]: side for ident, side in read.sides.items()} == {"41st Brigade": "hostile", "12th Brigade": "neutral"}


def test_a_ties_table_comes_back_as_it_went():
    parcel, told = table.read(table.write(force(), "ties"), "ties.csv", {})
    assert told["kind"] == "ties"
    assert ("Radko Vescar", "associated-with", "Oren Falk", "cousin") in ties(parcel)
    assert ("part-of", "3rd Battalion", "41st Brigade", "2026-03-14", "probable") in said(parcel)
    assert ("led-by", "3rd Battalion", "Radko Vescar", "2026-02", None) in said(parcel)


# -- tables, in --------------------------------------------------------------------------


@pytest.mark.parametrize(("words", "encoding"), [
    ("Unité;Subordonnée à;Taille;Depuis\n3e bataillon;41e brigade;Bataillon;14 mars 2026\n", "cp1252"),
    ("Подразделение\tПодчинение\tУровень\tДата\n3-й батальон\t41-я бригада\tбатальон\t14.03.2026\n", "cp1251"),
    ("Подразделение\tПодчинение\tУровень\tДата\n3-й батальон\t41-я бригада\tбатальон\t14.03.2026\n", "utf-16"),
    ("name|part of|size|since\n3rd Battalion|41st Brigade|Bn|2026-03-14\n", "utf-8"),
])
def test_any_delimiter_language_and_encoding_is_read(words, encoding):
    parcel, told = table.read(words.encode(encoding), "liste.csv", {})
    assert [column["role"] for column in told["columns"]] == ["name", "parent", "echelon", "since"], told
    assert len(parcel.things) == 2 and [one["when"] for one in parcel.statements] == ["2026-03-14"]


def test_a_guess_is_corrected_column_by_column():
    data = b"Who,Whom,Said\nRadko Vescar,41st Brigade,commands\n"
    _, told = table.read(data, "a.csv", {})
    parcel, told = table.read(data, "a.csv", {"kind": "ties", "roles": ["name", "other", "tie"]})
    assert [column["role"] for column in told["columns"]] == ["name", "other", "tie"]
    assert ("Radko Vescar", "leads", "41st Brigade", "") in ties(parcel)
    # one role twice is one column's, and a role no table has is none
    _, told = table.read(data, "a.csv", {"kind": "ties", "roles": ["name", "name", "evil"]})
    assert [column["role"] for column in told["columns"]] == ["name", "", ""]


def test_the_encoding_and_the_tab_are_the_analyst_s_to_correct():
    data = "Name\nБатальон\n".encode("koi8-r")
    parcel, told = table.read(data, "a.csv", {"encoding": "koi8-r"})
    assert [thing["label"] for thing in parcel.things.values()] == ["Батальон"] and told["encoding"] == "koi8-r"
    with pytest.raises(ExchangeError):
        table.read(data, "a.csv", {"encoding": "rot13"})
    book, out = openpyxl.Workbook(), io.BytesIO()
    book.active.title = "Notes"
    book.active.append(["Word"])
    book.active.append(["x"])
    units = book.create_sheet("Units")
    units.append(["Name", "Size"])
    units.append(["3rd Battalion", "Bn"])
    book.save(out)
    parcel, told = table.read(out.getvalue(), "a.xlsx", {"tab": "Units"})
    assert told["tabs"] == ["Notes", "Units"] and "3rd Battalion" in {thing["label"] for thing in parcel.things.values()}


def test_the_words_of_a_tie_find_the_case_s_own():
    assert table.tie_words("mother of") == ("parent-of", "from", "")
    assert table.tie_words("is the daughter of")[:2] == ("parent-of", "to")
    assert table.tie_words("Married to") == ("partner-of", "from", "married")
    assert table.tie_words("is led by")[:2] == ("leads", "to")
    assert table.tie_words("lives at") == ("based-at", "from", "home") and table.tie_words("was seen at")[0] == "seen-at"
    assert table.tie_words("sings with") is None
    parcel, _ = table.read(b"Name,Tie,Other end\nIlse Corvane,sings with,Oona Velt\n", "a.csv", {})
    assert ties(parcel) == {("Ilse Corvane", "associated-with", "Oona Velt", "sings with")}


def test_a_date_nobody_can_read_is_counted_and_the_tie_kept():
    parcel, _ = table.read(b"Name,Part of,Since\n3rd Battalion,41st Brigade,soon\n", "a.csv", {})
    assert parcel.left["dates that could not be read"] == 1 and len(parcel.statements) + len(parcel.ties) == 1


@pytest.mark.parametrize("data", [b"", b"\n\n", b"Name\n", b"PK\x03\x04broken"])
def test_an_empty_or_broken_table_says_so(data):
    with pytest.raises(ExchangeError):
        table.read(data, "a.csv", {})


@pytest.mark.parametrize(("cell", "reads"), [
    ("4 x T-72B3; 2 BMP-2", [("T-72B3", 4), ("BMP-2", 2)]), ("4x T-72; 4×BMP-2; 4 × BTR-82A", [("T-72", 4), ("BMP-2", 4), ("BTR-82A", 4)]),
    ("BMP-2 x4\nBMP-2: 3", [("BMP-2", 4), ("BMP-2", 3)]), ("3 2S19 Msta", [("2S19 Msta", 3)]), ("2х Т-72", [("Т-72", 2)]),
    # a number of the model's own
    ("2S19 Msta; 9K37 Buk; 2B9", [("2S19 Msta", None), ("9K37 Buk", None), ("2B9", None)]),
    ("120 mm mortar; 120mm mortar", [("120 mm mortar", None), ("120mm mortar", None)]), ("2 120 mm mortars; 3 82-mm mortars", [("120 mm mortars", 2), ("82-mm mortars", 3)]),
    ("120 MM MORTAR; 5 ton truck; 3 t truck", [("120 MM MORTAR", None), ("5 ton truck", None), ("3 t truck", None)]),
    ("7.62 mm rifle; 2 7.62 mm rifles", [("7.62 mm rifle", None), ("7.62 mm rifles", 2)]),
    ("4x4 jeep; KrAZ 6x6; 3 KrAZ 6x6; 8 x 8 truck", [("4x4 jeep", None), ("KrAZ 6x6", None), ("KrAZ 6x6", 3), ("8 x 8 truck", None)]),
    ("4 Xenon; Lynx 2; 2 FT 17; 2 T 72", [("Xenon", 4), ("Lynx 2", None), ("FT 17", 2), ("T 72", 2)]),
    ("4 155 howitzers; 4 × 155 howitzer", [("4 155 howitzers", None), ("155 howitzer", 4)]),
    ("12", [("", None)]),
    # a comma parts two where a count follows it
    ("12 T-72, 4 BMP-2", [("T-72", 12), ("BMP-2", 4)]), ("12 T-72,4 BMP-2; 3 trucks", [("T-72", 12), ("BMP-2", 4), ("trucks", 3)]),
    ("BMP-2 x4, T-72: 3", [("BMP-2", 4), ("T-72", 3)]), ("3 2S19 Msta, 2 120 mm mortars", [("2S19 Msta", 3), ("120 mm mortars", 2)]),
    # and never a model's own name, a number or a day
    ("3 Msta-S, modernised", [("Msta-S, modernised", 3)]), ("4 M777, 155 mm", [("M777, 155 mm", 4)]), ("2 7,62 mm rifles", [("7,62 mm rifles", 2)]),
    ("12,7 mm DShK", [("12,7 mm DShK", None)]), ("1,200 rifles", [("1,200 rifles", None)]), ("3 BTR, 8 wheeled", [("BTR, 8 wheeled", 3)]),
    ("T-72, 3 May 2026", [("T-72, 3 May 2026", None)]), ("2S19, 2S3", [("2S19, 2S3", None)]),
])
def test_a_number_is_a_count_only_where_it_is_not_the_model_s(cell, reads):
    assert table._models(cell) == reads


def test_the_models_written_in_a_table_are_read_back(client):
    parcel = Parcel("wall")
    parcel.add_thing("unit", "organization", "9th Company")
    models = {"2S19 Msta": 3, "155 howitzer": 4, "120 mm mortar": 2, "4x4 jeep": 5, "BMP-2": 6, "KrAZ 6x6": 7, "BTR, 8 seats": 8}
    for at, (model, count) in enumerate(models.items()):
        parcel.add_thing(f"m{at}", "equipment-type", model)
        parcel.add_statement("equipped-with", "unit", f"m{at}", count=count, when="2026-03")
    back, _ = table.read(table.write(parcel, "units"), "a.csv", {})
    assert {back.things[one["joins"]]["label"]: one["count"] for one in back.statements} == models


def _since(dates: list[str], **asked) -> tuple[list[str | None], bool | None]:
    """How a column of dates is read, and what is asked about it."""
    parcel, told = table.read(("Name;Part of;Since\n" + "".join(f"Unit {n};HQ;{one}\n" for n, one in enumerate(dates))).encode(), "a.csv", asked)
    return [one["when"] for one in parcel.statements], told["day_first"]


@pytest.mark.parametrize(("dates", "reads"), [
    (["03/04/2026", "03/15/2026", "about 03/09/2026", "2026-05-01", "March 2026"], ["2026-03-04", "2026-03-15", "2026-03-09~", "2026-05-01", "2026-03"]),
    (["03/04/2026", "15/03/2026"], ["2026-04-03", "2026-03-15"]),
    (["03.04.2026"], ["2026-04-03"]),  # dots are day first wherever they are written
    (["04/04/2026"], ["2026-04-04"]),
    (["2026-05-01"], ["2026-05-01"]),
])
def test_a_column_of_dates_says_its_own_order(dates, reads):
    assert _since(dates) == (reads, None)
    # its own dates say it, whatever was answered of another column
    assert _since(dates, day_first=True)[0] == reads == _since(dates, day_first=False)[0]


@pytest.mark.parametrize("dates", [["03/04/2026", "05-06-2026"], ["03/04/2026", "05-06-2026", "15/03/2026", "03/15/2026"]])
def test_an_order_nothing_says_is_asked(dates):
    read, asked = _since(dates)
    assert read[:2] == ["2026-04-03", "2026-06-05"] and asked is True
    read, asked = _since(dates, day_first=False)
    assert read[:2] == ["2026-03-04", "2026-05-06"] and asked is False
    assert read[2:] == ["2026-03-15"] * (len(dates) - 2)


def test_one_column_s_order_is_the_first_guess_for_the_other():
    data = b"Name,Tie,Other end,Since,Until\nIlse Corvane,member of,Kessar,03/04/2025,03/15/2026\n"
    parcel, told = table.read(data, "a.csv", {})
    assert [one["when"] for one in parcel.statements] == ["2025-03-04/2026-03-15"] and told["day_first"] is False


def placed() -> Parcel:
    """Where somebody lives, works and was seen, what they do there, and a tie known by its end."""
    parcel = Parcel("wall", title="Merrow")
    for ident, type_, label in (("oona", "person", "Oona Velt"), ("kessar", "organization", "Kessar Group"), ("street", "place", "14 Merrow Street"),
                                ("yard", "place", "Kessar yard"), ("quay", "place", "The quay"), ("car", "vehicle", "The grey car")):
        parcel.add_thing(ident, type_, label)
    parcel.add_statement("based-at", "oona", "street", value="home", when="2020-05/2024-01")
    parcel.add_statement("based-at", "oona", "yard", value="work", when="2021")
    parcel.add_statement("based-at", "kessar", "yard", value="site", when="2019")
    parcel.add_statement("seen-at", "oona", "quay", when="2026-03-14T14:05:00")
    parcel.add_statement("seen-at", "car", "quay", when="2026-03-14")
    parcel.add_statement("member-of", "oona", "kessar", value="accountant", when="2023-06-30", ends=True)
    return parcel


def test_homes_sightings_words_and_ends_come_back_from_a_table_and_from_ftm():
    parcel = placed()
    assert len(parcel.statements) == 6 and not parcel.left
    held = worded(parcel)
    assert worded(table.read(table.write(parcel, "ties"), "a.csv", {})[0]) == held
    assert worded(ftm.read(ftm.write(parcel))) == held


@pytest.mark.parametrize("words", ["BET " + "BET 1900 AND " * 3000 + "1901", "FROM BET 1900 AND 1901 TO 1902", "BET AND"], ids=["three thousand", "two", "none"])
def test_a_range_in_a_range_is_no_date(words):
    assert gedcom.date_in(words)[1]  # said to be lost, and no crash


def test_a_note_broken_in_many_lines_is_joined_once():
    lines, words = 250_000, "said to have moved in the spring"
    body = "0 HEAD\n0 @I1@ INDI\n1 NAME Ilse Corvane\n1 NOTE First\n" + f"2 CONT {words}\n" * lines + "2 CONC , and\nloose\n0 TRLR\n"
    began = time.process_time()
    records = gedcom._records(body)
    assert time.process_time() - began < 5  # half a second; joined line by line, the time grows with the square
    assert records[1].one("NOTE") == "First" + f"\n{words}" * lines + ", and\nloose"


def test_a_home_is_a_residence_in_a_family_file():
    parcel = placed()
    parcel.add_thing("hedda", "person", "Hedda Merrow")
    parcel.add_tie("parent-of", "hedda", "oona")
    parcel.add_statement("partner-of", "hedda", "oona", value="engaged", when="2019", ends=True)
    for version in gedcom.VERSIONS:
        data = gedcom.write(parcel, version)
        words = data.decode("utf-8-sig")
        assert "1 RESI\n2 DATE FROM MAY 2020 TO JAN 2024\n2 PLAC 14 Merrow Street" in words
        # where they work and were seen is no part of a family
        assert "yard" not in words and "quay" not in words
        back = gedcom.read(data)
        assert back.things["@I1@"]["attrs"]["notes"] == "Lived at: 14 Merrow Street, FROM MAY 2020 TO JAN 2024"
        assert ("partner-of", "Hedda Merrow", "Oona Velt", "engaged", "2019", True) in worded(back)


# -- GEDCOM ------------------------------------------------------------------------------


def family() -> Parcel:
    parcel = Parcel("wall", title="The Corvane family", sender="North desk")
    for ident, label, attrs in (
        ("ilse", "Ilse Corvane", {"born": "1951-03-14", "role": "Teacher", "aliases": "Ilse Merrow"}), ("anselm", "Anselm Corvane", {"born": "1949~", "died": "2004-11"}),
        ("oona", "Oona Velt", {"born": "1975/1977", "notes": "Said to have moved\nto Merrow in the spring"}), ("hedda", "Hedda Merrow", {}),
    ):
        parcel.add_thing(ident, "person", label, attrs)
    parcel.add_thing("kessar", "organization", "Kessar Group")
    parcel.add_source("s1", "Parish register", by="Merrow parish", url="https://example.org/register")
    parcel.add_statement("partner-of", "ilse", "anselm", value="married", when="1972-06-03/1988", cites=["s1"], confidence="certain")
    for parent in ("ilse", "anselm"):
        parcel.add_statement("parent-of", parent, "oona", cites=["s1"], confidence="probable")
    parcel.add_tie("parent-of", "hedda", "ilse")
    parcel.add_tie("member-of", "ilse", "kessar")
    return parcel


@pytest.mark.parametrize("version", gedcom.VERSIONS)
def test_a_family_comes_back_as_it_went(version):
    data = gedcom.write(family(), version)
    words = data.decode("utf-8-sig")
    assert f"2 VERS {version}" in words and words.rstrip().endswith("0 TRLR") and "Kessar" not in words
    back = gedcom.read(data, "family.ged")
    people = {thing["label"]: thing["attrs"] for thing in back.things.values()}
    assert set(people) == {"Ilse Corvane", "Anselm Corvane", "Oona Velt", "Hedda Merrow"}
    assert people["Ilse Corvane"] == {"born": "1951-03-14", "role": "Teacher", "aliases": "Ilse Merrow"}
    assert people["Anselm Corvane"] == {"born": "1949~", "died": "2004-11"}
    assert people["Oona Velt"] == {"born": "1975/1977", "notes": "Said to have moved\nto Merrow in the spring"}
    assert ("partner-of", "Ilse Corvane", "Anselm Corvane", "1972-06-03/1988", "certain") in said(back)
    assert ("partner-of", "Ilse Corvane", "Anselm Corvane", "married", "1972-06-03/1988", False) in worded(back)
    assert {row[:3] for row in said(back) if row[0] == "parent-of"} == {("parent-of", "Ilse Corvane", "Oona Velt"), ("parent-of", "Anselm Corvane", "Oona Velt")}
    assert ("Hedda Merrow", "parent-of", "Ilse Corvane", "") in ties(back)
    assert [(source["label"], source["by"], source["url"]) for source in back.sources.values()] == [
        ("Parish register", "Merrow parish", "https://example.org/register")]
    assert back.sender == "North desk"


def test_a_name_looking_like_a_pointer_is_a_name():
    parcel = Parcel("wall")
    parcel.add_thing("a", "person", "@I9@ Corvane", {"notes": "@merrow said so\n0 TRLR\n" + "a long line " * 60})
    for version in gedcom.VERSIONS:
        back = gedcom.read(gedcom.write(parcel, version))
        (person,) = back.things.values()
        assert person["label"] == "@I9@ Corvane" and person["attrs"]["notes"].startswith("@merrow said so\n0 TRLR\na long line")


@pytest.mark.parametrize(("words", "date", "lost"), [
    ("14 MAR 1951", "1951-03-14", False), ("MAR 1951", "1951-03", False), ("1951", "1951", False), ("ABT 1951", "1951~", False),
    ("BET 1949 AND 1951", "1949/1951", False), ("BEF 1951", "1951~", True), ("AFT 14 MAR 1951", "1951-03-14~", True),
    ("FROM 1949 TO 1951", "1949/1951", False), ("INT 1951 (about the spring)", "1951", True), ("(in the spring)", None, True),
    ("@#DJULIAN@ 4 MAR 1711", None, True), ("31 FEB 1951", None, True), ("", None, False),
])
def test_a_genealogy_date_is_read_as_the_case_writes_one(words, date, lost):
    assert gedcom.date_in(words) == (date, lost)


def test_a_date_with_an_open_side_keeps_its_words():
    data = b"0 HEAD\n0 @I1@ INDI\n1 NAME Ilse /Corvane/\n1 BIRT\n2 DATE BEF 1951\n2 PLAC Merrow\n0 TRLR\n"
    (person,) = gedcom.read(data).things.values()
    assert person["attrs"] == {"born": "1951~", "notes": "Birth, as the file says it: BEF 1951\nBirth place: Merrow"}


@pytest.mark.parametrize("encode", [
    lambda words: words.encode("utf-8-sig"), lambda words: words.encode("utf-16"),
    lambda words: words.replace("CHAR UTF-8", "CHAR ANSI").encode("cp1252"),
    lambda words: words.replace("CHAR UTF-8", "CHAR ANSEL").replace("é", "\udce2e").replace("ø", "\udcb2").encode("ascii", "surrogateescape"),
    lambda words: words.replace("\n", "\r\n").encode("utf-8"),
])
def test_a_family_file_is_read_in_the_encodings_they_come_in(encode):
    words = "0 HEAD\n1 CHAR UTF-8\n0 @I1@ INDI\n1 NAME René /Bjørn/\n0 TRLR\n"
    (person,) = gedcom.read(encode(words)).things.values()
    assert person["label"] == "René Bjørn"


def test_a_zipped_family_is_read_and_a_bomb_is_not(monkeypatch):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("gedcom.ged", "0 HEAD\n0 @I1@ INDI\n1 NAME Ilse /Corvane/\n" + "1 NOTE a\n" * 20_000 + "0 TRLR\n")
    assert len(gedcom.read(out.getvalue()).things) == 1
    monkeypatch.setattr(gedcom, "MAX_FILE_BYTES", 10_000)
    with pytest.raises(ExchangeError, match="larger"):
        gedcom.read(out.getvalue())


@pytest.mark.parametrize("data", [b"", b"nothing of it", b"0 HEAD\n0 TRLR\n", b"0 HEAD\n" + b"1 A\n" * 5 + b"0 @F1@ FAM\n1 HUSB @I9@\n"])
def test_a_family_file_that_names_nobody_says_so(data):
    with pytest.raises(ExchangeError):
        gedcom.read(data)


# -- FollowTheMoney ----------------------------------------------------------------------


def _rows(data: bytes) -> list[dict]:
    return [json.loads(row) for row in data.decode().splitlines()]


def test_people_firms_and_ties_come_back_as_they_went():
    parcel = family()
    parcel.add_thing("car", "vehicle", "The grey car", {"plate": "AB 12-34"})
    parcel.add_thing("handle", "account", "@merrow", {"platform": "telegram"})
    parcel.add_tie("owns", "kessar", "car", nature="60 %")
    parcel.add_statement("led-by", "kessar", "hedda", when="2019-04-01", cites=["s1"])
    data = ftm.write(parcel)
    rows = {row["id"]: row for row in _rows(data)}
    assert rows["ilse"] == {"id": "ilse", "schema": "Person", "properties": {"name": ["Ilse Corvane"], "birthDate": ["1951-03-14"],
                                                                             "position": ["Teacher"], "alias": ["Ilse Merrow"]}}
    assert rows["car"]["properties"]["registrationNumber"] == ["AB 12-34"]
    schemas = [row["schema"] for row in rows.values()]
    assert schemas.count("Family") == 4 and "Directorship" in schemas and "Ownership" in schemas and "Membership" in schemas
    assert all(isinstance(value, str) for row in rows.values() for held in row["properties"].values() for value in held)

    back = ftm.read(data, "Front.ftm.json")
    assert {thing["label"] for thing in back.things.values()} == {thing["label"] for thing in parcel.things.values()}
    assert ("led-by", "Kessar Group", "Hedda Merrow", "2019-04-01", None) in said(back)
    assert ("Hedda Merrow", "parent-of", "Ilse Corvane", "") in ties(back)
    assert ("Kessar Group", "owns", "The grey car", "60 %") in ties(back)
    assert ("partner-of", "Ilse Corvane", "Anselm Corvane", "married", "1972-06-03/1988", False) in worded(back)


def test_a_file_as_another_program_writes_one():
    rows = [
        {"id": "p", "schema": "Person", "caption": "x", "datasets": ["d"], "properties": {"name": ["Radko Vescar", "Vescar, Radko"], "nationality": ["fr"], "birthDate": ["1979"]}},
        {"id": "c", "schema": "Company", "properties": {"name": ["Kessar Group"], "country": ["xx"]}},
        {"id": "o", "schema": "Ownership", "properties": {"owner": ["p"], "asset": [{"id": "c", "schema": "Company"}], "percentage": ["40"]}},
        {"id": "f", "schema": "Family", "properties": {"person": ["p"], "relative": ["q"], "relationship": ["brother"]}},
        {"id": "q", "schema": "Person", "properties": {"name": "Oren Vescar"}},
        {"id": "z", "schema": "Payment", "properties": {"payer": ["p"]}},
    ]
    for data in ("\n".join(json.dumps(row) for row in rows), json.dumps(rows), json.dumps({"entities": rows}, indent=1)):
        parcel = ftm.read(data.encode())
        assert {thing["label"] for thing in parcel.things.values()} == {"Radko Vescar", "Kessar Group", "Oren Vescar"}
        assert ties(parcel) == {("Oren Vescar", "associated-with", "Radko Vescar", "brother"), ("Radko Vescar", "owns", "Kessar Group", "40 %")}
        assert parcel.left["entries of a kind not read here (Payment)"] == 1
    assert parcel.things["p"]["attrs"]["aliases"] == "Vescar, Radko"


@pytest.mark.parametrize("data", [b"", b"{", b"[]", b'{"a": 1}', b'{"schema": "Person"}', b"\xff\xfe\x00", b"[" * 5000])
def test_what_is_not_such_a_file_says_so(data):
    with pytest.raises(ExchangeError):
        ftm.read(data)
