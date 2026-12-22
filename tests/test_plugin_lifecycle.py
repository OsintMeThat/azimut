"""A plugin's life while Azimut runs: stopped as it should be, never half replaced.

`host.on_stop` runs when a plugin is switched off, removed, replaced, refused for a file
changed, and when Azimut quits. A replace or a remove the disk refuses changes nothing.
A module this run already imported is used again only from the files it came from, and
a file refused while a fresh copy was being installed stops the old copy alone.
"""

from __future__ import annotations

import logging
import shutil
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from azimut import config, plugins

from pluginkit import (
    copy_of_fixture,
    entry,
    fixture_files,
    hello_module,
    install,
    isolated,
    put_folder,
    sign,
    zipped,
)


@pytest.fixture(autouse=True)
def plugins_apart(monkeypatch):
    yield from isolated(monkeypatch)


def ui_only_zip(version: str, line: str) -> bytes:
    """A plugin with no Python, whose UI says ``line``: it loads again at once."""
    with tempfile.TemporaryDirectory() as scratch:
        folder = copy_of_fixture(Path(scratch) / "hello", {"python": None, "version": version})
        shutil.rmtree(folder / "hello_plugin")
        script = folder / "ui" / "hello.js"
        script.write_text(script.read_text(encoding="utf-8").replace("Hello from", line), encoding="utf-8")
        sign(folder)
        return zipped({
            f"hello/{path.relative_to(folder).as_posix()}": path.read_bytes()
            for path in folder.rglob("*")
            if path.is_file()
        })


# -- on_stop -------------------------------------------------------------------------


def test_switching_a_plugin_off_calls_its_stop_and_on_again_does_not_register_it(client):
    put_folder()
    client.post("/api/plugins/hello/enable")
    assert hello_module().STOPPED == 0
    client.post("/api/plugins/hello/disable")
    assert hello_module().STOPPED == 1
    client.post("/api/plugins/hello/enable")
    client.post("/api/plugins/hello/disable")
    assert hello_module().STOPPED == 2
    assert hello_module().REGISTERED == 1
    # switching off one already off stops nothing again
    client.post("/api/plugins/hello/disable")
    assert hello_module().STOPPED == 2


def test_removing_or_replacing_a_plugin_calls_its_stop(client):
    install(client, zipped(fixture_files()), enable=True)
    install(client, zipped(fixture_files(version="0.2.0")), replace=True)
    assert hello_module().STOPPED == 1
    plugins.REGISTRY._reset_for_tests()
    install(client, zipped(fixture_files()), replace=True, enable=True)
    client.delete("/api/plugins/hello")
    assert hello_module().STOPPED == 1  # the module imported since the reset


def test_a_file_changed_under_a_loaded_plugin_stops_it(client):
    folder = put_folder()
    client.post("/api/plugins/hello/enable")
    script = folder / "ui" / "hello.js"
    script.write_bytes(script.read_bytes() + b"\n// changed")
    assert client.get("/plugins/hello/0.1.0/ui/hello.js").status_code == 404
    assert hello_module().STOPPED == 1


def test_azimut_quitting_calls_every_plugins_stop(tmp_workspace):
    config.ensure_workspace()
    put_folder()
    config.update_settings(lambda settings: settings.update(plugins_enabled=["hello"]))
    from azimut.server import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        assert client.get("/api/plugins/hello/greet").status_code == 200
        assert hello_module().STOPPED == 0
        # loaded at startup, before the event loop: never on it
        assert hello_module().ON_THE_LOOP is False
    assert hello_module().STOPPED == 1


def test_a_stop_that_raises_is_logged_and_the_others_still_run(client, caplog):
    folder = put_folder(signed=False)
    (folder / "hello_plugin" / "__init__.py").write_text(
        "CALLS = []\n"
        "def register(host):\n"
        "    def broken():\n"
        "        CALLS.append('broken')\n"
        "        raise RuntimeError('the child did not end')\n"
        "    host.on_stop(broken)\n"
        "    host.on_stop(lambda: CALLS.append('second'))\n"
        "    host.router.get('/ping')(lambda: {'ok': True})\n",
        encoding="utf-8",
    )
    sign(folder)
    client.post("/api/plugins/hello/enable")
    with caplog.at_level(logging.WARNING, logger="azimut.plugins"):
        assert client.post("/api/plugins/hello/disable").status_code == 200
    assert hello_module().CALLS == ["broken", "second"]
    assert "a stop function failed" in caplog.text
    assert client.get("/api/health").status_code == 200


def test_on_stop_takes_a_function():
    host = plugins.PluginHost("hello")
    with pytest.raises(TypeError):
        host.on_stop("not a function")  # type: ignore[arg-type]
    assert host.on_stop(print) is print


# -- on_status -----------------------------------------------------------------------


def status_of(client):
    return client.get("/api/plugins").json()["plugins"][0]["status"]


def test_a_plugin_says_one_line_of_itself_in_the_list_while_it_is_loaded(client):
    folder = put_folder(signed=False)
    (folder / "hello_plugin" / "__init__.py").write_text(
        "DAYS = [87]\n"
        "def register(host):\n"
        "    host.on_status(lambda: f'Full,\\n {DAYS[0]} days left')\n",
        encoding="utf-8",
    )
    sign(folder)
    assert status_of(client) is None
    client.post("/api/plugins/hello/enable")
    assert status_of(client) == "Full, 87 days left"
    # asked again on each listing
    hello_module().DAYS[0] = 86
    assert status_of(client) == "Full, 86 days left"
    client.post("/api/plugins/hello/disable")
    assert status_of(client) is None


@pytest.mark.parametrize(
    ("said", "shown"),
    [(None, None), ("", None), ("  \n ", None), (12, None), ("for \ud83d", "for ?"), ("x" * 500, "x" * plugins.STATUS_MAX)],
)
def test_a_status_is_one_bounded_line_or_none(said, shown):
    host = plugins.PluginHost("hello")
    assert host.status() is None
    host.on_status(lambda: said)
    assert host.status() == shown


def test_a_status_that_raises_is_logged_and_shows_nothing(caplog):
    host = plugins.PluginHost("hello")
    host.on_status(lambda: 1 / 0)
    with caplog.at_level(logging.WARNING, logger="azimut.plugins"):
        assert host.status() is None
    assert "its status function failed" in caplog.text
    with pytest.raises(TypeError):
        host.on_status("not a function")  # type: ignore[arg-type]


def test_a_plugin_switched_on_runs_register_off_the_event_loop(client):
    put_folder()
    client.post("/api/plugins/hello/enable")
    assert hello_module().ON_THE_LOOP is False


# -- a refused replace or remove changes nothing ------------------------------------------


def test_a_replace_the_disk_refuses_leaves_the_installed_copy_serving(client, monkeypatch):
    install(client, zipped(fixture_files()), enable=True)

    def held(staging, target):
        raise PermissionError(13, "The process cannot access the file", str(target))

    monkeypatch.setattr(plugins.dirswap, "swap_in", held)
    answer = install(client, zipped(fixture_files(version="0.2.0")), replace=True)
    assert answer.status_code == 422
    assert answer.json()["detail"] == (
        "the installed copy could not be replaced, something holds one of its files"
    )
    hello = entry(client)
    assert hello["loaded"] and hello["version"] == "0.1.0" and not hello["restart"]
    assert client.get("/api/plugins/hello/greet").status_code == 200
    assert hello_module().STOPPED == 0
    assert [path.name for path in config.plugins_dir().iterdir()] == ["hello"]


def test_a_remove_the_disk_refuses_leaves_the_plugin_serving(client, monkeypatch):
    put_folder()
    client.post("/api/plugins/hello/enable")

    def held(target):
        raise PermissionError(13, "The process cannot access the file", str(target))

    monkeypatch.setattr(plugins.dirswap, "discard", held)
    answer = client.delete("/api/plugins/hello")
    assert answer.status_code == 422
    assert "its folder could not be removed" in answer.json()["detail"]
    hello = entry(client)
    assert hello["loaded"] and hello["enabled"] and not hello["restart"]
    assert hello_module().STOPPED == 0


# -- a module is used again only from the files it came from ------------------------------


def test_a_plugin_signed_again_after_its_register_failed_waits_for_a_restart(client):
    folder = put_folder(signed=False)
    init = folder / "hello_plugin" / "__init__.py"
    working = init.read_text(encoding="utf-8")
    init.write_text("def register(host):\n    raise RuntimeError('no key set')\n", encoding="utf-8")
    sign(folder)
    first = client.post("/api/plugins/hello/enable").json()["plugins"][0]
    assert first["error"] == "RuntimeError: no key set"
    failed_module = sys.modules["hello_plugin"]
    # fixed and signed again in place, as 0.2.0: the module imported from 0.1.0 never runs it
    init.write_text(working, encoding="utf-8")
    manifest = folder / "plugin.json"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace('"0.1.0"', '"0.2.0"'), encoding="utf-8")
    sign(folder)
    hello = client.post("/api/plugins/hello/enable").json()["plugins"][0]
    assert hello["version"] == "0.2.0"
    assert not hello["loaded"] and hello["restart"] and hello["error"] is None
    assert sys.modules["hello_plugin"] is failed_module
    assert not hasattr(failed_module, "REGISTERED")


def test_after_a_failed_register_the_same_files_may_be_tried_again(client):
    folder = put_folder(signed=False)
    init = folder / "hello_plugin" / "__init__.py"
    init.write_text(
        "TRIES = []\n"
        "def register(host):\n"
        "    TRIES.append(1)\n"
        "    if len(TRIES) == 1:\n"
        "        raise RuntimeError('not yet')\n"
        "    host.router.get('/ping')(lambda: {'ok': True})\n",
        encoding="utf-8",
    )
    sign(folder)
    assert client.post("/api/plugins/hello/enable").json()["plugins"][0]["error"] == "RuntimeError: not yet"
    assert client.post("/api/plugins/hello/enable").json()["plugins"][0]["loaded"]
    assert client.get("/api/plugins/hello/ping").json() == {"ok": True}


# -- a refusal reaches the copy it was about ------------------------------------------------


def test_a_file_refused_on_the_old_copy_does_not_stop_the_new_one(client, monkeypatch):
    install(client, ui_only_zip("0.1.0", "Hello from"), enable=True)
    old = plugins.REGISTRY.served("hello")
    install(client, ui_only_zip("0.2.0", "Howdy from"), replace=True)
    new = plugins.REGISTRY.served("hello")
    assert new is not old and new.manifest.version == "0.2.0"
    # a request that began on the old copy, and reads the new one's file off the disk
    with monkeypatch.context() as patch:
        patch.setattr(plugins.REGISTRY, "served", lambda plugin_id: old)
        assert plugins.served_file("hello", "0.1.0", "ui/hello.js") is None
    assert plugins.REGISTRY.loaded["hello"] is new
    assert entry(client)["loaded"] and entry(client)["error"] is None
    assert client.get("/plugins/hello/0.2.0/ui/hello.js").status_code == 200
