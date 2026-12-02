"""A web source a note cites: named from its address, and found among what the case
already filed for it, without fetching anything."""

import io

import pytest
from fakeydl import png_bytes
from PIL import Image

from azimut.engine import media as media_engine
from azimut.engine import urltitles
from azimut.workspace import Case


@pytest.mark.parametrize(
    ("url", "title"),
    [
        ("https://x.com/port_watch/status/1890", "Post by @port_watch on X"),
        ("https://twitter.com/port_watch/status/1890/photo/1", "Post by @port_watch on X"),
        ("https://x.com/i/web/status/1890", "Post on X"),
        ("https://x.com/port_watch", "@port_watch on X"),
        ("https://t.me/portnews/412", "Telegram, portnews #412"),
        ("https://t.me/s/portnews/412", "Telegram, portnews #412"),
        ("https://t.me/c/1789/55", "Telegram, private channel #55"),
        ("https://www.youtube.com/watch?v=abc123&t=42", "YouTube video abc123"),
        ("https://youtu.be/abc123", "YouTube video abc123"),
        ("https://youtube.com/shorts/xyz", "YouTube Short xyz"),
        ("https://bsky.app/profile/port.bsky.social/post/3k", "Post by @port.bsky.social on Bluesky"),
        ("https://www.instagram.com/p/C0de/", "Instagram post C0de"),
        ("https://www.instagram.com/reel/C0de/", "Instagram reel C0de"),
        ("https://www.tiktok.com/@port/video/7311", "TikTok video by @port"),
        ("https://www.facebook.com/PortCity/posts/pfbid02", "Facebook post by PortCity"),
        ("https://www.reddit.com/r/osint/comments/1ab/a_title/", "Reddit post in r/osint"),
        ("https://www.example.org/news/2026/03/strike/", "example.org/news/2026/03/strike"),
        ("https://example.org/", "example.org"),
    ],
)
def test_a_source_is_named_from_its_address(url, title):
    assert urltitles.title_of(url) == title


def test_the_page_s_own_title_names_it_only_when_the_address_says_nothing_better():
    assert urltitles.title_of("https://example.org/news/strike", "Strike on the port | Example") == (
        "Strike on the port | Example")
    assert urltitles.title_of("https://x.com/port_watch/status/1890", "Port Watch on X: smoke") == (
        "Post by @port_watch on X")
    assert urltitles.title_of("https://example.org/news/strike", "   ") == "example.org/news/strike"
    assert len(urltitles.title_of("https://example.org/a", "word " * 100)) == 120
    assert urltitles.title_of("ftp://host/x", "A title") == ""


def test_the_lookup_names_a_page_from_the_title_the_browser_passed_on(client):
    cid = client.post("/api/cases", json={"name": "Titled"}).json()["id"]
    url = "https://example.org/news/strike"
    asked = client.get(f"/api/cases/{cid}/sources/lookup", params={"url": url, "title": "Strike on the port"})
    assert asked.json()["title"] == "Strike on the port"
    too_long = client.get(f"/api/cases/{cid}/sources/lookup", params={"url": url, "title": "a" * 301})
    assert too_long.status_code == 422
    # the longest address the notes panel sends is read
    long_url = "https://example.org/" + "a" * (2048 - len("https://example.org/"))
    assert client.get(f"/api/cases/{cid}/sources/lookup", params={"url": long_url}).status_code == 200


def test_a_long_address_is_cut_with_a_mark():
    title = urltitles.title_of("https://example.org/" + "a" * 300)
    assert len(title) == 120
    assert title.endswith("…")


@pytest.mark.parametrize("bad", ["", "port strike", "ftp://host/x", "javascript:alert(1)", "https://", None, 42])
def test_what_is_not_a_web_address_has_no_name_and_no_key(bad):
    assert urltitles.title_of(bad) == ""
    assert urltitles.url_key(bad) == ""


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("https://twitter.com/old_name/status/1890?s=20", "https://x.com/new_name/status/1890"),
        ("http://www.t.me/s/PortNews/412", "https://t.me/portnews/412"),
        ("https://youtu.be/abc123?si=share", "https://www.youtube.com/watch?v=abc123&feature=shared"),
        ("https://example.org/a/?utm_source=x&id=4#top", "https://example.org/a?id=4"),
        ("https://m.facebook.com/story.php?story_fbid=9&id=2", "https://www.facebook.com/story.php?id=2&story_fbid=9"),
        # the mirrors a post is shared through so it embeds in a chat, and X on a phone
        ("https://vxtwitter.com/a/status/1890", "https://x.com/a/status/1890"),
        ("https://fxtwitter.com/a/status/1890/photo/1", "https://mobile.twitter.com/b/status/1890"),
        ("https://fixupx.com/a/status/1890", "https://x.com/i/web/status/1890"),
        # a video's other paths
        ("https://www.youtube.com/live/abc123?si=x", "https://youtu.be/abc123"),
        ("https://www.youtube-nocookie.com/embed/abc123", "https://m.youtube.com/watch?v=abc123"),
        # tracking words: campaigns, ad clicks, the BBC's and a newsletter's
        ("https://www.bbc.com/news/articles/c1?at_medium=RSS&at_campaign=rss", "https://bbc.com/news/articles/c1/"),
        ("https://example.org/a?mc_cid=1&mc_eid=2&msclkid=3&_ga=4", "https://example.org/a"),
        # an address written with its escapes and one typed as it reads
        ("https://www.aljazeera.net/news/%D8%A7%D9%84%D9%8A%D9%85%D9%86", "https://aljazeera.net/news/اليمن"),
        # a passage of the page, and its anchors
        ("https://example.org/a#:~:text=the%20words", "https://example.org/a#section-2"),
    ],
)
def test_two_addresses_of_one_page_share_a_key(one, other):
    assert urltitles.url_key(one) == urltitles.url_key(other)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("https://x.com/a/status/1", "https://x.com/a/status/2"),
        ("https://example.org/page?id=4", "https://example.org/page?id=5"),
        ("https://t.me/portnews/412", "https://t.me/portnews/413"),
        ("https://example.org/a", "https://example.com/a"),
        # a page of an app routed by its fragment is that page
        ("https://app.example.org/#/report/12", "https://app.example.org/#/report/13"),
        ("https://app.example.org/#!/report/12", "https://app.example.org/"),
        # a search on a WordPress site is not its home page, nor a video's time its id
        ("https://example.org/?s=mocha", "https://example.org/"),
        ("https://example.org/a/B", "https://example.org/a/b"),
    ],
)
def test_two_pages_keep_two_keys(one, other):
    assert urltitles.url_key(one) != urltitles.url_key(other)


def _bookmark(client, cid, url, label="Kept"):
    made = client.post(f"/api/cases/{cid}/entities", json={"type": "bookmark", "label": label, "attrs": {"url": url}})
    assert made.status_code == 200, made.text
    return made.json()


def test_the_lookup_finds_what_the_case_filed_for_a_page(client):
    cid = client.post("/api/cases", json={"name": "Sources"}).json()["id"]
    kept = _bookmark(client, cid, "https://twitter.com/port_watch/status/1890?s=20", "Kept post")
    downloaded = media_engine.import_image(
        Case.open(cid),
        Image.new("RGB", (16, 12), (40, 40, 40)),
        "post.png",
        {"type": "download", "url": "https://x.com/port_watch/status/1890", "webpage_url": "https://x.com/port_watch/status/1890"},
    )["entity"]
    _bookmark(client, cid, "https://x.com/port_watch/status/1891", "Another post")

    answer = client.get(f"/api/cases/{cid}/sources/lookup", params={"url": "https://x.com/renamed/status/1890"})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["title"] == "Post by @renamed on X"
    assert body["url"] == "https://x.com/renamed/status/1890"
    # the downloaded file first: it is the copy of the post the case holds
    assert [found["id"] for found in body["found"]] == [downloaded["id"], kept["id"]]
    assert body["found"][1] == {"id": kept["id"], "type": "bookmark", "label": "Kept post", "attrs": kept["attrs"]}


def test_the_lookup_names_a_page_the_case_does_not_hold(client):
    cid = client.post("/api/cases", json={"name": "Fresh"}).json()["id"]
    body = client.get(f"/api/cases/{cid}/sources/lookup", params={"url": "https://t.me/portnews/412"}).json()
    assert body == {"url": "https://t.me/portnews/412", "title": "Telegram, portnews #412", "found": [], "known": None,
                    "reference": "t.me · Web page. https://t.me/portnews/412"}


def test_the_index_reads_the_case_once_and_answers_every_page_from_it(client):
    cid = client.post("/api/cases", json={"name": "Indexed"}).json()["id"]
    case = Case.open(cid)
    for number in range(3):
        _bookmark(client, cid, f"https://example.org/{number}", f"Page {number}")
    proof = case.add_entity("proof", "Imported", attrs={
        "path": "proofs/Imported.png", "published_url": "https://x.com/someone/status/9",
        "posted_url": "https://x.com/me/status/10"}, by="proof-import")
    index = urltitles.AddressIndex(case)
    assert index.read == 1 and len(index) == 4
    assert [index.first(f"https://www.example.org/{number}/")["label"] for number in range(3)] == ["Page 0", "Page 1", "Page 2"]
    # a proof answers for the post it was imported from, and is never offered for a pasted link
    assert index.first("https://twitter.com/x/status/9")["id"] == proof["id"]
    assert index.find("https://x.com/someone/status/9", types=urltitles.FILED) == []
    # where the analyst published it is the case's own work, not a page it holds
    assert index.own_work("https://x.com/me/status/10") and index.first("https://x.com/me/status/10") is None
    assert len(urltitles.AddressIndex(None)) == 0


def test_where_a_proof_went_out_is_its_stated_address_then_post_s_latest_first():
    def post(url):
        return {"site": "x", "at": "2026-11-09T10:00:00Z", **({"url": url} if url else {})}

    posts = [post("https://x.com/me/status/1"), post(None), post("https://x.com/me/status/2")]
    assert urltitles.own_posts({"posted_url": " https://x.com/me/status/9 ", "posted": posts}) == [
        "https://x.com/me/status/9", "https://x.com/me/status/2", "https://x.com/me/status/1"]
    assert urltitles.own_posts({"posted_url": "https://x.com/me/status/2", "posted": posts}) == [
        "https://x.com/me/status/2", "https://x.com/me/status/1"]
    assert urltitles.own_posts({"posted_url": "a friend", "posted": [None, "x", {"url": "ftp://host/1"}]}) == []
    assert urltitles.own_posts(None) == [] and urltitles.own_posts({"posted": "yes"}) == []


def test_a_post_post_marked_for_a_proof_is_the_case_s_own_work(client):
    cid = client.post("/api/cases", json={"name": "Own posts"}).json()["id"]
    case = Case.open(cid)
    case.add_entity("proof", "Posted", attrs={"path": "proofs/Posted.png", "posted": [
        {"site": "x", "at": "2026-11-09T10:00:00Z", "url": "https://x.com/me/status/11"}]}, by="proof-composer")
    index = urltitles.AddressIndex(case)
    assert index.own_work("https://twitter.com/me/status/11") and not index.own_work("https://x.com/me/status/12")


@pytest.mark.parametrize("bad", ["port strike", "ftp://host/x", "https://example.org/" + "a" * 2100])
def test_the_lookup_refuses_what_is_not_a_web_address(client, bad):
    cid = client.post("/api/cases", json={"name": "Refused"}).json()["id"]
    assert client.get(f"/api/cases/{cid}/sources/lookup", params={"url": bad}).status_code == 422


def test_the_lookup_never_reaches_the_network(client, monkeypatch):
    """Finding and naming a source is read off the address and the case: a link
    pasted offline is named and found the same way."""
    import socket

    def refuse(*_args, **_kwargs):
        raise AssertionError("the lookup tried to reach the network")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    cid = client.post("/api/cases", json={"name": "Offline"}).json()["id"]
    _bookmark(client, cid, "https://example.org/a")
    body = client.get(f"/api/cases/{cid}/sources/lookup", params={"url": "https://www.example.org/a/"}).json()
    assert [found["label"] for found in body["found"]] == ["Kept"]


def _paste(client, cid):
    return client.post(
        f"/api/cases/{cid}/media/paste",
        files={"file": ("image.png", io.BytesIO(png_bytes()), "image/png")},
        data={"title": "Pasted shot"},
    ).json()


@pytest.mark.parametrize("brought", ["paste", "manual"])
def test_a_picture_brought_in_by_hand_can_be_given_its_source(client, brought):
    """A pasted screenshot or a file adopted from the case folder has an origin only
    the analyst knows: the note's Source… states it, as Details does."""
    cid = client.post("/api/cases", json={"name": "Stated"}).json()["id"]
    if brought == "paste":
        path = _paste(client, cid)["item"]["path"]
    else:
        case = Case.open(cid)
        Image.new("RGB", (16, 12), (90, 10, 10)).save(case.media_dir / "adopted.png")
        path = media_engine.register_existing(case, "media/adopted.png")["item"]["path"]
    res = client.patch(f"/api/cases/{cid}/media", json={"path": path, "source_url": "https://t.me/portnews/412"})
    assert res.status_code == 200, res.text
    assert res.json()["source"]["url"] == "https://t.me/portnews/412"
    rows = client.post(f"/api/cases/{cid}/media/metadata", json={"paths": [path]}).json()
    assert rows[0]["source"]["url"] == "https://t.me/portnews/412"


def test_a_picture_made_in_the_case_keeps_its_origin(client):
    """A frame cut from a video comes from that video: its source is the file it was
    made from, never an address typed over it."""
    cid = client.post("/api/cases", json={"name": "Derived"}).json()["id"]
    frame = media_engine.import_image(
        Case.open(cid),
        Image.new("RGB", (16, 12), (10, 90, 10)),
        "frame.png",
        {"type": "inspect", "from": "media/clip.mp4"},
    )
    res = client.patch(
        f"/api/cases/{cid}/media", json={"path": frame["item"]["path"], "source_url": "https://example.org/x"}
    )
    assert res.status_code == 400
