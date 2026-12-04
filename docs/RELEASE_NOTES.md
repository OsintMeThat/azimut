# Azimut v0.3.5 (not released yet)

## Changes for programs that drive Azimut

Defaults are unchanged. `features` in `GET /api/health` says which of these this
Azimut has.

- `GET /api/health` answers `features`, the sorted names of what a program may
  probe for: `capture-locate-option` and `tiles-no-climb`.
- `POST /api/cases/{case_id}/satellite/capture` takes `locate`: `false` files the
  capture without the country lookup, unlocated until the Locate pass. The
  `screenshot`, `oblique` and `figure` routes take the same field.
- `GET /api/tiles/{provider_id}/{z}/{x}/{y}` takes `climb`: with `climb=false` a
  gap answers 404 with `X-Azimut-Gap` (`missing` or `beyond-native`) instead of a
  magnified parent, and no parent is fetched.

# Azimut v0.3.4

Azimut is a local OSINT workspace: media, geolocation work, proofs and notes in
one portable case folder, on your own machine.

## In short

- **Your notes, as finished reports**: write as it will read, cite the case with
  `@`, and get a PDF, an offline web page or an article.
- **Interactive maps and charts**: your layers as a web map readers play day by
  day, and fifteen kinds of chart drawn as you fill them.
- **Your own website**: publish a note to your own free site on GitHub Pages in
  one press.
- **For review**: send an article to osintmethat.com, get feedback, and see it
  published under your name if it passes.
- **Geolocate a video, then post it**: one proof per scene, threaded by Post as X
  or Bluesky shows it.
- **Updates in one press**: Azimut can get each new version ready; installing it
  stays your press.

The details follow, by what you do with them.

## Reports from your notes

- The Notebook opens on note cards with a search through their words. A note is
  written on its drawn page, with no Markdown: a bubble on selected words, a
  handle on every block, one insert menu, and tables that take a spreadsheet's
  paste.
- `@` cites anything in the case, `/` adds a block, and passages can be callouts
  or tasks. A note stays beside every tool or opens in a tab of its own.
- While a note is pinned, each tool's Add puts what it shows into it in one
  press: a map view, a proof, a frame, a table, a plate page. Every picture is
  filed and credited, and the add can be undone.
- `/post` draws a post from X or Bluesky in the note's own look, kept in the case
  with the proof it is geolocated by.
- A note prints as Plain, Report, Brief or Journal, on A4 or Letter, with a cover
  page of your own, contents, TLP marking, your logo and a handwritten signature.
  Its pages show beside it while you write.
- Passages can be marked internal. A report then prints as an internal or a public
  edition, every PDF is kept with its fingerprint, and the correction line between
  two public editions is drafted for you.
- Every picture is credited from what the case recorded. A report ends on numbered
  sources a reader can check: the archived copy, dates, SHA-256, and where to look
  at a capture's imagery.
- **Ready to publish?** lists what a note still needs before it leaves (a picture
  with no credit or alt text, a link never archived, the marking) and fixes what it
  can in one press.
- A note also writes one HTML page that reads offline, with swipes, clips,
  zoomable pictures and its sources on hover, laid out as an article or a story.
  It goes out as a folder ready to host, or to WordPress as a draft.
- Fourteen ready report templates, five of them showcases with their figures set
  up. **Open the example case** shows them filled in, in a fictional case made
  offline from public-domain photographs.

## Maps, charts and diagrams

- A web map is a note that is your own layers on a page of their own. Readers play
  the days, step from place to place, hide a layer or find a mark.
- A note's map reads day by day too: offline in the file, live once hosted, a
  picture in the PDF.
- Fifteen kinds of chart, each started from a form and drawn as you fill it, in
  the case's colours, saying "at least" where a count is a floor. Charts, a map
  and key figures lay out as an infographic.
- Flows, networks, organisations, timelines, mind maps and sequences are made from
  a form too, or from the Graph and the case's dated events, with plain Mermaid
  underneath.
- A chart's or a map's look keeps as a template, without the case's data.
- Sheets read days and numbers written in 113 languages, and a sheet whose rows
  have places goes on the map as a layer in one press.

## Your own website

- A note publishes to your own free site on GitHub Pages in one press. The site's
  home, lists, feed, sitemap and map of places keep themselves up to date, and
  only files Azimut made are ever written.
- Settings › Website is the site's hub: its name and logo, categories, your own
  header and footer, upkeep, and reader numbers from GoatCounter or Cloudflare
  Web Analytics, read on a press.
- An article can name its own author and picture, can link its words to a web map
  of the case, and can stay Unlisted, out of search engines.

## Send your article for review

- **Export › For review** writes one note as an Azimut file holding only what its
  public page needs, never the rest of the case, signed with the name and picture
  you give.
- Send it from osintmethat.com/contribute. People read it and give you feedback;
  if it passes, it goes online under your name.

## Geolocate a video, then post it

- Mark each place a video shows as a scene in Inspect. While a scene is being
  geolocated, the Geolocating pill gathers its captures and frames, and the map
  drops numbered leads in the scene's colour.
- **Make the proof** turns a scene into a proof. Geo Proof walks a clip's scenes,
  and stamps small 3D vehicle models turned and tilted to match the picture.
- **Post** is the new name of Geo Report. It saves itself, keeps drafts, ready and
  posted posts apart, threads a video's proofs in four orders, and previews the
  thread as X or Bluesky shows it.
- On the map, a file's mark plays it in its card, and places and proof points can
  be moved by hand.

## Updates in one press

- Tick **Download new versions automatically**, in the new-version window or in
  Settings → System. It is off until you tick it.
- Azimut then fetches each new release from its GitHub releases only, keeps it
  only if it carries the project's signature, and tries it once. Nothing installs
  until you press **Install and restart**, which waits for downloads and background
  work to finish.
- The previous version stays beside the new one, named after its version (for
  example `Azimut-0.3.4.old.exe`), in case you need to go back. Cases and settings
  are not touched.
- A copy in a folder it cannot write to, such as Program Files, keeps the manual
  download. A `pip` install keeps its own command.

## And also

- **Detect** reads a routine's passes as a dashboard of counts and spots, catches
  up on the passes it missed, and puts them in a note as charts.
- **Collage** makes a panorama from a video pan.
- **Inspect** searches a zone drawn over a picture or a frame on the reverse-search
  engines.
- **Horizon** shows the photo over the live terrain, locked together or side by
  side.
- **Align** runs the line through two things lined up in a picture on past them.
- **Sun and moon** reads a shadow on the imagery: click the foot of something, then
  the tip of its shadow, and it gives the hour and how tall it stands.
- **Map plates** gain a Layers tab, and bring the case's comparisons, proofs and
  footage in from Add › From the case.
- **Media** shows the files nothing in the case uses, and every delete lists what
  it takes before it runs.
- **Your own fonts**: import them once in Settings › Fonts and set proofs in them.
- The **capture extension** opens in one press what the page is for, and holds the
  note in a folding panel.
- Eleven accent colours, and menus and dialogs that move briefly and quietly.
- A **Tip** button in the top bar offers a tip, feedback and a problem report.
- The `?` guide walks seven journeys on the real screens.

## Fixes and safety

- A bundle from someone else is checked before it imports: a case database holding
  what Azimut never makes is refused, programs or disguised files are named and
  left out unless you keep them, and the sender's work queue and Trash stay behind.
- Publishing puts Azimut's home page online before any article, never over your
  own.
- Geo Proof no longer freezes in Firefox under the pointer, and a page with blur
  boxes stays quick after an edit.
- The capture extension no longer types the pictures' alt texts into X or Bluesky,
  where it often missed and warned. Each text keeps its **Copy** in Post.

## Install or upgrade

Download the ready-to-run file for your system and run it. It includes the
interface, `ffmpeg` and the PDF fonts.

| System | File |
|--------|------|
| Windows x86_64 | `Azimut.exe` |
| macOS, Apple Silicon | `azimut-macos-arm64` |
| Linux x86_64, glibc 2.38 or newer | `azimut-linux-x86_64` |

On Intel Macs (macOS 14 or newer) and older Linux distributions, install the
Python package instead: `pipx install azimut`.

The downloads are unsigned, so your system warns you the first time. On macOS,
run `chmod +x` on the file first. The README gives the steps for each platform.

**From 0.3.3, update by hand this once.** Download the file above and put it in
place of your old one. On Windows the program is now called `Azimut.exe`: replace
the old `azimut-windows-x86_64.exe`, and point your shortcuts at the new file. From
0.3.4 on, Download new versions automatically does the rest.

The capture extension changed. Chrome, Edge and Brave update it from Settings →
Capture extension. Firefox updates the signed add-on by itself; for a new install,
open `azimut-capture-0.3.4.xpi` from this release in `about:addons` → gear menu →
**Install Add-on From File**.

Your cases open as they are, and older bundles still import.
