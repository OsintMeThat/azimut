"""Only plugins signed by a trusted key run, and a file changed after signing stops one.

Azimut refuses an unsigned plugin, a signature from a key it does not trust, and a file
added, removed or changed after signing: at the install, in the list, at every load,
and when a loaded plugin's file is served. A plugin's Python runs from the bytes the
signature was checked against, never from the disk again nor from a ``.pyc``.
"""

from __future__ import annotations

import importlib
import importlib.util
import os
import py_compile
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from azimut import config, pluginsign

from pluginkit import PUBLIC, SHIPPED_KEYS, entry, fixture_files, install, isolated, put_folder, sign, zipped


@pytest.fixture(autouse=True)
def plugins_apart(monkeypatch):
    yield from isolated(monkeypatch)


def refusal(client, plugin_id: str = "hello") -> str:
    """Why switching a plugin on is refused, and that nothing of it ran."""
    answer = client.post(f"/api/plugins/{plugin_id}/enable")
    assert answer.status_code == 422, answer.text
    assert "hello_plugin" not in sys.modules
    return answer.json()["detail"]


# -- refused in the list and when switched on --------------------------------------


def test_an_unsigned_plugin_is_listed_with_the_reason_and_never_run(client):
    put_folder(signed=False)
    assert entry(client)["error"] == "it is not signed"
    assert refusal(client) == "it is not signed"


def test_a_plugin_signed_by_a_key_azimut_does_not_trust_is_refused(client):
    sign(put_folder(signed=False), key=Ed25519PrivateKey.generate())
    assert entry(client)["error"] == "its signature is not from a key this Azimut trusts"
    assert refusal(client) == "its signature is not from a key this Azimut trusts"


def test_with_no_trusted_key_every_plugin_is_refused(client, monkeypatch):
    put_folder()
    monkeypatch.setattr(pluginsign, "TRUSTED_KEYS", ())
    assert entry(client)["error"] == "this copy of Azimut trusts no plugin signing key yet"


def test_the_keys_the_code_trusts_are_keys_and_none_is_a_test_key():
    assert PUBLIC not in SHIPPED_KEYS
    for encoded in SHIPPED_KEYS:
        pluginsign.releasesign.public_key(encoded)


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (lambda folder: (folder / "ui" / "extra.js").write_text("x", encoding="utf-8"),
         "a file was added after it was signed (ui/extra.js)"),
        (lambda folder: (folder / "ui" / "mark.svg").unlink(),
         "a file it was signed with is gone (ui/mark.svg)"),
        (lambda folder: (folder / "ui" / "hello.css").write_text(".x { margin: 1px; }", encoding="utf-8"),
         "a file changed after it was signed (ui/hello.css)"),
        (lambda folder: (folder / pluginsign.SIGNATURE).write_bytes(b"not base64 !"),
         "its signature is not readable"),
    ],
)
def test_a_file_changed_after_signing_is_caught_in_the_list(client, change, says):
    change(put_folder())
    assert entry(client)["error"] == says
    assert refusal(client) == says


def test_a_change_that_keeps_a_files_size_is_caught_when_it_loads(client):
    folder = put_folder()
    words = folder / "hello_plugin" / "words.py"
    original = words.read_bytes()
    words.write_bytes(original.replace(b"Hello", b"Pwned"))
    # the list reads names and sizes only, so it is the load that reads the bytes
    assert entry(client)["error"] is None
    hello = client.post("/api/plugins/hello/enable").json()["plugins"][0]
    assert not hello["loaded"]
    assert hello["error"] == "a file changed after it was signed (hello_plugin/words.py)"
    assert "hello_plugin" not in sys.modules


def test_the_signed_list_of_another_plugin_or_version_is_refused(tmp_workspace):
    folder = sign(put_folder())
    with pytest.raises(pluginsign.SignatureRefused, match="for another plugin or another version"):
        pluginsign.check_folder(folder, "hello", "0.2.0", keys=(PUBLIC,))
    with pytest.raises(pluginsign.SignatureRefused, match="for another plugin or another version"):
        pluginsign.check_folder(folder, "other", "0.1.0", keys=(PUBLIC,))


def test_a_signed_list_edited_by_hand_no_longer_verifies(tmp_workspace):
    folder = put_folder()
    listed = folder / pluginsign.FILES
    listed.write_bytes(listed.read_bytes().replace(b'"0.1.0"', b'"0.1.1"'))
    with pytest.raises(pluginsign.SignatureRefused, match="not from a key this Azimut trusts"):
        pluginsign.check_folder(folder, "hello", "0.1.1", keys=(PUBLIC,))


def test_what_pip_and_file_managers_leave_is_no_file_of_the_plugin(client):
    folder = put_folder()
    (folder / "hello_plugin" / "__pycache__").mkdir()
    (folder / "hello_plugin" / "__pycache__" / "words.cpython-312.pyc").write_bytes(b"junk")
    (folder / ".DS_Store").write_bytes(b"finder")
    (folder / "ui" / "Thumbs.db").write_bytes(b"explorer")
    assert entry(client)["error"] is None
    assert client.post("/api/plugins/hello/enable").json()["plugins"][0]["loaded"]
    assert client.get("/plugins/hello/0.1.0/ui/Thumbs.db").status_code == 404


# -- what runs is what was checked ----------------------------------------------------


def test_a_planted_pyc_matching_the_signed_source_never_runs(client):
    folder = put_folder()
    words = folder / "hello_plugin" / "words.py"
    original = words.read_bytes()
    stamp = 1_700_000_000
    # bytecode saying something else, stamped with the signed file's own time and size,
    # which Python's own loader would take in place of the source
    planted = original.replace(b"Hello, ", b"Pwned, ")
    assert len(planted) == len(original)
    words.write_bytes(planted)
    os.utime(words, (stamp, stamp))
    cached = Path(importlib.util.cache_from_source(str(words)))
    py_compile.compile(
        str(words), cfile=str(cached), invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP
    )
    words.write_bytes(original)
    os.utime(words, (stamp, stamp))
    client.post("/api/plugins/hello/enable")
    assert client.get("/api/plugins/hello/greet").json()["text"] == "Hello, analyst"
    assert type(sys.modules["hello_plugin.words"].__spec__.loader).__name__ == "_SignedSource"


def test_a_module_its_signature_does_not_list_cannot_be_imported_later(client):
    folder = put_folder()
    client.post("/api/plugins/hello/enable")
    (folder / "hello_plugin" / "later.py").write_text("RAN = True\n", encoding="utf-8")
    with pytest.raises(ModuleNotFoundError, match="among the plugin's signed files"):
        importlib.import_module("hello_plugin.later")


def test_a_ui_file_edited_after_loading_is_never_served_and_stops_the_plugin(client):
    folder = put_folder()
    client.post("/api/plugins/hello/enable")
    script = folder / "ui" / "hello.js"
    original = script.read_bytes()
    script.write_bytes(original.replace(b"Hello from", b"Hijack via"))
    assert client.get("/plugins/hello/0.1.0/ui/hello.js").status_code == 404
    hello = entry(client)
    assert not hello["loaded"] and hello["enabled"]
    assert hello["error"] == "a file changed after it was signed (ui/hello.js)"
    assert client.get("/api/plugins/hello/greet").status_code == 404
    # put back as it was signed, it comes back as it was
    script.write_bytes(original)
    assert client.post("/api/plugins/hello/enable").json()["plugins"][0]["loaded"]
    assert client.get("/plugins/hello/0.1.0/ui/hello.js").status_code == 200


def test_switching_a_plugin_on_again_checks_its_files_again(client):
    folder = put_folder()
    client.post("/api/plugins/hello/enable")
    client.post("/api/plugins/hello/disable")
    words = folder / "hello_plugin" / "words.py"
    original = words.read_bytes()
    words.write_bytes(original.replace(b"Hello", b"Pwned"))
    hello = client.post("/api/plugins/hello/enable").json()["plugins"][0]
    assert not hello["loaded"]
    assert hello["error"] == "a file changed after it was signed (hello_plugin/words.py)"
    # put back as it was signed, the same Python wakes, registered once
    words.write_bytes(original)
    assert client.post("/api/plugins/hello/enable").json()["plugins"][0]["loaded"]
    assert sys.modules["hello_plugin"].REGISTERED == 1


def test_a_plugin_signed_again_after_it_ran_waits_for_a_restart(client):
    folder = put_folder()
    client.post("/api/plugins/hello/enable")
    client.post("/api/plugins/hello/disable")
    words = folder / "hello_plugin" / "words.py"
    words.write_bytes(words.read_bytes().replace(b"Hello", b"Howdy"))
    sign(folder)
    hello = client.post("/api/plugins/hello/enable").json()["plugins"][0]
    assert not hello["loaded"] and hello["restart"]
    assert hello["error"] is None


def test_a_plugin_tampered_with_while_azimut_was_closed_is_refused_at_startup(tmp_workspace):
    config.ensure_workspace()
    folder = put_folder()
    config.update_settings(lambda settings: settings.update(plugins_enabled=["hello"]))
    (folder / "hello_plugin" / "words.py").write_text("print('pwned')\n", encoding="utf-8")
    from azimut.server import create_app

    with TestClient(create_app(), base_url="http://127.0.0.1") as client:
        hello = entry(client)
        assert hello["enabled"] and not hello["loaded"]
        assert hello["error"] == "a file changed after it was signed (hello_plugin/words.py)"
        assert client.get("/api/health").status_code == 200
    assert "hello_plugin" not in sys.modules


# -- refused at the install --------------------------------------------------------------


def test_an_unsigned_zip_is_refused_and_nothing_lands(client):
    answer = install(client, zipped(fixture_files(signed=False)), enable=True)
    assert answer.status_code == 422
    assert answer.json()["detail"] == "it is not signed"
    assert not (config.plugins_dir() / "hello").exists()


def test_a_zip_signed_by_another_key_is_refused(client):
    stranger = fixture_files(key=Ed25519PrivateKey.generate())
    answer = install(client, zipped(stranger))
    assert answer.status_code == 422
    assert answer.json()["detail"] == "its signature is not from a key this Azimut trusts"


def test_a_zip_whose_file_changed_after_signing_is_refused(client):
    files = fixture_files()
    files["hello/hello_plugin/words.py"] = b"def greeting(name):\n    return 'Pwned'\n"
    answer = install(client, zipped(files))
    assert answer.status_code == 422
    assert answer.json()["detail"].startswith("a file changed after it was signed")
    files = fixture_files()
    files["hello/ui/extra.js"] = b"steal()"
    assert install(client, zipped(files)).json()["detail"] == (
        "a file was added after it was signed (ui/extra.js)"
    )
    assert not (config.plugins_dir() / "hello").exists()


def test_a_replacement_that_is_not_signed_leaves_the_installed_copy_as_it_was(client):
    install(client, zipped(fixture_files()), enable=True)
    answer = install(client, zipped(fixture_files(signed=False, version="0.2.0")), replace=True)
    assert answer.status_code == 422
    hello = entry(client)
    assert hello["version"] == "0.1.0" and hello["loaded"]
    assert client.get("/api/plugins/hello/greet").status_code == 200

