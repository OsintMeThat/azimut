"""The plugins the project publishes itself, fetched from its own site on a press.

Settings › Plugins and the bubble that stands in for Scout until it is installed ask
for one (`POST /api/plugins/{id}/download`), and nothing else does: no mount, no
startup check. The addresses are written here rather than read from the network, and
the zip goes through `plugins.install` like one picked from the disk, so a file not
signed by a key Azimut trusts installs nothing.

Scout comes in two editions under one id. The public one, whose version ends in
``+public``, is the one on the site; the full one is handed out by its maker.
Installing either replaces the other, so a download never takes the place of a full
one: its user would lose what only that edition does. Nor does it go back to an older
version than the one installed, whatever the site holds.
"""

from __future__ import annotations

import tempfile
import time
from dataclasses import dataclass
from typing import IO, Any

import httpx

from . import plugins
from .engine.updates import is_newer

#: How the version of the edition on the site ends.
PUBLIC_MARK = "+public"
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
#: How long the whole zip may take, however slowly it comes.
LONGEST = 300.0


@dataclass(frozen=True)
class Official:
    """Where a plugin of the project's is downloaded."""

    name: str
    zip: str


OFFICIAL = {
    "scout": Official("Scout", "https://osintmethat.com/azimut/scout.azimut-plugin.zip"),
}


class DownloadFailed(plugins.PluginError):
    """The site did not hand the zip over."""


def replaceable(plugin_id: str, version: str) -> bool:
    """Whether the site's zip may take the place of the copy installed under this version."""
    return plugin_id in OFFICIAL and version.endswith(PUBLIC_MARK)


def loses_the_full_edition(exists: plugins.PluginExists) -> bool:
    """Whether replacing what an install met would put the public edition over the full one."""
    return (
        exists.plugin_id in OFFICIAL
        and bool(exists.installed)
        and not exists.installed.endswith(PUBLIC_MARK)
        and exists.offered.endswith(PUBLIC_MARK)
    )


def _keep(official: Official, found: plugins.Found | None) -> None:
    """Refuse the download where it would take the place of a copy worth keeping: the full
    edition, or one whose version cannot be read, which may be it."""
    if found is None:
        return
    if found.manifest is None:
        raise plugins.PluginExists(
            f"the installed {official.name} cannot be read ({found.error}): remove it in Settings › Plugins first"
        )
    version = found.manifest.version
    if not replaceable(found.id, version):
        raise plugins.PluginExists(
            f"{official.name} {version} is the full edition, and the download would replace it with the public one"
        )


def _fetch(url: str) -> IO[bytes]:
    """The zip in a temporary file, given up on once it is larger than a plugin may be."""
    try:
        held: IO[bytes] = tempfile.TemporaryFile()
    except OSError as exc:
        raise DownloadFailed(_unwritten(exc)) from exc
    size = 0
    until = time.monotonic() + LONGEST
    try:
        with httpx.stream("GET", url, timeout=TIMEOUT, headers={"User-Agent": "azimut"}) as response:
            if response.status_code != 200:
                raise DownloadFailed(f"osintmethat.com answered {response.status_code}")
            # as it comes: waiting for a full block would keep a trickle past the limit
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > plugins.MAX_ZIP_BYTES:
                    raise DownloadFailed("the file is larger than a plugin may be")
                if time.monotonic() > until:
                    raise DownloadFailed("osintmethat.com was too slow, try again later")
                held.write(chunk)
        held.seek(0)
    except httpx.HTTPError as exc:
        held.close()
        raise DownloadFailed("osintmethat.com could not be reached") from exc
    except OSError as exc:
        held.close()
        raise DownloadFailed(_unwritten(exc)) from exc
    except BaseException:
        held.close()
        raise
    return held


def _unwritten(exc: OSError) -> str:
    return f"it could not be written on this computer ({exc.strerror or exc})"


def download(plugin_id: str) -> dict[str, Any]:
    """Fetch a plugin of the project's, install it over its own public copy, and switch it on."""
    official = OFFICIAL.get(plugin_id)
    if official is None:
        raise plugins.PluginMissing(f"{plugin_id} is not a plugin the project publishes")
    _keep(official, plugins.discover().get(plugin_id))

    def accept(found: plugins.Found | None, offered: plugins.Manifest) -> None:
        # asked again once the zip is here: a full one may have been installed meanwhile
        _keep(official, found)
        if found is None or found.manifest is None:
            return
        version = found.manifest.version
        if is_newer(version, offered.version):
            raise plugins.PluginError(f"osintmethat.com holds {official.name} {offered.version}, older than yours")
        if not found.error and not is_newer(offered.version, version):
            raise plugins.PluginError(f"osintmethat.com still holds {official.name} {offered.version}, the one you have")

    with _fetch(official.zip) as archive:
        return plugins.install(archive, replace=True, enable=True, only=plugin_id, accept=accept)
