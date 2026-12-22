#!/usr/bin/env python3
"""Make the plugin signing key once, then sign each plugin with it.

Azimut runs a plugin only when its files are signed with a key it trusts
(``src/azimut/pluginsign.py`` TRUSTED_KEYS). The private half never goes near GitHub:
it is made and kept on the maintainer's machine behind a passphrase, in the key file
``scripts/release_signing.py`` makes for releases, at a place of its own.

Usage, from the repo root::

    uv run python scripts/sign_plugin.py new-key                  # once, ever
    uv run python scripts/sign_plugin.py public-key               # the line Azimut trusts
    uv run python scripts/sign_plugin.py sign PLUGIN_DIR          # after every change
    uv run python scripts/sign_plugin.py sign PLUGIN_DIR --zip    # and pack it to send

``sign`` lists every file of the plugin with its SHA-256 and size in
``plugin-files.json``, signs that list into ``plugin.sig``, and checks the folder with
the very reader Azimut loads it with. A file changed afterwards, a development build
included, needs signing again. ``--zip`` then packs the folder as
``<id>-<version>.zip`` beside it, the file Settings › Plugins installs.

Losing the key costs every plugin a release of Azimut trusting a new one, so
``new-key`` never overwrites one and refuses a place inside the repository. Keep two
copies somewhere offline.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import sys
import zipfile
from pathlib import Path
from typing import Sequence

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO = Path(__file__).resolve().parent.parent
DEFAULT_KEY = Path.home() / ".config" / "azimut-plugins" / "signing-key.json"

sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "scripts"))
from azimut import plugins, pluginsign  # noqa: E402
from azimut.engine import releasesign  # noqa: E402
from release_signing import (  # noqa: E402
    Ask,
    SigningError,
    load_key,
    new_key,
    public_line,
    public_of,
)


def require_trusted(public: str, trusted: Sequence[str] | None = None) -> None:
    trusted = pluginsign.TRUSTED_KEYS if trusted is None else trusted
    if public not in trusted:
        raise SigningError(
            f"Key {releasesign.key_id(public)} is not one this Azimut trusts "
            "(src/azimut/pluginsign.py TRUSTED_KEYS). Every copy would refuse the plugin."
        )


def read_manifest(folder: Path) -> plugins.Manifest:
    """What the plugin says of itself, checked as Azimut checks it: a folder plugin's
    ``plugin.json``, named like its folder, or a pip package's ``PLUGIN``."""
    try:
        if (folder / "__init__.py").is_file():
            return plugins.parse_manifest(plugins.package_manifest(folder), pip=True)
        raw = json.loads((folder / plugins.MANIFEST).read_text(encoding="utf-8"))
        manifest = plugins.parse_manifest(raw)
    except FileNotFoundError as exc:
        raise SigningError(f"{folder} holds no {plugins.MANIFEST}.") from exc
    except (UnicodeDecodeError, ValueError) as exc:
        raise SigningError(f"{folder / plugins.MANIFEST} is not valid JSON.") from exc
    except plugins.PluginError as exc:
        raise SigningError(f"Azimut would refuse this plugin: {exc}.") from exc
    if manifest.id != folder.name:
        raise SigningError(f"The folder is named {folder.name} and the plugin's id is {manifest.id}.")
    return manifest


def file_list(folder: Path) -> dict[str, tuple[str, int]]:
    """Every file with its SHA-256 and size, refused on a name the installer would refuse
    on another system: a plugin signed on Linux must install on Windows and macOS."""
    try:
        names = pluginsign.entries(folder)
    except pluginsign.SignatureRefused as exc:
        raise SigningError(f"Azimut would refuse this plugin: {exc}.") from exc
    if (problem := plugins.name_problem(names)) is not None:
        raise SigningError(f"Azimut would refuse this plugin: it holds {problem}.")
    listed = {}
    for name in names:
        data = (folder / name).read_bytes()
        listed[name] = (hashlib.sha256(data).hexdigest(), len(data))
    return listed


def sign_folder(
    folder: Path, key: Ed25519PrivateKey, trusted: Sequence[str] | None = None
) -> plugins.Manifest:
    """Write ``plugin-files.json`` and ``plugin.sig`` into ``folder``, refused unless
    Azimut would load the result."""
    trusted = pluginsign.TRUSTED_KEYS if trusted is None else trusted
    require_trusted(public_line(key), trusted)
    manifest = read_manifest(folder)
    listed = pluginsign.build(manifest.id, manifest.version, file_list(folder))
    (folder / pluginsign.FILES).write_bytes(listed)
    (folder / pluginsign.SIGNATURE).write_bytes(base64.b64encode(key.sign(listed)) + b"\n")
    # the same reader Azimut loads it with, so a plugin it would refuse never leaves here
    try:
        pluginsign.check_folder(folder, manifest.id, manifest.version, keys=trusted)
    except pluginsign.SignatureRefused as exc:
        raise SigningError(f"Azimut would refuse the signed plugin: {exc}.") from exc
    return manifest


def pack(folder: Path, manifest: plugins.Manifest) -> Path:
    """The signed folder as the zip Settings › Plugins installs: one folder, its id."""
    if (folder / "__init__.py").is_file():
        raise SigningError("A pip plugin travels as the package built from it, not as a zip.")
    target = folder.parent / f"{manifest.id}-{manifest.version}.zip"
    names = [*pluginsign.entries(folder), pluginsign.FILES, pluginsign.SIGNATURE]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(names):
            archive.write(folder / name, f"{manifest.id}/{name}")
    return target


def main(argv: list[str] | None = None, ask: Ask = getpass.getpass) -> int:
    parser = argparse.ArgumentParser(description="Make the plugin signing key, sign plugins.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("new-key", "make the key, once"), ("public-key", "print its public line")):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("--key", type=Path, default=DEFAULT_KEY)
    sign = sub.add_parser("sign", help="sign a plugin's folder, or a pip plugin's package")
    sign.add_argument("folder", type=Path)
    sign.add_argument("--key", type=Path, default=DEFAULT_KEY)
    sign.add_argument("--zip", action="store_true", help="pack the signed folder to send")
    args = parser.parse_args(argv)

    try:
        if args.command == "new-key":
            line = new_key(args.key, ask)
            print(f"Key written to {args.key} (id {releasesign.key_id(line)}).")
            print("Copy that file to two places offline now. Without it, no plugin can be signed.")
            print("The public line, for src/azimut/pluginsign.py TRUSTED_KEYS:")
            print(line)
        elif args.command == "public-key":
            line = public_of(args.key)
            print(f"{line}  (id {releasesign.key_id(line)})")
        else:
            folder = args.folder.resolve()
            # an untrusted key is turned away before its passphrase is asked for
            require_trusted(public_of(args.key))
            manifest = sign_folder(folder, load_key(args.key, ask))
            print(f"Signed {manifest.name} {manifest.version} ({folder}).")
            if args.zip:
                print(f"Wrote {pack(folder, manifest)}")
    except SigningError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
