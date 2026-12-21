"""Where a download may be led: from the internet, never to this computer or its network.

A link the analyst pastes, or a layer they follow, is answered by somebody else's server, and
that server may answer with a redirect, or with a page naming its video's address. Followed
blindly, `http://127.0.0.1:8477/api/settings` would come back and be filed in the case, the
analyst's keys with it.

One rule, `Trail`: an address given on the internet is followed on the internet only. An
address the analyst gave on their own network (a NAS, a folder served beside them) is theirs
to give, and is followed anywhere.

A host is on this computer or its network by its spelling (`is_local`), or by where its name
leads (`_leads_local`). A name is looked up once a trail, and not at all where a proxy resolves
it: the lookup would tell this network's resolver which sites are read. A server that changes
its name's address between that lookup and the download's own is not caught.

A picture an OSA file links is held to more (`osaimport.public_addresses`): no address on
this network at all, and the connection pinned to the one checked.
"""

from __future__ import annotations

import ipaddress
import socket
import urllib.request
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import httpx

#: Where a name is not to lead. Listed rather than asked of `ipaddress`, whose private ranges
#: hold those a tunnelling proxy answers every name with (198.18.0.0/15, fc00::/18): refusing
#: them would refuse the whole internet to whoever runs one.
_HOME = tuple(ipaddress.ip_network(one) for one in (
    "0.0.0.0/8", "10.0.0.0/8", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
    "::/128", "::1/128", "fe80::/10",
))
#: How a name becomes addresses: the system's resolver, which a test replaces.
resolve: Callable[..., Any] = socket.getaddrinfo


class LocalAddress(RuntimeError):
    """A download from the internet was led to this computer or its network."""

    def __init__(self) -> None:
        super().__init__("that link leads to an address on this computer or its network, so it was not followed")


def is_local(host: str | None) -> bool:
    """Whether a host is this computer or its network by its spelling: a literal address, or
    one of the names that never leave it."""
    name = (host or "").strip().strip("[]").rstrip(".").casefold()
    if not name:
        return True
    if name == "localhost" or name.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        return False
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    )


def _leads_local(name: str) -> bool:
    """Whether a name leads to this computer or its network. One that leads nowhere does not:
    the download says so itself."""
    if urllib.request.getproxies():
        return False
    try:
        infos = resolve(name, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError, ValueError):
        return False
    for info in infos:
        try:
            address = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        except (ValueError, IndexError, TypeError):
            continue
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        if any(address in network for network in _HOME):
            return True
    return False


class Trail:
    """The addresses one download goes through, from the one it was given."""

    def __init__(self, url: str) -> None:
        self._seen: dict[str, bool] = {}
        #: The address given is the analyst's own network's: followed anywhere.
        self.free = self._local(url)
        #: An address refused on the way, which says why a download failed.
        self.refused = False

    def _local(self, url: str) -> bool:
        try:
            host = urlsplit(url).hostname or ""
        except ValueError:
            return True
        if host not in self._seen:
            self._seen[host] = is_local(host) or _leads_local(host)
        return self._seen[host]

    def allows(self, url: str) -> bool:
        """Whether this address may be read, and a note of it when it may not."""
        if self.free or not self._local(url):
            return True
        self.refused = True
        return False

    def check(self, url: str) -> None:
        if not self.allows(url):
            raise LocalAddress()

    def client(self, **options: Any) -> httpx.Client:
        """A client that follows redirects, each looked at before it is asked."""
        return httpx.Client(
            follow_redirects=True, event_hooks={"request": [lambda request: self.check(str(request.url))]}, **options
        )

    def watch(self, ydl: Any) -> None:
        """Hold yt-dlp to this trail: every address it opens, and the one an answer came from
        once redirected, since it follows those inside. Refused as a connection that failed,
        which an extractor reading something optional goes on without. What ffmpeg reads by
        itself is not seen, and it keeps nothing that is not a video."""
        opened = getattr(ydl, "urlopen", None)
        if opened is None:
            return

        def refuse() -> None:
            from yt_dlp.networking.exceptions import TransportError

            raise TransportError(str(LocalAddress()))

        def urlopen(req: Any) -> Any:
            asked = req if isinstance(req, str) else getattr(req, "url", None) or getattr(req, "full_url", "")
            if str(asked).startswith(("http://", "https://")) and not self.allows(str(asked)):
                refuse()
            answer = opened(req)
            came = str(getattr(answer, "url", "") or "")
            if came.startswith(("http://", "https://")) and not self.allows(came):
                answer.close()
                refuse()
            return answer

        ydl.urlopen = urlopen
