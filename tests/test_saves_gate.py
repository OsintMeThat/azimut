"""The door that keeps an open page from writing its old copy over a save just brought in
(`engine/saves/gate.py`, `server.CaseGate`)."""

from __future__ import annotations

import threading
import time

import pytest

from azimut.engine.saves import gate
from azimut.engine.saves.format import SaveError
from azimut.workspace import Case

HEADER = gate.HEADER.decode()


@pytest.fixture()
def case(client) -> Case:
    return Case.open(client.post("/api/cases", json={"name": "Saltmere"}).json()["id"])


@pytest.fixture()
def note(client, case) -> str:
    made = client.post(f"/api/cases/{case.id}/notes", json={"title": "Shoreline"}).json()["id"]
    case.write_note(made, "As found.")
    return made


def write(client, case: Case, note: str, text: str, held: str | None = None):
    headers = {} if held is None else {HEADER: held or gate.NONE}
    return client.put(f"/api/cases/{case.id}/notes/{note}", json={"text": text}, headers=headers)


def test_a_page_from_before_a_save_was_brought_in_writes_nothing(client, case, note):
    before = client.get(f"/api/cases/{case.id}").json()["stamp"]
    assert before == "" and write(client, case, note, "Mine.", before).status_code == 200
    gate.restamp(case)
    after = client.get(f"/api/cases/{case.id}").json()["stamp"]
    refused = write(client, case, note, "Mine, typed before.", before)
    assert after and refused.status_code == 412 and "reload the window" in refused.json()["detail"]
    assert case.read_note(note) == "Mine."
    assert write(client, case, note, "Mine, read again.", after).status_code == 200


def test_who_holds_no_stamp_and_a_case_no_longer_followed_are_not_refused(client, case, note):
    gate.restamp(case)
    held = gate.stamp(case)
    assert write(client, case, note, "A program's.").status_code == 200
    (case.tool_root / ".data" / "saves" / "stamp").unlink()  # what stopping to follow takes away
    assert write(client, case, note, "Mine.", held).status_code == 200


def test_what_changes_nothing_and_the_saves_themselves_pass_the_door(client, case):
    gate.restamp(case)
    old = {HEADER: gate.NONE}
    assert client.get(f"/api/cases/{case.id}/online", headers=old).status_code == 200
    assert client.post(f"/api/cases/{case.id}/online/look", headers=old).status_code != 412
    assert client.patch(f"/api/cases/{case.id}", json={"name": "Dune"}, headers=old).status_code == 412


def test_a_write_waits_while_a_save_comes_in_then_its_stamp_is_judged(client, case, note):
    held = client.get(f"/api/cases/{case.id}").json()["stamp"]
    answers = {}
    with gate.closed(case.id, lambda: None):
        going = [threading.Thread(target=lambda who=who, stamp=stamp: answers.update(
            {who: write(client, case, note, f"From {who}.", stamp).status_code})) for who, stamp in
            (("page", held), ("program", None))]
        for one in going:
            one.start()
        time.sleep(0.3)
        assert answers == {} and case.read_note(note) == "As found."
        gate.restamp(case)
    for one in going:
        one.join(20)
    assert answers == {"page": 412, "program": 200} and case.read_note(note) == "From program."


def test_the_writes_under_way_finish_before_the_door_closes(case, monkeypatch):
    assert gate.enter(case.id)
    order = []

    def last():
        time.sleep(0.2)
        order.append("write")
        gate.leave(case.id)

    going = threading.Thread(target=last)
    going.start()
    with gate.closed(case.id, lambda: None):
        order.append("closed")
        assert not gate.enter(case.id)
        with pytest.raises(SaveError, match="another save"), gate.closed(case.id, lambda: None):
            pass
        assert not gate.enter(case.id), "the second one leaves the door as it was"
    going.join()
    assert order == ["write", "closed"] and gate.enter(case.id)

    # one that never ends gives the analyst a sentence, and Stop is heard before that
    monkeypatch.setattr(gate, "PATIENCE", 0.1)
    with pytest.raises(SaveError, match="still being written"), gate.closed(case.id, lambda: None):
        pass

    def stop():
        raise InterruptedError

    with pytest.raises(InterruptedError), gate.closed(case.id, stop):
        pass
    gate.leave(case.id)
    assert gate.enter(case.id)
    gate.leave(case.id)
