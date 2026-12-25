"""Application configuration and workspace-root resolution.

Everything Azimut persists lives under one root directory. Where that root is
cannot be recorded inside it, so the answer comes from three places, in order:
``AZIMUT_HOME`` in the environment, then the pointer file this module writes at
the platform's conventional location, then ``~/Azimut``. Nothing else in the app
asks the question — every path is built from :func:`workspace_root`.

    ~/Azimut/
    ├── named-investigation/  # one folder per permanent case
    └── .azimut/              # app machinery, hidden from normal browsing
        ├── bundles/
        ├── cache/tiles/
        ├── cache/terrain/
        ├── cache/peaks/, buildings/, turns/, water/
        ├── lock              # held by the one Azimut using this workspace
        ├── plugin-data/<id>/ # what each plugin keeps, its secrets 0600 (plugins.py)
        ├── plugins/<id>/     # plugins installed from a file, one folder each
        ├── runtime/          # newer scrapers fetched at runtime
        ├── scratch/          # one-shot sessions, promotable to cases
        └── settings/
            ├── cookies.txt
            ├── icons/        # the icon library: icons.json + one PNG per icon
            ├── logo-original.png     # the logo as picked, kept while it is framed
            ├── publishing.json       # publishing credentials (engine/publishsecrets.py)
            ├── report-signature.png  # the handwritten signature reports print
            ├── signature.png # the analyst's logo
            ├── site-logo.png # the website's own logo, when it has one
            ├── settings.json
            └── templates.json

No external database server; the workspace remains self-contained (spec §4).
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

# On-disk schema for settings.json — the app-wide sibling of case.json's
# CASE_SCHEMA (workspace.py). An older file is migrated up to this on load; a
# newer file is left alone, since update() below preserves keys this Azimut
# doesn't know. Bump it in the same change that adds a SETTINGS_MIGRATIONS entry.
SETTINGS_SCHEMA = 1

DEFAULT_SETTINGS: dict[str, Any] = {
    # Where Save online sends a case (engine/saves/places.py): {"kind": "folder", "path"} or
    # {"kind": "github", "repo"}, empty until chosen; the name the analyst signs their saves
    # with, and after how many days unsaved work is recalled (0 never).
    "saves_place": {},
    "saves_name": "",
    "saves_remind": 3,
    "analyzers": [],  # portable custom recipes shared by all cases
    # The Copernicus layer Detect's radar methods read: one the user added to
    # their configuration with Sentinel-1 as its source. Empty until found.
    "sentinel1_layer": "",
    "detect_view": {"collapsed": False, "width": 380, "basemap": "esri-world-imagery"},
    # Schema version this build writes. Read back through _settings_schema() so
    # a future breaking rename is migrated rather than silently dropped.
    "schema": SETTINGS_SCHEMA,
    # Copernicus layers written here rather than in the Copernicus dashboard, in
    # the order they were saved. Each: {"id" (the name every variant id, cache
    # directory and capture carries), "label", "base" (a layer the instance
    # serves, which supplies the data collection), "script" (the evalscript),
    # "hint"}. engine/sentinel.py owns the shape; they reach every map tab
    # through /api/satellite/sentinel/layers.
    "sentinel_layers": [],
    # The layer being written on this machine right now, so the map can render
    # it before it is saved: {"id" (AZIMUT_DRAFT_<digest>), "base", "script"}.
    # Replaced by the next preview, and never offered in a picker.
    "sentinel_draft_layer": None,
    # Extra XYZ tile providers added by the user (spec §6 v1 notes).
    # Each: {"id", "label", "url" ({x}/{y}/{z} template), "attribution", "max_zoom"}
    "tile_providers": [],
    # Optional user-supplied API keys, keyed by provider id. Never required.
    # Built-in keyed providers (Mapbox, Google) read their token from here:
    # "mapbox": "pk....", "google": "AIza...".
    "api_keys": {},
    # Per-provider monthly tile-request counters: {"<provider_id>": {"YYYY-MM": count}}.
    # Local bookkeeping only, for billed keyed providers (Mapbox, Google).
    "usage": {},
    # Keyed-provider preferences (docs/IMAGERY_PROVIDERS.md):
    # - providers_enabled: {"mapbox": bool, "google": bool} — absent means enabled;
    #   a saved key can be kept while the basemap is hidden from the selector.
    # - usage_overrides: {"mapbox": bool, ...} — serve past the 90% soft block,
    #   accepting the provider's billing. Off by default.
    # - eco_zoom_fallback: at low zoom (≤ eco_max_zoom) the live map swaps a
    #   billed basemap for free imagery; paid detail only matters zoomed in.
    "providers_enabled": {},
    "usage_overrides": {},
    # Per-meter monthly free allowance, overriding config.FREE_TIER:
    # {"sentinelhub": 30000}. A free tier is a fact about the user's account,
    # not about the app — providers grant more than they document (and change
    # it), so the number the soft block measures against has to be theirs to
    # correct. Absent = the FREE_TIER default.
    "free_tiers": {},
    # Last known health of each keyed credential: {"<key_id>": {"ok": bool,
    # "detail": str, "at": iso}}. Written by the Settings key test and by
    # *auth-shaped* provider rejections (never plain network errors); cleared
    # when the key changes. A key marked bad withholds its basemap from the
    # selector until it tests good again — a dead map should not be on offer.
    "provider_status": {},
    "eco_zoom_fallback": True,
    "eco_max_zoom": 15,
    # Per-provider eco thresholds: {"<key_id>": zoom}. Overrides the provider's
    # own default and the global eco_max_zoom for that basemap; 0 = eco never
    # fires for it. Absent = inherit (provider default, else global). The
    # Maps JS widget is not configurable here — swapping it out and back
    # re-bills a map load, so eco is pinned off for it in engine/tiles.py.
    "eco_max_zooms": {},
    # Display preferences, app-wide (Settings → General):
    # - coord_format: how every tool renders a latitude/longitude — "dd"
    #   (decimal degrees), "dms" (degrees/minutes/seconds), "mgrs" (grid ref).
    # - units: "metric" (m/km/ha) or "imperial" (ft/mi/acre) for measurements.
    # Presentation only: artifacts on disk always keep decimal degrees and
    # metres, so a case reads the same whatever the reader's preference.
    "coord_format": "dd",
    "units": "metric",
    # Whether a capture is filed with a scale bar and a north arrow burned into
    # it (the capture menu's tick; the extension keeps its own, on its selection bar). Off by
    # default: what is drawn onto somebody's evidence is asked for, never
    # assumed — and the tick is remembered here so it is asked for once.
    "capture_scale_north": False,
    # Whether a capture is the map as drawn, with its overlays, the analyst's layers
    # and the case's marks, each source credited on it (the capture menu's tick).
    # Off by default: a capture is the imagery alone unless asked otherwise.
    "capture_layers": False,
    # Whether Landmarks adds, for a road clue, the roads Meta saw from space and
    # OpenStreetMap lacks (engine/landmarks/mlroads.py), read from rapideditor.org.
    # Off, nothing is asked of that host and an area is searched without them.
    "landmarks_meta_roads": True,
    # Where the Satellite tab opens before anything points it somewhere else
    # (a case artifact, a "go to coords" handoff). {"lat", "lon", "zoom"}.
    "home_view": {"lat": 43.0, "lon": 25.0, "zoom": 3},
    # Whether Satellite, Compare and Detect share one camera, so a map tab that
    # shows opens where the last one was left. On by default.
    "map_sync": True,
    # The handle a new post draft is addressed to. Empty means no mention.
    "post_mention": "@GeoConfirmed",
    # The one a new Bluesky post is addressed to, where a handle is a domain. None
    # means not chosen yet: Bluesky then takes GeoConfirmed's own handle while the
    # mention above is still the shipped one, else that mention (frontend
    # lib/post.js `defaultMention`). Empty means no mention.
    "post_mention_bluesky": None,
    # The social composer a new post draft starts with. A saved draft keeps its
    # own target so a later preference change never rewrites it.
    "post_target": "x",
    # The post template a new post draft starts with, by id. Empty means the
    # classic layout. An id whose template has since been deleted is ignored
    # where it is read, so nothing here needs cleaning up after a delete.
    "post_template": "",
    # The template each other kind of post starts with, by kind and id: {"video": id,
    # "plate": id, "compare": id, "free": id}. `post_template` above stays Geolocation's,
    # the setting it always was. A kind left out, or an id whose template is gone or is
    # another kind's, starts that kind on its own layout, so nothing here needs cleaning
    # after a delete.
    "post_kind_templates": {},
    # The proof template New proof starts with, by id, read the same way: empty
    # means none, and an id whose template is gone reads as none.
    "proof_template": "",
    # Whether Geo Proof's canvas shows a play button on each panel cut from a video,
    # which opens the scene's player on its frame (its Scene tab's box). Never exported.
    "proof_scene_plays": True,
    # Whether Publish lets the capture extension fill that composer — the thread
    # typed in, the proof and the media attached, nothing posted. The only switch
    # for it: the extension keeps none of its own, so this is where the answer
    # lives. On, because with no extension installed it changes nothing — the app
    # opens the intent page as it always did.
    "post_prefill": True,
    # Whether Post shows an Alt text field under each picture of a post, for its
    # description. Off by default; the box in the composer sets it, and a new post
    # starts the way the last one left it.
    "post_alt_text": False,
    # Whether a Reverse Search engine button hands the picture to the extension,
    # which opens the engine with it already in the uploader. Unlike the
    # composer above, an engine searches the moment it holds a picture — which is
    # what the button was pressed for, and it still takes that press. On, because
    # with no extension installed it changes nothing: the button copies or saves
    # the image and opens the page, as it always did.
    "reverse_prefill": True,
    # Whether the Support heart at the foot of the rail beats once every ten minutes
    # the app is in sight, until Support is opened that session. On, so the tip stays
    # findable; the switch is there for anyone the motion distracts.
    "support_heartbeat": True,
    # Whether Scout's bubble shows while Scout is not installed or not on: a press says
    # what it does and installs it. Hidden from the bubble's own card, and shown again
    # from Settings › Plugins.
    "scout_bubble": True,
    # The handle stamped onto proofs when a proof/template enables it. Empty
    # means no account-handle slot can render.
    "signature_handle": "",
    # How Settings › Publishing framed the logo: {"shape", "radius", "border",
    # "colour", "fill", "padding", "zoom", "x", "y"}, drawn from
    # logo-original.png into signature.png (frontend/src/lib/logoLook.js). None
    # means the logo is the picture as picked, and no original is kept.
    "logo_look": None,
    # Who signs a report: filled into a note's {name}, {role} and {organisation}
    # when it prints (engine/notefill.py). One line each; empty prints nothing.
    "report_name": "",
    "report_role": "",
    "report_organisation": "",
    # The analyst's own site, linked from a web map's header (`notefill.Identity.site`);
    # an https address, or "" for none, when the name stands unlinked.
    "report_site": "",
    # Whether a published document ends on "Made with Azimut", linked to the project: off
    # until the analyst turns it on in Settings › Publishing.
    "report_credit_azimut": False,
    # What each note style carries by default, as Settings › Publishing › Styles changed
    # it: by style, only what differs from Azimut's own (`engine/notelook.py`, PROFILES),
    # each of the sources list, how it is written, the five annexes and how strict the
    # link check is. Empty is Azimut's defaults throughout. A note's Look overrides each.
    "note_styles": {},
    # The WordPress site a note is sent to as a draft, and the user it writes as
    # (engine/notes_wordpress.py). The application password is no setting: it is
    # kept in publishing.json (engine/publishsecrets.py), which no backup carries.
    "wordpress_site": "",
    "wordpress_user": "",
    # The GitHub repository a note's web folder is published to, and the branch its
    # Pages site serves (engine/githubpages.py); the token is kept in publishing.json
    # with the WordPress password. github_site is the address Pages last said the site
    # has (a custom domain included), read on a press and cleared when the repository
    # changes, so the export dialog can say a page's address without asking GitHub.
    "github_account": "",
    "github_repo": "articles",
    "github_branch": "main",
    "github_site": "",
    # The categories the site's cards and marked pages named when a press last read the
    # site, so the publish dialog can suggest them without asking GitHub; cleared with
    # github_site when the repository changes (engine/site.py).
    "github_categories": [],
    # The categories added in Settings › Website that no article of the site carries yet: offered
    # by the publish dialog until a read finds one carried, then dropped; cleared with
    # github_categories when the repository changes (api/publishing.py).
    "github_categories_added": [],
    # The analyst's website on GitHub Pages (engine/site.py): its title (empty reads the
    # report name, else the GitHub account), the line under it, whether its home page ends
    # on "Made with Azimut" (articles keep report_credit_azimut), and how readers are
    # counted on every page of it: "" nobody, "goatcounter" (site_stats_code is the
    # site's code) or "cloudflare" (site_stats_token is its public beacon token, which
    # every page prints, so it is no secret and the backup carries it). With Cloudflare,
    # site_stats_account and site_stats_tag are the account ID and the Web Analytics site
    # tag its numbers are read from on a press (engine/sitestats.py); site_stats_tag_from is
    # the site token a tag was found from, "" for one typed by hand. The API token that
    # reads them is kept in publishing.json, which no backup carries.
    "site_title": "",
    "site_tagline": "",
    "site_credit_azimut": True,
    "site_stats": "",
    "site_stats_code": "",
    "site_stats_token": "",
    "site_stats_account": "",
    "site_stats_tag": "",
    "site_stats_tag_from": "",
    # Pairing token for the capture browser extension (api/ingest.py). Minted
    # lazily on first use, shown once in Settings, pasted into the extension.
    # Empty means "not minted yet" — never a valid credential.
    "ingest_token": "",
    # App self-update pop-up (frontend App.svelte + engine/updates.py):
    # - update_check_on_start: ask GitHub for the latest release, and PyPI for
    #   the two downloaders, when the page loads, and pop a notice if one is
    #   newer. On by default so a binary user (no package manager behind them)
    #   hears about releases; the one check Azimut makes on mount, and the toggle
    #   in Settings turns both halves off.
    # - update_dismissed_version: the release the user chose "don't show again"
    #   for. The pop-up stays quiet for that exact tag; a newer one shows again.
    # - update_auto_download: the binary fetches, checks and tries a newer release
    #   on its own (engine/selfupdate.py); installing still waits for a press. Off
    #   until the analyst ticks the box, and moot while the startup check is off.
    "update_check_on_start": True,
    "update_dismissed_version": "",
    "update_auto_download": False,
    # The first-run tour and the What's new a version opens with (frontend
    # lib/onboarding.js), kept with the workspace so another browser on it
    # doesn't start a newcomer's tour over:
    # - tour: "" never started, the page it resumes on while it runs, "done"
    #   once finished or skipped.
    # - whats_new_seen: the version whose What's new was put away for good.
    # - find_beta_seen: Horizon Find's beta notice was read, so it stays away.
    "tour": "",
    "whats_new_seen": "",
    "find_beta_seen": False,
    # The card asking for a tip once a version, after finished work (frontend
    # lib/supportAsk.js), kept with the workspace like the tour so another browser
    # on it doesn't ask again: the days Azimut was used and the last one, the
    # version and day it last asked, the day it keeps quiet (the update pop-up or
    # What's new showed) and the day it may ask again after Support was pressed.
    # Days are the browser's own YYYY-MM-DD, "" for none yet.
    "support_ask": {
        "days": 0,
        "last_day": "",
        "asked": "",
        "asked_day": "",
        "quiet_day": "",
        "quiet_until": "",
    },
    # How much the 3D globe and Horizon draw on this computer (frontend
    # lib/quality3d.js): "full" as they always did, "balanced" or "light" for a
    # slow graphics card. This machine's own, so the settings backup leaves it.
    "quality_3d": "full",
    # Login session for gated media downloads (engine/media.py). Applied only
    # when a download hits a login wall — public media is always fetched
    # cookie-less, so this never touches the everyday case. Shapes:
    # - {"source": "none"}                     — off (default)
    # - {"source": "browser", "browser": name} — read the browser's live cookies
    #   (yt-dlp's names: firefox, chrome, chromium, edge, brave, opera, safari, …)
    # - {"source": "file", "file": "cookies.txt"} — an export kept in settings,
    #   the fallback where reading the browser can't work (Chromium on Windows).
    "download_cookies": {"source": "none"},
    # The plugins this machine loads, by id (plugins.py). A plugin found and not
    # named here is listed in Settings › Plugins and never run. Never exported: which
    # code runs is this computer's own choice, so a restored backup switches none on.
    "plugins_enabled": [],
    # Where each kind of export lands (engine/exportdir.py), as an absolute path
    # the analyst browsed to: {"notes": "", "media": "", "proofs": ""}. An empty
    # entry means the case's own `exports/` folder, which is the default and the
    # one destination that always exists.
    "export_dirs": {},
}

# Accepted values for the display preferences above — mirror of
# frontend/src/lib/coords.js and frontend/src/lib/measure.js.
COORD_FORMATS = ("dd", "dms", "mgrs")
UNIT_SYSTEMS = ("metric", "imperial")
POST_TARGETS = ("x", "bluesky")
# The kinds of post that keep a default template of their own (`post_kind_templates`);
# Geolocation's is `post_template`.
POST_TEMPLATE_KINDS = ("video", "plate", "compare", "free")

# Documented monthly free allowances per meter, in billed requests (verified
# 2026-07: Google 2D Map Tiles 100k then $0.60/1k, and ≤15k/day; Mapbox Static
# Tiles 200k then $0.50/1k; Sentinel Hub 30k requests *and* 30k processing units
# for a Copernicus General account, and its 512px tiles are 1 PU each — see
# docs/IMAGERY_PROVIDERS.md, which is why tiles are a faithful unit here).
# A yardstick, not a guarantee — mirror of frontend/src/lib/usage.js FREE_TIER.
# google_js counts *map loads* (Maps JavaScript API dynamic maps), not tiles:
# 10k free/month on the 2025 Essentials tier, then ~$7/1k. One load per widget
# instantiation; pan/zoom on an open map is free, so the unit is coarse but honest.
#
# These are *defaults*, not facts: a free tier is per-account and providers move
# it without touching their docs (Copernicus still documents 10k while actually
# provisioning 30k — observed 2026-07). `free_tiers` in settings.json overrides
# any of them, which is what free_tier() below resolves; a hardcoded number
# would make the counter lie about someone else's account.
FREE_TIER = {"mapbox": 200_000, "google": 100_000, "google_js": 10_000, "sentinelhub": 30_000}
# Share of the free tier past which metered providers stop serving unless the
# user flips the per-provider override in Settings.
BLOCK_SHARE = 0.9
# Eco mode default: visual zoom at or below which free imagery replaces a
# billed basemap. The live value is the user's settings.json `eco_max_zoom`.
ECO_MAX_ZOOM = 15


# -- where the workspace is ---------------------------------------------------
#
# The workspace can be moved anywhere the analyst likes, so its address is the
# one piece of state that cannot live inside it. It goes in a one-line file at
# the platform's conventional configuration location, and writing that file is
# the entire act of switching workspaces: die just before it and the old folder
# is authoritative, die just after and the new one is. Both are complete, and
# there is no third state to interpret.
#
# `AZIMUT_HOME` stays ahead of the pointer. It is an instruction given on every
# launch, which is what makes a workspace on a USB stick or a second profile
# work without touching the machine's configuration.

#: Where a workspace is created when nobody has said otherwise.
DEFAULT_ROOT = Path("~/Azimut")

#: The pointer's filename. Its directory is platform-specific (`pointer_path`).
POINTER_NAME = "location"


def _pointer_dir() -> Path:
    """The platform's own place for a small application configuration file.

    Deliberately outside the workspace and outside the program: the frozen
    binary may sit on read-only media, and a pointer stored in the folder it
    points at answers nothing.
    """
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        return Path(base) / "Azimut" if base else Path("~/AppData/Roaming/Azimut").expanduser()
    if sys.platform == "darwin":
        return Path("~/Library/Application Support/Azimut").expanduser()
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path("~/.config").expanduser()) / "azimut"


def pointer_path() -> Path:
    return _pointer_dir() / POINTER_NAME


def read_pointer() -> Path | None:
    """The workspace the pointer names, or None when there is no usable pointer.

    Unreadable, empty or missing all mean the same thing on purpose. A lost
    pointer costs an address, never data: Azimut falls back to the default root
    and "use an existing folder" re-points the real one.
    """
    try:
        raw = pointer_path().read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return Path(raw).expanduser() if raw else None


def write_pointer(root: Path) -> None:
    """Point Azimut at *root*, atomically. This is the switch, and the whole of it."""
    path = pointer_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(f"{Path(root)}\n")
            handle.flush()
            os.fsync(handle.fileno())
        _restrict(tmp_path, 0o600)
        _replace(tmp_path, path)
        _restrict(path, 0o600)
    finally:
        tmp_path.unlink(missing_ok=True)
    forget_workspace_root()


def clear_pointer() -> None:
    """Forget a configured location and go back to the default root."""
    pointer_path().unlink(missing_ok=True)
    forget_workspace_root()


# Resolved once per process rather than per path lookup: `workspace_root()` is
# called on the way to every file Azimut touches, and reading a file each time
# to learn where the other files are would be absurd. Only our own writes change
# the answer, and they invalidate this.
_root_cache: Path | None = None
_root_pointed = False
_root_lock = threading.Lock()


def forget_workspace_root() -> None:
    """Re-resolve the root on the next call. Follows a pointer write."""
    global _root_cache
    with _root_lock:
        _root_cache = None


def workspace_root() -> Path:
    global _root_cache, _root_pointed
    override = os.environ.get("AZIMUT_HOME")
    if override:
        return Path(override).expanduser()
    cached = _root_cache
    if cached is not None:
        return cached
    with _root_lock:
        if _root_cache is None:
            pointed = read_pointer()
            _root_pointed = pointed is not None
            _root_cache = pointed or DEFAULT_ROOT.expanduser()
        return _root_cache


def workspace_missing() -> bool:
    """True when a workspace was configured and is not there any more.

    Only the pointer can say this. It is written after a folder has been
    verified, so a pointer naming nothing means the folder was renamed, deleted
    or is on a drive that is not plugged in — never a first run. Recreating it
    silently would be the fastest way to make someone believe they lost
    everything, so startup stops instead (`server.py`).

    ``AZIMUT_HOME`` keeps its create-on-demand behaviour: it is given again on
    every launch, which is what makes a portable workspace work. It also settles
    the question by itself — when it is set the pointer is not consulted at all,
    so a stale one left by an earlier run must not stop this one.

    Asked on every API request (`server.install_availability_guard`), so it
    reads the resolved root rather than the pointer file: one stat, and the
    answer stays stable for the run the way a startup decision should.
    """
    if os.environ.get("AZIMUT_HOME"):
        return False
    root = workspace_root()
    return _root_pointed and not root.is_dir()


def cases_dir() -> Path:
    """Parent of permanent cases.

    Cases live directly under the workspace so opening it in a file manager
    shows the analyst's investigations rather than Azimut's machinery.
    """
    return workspace_root()


def internal_dir() -> Path:
    """Hidden root for every workspace-wide implementation detail."""
    return workspace_root() / ".azimut"


def scratch_dir() -> Path:
    return internal_dir() / "scratch"


def bundles_dir() -> Path:
    """Portable case bundles exported by the user."""
    return internal_dir() / "bundles"


def runtime_dir() -> Path:
    """Where updated scrapers land (engine/scrapers.py).

    In the workspace rather than beside the program because that's the one
    directory we know is user-writable: the frozen binary can sit in
    /usr/local/bin or Program Files, and its own contents are read-only.
    """
    return internal_dir() / "runtime"


def extension_dir() -> Path:
    """The capture extension's own copy, the one the app is allowed to rewrite
    (engine/extinstall.py).

    An unpacked extension can't write to itself and can't tell anyone where it
    lives, so the only way "update" becomes a button is for the app to own the
    folder and the analyst to point the browser at it once.

    Under ``.azimut/`` rather than in plain sight: the workspace root is where
    cases live, and a stray directory there is a candidate for folder adoption.
    A hidden path is awkward in a file picker, which is why Settings leads with
    "copy the path" instead of asking anyone to navigate here.
    """
    return internal_dir() / "extension"


def plugins_dir() -> Path:
    """Plugins installed from a file, one folder each, named by its id (plugins.py).

    In the workspace rather than beside the program, for the reason the runtime
    scrapers are: the frozen binary's own folder may be read-only.
    """
    return internal_dir() / "plugins"


def plugin_data_dir() -> Path:
    """What each plugin keeps for itself, one folder per id, its secrets among it.

    Apart from ``plugins_dir()`` so replacing or removing a plugin leaves what it
    saved, and outside ``settings/`` so the settings backup never carries it.
    """
    return internal_dir() / "plugin-data"


def settings_dir() -> Path:
    """Hidden app-wide preferences and branding, outside every case."""
    return internal_dir() / "settings"


def tile_cache_dir() -> Path:
    """Disposable map imagery cache, outside every case and backup."""
    return internal_dir() / "cache" / "tiles"


def terrain_cache_dir() -> Path:
    """Terrain height tiles: bounded by size rather than age (engine/terrain.py)."""
    return internal_dir() / "cache" / "terrain"


def settings_path() -> Path:
    return settings_dir() / "settings.json"


def signature_path() -> Path:
    """The analyst's optional logo, stamped onto proofs they choose to sign.

    App-wide like the API keys, and under the same rule: it lives beside
    settings.json and is never copied into a case folder — only the rendered
    proof PNG ever carries it out of here. A settings backup does carry it,
    because that file goes to the user's own second machine, not to a third
    party (api/settings.py export/import).
    """
    return settings_dir() / "signature.png"


def logo_original_path() -> Path:
    """The logo as the analyst picked it, kept while Settings frames it.

    ``signature.png`` is what everything prints; this is what the logo editor
    starts from again, so a second frame never lands on the first. Absent when
    the logo is the picture as picked. Under the logo's rule otherwise.
    """
    return settings_dir() / "logo-original.png"


def site_logo_path() -> Path:
    """The picture of the analyst's website, when it has one of its own.

    The site's pages carry it in place of the Publishing logo (``signature.png``),
    which they fall back to (`site_logo`). Under the logo's rule: app-wide, beside
    settings.json, never copied into a case, and carried by a settings backup.
    """
    return settings_dir() / "site-logo.png"


def report_signature_path() -> Path:
    """A picture of the analyst's handwritten signature, which a report prints
    where its text writes ``![Signature](azimut:my-signature)``.

    Under the logo's rule: app-wide, beside settings.json, never copied into a case,
    and carried by a settings backup to the analyst's own second machine.
    """
    return settings_dir() / "report-signature.png"


def templates_path() -> Path:
    """Reusable proof-style and post-thread presets, app-wide.

    A "house style" spans every case, so it lives beside settings.json rather
    than inside a case — same rule as the signature, and it travels in a settings
    backup for the same reason. Kept out of settings.json itself so the secrets
    file stays small and single-purpose.
    """
    return settings_dir() / "templates.json"


# Browsers yt-dlp can read a login session from (cookiesfrombrowser). The
# Settings API validates a chosen source against this; engine/media.py handles
# the Chromium subset that can't be read on Windows.
COOKIE_BROWSERS = frozenset(
    {"brave", "chrome", "chromium", "edge", "firefox", "opera", "safari", "vivaldi", "whale"}
)


def cookies_file_path() -> Path:
    """A user-exported cookies.txt for gated downloads. Holds a live login
    session, so it stays 0600 beside settings.json, never inside a case."""
    return settings_dir() / "cookies.txt"


# Refuse anything larger as a signature: a logo is a small badge on a composite,
# and the file is read into memory to be validated and served.
SIGNATURE_MAX_BYTES = 2 * 1024 * 1024
# A handwritten signature is a line of ink: a megabyte is far past a scan of one.
REPORT_SIGNATURE_MAX_BYTES = 1024 * 1024
# PNG only — the format's alpha channel is what lets a logo sit over imagery.
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def valid_signature(data: bytes, limit: int = SIGNATURE_MAX_BYTES) -> bool:
    """Small enough, and actually a PNG — sniffed from the bytes, never a name.

    One gate for both ways a logo or a handwritten signature arrives: the
    Settings upload and a restored settings backup, each under its own cap.
    """
    return 0 < len(data) <= limit and data.startswith(PNG_MAGIC)


def site_logo() -> tuple[bytes, str] | None:
    """The logo the analyst's website carries and where it comes from: its own
    (``"site"``), else the Publishing logo (``"publishing"``), else None. Each counts
    only while it passes `valid_signature`, so a file dropped in by hand is no logo."""
    for path, source in ((site_logo_path(), "site"), (signature_path(), "publishing")):
        try:
            data = path.read_bytes() if path.stat().st_size <= SIGNATURE_MAX_BYTES else b""
        except OSError:
            continue
        if valid_signature(data):
            return data, source
    return None


def write_private(path: Path, data: bytes) -> None:
    """Write one of the analyst's own files beside settings.json, owner-only, whole
    or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _restrict(path.parent, 0o700)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        _restrict(tmp_path, 0o600)
        _replace(tmp_path, path)
        _restrict(path, 0o600)
    finally:
        tmp_path.unlink(missing_ok=True)


def ensure_workspace() -> None:
    """Create and migrate the workspace skeleton (idempotent and lossless)."""
    workspace_root().mkdir(parents=True, exist_ok=True)
    internal_dir().mkdir(parents=True, exist_ok=True)
    # The workspace holds API keys and the pairing token — keep it owner-only
    # so another account on a shared machine can't read them. Best-effort:
    # Windows ignores POSIX modes, which is fine (its ACLs already scope $HOME).
    _restrict(workspace_root(), 0o700)
    _restrict(internal_dir(), 0o700)
    hide_if_dotted(internal_dir())
    _migrate_workspace_settings()
    _migrate_workspace_directories()
    for directory in (scratch_dir(), bundles_dir(), runtime_dir(), tile_cache_dir()):
        directory.mkdir(parents=True, exist_ok=True)
    if not settings_path().exists():
        save_settings(DEFAULT_SETTINGS)
        return
    # Upgrade an older settings.json in place, once, so the file on disk matches
    # the shape the rest of the app expects. load_settings() also migrates in
    # memory, so a read is safe even before this runs.
    try:
        raw = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if _settings_schema(raw) < SETTINGS_SCHEMA:
        save_settings(migrate_settings(raw))


def _replace(src: Path, dst: Path) -> None:
    """``os.replace`` that waits out a scanner holding the fresh file.

    On Windows a virus scanner or the search indexer can open a file the moment
    it is written, and a rename onto it fails with access denied until they let
    go, a few milliseconds later. POSIX never refuses, so the loop is a no-op there.
    """
    for attempt in range(20):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.01)


def _restrict(path: Path, mode: int) -> None:
    """chmod, ignoring platforms/filesystems that don't support it."""
    try:
        os.chmod(path, mode)
    except OSError:
        pass


#: Windows attribute bits. `INVALID` is what `GetFileAttributesW` answers for a
#: path it cannot read, including one that is not there.
_FILE_ATTRIBUTE_HIDDEN = 0x02
_INVALID_FILE_ATTRIBUTES = -1


def hide_if_dotted(path: Path) -> None:
    """Make a dot-directory hidden in Windows Explorer too.

    A leading dot hides a directory on Linux and macOS and means nothing to
    Windows Explorer, which needs `FILE_ATTRIBUTE_HIDDEN` set. Without this the
    whole visible/hidden split in `layout.py` would work on two platforms out of
    three, and `.data` — the case database — would sit in plain view on the one
    where people are most likely to go tidying.

    The bit is *added* to whatever the directory already carries rather than
    written over it: this runs again on paths that already exist, and a
    wholesale write would drop attributes Windows or the analyst had set.

    Best effort: a filesystem that refuses the attribute (a network share, a FAT
    stick) is not a reason to fail a directory creation.
    """
    if sys.platform != "win32" or not path.name.startswith("."):
        return
    import ctypes

    try:
        kernel32 = ctypes.windll.kernel32
        current = kernel32.GetFileAttributesW(str(path))
        if current == _INVALID_FILE_ATTRIBUTES or current & _FILE_ATTRIBUTE_HIDDEN:
            return
        kernel32.SetFileAttributesW(str(path), current | _FILE_ATTRIBUTE_HIDDEN)
    except (AttributeError, OSError):  # pragma: no cover - Windows only
        pass


def _legacy_destination(path: Path) -> Path:
    """A lossless home for a legacy file when the new location already differs."""
    candidate = path.with_name(f"{path.stem}.legacy{path.suffix}")
    index = 2
    while candidate.exists():
        candidate = path.with_name(f"{path.stem}.legacy-{index}{path.suffix}")
        index += 1
    return candidate


def _migrate_workspace_settings() -> None:
    """Move old workspace settings under ``.azimut/settings/``.

    Each file is an independent atomic rename, so a stopped startup simply
    resumes with whichever legacy names remain. The current location wins if a
    user somehow has both; a differing legacy file is retained beside it under
    a ``.legacy`` name rather than overwritten or discarded.
    """
    directory = settings_dir()
    directory.mkdir(parents=True, exist_ok=True)
    _restrict(directory, 0o700)
    hide_if_dotted(directory)
    for source_dir in (workspace_root(), workspace_root() / ".settings"):
        for name in ("settings.json", "templates.json", "signature.png", "cookies.txt"):
            source = source_dir / name
            if not source.is_file():
                continue
            destination = directory / name
            if destination.exists():
                if source.read_bytes() == destination.read_bytes():
                    source.unlink()
                    _restrict(destination, 0o600)
                    continue
                destination = _legacy_destination(destination)
            source.rename(destination)
            _restrict(destination, 0o600)
    old_directory = workspace_root() / ".settings"
    if old_directory.is_dir() and not any(old_directory.iterdir()):
        old_directory.rmdir()


class WorkspaceMigrationError(RuntimeError):
    """A workspace move stopped because two different entries would collide."""


def _merge_legacy_directory(source: Path, destination: Path) -> None:
    """Move ``source`` into ``destination`` without overwriting anything.

    Moving one child at a time makes a killed migration restartable. Identical
    files left by a previous partial copy collapse safely; different entries
    stop the migration with both originals intact for the future doctor.
    """
    if not source.exists():
        return
    if not source.is_dir() or source.is_symlink():
        raise WorkspaceMigrationError(f"workspace migration expected a directory: {source}")
    destination.mkdir(parents=True, exist_ok=True)
    for child in sorted(source.iterdir(), key=lambda path: path.name):
        target = destination / child.name
        if not target.exists():
            child.rename(target)
            continue
        if (
            child.is_dir()
            and target.is_dir()
            and not child.is_symlink()
            and not target.is_symlink()
        ):
            _merge_legacy_directory(child, target)
            continue
        if child.is_file() and target.is_file() and child.read_bytes() == target.read_bytes():
            child.unlink()
            continue
        raise WorkspaceMigrationError(
            f"workspace migration cannot merge different entries: {child} and {target}"
        )
    source.rmdir()


def _move_case_directories(source: Path, destination: Path) -> None:
    """Move case folders one by one, refusing even a merge-shaped collision."""
    if not source.exists():
        return
    if not source.is_dir() or source.is_symlink():
        raise WorkspaceMigrationError(f"workspace migration expected a directory: {source}")
    destination.mkdir(parents=True, exist_ok=True)
    for child in sorted(source.iterdir(), key=lambda path: path.name):
        target = destination / child.name
        if target.exists():
            raise WorkspaceMigrationError(
                f"workspace migration refuses to merge case directories: {child} and {target}"
            )
        child.rename(target)
    source.rmdir()


def _migrate_workspace_directories() -> None:
    """Flatten old ``cases/`` and hide all workspace machinery.

    Directory renames are used rather than replacement or deletion, including
    for scratch cases, so the operation is portable to Windows and resumes
    cleanly after an interrupted startup.
    """
    root = workspace_root()
    _move_case_directories(root / "scratch", scratch_dir())
    for legacy_name, destination in (
        (".settings", settings_dir()),
        ("bundles", bundles_dir()),
        ("runtime", runtime_dir()),
        ("tile-cache", tile_cache_dir()),
    ):
        _merge_legacy_directory(root / legacy_name, destination)
    _move_case_directories(root / "cases", root)


# from_version -> function(data) returning settings reshaped for from_version+1.
# The runner (migrate_settings) stamps the new number, so a migration only
# rewrites fields. Empty while we're on the first schema.
SETTINGS_MIGRATIONS: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


def _settings_schema(data: dict[str, Any]) -> int:
    """The schema a loaded settings.json declares. Files predating the tag are
    the first schema.

    A number below the first schema is treated as the first: no migration was
    ever written for it, and answering with it would send the runner looking for
    one that cannot exist.
    """
    value = data.get("schema")
    return max(1, value) if isinstance(value, int) else 1


def migrate_settings(data: dict[str, Any]) -> dict[str, Any]:
    """Upgrade a raw settings dict to ``SETTINGS_SCHEMA`` in memory.

    A newer file is returned untouched — update() in load_settings keeps keys
    this build doesn't recognise, so there is nothing to lose by loading it.
    Pure: it never writes. ensure_workspace() persists the result once at start.
    """
    version = _settings_schema(data)
    if data.get("schema") != version:
        # The file declared a number no schema was ever written for, or none at
        # all. Restating it as the one the file is actually being read as keeps
        # the next save from handing the same puzzle back.
        data = {**data, "schema": version}
    for step in range(version, SETTINGS_SCHEMA):
        data = SETTINGS_MIGRATIONS[step](data)
        data["schema"] = step + 1
    return data


def load_settings() -> dict[str, Any]:
    # deep copies: callers mutate nested dicts (usage counters, prefs), and a
    # shallow copy would let that leak into DEFAULT_SETTINGS itself
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return copy.deepcopy(DEFAULT_SETTINGS)
    # Valid JSON that is not an object is as unusable as a truncated file, and
    # it arrives by the same accident. Falling back to defaults is the whole
    # point of the guard above; a file shaped `null` or `[]` must not be the one
    # corruption that takes every settings read — and `ensure_workspace` with
    # it — down at startup.
    if not isinstance(data, dict):
        return copy.deepcopy(DEFAULT_SETTINGS)
    merged = copy.deepcopy(DEFAULT_SETTINGS)
    merged.update(migrate_settings(data))
    return merged


def save_settings(settings: dict[str, Any]) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _restrict(path.parent, 0o700)
    payload = json.dumps(settings, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _restrict(tmp_path, 0o600)
        _replace(tmp_path, path)
        # Holds the user's API keys and pairing token — owner-read/write only.
        _restrict(path, 0o600)
    finally:
        tmp_path.unlink(missing_ok=True)


def month_key(when: datetime | None = None) -> str:
    """The usage-counter bucket for a moment in time: "YYYY-MM" (UTC)."""
    return (when or datetime.now(timezone.utc)).strftime("%Y-%m")


_usage_lock = threading.Lock()  # tile proxy bumps the counter from many threads


def update_settings(mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Load → mutate → save settings.json under the writer lock.

    Every read-modify-write of the file must go through this (or take
    ``_usage_lock`` itself): the tile proxy bumps counters from worker threads,
    and an unlocked save can drop either the counter bump or the caller's
    change (last writer wins on the whole file).
    """
    with _usage_lock:
        settings = load_settings()
        mutate(settings)
        save_settings(settings)
        return settings


# Reusable presets file (templates.json). The families a template can be:
# "proof" (a proof's house style), "post" (a thread skeleton), "map" (a map
# plate's layout with its data taken out), "note" (a note to start others from)
# and "figure" (a note's infographic, chart or map without its data).
TEMPLATE_KINDS = ("proof", "post", "map", "note", "figure")
DEFAULT_TEMPLATES: dict[str, Any] = {"schema": 1, "proof": [], "post": [], "map": [], "note": [], "figure": []}
_templates_lock = threading.Lock()


def load_templates() -> dict[str, Any]:
    try:
        data = json.loads(
            templates_path().read_text(encoding="utf-8"),
            parse_constant=lambda value: (_ for _ in ()).throw(
                ValueError(f"invalid JSON constant: {value}")
            ),
        )
    except FileNotFoundError:
        return copy.deepcopy(DEFAULT_TEMPLATES)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        logger.warning("Ignoring unreadable templates.json: %s", exc)
        return copy.deepcopy(DEFAULT_TEMPLATES)
    return canonical_templates(data)


def canonical_templates(data: Any, *, max_per_kind: int | None = None) -> dict[str, Any]:
    """Every well-formed template record in *data*, and nothing else.

    Shared by the file reader above and by a settings-backup import, so a preset
    restored from another machine passes exactly the checks a preset read off
    disk does — one gate, not two that can drift apart.
    """
    if not isinstance(data, dict) or data.get("schema", 1) != 1:
        logger.warning("Ignoring templates.json with an unsupported root or schema")
        return copy.deepcopy(DEFAULT_TEMPLATES)
    merged = copy.deepcopy(DEFAULT_TEMPLATES)
    for kind in TEMPLATE_KINDS:
        value = data.get(kind)
        if not isinstance(value, list):
            continue
        seen: set[str] = set()
        if max_per_kind is not None:
            value = value[:max_per_kind]
        for item in value:
            if not isinstance(item, dict):
                continue
            template_id = item.get("id")
            name = item.get("name")
            template_data = item.get("data")
            updated_at = item.get("updated_at")
            if (
                not isinstance(template_id, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", template_id)
                or template_id in seen
                or not isinstance(name, str)
                or not name.strip()
                or len(name.strip()) > 120
                or not isinstance(template_data, dict)
                or (updated_at is not None and not isinstance(updated_at, str))
                or (isinstance(updated_at, str) and len(updated_at) > 64)
            ):
                logger.warning("Ignoring malformed %s template record", kind)
                continue
            record = {"id": template_id, "name": name.strip(), "data": template_data}
            if updated_at is not None:
                record["updated_at"] = updated_at
            merged[kind].append(record)
            seen.add(template_id)
    return merged


def save_templates(templates: dict[str, Any]) -> None:
    path = templates_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _restrict(path.parent, 0o700)
    payload = json.dumps(templates, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        _restrict(tmp_path, 0o600)
        _replace(tmp_path, path)
        _restrict(path, 0o600)
    finally:
        tmp_path.unlink(missing_ok=True)


def update_templates(mutate: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Load → mutate → save templates.json under a writer lock."""
    with _templates_lock:
        templates = load_templates()
        mutate(templates)
        save_templates(templates)
        return templates


def record_usage(meter: str, count: int = 1, when: datetime | None = None) -> int:
    """Bump a provider's tile counter for the month; returns the new total.

    Local bookkeeping only (docs/IMAGERY_PROVIDERS.md): billed keyed providers
    (Mapbox, Google) get a per-month tally so the user can watch their quota.
    The counter stays in settings.json and is never transmitted as telemetry.
    """
    with _usage_lock:
        settings = load_settings()
        per_month = settings.setdefault("usage", {}).setdefault(meter, {})
        bucket = month_key(when)
        per_month[bucket] = int(per_month.get(bucket, 0)) + int(count)
        save_settings(settings)
        return per_month[bucket]


def month_usage(meter: str, settings: dict[str, Any] | None = None) -> int:
    """This month's tile tally for a meter."""
    settings = settings or load_settings()
    return int((settings.get("usage", {}).get(meter) or {}).get(month_key(), 0))


def free_tier(meter: str, settings: dict[str, Any] | None = None) -> int | None:
    """This account's monthly free allowance for a meter: the user's own figure
    when they corrected it in Settings, else the documented default.

    None means "unmetered" — no allowance is known, so nothing to block on.
    """
    settings = settings or load_settings()
    override = (settings.get("free_tiers") or {}).get(meter)
    if isinstance(override, (int, float)) and int(override) > 0:
        return int(override)
    return FREE_TIER.get(meter)


def free_tiers(settings: dict[str, Any] | None = None) -> dict[str, int]:
    """Every meter's live allowance — what the UI mirrors (api/settings.py)."""
    settings = settings or load_settings()
    resolved = {}
    for meter in FREE_TIER:
        value = free_tier(meter, settings)
        if value:
            resolved[meter] = value
    return resolved


def usage_blocked(meter: str, settings: dict[str, Any] | None = None) -> bool:
    """True when a metered provider passed BLOCK_SHARE of its free tier and the
    user hasn't opted into overage billing for it (docs/IMAGERY_PROVIDERS.md)."""
    settings = settings or load_settings()
    free = free_tier(meter, settings)
    if not free:
        return False
    if settings.get("usage_overrides", {}).get(meter):
        return False
    return month_usage(meter, settings) >= free * BLOCK_SHARE


def record_provider_status(key_id: str, ok: bool, detail: str = "") -> None:
    """Persist a keyed credential's last known health (DEFAULT_SETTINGS note).

    Only call this for *auth-shaped* verdicts — a key test, or a provider
    rejection that names the key/account (Google's PERMISSION_DENIED, Sentinel
    Hub's "Invalid instance id"). A timeout or DNS hiccup says nothing about
    the key and must never bench a basemap.
    """
    with _usage_lock:  # same file as the counters — same writer lock
        settings = load_settings()
        settings.setdefault("provider_status", {})[key_id] = {
            "ok": bool(ok),
            "detail": str(detail)[:300],
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        save_settings(settings)


def provider_key_bad(key_id: str, settings: dict[str, Any] | None = None) -> bool:
    """True when the key's last recorded verdict was a failure."""
    settings = settings or load_settings()
    status = (settings.get("provider_status") or {}).get(key_id)
    return bool(status) and not (status or {}).get("ok", True)


def ingest_token(rotate: bool = False) -> str:
    """The capture extension's pairing token — minted lazily, kept in settings.json.

    Guards /api/ingest/* (api/ingest.py): the server binds localhost, so the
    token's job is to stop *other local pages and processes* from filing
    images into cases, not to survive a hostile network. ``rotate=True``
    mints a fresh one (Settings), instantly orphaning every paired extension.
    """
    import secrets

    with _usage_lock:  # same file as the counters — same writer lock
        settings = load_settings()
        if rotate or not settings.get("ingest_token"):
            settings["ingest_token"] = secrets.token_urlsafe(24)
            save_settings(settings)
        return settings["ingest_token"]
