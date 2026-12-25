"""What `/api/health` tells a program driving Azimut it can probe for.

Between releases `main` still reads the last version, so the official MCP server
and other programs read `features` to learn which optional routes this build has.
A name is pinned here, and each name must find what it announces in the app's own
route table: a feature announced and not served would send a program to a route
that refuses it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from azimut import server

#: Every announced feature, sorted, as `/api/health` answers it. Never drop a name a
#: released MCP server may read.
PINNED = ["capture-locate-option", "dated-ties", "fit-check", "measure-scene", "osa-export", "osa-import", "plugins",
          "proof-seen", "road-sweep", "skyline-rank", "tiles-no-climb", "walls"]

Spec = dict[str, Any]

TILE = "/api/tiles/{provider_id}/{z}/{x}/{y}"
#: Every capture route a program drives; the extension's `/api/ingest/screenshot`
#: keeps its lookup.
CAPTURE_ROUTES = ("capture", "screenshot", "oblique", "figure")


def _query(spec: Spec, path: str, method: str = "get") -> set[str]:
    """The query parameters a route declares."""
    return {
        parameter["name"]
        for parameter in spec["paths"][path][method].get("parameters", [])
        if parameter["in"] == "query"
    }


def _body(spec: Spec, path: str, method: str = "post") -> set[str]:
    """The fields of a route's body, JSON or form."""
    (media,) = spec["paths"][path][method]["requestBody"]["content"].values()
    name = media["schema"]["$ref"].rsplit("/", 1)[-1]
    return set(spec["components"]["schemas"][name]["properties"])


#: How to find each feature in the route table. One per name in `server.FEATURES`.
PROBES: dict[str, Callable[[Spec], bool]] = {
    "capture-locate-option": lambda spec: all(
        "locate" in _body(spec, f"/api/cases/{{case_id}}/satellite/{route}")
        for route in CAPTURE_ROUTES
    ),
    "dated-ties": lambda spec: "get" in spec["paths"]["/api/cases/statement-types"]
    and {"states", "value", "ends", "joins", "at", "status"} <= _body(spec, "/api/cases/{case_id}/timeline/claims")
    and {"nature", "status"} <= _body(spec, "/api/cases/{case_id}/links"),
    "fit-check": lambda spec: {"pairs", "mirror"} <= _body(spec, "/api/geo/fit-check"),
    "measure-scene": lambda spec: {"path", "things", "lens", "mask"} <= _body(spec, "/api/cases/{case_id}/inspect/measure-scene"),
    "osa-export": lambda spec: {"proof", "author"} <= _query(spec, "/api/cases/{case_id}/osa")
    and "head" in spec["paths"]["/api/cases/{case_id}/osa/package"],
    "osa-import": lambda spec: "post" in spec["paths"]["/api/cases/{case_id}/osa-imports"]
    and "post" in spec["paths"]["/api/cases/{case_id}/osa-imports/{token}/commit"],
    "plugins": lambda spec: "get" in spec["paths"]["/api/plugins"]
    and "post" in spec["paths"]["/api/plugins/install"]
    and "post" in spec["paths"]["/api/plugins/{plugin_id}/enable"],
    "proof-seen": lambda spec: {"unit", "model", "when", "proof"} <= _query(spec, "/api/cases/{case_id}/losses-near")
    and "get" in spec["paths"]["/api/cases/{case_id}/entities/{entity_id}/proofs"],
    "road-sweep": lambda spec: {"area", "scene", "limit", "download"} <= _body(spec, "/api/landmarks/sweep")
    and {"area", "scene"} <= _body(spec, "/api/landmarks/sweep/estimate")
    and "get" in spec["paths"]["/api/landmarks/sweep/{sweep_id}"]
    and "post" in spec["paths"]["/api/landmarks/sweep/{sweep_id}/cancel"],
    "skyline-rank": lambda spec: {"points", "around_m", "trace", "who"} <= _body(spec, "/api/cases/{case_id}/horizon/finds/rank")
    and "get" in spec["paths"]["/api/cases/{case_id}/horizon/finds/rank/{rank}"]
    and "post" in spec["paths"]["/api/cases/{case_id}/horizon/finds/rank/{rank}/cancel"],
    "tiles-no-climb": lambda spec: "climb" in _query(spec, TILE),
    "walls": lambda spec: {"title", "spec", "name", "revision"} <= _body(spec, "/api/cases/{case_id}/walls")
    and {"members", "roots", "family"} <= _body(spec, "/api/cases/{case_id}/walls/scene")
    and {"format", "keep"} <= _body(spec, "/api/cases/{case_id}/walls/{name}/send")
    and {"file", "asked"} <= _body(spec, "/api/cases/{case_id}/walls/bring")
    and "post" in spec["paths"]["/api/cases/{case_id}/walls/bring/undo"],
}


def test_health_announces_the_pinned_features_sorted(client):
    answer = client.get("/api/health").json()
    assert answer["features"] == PINNED
    assert PINNED == sorted(PINNED)


def test_every_announced_feature_is_in_the_route_table(tmp_workspace):
    assert set(PROBES) == set(server.FEATURES), "each feature needs its probe here"
    spec = server.create_app().openapi()
    assert [name for name, served in PROBES.items() if not served(spec)] == []
