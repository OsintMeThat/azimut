"""Libraries: the analyst's own orders to read a case's notes in, kept, listed, saved whole,
trashed, carried in a bundle, and read by the delete preview (`engine/libraries.py`)."""

from __future__ import annotations

import json

import pytest

from azimut import layout
from azimut.engine import bundles, libraries, notetext
from azimut.workspace import Case


def _case(client, name="Library") -> str:
    return client.post("/api/cases", json={"name": name}).json()["id"]


def _note(client, cid, title, folder="", content="") -> str:
    made = client.post(f"/api/cases/{cid}/notes", json={"title": title, "folder": folder, "content": content})
    assert made.status_code == 200, made.text
    return made.json()["id"]


def _library(client, cid, **over) -> dict:
    body = {"title": "For the team", "shelves": [], **over}
    made = client.post(f"/api/cases/{cid}/libraries", json=body)
    assert made.status_code == 200, made.text
    return made.json()


def test_a_library_is_kept_listed_and_saved_again_whole(client):
    cid = _case(client)
    first = _note(client, cid, "Synthesis")
    second = _note(client, cid, "Identity", folder="Sheets")
    made = _library(client, cid, description="  What the   team reads first. ", shelves=[
        {"id": "start", "name": "Start  here", "notes": [first, first]},
        {"id": "sheets", "name": "Sheets", "colour": "#3FB6A8", "follows": "Sheets/", "shelves": [
            {"id": "inner", "name": "Inside", "notes": [second]},
        ]},
    ])
    assert made["title"] == "For the team"
    assert made["description"] == "What the team reads first."
    assert made["edition"] == "internal"
    # once each, names said with one space, colours lowered, a folder without its slashes
    assert made["shelves"][0] == {"id": "start", "name": "Start here", "colour": libraries.DEFAULT_COLOUR,
                                  "follows": None, "notes": [first], "hidden": [], "shelves": []}
    assert made["shelves"][1]["colour"] == "#3fb6a8" and made["shelves"][1]["follows"] == "Sheets"
    assert made["shelves"][1]["shelves"][0]["notes"] == [second]

    listed = client.get(f"/api/cases/{cid}/libraries").json()["items"]
    assert [item["id"] for item in listed] == [made["id"]]

    again = client.put(f"/api/cases/{cid}/libraries/{made['id']}", json={
        "title": "For the lawyer", "edition": "public", "left_out": [second],
        "shelves": [{"id": "facts", "name": "Facts", "notes": [second, first]}],
    })
    assert again.status_code == 200, again.text
    kept = again.json()
    assert kept["id"] == made["id"] and kept["created_at"] == made["created_at"]
    assert kept["title"] == "For the lawyer" and kept["edition"] == "public" and kept["left_out"] == [second]
    assert kept["shelves"][0]["notes"] == [second, first]
    # the title is the entity's label, and the record stays where it was
    case = Case.open(cid)
    entity = case.get_entity(made["id"])
    assert entity["type"] == libraries.TYPE and entity["label"] == "For the lawyer"
    rel = entity["attrs"]["spec"]
    assert rel.startswith(f"{layout.LIBRARIES_DIR}/library-")
    assert json.loads(case.resolve_inside(rel).read_text(encoding="utf-8"))["title"] == "For the lawyer"


def test_a_library_renamed_from_details_shows_its_new_name(client):
    cid = _case(client)
    made = _library(client, cid)
    Case.open(cid).update_entity(made["id"], {"label": "Team reading"})
    assert client.get(f"/api/cases/{cid}/libraries").json()["items"][0]["title"] == "Team reading"


def test_the_most_recently_saved_library_comes_first(client, monkeypatch):
    ticks = iter(range(10, 60))
    monkeypatch.setattr(libraries, "now", lambda: f"2026-12-20T10:00:{next(ticks):02d}Z")
    cid = _case(client)
    first = _library(client, cid, title="One")
    second = _library(client, cid, title="Two")
    assert [item["id"] for item in client.get(f"/api/cases/{cid}/libraries").json()["items"]] == [second["id"], first["id"]]
    client.put(f"/api/cases/{cid}/libraries/{first['id']}", json={"title": "One", "shelves": []})
    assert [item["id"] for item in client.get(f"/api/cases/{cid}/libraries").json()["items"]] == [first["id"], second["id"]]


@pytest.mark.parametrize("body", [
    {"title": ""},
    {"title": "x" * (libraries.MAX_TITLE + 1)},
    {"title": "Bad edition", "edition": "draft"},
    {"title": "Bad colour", "shelves": [{"id": "a", "name": "A", "colour": "amber"}]},
    {"title": "Bad id", "shelves": [{"id": "a b", "name": "A"}]},
    {"title": "Bad note", "shelves": [{"id": "a", "name": "A", "notes": ["../notes/x"]}]},
    {"title": "Twice", "shelves": [{"id": "a", "name": "A"}, {"id": "a", "name": "B"}]},
    {"title": "Unnamed", "shelves": [{"id": "a", "name": ""}]},
])
def test_a_library_out_of_bounds_is_refused(client, body):
    cid = _case(client)
    refused = client.post(f"/api/cases/{cid}/libraries", json=body)
    assert refused.status_code == 422, refused.text
    assert client.get(f"/api/cases/{cid}/libraries").json()["items"] == []


def test_shelves_nest_only_so_deep_and_only_so_many(client):
    cid = _case(client)
    deep: dict = {"id": "d0", "name": "0"}
    for level in range(1, libraries.MAX_DEPTH + 1):
        deep = {"id": f"d{level}", "name": str(level), "shelves": [deep]}
    assert client.post(f"/api/cases/{cid}/libraries", json={"title": "Deep", "shelves": [deep]}).status_code == 422
    many = [{"id": f"s{index}", "name": str(index)} for index in range(libraries.MAX_SHELVES + 1)]
    assert client.post(f"/api/cases/{cid}/libraries", json={"title": "Many", "shelves": many}).status_code == 422
    refs = [{"id": "a", "name": "A", "notes": [f"e_{index:010x}" for index in range(libraries.MAX_NOTE_REFS + 1)]}]
    assert client.post(f"/api/cases/{cid}/libraries", json={"title": "Refs", "shelves": refs}).status_code == 422


def test_saving_an_unknown_library_is_refused(client):
    cid = _case(client)
    note = _note(client, cid, "Not a library")
    for ident in ("e_missing", note):
        refused = client.put(f"/api/cases/{cid}/libraries/{ident}", json={"title": "Ghost", "shelves": []})
        assert refused.status_code == 404, refused.text
        assert client.delete(f"/api/cases/{cid}/libraries/{ident}").status_code == 404


def test_a_library_goes_to_the_trash_and_comes_back_and_its_notes_stay(client):
    cid = _case(client)
    note = _note(client, cid, "Synthesis")
    made = _library(client, cid, shelves=[{"id": "start", "name": "Start", "notes": [note]}])
    gone = client.delete(f"/api/cases/{cid}/libraries/{made['id']}")
    assert gone.status_code == 200, gone.text
    assert client.get(f"/api/cases/{cid}/libraries").json()["items"] == []
    assert client.get(f"/api/cases/{cid}/notes/{note}").status_code == 200
    [group] = client.get(f"/api/cases/{cid}/trash").json()["groups"]
    restored = client.post(f"/api/cases/{cid}/trash/{group['id']}/restore")
    assert restored.status_code == 200, restored.text
    [back] = client.get(f"/api/cases/{cid}/libraries").json()["items"]
    assert back["id"] == made["id"] and back["shelves"][0]["notes"] == [note]


def test_deleting_a_note_says_which_library_shelves_it_and_still_deletes(client):
    cid = _case(client)
    note = _note(client, cid, "Synthesis", folder="Sheets")
    followed = _note(client, cid, "Identity", folder="Sheets")
    _library(client, cid, title="For the team", shelves=[
        {"id": "start", "name": "Start", "notes": [note]},
        {"id": "sheets", "name": "Sheets", "follows": "Sheets"},
    ])
    impact = client.post(f"/api/cases/{cid}/delete-impact", json={"ids": [note]}).json()
    assert {row["label"]: row["how"] for row in impact["touched"]} == {"For the team": ["shelves it in For the team"]}
    # a note standing on a shelf only because of its folder is not a use of it
    assert client.post(f"/api/cases/{cid}/delete-impact", json={"ids": [followed]}).json()["touched"] == []
    # the library keeps the id, which shows nothing until the note comes back
    assert client.delete(f"/api/cases/{cid}/entities/{note}").status_code == 200
    assert client.get(f"/api/cases/{cid}/libraries").json()["items"][0]["shelves"][0]["notes"] == [note]


def test_a_library_travels_in_the_case_s_bundle(client):
    cid = _case(client, "Carried library")
    note = _note(client, cid, "Synthesis")
    made = _library(client, cid, shelves=[{"id": "start", "name": "Start", "notes": [note]}])
    exported = bundles.export_case(Case.open(cid))
    landed = bundles.import_into(Case.create(bundles.imported_name(cid)), exported)["case_id"]
    [carried] = client.get(f"/api/cases/{landed}/libraries").json()["items"]
    assert carried["title"] == made["title"] and carried["created_at"] == made["created_at"]
    assert carried["shelves"][0]["notes"] == [note]
    assert client.get(f"/api/cases/{landed}/notes/{note}").status_code == 200


def test_a_record_that_is_not_a_library_reads_as_none(client):
    cid = _case(client)
    case = Case.open(cid)
    folder = case.subdir(layout.LIBRARIES_DIR)
    (folder / "library-0000000000.json").write_text('{"azimut_library": 99}', encoding="utf-8")
    (folder / "library-0000000001.json").write_text("not json", encoding="utf-8")
    assert libraries.read(case, layout.library_rel("library-0000000000")) is None
    assert libraries.read(case, layout.library_rel("library-0000000001")) is None
    assert libraries.read(case, "../outside.json") is None


def test_the_reading_order_reads_shelves_then_their_folder_then_the_shelves_inside(client):
    cid = _case(client)
    case = Case.open(cid)
    a, b, c, d = (_note(client, cid, title, folder="Sheets") for title in ("A", "B", "C", "D"))
    lead = _note(client, cid, "Lead")
    record = {"shelves": [
        {"id": "s1", "name": "Sheets", "follows": "Sheets", "notes": [c], "hidden": [b], "shelves": [
            {"id": "s2", "name": "Leads", "notes": [lead, a]},
        ]},
    ]}
    folders = {"Sheets": [a, b, c, d]}
    # its own note first, then the folder's less the one hidden, then the shelf inside, each note once
    assert libraries.reading_order(case, record, folders) == [(c, "s1"), (a, "s1"), (d, "s1"), (lead, "s2")]
    assert list(libraries.shelved(record)) == [c, lead, a]


def test_the_notes_index_says_when_each_note_was_filed_its_headings_and_what_it_cites(client):
    cid = _case(client)
    cited = _note(client, cid, "Identity")
    text = f"# Synthesis\n\nSee [[entity:{cited}|the identity]].\n\n## The flight\n\n```\n# not a heading\n```\n\n### Day one\n"
    note = _note(client, cid, "Synthesis", content=text)
    rows = {row["id"]: row for row in client.get(f"/api/cases/{cid}/notes/index").json()["items"]}
    row = rows[note]
    assert row["created_at"] and row["created_at"] == Case.open(cid).get_entity(note)["provenance"]["at"]
    assert [(item["level"], item["text"]) for item in row["headings"]] == [(1, "Synthesis"), (2, "The flight"), (3, "Day one")]
    assert row["cites"] == [cited]
    assert rows["case"]["created_at"] is None
    assert row["cover"] == ""


def test_the_notes_index_gives_a_note_the_small_picture_of_its_first_picture(client):
    import io

    from PIL import Image

    cid = _case(client)
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (90, 110, 130)).save(buf, "PNG")
    upload = client.post(f"/api/cases/{cid}/media/upload", files={"file": ("street.png", io.BytesIO(buf.getvalue()), "image/png")})
    assert upload.status_code == 200, upload.text
    item = upload.json()["item"]
    media_id = Case.open(cid).find_entity(attr="path", value=item["path"])["id"]
    note = _note(client, cid, "Street", content=f"# Street\n\n[[media:e_missing|gone]]\n\n[[media:{media_id}|street]]\n")
    from jobwait import WAIT

    from azimut.engine import workqueue

    assert workqueue.wait_until_idle(timeout=WAIT)
    row = next(row for row in client.get(f"/api/cases/{cid}/notes/index").json()["items"] if row["id"] == note)
    assert row["cover"].startswith("media/") and row["cover"].endswith(".jpg")


def test_headings_are_said_as_read_and_bounded():
    text = "# A **bold** [[entity:e_1|name]]\n" + "".join(f"## H{index}\n" for index in range(notetext.MAX_HEADINGS + 5))
    found = notetext.headings(text)
    assert found[0] == {"level": 1, "line": 0, "text": "A bold name"}
    assert len(found) == notetext.MAX_HEADINGS
    assert notetext.headings("#### Too deep\n#nospace\n") == []


def test_titles_order_as_the_notebook_orders_them():
    titles = ["10. Pêche", "9. Vins", "02. Qui est qui", "Écarts", "ecarts B", "1. Identité"]
    assert sorted(titles, key=libraries.title_key) == ["1. Identité", "02. Qui est qui", "9. Vins", "10. Pêche", "Écarts", "ecarts B"]
    # punctuation left out, as the Notebook leaves it, so both read one order
    assert sorted(["Note", "« Laci » et « Laci bácsi »", "Écarts"], key=libraries.title_key) == ["Écarts", "« Laci » et « Laci bácsi »", "Note"]
    assert libraries.title_key("« Le port », 2 ") == ((1, "le port "), (0, 1, "2"))
    # a number too long for a JavaScript one still orders exactly, and only 0-9 is a number,
    # as in the browser (`frontend/src/lib/notes/libraries.test.js` reads the same titles)
    long = ["Call 12345678901234567891", "Call 012345678901234567890", "Call 9", "Page ٣", "Page 3"]
    assert sorted(long, key=libraries.title_key) == [
        "Call 9", "Call 012345678901234567890", "Call 12345678901234567891", "Page 3", "Page ٣",
    ]


def test_a_page_read_in_the_app_links_the_notes_it_cites_and_only_when_asked(client):
    cid = _case(client)
    cited = _note(client, cid, "Identity")
    text = f"# Lead\n\nSee [[entity:{cited}|the identity sheet]].\n"
    note = _note(client, cid, "Lead", content=text)
    asked = {"note": note, "title": "Lead", "text": text, "look": None, "diagrams": {}, "edition": "internal"}
    plain = client.post(f"/api/cases/{cid}/notes/html/preview", json=asked)
    assert plain.status_code == 200, plain.text
    assert "#azimut-note=" not in plain.text
    linked = client.post(f"/api/cases/{cid}/notes/html/preview", json={**asked, "note_links": True})
    assert f'href="#azimut-note={cited}"' in linked.text
    assert "the identity sheet</a>" in linked.text


def test_a_library_read_saves_back_unchanged_and_a_stale_revision_is_refused(client):
    cid = _case(client)
    note = _note(client, cid, "Synthesis", folder="Sheets")
    made = _library(client, cid, description="For the team.", shelves=[
        {"id": "s1", "name": "Start", "notes": [note], "shelves": [{"id": "s2", "name": "Inside", "follows": "Sheets"}]},
    ])
    assert made["revision"] == 1
    [read] = client.get(f"/api/cases/{cid}/libraries").json()["items"]
    # what the list gives is what a save takes: nothing on it is computed
    back = client.put(f"/api/cases/{cid}/libraries/{read['id']}", json=read)
    assert back.status_code == 200, back.text
    same = {key: value for key, value in back.json().items() if key not in ("updated_at", "revision")}
    assert same == {key: value for key, value in read.items() if key not in ("updated_at", "revision")}
    assert back.json()["revision"] == 2
    # a save naming the revision read goes through once, then is refused, the library kept
    assert client.put(f"/api/cases/{cid}/libraries/{read['id']}", json={**read, "revision": 2}).status_code == 200
    stale = client.put(f"/api/cases/{cid}/libraries/{read['id']}", json={**read, "title": "Over", "revision": 2})
    assert stale.status_code == 409, stale.text
    assert client.get(f"/api/cases/{cid}/libraries").json()["items"][0]["title"] == read["title"]


def test_a_library_made_by_a_program_goes_to_the_trash_through_the_entities_delete(client):
    cid = _case(client)
    made = _library(client, cid, title="Made by a program")
    gone = client.post(f"/api/cases/{cid}/entities/delete", json={"ids": [made["id"]]})
    assert gone.status_code == 200, gone.text
    assert client.get(f"/api/cases/{cid}/libraries").json()["items"] == []
    [group] = client.get(f"/api/cases/{cid}/trash").json()["groups"]
    assert client.post(f"/api/cases/{cid}/trash/{group['id']}/restore").status_code == 200
    assert [item["title"] for item in client.get(f"/api/cases/{cid}/libraries").json()["items"]] == ["Made by a program"]


def test_the_case_notes_stand_on_a_shelf_and_are_read_in_order(client):
    cid = _case(client)
    client.put(f"/api/cases/{cid}/notes", json={"text": "# Running notes\n"})
    note = _note(client, cid, "Synthesis")
    record = {"shelves": [{"id": "top", "name": "Top", "notes": ["case", note]}]}
    assert libraries.reading_order(Case.open(cid), record, {}) == [("case", "top"), (note, "top")]


def test_a_shelf_follows_its_folder_through_a_rename_and_keeps_its_notes_when_it_goes(client):
    cid = _case(client)
    b, a, taken = (_note(client, cid, title, folder="Sheets") for title in ("B", "A", "Taken off"))
    deep = _note(client, cid, "Deep", folder="Sheets/Ships")
    lead = _note(client, cid, "Lead")
    made = _library(client, cid, shelves=[
        {"id": "s1", "name": "Sheets", "follows": "Sheets", "notes": [lead], "hidden": [taken], "shelves": [
            {"id": "s2", "name": "Ships", "follows": "Sheets/Ships"},
        ]},
        {"id": "s3", "name": "Alike", "follows": "Sheets of 2020"},
    ])
    other = _library(client, cid, title="Untouched", shelves=[{"id": "o1", "name": "Hand", "notes": [a]}])

    def shelves():
        items = {item["id"]: item for item in client.get(f"/api/cases/{cid}/libraries").json()["items"]}
        assert items[other["id"]]["revision"] == other["revision"]  # a library it does not touch is not written
        one, two = items[made["id"]]["shelves"]
        return items[made["id"]]["revision"], one, one["shelves"][0], two

    done = client.post(f"/api/cases/{cid}/folders/rename", json={"source": "Sheets", "target": "Files/People"})
    assert done.status_code == 200, done.text
    revision, sheets, ships, alike = shelves()
    assert revision == made["revision"] + 1
    assert (sheets["follows"], ships["follows"], alike["follows"]) == ("Files/People", "Files/People/Ships", "Sheets of 2020")
    assert sheets["notes"] == [lead] and sheets["hidden"] == [taken]

    assert client.delete(f"/api/cases/{cid}/folders", params={"name": "Files/People"}).status_code == 200
    revision, sheets, ships, alike = shelves()
    assert revision == made["revision"] + 2
    # its own note first, then the folder's by title, the one taken off still off
    assert (sheets["follows"], sheets["notes"], sheets["hidden"]) == (None, [lead, a, b], [])
    assert (ships["follows"], ships["notes"]) == (None, [deep])
    assert alike["follows"] == "Sheets of 2020"
