"""A stand-in for a private repository's releases: `githubfake.FakeGitHub` with what Save online asks.

Releases and their assets as GitHub's REST reference has them (docs.github.com, read on 2026-12-25):
drafts listed only to who may write, `per_page` of 100 at most with a `Link` to the next page, an
asset in state `starter` after a 502, a 422 for a name already there, a 302 to another host for a
download, and a 422 for a release in a repository with no commit. A published release takes nothing
more, as in a repository with immutable releases on. Uploads and downloads can be made to fail in
turn (`uploads`, `downloads`).
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

import httpx

from azimut.engine import githubpages

from githubfake import TOKEN, FakeGitHub

FILES = "release-assets.githubusercontent.com"


class FakeReleases(FakeGitHub):
    def __init__(self, login: str = "kestrel") -> None:
        super().__init__(login)
        self.releases: dict[str, list[dict[str, Any]]] = {}
        self.data: dict[int, bytes] = {}
        self.ids = 100
        self.now = "2026-12-25T10:00:00Z"
        #: What the next uploads and downloads do instead of working, first in first out:
        #: "starter" (502, a cut asset kept), "lost" (kept whole, no answer), "dead" (nothing goes
        #: through), "short" (a download cut half way), a response, or None for one that works.
        self.uploads: list[Any] = []
        self.downloads: list[Any] = []
        #: Where a download is sent, or "" to stream it from api.github.com itself.
        self.redirect = f"https://{FILES}/github-production-release-asset/{{id}}?sig=secret"
        self.may_write = True
        #: What each token may touch, by owner, once there are several: any other repository is a 404,
        #: as for a fine-grained token.
        self.tokens: dict[str, str] = {}
        #: How many assets the list of releases gives of each; a repository could give fewer than all.
        self.embedded = 1000

    def make(self, full: str = "kestrel/azimut-cases", *, empty: bool = False, private: bool = True) -> dict[str, Any]:
        self.make_repo(full, pages=False, empty=empty)
        self.repos[full.lower()]["private"] = private
        self.releases.setdefault(full.lower(), [])
        return self.repos[full.lower()]

    def of(self, full: str = "kestrel/azimut-cases") -> list[dict[str, Any]]:
        return self.releases[full.lower()]

    def seen(self, method: str, pattern: str) -> int:
        return sum(1 for one in self.requests if one.method == method and re.fullmatch(pattern, one.url.path))

    def whole(self, full: str = "kestrel/azimut-cases") -> dict[str, bytes]:
        """Every asset that is really there, by name."""
        return {one["name"]: self.data[one["id"]] for release in self.of(full) for one in release["assets"]
                if one["state"] == "uploaded"}

    def next_id(self) -> int:
        self.ids += 1
        return self.ids

    # the hosts ---------------------------------------------------------------------------------

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.scheme == "https" and TOKEN not in str(request.url)
        host = request.url.host
        if self.tokens and (refused := self.other_owner(request)) is not None:
            return refused
        if host == "uploads.github.com":
            self.requests.append(request)
            return self.upload(request)
        if host != "api.github.com":
            self.requests.append(request)
            assert host == FILES, f"asked {host}"
            assert "authorization" not in request.headers, "the token went to another host"
            return self.bytes(int(request.url.path.rsplit("/", 1)[1]))
        return super().handle(request)

    def other_owner(self, request: httpx.Request) -> httpx.Response | None:
        """What a token is told of a repository that is not its owner's; None lets the request go on."""
        whose = {f"Bearer {token}": owner for owner, token in self.tokens.items()}
        owner = whose.get(request.headers.get("authorization", ""))
        if owner is None:
            return None
        if (asked := re.match(r"/repos/([^/]+)/", request.url.path)) and asked[1].lower() != owner:
            return httpx.Response(404, json={"message": "Not Found"})
        request.headers["authorization"] = f"Bearer {TOKEN}"
        return None

    def repo(self, request: httpx.Request, repo: dict[str, Any], tail: str, body: Any) -> httpx.Response:
        full = f"{repo['owner']}/{repo['name']}".lower()
        if tail == "":
            answer = json.loads(super().repo(request, repo, tail, body).content)
            return httpx.Response(200, json={**answer, "permissions": {"pull": True, "push": self.may_write}})
        if not tail.startswith("/releases"):
            return super().repo(request, repo, tail, body)
        releases = self.releases.setdefault(full, [])
        method = request.method
        if method != "GET" and not self.may_write:
            return httpx.Response(403, json={"message": "Resource not accessible by personal access token"},
                                  headers={"x-accepted-github-permissions": "contents=write"})
        if tail == "/releases" and method == "POST":
            if not repo["refs"]:
                return httpx.Response(422, json={"message": "Validation Failed", "errors": ["Repository is empty."]})
            assert body["draft"] is True, "a release is filled before it is published"
            made = {"id": self.next_id(), "tag_name": body["tag_name"], "name": body["name"], "body": body["body"],
                    "draft": True, "created_at": "2026-01-01T00:00:00Z", "assets": []}
            releases.insert(0, made)
            return httpx.Response(201, json=made)
        if tail == "/releases":
            shown = [one for one in releases if self.may_write or not one["draft"]]
            return self.page(request, [{**one, "assets": one["assets"][: self.embedded]} for one in shown])
        if (match := re.fullmatch(r"/releases/assets/(\d+)", tail)) is not None:
            return self.asset(request, releases, int(match[1]))
        match = re.fullmatch(r"/releases/(\d+)(/assets)?", tail)
        release = next((one for one in releases if match and one["id"] == int(match[1])), None)
        if match is None or release is None:
            return httpx.Response(404, json={"message": "Not Found"})
        if match[2] and method == "GET":
            return self.page(request, release["assets"])
        if not match[2] and method == "PATCH":
            release.update(body)
            return httpx.Response(200, json=release)
        return httpx.Response(404, json={"message": "Not Found"})

    @staticmethod
    def page(request: httpx.Request, found: list[Any]) -> httpx.Response:
        size, page = min(100, int(request.url.params.get("per_page", 30))), int(request.url.params.get("page", 1))
        headers = {"link": f'<{request.url}>; rel="next"'} if len(found) > page * size else {}
        return httpx.Response(200, json=found[(page - 1) * size: page * size], headers=headers)

    def asset(self, request: httpx.Request, releases: list[dict[str, Any]], ident: int) -> httpx.Response:
        release = next((one for one in releases if any(a["id"] == ident for a in one["assets"])), None)
        if release is None or (release["draft"] and not self.may_write):
            return httpx.Response(404, json={"message": "Not Found"})
        if request.method == "DELETE":
            one = next(a for a in release["assets"] if a["id"] == ident)
            assert one["state"] == "starter", "only a cut upload may be deleted"
            release["assets"].remove(one)
            return httpx.Response(204)
        assert request.headers["accept"] == "application/octet-stream"
        if self.redirect:
            return httpx.Response(302, headers={"location": self.redirect.format(id=ident)})
        return self.bytes(ident)

    def bytes(self, ident: int) -> httpx.Response:
        how, data = self.downloads.pop(0) if self.downloads else None, self.data[ident]
        if isinstance(how, httpx.Response):
            return how
        if how == "dead":
            raise httpx.ConnectError("no route")
        return httpx.Response(200, content=data[: len(data) // 2] if how == "short" else data)

    def upload(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"message": "Bad credentials"})
        assert request.headers["x-github-api-version"] == githubpages.API_VERSION
        assert request.headers["content-type"] == "application/octet-stream"
        assert int(request.headers["content-length"]) == len(request.content)
        assert "transfer-encoding" not in request.headers
        match = re.fullmatch(r"/repos/([^/]+/[^/]+)/releases/(\d+)/assets", request.url.path)
        assert match is not None
        release = next(one for one in self.releases[match[1].lower()] if one["id"] == int(match[2]))
        name = request.url.params["name"]
        if not release["draft"] or any(one["name"] == name for one in release["assets"]):
            return httpx.Response(422, json={"message": "Validation Failed", "errors": [{"code": "already_exists"}]})
        how = self.uploads.pop(0) if self.uploads else None
        if isinstance(how, httpx.Response):
            return how
        if how == "dead":
            raise httpx.ConnectError("no route")
        data = request.content
        one = {"id": self.next_id(), "name": name, "size": len(data), "created_at": self.now, "state": "uploaded",
               "digest": f"sha256:{hashlib.sha256(data).hexdigest()}"}
        if how == "starter":
            release["assets"].append({**one, "size": 0, "state": "starter", "digest": None})
            return httpx.Response(502, json={"message": "Bad Gateway"})
        release["assets"].append(one)
        self.data[one["id"]] = data
        if how == "lost":
            raise httpx.ReadError("cable pulled")
        return httpx.Response(201, json=one)
