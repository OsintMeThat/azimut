# Driving Azimut from a program

Azimut's HTTP API on `127.0.0.1` is the browser tab's, and a program may call it
too: the official MCP server, an analyst's own agent. This page lists what such a
program can ask for beyond what the tab does. Each option is sent only by a
program; without it a route answers as it always has.

What a program writes shows in the open tabs without a reload. A request with no
`Origin` and no `Sec-Fetch-Site`, which a browser page always sends on a write, is a
program's. Each one answered 2xx under `/api/cases/{case_id}/` puts `changed` on the
event bus (`server.ProgramWrites`, `api/events.py`), and a tab showing that case reads
it again, once for a burst. A POST that only reads (one ending in `render-preview`,
`suggest`, `overview`, `analyze`, `preview`, `check`, `reveal`, `parse`, `counts`,
`delete-impact`, `metadata`, `missing`, `describe`, `kinds`, `rows`, `steps`,
`auto-stitch` or `panorama-frames`) says nothing, apart from a comparison's `preview`
and a Horizon search's `check`, which write. Nor does one that answers
a question about the case (`entities/redirects`, `catalog/events`, `scenes/ties`, a
sheet's `media`, `pictures` and `points`), draws a note's chart or compares its editions. A download (`POST .../media/download`)
says so again when its job has filed the file.

## Features in `/api/health`

`GET /api/health` answers `features` beside `status` and `version`: a sorted list
of short names, one per option a program may probe for. Each section below starts
with its name. Between releases `main` still reads the last version, so a program
checks for the name in `features` before it uses the route behind it.

- A name is added to `FEATURES` (`src/azimut/server.py`) in the change that ships
  its code, with a section on this page.
- A name is never removed while a released MCP server may read it.
- `tests/test_health_features.py` pins the list and finds each name's route or
  parameter in the app's own route table.

## Captures without the country lookup

`capture-locate-option`. Filing a capture looks its country up on Nominatim, paced
1.1 s apart for the whole app. A program filing many captures sends
`locate: false` and skips that wait.

- `POST /api/cases/{case_id}/satellite/capture` and `.../satellite/figure`: JSON
  field `locate`.
- `POST .../satellite/screenshot` and `.../satellite/oblique`: form field
  `locate`.

The capture is filed unlocated, and the Locate pass
(`POST /api/cases/{case_id}/satellite/locate`) resolves it later: up to `limit`
items per call (10 by default, 25 at most), so the caller repeats it until
`remaining` is 0.

## Tiles without the parent climb

`tiles-no-climb`. `GET /api/tiles/{provider_id}/{z}/{x}/{y}` fills a gap by
magnifying a parent tile. With `?climb=false` a gap answers 404 with
`X-Azimut-Gap` instead, and no parent is fetched:

| `X-Azimut-Gap` | Meaning |
|---|---|
| `missing` | The provider has no imagery there. Only the tile itself was asked for. |
| `beyond-native` | Past the provider's native ceiling. Nothing was fetched. |

Any other answer (an upstream failure, a paused quota, a zoom the provider does
not draw) keeps its own status and has no such header. Over a hole in
Google, whose tiles are never cached, this spares buying the same parent once
per child.

## Exporting OSA

`osa-export`. `GET /api/cases/{case_id}/osa` answers the case, or one proof with
`?proof=<name>`, as an OSA 0.5.0 document. `GET` or `HEAD` on
`.../osa/package` answers the same as a `.osa.zip` with the files, `HEAD` checking
the bounds without reading any. `?author=` signs in place of the analyst's handle.
A case with nothing exportable answers 422, and `X-Azimut-Left-Out` counts the
proofs a case export left out. [OSA.md](OSA.md) holds the mapping and the ids.

## Importing OSA

`osa-import`. A program proposes a geolocation through the road the Import dialog
takes, with no download:

1. `POST /api/cases/{case_id}/osa-imports` with a JSON body (`application/json` or
   any `+json` type): an OSA 0.5 or 0.6 document holding the event and the sources it cites, the footage named by the case
   file's SHA-256. It answers `{token, preview}`.
2. If `preview.events[0].ready` and `.ticked` are both true,
   `POST .../osa-imports/{token}/commit` with `{"events": ["<event id>"]}`. The event
   lands as leads to check, never a proof.
   Each item of `landed` names the `video` and `scene` it landed on, and `at`, the
   first second of that video whose frame the event's proof shows (`azimut:frames`),
   when it names one.
3. Otherwise `DELETE .../osa-imports/{token}`; the preview's `reason` and `links` say
   what the analyst must add. An event that is one of the case's own proofs, exported
   and sent back, is outcome `own` with the reason "Already a proof in this case".
   Ready but not ticked is the analyst's call, never a program's: the event's scene was
   deleted ("You deleted it"), or its own authors ruled the place out (`refuted`).

Sending the same event id again updates its leads and keeps the analyst's edits. An id
the import does not hold comes back in `left`, with its reason. "It changed while it was
landing; send it again" means another landing of that event went first: stage it again.
[OSA.md](OSA.md) holds the whole import.

## Plugins

`plugins`. A plugin is a module Azimut loads once it is installed and switched on: its
own routes, and a UI mounted over the tools. None comes with Azimut, nothing of one runs
until its id is in the `plugins_enabled` setting, and only a plugin signed by a key
Azimut trusts runs at all. The plugin API is versioned (`api_versions` below); this page
is version 1.

### What a plugin is

A folder holding `plugin.json`:

```json
{"id": "hello", "name": "Hello", "version": "0.1.0", "api": 1,
 "description": "Says hello.", "python": "hello_plugin", "ui": "ui/hello.js"}
```

| Key | |
|---|---|
| `id` | 2 to 40 lowercase letters, digits or dashes, starting with a letter. The folder is named after it. |
| `name`, `version` | One line of 80 characters at most, and a version such as `1.0.0`. |
| `api` | The plugin API it was written for. Any other is listed with the reason and never loaded. |
| `description` | Optional, 300 characters at most. |
| `python` | Optional. A module in the folder, `hello_plugin.py` or a package `hello_plugin/`, imported under that name. A name already taken (Azimut's, a library's, another plugin's) is refused. |
| `ui` | Optional. A prebuilt ES module in the folder, written with `/`. |

Keys this list does not name are left for later versions. Folders live in the workspace
at `.azimut/plugins/<id>/`, and pip packages declare an `azimut.plugins` entry point
named by the id, whose value is a top-level package holding `register(host)` and a
`PLUGIN` dict of the same keys bar `python` (or a `plugin.json` beside its
`__init__.py`). That dict is read from the source, never by importing the package, so
it is written out in full. A pip plugin's files, its UI among them, are its package's
folder, found by `importlib.util.find_spec`. The binaries see folder plugins only, and
their Python can import only what the binary bundled, which is what Azimut itself
imports. A plugin's own Python runs from its signed `.py` files only: a library it needs
beyond that is pure Python, travels inside its module's package (`hello_plugin/_vendor/…`)
and is imported relatively. A compiled extension is not loaded, and package data cannot
be read (`importlib.resources`, `get_data`): what the Python needs lives in `.py` files,
and what the UI needs is served from the folder.

### The signature

A plugin carries `plugin-files.json`, every file of its folder (pip: its package's) by
its path with its SHA-256 and size, with the plugin's id and version, and `plugin.sig`,
the Ed25519 signature of those bytes in base64, as the release manifests are signed.
Azimut trusts the keys in `src/azimut/pluginsign.py` `TRUSTED_KEYS` and no other.

- Refused, with the reason in the list and in Settings › Plugins: no signature, a
  signature from a key it does not trust, a signed list for another id or version, and a
  file added, removed or changed since signing. `__pycache__` folders and `.DS_Store`,
  `Thumbs.db` and `desktop.ini` are left out on both sides.
- Checked at the install, before the plugin takes any place; in the list, by names and
  sizes; byte for byte at every load, a plugin switched off and on again included; and
  each time a file's bytes are served, so one edited after loading stops the plugin.
- The manifest that decides what loads is read again from the bytes that were checked.
  The Python runs from those bytes too, never from the disk again nor from a `.pyc`, and
  a submodule the list does not name cannot be imported.
- Names are held to what all three systems take, at signing and at install alike: no
  character or name Windows reserves (`CON`, `COM1`, `COM¹`, `CONIN$`…), none ending in a
  dot or a space, none in decomposed Unicode, no two paths that differ only in case.

`scripts/sign_plugin.py` makes the key once (`new-key`, a passphrase-sealed file kept off
the repository like the release key), prints its public line for `TRUSTED_KEYS`
(`public-key`), and signs a plugin after every change (`sign PLUGIN_DIR`, with `--zip`
to pack it as the file Settings › Plugins installs). There is no unsigned mode. Azimut
is AGPL, so a fork can drop the check: the signature keeps a plugin nobody vouched for
off a user's machine and marks the official ones, and is not DRM.

### The Python host

`register(host)` runs when the plugin loads, and receives:

| | |
|---|---|
| `host.router` | A FastAPI `APIRouter`. Its routes answer at `/api/plugins/<id>/…`, inside the app, behind the same Host/Origin and `Sec-Fetch-Site` guards as every route. |
| `host.data_dir` | `.azimut/plugin-data/<id>/`, owner-only, created on first use. Kept when the plugin is replaced or removed. |
| `host.read_secret(name)`, `host.write_secret(name, value)` | A key or a token in a 0600 file of the data folder, never in the settings or the backup. A name is 1 to 64 letters, digits, `-` or `_`; a value 64 KB at most. `None` reads as no secret, and writing `None` deletes it. |
| `host.on_stop(fn)` | `fn()` runs each time the plugin stops: switched off, removed, replaced, left out of a workspace opened since, refused for a file changed, and when Azimut quits. The place to end the processes and threads it started, and the streams it holds open. On a Ctrl-C and on Install and restart it runs before Azimut waits for open responses, so a feed it ends there lets Azimut stop; the stops get 5 s, then Azimut stops without them. It may run more than once in a run, since a plugin switched on again is not registered again: start lazily, stop here. An error it raises is logged. |
| `host.id`, `host.api_version`, `host.app_version` | |

Nothing else of Azimut's Python is a contract. `register` runs in a worker thread, never
on the server's event loop. A plugin whose import or `register` raises is listed with the
error, and the app runs on.

### The UI host

The tab imports the `ui` module from `/plugins/<id>/<version>/<ui>` and calls its
`mount(host)` (it may return a promise), then `unmount(host)`, if it exports one, when
the plugin is switched off or removed. Its own relative imports resolve under the same
version, so a new version never runs beside modules the browser kept of the last. `host`
is frozen (`frontend/src/lib/plugins/host.svelte.js`):

| | |
|---|---|
| `host.root` | An element of its own, in a layer above every tool and under the dialogs, carried into a tool that takes the full screen and back. The layer lets the pointer through; what the plugin puts in its root takes it. A shadow root attached to it keeps the plugin's styles to itself. |
| `host.api` | `{get, post, put, del}`: the app's own fetch wrapper, for the app's routes and the plugin's. Each answers the parsed JSON, or throws an `Error` carrying the server's reason and `status`. |
| `host.context()` | `{caseId, caseName, workspace, tool, mapView}`: the open case or nulls, the rail's workspace (`collect`, `examine`, `map`, `compose`, `case`, `home`, null in Settings), the tool on screen, and the map tabs' shared camera `{lat, lon, zoom, bearing}`, null until a map has looked anywhere. |
| `host.on(event, fn)` | `'tool'`, `'case'` or `'map'`: `fn(context)` on each change after it is called. `'user'`: `fn({...context, input})` when the analyst presses, types, scrolls or turns the wheel anywhere outside the plugin's root, `input` being `press`, `type`, `scroll` or `wheel`, once a second at most. A move the host makes for the plugin is never one, nor a scroll within 1.5 s of it. Answers the function that stops it; throws for an event it does not know. |
| `host.go(tool)` | Opens a tool by its id (`satellite`, `notebook`, `settings`…), as the app's own navigation does, so Back returns. `false` for an unknown id. |
| `host.show(target)` | Puts a tool on screen in a given state, as the app's own navigation does, so Back returns. Answers a promise of `{shown, reason?}` and never throws. The targets are below. |
| `host.map.show({lat, lon, zoom, bearing})` | Moves the map tabs' shared camera: a map tab on screen follows at once, the others when they show. Zoom defaults to the camera's own, bearing to north. |
| `host.map.mark(mark)` | Lays a mark on every map tab (Satellite, Compare, Detect, Horizon's map, Landmarks) until the plugin takes it off or stops: `{id, kind, lat, lon, label}` for a `point` or a `ring`, `{id, kind: 'box', bbox: [south, west, north, east], label}` for a box. The same `id` moves it. A point and a ring keep their size at every zoom, a box covers its ground. Marks take no press, are never saved, are left out of every capture and picture taken of the map, and go when another case opens. `false` for a mark that is none, or past 200. |
| `host.map.unmark(id)` | Takes that mark off, or all of the plugin's with no `id`. `true` when one went. |
| `host.anchors()` | `[{anchor, tool, label}]`: the controls the guide names on each tool, by their `data-guide`, `tool` null for those every tool shows (the top bar, the rail) and `settings` for a section of Settings. |
| `host.spotlight({anchor, text})` | Opens the anchor's tool, as `go` does, then rings the control with `text` beside it, as the guide's "Show me in the app" does. Answers a promise of `{shown, reason?}` once the control is lit or given up on (3 s). The ring goes at a press, at Escape or after 8 s; `host.spotlight(null)` puts it out. An anchor the list does not name is looked for on the screen as it is. |
| `host.toast(text, kind)` | `kind` is `info` (the default), `ok`, `warn` or `danger`. |
| `host.id`, `host.apiVersion` | |

`show`, `map.mark`, `map.unmark`, `anchors`, `spotlight` and the `user` event are
optional in API 1: a plugin checks that one is there before it calls it
(`typeof host.show === 'function'`), and tries `host.on('user', fn)` in a `try`. Once the
plugin is switched off, `show` and `spotlight` answer `{shown: false, reason}` and
`map.mark` answers `false`. A write sent through `host.api` carries
`X-Azimut-Plugin: <id>`, so the tab reads the case again as for a program's write.

`host.show` reads each item through the API before anything moves, and answers
`{shown: false, reason}` for a view it does not know, an item that is not there, or no
case open. A tool holding unsaved work asks the analyst first, as it does for any way in.
While a dialog of the analyst's is open, `show` and `spotlight` refuse and `go` answers `false`.

| Target | |
|---|---|
| `{view: 'media', path, at}` | The case file at `path` (as `GET /api/cases/{case_id}/media` lists it) in the Media viewer, highlighted in the list. A video or a sound stands paused at `at` seconds. Back closes the viewer, then leaves Media. Opened this way the viewer lies under the plugins' panels, and a key pressed in one stays with it; a `go`, a `spotlight` or a `show` of another view closes it. One the analyst opened covers the panels, as do the app's dialogs. |
| `{view: 'inspect', path, at}` | The picture or the video in Inspect, which is its own tool (Examine › Inspect), a video at `at` seconds. |
| `{view: 'satellite', lat, lon, zoom, source, date}` | Satellite there. `source` is an `id` of `GET /api/satellite/providers`. `date` is read with `esri-wayback` only: a `release` number of `GET /api/satellite/wayback/releases`, or a day (`2023-12-31`), which shows the last release published by then. Another source with a date is refused: a Sentinel day spends Copernicus quota, so the analyst picks it on the map. A billed source draws on its allowance as it does when picked there. |
| `{view: 'landmarks', search}` | A search the case keeps, by its `name` in `GET /api/cases/{case_id}/landmarks`, opened as its menu opens it: its heat and its spots are worked out again for its area. |
| `{view: 'sun', lat, lon, when}` | Satellite's Sun and moon at that point. `when` is a day (`2024-05-01`), a local time there (`2024-05-01T06:30`), or an instant with its offset (`…T03:30Z`), read on the point's own clock. |
| `{view: 'proof', name}` | A proof in Geo Proof, by its `name` in `GET /api/cases/{case_id}/proofs`. |
| `{view: 'geolocate', lead}` | A lead of the scene being geolocated, by its `id` (`GET …/geolocating/gathered` lists them under `leads`, `POST …/geolocating/leads` answers `lead.id`): Satellite on it, the scene's video open in its reference window. |
| `{view: 'geolocate', place}` | A place of the case, by its entity `id` (`POST …/satellite/place` answers it, `GET …/satellite/index` lists it): Satellite on it, at its zoom and its turn. |

### What shows live

A plugin's Python writes through the same API as a program, and the tab shows each of
these without a reload. Other work a job finishes later (a clip, proofs built from a
sheet, a Detect run) says `changed` when it is asked for, not when it lands. A note open
in an editor is not read again: the analyst's next words are saved over it. Every one answers 2xx and puts `changed` on the bus as above;
the ones that also nudge a surface of their own say which.

| Write | Body | Shows |
|---|---|---|
| `POST /api/cases/{case_id}/scenes/mark` | `{path, label?, start?, end?}`: a picture, a video whole, or a moment of one (`start`, and `end` for a passage) | The To-do's To geolocate, and Inspect's Scenes tab when it has that file open (`scenes`). |
| `PUT /api/cases/{case_id}/geolocating` | `{video, draft}`: the scene's file and its `id` | The pill over the tools; map captures filed from then on join the scene (`geolocating`). `DELETE` stops. |
| `POST /api/cases/{case_id}/geolocating/leads` | `{lat, lon}` | The lead on Satellite in the scene's colour, numbered, and the pill's count (`geolocating`). `PATCH …/leads/{id}` with `{lat, lon}` moves one, `DELETE …/leads/{id}` takes one off. 409 while no scene is being geolocated. |
| `POST /api/cases/{case_id}/satellite/place` | `{lat, lon, zoom?, bearing?, title?, notes?, folder?}` | The place on every map's Places layer, in the case sidebar and on the Board (`saved`). Answers the entity. |
| `POST /api/cases/{case_id}/satellite/capture` | `{lat, lon, zoom, width?, height?, provider?, bearing?, marker_style?, locate?}` | The capture in Media and in Satellite's Saved panel, joined to the scene being geolocated (`saved`, `geolocating`). |
| `POST /api/cases/{case_id}/inspect/save-frames` | `{items: [{path, time?, ops?, label?}], folder?, notes?}` | The frames in Media. |
| `PUT /api/cases/{case_id}/inspect/work` | `{path, spec}` | The file's work in Inspect's list and the case sidebar. A work the analyst has open in Inspect is theirs: Inspect's next save writes over it. Scenes go through `scenes/mark` instead, which Inspect takes in. |
| `POST /api/cases/{case_id}/entities` | `{type, label, attrs}` | The entity in the case sidebar, the Board and the Graph; a `place` on the maps too (`saved`). |
| `POST /api/cases/{case_id}/media/upload`, `…/media/download` | multipart `file`; `{url}` | The file in Media, a download once its job has filed it. |

A `mount` that throws, or whose import and mount have not settled within 10 s, is caught:
the plugin's root goes, and a toast and Settings › Plugins say why. An `unmount` that
throws or never settles is let go after 10 s too. A key or a paste typed into one of the
plugin's fields, inside a shadow root too, stays with it: the app's shortcuts never take
it.

### Routes

| Route | |
|---|---|
| `GET /api/plugins` | `{api_versions, plugins}`; each plugin `{id, name, version, api, description, source, enabled, loaded, error, restart, ui}`. `source` is `folder` or `pip`; `error` says why it is not loaded, a signature refused among them; `restart` that it was replaced after its Python ran and loads at the next start; `ui` is its module's address while it is loaded, else null. |
| `POST /api/plugins/install` | Multipart: `file` (a signed plugin's zip, 50 MB at most), `replace` and `enable` (`true` or `false`, both false by default). Answers the list and `installed`, the id. 409 when that id is installed and `replace` is false, 413 past the size, 422 for anything else refused, an unsigned plugin among them. |
| `POST /api/plugins/{id}/enable`, `.../disable` | Loads or stops it at once, and answers the list. Enabling one whose manifest, API or signature is refused answers 422; one whose import or `register` raises is switched on and listed with the error. |
| `DELETE /api/plugins/{id}` | Deletes a folder plugin and switches it off; its data folder stays. One installed with pip answers 422. |
| `GET /plugins/{id}/{version}/{path}` | A file of a loaded plugin's folder as it was signed, under the version loaded, `Cache-Control: no-cache`, its type from its extension, and its signed SHA-256 as its `ETag`: `If-None-Match` with it answers 304 while the file is unchanged. Another version, hidden files, files its signature does not list and anything outside the folder answer 404, and a file changed since signing stops the plugin. |

A plugin's own routes take any path under `/api/plugins/<id>/` but a `POST` to
`enable` or `disable`, which Azimut answers. A zip holds the plugin's folder, or its files with
`plugin.json` at the top. It is refused whole for an absolute path, a path climbing out
of the folder, a link, encryption, a name one of the three systems cannot hold, a
member damaged or packed in a way `zipfile` cannot read, or more than 200 MB unpacked;
`__MACOSX/`, `__pycache__/`, `.DS_Store`, `Thumbs.db` and `desktop.ini` are left out. A
replacement is unpacked beside the installed copy and swapped in by renaming; a swap the
disk refuses (Windows holding a file) changes nothing, and the installed copy serves on.

Switching on and off takes effect while Azimut runs. Python cannot unload a module, so a
plugin switched off and on again comes back as it was, and one replaced or removed after
its Python ran waits for a restart (`restart`), as does one signed again in place.

A workspace runs its own plugins. Opening another (Use this folder, the default folder,
Take it anyway, a lock let go) stops the plugins it does not switch on and loads those it
does; a plugin whose Python ran in the last one wakes, unregistered, when the new
workspace holds the same files, and waits for a restart otherwise. A move carries a
running plugin on without stopping it.
