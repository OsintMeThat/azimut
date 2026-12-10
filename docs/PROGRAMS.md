# Driving Azimut from a program

Azimut's HTTP API on `127.0.0.1` is the browser tab's, and a program may call it
too: the official MCP server, an analyst's own agent. This page lists what such a
program can ask for beyond what the tab does. Each option is sent only by a
program; without it a route answers as it always has.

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
