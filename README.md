<p align="center">
  <picture>
    <source
      media="(prefers-color-scheme: dark)"
      srcset="https://raw.githubusercontent.com/OsintMeThat/azimut/main/docs/media/lockup-dark.svg"
    >
    <img
      src="https://raw.githubusercontent.com/OsintMeThat/azimut/main/docs/media/lockup-light.svg"
      alt="Azimut"
      height="52"
    >
  </picture>
</p>

<p align="center"><b>The OSINT workspace that runs on your machine.</b></p>

<p align="center">
  <a href="https://pypi.org/project/azimut/"><img alt="PyPI" src="https://img.shields.io/pypi/v/azimut?color=e8a33d"></a>
  <a href="https://pypi.org/project/azimut/"><img alt="Python versions" src="https://img.shields.io/pypi/pyversions/azimut"></a>
  <a href="https://github.com/OsintMeThat/azimut/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/OsintMeThat/azimut/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/OsintMeThat/azimut/blob/main/LICENSE"><img alt="License" src="https://img.shields.io/badge/license-AGPL--3.0-4c6ef5"></a>
  <a href="https://github.com/OsintMeThat/azimut/releases/latest"><img alt="Platforms" src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-6b7280"></a>
</p>

<p align="center">
  <picture>
    <source
      srcset="https://raw.githubusercontent.com/OsintMeThat/azimut/main/docs/media/demo.avif"
      type="image/avif"
    >
    <img
      src="https://raw.githubusercontent.com/OsintMeThat/azimut/main/docs/media/demo.gif"
      alt="Azimut 0.3.5: the globe under the name and the fall to a photo of an aircraft standing over Death Valley, the sun moved in Horizon until the shadows match, taxiways, roads and a building drawn in Landmarks and found on the map, the Scout plugin trying to break the answer and drafting the proof, a library read like a book, Scout beside a web page checking a claim and finding where a post's photo was taken, then Timeline, Graph and Map plate"
      width="900"
    >
  </picture>
</p>

## Install & run

```bash
pipx install azimut   # isolated app install; plain `pip install azimut` also works
azimut                # starts on http://127.0.0.1:8477 and opens a browser tab
```

Starting Azimut a second time opens the one already running. If another program
holds port 8477, Azimut takes the next free port, and the capture extension needs
that address in its options. Settings → Capture extension shows which.

No Python? Every release attaches a self-contained binary for Windows, macOS
(Apple Silicon) and Linux on the
[Releases page](https://github.com/OsintMeThat/azimut/releases). Download it, run
it, and it opens in your browser.

Your cases and settings live under `~/Azimut`, outside the app: upgrading or
removing Azimut leaves them alone. [Install in detail](#install-in-detail) covers
the binaries' first-run warnings, building from source and the development loop.

## What Azimut is

A local OSINT workspace for reviewing media, building geolocation proofs and
keeping case notes together. It is built for open-source investigators,
journalists and researchers. Each case is a plain folder that can be reopened,
archived or shared.

*The name is the French word for azimuth, the compass bearing you sight along
to fix a point on the map.*

| Tool | What it does |
|------|--------------|
| **Timeline** | The case on a time axis, where an event is one dated line with `@` mentions and the ruler reads in any zone or at a saved place. |
| **Board** | The case as an index of people, accounts, places and things, each with how many events name it and when, filtered by values taken from the case. |
| **Graph** | The same case drawn as clustered nodes and verb-labelled edges, exported with its question, period and legend as an SVG or PNG plate. |
| **Sheet** | The case's CSVs in a plain grid, where typed columns, worklists and declared sheets promote into entities, places and dated statements. |
| **Media** | Import local files or download by URL (X, Telegram, TikTok, Instagram and more via yt-dlp and gallery-dl), each kept as a clean local file with metadata and a SHA-256. |
| **Files** | Every saved artifact in one Finder-style view of your folders, not just media: select several, drag them into a folder, search across the lot. |
| **Reverse Search** | Prepare an image or a video frame for keyless reverse-image services, which the capture extension opens with the picture already in them. |
| **Inspect** | Reads any photo or video closely with sharpest-frame capture, frame adjustments, editable crop and ELA hints, all kept with the file as you work. |
| **Collage** | Lays out frames and images from any number of files on one canvas, with per-piece warp and crop and auto-stitch for panoramas. |
| **Satellite** | Coordinates or a place name become an imagery crop over Esri, OSM, the Wayback archive, Sentinel-2 or Sentinel-1 radar, with measures that read bearings, range rings, view cones, alignments, heights from shadows, lines of sight and viewsheds, a 3D relief view, stacked overlays, your own KML, GeoJSON or GPX layers (followed over time if you want, so a moved front line keeps where it was), and AOI grids for area review. |
| **Horizon** | Stand anywhere and see what the eye sees: ridges, relief or imagery out to 150 km with the curve of the Earth, summit names, the sun and moon against the ridges, and whether a point is in sight. |
| **Landmarks** | Draw the ground a photo shows as if seen from above, distances rough, or trace a drone frame as a map, and the map ranks where in an area it lies best and which way the camera faced; Look closer checks the imagery where each thing should be. |
| **Compare** | Links two dated map views for side-by-side, swipe, fade or blink, with Difference highlights and ground-anchored notes that follow both maps. |
| **Detect** | Sweeps drawn areas of Sentinel-2 and Sentinel-1 radar for vessels, fires, construction, burn scars, floods and other changes, and only a candidate you keep becomes a case pin. |
| **Coords & Sky** | Converts coordinate formats, opens map links, and reads the sun and moon at that point on a date, computed offline. |
| **Geo Proof** | Composes annotated case panels into a proof, from a house style or a published post, with your watermark over it if you want, and exports `proof.png` plus a re-editable spec, or an OSA file other tools read. |
| **Post** (formerly Geo Report) | Turns a proof into a prepared thread for X or Bluesky, with coordinates, attribution, character counts, media and a Markdown case note, or a reply under the source post; also a map plate or a free post with its own pictures. |
| **Map plate** | Lays a page out round the case's maps, with a legend, scale, north, inset, labels and credits, and exports it as a PNG, a print PDF, or a layer followed over time played through its days as a video. |
| **Notebook** | Notes written in place, citing the case with @ and adding blocks with /, callouts and tasks, pinned to the side of any tool or in a tab of their own, found by their words, started from templates, read as pages from libraries you arrange, and exported to PDF, a web page or an offline website. |

Under the hood: reusable proof and thread templates, per-case SQLite with a
bounded catalog, a durable one-worker thumbnail queue, the map-capture browser
extension, and cross-platform binaries with a bundled ffmpeg.

Every tool works one-shot (a scratch session, no setup) or inside a case, a
plain directory holding the whole investigation.

## New in v0.3.5

- **Landmarks, in beta.** Draw the ground a photo shows as seen from above, distances
  rough, or trace a drone frame, and the map ranks where in an area it fits best. For
  the places with no skyline to read.
- **Read your case as a library.** Put notes and folders on shelves, read each note as
  the page it prints, and export the library as a website in a zip that opens offline.
- **Watermarks on proofs.** Your words or your logo over a proof, repeated across the
  page or laid once.
- **Geolocations in and out.** Export OSA… saves a proof or a case in an open format
  other geolocation tools read, and a file dropped on Media brings another analyst's
  geolocations in as leads to check.
- **Plugins.** Settings › Plugins installs a plugin signed by the project's key. None
  comes with Azimut. The first, [Scout](https://osintmethat.com/azimut/#scout), is an
  assistant on your own Claude or ChatGPT subscription, one press away in its bubble.
- Also new: Ctrl+F in a note, and new routes for
  [programs that drive Azimut](https://github.com/OsintMeThat/azimut/blob/main/docs/PROGRAMS.md).
- A download or a followed layer is never led by a site to this computer or its
  network.
- Existing cases open as they are, and older bundles still import.

## Cases on disk

Inside a case, Azimut owns only the `azimut/` directory. `README.txt` explains
the boundary; anything else at the case root is yours and travels with the case
bundle.

The workspace root stays equally readable: permanent case folders sit directly
under `~/Azimut`. Azimut keeps scratch sessions, bundles, settings, runtime
tools and tile caches under the hidden `~/Azimut/.azimut/` directory. Settings →
Storage moves the workspace anywhere you like, including an external drive, or
adopts one you moved yourself. The old copy is kept until you delete it.

The Case Doctor checks case integrity, including the derived Timeline index. It
only changes a case after you choose a repair, and states what a database rebuild
cannot recover before it starts.

## Install in detail

Azimut runs in a normal browser tab (Firefox/Chrome); there is no separate
window. Closing the terminal it prints its URL into stops the app.

Update with `pipx upgrade azimut`, remove with `pipx uninstall azimut`. Your
cases and settings live under `~/Azimut`; upgrades and uninstalling the app do
not remove them. Delete `~/Azimut` manually if you also want to remove the data.

### Ready-to-run binary (no Python)

Each release attaches a self-contained binary per OS. Download it from the
[Releases page](https://github.com/OsintMeThat/azimut/releases) and run it; it
opens Azimut in your browser.

| OS | Asset |
|----|-------|
| Windows | `Azimut.exe` |
| macOS (Apple Silicon) | `azimut-macos-arm64` |
| macOS (Intel, 14+) | No standalone binary; install with `pipx` or `pip` |
| Linux (glibc 2.38+) | `azimut-linux-x86_64` |

The Linux binary needs glibc 2.38 or newer: Ubuntu 24.04, Debian 13, Fedora 39
or later. On an older distribution (Ubuntu 22.04, Debian 12, RHEL 9), install
with `pipx` instead.

First run, the binaries are **unsigned**, so the OS warns before letting them
open:
- **macOS**: a browser download is neither executable nor trusted yet. In
  Terminal, from the folder it landed in:
  ```bash
  chmod +x azimut-macos-arm64
  xattr -d com.apple.quarantine azimut-macos-arm64
  ./azimut-macos-arm64
  ```
  Instead of `xattr`, you can open it once and allow it in **System Settings →
  Privacy & Security → Open Anyway**.
- **Windows**: SmartScreen shows "Windows protected your PC"; click **More
  info** → **Run anyway**.
- **Linux**: mark it executable with `chmod +x azimut-linux-x86_64`.

On startup, Azimut asks GitHub for a newer release and PyPI for newer
downloaders by default. When a release is out, **Download for** your system
fetches its binary straight from the release, and Azimut then lists the steps:
quit Azimut by closing its console window, put the new file in place of the old
program, make it runnable as above, and open it. Settings can disable that check,
and **Settings → System → Check for updates** runs it manually. With a plugin installed, the
same check reads the newest versions of the project's own plugins from its GitHub repository,
says once that one is out, and offers it in Settings → Plugins. To uninstall,
delete the binary. Either way `~/Azimut` stays put, so cases open unchanged.

Ticking **Download new versions automatically** in that pop-up (or in Settings →
System, off by default) has the binary fetch each new release beside itself, check
the project's signature and try it once. Nothing is installed until you press
**Install and restart**: Azimut then swaps the program in place, opens again on the
new version and keeps the previous one beside it, named after its version (for
example `Azimut-0.3.4.old.exe`): the file to rename back if a new version will not
start. Only that one is kept. A binary in a folder it cannot write to, such as
Program Files, keeps the manual download.

The downloadable binaries bundle a static **ffmpeg** (and ffprobe), so video
thumbnails, frame scans, video enhancement, and downloads that merge separate
audio+video streams work out of the box. If you `pip install azimut` instead,
put ffmpeg on your `PATH` for those features. Everything else works without it.
The binaries carry the bundled build's license notice and texts, readable from
**Settings → System**; see also [ffmpeg.org/legal.html](https://ffmpeg.org/legal.html).

### From source

Requires Python 3.11+ and Node.js 22.13+ for the frontend build.

macOS and Linux:

```bash
git clone https://github.com/OsintMeThat/azimut && cd azimut
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cd frontend && npm ci && npm run build && cd ..
.venv/bin/azimut
```

Windows PowerShell:

```powershell
git clone https://github.com/OsintMeThat/azimut
Set-Location azimut
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
Set-Location frontend
npm ci
npm run build
Set-Location ..
.venv\Scripts\azimut.exe
```

Rebuild and relaunch the local app with the cross-platform helper:

```bash
python3 scripts/relaunch.py       # macOS / Linux
py scripts\relaunch.py            # Windows
```

The tool rebuilds the frontend, stops the previous Azimut instance started
through the same tool, and launches the fresh build. It never kills unrelated
processes by name. Use `--no-browser` to keep it from opening a new tab, and
`--ext` to bring the capture extension along (see below).

Working on the extension:

```bash
python3 scripts/devext.py             # load it into a dev Chrome and Firefox
python3 scripts/devext.py --watch     # and reload it on every save
python3 scripts/relaunch.py --ext     # app + extension in one command
```

It opens a Chrome and a Firefox of its own, loads `extension/` from disk and
writes the pairing token into it, so an edit needs no reinstall and no paste.
Each dev browser keeps its profile between runs, and the everyday browsers are
left alone. Every pass reports when the extension's background restarted, which
is how you see the new code was taken. `--fresh` starts from an empty profile,
`python3 scripts/devext.py chrome` (or `firefox`) drives just one.

Frontend development (hot reload, proxied API):

```bash
.venv/bin/azimut --no-browser &     # backend on :8477
cd frontend && npm run dev          # UI on :5173
```

Checks (CI fails a pull request on any of these). A fresh clone runs
`uv sync --extra dev` first, which installs pytest, ruff and mypy:

```bash
uv run pytest -q -n auto                         # backend tests
cd frontend && npx vitest run                    # frontend tests
cd frontend && npm run check                     # svelte-check
uv run ruff check src tests scripts packaging    # lint
uv run mypy                                      # type-check
cd frontend && npm run test:e2e                  # Playwright, for changes seen in the browser
```

### Capture extension (optional)

A browser extension (Chrome/Edge and Firefox) captures external map sites
straight into a case: Google Maps & Earth, Bing, Yandex, OSM, Apple Maps,
Zoom Earth, Copernicus Browser and Satellites.pro, one screenshot per click
with coordinates parsed from the URL. It also powers the Capture button on
the Google (Maps JS) basemap, fills a composer with a thread Post
prepared, or the reply box under its source, and opens a reverse-image engine with a picture from the case.

On a 2D map it can draw Azimut's own tools over the site: measure, the case's
saved points, sun and moon, a search grid that opens in the app afterwards, and
reference windows holding the case's own images and videos beside the imagery.
The scale is measured off the map rather than assumed, so the tools switch
themselves off on a view they cannot compute on, and say why.

On Chrome, Edge and Brave, install it from **Settings → Capture extension**: the
app writes the extension into a folder it owns, you load that folder unpacked
once and paste the pairing token. Because the app owns the folder, later updates
are one button: it rewrites the files and the extension restarts itself.

Firefox refuses an unsigned extension and forgets an unpacked one on exit, so it
installs the signed `azimut-capture-<version>.xpi` instead. **Settings → Capture
extension** links that exact file, which rides on the release that last changed
the extension rather than on the newest one. That copy is sealed, so the update
button does not apply to it: Firefox reads Azimut's own update manifest and
replaces the add-on itself. Full instructions in
[extension/README.md](extension/README.md).

### Plugins (optional)

A plugin adds to Azimut on your computer: routes of its own, and a panel over the
tools. None comes with Azimut, none runs until you switch it on, and one with a file
changed since it was signed is refused with the reason.

Scout, the project's assistant, installs from its bubble at the bottom right of the
tools: **Install Scout** downloads it from osintmethat.com, checks its signature and
switches it on. **Hide this bubble** takes the bubble off, and Settings → Plugins shows it
again.

To install any other, open **Settings → Plugins**, press **Install a plugin…**, pick its
`.zip` and confirm: a plugin runs code on this computer with Azimut's own rights, and
Azimut installs only plugins signed by its maintainer. It is on once installed, and its
switch stops it at once. This works the same in the binaries and with `pip install`: the
plugin lands in the workspace under `.azimut/plugins/<id>/` and keeps what it saves under
`.azimut/plugin-data/<id>/`. The settings backup carries neither.

For developers: a plugin is a folder holding `plugin.json`, or a pip package declaring an
`azimut.plugins` entry point. [docs/PROGRAMS.md](docs/PROGRAMS.md#plugins) holds the
contract, and `tests/fixtures/plugins/hello/` is a working example. Sign it after every
change with the plugin key, made once and kept off the repository like the release key:

```bash
uv run python scripts/sign_plugin.py new-key                 # once; prints the public line
uv run python scripts/sign_plugin.py sign path/to/hello --zip  # writes plugin.sig, packs hello-0.1.0.zip
```

The public line goes in `TRUSTED_KEYS` (`src/azimut/pluginsign.py`); a key not listed
there signs nothing Azimut runs. Azimut is AGPL, so a fork can drop the check: the
signature protects users and marks official plugins, and is not DRM.

## Building & releasing

The Svelte frontend builds into `src/azimut/static/` (git-ignored) and is
bundled into the Python wheel via hatchling `artifacts`. So `npm run build`
**must** run before building the package, or the shipped UI is stale. The same
build copies MapLibre's own files into `static/vendor/maplibre/`, which a note's
web folder carries for its live maps; without them its maps stay offline.

```bash
cd frontend && npm run build && cd ..    # refresh the bundled UI
uv sync --frozen --no-dev --group release --no-install-project
uv sync --frozen --no-dev --group release --no-build-isolation --no-editable
uv run --no-sync python -m build --no-isolation
uv run --no-sync pyinstaller packaging/azimut.spec
```

### The guide's pictures

The guide the `?` opens shows each tool photographed in a demo case. Before a
release, remake the pictures and look at what changed:

```bash
cd frontend && npm run guide:shots && cd ..
cd frontend && npm run guide:news && cd ..   # What's new's own pictures and films
```

It builds the UI into a scratch folder, runs a private Azimut on a throwaway
workspace, and needs `uv`, ffmpeg and the network (the maps are drawn from public
USGS imagery, the extension's from OpenStreetMap's tiles). The demo case is filed from
public-domain photos, credited with every map in `frontend/guide/photos/CREDITS.md`.
The "Create your analyzer" pictures read two Sentinel-2 passes from the tile cache of
an Azimut that already holds them (`~/Azimut`, or `GUIDE_CACHE_HOME`), so making them
spends no Copernicus requests; without that cache those pictures fail and say why. It fails when a control the guide frames is gone; fix the page in
`frontend/src/lib/guide.js` or its staging in `frontend/guide/stages.mjs`, then
commit the pictures in `frontend/src/assets/guide/` with the release.

### Versions

The app version lives in `src/azimut/__init__.py` alone; `pyproject.toml` reads
it back, and the release tag must match it.

The capture extension keeps **its own** version: the app release that last
changed a shipped file, so it lags whenever the extension is left alone.
`tests/test_updates.py` digests what the extension ships and fails either way:
a change without a bump, or a bump without a change. When you do change the
extension, set `extension/manifest.json` to the current app version and record
the digest the failing test prints.

Within a development cycle that version cannot move: it is already the app's own.
So the update button compares the **digest** instead, which the installed folder
records in its `install.json`, so any edit under `extension/` shows up as
an available update immediately, with no bump and no restart. That is also the
loop for testing the updater: Settings → Capture extension → **Install**, load
the extension from the folder it shows, edit a file under `extension/`, then
reopen Settings. **Update** lights up, and pressing it
rewrites the folder and reloads the extension.

### Signing the extension for Firefox

Firefox Release enforces extension signing with no override, so the Firefox copy
is an XPI signed by Mozilla and served from the release. Signing is decoupled
from publishing: `--channel unlisted` runs automated validation, puts no listing
on addons.mozilla.org, and hands the file back.

Run it **after** the release carrying that version exists, from a checkout of the
tag, with credentials from the AMO developer hub kept in a file outside the repo.
Never type the secret at a prompt or pass it as an argument, where the shell
history keeps it.

```bash
source ~/.config/azimut/amo.env   # AMO_JWT_ISSUER + AMO_JWT_SECRET, 0600 file outside the repo
python3 scripts/sign_extension.py                    # signs, writes packaging/updates.json
gh release upload v0.3.3 dist-xpi/azimut-capture-0.3.3.xpi
```

Then commit `packaging/updates.json`. That file is what
`browser_specific_settings.gecko.update_url` points at, served raw from `main`,
and Firefox re-reads it about once a day, so a release that changed the
extension is not delivered to Firefox users until it lands on the branch.
After that manifest PR is merged, verify the public manifest, asset URL and
signed bytes together:

```bash
python3 scripts/sign_extension.py --verify-release
```

Two rules the script enforces rather than trusts:

- **It signs what the extension ships**, not the `extension/` directory
  (`extinstall.shipped_files()`), so the XPI, the .zip and the folder the app owns
  are the same bytes.
- **A version is signed once.** AMO refuses a second copy of one it already has,
  and the extension's version deliberately stays put across releases that leave
  it alone, so the script stops with that reason instead of failing mid-upload.

The add-on id in `extension/manifest.json` is permanent: AMO reserves it at the
first signature, and changing it later is a different add-on that loses every
pairing. `tests/test_extension_signing.py` gates the id, the update URL and the
manifest's shape.

Nothing about this touches development. `scripts/devext.py` still loads
`extension/` straight into a dev Firefox as a temporary add-on, which needs no
signature.

### Signing a release for the one-click update

A binary installs a new release by itself only when that release carries
`azimut-manifest.json`, the SHA-256 and size of each binary, signed with the key
listed in `src/azimut/engine/releasesign.py`. The key is made once and kept off
GitHub, behind a passphrase:

```bash
uv run python scripts/release_signing.py new-key      # once; writes ~/.config/azimut-release/signing-key.json
```

Copy that file to two places offline. A lost key costs every user one manual
download of a release that trusts a new one.

After each release is published, from a checkout of its tag:

```bash
uv run python scripts/release_signing.py sign v0.3.5
```

It downloads the three binaries back from the release, so it signs what users get,
and refuses any that is not the file its build job made: each build job prints its
binary's SHA-256 in its own log, which no later job can rewrite. It then checks the
manifest with the app's own reader and uploads it with its `.sig`. A
release left unsigned still offers the manual download. Nothing about this touches
development: the tests sign with keys of their own.

### Dependencies

`pyproject.toml` declares **ranges** (the contract for `pip install azimut`
users); `uv.lock` pins the **exact** set, and is what CI and the release
builds install. The wheel only declares its dependencies, but the binary
*contains* them, so building it outside the lock ships whatever the resolver
happened to pick that day.

```bash
uv lock --check                  # CI does this: is the lock in sync with pyproject?
uv lock --upgrade                # refresh everything, then run the suite
uv lock --upgrade-package yt-dlp # refresh one
```

Raising an upper bound is a deliberate act: bump it in `pyproject.toml`, run
`uv lock`, and make sure the suite passes before it lands. The weekly
"latest deps" CI job re-resolves past the lock, so upstream breakage shows up
as a red run of ours rather than a broken install for someone else.

The map's offline city list is data, not a dependency:
`src/azimut/engine/data/cities.tsv.gz`, about 770 KiB, trimmed from GeoNames
(CC BY 4.0) by `python scripts/build_cities.py`. Rebuild it when it goes stale;
nothing else reads it. The land of the map on a site's default home is data too:
`src/azimut/engine/data/site_atlas.svg`, about 33 KiB, Natural Earth's 1:110m
countries (public domain) from the map plate's `world.json`, made by
`python scripts/make_site_atlas.py`, which a test holds the file to.

**yt-dlp and gallery-dl are deliberately unbounded**: they track sites that
change, so pinning them just schedules a breakage. They can also be updated
from inside the app (Settings → System → Downloaders), which is what keeps a
months-old binary working. gallery-dl is GPL-2.0-only, so Azimut never imports
it: it runs as a separate process through its own command line.

Releases are automated: push a semver tag and GitHub Actions
([`.github/workflows/release.yml`](.github/workflows/release.yml)) builds the
wheel + Windows/Linux/macOS binaries, attaches them to a GitHub release, and
publishes to PyPI. **Don't publish by hand.** PyPI refuses any file over 100 MiB,
so the build stops before publishing when the wheel or the sdist is bigger
(`scripts/check_dist_size.py`). The guide's pictures weigh the most, which is why
`guide:shots` takes them at 1.5 pixels per CSS pixel.

```bash
git tag v0.3.5 && git push origin v0.3.5
```

One-time setup: register the repo as a
[PyPI Trusted Publisher](https://docs.pypi.org/trusted-publishers/) for the
`azimut` project (no API token to store).

## Principles

1. No account, telemetry or automatic upload. The server binds to
   `127.0.0.1`, and Azimut never posts on your behalf.
2. A case contains the investigation's files and SQLite graph. A closed case
   folder is complete and portable; bundle export carries both Azimut's files
   and anything kept beside them.
3. Azimut integrates specialized services instead of recreating them.
4. The analyst decides; tools do not produce automated verdicts.
5. Every artifact records how it was produced.
6. Free and open source. No paid key is ever required; bring your own for
   more basemaps.

Full spec: [docs/SPEC.md](https://github.com/OsintMeThat/azimut/blob/main/docs/SPEC.md).

## Responsible use

Azimut is made to verify public events and build proofs about them: conflicts,
disasters, crimes, claims made in public.

- Don't use it to track private people.
- A match from Find or Horizon is a lead, not a proof. A wrong place, once
  published, can harm people who were never there.
- The people in a photo did not choose to have it read. Blur or crop anyone who
  is not the subject before you publish.
- Wait before publishing the position of active troops or of civilians in danger.

## License

Copyright © 2026 the Azimut maintainer.

[AGPL-3.0-only](LICENSE): free and open source; hosted or modified versions
must share their source. Contributions are welcome under the
[Contributor License Agreement](CLA.md); see [CONTRIBUTING.md](CONTRIBUTING.md).

Azimut is an independent project, not affiliated with or endorsed by the map,
imagery and media services it can connect to. Their names belong to their owners
and their terms apply to how you use them. You are responsible for what you
collect and publish.
