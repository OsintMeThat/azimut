# Azimut product overview

Status: **spec v0.3** (2026-09-13). Read in order: Done → Roadmap → Loose ideas.
Implementation detail belongs in code and tests; see
[IMAGERY_PROVIDERS.md](IMAGERY_PROVIDERS.md), [UI.md](UI.md),
[ONTOLOGY.md](ONTOLOGY.md),
[STORAGE_AND_PERFORMANCE.md](STORAGE_AND_PERFORMANCE.md) and, for a program
driving Azimut over its API, [PROGRAMS.md](PROGRAMS.md).

---

## 1. Product

Azimut is a local OSINT workspace. It keeps source media, geolocation work,
proofs, notes and exports in one portable case folder.

## 2. Principles

1. **Local-first.** No account, no telemetry, and no upload but the analyst's own
   press. Network access follows a network-dependent action, except for the optional
   startup version check (GitHub releases, PyPI for the downloaders).
2. **Portable cases.** Files hold media, notes and proofs; per-case SQLite holds
   the graph. A closed case folder is complete and can be copied as-is.
3. **Focused tools.** One tab performs one task and also works in a promotable
   scratch case.
4. **Orchestration.** Specialized services stay external; selected results enter
   the case with provenance.
5. **Analyst control.** Tools may suggest entities or links, but only an analyst
   action confirms them.
6. **Auditable output.** Artifacts record how they were produced and label hints.
7. **Free core.** Local computation and keyless services cover core workflows;
   user-supplied keys add optional providers.
8. **English interface.**

Key constraints:

- **Legal-only imagery.** Built-in providers are Esri, OSM, OpenTopoMap and
  Sentinel-2. Keyed providers need the user's own key.
  Unofficial key-less endpoints of keyed services (`mt1.google.com`) are never
  shipped. Custom XYZ templates stay supported.
- **Two-way delete/edit sync.** An artifact and its sidebar entity are one thing;
  deleting either removes the other. One capture ⇄ one `capture` entity.

## 3. The case workspace

The workspace is `~/Azimut` unless it was moved: `AZIMUT_HOME` wins, then a
one-line pointer file at the platform's configuration location, then the
default. A directory per investigation (`~/Azimut/<case>/` by default):

```
README.txt     # which half of the folder is whose
azimut/        # everything Azimut owns; the rest of the folder is yours
  case.json    # small manifest: name, dates, storage format + schema
  notes.md     # free-form case notes (markdown)
  notes/       # note bodies, named after their title, filed as in the notebook
  sheets/      # case sheets as plain CSV; .meta/ holds the grid's own state
  media/       # source + captured + extracted media; .meta/ holds the sidecars
  proofs/      # exported PNGs; .meta/ holds the specs and pasted images
  exports/     # finished exports and yours to fill
  .data/       # case.db, the authoritative SQLite graph, entity photos, and what this computer last saved online
  .drafts/     # post drafts
  .inspect/    # each file's Inspect work: its frames and their edits
  .collages/   # collage layouts and their previews; the picture one exports is media
  .compare/    # saved Compare session specs
  .horizon/    # saved Horizon views and their previews, searches, the work in progress
  .analysis/   # Detect areas, saved detections, runs and the frames behind their results
  .search/     # saved Grid Search state
  .layers/     # added map layers: spec + source as received + its icons; .cache/ is derived
  .mapplates/  # map plates: a page laid out round the case's maps, and its preview
  .trash/      # recoverable artifact payloads, in numbered slots
```

Tools use `CaseRepository` for structured state. Media, notes and proofs remain
files. Legacy JSON graphs migrate to SQLite on open with a retained backup.
One-shot work uses the same code path in a promotable scratch case. Exported
case bundles live under the workspace's hidden `.azimut/` directory.
App-wide settings, scratch cases, caches and runtime tools also stay under
`.azimut/`, so the visible workspace root contains only permanent cases.

## 4. Data model

The entity/link schema has existed since v1. Full vocabulary lives in
[ONTOLOGY.md](ONTOLOGY.md).

- **Entity types** (extensible) sit in one of eight **families**. Relations start
  from families and narrow endpoints where a verb is type-specific:

  | Family | Types |
  |---|---|
  | actor | person, organization |
  | asset | vehicle, vessel, aircraft, structure |
  | class | equipment-type |
  | identifier | account, email, phone, domain, ip, network |
  | collected | media, capture |
  | document | proof, post, note, sheet, inspect-session, collage, compare-session, horizon-view, horizon-find, map-layer, map-plate, wall, analysis-* (Detect), bookmark |
  | place | place |
  | claim | claim |

- **Links**: typed directed edges (owns, uses, part-of, leads, member-of, based-at, parent-of,
  partner-of, associated-with, posted,
  appears-in, sited-at, instance-of, in-network, located-at, depicts, same-image-as,
  about, at, cites, contradicts, …) plus free-typed labels.
- **A dated tie is a claim**: no link carries a date, so *3rd Battalion was part of 41st
  Brigade from 14 March* is a claim that `states` it, with its sources, certainty and count.
- **Provenance on everything**: which tool/action, source, when and review status
  (`confirmed` by analyst vs `suggested` by a tool).
- **Assessment stays separate**: a Claim carries its confidence; a ratable ordinary
  relation may carry its own ordinal; a source carries Admiralty reliability A–E.

Tools suggest entities and links; the analyst reviews them. Relations, Mentions,
Claims, lineage, the Board, the graph and configurable saved Timeline readings are
shipped.

---

## 5. Done

### v1 Proof Studio (shipped as GitHub `v0.1.0+`)

The first complete workflow: collect media → annotate the match → prepare the
proof for publication.

| Tool | What it does |
|------|--------------|
| ✅ **Media Library & Inspect** | Imports or downloads case media with metadata, provenance and hashes, then reviews images and video closely. |
| ✅ **Satellite** | Saves places and attributed map captures from free or optional keyed imagery, including dated Sentinel-2 passes and usage controls. |
| ✅ **Geo Proof** | Composes annotated panels, files their coordinates as places and exports an editable PNG proof. |
| ✅ **Post** (formerly Geo Report) | Prepares sourced proof threads and saved drafts without posting automatically. |
| ✅ **Case navigation** | Searches, groups and files case work through the sidebar, Saved views, folders, notes and synchronized deletion. |
| ✅ **Capture extension** | Files user-requested screenshots with their source details, saves map points and bookmarks pages. |
| ✅ **Distribution** | Ships the browser UI, hardened local launcher, locked cross-platform builds, ffmpeg and browser interaction tests. |

### v2 GEOINT suite (shipped as GitHub `v0.2.0+`)

| Tool | What it does |
|------|--------------|
| ✅ **Coordinates & sky** | Converts coordinates and reads sun, moon, twilight and local time for a saved point on charts or the map, and on the map the hour and height a shadow gives. |
| ✅ **Research helpers** | Prepares media for keyless reverse search and saves keyboard-reviewed AOI grids. |
| ✅ **Reports & templates** | Stores reusable proof and post structures, then prepares sourced Markdown for X or Bluesky. |
| ✅ **Case Notebook** | Edits linked Markdown notes with local media, Mermaid diagrams, PDF output and remembered export folders. |
| ✅ **Media at scale** | Downloads behind a login with a session named once, plus bounded search, searchable pickers, local metadata enrichment and GPS handoff to the map. |
| ✅ **Storage & recovery** | Uses per-case SQLite and durable jobs, with whole-case bundles, Trash and portable settings backups. |
| ✅ **Case utilities** | Opens case folders, reports scrubbed diagnostics, keeps filenames in sync and offers explicit Doctor repairs. |
| ✅ **Workspace portability** | Moves or adopts a workspace safely, recovers hand-added cases and prevents two live instances from sharing it silently. |
| ✅ **Updates & paste** | Reports available app, downloader and extension updates, then files supported clipboard content from the main case surfaces. |
| ✅ **Evidence on the map** | Places proofs and derived media through their evidence chain, with stated point uncertainty and footprints drawn under their pins. |
| ✅ **Map search** | Answers the search box while typing from saved work, a coordinate parse and a bundled gazetteer, and asks the geocoder only once typing stops. |
| ✅ **Ontology connections** | Keeps Relations, Mentions, Claim connectors and artifact lineage separate under one validated verb registry. |
| ✅ **Board & entities** | Provides the sortable Case Board, shared Details, typed creation, primary entity photos and a ticked selection deleted as one recoverable act. |
| ✅ **Case graph** | Draws registry-backed lenses with clustered nodes, readable edges, previews, a view budget and sources folded onto their edges. |
| ✅ **Working the graph** | Expands, folds, hides, searches and pins nodes per lens, with undo and no case mutation. |
| ✅ **Claim assessment** | Keeps statement confidence, relation confidence and source reliability separate, with explicit support and contradiction links. |
| ✅ **Structured findings** | Records associations, duplicate identifiers, asset condition, equipment models and statement totals without inventing missing values. |
| ✅ **Temporal Claims** | Dates a Claim with guided point, timestamp or interval input and files its subjects, places and evidence atomically. |
| ✅ **Case Timeline** | Aligns dated statements and media on a windowed axis read in UTC or a civil zone, with uncertainty, density, direct edits and Undated work. |
| ✅ **Timeline readings** | Builds coloured tracks from presets or Search+, then saves a changing Live view or a fixed Snapshot. |
| ✅ **Shared analysis views** | Shares one filter, saved-view family and fact-time window between Board and Graph, while Timeline keeps readings built for tracks and the Map only exchanges a window with them. |
| ✅ **Analysis view export** | Writes the Graph or the Timeline out as a vector plate carrying its lens, question, window, clock and legend, or copies it as an image. |
| ✅ **Case Sheet** | Opens and builds case CSVs in a plain grid: keyed rows, sorts, filters, row colour, clipboard both ways, bulk fill, undo and cells that point at case entities. |
| ✅ **Typed columns** | Types a column as a state, a list, a yes/no, a number, a point, a date or a picture, read by the sort, the filters, the map, the Timeline and the progress. |
| ✅ **A family of sheets** | Files a workbook one sheet per tab, forks a sheet, moves ticked rows under a column mapping, and confirms a reload or an overwrite when the file changed on disk. |
| ✅ **A sheet into the case, both ways** | Promotes a declared sheet into entities, places, vocabularies, row edges and dated Claims in one planned transaction, and builds a worklist back out of the case. |
| ✅ **Geolocation index** | Lays the case's proofs out one per row with their media, place and coordinates, and builds one proof per row back out of two address columns and a coordinate column, as a stoppable job. |
| ✅ **Imported proofs** | Turns a published post into a proof that is its picture as published, kept with the proof rather than in Media, its text read for a position, with nothing filed before the preview is approved. |
| ✅ **Import origin** | States one origin for a whole import, offers it to a batch that landed without one, and corrects any file later from Details. |
| ✅ **Drawing on a proof** | Stamps a fixed set of marks, fills boxes and ellipses at a chosen opacity, keeps every shape tool in hand, and recolours, restyles, nudges, drags or deletes a picked family at once. |
| ✅ **Proof image transforms** | Turns a panel or proof-owned overlay and crops it square to the page without changing its source, while keeping attached annotations on the same pixels. |
| ✅ **A proof of several points** | States every place a proof argues, each optionally named and moved on a map, files them under one title and carries them into the post and the exported picture. |
| ✅ **What a proof says about itself** | Carries an optional sentence, which is its notes and what a post is written from, and an optional date for its material, never pre-filled and shown on the Timeline. |
| ✅ **A date that reaches the footage** | A dated proof states that date for the original sources it rests on, as one cited statement restated on every save and never written over the file's own clock. |

### v3 GEOINT expansion (shipped as GitHub `v0.3.0+`)

| Tool | What it does |
|------|--------------|
| ✅ **Map navigation & captures** | Links map cameras, places case media and uncertainty footprints, and saves attributed captures with scale and north, of the imagery or of the map as drawn with its layers, each credited. |
| ✅ **Reference windows** | Fades a case picture or clip over the map or the Horizon view, docked or pinned clear of its controls, in the app and the extension. |
| ✅ **Map layers** | Stacks infrastructure overlays, FIRMS fires, VIIRS night lights and OpenStreetMap borders, imports KML, KMZ, GeoJSON and GPX, and follows My Maps and GeoConfirmed. |
| ✅ **Personal layers** | Draws markers, lines and areas on any map from a blank layer, a file or a My Maps link, fed by the case's places, proofs and files, styled with the analyst's own icons, colours and a case key. |
| ✅ **Layers over time** | Dates every edit and reads a layer on any day with what changed ringed, on its time strip and on the Timeline. |
| ✅ **Names placed by hand** | Drags a line's or an area's name where it reads best, kept in the layer and written there on the Map, plates, the globe and notebook maps. |
| ✅ **Layers everywhere** | Offers every layer in Compare, Detect and Horizon from one menu, reopens each case on its layers, and downloads a layer as KMZ, KML or GeoJSON or sends a day of it to My Maps. |
| ✅ **Map plates** | Lays a page out round the case's maps (legend, scale, north, inset, tables, credits) from ten ready plates or a template, on vector, topographic, 3D or Sentinel-2 grounds; To Post hands one to Post. |
| ✅ **Played plates** | Plays a plate by day and slide, with annotations, framing and case videos, and exports it as a PNG, a print PDF, an MP4, a GIF or an evolution sheet. |
| ✅ **Plates an outsider reads** | A Layers tab says where each map gets what it draws, Add › From the case brings comparisons, proofs and footage, and each layer can have a page of its own. |
| ✅ **Horizon** | Draws the terrain seen from a viewpoint in 3D with named summits and buildings, lays a photo over it, live side by side or locked together, and keeps its views. |
| ✅ **Find** (beta) | Ranks the places of an area whose relief fits a photo's traced skyline, helped by marks on the trace, the camera, the sun and alignments, says how far to trust the best one, and keeps searches in the case. |
| ✅ **Globe 3D** | Draws Satellite's and a plate's 3D maps on the app's own globe over public relief, with the flat map's layers, places and measures, and files a tilted view as a credited capture. |
| ✅ **Measure** | Measures lines and areas with legs, bearings and angles, uses a line as range rings, a view cone or a viewshed, and reads the ground and line of sight under it, flat and on the globe. |
| ✅ **Align** | Runs the line through two things lined up in a picture on past them, with the band a tolerance leaves, and says where several meet. |
| ✅ **Historical imagery & radar** | Browses Esri Wayback releases and dated Sentinel-1 passes, keeping acquisition dates separate from imagery releases. |
| ✅ **Satellite Compare** | Aligns and annotates dated imagery, echoes the pointer on the other side, highlights comparable changes, saves sessions and exports attributed PNGs, GIFs and evolution sheets. |
| ✅ **Detect** | Reviews Sentinel-2 and Sentinel-1 detections over shared areas, with pass coverage, cloud masks, custom analyzers and dated evidence; analyzers and areas travel as files. |
| ✅ **Detect routines over time** | Reads a routine's passes as a dashboard of counts, spots that stay, come and go, judged a spot at a time, put in a note as editable charts or out as CSV, and catches it up on the passes it missed. |
| ✅ **Copernicus layers & figures** | Writes composite, index and script layers offered in every map, reads one as a Detect rule, and lays several renderings of a pass out as a captioned figure. |
| ✅ **Capture extension** | Adds case map tools to third-party maps, hands media to publishing and reverse search sites, and supports extension updates. |
| ✅ **Home, guide & onboarding** | Opens recent work and task lists from Home, pictures every tool in the `?` guide, plays its journeys over the real screens with a practice case, tours a newcomer and opens each version on its What's new. |
| ✅ **Support & feedback** | Offers a tip, a form and a problem report from one top-bar button, Tip, each hidden until its link exists and opened only on a press; once a version, a card under Tip asks for a tip after finished work. |
| ✅ **Inspect & Collage** | Autosaves work per file, captures the frame on screen, straightens collages by a level line, and reverse-searches a zone drawn over a picture or a frame. |
| ✅ **Panorama from a pan** | Plays the video in a rail under the Collage canvas, picks a pan's frames between A and B, stitches them with seams halfway between frames, and trims the empty edges. |
| ✅ **Your own fonts** | Imports TrueType and OpenType fonts once in Settings › Fonts, carried by the settings backup, and sets proofs and their templates in them. |
| ✅ **Proof watermarks** | Lays words or the analyst's logo over a proof, as many as wanted, repeated across the page or placed once, carried by templates and new slides. |
| ✅ **Proof annotations & publishing** | Adds markers, blurs, tags, arrows with either end chosen, callouts, zoom insets and view cones, free or tied across panels at one line width, verifies proof points and carries proof dates into post templates. |
| ✅ **Dates & Timeline** | Shares date entry and clock selection, draws temporal precision explicitly and adds cited events from any tool. |
| ✅ **Subjects & case analysis** | Corrects and merges subjects, indexes their events, searches across scripts and reviews proposed account and site connections. |
| ✅ **Geolocation worklists** | Opens recent sheets, tracks imported files awaiting a proof and indexes every proof point with its date, source and coordinates. |
| ✅ **Files & navigation** | Files work into the active folder, offers contextual actions and filters, opens media in one full-screen viewer, and retraces tools and documents with guarded Back and Forward. |
| ✅ **Clean-up & delete preview** | Filters Media to the files nothing in the case uses, and has every delete list what it takes, scars and leaves losing a link before it runs. |
| ✅ **Command palette** | Ctrl+K or ⌘K searches tools, cases and current-case documents, starts with recently added items and protects unsaved work. |
| ✅ **Notebook, written in place** | Note cards with a search through their words; a note written as it reads, with @ citations, / blocks and tasks, beside every tool or in a tab of its own. |
| ✅ **Notebook reports** | Prints a note as Plain, Report, Brief or Journal, with a cover, contents, TLP marking and live source links, previewed page by page, from fourteen ready templates. |
| ✅ **Report sources and check** | Credits every picture from what the case recorded, ends a report with numbered sources a reader can check (archive, dates, SHA-256, imagery), and warns before a PDF. |
| ✅ **Tools into the note** | While a note is pinned, each tool's Add puts what it shows into it in one press (a map view, a proof, a frame, a table, a plate page), filed, credited and undoable. |
| ✅ **Note to Post** | To Post sends a note's public edition, or the passage selected, to Post as the pieces of a Free post thread; internal passages never leave, and what stays out is said once. |
| ✅ **HTML report** | Writes a note as one self-contained page readable offline (swipes, clips, zoomable pictures, sources on hover, the edition's hash), as an article or a story. |
| ✅ **Notebook libraries** | Reads the notes as pages from shelves the analyst arranges by dragging, several libraries a case, new notes waiting in To file, Ctrl+F in a note, and a library out as an offline website in a zip. |
| ✅ **Report on the web** | Writes a note as a folder ready to host, with its link card and the GitHub Pages steps, publishes it to the analyst's own GitHub Pages in one press, or sends it to WordPress as a draft. |
| ✅ **Your website** | Every publish to GitHub Pages keeps the analyst's site: article cards, lists, feed and sitemap, a way back on each page; only files Azimut made are ever written. |
| ✅ **Website settings** | Sets the site in one tab (title, credit, GitHub Pages and WordPress, reader counts, Update the site, a Legal notice), and the publish dialog picks category and kind. |
| ✅ **Website hub** | Settings › Website as the site's hub: a live preview, what it holds, its limits, readers and upkeep; Unlisted pages stay out of search engines. |
| ✅ **Reader numbers** | Reads each article's page views over 7 and 30 days, the site's total, referrers and countries from Cloudflare Web Analytics on a press, with a read-only token kept on this computer. |
| ✅ **Your own bar and footer** | Articles carry the site's own header and footer (`azimut-bar.html`, `azimut-footer.html`), cleaned, and Update the site changes them in every article. |
| ✅ **Places on the site** | An article may carry a place for a map of the site's articles, kept with its note, offered only when the note names one point, and carried by its card and `articles.json`. |
| ✅ **Guest authors** | An article may name its own author and picture, carried in bundles, signed in every export and named in the site's lists. |
| ✅ **Site categories** | Settings › Website adds, renames and deletes the site's categories and moves an article to another, each in one commit. |
| ✅ **Home before articles** | The Overview puts Azimut's home page online before any article, never over the analyst's own. |
| ✅ **Map of places** | Azimut's home shows the articles that stand somewhere on a world map of Natural Earth land, a pin each, framed to fit, links without a script and cards with it. |
| ✅ **Bundles from someone else** | An import refuses a case database holding what Azimut never makes, and names programs and disguised files before it starts, leaving them out unless the analyst keeps them. |
| ✅ **Export for review** | Writes one note as an Azimut file holding only what its public page needs, never the rest of the case, signed with the author and picture given, to send to someone who publishes it. |
| ✅ **Maps in reports** | Puts the case's layers, a Map plate or a period's proofs in a note as a map read day by day: offline in the file, live once hosted, a picture in the PDF. |
| ✅ **Web maps** | A note that is the analyst's own layers on a page of their own, with a layer switcher, a search and the timeline, published as a folder or to GitHub Pages. |
| ✅ **Map covers** | Draws a web map's list picture and link card from the map itself (its header, its ground cut to fill with its marks, its legend), and fills the loading map's bands with its own ground blurred. |
| ✅ **Links to a map** | Links an article's words to a web map of the case on the same site, publishing the map first when the site lacks it. |
| ✅ **Charts and infographics** | Draws a table as one of fifteen kinds of chart in the case's colours, saying "at least" where a count is a floor, and lays out infographics from the case's sheets. |
| ✅ **Charts from scratch** | Every kind of chart starts from a form made for it, drawn as it is filled, and can fill from the case's dated events or a table's counts. |
| ✅ **Cells in any language** | A chart or a sheet reads days and numbers written in 113 languages, and each cell shows what it was read as, or why not. |
| ✅ **Posts in a note** | `/post` draws a post from X or Bluesky in the note's own look, read once and kept in the case: highlight, translation, the proof it is geolocated by, quote, compact and thread forms, in HTML, PDF (QR code) and WordPress. |
| ✅ **Diagrams from a form** | Makes a flow, a network, an organisation, a timeline, a mind map or a sequence from a form, from the Graph or dated events too, plain Mermaid underneath. |
| ✅ **Tables in reports** | Sets how a table shows from its own card: a search bar, sorting, folding a long one, stripes, rows coloured by a column, a caption and a source. |
| ✅ **Sheet on a map** | Puts a sheet whose rows have places on the map as a layer in one press, coloured by a column, and updates it when the sheet changes without undoing the analyst's edits. |
| ✅ **Figure templates** | Keeps an infographic's, a chart's or a map's look as a template without the case's data, three ready ones included, applied by matching its columns to the data's. |
| ✅ **Columns** | Sets two or three columns of pictures or words side by side, pictures alone at one height with nothing cropped, written in place, made from `/`, a picture's bar or a drag, and printed side by side in every format. |
| ✅ **Ready to publish?** | Lists before an export what a note still needs (exact counts, links never archived or seen, pictures with no credit or alt text, the marking, the weight), each fixed in one press where it can be. |
| ✅ **Writing without Markdown** | Edits a note on its drawn page: a bubble on selected words, a handle on every block, one insert menu, tables that take a spreadsheet's paste, no syntax shown. |
| ✅ **Sources fit to cite** | Finds the case item behind a written link, writes sources academic, web or short with their annexes, and archives a note's links in one press. |
| ✅ **Sources as cards** | A web page cites by its words, each opening its source's card; sources grouped by kind and named by title and day, footnotes for what has no address. |
| ✅ **Notes in the extension** | A folding panel in the extension holds the note: Add, a right-click or Alt+Shift+S cites the page, quotes a passage or puts a map capture in. |
| ✅ **One-press extension** | The toolbar button opens what the page is for: the map panel over a map, Capture first and the scenes to geolocate listed, the note beside any other page with Save this page; a pairing popup only until paired. |
| ✅ **Report editions** | Marks passages internal, prints internal or public editions, keeps each PDF with its fingerprint, and drafts the correction line between two public editions. |
| ✅ **Showcase templates & example case** | Five report templates with their figures set up (front line, losses, damage, claim against footage, web story), shown filled in a fictional example case made offline. |
| ✅ **From the case** | Writes a note of a period's geolocations from the Notebook home, a figure each or a table, dated by what they show or when they were geolocated. |
| ✅ **Report covers and signature** | A cover page of one's own filled when the PDF is made, with the Azimut logo, the analyst's logo and a handwritten signature; an article signed under its title; Credit Azimut ends a page, a PDF or a draft with Made with Azimut. |
| ✅ **Leads and named places** | Save place drops a named pin in a colour of its own; a scene being geolocated drops numbered leads, and the Geolocating pill lists what it gathered. |
| ✅ **Cards that play and move** | A file's mark plays it in its card; places and proof points move by hand, Save zone draws a place as an area, and a deleted proof takes its geolocation with it. |
| ✅ **Long videos, several geolocations** | Each scene of a clip is geolocated as a proof: Inspect lists what is still to place, Geo Proof walks a clip's scenes, Post threads them. |
| ✅ **Vehicle models** | Geo Proof and Compare stamp small 3D vehicle models, turned and tilted to match the picture. |
| ✅ **Post** | Geo Report renamed: saves itself, keeps drafts, ready and posted posts, makes five kinds of post and video threads in four orders, previews them as X or Bluesky shows them. |
| ✅ **Motion and accent colour** | Menus, dialogs, toasts, tabs and the rail move briefly and quietly (never a map, a globe or a timeline), and Settings › General picks one of eleven accent colours for the interface. |
| ✅ **One-click update** | Download new versions automatically, in the pop-up or Settings, fetches each signed release, checks and tries it; Install and restart swaps it in, the old one kept. |
| ✅ **Landmarks** | A Map tab, in beta, that ranks where in an area the ground a photo shows lies best, drawn as seen from above, traced on a drone frame or listed as a pattern. |
| ✅ **OSA export** | Saves a proof or the whole case as an OSA 0.5.0 document other geolocation tools read, signed with the analyst's handle, its files in a `.osa.zip` on request. |
| ✅ **OSA import** | An OSA file dropped on Media, or an agent's single event, lands as leads to check on its footage's scene, with their proof pictures; importing again keeps the analyst's edits. |
| ✅ **Plugins** | Loads a signed plugin from a zip in Settings › Plugins, or with pip, once it is switched on, through a small versioned API ([PROGRAMS.md](PROGRAMS.md#plugins)); what it or any program writes shows without a reload. One made for it also has a tab beside any web page, in the extension's side panel. |
| ✅ **Geolocation tools for programs** | A road sweep over a province, a skyline rank, positions measured from a video's own motion and a held-out check in metres; they rank and measure, never say found ([PROGRAMS.md](PROGRAMS.md#geolocating-a-video)). |

### v4 investigation layer (ships as GitHub `v0.4.0+`)

| Tool | What shipped |
|------|--------------|
| ✅ **Dates typed anywhere** | A day can be typed on layers, plates, filters and notes, and a calendar's heading goes straight to a month or a year. |
| ✅ **Quick editor on the map** | Edit on a feature's card changes its name, day, note, icon, colour, status, source and picture there, without opening its layer. |
| ✅ **Wall** | The case's people, units and families on one canvas at any day: a free wall of cards, an order of battle or a family tree, with symbols, crests, leaders, bases, counted losses and the source of each tie, made by hand from a bar of buttons and sent or brought in as a file. |
| ✅ **Who is seen in a proof** | Geo Proof files the people, units and vehicles a proof shows, and a loss it proves counts in the unit's. |
| ✅ **Scout in one press** | Its bubble shows before the plugin is there: a press says what it does and needs, then downloads the signed plugin and switches it on. A newer Scout is told, and the public one updates in one press. |
| ✅ **Recap map of a video thread** | The places on one map that says where in the world they are, with a picture of each scene round it, and as a short video for the first post. |
| ✅ **Save online** | Saves a whole case, locked with its own password, to a folder a drive sends on or to a private GitHub repository, counts what is left to save, shares one case alone under a password of its own, and brings a case back on another computer beside the ones there. |
| ✅ **One case for two or three** | Says who saved what since, and puts two people's work together: what is new comes in alone, and the analyst chooses only where both changed the same thing. |

---

## 6. Roadmap

Each version delivers one complete daily workflow. Firm ideas move here from
§7. New tools become tabs or modes in an existing workspace (see
[UI.md](UI.md)). Releases ship as GitHub `v0.x` tags.

### v3: GEOINT expansion

| Tool | What it does |
|------|--------------|
| **Vehicle models on map layers** (after 0.3.4) | The small vehicle models Geo Proof and Compare stamp, offered in My layers' Style palette: seen from above and turned to the marker's bearing on every map, the globe and plates, exported to KMZ with their heading. Today's pictograms keep their pixels. |
| **Fires on the globe** | Draws active fires on the globe within their allowance. |
| **Camera Resection (GCP)** | Marks matching points photo↔map, then solves camera position, viewing azimuth and rough FOV (OpenCV `solvePnP`) and saves the match as evidence. Its photo canvas and pixel↔angle camera frame are built for two callers: Sky Clock fills the same frame by hand. |
| **Capture graticule** | The rest of what a plate states about itself: a latitude/longitude grid over app and extension captures, beside the scale bar and north arrow that already ship. |
| **Image Compare** | Overlay two images with opacity, swipe and pixel diff. Assist satellite-to-screen alignment without presenting a verdict. |
| **Georeferenced overlay** | Pins an image to the ground by three or four matching points: a commercial satellite shot from a post, a drone frame, an old plan. It draws under the map's own marks with an opacity slider, reprojects as the map pans, and is saved in the case with its control points so the fit can be checked. |
| **Adopt a feature** | Turns a feature of an added layer into a `place` of the case, carrying the layer and the feature it came from as provenance. |
| **Source directory** | Keeps the accounts, channels and pages worth following for this case, searchable by platform, area and topic, with notes and source reliability; monitoring remains a later opt-in workflow. |
| **Metadata follow-up** | Explains which common image/video fields were stripped and proposes events from capture times. |
| **Edit Provenance** | Reads a rendered video's own edit history: which source clips it was cut from, in what order, and the GPS, dates and cameras those clips still carry. |
| **Sky sessions** | Saves a sun or moon lookup as a case artifact: the point, the date and the time, never the numbers they produce. It reopens where it was left, a proof can show its reading, and a statement can cite it. |
| **Grid sessions in the graph** | Brings the saved AOI grids into the case as entities, adopting the specs already on disk. Grid Search is the last saved tool state living outside the graph, so today nothing can say "this sweep is how I found it". |
| **Sky Clock** | Marks a shadow, the sun or the moon in an image or a video frame, with the horizon and north giving the angles, then renders the year as a day × hour heatmap of the slots that fit. A visible moon also carries phase and bright-limb angle, which usually cuts a year down to a few instants. |
| **Case KMZ** | One self-contained file per case: a pin per place, carrying the notes and proof images it is linked to, opened in Google Earth. Frozen rather than live, because only the web Earth remains and it follows no network link. |
| **Event layers** | The rest of what dates an event from the sky: archived weather and METAR, beside the fire detections that already ship. |
| **OCR** | Reads signs and plates on import (tesseract, a native binary rather than a wheel), and detects script and language. |
| **Audio Transcript** | Transcribe and translate speech offline; flag acoustic context such as bells, adhan, aircraft or language. |
| **Ground Imagery** | Ground-level photos: Panoramax/Mapillary/KartaView key-less first; Street View easy link, optional keyed in-app view. |
| **Detached tool windows** | The rule the map already follows, applied to the rest: a read-and-work surface (Board, Graph, Timeline) opens as many tabs as wanted and the tab it left stays live; a document editor opens one window per document and is greyed out where it was. Cross-tool handoffs route to wherever the tool now lives. |

Toward v3: GIF maker; curated tool links; full-text case search; clipboard
image/URL capture with provenance; EXIF/GPS import suggestions for place and
time; sun and moon times read against the terrain horizon the 3D map's DEM
supplies, since a ridge ends the day well before the flat horizon does.

### v4: investigation layer

| Tool | What it does |
|------|--------------|
| **Quick notes** | A shortcut anywhere keeps a text, a link or an image in a pile to sort, each then turned into a person, an event, a place or a lead. |
| **Subject page** | One page per person, unit or vehicle: pictures, other names, accounts, relations, dates, map, media and sources, with what disagrees and what is missing. |
| **Place page** | One page per place: its imagery by date, the media, proofs and events there, what the map's layers hold around it, and what is still missing. |
| **Sound** | A video's sound seen as a wave and a spectrum: the delay between a flash and its bang read as a distance, a shot's crack and boom, and clips of one event lined up by ear. |
| **Search in every case** | One search over a whole case, then over all of them: where an account, a name or a place was already seen. |
| **One sky frame** | Find's skyline, Camera Resection and Sky Clock read in one azimuth and elevation frame, so the sun and moon times the relief hides split the places a matching skyline leaves tied. |
| **Evidence Locker** | Track SHA-256, timestamps, source and notes; export `evidence.jsonl` under a hash-chained manifest, so any later edit to an exported file is detectable. |
| **Substack and Medium copy** | Copies a note's public edition as rich text to paste into Substack or Medium, which offer an app no way in. |

Toward v4: archive-on-download and a Wayback CDX snapshot timeline with diff; web-page save
extension; provenance stamp on exports (short hash, optionally visible) that
re-identifies a shared PNG in its case; source
location pattern-of-life map and timeline; face search across cases;
optional quota-aware X publishing.

### v5: orchestration and advanced

| Tool | What it does |
|------|--------------|
| **Search Orchestrator** | Run username/alias/email across services, analyst selects → entities. Integrations, not clones. |
| **OSM Query (Overpass)** | Feature search from a form, and a described pattern ("filling station, roundabout, railway within 300 m") turned into candidates on the map; clicking a point looks it up in OSM, Wikidata and geolocated Commons photos. Landmarks (0.3.5) already runs such patterns, and Overpass QL, locally. |
| **Camera Track (video SfM)** | Solves a moving camera's path from a video: frames sampled from a window, position and viewing azimuth per keyframe, and a sparse point cloud. Reports insufficient parallax instead of guessing. Bundles a native SfM binary (COLMAP/GLOMAP), CPU-capable. |
| **Vessel and Aircraft Tracks** | Historic ADS-B and AIS tracks on the map for a date, plus a watchlist that follows chosen callsigns or MMSIs. |
| **Map Measures** | Measure on a resected photo's imagery, and a bearing layer that absorbs the v2 sun/moon arcs. |
| **Déjà Vu** | Perceptual-hash index flags recycled footage (local first; community index later). |
| **Manipulation Hints** | Add JPEG quantization, noise and AI-media hints alongside Inspect's ELA. |
| **Channel Monitor** | Watch Telegram channels, auto-archive media, queue for geolocation (rate limits, ToS care). |

Toward v5: real-world measurement from a resected photo or a solved camera track
and its GCP camera pose; a gaussian-splat round trip for a solved camera track;
satellite-pass search from public TLEs; 3D satellite capture; Google
Photorealistic 3D Tiles on the user's own key; non-destructive identity resolution
for duplicate entities returned by orchestrated searches.

## 7. Loose ideas

No version yet. Promote an idea when its workflow is clear; delete it when it
stops making sense.

- **Media in the analyst's half:** a button that looks for media beside `azimut/` and offers to bring them into the case, rather than waiting for them to be moved into `media/` by hand.
- **Count a statement's independence by origin, not by wrapper:** three collages made from one video are three sources today, and are arguably one. The graph already answers this for a place; changing it for a statement changes a published number.
- **Free-form montage editor:** consider only if it stays distinct from Geo Proof and the Collage tool.
- **Fill Landmarks' thin map further:** Meta's canopy heights, and a segmenter of our own on imagery the analyst may read (never Esri or Bing tiles).
- **Visicom for Ukraine:** its Data API (addresses in every town and village, streets, places) and its tiles, with the analyst's own key, where Ukraine is mapped far better than in OpenStreetMap; its terms on keeping results and on automated use to read first.
- **Highlight by category in Geo Proof:** paint or lasso an area by hand, one colour per category, with an outline, a light tint, a label and a legend; greying the rest is an option, off by default.
- **Geographic playback:** step through dated case items on the map instead of showing one fixed Timeline window.
- **Report, next:** the Azimut credit in the PDF's page footer, not only on its last line.
- **Signed PDFs:** sign the finished file (PAdES, an incremental CMS update, e.g. pyHanko once its wheels are checked on the three OSes) with an X.509 key the analyst holds, kept 0600; a self-signed key proves only that the file is unchanged since it was signed, while a reader-trusted identity needs a CA certificate and a timestamp server, a network call.
- **From the case, one per page:** a third layout that gives each geolocation of the period its own page.
- **Interactive map plate:** a map of a period's located videos, each point playing its clip, made without drawing it by hand.
- **A chronology and a link chart on a plate:** two Map plate elements built by click and drop from the case's events, people and places, plus free cards that stay on the plate until filed in the case.
- **A calmer Post home:** its three groups (in progress, ready to post, posted) told apart at a glance and folded, with a pin for the posts of a project come back to later.
- **One button for Drawn and Markdown** in the note toolbar, in place of the pair.
- **A post for Vidit:** a post format like X's and Bluesky's, if Vidit's site takes neither a pasted post nor an OSA file.
- **More on the home page:** the case's own notes beside the tiles, and panels the analyst arranges rather than a fixed grid. Each has to earn its place there rather than beside Board, Graph and Timeline, which already read the case.
- **Radar damage from a stack of passes:** the pixel-wise t-test (PWTT) over a year of passes before and weeks after, which two passes cannot match.
- **Oil slicks by radar:** dark patches on the sea near anchorages and lanes, which Sentinel-1 shows through cloud.
- **Map files out of the case:** export pins, claims and Detect findings as KML or GeoJSON, with TimeStamp and TimeSpan so another viewer's time slider reads them.
- **Update ffmpeg from the app:** download a static build into the workspace and prefer it at runtime, like the scraper update, if the bundled copy ever lags in a way users hit.
- **Vector text in plate PDFs:** the PDF holds the page as one print-resolution picture; selectable text needs the plate's faces as TTF on the Python side.
- **Place names kept whole at a plate map's edge:** the engine cuts a name the frame crosses; placing them away from the frame would need its own label pass.
- **A Sentinel-2 pass per day of a played plate:** a plate's map holds one dated pass; following the play's days would spend the analyst's quota on every export.
- **Place names in their own script:** the Arabic or Cyrillic name under the Latin one, for searching local sources. Needs the engine's right-to-left text plugin, bundled rather than fetched.
- **Free band formulas in Detect:** a rule read on an expression the analyst writes. A normalised difference and a single band already work, including from a layer they wrote, so what is left is the general case — an arbitrary expression needs its own product family, a generated evalscript and thresholds calibrated on real scenes.
- **A deleted case waits before it is gone:** artifacts, entities and bulk deletes are all recoverable, while removing a case is the one act with no way back and only a typed DELETE in front of it. Move the folder aside instead, and empty it later.
- **A fire detection to click:** the points the app already draws close in, read back under the pointer for the detection's time, satellite, confidence and power.
- **More guide journeys:** date a picture, check someone else's geolocation; more short films in place of pictures (Compare's blink between two dates).
- **A live public map:** a layer published as GeoJSON at a public address (a Gist) that a uMap remote-data layer reads, so one press updates a map others follow.
- **Dated layers by side in Compare:** a GeoConfirmed or other dated layer showing on each side only what was known by that side's date.
- **Find, narrower still:** near a road or a track (OpenFreeMap's transportation layer, a line decoder and a tile cap per area), turns kept between searches of one area, a mirrored place shown flipped in Overlay, and the lens searched for a collage laid wholly by hand.
- **Sun and moon on the globe:** the bodies in the 3D view's sky at the hour the Sun & moon panel is on, and the relief lit from where the sun stands then.
- **The sky over the area, not the tile:** Detect's pass list and its newest pass judged by the cloud over the drawn area (one small SCL read per pass) rather than the 110 km tile's figure.
- **A mark of authorship on Proof and Plate exports:** a faint pattern in the pixels, drawn from a key kept on the analyst's machine, that survives a screenshot or a light retouch and that only that key can find. A signed hash beside the file would say the export is untouched.
- **A Claude chat in the tab:** the analyst's own Claude Code, signed in on their plan, run headless with Azimut's MCP tools only (no files, shell or web), so the chat knows the open case and tab and its proposals show at once. Waits on the §10 question.

## 8. Explicit non-goals

- No cloud, accounts, hosted service, or telemetry. One exception, for a place of the
  analyst's own: a case goes there, sealed, to a folder or a private repository they chose,
  on their press; Azimut still has no account and runs no server (owner, 2026-12-25).
- No automated geolocation verdict; Azimut files facts for the analyst.
- No rebuilding specialized OSINT services; Azimut orchestrates them.
- No block-evasion scraping. User session cookies are in scope; third-party
  downloader proxies are not because they re-encode media and expose targets.
- No auto-posting. Every post ends on the site's own Post button, pressed by the
  analyst, and no API key posts for them (owner, 2026-11-10). Core features never
  require a paid API. One exception, for the analyst's own site: a report page goes
  to their GitHub Pages on their press in Azimut, with their token (owner,
  2026-11-18). A WordPress article stays a draft for WordPress's own Publish button.

## 9. Architecture

- **Backend**: Python 3.11+, FastAPI on `localhost`; current processing (ffmpeg,
  yt-dlp, gallery-dl, OpenCV) runs server-side.
- **Frontend**: Svelte + Konva/canvas, served by the backend, opened in the
  default browser. The map is MapLibre GL behind `lib/map`'s façade, so tools
  speak points, positions and view events and never the engine. Satellite's 3D
  view is a WebGL2 globe of the app's own (`lib/globe`) answering the same
  façade while it is on, and drawing the flat map's own layers by reading its
  style (`lib/globe/mirror.js`); a plate's 3D map stands on the same globe. Rail =
  workspaces in pipeline order, tools are tabs inside them (see
  [UI.md](UI.md)).
- **Settings and secrets:** in-app tabs group general preferences, publishing,
  imagery, templates, the capture extension, plugins, storage and system tools; keys
  stored locally and never bundled into a shared case, monthly usage counters,
  backup export/import, opt-out "new release is live" pop-up on load (per-version
  "don't show again") with an opt-in box that downloads each release, installed on
  Install and restart. Display preferences affect presentation only; artifacts keep
  decimal degrees + metres on disk.
- **Distribution:** `pip install azimut` plus PyInstaller single-file binaries
  for Windows x86_64, Linux x86_64 and Apple Silicon macOS. Binaries bundle a
  static ffmpeg/ffprobe with its licence notice and texts (Settings → System →
  licence); pip installs still want ffmpeg on `PATH`. Intel macOS uses the Python
  package.
- **Dependencies:** ranges in `pyproject.toml`, exact pins in `uv.lock`; yt-dlp
  + gallery-dl unbounded on purpose; scraper self-update keeps an old binary useful.
  gallery-dl (GPL-2.0-only) is never imported: it runs as its own process through
  its command line (`engine/gallerydl.py`), the binary starting itself as gallery-dl.
- **Storage:** per-case SQLite `case.db` is the authoritative graph (files for
  media/notes/proofs); deleted artifacts wait in `.trash/`, and portable case
  bundles carry a cleaned database plus declared files under a SHA-256 manifest;
  an export for review is one such bundle cut down to a note's public page.
  Legacy `case.json` cases migrate on open; case open and lists use bounded,
  cursor-paged queries; thumbnails and background work run through a durable,
  recoverable per-case job queue drained by one worker. Details in
  [STORAGE_AND_PERFORMANCE.md](STORAGE_AND_PERFORMANCE.md).
- **Security posture** (single-user localhost): `127.0.0.1` bind + Host/Origin
  guard (DNS rebinding), which also refuses a foreign page's `Sec-Fetch-Site` on
  the API and the case files, since an image or a link sends no Origin on a GET,
  and lets no other site frame the app, where a hidden frame would make the
  analyst's clicks its own: the app's page sends `frame-ancestors 'self'
  chrome-extension: moz-extension: safari-web-extension:` so the extension's notes
  panel can hold it, and every other response keeps `X-Frame-Options: SAMEORIGIN`.
  Accepted risk: any installed extension can frame that page (the server cannot name
  ours, Firefox's id differs per install) and send it `note-put` facts, which add a
  citation, a quote or a capture to the open note, each undoable, never a delete nor
  a fetch; the frame tells its parent the case and note it shows. A paired extension
  could already do more through the API with its token. The panel posts only to the
  paired app's exact origin, listens only to its own frame, adds no host and no
  `tabs` permission, and the worker's `notes-facts` route answers only the panel
  page. The browser test's same-origin allowance is compiled out of builds, and a
  test proves it. An edition record is case data and can arrive in a bundle: *Show*
  opens only an existing folder it names, *Check* hashes only the regular file it names
  (never a device or a pipe) and tells only the local user whether it matches, nothing
  is fetched and the browser never sends a path. A public edition's text, kept beside its
  note for What changed (`notes/.editions/`), is read only under a SHA-256 the note's own
  record names and only while its bytes still hash to it; the comparison writes nothing
  and reaches a page only through the line the analyst writes; 0600/0700 perms, hard 100 MP Pillow limit, content-hashed
  names for images pasted into a proof (no client-chosen path), token-gated
  ingest island for the extension. A case file is served `nosniff`, and under a
  `sandbox` policy unless its type only displays, so an SVG or a page that arrived
  in a bundle never runs script in the app's origin. The one route that reads a case file back out
  of that island — the attachments a composer hand-off carries — fences on the
  **resolved** path, so `media/../case.json` is refused where a prefix read off
  the request would have served it. The island deletes one kind of thing only: from the
  map panel's Geolocating pill, a capture the scene being geolocated gathered (to the
  case Trash) or one of its frames off Inspect's strip, checked against that scene on the
  server, so a borrowed token reaches no other file. Filling a composer and handing a picture to a
  reverse-image engine are the extension's only reach past localhost — eight
  hosts, declared, where it writes what the app gave it — and
  each switch that uses one is in the app (Settings → Publishing, Settings →
  General), where the analyst already decides how a thread is published and which
  engine gets the picture. The engine road carries the image itself rather than a
  path, since what Reverse Search prepares is a canvas frame that exists nowhere
  on disk, and it is the one hand-off whose page acts on what it is given: these
  engines search as soon as they hold a picture, which is what the button was
  pressed for. Seven of those hosts are the engine or the composer itself; the
  eighth is `www.google.com`, which is broader than the rest and is an accepted
  risk rather than an oversight: Lens redirects `lens.google.com` to the search
  home page and draws its uploader there, so the grant has to cover wherever that
  redirect lands. It buys nothing beyond that — the extension injects only into a
  tab it opened itself, at a URL the app handed it. A reply
  under the source is the one hand-off that opens a page it did not prepare: the source
  post's own address, taken only when it is an X status or a Bluesky post, where it
  finds that post's reply button, presses it and fills the box it opens.
  After a hand-off it started, on x.com and bsky.app, the extension reads the sent
  post's link off the site's toast (read-only, taken only for the account signed in
  on that page and an id made in the last five minutes, sent only to the paired Azimut
  tab), and for a reply in several posts opens that reply and its reply box for the
  next; it still never presses send. While it works, its own banner on that tab says
  how far it got and takes no press but its close. It runs in the page's world beside
  the filler, so the page could change its words, as it can draw anything on itself.
  Accepted risk (owner's choice, 2026-11-06): the notes panel's Add may ask for
  every site (`optional_host_permissions: <all_urls>`), since a press in a side
  panel opens no tab to an extension. It is optional, asked the first time Add
  needs the page in front and never at install or update, and the options page
  takes it back. With it the extension reads a page only when Add is pressed: its
  address, title and selected words, or a capture of a map. Right-click and
  Alt+Shift+S work without it. A plugin's tab in that panel asks through the same
  messages, only while its tab shows (the panel opens again on the tab last used):
  it gets the same facts and no more, and a signed plugin is trusted with them as
  with the rest.
  Updating that extension writes the app's *own* bundled bytes into
  one fixed workspace path and takes nothing off the request — no path, no
  payload — so it sits on the settings router rather than in the ingest island,
  where the extension-origin CORS would have reached it; the message that then
  restarts the extension is only reachable from the page on the port the extension
  is paired with (any other localhost port is refused, told which address to set,
  and may only ask which copy is loaded; hand-offs open only the posting sites and
  image engines the app offers),
  names the install it means, and its worst outcome is an extension that
  restarts. The map tools widen that island by the read routes and two writes
  the worker's allowlist names, each trimmed to what a panel draws — one
  position's points without their thumbnails or link tallies, a sweep's own spec,
  a case's images and videos by name, a reference clip's frame rate and length —
  and the panel
  itself reaches them only through the worker's own allowlist, since a content
  script's fetch would carry the map site's origin and be refused. It is drawn
  in a closed shadow root and acts only on events the browser dispatched, so the
  map site can neither read the panel nor press it. Keeping those
  panels in step adds one more, and it is the narrowest of them: a read-only
  stream of what changed, never of what it says, so an event names a case and a
  file and the panel re-reads it through the routes it already had. The worker
  holds it and no panel is given it, which is the same fence as the rest — and
  it is deliberately not on the relay's allowlist, being one answer that never
  ends. The bytes of a
  picture come back over the hand-off's own route, behind the same fence: media
  and proofs, resolved, and nothing else in the case. A case id and an artifact name each address
  one directory entry, checked against POSIX *and* Windows path rules so the
  separator only one of them honours cannot walk out of the workspace. The workspace pointer is the one file written
  outside the workspace, 0600 and holding a path; deleting the copy a move set
  aside acts on this process's own memory, never on a path from the request.
  Sending a note to WordPress is the one press that writes to a site outside: it
  reaches only the address set in Settings › Website, https or http on this machine,
  checked when typed and again when read, with the analyst's application password by
  Basic auth, timeouts, no redirect followed, uploads bounded, and only ever a draft;
  Test connection and Send are its only calls, never one on a read or at startup. The
  password is kept in `publishing.json` beside `settings.json`, 0600 and written whole,
  left out of the settings backup (live write credentials stay on the machine that made
  them) and never sent back to the browser beyond its last four characters; what the
  site answers is used as a link only when it is an http(s) address.
  Publishing a note to GitHub Pages is the other: it reaches api.github.com only, over
  https with the API version pinned, timeouts, answers read up to a bound and a redirect
  followed only while it stays there; the token rides in the Authorization header, never
  in an address, a log or an answer to the browser. Its calls are Test connection,
  Create the repository, Turn on Pages, Publish (the folder's files and the site's own as
  blobs, trees, one commit, a fast-forward of the branch), Update the site (the same
  without a note), Read the categories, Rename or Delete a category and give one article another
  (one commit of the cards concerned and the lists), the check before a press that a folder was not
  changed on GitHub since, the bounded watch of that build and an edition's Check, each on a
  press, never on a read or at startup. Keeping the site reads its tree once and each card
  and page to fill by blob id, bounded (500 cards of 64 KB, 60 pages of 2 MB; past a bound,
  or in a tree GitHub cuts short, the list is left as it was, said, and the publish goes
  through) and remembered by blob id; Azimut writes only files it made (its folders, a
  `articles.json`, `feed.xml` and `sitemap.xml` that carry its marks, a root page that
  carries its generator with a version, the content between `azimut:articles` markers, and
  the bar between `azimut:bar` markers and the footer between `azimut:footer` markers of its own
  article pages, and the site's address in its own pages' canonical, og:url, og:image, twitter:image
  and links to the site's folders) and leaves every other file
  as it is, but for the `category` of a card, wherever it lives, on a change of categories
  the analyst asks for in Settings › Website. The site's own bar and footer, `azimut-bar.html` and
  `azimut-footer.html` (64 KB each at most, past which the articles keep Azimut's bar or go without
  the footer), are HTML from the analyst's repository put into every article page, so each is
  read token by token and written again: no `<script>`, `on*` handler, frame, object, form,
  `<base>`, `<meta>`, `<link>`, SVG animation or address but http(s), mailto and tel, inside a
  declarative shadow root that keeps its styles and the article's apart, under the page's
  own policy (inline styles; pictures and fonts from the site only). Update the site reads
  each article page (8 MB at most) only when `articles.json` does not say which bar and footer
  they all carry, and each page, maps too, only when it does not say the address they all give.
  The site's address is its custom domain as the Pages API names it (`cname`), else `html_url`.
  Names, the short name
  and every path are checked at the edge, a folder Azimut did not make is never
  replaced, and the folder is bounded in files and weight before anything is sent. The
  token is a fine-grained one the analyst limits to the one repository (Contents and
  Pages, Read and write), kept in `publishing.json` like the WordPress password and left
  out of the backup. What it publishes is public: a Pages site is readable by anyone
  with the address, even from a private repository, which is why only the public edition
  goes.
  *Save online* (`engine/saves/`) is the third: a whole case goes to a folder the analyst
  chose, which a drive's own app may send on, or to the releases of a private GitHub
  repository of theirs, on their press alone; a program asking for it is refused. Everything
  is sealed on this machine first. A case has one random 256-bit key, wrapped under its
  password with scrypt (N = 2¹⁷, r = 8, p = 1, 128 MiB); each record and each pack is sealed
  with AES-256-GCM under a key of its own drawn from it (HKDF-SHA256), a pack in 1 MiB chunks
  bound to their place in it. The Trash, the exports, the caches, a plugin's folder, the
  settings and every key stay here. Nothing already in a place is rewritten or deleted, and a
  case brought back lands beside the others. A folder is found by the names its drive's app
  gives it on this disk, and one inside the workspace or inside a case is refused.
  For a repository, calls go to `api.github.com` and `uploads.github.com` over https with the
  token in the Authorization header; a file comes back from `api.github.com` or from one of four
  GitHub file hosts (`release-assets`, `objects`, `objects-origin` and `github-releases`, under
  `githubusercontent.com`), asked without the token, and any other address is refused. Whether
  the repository is private is asked each time it is opened: a public one is never written to,
  and said, though its saves can still be brought back. The one thing deleted is an upload of
  Azimut's own that GitHub kept half way. The tokens are fine-grained ones (Contents, Read and write), one per
  account or organisation since GitHub limits each to a single owner, kept apart from the
  website's in `publishing.json`, out of the backup and never sent back to the browser beyond
  their last four characters. One case can be shared alone: it goes whole to another place under
  a key of its own, so its password opens nothing saved before.
  Accepted risks: whoever reaches the place without the password sees each case's random id,
  how many files it has there, their sizes and times, when each save was made and with which
  Azimut, and on GitHub the account behind it; they can delete saves, or take the last ones
  away so that an older one passes for the latest, which Azimut does not notice; and they can
  try passwords on their own machine at the cost scrypt sets, so the password (8 characters at
  least, never written down, lost for good when it is lost) is what protects the case. A new
  password locks the next saves only, and the case's key stays the same: somebody who knew the
  old one and still reaches the place is not shut out. This computer keeps that key in
  `saves.json` beside `settings.json`, 0600 and out of the backup, since the case it opens
  stands in clear on the same disk. A save can only come from somebody who holds the password,
  so it is trusted more than a bundle: checked as strictly (names, sizes, hashes, the database),
  but a followed map layer it carries is read again when switched on.
  *Read the numbers* (Settings › Website › Readers, a site counted by Cloudflare Web
  Analytics) is the one press that asks how many read the site: one GraphQL query to
  `https://api.cloudflare.com/client/v4/graphql`, after, while the site tag is to be found,
  the account's list of Web Analytics sites from the same host
  (`/client/v4/accounts/{id}/rum/site_info/list`, 20 pages at most), and nowhere else, over
  https with timeouts, each answer read up to 2 MB and no redirect followed, never on a
  read, a save or at startup. The API token rides in the Authorization header only; the
  analyst makes it with two read-only permissions, Account Analytics and Account Settings
  (the second lists the sites so the tag is found from the public site token), and it is
  kept in `publishing.json` like the GitHub token, 0600, out of the backup and never sent
  back to the browser beyond its last four characters. The account ID and the site tag go as
  the query's variables and are ordinary settings the backup carries, with the site token a
  found tag came from. What comes back (paths, referrer hosts, countries, counts) is bounded
  and shown as text, a path as a link only on the site's own address.
  *Archive every link* of a note is the one press that sends a note's sources out: one
  link at a time it asks `archive.org/wayback/available` for the page's newest copy and,
  unless one under 30 days old is reused, `web.archive.org/save/` for a new one, over https
  with Azimut's user agent, timeouts, no redirect followed, answers read up to a bound, 10 s
  at least between two saves and the wait a 429 asks for (longer each time, then the run
  stops). Only the page's address goes, never a cookie, a key or the note, and Azimut
  never fetches the page itself. Once a page has its copy, the same press reads that copy
  back from `web.archive.org` as it was saved (`id_`, a bounded answer, the archive's own
  redirects only) for the title and the day the page states of itself, once per bookmark; a
  post on a walled site is cited by its account and day instead, read off its address. It runs on the case's queue from that press alone:
  reading its plan, its run, the note or the check asks nothing, and a run Azimut's
  closing cut short waits for the next press rather than going on at startup. Accepted
  risk, said in the dialog before the press: the Internet Archive learns the addresses a
  note cites and keeps a public copy of each; the links of internal passages go only when
  the analyst ticks them in.
  An icon imported as an SVG keeps, beside its PNG, a copy of its shapes that the HTML
  report, the web folder and the editor's chart write inline. It is rebuilt from an
  allowlist (nine shape elements, geometry and paint attributes, each value checked), never
  passed through, so no script, event attribute, `<foreignObject>`, `<use>`, `<style>`,
  `href` or `url(…)` survives; defusedxml parses it with the DOCTYPE and every entity
  refused, within 256 KB, 2,000 elements and 32 levels, and it is cleaned again when read
  back and when a backup restores it. A copy that would draw less than its PNG is not kept.
  An imported font is kept as it came, unlike an icon: fontTools reads its tables first,
  a collection or a web font is refused, 20 MB a file, and it is served only by the hash
  of its bytes from the library's own index. Accepted risk: the bytes the browser draws
  with are the analyst's file, which the browser's own font sanitizer reads again.
  Accepted risks recorded here: cleartext keys over
  localhost, the WordPress application password and the GitHub tokens readable by anyone
  who can read the workspace (as the API keys are), the hash-verified scraper updater,
  the release signing key (each binary trusts one Ed25519 public key for its own
  updates and the private half stays with the maintainer, off GitHub, so a forged update
  needs that key; the signing script also refuses a release file that is not the one its
  build job printed the digest of, so the publish job's movable actions cannot swap a
  binary in before it is signed; a lost key costs users
  one manual download of a release carrying a new key, and replacing a key that still
  exists takes a release signed with it that carries the next; a rehearsal points the
  check and the update at a stand-in for GitHub on this machine through
  `AZIMUT_UPDATE_SOURCE`, loopback only, the signature still required), Intel macOS staying on cryptography 48
  for want of later wheels (Azimut uses it for AES-GCM only, not the X.509 verifier its
  two open advisories concern), the release workflow's publish job
  running `softprops/action-gh-release` and `pypa/gh-action-pypi-publish` on mutable
  refs while it holds the PyPI OIDC identity (the branch ref is the form PyPA
  documents; every other action in the workflows is pinned by tag or by commit),
  the CLA workflow's write token on `pull_request_target` (it never checks out the
  pull request's code, its one action is pinned by commit, and the Actions policy that
  lets GitHub run that event names this one workflow),
  tile URL fetches (SSRF
  only matters if the localhost assumption breaks, and what a tile server answers is only
  ever read as a picture), and a download that fails
  saying only that the content is unavailable being retried with the stored
  browser session, so a merely deleted post gets the analyst's cookies — kept
  because a hundred-row press cannot stop on a question and the first attempt is
  always cookie-less. A sheet's link check refuses a literal loopback, private or
  link-local address on the first hop and on every redirect; a hostname that
  resolves to one is not looked up to find out, and what such a hop could learn is
  "this port answered" and never a body. A media download, a followed layer and a layer's
  icon given on the internet are never led to this computer or its network (`engine/reach.py`):
  each redirect, each address yt-dlp opens and each icon a followed layer names is looked at,
  its name resolved unless a proxy resolves it, while an address the analyst gave on their own
  network is followed as it is. A name that leads both to the internet and to this network is
  read itself and frees nothing else, and a layer that came as a file names no icon there.
  gallery-dl runs as its own program, so it is only kept off this computer's names, and a page
  or a JSON answer it brings back is never filed. Accepted risk: a name that changes its
  address between the look and the download, one that leads to a private IPv6 address
  (`fc00::/7`, which a tunnelling proxy answers with too), and what ffmpeg reads by itself
  of a stream. An OSA import is a stranger's file: its
  package is bounded and read by digest, its pictures decoded from a short list of
  formats under the pixel clamp, and a linked picture or footage is fetched only on
  the analyst's press, every hop's host resolved and refused unless all its
  addresses are on the internet (a host spelled as short numbers refused outright), the connection pinned to the address checked; where only a proxy resolves names,
  such a fetch is refused, the address not being checkable from this machine. The
  footage Download hands that checked link to yt-dlp or gallery-dl, held as Media's Download
  of a pasted link is: the link is shown before the press, and the answer never goes back to
  the file's author. An
  imported workbook is bounded on its
  compressed bytes and on the size its own directory declares once unzipped. An
  added map layer is the second untrusted archive and the first untrusted XML: a
  KML is parsed by `defusedxml`, which refuses an external entity and an expansion
  bomb, under bounds on size, feature count and nesting depth, and a KMZ is a zip
  checked for an escaping member name, its uncompressed total and its compression
  ratio before a byte of it is read. The browser never sees any of it — it is
  handed the parsed GeoJSON, with every description stripped of markup at the
  boundary rather than rendered. A layer's own icons are the one thing it can ask
  a third-party host for, on an explicit tick at import and never afterwards, and
  the accepted risk is bounded on both ends: what goes out is a per-image GET
  under a count, a size and a total cap, and what comes back is decoded, tinted,
  resized and **re-encoded here**, so an SVG carrying a script, a file pretending
  to be a PNG and a thumbnail that unpacks into a gigabyte are one refusal rather
  than three checks. The browser only ever loads PNGs this process produced, from
  localhost, keyed by content hash. Following a public Google My Maps uses
  `google.com/maps/d/kml?mid=…`, the KMZ rather than the `forcekml=1` conversion
  beside it: both carry the same placemarks, but the archive bundles the
  creator's actual icons as members of itself, while the conversion throws the
  pictograms away and points every style at one of three blank Google
  containers. It is undocumented, and is an
  accepted risk recorded here rather than one taken silently: SPEC §2 refuses the
  unofficial key-less endpoints of keyed services (the `mt1.google.com` case), and
  the distinction drawn is that this is the sharing mechanism the map's own
  creator switched on, not a way around a quota. It is fetched only when the
  analyst subscribes, presses Refresh, or switches the layer on for the first
  time in a session, when it asked to be re-read then. A layer received in a
  bundle is not re-read on switch-on, since its sender set that and chose the
  address; it waits for a Refresh pressed here. A case reopens on the layers it
  had on, drawn from their saved copy with no fetch, except one that stopped the
  last session while drawing, so a layer heavy enough to take the tab down does
  not take it down again on reload; a shape it stops answering in
  fails with a sentence
  rather than drawing nothing. A GeoConfirmed layer rides on those same three
  acts, plus one: its dialog reads the conflict list when the analyst opens it.
  Each read is GeoConfirmed's documented, key-less public API, through the
  backend and under a User-Agent naming the app, as it asks integrations to do;
  its `robots.txt` disallows `/api/` for crawlers, which a read the analyst asked
  for is not. The icons arrive inside the export, so they cost no request. The
  map's search bar answers from a bundled gazetteer and never reaches out on a
  keystroke; its geocoder layer
  waits for a pause, and a request the one-per-second pace cannot take is dropped
  rather than queued. Three things reach out on mount and no
  others. A look at a case's saves in its repository when that case opens, once the analyst
  ticked it for that case. The startup update check: opt-out, and read-only against GitHub's
  releases feed plus PyPI's JSON for the two downloaders, both governed by the
  same switch; with a plugin installed, GitHub also answers `packaging/plugins.json`,
  the newest version of the project's own plugins, compared here. With Download new versions automatically ticked (off by default, and
  greyed while that switch is off), a newer release's signed manifest and this system's
  binary follow from GitHub's release downloads; nothing installs until the analyst
  presses Install and restart. And the home page's map of the case, which fetches basemap tiles
  for the points the case already holds — through the same proxy as every other
  map, from the keyless unmetered provider only, so it spends no allowance and
  asks for nothing a case with no saved point would. Release notes are rendered through the Notebook's
  DOMPurify-sanitized Markdown renderer rather than as raw HTML. The capture
  extension is compared locally, so it is answered with the switch off — except
  the Firefox copy, which Mozilla signs and the browser therefore updates itself:
  it polls the release's update manifest on its own schedule, past any switch the
  app has, and is recorded here as an accepted risk for the only permanent
  Firefox install that exists. Horizon's buildings reach their hosts only while
  their switch is on: OpenFreeMap, the Géoplateforme's WFS, source.coop (the 3D
  BAG), NRW's OGC API, NYC Open Data, Overture's catalog and tiles, figshare
  (3D-GloBFP) and Google's public bucket (2.5D heights). A 3D-GloBFP grid,
  Google's heights or Overture's footprints are read only after the analyst says
  yes to their size. They are third-party binaries parsed locally (a zip, a
  shapefile, a PMTiles archive, a GeoTIFF), an accepted risk bounded by fixed hosts and readers
  that refuse what they do not know: zip members are written by their stem only,
  never by their path. Landmarks reads an area's map data only on the analyst's press. Its
  roads seen from space come with it, for a road clue: Meta's ML roads, range-read from one
  PMTiles archive on `rapideditor.org` by the reader Overture's tiles use; like every map host, it
  learns which area is read. Whether an app other than Rapid may read that hosting is not settled
  (§10), an accepted risk (owner's choice, 2026-12-21): **Meta's roads** in the Map data step is on
  by default and, off, asks that host nothing. Microsoft's road detections are read only from a country converted on the disk.
  The frame reader Find everything uses from above (IGN's FLAIR land-cover network, Etalab 2.0,
  98 MB) downloads once on a press from `huggingface.co`, over HTTPS and redirected only to Hugging
  Face's own hosts, checked against a pinned SHA-256; its PyTorch checkpoint is read by an unpickler
  that knows four names and refuses any other, written as ONNX and run by OpenCV, nothing else kept. An
  OpenStreetMap country pack comes from Geofabrik (`download.geofabrik.de`): its list and
  sizes are read on a press, each pack downloads on a press of its own with its size said
  first, is checked against Geofabrik's checksum, and is parsed locally by a reader that
  refuses a block it does not know. The list and each checksum are read over HTTPS only;
  Geofabrik sends a pack itself over plain HTTP from its own redirect, and the checksum
  vouches for its bytes. Packs are kept under the workspace's cache, held under a budget
  at opening and deleted on a press. Landmarks also runs the Overpass QL and the regex filters
  the analyst pastes or writes, locally, over the map already loaded. That is an accepted risk,
  bounded by these caps:
  - a query: 50,000 characters and 500 statements once shortcuts are expanded;
  - a run: one at a time, 60 s and 30M steps, stoppable between steps;
  - memory: about 0.7 GB beyond the loaded map;
  - a regex: no repetition nested in a repetition or over alternatives, at most two of varying
    length, counts up to 100, patterns up to 200 characters.
  A single regex match or array step can't be interrupted; the caps keep each one short.
  A plate's Sentinel-2 cloudless ground reaches EOX's tile
  server (`tiles.maps.eox.at`) only once the analyst picks it, through the same proxy
  as every basemap; the years it offers and their licences are answered by the app. Remote images embedded in a
  Notebook note contact their host whenever the note opens; Notebook warns
  about that behavior and local Case media avoids it. A link pasted into a note
  is filed as a bookmark only on a press, titled from its own address: nothing
  is fetched. Notebook diagrams are the
  one markup DOMPurify does not clear: Mermaid draws its SVG into the note
  after sanitizing, under its own `strict` level, which escapes labels and drops
  click handlers. A note's page preview renders the same PDF in memory, one at a
  time and bounded like an export, and writes nothing; a template's preview has no
  case and reads no case file. The typefaces a note can print in are served
  read-only from a fixed list (`/api/notes/fonts`), with no path taken from the
  request. A JPEG goes into a note's PDF without its EXIF, GPS, XMP and IPTC
  blocks. A note's HTML report is one file that loads nothing: its own policy allows
  `data:` addresses only, every picture in it is encoded again without its metadata, a
  clip is copied without its container's, its diagrams are SVG cleaned of script, event
  handlers, `foreignObject` and any reference leaving it, and the Page pane's copy is
  answered under a sandboxing policy. A note's web folder is the same page laid out as
  files to put online, the public edition only: its policy (`notes_web.folder_csp`) lets
  it load its own files and nothing else, no inline script, styles inline as the HTML
  report has them; no `data:` media; the address typed for it is checked at the edge
  (https, no credentials, no `?` or `#`, 300 characters) before it is printed in the
  head; the folder is written beside the notes, swapped in by renames, and nothing is
  sent anywhere from the app. Once published it is public, which the app and the folder's
  how-to both say. A library exported for reading (`engine/libraryexport.py`) is such pages
  sharing one folder, zipped, under the same policy, with no live map and nothing counted, its
  search's words a script of its own since a page read from the disk fetches nothing; its pages
  link to one another by names drawn from the notes' titles, never a record's id. Accepted risk
  (2026-12-20): opened from the disk, `'self'` covers every local file the browser lets a page
  read, not the folder alone; the pages name only their own files and nothing reaches the network. A page holding a map is the one page whose policy reaches past the
  folder, to OpenFreeMap's one host (`tiles.openfreemap.org`, `connect-src` and `img-src`)
  for its live map's style (its dark one for a map whose base is dark), tiles, glyphs and
  sprites: the readers' browsers reach it when
  they read the page online, Azimut itself never does, and the export dialog says so once
  with a tick to keep the maps offline. MapLibre runs from the folder's own files, its
  worker one of them (no `blob:`). A map whose block names its imagery (`imagery: sentinel`
  or `esri`) streams it the same way, so its page's policy also lets in that one host, EOX's
  `tiles.maps.eox.at` or Esri's `services.arcgisonline.com` (`notes_web.live_csp`, no other
  host ever), and Azimut fetches none of it; the HTML file and the PDF keep the ground filed
  on the put's press. Sentinel-2 cloudless is filed only as a note map's ground, credited as a
  year's mosaic, not a day, and Satellite still refuses it as a capture. A map page (a web map) whose look names the
  analyst's own GoatCounter site adds that one host, `https://<code>.goatcounter.com`, to
  its web folder's `img-src` and `connect-src`, for its own small script (`reader.count.js`)
  to count the visit with GoatCounter's pixel, no cookie, and read the count back; the
  readers' browsers reach it, never Azimut, the single HTML file never holds it, and a
  page with no code set has neither the host nor the script. A site that counts its readers
  (Settings › Website) carries the same on every page it publishes and on its default home,
  the site's code serving where the page names none. Accepted risk (owner's choice,
  2026-11-21): Cloudflare Web Analytics, a third-party script, opt-in and cookieless, is
  loaded by every page of such a site before `</body>` from
  `https://static.cloudflareinsights.com/beacon.min.js`; the page's policy then lets in
  exactly `https://static.cloudflareinsights.com` (script) and `https://cloudflareinsights.com`
  (connect) and nothing else, the readers' browsers reach them and Azimut never does, and
  with the count off a page has neither host nor script. Its site token is printed in every
  page, so it is no secret and travels in the settings backup. A map's base
  other than its imagery (a street, topographic or dark map) is filed by Azimut from
  OpenStreetMap or OpenTopoMap on the press that picks it, as a capture is, and its page
  fetches none. Accepted risk (owner's choice, 2026-11-18): a
  public HTML report may carry Esri and Google imagery, its credit kept beside the
  picture and in its lightbox, and a note's map on Esri is the analyst's call (owner's
  choice, 2026-11-20): the card says once and the check before a public export says again
  that Esri's terms limit reuse, never refusing it; a Street View or Yandex capture is warned about once by
  the check before export and never refused. Decoded note pictures are kept between renders in a
  cache capped at 40 entries and 64 MB, and the preview's lighter copies (re-encoded,
  so with no metadata either) in one capped at 400 entries and 96 MB. Three routes take a picture drawn in the
  browser back: the note PDF export, whose request, diagrams and decoded total are
  bounded before
  rendering, every diagram read as an image and the note's own text re-read from
  disk rather than trusted from the request; the analysis plate, bounded the
  same way and inspected before it is written, since a plate lands where documents
  are opened — it must start as an SVG and carry no script, event handler,
  embedded document or reference leaving the file; and saving a proof, which posts
  the composer's rendered export and the images pasted into it, bounded as a
  request and again as a decoded picture. A map plate's export is bounded as a request
  too; a played plate's pictures come first in bounded batches, are checked by their
  header (a PNG or a JPEG, bounded in pixels) and kept on disk as they came under a
  random token, so ffmpeg is what decodes them; the export, a Stop or 15 idle minutes
  lets them go. Every body the browser assembles whole —
  a table, a note, a picture — is refused by size before it is parsed, and the
  routes are not trusted to a list: `tests/test_hardening.py` walks them.
  Case imports extract only unique, non-symlink members declared
  by the manifest and matching its SHA-256, and refuse a database holding a table, an
  index, a view or a trigger a fresh one does not, SQLite's statistics aside
  (`bundles.expected_objects`). What could
  run when opened (a program, a script, an installer, a shortcut, a document with macros)
  and a file named as a picture, a video or a sound that is none, read from its first 64
  bytes (`engine/filescreen.py`), the scripts of the case's own exported web folders
  aside, are listed before the import and left out of it unless
  the analyst keeps them. Accepted risk: a kept file is written as it came, with no mark of
  where it came from, and a disguised file is judged by its first bytes only. Password-protected bundles seal the
  complete ZIP with chunked AES-256-GCM and a scrypt-derived key; filenames stay
  encrypted and the password is never persisted in a job. Import temporarily
  stages a decrypted ZIP inside the incoming case directory. Imports validate
  declared and actual sizes, reserve filesystem headroom and warn above 10 GiB;
  downloads and generated files still have no app quota.
- **Plugins** (`plugins.py`, `pluginsign.py`) run with the app's rights, and only when
  signed by a key in `pluginsign.TRUSTED_KEYS` (`scripts/sign_plugin.py`, the private key
  kept off GitHub): a file changed since signing refuses one, its Python runs from the
  checked bytes, and nothing runs until Settings › Plugins switches it on. Accepted risks:
  a signed plugin is trusted whole; Azimut being AGPL, a fork can drop the check, so the
  signature protects users and is not DRM. Details in [PROGRAMS.md](PROGRAMS.md#plugins).
  Install Scout and Update fetch the plugin from osintmethat.com, on that press alone
  (`officialplugins.py`): the address is in the code, the size is capped, and the same
  signature is required.
- **A map in a note** (`api/notemaps.py`, `engine/notes_maps.py`) fetches the same imagery
  tiles a capture does, once, on the press that puts it, to file its ground and its
  close-ups as captures of the case. The HTML page and the PDF made from the note never
  fetch anything: the page's map is the filed ground under SVG, its data JSON that is
  never run. An offline put writes the map with no ground rather than trying again later.

## 10. Open questions

- Source reliability sits on the `bookmark` or the `account` cited. Reopen it the day
  a source is neither: a paper document, a testimony.
- Déjà Vu community index: needs infrastructure and moderation; out of scope
  until v5.
- Name/handle availability: GitHub org/repo `azimut`, x.com handle, domain.
- May a public app run the analyst's own Claude Code on their plan, as the chat
  in the tab would? Claude Code's terms let a user sign in to the unmodified
  binary and ask products to use API keys; ask Anthropic before it ships.
- Meta's ML roads: may an app other than Rapid range-read the archive `rapideditor.org` hosts? Asked
  `osm@meta.com` on 2026-12-21.
