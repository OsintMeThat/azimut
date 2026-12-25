"""The case keys this computer holds, so a password is typed once on it.

A case saved or brought back here is open on this disk already, so its key beside the settings
gives nothing away that the case folder does not; the password itself is never written down.
They live in ``saves.json`` beside ``settings.json``, owner-only and out of the settings backup:
another computer opens a save with its password.
"""

from __future__ import annotations

import base64
import json
import threading
import uuid
from pathlib import Path
from typing import Any

from ... import config
from .format import VAULT_ID

_turn = threading.Lock()


def path() -> Path:
    return config.settings_dir() / "saves.json"


def _load() -> dict[str, Any]:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _change(field: str, value: Any) -> None:
    data = _load()
    data[field] = value
    config.write_private(path(), (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def read(vault: str) -> bytes | None:
    """The key of a vault, or None when its password was never given here."""
    held = _load().get("keys")
    value = held.get(vault) if isinstance(held, dict) else None
    try:
        key = base64.b64decode(value, validate=True) if isinstance(value, str) else b""
    except ValueError:
        return None
    return key if len(key) == 32 else None


def keep(vault: str, key: bytes) -> None:
    if not VAULT_ID.match(vault) or len(key) != 32:
        raise ValueError("not a case key")
    with _turn:
        held = _load().get("keys")
        _change("keys", {**(held if isinstance(held, dict) else {}), vault: base64.b64encode(key).decode("ascii")})


def device() -> str:
    """A random name for this computer, which tells the analyst's own saves from somebody else's.
    It says nothing about the computer and is only ever written inside a sealed record."""
    with _turn:
        known = _load().get("device")
        if isinstance(known, str) and VAULT_ID.match(known):
            return known
        made = uuid.uuid4().hex[:12]
        _change("device", made)
        return made
