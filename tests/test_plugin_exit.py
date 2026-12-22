"""A plugin's ``on_stop`` runs on every way out, even while a stream of its is open.

uvicorn waits for open responses before the app's shutdown, and skips that shutdown
when it gives up waiting. A plugin feed that only the plugin ends would hold the stop,
and the processes the plugin started would outlive Azimut. The launcher's server stops
the plugins before it waits (`launcher.AzimutServer`), on a console's Ctrl-C and on
Install and restart alike.
"""

from __future__ import annotations

import http.client
import socket
import sys
import threading
import time

import pytest

from azimut import config, launcher
from azimut.engine import selfupdate

from pluginkit import isolated, put_folder, sign

FEED = '''\
import asyncio
import threading

from fastapi.responses import StreamingResponse

STOPS = []


def register(host):
    ended = threading.Event()
    host.on_stop(ended.set)
    host.on_stop(lambda: STOPS.append("stopped"))

    @host.router.get("/feed")
    async def feed():
        async def turns():
            yield b"start\\n"
            while not ended.is_set():
                await asyncio.sleep(0.05)
            yield b"end\\n"

        return StreamingResponse(turns(), media_type="text/plain")
'''


@pytest.fixture(autouse=True)
def plugins_apart(monkeypatch):
    yield from isolated(monkeypatch)


@pytest.fixture()
def serving(tmp_workspace, monkeypatch):
    """A real server on a free port, running a plugin whose feed only its stop ends."""
    config.ensure_workspace()
    folder = put_folder("feed", signed=False, id="feed", name="Feed", python="feed_plugin")
    (folder / "hello_plugin").rename(folder / "feed_plugin")
    (folder / "feed_plugin" / "__init__.py").write_text(FEED, encoding="utf-8")
    (folder / "feed_plugin" / "words.py").unlink()
    sign(folder)
    config.update_settings(lambda settings: settings.update(plugins_enabled=["feed"]))
    # the restart's watchdog waits on this; set at the end, it never prints or installs
    monkeypatch.setattr(selfupdate, "finishing", threading.Event())
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = launcher._build_server(port)
    runner = threading.Thread(target=server.run, name="test-server", daemon=True)
    runner.start()
    deadline = time.monotonic() + 30
    while not server.started:
        assert runner.is_alive() and time.monotonic() < deadline, "the server never started"
        time.sleep(0.05)
    try:
        yield server, runner, port
    finally:
        server.force_exit = True
        server.should_exit = True
        runner.join(timeout=10)
        selfupdate.finishing.set()


def open_feed(port: int) -> tuple[http.client.HTTPResponse, list[bytes]]:
    """The plugin's feed, open, its first line read, the rest read on a thread."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("GET", "/api/plugins/feed/feed", headers={"Host": "127.0.0.1"})
    response = connection.getresponse()
    assert response.status == 200
    lines = [response.readline()]
    assert lines == [b"start\n"]
    threading.Thread(target=lambda: lines.extend(iter(response.readline, b"")), daemon=True).start()
    return response, lines


def stopped(runner: threading.Thread, within: float) -> bool:
    runner.join(timeout=within)
    return not runner.is_alive()


def test_ctrl_c_stops_a_plugin_whose_feed_is_open(serving):
    server, runner, port = serving
    _response, lines = open_feed(port)
    # what uvicorn's own Ctrl-C handler does
    server.handle_exit(2, None)
    # well inside the restart's grace: the plugin's stop ended its feed
    assert stopped(runner, within=6)
    assert sys.modules["feed_plugin"].STOPS == ["stopped"]
    deadline = time.monotonic() + 5
    while lines[-1] != b"end\n" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert lines == [b"start\n", b"end\n"]


def test_install_and_restart_stops_a_plugin_whose_feed_is_open(serving):
    server, runner, port = serving
    open_feed(port)
    launcher._stop_for_restart(server)
    assert stopped(runner, within=6)
    assert not server.force_exit, "it stopped cleanly, without the grace running out"
    # once, though the app's own shutdown asked again
    assert sys.modules["feed_plugin"].STOPS == ["stopped"]


def test_a_stop_that_never_returns_does_not_hold_the_port(serving, monkeypatch):
    from azimut import plugins

    server, runner, _port = serving
    monkeypatch.setattr(launcher, "PLUGIN_STOP_GRACE", 0.2)
    hold = threading.Event()
    # a stop that hangs on a child process that will not end
    plugins.REGISTRY.served("feed").host.on_stop(lambda: hold.wait(30))
    server.handle_exit(2, None)
    try:
        assert stopped(runner, within=6)
    finally:
        hold.set()
