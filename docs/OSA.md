# OSA

[OSA](https://github.com/open-geolocation/osa), the Open Standard for Analysts, is the
JSON format geolocation tools exchange cases, events and sources in. Azimut writes
**OSA 0.5.0**: a proof is an event, the files it rests on are its sources, and the case
is the case. Code: `engine/osa.py` (the mapping), `api/osa.py` (the routes),
`components/OsaExport.svelte` (the dialog). Tests: `tests/test_osa_export.py` checks
every export against the 0.5.0 schemas vendored in `tests/fixtures/osa-0.5.0/`.

## Where

| From | Exports |
|---|---|
| Geo Proof › ⋯ › **Export OSA…** | the saved proof, as one event and its sources |
| Case menu › **Export OSA…** (beside Export this case…) | the whole case |

Each saves `<name>.osa.json`. **With files** saves `<name>.osa.zip` instead, holding the
files the document names. An export is signed: by Settings › Publishing › On proofs ›
Your account handle, which the dialog names when it is empty.

## Routes

| Route | Query | Answers |
|---|---|---|
| `GET /api/cases/{case_id}/osa` | `proof` (one proof's name, the whole case without it), `author` (signs in place of the handle) | the document, `application/vnd.osa+json` |
| `GET /api/cases/{case_id}/osa/package` | the same | `application/zip`, streamed |
| `HEAD /api/cases/{case_id}/osa/package` | the same | what GET would, refusals included, reading no source file and sending none: the dialog asks it before the browser downloads |

Each names its file in `Content-Disposition`. A case export that left proofs out says how
many in `X-Azimut-Left-Out`, which the dialog shows. The first GET that succeeds writes
the case's OSA id (`osa_id`, below) into its manifest and its database; a refused one
writes nothing, and nor does a HEAD.

| Refusal | Status |
|---|---|
| No `author` and no handle | 422, "An OSA export needs an author: set Your account handle in Settings › Publishing › On proofs." |
| No proof by that name | 404 |
| The proof states no checked point | 422 |
| The proof rests on no file of the case | 422 |
| No proof of the case can be an event | 422 |
| The package past 4 GB or 2,000 files | 413, before a byte is sent |

## The case

| OSA | Azimut |
|---|---|
| `cases[0].id` | the case's OSA id (below) |
| `title` | the case's name |
| `events[]`, `sources[]` | every event and source of the document, by id |
| `authors` | `[{name}]`: the `author` asked for, else the handle, with Settings › Publishing › In reports › Website as its `url` |
| `created_at` | the manifest's `created_at` |
| `updated_at` | the latest of the case's last graph write, the manifest's `updated_at` and `created_at` |
| `origin` | `{tool: "azimut"}` |

A single proof's document has no `cases[]`: it is a standalone event.

## A proof as an event

| OSA | Azimut |
|---|---|
| `id` | computed from the proof's entity (below) |
| `title` | the proof's name; for one the app named, where it stands (region and country, else its coordinates) |
| `location.lat`, `lng` | the proof's **first point**, the conclusion (`satellite.proof_points`, ONTOLOGY "Where a geolocation becomes a point"). A point nobody checked (`proposed`) is no conclusion and stays out |
| `location.radius_m`, `footprint` | that place's precision fields (ONTOLOGY "How precise a place is") |
| `location.confidence` | never: a proof has none, and absent means not assessed |
| `time[]` | the date the proof states (`when`, Details winning over the spec), see below |
| `sources[]` | every source below, by id, the main footage first, with no role: a proof states none |
| `authors` | the signature |
| `updated_at` | the latest of the proof spec's `updated_at`, the proof's filing time and the case's last graph write. Details edits the date and the description, and a place's precision is edited on the place, none of which moves the spec, so every event of a case moves with the case's last change |
| `proof.text` | the proof's description (its notes in Details) |
| `proof.media[]` | the rendered proof picture: `sha256`, `image/png`, its imagery credits as `credit` |
| `proof.points[]` | the POV point, `role: camera`, `source` the footage it was filmed from |
| `azimut:points` | points 2 to N, peers of the conclusion: `{lat, lng, label?, pov?}`. Never `landmark` or `candidate`. A POV point with no footage to name as its `source` stays here with `pov: true` |
| `origin` | `{tool: "azimut"}` |

A proof with no checked point, or resting on no file the case holds, cannot be an event
and stays out of a case export.

### The date

The date is **observed** in the proof's main footage: the video it is about (★) when it
rests on one, else the first file it rests on that is not a capture. With no footage it
is the default role, `occurred`.

| Stated | Written |
|---|---|
| a day, a month, a year, a qualifier, a date interval | as it is: OSA reads a date in the local time of the place |
| an instant with `Z` or an offset | as it is |
| a wall-clock instant | with the offset its zone had that day, `2026-03-14T08:30:00+02:00` |

The zone it was read in (the analyst's pick, else the point's) goes in `azimut:zone`.

## Sources

The proof's material along its derivation closure: each file nothing collected stands
behind (the video a frame was cut from, the photos a collage was made of), and each
capture. The frames, crops and collages the analyst made are not sources.

| OSA | Azimut |
|---|---|
| `id` | computed from the file's entity |
| `links[0].url` | the file's source address, its scheme lowercased and any user name or password taken out |
| `links[0].posted_at` | the downloader's upload day |
| `links[0].archive` | the archived copy kept on the file, else on the bookmark of that page: `url`, `provider` (`wayback`, `archive_today`, `ghostarchive`, `other`), `archived_at` |
| `media.sha256`, `mime` | the file's digest and type |
| `media.filename` | the name it was imported with, else its name in the case |
| `media.credit` | a capture's credit, as burned in |
| `capture_device` | `satellite` only for a capture taken from orbit: Sentinel-2 and its variants, the Sentinel-1 radar layer, EOX's Sentinel-2 cloudless. Esri, Wayback, Mapbox and Google are mosaics that turn aerial at high zoom, and a map site's screenshot is whatever the site drew, so those say nothing, which OSA reads as unknown |
| `publisher` | the downloader's uploader as `name`, its extractor as `platform` |
| `title` | the file's name in the case |
| `origin` | `{tool: "azimut"}` |

Each event cites them by id. The footage carries `azimut:moments`, `[{start, end}]` in
seconds (`end` null for an instant), when the proof states moments in it; a proof about
the whole video states none.

Each cited video carries `azimut:frames`, `[1.2, 8.65]`: the seconds of the frames the
proof shows that were cut from it or from a video made from it, ascending, once each, to
the millisecond. They are the frames Inspect cut and the pieces a collage laid at an
instant, wherever the derivation reached them, a capture made over a frame included. A
frame of an enhanced copy or of a clip cut from the video is stated on each of them on its
own clock: at 2 s on a clip that starts at 1 s, and at 3 s on the video. Moments are the
passage the proof is about, and an import lands a scene there; frames only say where to
look in the video, so they stay a separate list. A video the proof shows no frame of
states none.

## Ids

OSA's computed ids, `uuid5(OSA_IDS, "azimut:<kind>:<native id>")` with `OSA_IDS =
1d13e93c-12c1-5109-b2bf-0123761aa18f`:

| Record | Native id | Id |
|---|---|---|
| case | its OSA id | kept as it is, a UUID already |
| event | `<case OSA id>/<proof entity id>` | computed, kind `event` |
| source | `<case OSA id>/<file entity id>` | computed, kind `source` |

The case's OSA id is a random UUID minted on its first export and kept in its manifest
(`case.json`, `osa_id`): the case id is its folder name, which a move changes. Entity ids
survive renaming the proof or the file. A bundle carries the manifest, so a case moved to
another machine exports under the same ids, and the Doctor's Restore manifest keeps the id,
which the database holds too. When one copy lacks it, the next GET that succeeds writes it back there; a refused export and a HEAD write nothing. **Copies share ids**: a bundle imported twice, or by a
colleague, exports the same case, event and source ids as the case it came from.

## The package

`document.osa.json` and each file it names that the case holds, at
`files/<sha256>.<ext>`: every source's file and every proof picture, one per digest. Each
file is hashed as it goes; one whose bytes no longer match its digest is left out, its
digest staying in the document, as OSA allows.

## Left out

Case notes (the Notebook), layout, marks, the claims graph, folders and links between
subjects: OSA has no field for them. Where a proof was published or imported from (`posted_url`,
`published_url`) waits for OSA's deferred `published[]`. Azimut never writes `confidence`, `graphic`, `license`, a source `role`,
`topics` or `tags`: nobody stated them.

`extensions[]` is not written: the `azimut:` fields above have no published schema yet
for it to list.

## Import

Azimut reads OSA 0.5 and 0.6 documents (a newer 0.x is read too, and says so). Every
event lands as **leads to check** on a scene of the file that is its footage, never as a
proof: the analyst geolocates the scene, takes a lead as the proof's point in Geo Proof,
or abandons it. Code: `engine/osaimport.py`, `api/osaimports.py`.

**Where it starts.** Media › Import, or a drop on Media, of a file named `*.osa.json` or
`*.osa.zip` opens **Import geolocations** instead of filing it. An agent sends one event
as a JSON document over the local API (below).

**The footage** is what the event says was filmed: the source its `azimut:moments` are
on, else the one an `observed` time names, else the one its camera point stands for; only
without any of those, the sources it cites in role order (`direct`, not assessed,
`indirect`, `context`). A source with `capture_device: "satellite"` is never footage.
Among those, the first Azimut holds:

| Case | Found by | The preview says |
|---|---|---|
| In the case | a media file whose SHA-256 is the source's `sha256` or `original_sha256`, else one downloaded from one of its `links` | In the case |
| In the package | `files/<sha256>[.ext]`, unpacked at the commit, its digest checked and its first bytes screened | In the file |
| Linked | `media.url`, then `links[].url`, each on the internet, never this machine or its network | Linked, with **Download** (a press; Download linked fetches each footage once) |
| Unreachable | nothing of the above | No footage, with **Attach…**; left out until a file is attached |

**Where the lead goes**, by the rules Media's *Mark to geolocate* follows: the scene at
the event's moments (`azimut:moments` on its citation of that source,
`[{"start": s, "end": s|null}]` in seconds; else the whole clip, and a picture is always
whole), a live scene about the whole video when the event names a time, or a new scene
named after the event. An abandoned or proved scene is left alone, and so is the whole
of a video already cut into passages.

| OSA | In Azimut |
|---|---|
| `location` | lead 1, role `location`, with `radius_m` |
| `proof.points` | one lead each, role `camera`, `landmark` or `candidate`, with its `label`, found again by `role:name`, or `role#rank` among the unnamed, matched by exact place first; 50 leads a scene at most |
| `azimut:points` (on the event) | the one with `pov: true` a `camera` lead, the others `location` leads, the further places a proof concludes on |
| `proof.media` | kept with the file's Inspect work when the package carries it, decoded only as PNG, JPEG, WebP, GIF or AVIF, shown in the scene's pill and beside its leads in Geo Proof's point map, full size on a press; one only linked is fetched there on a press, kept only when its bytes match its `sha256`. Behind one more press when a cited source is `graphic`; one that does not say shows, since the pictures are how their answer is checked |
| `azimut:frames` (on the footage's citation) | the seconds of the video whose frames their proof shows, on the scene's card as `frames` and the first as the landing's `at`. Where to look, never a cut: the scene lands by its moments. None on a picture |
| `title` | the label of a scene it made |
| `proof.text`, `time[]`, `authors`, `origin`, confidences | shown in the pill's **Their geolocation**; never a claim, a date or a proof note |
| everything else, prefixed fields included | kept on the scene word for word with the sources the event cites |

A place its own authors marked `refuted` comes unticked and its lead says "ruled out". An
event whose scene the analyst deleted, in Inspect or with its proof, comes unticked too,
saying "You deleted it"; clearing a file's whole work starts it over. One of
the case's own proofs, its export brought back (its id is computed from the case's OSA
id, so a case that never exported has none), is outcome `own`, not ready, saying "Already
a proof in this case", and lands nothing; another case's export lands as leads. Each
event lands whole or not at all, and a document that cannot be read is refused with a
sentence, leaving nothing staged. Nothing reaches the network but the analyst's Download
and picture presses.

**Importing again** finds each event by its id wherever it landed. An event that says
nothing new is left alone, whatever its `updated_at`; a changed one moves the leads the
analyst did not move, adds its new points, brings back a deleted lead only when its point
changed, and renames or retimes a scene it made only while the analyst kept its name and
moments. A proved or abandoned scene, and
a copy older than the one imported (`updated_at`), are left as they are.

**The routes**, under `/api/cases/{case_id}`:

| Route | Body | Answer |
|---|---|---|
| `POST /osa-imports` | the OSA document as `application/json` (or any `+json` type), or a form whose `file` is a `.osa.json` or `.osa.zip` | `{token, preview}`; nothing enters the case |
| `GET /osa-imports/{token}` | | `preview` |
| `POST /osa-imports/{token}/fetch` | `{source, url, index?}`, `url` one the source states | `{job_id}`, whose result is `{staged, preview}` |
| `POST /osa-imports/{token}/attach` | a form with `file` and `source` | `{staged, preview}` |
| `POST /osa-imports/{token}/commit` | `{events: [ids]}` | `{landed: [...], left: [...]}`; the staging goes |
| `DELETE /osa-imports/{token}` | | `{discarded: true}` |
| `POST /scenes/{draft}/osa-pictures` | `{video, event, at}` | the scene's imported geolocations, the picture kept |

**An agent's single event** takes the same road with no download: it sends a document
holding the event and the sources it cites, naming the footage by the case file's
SHA-256, then commits that event's id. `landed[0]` is
`{event, outcome: "new"|"added"|"update", video, scene, at?, leads: [{n, role, label?}]}`,
`at` the first second of `video` whose frame their proof shows (`azimut:frames`); an
event that cannot land is in `left` with its `reason` and the `links` its footage has, and
an id the import does not hold is there too, its reason "Not in this import".
Sending the same event id again updates it.
