"""Who or what a proof shows: the links and the statements it files, and the graph staying
the truth over what the proof remembers (``engine/proofseen.py``)."""

import json

import pytest

from azimut import layout
from azimut.engine import proofseen
from azimut.workspace import Case


class Desk:
    """One case, its brigade, its models and a proof saved over and over."""

    def __init__(self, client):
        self.client = client
        self.cid = client.post("/api/cases", json={"name": "Seen"}).json()["id"]
        self.brigade = self.entity("organization", "41st Brigade")
        self.other = self.entity("organization", "12th Regiment")
        self.tank = self.entity("equipment-type", "T-90M")
        self.radko = self.entity("person", "Radko Vescar")
        self.named = None

    def entity(self, type_, label):
        made = self.client.post(f"/api/cases/{self.cid}/entities", json={"type": type_, "label": label})
        assert made.status_code == 200, made.text
        return made.json()["id"]

    @property
    def case(self):
        return Case.open(self.cid)

    def save(self, seen=None, *, title="Kiln crossing", when="2026-03-14", **spec):
        body = {
            "title": title,
            "rename_from": self.named,
            "spec": {"panels": [], "shapes": [], "when": when, **spec, **({"seen": seen} if seen is not None else {})},
        }
        answer = self.client.post(f"/api/cases/{self.cid}/proofs", json=body)
        assert answer.status_code == 200, answer.text
        out = answer.json()
        self.named, self.proof = out["name"], out["id"]
        return out["seen"]

    def open(self):
        return self.client.get(f"/api/cases/{self.cid}/proofs/{self.named}").json()["seen"]

    def mentions(self):
        return {
            link["to"]: link for link in self.case.links_of(self.proof)
            if link["type"] == "mentions" and link["from"] == self.proof
        }

    def claims(self):
        ids = [link["from"] for link in self.case.links_of(self.proof) if link["type"] == "cites"]
        return self.case.entities_by_ids(ids)

    def ends(self, claim, type_):
        return [link["to"] for link in self.case.links_of(claim["id"]) if link["type"] == type_ and link["from"] == claim["id"]]


@pytest.fixture
def desk(client):
    return Desk(client)


def row(key, entity, **more):
    return {"key": key, "entity": entity, "of": None, "model": None, "count": None, "condition": "", **more}


def was(read):
    """A row as the composer sends it back: what it holds, and what it was shown."""
    return {**read, "was": {name: read[name] for name in ("entity", "of", "model", "count", "condition")}}


def test_a_person_seen_is_mentioned_by_the_proof(desk):
    done = desk.save([row("a", desk.radko)])
    assert set(desk.mentions()) == {desk.radko}
    assert desk.claims() == []
    assert done["filed"] == 1
    assert [(one["entity"], one["mine"]) for one in desk.open()] == [(desk.radko, True)]


def test_a_loss_is_a_dated_statement_of_the_unit_resting_on_the_proof(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")], whenZone="Europe/Paris")
    (claim,) = desk.claims()
    assert claim["label"] == "41st Brigade lost 3 × T-90M"
    attrs = claim["attrs"]
    assert (attrs["states"], attrs["count"], attrs["condition"]) == ("equipped-with", 3, "destroyed")
    assert (attrs["when"], attrs["when_zone"], attrs["time_role"]) == ("2026-03-14", "Europe/Paris", "observed")
    assert desk.ends(claim, "about") == [desk.brigade]
    assert desk.ends(claim, "joins") == [desk.tank]
    assert desk.ends(claim, "cites") == [desk.proof]
    (read,) = desk.open()
    assert (read["of"], read["count"], read["condition"], read["dated"]) == (desk.brigade, 3, "destroyed", "2026-03-14")


def test_the_wall_counts_what_a_proof_saw_among_the_unit_s_losses(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=2, condition="destroyed")])
    scene = desk.client.post(f"/api/cases/{desk.cid}/walls/scene", json={"roots": [desk.brigade]}).json()
    (said,) = scene["statements"]
    assert (said["states"], said["about"], said["joins"], said["count"]) == ("equipped-with", desk.brigade, desk.tank, 2)
    assert said["cites"] == [desk.proof]


def test_saving_again_files_nothing_twice(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed"), row("b", desk.radko)])
    first = ({one["id"] for one in desk.claims()}, {one["id"] for one in desk.mentions().values()})
    done = desk.save([was(one) for one in desk.open()])
    assert done["filed"] == done["dated"] == done["trashed"] == 0
    assert ({one["id"] for one in desk.claims()}, {one["id"] for one in desk.mentions().values()}) == first


def test_a_change_restates_the_same_statement(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    (before,) = desk.claims()
    (read,) = desk.open()
    desk.save([{**was(read), "count": 4, "of": desk.other}])
    (after,) = desk.claims()
    assert after["id"] == before["id"]
    assert after["attrs"]["count"] == 4
    assert desk.ends(after, "about") == [desk.other]
    assert after["label"] == "12th Regiment lost 4 × T-90M"


def test_a_row_taken_off_takes_its_link_and_sends_its_statement_to_the_trash(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed"), row("b", desk.radko)])
    done = desk.save([was(one) for one in desk.open() if one["key"] == "b"])
    assert done["trashed"] == 1
    assert desk.claims() == []
    assert set(desk.mentions()) == {desk.radko}
    trash = desk.client.get(f"/api/cases/{desk.cid}/trash").json()
    assert "41st Brigade lost 3 × T-90M" in json.dumps(trash, ensure_ascii=False)
    # and Undo in the composer files it again
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed"), row("b", desk.radko)])
    assert len(desk.claims()) == 1


def test_a_save_that_names_nobody_changes_nobody(desk):
    """A program or an import saves the proof without the list."""
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    desk.save(None)
    assert len(desk.claims()) == 1
    assert [one["count"] for one in desk.open()] == [3]


# -- the date -----------------------------------------------------------------


def test_the_statement_follows_the_proof_s_date(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    done = desk.save([was(one) for one in desk.open()], when="2026-03-16")
    assert done["dated"] == 1
    assert desk.claims()[0]["attrs"]["when"] == "2026-03-16"
    # even from a save that does not name who is seen
    desk.save(None, when="2026-03-18")
    assert desk.claims()[0]["attrs"]["when"] == "2026-03-18"


def test_an_undated_proof_states_no_date_and_gives_one_later(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, condition="destroyed")], when="")
    assert "when" not in desk.claims()[0]["attrs"]
    assert desk.open()[0]["dated"] is None
    desk.save([was(one) for one in desk.open()], when="2026-03-16")
    assert desk.claims()[0]["attrs"]["when"] == "2026-03-16"


def test_a_date_the_analyst_gave_the_statement_is_theirs(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    (claim,) = desk.claims()
    desk.case.update_entity(claim["id"], {"attrs": {"when": "2026-03-10"}})
    assert "dated" not in desk.open()[0]
    done = desk.save([was(one) for one in desk.open()], when="2026-03-16")
    assert done["dated"] == 0
    assert desk.claims()[0]["attrs"]["when"] == "2026-03-10"


# -- the graph is the truth ---------------------------------------------------


def test_a_link_taken_off_in_details_is_not_filed_again(desk):
    desk.save([row("a", desk.radko), row("b", desk.tank)])
    shown = desk.open()
    link = desk.mentions()[desk.radko]
    assert desk.client.delete(f"/api/cases/{desk.cid}/links/{link['id']}").status_code == 200
    # a composer open since before saves the list it still shows, twice
    for _ in range(2):
        done = desk.save([was(one) for one in shown])
        assert set(desk.mentions()) == {desk.tank}
        assert [one["entity"] for one in done["rows"]] == [desk.tank]
    # picked again, it is the analyst's
    desk.save([*(was(one) for one in desk.open()), row("c", desk.radko)])
    assert set(desk.mentions()) == {desk.tank, desk.radko}


def test_a_statement_deleted_in_details_is_not_filed_again(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    shown = desk.open()
    desk.client.post(f"/api/cases/{desk.cid}/entities/delete", json={"ids": [desk.claims()[0]["id"]]})
    done = desk.save([was(one) for one in shown])
    assert desk.claims() == []
    # the model is still seen in the proof, with nothing said of it
    assert [(one["entity"], one["of"], one["count"]) for one in done["rows"]] == [(desk.tank, None, None)]
    # what is said of it now is said by the analyst
    desk.save([{**was(done["rows"][0]), "of": desk.other}])
    assert desk.claims()[0]["label"] == "12th Regiment is equipped with T-90M"


def test_an_entity_deleted_leaves_the_list(desk):
    desk.save([row("a", desk.radko), row("b", desk.tank, of=desk.brigade, count=1, condition="damaged")])
    shown = desk.open()
    desk.client.post(f"/api/cases/{desk.cid}/entities/delete", json={"ids": [desk.radko, desk.brigade]})
    done = desk.save([was(one) for one in shown])
    assert [(one["entity"], one["of"]) for one in done["rows"]] == [(desk.tank, None)]
    assert desk.claims() == []


def test_what_the_analyst_changed_on_the_statement_survives_the_next_save(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    shown = desk.open()
    (claim,) = desk.claims()
    desk.case.update_entity(claim["id"], {
        "label": "Three tanks burnt at the crossing",
        "attrs": {"count": 5, "confidence": "probable", "method": "hull numbers"},
    })
    desk.save([was(one) for one in shown], when="2026-03-15")
    (after,) = desk.claims()
    assert after["label"] == "Three tanks burnt at the crossing"
    assert (after["attrs"]["count"], after["attrs"]["confidence"], after["attrs"]["method"]) == (5, "probable", "hull numbers")
    assert after["attrs"]["when"] == "2026-03-15"
    # and a change made in the composer next is the last word
    desk.save([{**was(one), "count": 3} for one in desk.open()])
    assert desk.claims()[0]["attrs"]["count"] == 3


def test_the_sentence_follows_a_name_corrected_and_then_a_count(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    desk.case.update_entity(desk.brigade, {"label": "41st Guards Brigade"})
    assert desk.claims()[0]["label"] == "41st Guards Brigade lost 3 × T-90M"
    desk.save([{**was(one), "count": 4} for one in desk.open()])
    assert desk.claims()[0]["label"] == "41st Guards Brigade lost 4 × T-90M"


def test_what_somebody_else_filed_is_listed_and_never_touched_or_doubled(desk):
    desk.save([])
    link = desk.client.post(
        f"/api/cases/{desk.cid}/links", json={"from_id": desk.proof, "to_id": desk.radko, "type": "mentions"}
    )
    assert link.status_code == 200, link.text
    made = desk.case.save_temporal_claim(
        entity_id=None, label="Seen on the road", by="user",
        attrs={"states": "equipped-with", "condition": "destroyed", "count": 2, "when": "2026-01-01"},
        connectors={"about": [desk.brigade], "joins": [desk.tank], "at": [], "cites": [desk.proof]},
    )
    shown = desk.open()
    assert {(one["entity"], one["mine"]) for one in shown} == {(desk.tank, False), (desk.radko, False)}
    # saved with the list as shown, without it, and with the same loss said again
    for seen in (
        [was(one) for one in shown], [],
        [row("a", desk.tank, of=desk.brigade, count=9, condition="destroyed"), row("b", desk.radko)],
    ):
        desk.save(seen, when="2026-03-16")
        (claim,) = desk.claims()
        assert claim["id"] == made["entity"]["id"]
        assert (claim["attrs"]["count"], claim["attrs"]["when"]) == (2, "2026-01-01")
        assert desk.mentions()[desk.radko]["id"] == link.json()["id"]
    desk.save([])
    assert desk.mentions()[desk.radko]["id"] == link.json()["id"]


def test_a_statement_resting_on_something_else_too_only_leaves_this_proof(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    (claim,) = desk.claims()
    page = desk.entity("bookmark", "Tally page")
    desk.case.add_link(claim["id"], page, "cites", by="user")
    done = desk.save([])
    assert done["trashed"] == 0 and desk.claims() == []
    kept = desk.case.get_entity(claim["id"])
    assert proofseen.SEEN_IN not in kept["attrs"] or kept["attrs"][proofseen.SEEN_IN] is None
    assert desk.ends(kept, "cites") == [page]


def test_a_merge_is_followed(desk):
    twin = desk.entity("person", "R. Vescar")
    desk.save([row("a", twin)])
    shown = desk.open()
    merged = desk.client.post(f"/api/cases/{desk.cid}/entities/{desk.radko}/merge", json={"other": twin})
    assert merged.status_code == 200, merged.text
    assert [one["entity"] for one in desk.open()] == [desk.radko]
    desk.save([was(one) for one in shown])
    assert set(desk.mentions()) == {desk.radko}


# -- a named vehicle ----------------------------------------------------------


def test_a_named_vehicle_lost_is_whose_it_is_and_one_more_loss_of_its_model(desk):
    truck = desk.entity("vehicle", "White pickup")
    done = desk.save([row("a", truck, of=desk.brigade, model=desk.tank, condition="destroyed")])
    said = {one["attrs"].get("states"): one for one in desk.claims()}
    assert set(said) == {"uses", "equipped-with"}
    assert said["uses"]["label"] == "41st Brigade uses White pickup"
    assert said["uses"]["attrs"]["condition"] == "destroyed"
    assert said["equipped-with"]["attrs"]["count"] == 1
    assert desk.ends(said["equipped-with"], "joins") == [desk.tank]
    (read,) = done["rows"]
    assert (read["entity"], read["model"], read["of"], read["condition"]) == (truck, desk.tank, desk.brigade, "destroyed")
    # intact after all: it is still theirs, and no longer a loss
    desk.save([{**was(read), "condition": ""}])
    assert [one["attrs"].get("states") for one in desk.claims()] == ["uses"]


def test_a_thing_with_no_known_owner_is_counted_for_itself(desk):
    desk.save([row("a", desk.tank, count=2, condition="abandoned")])
    (claim,) = desk.claims()
    assert "states" not in claim["attrs"] and claim["label"] == "2 × T-90M, abandoned"
    assert desk.ends(claim, "about") == [desk.tank]
    (read,) = desk.open()
    assert (read["count"], read["condition"]) == (2, "abandoned")


# -- the proof itself ---------------------------------------------------------


def test_it_survives_a_rename(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    (before,) = desk.claims()
    desk.save([was(one) for one in desk.open()], title="Kiln crossing, east bank")
    assert [one["id"] for one in desk.claims()] == [before["id"]]
    assert [one["count"] for one in desk.open()] == [3]


def test_it_goes_to_the_trash_and_back_with_the_proof(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed"), row("b", desk.radko)])
    desk.client.delete(f"/api/cases/{desk.cid}/proofs/{desk.named}")
    (trashed,) = desk.client.get(f"/api/cases/{desk.cid}/trash").json()["groups"]
    back = desk.client.post(f"/api/cases/{desk.cid}/trash/{trashed['id']}/restore")
    assert back.status_code == 200, back.text
    assert [(one["entity"], one["count"], one["mine"]) for one in desk.open()] == [
        (desk.tank, 3, True), (desk.radko, None, True),
    ]


def test_the_spec_keeps_the_order_and_the_picture_stays_current(desk):
    desk.save([row("b", desk.radko), row("a", desk.tank)])
    assert [one["key"] for one in desk.open()] == ["b", "a"]
    path = desk.case.resolve_inside(layout.proof_spec_rel(desk.named))
    held = json.loads(path.read_text(encoding="utf-8"))
    assert "picture_behind" not in held
    assert [one["key"] for one in held["seen"]] == ["b", "a"]


@pytest.mark.parametrize("bad", [
    "nobody",
    [{"entity": "e1"}],
    [{"key": "a/b", "entity": "e1"}],
    [{"key": "a", "entity": ""}],
    [{"key": "a", "entity": "e1", "count": 0}],
    [{"key": "a", "entity": "e1", "count": True}],
    [{"key": "a", "entity": "e1", "condition": "captured"}],
    [{"key": "a", "entity": "e1"}, {"key": "a", "entity": "e2"}],
    [{"key": f"k{i}", "entity": "e1"} for i in range(proofseen.MAX_ROWS + 1)],
])
def test_a_list_that_does_not_read_is_refused_before_anything_is_written(desk, bad):
    answer = desk.client.post(
        f"/api/cases/{desk.cid}/proofs", json={"title": "Bad", "spec": {"panels": [], "shapes": [], "seen": bad}}
    )
    assert answer.status_code == 422
    assert desk.client.get(f"/api/cases/{desk.cid}/proofs").json() == []


def test_a_row_naming_something_that_cannot_be_seen_is_left_out(desk):
    page = desk.entity("bookmark", "A page")
    done = desk.save([row("a", page), row("b", "e_nowhere"), row("c", desk.tank, of=page, count=1)])
    assert [(one["entity"], one["of"]) for one in done["rows"]] == [(desk.tank, None)]


# -- a loss already counted -------------------------------------------------------------


def lost(desk, when="2026-03-12", count=3, condition="destroyed", **more):
    """A loss somebody counted from another source."""
    made = desk.client.post(f"/api/cases/{desk.cid}/timeline/claims", json={
        "statement": "41st Brigade lost 3 × T-90M", "states": "equipped-with", "about": [desk.brigade], "joins": [desk.tank],
        "count": count, "condition": condition, "when": when, **more,
    })
    assert made.status_code == 200, made.text
    return made.json()["entity"]["id"]


def near(desk, when="2026-03-14", **more):
    answer = desk.client.get(f"/api/cases/{desk.cid}/losses-near", params={"unit": desk.brigade, "model": desk.tank, "when": when, **more})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_a_loss_of_the_same_week_is_named_the_nearest_first(desk):
    source = desk.entity("bookmark", "Tamsin Rook’s thread")
    first = lost(desk, cites=[source])
    second = lost(desk, when="2026-03-13", count=None)
    april = lost(desk, when="2026-04-02")
    lost(desk, count=14, condition=None)
    assert near(desk) == [
        {"id": second, "count": None, "condition": "destroyed", "when": "2026-03-13", "from": None},
        {"id": first, "count": 3, "condition": "destroyed", "when": "2026-03-12", "from": "Tamsin Rook’s thread"},
    ]
    # a month may be any of its days, the 31st too
    march = [one["id"] for one in near(desk, when="2026-03")]
    assert set(march[:2]) == {first, second}
    assert march[2:] == [april]
    assert near(desk, when="") == []
    assert near(desk, when="2026-05-01") == []


def test_a_loss_ruled_out_or_resting_on_this_proof_is_not_another(desk):
    lost(desk, confidence="refuted")
    desk.save([row("a", desk.tank, of=desk.brigade, count=3, condition="destroyed")])
    assert near(desk, proof=desk.proof) == []
    assert len(near(desk)) == 1


def test_the_same_loss_takes_the_proof_as_a_source_and_is_counted_once(desk):
    known = lost(desk)
    done = desk.save([row("a", desk.tank, of=desk.brigade, count=2, condition="destroyed", same=known)])
    assert [claim["id"] for claim in desk.claims()] == [known]
    assert desk.claims()[0]["attrs"]["count"] == 3
    assert set(desk.mentions()) == {desk.tank}
    (held,) = done["rows"]
    assert (held["mine"], held["key"], held["count"]) == (False, f"held-{known}", 3)
    # the next save files nothing more
    assert desk.save([])["rows"] == [held]


def test_a_loss_already_filed_joins_the_one_it_was(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=2, condition="destroyed")])
    (own,) = desk.claims()
    known = lost(desk)
    (shown,) = desk.open()
    done = desk.save([{**was(shown), "same": known}])
    assert done["trashed"] == 1
    assert [claim["id"] for claim in desk.claims()] == [known]
    assert desk.case.get_entity(own["id"]) is None
    assert set(desk.mentions()) == {desk.tank}


def test_a_vehicle_stays_listed_when_its_loss_was_already_counted(desk):
    known = lost(desk, condition="damaged")
    truck = desk.entity("vehicle", "Hull 214")
    asked = row("a", truck, of=desk.brigade, model=desk.tank, condition="damaged", same=known)
    done = desk.save([asked])
    assert [one["entity"] for one in done["rows"] if one["mine"]] == [truck]
    counting = [claim for claim in desk.claims() if claim["attrs"]["states"] == "equipped-with"]
    assert [claim["id"] for claim in counting] == [known]
    desk.save([was(done["rows"][0])], when="2026-03-15")
    assert [claim["id"] for claim in desk.claims() if claim["attrs"]["states"] == "equipped-with"] == [known]


def test_a_loss_that_says_something_else_now_is_not_joined(desk):
    known = lost(desk)
    desk.client.patch(f"/api/cases/{desk.cid}/timeline/claims/{known}", json={"about": [desk.other]})
    desk.save([row("a", desk.tank, of=desk.brigade, count=2, condition="destroyed", same=known)])
    assert [desk.ends(claim, "about") for claim in desk.claims()] == [[desk.brigade]]


# -- the proofs a thing is seen in ------------------------------------------------------


def showing(desk, entity):
    answer = desk.client.get(f"/api/cases/{desk.cid}/entities/{entity}/proofs")
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_a_thing_lists_the_proofs_it_is_seen_in_with_their_day_and_place(desk):
    desk.save([row("a", desk.tank, of=desk.brigade, count=2, condition="destroyed"), row("b", desk.radko)], points=[{"coords": "48.1, 37.2", "label": "kiln", "pov": False}])
    (one,) = showing(desk, desk.radko)
    assert (one["label"], one["when"], one["seen"]) == ("Kiln crossing", "2026-03-14", True)
    assert one["attrs"]["spec"].endswith(".json")
    assert len(one["places"]) == 1 and one["places"][0]["label"]
    # a unit named only by the statement the proof supports is not said to be on the picture
    (cited,) = showing(desk, desk.brigade)
    assert cited["seen"] is False
    assert showing(desk, desk.other) == []
    assert desk.client.get(f"/api/cases/{desk.cid}/entities/nobody/proofs").status_code == 404
