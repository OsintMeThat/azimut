"""A page that stopped waiting for what it asked to be made gets nothing written.

Checked on the app's own server: through its middleware, a page gone is not seen the way
`Request.is_disconnected` looks for it, and the test client never leaves at all.
"""

from __future__ import annotations

import http.client
import io
import json
import socket
import threading
import time

import httpx
import pytest
from PIL import Image

from azimut import config, launcher
from azimut.api import mapplates as plates_api
from azimut.api import postclips
from azimut.engine import selfupdate


class Making:
    """Something long to make, which ends when the test says so."""

    def __init__(self) -> None:
        self.started, self.go = threading.Event(), threading.Event()

    def __call__(self, *_args, **_kwargs) -> bytes:
        self.started.set()
        assert self.go.wait(20)
        return b"made"


@pytest.fixture()
def port(tmp_workspace, monkeypatch):
    config.ensure_workspace()
    monkeypatch.setattr(selfupdate, "finishing", threading.Event())
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free = probe.getsockname()[1]
    server = launcher._build_server(free)
    runner = threading.Thread(target=server.run, name="test-server", daemon=True)
    runner.start()
    deadline = time.monotonic() + 30
    while not server.started:
        assert runner.is_alive() and time.monotonic() < deadline, "the server never started"
        time.sleep(0.05)
    try:
        yield free
    finally:
        server.force_exit = True
        server.should_exit = True
        runner.join(timeout=10)
        selfupdate.finishing.set()


def _post(port: int, path: str, **form) -> http.client.HTTPConnection:
    """A page's request sent, its answer not read yet."""
    asked = httpx.Request("POST", f"http://127.0.0.1{path}", **form)
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("POST", path, body=asked.read(), headers={"Content-Type": asked.headers["content-type"]})
    return connection


def _case(port: int) -> str:
    return json.loads(_post(port, "/api/cases", json={"name": "Convoy"}).getresponse().read())["id"]


def _asked(port: int, path: str, making: Making, leaves: bool, **form) -> dict | None:
    """What a page is answered, or None for one that leaves while its file is made."""
    page = _post(port, path, **form)
    assert making.started.wait(20)
    if leaves:
        page.close()
        time.sleep(0.3)
        making.go.set()
        # nobody is told when the server is done with it
        time.sleep(0.6)
        return None
    making.go.set()
    response = page.getresponse()
    assert response.status == 200
    return json.loads(response.read())


@pytest.mark.parametrize("leaves", [False, True])
def test_an_animated_map_is_filed_only_for_a_page_still_waiting(port, monkeypatch, leaves):
    making, filed = Making(), []
    cid = _case(port)

    async def made(*_args) -> bytes:
        return await postclips.run_in_threadpool(making)

    monkeypatch.setattr(postclips, "staged_video", made)
    monkeypatch.setattr(postclips.clip_engine, "made_from", lambda *_args: None)
    monkeypatch.setattr(postclips.clip_engine, "file_animation", lambda *args: filed.append(args[-1]) or {"path": "media/map.mp4"})
    answer = _asked(port, f"/api/cases/{cid}/scenes/animation", making, leaves,
                    data={"video": "media/convoy.mp4", "staged": "token", "beats": "[]"})
    assert filed == ([] if leaves else [b"made"])
    assert leaves or answer == {"path": "media/map.mp4"}


@pytest.mark.parametrize("leaves", [False, True])
def test_a_plate_is_written_only_for_a_page_still_waiting(port, monkeypatch, leaves, tmp_path):
    making, written = Making(), []
    cid = _case(port)
    monkeypatch.setattr(plates_api.mapplates, "png_bytes", making)
    monkeypatch.setattr(plates_api.exportdir, "write_out", lambda data, *_args: written.append(data) or tmp_path / "front.png")
    page = io.BytesIO()
    Image.new("RGB", (64, 48), (20, 23, 28)).save(page, "PNG")
    answer = _asked(port, f"/api/cases/{cid}/map-plates/export", making, leaves,
                    data={"format": "png", "filename": "Front"}, files={"frames": ("page.png", page.getvalue(), "image/png")})
    assert written == ([] if leaves else [b"made"])
    assert leaves or answer["file"] == "front.png"
