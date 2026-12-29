"""A case saved online and brought back (`engine/saves/`), over a folder.

One full case, holding what every tool files, goes to a place and comes back through the engine
the routes call. What is checked is the promise made to the analyst: everything travels but what
`scan.NOT_SAVED` names, nothing in the place can be read without the password, a later save sends
only what is new, and a save cut half way neither shows nor starts over.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from azimut import layout
from azimut.engine import workqueue
from azimut.engine.saves import (
    bringing, changes, format as fmt, history, keys, link, packing, runs, saving, scan, status,
)
from azimut.engine.saves.stores import STORED, FolderStore, Place
from azimut.workspace import Case

import fullcase

PASSWORD = "a harbour at dusk"


@pytest.fixture(autouse=True)
def quick_locks(monkeypatch):
    """The password's cost is a constant of the format; the suite pays a small one."""
    monkeypatch.setattr(fmt, "SCRYPT_LOG_N", 10)


@pytest.fixture()
def place(tmp_path) -> Place:
    folder = tmp_path / "Drive" / "Azimut cases"
    folder.mkdir(parents=True)
    return Place("folder", path=str(folder))


@pytest.fixture()
def small(client) -> Case:
    made = client.post("/api/cases", json={"name": "Saltmere"}).json()["id"]
    client.post(f"/api/cases/{made}/media/upload", files={"file": ("quay.png", fullcase._png(), "image/png")})
    client.post(f"/api/cases/{made}/entities", json={"type": "place", "label": "Quay", "attrs": {"lat": 1.0, "lon": 2.0}})
    workqueue.wait_until_idle(timeout=60)
    return Case.open(made)


def run() -> runs.Run:
    return runs.Run(kind="save")


def save(case: Case, place: Place | None = None, password: str | None = None, by: str = "Kestrel") -> dict:
    return saving.save(case, run(), place=place, password=password, by=by)


def files_of(place: Place) -> dict[str, bytes]:
    return {path.relative_to(place.path).as_posix(): path.read_bytes()
            for path in Path(place.path).rglob("*") if path.is_file()}


def bring(place: Place, vault: str, password: str | None = PASSWORD, save_id: str | None = None, **more) -> Case:
    said = bringing.unlock(place, vault, password)
    made = bringing.bring(run(), vault, save_id or said["saves"][0]["id"], **more)
    workqueue.wait_until_idle(timeout=60)
    return Case.open(made["case_id"])


def travelled(case: Case) -> dict[str, str]:
    return {path: one.sha256 for path, one in scan.files(case).items()}


def rows(case: Case, table: str) -> list[tuple]:
    with closing(sqlite3.connect(case.db_path)) as conn:
        return sorted(conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr)


def test_everything_a_case_holds_comes_back_but_what_stays_here(client, place):
    """One case filled by every tool, saved and brought back: built once, since it is the slow part."""
    full = fullcase.build_full_case(client)
    case = Case.open(full.case_id)
    (case.path / "My scans").mkdir()
    (case.path / "My scans" / "list été.txt").write_text("mine", encoding="utf-8")
    old_release = case.tool_root / "comparisons"  # a folder this version has no name for
    old_release.mkdir()
    (old_release / "kept.json").write_text("{}", encoding="utf-8")
    (case.subdir("exports") / "sent.pdf").write_bytes(b"%PDF-1.4 sent")
    gone = client.post(f"/api/cases/{case.id}/entities", json={"type": "place", "label": "Deleted"}).json()
    assert client.delete(f"/api/cases/{case.id}/entities/{gone['id']}").status_code == 200
    assert (case.tool_root / layout.PLUGINS_DIR).is_dir() and rows(case, "trash")

    done = save(case, place, PASSWORD)
    assert done["files"] == done["expected"]
    assert not saving.unsaved(case, link.read(case)), "a save just made leaves nothing to save"
    tree, vault, before = link.base_tree(case, link.read(case)), link.read(case).vault, travelled(case)
    kept = {table: rows(case, table) for table in
            ("entities", "links", "folders", "graph_pins", "entity_images", "analysis_views", "temporal_items")}
    todos = case.read()["todos"]

    # what never leaves
    heads = {path.split("/")[1] for path in tree.files if path.startswith("azimut/")}
    assert not heads & {"exports", layout.TRASH_DIR, layout.PLUGINS_DIR}
    assert not [path for path in tree.files if f"/{layout.SAVES_DIR}/" in path or "media/.thumbs/" in path]

    # on another computer, where the case is not
    case.delete()
    copy = bring(place, vault)
    assert copy.read()["name"] == "Full case" and copy.read()["todos"] == todos
    assert travelled(copy) == before
    assert (copy.tool_root / "comparisons" / "kept.json").is_file()
    assert (copy.path / "My scans" / "list été.txt").read_text(encoding="utf-8") == "mine"
    for table, held in kept.items():
        assert rows(copy, table) == held, table
    assert not rows(copy, "trash") and not (copy.tool_root / layout.PLUGINS_DIR).exists()
    assert list((copy.tool_root / "exports").iterdir()) == []

    # and it goes on from there
    assert link.read(copy).base == bringing.unlock(place, vault, PASSWORD)["saves"][0]["id"]
    left = saving.unsaved(copy, link.read(copy))
    assert not left, left


def test_a_place_says_nothing_without_the_password(small, place):
    save(small, place, PASSWORD, by="Kestrel")
    held = files_of(place)
    names = [name.rsplit("/", 1)[-1] for name in held]
    assert sorted(name for name in names if not STORED.match(name)) == ["What these are.txt"]
    whole = b"".join(held.values())
    for word in (b"Saltmere", b"Quay", b"quay.png", b"Kestrel", PASSWORD.encode(), b"SQLite format"):
        assert word not in whole


def test_a_wrong_password_opens_nothing(small, place):
    save(small, place, PASSWORD)
    vault = link.read(small).vault
    with pytest.raises(fmt.WrongPassword):
        bringing.unlock(place, vault, "a harbour at dawn")
    assert bringing.unlock(place, vault, PASSWORD)["name"] == "Saltmere"


def test_a_password_typed_decomposed_opens_the_same_save(small, place):
    save(small, place, "Un été à Saltmere")
    assert bringing.unlock(place, link.read(small).vault, "Un e\u0301te\u0301 a\u0300 Saltmere")["name"] == "Saltmere"


def test_a_second_save_sends_only_what_is_new(client, small, place):
    first = save(small, place, PASSWORD)
    before = files_of(place)
    client.post(f"/api/cases/{small.id}/media/upload",
                files={"file": ("pier.png", fullcase._png((90, 70), (1, 2, 3)), "image/png")})
    workqueue.wait_until_idle(timeout=60)
    said = saving.unsaved(small, link.read(small)).said()
    assert said["count"] == 1 and said["entries"] == [{"type": "media", "added": 1, "changed": 0, "removed": 0}]

    big = small.path / "footage.bin"
    big.write_bytes(bytes(range(256)) * 20000)
    second = save(small)
    third_files = files_of(place)
    assert {name: third_files[name] for name in before} == before  # nothing already there is rewritten
    assert second["sent"] < first["size"] + big.stat().st_size + 200_000
    again = saving.unsaved(small, link.read(small))
    assert not again
    with pytest.raises(fmt.SaveError, match="everything is saved already"):
        save(small)


def test_each_kind_of_change_is_counted_once(client, small, place):
    save(small, place, PASSWORD)
    with closing(sqlite3.connect(small.db_path)) as conn:
        spot, media = ({"id": conn.execute("SELECT id FROM entities WHERE type = ?", (kind,)).fetchone()[0]}
                       for kind in ("place", "media"))
        assert spot and media
    small.update_entity(spot["id"], {"label": "North quay"})
    client.patch(f"/api/cases/{small.id}", json={"name": "Saltmere, March"})
    (small.path / "list.txt").write_text("a", encoding="utf-8")
    client.put(f"/api/cases/{small.id}/notes", json={"text": "# Notes\n\nThe quay is empty.\n"})
    now = saving.unsaved(small, link.read(small))
    assert now.things == {("place", spot["id"]): "changed", ("file", "list.txt"): "added",
                          ("note", "azimut/notes.md"): "changed"}
    assert now.other
    client.delete(f"/api/cases/{small.id}/entities/{media['id']}")
    now = saving.unsaved(small, link.read(small))
    assert now.things[("media", media["id"])] == "removed"


def test_a_video_is_not_counted_as_a_picture(client, small, place):
    save(small, place, PASSWORD)
    client.post(f"/api/cases/{small.id}/media/upload",
                files={"file": ("pier.png", fullcase._png((90, 70), (1, 2, 3)), "image/png")})
    workqueue.wait_until_idle(timeout=60)
    with closing(sqlite3.connect(small.db_path)) as conn:
        kinds = [row[0] for row in conn.execute("SELECT kind FROM media_items")]
        conn.execute("UPDATE media_items SET kind = 'video' WHERE filename LIKE 'pier%'")
        conn.commit()
    assert set(kinds) == {"image"}
    assert changes.contents(small.db_path)["video"] == 1 and changes.contents(small.db_path)["media"] == len(kinds) - 1
    assert saving.unsaved(small, link.read(small)).said()["entries"][0] == {
        "type": "video", "added": 1, "changed": 0, "removed": 0}

    # added in one save and changed in a later one, it is one thing under one name in both
    added = save(small)["save"]
    with closing(sqlite3.connect(small.db_path)) as conn:
        film = conn.execute("SELECT entity_id FROM media_items WHERE kind = 'video'").fetchone()[0]
    small.update_entity(film, {"label": "The pier at noon"})
    changed = save(small)["save"]
    bringing.unlock(place, link.read(small).vault, None)
    records = bringing.opened(link.read(small).vault).records
    things = [records[one].data["things"] for one in (added, changed)]
    assert ["video", film, "added"] in things[0] and ["video", film, "changed"] in things[1]
    assert {key: how for key, how in changes.merged(things).things.items() if key[1] == film} == {("video", film): "added"}


def test_a_cut_save_does_not_show_and_the_next_one_goes_on(small, place, monkeypatch):
    monkeypatch.setattr(fmt, "PACK_SIZE", 300_000)
    for index in range(4):
        (small.path / f"part {index}.bin").write_bytes(bytes([index]) * 7 + __import__("os").urandom(250_000))
    real, sent = FolderStore.put, []

    def put(self, vault, name, source, progress=None):
        if len(sent) == 2:
            raise OSError("cable pulled")
        real(self, vault, name, source, progress)
        sent.append(name)

    monkeypatch.setattr(FolderStore, "put", put)
    with pytest.raises(OSError):
        save(small, place, PASSWORD)
    assert link.read(small) is None and bringing.look(place) == []
    vault = packing.sent_vault(link.folder(small) / "sent.json", place)

    monkeypatch.setattr(FolderStore, "put", real)
    done = save(small, place, PASSWORD)
    assert link.read(small).vault == vault
    assert done["sent"] < 700_000  # the two packs already there were not sent again
    copy = bring(place, vault, name="Copy")
    assert travelled(copy) == travelled(small)


def test_a_cut_share_leaves_the_case_where_it_was_and_goes_on_only_there(small, place, tmp_path, monkeypatch):
    monkeypatch.setattr(fmt, "PACK_SIZE", 300_000)
    for index in range(4):
        (small.path / f"part {index}.bin").write_bytes(os.urandom(250_000))
    first = save(small, place, PASSWORD)
    desk, press = (Place("folder", path=str(tmp_path / name)) for name in ("desk", "press"))
    for one in (desk, press):
        Path(one.path).mkdir()
    real, went = FolderStore.put, []

    def put(self, vault, name, source, progress=None):
        if len(went) == 2:
            raise OSError("cable pulled")
        real(self, vault, name, source, progress)
        went.append(name)

    def share(where: Place, password: str) -> dict:
        return saving.save(small, run(), place=where, password=password, by="Kestrel", anew=True)

    monkeypatch.setattr(FolderStore, "put", put)
    with pytest.raises(OSError):
        share(desk, "for the desk")
    held = link.read(small)
    assert held.place == place and held.base == first["save"] and not saving.unsaved(small, held)
    cut = packing.sent_vault(link.folder(small) / saving.SHARED, desk)
    assert cut and not packing.sent_vault(link.folder(small) / saving.SHARED, press)

    # an ordinary save in between goes where it always went, and the cut share still serves
    monkeypatch.setattr(FolderStore, "put", real)
    (small.path / "more.txt").write_text("more", encoding="utf-8")
    save(small)
    assert link.read(small).place == place
    done = share(desk, "for the desk")
    assert link.read(small).vault == cut and done["sent"] < 700_000
    assert not (link.folder(small) / saving.SHARED).exists()
    copy = bring(desk, cut, "for the desk", name="Copy")
    assert travelled(copy) == travelled(small)

    # what goes to somebody else goes under a key of its own
    share(press, "for the press")
    assert link.read(small).vault != cut
    with pytest.raises(fmt.WrongPassword):
        fmt.unlock_key(link.read(small).lock, "for the desk", link.read(small).vault)


def test_a_share_that_arrived_unheard_is_found_by_the_next_press_whatever_its_password(small, place, tmp_path, monkeypatch):
    save(small, place, PASSWORD)
    desk = Place("folder", path=str(tmp_path / "desk"))
    Path(desk.path).mkdir()
    real, left = FolderStore.put, [True]

    def put(self, vault, name, source, progress=None):
        real(self, vault, name, source, progress)
        if name.endswith(fmt.SAVE_SUFFIX) and left:
            left.pop()
            raise OSError("cable pulled")

    monkeypatch.setattr(FolderStore, "put", put)
    with pytest.raises(OSError):
        saving.save(small, run(), place=desk, password="for the desk", by="Kestrel", anew=True)
    assert link.read(small).place == place
    done = saving.save(small, run(), place=desk, password="typed again", by="Kestrel", anew=True)
    held = link.read(small)
    assert held.place == desk and held.base == done["save"]
    assert not saving.unsaved(small, held) and status.look(small)["theirs"] is None
    keys.path().unlink()
    assert len(bringing.unlock(desk, held.vault, "typed again")["saves"]) == 2


def test_two_equal_files_stay_apart_when_one_is_written_while_the_save_goes(small, place, monkeypatch):
    twins = [small.path / name for name in ("a.txt", "b.txt")]
    for path in twins:
        path.write_text("the same text", encoding="utf-8")
    real = scan.snapshot

    def snapshot(case, work, step=None):
        found = real(case, work, step)
        twins[0].write_text("written while it was saved", encoding="utf-8")
        return found

    monkeypatch.setattr(scan, "snapshot", snapshot)
    save(small, place, PASSWORD)
    copy = bring(place, link.read(small).vault, name="Copy")
    assert (copy.path / "b.txt").read_text(encoding="utf-8") == "the same text"


def test_what_a_system_drops_in_a_folder_is_nobodys_work(small, place):
    save(small, place, PASSWORD)
    for folder in (small.path, small.tool_root / "media"):
        for name in (".DS_Store", "Thumbs.db", "desktop.ini"):
            (folder / name).write_bytes(b"x")
    assert not saving.unsaved(small, link.read(small))
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    save(small)
    assert not [path for path in link.base_tree(small, link.read(small)).files if "Store" in path or "umbs" in path]


@pytest.mark.parametrize("name", [".PLUGINS/scout/run.py", f"{layout.DATA_DIR}/SAVES/link.json",
                                  f"{layout.DATA_DIR}/Saves/join/apply/plan.json", f"{layout.TRASH_DIR.title()}/x",
                                  "Exports/sent.pdf"])
def test_what_stays_here_is_told_as_windows_and_macos_read_a_name(name):
    one = fmt.SavedFile(1, "0" * 64, False, ())
    assert not scan.travels(name)
    with pytest.raises(fmt.SaveError, match="damaged"):
        bringing.check_tree(fmt.Tree(files={scan.MANIFEST: one, scan.DATABASE: one, f"azimut/{name}": one}))


def test_what_a_crash_left_half_written_is_taken_away_the_next_day(small, place):
    save(small, place, PASSWORD)
    folder = Path(place.path) / link.read(small).vault
    old, fresh, other = (folder / name for name in (f"~{'a' * 32}.part", f"~{'b' * 32}.part", "~notes.part"))
    for path in (old, fresh, other):
        path.write_bytes(b"half")
    for path in (old, other):
        os.utime(path, (1_600_000_000, 1_600_000_000))
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    save(small)
    assert not old.exists() and fresh.exists() and other.exists()


def test_a_look_that_finds_the_save_before_it_ends_takes_nothing_from_it(small, place, monkeypatch):
    real = FolderStore.put

    def put(self, vault, name, source, progress=None):
        real(self, vault, name, source, progress)
        if name.endswith(fmt.SAVE_SUFFIX):
            assert saving.landed_late(small, place, keys.read(vault), self, self.listing(vault)) is not None

    monkeypatch.setattr(FolderStore, "put", put)
    done = save(small, place, PASSWORD)
    assert link.read(small).base == done["save"] and not saving.unsaved(small, link.read(small))


def test_a_pack_lost_from_the_place_is_sent_again(small, place):
    save(small, place, PASSWORD)
    vault = link.read(small).vault
    for path in (Path(place.path) / vault).glob(f"*{fmt.PACK_SUFFIX}"):
        path.unlink()
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    save(small)
    copy = bring(place, vault, name="Copy")
    assert travelled(copy) == travelled(small)


def test_a_save_still_arriving_is_not_brought_back(small, place):
    save(small, place, PASSWORD)
    vault = link.read(small).vault
    pack = max((Path(place.path) / vault).glob(f"*{fmt.PACK_SUFFIX}"), key=lambda path: path.stat().st_size)
    whole = pack.read_bytes()
    pack.write_bytes(whole[:-10])
    said = bringing.unlock(place, vault, PASSWORD)
    assert said["saves"][0]["arrived"] is False
    with pytest.raises(fmt.SaveError, match="not finished arriving"):
        bringing.bring(run(), vault, said["saves"][0]["id"])
    assert len(Case.list_all()) == 1


def test_two_saves_landed_in_one_second_are_told_apart_by_what_they_came_from(small, place):
    save(small, place, PASSWORD)
    folder = Path(place.path) / link.read(small).vault
    for name in ("Saltmere, March", "Saltmere, April"):
        small.rename(name)
        save(small)
    for path in folder.glob(f"*{fmt.SAVE_SUFFIX}"):
        os.utime(path, (1_800_000_000, 1_800_000_000))
    assert bringing.look(place)[0]["name"] == "Saltmere, April"


def test_a_damaged_pack_is_refused_and_leaves_no_case(small, place):
    save(small, place, PASSWORD)
    vault = link.read(small).vault
    for pack in (Path(place.path) / vault).glob(f"*{fmt.PACK_SUFFIX}"):
        data = bytearray(pack.read_bytes())
        data[-20] ^= 1
        pack.write_bytes(data)
    said = bringing.unlock(place, vault, PASSWORD)
    with pytest.raises(fmt.SaveError, match="damaged"):
        bringing.bring(run(), vault, said["saves"][0]["id"])
    assert [row["id"] for row in Case.list_all()] == [small.id]
    assert not [path for path in Path(small.path).parent.iterdir() if "incoming" in path.name or "shell" in path.name]


def test_an_older_save_opens_beside_and_does_not_follow(small, place):
    save(small, place, PASSWORD)
    first = link.read(small).base
    (small.path / "later.txt").write_text("a", encoding="utf-8")
    save(small)
    copy = bring(place, link.read(small).vault, save_id=first, name="Saltmere, before")
    assert not (copy.path / "later.txt").exists() and link.read(copy) is None
    assert (small.path / "later.txt").exists()


def test_a_newer_save_is_refused_by_the_version_to_update_to(small, place, monkeypatch):
    monkeypatch.setattr(saving, "__version__", "9.9.0")
    monkeypatch.setattr(saving, "SQLITE_SCHEMA", 999)
    save(small, place, PASSWORD)
    said = bringing.unlock(place, link.read(small).vault, PASSWORD)
    assert said["saves"][0]["readable"] is False
    with pytest.raises(fmt.NewerSave, match="Azimut 9.9.0; update Azimut"):
        bringing.bring(run(), link.read(small).vault, said["saves"][0]["id"])


def test_a_newer_format_says_so_before_the_password(small, place, monkeypatch):
    monkeypatch.setattr(saving, "__version__", "9.9.0")
    monkeypatch.setattr(fmt, "FORMAT", 2)
    save(small, place, PASSWORD)
    monkeypatch.setattr(fmt, "FORMAT", 1)
    with pytest.raises(fmt.NewerSave, match="Azimut 9.9.0"):
        bringing.unlock(place, link.read(small).vault, PASSWORD)


def test_a_save_only_a_newer_azimut_reads_is_said_beside_the_case(small, place, monkeypatch):
    save(small, place, PASSWORD)
    held, folder = link.read(small), Path(place.path) / link.read(small).vault
    with monkeypatch.context() as newer:
        newer.setattr(fmt, "FORMAT", 2)
        header = fmt.Header(vault=held.vault, save="b" * 12, at="2027-03-01T10:00:00Z", azimut="9.9.0", lock=held.lock)
        (folder / fmt.save_name("b" * 12)).write_bytes(fmt.seal_record(keys.read(held.vault), header, {}))
    theirs = status.look(small)["theirs"]
    assert theirs["readable"] is False and theirs["azimut"] == "9.9.0" and theirs["saves"] == 1
    said = bringing.unlock(place, held.vault, PASSWORD)
    assert [one["readable"] for one in said["saves"]] == [False, True] and said["name"] == "Saltmere"
    assert bringing.pictures(held.vault, "b" * 12) == []


def test_a_record_put_there_by_somebody_else_never_locks_the_next_saves(small, place):
    save(small, place, PASSWORD)
    vault = link.read(small).vault
    lock = fmt.lock_key(os.urandom(32), "another password", vault)
    header = fmt.Header(vault=vault, save="f" * 12, at="2099-01-01T00:00:00Z", azimut="0.4.0", lock=lock)
    (Path(place.path) / vault / fmt.save_name("f" * 12)).write_bytes(fmt.seal_record(os.urandom(32), header, {}))
    small.delete()
    copy = bring(place, vault)
    (copy.path / "new.txt").write_text("a", encoding="utf-8")
    made = save(copy)["save"]
    raw = (Path(place.path) / vault / fmt.save_name(made)).read_bytes()
    assert fmt.unlock_key(fmt.read_header(raw).lock, PASSWORD, vault) == keys.read(vault)


def test_another_password_for_the_next_saves(small, place):
    save(small, place, PASSWORD)
    saving.change_password(small, "a pier at noon")
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    save(small)
    vault = link.read(small).vault
    for word in (PASSWORD, "a pier at noon"):
        assert len(bringing.unlock(place, vault, word)["saves"]) == 2


def test_the_password_is_written_nowhere_and_the_key_stays_private(small, place):
    save(small, place, PASSWORD)
    from azimut import config

    for path in Path(config.workspace_root()).rglob("*"):
        if path.is_file():
            assert PASSWORD.encode() not in path.read_bytes(), path
    if __import__("os").name == "posix":
        assert keys.path().stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("word", ["", "short", "x" * 2000])
def test_a_password_too_short_or_too_long(small, place, word):
    with pytest.raises(fmt.SaveError):
        save(small, place, word)
    assert files_of(place) == {}


def test_a_link_out_of_the_case_is_refused_by_name(small, place, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("no", encoding="utf-8")
    try:
        (small.path / "shortcut").symlink_to(secret)
    except OSError:
        pytest.skip("this account cannot make a link")
    with pytest.raises(fmt.SaveError, match="'shortcut' is a link"):
        save(small, place, PASSWORD)


def test_a_place_that_is_gone_is_said(small, place):
    save(small, place, PASSWORD)
    Path(place.path).rename(Path(place.path).with_name("Moved"))
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    with pytest.raises(fmt.SaveError, match="is not there"):
        save(small)


def test_a_bundle_leaves_the_link_behind(small, place):
    from azimut.engine import bundles

    save(small, place, PASSWORD)
    assert not [name for name, _ in bundles._case_files(small) if f"/{layout.SAVES_DIR}/" in name]


# -- the graph of saves ------------------------------------------------------------------------


def record(save_id: str, *parents: str, at: int = 0) -> fmt.Record:
    header = fmt.Header(vault="a" * 12, save=save_id, at=f"2026-01-01T00:00:{at:02d}Z", azimut="0.4.0", lock={})
    return fmt.Record(header=header, data={"parents": list(parents), "packs": {}})


def test_two_saves_from_one_start_are_two_tips():
    a, b, c, d = (letter * 12 for letter in "abcd")
    saves = {a: record(a, at=1), b: record(b, a, at=2), c: record(c, a, at=3)}
    assert [one.id for one in history.tips(saves)] == [c, b]
    assert history.ahead(saves, [b]).id == c
    saves[d] = record(d, b, c, at=4)
    assert [one.id for one in history.tips(saves)] == [d]
    assert history.ahead(saves, [d]) is None
    assert [one.id for one in history.since(saves, saves[d], [b])] == [c, d]


def test_saves_are_told_in_the_order_they_were_made_whatever_the_clocks_said():
    a, b, c, d = (letter * 12 for letter in "abcd")
    # b was made from a on a computer whose clock is late, c in the same second as d, from it
    saves = {b: record(b, a, at=1), a: record(a, at=5), c: record(c, d, at=9), d: record(d, b, at=9)}
    assert [one.id for one in history.latest_first(saves)] == [c, d, b, a]


def test_a_media_is_one_thing_whatever_an_older_save_called_it():
    for first, second in (("media", "video"), ("video", "media")):
        made = changes.merged([[[first, "m1", "added"], [first, "m2", "changed"], [first, "m3", "added"]],
                               [[second, "m1", "changed"], [second, "m2", "removed"], [second, "m3", "removed"]]])
        assert made.things == {("video", "m1"): "added", ("video", "m2"): "removed"}
        assert made.said()["count"] == 2


def test_things_of_several_saves_read_as_one_change():
    made = changes.merged([
        [["media", "m1", "added"], ["note", "n1", "changed"], ["place", "p1", "removed"]],
        [["media", "m1", "changed"], ["note", "n1", "removed"], ["place", "p1", "added"]],
        [["media", "m2", "added"], ["media", "m2", "removed"], "junk", ["media", "m3", "eaten"]],
    ])
    assert made.things == {("media", "m1"): "added", ("note", "n1"): "removed", ("place", "p1"): "changed"}


# -- runs ----------------------------------------------------------------------------------------


def test_one_run_at_a_time_on_a_case_and_a_stop_is_heard():
    import threading

    go = threading.Event()

    def work(one):
        go.wait(10)
        one.check()
        return {}

    first = runs.start("save", work, case_id="x")
    with pytest.raises(runs.Busy):
        runs.start("save", work, case_id="x")
    runs.cancel(first)
    go.set()
    assert runs.wait(first, 10) and first.state == "cancelled"
    second = runs.start("save", lambda one: {"ok": 1}, case_id="x")
    assert runs.wait(second, 10) and second.result == {"ok": 1} and json.dumps(second.said())
