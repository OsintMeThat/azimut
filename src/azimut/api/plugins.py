"""REST API for plugins (Settings › Plugins), and the files a loaded plugin serves.

`plugins.py` holds what a plugin is and how it loads. Here: the list, an install
from a zip, switching one on and off, removing one, and ``/plugins/<id>/<version>/…``,
the folder of a loaded plugin as the tab imports its UI from it. A plugin's own routes
answer at ``/api/plugins/<id>/…``, mounted by `server.create_app`.

One route reaches the network, on a press: ``download`` fetches a plugin of the
project's from its site (`officialplugins.py`). docs/PROGRAMS.md › Plugins is the contract.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Form, HTTPException, Request, UploadFile
from fastapi import Path as PathParam
from fastapi.responses import Response

from .. import officialplugins, plugins

router = APIRouter(prefix="/api", tags=["plugins"])
#: The folder of each loaded plugin, outside `/api` as the app's own scripts are.
files_router = APIRouter(tags=["plugins"])

#: A zip and its form, refused by size before it is parsed (`server.BulkBodyLimit`).
MAX_INSTALL_BODY_BYTES = plugins.MAX_ZIP_BYTES + 1024 * 1024

PluginId = Annotated[str, PathParam(pattern=plugins.ID_PATTERN.pattern)]


def _refused(exc: plugins.PluginError) -> HTTPException:
    if isinstance(exc, plugins.PluginMissing):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, plugins.PluginExists):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, officialplugins.DownloadFailed):
        return HTTPException(status_code=502, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


@router.get("/plugins")
def list_plugins() -> dict[str, Any]:
    """Every plugin installed, on or off, with what keeps one from loading."""
    return plugins.listing()


@router.post("/plugins/install")
def install_plugin(
    file: UploadFile,
    replace: Annotated[bool, Form()] = False,
    enable: Annotated[bool, Form()] = False,
) -> dict[str, Any]:
    """A plugin from a zip. An installed one of the same id answers 409 unless
    ``replace`` is true; ``enable`` switches it on once installed."""
    handle = file.file
    handle.seek(0, 2)
    size = handle.tell()
    handle.seek(0)
    if size > plugins.MAX_ZIP_BYTES:
        raise HTTPException(
            status_code=413, detail=f"a plugin is {plugins.MAX_ZIP_BYTES // 2**20} MB at most"
        )
    try:
        return plugins.install(handle, replace=replace, enable=enable)
    except plugins.PluginExists as exc:
        if officialplugins.loses_the_full_edition(exc):
            said = f"{exc}, the full edition, and this zip is the public one, without Geolocate"
            raise HTTPException(status_code=409, detail=said) from exc
        raise _refused(exc) from exc
    except plugins.PluginError as exc:
        raise _refused(exc) from exc


@router.post("/plugins/{plugin_id}/download")
def download_plugin(plugin_id: PluginId) -> dict[str, Any]:
    """A plugin the project publishes, fetched from its site, installed and switched on.

    404 for any other id, 409 where the full edition is installed, which the download
    would replace with the public one, and 502 when the site cannot be read."""
    try:
        return officialplugins.download(plugin_id)
    except plugins.PluginError as exc:
        raise _refused(exc) from exc


@router.post("/plugins/{plugin_id}/enable")
def enable_plugin(plugin_id: PluginId) -> dict[str, Any]:
    try:
        return plugins.enable(plugin_id)
    except plugins.PluginError as exc:
        raise _refused(exc) from exc


@router.post("/plugins/{plugin_id}/disable")
def disable_plugin(plugin_id: PluginId) -> dict[str, Any]:
    return plugins.disable(plugin_id)


@router.delete("/plugins/{plugin_id}")
def remove_plugin(plugin_id: PluginId) -> dict[str, Any]:
    """A plugin installed from a file, deleted. One installed with pip answers 422."""
    try:
        return plugins.remove(plugin_id)
    except plugins.PluginError as exc:
        raise _refused(exc) from exc


@files_router.get("/plugins/{plugin_id}/{version}/{path:path}", include_in_schema=False)
def plugin_file(plugin_id: str, version: str, path: str, request: Request) -> Response:
    """A file of a loaded plugin, as its signature lists it, under the version loaded.

    ``no-cache`` with the signed SHA-256 as its ETag: the browser asks again on every
    visit, and hears 304 while its copy is the signed one, so a replaced plugin is
    never run from a copy it kept.
    """
    served = plugins.served_file(plugin_id, version, path, request.headers.get("if-none-match"))
    if served is None:
        raise HTTPException(status_code=404, detail="Not Found")
    headers = {"Cache-Control": "no-cache", "ETag": served.etag, "X-Content-Type-Options": "nosniff"}
    if served.data is None:
        return Response(status_code=304, headers=headers)
    return Response(content=served.data, media_type=plugins.media_type(path), headers=headers)
