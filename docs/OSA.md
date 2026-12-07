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
| `proof.media` | kept with the file's Inspect work when the package carries it, decoded only as PNG, JPEG, WebP, GIF or AVIF, shown full size in the scene's pill; one only linked is fetched there on a press, kept only when its bytes match its `sha256`. Behind one more press when a cited source is `graphic`, or none says it is not |
| `title` | the label of a scene it made |
| `proof.text`, `time[]`, `authors`, `origin`, confidences | shown in the pill's **Their geolocation**; never a claim, a date or a proof note |
| everything else, prefixed fields included | kept on the scene word for word with the sources the event cites |

A place its own authors marked `refuted` comes unticked and its lead says "ruled out". An
event whose scene the analyst deleted comes unticked too, saying "You deleted it". Each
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
`{event, outcome: "new"|"added"|"update", video, scene, leads: [{n, role, label?}]}`; an
event that cannot land is in `left` with its `reason` and the `links` its footage has, and
an id the import does not hold is there too, its reason "Not in this import".
Sending the same event id again updates it.
