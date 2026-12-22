"""A workspace runs its own plugins, and no other's.

Every open goes through `workspace.open_workspace`: startup, a lock another Azimut let
go, Take it anyway, Use this folder and a move. Each one stops the plugins the new
workspace does not switch on, and loads those it does; a move carries a plugin on
without stopping it, and a plugin run from another workspace wakes again unregistered
when its files are the ones it ran from.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from azimut import config, plugins
from azimut.engine import workspacelock, workspacemove

from pluginkit import entry, hello_module, isolated, put_folder


@pytest.fixture(autouse=True)
def plugins_apart(monkeypatch):
    yield from isolated(monkeypatch)


@pytest.fixture(autouse=True)
def forget_the_last_move():
    workspacemove._move = None
    yield
    workspacemove._move = None


@pytest.fixture()
def short():
    """A base short enough for a workspace root on Windows (test_workspace_move.py)."""
    base = Path(tempfile.mkdtemp()).resolve()
    try:
        yield base
    finally:
        workspacelock.release()
        shutil.rmtree(base, ignore_errors=True)


def a_workspace(root: Path, *, enabled: list[str], plugins_in: dict[str, dict]) -> Path:
    """A workspace folder holding signed plugins and its own switches."""
    settings = root / ".azimut" / "settings"
    settings.mkdir(parents=True)
    (settings / "settings.json").write_text(json.dumps({"plugins_enabled": enabled}), encoding="utf-8")
    for folder, changes in plugins_in.items():
        put_folder(folder, into=root / ".azimut" / "plugins", **changes)
    return root


def ui_only(folder: Path) -> None:
    """Make a copied plugin one with no Python."""
    shutil.rmtree(folder / "hello_plugin")


@pytest.fixture()
def pointed(monkeypatch, short):
    """Workspace A, found through the pointer, running the test plugin."""
    monkeypatch.delenv("AZIMUT_HOME", raising=False)
    root = a_workspace(short / "a" / "Azimut", enabled=["hello"], plugins_in={"hello": {}})
    config.write_pointer(root)
    from azimut.server import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        assert entry(client)["loaded"], "the plugin A switches on loads at startup"
        yield client, root, short


def _wait_for_the_move(client, timeout: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        move = client.get("/api/settings/workspace").json()["move"]
        if move and move["done"]:
            return move
        time.sleep(0.01)
    raise AssertionError("the move never finished")


def test_using_another_folder_stops_this_ones_plugins_and_loads_its_own(pointed):
    client, root_a, short = pointed
    root_b = a_workspace(
        short / "b" / "Azimut",
        enabled=["other"],
        plugins_in={"other": {"id": "other", "name": "Other", "python": None}},
    )
    ui_only(root_b / ".azimut" / "plugins" / "other")
    from pluginkit import sign

    sign(root_b / ".azimut" / "plugins" / "other")

    used = client.post("/api/settings/workspace/use", json={"path": str(root_b)})
    assert used.status_code == 200, used.text

    # A's plugin answers no more, its data folder never pointed into B
    assert client.get("/api/plugins/hello/greet").status_code == 404
    assert client.get("/plugins/hello/0.1.0/ui/hello.js").status_code == 404
    assert hello_module().STOPPED == 1
    listing = client.get("/api/plugins").json()["plugins"]
    assert [(item["id"], item["loaded"]) for item in listing] == [("other", True)]
    assert client.get("/plugins/other/0.1.0/ui/hello.js").status_code == 200

    # back to A: the same Python wakes, registered once
    back = client.post("/api/settings/workspace/use", json={"path": str(root_a)})
    assert back.status_code == 200, back.text
    hello = entry(client)
    assert hello["loaded"] and not hello["restart"]
    assert hello_module().REGISTERED == 1
    assert client.get("/api/plugins/hello/greet").json()["data"] == str(config.plugin_data_dir() / "hello")
    assert [item["id"] for item in client.get("/api/plugins").json()["plugins"]] == ["hello"]


def test_another_workspaces_copy_of_a_plugin_that_ran_waits_for_a_restart(pointed):
    client, _root_a, short = pointed
    root_b = a_workspace(short / "b" / "Azimut", enabled=["hello"], plugins_in={"hello": {"version": "0.2.0"}})

    assert client.post("/api/settings/workspace/use", json={"path": str(root_b)}).status_code == 200

    hello = entry(client)
    assert hello["version"] == "0.2.0"
    assert not hello["loaded"] and hello["restart"] and hello["error"] is None
    assert client.get("/api/plugins/hello/greet").status_code == 404


def test_a_move_carries_a_running_plugin_on_without_stopping_it(pointed):
    client, root_a, short = pointed
    target = short / "volume" / "Azimut"

    assert client.post("/api/settings/workspace/move", json={"path": str(target)}).status_code == 200
    assert not _wait_for_the_move(client)["error"]

    hello = entry(client)
    assert hello["loaded"] and not hello["restart"]
    assert hello_module().STOPPED == 0 and hello_module().REGISTERED == 1
    served = plugins.REGISTRY.served("hello")
    assert served.root.resolve() == (target / ".azimut" / "plugins" / "hello").resolve()
    assert client.get("/plugins/hello/0.1.0/ui/hello.js").status_code == 200
    data = Path(client.get("/api/plugins/hello/greet").json()["data"])
    assert data.resolve().is_relative_to(target.resolve())


def _locked(monkeypatch, short) -> tuple[Path, Path]:
    monkeypatch.delenv("AZIMUT_HOME", raising=False)
    root = a_workspace(short / "shared" / "Azimut", enabled=["hello"], plugins_in={"hello": {}})
    lock = workspacelock.lock_path(root)
    lock.write_text(
        json.dumps({"host": "other-laptop", "pid": 4321, "port": 8477, "at": workspacelock._now()}),
        encoding="utf-8",
    )
    config.write_pointer(root)
    return root, lock


def test_taking_the_lock_loads_the_workspaces_plugins(monkeypatch, short):
    _locked(monkeypatch, short)
    from azimut.server import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        assert client.get("/api/plugins/hello/greet").status_code == 503
        assert "hello" not in plugins.REGISTRY.loaded

        assert client.post("/api/settings/workspace/take").status_code == 200

        assert client.get("/api/plugins/hello/greet").json()["text"] == "Hello, analyst"
        assert hello_module().ON_THE_LOOP is False


def test_a_lock_let_go_loads_the_plugins_off_the_event_loop(monkeypatch, short):
    _root, lock = _locked(monkeypatch, short)
    from azimut.server import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        assert client.get("/api/cases").status_code == 503
        lock.write_text("{}", encoding="utf-8")  # the other Azimut quit

        assert client.get("/api/cases").status_code == 200
        assert entry(client)["loaded"]
        # opened from the request guard, in a worker: its register never blocks the loop
        assert hello_module().ON_THE_LOOP is False
