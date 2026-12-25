"""REST API for app-wide keys, preferences, usage and proof branding.

Keys and branding stay together under ``.azimut/settings/`` in the workspace
directory, outside cases and exports. Branding is the logo (`/settings/signature`), the
website's own logo (`/settings/site-logo`: POST, DELETE, and GET of the one the site uses,
its own else the logo) and the handwritten signature (`/settings/report-signature`).
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from pathlib import Path
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .. import __version__, config, errors, officialplugins, plugins
from ..engine import (
    diagnostics,
    exportdir,
    extinstall,
    ffmpeg,
    firms,
    fontlibrary,
    githubpages,
    google_tiles,
    iconlibrary,
    iconvector,
    notefill,
    notelook,
    notes_web,
    notes_wordpress,
    reveal,
    scrapers,
    selfupdate,
    sentinel,
    site as site_engine,
    tiles,
    updates,
    workspacemove,
)
from .templates import MAX_PER_KIND as MAX_TEMPLATES_PER_KIND
from ..engine.analysis_models import DetectPrefs, Model, Recipe, stored
from ..engine.saves import places as saveplaces

# A backup carries the signature logo as base64: 4 characters per 3 bytes, plus
# slack for padding and any line breaks a hand-edited file picked up.
SIGNATURE_B64_MAX_CHARS = 4 * (config.SIGNATURE_MAX_BYTES // 3 + 1) + 1024
# The handwritten signature reports print, under the same rule and its own cap.
REPORT_SIGNATURE_B64_MAX_CHARS = 4 * (config.REPORT_SIGNATURE_MAX_BYTES // 3 + 1) + 1024
#: Who signs a report: the name, the role and the organisation, one line each.
REPORT_TEXT_MAX = 80
#: The analyst's website: how long its title and the line under it may be, and what a GoatCounter
#: site code and a Cloudflare Web Analytics token look like ("" for none).
SITE_TITLE_MAX = 120
SITE_TAGLINE_MAX = 200
SITE_CODE = r"^([a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?)?$"
SITE_TOKEN = r"^([A-Za-z0-9_-]{8,64})?$"
CLOUDFLARE_ID = r"^([0-9a-f]{32})?$"

router = APIRouter(prefix="/api", tags=["settings"])

# Keys managed by the Settings imagery tab. Not all of them buy a basemap:
# FIRMS buys a layer laid over whichever one is showing, and is unmetered, so
# the card it gets there carries no meter and no eco threshold.
KEYED_PROVIDERS = ("mapbox", "google", "google_js", "sentinelhub", "firms")
# Providers with configurable eco thresholds. Maps JS is excluded because each
# widget reload is billed.
ECO_TUNABLE = ("mapbox", "google", "sentinelhub")

DEFAULT_HOME_VIEW = config.DEFAULT_SETTINGS["home_view"]
DEFAULT_POST_MENTION = config.DEFAULT_SETTINGS["post_mention"]
DEFAULT_POST_TARGET = config.DEFAULT_SETTINGS["post_target"]
DEFAULT_POST_TEMPLATE = config.DEFAULT_SETTINGS["post_template"]
TEMPLATE_ID = r"^[A-Za-z0-9_-]{1,64}$"
DEFAULT_PROOF_TEMPLATE = config.DEFAULT_SETTINGS["proof_template"]
DEFAULT_SIGNATURE_HANDLE = config.DEFAULT_SETTINGS["signature_handle"]
REPORT_KEYS = ("report_name", "report_role", "report_organisation")


def _report_site(value: str) -> str:
    """The analyst's site as typed, checked as a web folder's address is: `https://` and a
    named site, or "" to take it away; anything else is refused with what is wrong."""
    text = value.strip()
    if text and "://" not in text:
        text = f"https://{text}"
    if not text:
        return ""
    try:
        return notes_web.address(text)
    except notes_web.NotesWebError as exc:
        raise HTTPException(status_code=422, detail=f"The website: {exc}") from exc


def _one_line(value: Any) -> Any:
    """Who signs, on one line: runs of spaces and line breaks become one space."""
    return " ".join(value.split()) if isinstance(value, str) else value


def _kind_templates(value: Any) -> dict[str, str]:
    """Each kind's default post template, the readable ones only: a kind this build
    does not keep, or an id no template can carry, reads as none rather than failing."""
    if not isinstance(value, dict):
        return {}
    return {
        kind: template_id
        for kind, template_id in value.items()
        if kind in config.POST_TEMPLATE_KINDS
        and isinstance(template_id, str)
        and re.fullmatch(TEMPLATE_ID, template_id)
    }


class KeysIn(BaseModel):
    # None = leave untouched; "" (or whitespace) = remove the stored key
    mapbox: str | None = None
    google: str | None = None
    # Maps JavaScript API key — the EEA-viable Google route (widget basemap)
    google_js: str | None = None
    # Sentinel Hub's "key" is a configuration-instance UUID, not a secret token
    sentinelhub: str | None = None
    # NASA FIRMS MAP_KEY: one key for both the global and the US/Canada service
    firms: str | None = None


class HomeView(BaseModel):
    """The map view the Satellite tab opens on. Rejected outside the world."""

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    zoom: int = Field(ge=1, le=21)


class DownloadCookiesIn(BaseModel):
    """Browser login source for gated downloads; file uploads use another route."""

    source: Literal["none", "browser"]
    browser: str | None = None  # required and validated when source == "browser"


# The tour's state: never started, the page it resumes on, or done.
TOUR_PATTERN = r"^(|done|[1-9])$"

# A day as the browser counts it, YYYY-MM-DD, or "" for none yet.
DAY_PATTERN = r"^(\d{4}-\d{2}-\d{2})?$"


class SupportAsk(Model):
    """What the tip card remembers (frontend lib/supportAsk.js)."""

    days: int = Field(default=0, ge=0, le=1_000_000)  # days Azimut was used
    last_day: str = Field(default="", pattern=DAY_PATTERN)  # the last of them
    asked: str = Field(default="", max_length=64)  # the version it last asked on
    asked_day: str = Field(default="", pattern=DAY_PATTERN)
    quiet_day: str = Field(default="", pattern=DAY_PATTERN)  # the update pop-up or What's new showed
    quiet_until: str = Field(default="", pattern=DAY_PATTERN)  # Support pressed: no card before


def _support_ask(saved: Any) -> dict[str, Any]:
    """The tip card's memory as saved, or a fresh one where it cannot be read."""
    try:
        return stored(SupportAsk, saved).model_dump()
    except ValueError:
        return SupportAsk().model_dump()


class PrefsIn(BaseModel):
    """Keyed-provider and display preferences; None leaves a field untouched."""

    # {"mapbox": bool, "google": bool}: basemap on/off without touching the key
    providers_enabled: dict[str, bool] | None = None
    # {"mapbox": bool, ...}: keep serving past the 90% soft block (billed)
    usage_overrides: dict[str, bool] | None = None
    # swap billed basemaps for free imagery at low zoom (≤ eco_max_zoom)
    eco_zoom_fallback: bool | None = None
    eco_max_zoom: int | None = None  # clamped to a sane zoom range
    # per-provider eco thresholds: {"mapbox": 15, "sentinelhub": 0, ...} —
    # value None removes the override (back to provider default / global)
    eco_max_zooms: dict[str, int | None] | None = None
    # per-meter monthly free allowance: {"sentinelhub": 30000} — value None
    # restores the documented default (config.FREE_TIER)
    free_tiers: dict[str, int | None] | None = None
    # display preferences — presentation only, never touches stored artifacts
    coord_format: str | None = None  # one of config.COORD_FORMATS
    units: str | None = None  # one of config.UNIT_SYSTEMS
    home_view: HomeView | None = None  # where the Satellite tab opens
    map_sync: bool | None = None  # Satellite, Compare and Detect share one camera
    detect_view: DetectPrefs | None = None
    # the Sentinel-1 layer radar detections read; "" forgets it
    sentinel1_layer: str | None = Field(default=None, pattern=r"^$|^[A-Z0-9_]{1,40}$")
    # burn a scale bar and a north arrow into captures (the capture menu's tick)
    capture_scale_north: bool | None = None
    # capture the map as drawn, its layers and marks credited (the capture menu's tick)
    capture_layers: bool | None = None
    # add Meta's roads seen from space to a Landmarks area (the switch in its Map data step)
    landmarks_meta_roads: bool | None = None
    post_mention: str | None = None  # handle a new post draft is addressed to
    # the one a new Bluesky post is addressed to; "" is none, and None leaves it as it is
    post_mention_bluesky: str | None = None
    post_target: str | None = None  # social composer a new post draft starts with
    # id of the post template a new draft starts with; "" is the classic layout
    post_template: str | None = Field(default=None, pattern=r"^$|^[A-Za-z0-9_-]{1,64}$")
    # the template each other kind of post starts with, by kind; a kind left out has none
    post_kind_templates: dict[
        Literal["video", "plate", "compare", "free"],
        Annotated[str, Field(pattern=r"^$|^[A-Za-z0-9_-]{1,64}$")],
    ] | None = None
    # id of the proof template New proof starts with; "" is none
    proof_template: str | None = Field(default=None, pattern=r"^$|^[A-Za-z0-9_-]{1,64}$")
    # a play button on each of Geo Proof's panels cut from a video
    proof_scene_plays: bool | None = None
    post_prefill: bool | None = None  # let the extension fill that composer
    post_alt_text: bool | None = None  # an Alt text field under each picture of a post
    reverse_prefill: bool | None = None  # let it open an engine with the image
    support_heartbeat: bool | None = None  # the rail's Support heart beats now and then
    scout_bubble: bool | None = None  # Scout's bubble shows before Scout is installed
    signature_handle: str | None = None  # account handle stamped on opted-in proofs
    # who signs a report: filled into a note's {name}, {role} and {organisation}
    report_name: str | None = Field(default=None, max_length=REPORT_TEXT_MAX)
    report_role: str | None = Field(default=None, max_length=REPORT_TEXT_MAX)
    report_organisation: str | None = Field(default=None, max_length=REPORT_TEXT_MAX)
    # the analyst's own site, linked from a web map's header; "" takes it away
    report_site: str | None = Field(default=None, max_length=REPORT_TEXT_MAX)
    report_credit_azimut: bool | None = None  # a published document ends on "Made with Azimut"
    # the analyst's website (Settings › Website, engine/site.py): its title ("" reads the report
    # name, else the GitHub account), the line under it, whether its home ends on "Made with
    # Azimut", and how its readers are counted: "" nobody, "goatcounter" with the site's code, or
    # "cloudflare" with its public token, then the account ID and the site tag its numbers are read from
    site_title: str | None = Field(default=None, max_length=SITE_TITLE_MAX)
    site_tagline: str | None = Field(default=None, max_length=SITE_TAGLINE_MAX)
    site_credit_azimut: bool | None = None
    site_stats: Literal["", "goatcounter", "cloudflare"] | None = None
    site_stats_code: str | None = Field(default=None, pattern=SITE_CODE)
    site_stats_token: str | None = Field(default=None, pattern=SITE_TOKEN)
    site_stats_account: str | None = Field(default=None, pattern=CLOUDFLARE_ID)
    site_stats_tag: str | None = Field(default=None, pattern=CLOUDFLARE_ID)
    # what each note style carries by default, the whole table as Settings shows it;
    # only what differs from Azimut's own is kept, and {} is Azimut's own throughout
    note_styles: dict[notelook.Style, notelook.StyleChoices] | None = None
    # app self-update pop-up (engine/updates.py) — check on load, and the tag
    # the user muted with "don't show again"
    update_check_on_start: bool | None = None
    update_dismissed_version: str | None = None
    # the binary fetches each newer release on its own; installing waits for a press
    update_auto_download: bool | None = None
    # the first-run tour: "" never started, the page it resumes on, or "done"
    tour: str | None = Field(default=None, pattern=TOUR_PATTERN)
    # the version whose What's new was put away for good
    whats_new_seen: str | None = Field(default=None, max_length=64)
    # Horizon Find's beta notice, read and put away
    find_beta_seen: bool | None = None
    # what the tip card remembers: only the fields sent change, so a tab opened
    # earlier never puts back what another one has moved on
    support_ask: SupportAsk | None = None
    # how much the 3D views draw on this computer
    quality_3d: Literal["full", "balanced", "light"] | None = None
    # login source for gated media downloads (engine/media.py); None leaves it
    download_cookies: DownloadCookiesIn | None = None
    # where each kind of export lands (engine/exportdir.py); "" = the case folder
    export_dirs: dict[str, str] | None = None

    @field_validator(*REPORT_KEYS, "site_title", "site_tagline", mode="before")
    @classmethod
    def report_one_line(cls, value: Any) -> Any:
        return _one_line(value)

    @field_validator("site_stats_code", mode="before")
    @classmethod
    def counter_code(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("site_stats_token", mode="before")
    @classmethod
    def beacon_token(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("site_stats_account", "site_stats_tag", mode="before")
    @classmethod
    def cloudflare_id(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value


def _detect_view(saved: Any) -> dict[str, Any]:
    """Detect's saved view in the shape the prefs PUT takes back."""
    try:
        return stored(DetectPrefs, saved).model_dump()
    except ValueError:
        return dict(config.DEFAULT_SETTINGS["detect_view"])


def _report_text(settings: dict[str, Any], key: str) -> str:
    """One of who signs, as the prefs PUT takes it back: a line, bounded."""
    value = settings.get(key)
    return " ".join(value.split())[:REPORT_TEXT_MAX] if isinstance(value, str) else ""


def _bluesky_mention(settings: dict[str, Any]) -> str | None:
    """The Bluesky mention as chosen, or None while it is not: what reads as no text is
    not a choice, so the app goes on deciding it from the X mention."""
    value = settings.get("post_mention_bluesky")
    return value[:280] if isinstance(value, str) else None


def _quality_3d(settings: dict[str, Any]) -> str:
    """How much the 3D views draw here: a level the app knows, else as they always did."""
    level = settings.get("quality_3d")
    return level if level in ("full", "balanced", "light") else "full"


def _prefs(settings: dict[str, Any]) -> dict[str, Any]:
    """The preference block shared by GET /settings and PUT /settings/prefs."""
    return {
        "providers_enabled": settings.get("providers_enabled", {}),
        "usage_overrides": settings.get("usage_overrides", {}),
        "eco_zoom_fallback": bool(settings.get("eco_zoom_fallback", True)),
        "eco_max_zoom": int(settings.get("eco_max_zoom", config.ECO_MAX_ZOOM)),
        "eco_max_zooms": settings.get("eco_max_zooms", {}),
        # the user's corrections only; `free_tier` below is the resolved figure
        "free_tiers": settings.get("free_tiers", {}),
        "coord_format": settings.get("coord_format", "dd"),
        "units": settings.get("units", "metric"),
        "home_view": settings.get("home_view", DEFAULT_HOME_VIEW),
        "map_sync": bool(settings.get("map_sync", True)),
        "detect_view": _detect_view(settings.get("detect_view")),
        "sentinel1_layer": settings.get("sentinel1_layer", ""),
        "capture_scale_north": bool(settings.get("capture_scale_north", False)),
        "capture_layers": bool(settings.get("capture_layers", False)),
        "landmarks_meta_roads": bool(settings.get("landmarks_meta_roads", True)),
        "post_mention": settings.get("post_mention", DEFAULT_POST_MENTION),
        "post_mention_bluesky": _bluesky_mention(settings),
        "post_target": settings.get("post_target", DEFAULT_POST_TARGET),
        "post_template": settings.get("post_template", DEFAULT_POST_TEMPLATE),
        "post_kind_templates": _kind_templates(settings.get("post_kind_templates")),
        "proof_template": settings.get("proof_template", DEFAULT_PROOF_TEMPLATE),
        "proof_scene_plays": bool(settings.get("proof_scene_plays", True)),
        "post_prefill": bool(settings.get("post_prefill", True)),
        "post_alt_text": bool(settings.get("post_alt_text", False)),
        "reverse_prefill": bool(settings.get("reverse_prefill", True)),
        "support_heartbeat": bool(settings.get("support_heartbeat", True)),
        "scout_bubble": bool(settings.get("scout_bubble", True)),
        "signature_handle": settings.get("signature_handle", DEFAULT_SIGNATURE_HANDLE),
        **{key: _report_text(settings, key) for key in REPORT_KEYS},
        "report_site": notefill.site_of(settings.get("report_site")),
        "report_credit_azimut": settings.get("report_credit_azimut") is True,
        **site_engine.prefs_of(settings),
        # what each style carries, Settings' changes over Azimut's own, and Azimut's own beside it
        "note_styles": {style: profile.as_json() for style, profile in
                        notelook.styles_table(settings.get(notelook.SETTINGS_KEY)).items()},
        "note_styles_default": {style: profile.as_json() for style, profile in notelook.PROFILES.items()},
        "update_check_on_start": bool(settings.get("update_check_on_start", True)),
        "update_dismissed_version": settings.get("update_dismissed_version", ""),
        "update_auto_download": settings.get("update_auto_download") is True,
        "tour": settings.get("tour", ""),
        "whats_new_seen": settings.get("whats_new_seen", ""),
        "find_beta_seen": bool(settings.get("find_beta_seen", False)),
        "support_ask": _support_ask(settings.get("support_ask")),
        "quality_3d": _quality_3d(settings),
        "download_cookies": settings.get("download_cookies", {"source": "none"}),
        "export_dirs": exportdir.saved_dirs(settings),
    }


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    settings = config.load_settings()
    return {
        # keys travel in cleartext by decision: the Settings UI edits them in
        # place, and the loopback bind + Host/Origin guard (server.py) is what
        # keeps other pages from reading them
        "api_keys": settings.get("api_keys", {}),
        "usage": settings.get("usage", {}),
        "month": config.month_key(),
        # last known health per keyed credential — Settings shows a stored
        # failure inline, and a failing key withholds its basemap (tiles.py)
        "provider_status": settings.get("provider_status", {}),
        # whether a logo is on disk — the proof composer's signature control is
        # dead until one is, so it needs to know without fetching the pixels
        "signature": config.signature_path().is_file(),
        # whether the website has a logo of its own, apart from that one
        "site_logo": config.site_logo_path().is_file(),
        # changes with the logo, so every tool asks for the one on disk now
        "logo_rev": _logo_rev(),
        # how the logo editor framed it, or None for the picture as picked
        "logo_look": _logo_look(settings),
        # whether a handwritten signature is on disk, for Settings and the note picker
        "report_signature": config.report_signature_path().is_file(),
        # whether an exported cookies.txt is on disk — Settings shows the file
        # fallback as present without ever serving the session back out
        "cookies_file": config.cookies_file_path().is_file(),
        **_prefs(settings),
        # what the soft block actually measures against: the documented default
        # per meter, or the user's own figure where they corrected it
        "free_tier": config.free_tiers(settings),
        # the shipped defaults, so Settings can show what it's departing from
        "free_tier_default": config.FREE_TIER,
        "block_share": config.BLOCK_SHARE,
        # System: what this build is, and where it keeps its files
        "version": __version__,
        "workspace_root": str(config.workspace_root()),
        # the capture-extension version this build ships — Settings compares it
        # to the installed one (lib/extBridge.js) to flag a stale extension
        "extension_version": extinstall.bundled_version(),
        # capture-extension pairing token (api/ingest.py) — reported only if it
        # already exists; loading Settings no longer mints a credential (POST
        # /settings/ingest-token does, on the user's explicit reveal/copy)
        "ingest_token": settings.get("ingest_token") or "",
    }


@router.get("/settings/ffmpeg")
def ffmpeg_info() -> dict[str, Any]:
    """System: ffmpeg version + where it resolves from. Separate from the
    hot /settings poll because it shells out to ``ffmpeg -version``."""
    return ffmpeg.info()


@router.get("/settings/bundled")
def bundled() -> dict[str, bool]:
    """Which of the parts a frozen build can silently lose are present."""
    return diagnostics.bundled_parts()


@router.get("/settings/ffmpeg/notice")
def ffmpeg_notice() -> PlainTextResponse:
    """The bundled ffmpeg's notice and licence texts, as one page to read."""
    notice = ffmpeg.notice_path()
    if notice is None:
        raise HTTPException(status_code=404, detail="this ffmpeg is not bundled with Azimut")
    texts = [notice.read_text(encoding="utf-8")]
    for text in sorted(notice.parent.glob("*.txt")):
        if text != notice:
            texts.append(f"\n\n===== {text.name} =====\n\n" + text.read_text(encoding="utf-8"))
    return PlainTextResponse("".join(texts))


@router.put("/settings/prefs")
def put_prefs(body: PrefsIn) -> dict[str, Any]:
    # validate before taking the settings lock — a 422 must not hold it
    if body.coord_format is not None and body.coord_format not in config.COORD_FORMATS:
        raise HTTPException(status_code=422, detail=f"unknown coord_format '{body.coord_format}'")
    if body.units is not None and body.units not in config.UNIT_SYSTEMS:
        raise HTTPException(status_code=422, detail=f"unknown units '{body.units}'")
    if body.post_target is not None and body.post_target not in config.POST_TARGETS:
        raise HTTPException(status_code=422, detail=f"unknown post_target '{body.post_target}'")
    if body.download_cookies is not None and body.download_cookies.source == "browser":
        browser = body.download_cookies.browser
        if browser not in config.COOKIE_BROWSERS:
            raise HTTPException(status_code=422, detail=f"unknown browser '{browser}'")
    for kind, folder in (body.export_dirs or {}).items():
        if kind in exportdir.KINDS and folder.strip():
            try:
                exportdir.resolve(folder)
            except exportdir.ExportDirError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
    settings = config.update_settings(lambda s: _apply_prefs(s, body))
    # a login session on disk is a liability once it isn't the chosen source
    if body.download_cookies is not None:
        config.cookies_file_path().unlink(missing_ok=True)
    return _prefs(settings)


def _apply_prefs(settings: dict[str, Any], body: PrefsIn) -> None:
    if body.providers_enabled is not None:
        merged = dict(settings.get("providers_enabled", {}))
        merged.update(
            {k: bool(v) for k, v in body.providers_enabled.items() if k in KEYED_PROVIDERS}
        )
        settings["providers_enabled"] = merged
    if body.usage_overrides is not None:
        merged = dict(settings.get("usage_overrides", {}))
        merged.update({k: bool(v) for k, v in body.usage_overrides.items() if k in KEYED_PROVIDERS})
        settings["usage_overrides"] = merged
    if body.eco_zoom_fallback is not None:
        settings["eco_zoom_fallback"] = bool(body.eco_zoom_fallback)
    if body.eco_max_zoom is not None:
        settings["eco_max_zoom"] = max(1, min(21, int(body.eco_max_zoom)))
    if body.eco_max_zooms is not None:
        merged = dict(settings.get("eco_max_zooms", {}))
        for name, value in body.eco_max_zooms.items():
            if name not in ECO_TUNABLE:
                continue
            if value is None:
                merged.pop(name, None)  # back to provider default / global
            else:
                merged[name] = max(0, min(21, int(value)))  # 0 = eco off for it
        settings["eco_max_zooms"] = merged
    if body.free_tiers is not None:
        merged = dict(settings.get("free_tiers", {}))
        for name, value in body.free_tiers.items():
            if name not in config.FREE_TIER:
                continue
            if value is None:
                merged.pop(name, None)  # back to the documented default
            else:
                # a free tier is a positive count of requests; the ceiling is
                # only there to keep a typo from disabling the guard entirely
                merged[name] = max(1, min(10_000_000, int(value)))
        settings["free_tiers"] = merged
    if body.coord_format is not None:
        settings["coord_format"] = body.coord_format
    if body.units is not None:
        settings["units"] = body.units
    if body.home_view is not None:
        settings["home_view"] = body.home_view.model_dump()
    if body.map_sync is not None:
        settings["map_sync"] = bool(body.map_sync)
    if body.detect_view is not None:
        settings["detect_view"] = body.detect_view.model_dump()
    if body.sentinel1_layer is not None:
        settings["sentinel1_layer"] = body.sentinel1_layer
    if body.capture_scale_north is not None:
        settings["capture_scale_north"] = bool(body.capture_scale_north)
    if body.capture_layers is not None:
        settings["capture_layers"] = bool(body.capture_layers)
    if body.landmarks_meta_roads is not None:
        settings["landmarks_meta_roads"] = bool(body.landmarks_meta_roads)
    if body.post_mention is not None:
        settings["post_mention"] = body.post_mention.strip()[:280]
    if body.post_mention_bluesky is not None:
        settings["post_mention_bluesky"] = body.post_mention_bluesky.strip()[:280]
    if body.post_target is not None:
        settings["post_target"] = body.post_target
    if body.post_template is not None:
        settings["post_template"] = body.post_template
    if body.post_kind_templates is not None:
        # the whole map, as Settings holds it: a kind cleared is a kind left out
        settings["post_kind_templates"] = _kind_templates(body.post_kind_templates)
    if body.proof_template is not None:
        settings["proof_template"] = body.proof_template
    if body.proof_scene_plays is not None:
        settings["proof_scene_plays"] = bool(body.proof_scene_plays)
    if body.post_prefill is not None:
        settings["post_prefill"] = bool(body.post_prefill)
    if body.post_alt_text is not None:
        settings["post_alt_text"] = bool(body.post_alt_text)
    if body.reverse_prefill is not None:
        settings["reverse_prefill"] = bool(body.reverse_prefill)
    if body.support_heartbeat is not None:
        settings["support_heartbeat"] = bool(body.support_heartbeat)
    if body.scout_bubble is not None:
        settings["scout_bubble"] = bool(body.scout_bubble)
    if body.signature_handle is not None:
        settings["signature_handle"] = body.signature_handle.strip()[:64]
    for key in REPORT_KEYS:
        value = getattr(body, key)
        if value is not None:
            settings[key] = value
    if body.report_site is not None:
        settings["report_site"] = _report_site(body.report_site)
    if body.report_credit_azimut is not None:
        settings["report_credit_azimut"] = body.report_credit_azimut
    for key in site_engine.PREF_KEYS:
        if getattr(body, key) is not None:
            settings[key] = getattr(body, key)
    if body.site_stats_tag is not None:
        # a tag typed by hand wins over one found from the site token, and is never looked up
        settings["site_stats_tag_from"] = ""
    if body.note_styles is not None:
        given = {style: choices.model_dump(exclude_none=True) for style, choices in body.note_styles.items()}
        settings[notelook.SETTINGS_KEY] = notelook.saved_styles(given)
    if body.update_check_on_start is not None:
        settings["update_check_on_start"] = bool(body.update_check_on_start)
    if body.update_dismissed_version is not None:
        settings["update_dismissed_version"] = body.update_dismissed_version.strip()[:64]
    if body.update_auto_download is not None:
        settings["update_auto_download"] = bool(body.update_auto_download)
        if not body.update_auto_download:
            selfupdate.discard()  # unticked: no file left waiting beside the binary
    if body.tour is not None:
        settings["tour"] = body.tour
    if body.whats_new_seen is not None:
        settings["whats_new_seen"] = body.whats_new_seen.strip()[:64]
    if body.find_beta_seen is not None:
        settings["find_beta_seen"] = bool(body.find_beta_seen)
    if body.support_ask is not None:
        settings["support_ask"] = {
            **_support_ask(settings.get("support_ask")),
            **body.support_ask.model_dump(exclude_unset=True),
        }
    if body.quality_3d is not None:
        settings["quality_3d"] = body.quality_3d
    if body.export_dirs is not None:
        merged = dict(settings.get("export_dirs", {}))
        for kind, folder in body.export_dirs.items():
            if kind not in exportdir.KINDS:
                continue
            # "" is how the analyst goes back to the case's own exports folder
            merged[kind] = str(exportdir.resolve(folder)) if folder.strip() else ""
        settings["export_dirs"] = merged
    if body.download_cookies is not None:
        dc = body.download_cookies
        settings["download_cookies"] = (
            {"source": "browser", "browser": dc.browser}
            if dc.source == "browser"
            else {"source": "none"}
        )


@router.put("/settings/keys")
def put_keys(body: KeysIn) -> dict[str, Any]:
    def apply(settings: dict[str, Any]) -> None:
        keys = settings.setdefault("api_keys", {})
        status = settings.setdefault("provider_status", {})
        for name in KEYED_PROVIDERS:
            value = getattr(body, name)
            if value is None:
                continue
            value = value.strip()
            if value != keys.get(name):
                # a different credential gets a clean slate: the old verdict was
                # about the old key, and a stale failure would keep the basemap
                # benched (tiles.key_for) with no way back but a manual re-test
                status.pop(name, None)
                if name == "sentinelhub":
                    # the radar layer was one of the old instance's layers
                    settings["sentinel1_layer"] = ""
            if value:
                keys[name] = value
            else:
                keys.pop(name, None)

    settings = config.update_settings(apply)
    return {"api_keys": settings.get("api_keys", {})}


class StatusIn(BaseModel):
    """A browser-side key verdict (Maps JS API keys can only fail in the
    browser — `gm_authFailure` has no server-side equivalent)."""

    ok: bool
    detail: str = ""


# ---- the capture extension's own folder --------------------------------------
#
# Deliberately here and not under /api/ingest/: that prefix is the token-gated
# island whose CORS is opened to *any* extension origin (ingest.install_cors),
# and a route that writes to disk has no business reachable from one. These are
# same-origin app routes, behind the Host/Origin guard like the rest of the API.


@router.get("/settings/extension")
def extension_state() -> dict[str, Any]:
    """What this build ships, what the app's own extension folder holds, and
    where that folder is. Reads disk, never the network."""
    return extinstall.state()


@router.post("/settings/extension/install")
def extension_install() -> dict[str, Any]:
    """Write the shipped extension into the folder the app owns.

    Takes no parameters at all — no path, no payload, nothing off the request.
    The only bytes it can write are the ones this build already ships, into one
    fixed place, so the worst an unexpected caller achieves is re-extracting the
    extension they could have downloaded anyway.
    """
    try:
        return extinstall.install()
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=409, detail=f"cannot write the extension folder: {errors.explain(exc)}") from exc


@router.post("/settings/extension/reveal")
def reveal_extension() -> dict[str, str]:
    """Open the extension folder in the system file manager.

    Secondary to copying the path: the folder is under ``.azimut/``, and pasting
    a path into the browser's "Load unpacked" picker works on all three
    platforms where a file manager needs a graphical session to open into.
    """
    folder = config.extension_dir()
    if not folder.is_dir():
        raise HTTPException(status_code=404, detail="the extension is not installed yet")
    try:
        reveal.reveal(folder)
    except reveal.RevealError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"path": str(folder)}


class FolderIn(BaseModel):
    """A folder the analyst typed. There is no native picker — the GUI-toolkit
    rule forbids one and a browser cannot hand back a real path — so the path
    arrives as text and every check happens server-side."""

    path: str


@router.get("/settings/workspace")
def workspace_status() -> dict[str, Any]:
    """Where the workspace is, and how a move in progress is going."""
    return workspacemove.status()


@router.post("/settings/workspace/inspect")
def inspect_workspace_target(body: FolderIn) -> dict[str, Any]:
    """Read a candidate folder without touching it: what Azimut would do with
    it, what it refuses, and what it wants to warn about first."""
    return workspacemove.inspect_target(body.path)


@router.post("/settings/workspace/use")
def use_workspace_folder(body: FolderIn) -> dict[str, Any]:
    """Use a folder as it is, moving nothing.

    The likely path: someone who already moved the folder by hand, or who wants
    a second workspace. Cases in the current folder stay where they are.
    """
    try:
        return workspacemove.adopt(body.path)
    except workspacemove.MoveError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/settings/workspace/default")
def use_default_workspace() -> dict[str, Any]:
    """Forget the configured location and go back to the default folder."""
    return workspacemove.use_default()


@router.post("/settings/workspace/move")
def move_workspace(body: FolderIn) -> dict[str, Any]:
    """Copy the workspace to a new folder, then switch to it.

    Returns as soon as the work is queued; `GET /settings/workspace` reports
    each step. The old folder is kept until the analyst drops it.
    """
    try:
        return workspacemove.start(body.path)
    except workspacemove.MoveError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/settings/workspace/take")
def take_the_workspace_lock() -> dict[str, Any]:
    """Open a workspace another Azimut appears to hold.

    The last word on a verdict this side of a network share cannot always get
    right: two machines' clocks, or a lock file nobody is left to clear.
    """
    return workspacemove.take_the_lock()


@router.post("/settings/workspace/discard-old")
def discard_old_workspace() -> dict[str, str]:
    """Delete the folder the last move set aside."""
    try:
        return {"path": workspacemove.discard_old()}
    except workspacemove.MoveError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except OSError as exc:
        raise HTTPException(status_code=409, detail=f"could not remove it: {errors.explain(exc)}") from exc


@router.post("/settings/ingest-token/rotate")
def rotate_ingest_token() -> dict[str, Any]:
    """Mint a fresh capture-extension pairing token, orphaning every extension
    paired with the old one (each must paste the new token to reconnect)."""
    return {"ingest_token": config.ingest_token(rotate=True)}


@router.post("/settings/ingest-token")
def mint_ingest_token() -> dict[str, Any]:
    """Return the pairing token, minting it if it doesn't exist yet.

    Split out from GET /settings so merely opening Settings can't create a
    credential: the token is minted only when the user reveals/copies it to
    pair the capture extension."""
    return {"ingest_token": config.ingest_token()}


def _signature_b64(path: Path | None = None, limit: int = config.SIGNATURE_MAX_BYTES) -> str:
    """The signature logo (or the handwritten signature) as base64, or ``""`` when
    there is no usable one.

    Size is read from the directory entry before the bytes are: the upload route
    bounds what Settings accepts, but a file dropped into the workspace by hand
    has been through no gate at all, and a backup is not the place to discover it.
    The same ``valid_signature`` check the upload and the restore apply decides
    whether it travels.
    """
    path = path if path is not None else config.signature_path()
    try:
        if not path.is_file() or path.stat().st_size > limit:
            return ""
        data = path.read_bytes()
    except OSError:
        return ""
    return base64.b64encode(data).decode("ascii") if config.valid_signature(data, limit) else ""


def _restore_picture(encoded: str, path: Path, limit: int) -> bool:
    """A picture from a backup put back, or left out when it does not pass the gate."""
    if not encoded:
        return False
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        return False
    if not config.valid_signature(data, limit):
        return False
    config.write_private(path, data)
    return True


@router.get("/settings/export")
def export_settings() -> Response:
    """Download everything app-wide that isn't a case, so another machine can be
    set up identically (POST /settings/import).

    Seven things in one: portable settings, templates.json, the signature logo (with
    the picture a framed one was drawn from), the website's own logo and the
    handwritten signature reports print, each base64-encoded, the icon library,
    each icon's PNG base64-encoded, and the font library, each font file
    base64-encoded. It carries the user's own API keys by
    design — it's a local download of secrets that already live in their workspace.

    Deliberately absent: export destinations (absolute paths chosen on this
    machine), how much the 3D views draw (this machine's graphics card), the
    half-written Copernicus layer in the picker, the plugins and which of them are
    switched on (which code runs is this computer's own choice, and a plugin's
    secrets stay in its own folder), where cases are saved (a folder of this computer),
    ``saves.json`` (the keys of the cases saved from here: another computer opens them with
    their password), ``cookies.txt`` (a live login session), ``publishing.json`` (the WordPress
    application password, the GitHub token and the Cloudflare API token: live
    credentials stay on the machine that made them, while the site's address, the
    username, the GitHub account, repository and branch, and the Cloudflare account
    ID and site tag travel), the cases themselves
    (portable folders already), the extension folder the app owns
    (``config.extension_dir()`` — those are this build's own bundled bytes, and
    the new machine's Install button writes its own copy, which the browser has
    to be pointed at there anyway), and a signature that isn't a valid PNG
    within the size gate.
    """
    portable_settings = config.load_settings()
    portable_settings.pop("export_dirs", None)
    # A layer half-written in the picker is this machine's scratch work, replaced
    # by the next preview. The saved ones travel, in sentinel_layers.
    portable_settings.pop("sentinel_draft_layer", None)
    # How much the 3D views draw answers this computer's graphics card, not the next one's.
    portable_settings.pop("quality_3d", None)
    # Which plugins run is this computer's choice: a restored backup switches none on.
    portable_settings.pop("plugins_enabled", None)
    # Where cases are saved is a folder of this computer, or a repository reached with a token that
    # stays here. The name the saves are signed with and the reminder travel.
    portable_settings.pop("saves_place", None)
    # A machine that never paired has no token to carry, and an empty one would
    # unpair the machine this backup is restored on.
    if not portable_settings.get("ingest_token"):
        portable_settings.pop("ingest_token", None)
    bundle = {
        "settings": portable_settings,
        "templates": config.load_templates(),
        "signature_png": _signature_b64(),
        # the picture a framed logo was drawn from, so it can be framed again there
        "logo_original_png": _signature_b64(config.logo_original_path()),
        "site_logo_png": _signature_b64(config.site_logo_path()),
        "report_signature_png": _signature_b64(config.report_signature_path(), config.REPORT_SIGNATURE_MAX_BYTES),
        "icons": iconlibrary.backup(),
        "fonts": fontlibrary.backup(),
    }
    payload = json.dumps(bundle, indent=2, ensure_ascii=False)
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="azimut-backup.json"'},
    )


ShortId = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")]
SecretValue = Annotated[str, Field(max_length=4096)]
UsageMonth = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
UsageCount = Annotated[int, Field(ge=0, le=1_000_000_000_000)]
FreeTier = Annotated[int, Field(ge=1, le=10_000_000)]
EcoZoom = Annotated[int, Field(ge=0, le=21)]


class ImportedTileProvider(BaseModel):
    """Canonical shape of a custom XYZ provider in a settings backup."""

    model_config = ConfigDict(extra="ignore", strict=True)

    id: ShortId
    url: str = Field(min_length=1, max_length=2048)
    label: str | None = Field(default=None, max_length=120)
    attribution: str | None = Field(default=None, max_length=500)
    max_zoom: int = Field(default=19, ge=1, le=24)
    imagery: bool = True
    tile_size: Literal[256, 512] = 256


class ImportedSentinelLayer(BaseModel):
    """Canonical shape of a Copernicus layer written in Azimut, in a backup.

    The analyst's own work, and no credential: a script is carried across
    machines like an analyzer recipe is. The instance it reads through is
    named by `base`, which the receiving configuration must also serve.
    """

    model_config = ConfigDict(extra="ignore", strict=True)

    id: str = Field(pattern=r"^[A-Z0-9_]{1,40}$")
    label: str = Field(default="", max_length=60)
    base: str = Field(default="TRUE_COLOR", pattern=r"^[A-Z0-9_]{1,40}$")
    script: str = Field(min_length=1, max_length=sentinel.CUSTOM_SCRIPT_MAX)
    hint: str = Field(default="", max_length=160)
    #: How a form wrote it, if one did. Typed loosely and re-read through
    #: `sentinel.parse_form` on load: a memo a newer build wrote travels
    #: without this one having to understand it.
    form: dict[str, Any] | None = None


class ImportedProviderStatus(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)

    ok: bool
    detail: str = Field(default="", max_length=300)
    at: str = Field(default="", max_length=64)


class ImportedHomeView(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    zoom: int = Field(ge=1, le=21)


class ImportedDownloadCookies(BaseModel):
    """The gated-download login source, as a backup can legitimately carry it.

    ``browser`` travels — the analyst's choice of browser is a preference, and
    the second machine reads that browser's own live cookies. ``file`` does not:
    the backup deliberately leaves ``cookies.txt`` behind (a live session), so a
    restore that pointed at it would select a file that isn't there. It lands on
    ``none`` instead, which is the state the app is built to work in.
    """

    model_config = ConfigDict(extra="ignore", strict=True)

    source: Literal["none", "browser", "file"] = "none"
    browser: str | None = Field(default=None, max_length=32)

    @field_validator("browser")
    @classmethod
    def known_browser(cls, value: str | None) -> str | None:
        return value if value in config.COOKIE_BROWSERS else None

    @model_validator(mode="after")
    def resolvable_source(self) -> ImportedDownloadCookies:
        if self.source == "browser" and self.browser is None:
            return ImportedDownloadCookies(source="none")
        if self.source == "file":
            return ImportedDownloadCookies(source="none")
        return self


HexColour = Annotated[str, Field(pattern=r"^#[0-9a-f]{6}$")]


class LogoLook(BaseModel):
    """How the logo editor framed the logo (``frontend/src/lib/logoLook.js``).

    The browser draws it, the server only keeps it. Radius, border and padding are
    shares of the drawn logo's short side; zoom and the offsets count in the
    picture's own box.
    """

    model_config = ConfigDict(extra="ignore")

    shape: Literal["rectangle", "rounded", "circle"] = "rectangle"
    radius: float = Field(default=0.2, ge=0, le=0.5)
    border: float = Field(default=0, ge=0, le=0.15)
    colour: HexColour = "#ffffff"
    fill: str = Field(default="", pattern=r"^$|^#[0-9a-f]{6}$")
    padding: float = Field(default=0, ge=0, le=0.25)
    zoom: float = Field(default=1, ge=0.5, le=4)
    x: float = Field(default=0, ge=-1, le=1)
    y: float = Field(default=0, ge=-1, le=1)


class ImportedSettings(BaseModel):
    """Validated, canonical subset of a settings backup.

    Unknown top-level and provider keys are ignored for forward compatibility.
    Every key this build recognises is strictly typed and bounded before the
    live file is touched.
    """

    model_config = ConfigDict(extra="ignore", strict=True, populate_by_name=True)

    analyzers: list[Recipe] = Field(default_factory=list, max_length=100)
    detect_view: DetectPrefs = Field(default_factory=DetectPrefs)
    sentinel1_layer: str = Field(default="", pattern=r"^$|^[A-Z0-9_]{1,40}$")

    schema_version: int = Field(
        default=config.SETTINGS_SCHEMA,
        alias="schema",
        ge=config.SETTINGS_SCHEMA,
        le=config.SETTINGS_SCHEMA,
    )
    sentinel_layers: list[ImportedSentinelLayer] = Field(default_factory=list, max_length=40)
    tile_providers: list[ImportedTileProvider] = Field(default_factory=list, max_length=100)
    api_keys: dict[ShortId, SecretValue] = Field(default_factory=dict, max_length=128)
    usage: dict[ShortId, dict[UsageMonth, UsageCount]] = Field(default_factory=dict, max_length=128)
    providers_enabled: dict[ShortId, bool] = Field(default_factory=dict, max_length=128)
    usage_overrides: dict[ShortId, bool] = Field(default_factory=dict, max_length=128)
    free_tiers: dict[ShortId, FreeTier] = Field(default_factory=dict, max_length=128)
    provider_status: dict[ShortId, ImportedProviderStatus] = Field(
        default_factory=dict, max_length=128
    )
    eco_zoom_fallback: bool = True
    eco_max_zoom: int = Field(default=config.ECO_MAX_ZOOM, ge=1, le=21)
    eco_max_zooms: dict[ShortId, EcoZoom] = Field(default_factory=dict, max_length=128)
    coord_format: Literal["dd", "dms", "mgrs"] = "dd"
    units: Literal["metric", "imperial"] = "metric"
    home_view: ImportedHomeView = Field(
        default_factory=lambda: ImportedHomeView.model_validate(DEFAULT_HOME_VIEW)
    )
    map_sync: bool = True
    capture_scale_north: bool = False
    capture_layers: bool = False
    landmarks_meta_roads: bool = True
    post_mention: str = Field(default=DEFAULT_POST_MENTION, max_length=280)
    # None is not chosen yet, as a backup from before it says by leaving it out
    post_mention_bluesky: str | None = Field(default=None, max_length=280)
    post_target: str = DEFAULT_POST_TARGET
    post_template: str = DEFAULT_POST_TEMPLATE
    post_kind_templates: dict[str, Any] = Field(default_factory=dict, max_length=16)
    proof_template: str = DEFAULT_PROOF_TEMPLATE
    proof_scene_plays: bool = True
    post_prefill: bool = True
    post_alt_text: bool = False
    reverse_prefill: bool = True
    support_heartbeat: bool = True
    scout_bubble: bool = True
    # what saved cases are signed with, and the reminder; where they go stays on its computer
    saves_name: str = Field(default="", max_length=200)
    saves_remind: Literal[3, 7, 0] = 3
    signature_handle: str = Field(default=DEFAULT_SIGNATURE_HANDLE, max_length=64)
    report_name: str = Field(default="", max_length=REPORT_TEXT_MAX)
    report_role: str = Field(default="", max_length=REPORT_TEXT_MAX)
    report_organisation: str = Field(default="", max_length=REPORT_TEXT_MAX)
    report_site: str = Field(default="", max_length=REPORT_TEXT_MAX)
    report_credit_azimut: bool = False
    # the analyst's website: each part read as Settings reads it, so one this build cannot read is
    # none rather than a refused backup
    site_title: str = Field(default="", max_length=SITE_TITLE_MAX)
    site_tagline: str = Field(default="", max_length=SITE_TAGLINE_MAX)
    site_credit_azimut: bool = True
    site_stats: str = ""
    site_stats_code: str = Field(default="", max_length=64)
    site_stats_token: str = Field(default="", max_length=128)
    site_stats_account: str = Field(default="", max_length=64)
    site_stats_tag: str = Field(default="", max_length=64)
    site_stats_tag_from: str = Field(default="", max_length=128)
    github_categories: list[str] = Field(default_factory=list, max_length=100)
    github_categories_added: list[str] = Field(default_factory=list, max_length=100)
    # what each note style carries: only what differs from Azimut's own, read the way
    # the app reads its own (a value this build cannot read keeps Azimut's)
    note_styles: dict[str, Any] = Field(default_factory=dict, max_length=16)
    ingest_token: str = Field(default="", max_length=128, pattern=r"^[A-Za-z0-9_-]*$")
    update_check_on_start: bool = True
    update_dismissed_version: str = Field(default="", max_length=64)
    update_auto_download: bool = False
    tour: str = Field(default="", pattern=TOUR_PATTERN)
    whats_new_seen: str = Field(default="", max_length=64)
    find_beta_seen: bool = False
    support_ask: SupportAsk = Field(default_factory=SupportAsk)
    download_cookies: ImportedDownloadCookies = Field(default_factory=ImportedDownloadCookies)
    logo_look: LogoLook | None = None
    # the WordPress site a note is sent to and its user; the password never travels
    wordpress_site: str = Field(default="", max_length=notes_wordpress.MAX_ADDRESS + 20)
    wordpress_user: str = Field(default="", max_length=notes_wordpress.MAX_USER + 20)

    @field_validator("saves_name")
    @classmethod
    def readable_saves_name(cls, value: str) -> str:
        return saveplaces.clean_name(value)

    @field_validator("wordpress_site")
    @classmethod
    def readable_wordpress_site(cls, value: str) -> str:
        """An address Settings would refuse reads as none rather than failing the backup."""
        try:
            return notes_wordpress.site_address(value)
        except notes_wordpress.WordPressError:
            return ""

    @field_validator("wordpress_user")
    @classmethod
    def readable_wordpress_user(cls, value: str) -> str:
        try:
            return notes_wordpress.user_name(value)
        except notes_wordpress.WordPressError:
            return ""

    # the GitHub repository a web folder is published to; the token never travels
    github_account: str = Field(default="", max_length=60)
    github_repo: str = Field(default=githubpages.DEFAULT_REPO, max_length=120)
    github_branch: str = Field(default=githubpages.DEFAULT_BRANCH, max_length=120)
    github_site: str = Field(default="", max_length=notes_web.MAX_ADDRESS + 20)

    @field_validator("github_account")
    @classmethod
    def readable_github_account(cls, value: str) -> str:
        """A name GitHub would refuse reads as none rather than failing the backup."""
        try:
            return githubpages.account_name(value)
        except githubpages.GitHubError:
            return ""

    @field_validator("github_repo")
    @classmethod
    def readable_github_repo(cls, value: str) -> str:
        try:
            return githubpages.repository_name(value) or githubpages.DEFAULT_REPO
        except githubpages.GitHubError:
            return githubpages.DEFAULT_REPO

    @field_validator("github_branch")
    @classmethod
    def readable_github_branch(cls, value: str) -> str:
        try:
            return githubpages.branch_name(value) or githubpages.DEFAULT_BRANCH
        except githubpages.GitHubError:
            return githubpages.DEFAULT_BRANCH

    @field_validator("github_site")
    @classmethod
    def readable_github_site(cls, value: str) -> str:
        try:
            return notes_web.address(value)
        except notes_web.NotesWebError:
            return ""

    @field_validator("github_categories", "github_categories_added", mode="before")
    @classmethod
    def readable_github_categories(cls, value: Any) -> Any:
        return site_engine.categories_read(value)

    @field_validator("site_title", "site_tagline", mode="before")
    @classmethod
    def readable_site_line(cls, value: Any) -> Any:
        return _one_line(value)

    @field_validator("site_stats")
    @classmethod
    def readable_site_stats(cls, value: str) -> str:
        return value if value in site_engine.STATS else ""

    @field_validator("site_stats_code")
    @classmethod
    def readable_site_stats_code(cls, value: str) -> str:
        code = value.strip().lower()
        return code if site_engine.COUNTER_CODE.match(code) else ""

    @field_validator("site_stats_token", "site_stats_tag_from")
    @classmethod
    def readable_site_stats_token(cls, value: str) -> str:
        token = value.strip()
        return token if site_engine.BEACON_TOKEN.match(token) else ""

    @field_validator("site_stats_account", "site_stats_tag")
    @classmethod
    def readable_cloudflare_id(cls, value: str) -> str:
        return site_engine.cloudflare_id(value)

    @field_validator("note_styles", mode="before")
    @classmethod
    def readable_note_styles(cls, value: Any) -> Any:
        """Styles' defaults this build reads, the rest Azimut's own, rather than failing the backup."""
        return notelook.saved_styles(value)

    @field_validator("logo_look", mode="before")
    @classmethod
    def readable_logo_look(cls, value: Any) -> Any:
        """A look this build cannot read leaves the logo plain rather than failing the backup."""
        if value is None:
            return None
        try:
            return LogoLook.model_validate(value)
        except ValueError:
            return None

    @field_validator("analyzers", mode="before")
    @classmethod
    def readable_analyzers(cls, value: Any) -> Any:
        """Analyzers read the way the library reads its own.

        A field a later version dropped is ignored, and one that no longer reads
        at all is left out, as the library leaves it out, rather than refusing
        the whole backup over it.
        """
        if not isinstance(value, list):
            return value
        kept = []
        for raw in value:
            try:
                kept.append(stored(Recipe, raw))
            except ValueError:
                continue
        return kept

    @field_validator("detect_view", mode="before")
    @classmethod
    def readable_detect_view(cls, value: Any) -> Any:
        try:
            return stored(DetectPrefs, value)
        except ValueError:
            return DetectPrefs()

    @field_validator("support_ask", mode="before")
    @classmethod
    def readable_support_ask(cls, value: Any) -> Any:
        """A card memory that cannot be read starts over rather than failing the backup."""
        try:
            return stored(SupportAsk, value)
        except ValueError:
            return SupportAsk()

    @field_validator("api_keys")
    @classmethod
    def canonical_keys(cls, value: dict[str, str]) -> dict[str, str]:
        return {key: secret for key, raw in value.items() if (secret := raw.strip())}

    @field_validator("providers_enabled", "usage_overrides")
    @classmethod
    def canonical_keyed_flags(cls, value: dict[str, bool]) -> dict[str, bool]:
        return {key: enabled for key, enabled in value.items() if key in KEYED_PROVIDERS}

    @field_validator("free_tiers", "provider_status")
    @classmethod
    def canonical_meter_maps(cls, value: dict[str, Any]) -> dict[str, Any]:
        return {key: item for key, item in value.items() if key in config.FREE_TIER}

    @field_validator("eco_max_zooms")
    @classmethod
    def canonical_eco_zooms(cls, value: dict[str, int]) -> dict[str, int]:
        return {key: zoom for key, zoom in value.items() if key in ECO_TUNABLE}

    @field_validator("post_mention", "signature_handle", "update_dismissed_version")
    @classmethod
    def strip_short_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("post_mention_bluesky")
    @classmethod
    def strip_chosen_mention(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None

    @field_validator(*REPORT_KEYS, mode="before")
    @classmethod
    def report_one_line(cls, value: Any) -> Any:
        return _one_line(value)

    @field_validator("post_target")
    @classmethod
    def known_target(cls, value: str) -> str:
        """A target this build no longer offers falls back rather than failing.

        Typed as a plain string for that reason: a backup written while Mastodon
        was a target would otherwise be refused *whole* — keys, presets and all —
        over one preference the analyst can set again in a click. The live PUT
        still refuses an unknown target, where the caller is the UI and a wrong
        value is a bug rather than a machine's history.
        """
        return value if value in config.POST_TARGETS else DEFAULT_POST_TARGET

    @field_validator("post_template", "proof_template")
    @classmethod
    def readable_template_id(cls, value: str) -> str:
        """An id no template carries reads as none rather than failing the backup."""
        return value if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) else ""

    @field_validator("post_kind_templates", mode="before")
    @classmethod
    def readable_kind_templates(cls, value: Any) -> dict[str, str]:
        """Each kind's default read as the live route reads it, the unreadable left out."""
        return _kind_templates(value)


class ImportedIcon(BaseModel):
    """One icon of a backed-up library; the picture faces the import's own checks."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(default="Icon", max_length=iconlibrary.MAX_NAME * 2)
    group: str = Field(default="", max_length=iconlibrary.MAX_GROUP * 2)
    mode: Literal["disc", "image"] = "image"
    aliases: list[Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]] = Field(default_factory=list, max_length=iconlibrary.MAX_ALIASES)
    png_base64: str = Field(max_length=iconlibrary.MAX_BACKUP_B64)
    #: Its vector copy, cleaned again through the allowlist an import's goes through.
    svg: str = Field(default="", max_length=iconvector.MAX_SOURCE_BYTES)


class ImportedFont(BaseModel):
    """One face of a backed-up font library; the file faces the import's own checks."""

    model_config = ConfigDict(extra="ignore")

    font_base64: str = Field(max_length=fontlibrary.MAX_BACKUP_B64)


class ImportIn(BaseModel):
    """A previously exported backup. Only keys Azimut recognises are applied —
    anything else in the file is ignored, so a hand-edited or foreign JSON can't
    inject arbitrary state.

    Every part is optional: a backup written before that part existed restores
    the parts it does have.
    """

    settings: ImportedSettings = Field(default_factory=ImportedSettings)
    templates: dict[str, Any] = Field(default_factory=dict)
    # Base64 of the signature PNG. Bounded as a string first — decoding a
    # megabytes-long field only to reject it is work an untrusted body shouldn't
    # get. The decoded bytes then face config.valid_signature().
    signature_png: str = Field(default="", max_length=SIGNATURE_B64_MAX_CHARS)
    #: The picture a framed logo was drawn from, bounded and gated as the logo.
    logo_original_png: str = Field(default="", max_length=SIGNATURE_B64_MAX_CHARS)
    #: The website's own logo, bounded and gated as the logo is.
    site_logo_png: str = Field(default="", max_length=SIGNATURE_B64_MAX_CHARS)
    #: The handwritten signature reports print, bounded and gated the same way.
    report_signature_png: str = Field(default="", max_length=REPORT_SIGNATURE_B64_MAX_CHARS)
    #: The icon library, each picture re-encoded as an import would be (`iconlibrary.restore`).
    icons: list[ImportedIcon] = Field(default_factory=list, max_length=iconlibrary.MAX_ICONS)
    #: The font library, each file read again as an import reads it (`fontlibrary.restore`).
    fonts: list[ImportedFont] = Field(default_factory=list, max_length=fontlibrary.MAX_FACES)


@router.post("/settings/import")
def import_settings(body: ImportIn) -> dict[str, Any]:
    canonical = body.settings.model_dump(exclude_unset=True, by_alias=True)
    # Older backups wrote an empty token for a machine that never paired. Taking it
    # would unpair this one, and its extension would stop with no word why.
    if not canonical.get("ingest_token"):
        canonical.pop("ingest_token", None)
    # The logo's frame travels with the logo it drew, below, never on its own.
    logo_look = canonical.pop("logo_look", None)
    applied = sorted(canonical)

    def apply(settings: dict[str, Any]) -> None:
        for key in applied:
            settings[key] = canonical[key]

    config.update_settings(apply)

    # Templates pass the same validation as a templates.json read off disk, so a
    # restored preset can't be shaped differently from a saved one.
    templates = 0
    if body.templates:
        restored = config.canonical_templates(body.templates, max_per_kind=MAX_TEMPLATES_PER_KIND)
        templates = sum(len(restored[kind]) for kind in config.TEMPLATE_KINDS)
        if templates:
            # Merged by id, as the icons are: the backup's template replaces the one of
            # the same id, and those made only on this machine stay.
            here = config.load_templates()
            for kind in config.TEMPLATE_KINDS:
                incoming = {item["id"]: item for item in restored[kind]}
                kept = [incoming.pop(item["id"], item) for item in here[kind]]
                restored[kind] = kept + list(incoming.values())
            config.save_templates(restored)

    # A malformed logo or signature is dropped rather than failing the whole
    # restore: the keys and presets are the valuable part, and the user can
    # re-upload a PNG.
    signature = _restore_picture(body.signature_png, config.signature_path(), config.SIGNATURE_MAX_BYTES)
    if signature:
        # A backup without the original holds a logo as picked: this machine's
        # original and frame belong to the logo just replaced.
        original = _restore_picture(body.logo_original_png, config.logo_original_path(), config.SIGNATURE_MAX_BYTES)
        if not original:
            config.logo_original_path().unlink(missing_ok=True)
        _set_logo_look(logo_look if original else None)
    site_logo = _restore_picture(body.site_logo_png, config.site_logo_path(), config.SIGNATURE_MAX_BYTES)
    report_signature = _restore_picture(
        body.report_signature_png, config.report_signature_path(), config.REPORT_SIGNATURE_MAX_BYTES
    )
    icons = iconlibrary.restore([icon.model_dump() for icon in body.icons]) if body.icons else 0
    fonts = fontlibrary.restore([font.model_dump() for font in body.fonts]) if body.fonts else 0
    return {"imported": applied, "templates": templates, "signature": signature, "site_logo": site_logo,
            "report_signature": report_signature, "icons": icons, "fonts": fonts}


@router.post("/settings/keys/{provider}/status")
def report_key_status(provider: str, body: StatusIn) -> dict[str, Any]:
    """Persist a key verdict the frontend established itself.

    Two callers: the Settings Test button for the Maps JS key (loads the real
    widget and listens for gm_authFailure), and the live map when a widget
    fails auth mid-session — both make tiles.all_providers withhold the dead
    basemap until the key changes or a later test passes.
    """
    if provider not in KEYED_PROVIDERS:
        raise HTTPException(status_code=404, detail=f"unknown keyed provider '{provider}'")
    config.record_provider_status(provider, body.ok, body.detail)
    return {"ok": body.ok, "detail": body.detail}


@router.post("/settings/keys/{provider}/test")
def test_key(provider: str) -> dict[str, Any]:
    """Exercise the saved key against the real service — never raises on a bad
    key, so the settings tab can show the provider's error message inline.
    Every verdict is persisted (record_provider_status): a failing key benches
    its basemap, a passing test puts it back."""
    key = (config.load_settings().get("api_keys") or {}).get(provider)
    if not key:
        raise HTTPException(status_code=404, detail=f"no {provider} key saved")

    def verdict(ok: bool, detail: str) -> dict[str, Any]:
        # A provider may quote the credential back ("Invalid instance id: <id>"),
        # and this sentence is shown, stored and carried by the settings backup.
        detail = detail.replace(key, "<key>")
        config.record_provider_status(provider, ok, detail)
        return {"ok": ok, "detail": detail}

    if provider == "google":
        try:
            google_tiles.invalidate(key)  # force a fresh mint — that's the test
            google_tiles.session_token(key)
            return verdict(True, "session token created")
        except Exception as exc:
            return verdict(False, tiles.upstream_failure(exc))
    if provider == "google_js":
        # A JS-API key only proves itself in a browser (gm_authFailure); the
        # Settings tab runs that test and reports through /status above.
        return {"ok": None, "detail": "tested in the browser"}
    if provider == "mapbox":
        url = tiles.MAPBOX_SATELLITE_URL.replace("{key}", key).format(z=0, x=0, y=0)
        try:
            response = httpx.get(url, headers={"User-Agent": tiles.USER_AGENT}, timeout=10)
            response.raise_for_status()
            return verdict(True, "tile fetched")
        except Exception as exc:
            return verdict(False, tiles.upstream_failure(exc))
    if provider == "firms":
        # The key is *asked about*, not used. A GetMap proves nothing here:
        # FIRMS answers a key it rejects with 200 and a 28 KB picture saying so
        # (`firms.PLACARD_SHA256`), so a test that fetched a tile called every
        # bad key good. This endpoint exists to answer the question, and answers
        # 403 with a sentence when the answer is no.
        try:
            response = httpx.get(
                firms.STATUS_URL,
                params={"MAP_KEY": key},
                headers={"User-Agent": tiles.USER_AGENT},
                timeout=15,
            )
            if response.status_code >= 400:
                return verdict(False, firms.status_error(response.text))
            return verdict(True, "key accepted")
        except Exception as exc:
            return verdict(False, tiles.upstream_failure(exc))
    if provider == "sentinelhub":
        # One real tile over Paris (grid level 13 → TILEMATRIX 14). This checks
        # the instance id *and* that the instance actually has a TRUE_COLOR
        # layer — the wrong template answers 400 rather than a blank tile, so
        # the two mistakes a user can make here are both caught.
        url = tiles.tile_url(
            sentinel.wmts_url().replace("{key}", key), 13, 4151, 2818, zoom_offset=1
        )
        try:
            response = httpx.get(url, headers={"User-Agent": tiles.USER_AGENT}, timeout=10)
            if response.status_code == 400:
                return verdict(False, _wmts_error(response.text))
            response.raise_for_status()
            return verdict(True, "tile fetched")
        except Exception as exc:
            return verdict(False, tiles.upstream_failure(exc))
    raise HTTPException(status_code=404, detail=f"unknown keyed provider '{provider}'")


def _wmts_error(body: str) -> str:
    """The human half of an OGC ExceptionReport ("Invalid instance id: …").

    Sentinel Hub says exactly what is wrong; showing that beats "400 Bad
    Request". Falls back to the raw body if it isn't the XML we expect.
    """
    match = re.search(r"<ows:ExceptionText>(.*?)</ows:ExceptionText>", body, re.S)
    return match.group(1).strip() if match else body.strip()[:200]


# ---- signature: the analyst's logo, stamped onto proofs they choose to sign ---


# The logo changes at a fixed address: without this, a browser keeps the one it
# read first for a while, and a proof or a plate goes on drawing it.
NO_CACHE = {"Cache-Control": "no-cache"}


def _logo_rev() -> str:
    """A token that changes whenever the logo does, for the address tools read it at."""
    try:
        return str(config.signature_path().stat().st_mtime_ns)
    except OSError:
        return ""


@router.get("/settings/signature.png")
def get_signature() -> FileResponse:
    path = config.signature_path()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="no signature saved")
    return FileResponse(path, media_type="image/png", headers=NO_CACHE)


async def _read_logo(file: UploadFile) -> bytes:
    """A logo picture's bytes: PNG only, and small — see config.PNG_MAGIC."""
    data = await file.read(config.SIGNATURE_MAX_BYTES + 1)
    if len(data) > config.SIGNATURE_MAX_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"signature must be under {config.SIGNATURE_MAX_BYTES // 1024 // 1024} MB",
        )
    # sniff the bytes rather than trust the filename or the browser's content-type
    if not config.valid_signature(data):
        raise HTTPException(status_code=422, detail="signature must be a PNG image")
    return data


def _logo_look(settings: dict[str, Any]) -> dict[str, Any] | None:
    """The look the logo was framed with, while its original is still kept.

    Without the original there is nothing to frame again, and handing the look
    back would have the editor draw a second frame over the first.
    """
    raw = settings.get("logo_look")
    if not raw or not config.logo_original_path().is_file():
        return None
    try:
        return LogoLook.model_validate(raw).model_dump()
    except ValueError:
        return None


def _set_logo_look(look: dict[str, Any] | None) -> None:
    def apply(settings: dict[str, Any]) -> None:
        settings["logo_look"] = look

    config.update_settings(apply)


@router.post("/settings/signature")
async def put_signature(
    file: UploadFile,
    original: UploadFile | None = None,
    look: str | None = Form(default=None, max_length=2000),
) -> dict[str, Any]:
    """Replace the stored logo.

    With a ``look``, ``file`` is the logo the editor drew and ``original`` the
    picture it was drawn from, kept so the next edit starts from it again rather
    than framing the frame. Without one, the logo is the picture as picked and no
    original is kept.
    """
    data = await _read_logo(file)
    framed: LogoLook | None = None
    source: bytes | None = None
    if look is not None:
        try:
            framed = LogoLook.model_validate_json(look)
        except ValueError:
            raise HTTPException(status_code=422, detail="the logo's frame does not read") from None
        if original is None:
            raise HTTPException(status_code=422, detail="a framed logo needs the picture it was drawn from")
        source = await _read_logo(original)
    if source is not None:
        config.write_private(config.logo_original_path(), source)
    else:
        config.logo_original_path().unlink(missing_ok=True)
    config.write_private(config.signature_path(), data)
    _set_logo_look(framed.model_dump() if framed else None)
    return {"signature": True}


@router.get("/settings/logo-original.png")
def get_logo_original() -> FileResponse:
    """The picture a framed logo was drawn from, for the logo editor to start again."""
    path = config.logo_original_path()
    if not path.is_file():
        raise HTTPException(status_code=404, detail="the logo is not framed")
    return FileResponse(path, media_type="image/png", headers=NO_CACHE)


@router.delete("/settings/signature")
def delete_signature() -> dict[str, Any]:
    config.signature_path().unlink(missing_ok=True)
    config.logo_original_path().unlink(missing_ok=True)
    _set_logo_look(None)
    return {"signature": False}


# ---- the website's own logo: its pages carry it, else the Publishing logo ----------


@router.post("/settings/site-logo")
async def put_site_logo(file: UploadFile) -> dict[str, Any]:
    """Give the website a logo of its own. PNG only, and small, as the logo is."""
    config.write_private(config.site_logo_path(), await _read_logo(file))
    return {"site_logo": True}


@router.delete("/settings/site-logo")
def delete_site_logo() -> dict[str, Any]:
    """Back to the Publishing logo."""
    config.site_logo_path().unlink(missing_ok=True)
    return {"site_logo": False}


@router.get("/settings/site-logo.png")
def get_site_logo() -> Response:
    """The logo the website uses now: its own, else the Publishing logo."""
    found = config.site_logo()
    if found is None:
        raise HTTPException(status_code=404, detail="no logo for the site")
    return Response(content=found[0], media_type="image/png", headers=NO_CACHE)


# ---- the handwritten signature a report prints (azimut:my-signature) ----------


@router.post("/settings/report-signature")
async def put_report_signature(file: UploadFile) -> dict[str, Any]:
    """Replace the handwritten signature reports print. PNG only, and small."""
    limit = config.REPORT_SIGNATURE_MAX_BYTES
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"signature must be under {limit // 1024 // 1024} MB")
    if not config.valid_signature(data, limit):
        raise HTTPException(status_code=422, detail="signature must be a PNG image")
    config.write_private(config.report_signature_path(), data)
    return {"report_signature": True}


@router.delete("/settings/report-signature")
def delete_report_signature() -> dict[str, Any]:
    config.report_signature_path().unlink(missing_ok=True)
    return {"report_signature": False}


# ---- cookies.txt: the fallback login source where reading the browser can't --

# A Netscape cookies.txt is a few KB; this bounds an untrusted upload, it isn't
# a real limit. The browser path needs no file at all.
COOKIES_FILE_MAX_BYTES = 1 * 1024 * 1024


@router.post("/settings/cookies-file")
async def put_cookies_file(file: UploadFile) -> dict[str, Any]:
    """Store an exported cookies.txt and select it as the download login source.

    The bytes are a live session, so the file is written 0600 beside
    settings.json and never served back out.
    """
    data = await file.read(COOKIES_FILE_MAX_BYTES + 1)
    if len(data) > COOKIES_FILE_MAX_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"cookies file must be under {COOKIES_FILE_MAX_BYTES // 1024 // 1024} MB",
        )
    path = config.cookies_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    config._restrict(path, 0o600)
    settings = config.update_settings(
        lambda s: s.__setitem__("download_cookies", {"source": "file", "file": path.name})
    )
    return _prefs(settings)


@router.delete("/settings/cookies-file")
def delete_cookies_file() -> dict[str, Any]:
    config.cookies_file_path().unlink(missing_ok=True)
    settings = config.update_settings(
        lambda s: s.__setitem__("download_cookies", {"source": "none"})
    )
    return _prefs(settings)


# ---- scrapers: the two dependencies that rot on someone else's schedule -------


@router.get("/settings/scrapers")
def get_scrapers(check: bool = False) -> dict[str, Any]:
    """Versions of yt-dlp/gallery-dl in use. ``check=true`` asks PyPI what's newer.

    The check is opt-in and user-triggered: Azimut is local-first, so merely
    opening Settings must never reach the network (engine/scrapers.py status()).
    """
    return {"scrapers": scrapers.status(check_pypi=check)}


@router.get("/settings/update")
def check_app_update(check: bool = False) -> dict[str, Any]:
    """This build's version, and — with ``check=true`` — whether GitHub has a
    newer release. For the binary, which has no package manager to ask.

    Opt-in and user-triggered like the scraper check: without ``check`` it
    reports the current version and touches no network (engine/updates.py).
    ``install`` says how this copy updates: the program file to replace and the
    workspace that stays put, or a pip install that has its own command.
    """
    install = {**updates.install(), "workspace": str(config.workspace_root())}
    # where the one-click update stands: read from this process, never the network
    self_update = selfupdate.status()
    if not check:
        return {
            "current": __version__,
            "latest": None,
            "update_available": False,
            "install": install,
            "self_update": self_update,
            "plugins": [],
        }
    asset = updates.asset_name() if install["kind"] == "binary" else None
    # `download`: whether Azimut can fetch it itself, the site holding the public edition alone
    newer = [{**one, "download": officialplugins.replaceable(one["id"], one["current"])}
             for one in updates.check_plugins(plugins.installed_versions())]
    return {**updates.check(__version__, asset=asset), "install": install, "self_update": self_update,
            "plugins": newer}


class PrepareIn(BaseModel):
    tag: str = Field(max_length=32)
    # Try again: a release that failed in this run is otherwise left alone until the next start
    retry: bool = False


@router.post("/settings/update/prepare")
def prepare_app_update(body: PrepareIn) -> dict[str, Any]:
    """Fetch, check and try a newer release beside the binary. Installs nothing.

    Only with Download new versions automatically ticked: the box is the analyst's
    say-so for this download, and the server holds to it whoever asks."""
    if config.load_settings().get("update_auto_download") is not True:
        raise HTTPException(status_code=409, detail="Download new versions automatically is off.")
    try:
        return selfupdate.prepare(body.tag, retry=body.retry)
    except selfupdate.UpdateRefused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/settings/update/install")
def install_app_update() -> dict[str, Any]:
    """Install the prepared release: the server stops, the binary is swapped and starts
    again on the same port. The tab waits for /api/health to name the new version."""
    from .. import server as server_module

    try:
        return selfupdate.install(server_module.SERVE_PORT or 0)
    except selfupdate.UpdateRefused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/settings/diagnostics")
def get_diagnostics(summary: str = "", kind: str = diagnostics.DEFAULT_KIND) -> dict[str, str]:
    """The bug-report body and a pre-filled GitHub issue link for it.

    Pure local text: version, OS and the in-memory warning tail, with paths, the
    account name, case names and credentials scrubbed (engine/diagnostics.py, which
    owns the list and why each entry is on it). Touches no network —
    the user's browser opens the returned link on a click, so About can show the
    exact report first. ``summary`` is what the user typed; the engine caps it
    (``MAX_SUMMARY_CHARS``) rather than refusing it — losing a typed paragraph to
    a 422 is worse than shortening it, and the HTTP layer bounds the request line
    long before a summary could grow into a payload.
    """
    return diagnostics.payload(summary, kind=kind)


@router.post("/settings/scrapers/{dist}/update")
def update_scraper(dist: str) -> dict[str, Any]:
    """Fetch the latest wheel for one scraper into the workspace.

    Never raises on a failed download — the settings tab shows the reason
    inline, the same way the API-key test does. The previous copy stays live.
    """
    if dist not in scrapers.SCRAPERS:
        raise HTTPException(status_code=404, detail=f"unknown scraper '{dist}'")
    try:
        return {"ok": True, **scrapers.update(dist)}
    except Exception as exc:
        return {"ok": False, "dist": dist, "detail": str(exc)}


@router.delete("/settings/scrapers/{dist}")
def reset_scraper(dist: str) -> dict[str, Any]:
    """Discard the updated copy and go back to the version this build shipped."""
    if dist not in scrapers.SCRAPERS:
        raise HTTPException(status_code=404, detail=f"unknown scraper '{dist}'")
    return {"ok": True, **scrapers.reset(dist)}
