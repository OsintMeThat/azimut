"""Save online through its routes (`api/saves.py`): what the button and its panel ask."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from azimut import config
from azimut.engine import workqueue
from azimut.engine.saves import format as fmt, places, runs, status
from azimut.engine.saves.stores import Place

import fullcase

PASSWORD = "a harbour at dusk"


@pytest.fixture(autouse=True)
def quick_locks(monkeypatch):
    monkeypatch.setattr(fmt, "SCRYPT_LOG_N", 10)


@pytest.fixture()
def place(client, tmp_path) -> Place:
    folder = tmp_path / "Azimut cases"
    folder.mkdir()
    chosen = Place("folder", path=str(folder))
    places.choose(chosen)
    config.update_settings(lambda settings: settings.update(saves_name="Kestrel"))
    return chosen


@pytest.fixture()
def case_id(client) -> str:
    made = client.post("/api/cases", json={"name": "Saltmere"}).json()["id"]
    client.post(f"/api/cases/{made}/media/upload", files={"file": ("quay.png", fullcase._png(), "image/png")})
    workqueue.wait_until_idle(timeout=60)
    return made


def ended(client, run: dict) -> dict:
    deadline = time.monotonic() + 60
    while run["state"] == "running" and time.monotonic() < deadline:
        time.sleep(0.02)
        run = client.get(f"/api/saves/runs/{run['id']}").json()
    workqueue.wait_until_idle(timeout=60)
    return run


def saved(client, case_id: str, password: str | None = PASSWORD) -> dict:
    answer = client.post(f"/api/cases/{case_id}/online/save", json={"password": password})
    assert answer.status_code == 200, answer.text
    run = ended(client, answer.json())
    assert run["state"] == "done", run
    return run


def test_the_button_before_and_after_a_first_save(client, case_id, place):
    before = client.get(f"/api/cases/{case_id}/online").json()
    assert not before["linked"] and before["place"]["name"] == "Azimut cases" and before["me"] == "Kestrel"
    assert before["contents"]["entries"] == {"media": 1} and before["contents"]["bytes"] > 0

    run = saved(client, case_id)
    assert run["result"]["files"] == run["result"]["expected"]
    after = client.get(f"/api/cases/{case_id}/online").json()
    assert after["linked"] and after["due"] is None and after["theirs"] is None and not after["error"]
    assert after["last"]["by"] == "Kestrel" and after["last"]["mine"] and after["run"]["state"] == "done"


def test_what_is_left_to_save_then_saved_again(client, case_id, place):
    saved(client, case_id)
    client.post(f"/api/cases/{case_id}/media/upload",
                files={"file": ("pier.png", fullcase._png((90, 70), (4, 5, 6)), "image/png")})
    workqueue.wait_until_idle(timeout=60)
    due = client.get(f"/api/cases/{case_id}/online").json()["due"]
    assert due["count"] == 1 and due["entries"][0]["added"] == 1 and len(due["pictures"]) == 1
    saved(client, case_id, None)
    history = client.get(f"/api/cases/{case_id}/online/history").json()["saves"]
    assert [one["here"] for one in history] == [True, False]
    assert history[0]["changes"]["entries"] == [{"type": "media", "added": 1, "changed": 0, "removed": 0}]
    # the picture it brought beside the later one, and the case's own beside the first
    assert [len(one["pictures"]) for one in history] == [1, 1] and history[0]["pictures"] != history[1]["pictures"]
    assert history[0]["pictures"][0].startswith("data:image/jpeg;base64,")


def test_a_first_save_needs_a_place_and_a_password(client, case_id, tmp_path):
    url = f"/api/cases/{case_id}/online/save"
    assert client.post(url, json={"password": PASSWORD}).json()["detail"] == "choose where to save first"
    places.choose(Place("folder", path=str(tmp_path / "gone")))
    assert client.post(url, json={"password": PASSWORD}).status_code == 409
    (tmp_path / "gone").mkdir()
    assert "at least 8" in client.post(url, json={"password": "short"}).json()["detail"]


def test_a_program_never_sends_a_case_away(client, case_id, place):
    said = {"headers": {"X-Azimut-Plugin": "scout"}}
    assert client.post(f"/api/cases/{case_id}/online/save", json={"password": PASSWORD}, **said).status_code == 403
    share = {"password": PASSWORD, "place": place.said()}
    assert client.post(f"/api/cases/{case_id}/online/share", json=share, **said).status_code == 403
    assert client.post("/api/saves/look", json={}, **said).status_code == 403
    assert client.get(f"/api/cases/{case_id}/online", **said).status_code == 200


@pytest.fixture()
def desk(tmp_path) -> Place:
    folder = tmp_path / "Shared with the desk"
    folder.mkdir()
    return Place("folder", path=str(folder))


def test_a_first_save_goes_to_a_place_of_its_own(client, case_id, place, desk):
    answer = client.post(f"/api/cases/{case_id}/online/save", json={"password": PASSWORD, "place": desk.said()})
    assert ended(client, answer.json())["state"] == "done"
    assert client.get(f"/api/cases/{case_id}/online").json()["place"]["where"] == desk.path
    assert places.chosen() == place and not list(Path(place.path).iterdir())
    other = client.post("/api/cases", json={"name": "Merrow"}).json()["id"]
    assert client.get(f"/api/cases/{other}/online").json()["place"]["where"] == place.path


def test_one_case_is_shared_alone_under_its_own_password(client, case_id, place, desk):
    url = f"/api/cases/{case_id}/online"
    body = {"password": "for the desk only", "place": desk.said()}
    assert client.post(f"{url}/share", json=body).status_code == 409, "it is not saved yet: a first save goes there"
    saved(client, case_id)
    weight = client.get(f"{url}/contents").json()
    assert weight["entries"] == {"media": 1} and weight["bytes"] > 0 and weight["videos"] == 0
    here = client.post(f"{url}/share", json={**body, "place": place.said()})
    assert here.status_code == 400 and "there already" in here.json()["detail"]
    assert client.post(f"{url}/share", json={**body, "password": "short"}).status_code == 400

    kept = {path: path.read_bytes() for path in Path(place.path).rglob("*") if path.is_file()}
    run = ended(client, client.post(f"{url}/share", json=body).json())
    assert run["state"] == "done" and run["kind"] == "share" and run["to"] == "Shared with the desk"
    state = client.get(url).json()
    assert state["place"]["where"] == desk.path and state["due"] is None and not state["error"]
    assert places.chosen() == place, "the others still go where they went"
    assert {path: path.read_bytes() for path in Path(place.path).rglob("*") if path.is_file()} == kept

    # neither password opens the other's saves, and the case goes on in its new place
    old = client.post("/api/saves/look", json={}).json()["cases"][0]["vault"]
    new = client.post("/api/saves/look", json={"place": desk.said()}).json()["cases"][0]["vault"]
    assert old != new
    from azimut.engine.saves import keys

    keys.path().unlink()
    for where, vault, password, code in ((desk, new, PASSWORD, 403), (desk, new, body["password"], 200),
                                         (place, old, body["password"], 403), (place, old, PASSWORD, 200)):
        said = client.post("/api/saves/unlock", json={"vault": vault, "password": password, "place": where.said()})
        assert said.status_code == code, said.text
    client.post(f"/api/cases/{case_id}/media/upload",
                files={"file": ("pier.png", fullcase._png((90, 70), (4, 5, 6)), "image/png")})
    workqueue.wait_until_idle(timeout=60)
    # the key went with the file above, and the password that opens it again is the share's
    assert client.post(f"{url}/save", json={"password": PASSWORD}).status_code == 403
    assert saved(client, case_id, body["password"])["to"] == "Shared with the desk"
    assert {path: path.read_bytes() for path in Path(place.path).rglob("*") if path.is_file()} == kept


def test_a_case_is_brought_back_from_its_place(client, case_id, place):
    saved(client, case_id)
    client.delete(f"/api/cases/{case_id}")
    from azimut.engine.saves import keys

    keys.path().unlink()  # another computer: no key, no case
    found = client.post("/api/saves/look", json={}).json()["cases"]
    assert len(found) == 1 and not found[0]["known"] and found[0]["name"] == "" and found[0]["saves"] == 1
    vault = found[0]["vault"]
    wrong = client.post("/api/saves/unlock", json={"vault": vault, "password": "nope nope"})
    assert wrong.status_code == 403 and wrong.json()["detail"] == "that is not this case's password"
    said = client.post("/api/saves/unlock", json={"vault": vault, "password": PASSWORD}).json()
    assert said["name"] == "Saltmere" and said["cover"][0].startswith("data:image/jpeg;base64,")
    run = ended(client, client.post("/api/saves/bring", json={"vault": vault, "save": said["saves"][0]["id"]}).json())
    assert run["state"] == "done", run
    back = run["result"]["case_id"]
    state = client.get(f"/api/cases/{back}/online").json()
    assert state["linked"] and state["due"] is None
    assert len(client.get(f"/api/cases/{back}/media").json()) == 1
    assert client.post("/api/saves/look", json={}).json()["cases"][0]["cases"] == [back]


def test_an_older_save_opens_beside(client, case_id, place):
    saved(client, case_id)
    first = client.get(f"/api/cases/{case_id}/online").json()["last"]["id"]
    run = ended(client, client.post(f"/api/cases/{case_id}/online/open", json={"save": first}).json())
    assert run["state"] == "done", run
    assert run["result"]["name"].startswith("Saltmere (2") and run["result"]["case_id"] != case_id


def test_stopping_leaves_the_saves_where_they_are(client, case_id, place):
    saved(client, case_id)
    assert client.delete(f"/api/cases/{case_id}/online").json() == {"status": "stopped"}
    assert not client.get(f"/api/cases/{case_id}/online").json()["linked"]
    assert client.post("/api/saves/look", json={}).json()["cases"][0]["saves"] == 1


def test_a_place_on_the_network_is_asked_only_on_a_press(client, case_id, place, monkeypatch):
    saved(client, case_id)
    asked = []
    from azimut.engine.saves import link
    from azimut.workspace import Case

    link.change(Case.open(case_id), place=Place("github", repo="kestrel/azimut-cases"))
    monkeypatch.setattr(status, "open_store", lambda where: asked.append(where) or pytest.fail("asked"))
    assert client.get(f"/api/cases/{case_id}/online").json()["last"]
    assert asked == []

    # unless the analyst ticked it, and then only as the case opens
    looks = []
    monkeypatch.setattr(status, "look", lambda case: looks.append(case.id) or {"theirs": None, "error": ""})
    client.get(f"/api/cases/{case_id}/online?opened=true")
    assert client.put(f"/api/cases/{case_id}/online/watch", json={"watch": True}).json() == {"watch": True}
    client.get(f"/api/cases/{case_id}/online")
    assert looks == []
    client.get(f"/api/cases/{case_id}/online?opened=true")
    assert looks == [case_id]


def test_unsaved_work_is_recalled_after_the_days_chosen(monkeypatch, client, case_id, place):
    assert status.overdue("2020-01-01T00:00:00Z")
    config.update_settings(lambda settings: settings.update(saves_remind=0))
    assert not status.overdue("2020-01-01T00:00:00Z")
    assert not status.overdue("not a date")


def test_a_program_never_reads_where_the_case_goes(client, case_id, tmp_path):
    folder = tmp_path / "GoogleDrive-kestrel@example.org"
    folder.mkdir()
    places.choose(Place("folder", path=str(folder)))
    saved(client, case_id)
    folder.rename(tmp_path / "moved")
    run = client.post(f"/api/cases/{case_id}/online/save", json={}).json()
    ended(client, run)
    program = {"headers": {"x-azimut-plugin": "scout"}}
    state = client.get(f"/api/cases/{case_id}/online", **program)
    assert state.json()["error"] and state.json()["run"]["error"] and state.json()["place"]["name"] == "a folder"
    answers = [state, client.get(f"/api/saves/runs/{run['id']}", **program)]
    assert not [one for one in answers if "kestrel" in one.text or str(tmp_path) in one.text]
    assert str(folder) in client.get(f"/api/cases/{case_id}/online").json()["error"], "the analyst reads which one"


def test_a_case_being_written_is_neither_deleted_nor_unfollowed(client, case_id, place, monkeypatch):
    saved(client, case_id)
    going, end = threading.Event(), threading.Event()

    def deaf(run):
        going.set()
        end.wait(30)
        return {}

    run = runs.start("get", deaf, case_id=case_id)
    assert going.wait(10)
    monkeypatch.setattr(runs.settle, "__defaults__", (0.1,))
    try:
        for path in (f"/api/cases/{case_id}/online", f"/api/cases/{case_id}"):
            answer = client.delete(path)
            assert answer.status_code == 409 and "still being written" in answer.json()["detail"], path
        assert client.get(f"/api/cases/{case_id}/online").json()["linked"]
    finally:
        end.set()
    assert runs.wait(run, 10)
    assert client.delete(f"/api/cases/{case_id}").status_code == 200
