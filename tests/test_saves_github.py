"""Save online over a private GitHub repository's releases (`engine/saves/github.py`).

Whole saves through the engine, over a stand-in for GitHub (`githubsavesfake`): no test reaches the
network. What is checked is what GitHub's own rules could cost the analyst: a cut upload never
counts and is not sent twice, a repository that is public gets nothing, and the token goes to
GitHub's API alone.
"""

from __future__ import annotations

import json
import os

import httpx
import pytest

import fullcase
from azimut import config
from azimut.engine import githubpages, publishsecrets, workqueue
from azimut.engine.saves import bringing, format as fmt, github, link, places, runs, saving, scan, status
from azimut.engine.saves.stores import Place, PlaceGone, open_store
from azimut.workspace import Case

from githubfake import TOKEN
from githubsavesfake import FakeReleases

PASSWORD = "a harbour at dusk"
REPO = "kestrel/azimut-cases"
PLACE = Place("github", repo=REPO)
VAULT = "a1" * 6


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(fmt, "SCRYPT_LOG_N", 10)


@pytest.fixture()
def waited(monkeypatch) -> list[float]:
    kept: list[float] = []
    monkeypatch.setattr(github, "pause", kept.append)
    return kept


@pytest.fixture()
def fake(client, monkeypatch, waited) -> FakeReleases:
    stand_in = FakeReleases()
    stand_in.make()
    real = githubpages.client
    monkeypatch.setattr(githubpages, "client", lambda transport=None: real(stand_in.transport()))
    github.keep_token("kestrel", TOKEN)
    return stand_in


@pytest.fixture()
def small(client) -> Case:
    made = client.post("/api/cases", json={"name": "Saltmere"}).json()["id"]
    client.post(f"/api/cases/{made}/media/upload", files={"file": ("quay.png", fullcase._png(), "image/png")})
    client.post(f"/api/cases/{made}/entities", json={"type": "place", "label": "Quay", "attrs": {"lat": 1.0, "lon": 2.0}})
    workqueue.wait_until_idle(timeout=60)
    return Case.open(made)


def run() -> runs.Run:
    return runs.Run(kind="save")


def save(case: Case, *, first: bool = False, one: runs.Run | None = None) -> dict:
    more = {"place": PLACE, "password": PASSWORD} if first else {}
    return saving.save(case, one or run(), by="Kestrel", **more)


def bring(vault: str, **more) -> Case:
    said = bringing.unlock(PLACE, vault, PASSWORD)
    made = bringing.bring(run(), vault, said["saves"][0]["id"], **more)
    workqueue.wait_until_idle(timeout=60)
    return Case.open(made["case_id"])


def travelled(case: Case) -> dict[str, str]:
    return {path: one.sha256 for path, one in scan.files(case).items()}


def packs(case: Case, monkeypatch, count: int = 4) -> None:
    """Enough of a case that it goes in several packs."""
    monkeypatch.setattr(fmt, "PACK_SIZE", 300_000)
    for index in range(count):
        (case.path / f"part {index}.bin").write_bytes(bytes([index]) * 7 + os.urandom(250_000))


def file_of(tmp_path, data: bytes = b"sealed") -> tuple[str, object]:
    source = tmp_path / "one.part"
    source.write_bytes(data)
    return fmt.pack_name(fmt.new_pack()), source


# -- whole saves -------------------------------------------------------------------------------


def test_a_case_goes_to_an_empty_repository_and_comes_back(fake, small):
    fake.make(empty=True)
    done = save(small, first=True)
    assert done["files"] == done["expected"]
    assert list(fake.files(REPO)) == ["README.md"]  # a release's tag needs a commit to stand on

    (release,) = fake.of()
    vault = link.read(small).vault
    assert github.TAG.match(release["tag_name"])[1] == vault and release["draft"] is False
    assert release["make_latest"] == "false"
    whole = json.dumps([release["name"], release["body"], release["tag_name"]]).encode() + b"".join(fake.whole().values())
    for word in (b"Saltmere", b"Quay", b"quay.png", b"Kestrel", PASSWORD.encode(), b"SQLite format"):
        assert word not in whole

    (row,) = bringing.look(PLACE)
    assert row["vault"] == vault and row["name"] == "Saltmere" and row["saves"] == 1
    before = travelled(small)
    small.delete()
    copy = bring(vault)
    assert travelled(copy) == before and link.read(copy).place == PLACE


def test_a_second_save_sends_only_what_is_new_and_asks_for_the_list_once(fake, small):
    first = save(small, first=True)
    before = fake.whole()
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    fake.requests.clear()
    second = save(small)
    assert second["sent"] < first["sent"]
    assert {name: data for name, data in fake.whole().items() if name in before} == before
    assert len(fake.of()) == 2 and not any(one["draft"] for one in fake.of())
    # the repository, its releases, a draft, its files, then published: nothing asked twice
    assert fake.seen("GET", f"/repos/{REPO}") == 1 and fake.seen("GET", ".*/releases") == 1
    assert fake.seen("GET", ".*") == 2 and fake.seen("PATCH", ".*") == 1 and fake.seen("PUT", ".*") == 0
    assert len(bringing.unlock(PLACE, link.read(small).vault, PASSWORD)["saves"]) == 2


def test_a_cut_save_does_not_show_and_the_next_one_sends_the_rest(fake, small, monkeypatch):
    packs(small, monkeypatch)
    fake.uploads = [None, None, *["dead"] * 3]
    with pytest.raises(PlaceGone, match="could not reach GitHub"):
        save(small, first=True)
    assert link.read(small) is None and bringing.look(PLACE) == []
    left = fake.whole()
    assert len(left) == 2 and fake.of()[0]["draft"]

    monkeypatch.setattr(github, "LEFT", github.timedelta(days=36500))
    done = save(small, first=True)
    assert done["sent"] < 700_000 and left.items() <= fake.whole().items()
    assert sorted(one["draft"] for one in fake.of()) == [False, True]  # the first may still be being filled
    copy = bring(link.read(small).vault, name="Copy")
    assert travelled(copy) == travelled(small)

    # nobody fills it any more, and the saves made since rest on its packs
    monkeypatch.setattr(github, "LEFT", github.timedelta(days=0))
    fake.now = "2026-12-25T10:00:00Z"
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    save(small)
    fake.may_write = False
    assert bringing.unlock(PLACE, link.read(small).vault, PASSWORD)["saves"][0]["arrived"]


@pytest.fixture()
def unheard(monkeypatch):
    """The next record reaches GitHub, and neither its answer nor the look that follows comes back."""
    real = github.GitHubStore.put
    left = [True]

    def put(self, vault, name, source, progress=None):
        real(self, vault, name, source, progress)
        if name.endswith(fmt.SAVE_SUFFIX) and left:
            left.pop()
            raise PlaceGone("could not reach GitHub")

    monkeypatch.setattr(github.GitHubStore, "put", put)


def test_a_first_save_that_arrived_unheard_is_the_one_the_next_press_goes_on_from(fake, small, unheard):
    with pytest.raises(PlaceGone):
        save(small, first=True)
    assert link.read(small) is None and len(fake.of()) == 1
    done = save(small, first=True)
    assert done["sent"] == 0 and done["files"] == done["expected"] and len(fake.of()) == 1
    held = link.read(small)
    assert held.base == done["save"] and not saving.unsaved(small, held)
    assert status.look(small) == {"theirs": None, "error": ""}


@pytest.mark.parametrize("looked", [True, False])
def test_a_save_that_arrived_unheard_is_never_offered_as_somebody_elses(fake, small, request, looked):
    first = save(small, first=True)
    request.getfixturevalue("unheard")
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    with pytest.raises(PlaceGone):
        save(small)
    assert link.read(small).base == first["save"]  # until it is known, the case stands where it stood
    (small.path / "newer.txt").write_text("b", encoding="utf-8")
    if looked:
        said = status.state(small, ask=True)
        assert said["theirs"] is None and said["last"]["id"] != first["save"] and said["due"] is not None
    save(small)
    saves = bringing.unlock(PLACE, link.read(small).vault, PASSWORD)["saves"]
    assert [len(one["parents"]) for one in saves] == [1, 1, 0] and saves[1]["parents"] == [first["save"]]


def test_a_save_never_heard_of_is_forgotten_once_the_case_stands_elsewhere(fake, small, request):
    first = save(small, first=True)
    request.getfixturevalue("unheard")
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    with pytest.raises(PlaceGone):
        save(small)
    assert link.expected(small, PLACE) is not None
    assert link.expected(small, Place("github", repo="kestrel/elsewhere")) is None
    link.change(small, also=("b" * 12,))
    assert link.expected(small, PLACE) is None and link.read(small).base == first["save"]


def test_a_draft_a_reader_cannot_see_is_a_save_still_arriving(fake, small, monkeypatch):
    packs(small, monkeypatch)
    fake.uploads = [None, None, *["dead"] * 3]
    with pytest.raises(PlaceGone):
        save(small, first=True)
    monkeypatch.setattr(github, "LEFT", github.timedelta(days=36500))
    save(small, first=True)
    fake.may_write = False
    assert bringing.unlock(PLACE, link.read(small).vault, PASSWORD)["saves"][0]["arrived"] is False


def test_two_saves_at_once_fill_a_draft_each(fake, tmp_path):
    here, there = open_store(PLACE, writing=True), open_store(PLACE, writing=True)
    names = []
    for store in (here, there):
        name, source = file_of(tmp_path, os.urandom(50))
        store.put(VAULT, name, source)
        names.append(name)
    record, source = f"{fmt.new_save()}{fmt.SAVE_SUFFIX}", tmp_path / "one.part"
    here.put(VAULT, record, source)
    assert [one["draft"] for one in fake.of()] == [True, False]
    name, source = file_of(tmp_path)
    there.put(VAULT, name, source)  # what is published takes nothing more, and theirs is not
    assert set(open_store(PLACE).listing(VAULT)) == {*names, record, name}


def test_a_stop_is_heard_while_a_file_goes(fake, tmp_path):
    def stop(count: int) -> None:
        if count:
            raise runs.Cancelled()

    name, source = file_of(tmp_path, os.urandom(600_000))
    store = open_store(PLACE)
    with pytest.raises(runs.Cancelled):
        store.put(VAULT, name, source, stop)
    assert fake.whole() == {} and store.listing(VAULT) == {}


# -- uploads that fail ---------------------------------------------------------------------------


def test_a_cut_upload_is_never_stored_and_is_taken_away_before_it_goes_again(fake, tmp_path, waited):
    fake.uploads = ["starter"]
    gone: list[int] = []
    store = open_store(PLACE)
    name, source = file_of(tmp_path, os.urandom(600_000))
    store.put(VAULT, name, source, gone.append)
    assert fake.seen("DELETE", ".*") == 1 and fake.whole() == {name: source.read_bytes()}
    assert store.listing(VAULT)[name].size == 600_000
    assert sum(gone) == 600_000 and sum(waited) == github.AGAIN[0]


def test_a_cut_upload_left_by_another_save_is_not_listed(fake, tmp_path):
    fake.uploads = ["starter", httpx.Response(401, json={"message": "Bad credentials"})]
    fake.fail[("DELETE", ".*")] = httpx.Response(500, json={})
    name, source = file_of(tmp_path)
    with pytest.raises(fmt.SaveError):
        open_store(PLACE).put(VAULT, name, source)
    assert fake.of()[0]["assets"][0]["state"] == "starter"
    assert open_store(PLACE).listing(VAULT) == {} and open_store(PLACE).vaults() == {}


def test_a_file_that_arrived_though_the_answer_was_lost_is_not_sent_twice(fake, tmp_path):
    fake.uploads = ["lost"]
    name, source = file_of(tmp_path)
    store = open_store(PLACE)
    store.put(VAULT, name, source)
    assert name in store.listing(VAULT) and fake.seen("POST", ".*/assets") == 1


def test_a_file_that_changed_on_its_way_is_refused(fake, tmp_path):
    name, source = file_of(tmp_path)
    fake.uploads = [httpx.Response(201, json={"id": 7, "name": name, "size": 6, "state": "uploaded",
                                              "created_at": fake.now, "digest": "sha256:" + "0" * 64})]
    with pytest.raises(fmt.SaveError, match="did not reach GitHub whole"):
        open_store(PLACE).put(VAULT, name, source)
    assert fake.seen("DELETE", ".*") == 0


def test_the_save_stands_though_its_release_could_not_be_published(fake, small):
    fake.fail[("PATCH", ".*")] = httpx.Response(502, json={})
    save(small, first=True)
    assert fake.of()[0]["draft"] and bringing.look(PLACE)[0]["saves"] == 1
    fake.fail.clear()
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    save(small)
    assert not any(one["draft"] for one in fake.of())


def test_a_pause_github_asks_for_is_waited_out(fake, tmp_path, waited):
    fake.uploads = [httpx.Response(403, json={"message": "You have exceeded a secondary rate limit"},
                                   headers={"retry-after": "3"})]
    ticks: list[int] = []
    name, source = file_of(tmp_path)
    store = open_store(PLACE)
    store.put(VAULT, name, source, ticks.append)
    assert sum(waited) == 3 and ticks.count(0) == 3  # a stop is heard within a second
    assert sum(ticks) == len(source.read_bytes()) and name in store.listing(VAULT)


def test_the_hourly_limit_says_until_when(fake, tmp_path, waited):
    fake.uploads = [httpx.Response(403, json={}, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1798200000"})]
    name, source = file_of(tmp_path)
    with pytest.raises(PlaceGone, match=r"used up: try again after \d\d:\d\d"):
        open_store(PLACE).put(VAULT, name, source)
    assert not waited


# -- who may read, and what is refused ------------------------------------------------------------


def test_a_public_repository_gets_nothing_and_is_still_read(fake, small):
    fake.make(private=False)
    with pytest.raises(fmt.SaveError, match="kestrel/azimut-cases is public; make it private"):
        save(small, first=True)
    assert fake.of() == [] and fake.seen("POST", ".*") == 0

    fake.make()
    save(small, first=True)
    fake.make(private=False)  # somebody opened it since
    (small.path / "new.txt").write_text("a", encoding="utf-8")
    held = len(fake.whole())
    with pytest.raises(fmt.SaveError, match="is public"):
        save(small)
    assert len(fake.whole()) == held
    assert "is public: anybody can download" in status.look(small)["error"]
    assert bring(link.read(small).vault, name="Copy").read()["name"] == "Copy"


def test_the_first_save_of_a_case_is_refused_before_it_is_read(client, fake, small):
    fake.make(private=False)
    places.choose(PLACE)
    answer = client.post(f"/api/cases/{small.id}/online/save", json={"password": PASSWORD})
    assert answer.status_code == 400 and "is public" in answer.json()["detail"]


def test_a_token_that_only_reads_says_what_to_give_it(fake, tmp_path):
    fake.may_write = False
    name, source = file_of(tmp_path)
    with pytest.raises(PlaceGone, match="Contents, Read and write"):
        open_store(PLACE).put(VAULT, name, source)


@pytest.mark.parametrize(("token", "repo", "said"), [
    ("", REPO, "holds no GitHub token for kestrel; paste one"),
    ("another", REPO, "refused the token for kestrel"),
    (TOKEN, "kestrel/elsewhere", "check its name"),
])
def test_a_place_that_does_not_open_says_why(fake, token, repo, said):
    github.keep_token("kestrel", token)
    with pytest.raises(PlaceGone, match=said):
        open_store(Place("github", repo=repo))


def test_a_repository_renamed_since_is_followed(fake, tmp_path):
    fake.make("kestrel/moved")
    del fake.repos[REPO]
    fake.fail[("GET", f"/repos/{REPO}")] = httpx.Response(
        301, headers={"location": "https://api.github.com/repos/kestrel/moved"})
    name, source = file_of(tmp_path)
    open_store(PLACE).put(VAULT, name, source)
    assert name in fake.whole("kestrel/moved")


# -- downloads -------------------------------------------------------------------------------------


@pytest.fixture()
def one(fake, tmp_path) -> str:
    name, source = file_of(tmp_path, os.urandom(600_000))
    open_store(PLACE).put(VAULT, name, source)
    return name


@pytest.mark.parametrize("redirect", ["", FakeReleases().redirect])
def test_a_file_comes_from_the_api_or_from_the_host_it_names(fake, one, tmp_path, redirect):
    fake.redirect = redirect
    target, got = tmp_path / "back", []
    open_store(PLACE).get(VAULT, one, target, got.append)
    assert target.read_bytes() == fake.whole()[one] and sum(got) == 600_000


@pytest.mark.parametrize("redirect", [
    "https://files.example.org/{id}", "http://release-assets.githubusercontent.com/{id}",
    "https://release-assets.githubusercontent.com.example.org/{id}", "https://x@release-assets.githubusercontent.com/{id}",
    "https://release-assets.githubusercontent.com:8443/{id}",
])
def test_a_download_sent_anywhere_else_is_refused(fake, one, tmp_path, redirect):
    fake.redirect = redirect
    fake.requests.clear()
    with pytest.raises(fmt.SaveError, match="address Azimut does not follow"):
        open_store(PLACE).get(VAULT, one, tmp_path / "back")
    assert {request.url.host for request in fake.requests} == {"api.github.com"}


def test_a_download_cut_half_way_starts_again(fake, one, tmp_path, waited):
    fake.downloads = ["short", "dead"]
    target = tmp_path / "back"
    open_store(PLACE).get(VAULT, one, target)
    assert target.read_bytes() == fake.whole()[one] and sum(waited) == sum(github.AGAIN)


def test_a_download_longer_than_it_says_is_stopped(fake, one, tmp_path):
    ident = fake.of()[0]["assets"][0]["id"]
    fake.data[ident] += b"more"
    with pytest.raises(fmt.SaveError, match="larger than it says"):
        open_store(PLACE).get(VAULT, one, tmp_path / "back")
    with pytest.raises(fmt.SaveError, match="larger than it should"):
        open_store(PLACE).read(VAULT, one, 1000)


# -- the list ------------------------------------------------------------------------------------


def test_a_long_history_and_a_long_release_are_read_whole(fake):
    ids = []
    for index in range(230):
        name = fmt.pack_name(f"{index:020x}")
        ids.append(name)
        fake.of().append({"id": fake.next_id(), "tag_name": f"case-{VAULT}-{index:08x}", "draft": False, "assets": [
            {"id": fake.next_id(), "name": name, "size": 1, "state": "uploaded", "created_at": fake.now}]})
    long = [{"id": fake.next_id(), "name": fmt.pack_name(f"{index:020x}"), "size": 1, "state": "uploaded",
             "created_at": fake.now} for index in range(1000, 1230)]
    fake.of().append({"id": fake.next_id(), "tag_name": f"case-{VAULT}-ffffffff", "draft": False, "assets": long})
    fake.of().append({"id": fake.next_id(), "tag_name": "v1.0", "draft": False, "assets": long[:1]})
    fake.embedded = 30  # GitHub does not say that this list is whole
    listing = open_store(PLACE).listing(VAULT)
    assert set(listing) == {*ids, *(one["name"] for one in long)}


def test_what_is_not_a_save_is_left_out(fake):
    fake.of().append({"id": 5, "tag_name": f"case-{VAULT}-00000000", "draft": False, "assets": [
        {"id": 1, "name": "notes.pdf", "size": 4, "state": "uploaded", "created_at": fake.now},
        {"id": "x", "name": fmt.pack_name("0" * 20), "size": 4, "state": "uploaded"},
        {"id": 2, "name": fmt.pack_name("1" * 20), "size": -4, "state": "uploaded"}, None]})
    fake.of().append({"id": 6, "tag_name": "case-../../x-00000000", "draft": False, "assets": []})
    assert open_store(PLACE).vaults() == {}
    with pytest.raises(fmt.SaveError):
        open_store(PLACE).listing("../x")
    with pytest.raises(fmt.SaveError):
        open_store(PLACE).read(VAULT, "notes.pdf", 100)


# -- the repository typed, and Check ----------------------------------------------------------------


@pytest.mark.parametrize("typed", [
    "kestrel/azimut-cases", " https://github.com/kestrel/azimut-cases/ ", "github.com/kestrel/azimut-cases.git",
    "@kestrel/azimut-cases"])
def test_a_repository_is_read_however_it_is_typed(typed):
    assert github.repository_of(typed) == REPO


@pytest.mark.parametrize("typed", ["", "azimut-cases", "kestrel/azimut/cases", "kestrel/", "-k/x", "kestrel/a b",
                                   "https://example.org/kestrel/azimut-cases", "kestrel/.."])
def test_a_repository_that_reads_as_none_is_refused(typed):
    with pytest.raises(fmt.SaveError):
        github.repository_of(typed)


def test_check_says_in_one_sentence_whether_it_will_work(fake):
    github.keep_token("desk", TOKEN)
    assert github.check(REPO) == (True, "Azimut reaches kestrel/azimut-cases, a private repository, as kestrel")
    assert fake.seen("POST", ".*") == fake.seen("PUT", ".*") == 0
    fake.make("kestrel/open", private=False)
    fake.make("desk/cases")
    fake.fail[("GET", "/repos/desk/cases")] = httpx.Response(404, json={"message": "Not Found"})
    for repo, said in (("kestrel/open", "is public; make it private"), ("kestrel/none", "check its name"),
                       ("desk/cases", "an organisation the token was made for and that approved it"), ("x", "owner/name")):
        ok, sentence = github.check(repo)
        assert not ok and said in sentence, sentence
    fake.may_write = False
    assert "may only read" in github.check(REPO)[1]
    github.keep_token("kestrel", "")
    assert github.check(REPO) == (False, "paste a token for kestrel first")
    fake.may_write = True
    assert github.check(REPO, f" {TOKEN} ")[0] and github.token_for(REPO) == "", "a check keeps nothing"


def test_the_token_is_kept_apart_from_the_websites(client):
    publishsecrets.write("github", "for the website")
    github.keep_token("kestrel", TOKEN)
    assert publishsecrets.read("github") == "for the website" and github.token_for(REPO) == TOKEN
    assert TOKEN not in client.get("/api/settings/export").text
    assert TOKEN not in (config.settings_dir() / "settings.json").read_text(encoding="utf-8")


def test_each_account_and_organisation_has_its_token(fake, tmp_path):
    """GitHub limits a token to one owner, so a case shared in an organisation needs a second one."""
    other = "github_pat_22" + "y" * 80
    fake.tokens = {"kestrel": TOKEN, "desk": other}
    fake.make("Desk/quay-7")
    assert github.token_for("Desk/quay-7") == ""
    with pytest.raises(PlaceGone, match="no GitHub token for Desk"):
        open_store(Place("github", repo="Desk/quay-7"))
    github.keep_token("Desk", other)
    for repo in (REPO, "desk/quay-7", "Desk/quay-7"):
        name, source = file_of(tmp_path)
        open_store(Place("github", repo=repo)).put(VAULT, name, source)
    assert [one["owner"] for one in github.tokens()] == ["Desk", "kestrel"]
    assert [one["hint"] for one in github.tokens()] == ["…yyyy", "…xxxx"]
    github.keep_token("desk", "")
    assert [one["owner"] for one in github.tokens()] == ["kestrel"] and github.token_for(REPO) == TOKEN
    for owner in ("", "not an owner"):
        with pytest.raises(fmt.SaveError):
            github.keep_token(owner, TOKEN)


def test_the_token_kept_before_goes_to_the_chosen_repositorys_owner(fake):
    github.keep_token("kestrel", "")
    publishsecrets.write(github.SECRET, TOKEN)
    assert github.tokens() == [] and publishsecrets.read(github.SECRET) == TOKEN, "whose it is is not known yet"
    places.choose(PLACE)
    assert [one["owner"] for one in github.tokens()] == ["kestrel"] and github.token_for(REPO) == TOKEN
    assert publishsecrets.read(github.SECRET) == ""


def test_a_case_leaves_a_repository_for_another_and_the_first_keeps_its_saves(fake, small):
    fake.make("desk/quay-7")
    github.keep_token("desk", TOKEN)
    first = save(small, first=True)
    before = fake.whole()
    there = Place("github", repo="desk/quay-7")
    done = saving.save(small, run(), place=there, password="another harbour", by="Kestrel", anew=True)
    assert done["files"] == done["expected"] and fake.whole() == before
    held = link.read(small)
    assert held.place == there and held.base == done["save"] != first["save"]
    said = bringing.unlock(there, held.vault, "another harbour")
    assert [one["parents"] for one in said["saves"]] == [[]]
