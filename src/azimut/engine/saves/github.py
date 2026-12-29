"""A case's saves kept in the releases of a private GitHub repository.

The `Store` of `stores.py` over GitHub's REST API, through the client publishing uses
(`engine/githubpages.py`) and with a token of its own (`publishsecrets`, `github-saves`).

**One release per save.** The first file a save puts makes a *draft* release, tagged
`case-<vault>-<eight random hex>`; every file goes in it as an asset, and it is published once its
record (`.azs`) is up. Why that shape:

- a release, not a commit: Git history keeps every byte in every clone and refuses a file past
  100 MB, where a release takes up to 1000 files, each under 2 GiB, with no total and no limit on
  what is downloaded (docs.github.com, "About releases", read on 2026-12-25);
- a draft first: that is the order GitHub gives for a repository with immutable releases on, where
  nothing can be added once a release is out, so nothing is ever added here to one that is;
- never somebody else's draft: two computers saving at once each fill their own.

**What counts is the asset, not the release.** An asset GitHub says is `uploaded`, of the size (and
of the SHA-256, when GitHub gives one) of what was sent, is stored; one in any other state is a cut
upload and is never listed. So the packs of a save that was interrupted serve the next one though
their draft never got its record (`packing.Sent`). A later save publishes such drafts once they are
a day old, since its own record may rest on them and a token that only reads sees no draft.

**Nothing is deleted**, but an asset this store has just failed to send and that GitHub kept half
way (`starter`), so that the same file can go again.

**What GitHub sees**: sealed bytes, their sizes and times, the vault's random id, the account the
token signs in as. The calls go to `api.github.com` and `uploads.github.com` with the token; an
asset is read back from `api.github.com`, which may answer with an address on one of GitHub's own
file hosts (`ASSET_HOSTS`), asked **without the token**. Any other address is refused.

The repository is asked for once at each opening: whether it is there, and whether it is still
private. A public one is read (its saves are the analyst's to bring back) and never written to.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import re
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

from ... import config
from .. import githubpages, publishsecrets
from ..githubpages import Answer, Conflict, GitHubError, NotFound, RateLimited
from .format import SAVE_SUFFIX, VAULT_ID, SaveError
from .stores import STORED, Place, PlaceGone, Progress, Stored

logger = logging.getLogger(__name__)

#: The name the tokens are kept under, one per owner. The website's token is limited to a public repository.
SECRET = "github-saves"
UPLOADS = "https://uploads.github.com"
#: Where GitHub sends whoever downloads a release's file. The first is the one its documentation
#: names for release assets, the others those it names for releases it downloads itself
#: (docs.github.com, "Self-hosted runners reference", read on 2026-12-25).
ASSET_HOSTS = frozenset({
    "release-assets.githubusercontent.com",
    "objects.githubusercontent.com",
    "objects-origin.githubusercontent.com",
    "github-releases.githubusercontent.com",
})
MAX_REDIRECTS = 3

PER_PAGE = 100
#: 100 pages of 100 releases, more saves than one repository will see.
MAX_PAGES = 100
MAX_LISTING = 64 * 1024 * 1024
#: The files one release takes, by GitHub's own limit.
MAX_ASSETS = 1000
#: Whether the list of releases gives every asset of a long one is not documented, so a release
#: with a default page of them or more is asked for its assets page by page.
ASSETS_WHOLE = 30

#: How long, in all, one save or one download waits when GitHub asks it to slow down.
PATIENCE = 180.0
#: The waits before a file cut on its way is tried again.
AGAIN = (2.0, 10.0)
#: A draft left alone this long is nobody's save in progress.
LEFT = timedelta(days=1)
READ = 256 * 1024

TAG = re.compile(r"^case-([0-9a-f]{12})-[0-9a-f]{8}$")
_WHEN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

BODY = """Part of a case saved from Azimut, locked with its own password: no name and no file can be read here without it.

To open it, use "Bring a case back" in Azimut, on any computer.
Do not edit or delete this release: a later save may rest on it.
"""
README = b"""# Cases saved from Azimut

Each release holds one save of a case, locked with its own password.
To open one, use "Bring a case back" in Azimut, on any computer.

Keep this repository private, and do not edit or delete a release: a later save may rest on it.
"""

#: How the store waits, one second at a time; the tests put a clock of their own here.
pause: Callable[[float], None] = time.sleep


def repository_of(value: str) -> str:
    """`owner/name` from what the analyst typed or pasted, its page's address included."""
    text = value.strip()
    text = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", text, flags=re.IGNORECASE).strip("/")
    parts = text.split("/")
    if len(parts) != 2:
        raise SaveError("write the repository as owner/name, such as kestrel/azimut-cases")
    try:
        owner, name = githubpages.account_name(parts[0]), githubpages.repository_name(parts[1])
    except GitHubError as exc:
        raise SaveError(_plain(exc)) from exc
    if not owner or not name:
        raise SaveError("write the repository as owner/name, such as kestrel/azimut-cases")
    return f"{owner}/{name}"


def owner_of(repo: str) -> str:
    """The account or the organisation a repository belongs to."""
    return repo.split("/")[0]


def token_for(repo: str) -> str:
    """The token kept for a repository's owner, "" for none: GitHub limits each token to what one
    account or one organisation owns, so whoever saves in two of them has two."""
    _adopt()
    return publishsecrets.read(SECRET, owner_of(repo))


def tokens() -> list[dict[str, str]]:
    """Whose tokens are kept, each by its last characters."""
    _adopt()
    return [{"owner": owner, "hint": publishsecrets.status(SECRET, owner)["hint"]} for owner in publishsecrets.owners(SECRET)]


def keep_token(owner: str, token: str) -> None:
    """Keep the token of an account or an organisation, or forget it when it is empty."""
    try:
        name = githubpages.account_name(owner)
        if not name:
            raise SaveError("say which account or organisation the token is for")
        publishsecrets.write(SECRET, token, name)
    except (GitHubError, publishsecrets.SecretError) as exc:
        raise SaveError(str(exc).rstrip(".")) from exc


def _adopt() -> None:
    """The one token kept before each owner had its own goes to the owner of the chosen repository."""
    kept = publishsecrets.read(SECRET)
    place = Place.read(config.load_settings().get("saves_place")) if kept else None
    if place is not None and place.kind == "github":
        publishsecrets.write(SECRET, kept, owner_of(place.repo))
        publishsecrets.write(SECRET, "")


def _plain(exc: GitHubError) -> str:
    """The client's own sentence, in the register of the ones a save gives."""
    return "; ".join(part if part.startswith(("GitHub", "Azimut")) else part[:1].lower() + part[1:]
                     for part in str(exc).rstrip(".").split(". "))


def _refused(exc: GitHubError, repo: str) -> SaveError:
    """What GitHub or the network stopped, for the analyst, with what to do."""
    if exc.status == 401:
        return PlaceGone(f"GitHub refused the token for {owner_of(repo)}: it may be mistyped, expired or revoked; "
                         "make a new one, then paste it")
    if isinstance(exc, RateLimited) or exc.status == 0 or exc.status >= 500:
        return PlaceGone(_plain(exc))
    if exc.status == 403:
        return PlaceGone(f"the token may not do that in {repo}: give it Contents, Read and write, on this repository")
    if isinstance(exc, NotFound):
        return PlaceGone(_unknown(repo))
    if isinstance(exc, Conflict):
        return PlaceGone("GitHub is still making this repository; wait a moment, then try again")
    return SaveError(_plain(exc))


def _unknown(repo: str, login: str = "") -> str:
    if login and repo.split("/")[0].lower() != login.lower():
        return (f"GitHub shows no repository {repo} to this token: it works for a repository of {login}, or of an "
                "organisation the token was made for and that approved it")
    return f"GitHub shows no repository {repo} to this token: check its name, and that the token reaches it"


def _public(repo: str) -> str:
    return (f"the repository {repo} is public; make it private on GitHub, in its Settings, "
            "or choose another place, then save")


class Releases(githubpages.GitHub):
    """GitHub's REST API, with a file sent as it is read and one received as it comes."""

    def upload(self, release: str, name: str, size: int, content: Iterator[bytes]) -> Answer:
        """One asset. ``release`` is the release's own path, the same as on `api.github.com`."""
        url = f"{UPLOADS}{release}/assets?name={quote(name, safe='')}"
        headers = {"Authorization": self._auth, "Content-Type": "application/octet-stream", "Content-Length": str(size)}
        return githubpages._checked(self._send("POST", url, None, headers, githubpages.MAX_ANSWER, content),
                                    "send a file there")

    def download(self, path: str, take: Callable[[bytes], None]) -> None:
        """An asset's bytes, handed over as they come. The token goes to `api.github.com` alone."""
        url = f"{githubpages.API}{path}"
        headers = {"Authorization": self._auth, "Accept": "application/octet-stream", "Accept-Encoding": "identity"}
        for _ in range(MAX_REDIRECTS + 1):
            with githubpages.reaching():
                response = self.http.send(self.http.build_request("GET", url, headers=headers), stream=True)
                try:
                    if response.status_code == 200:
                        for chunk in response.iter_bytes(READ):
                            take(chunk)
                        return
                    refusal = next(response.iter_bytes(READ), b"")
                finally:
                    response.close()
            if response.status_code not in (301, 302, 303, 307, 308):
                if "Authorization" in headers:
                    githubpages._checked(Answer(response.status_code, response.headers, refusal),
                                         "read a file of the save")
                raise GitHubError("GitHub could not hand over a file of the save", response.status_code)
            url = _next(url, response.headers.get("location") or "")
            if urlsplit(url).hostname != githubpages.API_HOST:
                headers.pop("Authorization", None)
        raise GitHubError("GitHub sent Azimut round in redirects.")


def _next(url: str, location: str) -> str:
    """Where a download goes on: GitHub's own hosts over https, or nowhere."""
    target = urljoin(url, location)
    parts = urlsplit(target)
    if not (location and parts.scheme == "https" and parts.port in (None, 443)
            and parts.username is None and (parts.hostname == githubpages.API_HOST or parts.hostname in ASSET_HOSTS)):
        raise GitHubError("GitHub keeps this file at an address Azimut does not follow", 300)
    return target


@dataclass
class _Asset:
    id: int
    size: int
    at: str
    state: str
    digest: str = ""

    @property
    def whole(self) -> bool:
        return self.state == "uploaded"


@dataclass
class _Release:
    id: int
    vault: str
    draft: bool
    #: Its files by name, cut ones included.
    assets: dict[str, _Asset] = field(default_factory=dict)
    #: Made by this store, for the save under way.
    ours: bool = False

    @property
    def touched(self) -> str:
        """When its last file came. The release's own `created_at` is the date of the commit its tag stands on."""
        return max((one.at for one in self.assets.values()), default="")


def _whole_number(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _asset(said: Any) -> tuple[str, _Asset] | None:
    """One asset of an answer with its name, None for a file that is none of ours."""
    if not isinstance(said, dict) or not _whole_number(said.get("id")) or not _whole_number(said.get("size")):
        return None
    name, at, digest = said.get("name"), said.get("created_at"), said.get("digest")
    if not isinstance(name, str) or not STORED.match(name):
        return None
    return name, _Asset(id=said["id"], size=said["size"], at=at if isinstance(at, str) and _WHEN.match(at) else "",
                        state=str(said.get("state") or ""), digest=digest if isinstance(digest, str) else "")


class GitHubStore:
    """A private repository, asked for once when the store opens and listed once while it lasts."""

    def __init__(self, place: Place, *, writing: bool = False) -> None:
        self.place = place
        self.repo = repository_of(place.repo)
        token = token_for(self.repo)
        if not token:
            raise PlaceGone(f"Azimut holds no GitHub token for {owner_of(self.repo)}; paste one")
        self._http = githubpages.client()
        self._gh = Releases(token, self._http, sleep=self._rest)
        self._held: list[_Release] | None = None
        self._tick: Progress | None = None
        self._draft: dict[str, _Release] = {}
        try:
            with self._saying():
                found = githubpages.repository(self._gh, *self.repo.split("/"))
            if found is None:
                raise PlaceGone(_unknown(self.repo))
            #: What the analyst should know of this place, though it can be read.
            self.notice = "" if found.private else (
                f"the repository {self.repo} is public: anybody can download these sealed files; "
                "make it private on GitHub, in its Settings")
            self._private, self._branch = found.private, found.default_branch
            # a renamed repository still answers under its old name, and only for reading
            self.repo = found.full_name if found.full_name.count("/") == 1 else self.repo
            if writing and not found.private:
                raise SaveError(_public(self.repo))
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        self._http.close()

    # -- saying and waiting --------------------------------------------------------------------

    @contextmanager
    def _saying(self) -> Iterator[None]:
        try:
            yield
        except GitHubError as exc:
            logger.info("GitHub stopped a save's transfer (HTTP %s)", exc.status)
            raise _refused(exc, self.repo) from exc

    def _rest(self, seconds: float) -> None:
        """Wait, and hear within a second that the run was stopped."""
        while seconds > 0:
            if self._tick is not None:
                self._tick(0)
            pause(min(1.0, seconds))
            seconds -= 1.0

    def _path(self, tail: str = "") -> str:
        owner, name = self.repo.split("/")
        return githubpages._repo_path(owner, name, tail)

    # -- reading -------------------------------------------------------------------------------

    def _pages(self, tail: str) -> Iterator[Any]:
        """Every entry of a list GitHub answers page by page."""
        for page in range(1, MAX_PAGES + 1):
            answer = self._gh.call("GET", self._path(tail), query={"per_page": str(PER_PAGE), "page": str(page)},
                                   doing="read the saves", cap=MAX_LISTING)
            found = answer.json()
            if not isinstance(found, list):
                raise GitHubError("GitHub answered with something Azimut cannot read.", answer.status)
            yield from found
            if not found or 'rel="next"' not in answer.headers.get("link", ""):
                return

    def _releases(self) -> list[_Release]:
        """The releases Azimut made there, asked for once: what is sent afterwards is added as
        GitHub confirms it."""
        if self._held is None:
            held = []
            for said in self._pages("/releases"):
                if not isinstance(said, dict) or not _whole_number(said.get("id")):
                    continue
                mark = TAG.match(str(said.get("tag_name") or ""))
                if mark is None:
                    continue
                release = _Release(id=said["id"], vault=mark[1], draft=said.get("draft") is not False)
                listed = found if isinstance(found := said.get("assets"), list) else []
                if len(listed) >= ASSETS_WHOLE:
                    listed = list(self._pages(f"/releases/{release.id}/assets"))
                release.assets = dict(one for one in map(_asset, listed) if one is not None)
                held.append(release)
            self._held = held
        return self._held

    def vaults(self) -> dict[str, dict[str, Stored]]:
        with self._saying():
            known = sorted({release.vault for release in self._releases()})
        return {vault: files for vault in known if (files := self.listing(vault))}

    def listing(self, vault: str) -> dict[str, Stored]:
        _check(vault)
        with self._saying():
            return {name: Stored(one.size, one.at) for release in self._releases() if release.vault == vault
                    for name, one in release.assets.items() if one.whole}

    def _find(self, vault: str, name: str) -> _Asset:
        _check(vault, name)
        with self._saying():
            for release in self._releases():
                one = release.assets.get(name) if release.vault == vault else None
                if one is not None and one.whole:
                    return one
        raise SaveError("a file of this save is not there any more")

    def _fetch(self, asset: _Asset, start: Callable[[], Callable[[bytes], None]]) -> None:
        """Download one asset, again from its first byte when it was cut. ``start`` begins a copy
        and answers what takes its bytes."""
        self._gh.patience = PATIENCE
        with self._saying():
            for wait in (*AGAIN, None):
                take, got = start(), 0

                def land(chunk: bytes, take: Callable[[bytes], None] = take) -> None:
                    nonlocal got
                    got += len(chunk)
                    if got > asset.size:
                        raise SaveError("a file of this save is larger than it says")
                    take(chunk)

                try:
                    self._gh.patiently(lambda: self._gh.download(self._path(f"/releases/assets/{asset.id}"), land))
                    if got == asset.size:
                        return
                    raise GitHubError("GitHub handed over only part of a file", 502)
                except GitHubError as exc:
                    if wait is None or not _passing(exc):
                        raise
                    self._rest(wait)

    def get(self, vault: str, name: str, target: Path, progress: Progress | None = None) -> None:
        asset = self._find(vault, name)
        self._tick = progress
        with target.open("wb") as dst:
            def start() -> Callable[[bytes], None]:
                dst.seek(0)
                dst.truncate()

                def take(chunk: bytes) -> None:
                    dst.write(chunk)
                    if progress is not None:
                        progress(len(chunk))
                return take

            self._fetch(asset, start)

    def read(self, vault: str, name: str, limit: int) -> bytes:
        asset = self._find(vault, name)
        if asset.size > limit:
            raise SaveError("a file of this save is larger than it should be")
        kept = bytearray()

        def start() -> Callable[[bytes], None]:
            kept.clear()
            return kept.extend

        self._tick = None
        self._fetch(asset, start)
        return bytes(kept)

    # -- writing -------------------------------------------------------------------------------

    def put(self, vault: str, name: str, source: Path, progress: Progress | None = None) -> None:
        _check(vault, name)
        if not self._private:
            raise SaveError(_public(self.repo))
        self._tick, self._gh.patience = progress, PATIENCE
        with self._saying():
            release = self._open(vault)
            release.assets[name] = self._send(release, name, source, progress)
            if name.endswith(SAVE_SUFFIX):
                self._publish(vault)

    def _open(self, vault: str) -> _Release:
        """The draft this save fills, made at its first file."""
        release = self._draft.get(vault)
        if release is not None and len(release.assets) < MAX_ASSETS:
            return release
        held = self._releases()
        if not held:
            self._begin()
        made = self._gh.call("POST", self._path("/releases"), doing="make a release", body={
            "tag_name": f"case-{vault}-{secrets.token_hex(4)}", "name": f"Case {vault}", "body": BODY, "draft": True}).json()
        if not isinstance(made, dict) or not _whole_number(made.get("id")):
            raise GitHubError("GitHub answered with something Azimut cannot read.", 502)
        release = _Release(id=made["id"], vault=vault, draft=True, ours=True)
        held.append(release)
        self._draft[vault] = release
        return release

    def _begin(self) -> None:
        """Give an empty repository its first commit: a release's tag has to stand on one, and this
        is the one way GitHub lets it be made there."""
        if self._branch:
            owner, name = self.repo.split("/")
            try:
                githubpages.head(self._gh, owner, name, self._branch)
                return
            except Conflict:
                pass  # what GitHub answers for a repository with nothing in it
        self._gh.call("PUT", self._path("/contents/README.md"), doing="start the repository", body={
            "message": "Start the repository", "content": base64.b64encode(README).decode("ascii")})

    def _send(self, release: _Release, name: str, source: Path, progress: Progress | None) -> _Asset:
        """One file, tried again when it was cut: what GitHub kept half way is taken away first, and
        a file that did arrive though the answer was lost is not sent twice."""
        size, sent, digest = source.stat().st_size, 0, ""

        def upload() -> Answer:
            nonlocal sent, digest
            if sent and progress is not None:
                progress(-sent)
            sent, taken = 0, hashlib.sha256()

            def content() -> Iterator[bytes]:
                nonlocal sent, digest
                with source.open("rb") as src:
                    while chunk := src.read(READ):
                        taken.update(chunk)
                        yield chunk
                        sent += len(chunk)
                        if progress is not None:
                            progress(len(chunk))
                digest = f"sha256:{taken.hexdigest()}"

            return self._gh.upload(self._path(f"/releases/{release.id}"), name, size, content())

        for wait in (*AGAIN, None):
            failed: GitHubError | None = None
            try:
                said = _asset(self._gh.patiently(upload).json())
                asset = said[1] if said is not None and said[0] == name else None
            except GitHubError as exc:
                if not _passing(exc):
                    raise
                failed, asset = exc, self._standing(release, name)
                if exc.status == 422 and asset is None:
                    raise  # refused for itself, not for a name a cut upload holds
            if asset is not None and asset.whole:
                if asset.size != size or (asset.digest and digest and asset.digest != digest):
                    raise SaveError("a file did not reach GitHub whole; press Save again")
                return asset
            if asset is not None:
                self._drop(asset)
            if wait is None:
                raise failed or GitHubError("GitHub did not keep a file that was sent", 502)
            self._rest(wait)
        raise AssertionError("unreachable")

    def _standing(self, release: _Release, name: str) -> _Asset | None:
        """What GitHub holds of a file whose upload failed, None when it holds nothing or is out of reach."""
        try:
            listed = map(_asset, self._pages(f"/releases/{release.id}/assets"))
            return next((one[1] for one in listed if one is not None and one[0] == name), None)
        except GitHubError:
            return None

    def _drop(self, asset: _Asset) -> None:
        """Take away what was left of an upload of ours that failed. If it cannot be, the next try
        is refused by its name and says why."""
        try:
            self._gh.call("DELETE", self._path(f"/releases/assets/{asset.id}"), doing="take away a cut file")
        except GitHubError:
            logger.info("a cut upload could not be taken away")

    def _publish(self, vault: str) -> None:
        """Publish the save whose record is up, and the drafts of this case that nobody fills any
        more. The save is whole already, so a failure here is left for the next one."""
        self._draft.pop(vault, None)
        self._gh.patience = 0.0
        before = (datetime.now(timezone.utc) - LEFT).strftime("%Y-%m-%dT%H:%M:%SZ")
        for release in self._releases():
            whole = [name for name, one in release.assets.items() if one.whole]
            if release.vault != vault or not release.draft or not whole:
                continue
            if not (release.ours or any(name.endswith(SAVE_SUFFIX) for name in whole) or release.touched < before):
                continue
            try:
                self._gh.call("PATCH", self._path(f"/releases/{release.id}"), doing="publish the release",
                              body={"draft": False, "make_latest": "false"})
            except GitHubError as exc:
                logger.info("a save's release stays a draft for now (HTTP %s)", exc.status)
                return
            release.draft = False


def _passing(exc: GitHubError) -> bool:
    """Whether trying again may help: a cut, a server's trouble, a name a cut upload still holds."""
    return exc.status in (0, 422) or exc.status >= 500


def _check(vault: str, name: str | None = None) -> None:
    if not VAULT_ID.match(vault):
        raise SaveError("that is not a case's folder")
    if name is not None and not STORED.match(name):
        raise SaveError("that is not a file of a save")


def check(repo: str, token: str = "", *, reading: bool = False) -> tuple[bool, str]:
    """Whether cases can be saved in ``repo``, or only read there, in one sentence, with ``token`` or
    the one kept for its owner. Reads only: that the token may write is known at the first save."""
    try:
        repo = repository_of(repo)
        token = token.strip() or token_for(repo)
        if not token:
            return False, f"paste a token for {owner_of(repo)} first"
        owner, name = repo.split("/")
        with githubpages.client() as http:
            gh = Releases(token, http)
            login = githubpages.whoami(gh)
            found = githubpages.repository(gh, owner, name)
            if found is None:
                return False, _unknown(repo, login)
            if not found.private and not reading:
                return False, f"{repo} is public; make it private on GitHub, in its Settings"
            if found.push is False and not reading:
                return False, f"{login or 'this account'} may only read {repo}: its owner gives the Write role there"
            gh.call("GET", githubpages._repo_path(owner, name, "/releases"), query={"per_page": "1"},
                    doing="read the saves")
    except GitHubError as exc:
        return False, str(_refused(exc, repo))
    except SaveError as exc:
        return False, str(exc)
    kind = "private" if found.private else "public"
    return True, f"Azimut reaches {found.full_name}, a {kind} repository{f', as {login}' if login else ''}"
