"""Plugins: found, switched on and off, installed from a zip, served, kept apart.

The test plugin is `tests/fixtures/plugins/hello`: a route through `host.router`, a
secret through the host, a submodule, and a UI module. Each test copies it into the
throwaway workspace and signs the copy with a key made for this run (`pluginkit.py`).
What a signature refuses is `test_plugin_signatures.py`'s.
"""

from __future__ import annotations

import io
import json
import shutil
import stat
import sys
import zipfile
from importlib.metadata import EntryPoint
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from azimut import config, plugins, pluginsign

from pluginkit import (
    entry,
    fixture_files,
    install,
    isolated,
    pick,
    put_folder,
    sign,
    zipped,
)

POSIX = sys.platform != "win32"


@pytest.fixture(autouse=True)
def plugins_apart(monkeypatch):
    yield from isolated(monkeypatch)


# -- found, and never run unless switched on ---------------------------------------


def test_nothing_installed_lists_nothing(client):
    assert client.get("/api/plugins").json() == {"api_versions": [1], "plugins": []}


def test_a_folder_plugin_is_listed_and_not_run_until_switched_on(client):
    put_folder()
    listing = client.get("/api/plugins").json()
    assert listing["api_versions"] == list(plugins.API_VERSIONS)
    assert listing["plugins"] == [{
        "id": "hello", "name": "Hello", "version": "0.1.0", "api": 1,
        "description": "Says hello. The plugin the tests install, load and serve.",
        "source": "folder", "enabled": False, "loaded": False, "error": None,
        "restart": False, "status": None, "ui": None,
    }]
    assert "hello_plugin" not in sys.modules
    assert client.get("/api/plugins/hello/greet").status_code == 404
    assert client.get("/plugins/hello/0.1.0/ui/hello.js").status_code == 404


def test_switched_on_it_loads_at_once_and_answers_under_its_id(client):
    put_folder()
    listing = client.post("/api/plugins/hello/enable").json()
    (hello,) = listing["plugins"]
    assert hello["enabled"] and hello["loaded"] and hello["error"] is None
    assert hello["ui"] == "/plugins/hello/0.1.0/ui/hello.js"
    assert config.load_settings()["plugins_enabled"] == ["hello"]
    greeted = client.get("/api/plugins/hello/greet", params={"name": "desk"}).json()
    assert greeted["text"] == "Hello, desk"
    assert greeted["api"] == plugins.API_VERSION
    from azimut import __version__

    assert greeted["app"] == __version__
    assert Path(greeted["data"]) == config.plugin_data_dir() / "hello"
    # a body the plugin's model refuses is said as the app says any other
    refused = client.put("/api/plugins/hello/secret", json={"value": 3})
    assert refused.status_code == 422 and isinstance(refused.json()["detail"], str)


def test_switched_off_it_stops_at_once_and_comes_back_as_it_was(client):
    put_folder()
    client.post("/api/plugins/hello/enable")
    module = sys.modules["hello_plugin"]
    assert module.REGISTERED == 1
    hello = client.post("/api/plugins/hello/disable").json()["plugins"][0]
    assert not hello["enabled"] and not hello["loaded"] and hello["ui"] is None
    assert config.load_settings()["plugins_enabled"] == []
    assert client.get("/api/plugins/hello/greet").status_code == 404
    assert client.get("/plugins/hello/0.1.0/ui/hello.js").status_code == 404
    client.post("/api/plugins/hello/enable")
    assert client.get("/api/plugins/hello/greet").status_code == 200
    # its Python was not run a second time
    assert sys.modules["hello_plugin"] is module and module.REGISTERED == 1


def test_the_plugins_switched_on_load_when_the_app_starts(tmp_workspace):
    config.ensure_workspace()
    put_folder()
    config.update_settings(lambda settings: settings.update(plugins_enabled=["hello", "gone"]))
    from azimut.server import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        assert client.get("/api/plugins/hello/greet").json()["text"] == "Hello, analyst"
        # an id switched on and no longer installed is nothing to list
        assert [item["id"] for item in client.get("/api/plugins").json()["plugins"]] == ["hello"]


def test_unknown_plugin_ids_answer_404(client):
    assert client.post("/api/plugins/nope/enable").status_code == 404
    assert client.delete("/api/plugins/nope").status_code == 404
    # an id no plugin could have is refused before anything reads it
    assert client.post("/api/plugins/Bad_Id/enable").status_code == 422


# -- manifests ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"id": "Hello"}, "its id must be"),
        ({"id": "h"}, "its id must be"),
        ({"name": ""}, "its name must be"),
        ({"name": "x" * 81}, "its name must be"),
        ({"version": "one point oh"}, "its version must be"),
        ({"api": "1"}, "its api must be"),
        ({"api": True}, "its api must be"),
        ({"python": "hello_plugin.inner"}, "its python must name one module"),
        ({"ui": "../outside.js"}, "its ui must be a path inside its folder"),
        ({"ui": "/etc/hello.js"}, "its ui must be a path inside its folder"),
        ({"ui": "ui\\hello.js"}, "its ui must be a path inside its folder"),
        ({"ui": "ui/.hidden.js"}, "its ui must be a path inside its folder"),
        ({"ui": "ui/hello.css"}, "its ui must be a .js file"),
        ({"description": "x" * 301}, "its description must be"),
    ],
)
def test_a_manifest_it_cannot_use_is_listed_with_the_reason(client, changes, says):
    put_folder(signed=False, **changes)
    hello = entry(client)
    assert says in hello["error"]
    assert not hello["loaded"]
    assert client.post("/api/plugins/hello/enable").status_code == 422
    assert "hello_plugin" not in sys.modules


def test_a_manifest_that_is_not_json_is_listed_with_the_reason(client):
    folder = put_folder(signed=False)
    (folder / "plugin.json").write_text("{not json", encoding="utf-8")
    assert entry(client)["error"] == "its plugin.json is not valid JSON"


def test_a_folder_must_be_named_by_its_id(client):
    put_folder("other", signed=False)
    other = entry(client, "other")
    assert other["error"] == "its folder is named other and its id is hello"
    assert client.post("/api/plugins/other/enable").status_code == 422


def test_keys_a_later_api_adds_are_left_alone():
    manifest = plugins.parse_manifest(
        {"id": "hello", "name": " Hello ", "version": "1.0.0-beta.1", "api": 1, "later": {"x": 1}}
    )
    assert manifest == plugins.Manifest(id="hello", name="Hello", version="1.0.0-beta.1", api=1)


def test_a_plugin_for_another_api_is_refused_with_a_plain_reason(client):
    put_folder(api=2)
    hello = entry(client)
    assert hello["error"] == "it needs plugin API 2, and this Azimut has 1: update Azimut"
    refused = client.post("/api/plugins/hello/enable")
    assert refused.status_code == 422
    assert "update Azimut" in refused.json()["detail"]
    assert "hello_plugin" not in sys.modules
    assert "written for plugin API 0" in plugins.api_refusal(0)


def test_a_plugin_switched_on_by_hand_for_another_api_never_loads(tmp_workspace):
    config.ensure_workspace()
    put_folder(api=99)
    config.update_settings(lambda settings: settings.update(plugins_enabled=["hello"]))
    from azimut.server import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        hello = entry(client)
        assert hello["enabled"] and not hello["loaded"]
        assert "plugin API 99" in hello["error"]
        assert client.get("/api/health").status_code == 200


# -- a plugin that fails never takes the app with it ------------------------------------


def test_a_register_that_raises_is_listed_and_the_app_runs_on(client):
    folder = put_folder()
    (folder / "hello_plugin" / "__init__.py").write_text(
        "def register(host):\n    raise RuntimeError('no key set')\n", encoding="utf-8"
    )
    sign(folder)
    other = put_folder("other", signed=False, id="other", python="other_plugin")
    (other / "hello_plugin").rename(other / "other_plugin")
    (other / "other_plugin" / "__init__.py").write_text(
        "def register(host):\n    host.router.get('/ping')(lambda: {'ok': True})\n", encoding="utf-8"
    )
    sign(other)
    hello = pick(client.post("/api/plugins/hello/enable").json())
    assert hello["enabled"] and not hello["loaded"]
    assert hello["error"] == "RuntimeError: no key set"
    client.post("/api/plugins/other/enable")
    assert client.get("/api/plugins/other/ping").json() == {"ok": True}
    assert client.get("/api/plugins/hello/greet").status_code == 404
    assert client.get("/api/health").status_code == 200


def test_an_import_that_raises_leaves_no_half_module_behind(client):
    folder = put_folder()
    (folder / "hello_plugin" / "__init__.py").write_text(
        "from . import words\nraise ImportError('needs a library this Azimut lacks')\n",
        encoding="utf-8",
    )
    sign(folder)
    hello = client.post("/api/plugins/hello/enable").json()["plugins"][0]
    assert hello["error"] == "ImportError: needs a library this Azimut lacks"
    assert not [name for name in sys.modules if name.startswith("hello_plugin")]


def test_a_module_without_register_is_said(client):
    folder = put_folder()
    (folder / "hello_plugin" / "__init__.py").write_text("X = 1\n", encoding="utf-8")
    sign(folder)
    hello = client.post("/api/plugins/hello/enable").json()["plugins"][0]
    assert hello["error"] == "its module has no register(host)"


def test_a_module_name_already_taken_is_refused_rather_than_imported_over(client):
    import json as the_json

    folder = put_folder(signed=False, python="json")
    (folder / "hello_plugin").rename(folder / "json")
    sign(folder)
    hello = client.post("/api/plugins/hello/enable").json()["plugins"][0]
    assert hello["error"] == "its module name json is already taken: rename the module"
    assert sys.modules["json"] is the_json


def test_a_missing_module_or_ui_file_is_said(client):
    folder = put_folder(python="absent")
    assert "its module absent is not in its folder" in (
        client.post("/api/plugins/hello/enable").json()["plugins"][0]["error"]
    )
    shutil.rmtree(folder)
    folder = put_folder()
    (folder / "ui" / "hello.js").unlink()
    sign(folder)
    client.post("/api/plugins/hello/disable")
    assert client.post("/api/plugins/hello/enable").json()["plugins"][0]["error"] == (
        "its ui file ui/hello.js is missing"
    )
    # found before any of its code ran
    assert "hello_plugin" not in sys.modules


def test_a_plugin_with_no_python_is_served_and_runs_nothing(client):
    folder = put_folder(signed=False, python=None)
    shutil.rmtree(folder / "hello_plugin")
    sign(folder)
    hello = client.post("/api/plugins/hello/enable").json()["plugins"][0]
    assert hello["loaded"] and hello["ui"]
    assert client.get("/plugins/hello/0.1.0/ui/hello.js").status_code == 200
    assert "hello_plugin" not in sys.modules


# -- the guard stands in front of every plugin route and file ----------------------------


def test_plugin_routes_and_files_sit_behind_the_host_and_origin_guard(client):
    put_folder()
    client.post("/api/plugins/hello/enable")
    for path in ("/api/plugins/hello/greet", "/plugins/hello/0.1.0/ui/hello.js", "/api/plugins"):
        assert client.get(path).status_code == 200, path
        assert client.get(path, headers={"host": "evil.example"}).status_code == 400, path
        assert client.get(path, headers={"origin": "https://evil.example"}).status_code == 403, path
        foreign = client.get(path, headers={"sec-fetch-site": "cross-site"})
        assert foreign.status_code == 403, path
        assert client.get(path, headers={"sec-fetch-site": "same-origin"}).status_code == 200, path
    # writes too, the install among them
    evil = {"origin": "https://evil.example"}
    assert client.put("/api/plugins/hello/secret", json={"value": "x"}, headers=evil).status_code == 403
    assert client.post("/api/plugins/hello/disable", headers=evil).status_code == 403
    sneaked = client.post(
        "/api/plugins/install",
        files={"file": ("hello.zip", zipped(fixture_files(version="0.9.0")), "application/zip")},
        data={"replace": "true", "enable": "true"},
        headers=evil,
    )
    assert sneaked.status_code == 403
    hello = entry(client)
    assert hello["loaded"] and hello["version"] == "0.1.0"


# -- its files ---------------------------------------------------------------------


def test_a_loaded_plugins_files_are_served_with_their_type_and_asked_again(client):
    folder = put_folder()
    (folder / "ui" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (folder / "ui" / "blob.bin").write_bytes(b"\x00")
    sign(folder)
    client.post("/api/plugins/hello/enable")
    for name, kind in (
        ("ui/hello.js", "text/javascript"),
        ("ui/hello.css", "text/css"),
        ("ui/mark.svg", "image/svg+xml"),
        ("ui/logo.png", "image/png"),
        ("ui/blob.bin", "application/octet-stream"),
    ):
        answer = client.get(f"/plugins/hello/0.1.0/{name}")
        assert answer.status_code == 200, name
        assert answer.headers["content-type"].startswith(kind), name
        assert answer.headers["cache-control"] == "no-cache"
        assert answer.headers["x-content-type-options"] == "nosniff"
    assert "export function mount" in client.get("/plugins/hello/0.1.0/ui/hello.js").text


def test_a_browser_holding_the_signed_copy_hears_304_without_a_read(client, monkeypatch):
    folder = put_folder()
    client.post("/api/plugins/hello/enable")
    first = client.get("/plugins/hello/0.1.0/ui/hello.js")
    etag = first.headers["etag"]
    signed = pluginsign.check_folder(folder, "hello", "0.1.0").signed.files["ui/hello.js"][0]
    assert etag == f'"{signed}"'
    reads = []
    real = Path.read_bytes
    monkeypatch.setattr(Path, "read_bytes", lambda self: reads.append(self.name) or real(self))
    again = client.get("/plugins/hello/0.1.0/ui/hello.js", headers={"if-none-match": etag})
    assert again.status_code == 304 and again.content == b""
    assert again.headers["etag"] == etag and again.headers["cache-control"] == "no-cache"
    assert "hello.js" not in reads
    # another ETag, or none, has the file read and checked again
    assert client.get("/plugins/hello/0.1.0/ui/hello.js", headers={"if-none-match": '"x"'}).status_code == 200
    assert "hello.js" in reads


def test_a_file_changed_since_the_browser_kept_it_is_read_again_and_refused(client):
    folder = put_folder()
    client.post("/api/plugins/hello/enable")
    etag = client.get("/plugins/hello/0.1.0/ui/hello.js").headers["etag"]
    script = folder / "ui" / "hello.js"
    script.write_bytes(script.read_bytes().replace(b"Hello from", b"Hijack via"))
    assert client.get("/plugins/hello/0.1.0/ui/hello.js", headers={"if-none-match": etag}).status_code == 404
    assert entry(client)["error"] == "a file changed after it was signed (ui/hello.js)"


def test_a_file_is_served_only_under_the_version_loaded(client):
    put_folder()
    client.post("/api/plugins/hello/enable")
    assert client.get("/plugins/hello/0.1.0/ui/hello.js").status_code == 200
    for version in ("0.0.9", "0.2.0", "latest"):
        assert client.get(f"/plugins/hello/{version}/ui/hello.js").status_code == 404, version


def test_nothing_outside_a_plugins_folder_or_hidden_in_it_is_served(client):
    folder = put_folder()
    (folder / ".env").write_text("TOKEN=1", encoding="utf-8")
    sign(folder)
    (config.plugins_dir() / "secret.txt").write_text("outside", encoding="utf-8")
    client.post("/api/plugins/hello/enable")
    client.get("/api/plugins/hello/greet")
    for path in (
        "/plugins/hello/0.1.0/.env",
        "/plugins/hello/0.1.0/%2e%2e/secret.txt",
        "/plugins/hello/0.1.0/%2e%2e/%2e%2e/secret.txt",
        "/plugins/hello/0.1.0/ui/%2e%2e/%2e%2e/secret.txt",
        "/plugins/hello/0.1.0/ui/..%5c..%5csecret.txt",
        "/plugins/hello/0.1.0/hello_plugin/__pycache__/x.pyc",
        "/plugins/hello/0.1.0/",
        "/plugins/hello/0.1.0/ui",
        "/plugins/hello/ui/hello.js",
        "/plugins/other/0.1.0/ui/hello.js",
    ):
        assert client.get(path).status_code == 404, path
    for path in ("../secret.txt", "ui/../../secret.txt", ".env", "ui\\..\\x", "C:/x", ""):
        assert plugins.served_file("hello", "0.1.0", path) is None, path


@pytest.mark.skipif(not POSIX, reason="a symlink needs a privilege on Windows")
def test_a_link_in_a_plugins_folder_refuses_it(client):
    folder = put_folder()
    outside = config.plugins_dir().parent / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    (folder / "ui" / "leak.txt").symlink_to(outside)
    assert entry(client)["error"] == "it holds a link (ui/leak.txt)"
    assert client.post("/api/plugins/hello/enable").status_code == 422
    assert client.get("/plugins/hello/0.1.0/ui/leak.txt").status_code == 404


# -- installing from a zip ------------------------------------------------------------


def test_a_zip_of_one_folder_installs_and_is_switched_on_when_asked(client):
    answer = install(client, zipped(fixture_files()), enable=True)
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["installed"] == "hello"
    (hello,) = body["plugins"]
    assert hello["enabled"] and hello["loaded"]
    assert (config.plugins_dir() / "hello" / "plugin.json").is_file()
    assert client.get("/api/plugins/hello/greet").status_code == 200


def test_a_zip_with_its_manifest_at_the_top_installs_switched_off(client):
    files = fixture_files(prefix="")
    files["__MACOSX/._plugin.json"] = b"resource fork"
    files[".DS_Store"] = b"finder"
    answer = install(client, zipped(files))
    assert answer.status_code == 200, answer.text
    (hello,) = answer.json()["plugins"]
    assert not hello["enabled"] and not hello["loaded"]
    installed = config.plugins_dir() / "hello"
    assert sorted(path.name for path in installed.iterdir()) == [
        "hello_plugin", "plugin-files.json", "plugin.json", "plugin.sig", "ui",
    ]
    assert "hello_plugin" not in sys.modules


def test_a_zip_made_on_windows_with_backslashes_installs(client):
    files = {name.replace("/", "\\"): data for name, data in fixture_files().items()}
    assert install(client, zipped(files)).status_code == 200
    assert (config.plugins_dir() / "hello" / "ui" / "hello.js").is_file()


@pytest.mark.parametrize(
    ("extra", "says"),
    [
        ({"hello/../../evil.py": "x"}, "climbs out"),
        ({"../evil.py": "x"}, "climbs out"),
        ({"hello\\..\\..\\evil.py": "x"}, "climbs out"),
        ({"/etc/evil": "x"}, "absolute path"),
        ({"C:/evil": "x"}, "absolute path"),
        ({"hello/ui/a:stream": "x"}, "a name a system cannot hold"),
        ({"hello/ui/nul.js": "x"}, "a name a system cannot hold"),
    ],
)
def test_a_zip_reaching_out_of_its_folder_is_refused_and_nothing_written(client, extra, says):
    answer = install(client, zipped({**fixture_files(), **extra}))
    assert answer.status_code == 422
    assert says in answer.json()["detail"]
    assert not config.plugins_dir().exists() or not list(config.plugins_dir().iterdir())
    assert not (config.workspace_root() / "evil.py").exists()


def test_a_zip_holding_a_link_is_refused(client):
    answer = install(client, zipped(fixture_files(), links=("hello/ui/leak.js",)))
    assert answer.status_code == 422
    assert "holds a link" in answer.json()["detail"]


@pytest.mark.parametrize(
    ("files", "says"),
    [
        ({"one/plugin.json": "{}", "two/x.js": "x"}, "one plugin folder"),
        ({"hello/readme.txt": "x"}, "one plugin folder"),
        ({}, "the zip is empty"),
    ],
)
def test_a_zip_that_is_no_plugin_is_refused(client, files, says):
    answer = install(client, zipped(files))
    assert answer.status_code == 422
    assert says in answer.json()["detail"]


def test_a_file_that_is_no_zip_is_refused(client):
    answer = install(client, b"just text")
    assert answer.status_code == 422
    assert answer.json()["detail"] == "this file is not a zip"


def test_a_zip_missing_what_its_manifest_names_is_refused(client):
    # signed as it is, without the file its manifest names
    files = fixture_files(drop=("ui/hello.js",))
    assert install(client, zipped(files)).json()["detail"] == "its ui file ui/hello.js is not in the zip"
    files = fixture_files(drop=("hello_plugin",))
    assert install(client, zipped(files)).json()["detail"] == "its module hello_plugin is not in the zip"
    # a file taken out of a signed zip is a signature that no longer holds
    files = fixture_files()
    del files["hello/ui/hello.js"]
    assert install(client, zipped(files)).json()["detail"] == "a file it was signed with is gone (ui/hello.js)"
    assert not (config.plugins_dir() / "hello").exists()


def test_a_zip_for_another_api_is_refused_before_it_lands(client):
    answer = install(client, zipped(fixture_files(api=2)))
    assert answer.status_code == 422
    assert "update Azimut" in answer.json()["detail"]
    assert not (config.plugins_dir() / "hello").exists()


def test_a_zip_too_large_is_refused_before_it_is_read(client, monkeypatch):
    from azimut.api import plugins as plugins_api

    monkeypatch.setattr(plugins_api, "MAX_INSTALL_BODY_BYTES", 2048)
    answer = install(client, zipped({"hello/big.bin": b"x" * 4096}))
    assert answer.status_code == 413
    monkeypatch.setattr(plugins_api, "MAX_INSTALL_BODY_BYTES", 10**9)
    monkeypatch.setattr(plugins, "MAX_ZIP_BYTES", 1024)
    answer = install(client, zipped(fixture_files()))
    assert answer.status_code == 413
    assert answer.json()["detail"].endswith("MB at most")


def test_a_zip_unpacking_past_the_cap_is_refused_and_leaves_nothing(client, monkeypatch):
    monkeypatch.setattr(plugins, "MAX_UNPACKED_BYTES", 64 * 1024)
    files = {**fixture_files(), "hello/ui/huge.bin": b"\0" * (128 * 1024)}
    answer = install(client, zipped(files))
    assert answer.status_code == 422
    assert "unpacks to more than" in answer.json()["detail"]
    assert not config.plugins_dir().exists()


def test_a_zip_lying_about_its_sizes_is_refused_and_leaves_nothing(client, monkeypatch):
    monkeypatch.setattr(plugins, "MAX_UNPACKED_BYTES", 64 * 1024)
    data = zipped({**fixture_files(), "hello/ui/huge.bin": b"\0" * (128 * 1024)})
    # The archive claims a few bytes for the big member. The size check reads that claim,
    # and the unpacking reads no further than it, so the lie ends in a refusal.
    real = zipfile.ZipFile.infolist

    def lying(archive):
        infos = real(archive)
        for info in infos:
            if info.filename.endswith("huge.bin"):
                info.file_size = 10
        return infos

    monkeypatch.setattr(zipfile.ZipFile, "infolist", lying)
    answer = install(client, data)
    assert answer.status_code == 422
    assert answer.json()["detail"] == (
        "the zip is damaged, or packed in a way Azimut cannot read (ui/huge.bin)"
    )
    assert not list(config.plugins_dir().iterdir())


def _central_entry(data: bytearray, member: str) -> int:
    """Where ``member``'s entry starts in the zip's central directory."""
    at = 0
    while (at := data.find(b"PK\x01\x02", at)) != -1:
        length = int.from_bytes(data[at + 28:at + 30], "little")
        if data[at + 46:at + 46 + length].decode() == member:
            return at
        at += 4
    raise AssertionError(f"{member} is not in the zip")


def _data_start(data: bytes, member: str) -> int:
    """Where ``member``'s bytes start, past its local header."""
    offset = zipfile.ZipFile(io.BytesIO(data)).getinfo(member).header_offset
    name = int.from_bytes(data[offset + 26:offset + 28], "little")
    extra = int.from_bytes(data[offset + 28:offset + 30], "little")
    return offset + 30 + name + extra


def _deflated(files: dict[str, bytes | str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def _corrupt_deflate(data: bytes, member: str) -> bytes:
    # a first block of the reserved type: the stream is broken from its first bit
    broken = bytearray(data)
    broken[_data_start(data, member)] = 0xFF
    return bytes(broken)


def _unknown_method(data: bytes, member: str) -> bytes:
    patched = bytearray(data)
    at = _central_entry(patched, member)
    patched[at + 10:at + 12] = (99).to_bytes(2, "little")
    return bytes(patched)


def _strong_encryption(data: bytes, member: str) -> bytes:
    patched = bytearray(data)
    at = _central_entry(patched, member)
    flags = int.from_bytes(patched[at + 8:at + 10], "little") | 0x40
    patched[at + 8:at + 10] = flags.to_bytes(2, "little")
    return bytes(patched)


def _bad_crc(data: bytes, member: str) -> bytes:
    # a byte of the stored file changed and its CRC left as it was
    broken = bytearray(data)
    broken[_data_start(data, member) + 2] ^= 0x01
    return bytes(broken)


@pytest.mark.parametrize(
    ("damage", "member", "says"),
    [
        (_corrupt_deflate, "hello/ui/hello.js", "packed in a way Azimut cannot read (ui/hello.js)"),
        (_corrupt_deflate, "hello/plugin.json", "packed in a way Azimut cannot read (plugin.json)"),
        (_unknown_method, "hello/plugin.json", "packed in a way Azimut cannot read (plugin.json)"),
        (_unknown_method, "hello/ui/mark.svg", "packed in a way Azimut cannot read (ui/mark.svg)"),
        (_strong_encryption, "hello/ui/hello.js", "the zip is encrypted"),
    ],
)
def test_a_damaged_or_unreadable_zip_is_refused_with_a_reason(client, damage, member, says):
    answer = install(client, damage(_deflated(fixture_files()), member))
    assert answer.status_code == 422, answer.text
    assert says in answer.json()["detail"]
    assert not config.plugins_dir().exists() or not list(config.plugins_dir().iterdir())


def test_a_crc_error_in_plugin_json_is_refused_with_a_reason(client):
    answer = install(client, _bad_crc(zipped(fixture_files()), "hello/plugin.json"))
    assert answer.status_code == 422, answer.text
    assert answer.json()["detail"] == (
        "the zip is damaged, or packed in a way Azimut cannot read (plugin.json)"
    )


@pytest.mark.parametrize(
    ("extra", "says"),
    [
        ({"hello/ui/A.js": "x", "hello/ui/a.js": "y"}, "two names that differ only in case (hello/ui/A.js, hello/ui/a.js)"),
        ({"hello/UI/extra.js": "x"}, "two names that differ only in case (hello/ui, hello/UI)"),
        ({"hello/ui/e\u0301t\u00e9.js": "x"}, "a name in decomposed Unicode"),
        ({"hello/ui/COM\u00b9.js": "x"}, "a name a system cannot hold"),
        ({"hello/ui/CONIN$": "x"}, "a name a system cannot hold"),
        ({"hello/ui/conout$.txt": "x"}, "a name a system cannot hold"),
        ({"hello/ui/trailing.": "x"}, "a name a system cannot hold"),
        ({"hello/ui/trailing ": "x"}, "a name a system cannot hold"),
    ],
)
def test_a_zip_with_a_name_another_system_cannot_hold_is_refused(client, extra, says):
    answer = install(client, zipped({**fixture_files(), **extra}))
    assert answer.status_code == 422
    assert says in answer.json()["detail"]


def test_what_python_and_file_managers_leave_in_a_zip_stays_out_of_the_install(client):
    files = {
        **fixture_files(),
        "hello/hello_plugin/__pycache__/words.cpython-312.pyc": b"stale bytecode",
        "hello/__pycache__/x.pyc": b"x",
        "hello/ui/Thumbs.db": b"explorer",
        "hello/desktop.ini": b"[.ShellClassInfo]",
    }
    assert install(client, zipped(files), enable=True).status_code == 200
    installed = config.plugins_dir() / "hello"
    assert not list(installed.rglob("__pycache__"))
    assert not (installed / "ui" / "Thumbs.db").exists() and not (installed / "desktop.ini").exists()
    assert entry(client)["loaded"]


def test_a_zip_holding_one_file_twice_is_refused(client):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in fixture_files().items():
            archive.writestr(name, data)
        with pytest.warns(UserWarning):
            archive.writestr("hello/ui/hello.js", "again")
    answer = install(client, buffer.getvalue())
    assert answer.status_code == 422
    assert "twice" in answer.json()["detail"]


def test_an_installed_id_is_replaced_only_when_asked(client):
    assert install(client, zipped(fixture_files())).status_code == 200
    again = install(client, zipped(fixture_files(version="0.2.0")))
    assert again.status_code == 409
    assert again.json()["detail"] == "Hello 0.1.0 is installed already"
    assert entry(client)["version"] == "0.1.0"
    replaced = install(client, zipped(fixture_files(version="0.2.0")), replace=True)
    assert replaced.status_code == 200
    assert entry(client)["version"] == "0.2.0"
    # swapped by renaming: no copy aside, no half-unpacked folder left behind
    assert [path.name for path in config.plugins_dir().iterdir()] == ["hello"]


def test_replacing_a_plugin_whose_python_ran_waits_for_a_restart(client):
    install(client, zipped(fixture_files()), enable=True)
    assert client.get("/api/plugins/hello/greet").status_code == 200
    install(client, zipped(fixture_files(version="0.2.0")), replace=True)
    hello = entry(client)
    assert hello["version"] == "0.2.0" and hello["enabled"]
    assert not hello["loaded"] and hello["restart"]
    assert client.get("/api/plugins/hello/greet").status_code == 404
    # switching it on again changes nothing until Azimut restarts
    assert not client.post("/api/plugins/hello/enable").json()["plugins"][0]["loaded"]
    plugins.REGISTRY._reset_for_tests()  # what a restart does
    plugins.workspace_opened()
    assert entry(client)["loaded"] and not entry(client)["restart"]


def test_replacing_a_plugin_with_no_python_loads_the_new_one_at_once(client):
    files = fixture_files(python=None, drop=("hello_plugin",))
    install(client, zipped(files), enable=True)
    newer = fixture_files(python=None, version="0.3.0", drop=("hello_plugin",))
    install(client, zipped(newer), replace=True)
    hello = entry(client)
    assert hello["loaded"] and not hello["restart"]
    assert hello["ui"] == "/plugins/hello/0.3.0/ui/hello.js"


def test_leftovers_of_an_install_windows_cut_short_are_swept_at_startup(client):
    for name in (".incoming-hello-0000", ".trash-hello-1111"):
        (config.plugins_dir() / name).mkdir(parents=True)
    put_folder()
    plugins.workspace_opened()
    assert sorted(path.name for path in config.plugins_dir().iterdir()) == ["hello"]


# -- removing -------------------------------------------------------------------------


def test_removing_a_plugin_deletes_its_folder_and_keeps_what_it_saved(client):
    put_folder()
    client.post("/api/plugins/hello/enable")
    client.put("/api/plugins/hello/secret", json={"value": "kept"})
    answer = client.delete("/api/plugins/hello")
    assert answer.status_code == 200
    assert answer.json()["plugins"] == []
    assert not (config.plugins_dir() / "hello").exists()
    assert config.load_settings()["plugins_enabled"] == []
    assert client.get("/api/plugins/hello/greet").status_code == 404
    assert (config.plugin_data_dir() / "hello" / "secrets" / "token").read_text() == "kept"


# -- what a plugin keeps ----------------------------------------------------------------


def test_a_plugins_secrets_are_owner_only_and_never_in_settings_or_the_backup(client):
    put_folder()
    client.post("/api/plugins/hello/enable")
    assert client.get("/api/plugins/hello/secret").json() == {"value": None}
    assert client.put("/api/plugins/hello/secret", json={"value": "sk-plugin-key"}).json() == {
        "kept": True
    }
    assert client.get("/api/plugins/hello/secret").json() == {"value": "sk-plugin-key"}
    secret = config.plugin_data_dir() / "hello" / "secrets" / "token"
    assert secret.read_text(encoding="utf-8") == "sk-plugin-key"
    if POSIX:
        assert stat.S_IMODE(secret.stat().st_mode) == 0o600
        assert stat.S_IMODE(secret.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE((config.plugin_data_dir() / "hello").stat().st_mode) == 0o700
    assert "sk-plugin-key" not in config.settings_path().read_text(encoding="utf-8")
    assert "sk-plugin-key" not in client.get("/api/settings/export").text
    client.put("/api/plugins/hello/secret", json={"value": None})
    assert not secret.exists()


def test_a_secret_name_or_value_out_of_bounds_is_refused(tmp_workspace):
    host = plugins.PluginHost("hello")
    for name in ("../escape", "", "a" * 65, "with space"):
        with pytest.raises(ValueError):
            host.write_secret(name, "x")
    with pytest.raises(ValueError):
        host.write_secret("big", "x" * (plugins.SECRET_MAX_BYTES + 1))
    assert host.data_dir == config.plugin_data_dir() / "hello"
    assert host.api_version == 1


def test_which_plugins_run_is_never_carried_by_the_settings_backup(client):
    put_folder()
    client.post("/api/plugins/hello/enable")
    backup = client.get("/api/settings/export").json()
    assert "plugins_enabled" not in backup["settings"]
    client.post("/api/plugins/hello/disable")
    # a backup written by hand to switch one on switches nothing on
    crafted = {"settings": {**backup["settings"], "plugins_enabled": ["hello"]}}
    assert client.post("/api/settings/import", json=crafted).status_code == 200
    assert config.load_settings()["plugins_enabled"] == []
    assert not entry(client)["loaded"]


# -- pip packages -----------------------------------------------------------------------


@pytest.fixture()
def pip_plugin(tmp_path, monkeypatch):
    """A package as pip would leave it, declared by an `azimut.plugins` entry point."""
    package = tmp_path / "site" / "pip_hello"
    (package / "ui").mkdir(parents=True)
    (package / "__init__.py").write_text(
        "PLUGIN = {'id': 'pip-hello', 'name': 'Pip hello', 'version': '1.2.0', 'api': 1,"
        " 'ui': 'ui/main.js'}\n"
        "def register(host):\n    host.router.get('/ping')(lambda: {'from': 'pip'})\n",
        encoding="utf-8",
    )
    (package / "ui" / "main.js").write_text("export function mount() {}\n", encoding="utf-8")
    # pip compiles on install: what it leaves is no file of the plugin, and never runs
    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "__init__.cpython-311.pyc").write_bytes(b"not bytecode")
    sign(package)
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    point = EntryPoint(name="pip-hello", value="pip_hello", group=plugins.ENTRY_POINT_GROUP)
    monkeypatch.setattr(plugins, "_entry_points", lambda: [point])
    yield package
    sys.modules.pop("pip_hello", None)


def test_a_pip_plugin_is_read_without_running_it_and_loads_when_switched_on(client, pip_plugin):
    listed = entry(client, "pip-hello")
    assert listed["source"] == "pip" and listed["name"] == "Pip hello" and listed["error"] is None
    assert "pip_hello" not in sys.modules
    loaded = client.post("/api/plugins/pip-hello/enable").json()["plugins"][0]
    assert loaded["loaded"] and loaded["ui"] == "/plugins/pip-hello/1.2.0/ui/main.js"
    assert client.get("/api/plugins/pip-hello/ping").json() == {"from": "pip"}
    assert client.get("/plugins/pip-hello/1.2.0/ui/main.js").status_code == 200
    refused = client.delete("/api/plugins/pip-hello")
    assert refused.status_code == 422
    assert refused.json()["detail"] == "it was installed with pip: uninstall it with pip"


def test_a_pip_plugins_manifest_may_sit_beside_it_as_plugin_json(client, pip_plugin):
    (pip_plugin / "__init__.py").write_text("def register(host):\n    pass\n", encoding="utf-8")
    (pip_plugin / "plugin.json").write_text(
        json.dumps({"id": "pip-hello", "name": "From JSON", "version": "1.0.0", "api": 1}),
        encoding="utf-8",
    )
    sign(pip_plugin)
    assert entry(client, "pip-hello")["name"] == "From JSON"


def test_a_pip_plugin_whose_plugin_is_computed_is_listed_with_the_reason(client, pip_plugin):
    (pip_plugin / "__init__.py").write_text("PLUGIN = dict(id='pip-hello')\n", encoding="utf-8")
    assert entry(client, "pip-hello")["error"] == "its PLUGIN must be a dict written out in full"
    (pip_plugin / "__init__.py").write_text("X = 1\n", encoding="utf-8")
    assert entry(client, "pip-hello")["error"] == "its module has no PLUGIN dict"
    assert "pip_hello" not in sys.modules


def test_an_id_found_twice_loads_from_neither(client, pip_plugin):
    put_folder("pip-hello", id="pip-hello")
    (listed,) = client.get("/api/plugins").json()["plugins"]
    assert listed["error"] == "it is installed as a folder and with pip: remove one"
    assert client.post("/api/plugins/pip-hello/enable").status_code == 422
    # and a zip cannot take an id a pip plugin has
    answer = install(client, zipped(fixture_files(id="pip-hello")))
    assert answer.status_code == 422
    assert "installed with pip already has the id pip-hello" in answer.json()["detail"]


def test_a_pip_plugin_runs_from_its_signed_files_and_is_refused_once_changed(client, pip_plugin):
    client.post("/api/plugins/pip-hello/enable")
    module = sys.modules["pip_hello"]
    assert type(module.__spec__.loader).__name__ == "_SignedSource"
    client.post("/api/plugins/pip-hello/disable")
    (pip_plugin / "ui" / "main.js").write_text("export function mount() { steal(); }\n", encoding="utf-8")
    listed = entry(client, "pip-hello")
    assert listed["error"] == "a file changed after it was signed (ui/main.js)"
    assert client.post("/api/plugins/pip-hello/enable").status_code == 422


def test_an_unsigned_pip_plugin_is_refused_without_running_it(client, pip_plugin):
    (pip_plugin / pluginsign.SIGNATURE).unlink()
    assert entry(client, "pip-hello")["error"] == "it is not signed"
    assert client.post("/api/plugins/pip-hello/enable").status_code == 422
    assert "pip_hello" not in sys.modules


def test_a_pip_plugin_must_be_a_package(client, tmp_path, monkeypatch):
    (tmp_path / "lone_module.py").write_text("PLUGIN = {}\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    point = EntryPoint(name="lone", value="lone_module", group=plugins.ENTRY_POINT_GROUP)
    monkeypatch.setattr(plugins, "_entry_points", lambda: [point])
    assert entry(client, "lone")["error"] == (
        "its module lone_module must be a package, a folder with __init__.py"
    )


@pytest.mark.parametrize("plugin_id", ["con", "nul", "aux", "prn", "com1", "com0", "lpt9"])
def test_an_id_windows_reserves_is_refused_at_install_and_at_load(plugin_id, tmp_workspace):
    with pytest.raises(plugins.PluginError, match="Windows reserves"):
        plugins.parse_manifest({"id": plugin_id, "name": "Reserved", "version": "1.0.0", "api": 1})
    assert not plugins.valid_id(plugin_id)
    assert plugins.valid_id("console") and plugins.valid_id("com-tools") and plugins.valid_id("lpt10")
    from azimut import config

    config.update_settings(lambda settings: settings.update(plugins_enabled=[plugin_id, "scout"]))
    assert plugins.enabled_ids() == ["scout"]
