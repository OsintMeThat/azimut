"""A library exported for reading (`engine/libraryexport.py`, `api/libraries.py`): a zip of web
pages that opens offline from the disk, its cover, its bar, its links between notes, its
appendix, its search, its two editions and its two picture sizes, the check before it and the
jobs that run both."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from azimut import jobs, layout
from azimut.engine import exportdir, libraries, libraryexport, notelook
from azimut.engine import media as media_engine
from azimut.engine import notes_html as html_engine
from azimut.engine import notes_markdown as md
from azimut.server import BulkBodyLimit, ProgramWrites
from azimut.workspace import Case

from ambushfixture import DIAGRAM, DIAGRAM_SVG, ambush_case, ambush_note
from notecase import make_case, make_note

ROOT = Path(__file__).resolve().parent.parent
SECRET = "The informant at the checkpoint"


def _picture(case: Case, title: str, size: tuple[int, int], colour: str = "#5a7d9a") -> str:
    """A photo filed in the case, its id."""
    image = Image.new("RGB", size, colour)
    for x in range(0, size[0], 97):
        image.paste("#c9a24a", (x, 0, x + 13, size[1]))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=90)
    filed = media_engine.import_rendered_bytes(case, buffer.getvalue(), title, ".jpg",
                                               {"type": "download", "url": "https://example.org/p.jpg"}, by="user")
    return filed["entity"]["id"]


def _shelf(ident: str, name: str, *, notes: list[str] = (), follows: str | None = None, hidden: list[str] = (),
           shelves: list[dict] = (), colour: str = "#2a7ab0") -> dict:
    return {"id": ident, "name": name, "colour": colour, "follows": follows, "notes": list(notes),
            "hidden": list(hidden), "shelves": list(shelves)}


def _library(case: Case, shelves: list[dict], title: str = "For the lawyer") -> tuple[dict, str]:
    _, record, entity = libraries.save(case, None, {"title": title, "description": "What we can show in court.",
                                                    "edition": "internal", "left_out": [], "shelves": shelves})
    return record, str(entity["label"])


def _export(case: Case, record: dict, title: str, **options) -> tuple[str, dict[str, bytes], libraryexport.Plan,
                                                                        libraryexport.Report]:
    chosen = libraryexport.Options(**options)
    made = libraryexport.plan(case, record, title, chosen)
    stream = io.BytesIO()
    name, report = libraryexport.export(case, made, chosen, stream, earlier=lambda _: [])
    with zipfile.ZipFile(stream) as archive:
        assert archive.testzip() is None
        files = {info.filename: archive.read(info) for info in archive.infolist()}
    return name, files, made, report


def _page(files: dict[str, bytes], root: str, name: str) -> str:
    return files[f"{root}/notes/{name}"].decode("utf-8")


@pytest.fixture()
def shelved(tmp_workspace):
    """Four notes on two shelves, one following a folder, with mentions between them and of a note
    outside the library, which itself mentions one further out."""
    case = Case.create("Library case")
    further = case.create_note("Further out", "", "Nothing here links on.\n")["id"]
    method = case.create_note("Outside method", "", f"How we date things. See [[entity:{further}|further]].\n")["id"]
    ambush = case.create_note("Ambush on the road", "Leads", "The column was hit at the junction.\n")["id"]
    bridge = case.create_note("Bridge", "Leads",
                              f"Cited in [[entity:{method}|the method]] and [[entity:{ambush}|the ambush]].\n\n"
                              f"> [!internal]\n> {SECRET}.\n")["id"]
    hidden = case.create_note("Aside kept off", "Leads", "Not on the shelf.\n")["id"]
    plain = case.create_note("Côte d'Ivoire — résumé", "", "Plain words about **Abidjan**.\n")["id"]
    record, title = _library(case, [
        _shelf("s1", "Leads", follows="Leads", hidden=[hidden], shelves=[
            _shelf("s2", "Background", notes=[plain], colour="#e8a33d")]),
    ])
    return {"case": case, "record": record, "title": title, "ambush": ambush, "bridge": bridge,
            "method": method, "further": further, "plain": plain, "hidden": hidden}


# -- what the zip holds -------------------------------------------------------------------------


def test_a_library_is_a_folder_of_pages_in_reading_order_with_its_cover_and_how_to(shelved):
    name, files, made, _ = _export(shelved["case"], shelved["record"], shelved["title"])
    root = "For the lawyer"
    # a page holds an internal passage, so the edition is named
    assert re.fullmatch(r"For the lawyer - internal - \d{4}-\d{2}-\d{2}\.zip", name), name
    # a shelf following a folder reads its notes by title, the hidden one left off, then its inner shelf
    assert [entry.title for entry in made.entries] == ["Ambush on the road", "Bridge", "Côte d'Ivoire — résumé"]
    assert {f"{root}/index.html", f"{root}/README.txt", f"{root}/notes/ambush-on-the-road.html",
            f"{root}/notes/bridge.html", f"{root}/notes/cote-d-ivoire-resume.html",
            f"{root}/notes/assets/library.css", f"{root}/notes/assets/library.js",
            f"{root}/notes/assets/search.js"} <= set(files)
    assert all(name.startswith(f"{root}/") for name in files)
    cover = files[f"{root}/index.html"].decode("utf-8")
    assert "<h1 dir=\"auto\">For the lawyer</h1>" in cover and "What we can show in court." in cover
    shelves = re.findall(r'<section class="azlib-shelf"[^>]*>\n<h(\d) dir="auto">([^<]+)</h\d>', cover)
    assert shelves == [("2", "Leads"), ("3", "Background")]
    listed = re.findall(r'<li value="(\d+)"><a href="([^"]+)"', cover)
    assert listed == [("1", "notes/ambush-on-the-road.html"), ("2", "notes/bridge.html"),
                      ("3", "notes/cote-d-ivoire-resume.html")]
    assert "3 notes" in cover and "Aside kept off" not in cover
    # its policy is the web folder's: its own files, nothing else, no inline script
    assert "default-src 'none'" in cover and "script-src 'self'" in cover and "<script>" not in cover
    readme = files[f"{root}/README.txt"].decode("utf-8")
    assert "open index.html" in readme and "\r\n" in readme


def test_each_page_is_the_html_report_under_the_library_bar(shelved):
    _, files, _, _ = _export(shelved["case"], shelved["record"], shelved["title"])
    page = _page(files, "For the lawyer", "bridge.html")
    bar = re.search(r'<nav class="azlib-bar".*?</nav>', page, re.S).group(0)
    assert '<a class="azlib-home" href="../index.html">For the lawyer</a>' in bar
    assert '<span class="azlib-where" dir="auto">Leads</span>' in bar
    assert 'class="azlib-prev" rel="prev" href="ambush-on-the-road.html" title="Ambush on the road"' in bar
    assert 'class="azlib-next" rel="next" href="cote-d-ivoire-resume.html"' in bar
    assert '<span class="azlib-at">2 of 3</span>' in bar and 'class="azlib-search"' in bar
    # the report's own page: its reader from the folder, its policy, the bar right inside the body
    assert re.search(r'<body>\s*<nav class="azlib-bar"', page)
    assert re.search(r'<script src="assets/[0-9a-f]{8}-reader\.js"></script>', page)
    assert '<script src="assets/library.js" defer></script>' in page and "script-src 'self'" in page
    first = _page(files, "For the lawyer", "ambush-on-the-road.html")
    assert '<span class="azlib-prev" aria-disabled="true">Previous</span>' in first
    inner = _page(files, "For the lawyer", "cote-d-ivoire-resume.html")
    assert '<span class="azlib-where" dir="auto">Leads › Background</span>' in inner


def test_a_mention_opens_the_page_of_a_note_in_the_zip_and_one_outside_stays_its_words(shelved):
    case, record, title = shelved["case"], shelved["record"], shelved["title"]
    _, files, made, _ = _export(case, record, title, outside="text")
    page = _page(files, "For the lawyer", "bridge.html")
    assert '<a class="az-ref az-note" href="ambush-on-the-road.html">the ambush</a>' in page
    assert re.search(r'<span class="az-ref"[^>]*>the method</span>', page)
    assert made.appendix == 0 and "Appendix" not in files["For the lawyer/index.html"].decode("utf-8")
    # annexed: the cited note is a page of the appendix, after the shelves; what only it cites stays words
    _, files, made, _ = _export(case, record, title, outside="annex")
    assert [(entry.title, entry.appendix) for entry in made.entries][-1] == ("Outside method", True)
    assert "Further out" not in [entry.title for entry in made.entries]
    page = _page(files, "For the lawyer", "bridge.html")
    assert '<a class="az-ref az-note" href="outside-method.html">the method</a>' in page
    method = _page(files, "For the lawyer", "outside-method.html")
    assert re.search(r'<span class="az-ref"[^>]*>further</span>', method)
    assert '<span class="azlib-where" dir="auto">Appendix</span>' in method
    cover = files["For the lawyer/index.html"].decode("utf-8")
    assert re.search(r'<h2>Appendix</h2>.*<li value="4"><a href="notes/outside-method.html"', cover, re.S)
    assert "1 in the appendix" in cover


def test_a_mention_of_a_note_opens_where_the_caller_says_and_nowhere_else(shelved):
    """The renderer's hook, which the zip and the app's own reading both fill (`note_href`)."""
    case = shelved["case"]
    picture = _picture(case, "Port", (400, 300))
    text = (f"[[entity:{shelved['ambush']}|the ambush]], [[entity:{shelved['method']}|the method]], "
            f"[[entity:{picture}|the photo]] and [[entity:{shelved['plain']}|the summary]].\n")
    asked: list[str] = []
    addresses = {shelved["ambush"]: f"#azimut-note={shelved['ambush']}", shelved["method"]: "javascript:alert(1)",
                 shelved["plain"]: "https://example.org/x"}
    for unsafe in ("/etc/x.html", "\\\\host\\share", "/\\host/x", "//host/x", "a b.html"):
        alone = f"[[entity:{shelved['ambush']}|the ambush]]\n"
        drawn = html_engine.render(case, title="Links", text=alone, public=True, note_href=lambda _, bad=unsafe: bad)
        assert 'class="az-ref az-note"' not in drawn.html.decode("utf-8"), unsafe

    def where(note: str) -> str | None:
        asked.append(note)
        return addresses.get(note)

    page = html_engine.render(case, title="Links", text=text, public=True, note_href=where).html.decode("utf-8")
    assert f'<a class="az-ref az-note" href="#azimut-note={shelved["ambush"]}">the ambush</a>' in page
    # an address with a scheme or a host is never written; a record that is no note is never asked of it
    for words in ("the method", "the summary"):
        assert re.search(rf'<span class="az-ref[^"]*"[^>]*>{words}</span>', page), words
    assert page.count('class="az-ref az-note"') == 1 and "the photo" in page
    assert 'href="javascript' not in page and "example.org/x" not in page
    assert sorted(asked) == sorted([shelved["ambush"], shelved["method"], shelved["plain"]])
    # without it, a public page names none of them
    bare = html_engine.render(case, title="Links", text=text, public=True).html.decode("utf-8")
    assert not [ident for ident in (shelved["ambush"], shelved["method"], picture) if ident in bare]


def test_the_appendix_holds_only_what_a_printed_page_links_to_and_nothing_kept_out(tmp_workspace):
    case = Case.create("Appendix")
    cited = case.create_note("Cited", "", "Words.\n")["id"]
    in_sources = case.create_note("Only in the sources", "", "Words.\n")["id"]
    kept_out = case.create_note("Kept out", "", "Words.\n")["id"]
    off_shelf = case.create_note("Off the shelf", "Leads", "Words.\n")["id"]
    lead = case.create_note("Lead", "Leads", f"See [[entity:{cited}|this]], [[entity:{kept_out}|that]] and "
                                             f"[[entity:{off_shelf}|the other]].\n\n## Sources\n\n"
                                             f"- [[entity:{in_sources}|a source note]]\n")["id"]
    _, record, entity = libraries.save(case, None, {
        "title": "Leads", "left_out": [kept_out],
        "shelves": [_shelf("s1", "Leads", follows="Leads", hidden=[off_shelf])]})
    annexed = libraryexport.Options(outside="annex")
    titles = [entry.title for entry in libraryexport.plan(case, record, entity["label"], annexed).entries]
    assert titles == ["Lead", "Cited", "Only in the sources"]
    # a look that writes its own list of sources leaves the note's own out, and what only it cites
    notelook.save(case, lead, notelook.NoteLook(style="report", sources_list="generated"))
    titles = [entry.title for entry in libraryexport.plan(case, record, entity["label"], annexed).entries]
    assert titles == ["Lead", "Cited"]


def test_one_note_that_cannot_be_laid_out_costs_only_its_own_page(shelved, monkeypatch):
    case, record, title = shelved["case"], shelved["record"], shelved["title"]
    render = html_engine.render

    def breaking(*args, **kwargs):
        if kwargs.get("note_id") == shelved["ambush"]:
            raise ValueError("a picture's header is broken")
        return render(*args, **kwargs)

    monkeypatch.setattr(html_engine, "render", breaking)
    _, files, made, report = _export(case, record, title)
    assert [entry.made for entry in made.entries] == [False, True, True]
    assert report.said == ["Ambush on the road: the page could not be made: a picture's header is broken"]
    assert libraryexport.NOT_EXPORTED in _page(files, "For the lawyer", "ambush-on-the-road.html")


def test_a_stop_asked_while_the_last_page_was_laid_out_still_stops(shelved):
    case, record, title = shelved["case"], shelved["record"], shelved["title"]
    chosen = libraryexport.Options()
    made = libraryexport.plan(case, record, title, chosen)
    asked = []

    def stopping() -> bool:
        asked.append(1)
        return len(asked) > len(made.entries)

    with pytest.raises(libraryexport.Stopped):
        libraryexport.export(case, made, chosen, io.BytesIO(), earlier=lambda _: [], stopping=stopping)


def test_a_whole_face_is_the_same_bytes_each_time_it_is_made(monkeypatch):
    face = html_engine.FAMILY_FILES[next(iter(html_engine.FAMILY_FILES))][(400, "normal")]
    first = html_engine._whole_face(face)
    monkeypatch.setattr(html_engine, "_FONTS", type(html_engine._FONTS)())
    time.sleep(1.1)
    assert first and html_engine._whole_face(face) == first


def test_a_guest_author_s_picture_is_a_file_the_pages_share(tmp_workspace):
    case = Case.create("Guest")
    face = _picture(case, "Guest face", (300, 300), colour="#a05030")
    note = case.create_note("By a guest", "", "Their words.\n")["id"]
    notelook.save(case, note, notelook.NoteLook(style="report", author="A guest", author_image=face))
    record, title = _library(case, [_shelf("s1", "All", notes=[note])], title="Guests")
    _, files, _, _ = _export(case, record, title)
    shown = re.search(r'<img class="az-face" src="(assets/[0-9a-f]{8}-author\.(?:jpg|png))"',
                      _page(files, "Guests", "by-a-guest.html"))
    assert shown and f"Guests/notes/{shown.group(1)}" in files


def test_the_public_edition_leaves_internal_passages_out_and_names_no_record(shelved):
    case, record, title = shelved["case"], shelved["record"], shelved["title"]
    name, files, _, report = _export(case, record, title, edition="public", outside="annex")
    assert " - public - " in name and report.internal == 1
    ids = [str(entity["id"]) for entity in case.page_entities(limit=500)["items"]]
    for member, data in files.items():
        assert not any(ident in member for ident in ids), member
        if member.endswith((".html", ".js", ".css", ".txt")):
            text = data.decode("utf-8")
            assert SECRET not in text, member
            assert not [ident for ident in ids if ident in text], member
    cover = files["For the lawyer/index.html"].decode("utf-8")
    assert '<p class="azlib-edition" data-edition="public">Public edition' in cover
    assert 'data-edition="public"' in _page(files, "For the lawyer", "bridge.html")
    # the internal edition keeps the passage and says so on its cover, in its name and in its how-to
    name, files, _, _ = _export(case, record, title, edition="internal")
    assert " - internal - " in name and SECRET in _page(files, "For the lawyer", "bridge.html")
    assert 'data-edition="internal">Internal edition' in files["For the lawyer/index.html"].decode("utf-8")
    assert "marked internal" in files["For the lawyer/README.txt"].decode("utf-8")
    assert SECRET in files["For the lawyer/notes/assets/search.js"].decode("utf-8")


def test_a_note_the_public_edition_refuses_is_left_out_and_its_address_says_only_that(shelved, monkeypatch):
    case, record, title = shelved["case"], shelved["record"], shelved["title"]
    render = html_engine.render

    def refusing(*args, **kwargs):
        if kwargs.get("note_id") == shelved["bridge"]:
            raise html_engine.NotesHtmlError("an internal passage could not be left out, so the public edition was "
                                             "not made")
        return render(*args, **kwargs)

    monkeypatch.setattr(html_engine, "render", refusing)
    _, files, made, report = _export(case, record, title, edition="public")
    gone = _page(files, "For the lawyer", "bridge.html")
    assert libraryexport.NOT_EXPORTED in gone and "Cited in" not in gone and SECRET not in gone
    assert "bridge.html" not in files["For the lawyer/index.html"].decode("utf-8")
    assert [entry.made for entry in made.entries] == [True, False, True]
    assert report.said == ["Bridge: an internal passage could not be left out, so the public edition was not made"]
    # none made: no zip at all
    monkeypatch.setattr(html_engine, "render", lambda *a, **k: refusing(note_id=shelved["bridge"]))
    with pytest.raises(libraryexport.LibraryExportError, match="internal passage"):
        _export(case, record, title, edition="public")


def test_a_picture_two_notes_show_is_stored_once_and_screen_pictures_are_lighter(tmp_workspace):
    case = Case.create("Pictures")
    big = _picture(case, "Wide view of the port", (3200, 2000))
    first = case.create_note("First", "", f"[[media:{big}|The port]]\n")["id"]
    second = case.create_note("Second", "", f"Again.\n\n[[media:{big}|The port again]]\n")["id"]
    for note in (first, second):
        notelook.save(case, note, notelook.NoteLook(style="report"))
    record, title = _library(case, [_shelf("s1", "All", notes=[first, second])], title="Port")
    sides = {}
    for choice in ("screen", "full"):
        name, files, _, _ = _export(case, record, title, pictures=choice)
        # no page held an internal passage: one edition, named as none
        assert re.fullmatch(r"Port - \d{4}-\d{2}-\d{2}\.zip", name), name
        pictures = [name for name in files if name.endswith(".jpg")]
        assert len(pictures) == 1, pictures
        with Image.open(io.BytesIO(files[pictures[0]])) as image:
            sides[choice] = max(image.size)
        # each face whole, one file of each for both pages
        faces = [name for name in files if name.endswith(".woff")]
        assert len(faces) == 6 and all(len(files[face]) > 100_000 for face in faces)
        shown = pictures[0].split("/notes/", 1)[1]
        for page in ("first.html", "second.html"):
            assert f'src="{shown}"' in _page(files, "Port", page)
    assert sides == {"screen": libraryexport.SCREEN_SIDE, "full": html_engine.PICTURE_SIDE}


def test_the_search_reads_each_page_s_own_words_and_not_the_bar(shelved):
    _, files, _, _ = _export(shelved["case"], shelved["record"], shelved["title"])
    script = files["For the lawyer/notes/assets/search.js"].decode("utf-8")
    assert script.startswith("window.azLibrarySearch=") and script.endswith(";\n")
    index = json.loads(script[len("window.azLibrarySearch="):-2])
    assert [(page["h"], page["t"], page["w"]) for page in index] == [
        ("notes/ambush-on-the-road.html", "Ambush on the road", "Leads"),
        ("notes/bridge.html", "Bridge", "Leads"),
        ("notes/cote-d-ivoire-resume.html", "Côte d'Ivoire — résumé", "Leads › Background"),
    ]
    assert "Plain words about Abidjan." in index[2]["x"]
    assert not any("Search the library" in page["x"] or "Previous" in page["x"] for page in index)


def test_a_large_library_gives_each_page_a_share_of_the_search(shelved, monkeypatch):
    monkeypatch.setattr(libraryexport, "MAX_SEARCH_TOTAL", 300)
    monkeypatch.setattr(libraryexport, "MIN_SEARCH_CHARS", 40)
    _, files, _, _ = _export(shelved["case"], shelved["record"], shelved["title"])
    script = files["For the lawyer/notes/assets/search.js"].decode("utf-8")
    index = json.loads(script[len("window.azLibrarySearch="):-2])
    assert all(len(page["x"]) <= 100 for page in index) and all(page["x"] for page in index)


def test_names_hold_on_every_system():
    taken: set[str] = set()
    assert libraryexport.page_name("Côte d'Ivoire — résumé", taken) == "cote-d-ivoire-resume.html"
    assert libraryexport.page_name("Côte d'Ivoire: résumé!", taken) == "cote-d-ivoire-resume-2.html"
    assert libraryexport.page_name("CON", taken) == "note-con.html"
    assert libraryexport.page_name("سد النهضة", taken) == "note.html"
    assert libraryexport.page_name("Ш" * 3, taken) == "note-2.html"
    assert len(libraryexport.page_name("word " * 40, taken)) <= libraryexport.MAX_PAGE_NAME + len(".html")
    assert libraryexport.folder_name('Who: "pays"? / A <case>') == "Who_ _pays_ _ A _case_"
    assert libraryexport.folder_name("aux") == "_aux"
    from datetime import datetime
    named = libraryexport.zip_name("x" * 300, "public", datetime(2026, 12, 20, 10, 0))
    assert named.endswith(" - public - 2026-12-20.zip") and len(named) + len(" (999)") <= 90


def test_a_zip_flags_its_names_as_utf8_and_stores_what_is_packed_already(tmp_workspace):
    case = Case.create("Names")
    photo = _picture(case, "Photo", (800, 600))
    note = case.create_note("Résumé", "", f"[[media:{photo}|A photo]]\n")["id"]
    record, title = _library(case, [_shelf("s1", "Tout", notes=[note])], title="Bibliothèque d'été")
    chosen = libraryexport.Options()
    made = libraryexport.plan(case, record, title, chosen)
    stream = io.BytesIO()
    libraryexport.export(case, made, chosen, stream, earlier=lambda _: [])
    with zipfile.ZipFile(stream) as archive:
        infos = archive.infolist()
    assert all(info.filename.startswith("Bibliothèque d'été/") and info.flag_bits & 0x800 for info in infos)
    kinds = {Path(info.filename).suffix: info.compress_type for info in infos}
    assert kinds[".jpg"] == zipfile.ZIP_STORED and kinds[".html"] == zipfile.ZIP_DEFLATED


# -- the check ------------------------------------------------------------------------------------


def test_the_check_weighs_the_zip_for_each_picture_choice_and_names_the_diagrams_to_draw(tmp_workspace):
    case = Case.create("Check")
    big = _picture(case, "Wide view of the port", (3200, 2000))
    first = case.create_note("First", "", f"[[media:{big}|The port]]\n\n```mermaid\n{DIAGRAM}```\n\n"
                                          "> [!internal]\n> Not for them.\n")["id"]
    second = case.create_note("Second", "", "Exactly 12 trucks.\n")["id"]
    record, title = _library(case, [_shelf("s1", "All", notes=[first, second])], title="Port")
    chosen = libraryexport.Options(edition="public")
    made = libraryexport.plan(case, record, title, chosen)
    said = libraryexport.check(case, made, chosen, earlier=lambda _: [])
    assert said["pages"] == 2 and said["appendix"] == 0 and said["left_out"] == 0 and said["internal"] == 1
    assert said["pictures"]["count"] == 1 and said["pictures"]["screen"] < said["pictures"]["full"]
    assert said["zip_bytes"]["screen"] < said["zip_bytes"]["full"]
    assert said["diagrams"] == [{"key": md.diagram_key(DIAGRAM), "source": DIAGRAM}]
    kinds = {note["title"]: [warning["kind"] for warning in note["warnings"]] for note in said["warnings"]["notes"]}
    assert md.LEFT_OUT in kinds["First"] and md.COUNT in kinds["Second"]
    assert said["warnings"]["total"] == sum(len(kind) for kind in kinds.values())
    # the weight it said is the zip's, at each picture size
    for choice in ("full", "screen"):
        pictured = libraryexport.Options(edition="public", pictures=choice,
                                         diagrams={md.diagram_key(DIAGRAM): DIAGRAM_SVG})
        stream = io.BytesIO()
        libraryexport.export(case, libraryexport.plan(case, record, title, pictured), pictured, stream,
                             earlier=lambda _: [])
        # exact but for the diagram drawn; the screen size estimated from the full one
        margin = 0.05 if choice == "full" else 0.25
        assert abs(len(stream.getvalue()) - said["zip_bytes"][choice]) < margin * said["zip_bytes"][choice], choice
    drawn = _page(_members(stream), "Port", "first.html")
    assert 'id="az-diagram-1"' in drawn and "alert(1)" not in drawn


def _members(stream: io.BytesIO) -> dict[str, bytes]:
    with zipfile.ZipFile(stream) as archive:
        return {info.filename: archive.read(info) for info in archive.infolist()}


def test_an_export_stops_between_two_pages_and_leaves_no_file(shelved, tmp_path):
    case, record, title = shelved["case"], shelved["record"], shelved["title"]
    chosen = libraryexport.Options()
    made = libraryexport.plan(case, record, title, chosen)
    asked = []

    def stopping() -> bool:
        asked.append(1)
        return len(asked) > 1

    def fill(stream):
        return libraryexport.export(case, made, chosen, stream, earlier=lambda _: [], stopping=stopping)[0]

    with pytest.raises(libraryexport.Stopped):
        exportdir.write_stream(tmp_path, fill)
    assert list(tmp_path.iterdir()) == []


# -- writing it out --------------------------------------------------------------------------------


def test_a_stream_takes_its_name_once_whole_and_a_new_one_each_time(tmp_path):
    def fill(stream):
        # written beside its name, which nothing holds until it is whole
        assert [path.name for path in tmp_path.iterdir() if path.name.endswith(exportdir.PART_SUFFIX)]
        stream.write(b"zip bytes")
        return "Library - 2026-12-20.zip"

    first = exportdir.write_stream(tmp_path, fill)
    second = exportdir.write_stream(tmp_path, fill)
    assert first.name == "Library - 2026-12-20.zip" and second.name == "Library - 2026-12-20 (2).zip"
    assert first.read_bytes() == b"zip bytes" and sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [first.name, second.name])

    def failing(stream):
        stream.write(b"half")
        raise OSError(28, "No space left on device")

    with pytest.raises(exportdir.ExportDirError, match="could not write"):
        exportdir.write_stream(tmp_path, failing)
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([first.name, second.name])


# -- the routes ------------------------------------------------------------------------------------


def _followed(client, path: str, job: dict, wait: float = 60.0) -> dict:
    assert job["status"] == "running", job
    end = time.monotonic() + wait
    while True:
        state = client.get(f"{path}/{job['id']}")
        assert state.status_code == 200, state.text
        said = state.json()
        if said["status"] != "running":
            return said
        assert time.monotonic() < end, said
        time.sleep(0.05)


@pytest.fixture()
def routed(client):
    cid = make_case(client, "Routes")
    ambush = make_note(client, cid, title="Ambush", content=f"The junction.\n\n```mermaid\n{DIAGRAM}```\n",
                       folder="Leads")
    method = make_note(client, cid, title="Method", content=f"See [[entity:{ambush['id']}|the ambush]].\n")
    bridge = make_note(client, cid, title="Bridge",
                       content=f"See [[entity:{method['id']}|the method]].\n\n> [!internal]\n> {SECRET}.\n",
                       folder="Leads")
    made = client.post(f"/api/cases/{cid}/libraries", json={
        "title": "Team library", "edition": "public",
        "shelves": [{"id": "s1", "name": "Leads", "follows": "Leads"}]})
    assert made.status_code == 200, made.text
    return {"cid": cid, "library": made.json()["id"], "ambush": ambush["id"], "bridge": bridge["id"]}


def test_the_routes_check_then_write_the_zip_into_the_notes_folder(client, routed):
    cid, library = routed["cid"], routed["library"]
    path = f"/api/cases/{cid}/libraries/{library}/export"
    started = client.post(f"{path}/check", json={"outside": "annex"}).json()
    assert started["what"] == "check"
    checked = _followed(client, path, started)
    assert checked["status"] == "done" and checked["what"] == "check", checked
    # the library's own edition when none is asked
    assert checked["edition"] == "public" and checked["pages"] == 2 and checked["appendix"] == 1
    assert [note["title"] for note in checked["appendix_notes"]] == ["Method"]
    assert checked["progress"] == {"done": 3, "total": 3, "stage": "Writing the cover"}
    assert [diagram["key"] for diagram in checked["diagrams"]] == [md.diagram_key(DIAGRAM)]
    assert checked["diagrams_more"] == 0
    drawn = {checked["diagrams"][0]["key"]: DIAGRAM_SVG}
    started = client.post(path, json={"outside": "annex", "pictures": "full", "diagrams": drawn}).json()
    written = _followed(client, path, started)
    assert written["status"] == "done" and written["what"] == "export", written
    assert written["folder"] == "exports" and written["pages"] == 2 and written["appendix"] == 1
    assert written["left_out"] == 0 and written["edition"] == "public"
    assert re.fullmatch(r"Team library - public - \d{4}-\d{2}-\d{2}\.zip", written["file"])
    zipped = Path(written["path"]) / written["file"]
    assert zipped.stat().st_size == written["bytes"]
    assert Path(written["path"]) == layout.subdir(Case.open(cid).path, "exports")
    with zipfile.ZipFile(zipped) as archive:
        page = archive.read("Team library/notes/ambush.html").decode("utf-8")
        assert 'id="az-diagram-1"' in page and SECRET not in archive.read("Team library/notes/bridge.html").decode()
    # nothing written in the case: no edition on any note
    for note in (routed["ambush"], routed["bridge"]):
        assert client.get(f"/api/cases/{cid}/notes/{note}/editions").json()["editions"] == []
    # a second export is a new file
    again = _followed(client, path, client.post(path, json={}).json())
    assert again["file"] != written["file"] and (Path(again["path"]) / written["file"]).is_file()


def test_the_routes_answer_for_their_own_library_and_refuse_what_they_cannot_take(client, routed):
    cid, library = routed["cid"], routed["library"]
    path = f"/api/cases/{cid}/libraries/{library}/export"
    assert client.post(f"/api/cases/{cid}/libraries/{routed['ambush']}/export/check", json={}).status_code == 404
    assert client.post(path, json={"outside": "all"}).status_code == 422
    assert client.post(path, json={"diagrams": {"bad key!": "<svg/>"}}).status_code == 422
    too_many = {f"k{number}": "<svg/>" for number in range(201)}
    assert client.post(path, json={"diagrams": too_many}).status_code == 422
    # another heavy job holds the gate: wait for it
    with jobs.heavy("a road sweep"):
        refused = client.post(f"{path}/check", json={})
    assert refused.status_code == 409 and "road sweep" in refused.json()["detail"]
    job = client.post(f"{path}/check", json={}).json()
    _followed(client, path, job)
    other = client.post(f"/api/cases/{cid}/libraries", json={"title": "Other"}).json()["id"]
    assert client.get(f"/api/cases/{cid}/libraries/{other}/export/{job['id']}").status_code == 404
    assert client.get(f"{path}/0123456789ab").status_code == 404
    assert client.get(f"{path}/check").status_code == 422


def test_a_stopped_export_says_so_and_leaves_no_file(client, routed, monkeypatch):
    cid, library = routed["cid"], routed["library"]
    path = f"/api/cases/{cid}/libraries/{library}/export"
    held = threading.Event()
    render = html_engine.render

    def slow(*args, **kwargs):
        held.wait(10)
        return render(*args, **kwargs)

    monkeypatch.setattr(html_engine, "render", slow)
    job = client.post(path, json={}).json()
    stopped = client.post(f"{path}/{job['id']}/cancel")
    assert stopped.status_code == 200 and stopped.json()["what"] == "export"
    held.set()
    said = _followed(client, path, {**job, "status": "running"})
    assert said["status"] == "cancelled", said
    exports = layout.subdir(Case.open(cid).path, "exports")
    assert not exports.is_dir() or not list(exports.iterdir())


def test_the_export_body_is_bounded_and_says_nothing_to_the_tabs():
    scope = {"type": "http", "method": "POST", "path": "/api/cases/c1/libraries/l1/export"}
    assert BulkBodyLimit._limit(scope) is not None
    for tail in (["export"], ["export", "check"], ["export", "0123456789ab", "cancel"]):
        assert ProgramWrites.only_reads("POST", ["api", "cases", "c1", "libraries", "l1", *tail])


# -- from the disk, in real browsers -------------------------------------------------------------------


NODE = shutil.which("node")
PLAYWRIGHT = ROOT / "frontend" / "node_modules" / "playwright"


@pytest.mark.skipif(os.environ.get("AZIMUT_BROWSER_TESTS") != "1" or NODE is None or not PLAYWRIGHT.is_dir(),
                    reason="opens real browsers: AZIMUT_BROWSER_TESTS=1, with the frontend's Playwright installed")
def test_an_export_opens_from_the_disk_in_firefox_and_chromium(tmp_workspace, tmp_path):
    """The proof that the layout reads from the disk: an export of the ambush register, unzipped and
    opened by file address in Firefox, set as a stock one is, and in Chromium (`library_disk.mjs`)."""
    case = Case.create("Disk")
    made = ambush_case(case)
    ambush = case.create_note("Ambush on the Wadi Sahm road", "Leads", ambush_note(made))["id"]
    notelook.save(case, ambush, notelook.NoteLook(style="report", toc=True, numbered=True))
    bridge = case.create_note("Second lead: the bridge", "Leads",
                              f"The bridge, near [[entity:{ambush}|the ambush]].\n")["id"]
    plain = case.create_note("Côte d'Ivoire — résumé", "", "Plain words about **Abidjan**.\n")["id"]
    record, title = _library(case, [_shelf("s1", "Leads", follows="Leads", shelves=[
        _shelf("s2", "Background", notes=[plain])])])
    chosen = libraryexport.Options(edition="public", diagrams={md.diagram_key(DIAGRAM): DIAGRAM_SVG})
    plan = libraryexport.plan(case, record, title, chosen)
    stream = io.BytesIO()
    libraryexport.export(case, plan, chosen, stream, earlier=lambda _: [])
    with zipfile.ZipFile(stream) as archive:
        archive.extractall(tmp_path)
    assert bridge
    spec = {
        "root": str(tmp_path / "For the lawyer"), "title": "For the lawyer", "pages": 3,
        "search": {"query": "abidjan", "page": "notes/cote-d-ivoire-resume.html"},
        "pictures": "notes/ambush-on-the-wadi-sahm-road.html",
        "mention": {"from": "notes/second-lead-the-bridge.html", "href": "ambush-on-the-wadi-sahm-road.html",
                    "to": "notes/ambush-on-the-wadi-sahm-road.html"},
        "next": {"from": "notes/ambush-on-the-wadi-sahm-road.html", "to": "notes/second-lead-the-bridge.html"},
    }
    (tmp_path / "spec.json").write_text(json.dumps(spec), encoding="utf-8")
    ran = subprocess.run([NODE, str(ROOT / "tests" / "library_disk.mjs"), str(tmp_path / "spec.json"),
                          "firefox", "chromium"], capture_output=True, text=True, timeout=300)
    results = [json.loads(line) for line in ran.stdout.splitlines() if line.startswith("{")]
    assert ran.returncode == 0 and [one["browser"] for one in results] == ["firefox", "chromium"], (
        ran.stdout + ran.stderr)
    assert all(one["ok"] and one["pictures"] >= 10 for one in results), results


def test_the_case_notes_on_a_shelf_go_out_as_a_page_of_their_own(tmp_workspace):
    case = Case.create("Case notes out")
    case.write_notes("# Running notes\n\nThe day's leads.\n")
    lead = case.create_note("Lead", "", "# Lead\n\nA safe in Belgium.\n")
    record, title = _library(case, [_shelf("top", "Top", notes=["case", lead["id"]])])
    _, files, made, _ = _export(case, record, title)
    assert [(entry.note_id, entry.title) for entry in made.entries] == [("case", "Case notes"), (lead["id"], "Lead")]
    page = _page(files, "For the lawyer", made.entries[0].href.split("/", 1)[1])
    assert "leads." in page and "Case notes" in page
