"""Where cases are saved (`engine/saves/places.py`, `api/saveplaces.py`).

The drives are told on made-up computers: none of them can be tried where the suite runs, so what is
held here is that each documented layout is found, and that nothing else is.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from azimut import config
from azimut.engine import githubpages
from azimut.engine.saves import format as fmt, github, places
from azimut.engine.saves.stores import Place

from githubfake import TOKEN
from githubsavesfake import FakeReleases


def made(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def computer(tmp_path, system: str, **more) -> places.Computer:
    kept = {"env": {}, "volumes": lambda: [], "mounts": lambda: "", "mounted": lambda path: False}
    return places.Computer(system=system, home=made(tmp_path / "home"), **{**kept, **more})


def found(one: places.Computer) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    for drive in places.drives(one):
        out.setdefault(drive.name, []).append(drive.root)
    return out


# -- the drives of a computer -----------------------------------------------------------------------


def test_the_drives_of_a_windows_computer(tmp_path):
    home, disk, google = tmp_path / "home", made(tmp_path / "C"), made(tmp_path / "H")
    made(disk / "Windows"), made(google / "Mon Drive"), made(google / "Drive partagés"), made(google / "$RECYCLE.BIN")
    personal, work = made(home / "OneDrive"), made(home / "OneDrive - Desk")
    roaming = made(home / "AppData/Roaming")
    (made(roaming / "Dropbox") / "info.json").write_text(json.dumps({
        "personal": {"path": str(made(tmp_path / "D" / "Dropbox (Personal)")), "host": 1},
        "business": {"path": str(tmp_path / "gone")}, "odd": 3}), encoding="utf-8")
    (made(roaming / "Nextcloud") / "nextcloud.cfg").write_text(
        f"[Accounts]\n0\\Folders\\1\\localPath={made(tmp_path / 'E' / 'Office cloud')}\n0\\url=https://x\n", encoding="utf-8")
    made(home / "iCloudDrive"), made(home / "kDrive"), made(home / "kDrive2"), made(home / "kDrives of old")
    one = computer(tmp_path, "win32", env={
        "OneDrive": str(personal), "OneDriveConsumer": str(personal), "OneDriveCommercial": str(work), "APPDATA": str(roaming)},
        volumes=lambda: [(disk, "Windows"), (google, "Google Drive"), (made(tmp_path / "P"), "pCloud Drive")])
    assert found(one) == {
        "Google Drive": [google / "Mon Drive"], "OneDrive": [personal, work],
        "Dropbox": [tmp_path / "D" / "Dropbox (Personal)"], "iCloud Drive": [home / "iCloudDrive"],
        "kDrive": [home / "kDrive", home / "kDrive2"], "Nextcloud": [tmp_path / "E" / "Office cloud"],
        "pCloud": [tmp_path / "P"],
    }
    offered = places.offered(one)
    assert offered[0] == {"id": "google-drive", "name": "Google Drive",
                          "path": str(google / "Mon Drive" / "Azimut cases"), "found": True}
    assert [row["id"] for row in offered[1:3]] == ["onedrive", "onedrive-2"]
    assert not list(tmp_path.rglob("Azimut cases"))  # nothing is made by looking


def test_the_drives_of_a_mac(tmp_path):
    home = tmp_path / "home"
    cloud = made(home / "Library" / "CloudStorage")
    google = made(cloud / "GoogleDrive-analyst@example.org")
    made(google / "Meine Ablage"), made(google / "Geteilte Ablagen")
    made(cloud / "OneDrive-Personal"), made(cloud / "Dropbox"), made(cloud / "Box-Box")
    made(home / "Library" / "Mobile Documents" / "com~apple~CloudDocs")
    legacy = made(tmp_path / "Volumes" / "GoogleDrive")
    made(legacy / "My Drive")
    try:
        (home / "OneDrive").symlink_to(cloud / "OneDrive-Personal")
    except OSError:
        pass
    one = computer(tmp_path, "darwin", volumes=lambda: [(legacy, "Google Drive")])
    assert found(one) == {
        "Google Drive": [google / "Meine Ablage", legacy / "My Drive"], "OneDrive": [cloud / "OneDrive-Personal"],
        "Dropbox": [cloud / "Dropbox"], "iCloud Drive": [home / "Library/Mobile Documents/com~apple~CloudDocs"],
    }


def test_the_drives_of_a_linux_computer(tmp_path):
    home = tmp_path / "home"
    (made(home / ".dropbox") / "info.json").write_text(json.dumps({"personal": {"path": str(made(home / "Dropbox"))}}),
                                                       encoding="utf-8")
    made(home / "Nextcloud"), made(home / "pCloudDrive")
    mounts = ("sysfs /sys sysfs rw 0 0\n"
              "gdrive: /mnt/my\\040drive fuse.rclone rw,nosuid,user_id=1000 0 0\n"
              "old: /mnt/old fuse.rclone ro,nosuid 0 0\n"
              "gvfsd-fuse /run/user/1000/gvfs fuse.gvfsd-fuse rw 0 0\nbroken\n")
    one = computer(tmp_path, "linux", mounts=lambda: mounts)
    assert found(one) == {"Dropbox": [home / "Dropbox"], "Nextcloud": [home / "Nextcloud"], "rclone": [Path("/mnt/my drive")]}
    # its folder is only a folder until the drive is mounted on it
    one = computer(tmp_path, "linux", mounted=lambda path: path.name == "pCloudDrive")
    assert found(one)["pCloud"] == [home / "pCloudDrive"]


def test_a_google_drive_in_a_language_unknown_here(tmp_path):
    volume = made(tmp_path / "G")
    made(volume / "Il-Drive tiegħi")
    one = computer(tmp_path, "win32", volumes=lambda: [(volume, "Google Drive")])
    assert found(one) == {"Google Drive": [volume / "Il-Drive tiegħi"]}
    made(volume / "Drives kondiviżi")  # which of the two is the analyst's own is not known
    assert found(one) == {}
    # and a disk that only holds one folder is no drive
    assert found(computer(tmp_path, "win32", volumes=lambda: [(made(tmp_path / "F" / "Photos").parent, "Backup")])) == {}


def test_a_folder_a_colleague_shared_comes_before_one_not_made_yet(tmp_path):
    volume = made(tmp_path / "G")
    made(volume / "My Drive")
    theirs = made(volume / ".shortcut-targets-by-id" / "1AbC" / "Azimut cases")
    made(volume / ".shortcut-targets-by-id" / "1XyZ" / "Holiday")
    one = computer(tmp_path, "win32", volumes=lambda: [(volume, "Google Drive")])
    rows = [row for row in places.offered(one) if row["name"] == "Google Drive"]
    assert [row["path"] for row in rows] == [str(theirs), str(volume / "My Drive" / "Azimut cases")]


def test_a_computer_with_no_drive(tmp_path):
    assert places.offered(computer(tmp_path, "win32")) == [
        {"id": "google-drive", "name": "Google Drive", "path": "", "found": False},
        {"id": "onedrive", "name": "OneDrive", "path": "", "found": False}]
    assert [row["name"] for row in places.offered(computer(tmp_path, "darwin"))] == ["Google Drive", "iCloud Drive"]
    assert places.offered(computer(tmp_path, "linux")) == []


def test_this_computer_is_looked_at_without_a_network(client, monkeypatch):
    def none(*args, **more):
        raise AssertionError("the network was asked")

    monkeypatch.setattr(httpx.Client, "send", none)
    assert client.get("/api/saves/places").status_code == 200


# -- a place in words -------------------------------------------------------------------------------


@pytest.mark.parametrize(("path", "name"), [
    ("G:\\Mon Drive\\Azimut cases", "Google Drive"),
    ("/Users/a/Library/CloudStorage/GoogleDrive-a@example.org/Mo\u0301j dysk/Azimut cases", "Google Drive"),
    ("G:\\.shortcut-targets-by-id\\1AbC\\Azimut cases", "Google Drive"),
    ("C:\\Users\\a\\OneDrive - Desk\\Azimut cases", "OneDrive"),
    ("/Users/a/Library/CloudStorage/OneDrive-Personal/Azimut cases", "OneDrive"),
    ("C:\\Users\\a\\Dropbox (Personal)\\Azimut cases", "Dropbox"),
    ("/Users/a/Library/Mobile Documents/com~apple~CloudDocs/Azimut cases", "iCloud Drive"),
    ("C:\\Users\\a\\iCloudDrive\\Azimut cases", "iCloud Drive"),
    ("/home/a/kDrive2/Azimut cases", "kDrive"), ("/home/a/Nextcloud/Azimut cases", "Nextcloud"),
    ("/home/a/pCloudDrive/Azimut cases", "pCloud"),
    ("/media/a/disk/Azimut cases", "Azimut cases"), ("E:\\Saves\\", "Saves"), ("/", "/"),
])
def test_a_folder_in_the_analysts_words(path, name):
    assert places.label(Place("folder", path=path)) == name


def test_one_place_typed_in_two_ways(tmp_path):
    made(tmp_path / "Saves")
    folder = Place("folder", path=str(tmp_path / "Saves"))
    assert places.same(folder, Place("folder", path=str(tmp_path / "Saves" / ".." / "Saves")))
    assert places.same(Place("github", repo="Kestrel/Cases"), Place("github", repo="kestrel/cases"))
    assert not places.same(Place("github", repo="kestrel/cases"), Place("github", repo="kestrel/other"))
    assert not places.same(folder, Place("github", repo="kestrel/cases"))


# -- choosing a folder ------------------------------------------------------------------------------


def test_azimut_cases_is_made_when_it_is_chosen_and_nothing_else_is(tmp_path):
    drive = made(tmp_path / "OneDrive")
    chosen = places.folder(f" {drive / 'Azimut cases'} ")
    assert chosen == Place("folder", path=str(drive / "Azimut cases")) and (drive / "Azimut cases").is_dir()
    assert places.folder(str(drive / "Azimut cases")) == chosen and list((drive / "Azimut cases").iterdir()) == []
    for missing in (drive / "Other", tmp_path / "gone" / "Azimut cases"):
        with pytest.raises(fmt.SaveError, match="is not there"):
            places.folder(str(missing))


def test_a_folder_that_cannot_be_a_place(client, tmp_path):
    case = client.post("/api/cases", json={"name": "Saltmere"}).json()["id"]
    (tmp_path / "file").write_text("a", encoding="utf-8")
    elsewhere = made(tmp_path / "moved case" / "azimut")
    (elsewhere / "case.json").write_text("{}", encoding="utf-8")
    vault = made(tmp_path / "Azimut cases" / ("a1" * 6))
    (vault / ("b2" * 6 + ".azs")).write_bytes(b"x")
    root = config.workspace_root()
    for path, said in (
        ("", "choose a folder"), ("a\0b", "choose a folder"), ("x" * 1001, "choose a folder"),
        ("Azimut cases", "whole path"), (str(tmp_path / "file"), "is a file"),
        (str(root), "inside Azimut's own"), (str(root / case), "inside a case"),
        (str(root / "Azimut cases"), "inside Azimut's own"), (str(root / ".." / root.name / "x"), "inside Azimut's own"),
        (str(elsewhere.parent), "inside a case"), (str(made(elsewhere / "media")), "inside a case"),
        (str(vault), "one saved case"),
    ):
        with pytest.raises(fmt.SaveError, match=said):
            places.folder(path)
    assert not (root / "Azimut cases").exists()
    assert places.folder(str(vault.parent)).path == str(vault.parent)


def test_a_way_round_into_the_workspace_is_refused(client, tmp_path):
    client.get("/api/cases")
    made(config.workspace_root())
    try:
        (tmp_path / "shortcut").symlink_to(config.workspace_root(), target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot make a link")
    with pytest.raises(fmt.SaveError, match="inside Azimut's own"):
        places.folder(str(tmp_path / "shortcut" / "Azimut cases"))


@pytest.mark.skipif(os.name != "posix" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="a folder is locked by its mode, and only for an ordinary account")
def test_a_folder_that_takes_no_file(tmp_path):
    locked = made(tmp_path / "locked")
    locked.chmod(0o500)
    try:
        with pytest.raises(fmt.SaveError, match="may not write"):
            places.folder(str(locked))
        with pytest.raises(fmt.SaveError, match="cannot use"):
            places.folder(str(locked / "Azimut cases"))
    finally:
        locked.chmod(0o700)


# -- the routes --------------------------------------------------------------------------------------


@pytest.fixture()
def fake(client, monkeypatch) -> FakeReleases:
    stand_in = FakeReleases()
    stand_in.make()
    real = githubpages.client
    monkeypatch.setattr(githubpages, "client", lambda transport=None: real(stand_in.transport()))
    return stand_in


def test_a_folder_is_chosen_and_says_when_it_is_gone(client, tmp_path):
    before = client.get("/api/saves/places").json()
    assert before["chosen"] is None and before["me"] == "" and before["remind"] == 3
    assert before["folder_name"] == "Azimut cases" and before["github"] == {"repo": "", "tokens": []}
    disk = made(tmp_path / "disk")
    said = client.put("/api/saves/place", json={"kind": "folder", "path": str(disk / "Azimut cases")}).json()
    assert said["chosen"] == {"kind": "folder", "path": str(disk / "Azimut cases"), "name": "Azimut cases",
                              "where": str(disk / "Azimut cases"), "ready": True, "error": ""}
    disk.rename(tmp_path / "unplugged")
    chosen = client.get("/api/saves/places").json()["chosen"]
    assert chosen["ready"] is False and "plug its disk in" in chosen["error"]
    assert not disk.exists()
    refused = client.put("/api/saves/place", json={"kind": "folder", "path": str(config.workspace_root())})
    assert refused.status_code == 400 and "inside Azimut's own" in refused.json()["detail"]


def test_a_repository_is_chosen_without_asking_github(client, fake):
    said = client.put("/api/saves/place", json={"kind": "github", "repo": "https://github.com/kestrel/azimut-cases"}).json()
    assert said["chosen"]["repo"] == said["github"]["repo"] == "kestrel/azimut-cases"
    assert said["chosen"]["name"] == "kestrel/azimut-cases" and not said["chosen"]["ready"] and "token" in said["chosen"]["error"]
    said = client.put("/api/saves/github/token", json={"owner": "Kestrel", "token": f" {TOKEN} "}).json()
    assert said["chosen"]["ready"] and said["github"]["tokens"] == [{"owner": "Kestrel", "hint": "…xxxx"}]
    assert TOKEN not in json.dumps(said) and fake.requests == []

    assert client.put("/api/saves/place", json={"kind": "github", "repo": "nothing"}).status_code == 400
    for owner, token in (("kestrel", "a\nb"), ("", TOKEN), ("no owner", TOKEN)):
        assert client.put("/api/saves/github/token", json={"owner": owner, "token": token}).status_code == 400
    said = client.put("/api/saves/github/token", json={"owner": "kestrel", "token": ""}).json()
    assert said["github"]["tokens"] == [] and github.tokens() == []


def test_a_place_is_tried_and_not_chosen(client, fake, tmp_path):
    """One case can go to a place of its own, so trying it leaves where the others go."""
    def check(**body):
        answer = client.post("/api/saves/place/check", json=body)
        return answer.status_code, answer.json()

    repo = {"kind": "github", "repo": "https://github.com/kestrel/azimut-cases"}
    assert check(**repo) == (400, {"detail": "paste a token for kestrel first"})
    assert "refused the token for kestrel" in check(**repo, token="mistyped")[1]["detail"] and github.tokens() == []
    code, said = check(**repo, token=f" {TOKEN} ")
    assert code == 200 and "Azimut reaches kestrel/azimut-cases" in said["sentence"]
    assert said["tokens"] == [{"owner": "kestrel", "hint": "…xxxx"}] and TOKEN not in json.dumps(said)
    assert said["place"] == {"kind": "github", "repo": "kestrel/azimut-cases", "name": "kestrel/azimut-cases",
                             "where": "kestrel/azimut-cases"}
    assert check(**repo)[0] == 200, "the token kept serves"
    assert check(kind="github", repo="nothing")[0] == 400

    asked = len(fake.requests)
    disk = made(tmp_path / "disk")
    code, said = check(kind="folder", path=str(disk / "Azimut cases"))
    assert code == 200 and said["place"]["where"] == str(disk / "Azimut cases") and said["sentence"] == ""
    assert check(kind="folder", path=str(tmp_path / "gone"))[0] == 400
    assert len(fake.requests) == asked and client.get("/api/saves/places").json()["chosen"] is None


def test_looking_asks_for_less_than_saving(client, fake, tmp_path):
    """A case shared for reading alone can be brought back."""
    def look(**body):
        answer = client.post("/api/saves/place/check", json={**body, "reading": True})
        return answer.status_code, answer.json()

    fake.may_write = False
    repo = {"kind": "github", "repo": "kestrel/azimut-cases", "token": TOKEN}
    assert "may only read" in client.post("/api/saves/place/check", json=repo).json()["detail"]
    assert look(**repo)[0] == 200 and [one["owner"] for one in github.tokens()] == ["kestrel"]
    theirs = made(tmp_path / "Theirs")
    if os.name == "posix":
        theirs.chmod(0o500)
    try:
        assert look(kind="folder", path=str(theirs))[1]["place"]["name"] == "Theirs"
        for path in (str(tmp_path / "gone"), ""):
            assert look(kind="folder", path=path)[0] == 400
        assert not (tmp_path / "gone").exists()
    finally:
        theirs.chmod(0o700)


def test_the_name_and_the_reminder(client):
    said = client.put("/api/saves/preferences", json={"me": "  Kes\u202etrel\n of  the pier " + "x" * 80}).json()
    assert said["me"].startswith("Kes trel of the pier x") and len(said["me"]) == places.MAX_NAME and said["remind"] == 3
    assert client.put("/api/saves/preferences", json={"remind": 0}).json()["remind"] == 0
    assert client.put("/api/saves/preferences", json={"remind": 5}).status_code == 422
    assert places.my_name() == said["me"]


def test_a_program_chooses_nothing_and_learns_no_account(client, tmp_path):
    folder = made(tmp_path / "GoogleDrive-analyst@example.org" / "Azimut cases")
    client.put("/api/saves/place", json={"kind": "folder", "path": str(folder)})
    case = client.post("/api/cases", json={"name": "Saltmere"}).json()["id"]
    outside = TestClient(client.app, base_url="http://127.0.0.1")
    assert outside.get("/api/saves/places").status_code == 403
    for path, body in (("place", {"kind": "folder", "path": str(folder)}), ("preferences", {"me": "x"}),
                       ("github/token", {"owner": "a", "token": "x"})):
        assert outside.put(f"/api/saves/{path}", json=body).status_code == 403
    assert outside.post("/api/saves/place/check", json={"kind": "github", "repo": "a/b"}).status_code == 403
    seen = outside.get(f"/api/cases/{case}/online")
    assert seen.status_code == 200 and "example.org" not in seen.text
    assert client.get(f"/api/cases/{case}/online").json()["place"]["path"] == str(folder)
    for path in ("history", "contents"):
        assert outside.get(f"/api/cases/{case}/online/{path}").status_code == 403


def test_a_program_reading_a_cases_state_asks_github_nothing(client, fake, monkeypatch):
    from azimut.engine.saves import status

    case = client.post("/api/cases", json={"name": "Saltmere"}).json()["id"]
    heard = []
    monkeypatch.setattr(status, "state", lambda case, *, opened=False, ask=False: heard.append(opened) or {"place": None, "run": None, "error": ""})
    TestClient(client.app, base_url="http://127.0.0.1").get(f"/api/cases/{case}/online?opened=true")
    client.get(f"/api/cases/{case}/online?opened=true")
    assert heard == [False, True]
