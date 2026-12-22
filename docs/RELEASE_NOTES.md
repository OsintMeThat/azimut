# Azimut v0.3.5

Azimut is a local OSINT workspace: media, geolocation work, proofs and notes in
one portable case folder, on your own machine.

## In short

- **Landmarks, in beta**: draw the ground a photo shows as seen from above, and the
  map ranks where in an area it fits best.
- **Read your case as a library**: put your notes on shelves, read them as pages, and
  send the whole library out as a website that opens offline.
- **Watermarks on proofs**: your words or your logo, across the page or laid once.
- **Geolocations in and out**: an open format, OSA, carries proofs to other tools and
  brings another analyst's leads into your case.
- **Plugins, and Scout**: Azimut loads plugins signed by the project's key. Scout, the
  first, is an assistant you ask in your own words.

The details follow, by what you do with them.

## Landmarks, in beta

- A new tab of the Map, for places with no skyline to read: plains, towns, coasts, and
  frames a drone took looking down.
- For a ground photo, draw what it shows on a sheet in metres: roads, buildings, water,
  a tower. Rough distances are enough. A drone frame is traced on itself, as the map it
  is.
- Draw the area to search. The map ranks the places the whole drawing fits, which way
  the photo faced, and says how the drawing was off at each.
- **Pattern** needs no picture: it lists things that stand together, such as a filling
  station near a railway bridge. Overpass filters and scripts run on your computer.
- **Look closer** opens the imagery where each thing should stand, for you to say yes or no.
- An area's map data loads on your press, from OpenStreetMap, Overture and ESA
  WorldCover. Roads seen from space, by Meta, fill in where the map is thin; the
  **Meta's roads** switch turns them off.
- It ranks places and never says one is found. Its search is still being tuned, so
  check each place on the imagery.

## Read your case as a library

- The Notebook has two sides, **Write** and **Read**. Read shows each note as the page
  it prints, its shelves beside it, the previous and next note a press away.
- A library is your own order to read the case in, and a case holds as many as you
  want. **Arrange** puts notes and whole folders on shelves, by dragging or from the
  keyboard. It moves and changes no note.
- A shelf can follow a folder, so its next notes land there on their own. Other new
  notes wait in **To file**.
- **Export** writes the library as a website in a zip: a cover, its shelves and a
  search through every page, read offline in any browser. It says first how many
  passages marked internal it would hold.
- Ctrl+F finds words in a note, written or read.

## Watermarks on proofs

- In Geo Proof's Style tab, add words or your logo, as many as you want. **Repeat**
  fills the page, so they are hard to crop out; **Once** lays one that you drag into
  place.
- Size, opacity, angle, spacing and colour are yours. Templates carry them. A post's
  own published picture never gets one.

## Geo Proof

- A callout or a view cone drawn over a zoom inset now belongs to it: it shows in front
  and follows the inset when you move it. A blur drawn there hides the detail itself.
- **Line ends** gives an arrow, a line or a curve another head and tail: plain, filled
  arrow, open arrow, dot or bar.
- A new proof, a new template and a figure now carry the Azimut mark. One press on
  **Azimut mark** in Style takes it off, and proofs already saved keep what they had.
- The Azimut mark can be dragged anywhere on a proof, and its **Outline** made stronger
  for a pale picture.
- What you draw over a zoom inset is still there when you open the proof again. 0.3.4
  saved it and then left it out, so those marks come back unless the proof was saved
  since without them.

## Notes

- The case's home page has a **Notes** button.
- The note toolbar has a numbered list. A list button works on every selected line, and a
  callout holds them all.

## Geolocations in and out

- **Export OSA…** saves a proof, from its ⋯ menu, or the whole case, from the case menu,
  in OSA 0.5.0, an open format other geolocation tools read. Its files go with it if you
  want.
- Drop a `.osa.json` or `.osa.zip` on Media to bring in someone else's geolocations.
  Each joins its footage as leads for you to check, with its proof pictures, and never
  as a proof. Importing it again updates them and keeps your edits.

## Plugins and programs

- Settings › Plugins installs a plugin from its `.zip`. Azimut loads only a plugin
  signed by the project's key, checks its files each time, and stops it on a switch.
  None comes with it.
- [Scout](https://osintmethat.com/azimut/#scout) is a free plugin you download separately. It
  reads the case, checks a place, drafts a proof and teaches the tools, on your own
  Claude or ChatGPT subscription. What it adds is marked, with an Undo.
- A plugin can sit beside any web page, in a tab next to the note in the extension's side
  panel, in Chrome and Firefox. The full Scout does.
- What a program or a plugin writes in a case shows in the open tab without a reload, in
  the note you have open too.
- Programs driving the local API: every route of 0.3.4 answers as before.
  `GET /api/health` now lists `features`, and there are new routes for libraries, OSA,
  Landmarks, a road sweep, a skyline rank, positions measured from a video and a fit
  check. `docs/PROGRAMS.md` explains the ones made for programs.

## Fixes and safety

- A media download or a followed layer given on the internet can no longer be led by a
  site to a page of this computer or its network. An address on your own network works
  as before, but a layer added from a file no longer takes its icons from there.
- When a downloader brings back a web page or data instead of a file, nothing is filed.
- A layer exported as KML after a diagram was drawn on the page opens again, 0.3.4's
  files too.
- A timeline chart finds its end column by its days, whatever language its header is
  in, and keeps its words when another column is fuller.
- The library that cleans pasted and imported HTML is updated, with its security fixes.

## Install or upgrade

**From 0.3.4**, the downloaded app updates itself if you ticked **Download new versions
automatically**: press **Install and restart** when it says the version is ready. The
previous version stays beside the new one.

Otherwise, download the ready-to-run file for your system and put it in place of your
old one. It includes the interface, `ffmpeg` and the PDF fonts.

| System | File |
|--------|------|
| Windows x86_64 | `Azimut.exe` |
| macOS, Apple Silicon | `azimut-macos-arm64` |
| Linux x86_64, glibc 2.38 or newer | `azimut-linux-x86_64` |

On Intel Macs (macOS 14 or newer) and older Linux distributions, install the
Python package instead: `pipx install azimut`, or `pipx upgrade azimut`.

The downloads are unsigned, so your system warns you the first time. On macOS,
run `chmod +x` on the file first. The README gives the steps for each platform.

The capture extension changed. Chrome, Edge and Brave update it from Settings →
Capture extension. Firefox updates the signed add-on by itself; for a new install,
open `azimut-capture-0.3.5.xpi` from this release in `about:addons` → gear menu →
**Install Add-on From File**.

Your cases open as they are, and older bundles still import.
