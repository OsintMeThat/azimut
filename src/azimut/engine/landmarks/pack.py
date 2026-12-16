"""OpenStreetMap country packs: everything OpenStreetMap holds round an area, for the tags the map tiles
don't carry (man_made=mast, chimneys, military=*, natural=tree, any key=value).

**Offered where it helps, never on its own.** Geofabrik (`download.geofabrik.de`) cuts OpenStreetMap into
extracts by continent, country and region and lists them with their outlines (`index-v1.json`, 3.5 MB).
The list is read on the analyst's press (`check`), kept, and read again on a later press past `LIST_DAYS`.
For an area, `lookup` then says, from the disk alone, every country the area touches, each with its
smallest extract covering the area's part of it, its size (read on the same press), and whether it is on
the disk and how old, the country covering most of the area first: an area across a border names both.
A pack downloads on a press of its own (`start`), its size said first, refused past `PACK_MAX_BYTES` or
past the free disk; Geofabrik's checksum is read first and the file checked against it. The list and the
checksum are read over HTTPS only; the pack itself comes from Geofabrik's own redirect to a dated file,
over plain HTTP, and the checksum is what vouches for its bytes. Any failure ends the download with its
reason; nothing is kept of it.

**Kept under the workspace.** A pack lives in `packs_dir()/<id>/` (`<id>.osm.pbf` and `pack.json`), written
in a folder beside it and swapped in by renaming (`dirswap`), so a reader never sees half a pack and Windows
can replace one it holds open. Pressing again downloads it afresh; `remove` deletes one. `sweep`, at the
workspace's opening, clears what a stopped download left and holds the packs under `PACKS_BUDGET`, the
oldest downloaded going first.

**Read for an area, on demand.** A pack is a whole country; an area needs a few square kilometres of it.
A pack is read for an area its outline meets (not its box: Alaska and Fiji straddle the antimeridian).
`osmpbf.read` goes through the file once, keeping what falls in the area's detail ring (the area and
`AreaTiles.detail_m` round it, the ring the clues ask, where the tiles' points are read too): tagged nodes,
ways with a node inside, and multipolygons' outer rings, as points, lines or areas, with what each was drawn
as (a node, a way, a relation), every tag on them but what says nothing a filter asks (addresses, notes,
sources); names are kept, for a filter (`filters.py`) asking for a shop whose name starts with BLA. The same
pass keeps the area's whole OpenStreetMap model (`osmarea.py`: every node, way and relation, ids, members
and all tags) for an Overpass query (`qlrun.py`). Past `NODES_MAX` nodes it stops and says the area is too dense: a reading peaks at about
66 bytes a node (5.3 million nodes of Yemen, ways and tags included, took 395 MB and 11 s), so some 400 MB
at the cap. The detail ring of a 30 by 30 km area holds a few million nodes even in a large city. That index is kept on the disk per area and pack
(`cache/landmarks/osm-pack/`), read again only when the pack changes. A reading that fails says why and is
tried again on the analyst's next press (a score or a look at the map). A tag then reads it as the tiles'
tags read theirs (`tags.TagLayer`): never trusted to be complete, so it counts for a place and never against
one unless the analyst says it is surely mapped.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import shutil
import threading
import time
import zipfile
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import cv2
import httpx
import numpy as np

from ... import config
from .. import dirswap, tiles
from . import data, osmarea, osmpbf
from . import grid as g
from . import tags as t

logger = logging.getLogger(__name__)

HOST = "download.geofabrik.de"
LIST_URL = f"https://{HOST}/index-v1.json"
#: Geofabrik's list is read again on a press past this age.
LIST_DAYS = 30
LIST_MAX_BYTES = 40 * 2**20
#: A size read on a press is read again past this age.
SIZE_DAYS = 1
#: The largest pack offered: a US state or a German Land is under it, a continent is not.
PACK_MAX_BYTES = 3 * 2**30
#: Room left on the disk past a pack's own size.
DISK_SPARE = 500 * 2**20
CHUNK = 1 << 20
TIMEOUT = httpx.Timeout(30.0, read=120.0)
#: A pack's id as Geofabrik writes it: "yemen", "us/california".
PACK_ID = r"^[a-z0-9][a-z0-9/_.-]{0,80}$"
_PACK_ID = re.compile(PACK_ID)
#: The raster an area's share of each region is read on, cells a side.
SHARE_CELLS = 128
#: The least share of an area a region must cover to be named.
SHARE_MIN = 0.001
#: What one area's index keeps at most: things, and the points laying them; and the nodes a reading holds.
THINGS_MAX = 300_000
POINTS_MAX = 6_000_000
NODES_MAX = 6_000_000
#: What the packs may take on the disk (`sweep`): a few countries, the oldest downloaded going first.
PACKS_BUDGET = 8 * 2**30
#: A staging folder this old is a download that died with its process.
STAGING_HOURS = 6
#: The nodes read round the area past its grid, degrees, so a way leaving the grid keeps its shape.
MARGIN_DEG = 0.01
#: A pack's tags listed for an area at most, the most frequent first.
LISTED_MAX = 300
#: A tag the analyst names is read on things holding it, as a line this wide (metres).
LINE_WIDTH_M = 5.0
INDEXES_KEPT = 4
#: A multipolygon's rings are kept as things of their own, ids below every node's and way's (OpenStreetMap's
#: ids stay under 2^40), this many rings a relation at most.
RELATION_IDS = -(2**50)
RELATION_RINGS = 1024

#: Tags that say nothing a photo shows, or nothing a filter asks: left out of a pack's index. Names are kept
#: (`name`, `name:en`, `alt_name`...): a filter may ask for a shop whose name starts with BLA.
_DROPPED = re.compile(
    r"^(addr:.*|source|source:.*|.*:source|note|note:.*|fixme|FIXME|description"
    r"|description:.*|wikidata|.*:wikidata|wikipedia|.*:wikipedia|wikimedia_commons|image|website|url|phone|fax"
    r"|email|contact:.*|opening_hours.*|created_by|check_date.*|survey.*|is_in.*|GNS:.*|population.*|ref"
    r"|.*_ref|ref:.*|tiger:.*|gnis:.*|NHD:.*|osak:.*|ele:.*|start_date|.*:date)$"
)
#: What an area's index holds and how; a kept index of another version is read again.
INDEX_VERSION = 3
#: The tagged things one reading keeps for the area's whole model (`osmarea.py`), plain buildings included.
FULL_MOST = 600_000
#: A tag a reading keeps: keys and values past these lengths are not ones a filter or a query names.
KEY_MAX, VALUE_MAX = 64, 255
#: The keys whose values are listed for an area (any key=value may still be named).
LISTED_KEYS = frozenset({
    "amenity", "man_made", "power", "military", "natural", "landuse", "leisure", "historic", "tourism",
    "building", "barrier", "highway", "railway", "waterway", "aeroway", "shop", "office", "craft", "emergency",
    "tower:type", "religion", "sport", "surface", "crop", "generator:source", "plant:source", "water", "wetland",
    "healthcare", "bridge", "telecom", "communication:mobile_phone", "denomination", "ruins", "trees",
})
#: A closed way is an area when it holds one of these keys (or area=yes), unless one of `_NOT_AREA` says
#: otherwise.
_AREA_KEYS = frozenset({
    "building", "landuse", "natural", "leisure", "amenity", "military", "aeroway", "historic", "tourism",
    "shop", "water", "wetland", "place", "man_made", "power", "landcover", "craft", "office", "ruins",
})
_NOT_AREA = {
    "natural": {"coastline", "cliff", "ridge", "arete", "tree_row", "earth_bank", "gully", "valley"},
    "man_made": {"pipeline", "embankment", "cutline", "groyne", "breakwater", "dyke"},
    "power": {"line", "minor_line", "cable"},
    "aeroway": {"runway", "taxiway"},
}

Box = tuple[float, float, float, float]


def packs_dir() -> Path:
    """Where the packs are kept: the workspace's cache, never beside the program."""
    return config.internal_dir() / "cache" / "osm-packs"


def _folder(pack_id: str) -> Path:
    return packs_dir() / pack_id.replace("/", "--")


def _list_path() -> Path:
    return packs_dir() / "index-v1.json"


def _sizes_path() -> Path:
    return packs_dir() / "sizes.json"


def _index_dir() -> Path:
    return data.cache_dir() / "osm-pack"


# -- the pack dictionary: tags only a pack holds, named -----------------------------------


def _d(tag: str, label: str, group: str, geometry: t.Geometry, *, syn: Sequence[str] = (), mass: bool = False,
       article: str = "", plural: str = "") -> t.Tag:
    return t.define(tag, label, group, None, geometry, None, syn=syn, mass=mass, article=article, plural=plural,
                source=t.PACK, trusted=False)


#: Tags the tiles don't carry, with a name; any other key=value a pack holds is said as itself.
DICTIONARY: tuple[t.Tag, ...] = (
    _d("man_made=mast", "Mast", "Power and telecoms", "point", syn=("antenna", "radio mast", "aerial", "guyed mast")),
    _d("man_made=tower", "Tower", "Buildings and structures", "point", syn=("tower",)),
    _d("man_made=antenna", "Antenna", "Power and telecoms", "point", syn=("aerial", "dish"), article="an"),
    _d("man_made=satellite_dish", "Satellite dish", "Power and telecoms", "point", syn=("dish",)),
    _d("power=pole", "Power pole", "Power and telecoms", "point", syn=("utility pole", "electricity pole")),
    _d("power=transformer", "Transformer", "Power and telecoms", "point"),
    _d("man_made=chimney", "Chimney", "Buildings and structures", "point", syn=("smokestack", "stack")),
    _d("man_made=water_well", "Water well", "Water", "point", syn=("well", "borehole")),
    _d("man_made=water_tap", "Water tap", "Water", "point", syn=("tap", "standpipe")),
    _d("man_made=water_works", "Water works", "Water", "point", syn=("pumping station", "treatment plant")),
    _d("man_made=wastewater_plant", "Wastewater plant", "Water", "area", syn=("sewage works",)),
    _d("man_made=reservoir_covered", "Covered reservoir", "Water", "area", syn=("water tank",)),
    _d("natural=spring", "Spring", "Water", "point", syn=("source",)),
    _d("waterway=waterfall", "Waterfall", "Water", "point", syn=("falls", "cascade")),
    _d("waterway=weir", "Weir", "Water", "line"),
    _d("man_made=windmill", "Windmill", "Buildings and structures", "point", syn=("mill",)),
    _d("man_made=lighthouse", "Lighthouse", "Buildings and structures", "point", syn=("beacon",)),
    _d("man_made=crane", "Crane", "Buildings and structures", "point", syn=("tower crane", "gantry")),
    _d("man_made=works", "Factory", "Buildings and structures", "area", syn=("works", "plant", "mill")),
    _d("man_made=flagpole", "Flagpole", "Buildings and structures", "point", syn=("flag",)),
    _d("man_made=bridge", "Bridge outline", "Transport", "area", syn=("bridge",)),
    _d("building=mosque", "Mosque building", "Religion", "area", syn=("masjid",)),
    _d("building=church", "Church building", "Religion", "area", syn=("chapel",)),
    _d("building=school", "School building", "Public services", "area"),
    _d("building=hospital", "Hospital building", "Public services", "area"),
    _d("building=hut", "Hut", "Buildings and structures", "area", syn=("tukul", "shack", "cabin")),
    _d("building=ruins", "Ruined building", "History and tourism", "area", syn=("ruin",)),
    _d("building=construction", "Building under construction", "Buildings and structures", "area"),
    _d("building=industrial", "Industrial building", "Buildings and structures", "area", syn=("factory",),
       article="an"),
    _d("building=warehouse", "Warehouse", "Buildings and structures", "area", syn=("depot", "shed")),
    _d("building=greenhouse", "Greenhouse", "Buildings and structures", "area", syn=("glasshouse", "polytunnel")),
    _d("building=apartments", "Apartment block", "Buildings and structures", "area", syn=("flats", "tower block"),
       article="an"),
    _d("building=tent", "Tent", "Buildings and structures", "area", syn=("camp",)),
    _d("landuse=greenhouse_horticulture", "Greenhouses", "Land", "area", syn=("polytunnels",), mass=True),
    _d("landuse=landfill", "Landfill", "Land", "area", syn=("dump", "rubbish tip"), mass=True),
    _d("landuse=construction", "Construction site", "Land", "area", syn=("building site",)),
    _d("landuse=brownfield", "Brownfield", "Land", "area", syn=("waste ground", "cleared land"), mass=True),
    _d("landuse=salt_pond", "Salt pans", "Land", "area", syn=("salt works", "saltern"), mass=True),
    _d("natural=tree", "Single tree", "Land", "point", syn=("tree",)),
    _d("natural=tree_row", "Row of trees", "Land", "line", syn=("tree line", "avenue of trees")),
    _d("natural=rock", "Rock", "Land", "point", syn=("boulder", "outcrop")),
    _d("natural=stone", "Large stone", "Land", "point", syn=("boulder", "erratic")),
    _d("natural=cave_entrance", "Cave entrance", "Land", "point", syn=("cave",)),
    _d("natural=valley", "Valley", "Land", "line"),
    _d("barrier=hedge", "Hedge", "Buildings and structures", "line", syn=("hedgerow",)),
    _d("barrier=retaining_wall", "Retaining wall", "Buildings and structures", "line", syn=("terrace wall",)),
    _d("military=barracks", "Barracks", "Military", "area", syn=("garrison", "military camp"), plural="Barracks"),
    _d("military=checkpoint", "Military checkpoint", "Military", "point", syn=("checkpoint", "roadblock")),
    _d("military=bunker", "Bunker", "Military", "point", syn=("pillbox", "blockhouse")),
    _d("military=airfield", "Military airfield", "Military", "area", syn=("air base", "airbase")),
    _d("military=range", "Firing range", "Military", "area", syn=("shooting range", "training area")),
    _d("military=trench", "Trench", "Military", "line", syn=("earthwork", "berm")),
    _d("military=danger_area", "Military danger area", "Military", "area", syn=("restricted area",)),
    _d("historic=archaeological_site", "Archaeological site", "History and tourism", "point", syn=("dig", "tell"),
       article="an"),
    _d("historic=tomb", "Tomb", "History and tourism", "point", syn=("mausoleum", "shrine", "qubba")),
    _d("historic=fort", "Fort", "History and tourism", "point", syn=("fortification",)),
    _d("historic=memorial", "Memorial", "History and tourism", "point", syn=("plaque", "war memorial")),
    _d("amenity=shelter", "Shelter", "Public services", "point", syn=("hut", "bus shelter")),
    _d("amenity=water_point", "Water point", "Water", "point", syn=("water distribution",)),
    _d("aeroway=hangar", "Hangar", "Transport", "area", syn=("aircraft shed",)),
    _d("highway=traffic_signals", "Traffic lights", "Transport", "point", syn=("traffic signals", "stop light"),
       plural="Traffic lights"),
    _d("highway=street_lamp", "Street lamp", "Transport", "point", syn=("lamp post", "street light")),
    _d("railway=level_crossing", "Level crossing", "Transport", "point", syn=("railway crossing",)),
)
_BY_TAG = {entry.tag: entry for entry in DICTIONARY}


def entry(tag: str) -> t.Tag | None:
    """The pack dictionary's tag named so; None for one it does not name (said as itself)."""
    return _BY_TAG.get(tag)


# -- Geofabrik's list ----------------------------------------------------------------------


@dataclass(frozen=True)
class Region:
    """One of Geofabrik's extracts: its outline as rings of (lon, lat), and how deep it sits (0 continent)."""

    id: str
    name: str
    parent: str | None
    url: str
    depth: int
    polygons: tuple[tuple[np.ndarray, ...], ...]
    #: Each polygon's own box: Geofabrik splits an outline at the antimeridian, so no box spans the globe.
    boxes: tuple[Box, ...]


class Unavailable(Exception):
    """Geofabrik could not be read just now, or answered what it should not."""


_list_lock = threading.Lock()
_regions: tuple[float, dict[str, Region]] | None = None


def _parse(raw: bytes) -> dict[str, Region]:
    """Geofabrik's list as regions; ValueError on one that is not it."""
    listed = json.loads(raw)
    features = listed.get("features") if isinstance(listed, dict) else None
    if not isinstance(features, list):
        raise ValueError("not Geofabrik's list of extracts")
    found: dict[str, tuple[str, str | None, str, tuple[tuple[np.ndarray, ...], ...]]] = {}
    for feature in features:
        props = feature.get("properties") if isinstance(feature, dict) else None
        geometry = feature.get("geometry") if isinstance(feature, dict) else None
        if not isinstance(props, dict) or not isinstance(geometry, dict):
            continue
        ident, name, parent = props.get("id"), props.get("name"), props.get("parent")
        url = (props.get("urls") or {}).get("pbf") if isinstance(props.get("urls"), dict) else None
        if not (isinstance(ident, str) and _PACK_ID.match(ident) and isinstance(name, str) and isinstance(url, str)):
            continue
        if not url.startswith(f"https://{HOST}/") or not url.endswith(".osm.pbf"):
            continue
        coords = geometry.get("coordinates")
        if geometry.get("type") == "Polygon":
            coords = [coords]
        if geometry.get("type") not in ("Polygon", "MultiPolygon") or not isinstance(coords, list):
            continue
        try:
            polygons = tuple(tuple(np.asarray(ring, dtype=np.float64).reshape(-1, 2) for ring in polygon)
                             for polygon in coords)
        except (TypeError, ValueError):
            continue
        found[ident] = (name[:120], parent if isinstance(parent, str) else None, url, polygons)
    regions: dict[str, Region] = {}
    for ident, (name, parent, url, polygons) in found.items():
        depth, up = 0, parent
        while up is not None and up in found and depth < 8:
            depth += 1
            up = found[up][1]
        boxes = tuple(_box_of(polygon) for polygon in polygons if polygon and len(polygon[0]))
        if boxes:
            regions[ident] = Region(ident, name, parent, url, depth, polygons, boxes)
    if not regions:
        raise ValueError("Geofabrik's list names no extract")
    return regions


def _box_of(polygon: Sequence[np.ndarray]) -> Box:
    """(south, west, north, east) of a polygon's outer ring, given as (lon, lat) rows."""
    ring = polygon[0]
    return float(ring[:, 1].min()), float(ring[:, 0].min()), float(ring[:, 1].max()), float(ring[:, 0].max())


def regions() -> dict[str, Region] | None:
    """Geofabrik's extracts as kept on the disk; None before the list was ever read."""
    global _regions
    path = _list_path()
    try:
        stamp = path.stat().st_mtime
    except OSError:
        return None
    with _list_lock:
        if _regions is not None and _regions[0] == stamp:
            return _regions[1]
        try:
            parsed = _parse(path.read_bytes())
        except (OSError, ValueError):
            return None
        _regions = (stamp, parsed)
        return parsed


def _age_days(path: Path) -> float | None:
    try:
        return max(0.0, (time.time() - path.stat().st_mtime) / 86400)
    except OSError:
        return None


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers={"User-Agent": tiles.USER_AGENT})


def _get(client: httpx.Client, url: str, method: str = "GET", stream: bool = False,
         secure: bool = True) -> httpx.Response:
    """A request to Geofabrik, following its redirects only within its own host and its standard ports. The
    list and a checksum are `secure`: read over HTTPS alone. A pack is not (Geofabrik sends its latest name
    to a dated file over plain HTTP): the checksum vouches for its bytes."""
    for _ in range(4):
        where = httpx.URL(url)
        if where.host != HOST:
            raise Unavailable(f"Geofabrik pointed away from {HOST}")
        allowed = {"https": (None, 443)} if secure else {"https": (None, 443), "http": (None, 80)}
        if where.port not in allowed.get(where.scheme, ()):
            raise Unavailable("Geofabrik answered over a connection the pack cannot be trusted through")
        try:
            request = client.build_request(method, url)
            response = client.send(request, stream=stream)
        except httpx.HTTPError as exc:
            raise Unavailable(f"Geofabrik could not be reached just now ({tiles.upstream_failure(exc)})") from exc
        if response.status_code in (301, 302, 303, 307, 308) and "location" in response.headers:
            url = str(response.url.join(response.headers["location"]))
            response.close()
            continue
        if response.status_code != 200:
            response.close()
            raise Unavailable(f"Geofabrik answered {response.status_code}")
        return response
    raise Unavailable("Geofabrik redirected too many times")


def refresh_list(client: httpx.Client | None = None) -> None:
    """Read Geofabrik's list of extracts, on the analyst's press, and keep it."""
    own = client is None
    client = client or _client()
    try:
        response = _get(client, LIST_URL, stream=True)
        body = bytearray()
        try:
            for chunk in response.iter_bytes(CHUNK):
                body += chunk
                if len(body) > LIST_MAX_BYTES:
                    raise Unavailable("Geofabrik's list is larger than it should be")
        except httpx.HTTPError as exc:
            raise Unavailable(f"Geofabrik's list was cut short ({tiles.upstream_failure(exc)})") from exc
        finally:
            response.close()
    finally:
        if own:
            client.close()
    try:
        _parse(bytes(body))
    except ValueError as exc:
        raise Unavailable(f"Geofabrik's list could not be read ({exc})") from exc
    path = _list_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_bytes(bytes(body))
    dirswap.replace_file(part, path)


def _sizes() -> dict[str, dict[str, float]]:
    try:
        kept = json.loads(_sizes_path().read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in kept.items() if isinstance(v, dict) and isinstance(v.get("bytes"), int)} \
        if isinstance(kept, dict) else {}


def _keep_sizes(sizes: dict[str, dict[str, float]]) -> None:
    path = _sizes_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_text(json.dumps(sizes), "utf-8")
    dirswap.replace_file(part, path)


def _measure(client: httpx.Client, ids: Sequence[str], known: dict[str, Region]) -> None:
    """Read the size of each pack named, on the press that named them."""
    sizes = _sizes()
    for ident in ids:
        kept = sizes.get(ident)
        if kept is not None and time.time() - kept.get("at", 0) < SIZE_DAYS * 86400:
            continue
        try:
            response = _get(client, known[ident].url, method="HEAD", secure=False)
        except Unavailable:
            continue
        length = response.headers.get("content-length", "")
        response.close()
        if length.isdigit():
            sizes[ident] = {"bytes": int(length), "at": time.time()}
    _keep_sizes(sizes)


# -- which packs cover an area ---------------------------------------------------------------


def _mask(rings: Sequence[np.ndarray], box: Box) -> np.ndarray:
    """Rings of (lon, lat) filled on `SHARE_CELLS` cells over a box (even-odd: holes stay out)."""
    south, west, north, east = box
    out = np.zeros((SHARE_CELLS, SHARE_CELLS), dtype=np.uint8)
    cols = SHARE_CELLS / max(east - west, 1e-9)
    rows = SHARE_CELLS / max(north - south, 1e-9)
    shifted = [np.round(np.stack([(r[:, 0] - west) * cols * 16, (north - r[:, 1]) * rows * 16], axis=1))
               .clip(-(1 << 24), 1 << 24).astype(np.int32) for r in rings if len(r) >= 3]
    if shifted:
        cv2.fillPoly(out, shifted, 1, cv2.LINE_8, 4)
    return out.astype(bool)


def _area_box(area: Sequence[tuple[float, float]]) -> Box:
    lats = [p[0] for p in area]
    lons = [p[1] for p in area]
    return min(lats), min(lons), max(lats), max(lons)


def shares(area: Sequence[tuple[float, float]], known: dict[str, Region]) -> dict[str, float]:
    """The share of the area each extract covers, those past `SHARE_MIN`."""
    box = _area_box(area)
    inside = _mask([np.array([(lon, lat) for lat, lon in area], dtype=np.float64)], box)
    total = int(inside.sum())
    out: dict[str, float] = {}
    if not total:
        return out
    for ident, region in known.items():
        parts = [polygon for polygon, part in zip(region.polygons, region.boxes) if _overlaps(box, part)]
        if not parts:
            continue
        covered = np.zeros_like(inside)
        for polygon in parts:
            covered |= _mask(polygon, box)
        share = float((covered & inside).sum()) / total
        if share >= SHARE_MIN:
            out[ident] = share
    return out


def _country(region: Region, known: dict[str, Region]) -> Region:
    """The region at depth 1 above (or at) this one: what an analyst calls its country."""
    while region.depth > 1 and region.parent in known:
        region = known[region.parent]
    return region


def covering(area: Sequence[tuple[float, float]], known: dict[str, Region]) -> list[tuple[Region, float]]:
    """Every country the area touches, each with its smallest extract covering the area's part of it, the
    one covering most first."""
    found = shares(area, known)
    countries: dict[str, list[tuple[Region, float]]] = {}
    for ident, share in found.items():
        region = known[ident]
        if region.depth == 0:
            continue  # a continent: never the smallest extract
        countries.setdefault(_country(region, known).id, []).append((region, share))
    out = []
    for country, held in countries.items():
        whole = found.get(country, max(share for _, share in held))
        enough = [(region, share) for region, share in held if share >= whole - 0.01]
        region, _share = max(enough, key=lambda pair: pair[0].depth)
        out.append((region, whole))
    out.sort(key=lambda pair: -pair[1])
    return out


# -- packs on the disk and their downloads -----------------------------------------------------


@dataclass
class _Download:
    ident: str
    state: str = "running"
    bytes: int = 0
    total: int = 0
    reason: str | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


_lock = threading.Lock()
_downloads: dict[str, _Download] = {}


def kept(pack_id: str) -> dict[str, Any] | None:
    """A pack on the disk: its `pack.json` with the file's path; None when it is not there."""
    folder = _folder(pack_id)
    try:
        meta = json.loads((folder / "pack.json").read_text("utf-8"))
    except (OSError, ValueError):
        return None
    path = folder / f"{folder.name}.osm.pbf"
    if not isinstance(meta, dict) or not path.is_file():
        return None
    return {**meta, "path": path}


def _said_size(megabytes: float | None) -> str:
    if megabytes is None:
        return "size not read yet"
    return f"{megabytes:.0f} MB" if megabytes >= 10 else f"{megabytes:.1f} MB"


def pack_state(pack_id: str) -> dict[str, Any]:
    """How a pack stands: on the disk (and how old), downloading, failed, or not yet."""
    with _lock:
        job = _downloads.get(pack_id)
        running = None if job is None else {"state": job.state, "bytes": job.bytes, "total": job.total,
                                            "reason": job.reason}
    meta = kept(pack_id)
    out: dict[str, Any] = {"id": pack_id, "state": "kept" if meta else "none", "age_days": None,
                           "data_date": None, "progress": None, "reason": None}
    if meta:
        stamp = meta.get("data_date") or meta.get("downloaded_at")
        if isinstance(stamp, (int, float)):
            out["age_days"] = round(max(0.0, (time.time() - stamp) / 86400), 1)
            out["data_date"] = time.strftime("%Y-%m-%d", time.gmtime(stamp))
    if running is not None and running["state"] == "running":
        out["state"] = "downloading"
        out["progress"] = {"bytes": running["bytes"], "total": running["total"]}
    elif running is not None and running["state"] == "failed":
        # an update that failed leaves the pack kept as it was, and says why
        out["reason"] = running["reason"]
        if not meta:
            out["state"] = "failed"
    return out


def lookup(area: Sequence[tuple[float, float]]) -> dict[str, Any]:
    """Which packs cover an area and how each stands, from the disk alone (`check` reads the list)."""
    known = regions()
    out: dict[str, Any] = {"host": HOST, "list": {"kept": known is not None, "age_days": None}, "packs": []}
    if known is None:
        return out
    age = _age_days(_list_path())
    out["list"]["age_days"] = None if age is None else round(age, 1)
    sizes = _sizes()
    for region, share in covering(area, known):
        size = sizes.get(region.id, {}).get("bytes")
        megabytes = None if size is None else round(size / 1e6, 1)
        out["packs"].append({
            **pack_state(region.id), "name": region.name, "share": round(share, 3), "megabytes": megabytes,
            "too_big": size is not None and size > PACK_MAX_BYTES,
        })
    return out


def check(area: Sequence[tuple[float, float]]) -> dict[str, Any]:
    """On the analyst's press: read Geofabrik's list when missing or older than `LIST_DAYS`, and the size
    of each pack covering the area; then `lookup`. `Unavailable` when Geofabrik cannot be read."""
    try:
        with _client() as client:
            age = _age_days(_list_path())
            if regions() is None or age is None or age > LIST_DAYS:
                refresh_list(client)
            known = regions()
            if known is None:
                raise Unavailable("Geofabrik's list could not be kept")
            _measure(client, [region.id for region, _ in covering(area, known)], known)
    except httpx.HTTPError as exc:
        raise Unavailable(f"Geofabrik could not be read just now ({tiles.upstream_failure(exc)})") from exc
    except OSError as exc:
        raise Unavailable("Geofabrik's list could not be kept on the disk") from exc
    return lookup(area)


class Refused(Exception):
    """A download the analyst cannot start, and why (said as is)."""


def start(pack_id: str) -> dict[str, Any]:
    """Download a pack, on the analyst's press, its size said first (`lookup`). `Refused` with the reason
    when its size is unknown, too big, past the free disk, or another download runs."""
    known = regions()
    if known is None or pack_id not in known:
        raise Refused("Look the packs up for this area first.")
    size = _sizes().get(pack_id, {}).get("bytes")
    if size is None:
        raise Refused("Its size is not known yet: look the packs up for this area again.")
    if size > PACK_MAX_BYTES:
        raise Refused(f"This pack weighs {size / 1e9:.1f} GB, more than {PACK_MAX_BYTES / 2**30:.0f} GB.")
    packs_dir().mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(packs_dir()).free
    if free < size + DISK_SPARE:
        raise Refused(f"The disk has {free / 1e9:.1f} GB free: this pack needs {(size + DISK_SPARE) / 1e9:.1f} GB.")
    with _lock:
        if any(job.state == "running" for job in _downloads.values()):
            raise Refused("Another pack is downloading: wait for it, or stop it.")
        job = _Download(pack_id, total=int(size))
        _downloads[pack_id] = job
        job.thread = threading.Thread(target=_download, args=(job, known[pack_id]), name="landmarks-pack",
                                      daemon=True)
        job.thread.start()
    return pack_state(pack_id)


def cancel(pack_id: str) -> dict[str, Any]:
    """Stop a pack's download; what came in is thrown away."""
    with _lock:
        job = _downloads.get(pack_id)
        if job is not None and job.state == "running":
            job.cancel.set()
    return pack_state(pack_id)


def _download(job: _Download, region: Region) -> None:
    staging = packs_dir() / f".staging-{job.ident.replace('/', '--')}-{os.urandom(4).hex()}"
    try:
        staging.mkdir(parents=True)
        name = _folder(job.ident).name
        with _client() as client:
            said = _get(client, region.url + ".md5", secure=True)
            checksum = said.text.split()[0].strip().lower() if said.text.strip() else ""
            said.close()
            if not re.fullmatch(r"[0-9a-f]{32}", checksum):
                raise Unavailable("Geofabrik's checksum for this pack could not be read")
            response = _get(client, region.url, stream=True, secure=False)
            try:
                length = response.headers.get("content-length", "")
                if length.isdigit():
                    if int(length) > PACK_MAX_BYTES:
                        raise Unavailable("the pack grew past the largest offered")
                    with _lock:
                        job.total = int(length)
                modified = response.headers.get("last-modified")
                digest = hashlib.md5(usedforsecurity=False)
                with (staging / f"{name}.osm.pbf").open("wb") as out:
                    for chunk in response.iter_bytes(CHUNK):
                        if job.cancel.is_set():
                            raise InterruptedError("cancelled")
                        out.write(chunk)
                        digest.update(chunk)
                        with _lock:
                            job.bytes += len(chunk)
                            over = job.bytes > max(job.total, 1) * 1.2 + CHUNK
                        if over or job.bytes > PACK_MAX_BYTES:
                            raise Unavailable("the pack came longer than it said")
            finally:
                response.close()
        if digest.hexdigest() != checksum:
            raise Unavailable("the pack does not match Geofabrik's checksum: try again")
        data_date = None
        if modified:
            try:
                data_date = parsedate_to_datetime(modified).timestamp()
            except (TypeError, ValueError):
                data_date = None
        (staging / "pack.json").write_text(json.dumps({
            "id": job.ident, "name": region.name, "url": region.url, "bytes": job.bytes, "md5": checksum,
            "data_date": data_date, "downloaded_at": time.time(),
            "outline": [[np.round(ring, 5).tolist() for ring in polygon] for polygon in region.polygons],
        }), "utf-8")
        dirswap.swap_in(staging, _folder(job.ident))
        from . import roadbook  # it reads this module

        roadbook.forget(job.ident, keep_md5=checksum)  # what the sweep read of the copy replaced
        with _lock:
            job.state = "done"
    except InterruptedError:
        with _lock:
            job.state = "cancelled"
    except Unavailable as exc:
        _failed(job, str(exc) or DOWNLOAD_FAILED)
    except httpx.HTTPError as exc:
        _failed(job, f"The connection to Geofabrik dropped ({tiles.upstream_failure(exc)}): try again.")
    except OSError as exc:
        _failed(job, f"The pack could not be written to the disk ({exc.strerror or exc}).")
    except Exception:  # whatever else: the download still ends, said
        logger.exception("landmarks: downloading pack %s", job.ident)
        _failed(job, DOWNLOAD_FAILED)
    finally:
        with _lock:
            if job.state == "running":  # a way out the handlers above did not foresee
                job.state, job.reason = "failed", job.reason or DOWNLOAD_FAILED
        shutil.rmtree(staging, ignore_errors=True)


#: What is said of a download that failed for a reason not its own.
DOWNLOAD_FAILED = "The pack could not be downloaded: try again."


def _failed(job: _Download, reason: str) -> None:
    logger.info("landmarks: pack %s: %s", job.ident, reason)
    with _lock:
        job.state, job.reason = "failed", reason


def _forget_pack(pack_id: str) -> None:
    """Called with the lock held: stop and let go of every reading, index and layer a pack is part of."""
    for job in _indexing.values():
        if pack_id in job.packs:
            job.cancel.set()
    for key in [key for key, whole in _osms.items() if pack_id in whole.packs]:
        del _osms[key]
    for key in [key for key, found in _indexes.items() if pack_id in found.packs]:
        del _indexes[key]
        for layer_key in [k for k in _layers if k[0] == key]:
            del _layers[layer_key]
    _downloads.pop(pack_id, None)


def remove(pack_id: str) -> dict[str, Any]:
    """Delete a kept pack, on the analyst's press: the folder renamed aside first, then deleted, so a pack
    Windows holds open is still gone from view. `Refused` while it downloads. Returns its state, and the
    megabytes freed."""
    with _lock:
        job = _downloads.get(pack_id)
        if job is not None and job.state == "running":
            raise Refused("This pack is downloading: stop it first.")
        meta = kept(pack_id)
        _forget_pack(pack_id)
    freed = 0
    folder = _folder(pack_id)
    if folder.is_dir():
        freed = sum(f.stat().st_size for f in folder.iterdir() if f.is_file())
        dirswap.discard(folder)
    from . import roadbook  # it reads this module

    roadbook.forget(pack_id)
    return {**pack_state(pack_id), "freed_mb": round(freed / 1e6, 1) if meta else 0.0}


def sweep(budget: int | None = None) -> int:
    """At the workspace's opening: clear what stopped downloads and replacements left (`.staging-*` folders
    older than `STAGING_HOURS`, `.trash-*` and `.old-*` leftovers, `.part` files), then hold the packs under
    `PACKS_BUDGET`, the oldest downloaded going first and the newest always kept. Returns the bytes freed;
    never raises."""
    budget = PACKS_BUDGET if budget is None else budget
    root = packs_dir()
    if not root.is_dir():
        return 0
    freed = 0

    def size_of(path: Path) -> int:
        try:
            return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() \
                else path.stat().st_size
        except OSError:
            return 0

    try:
        dirswap.sweep_leftovers(root)
        for entry in list(root.iterdir()):
            stale = entry.name.startswith(".staging-") and time.time() - entry.stat().st_mtime > STAGING_HOURS * 3600
            if stale or (entry.is_file() and ".part" in entry.name and time.time() - entry.stat().st_mtime > 3600):
                freed += size_of(entry)
                if entry.is_dir():
                    dirswap.discard(entry)
                else:
                    entry.unlink(missing_ok=True)
        packs = []
        for folder in root.iterdir():
            if folder.is_dir() and not folder.name.startswith("."):
                meta = kept(folder.name.replace("--", "/"))
                stamp = meta.get("downloaded_at") if meta else None
                packs.append((stamp if isinstance(stamp, (int, float)) else 0.0, size_of(folder), folder))
        total = sum(size for _, size, _ in packs)
        for _stamp, size, folder in sorted(packs)[:-1]:
            if total <= budget:
                break
            with _lock:
                _forget_pack(folder.name.replace("--", "/"))
            dirswap.discard(folder)
            total -= size
            freed += size
    except OSError:
        logger.info("landmarks: the packs could not all be swept")
    return freed


def wait_idle(timeout: float = 30.0) -> bool:
    """Block until no pack downloads or is read. For tests."""
    deadline = time.monotonic() + timeout
    with _lock:
        threads = [job.thread for job in _downloads.values() if job.thread is not None]
        threads += [job.thread for job in _indexing.values() if job.thread is not None]
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    return not any(thread.is_alive() for thread in threads)


def forget() -> None:
    """Stop and drop every download and index. For tests."""
    global _regions
    with _lock:
        for job in _downloads.values():
            job.cancel.set()
        for index_job in _indexing.values():
            index_job.cancel.set()
    wait_idle()
    with _lock:
        _downloads.clear()
        _indexing.clear()
        _indexes.clear()
        _osms.clear()
        _layers.clear()
    with _list_lock:
        _regions = None


# -- what a pack holds round an area -----------------------------------------------------------


@dataclass
class AreaPack:
    """The things the kept packs hold round an area: `kind` 0 a point, 1 a line, 2 an area; their points
    (lat, lon) from `start[i]` to `start[i + 1]`; their tags as rows of (thing, key, value), the words in
    `keys` and `values`; `truncated` when past `THINGS_MAX` or `POINTS_MAX`."""

    kind: np.ndarray
    start: np.ndarray
    coords: np.ndarray
    tag_thing: np.ndarray
    tag_key: np.ndarray
    tag_value: np.ndarray
    keys: np.ndarray
    values: np.ndarray
    truncated: bool
    packs: tuple[str, ...]
    #: What each thing was drawn as in OpenStreetMap: 0 a node, 1 a way, 2 a relation (a multipolygon).
    origin: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.uint8))
    #: Which reading of which packs it is (`_index_key`), set once kept.
    key: str = ""

    def holding(self, tag: str) -> np.ndarray:
        """The things holding a tag (`key=value`, or `key=*` for any value)."""
        key, _, value = tag.partition("=")
        k = np.flatnonzero(self.keys == key)
        if not len(k):
            return np.zeros(0, dtype=np.int64)
        rows = self.tag_key == int(k[0])
        if value != "*":
            v = np.flatnonzero(self.values == value)
            if not len(v):
                return np.zeros(0, dtype=np.int64)
            rows &= self.tag_value == int(v[0])
        return np.unique(self.tag_thing[rows]).astype(np.int64)

    def points_of(self, i: int) -> np.ndarray:
        return self.coords[self.start[i]:self.start[i + 1]]


def _sift(tags: osmpbf.Tags) -> osmpbf.Tags:
    """A thing's tags with free text left out; none when it says nothing past being a plain building (the
    stack holds every building already) or nothing at all."""
    kept_tags = [(k, v) for k, v in tags if len(k) <= 64 and 0 < len(v) <= 128 and not _DROPPED.match(k)]
    if not kept_tags or kept_tags == [("building", "yes")]:
        return []
    return kept_tags


def _is_area(tags: osmpbf.Tags, closed: bool) -> bool:
    if not closed:
        return False
    said = dict(tags)
    if said.get("area") == "no":
        return False
    if said.get("area") == "yes":
        return True
    if "highway" in said or "barrier" in said:
        return False
    return any(key in _AREA_KEYS and value not in _NOT_AREA.get(key, ()) for key, value in said.items())


def _bounded(tags: osmpbf.Tags) -> osmpbf.Tags:
    """A thing's tags as the whole model keeps them: every one, but those too long to be named."""
    return [(k, v) for k, v in tags if len(k) <= KEY_MAX and 0 < len(v) <= VALUE_MAX]


def index_area(paths: Sequence[tuple[str, Path]], box: Box, *, progress: Callable[[float], None] | None = None,
               cancelled: Callable[[], bool] | None = None) -> AreaPack:
    """What the packs hold in a box as tagged things (`read_area`)."""
    return read_area(paths, box, progress=progress, cancelled=cancelled)[0]


def read_area(paths: Sequence[tuple[str, Path]], box: Box, *, progress: Callable[[float], None] | None = None,
              cancelled: Callable[[], bool] | None = None) -> tuple[AreaPack, osmarea.OsmArea]:
    """Read the packs for what they hold in a box (degrees): one pass over each file, the country never
    held. Gives the tagged things (free text left out, `_sift`) and the area's whole model (`osmarea.py`).
    Things two packs both hold (an extract's border overlaps its neighbour's) are kept once."""
    readings: list[osmpbf.Found] = []
    kinds: list[int] = []
    origins: list[int] = []
    starts: list[int] = [0]
    coords: list[np.ndarray] = []
    rows: list[tuple[int, int, int]] = []
    keys: dict[str, int] = {}
    values: dict[str, int] = {}
    seen: set[int] = set()
    truncated = False
    total = sum(max(1, path.stat().st_size) for _, path in paths)
    done = 0
    points = 0

    def add(ident: int, kind: int, where: np.ndarray, tags: osmpbf.Tags) -> None:
        nonlocal points, truncated
        tags = _sift(tags)
        if not tags or ident in seen:
            return
        if len(kinds) >= THINGS_MAX or points + len(where) > POINTS_MAX:
            truncated = True
            return
        seen.add(ident)
        thing = len(kinds)
        kinds.append(kind)
        origins.append(0 if ident > 0 else 2 if ident <= RELATION_IDS else 1)
        coords.append(where)
        points += len(where)
        starts.append(points)
        for key, value in tags:
            rows.append((thing, keys.setdefault(key, len(keys)), values.setdefault(value, len(values))))

    for _ident, path in paths:
        size = max(1, path.stat().st_size)
        offset = done

        def told(read: int, offset: int = offset) -> None:
            if progress is not None:
                progress(min(1.0, (offset + read) / total))

        found = osmpbf.read(path, box, MARGIN_DEG, keep=_bounded, most=FULL_MOST, nodes_most=NODES_MAX,
                            refs_most=POINTS_MAX, progress=told, cancelled=cancelled)
        truncated |= found.truncated
        for node, lat, lon, tags in found.nodes:
            add(node, 0, np.array([[lat, lon]], dtype=np.float64), tags)
        for way, tags, nodes in found.ways:
            where = osmpbf.lay(found, nodes)
            if len(where) < 2:
                continue
            # a ring the box cut is no longer an outline: read as the line it still is
            closed = len(nodes) >= 4 and nodes[0] == nodes[-1] and len(where) == len(nodes)
            add(-way - 1, 2 if _is_area(tags, closed) else 1, where, tags)
        for relation, tags, rings in found.rings:
            for k, ring in enumerate(rings[:RELATION_RINGS]):
                where = osmpbf.lay(found, ring)
                if len(where) == len(ring):  # a ring the box cut is left out
                    add(RELATION_IDS - relation * RELATION_RINGS - k, 2, where, tags)
        readings.append(found)
        done += size
    table = np.array(rows, dtype=np.int64).reshape(-1, 3)
    things = AreaPack(
        kind=np.array(kinds, dtype=np.uint8),
        start=np.array(starts, dtype=np.int64),
        coords=np.concatenate(coords) if coords else np.zeros((0, 2), dtype=np.float64),
        tag_thing=table[:, 0].astype(np.int32), tag_key=table[:, 1].astype(np.int32),
        tag_value=table[:, 2].astype(np.int32),
        keys=np.array(list(keys), dtype=str), values=np.array(list(values), dtype=str),
        truncated=truncated, packs=tuple(ident for ident, _ in paths), origin=np.array(origins, dtype=np.uint8),
    )
    return things, osmarea.build(readings, box, [ident for ident, _ in paths])


def _save(path: Path, pack: AreaPack) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.stem}.{os.getpid()}.{threading.get_ident()}.part.npz")
    try:
        np.savez_compressed(part, kind=pack.kind, start=pack.start, coords=pack.coords, tag_thing=pack.tag_thing,  # type: ignore[arg-type]
                            tag_key=pack.tag_key, tag_value=pack.tag_value, keys=pack.keys, values=pack.values,
                            truncated=np.array(pack.truncated), packs=np.array(pack.packs, dtype=str),
                            origin=pack.origin)
        dirswap.replace_file(part, path)
    except OSError:
        logger.info("landmarks: could not keep %s", path)
    finally:
        part.unlink(missing_ok=True)


def _load(path: Path) -> AreaPack | None:
    try:
        with np.load(path, allow_pickle=False) as kept_file:
            pack = AreaPack(
                kind=np.asarray(kept_file["kind"]), start=np.asarray(kept_file["start"]),
                coords=np.asarray(kept_file["coords"]), tag_thing=np.asarray(kept_file["tag_thing"]),
                tag_key=np.asarray(kept_file["tag_key"]), tag_value=np.asarray(kept_file["tag_value"]),
                keys=np.asarray(kept_file["keys"]), values=np.asarray(kept_file["values"]),
                truncated=bool(kept_file["truncated"]), packs=tuple(str(p) for p in kept_file["packs"]),
                origin=np.asarray(kept_file["origin"]),
            )
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
        return None
    n = len(pack.kind)
    if len(pack.start) != n + 1 or int(pack.start[-1]) != len(pack.coords) or pack.coords.ndim != 2 \
            or len(pack.origin) != n:
        return None
    return pack


@dataclass
class _Indexing:
    key: str
    #: The packs it reads, by id.
    packs: tuple[str, ...] = ()
    state: str = "running"
    progress: float = 0.0
    reason: str | None = None
    #: A failure reading the pack again cannot mend (it does not decode, the area is too dense): only a new
    #: download, or another area, reads anew.
    lasting: bool = False
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


_indexing: dict[str, _Indexing] = {}
_indexes: OrderedDict[str, AreaPack] = OrderedDict()
#: One pack is read at a time: it is minutes of a processor at worst.
_index_lock = threading.Lock()


def _overlaps(a: Box, b: Sequence[float]) -> bool:
    return not (a[0] > b[2] or a[2] < b[0] or a[1] > b[3] or a[3] < b[1])


def _meets(outline: Any, box: Box) -> bool:
    """Whether a pack's outline (polygons of (lon, lat) rings) meets a box: the outline itself, not its box,
    which spans the globe for a country across the antimeridian."""
    if not isinstance(outline, list):
        return False
    rect = (box[0], box[1], box[2], box[3])
    for polygon in outline:
        try:
            rings = [np.asarray(ring, dtype=np.float64).reshape(-1, 2) for ring in polygon]
        except (TypeError, ValueError):
            continue
        if not rings or not len(rings[0]) or not _overlaps(rect, _box_of(rings)):
            continue
        if _mask(rings, rect).any():
            return True
    return False


def _area_packs(box: Box) -> list[dict[str, Any]]:
    """The packs on the disk whose outline meets an area's box."""
    root = packs_dir()
    if not root.is_dir():
        return []
    out = []
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        meta = kept(folder.name.replace("--", "/"))
        if meta is not None and _meets(meta.get("outline"), box):
            out.append(meta)
    return out


def _index_key(box: Box, metas: Sequence[dict[str, Any]]) -> str:
    said = json.dumps([INDEX_VERSION, [round(v, 5) for v in box], [[m.get("id"), m.get("md5")] for m in metas]])
    return hashlib.sha256(said.encode()).hexdigest()[:24]


def _named(metas: Sequence[dict[str, Any]]) -> str:
    """The packs as a sentence names them: "the Yemen pack", "the Sudan and South Sudan packs"."""
    names = [str(m.get("name") or m.get("id")) for m in metas]
    return f"the {names[0]} pack" if len(names) == 1 else f"the {', '.join(names[:-1])} and {names[-1]} packs"


def area_state(prepared_id: str, start_reading: bool = True, retry: bool = False) -> dict[str, Any]:
    """Whether the kept packs are read for a read area: `none` (no pack covers it), `unread`, `reading` (with
    its `progress`), `ready`, or `failed` (with its `reason`). A pack not yet read for it is started, in the
    background, when `start_reading` (no network: the pack is on the disk). One that failed for a passing
    reason is tried again when `retry` (the analyst's press: a score, a look at the map); one that does not
    decode, or is too dense here, waits for a new download or another area."""
    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        raise t.NotRead(prepared_id)
    box = tiles_of.detail_box
    metas = _area_packs(box)
    if not metas:
        return {"state": "none", "progress": None, "packs": [], "reason": None}
    key = _index_key(box, metas)
    names = [str(m.get("name") or m.get("id")) for m in metas]
    with _lock:
        if key in _indexes:
            return {"state": "ready", "progress": 1.0, "packs": names, "reason": None}
        job = _indexing.get(key)
        if job is not None and (job.state == "running" or (job.state == "failed" and (job.lasting or not retry))):
            return {"state": "reading" if job.state == "running" else "failed", "progress": round(job.progress, 2),
                    "packs": names, "reason": job.reason}
    path = _index_dir() / f"{key}.npz"
    if path.is_file() and _osm_path(path).is_file():
        loaded = _load(path)
        if loaded is not None:
            loaded.key = key
            with _lock:
                _indexes[key] = loaded
                while len(_indexes) > INDEXES_KEPT:
                    _indexes.popitem(last=False)
            return {"state": "ready", "progress": 1.0, "packs": names, "reason": None}
        path.unlink(missing_ok=True)  # a kept reading that does not read: read the pack again
    if not start_reading:
        return {"state": "unread", "progress": None, "packs": names, "reason": None}
    with _lock:
        job = _indexing.get(key)
        if job is None or job.state != "running":
            job = _indexing[key] = _Indexing(key, tuple(str(m["id"]) for m in metas))
            job.thread = threading.Thread(target=_index_job, args=(job, box, metas, path), name="landmarks-pack-read",
                                          daemon=True)
            job.thread.start()
    return {"state": "reading", "progress": 0.0, "packs": names, "reason": None}


def _index_job(job: _Indexing, box: Box, metas: Sequence[dict[str, Any]], path: Path) -> None:
    """Read the packs for an area. Every way out leaves it read, failed with a reason, or dropped when
    stopped, never reading."""
    named = _named(metas)

    def told(share: float) -> None:
        with _lock:
            job.progress = share

    def failed(reason: str, lasting: bool = False) -> None:
        with _lock:
            job.state, job.reason, job.lasting = "failed", reason, lasting

    try:
        with _index_lock:
            found, whole = read_area([(str(m["id"]), Path(m["path"])) for m in metas], box, progress=told,
                                     cancelled=job.cancel.is_set)
        found.key = whole.key = job.key
        _save(path, found)
        osmarea.save(_osm_path(path), whole)
        with _lock:
            _osms[job.key] = whole
            while len(_osms) > OSMS_KEPT:
                _osms.popitem(last=False)
            _indexes[job.key] = found
            while len(_indexes) > INDEXES_KEPT:
                _indexes.popitem(last=False)
            job.state, job.progress = "done", 1.0
            _indexing.pop(job.key, None)
    except InterruptedError:
        with _lock:
            _indexing.pop(job.key, None)
    except osmpbf.TooDense:
        failed(f"This area holds too much of {named} to read at once: draw a smaller area.", lasting=True)
    except osmpbf.PbfError as exc:
        logger.info("landmarks: reading %s: %s", named, exc)
        failed(f"{named[:1].upper()}{named[1:]} could not be read: download it again.", lasting=True)
    except MemoryError:
        failed(f"There was not enough memory to read {named} here: draw a smaller area.")
    except Exception:  # an unreadable file, a disk gone: said, and tried again on the next press
        logger.exception("landmarks: reading %s", named)
        failed(f"{named[:1].upper()}{named[1:]} could not be read just now.")
    finally:
        with _lock:
            if job.state == "running" and _indexing.get(job.key) is job:
                job.state, job.reason = "failed", job.reason or f"{named[:1].upper()}{named[1:]} could not be read."


def _osm_path(path: Path) -> Path:
    """Where an area's whole model is kept, beside its tagged things."""
    return path.with_name(f"{path.stem}.osm.npz")


#: The whole models kept in memory: an area's can weigh tens of MB.
OSMS_KEPT = 2
_osms: OrderedDict[str, osmarea.OsmArea] = OrderedDict()


def area_osm(prepared_id: str) -> osmarea.OsmArea | None:
    """What the kept packs hold round a read area, whole (`osmarea.py`), once read (`area_state`); None
    before, or when its kept model does not read (the next `area_state` reads the pack again)."""
    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        return None
    box = tiles_of.detail_box
    metas = _area_packs(box)
    if not metas:
        return None
    key = _index_key(box, metas)
    with _lock:
        found = _osms.get(key)
        if found is not None:
            _osms.move_to_end(key)
            return found
        if key not in _indexes:
            return None
    path = _osm_path(_index_dir() / f"{key}.npz")
    loaded = osmarea.load(path)
    if loaded is None:
        path.unlink(missing_ok=True)
        with _lock:
            _indexes.pop(key, None)  # read again whole on the next press
        return None
    loaded.key = key
    with _lock:
        _osms[key] = loaded
        while len(_osms) > OSMS_KEPT:
            _osms.popitem(last=False)
    return loaded


def area_pack(prepared_id: str) -> AreaPack | None:
    """What the kept packs hold round a read area, once read (`area_state`); None before."""
    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        return None
    box = tiles_of.detail_box
    metas = _area_packs(box)
    if not metas:
        return None
    key = _index_key(box, metas)
    with _lock:
        found = _indexes.get(key)
        if found is not None:
            _indexes.move_to_end(key)
        return found


# -- a pack's tags, as the tiles' are read ---------------------------------------------------


def _geometry_of(pack: AreaPack, things: np.ndarray) -> t.Geometry:
    """The geometry most of the things holding a tag have."""
    counts = np.bincount(pack.kind[things], minlength=3)
    return ("point", "line", "area")[int(np.argmax(counts))]


def listing(prepared_id: str) -> list[dict[str, Any]]:
    """The pack's tags an area holds, as `tags.counts` lists the tiles' (`source` the pack), those of the
    listed keys only, the most frequent first, none the tiles carry already."""
    pack = area_pack(prepared_id)
    if pack is None or not len(pack.tag_thing):
        return []
    tiles_of = data.area_tiles(prepared_id)
    assert tiles_of is not None
    listed_keys = np.array([key in LISTED_KEYS for key in pack.keys.tolist()], dtype=bool)
    rows = listed_keys[pack.tag_key]
    pairs, counts = np.unique(np.stack([pack.tag_key[rows], pack.tag_value[rows]], axis=1), axis=0,
                              return_counts=True)
    out = []
    for (k, v), count in sorted(zip(pairs.tolist(), counts.tolist()), key=lambda item: -item[1]):
        tag = f"{pack.keys[k]}={pack.values[v]}"
        if t.get(tag) is not None or not t.valid(tag) or tag == "building=yes":
            continue
        things = pack.holding(tag)
        geometry = _geometry_of(pack, things)
        known = entry(tag)
        shown = known if known is not None and known.geometry == geometry else t.reading(tag, t.PROXY[geometry])
        out.append({**shown.json(), "count": int(count), "km": None, "km2": None})
        if len(out) >= LISTED_MAX:
            break
    return out


def offer(area: Sequence[tuple[float, float]] | None, *, sized: bool = True) -> str:
    """The pack an area would read a tag from, as a sentence names it: "the Yemen pack (44 MB)", or "the
    Yemen pack" not `sized`."""
    known = regions()
    if area is None or known is None:
        return "an OpenStreetMap country pack"
    found = covering(area, known)
    if not found:
        return "an OpenStreetMap country pack"
    region = found[0][0]
    if not sized:
        return f"the {region.name} pack"
    size = _sizes().get(region.id, {}).get("bytes")
    return f"the {region.name} pack ({_said_size(None if size is None else size / 1e6)})"


def wanting(tag: str, area: Sequence[tuple[float, float]] | None) -> str:
    """What is said of a tag the tiles don't carry and no read pack holds here: Masts aren't in the map
    tiles: the Yemen pack (44 MB) has them."""
    named = entry(tag)
    things = named.plural if named is not None else f"Things tagged {tag}"
    return f"{things} aren't in the map tiles: {offer(area)} has them."


def _lay(pack: AreaPack, things: np.ndarray, grid: g.Grid, reads_as: str) -> t.TagLayer:
    """A pack's things laid on the grid as a tag reads them: points (a line or an area by its middle), lines
    (an area by its outline) or areas."""
    points: list[tuple[float, float]] = []
    presence = None
    outlines: list[np.ndarray] = []
    if reads_as in g.POINT_KINDS:
        for i in things.tolist():
            where = pack.points_of(i)
            x, y = grid.xy(where[:, 0], where[:, 1])
            points.append((float(np.mean(x)), float(np.mean(y))))
        return t.TagLayer(t.one_a_cell(grid, points), None, outlines, data.OSM, True)
    ss = 2
    rect = (0, grid.height, 0, grid.width)
    painter = data.Painter(grid, grid.bounds())
    canvas = np.zeros((grid.height * ss, grid.width * ss), dtype=np.uint8)
    area_kind = reads_as not in ("road", "rail", "water")
    thickness = max(1, round(LINE_WIDTH_M / (grid.res_m / ss)))
    for i in things.tolist():
        where = pack.points_of(i)
        if len(where) < 2:
            continue
        pixels, metres = painter.on_patch(where[:, 0], where[:, 1], rect, ss)
        if area_kind and pack.kind[i] == 2:
            cv2.fillPoly(canvas, [pixels], 255, cv2.LINE_8, painter.shift)
            if len(outlines) < t.OUTLINES_MAX and len(metres) >= 3:
                outlines.append(metres.astype(np.float32))
        elif not area_kind:
            cv2.polylines(canvas, [pixels], False, 255, thickness, cv2.LINE_8, painter.shift)
    presence = painter.share(canvas, rect, ss, False)
    return t.TagLayer(np.zeros((0, 2)), presence, outlines, data.OSM, True)


_layers: OrderedDict[tuple[str, str, str], t.TagLayer] = OrderedDict()


def unready(state: dict[str, Any], again: str) -> str:
    """What is said of a tag while the packs are not read for the area: being read, or why they could not
    be (`area_state`)."""
    if state["state"] == "failed":
        return str(state["reason"] or "The pack could not be read.")
    names = state["packs"] or ["country"]
    named = f"The {names[0]} pack is" if len(names) == 1 else f"The {', '.join(names[:-1])} and {names[-1]} packs are"
    return f"{named} being read for this area: {again} in a moment."


def view(prepared_id: str, stack: g.MapStack, tag: str, kind: str, *, shown: t.Tag | None = None,
         select: Callable[[AreaPack], np.ndarray] | None = None, wants: str | None = None) -> t.View:
    """What a clue naming a tag the tiles don't carry reads: what the packs hold round the area, read as
    `kind`; nothing, and why, when no read pack holds it here. A filter (`filters.py`) passes its own entry
    (`shown`), how it picks the things (`select`, `AreaPack.holding` by default) and what is said when no
    pack holds it (`wants`); `tag` is then its text."""
    shown = shown or t.reading(tag, kind)
    nothing = t.TagLayer(np.zeros((0, 2)), None, [], data.OSM, False)
    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        raise t.NotRead(prepared_id)
    state = area_state(prepared_id, retry=True)  # a score is the analyst's press
    area = data.area_of(prepared_id)
    wanted = wants if wants is not None else wanting(tag, area)
    if state["state"] == "none":
        return t.View(t.stack_of(stack, shown, nothing), wanted, "none")
    if state["state"] != "ready":
        return t.View(t.stack_of(stack, shown, nothing), unready(state, "what it holds comes"), state["state"])
    pack = area_pack(prepared_id)
    if pack is None:
        return t.View(t.stack_of(stack, shown, nothing), wanted, "none")
    key = (pack.key, tag, shown.reads_as)
    with _lock:
        made = _layers.get(key)
    if made is None:
        things = select(pack) if select is not None else pack.holding(tag)
        made = _lay(pack, things, tiles_of.grid, shown.reads_as)
        with _lock:
            _layers[key] = made
            while len(_layers) > 1 and (len(_layers) > t.LAYERS_KEPT
                                        or sum(x.nbytes for x in _layers.values()) > t.LAYER_BYTES):
                _layers.popitem(last=False)
    return t.View(t.stack_of(stack, shown, made), version=pack.key)


def pack_area(value: str) -> list[tuple[float, float]]:
    """An area as a query writes it, `lat,lon,lat,lon,...`; ValueError for one that is not."""
    try:
        numbers = [float(part) for part in value.split(",")]
    except ValueError as exc:
        raise ValueError("an area is written lat,lon,lat,lon,...") from exc
    if len(numbers) % 2 or not 6 <= len(numbers) <= 200:
        raise ValueError("an area needs three to a hundred corners, each lat,lon")
    corners = [(numbers[i], numbers[i + 1]) for i in range(0, len(numbers), 2)]
    if any(not (math.isfinite(a) and math.isfinite(b) and -85 <= a <= 85 and -180 <= b <= 180) for a, b in corners):
        raise ValueError("an area's corner is off the map")
    return corners


def valid_id(pack_id: str) -> bool:
    return bool(_PACK_ID.match(pack_id)) and ".." not in pack_id
