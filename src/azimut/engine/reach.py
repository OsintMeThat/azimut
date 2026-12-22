"""Where a download may be led: from the internet, never to this computer or its network.

A link the analyst pastes, or a layer they follow, is answered by somebody else's server, and
that server may answer with a redirect, or with a page naming its video's address. Followed
blindly, `http://127.0.0.1:8477/api/settings` would come back and be filed in the case, the
analyst's keys with it.

One rule, `Trail`: an address given on the internet is followed on the internet only. An
address the analyst gave on their own network (a NAS, a folder served beside them) is theirs
to give, and is followed anywhere. A name that leads both ways (a NAS with an address at home
and one on the internet, or a name somebody made so) is read itself and frees nothing else.

A host is on this computer or its network by its spelling (`is_local`), or by where its name
leads (`_leads`). A name is looked up once a trail, and not at all where a proxy resolves
it: the lookup would tell this network's resolver which sites are read. A server that changes
its name's address between that lookup and the download's own is not caught.

A picture an OSA file links is held to more (`osaimport.public_addresses`): no address on
this network at all, and the connection pinned to the one checked.
"""

from __future__ import annotations

import ipaddress
import re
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
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
    "::/128", "::1/128", "fe80::/10",
))
#: An IPv6 network's own addresses, which a router gives beside the real ones and a tunnelling
#: proxy answers with as well: one says nothing of where a name leads, its others do.
_EITHER = ipaddress.ip_network("fc00::/7")
#: An IPv4 address by any spelling `inet_aton` reads, its end shortened or in base 8 or 16.
_SHORT = re.compile(r"(0x[0-9a-f]+|[0-9]+)(\.(0x[0-9a-f]+|[0-9]+)){0,3}")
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
        try:  # the short spellings a system reads as an address: 127.1, 0x7f.1, 2130706433
            address = ipaddress.ip_address(socket.inet_aton(name) if _SHORT.fullmatch(name) else name)
        except (OSError, ValueError):
            return False
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
        or any(address in network for network in _HOME)
    )


def _leads(name: str) -> tuple[bool, bool]:
    """Whether a name leads to this computer or its network: by one of its addresses, and by
    all of them. One that leads nowhere does not: the download says so itself."""
    left_alone = urllib.request.proxy_bypass_environment(name)  # type: ignore[attr-defined]  # not in typeshed
    if urllib.request.getproxies() and not left_alone:
        return False, False
    try:
        infos = resolve(name, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError, ValueError):
        return False, False
    found: list[bool] = []
    for info in infos:
        try:
            address = ipaddress.ip_address(str(info[4][0]).split("%")[0])
        except (ValueError, IndexError, TypeError):
            continue
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
            address = address.ipv4_mapped
        if address not in _EITHER:
            found.append(any(address in network for network in _HOME))
    return any(found), bool(found) and all(found)


def _place(url: str) -> tuple[str, int | None]:
    """The host and the port an address names."""
    try:
        parts = urlsplit(url)
        return parts.hostname or "", parts.port or {"http": 80, "https": 443}.get(parts.scheme)
    except ValueError:
        return "", None


class Trail:
    """The addresses one download goes through, from the one it was given."""

    def __init__(self, url: str) -> None:
        self._seen: dict[str, tuple[bool, bool]] = {}
        some, whole = self._local(url)
        #: The address given is the analyst's own network's: followed anywhere. One that names
        #: no host frees nothing.
        self.free = whole and bool(_place(url)[0])
        #: The place given, when its name leads both ways: read, and nothing else local is.
        self._given = _place(url) if some and not whole else None
        #: An address refused on the way, which says why a download failed.
        self.refused = False

    def _local(self, url: str) -> tuple[bool, bool]:
        try:
            host = urlsplit(url).hostname or ""
        except ValueError:
            return True, True
        if host not in self._seen:
            self._seen[host] = (True, True) if is_local(host) else _leads(host)
        return self._seen[host]

    def _is_given(self, url: str) -> bool:
        """Whether this is the place given, or the same one on a web server's usual ports."""
        if self._given is None:
            return False
        host, port = _place(url)
        return host == self._given[0] and port in (self._given[1], 80, 443)

    def allows(self, url: str) -> bool:
        """Whether this address may be read, and a note of it when it may not."""
        if self.free or not self._local(url)[0] or self._is_given(url):
            return True
        self.refused = True
        return False

    def check(self, url: str) -> None:
        if not self.allows(url):
            raise LocalAddress()

    def client(self, *, headers: dict[str, str], **options: Any) -> httpx.Client:
        """A client that follows redirects, each looked at before it is asked."""
        looked = {"request": [lambda request: self.check(str(request.url))]}
        return httpx.Client(headers=headers, follow_redirects=True, event_hooks=looked, **options)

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
