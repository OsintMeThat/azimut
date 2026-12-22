"""A download from the internet is never led to this computer or its network (engine/reach.py)."""

from __future__ import annotations

import socket
import sys
import types

import httpx
import pytest

from azimut.engine import maplayers, media, reach

HERE = "http://127.0.0.1:8477/api/settings"


@pytest.fixture(autouse=True)
def names(monkeypatch):
    """The resolver, held to a few names and to no proxy: what a test's machine is set to does not count."""
    table = {
        "maps.example": ["93.184.216.34"], "cdn.example": ["93.184.216.35", "2606:2800:220:1::1"],
        "nas.home.example": ["192.168.1.20"], "home.example": ["127.0.0.1"], "mapped.example": ["::ffff:10.0.0.4"],
        "tunnel.example": ["198.18.0.7", "fc00::7"], "both.example": ["93.184.216.36", "127.0.0.1"],
    }
    asked: list[str] = []

    def resolve(name, port, **kwargs):
        asked.append(name)
        if name not in table:
            raise socket.gaierror("unknown")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (one, 0)) for one in table[name]]

    monkeypatch.setattr(reach, "resolve", resolve)
    monkeypatch.setattr(reach.urllib.request, "getproxies", dict)
    monkeypatch.setattr(reach.urllib.request, "proxy_bypass_environment", lambda name: False)
    return asked


@pytest.mark.parametrize("host", [
    "127.0.0.1", "127.8.9.1", "localhost", "localhost.", "LOCALHOST", "app.localhost", "[::1]", "0.0.0.0", "10.1.2.3",
    "192.168.1.1", "169.254.169.254", "fe80::1", "printer.local", "db.internal", "", None, "100.101.102.103",
    "127.1", "0x7f.1", "2130706433", "0177.0.0.1",
])
def test_a_host_of_this_computer_or_its_network_is_known_by_its_spelling(host):
    assert reach.is_local(host)


@pytest.mark.parametrize("host", ["example.org", "93.184.216.34", "2606:2800:220:1::1", "localhost.example.org", "1.org", "0x5db8d822"])
def test_a_host_of_the_internet_is_not_local(host):
    assert not reach.is_local(host)


@pytest.mark.parametrize("url", [
    HERE, "http://localhost:8477/", "http://[::1]:8477/", "http://192.168.1.1/", "http://home.example/",
    "http://mapped.example/", "http://",
])
def test_from_the_internet_nothing_of_this_network_is_followed(url):
    trail = reach.Trail("https://maps.example/a.kml")
    assert trail.allows("https://cdn.example/a.kml") and not trail.refused
    with pytest.raises(reach.LocalAddress, match="this computer or its network"):
        trail.check(url)
    assert trail.refused


@pytest.mark.parametrize("url", ["http://192.168.1.20:8080/a.kml", "http://localhost:8000/a.kml", "http://nas.home.example/a.kml"])
def test_an_address_given_on_the_analysts_own_network_is_followed_anywhere(url):
    trail = reach.Trail(url)
    assert trail.allows(HERE) and trail.allows("https://maps.example/") and not trail.refused


def test_a_router_s_own_ipv6_address_beside_one_at_home_takes_nothing_away(names, monkeypatch):
    """A NAS answers with its 192.168 address and the fd00 one its router gave: still the analyst's own."""
    table = {"nas.example": ["192.168.1.20", "fd12:3456::20"], "site.example": ["93.184.216.40", "fd12:3456::9"], "only.example": ["fd12:3456::7"]}
    monkeypatch.setattr(reach, "resolve", lambda name, port, **kwargs: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (one, 0)) for one in table[name]])
    assert reach.Trail("http://nas.example:5000/a.kml").free
    assert not reach.Trail("https://site.example/a.kml").free
    assert not reach.Trail("https://only.example/a.kml").free


@pytest.mark.parametrize("url", ["https:///clip", "pub.example/clip", ""])
def test_an_address_that_names_no_host_frees_nothing(url):
    trail = reach.Trail(url)
    assert not trail.free and not trail.allows(HERE)


def test_a_name_that_leads_both_ways_is_read_itself_and_frees_nothing_else():
    """A NAS known at home and on the internet is read; a name made to hold 127.0.0.1 among
    its addresses opens neither this computer nor another port of its own."""
    trail = reach.Trail("http://both.example/a.kml")
    assert not trail.free
    assert trail.allows("http://both.example/b.kml") and trail.allows("https://both.example/a.kml")
    assert trail.allows("https://cdn.example/a.kml") and not trail.refused
    for led in (HERE, "http://nas.home.example/", "http://both.example:8477/api/settings"):
        assert not trail.allows(led), led
    assert trail.refused
    trail = reach.Trail("http://both.example:5000/a.kml")
    assert trail.allows("http://both.example:5000/b.kml") and not trail.allows("http://both.example:8477/")


def test_a_tunnels_made_up_addresses_and_a_name_that_leads_nowhere_are_left_to_the_download():
    trail = reach.Trail("https://maps.example/a.kml")
    assert trail.allows("https://tunnel.example/a.kml") and trail.allows("https://nowhere.example/a.kml")


def test_a_name_is_looked_up_once_and_never_where_a_proxy_does_it(names, monkeypatch):
    trail = reach.Trail("https://maps.example/a.kml")
    for _ in range(3):
        assert trail.allows("https://cdn.example/a.kml")
    assert names == ["maps.example", "cdn.example"]
    names.clear()
    monkeypatch.setattr(reach.urllib.request, "getproxies", lambda: {"https": "http://proxy.example:3128"})
    trail = reach.Trail("https://maps.example/a.kml")
    assert trail.allows("https://home.example/") and names == []
    assert not trail.allows(HERE)  # its spelling still says so
    # a name the proxy is told to leave alone is looked up here, as the download itself does
    monkeypatch.setattr(reach.urllib.request, "proxy_bypass_environment", lambda name: name == "home.example")
    trail = reach.Trail("https://maps.example/a.kml")
    assert not trail.allows("https://home.example/") and names == ["home.example"]


def _served(monkeypatch, answers):
    """Trail's client, its requests answered from ``answers`` and the addresses asked kept."""
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        return answers[str(request.url)]

    real = reach.Trail.client
    monkeypatch.setattr(
        reach.Trail, "client", lambda self, **options: real(self, transport=httpx.MockTransport(answer), **options))
    return asked


def test_a_followed_layer_is_not_led_to_this_computer(monkeypatch):
    first = "https://maps.example/a.kml"
    asked = _served(monkeypatch, {first: httpx.Response(302, headers={"Location": HERE}), HERE: httpx.Response(200, text="keys")})
    with pytest.raises(maplayers.LayerFetchError, match="this computer or its network"):
        maplayers.fetch(first)
    assert asked == [first]


def test_a_followed_layer_still_moves_across_the_internet_and_a_local_one_is_read(monkeypatch):
    first, second, own = "https://maps.example/a.kml", "https://cdn.example/b.kml", "http://192.168.1.20/own.kml"
    asked = _served(monkeypatch, {
        first: httpx.Response(302, headers={"Location": second}), second: httpx.Response(200, content=b"moved"),
        own: httpx.Response(200, content=b"own"),
    })
    assert maplayers.fetch(first) == (b"moved", "a.kml")
    assert maplayers.fetch(own) == (b"own", "own.kml")
    assert asked == [first, second, own]


def test_a_layers_icon_is_not_led_to_this_computer(monkeypatch):
    first = "https://maps.example/pin.png"
    asked = _served(monkeypatch, {first: httpx.Response(302, headers={"Location": HERE}), HERE: httpx.Response(200, content=b"x")})
    assert maplayers._fetch_icon(first, reach.Trail("")) == b"" and asked == [first]


def test_a_followed_layer_names_no_icon_of_this_computer(monkeypatch):
    """The icon's address is the layer's to give, so it is held to where the layer came from."""
    asked: list[str] = []
    monkeypatch.setattr(maplayers, "_fetch_icon", lambda href, trail: asked.append(href) or b"")
    named = {"a": {"href": HERE}, "b": {"href": "https://cdn.example/pin.png"}}
    maplayers.icon_images(named, given="https://maps.example/a.kml")
    assert asked == ["https://cdn.example/pin.png"]
    asked.clear()
    maplayers.icon_images(named, given="http://192.168.1.20/a.kml")  # the analyst's own server
    assert asked == [HERE, "https://cdn.example/pin.png"]
    asked.clear()
    maplayers.icon_images(named)  # a file, which anybody may have written
    assert asked == ["https://cdn.example/pin.png"]


def test_the_icons_of_a_layer_look_a_host_up_once(monkeypatch):
    hrefs = [f"https://cdn.example/{n}.png" for n in range(3)]
    asked = _served(monkeypatch, {href: httpx.Response(404) for href in hrefs})
    looked: list[str] = []
    monkeypatch.setattr(reach, "resolve", lambda name, *a, **k: looked.append(name) or [(0, 0, 0, "", ("203.0.113.9", 0))])
    maplayers.icon_images({href: {"href": href} for href in hrefs})
    assert asked == hrefs and looked == ["cdn.example"]


class _Answer:
    def __init__(self, url: str) -> None:
        self.url, self.closed = url, False

    def close(self) -> None:
        self.closed = True


def test_yt_dlp_is_held_to_the_trail():
    """The real yt-dlp's own error, so an extractor treats a refusal as a connection that failed."""
    from yt_dlp.networking.exceptions import network_exceptions

    answers = {"https://maps.example/v": _Answer("https://cdn.example/v"), "https://maps.example/led": _Answer(HERE)}
    asked: list[str] = []

    class Ydl:
        def urlopen(self, req):
            asked.append(req if isinstance(req, str) else req.url)
            return answers[asked[-1]]

    ydl, trail = Ydl(), reach.Trail("https://maps.example/v")
    trail.watch(ydl)
    assert ydl.urlopen("https://maps.example/v").url == "https://cdn.example/v" and not trail.refused
    with pytest.raises(network_exceptions):  # an address its page names
        ydl.urlopen(types.SimpleNamespace(url=HERE))
    assert asked == ["https://maps.example/v"] and trail.refused
    with pytest.raises(network_exceptions):  # one it was redirected to
        ydl.urlopen("https://maps.example/led")
    assert answers["https://maps.example/led"].closed


def test_a_download_led_to_this_computer_says_so(monkeypatch, tmp_workspace):
    """yt-dlp's own words would blame the site, and gallery-dl's the link."""
    from azimut.workspace import Case

    class DownloadError(Exception):
        pass

    class Ydl:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def urlopen(self, req):
            return _Answer(HERE)

        def extract_info(self, url, download=False):
            try:
                self.urlopen(url)
            except Exception as exc:
                raise DownloadError("Unable to download webpage") from exc

    fake = types.ModuleType("yt_dlp")
    fake.YoutubeDL = Ydl
    fake.utils = types.SimpleNamespace(DownloadError=DownloadError)
    exceptions = types.ModuleType("yt_dlp.networking.exceptions")
    exceptions.TransportError = type("TransportError", (Exception,), {})
    for name, module in {
        "yt_dlp": fake, "yt_dlp.networking": types.ModuleType("yt_dlp.networking"), "yt_dlp.networking.exceptions": exceptions,
    }.items():
        monkeypatch.setitem(sys.modules, name, module)

    def unknown(*args, **kwargs):
        raise media.UnknownLink("no extractor recognizes this link")

    monkeypatch.setattr(media, "_download_via_gallery_dl", unknown)
    case = Case.create("led astray")
    with pytest.raises(reach.LocalAddress):
        media.download_url(case, "https://maps.example/v")
    monkeypatch.setattr(Ydl, "urlopen", lambda self, req: _Answer("https://cdn.example/v"))
    monkeypatch.setattr(Ydl, "extract_info", lambda self, url, download=False: None)
    with pytest.raises(media.UnknownLink):  # any other failure keeps its own words
        media.download_url(case, "https://maps.example/v")


@pytest.mark.parametrize("content,page", [
    (b"<!DOCTYPE html><html>", True), (b"\xef\xbb\xbf\n<html lang=en>", True), (b'{"keys": {"google": "x"}}', True),
    (b"[1, 2]", True), (b"\x89PNG\r\n\x1a\n", False), (b"{ not json", False), (b"", False), (b"<svg xmlns='x'/>", False),
    # named, since Windows takes no variable as long as this one's own name
    pytest.param(b"[" * 200_000, False, id="nested too deep"),
])
def test_a_page_or_a_programs_answer_is_never_a_file(content, page):
    assert media._is_a_page(content) is page


@pytest.mark.parametrize("content,page", [
    (b"<!DOCTYPE html><html>", True), (b'\n{"keys": {"google": "x"}}' + b" " * 600, True), (b"{ not json" + b"x" * 600, False),
    (b"\x00\x00\x00\x18ftypmp42", False), (b"", False),
])
def test_a_file_on_the_disk_is_read_the_same_way(tmp_path, content, page):
    path = tmp_path / "file"
    path.write_bytes(content)
    assert media._file_is_a_page(path) is page


def test_yt_dlps_file_is_looked_at_before_it_is_filed(monkeypatch, tmp_workspace):
    from pathlib import Path

    from azimut.workspace import Case

    served = {"bytes": b"<!doctype html><title>Sign in</title>"}

    class Ydl:
        def __init__(self, opts):
            self.folder = Path(opts["outtmpl"]).parent

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=False):
            return {"id": "v1", "title": "Clip", "ext": "mp4"}

        def process_ie_result(self, info, download=True):
            Path(self.prepare_filename(info)).write_bytes(served["bytes"])
            return info

        def prepare_filename(self, info):
            return str(self.folder / "Clip [v1].mp4")

    fake = types.ModuleType("yt_dlp")
    fake.YoutubeDL = Ydl
    fake.utils = types.SimpleNamespace(DownloadError=type("DownloadError", (Exception,), {}))
    monkeypatch.setitem(sys.modules, "yt_dlp", fake)
    case = Case.create("a page for a clip")
    with pytest.raises(RuntimeError, match="answered with a page"):
        media.download_url(case, "https://maps.example/v")
    assert case.page_entities(limit=10)["items"] == []
    assert not [path for path in case.path.rglob("*") if path.is_file() and "Clip" in path.name]
    served["bytes"] = b"\x00\x00\x00\x18ftypmp42" + b"\0" * 64
    assert media.download_url(case, "https://maps.example/v")["multi"] is False
