"""The test plugin, signed and zipped, for the plugin tests.

`tests/fixtures/plugins/hello` is copied, its manifest changed as a test asks, and
signed with a key made for this run, the one key `isolated` has Azimut trust. Nothing
here touches the fixture itself or the real trusted keys.
"""

from __future__ import annotations

import io
import json
import shutil
import stat
import sys
import tempfile
import zipfile
from collections.abc import Iterator
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from azimut import config, plugins, pluginsign

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import sign_plugin  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "plugins" / "hello"
#: A key made for this run. Azimut trusts it in the plugin tests, and nothing else.
KEY = Ed25519PrivateKey.generate()
PUBLIC = sign_plugin.public_line(KEY)
#: The keys the code ships with, read before any test swaps them for the test key.
SHIPPED_KEYS = pluginsign.TRUSTED_KEYS


def isolated(monkeypatch) -> Iterator[None]:
    """A process that loaded no plugin, sees none from the environment running the
    suite, and trusts the test key alone; left the same way."""
    plugins.REGISTRY._reset_for_tests()
    monkeypatch.setattr(plugins, "_entry_points", lambda: [])
    monkeypatch.setattr(pluginsign, "TRUSTED_KEYS", (PUBLIC,))
    yield
    plugins.REGISTRY._reset_for_tests()


def sign(folder: Path, key: Ed25519PrivateKey = KEY) -> Path:
    """Sign a plugin's folder as `scripts/sign_plugin.py` does."""
    sign_plugin.sign_folder(folder, key, trusted=(sign_plugin.public_line(key),))
    return folder


def copy_of_fixture(target: Path, changes: dict) -> Path:
    shutil.copytree(FIXTURE, target, ignore=shutil.ignore_patterns("__pycache__"))
    if changes:
        manifest = json.loads((target / "plugin.json").read_text(encoding="utf-8"))
        manifest.update(changes)
        (target / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    return target


def put_folder(
    folder: str = "hello", *, signed: bool = True, into: Path | None = None, **changes
) -> Path:
    """The test plugin copied into the workspace (or the plugins folder ``into``), its
    manifest changed as asked, and signed unless told not to (a test that changes its
    files signs it again after)."""
    target = copy_of_fixture((into or config.plugins_dir()) / folder, changes)
    return sign(target) if signed else target


def hello_module():
    """The test plugin's module, as the registry imported it."""
    return sys.modules["hello_plugin"]


def zipped(files: dict[str, bytes | str], *, links: tuple[str, ...] = ()) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        for name in links:
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, "../../outside")
    return buffer.getvalue()


def fixture_files(
    prefix: str = "hello/",
    *,
    drop: tuple[str, ...] = (),
    signed: bool = True,
    key: Ed25519PrivateKey = KEY,
    **changes,
) -> dict[str, bytes | str]:
    """The members of a zip of the test plugin, its manifest changed, the files named
    in ``drop`` left out, signed as it then is with ``key`` unless told not to."""
    with tempfile.TemporaryDirectory() as scratch:
        folder = copy_of_fixture(Path(scratch) / changes.get("id", "hello"), changes)
        for name in drop:
            gone = folder / name
            shutil.rmtree(gone) if gone.is_dir() else gone.unlink()
        if signed:
            sign(folder, key)
        return {
            prefix + path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob("*"))
            if path.is_file()
        }


def install(client, data: bytes, **form):
    fields = {key: str(value).lower() for key, value in form.items()}
    return client.post(
        "/api/plugins/install",
        files={"file": ("hello.zip", data, "application/zip")},
        data=fields,
    )


def pick(listing: dict, plugin_id: str = "hello") -> dict:
    return next(item for item in listing["plugins"] if item["id"] == plugin_id)


def entry(client, plugin_id: str = "hello") -> dict:
    return pick(client.get("/api/plugins").json(), plugin_id)
