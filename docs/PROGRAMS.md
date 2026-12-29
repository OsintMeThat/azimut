# Driving Azimut from a program

Azimut's HTTP API on `127.0.0.1` is the browser tab's, and a program may call it
too: the official MCP server, an analyst's own agent. This page lists what such a
program can ask for beyond what the tab does. Each option is sent only by a
program; without it a route answers as it always has.

What a program writes shows in the open tabs without a reload. A request with no
`Origin` and no `Sec-Fetch-Site`, which a browser page always sends on a write, is a
program's. Each one answered 2xx under `/api/cases/{case_id}/` puts `changed` on the
event bus (`server.ProgramWrites`, `api/events.py`), and a tab showing that case reads
it again, once for a burst, the note open in it too unless it is being typed in, and the
proof open in Geo Proof unless it holds changes not saved. A POST that only reads (one ending in `render-preview`,
`suggest`, `overview`, `analyze`, `preview`, `check`, `reveal`, `parse`, `counts`,
`delete-impact`, `metadata`, `missing`, `describe`, `kinds`, `rows`, `steps`,
`auto-stitch` or `panorama-frames`) says nothing, apart from a comparison's `preview`
and a Horizon search's `check`, which write. Nor does one that answers
a question about the case (`entities/redirects`, `catalog/events`, `scenes/ties`, a
sheet's `media`, `pictures` and `points`), draws a note's chart or compares its editions,
or only computes (`horizon/finds/try`, `horizon/finds/rank` with its `estimate` and its
`cancel`, `inspect/measure-scene`), nor reads a wall (`walls/scene`, `walls/hide`, and
`walls/bring/plan`, which compares a file), nor writes a file out of the case: a library's export for reading
(`libraries/{library_id}/export`, its `check` and its `cancel`) and a wall sent
(`walls/{name}/send`). A download (`POST .../media/download`) says so again when its job has
filed the file.

A program that changes what a proof shows (`POST .../proofs` without `png_base64`) leaves its
exported picture as it was, and the list says `picture_behind: true`; its spec names the
change there. Geo Proof draws the picture again when it opens that proof, or at once when it is the
one open, and the flag goes.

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

## Saving a library

`GET /api/cases/{case_id}/libraries` lists every library whole, and each item saves back
unchanged through `PUT …/libraries/{library_id}`: nothing on it is computed on read. Each
carries a `revision`, one more at each save. A `PUT` naming the `revision` it read is refused
with 409 once another save came in between, so a program putting back what it changed
overwrites nothing the analyst arranged since; a `PUT` naming none, as the Notebook's own
saves do, writes over whatever is there. A library is an ordinary entity: one a program made
goes to the Trash through `POST …/entities/delete` like any other.

`GET …/notes/index` gives what a program needs to arrange one: each note's `folder`, its
`created_at` (a note made after the library's own `created_at` and on none of its shelves
waits in To file), `headings` (`[{level, line, text}]`, the first three levels, 120 at most,
`line` counted from 0 as `host.show` takes it), `cites` (the ids of the notes it names) and
`cover` (the case thumbnail its shelf shows, or "").

## Exporting a library

A library (`engine/libraries.py`) exported for reading: a zip of web pages a reader
opens offline from the disk, written into the notes' export folder, a new file each time
(`engine/libraryexport.py`). Both the check and the export are jobs held in memory, one
heavy job at a time: while a road sweep, a skyline rank, a scene measure or another
library job runs, starting one answers 409 naming it, and after a restart a job's id
answers 404. The zip is an export, not case state, and no note records an edition.

| Route | |
|---|---|
| `POST /api/cases/{case_id}/libraries/{library_id}/export/check` | `{edition?, outside, pictures, round_pov?}`: `edition` `internal` or `public` (the library's own when left out), `outside` `text` (the default: notes the library cites stay their words) or `annex` (they are pages of an appendix), `pictures` `screen` (the default, 1600 px at most) or `full` (2400 px). Answers `{id, status: "running", what: "check"}`. |
| `POST /api/cases/{case_id}/libraries/{library_id}/export` | The same and `diagrams`, `{key: svg}` for each fence the check named (200 at most, 24 MB together, a 32 MB body). Answers `{id, status: "running", what: "export"}`. |
| `GET /api/cases/{case_id}/libraries/{library_id}/export/{job_id}` | `{id, what, status, progress: {done, total, stage}, message?}`, `status` `running`, `done`, `failed` or `cancelled`. A check done adds `pages`, `appendix`, `appendix_notes [{note, title}]`, `left_out`, `pictures {count, screen, full}`, `clip_bytes`, `internal`, `pov`, `zip_bytes {screen, full}`, `warnings {total, notes}`, `diagrams [{key, source}]` and `diagrams_more`; an export done adds `file`, `folder`, `path`, `bytes`, `pages`, `appendix`, `left_out`, `edition` and `warnings`. |
| `POST .../export/{job_id}/cancel` | Stops it between two pages and answers its state; a stopped export leaves no file. |

## Geolocating a video

Four routes a program drives to find where a video was filmed. They rank and measure;
none says a place is found, and none returns a probability. A thing absent from the map
(a pole nobody tagged, a house nobody drew) never rules a place out: it is said
`unknown`. Nothing is kept in the case, so none of them puts `changed` on the bus.

The usual chain: sweep a province for road pieces like the scene's, rank the best by the
skyline, measure the scene's things from the video, and hold that layout against the
ground at the best place.

A sweep, a rank and a measure share one gate: while one runs, another answers 409
naming it. A sweep and a rank are jobs held in memory: an app restart loses them, and
their id then answers 404.

### Road sweep

`road-sweep`. Every road OpenStreetMap draws in a large area, cut into pieces 100 m
apart, each read against a scene.

- `POST /api/landmarks/sweep/estimate` and `POST /api/landmarks/sweep` take
  `{area: [[lat, lon], …], scene, limit?: 1..300 (50), download?}`.
- The estimate answers from the disk alone, unless `check: true` asks it to read
  Geofabrik's list and the size of every pack the area may need first. It names the
  packs on the disk (`read` once their road book is made) and those to download
  (`packs_to_download`), what a download would bring (`download_mb`, `hosts`), about how
  long (`seconds`, the reading of packs and things, the chunks and `limit` counted), and
  `refused` with the reason when the sweep cannot run as asked. Once every pack is read,
  the terrain and WorldCover are counted only where the sweep reads them, by the roads.
- `download` says what the sweep may fetch: `false`, nothing; `true`, the terrain,
  WorldCover and Overture but no pack; `{packs: [...]}`, those too and the packs the
  estimate named, the choice made again first and refused if it changed;
  `{max_mb}`, the packs the area needs while they weigh that much at most.
- The packs chosen cover only ground no pack on the disk covers: single countries and
  their regions before an extract spanning several (Alps, DACH), then the deepest first,
  then the smallest, 3 GiB each at most. No choice is made while a size Geofabrik should
  give is missing: the estimate says which (`packs_unknown_size`). A pack is read once
  into a road book under `cache/landmarks/roads/`, inside Landmarks' cache budget, and
  the book goes when its pack is removed or replaced.
- `POST /api/landmarks/sweep` answers `{id, status}`. `GET /api/landmarks/sweep/{id}`
  answers `{id, status, progress, message?}`, `status` being `running`, `done`, `failed`
  or `cancelled`, and once done `candidates`, `ties` and `coverage`. `POST .../{id}/cancel`
  stops it at its next chunk.
- `scene`, every field optional, one at least: `road: {surface: paved|unpaved|any,
  shape: straight|bends|winding|any, length_m: 50..2000 (300)}`, `relief: {kind:
  flat|rolling|hills|mountains|any, on: ridge|slope|valley|any}`, `buildings: {min, max,
  within_m (150)}`, `trees: none|some|dense|any`, `water: {within_m (200)}`,
  `things: [{tag, within_m}]`, a tag as Landmarks names it with a value
  (`man_made=mast`; a key alone, `building=*`, is refused), 10 at most, read under one
  budget for them all.
- A candidate is `{lat, lon, road_bearing_deg, road, score, for, against, unknown,
  road_class, elevation_m?, relief_m?}`, 1 km apart at least. `road` is the piece, 13
  points at most. Places come as Landmarks ranks them: the fewest things against first,
  then the most for; an unknown never lowers a place nor breaks a tie against it. `score`
  says that order: the share of what was asked that fits (a near fit counted half) less
  two for each thing against. `ties` counts the places read that score as well as the
  first: a scene that says little leaves thousands.
- `coverage` names the packs and their date, the km of road inside the area and the
  places read, the packs still lacking, the terrain tiles and WorldCover blocks not on
  the disk, whether Overture was read, each tag's things and whether its reading was
  `cut`, and in `thin` each chunk where data was missing or buildings thinly mapped.

| Asked | Read from | Counts against a place |
|---|---|---|
| surface | the road's `surface` or `tracktype`, else its class | when the map says it |
| shape | the piece's length over its chord, its turns a 100 m | when the map draws it finely |
| relief | Copernicus GLO-30 within 1.5 km: flat < 25 m, rolling < 100, hills < 400 | yes |
| on | the ground within 400 m: ridge in its top quarter, valley in its bottom one, slope between | yes, but flat ground (under 8 m of rise) is unknown |
| trees | ESA WorldCover 2021 within 150 m, at about 37 m (none < 10%, dense ≥ 50%) | yes |
| buildings | OpenStreetMap, then Overture at the best places | only more than `max`; none mapped is unknown |
| water, things | OpenStreetMap | never |

The area is measured as it is swept: a ring crossing itself counts both its lobes. It is
120,000 km² and 700 km across at the most.

Measured on one machine, the downloads done before (a download brings about 1.1 MB a
1,000 km² past the packs): 9,580 km² of Senegalese farmland in 5 s; 9,472 km² of forested
hills by Grenoble (56,600 km of road, 597,000 places) in 6 s, and in 65 s at `limit` 300
with two tags read and 722 Overture tiles counted; 46,500 km² of Mauritanian desert in
7 s; 114,600 km² of Senegal and Gambia (130,200 km of road, 1.36 million places) in 37 s.
The sweep held under 500 MB. Reading a 535 MB pack (Rhône-Alpes) into its road book took
105 s under 450 MB, and three of its tags 16 s under 80 MB.

What it can't tell: roads nobody mapped are not swept; a track drawn with a few nodes
reads straighter than it is; the relief and the trees are read round the piece, not
along the camera's view; a sweep ranks pieces of road, never the eye's height or heading.

### Skyline rank

`skyline-rank`. The places given, ranked by how much of a traced skyline the relief
seen from each explains, as Horizon's Find scores its best places.

- `POST /api/cases/{case_id}/horizon/finds/rank` takes what `.../finds/try` takes, with
  `points: [[lat, lon], …]` (200 at most) in place of `at`, `around_m` (up to 2,000) to
  also try six spots on a ring that far about each, `speed` as a search's, and
  `download`.
- It reads the terrain from the disk, and fetches the tiles it lacks only with
  `download: true`. Without it, a place needing a tile the disk lacks is `unread`, and
  says so. A level finer than the planet's never read is read as absent, as a 404 is.
  `POST .../finds/rank/estimate` says which tiles a rank reads, how many are on the
  disk, what fetching the rest weighs (`download_mb`, `hosts`), the heights it tries and
  about how long it takes.
- A drone's range (`who: {mode: "drone", low, high}`, 1 to 3,000 m over the ground) is
  tried at heights 1.6 times apart at most, three at least and eight at most (`heights`
  in the answer): what the relief shows under the eye goes by the height over the
  distance, so 50 to 80 m changes it as much as 250 to 400 m.
- It runs in at most four processes and half the machine's cores, unless `speed` is
  `fastest`. With a sun said, the places stand within 300 km of each other: the sun is
  read at their middle.
- It answers `{id, status}`. `GET .../finds/rank/{id}` answers as the sweep does, and once
  done `places` best first, each `{lat, lon, index, explained, heading_deg, hfov_deg,
  tilt_deg, roll_deg, height_m, verdict, gap_deg, relief_m, ground_m, moved_m?}`,
  `unread`, each place no eye could be read at with why, and `heights`.
  `POST .../rank/{id}/cancel` stops it between two places.

What it can't tell: `explained` is a share of the trace, not a probability; a skyline's
best is flat, so a spot a few hundred metres off may explain a little more; relief at 30 m
draws no near ridge finely; a flat skyline explains as well anywhere.

### Positions measured from a video

`measure-scene`. `POST /api/cases/{case_id}/inspect/measure-scene` takes `{path, things:
[{name, seen: [{time, u, v}, …]}], lens?: {hfov_deg?, model?: pinhole|fisheye}, mask?:
[[u0, v0, u1, v1], …]}`, `u` and `v` shares of the frame a player shows at `time`. Each
thing is clicked at two moments at least, 12 moments in all. The frames are matched, the camera's motion
solved and adjusted in one bundle adjustment, and the things laid out from above: `x`
to the right, `y` ahead of the camera at its first moment, `z` over the ground, in the
camera's height over the ground at that moment.

It answers `{ok, reason?, things: [{name, x, y, z, spread, parallax_deg, click_px}],
plane, reprojection_px, parallax_deg, lens_used, cameras, moments, points, stable_share,
by_lens?, warnings}`. `spread` is one standard deviation in that unit. With no model
said, both are tried and both given in `by_lens`, a warning saying when they disagree or
place different moments or things; with no width said, it is fitted. Text burnt into
the picture is left out, and the `mask` boxes are never read. Moments are read between
two named ones that share too few points. It runs while the request waits, seconds to
about 20 with neither the lens nor its width said, and answers 409 while another heavy
job runs.

`ok: false` says why: too few points matching, a camera that only turned or barely moved,
a flat ground seen from two moments (two motions fit it), an answer that does not
reproject, or one that moves, or loses a moment or a thing, when half the points are
left out. A frame ffmpeg cannot read or one that takes too long answers 422.

What it can't tell: where the scene is, its scale, or which way north lies; a thing
seen from close moments has a long spread along the view; a lens not said is weakly told.

### Held-out check in metres

`fit-check`. `POST /api/geo/fit-check` takes `{pairs: [{name, scene: [x, y], ground: [lat,
lon], use?: fit|check}], mirror?}`, 60 pairs at most. The scene's turn, scale and place are
fitted on the `fit` pairs and the `check` ones predicted. With no `use` said each pair is
held out in turn, and the side of the layout standing farthest from the rest as a group
(`side`).

It answers `{ok, reason?, held_out, fit: {scale, turn_deg, mirrored, residuals: [{name,
m}]}, checked: [{name, m, predicted}], median_m, worst_m, side?, swaps: [{a, b, median_m,
worst_m}], warnings}`. `swaps` runs the same test with two ground points exchanged, best
first: a pairing that carries the place gets far worse exchanged. `turn_deg` is the
bearing the scene's `y` runs along. `mirror` tries the scene flipped left to right too.
Three fit pairs and one to check at least, not all on one line, within 50 km of each other.

What it can't tell: with three or four pairs a wrong place can predict well; the
warnings say when the misses are large beside the gap between neighbouring things, or
when exchanging two things does as well.

## Cases saved online

Sending a case away, and bringing one back, is the analyst's own press in Azimut. A program is
refused with 403 whatever it asks: saving, sharing a case, bringing in what another person saved, looking in a
place, listing, opening or following a case's saves, the password, and every route under
`/api/saves/places`, `/place`, `/preferences` and `/github/`, reading included, since a drive's folder can carry the account's address. A plugin's panel is a
program here too.

It may read where a case stands: `GET /api/cases/{case_id}/online` answers what is left to save, the
last save, and the place by its kind and its service alone (*Google Drive*, *GitHub*, *a folder*), and
for a program never reaches the network nor says what went wrong with the place.
It may stop a run (`POST .../online/cancel`).

Another person's work can change any part of a case at once, and a write sent while it comes in waits
for it, a few seconds at most as a rule. `changed` is published when it is in,
and a record both had changed takes a `revision` past the two, so a program that read before it
gets the usual 409 and reads again. A note's text has no `revision`: read it again after `changed`
before writing it whole.

## Dated ties

`dated-ties`. A claim may state one tie between two of the case's entities, from a day on:
who a unit answers to, who led it, where it was based, what it was called. A wall reads any
day from these, and the later answer replaces the earlier one.

`GET /api/cases/statement-types` lists what can be stated: `{states, name, label, hint, about,
target, to, one, none, link, subject, both, words, kinds, stopped, moment}`. `about` and `to`
are the types each end may be, `target` the field the other end goes in (`joins`, `at` or
`value`). `one` means a thing has one answer at a time (`part-of`, `led-by`, `based-at`,
`named`, `ended`). All of those but `named` may leave the other end out, which states `none`:
"has no known leader". `link` is the undated tie saying the same, and `both` a tie read alike
from either end. `words` takes a few words on what the tie is ("accountant", "60 %"), `kinds`
only the ones listed, `stopped` can say the day it stopped, and `moment` is a sighting
(`seen-at`), which holds on its own day alone. `inverse_label` is how the tie reads from its
other end, where no `link` says it.

- `POST /api/cases/{case_id}/timeline/claims` and `PATCH .../timeline/claims/{claim_id}` take
  `states`, `joins` (one entity id), `value` and, on a `POST`, `status`: `confirmed`, or
  `suggested` for a proposal the analyst keeps or drops. The place of a `based-at` or a
  `seen-at` goes in `at`. `ended` takes in `joins` what the unit was merged into, or nothing,
  and `condition` `destroyed` alone. What does not fit answers 400 with a sentence. A claim
  without `states` is what it always was.
- `value` is the new name of a `named`, the words of a tie that takes some, and for a
  `based-at` `home` or `work` of a person, `site` of an organization, or nothing for the base.
  Each is an answer of its own: a new workplace leaves the home where it was.
- `ends` true says `when` is the day the tie stopped, when nobody says when it began.
- `statement` may be left out of a claim that `states` something: the sentence is written from
  its fields, and follows a name corrected later.
- The ends of such a claim change through that `PATCH` alone: adding, retyping or deleting one
  of its connectors by `/links` answers 400, and so does an `entities` `POST` of a claim whose
  tie needs an end.
- `POST /api/cases/{case_id}/links` files the undated ties, with two optional fields: `status`,
  as above, and `nature`, the same words as `value`, on `leads`, `member-of`, `partner-of`,
  `associated-with`, `owns`, `uses` and `based-at`.
  Two entities hold one tie of a type. Proposing it again leaves a confirmed one as it is,
  its words included, so read `nature` and `provenance.status` in the answer. Stating it
  confirmed in other words answers 400 with the ones it has: change them with a `PATCH`, or
  file the second as a dated claim.
  `leads`, `based-at`, `parent-of`, `partner-of` and `uses` are ties of their own. A
  `parent-of` that would make somebody their own ancestor is refused, dated ones counted.
- A `PATCH` of a confirmed link, claim or entity with `status: "suggested"` beside another
  field answers 400: file the proposal as a new record. `suggested` alone puts it back to
  waiting.
- Deleting either end of a dated tie deletes its claim too, listed in the delete's preview.

## Who a proof shows

`proof-seen`. A proof names who and what is seen in it, and files the case's ties from that.

- `POST /api/cases/{case_id}/proofs` takes `seen` in its `spec`: the whole list, up to 60 rows
  `{key, entity, of?, model?, count?, condition?, same?}`. `key` is the program's own name for
  the row, kept from one save to the next. `entity` is a person, a unit, a vehicle or a model
  of equipment, tied to the proof by `mentions`. `of` is whose it is and `condition`
  `destroyed`, `damaged` or `abandoned`: a model with either is filed as a dated claim taking
  the proof's date and citing it. A row left out is taken back with what it filed, and a `spec`
  without `seen` changes none of it, so read the list, change it, save it whole.
- The answer's `seen` is `{rows, filed, dated, trashed}`: the rows as the case has them, and how
  many claims were filed, given the proof's new date or sent to the Trash.
- `GET .../losses-near?unit=&model=&when=&proof=` lists what the unit already lost of that model
  within a week of the day, `proof` leaving out the one being saved. A row whose `same` names one
  of these claims cites the proof there and counts nothing twice.
- `GET .../entities/{entity_id}/proofs` lists the proofs somebody or something is seen in, the
  last first, with their day and place.

## Walls

`walls`. A wall lays out people, units and families of the case and reads them at a day. Its
file holds the layout alone: every tie on it is one of the case's, so a program that files a
tie or a dated claim changes every wall showing its ends.

| Route | |
|---|---|
| `GET /api/cases/{case_id}/walls` | The walls, the last changed first: `{name, title, view, cards, units, family, updated_at, revision, thumb}`, `cards`, `units` and `family` counts. |
| `GET .../walls/{name}` | `{name, title, revision, updated_at, spec, thumb}`. `spec` is the layout: `view` (`people`, `orbat` or `family`), `day` (null follows today), the `people`'s `cards` `{entity id: {x, y, auto}}`, `groups`, `free` notes (a `theory` may say its `state`: `open`, `leading` or `dropped`) and `lines`, the `orbat`'s `roots`, `sides`, `loose`, `order` and `notes` `[{id, text, on}]`, `on` the unit or the force one is about, null for nobody, and the `family`'s `roots` and `notes`, the same with `x` and `y` from the card of who one is about. A card and a free note may have no place, `x` and `y` null: they are laid out by their ties, around the rest, when the wall is next on screen, each of the `groups` in a frame of its own. A program has a wall laid out again by taking the places off its `auto` cards; a card that is not `auto` was placed by hand. With no `roots`, an order of battle and a family tree are read from the cards. |
| `POST .../walls` | `{title, spec, name?, revision?}`: a new wall, or the one named. A `revision` other than the current answers 409, so read, change, save. A new wall needs no more than `{"view": "orbat", "people": {"cards": {entity id: {}}}}`. A wall on screen takes what a program saves at once. A field of `spec` the server does not know is left out; a list past its bound answers 422. |
| `POST .../walls/{name}/duplicate`, `DELETE .../walls/{name}` | Same cards, its own layout; the wall to the Trash, its people and units staying. |
| `POST .../walls/scene` | `{members, roots, family}`, entity ids: everything a wall shows of them with no day applied, `{entities, links, statements, sources, outside, beyond, moved, truncated}`. `roots` brings every unit under those named, `family` the relatives, `outside` counts what each is tied to beyond the answer. `beyond` is `{entities, links, statements, sources}`: what the case says of these with things that are not among them, one step out and under the same bound of 3,000, so that a unit somebody else leads since is not read as still led by the first. An entity there has `proofs` null; a tie or a statement has `after`, how many of `links` or `statements` come before it, since the last filed of two as good is the one that holds; and a statement of the answer that contradicts one of these is given again there, naming it, with no `after`. Who else is at a place, or has a model, is there only for one named in `members`. The wall draws, sends and pictures none of it. A statement is in `statements` when what it is `about` and its other end are both in the answer: `at` is that end only for `based-at` and `seen-at`, and for any other, a wedding say, it is where it happened, an id that `entities` may not hold. A statement's `when` is `{raw, start, end, approx}`, `start` null for a tie known by the day it stopped, the hour of a sighting staying in `raw`; `when_zone` names the clock that hour was stated on. It reads, and works with no wall saved. |
| `POST .../walls/hide` | `{words, cards, names, homes}`: for a picture that hides the `names` of people with their accounts, phones, emails and plates, the `homes` they live in, or both. Answers the `words` it writes, what is hidden covered by `•••` under every name and writing the case has for it, and among its `cards`, entity ids, the `places` and `photos` to leave out, the `ties` that say somebody lives there, and the places that are `shared` with a unit or a workplace and stay. A sent wall is told by the same reading. It writes nothing. |
| `GET .../walls/around/{entity_id}` | What one entity is tied to, by name. |

### Sending and bringing in

A wall leaves as a file and a file is compared with the case before any of it enters.

| Route | |
|---|---|
| `POST .../walls/{name}/send/preview` | `{format, version?, keep}`: `format` `wall` (an `.azimut-wall`), `units` or `ties` (CSV), `gedcom` (`version` `5.5.1` or `7.0`) or `ftm`; `keep` `{identifiers, homes, notes, births, witnesses, sources}`, true for what stays in the case, all but `sources` unless told otherwise. Answers what the file would hold, how much is kept back in `left`, and in `ended` how many answers it gives an end to because the case knows a newer one the file does not hold. `heard` is whether the case cites somebody: `witnesses` keeps the name of anybody it cites out of the file, whether or not what they told is in it. It writes nothing. |
| `POST .../walls/{name}/send` | The same with `sender` and `word`: writes the file where views are exported, and answers `{file, path, bytes}`. |
| `POST .../walls/bring/plan` | A multipart `file` (`.azimut-wall`, CSV, TSV, XLSX, GEDCOM, FollowTheMoney or a list, told by what it holds) and `asked`, JSON: `matches` `{their id: case id, or null for a new one}`, `sender`, and for a table `kind`, `roles`, `encoding`, `tab` and `day_first`. Answers `lines`, each `new`, `same` or `clash` with both sides, a `digest`, and for a table how it was read: `day_first` there is null, or how 03/04 was read where no date of the column says it. What a file rules out clashes only with the same tie held by the case. A field that differs, a birth for one, takes `mine` or `theirs`, and the other goes to the entity's note. |
| `POST .../walls/bring` | The same with that `digest` and `choices` `{line id: add, leave, mine, theirs or both}`. A `clash` or an `unsure` match left open answers 422, a case that changed since 409. Everything enters in one go, citing the file as its source, and the answer's `receipt` is what `walls/bring/undo` takes back. |

`identifiers` are phones, e-mails, accounts, plates and their like, `homes` the places somebody
lives with who was seen there. What would give one away stays too, whole: a quote, a note, a
name, a source's title or address, a photo. `witnesses` are the people a statement `cites`: each
is “Witness 1” and so on in the file, and no quote names them. `notes` covers the notes and lines
drawn on the wall and the names of its groups.

A list is JSON that starts with its format: `{"format": "azimut-list", "lines": [{"label",
"type", "attrs", "under"}]}`, `under` the place in it of the line this one stands under, or null.
A unit is part of the nearest unit above it and a person belongs to it. With `"family": true`, a
person under a person is their child; without it, nothing is said of the two.

A program proposes and the analyst decides: which side of a `clash` is right, and whether two
people are one, are theirs to answer.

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
| `id` | 2 to 40 lowercase letters, digits or dashes, starting with a letter, and no name Windows reserves (`con`, `nul`, `com1`…). The folder is named after it. |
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
| `host.case_dir(case_id)` | `<case>/azimut/.plugins/<id>/`, created on first ask and hidden as the case's other dot-folders: the plugin's scripts, outputs and memory of that case. It goes with the case when the case is deleted, and stays when its entities are deleted or its Trash emptied; a scratch case holding one is never cleared away. No bundle or export carries it, since it may hold scripts. `ValueError` for a case that is not there, or a folder a link would take out of the case. |
| `host.on_stop(fn)` | `fn()` runs each time the plugin stops: switched off, removed, replaced, left out of a workspace opened since, refused for a file changed, and when Azimut quits. The place to end the processes and threads it started, and the streams it holds open. On a Ctrl-C and on Install and restart it runs before Azimut waits for open responses, so a feed it ends there lets Azimut stop; the stops get 5 s, then Azimut stops without them. It may run more than once in a run, since a plugin switched on again is not registered again: start lazily, stop here. An error it raises is logged. |
| `host.on_status(fn)` | `fn()` answers one line of 200 characters at most, shown under the plugin's name in Settings › Plugins while it is loaded: its licence and the days left on it, say. `None` shows nothing. Asked each time the plugins are listed, so it answers from what it holds; an error it raises is logged and shows nothing. |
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
| `host.map.capture(view, {before})` | Files a 3D view in the open case, as Satellite's Capture does over the relief: `{lat, lon, zoom, bearing, pitch, provider?, width?, height?, caseId?}`, `pitch` 1 to 85 and `bearing` as `map.show` takes it. It opens Satellite, switches its relief on, sets the camera there in one jump, waits for the map to load and files the imagery on its relief alone, framed on the middle (1200 × 675 or as much as the map shows). Answers a promise of `{filed: true, path, entity, reused}` or `{filed: false, reason}`, and never throws. Nothing is filed when another case is open than `caseId`, under a dialog of the analyst's, once the map is moved, whoever moved it, or where the relief hides the point. Over a slope the camera may lean less than asked: the capture records the tilt it was drawn at. `before`, optional, is asked once the picture is drawn, just before it is filed: anything but `true`, or a promise of it, within 10 seconds, files nothing. A plugin that may have given up by then says so there. |
| `host.anchors()` | `[{anchor, tool, label}]`: the controls the guide names on each tool, by their `data-guide`, `tool` null for those every tool shows (the top bar, the rail) and `settings` for a section of Settings. |
| `host.spotlight({anchor, text})` | Opens the anchor's tool, as `go` does, then rings the control with `text` beside it, as the guide's "Show me in the app" does. Answers a promise of `{shown, reason?}` once the control is lit or given up on (3 s). The ring goes at a press, at Escape or after 8 s; `host.spotlight(null)` puts it out. An anchor the list does not name is looked for on the screen as it is. |
| `host.toast(text, kind)` | `kind` is `info` (the default), `ok`, `warn` or `danger`. |
| `host.id`, `host.apiVersion` | |

`show`, `map.mark`, `map.unmark`, `map.capture`, `anchors`, `spotlight` and the `user`
event are optional in API 1: a plugin checks that one is there before it calls it
(`typeof host.show === 'function'`), and tries `host.on('user', fn)` in a `try`. Once the
plugin is switched off, `show` and `spotlight` answer `{shown: false, reason}`,
`map.capture` answers `{filed: false, reason}` and `map.mark` answers `false`. A write sent through `host.api` carries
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
| `{view: 'note', note, line?, read?}` | A note of the Notebook, by its `id` (`GET …/notes/index` lists them; `case` for the case notes), at a `line` counted from 0: read as its page with `read: true`, to write in with `read: false`, the way the Notebook is set with neither. |
| `{view: 'library', library}` | The Notebook read on a library's cover, by its `id` (`GET …/libraries` lists them), or `folders`, the one the case's folders make. |
| `{view: 'wall', name}` | A wall of the case, by its `name` (`GET …/walls` lists them), opened in Wall. |

### Beside a web page

The browser extension's side panel shows the case note beside any web page. A plugin whose
module also exports `mountPanel(host)` has a tab there, next to the note's: it is called the
first time the tab is shown, and `unmountPanel(host)`, if there is one, when it did not start and
is tried again. Closing the panel ends its page, as closing a tab does, and calls nothing.
`panelIcon`, a string of SVG, is the tab's mark. The panel is a page of its own, apart from the
app's tab, so nothing is shared between `mount` and `mountPanel` but the plugin's routes.
Its `host` (`frontend/src/lib/plugins/beside.svelte.js`) is frozen, and smaller:

| | |
|---|---|
| `host.place` | `'panel'`. The app's host has none. |
| `host.root` | An element that fills the panel under the tabs. |
| `host.id`, `host.apiVersion`, `host.api`, `host.toast` | As in the app. |
| `host.context()`, `host.on(event, fn)` | The case, `workspace`, `tool` and `mapView` null. Only `'case'` ever comes. |
| `host.page.read()` | The tab in front: `{access, url, title, selection, post, map, place}`. `access` is `open`, `closed` (the extension is not allowed on pages) or `none` (no web page). `post` is true on a social network's post, `map` on a map site, whose `place` is `{site, label, lat, lon, zoom, bearing}`, read from the address alone (`GET /api/satellite/link`), or null. |
| `host.page.allow()` | Has the browser ask its one permission, then answers as `read` does. Called inside a press. |
| `host.page.capture()` | Has the analyst draw an area over the map in front, and files it in the case: `{filed: true, entityId, path, title, url}` or `{filed: false, reason}`, `reason` being `cancelled` when the analyst called it off. Map sites only, as every capture. |
| `host.open(target)` | Opens Azimut in a tab on what `host.show` takes. Called inside a press; `false` when the browser refused the tab. |

The title and the selected words are the page's own, so a plugin that hands them to a model
says so there. Read the page on a press, or when the panel takes the focus while the plugin's own
tab shows: the analyst sees no sign of it otherwise.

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
| `GET /api/plugins` | `{api_versions, plugins}`; each plugin `{id, name, version, api, description, source, enabled, loaded, error, restart, status, ui}`. `source` is `folder` or `pip`; `error` says why it is not loaded, a signature refused among them; `restart` that it was replaced after its Python ran and loads at the next start; `status` the line it says of itself (`host.on_status`) while it is loaded, else null; `ui` is its module's address while it is loaded, else null. |
| `POST /api/plugins/install` | Multipart: `file` (a signed plugin's zip, 50 MB at most), `replace` and `enable` (`true` or `false`, both false by default). Answers the list and `installed`, the id. 409 when that id is installed and `replace` is false, 413 past the size, 422 for anything else refused, an unsigned plugin among them. |
| `POST /api/plugins/{id}/download` | Fetches a plugin the project publishes (`scout`, the only one) from osintmethat.com, checks it as `install` does, installs it over the copy there and switches it on. Answers as `install`. 404 for any other id, 409 where the full Scout is installed, which the download would replace with the public one, 502 when the site cannot be read, 422 for a zip refused. |
| `POST /api/plugins/{id}/enable`, `.../disable` | Loads or stops it at once, and answers the list. Enabling one whose manifest, API or signature is refused answers 422; one whose import or `register` raises is switched on and listed with the error. |
| `DELETE /api/plugins/{id}` | Deletes a folder plugin and switches it off; its data folder stays. One installed with pip answers 422. |
| `GET /plugins/{id}/{version}/{path}` | A file of a loaded plugin's folder as it was signed, under the version loaded, `Cache-Control: no-cache`, its type from its extension, and its signed SHA-256 as its `ETag`: `If-None-Match` with it answers 304 while the file is unchanged. Another version, hidden files, files its signature does not list and anything outside the folder answer 404, and a file changed since signing stops the plugin. |

A plugin's own routes take any path under `/api/plugins/<id>/` but a `POST` to
`enable`, `disable` or `download`, which Azimut answers. A zip holds the plugin's folder, or its files with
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
