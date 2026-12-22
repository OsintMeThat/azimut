"""`scripts/sign_plugin.py`: the plugin key made once, a plugin signed and packed with it.

The key file is the release key's (`scripts/release_signing.py`), at a place of its own.
What the script signs is checked with the reader Azimut loads plugins with, so a
plugin Azimut would refuse never leaves it signed.
"""

from __future__ import annotations

import json
import stat
import sys
import zipfile
from pathlib import Path

import pytest

from azimut import config, pluginsign

from pluginkit import FIXTURE, copy_of_fixture, entry, install, isolated

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import release_signing  # noqa: E402
import sign_plugin  # noqa: E402

PASSPHRASE = "a long enough sentence"


def answers(*replies: str):
    """A getpass stand-in that answers in order."""
    queue = list(replies)
    return lambda _prompt: queue.pop(0)


@pytest.fixture(autouse=True)
def plugins_apart(monkeypatch):
    yield from isolated(monkeypatch)


@pytest.fixture(autouse=True)
def quick_scrypt(monkeypatch):
    """The real cost is half a second and 256 MB per key file; the format is the same."""
    monkeypatch.setattr(release_signing, "SCRYPT_N", 2**14)


@pytest.fixture
def key_file(tmp_path, monkeypatch, capsys) -> Path:
    """A key made by the script, the one Azimut trusts in the test."""
    path = tmp_path / "keys" / "plugin-key.json"
    assert sign_plugin.main(["new-key", "--key", str(path)], ask=answers(PASSPHRASE, PASSPHRASE)) == 0
    public = capsys.readouterr().out.strip().splitlines()[-1]
    monkeypatch.setattr(pluginsign, "TRUSTED_KEYS", (public,))
    return path


def test_the_key_is_made_once_owner_only_and_never_overwritten(key_file, capsys):
    if sys.platform != "win32":
        assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    assert sign_plugin.main(["new-key", "--key", str(key_file)], ask=answers(PASSPHRASE, PASSPHRASE)) == 1
    assert "never overwritten" in capsys.readouterr().err
    assert sign_plugin.main(["public-key", "--key", str(key_file)]) == 0
    line = capsys.readouterr().out.split()[0]
    assert line == pluginsign.TRUSTED_KEYS[0]
    # never inside the repository
    inside = REPO / "plugin-key.json"
    assert sign_plugin.main(["new-key", "--key", str(inside)], ask=answers(PASSPHRASE, PASSPHRASE)) == 1
    assert not inside.exists()


def test_a_signed_and_packed_plugin_installs_and_loads(client, key_file, tmp_path, capsys):
    folder = copy_of_fixture(tmp_path / "work" / "hello", {})
    (folder / "hello_plugin" / "__pycache__").mkdir()
    (folder / "hello_plugin" / "__pycache__" / "x.pyc").write_bytes(b"left out")
    code = sign_plugin.main(["sign", str(folder), "--key", str(key_file), "--zip"], ask=answers(PASSPHRASE))
    assert code == 0, capsys.readouterr().err
    listed = json.loads((folder / pluginsign.FILES).read_text(encoding="utf-8"))
    assert listed["id"] == "hello" and listed["version"] == "0.1.0"
    assert sorted(listed["files"]) == sorted(
        path.relative_to(FIXTURE).as_posix()
        for path in FIXTURE.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    )
    packed = tmp_path / "work" / "hello-0.1.0.zip"
    with zipfile.ZipFile(packed) as archive:
        names = archive.namelist()
    assert "hello/plugin.sig" in names and "hello/plugin-files.json" in names
    assert not [name for name in names if "__pycache__" in name]
    answer = install(client, packed.read_bytes(), enable=True)
    assert answer.status_code == 200, answer.text
    assert entry(client)["loaded"]
    assert client.get("/api/plugins/hello/greet").status_code == 200
    assert (config.plugins_dir() / "hello" / pluginsign.SIGNATURE).is_file()


def test_a_key_azimut_does_not_trust_is_turned_away_before_its_passphrase(key_file, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pluginsign, "TRUSTED_KEYS", ())
    folder = copy_of_fixture(tmp_path / "hello", {})
    asked = []
    assert sign_plugin.main(["sign", str(folder), "--key", str(key_file)], ask=asked.append) == 1
    assert asked == []
    assert "not one this Azimut trusts" in capsys.readouterr().err
    assert not (folder / pluginsign.SIGNATURE).exists()


def test_a_wrong_passphrase_signs_nothing(key_file, tmp_path, capsys):
    folder = copy_of_fixture(tmp_path / "hello", {})
    assert sign_plugin.main(["sign", str(folder), "--key", str(key_file)], ask=answers("not it at all")) == 1
    assert "does not open the key" in capsys.readouterr().err
    assert not (folder / pluginsign.SIGNATURE).exists()


@pytest.mark.parametrize(
    ("changes", "says"),
    [
        ({"id": "Hello"}, "Azimut would refuse this plugin: its id must be"),
        ({"id": "other"}, "The folder is named hello and the plugin's id is other"),
    ],
)
def test_a_plugin_azimut_would_refuse_is_not_signed(key_file, tmp_path, capsys, changes, says):
    folder = copy_of_fixture(tmp_path / "hello", changes)
    assert sign_plugin.main(["sign", str(folder), "--key", str(key_file)], ask=answers(PASSPHRASE)) == 1
    assert says in capsys.readouterr().err
    assert not (folder / pluginsign.SIGNATURE).exists()


def test_a_pip_package_is_signed_but_not_packed(key_file, tmp_path, capsys):
    package = tmp_path / "pip_hello"
    package.mkdir()
    (package / "__init__.py").write_text(
        "PLUGIN = {'id': 'pip-hello', 'name': 'Pip hello', 'version': '1.0.0', 'api': 1}\n"
        "def register(host):\n    pass\n",
        encoding="utf-8",
    )
    assert sign_plugin.main(["sign", str(package), "--key", str(key_file)], ask=answers(PASSPHRASE)) == 0
    pluginsign.check_folder(package, "pip-hello", "1.0.0")
    assert sign_plugin.main(["sign", str(package), "--key", str(key_file), "--zip"], ask=answers(PASSPHRASE)) == 1
    assert "travels as the package built from it" in capsys.readouterr().err


def _case_blind(folder: Path) -> bool:
    probe = folder / "Case-Probe"
    probe.write_text("x", encoding="utf-8")
    try:
        return (folder / "case-probe").exists()
    finally:
        probe.unlink()


@pytest.mark.parametrize(
    ("names", "says"),
    [
        (("ui/été.js",), "a name in decomposed Unicode"),
        (("ui/COM¹.js",), "a name a system cannot hold"),
        (("ui/CONIN$",), "a name a system cannot hold"),
        (("ui/trailing.",), "a name a system cannot hold"),
        (("ui/Extra.js", "ui/extra.js"), "two names that differ only in case"),
    ],
)
def test_a_name_another_system_cannot_hold_is_refused_at_signing(key_file, tmp_path, capsys, names, says):
    folder = copy_of_fixture(tmp_path / "hello", {})
    if sys.platform == "win32" and not names[0].startswith("ui/e"):
        pytest.skip("Windows cannot hold these names, which is the point")
    if len(names) > 1 and _case_blind(folder):
        pytest.skip("a case-blind disk cannot hold two names differing only in case")
    for name in names:
        (folder / name).write_text("x", encoding="utf-8")
    assert sign_plugin.main(["sign", str(folder), "--key", str(key_file)], ask=answers(PASSPHRASE)) == 1
    assert says in capsys.readouterr().err
    assert not (folder / pluginsign.SIGNATURE).exists()
