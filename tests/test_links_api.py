"""The derivation link layer (ONTOLOGY §3): emission at save time, and the
dependency-aware delete that reads off it.

The rules under test, in one sentence: a tool's save states what its output was
made from, and deleting an entity takes down only what is nothing without it —
never an artifact that stands on its own.
"""

import base64
import io

from PIL import Image
import pytest

from azimut.engine import links as link_engine
from azimut.workspace import Case, CaseError

import graph_read


def _png_bytes(color=(200, 30, 30), size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def _png_b64() -> str:
    return base64.b64encode(_png_bytes((10, 10, 10))).decode()


def _upload(client, cid, name, data=None):
    return client.post(
        f"/api/cases/{cid}/media/upload",
        files={"file": (name, io.BytesIO(data or _png_bytes()), "image/png")},
    ).json()


def _entity(client, cid, **attrs):
    """The entity whose attrs match, e.g. _entity(client, cid, path='media/a.png').

    The case-open response no longer ships the graph (Step 5), so tests read it in
    process — see tests/graph_read.py.
    """
    return graph_read.entity(cid, **attrs)


def _links(client, cid, type_=None):
    return graph_read.links(cid, type_)


def _add_link(cid, from_id, to_id, type_):
    return Case.open(cid).add_link(from_id, to_id, type_, by="user")


def _new_case(client, name):
    return client.post("/api/cases", json={"name": name}).json()["id"]


# The filename stem is the title everywhere, preserving its readable spelling.
def _save_proof(client, cid, title, srcs):
    spec = {"panels": [{"id": f"p{i}", "src": s} for i, s in enumerate(srcs)]}
    body = {"title": title, "spec": spec, "png_base64": _png_b64()}
    return client.post(f"/api/cases/{cid}/proofs", json=body).json()


def _save_session(client, cid, title, source_path):
    """File a file's Inspect work, then name it the way Details would.

    A work is born under its file's name; renaming it here keeps these tests reading
    in the names they were written in, and goes through the rename that moves the
    spec with the label.
    """
    saved = client.put(
        f"/api/cases/{cid}/inspect/work", json={"path": source_path, "spec": {"frames": []}}
    )
    assert saved.status_code == 200, saved.text
    work = _entity(client, cid, spec=f".inspect/{saved.json()['name']}.json")
    renamed = client.patch(f"/api/cases/{cid}/entities/{work['id']}", json={"label": title})
    assert renamed.status_code == 200, renamed.text
    return renamed.json()


# ── emission at save time ───────────────────────────────────────────────────


def test_proof_save_links_to_its_panels(client):
    cid = _new_case(client, "Proof links")
    a = _upload(client, cid, "a.png", _png_bytes((1, 2, 3)))["item"]["path"]
    b = _upload(client, cid, "b.png", _png_bytes((4, 5, 6)))["item"]["path"]

    _save_proof(client, cid, "Strike proof", [a, b])

    proof = _entity(client, cid, spec="proofs/.meta/Strike proof.json")
    targets = {lk["to"] for lk in _links(client, cid, "derived-from") if lk["from"] == proof["id"]}
    assert targets == {_entity(client, cid, path=a)["id"], _entity(client, cid, path=b)["id"]}


def test_link_provenance_is_confirmed_and_names_its_tool(client):
    # A derivation is a mechanical fact of the analyst's own click, not a tool's
    # guess — so it is confirmed, not suggested (ONTOLOGY §4).
    cid = _new_case(client, "Provenance")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_proof(client, cid, "P", [a])

    link = _links(client, cid, "derived-from")[0]
    assert link["provenance"]["status"] == "confirmed"
    assert link["provenance"]["by"] == "proof-composer"
    assert link["provenance"]["at"].endswith("Z")


def test_resaving_a_proof_reconciles_rather_than_stacks(client):
    cid = _new_case(client, "Reconcile")
    a = _upload(client, cid, "a.png", _png_bytes((1, 2, 3)))["item"]["path"]
    b = _upload(client, cid, "b.png", _png_bytes((4, 5, 6)))["item"]["path"]

    _save_proof(client, cid, "P", [a, b])
    _save_proof(client, cid, "P", [a, b])  # same panels, saved twice
    assert len(_links(client, cid, "derived-from")) == 2

    _save_proof(client, cid, "P", [a])  # panel b dropped from the proof
    links = _links(client, cid, "derived-from")
    assert len(links) == 1
    assert links[0]["to"] == _entity(client, cid, path=a)["id"]


def test_resaving_keeps_the_untouched_edge_identical(client):
    # Reconciliation must not churn: an edge that is still true keeps its id and
    # its timestamp, so case.json stays a readable diff.
    cid = _new_case(client, "Stable")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_proof(client, cid, "P", [a])
    before = _links(client, cid, "derived-from")[0]
    _save_proof(client, cid, "P", [a])
    assert _links(client, cid, "derived-from")[0] == before


def test_post_save_links_to_its_proof_and_media(client):
    cid = _new_case(client, "Post links")
    a = _upload(client, cid, "a.png", _png_bytes((7, 8, 9)))["item"]["path"]
    _save_proof(client, cid, "P", [a])

    client.post(
        f"/api/cases/{cid}/drafts",
        json={"title": "Thread", "state": {"proofPng": "proofs/P.png", "mediaPath": a}},
    )

    post = _entity(client, cid, draft=".drafts/Thread.json")
    targets = {lk["to"] for lk in _links(client, cid, "derived-from") if lk["from"] == post["id"]}
    assert targets == {
        _entity(client, cid, spec="proofs/.meta/P.json")["id"],
        _entity(client, cid, path=a)["id"],
    }


def test_post_save_links_to_every_selected_media_file(client):
    cid = _new_case(client, "Post media set")
    a = _upload(client, cid, "a.png", _png_bytes((7, 8, 9)))["item"]["path"]
    b = _upload(client, cid, "b.png", _png_bytes((3, 4, 5)))["item"]["path"]

    client.post(
        f"/api/cases/{cid}/drafts",
        json={
            "title": "Thread",
            "state": {
                "mediaPaths": [a],
                "extraTweets": [{"text": "", "mediaPaths": [b], "mediaType": "images"}],
            },
        },
    )

    post = _entity(client, cid, draft=".drafts/Thread.json")
    targets = {lk["to"] for lk in _links(client, cid, "derived-from") if lk["from"] == post["id"]}
    assert targets == {_entity(client, cid, path=a)["id"], _entity(client, cid, path=b)["id"]}


def test_session_save_depends_on_its_subject(client):
    cid = _new_case(client, "Session links")
    a = _upload(client, cid, "a.png")["item"]["path"]

    _save_session(client, cid, "Look at a", a)

    session = _entity(client, cid, spec=".inspect/Look at a.json")
    depends = _links(client, cid, "depends-on")
    assert len(depends) == 1
    assert depends[0]["from"] == session["id"]
    assert depends[0]["to"] == _entity(client, cid, path=a)["id"]


def _compose_two(client, cid, a, b):
    """Compose two case images side by side (the modern collage save)."""
    return client.post(
        f"/api/cases/{cid}/inspect/compose",
        json={"width": 220, "height": 100,
              "nodes": [
                  {"src": {"path": a}, "quad": [[0, 0], [100, 0], [100, 100], [0, 100]]},
                  {"src": {"path": b}, "quad": [[110, 0], [210, 0], [210, 100], [110, 100]]},
              ]},
    ).json()


def test_a_derived_media_links_to_its_sources(client):
    # Frames, collages and enhanced videos are all filed through one registration
    # point, so the chain is wired once for every tool that makes imagery — the
    # collage stands in for them all here (Pillow only, no ffmpeg needed).
    cid = _new_case(client, "Derived")
    a = _upload(client, cid, "a.png", _png_bytes((1, 2, 3)))["item"]["path"]
    b = _upload(client, cid, "b.png", _png_bytes((4, 5, 6)))["item"]["path"]

    res = _compose_two(client, cid, a, b)

    collage = _entity(client, cid, path=res["item"]["path"])
    targets = {lk["to"] for lk in _links(client, cid, "derived-from") if lk["from"] == collage["id"]}
    assert targets == {_entity(client, cid, path=a)["id"], _entity(client, cid, path=b)["id"]}
    assert all(
        lk["provenance"]["by"] == "inspect"
        for lk in _links(client, cid, "derived-from")
        if lk["from"] == collage["id"]
    )


def test_a_deduped_derivative_still_gets_its_chain_once(client):
    # Re-composing the identical collage yields identical bytes: the file dedupes
    # onto the entity already in the case. The derivation is still true, and must
    # be recorded exactly once rather than stacked on every re-run.
    cid = _new_case(client, "Dedupe")
    a = _upload(client, cid, "a.png", _png_bytes((1, 2, 3)))["item"]["path"]
    b = _upload(client, cid, "b.png", _png_bytes((4, 5, 6)))["item"]["path"]

    first = _compose_two(client, cid, a, b)
    second = _compose_two(client, cid, a, b)

    assert second["duplicate"] is True
    assert second["entity"]["id"] == first["entity"]["id"]
    collage_id = first["entity"]["id"]
    assert len([lk for lk in _links(client, cid, "derived-from") if lk["from"] == collage_id]) == 2


def test_upload_and_download_emit_no_links(client):
    # An import's origin is a disk file or a URL — provenance carries it, and
    # there is nothing inside the case to point at.
    cid = _new_case(client, "No links")
    _upload(client, cid, "a.png")
    assert _links(client, cid) == []


def test_lineage_rejects_sources_outside_the_artifact_matrix(client):
    cid = _new_case(client, "Lineage matrix")
    case = Case.open(cid)
    media = case.add_entity("media", "Image", {"path": "media/image.png"}, by="user")
    proof = case.add_entity("proof", "Proof", {"spec": "proofs/.meta/proof.json"}, by="user")
    case.add_entity(
        "proof", "Other proof", {"spec": "proofs/.meta/other.json"}, by="user"
    )
    post = case.add_entity("post", "Post", {"draft": ".drafts/post.json"}, by="user")
    session = case.add_entity(
        "inspect-session", "Session", {"spec": ".inspect/session.json"}, by="user"
    )

    link_engine.sync(
        case, proof["id"], link_engine.DERIVED_FROM, ["media/image.png"], by="proof-composer"
    )
    with pytest.raises(CaseError, match="proof cannot be derived-from a proof"):
        link_engine.sync(
            case,
            proof["id"],
            link_engine.DERIVED_FROM,
            ["proofs/.meta/other.json"],
            by="proof-composer",
        )
    with pytest.raises(CaseError, match="inspect-session cannot be depends-on a proof"):
        link_engine.sync(
            case,
            session["id"],
            link_engine.DEPENDS_ON,
            ["proofs/.meta/proof.json"],
            by="inspect",
        )
    with pytest.raises(CaseError, match="post cannot be derived-from a inspect-session"):
        link_engine.sync(
            case,
            post["id"],
            link_engine.DERIVED_FROM,
            [".inspect/session.json"],
            by="post-composer",
        )
    assert {link["to"] for link in case.links_of(proof["id"])} == {media["id"]}


def test_lineage_cannot_create_a_cycle(client):
    cid = _new_case(client, "Lineage cycle")
    case = Case.open(cid)
    first = case.add_entity("media", "First", {"path": "media/first.png"}, by="user")
    second = case.add_entity("media", "Second", {"path": "media/second.png"}, by="user")

    link_engine.link_all(
        case, first["id"], link_engine.DERIVED_FROM, ["media/second.png"], by="inspect"
    )
    with pytest.raises(CaseError, match="cannot create a cycle"):
        link_engine.link_all(
            case, second["id"], link_engine.DERIVED_FROM, ["media/first.png"], by="inspect"
        )


def test_a_source_deleted_before_the_save_leaves_a_tombstone(client):
    # The tool was open when the panel's media was deleted elsewhere: the path
    # resolves to nothing, so there is no edge to draw — but the fact that the
    # proof was built on it must not vanish in silence.
    cid = _new_case(client, "Late save")
    a = _upload(client, cid, "a.png")["item"]["path"]
    client.delete(f"/api/cases/{cid}/media?path={a}")

    _save_proof(client, cid, "P", [a])

    proof = _entity(client, cid, spec="proofs/.meta/P.json")
    assert _links(client, cid) == []
    assert proof["attrs"]["lost_sources"] == [
        {"path": a, "at": proof["attrs"]["lost_sources"][0]["at"]}
    ]


def test_missing_sources_are_tombstoned_in_one_case_update():
    class FakeCase:
        def __init__(self):
            self.read_count = 0
            self.updates = []

        def get_entity(self, entity_id):
            self.read_count += 1
            return {"id": entity_id, "attrs": {}}

        def update_entity(self, entity_id, changes):
            self.updates.append((entity_id, changes))

    case = FakeCase()
    link_engine.add_tombstones(
        case,
        "post",
        [{"path": "media/a.png"}, {"path": "media/b.png"}, {"path": "media/a.png"}],
    )

    assert case.read_count == 1
    assert len(case.updates) == 1
    lost = case.updates[0][1]["attrs"][link_engine.LOST]
    assert [item["path"] for item in lost] == ["media/a.png", "media/b.png"]


# ── delete: what goes, what stays ──────────────────────────────────────────


def test_deleting_a_subject_deletes_its_session_but_spares_its_outputs(client):
    cid = _new_case(client, "Cascade")
    a = _upload(client, cid, "a.png", _png_bytes((1, 1, 1)))["item"]["path"]
    _save_session(client, cid, "S", a)
    _save_proof(client, cid, "P", [a])

    subject = _entity(client, cid, path=a)
    res = client.delete(f"/api/cases/{cid}/entities/{subject['id']}").json()

    assert res["status"] == "deleted"
    # the session is nothing without its subject: it goes, file and all
    assert _entity(client, cid, spec=".inspect/S.json") is None
    assert client.get(f"/api/cases/{cid}/inspect/works/S").status_code == 404
    # the proof stands on its own: it stays, and its export is untouched
    proof = _entity(client, cid, spec="proofs/.meta/P.json")
    assert proof is not None
    assert client.get(f"/files/{cid}/proofs/P.png").status_code == 200


def test_a_survivor_keeps_a_tombstone_of_what_it_lost(client):
    cid = _new_case(client, "Tombstone")
    a = _upload(client, cid, "strike.png")["item"]["path"]
    _save_proof(client, cid, "P", [a])
    subject = _entity(client, cid, path=a)
    sha = subject["attrs"]["sha256"]

    client.delete(f"/api/cases/{cid}/entities/{subject['id']}")

    lost = _entity(client, cid, spec="proofs/.meta/P.json")["attrs"]["lost_sources"]
    assert len(lost) == 1
    # sha256 + path are what make the loss auditable six months later
    assert lost[0]["sha256"] == sha
    assert lost[0]["path"] == a
    assert lost[0]["label"] == "strike"
    assert lost[0]["at"].endswith("Z")


def test_a_survivor_is_only_scarred_by_what_it_derived_from(client):
    # Deleting the media takes the session down with it. The proof derives from
    # the media, not from the session — it must not inherit a scar for something
    # that merely died in the same breath.
    cid = _new_case(client, "Only mine")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_session(client, cid, "S", a)
    _save_proof(client, cid, "P", [a])

    client.delete(f"/api/cases/{cid}/entities/{_entity(client, cid, path=a)['id']}")

    lost = _entity(client, cid, spec="proofs/.meta/P.json")["attrs"]["lost_sources"]
    assert [t["path"] for t in lost] == [a]


def test_tombstones_never_stack_on_a_second_delete(client):
    cid = _new_case(client, "Once")
    a = _upload(client, cid, "a.png", _png_bytes((2, 2, 2)))["item"]["path"]
    b = _upload(client, cid, "b.png", _png_bytes((3, 3, 3)))["item"]["path"]
    _save_proof(client, cid, "P", [a, b])

    client.delete(f"/api/cases/{cid}/entities/{_entity(client, cid, path=a)['id']}")
    _save_proof(client, cid, "P", [a, b])  # re-save still names the dead path
    client.delete(f"/api/cases/{cid}/entities/{_entity(client, cid, path=b)['id']}")

    lost = _entity(client, cid, spec="proofs/.meta/P.json")["attrs"]["lost_sources"]
    assert sorted(t["path"] for t in lost) == [a, b]


def test_deleting_a_proof_spares_the_post_that_announces_it(client):
    # A post carries the coordinates and the source in its own text: it outlives
    # its proof and only loses the attachment.
    cid = _new_case(client, "Post survives")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_proof(client, cid, "P", [a])
    client.post(
        f"/api/cases/{cid}/drafts",
        json={"title": "T", "state": {"proofPng": "proofs/P.png", "description": "kept"}},
    )

    client.delete(f"/api/cases/{cid}/entities/{_entity(client, cid, spec='proofs/.meta/P.json')['id']}")

    post = _entity(client, cid, draft=".drafts/T.json")
    assert post is not None
    assert post["attrs"]["lost_sources"][0]["path"] == "proofs/P.png"
    # the thread text itself is untouched
    assert client.get(f"/api/cases/{cid}/drafts/T").json()["state"]["description"] == "kept"


def test_cascade_is_transitive_through_depends_on(client):
    cid = _new_case(client, "Deep")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_session(client, cid, "S1", a)
    # a second session opened over the first one's spec — contrived, but it is
    # what a future tool nesting sessions would produce, and it must follow.
    s1 = _entity(client, cid, spec=".inspect/S1.json")
    s2 = client.post(
        f"/api/cases/{cid}/entities",
        json={"type": "inspect-session", "label": "S2", "attrs": {"spec": ".inspect/s2.json"}},
    ).json()
    _add_link(cid, s2["id"], s1["id"], "depends-on")

    client.delete(f"/api/cases/{cid}/entities/{_entity(client, cid, path=a)['id']}")

    assert _entity(client, cid, spec=".inspect/S1.json") is None
    assert _entity(client, cid, spec=".inspect/s2.json") is None


def test_a_session_over_a_frame_survives_the_frames_video_going(client):
    # The frame is derived from the video, so it survives; the session over the
    # frame therefore has its subject and survives too. Only the session opened
    # on the video itself goes.
    cid = _new_case(client, "Frame session")
    video = _upload(client, cid, "v.png", _png_bytes((9, 9, 9)))["item"]["path"]
    frame = _upload(client, cid, "f.png", _png_bytes((8, 8, 8)))["item"]["path"]
    _add_link(
        cid,
        _entity(client, cid, path=frame)["id"],
        _entity(client, cid, path=video)["id"],
        "derived-from",
    )
    _save_session(client, cid, "On the video", video)
    _save_session(client, cid, "On the frame", frame)

    client.delete(f"/api/cases/{cid}/entities/{_entity(client, cid, path=video)['id']}")

    assert _entity(client, cid, spec=".inspect/On the video.json") is None
    assert _entity(client, cid, spec=".inspect/On the frame.json") is not None
    assert _entity(client, cid, path=frame) is not None


def test_deleting_an_entity_drops_the_links_touching_it(client):
    cid = _new_case(client, "Edges")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_proof(client, cid, "P", [a])
    assert len(_links(client, cid)) == 1

    client.delete(f"/api/cases/{cid}/entities/{_entity(client, cid, path=a)['id']}")
    assert _links(client, cid) == []


# ── the same rules from every door ─────────────────────────────────────────


def test_the_media_library_delete_honours_the_graph(client):
    # The confirm dialog lives in the sidebar, but the rules cannot: deleting the
    # same media from its own tool must do exactly the same thing.
    cid = _new_case(client, "Via library")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_session(client, cid, "S", a)
    _save_proof(client, cid, "P", [a])

    client.delete(f"/api/cases/{cid}/media?path={a}")

    assert _entity(client, cid, spec=".inspect/S.json") is None
    assert _entity(client, cid, spec="proofs/.meta/P.json")["attrs"]["lost_sources"][0]["path"] == a


def test_the_inspect_delete_honours_the_graph(client):
    cid = _new_case(client, "Via inspect")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_session(client, cid, "S", a)

    client.delete(f"/api/cases/{cid}/inspect/work", params={"path": a})

    # work cleared on its own takes nothing with it: its subject stands
    assert _entity(client, cid, spec=".inspect/S.json") is None
    assert _entity(client, cid, path=a) is not None
    assert _links(client, cid) == []


def test_the_satellite_delete_honours_the_graph(client):
    cid = _new_case(client, "Via satellite")
    a = _upload(client, cid, "cap.png")["item"]["path"]
    _save_session(client, cid, "S", a)

    client.delete(f"/api/cases/{cid}/satellite?path={a}")

    assert _entity(client, cid, spec=".inspect/S.json") is None


def test_a_tool_delete_still_drops_an_unfiled_artifact(client):
    # An artifact with no entity has no graph to honour, but its file must go.
    cid = _new_case(client, "Orphan")
    case = client.get(f"/api/cases/{cid}").json()
    client.post(f"/api/cases/{cid}/proofs", json={"title": "P", "spec": {"panels": []}, "name": "p"})
    proof = _entity(client, cid, spec="proofs/.meta/P.json")
    client.delete(f"/api/cases/{cid}/entities/{proof['id']}")  # entity + files gone

    # re-create the file alone, with no entity behind it
    client.post(f"/api/cases/{cid}/proofs", json={"title": "P", "spec": {"panels": []}, "name": "p"})
    client.delete(f"/api/cases/{cid}/entities/{_entity(client, cid, spec='proofs/.meta/P.json')['id']}")
    assert client.get(f"/api/cases/{cid}/proofs/P").status_code == 404
    assert case["id"] == cid


# ── the preview of a delete that feeds the dialog ─────────────────────────


def _impact(client, cid, **body):
    return client.post(f"/api/cases/{cid}/delete-impact", json=body)


def test_delete_impact_reports_the_plan(client):
    cid = _new_case(client, "Preview")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_session(client, cid, "S", a)
    _save_proof(client, cid, "P", [a])

    subject = _entity(client, cid, path=a)
    plan = _impact(client, cid, ids=[subject["id"]]).json()

    assert [e["label"] for e in plan["cascade"]] == ["S"]
    assert [e["label"] for e in plan["tombstone"]] == ["P"]
    assert plan["counts"] == {"blocking": 0, "cascade": 1, "tombstone": 1, "touched": 0}
    # asked by path, it is the same answer
    assert _impact(client, cid, paths=[a]).json() == plan
    # and it changed nothing
    assert _entity(client, cid, path=a) is not None


def test_delete_impact_is_empty_for_a_lone_entity(client):
    cid = _new_case(client, "Lonely")
    a = _upload(client, cid, "a.png")["item"]["path"]
    plan = _impact(client, cid, ids=[_entity(client, cid, path=a)["id"]]).json()
    assert plan == {
        "blocking": [], "cascade": [], "tombstone": [], "touched": [],
        "counts": {"blocking": 0, "cascade": 0, "tombstone": 0, "touched": 0},
    }


def test_delete_impact_404s_on_an_unknown_entity(client):
    cid = _new_case(client, "Ghost")
    assert _impact(client, cid, ids=["e_nope"]).status_code == 404


# ── the derivation chain the Details panel reads ───────────────────────────


def test_chain_endpoint_reads_sources_and_dependents(client):
    cid = _new_case(client, "Chain")
    a = _upload(client, cid, "a.png")["item"]["path"]
    _save_proof(client, cid, "P", [a])

    media = _entity(client, cid, path=a)
    proof = _entity(client, cid, spec="proofs/.meta/P.json")

    proof_chain = client.get(f"/api/cases/{cid}/entities/{proof['id']}/chain").json()
    assert proof_chain["entity"]["id"] == proof["id"]
    assert len(proof_chain["sources"]) == 1
    src = proof_chain["sources"][0]
    assert src["entity"]["id"] == media["id"] and src["type"] == "derived-from"
    assert proof_chain["dependents"] == [] and proof_chain["empty"] is False

    # the mirror: the media sees the proof among its dependents
    media_chain = client.get(f"/api/cases/{cid}/entities/{media['id']}/chain").json()
    assert [d["entity"]["id"] for d in media_chain["dependents"]] == [proof["id"]]
    assert media_chain["sources"] == []


def test_chain_endpoint_includes_lost_sources_and_404s(client):
    cid = _new_case(client, "Chain lost")
    a = _upload(client, cid, "a.png")["item"]["path"]
    client.delete(f"/api/cases/{cid}/media?path={a}")
    _save_proof(client, cid, "P", [a])  # source gone → tombstone, no edge

    proof = _entity(client, cid, spec="proofs/.meta/P.json")
    chain = client.get(f"/api/cases/{cid}/entities/{proof['id']}/chain").json()
    assert [t["path"] for t in chain["lost"]] == [a]
    assert chain["empty"] is False

    assert client.get(f"/api/cases/{cid}/entities/e_nope/chain").status_code == 404


def test_chain_endpoint_is_empty_for_a_lone_entity(client):
    cid = _new_case(client, "Chain lone")
    a = _upload(client, cid, "a.png")["item"]["path"]
    chain = client.get(
        f"/api/cases/{cid}/entities/{_entity(client, cid, path=a)['id']}/chain"
    ).json()
    assert chain["sources"] == [] and chain["dependents"] == [] and chain["lost"] == []
    assert chain["empty"] is True


def test_chain_endpoint_exposes_and_triages_a_suggested_location_relation(client):
    cid = _new_case(client, "Suggested relation")
    case = Case.open(cid)
    media = case.add_entity("media", "Photo", {"path": "media/photo.jpg"}, by="user")
    place = case.add_entity("place", "Point", by="enrich", status="suggested")
    link = case.add_link(
        media["id"],
        place["id"],
        "located-at",
        by="enrich",
        status="suggested",
    )

    relation = client.get(f"/api/cases/{cid}/entities/{media['id']}/chain").json()[
        "relations"
    ][0]
    assert relation["entity"]["id"] == place["id"]
    assert relation["link"]["id"] == link["id"]
    assert relation["direction"] == "out"

    confirmed = client.patch(
        f"/api/cases/{cid}/links/{link['id']}",
        json={"status": "confirmed"},
    ).json()
    assert confirmed["provenance"]["status"] == "confirmed"

    assert client.delete(f"/api/cases/{cid}/links/{link['id']}").json() == {
        "status": "deleted"
    }
    assert case.links_of(media["id"]) == []


def test_confirming_a_suggested_place_confirms_its_location_links(client):
    cid = _new_case(client, "Confirm location")
    case = Case.open(cid)
    media = case.add_entity("media", "Photo", {"path": "media/photo.jpg"}, by="user")
    place = case.add_entity("place", "Point", by="enrich", status="suggested")
    link = case.add_link(
        media["id"],
        place["id"],
        "located-at",
        by="enrich",
        status="suggested",
    )

    response = client.patch(
        f"/api/cases/{cid}/entities/{place['id']}",
        json={"status": "confirmed"},
    )

    assert response.json()["provenance"]["status"] == "confirmed"
    confirmed_link = next(
        item for item in case.links_of(place["id"]) if item["id"] == link["id"]
    )
    assert confirmed_link["provenance"]["status"] == "confirmed"


def test_lookup_endpoint_resolves_an_entity_by_attr(client):
    cid = _new_case(client, "Lookup")
    a = _upload(client, cid, "a.png")["item"]["path"]
    ent = _entity(client, cid, path=a)

    hit = client.get(f"/api/cases/{cid}/entities/lookup?attr=path&value={a}").json()
    assert hit["entity"]["id"] == ent["id"]
    miss = client.get(f"/api/cases/{cid}/entities/lookup?attr=path&value=media/none.jpg").json()
    assert miss["entity"] is None


def test_derivation_endpoint_returns_the_closure_and_404s(client):
    cid = _new_case(client, "Derivation")
    a = _upload(client, cid, "a.png", _png_bytes((1, 2, 3)))["item"]["path"]
    b = _upload(client, cid, "b.png", _png_bytes((4, 5, 6)))["item"]["path"]
    _save_proof(client, cid, "P", [a, b])
    proof = _entity(client, cid, spec="proofs/.meta/P.json")

    sub = client.get(f"/api/cases/{cid}/entities/{proof['id']}/derivation").json()
    ids = {e["id"] for e in sub["entities"]}
    assert ids == {proof["id"], _entity(client, cid, path=a)["id"], _entity(client, cid, path=b)["id"]}
    assert len(sub["links"]) == 2 and all(lk["type"] == "derived-from" for lk in sub["links"])

    assert client.get(f"/api/cases/{cid}/entities/e_nope/derivation").status_code == 404


# ── relations: the non-chain vocabulary, stated by hand ─────────────────────


def test_relation_vocabulary_says_how_each_type_reads_and_who_may_state_it(client):
    entries = {row["type"]: row for row in client.get("/api/cases/relation-types").json()}

    assert entries["located-at"]["label"] == "was recorded at"
    assert entries["located-at"]["inverse_label"] == "was recorded here"
    assert entries["located-at"]["from_types"] == ["media"]
    assert entries["located-at"]["to_types"] == ["place"]
    assert entries["located-at"]["from_media_kinds"] == ["audio", "image", "video"]
    assert entries["located-at"]["manual"] is True
    assert entries["in-network"]["from_types"] == ["ip", "network"]
    assert entries["in-network"]["to_types"] == ["network"]
    assert entries["mentions"]["action"] == "mention"
    assert {entries[type_]["action"] for type_ in ("about", "at", "cites")} == {"claim"}
    # enrichment's own claim: named so the UI can say it, never offered by hand
    assert entries["same-image-as"]["manual"] is False
    assert entries["same-image-as"]["from_media_kinds"] == ["image"]


def test_the_analyst_can_state_a_relation_and_it_lands_confirmed(client):
    cid = _new_case(client, "Stated relation")
    case = Case.open(cid)
    media = case.add_entity("media", "Photo", {"path": "media/photo.jpg"}, by="user")
    place = case.add_entity("place", "Checkpoint", {"lat": 48.0, "lon": 37.8}, by="user")

    link = client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": media["id"], "to_id": place["id"], "type": "located-at"},
    ).json()

    assert link["from"] == media["id"] and link["to"] == place["id"]
    # a click is not a guess: there is nothing left for the analyst to review
    assert link["provenance"] == {
        "by": "user",
        "at": link["provenance"]["at"],
        "status": "confirmed",
    }
    # stating it twice is the same one edge, not two
    again = client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": media["id"], "to_id": place["id"], "type": "located-at"},
    ).json()
    assert again["id"] == link["id"]
    assert len(case.links_of(place["id"])) == 1


def test_a_stated_relation_is_refused_when_the_ontology_has_no_reading(client):
    cid = _new_case(client, "Refused relations")
    case = Case.open(cid)
    media = case.add_entity("media", "Photo", {"path": "media/photo.jpg"}, by="user")
    other = case.add_entity("media", "Other", {"path": "media/other.jpg"}, by="user")
    place = case.add_entity("place", "Checkpoint", {"lat": 48.0, "lon": 37.8}, by="user")

    def post(from_id, to_id, type_):
        return client.post(
            f"/api/cases/{cid}/links",
            json={"from_id": from_id, "to_id": to_id, "type": type_},
        )

    # a derivation records what a save did; it is never asserted after the fact
    assert post(media["id"], place["id"], "derived-from").status_code == 400
    # the wrong way round: a place is not recorded at a photo
    assert post(place["id"], media["id"], "located-at").status_code == 400
    # a perceptual-hash match is enrichment's claim, not a person's
    assert post(media["id"], other["id"], "same-image-as").status_code == 400
    # free-typed labels stay valid in stored data, but nothing outside the
    # registry can be minted through the API
    assert post(media["id"], place["id"], "depicts-vaguely").status_code == 400
    assert post(media["id"], media["id"], "located-at").status_code == 400
    assert post(media["id"], "e_ghost", "located-at").status_code == 400

    assert case.links_of(media["id"]) == []


def test_media_relations_respect_the_file_kind(client):
    cid = _new_case(client, "Media kinds")
    case = Case.open(cid)
    image = case.add_entity("media", "Still", {"path": "media/still.jpg"}, by="user")
    audio = case.add_entity("media", "Call", {"path": "media/call.wav"}, by="user")
    document = case.add_entity("media", "Report", {"path": "media/report.pdf"}, by="user")
    capture = case.add_entity("capture", "Map", {"path": "captures/map.png"}, by="user")
    person = case.add_entity("person", "Witness", {}, by="user")
    place = case.add_entity("place", "Station", {"lat": 1.0, "lon": 2.0}, by="user")

    def post(from_id, to_id, type_):
        return client.post(
            f"/api/cases/{cid}/links",
            json={"from_id": from_id, "to_id": to_id, "type": type_},
        )

    assert post(image["id"], place["id"], "located-at").status_code == 200
    assert post(audio["id"], place["id"], "located-at").status_code == 200
    assert post(document["id"], place["id"], "located-at").status_code == 400
    assert post(capture["id"], place["id"], "located-at").status_code == 400
    assert post(image["id"], place["id"], "depicts").status_code == 200
    assert post(audio["id"], place["id"], "depicts").status_code == 400
    assert post(person["id"], image["id"], "appears-in").status_code == 200
    assert post(person["id"], audio["id"], "appears-in").status_code == 400


def test_networks_link_ips_and_parent_networks_without_cycles(client):
    cid = _new_case(client, "Networks")
    case = Case.open(cid)
    ip = case.add_entity("ip", "203.0.113.42", {}, by="user")
    subnet = case.add_entity("network", "203.0.113.0/24", {}, by="user")
    parent = case.add_entity("network", "203.0.112.0/23", {}, by="user")

    assert client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": ip["id"], "to_id": subnet["id"], "type": "in-network"},
    ).status_code == 200
    assert client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": subnet["id"], "to_id": parent["id"], "type": "in-network"},
    ).status_code == 200
    assert client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": parent["id"], "to_id": subnet["id"], "type": "in-network"},
    ).status_code == 400


def test_organization_containment_cannot_create_a_cycle(client):
    cid = _new_case(client, "Organization cycle")
    case = Case.open(cid)
    unit = case.add_entity("organization", "Unit", {}, by="user")
    command = case.add_entity("organization", "Command", {}, by="user")

    assert client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": unit["id"], "to_id": command["id"], "type": "part-of"},
    ).status_code == 200
    assert client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": command["id"], "to_id": unit["id"], "type": "part-of"},
    ).status_code == 400


def test_a_statement_can_be_told_what_stands_against_it(client):
    """`contradicts` runs claim → claim, both ways, and joins nothing else.

    A `refuted` confidence records that a statement is dead and names nothing that
    killed it. Ruling out eleven candidates is half of a geolocation, and each of the
    eleven has its own reasoning — so what stands against a statement is another
    statement, never a grade and never a subject.
    """
    cid = _new_case(client, "Contradiction")
    case = Case.open(cid)
    first = case.add_entity("claim", "The bridge at Kerch", {}, by="user")
    second = case.add_entity("claim", "A different bridge", {}, by="user")
    person = case.add_entity("person", "Witness", {}, by="user")

    def post(from_id, to_id, type_="contradicts"):
        return client.post(
            f"/api/cases/{cid}/links",
            json={"from_id": from_id, "to_id": to_id, "type": type_},
        )

    stated = post(first["id"], second["id"])
    assert stated.status_code == 200, stated.text
    assert stated.json()["provenance"]["status"] == "confirmed"

    # Two statements contradicting each other is what an open question looks like,
    # not a loop to refuse — unlike `part-of`, which is containment.
    assert post(second["id"], first["id"]).status_code == 200

    # "This vehicle is contradicted" is not something anyone can assess.
    assert post(first["id"], person["id"]).status_code == 400
    assert post(person["id"], first["id"]).status_code == 400
    assert post(first["id"], first["id"]).status_code == 400


def test_a_statement_may_rest_on_another_statement(client):
    """`cites` reaches a claim, so an intermediate conclusion can carry the next one.

    Without it a case could say what stands *against* a statement and never what holds
    it up: refuting "the vehicle is a T-72B3" left "the column is the 4th brigade"
    standing, with nothing in the graph naming what it had lost.
    """
    cid = _new_case(client, "Grounded reasoning")
    case = Case.open(cid)
    model = case.add_entity("claim", "The vehicle is a T-72B3", {}, by="user")
    unit = case.add_entity("claim", "The column is the 4th brigade", {}, by="user")
    video = case.add_entity("media", "Column", {"path": "media/column.mp4"}, by="user")

    def post(from_id, to_id, type_="cites"):
        return client.post(
            f"/api/cases/{cid}/links",
            json={"from_id": from_id, "to_id": to_id, "type": type_},
        )

    grounded = post(unit["id"], model["id"])
    assert grounded.status_code == 200, grounded.text
    assert grounded.json()["provenance"]["status"] == "confirmed"
    # The material end is untouched by the widening.
    assert post(model["id"], video["id"]).status_code == 200
    # Only a statement may rest on something, and only a statement may be rested on
    # among the types this verb reaches.
    assert post(video["id"], model["id"]).status_code == 400


def test_a_statement_may_be_told_by_somebody(client):
    """A witness is a person of the case, cited like any source and one source each. What an
    organization or an account says was published, so its page is cited, never itself."""
    cid = _new_case(client, "Told by somebody")
    case = Case.open(cid)
    unit = case.add_entity("organization", "Third battalion", {}, by="user")
    witness = case.add_entity("person", "A witness", {}, by="user")
    account = case.add_entity("account", "@channel", {}, by="user")
    told = client.post(f"/api/cases/{cid}/timeline/claims", json={
        "statement": "Seen in the north", "about": [unit["id"]], "cites": [witness["id"]],
        "create": [{"slot": "cites", "type": "person", "label": "Somebody else who was there"}],
    })
    assert told.status_code == 200, told.text
    claim = told.json()["entity"]["id"]
    assert witness["id"] in {link["to"] for link in case.links_of(claim) if link["type"] == "cites"}

    for source in (unit, account):
        refused = client.post(f"/api/cases/{cid}/links", json={"from_id": claim, "to_id": source["id"], "type": "cites"})
        assert refused.status_code == 400, source["type"]

    # the Timeline names them among its sources, the graph counts one source each
    page = client.get(f"/api/cases/{cid}/timeline").json()
    row = next(item for item in page["items"] if item["owner_id"] == claim)
    assert {entry["label"] for entry in row["source_entities"]} == {"A witness", "Somebody else who was there"}
    drawn = client.get(f"/api/cases/{cid}/graph").json()
    assert next(node for node in drawn["nodes"] if node["id"] == claim)["rests"]["sources"] == 2


def test_reasoning_may_not_close_on_itself(client):
    """A because B, B because A is circular reasoning, not a shape a case may hold.

    Unlike `contradicts`, where two statements standing against each other is an open
    question and both directions are kept.
    """
    cid = _new_case(client, "Circular reasoning")
    case = Case.open(cid)
    first = case.add_entity("claim", "First", {}, by="user")
    second = case.add_entity("claim", "Second", {}, by="user")
    third = case.add_entity("claim", "Third", {}, by="user")

    def cite(from_id, to_id):
        return client.post(
            f"/api/cases/{cid}/links",
            json={"from_id": from_id, "to_id": to_id, "type": "cites"},
        )

    assert cite(first["id"], second["id"]).status_code == 200
    assert cite(second["id"], first["id"]).status_code == 400
    assert cite(first["id"], first["id"]).status_code == 400
    # And around a longer way, which is the same fallacy with a step in it.
    assert cite(second["id"], third["id"]).status_code == 200
    assert cite(third["id"], first["id"]).status_code == 400


def test_citing_material_still_costs_no_walk_worth_refusing(client):
    """Only a claim may cite, so the walk stops on the first bookmark it meets."""
    cid = _new_case(client, "Material citations")
    case = Case.open(cid)
    claim = case.add_entity("claim", "A statement", {}, by="user")
    page = case.add_entity("bookmark", "A page", {"url": "https://example.org"}, by="user")

    assert client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": claim["id"], "to_id": page["id"], "type": "cites"},
    ).status_code == 200
    assert client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": page["id"], "to_id": claim["id"], "type": "cites"},
    ).status_code == 400


def test_a_contradiction_is_not_what_a_statement_rests_on(client):
    """It is a claim-action verb and deliberately not a claim *connector*.

    The connectors say what a statement is built out of, and a source fold walks
    them (`engine/graph._fold`). Walked across this one, an argument between two
    statements would collapse into a citation.
    """
    assert link_engine.CONTRADICTS not in link_engine.CLAIM_CONNECTION_TYPES
    spec = link_engine.relation_type(link_engine.CONTRADICTS)
    assert spec is not None
    assert spec.action == "claim" and spec.manual and not spec.ratable
    assert spec.from_types == spec.to_types == frozenset({"claim"})


def test_an_older_out_of_matrix_connection_is_removable_but_not_rewordable(client):
    cid = _new_case(client, "Older connection")
    case = Case.open(cid)
    person = case.add_entity("person", "Member", {}, by="user")
    organization = case.add_entity("organization", "Group", {}, by="user")
    legacy = case.add_link(person["id"], organization["id"], "part-of", by="user")

    refused = client.patch(
        f"/api/cases/{cid}/links/{legacy['id']}", json={"type": "member-of"}
    )
    assert refused.status_code == 400
    assert client.delete(f"/api/cases/{cid}/links/{legacy['id']}").status_code == 200
    assert case.links_of(person["id"]) == []


def test_a_relation_can_be_restated_corrected_and_taken_back(client):
    """Relations are editable for as long as the case is open: a wrong reading is
    corrected on the same edge — same id, same provenance — and any relation can be
    removed, whether a tool proposed it or the analyst stated it."""
    cid = _new_case(client, "Editable relations")
    case = Case.open(cid)
    media = case.add_entity("media", "Photo", {"path": "media/photo.jpg"}, by="user")
    place = case.add_entity("place", "Checkpoint", {"lat": 48.0, "lon": 37.8}, by="user")
    link = client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": media["id"], "to_id": place["id"], "type": "located-at"},
    ).json()

    restated = client.patch(
        f"/api/cases/{cid}/links/{link['id']}", json={"type": "depicts"}
    ).json()
    assert restated["id"] == link["id"]  # one edge corrected, not replaced
    assert restated["type"] == "depicts"
    assert restated["provenance"]["at"] == link["provenance"]["at"]

    assert client.delete(f"/api/cases/{cid}/links/{link['id']}").json() == {
        "status": "deleted"
    }
    assert case.links_of(media["id"]) == []


def test_restating_a_relation_is_refused_outside_the_vocabulary(client):
    cid = _new_case(client, "Refused restatements")
    case = Case.open(cid)
    media = case.add_entity("media", "Photo", {"path": "media/photo.jpg"}, by="user")
    other = case.add_entity("media", "Other", {"path": "media/other.jpg"}, by="user")
    place = case.add_entity("place", "Checkpoint", {"lat": 48.0, "lon": 37.8}, by="user")
    located = case.add_link(media["id"], place["id"], "located-at", by="user")
    depicts = case.add_link(media["id"], place["id"], "depicts", by="user")
    hashed = case.add_link(media["id"], other["id"], "same-image-as", by="enrich")
    derived = case.add_link(media["id"], other["id"], "derived-from", by="user")

    def patch(link_id, body):
        return client.patch(f"/api/cases/{cid}/links/{link_id}", json=body)

    # the pair already holds that reading: two identical edges would say it twice
    assert patch(located["id"], {"type": "depicts"}).status_code == 400
    # a perceptual-hash match is enrichment's claim, not the analyst's to reword
    assert patch(hashed["id"], {"type": "located-at"}).status_code == 400
    # a derivation records what a save did
    assert patch(derived["id"], {"type": "located-at"}).status_code == 400
    # ...and nothing outside the registry can be minted through a restatement
    assert patch(depicts["id"], {"type": "vaguely-near"}).status_code == 400
    assert patch("l_ghost", {"type": "depicts"}).status_code == 404
    assert patch(depicts["id"], {}).status_code == 400  # nothing to update

    assert {item["type"] for item in case.links_of(media["id"])} == {
        "located-at", "depicts", "same-image-as", "derived-from"
    }


def test_confirming_a_relation_confirms_the_point_it_proposes(client):
    """The two halves of an enrichment suggestion are one claim, so the Suggestions
    list and the relation rows never disagree about the same click: accepting "this
    file was recorded at this point" accepts the point too."""
    cid = _new_case(client, "Symmetric confirm")
    case = Case.open(cid)
    media = case.add_entity("media", "Photo", {"path": "media/photo.jpg"}, by="user")
    place = case.add_entity(
        "place", "48.858370, 2.294481", {"lat": 48.85837, "lon": 2.294481},
        by="enrich", status="suggested",
    )
    link = case.add_link(
        media["id"], place["id"], "located-at", by="enrich", status="suggested"
    )

    confirmed = client.patch(
        f"/api/cases/{cid}/links/{link['id']}", json={"status": "confirmed"}
    ).json()

    assert confirmed["provenance"]["status"] == "confirmed"
    assert case.get_entity(place["id"])["provenance"]["status"] == "confirmed"
    # the media was already the analyst's own import: nothing to change there
    assert case.get_entity(media["id"])["provenance"]["status"] == "confirmed"


def test_dismissing_a_relation_leaves_the_point_it_proposed_alone(client):
    """Dropping the edge is not a verdict on the point. A place can be real while
    one file's claim about it is wrong, and deleting entities behind a dismiss
    would make a one-click triage destructive."""
    cid = _new_case(client, "Dismiss keeps the point")
    case = Case.open(cid)
    media = case.add_entity("media", "Photo", {"path": "media/photo.jpg"}, by="user")
    place = case.add_entity("place", "Point", {"lat": 1.0, "lon": 2.0}, by="enrich", status="suggested")
    link = case.add_link(media["id"], place["id"], "located-at", by="enrich", status="suggested")

    client.delete(f"/api/cases/{cid}/links/{link['id']}")

    assert case.get_entity(place["id"])["provenance"]["status"] == "suggested"
    assert case.links_of(place["id"]) == []


def test_a_derivation_cannot_be_taken_back_as_if_it_were_a_relation(client):
    """A derivation is recorded by the save that produced it, and deleting one here
    would lose it without the tombstone `losses` reads. The POST and the type
    correction both refuse chain types; the delete has to agree with them."""
    cid = _new_case(client, "Chain is not a relation")
    case = Case.open(cid)
    crop = case.add_entity("media", "Crop", {"path": "media/crop.png"}, by="user")
    source = case.add_entity("media", "Source", {"path": "media/source.png"}, by="user")
    chain = case.add_link(crop["id"], source["id"], "derived-from", by="inspect")

    refused = client.delete(f"/api/cases/{cid}/links/{chain['id']}")

    assert refused.status_code == 400
    assert "derivation" in refused.json()["detail"]
    assert case.get_link(chain["id"]) is not None

    # a link that never existed is still a 404, not a 400
    assert client.delete(f"/api/cases/{cid}/links/l_nope").status_code == 404


def test_confirming_an_entity_accepts_the_point_its_suggestion_named(client):
    """The two halves of an enrichment suggestion are one claim. Confirming the
    photo cannot leave the place it was proposed at sitting in Suggestions, or the
    map chips a point "suggested" while the relation row beside it reads as a
    finding — the same invariant confirming the edge itself carries."""
    cid = _new_case(client, "Confirm both halves")
    case = Case.open(cid)
    photo = case.add_entity(
        "media", "Photo", {"path": "media/photo.jpg"}, by="enrich", status="suggested"
    )
    place = case.add_entity(
        "place", "Point", {"lat": 1.0, "lon": 2.0}, by="enrich", status="suggested"
    )
    link = case.add_link(photo["id"], place["id"], "located-at", by="enrich", status="suggested")

    client.patch(f"/api/cases/{cid}/entities/{photo['id']}", json={"status": "confirmed"})

    assert case.get_entity(photo["id"])["provenance"]["status"] == "confirmed"
    assert case.get_link(link["id"])["provenance"]["status"] == "confirmed"
    assert case.get_entity(place["id"])["provenance"]["status"] == "confirmed"


def test_confirming_an_entity_stops_at_one_hop(client):
    """Accepting a photo's own point is a reading of that photo, not a licence to
    accept whatever else that point was separately proposed to be."""
    cid = _new_case(client, "One hop")
    case = Case.open(cid)
    photo = case.add_entity(
        "media", "Photo", {"path": "media/photo.jpg"}, by="enrich", status="suggested"
    )
    place = case.add_entity(
        "place", "Point", {"lat": 1.0, "lon": 2.0}, by="enrich", status="suggested"
    )
    other = case.add_entity(
        "media", "Other", {"path": "media/other.jpg"}, by="enrich", status="suggested"
    )
    case.add_link(photo["id"], place["id"], "located-at", by="enrich", status="suggested")
    far = case.add_link(other["id"], place["id"], "located-at", by="enrich", status="suggested")

    client.patch(f"/api/cases/{cid}/entities/{photo['id']}", json={"status": "confirmed"})

    # the place came along, one hop out; the second photo's own claim did not
    assert case.get_entity(place["id"])["provenance"]["status"] == "confirmed"
    assert case.get_link(far["id"])["provenance"]["status"] == "suggested"
    assert case.get_entity(other["id"])["provenance"]["status"] == "suggested"


def test_two_actors_can_be_tied_without_owning_or_containing_each_other(client):
    """The verb the vocabulary had no way to say.

    `owns` refuses a person as its object, `member-of` and `part-of` both end at an
    organization — so until this existed, stating that two people are connected, the
    first thing a case does, cost a whole Claim node.
    """
    cid = _new_case(client, "Association")
    case = Case.open(cid)
    one = case.add_entity("person", "First", {}, by="user")
    two = case.add_entity("person", "Second", {}, by="user")
    unit = case.add_entity("organization", "A unit", {}, by="user")
    car = case.add_entity("vehicle", "A lorry", {}, by="user")

    def post(from_id, to_id):
        return client.post(
            f"/api/cases/{cid}/links",
            json={"from_id": from_id, "to_id": to_id, "type": "associated-with"},
        )

    assert post(one["id"], two["id"]).status_code == 200
    assert post(one["id"], unit["id"]).status_code == 200
    assert post(unit["id"], one["id"]).status_code == 200
    # Opened past the actors it becomes the verb that swallows the vocabulary.
    assert post(one["id"], car["id"]).status_code == 400
    assert post(one["id"], one["id"]).status_code == 400


def test_what_kind_of_tie_belongs_to_the_verb_and_not_to_the_edge(client):
    """A note every edge could hold would leave nothing saying what an edge *is*.

    So the qualifier is declared by the relation type, exactly as a rating is
    declared by `ratable`, and the API refuses one anywhere else.
    """
    cid = _new_case(client, "Qualified tie")
    case = Case.open(cid)
    one = case.add_entity("person", "First", {}, by="user")
    two = case.add_entity("person", "Second", {}, by="user")
    unit = case.add_entity("organization", "A unit", {}, by="user")

    tie = client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": one["id"], "to_id": two["id"], "type": "associated-with"},
    ).json()
    army = case.add_entity("organization", "An army", {}, by="user")
    inside = client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": unit["id"], "to_id": army["id"], "type": "part-of"},
    ).json()

    def qualify(link_id, value):
        return client.patch(f"/api/cases/{cid}/links/{link_id}", json={"nature": value})

    said = qualify(tie["id"], "  sister  ")
    assert said.status_code == 200
    assert said.json()["nature"] == "sister"
    # unstated is a state to be able to return to, both ways of saying it
    assert qualify(tie["id"], None).json().get("nature") is None
    assert qualify(tie["id"], "employer").json()["nature"] == "employer"
    assert qualify(tie["id"], "   ").json().get("nature") is None
    # a few words, not a notes box
    assert qualify(tie["id"], "x" * 200).status_code == 200
    assert qualify(tie["id"], "x" * 201).status_code == 400
    # and a verb that is the whole of what it says accepts none
    assert qualify(inside["id"], "sister").status_code == 400
    assert "nature" not in Case.open(cid).get_link(inside["id"])


def test_rewording_a_tie_into_another_verb_takes_its_qualifier_with_it(client):
    """Left behind it would be data no surface can show and nobody can clear: the
    edge would privately hold "sister" while stating that one unit is part of
    another."""
    cid = _new_case(client, "Reworded tie")
    case = Case.open(cid)
    one = case.add_entity("organization", "A unit", {}, by="user")
    two = case.add_entity("organization", "Another", {}, by="user")

    tie = client.post(
        f"/api/cases/{cid}/links",
        json={"from_id": one["id"], "to_id": two["id"], "type": "associated-with"},
    ).json()
    client.patch(f"/api/cases/{cid}/links/{tie['id']}", json={"nature": "its reserve"})
    # another verb that takes words of any kind keeps them: they are still true of it
    kept = client.patch(f"/api/cases/{cid}/links/{tie['id']}", json={"type": "member-of"})
    assert kept.json()["nature"] == "its reserve"

    reworded = client.patch(
        f"/api/cases/{cid}/links/{tie['id']}", json={"type": "part-of"}
    )
    assert reworded.status_code == 200
    assert "nature" not in reworded.json()
    assert "nature" not in Case.open(cid).get_link(tie["id"])


def test_what_a_place_is_to_somebody_is_one_of_three_words(client):
    """A home, a workplace, a site: a word the wall reads apart, so no other is taken, and
    each is said of whom it can be."""
    cid = _new_case(client, "Homes")
    case = Case.open(cid)
    person = case.add_entity("person", "Ilse Marr", {}, by="user")["id"]
    firm = case.add_entity("organization", "Marr Freight", {}, by="user")["id"]
    place = case.add_entity("place", "4 Quay Street", {"lat": 1.0, "lon": 2.0}, by="user")["id"]

    def post(who, nature):
        return client.post(
            f"/api/cases/{cid}/links", json={"from_id": who, "to_id": place, "type": "based-at", "nature": nature}
        )

    home = post(person, "home")
    assert home.json()["nature"] == "home"
    assert post(firm, "site").json()["nature"] == "site"
    for who, nature, reason in ((person, "office", "home, work, site"), (firm, "home", "“lives at” is not said of “Marr Freight”")):
        refused = post(who, nature)
        assert refused.status_code == 400
        assert reason in refused.json()["detail"]
    link = f"/api/cases/{cid}/links/{home.json()['id']}"
    assert client.patch(link, json={"nature": None}).json().get("nature") is None

    row = next(entry for entry in client.get("/api/cases/relation-types").json() if entry["type"] == "based-at")
    assert row["qualifier"]
    assert row["qualifiers"] == [
        {"value": "", "name": "Base", "label": "is based at",
         "about": ["aircraft", "organization", "person", "vehicle", "vessel"]},
        {"value": "home", "name": "Home", "label": "lives at", "about": ["person"]},
        {"value": "work", "name": "Work", "label": "works at", "about": ["person"]},
        {"value": "site", "name": "Site", "label": "has a site at", "about": ["organization"]},
    ]


def test_a_family_line_cannot_loop_and_a_couple_is_stated_once(client):
    """Nobody is their own ancestor, however long the way round; and a couple read
    from its other end is the same couple, not a second one."""
    cid = _new_case(client, "A family")
    case = Case.open(cid)
    ilse, milo, ana = (case.add_entity("person", name, {}, by="user")["id"] for name in ("Ilse Marr", "Milo Marr", "Ana Marr"))

    def post(from_id, to_id, type_):
        return client.post(f"/api/cases/{cid}/links", json={"from_id": from_id, "to_id": to_id, "type": type_})

    assert post(ilse, milo, "parent-of").status_code == 200
    assert post(milo, ana, "parent-of").status_code == 200
    refused = post(ana, ilse, "parent-of")
    assert refused.status_code == 400
    assert refused.json()["detail"] == "nobody can be their own ancestor"

    couple = post(ilse, ana, "partner-of").json()
    assert post(ana, ilse, "partner-of").json()["id"] == couple["id"]
    assert len([link for link in case.links_of(ana) if link["type"] == "partner-of"]) == 1
    said = client.patch(f"/api/cases/{cid}/links/{couple['id']}", json={"nature": "married"})
    assert said.json()["nature"] == "married"


def test_a_program_proposes_a_relation_and_stating_it_by_hand_confirms_it(client):
    """`suggested` waits for the analyst. Drawing the same tie by hand is the yes, and a
    proposal never takes a confirmed tie back to waiting."""
    cid = _new_case(client, "Proposed tie")
    case = Case.open(cid)
    leader = case.add_entity("person", "Radko Vescar", {}, by="user")["id"]
    unit = client.post(
        f"/api/cases/{cid}/entities",
        json={"type": "organization", "label": "41st Brigade", "status": "suggested"},
    ).json()
    assert unit["provenance"]["status"] == "suggested"
    ask = {"from_id": leader, "to_id": unit["id"], "type": "leads"}

    proposed = client.post(f"/api/cases/{cid}/links", json={**ask, "status": "suggested"}).json()
    assert proposed["provenance"]["status"] == "suggested"

    stated = client.post(f"/api/cases/{cid}/links", json=ask).json()
    assert stated["id"] == proposed["id"]
    assert stated["provenance"]["status"] == "confirmed"
    assert case.get_entity(unit["id"])["provenance"]["status"] == "confirmed"

    again = client.post(f"/api/cases/{cid}/links", json={**ask, "status": "suggested"}).json()
    assert again["provenance"]["status"] == "confirmed"


def test_a_proposal_never_rewrites_the_tie_the_analyst_stated(client):
    """One edge holds one answer. A program proposing another leaves the words as they
    are, and a second statement in other words is refused with the ones it holds."""
    cid = _new_case(client, "Two answers")
    case = Case.open(cid)
    person = case.add_entity("person", "Ilse Marr", {}, by="user")["id"]
    house = case.add_entity("place", "12 Quay Street", {"lat": 1.0, "lon": 2.0}, by="user")["id"]
    firm = case.add_entity("organization", "Marr Freight", {}, by="user")["id"]

    def post(to_id, type_, **more):
        return client.post(f"/api/cases/{cid}/links", json={"from_id": person, "to_id": to_id, "type": type_, **more})

    def held(link_id):
        link = case.get_link(link_id)
        return link["provenance"]["status"], link.get("nature")

    home = post(house, "based-at", nature="home").json()["id"]
    proposed = post(house, "based-at", nature="work", status="suggested")
    assert proposed.status_code == 200
    assert proposed.json()["id"] == home and proposed.json()["nature"] == "home"
    assert held(home) == ("confirmed", "home")

    # said twice alike it is one tie, said otherwise it is refused and nothing moves
    assert post(house, "based-at", nature="home").json()["id"] == home
    assert post(house, "based-at").json()["nature"] == "home"
    refused = post(house, "based-at", nature="work")
    assert refused.status_code == 400
    assert refused.json()["detail"] == (
        "those two already hold that relation, as “lives at”: change its words, or date the second one"
    )
    assert held(home) == ("confirmed", "home")

    # a tie stated with no words keeps none that somebody else proposed
    member = post(firm, "member-of").json()["id"]
    assert post(firm, "member-of", nature="accountant", status="suggested").json().get("nature") is None
    assert held(member) == ("confirmed", None)
    assert post(firm, "member-of", nature="Accountant").json()["nature"] == "Accountant"
    assert post(firm, "member-of", nature=" accountant ").json()["nature"] == "Accountant"

    # what nobody has kept yet is still a proposal: refined, then stated in the analyst's words
    owns = post(firm, "owns", nature="40 %", status="suggested").json()["id"]
    assert post(firm, "owns", nature="50 %", status="suggested").json()["nature"] == "50 %"
    assert held(owns) == ("suggested", "50 %")
    assert post(firm, "owns", nature="60 %").json()["id"] == owns
    assert held(owns) == ("confirmed", "60 %")


def test_a_proposal_is_not_written_over_a_confirmed_record(client):
    """`suggested` alone takes a Keep back. Beside a change, it would put a program's
    version where the analyst's stood, so the change is refused whole."""
    cid = _new_case(client, "Held")
    case = Case.open(cid)
    person = case.add_entity("person", "Ilse Marr", {}, by="user")["id"]
    firm = case.add_entity("organization", "Marr Freight", {}, by="user")["id"]
    tie = client.post(
        f"/api/cases/{cid}/links", json={"from_id": person, "to_id": firm, "type": "owns", "nature": "60 %"}
    ).json()["id"]
    claim = client.post(
        f"/api/cases/{cid}/timeline/claims", json={"states": "owns", "about": [person], "joins": [firm], "value": "60 %"}
    ).json()["entity"]["id"]
    routes = [
        (f"links/{tie}", {"nature": "40 %"}, lambda: case.get_link(tie)),
        (f"timeline/claims/{claim}", {"value": "40 %"}, lambda: case.get_entity(claim)),
        (f"entities/{person}", {"label": "Ilse Voss"}, lambda: case.get_entity(person)),
    ]
    for route, change, read in routes:
        before = read()
        refused = client.patch(f"/api/cases/{cid}/{route}", json={**change, "status": "suggested"})
        assert refused.status_code == 400, route
        assert refused.json()["detail"] == "this is confirmed: file the proposal as a new one beside it"
        assert read() == before, route
        # taken back to waiting, it is a proposal again and may be reworded as one
        assert client.patch(f"/api/cases/{cid}/{route}", json={"status": "suggested"}).status_code == 200, route
        assert client.patch(f"/api/cases/{cid}/{route}", json={**change, "status": "suggested"}).status_code == 200, route
        assert read()["provenance"]["status"] == "suggested", route
