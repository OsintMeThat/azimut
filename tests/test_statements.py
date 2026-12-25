"""What a Claim may state between two things: filed, changed, refused and kept whole.

The names are invented, like everywhere in these tests.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from azimut.engine import entities
from azimut.engine import links as link_engine
from azimut.engine import statements
from azimut.workspace import Case


@pytest.fixture
def wall(client):
    """A case with two brigades, a battalion, two people, a place, a model and a lorry."""
    cid = client.post("/api/cases", json={"name": "Orsenian Army"}).json()["id"]

    def add(type_, label, status="confirmed", **attrs):
        answer = client.post(
            f"/api/cases/{cid}/entities",
            json={"type": type_, "label": label, "attrs": attrs, "status": status},
        )
        assert answer.status_code == 200, answer.text
        return answer.json()["id"]

    ids = {
        "b12": add("organization", "12th Brigade", echelon="brigade"),
        "b41": add("organization", "41st Brigade", echelon="brigade"),
        "bn3": add("organization", "3rd Battalion", echelon="battalion"),
        "radko": add("person", "Radko Vescar"),
        "oren": add("person", "Oren Falk"),
        "sarne": add("place", "Sarne barracks", lat=1.0, lon=2.0, kind="barracks"),
        "ifv": add("equipment-type", "BMP-2"),
        "lorry": add("vehicle", "White tipper"),
        "page": add("bookmark", "A page", url="https://example.org/a"),
    }

    class Wall:
        case_id = cid
        claims = f"/api/cases/{cid}/timeline/claims"
        case = Case.open(cid)
        __getitem__ = staticmethod(ids.__getitem__)
        new = staticmethod(add)

        def say(self, statement="It says so", **body):
            return client.post(self.claims, json={"statement": statement, **body})

        def said(self, **body):
            answer = self.say(**body)
            assert answer.status_code == 200, answer.text
            return answer.json()

        def change(self, claim_id, **body):
            return client.patch(f"{self.claims}/{claim_id}", json=body)

        def ends(self, claim_id):
            return {
                (link["type"], link["to"])
                for link in self.case.links_of(claim_id) if link["from"] == claim_id
            }

    return Wall()


# -- the registry -------------------------------------------------------------


def test_every_statement_reads_as_the_choice_the_claim_declares():
    """The field's choices and the registry are one list, and a dated tie joins exactly
    what the undated one does, or the wall would hold ties only one of the two can say."""
    assert [(entry.states, entry.called) for entry in statements.STATEMENT_TYPES] == list(entities.CLAIM_STATES)
    for entry in statements.STATEMENT_TYPES:
        assert entry.hint and not entry.hint.endswith(".") and len(entry.hint) <= 100, entry.states
        assert entry.target in {"joins", "at", "value"}
        # there is one at a time, and then "none" is an answer; a name always says itself
        assert bool(entry.none) == (entry.one and entry.target != "value"), entry.states
        assert not (entry.words and entry.kinds), entry.states
        # read from its other end, a tie says something there too
        assert bool(entry.inverse) == (entry.link is None and entry.target != "value"), entry.states
        if entry.link is None:
            continue
        verb = link_engine.relation_type(entry.link)
        assert verb is not None
        ends = (verb.from_types, verb.to_types)
        assert (entry.about, entry.to) == (ends if entry.subject == "from" else ends[::-1]), entry.states
        assert entry.both == verb.symmetric
        # what one says in a word, the other does
        assert bool(entry.words or entry.kinds) == bool(verb.qualifier), entry.states
        assert [(kind.value, kind.label, kind.about) for kind in entry.kinds] == list(verb.qualifiers)


def test_the_front_reads_the_statements_from_the_server(client):
    rows = {row["states"]: row for row in client.get("/api/cases/statement-types").json()}
    assert rows["led-by"] == {
        "states": "led-by", "name": "is led by", "label": "is led by", "inverse_label": "",
        "hint": "who commands or runs it, from that day",
        "about": ["organization"], "target": "joins", "to": ["person"], "one": True,
        "none": "has no known leader", "link": "leads", "subject": "to", "both": False,
        "words": True, "stopped": "stopped being led by", "moment": False, "kinds": [],
    }
    assert rows["based-at"]["target"] == "at" and rows["based-at"]["to"] == ["place"]
    assert [(kind["value"], kind["one"], kind["about"]) for kind in rows["based-at"]["kinds"]] == [
        ("home", True, ["person"]), ("work", False, ["person"]), ("site", False, ["organization"]),
    ]
    assert [row["states"] for row in rows.values() if row["moment"]] == ["seen-at"]
    # a name, an ending, a sighting and a count have no day they stopped
    assert [row["states"] for row in rows.values() if not row["stopped"]] == [
        "seen-at", "named", "ended", "equipped-with",
    ]
    assert rows["named"]["target"] == "value" and rows["named"]["to"] == []
    assert rows["partner-of"]["both"] is True
    # what a picker calls it is not always how it reads between its two ends
    assert (rows["ended"]["name"], rows["ended"]["label"]) == ("ended", "was merged into")


#: The sentences, held to the ones a form shows while it is filled.
READINGS = json.loads(
    (Path(__file__).parents[1] / "frontend" / "src" / "lib" / "statementReading.fixture.json").read_text("utf-8")
)


@pytest.mark.parametrize("row", READINGS["rows"], ids=lambda row: row["reads"])
def test_a_statement_reads_as_the_sentence_the_form_shows(row):
    entry = statements.statement_type(row["states"])
    assert entry is not None
    assert statements.reading(
        entry, row["subject"], row["other"], row.get("condition", ""),
        value=row.get("value", ""), count=row.get("count"), ends=row.get("ends", False),
    ) == row["reads"]


def test_every_statement_has_a_sentence_in_the_shared_rows():
    assert {row["states"] for row in READINGS["rows"]} == {entry.states for entry in statements.STATEMENT_TYPES}


# -- filing one ----------------------------------------------------------------


def test_a_dated_tie_is_filed_whole_and_read_back(wall):
    body = wall.said(
        statement="3rd Battalion is part of 41st Brigade", states="part-of",
        about=[wall["bn3"]], joins=[wall["b41"]], cites=[wall["page"]],
        when="2026-03-14", confidence="probable",
    )
    assert body["entity"]["attrs"]["states"] == "part-of"
    assert {(link["type"], link["to"]) for link in body["links"]} == {
        ("about", wall["bn3"]), ("joins", wall["b41"]), ("cites", wall["page"]),
    }
    row = body["temporal"]
    assert (row["states"], row["value"]) == ("part-of", None)
    assert row["joins"] == [wall["b41"]]
    assert row["joined_entities"] == [{"id": wall["b41"], "label": "41st Brigade", "type": "organization"}]


@pytest.mark.parametrize(
    ("states", "about", "end"),
    [
        ("led-by", "b41", {"joins": "oren"}),
        ("based-at", "radko", {"at": "sarne"}),
        ("based-at", "radko", {"at": "sarne", "value": "home"}),
        ("based-at", "b12", {"at": "sarne", "value": "site"}),
        ("based-at", "lorry", {"at": "sarne"}),
        ("seen-at", "lorry", {"at": "sarne"}),
        ("seen-at", "radko", {"at": "sarne"}),
        ("named", "b12", {"value": "Guards Brigade"}),
        ("ended", "b12", {"joins": "b41"}),
        ("ended", "b12", {"condition": "destroyed"}),
        ("member-of", "radko", {"joins": "b12", "value": "accountant"}),
        ("member-of", "radko", {"joins": "b12", "ends": True, "when": "2026-05"}),
        ("parent-of", "radko", {"joins": "oren"}),
        ("partner-of", "radko", {"joins": "oren"}),
        ("associated-with", "radko", {"joins": "b12"}),
        ("owns", "b12", {"joins": "lorry"}),
        ("uses", "radko", {"joins": "lorry"}),
        ("equipped-with", "bn3", {"joins": "ifv", "count": 2, "condition": "destroyed"}),
    ],
)
def test_each_kind_of_statement_takes_its_two_ends(wall, states, about, end):
    named = {
        key: [wall[value]] if key in ("joins", "at") else value for key, value in end.items()
    }
    body = wall.said(states=states, about=[wall[about]], **named)
    assert body["entity"]["attrs"]["states"] == states


@pytest.mark.parametrize("states", ["part-of", "led-by", "based-at", "ended"])
def test_no_other_end_is_an_answer_where_a_thing_has_one_at_a_time(wall, states):
    body = wall.said(states=states, about=[wall["b41"]], when="2026-06-06")
    assert body["temporal"]["joins"] == [] and body["temporal"]["places"] == []


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ({"states": "part-of", "about": ["radko"], "joins": ["b41"]},
         "“is part of” is said of an organization, and “Radko Vescar” is a person"),
        ({"states": "part-of", "about": ["bn3"], "joins": ["sarne"]}, "cannot be the object of 'joins'"),
        ({"states": "led-by", "about": ["b41"], "joins": ["b12"]},
         "“is led by” ends at a person, and “12th Brigade” is an organization"),
        ({"states": "based-at", "about": ["b41"], "joins": ["b12"]},
         "the other end of “is based at” is its place, not a second subject"),
        ({"states": "part-of", "about": ["bn3", "b12"], "joins": ["b41"]},
         "a claim that states “is part of” is about one organization, and this one names 2"),
        ({"states": "part-of", "joins": ["b41"]}, "and this one names none"),
        ({"states": "part-of", "about": ["bn3"], "joins": ["b41", "b12"]},
         "“is part of” has one other end, and this claim names 2"),
        ({"states": "member-of", "about": ["radko"]}, "“is a member of” needs its other end, an organization"),
        ({"states": "part-of", "about": ["bn3"], "joins": ["bn3"]}, "a claim cannot tie a thing to itself"),
        ({"states": "named", "about": ["b12"]}, "say the new name the claim gives"),
        ({"states": "part-of", "about": ["bn3"], "joins": ["b41"], "value": "x"},
         "“is part of” takes no words of its own"),
        ({"about": ["bn3"], "joins": ["b41"]}, "say what the claim states between its two ends"),
        ({"about": ["bn3"], "value": "Guards"}, "say what the claim states: those words are of a tie"),
        ({"about": ["bn3"], "ends": True, "when": "2026-05-01"}, "say what the claim states"),
        ({"states": "owns", "about": ["radko"], "joins": ["lorry"], "value": "x" * 201},
         "what the tie is takes at most 200 characters"),
        ({"states": "based-at", "about": ["b41"], "at": ["sarne"], "value": "home"},
         "“lives at” is not said of “41st Brigade”"),
        ({"states": "based-at", "about": ["radko"], "at": ["sarne"], "value": "office"},
         "'office' is not one of home, work, site"),
        ({"states": "based-at", "about": ["radko"], "value": "work"}, "“works at” needs its other end, a place"),
        ({"states": "seen-at", "about": ["radko"]}, "“was seen at” needs its other end, a place"),
        ({"states": "seen-at", "about": ["ifv"], "at": ["sarne"]}, "“was seen at” is said of"),
        ({"states": "part-of", "about": ["bn3"], "joins": ["b41"], "ends": True}, "say the day it stopped"),
        ({"states": "part-of", "about": ["bn3"], "ends": True, "when": "2026-05-01"},
         "say what it stopped: the claim names no other end"),
        ({"states": "part-of", "about": ["bn3"], "joins": ["b41"], "ends": True, "when": "2026-04/2026-05"},
         "it stopped on one day: an interval already says when it began"),
        *(({"states": states, **said, "ends": True, "when": "2026-05-01"}, "is not something that stops")
          for states, said in (
              ("named", {"about": ["b12"], "value": "Guards"}), ("ended", {"about": ["b12"]}),
              ("seen-at", {"about": ["bn3"], "at": ["sarne"]}), ("equipped-with", {"about": ["bn3"], "joins": ["ifv"]}),
          )),
        ({"states": "commands", "about": ["b41"]}, "'states' must be one of"),
        ({"states": "ended", "about": ["radko"]}, "a person does not end: the day goes in their “Died” field"),
        ({"states": "ended", "about": ["b41"], "condition": "damaged"},
         "“ended” says it was destroyed, or gives no condition"),
    ],
)
def test_a_statement_that_does_not_fit_says_what_would(wall, body, reason):
    before = len(wall.case.list_entities())
    named = {key: [wall[one] for one in value] if isinstance(value, list) else value for key, value in body.items()}
    answer = wall.say(**named)
    assert answer.status_code == 400
    assert reason in answer.json()["detail"]
    assert len(wall.case.list_entities()) == before


def test_a_claim_that_states_nothing_is_the_claim_it_always_was(wall):
    body = wall.said(about=[wall["bn3"], wall["b41"]], at=[wall["sarne"]], count=2)
    assert "states" not in body["entity"]["attrs"] and "value" not in body["entity"]["attrs"]
    assert "states" not in body["temporal"]
    assert body["entity"]["provenance"]["status"] == "confirmed"


def test_the_other_end_can_be_named_for_the_first_time_with_the_statement(wall):
    body = wall.said(
        states="led-by", about=[wall["b41"]],
        create=[{"slot": "joins", "type": "person", "label": "Tilda Maren"}],
    )
    assert body["created"][0]["slot"] == "joins"
    refused = wall.say(
        states="led-by", about=[wall["b41"]],
        create=[{"slot": "joins", "type": "vehicle", "label": "A car"}],
    )
    assert refused.status_code == 400
    assert not wall.case.find_entity(attr="label", value="A car")
    assert "A car" not in [entity["label"] for entity in wall.case.list_entities()]


# -- changing one --------------------------------------------------------------


def test_a_change_is_judged_with_the_ends_the_claim_already_has(wall):
    claim = wall.said(states="part-of", about=[wall["bn3"]], joins=[wall["b41"]])["entity"]["id"]

    refused = wall.change(claim, states="led-by")
    assert refused.status_code == 400
    assert "ends at a person" in refused.json()["detail"]

    moved = wall.change(claim, joins=[wall["b12"]], when="2026-04-01")
    assert moved.status_code == 200
    assert ("joins", wall["b12"]) in wall.ends(claim) and ("joins", wall["b41"]) not in wall.ends(claim)
    none = wall.change(claim, joins=[])
    assert none.json()["temporal"]["joins"] == []

    both = wall.change(claim, states="led-by", joins=[wall["oren"]])
    assert both.json()["temporal"]["states"] == "led-by"
    # an ordinary claim again, its other end among its subjects
    plain = wall.change(claim, states=None, about=[wall["bn3"], wall["oren"]], joins=[])
    assert plain.status_code == 200
    assert "states" not in plain.json()["temporal"]


def test_a_new_name_leaves_with_the_claim_that_gave_it(wall):
    claim = wall.said(states="named", about=[wall["b12"]], value="Guards Brigade")["entity"]["id"]
    changed = wall.change(claim, states="part-of", joins=[wall["b41"]])
    assert changed.status_code == 200
    assert "value" not in changed.json()["entity"]["attrs"]


def test_the_words_of_a_tie_leave_with_it_and_a_day_it_stopped_too(wall):
    claim = wall.said(
        states="member-of", about=[wall["radko"]], joins=[wall["b12"]], value="accountant",
        ends=True, when="2026-05-01",
    )
    assert claim["temporal"]["value"] == "accountant" and claim["temporal"]["ends"] is True
    said = wall.change(claim["entity"]["id"], states="associated-with").json()
    assert not {"value", "ends"} & set(said["entity"]["attrs"])
    assert wall.change(claim["entity"]["id"], value="cousin").json()["temporal"]["value"] == "cousin"
    assert "value" not in wall.change(claim["entity"]["id"], value="").json()["entity"]["attrs"]


# -- its sentence ----------------------------------------------------------------


def test_a_tie_filed_without_a_sentence_writes_its_own(client, wall):
    def file(**body):
        answer = client.post(wall.claims, json=body)
        assert answer.status_code == 200, answer.text
        return answer.json()["entity"]["label"]

    assert file(states="based-at", about=[wall["radko"]], at=[wall["sarne"]], value="home") == (
        "Radko Vescar lives at Sarne barracks"
    )
    assert file(states="equipped-with", about=[wall["bn3"]], joins=[wall["ifv"]], count=2, condition="destroyed") == (
        "3rd Battalion lost 2 × BMP-2"
    )
    # the subject and the other end named for the first time are in it too
    assert file(
        states="led-by", create=[
            {"slot": "about", "type": "organization", "label": "9th Regiment"},
            {"slot": "joins", "type": "person", "label": "Tilda Maren"},
        ],
    ) == "9th Regiment is led by Tilda Maren"
    refused = client.post(wall.claims, json={"about": [wall["radko"]]})
    assert (refused.status_code, refused.json()["detail"]) == (400, "a Claim statement cannot be empty")


def test_a_written_sentence_follows_what_it_is_made_of(client, wall):
    """Every surface shows the claim's label, so a name corrected in Details has to reach
    it, on the Timeline as well."""
    claim = client.post(wall.claims, json={
        "states": "led-by", "about": [wall["b41"]], "joins": [wall["oren"]], "when": "2026-05-09",
    }).json()["entity"]["id"]

    def reads():
        rows = client.get(f"/api/cases/{wall.case_id}/timeline?limit=50").json()["items"]
        label = Case.open(wall.case_id).get_entity(claim)["label"]
        assert [row["label"] for row in rows if row["owner_id"] == claim] == [label]
        return label

    def rename(who, label):
        answer = client.patch(f"/api/cases/{wall.case_id}/entities/{wall[who]}", json={"label": label})
        assert answer.status_code == 200, answer.text

    rename("oren", "Oren Falke")
    assert reads() == "41st Brigade is led by Oren Falke"
    rename("b41", "41st Mechanized Brigade")
    assert reads() == "41st Mechanized Brigade is led by Oren Falke"

    assert wall.change(claim, value="acting").status_code == 200
    assert reads() == "41st Mechanized Brigade is led by Oren Falke, acting"
    assert wall.change(claim, joins=[wall["radko"]], value=None, ends=True).status_code == 200
    assert reads() == "41st Mechanized Brigade stopped being led by Radko Vescar"

    # changed by the form every entity has, it follows too
    route = f"/api/cases/{wall.case_id}/entities/{claim}"
    changed = client.patch(route, json={"attrs": {"ends": None}})
    assert changed.json()["label"] == "41st Mechanized Brigade is led by Radko Vescar" == reads()


def test_a_tie_in_its_own_words_follows_a_name_from_either_end(client, wall):
    made = client.post(wall.claims, json={
        "states": "associated-with", "about": [wall["oren"]], "joins": [wall["radko"]], "value": "brother of",
    }).json()["entity"]
    assert made["label"] == "Oren Falk, brother of Radko Vescar"
    for who, label, reads in (
        ("radko", "Radko Vescari", "Oren Falk, brother of Radko Vescari"),
        ("oren", "Oren Falke", "Oren Falke, brother of Radko Vescari"),
    ):
        answer = client.patch(f"/api/cases/{wall.case_id}/entities/{wall[who]}", json={"label": label})
        assert answer.status_code == 200, answer.text
        assert Case.open(wall.case_id).get_entity(made["id"])["label"] == reads


def test_a_typed_sentence_is_left_as_typed_until_it_is_given_back(client, wall):
    claim = wall.said(
        statement="Falk took the 41st over", states="led-by", about=[wall["b41"]], joins=[wall["oren"]],
    )["entity"]["id"]

    def label():
        return Case.open(wall.case_id).get_entity(claim)["label"]

    client.patch(f"/api/cases/{wall.case_id}/entities/{wall['oren']}", json={"label": "Oren Falke"})
    wall.change(claim, value="acting", when="2026-05")
    assert label() == "Falk took the 41st over"
    assert wall.change(claim, statement="").json()["entity"]["label"] == "41st Brigade is led by Oren Falke, acting"
    # an ordinary claim has no sentence of its own to give back
    plain = wall.said(about=[wall["b41"]])["entity"]["id"]
    assert wall.change(plain, statement="").status_code == 400
    # and one that stops stating anything keeps the words it had
    assert wall.change(claim, states=None, joins=[]).json()["entity"]["label"] == "41st Brigade is led by Oren Falke, acting"


def test_a_merge_gives_the_sentence_the_name_that_stays_and_an_undo_gives_it_back(client, wall):
    twin = wall.new("person", "O. Falk")
    claim = client.post(wall.claims, json={"states": "led-by", "about": [wall["b41"]], "joins": [twin]}).json()["entity"]
    assert claim["label"] == "41st Brigade is led by O. Falk"

    def label():
        return Case.open(wall.case_id).get_entity(claim["id"])["label"]

    merged = client.post(f"/api/cases/{wall.case_id}/entities/{wall['oren']}/merge", json={"other": twin})
    assert merged.status_code == 200, merged.text
    assert label() == "41st Brigade is led by Oren Falk"
    undone = client.post(f"/api/cases/{wall.case_id}/merges/{merged.json()['merge']}/undo")
    assert undone.status_code == 200, undone.text
    assert label() == "41st Brigade is led by O. Falk"


def test_an_end_is_not_taken_off_by_its_connector(client, wall):
    """Off, the battalion would read as under nobody: a finding nobody made."""
    claim = wall.said(states="part-of", about=[wall["bn3"]], joins=[wall["b41"]], cites=[wall["page"]])
    links = {link["type"]: link["id"] for link in claim["links"]}
    base = f"/api/cases/{wall.case_id}/links"
    for end in ("about", "joins"):
        refused = client.delete(f"{base}/{links[end]}")
        assert refused.status_code == 400
        assert "change what it states, or delete the claim" in refused.json()["detail"]
        assert client.patch(f"{base}/{links[end]}", json={"type": "about" if end == "joins" else "joins"}).status_code == 400
    assert client.delete(f"{base}/{links['cites']}").status_code == 200


def test_a_connector_added_alone_still_has_to_fit(client, wall):
    claim = wall.said(states="led-by", about=[wall["b41"]])["entity"]["id"]
    plain = wall.said(about=[wall["b41"]])["entity"]["id"]

    def link(from_id, to_id, type_):
        return client.post(
            f"/api/cases/{wall.case_id}/links", json={"from_id": from_id, "to_id": to_id, "type": type_}
        )

    assert link(claim, wall["b12"], "about").status_code == 400
    assert link(claim, wall["b12"], "joins").status_code == 400
    assert link(claim, wall["oren"], "joins").status_code == 200
    assert link(claim, wall["radko"], "joins").status_code == 400
    # where it was seen is a place beside the tie, not one of its ends
    assert link(claim, wall["sarne"], "at").status_code == 200
    # and an ordinary claim has subjects, never an other end
    assert link(plain, wall["oren"], "joins").status_code == 400
    assert link(plain, wall["oren"], "about").status_code == 200


def test_the_entity_route_cannot_state_what_the_claim_route_refuses(client, wall):
    base = f"/api/cases/{wall.case_id}/entities"
    alone = client.post(base, json={"type": "claim", "label": "It moved", "attrs": {"states": "part-of"}})
    assert alone.status_code == 400
    claim = wall.said(states="part-of", about=[wall["bn3"]], joins=[wall["b41"]])["entity"]["id"]
    assert client.patch(f"{base}/{claim}", json={"attrs": {"states": "led-by"}}).status_code == 400
    assert client.patch(f"{base}/{claim}", json={"attrs": {"method": "Seen on a sign"}}).status_code == 200


# -- proposals -----------------------------------------------------------------


def test_a_program_files_a_statement_that_waits(wall):
    unit = wall.new("organization", "5th Battalion", status="suggested")
    body = wall.said(states="part-of", about=[unit], joins=[wall["b41"]], status="suggested")
    claim = body["entity"]["id"]
    assert body["entity"]["provenance"]["status"] == "suggested"
    assert body["temporal"]["status"] == "suggested"
    assert {link["provenance"]["status"] for link in body["links"]} == {"suggested"}

    # a field changed on a proposal leaves it one
    assert wall.change(claim, confidence="possible").json()["entity"]["provenance"]["status"] == "suggested"

    kept = wall.change(claim, status="confirmed").json()
    assert kept["entity"]["provenance"]["status"] == "confirmed"
    assert {link["provenance"]["status"] for link in kept["links"]} == {"confirmed"}
    assert wall.case.get_entity(unit)["provenance"]["status"] == "confirmed"

    # and the keep can be taken back
    wall.change(claim, status="suggested")
    assert {
        link["provenance"]["status"] for link in wall.case.links_of(claim) if link["from"] == claim
    } == {"suggested"}


def test_the_subjects_a_program_names_wait_with_its_statement(wall):
    body = wall.said(
        states="led-by", about=[wall["b41"]], status="suggested",
        create=[{"slot": "joins", "type": "person", "label": "Tilda Maren"}],
    )
    assert wall.case.get_entity(body["created"][0]["id"])["provenance"]["status"] == "suggested"


def test_keeping_a_unit_does_not_keep_what_was_proposed_about_it(client, wall):
    unit = wall.new("organization", "5th Battalion", status="suggested")
    claim = wall.said(states="part-of", about=[unit], joins=[wall["b41"]], status="suggested")["entity"]["id"]
    client.patch(f"/api/cases/{wall.case_id}/entities/{unit}", json={"status": "confirmed"})
    assert wall.case.get_entity(claim)["provenance"]["status"] == "suggested"
    assert {link["provenance"]["status"] for link in wall.case.links_of(claim)} == {"suggested"}


def test_keeping_a_statement_leaves_the_one_it_contradicts_waiting(client, wall):
    one = wall.said(states="part-of", about=[wall["bn3"]], joins=[wall["b41"]], status="suggested")["entity"]["id"]
    two = wall.said(states="part-of", about=[wall["bn3"]], joins=[wall["b12"]], status="suggested")["entity"]["id"]
    answer = client.post(
        f"/api/cases/{wall.case_id}/links",
        json={"from_id": two, "to_id": one, "type": "contradicts", "status": "suggested"},
    )
    assert answer.status_code == 200
    wall.change(two, status="confirmed")
    assert wall.case.get_entity(one)["provenance"]["status"] == "suggested"


# -- descent -------------------------------------------------------------------


def test_nobody_is_their_own_ancestor_through_links_and_statements(client, wall):
    ilse, milo, ana = (wall.new("person", name) for name in ("Ilse Marr", "Milo Marr", "Ana Marr"))

    def link(parent, child, **more):
        return client.post(
            f"/api/cases/{wall.case_id}/links",
            json={"from_id": parent, "to_id": child, "type": "parent-of", **more},
        )

    def line(parent, child, **more):
        return wall.say(states="parent-of", about=[parent], joins=[child], **more)

    assert link(ilse, milo).status_code == 200
    middle = line(milo, ana)
    assert middle.status_code == 200
    # round through a relation and a statement, asked either way
    for refused in (link(ana, ilse), line(ana, ilse)):
        assert refused.status_code == 400
        assert refused.json()["detail"] == "nobody can be their own ancestor"

    # what is ruled out or only proposed closes nothing, until it is stated
    ruled_out = line(ana, ilse, confidence="refuted")
    proposed = line(ana, ilse, status="suggested")
    tie = link(ana, ilse, status="suggested")
    assert [answer.status_code for answer in (ruled_out, proposed, tie)] == [200, 200, 200]
    assert wall.change(ruled_out.json()["entity"]["id"], confidence="possible").status_code == 400
    assert wall.change(proposed.json()["entity"]["id"], status="confirmed").status_code == 400
    assert client.patch(
        f"/api/cases/{wall.case_id}/entities/{proposed.json()['entity']['id']}", json={"status": "confirmed"}
    ).status_code == 400
    assert client.patch(
        f"/api/cases/{wall.case_id}/links/{tie.json()['id']}", json={"status": "confirmed"}
    ).status_code == 400

    # ruling the middle out opens the way again, and a claim never stands in its own
    assert wall.change(middle.json()["entity"]["id"], confidence="refuted").status_code == 200
    assert wall.change(proposed.json()["entity"]["id"], status="confirmed").status_code == 200
    assert wall.change(proposed.json()["entity"]["id"], when="1962").status_code == 200


# -- deleted, brought back, merged, retyped, added up --------------------------


def _impact(client, wall, *ids):
    answer = client.post(f"/api/cases/{wall.case_id}/delete-impact", json={"ids": list(ids)})
    assert answer.status_code == 200, answer.text
    return answer.json()


def _delete(client, wall, entity_id):
    answer = client.delete(f"/api/cases/{wall.case_id}/entities/{entity_id}")
    assert answer.status_code == 200, answer.text
    return answer.json()["trash"]


def _restore(client, wall, group):
    return client.post(f"/api/cases/{wall.case_id}/trash/{group}/restore")


def test_a_statement_goes_with_either_of_the_two_things_it_ties(client, wall):
    moved = wall.said(states="part-of", about=[wall["bn3"]], joins=[wall["b41"]], cites=[wall["page"]])["entity"]["id"]
    based = wall.said(states="based-at", about=[wall["b41"]], at=[wall["sarne"]])["entity"]["id"]
    lost = wall.said(
        states="equipped-with", about=[wall["bn3"]], joins=[wall["ifv"]], at=[wall["sarne"]], condition="destroyed"
    )["entity"]["id"]
    seen = wall.said(about=[wall["b41"]])["entity"]["id"]

    impact = _impact(client, wall, wall["b41"])
    assert {row["id"] for row in impact["cascade"]} == {moved, based}
    # merely about it, a claim stays and loses that subject
    assert seen in {row["id"] for row in impact["touched"]}
    # where a loss was seen is not one of its two ends, and neither is a source
    assert {row["id"] for row in _impact(client, wall, wall["sarne"])["cascade"]} == {based}
    assert lost in {row["id"] for row in _impact(client, wall, wall["sarne"])["touched"]}
    assert _impact(client, wall, wall["page"])["cascade"] == []

    group = _delete(client, wall, wall["b41"])
    assert wall.case.get_entity(moved) is None and wall.case.get_entity(seen) is not None
    assert _restore(client, wall, group).status_code == 200
    assert ("joins", wall["b41"]) in wall.ends(moved) and ("about", wall["bn3"]) in wall.ends(moved)


def test_a_sighting_goes_with_the_place_it_was_made_at(client, wall):
    """The place is one of its two ends. Left behind without it, the claim could neither be
    read nor edited: every later change was refused for want of a place."""
    seen = wall.said(states="seen-at", about=[wall["lorry"]], at=[wall["sarne"]], when="2026-03-14")["entity"]["id"]
    impact = _impact(client, wall, wall["sarne"])
    assert {row["id"] for row in impact["cascade"]} == {seen}

    group = _delete(client, wall, wall["sarne"])
    assert wall.case.get_entity(seen) is None
    assert _restore(client, wall, group).status_code == 200
    assert wall.ends(seen) == {("about", wall["lorry"]), ("at", wall["sarne"])}
    assert wall.change(seen, confidence="probable").status_code == 200


@pytest.mark.parametrize("entry", statements.STATEMENT_TYPES, ids=lambda entry: entry.states)
def test_deleting_an_end_never_leaves_a_statement_the_server_would_refuse(client, wall, entry):
    """Whichever tie it is, and whichever end goes: no claim is left that cannot be edited."""
    about = next(key for key in ("b41", "radko", "lorry") if wall.case.get_entity(wall[key])["type"] in entry.about)
    target = next((key for key in ("sarne", "oren", "b12", "ifv", "lorry") if key != about and entry.target != "value"
                   and wall.case.get_entity(wall[key])["type"] in entry.to), None)
    said = {"value": "New name"} if target is None else {entry.target: [wall[target]]}
    aside = {} if entry.target == "at" else {"at": [wall["sarne"]]}
    claims = []
    for gone in (key for key in (target, about, "sarne") if key):
        claim = wall.said(statement="Said of them", states=entry.states, about=[wall[about]], when="2026-03-14", **said, **aside)
        claims.append(claim["entity"]["id"])
        group = _delete(client, wall, wall[gone])
        for left in claims:
            if wall.case.get_entity(left) is not None:
                assert wall.change(left, confidence="probable").status_code == 200, (entry.states, gone)
        assert _restore(client, wall, group).status_code == 200


def test_a_statement_comes_back_in_the_names_of_the_day(client, wall):
    """An end renamed or merged while the claim was in the Trash is named as it is now, in
    the card, the search and the Timeline. A sentence somebody typed is theirs."""
    base = f"/api/cases/{wall.case_id}"

    def written(**body):
        return client.post(wall.claims, json=body).json()["entity"]

    own = written(states="led-by", about=[wall["bn3"]], joins=[wall["radko"]], when="2026-03-14")
    assert own["label"] == "3rd Battalion is led by Radko Vescar"
    typed = wall.said(statement="Vescar has the 3rd", states="led-by", about=[wall["bn3"]], joins=[wall["radko"]])["entity"]["id"]
    moved = written(states="part-of", about=[wall["bn3"]], joins=[wall["b41"]])["id"]
    groups = [_delete(client, wall, one) for one in (own["id"], typed, moved)]

    assert client.patch(f"{base}/entities/{wall['radko']}", json={"label": "Radko Veskar"}).status_code == 200
    assert client.post(f"{base}/entities/{wall['b12']}/merge", json={"other": wall["b41"]}).status_code == 200
    for group in groups:
        assert _restore(client, wall, group).status_code == 200

    def label(claim_id):
        return wall.case.get_entity(claim_id)["label"]

    assert label(own["id"]) == "3rd Battalion is led by Radko Veskar"
    assert label(moved) == "3rd Battalion is part of 12th Brigade"
    assert label(typed) == "Vescar has the 3rd"
    assert own["id"] in {row["id"] for row in wall.case.page_entities(query="Veskar")["items"]}
    shown = client.get(f"{base}/timeline?limit=50").json()["items"]
    assert [row["label"] for row in shown if row["owner_id"] == own["id"]] == [label(own["id"])]


def test_a_statement_comes_back_whole_or_as_an_ordinary_claim(client, wall):
    claim = wall.said(states="part-of", about=[wall["bn3"]], joins=[wall["b41"]], when="2026-03-14")["entity"]["id"]
    nobody = wall.said(states="led-by", about=[wall["bn3"]])["entity"]["id"]
    alone, unled = _delete(client, wall, claim), _delete(client, wall, nobody)
    brigade = _delete(client, wall, wall["b41"])

    refused = _restore(client, wall, alone)
    assert refused.status_code in (400, 409)
    assert "one is in the Trash; restore '41st Brigade' first" in refused.json()["detail"]
    # one that names nobody lost nothing
    assert _restore(client, wall, unled).status_code == 200
    assert wall.case.get_entity(nobody)["attrs"]["states"] == "led-by"

    assert client.delete(f"/api/cases/{wall.case_id}/trash/{brigade}").status_code == 200
    back = _restore(client, wall, alone)
    assert back.status_code == 200, back.text
    held = wall.case.get_entity(claim)
    assert not held["attrs"].get("states") and held["attrs"]["when"] == "2026-03-14"
    assert wall.ends(claim) == {("about", wall["bn3"])}


def test_two_things_a_statement_ties_are_not_merged_into_one(client, wall):
    claim = wall.said(statement="Moved in March", states="part-of", about=[wall["bn3"]], joins=[wall["b41"]])["entity"]["id"]
    base = f"/api/cases/{wall.case_id}/entities"
    preview = client.get(f"{base}/{wall['b41']}/merge-preview", params={"other": wall["bn3"]}).json()
    assert [(row["claim"], row["reason"]) for row in preview["refused"]] == [
        ("Moved in March", "it ties the two together; delete it or restate it first"),
    ]
    assert client.post(f"{base}/{wall['b41']}/merge", json={"other": wall["bn3"]}).status_code == 409

    merged = client.post(f"{base}/{wall['b12']}/merge", json={"other": wall["b41"]})
    assert merged.status_code == 200, merged.text
    assert ("joins", wall["b12"]) in wall.ends(claim)
    undone = client.post(f"/api/cases/{wall.case_id}/merges/{merged.json()['merge']}/undo")
    assert undone.status_code == 200, undone.text
    assert ("joins", wall["b41"]) in wall.ends(claim)


def test_a_merge_makes_nobody_their_own_ancestor(client, wall):
    old, middle, young, twin = (wall.new("person", name) for name in ("Ilse Marr", "Milo Marr", "Ana Marr", "A. Marr"))
    wall.said(states="parent-of", about=[old], joins=[middle])
    wall.said(states="parent-of", about=[middle], joins=[young])
    wall.said(statement="Ana had a son", states="parent-of", about=[twin], joins=[old], status="suggested")
    base = f"/api/cases/{wall.case_id}/entities/{young}"
    assert client.get(f"{base}/merge-preview", params={"other": twin}).json()["refused"] == []
    wall.said(statement="Ilse is hers", states="parent-of", about=[twin], joins=[old])
    refused = client.get(f"{base}/merge-preview", params={"other": twin}).json()["refused"]
    assert [(row["claim"], row["reason"]) for row in refused] == [("Ilse is hers", "would make somebody their own ancestor")]


def test_a_change_of_type_keeps_what_is_stated_of_a_thing(client, wall):
    wall.said(statement="Oren leads it", states="led-by", about=[wall["b41"]], joins=[wall["oren"]])
    refused = client.patch(
        f"/api/cases/{wall.case_id}/entities/{wall['oren']}", json={"type": "organization"}
    )
    assert refused.status_code in (400, 409)
    assert "“Oren leads it” would not fit it: “is led by” ends at a person" in str(refused.json()["detail"])


def test_a_statement_counts_the_model_and_never_the_unit_that_has_it(client, wall):
    wall.said(states="equipped-with", about=[wall["bn3"]], joins=[wall["ifv"]], count=12)
    wall.said(states="equipped-with", about=[wall["bn3"]], joins=[wall["ifv"]], count=2, condition="destroyed")
    wall.said(about=[wall["bn3"]], count=3)
    rows = client.get(f"/api/cases/{wall.case_id}/catalog/tally").json()["rows"]
    assert {row["label"]: row["total"] for row in rows} == {"BMP-2": 14, "3rd Battalion": 3}

    def total(entity_id):
        return client.get(f"/api/cases/{wall.case_id}/entities/{entity_id}/tally").json()

    assert total(wall["ifv"])["total"] == 14
    assert total(wall["bn3"])["total"] == 3
