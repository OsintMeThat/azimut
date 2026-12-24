"""The plugins the project publishes itself, fetched from its own site on a press.

Settings › Plugins and the bubble that stands in for Scout until it is installed ask
for one (`POST /api/plugins/{id}/download`), and nothing else does: no mount, no
startup check. The addresses are written here rather than read from the network, and
the zip goes through `plugins.install` like one picked from the disk, so a file not
signed by a key Azimut trusts installs nothing.

Scout comes in two editions under one id. The public one, whose version ends in
``+public``, is the one on the site; the full one is handed out by its maker.
Installing either replaces the other, so a download never takes the place of a full
one: its user would lose what only that edition does.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from typing import IO, Any

import httpx

from . import plugins

#: How the version of the edition on the site ends.
PUBLIC_MARK = "+public"
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
CHUNK = 64 * 1024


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


def _fetch(url: str) -> IO[bytes]:
    """The zip in a temporary file, given up on once it is larger than a plugin may be."""
    held: IO[bytes] = tempfile.TemporaryFile()
    size = 0
    try:
        with httpx.stream("GET", url, timeout=TIMEOUT, headers={"User-Agent": "azimut"}) as response:
            if response.status_code != 200:
                raise DownloadFailed(f"osintmethat.com answered {response.status_code}")
            for chunk in response.iter_bytes(CHUNK):
                size += len(chunk)
                if size > plugins.MAX_ZIP_BYTES:
                    raise DownloadFailed("the file is larger than a plugin may be")
                held.write(chunk)
    except httpx.HTTPError as exc:
        held.close()
        raise DownloadFailed("osintmethat.com could not be reached") from exc
    except BaseException:
        held.close()
        raise
    held.seek(0)
    return held


def download(plugin_id: str) -> dict[str, Any]:
    """Fetch a plugin of the project's, install it over its own public copy, and switch it on."""
    official = OFFICIAL.get(plugin_id)
    if official is None:
        raise plugins.PluginMissing(f"{plugin_id} is not a plugin the project publishes")
    known = plugins.discover().get(plugin_id)
    version = known.manifest.version if known is not None and known.manifest is not None else None
    if version is not None and not replaceable(plugin_id, version):
        raise plugins.PluginExists(
            f"{official.name} {version} is the full edition, and the download would replace it with the public one"
        )
    with _fetch(official.zip) as archive:
        return plugins.install(archive, replace=True, enable=True, only=plugin_id)
