"""The tags a clue may name past its kind: a mosque rather than any place of worship, a water tower, a power
line, an unpaved road, a dry wadi.

**What the tiles carry.** An area's map data is already on the disk once it is loaded (`data.py`), and its
tiles hold far more than the eight kinds lay on the grid. OpenFreeMap's OpenMapTiles keep, by `class` and
`subclass`: the `poi` layer (OpenStreetMap's amenity, shop, tourism, historic, leisure, sport, office and
barrier values, a place of worship's religion as its subclass, a pitch's sport as its), `transportation`
(roads by class, rail and transit, a bridge, a ford, paved or unpaved), `waterway` (and whether it runs dry),
`water`, `landuse`, `landcover`, `aeroway` and `mountain_peak`. A point of interest's tags are read as
OpenMapTiles files them (`omt_poi.py`): `shop=*` is every class a shop value lands in (grocery,
clothing_store, alcohol_shop...), `shop=convenience` its own subclass, whatever group it sits in; every tag
the poi layer holds is a tag here (`entries`, `get`), past those `CATALOGUE` labels. Overture's base theme keeps OpenStreetMap's
infrastructure by class: pylons, masts, water towers, minarets, silos, substations, wind turbines, power
lines, walls, pipelines (`data.BASE_THINGS`, `data.BASE_LINES`). `CATALOGUE` names each of these with a
label, a group and the family `kind` it refines (or None), and how it is read off the tiles.

**Read on demand.** Nothing is laid for a tag until a clue names it: `layer` reads the area's kept tiles
again (no network), and a tag shown as a point keeps its points, one as a line or an area a share raster
over the stack's grid, drawn as the stack is (`data.Painter`). The last few are kept, under `LAYER_BYTES`.
`counts` says which tags the area holds and how many, read once per area.

**Scored as its family.** A tagged clue is read as `reads_as`, its family kind or, for a tag of none, the
kind its geometry reads like (a point as a tower, a line as a road, an area as a field). A tag `trusted`
borrows its family's `known` (a mosque is mapped as well as the places of worship are), so the map may hold
a miss against a place; one that is not (a shop, an unpaved road: often left untagged) never counts
against a place unless the analyst says it is surely mapped. `view` gives the stack a tagged clue reads.

Tags the tiles don't carry (man_made=mast, chimneys, military=*, natural=tree, any key=value) come from an
OpenStreetMap country pack (`pack.py`) when one is on the disk, read the same way.
"""

from __future__ import annotations

import functools
import math
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

import cv2
import numpy as np

from .. import mvt, tiles
from ..buildings import model as buildings_model
from . import data
from . import grid as g
from . import omt_poi

Geometry = Literal["point", "line", "area"]

#: The groups the picker shows, in this order.
GROUPS: tuple[str, ...] = (
    "Religion", "Water", "Transport", "Power and telecoms", "Buildings and structures", "Land", "Military",
    "Leisure and sport", "History and tourism", "Shops and services", "Public services", "Other",
)
#: Where a tag is read from, as the picker names it.
TILES = "OpenStreetMap"
OVERTURE = "Overture"
PACK = "OpenStreetMap (country pack)"

#: The kind each geometry reads like, for a tag of no family; the kinds read as lines.
PROXY: dict[str, str] = {"point": "tower", "line": "road", "area": "field"}
LINE_READ = frozenset({"road", "rail", "water"})
#: A tag the analyst names: an OpenStreetMap key, then a value or `*` for any value.
TAG_PATTERN = r"^[A-Za-z0-9_:.\-]{1,64}=(\*|[^\x00-\x1f=]{1,128})$"
_TAG = re.compile(TAG_PATTERN)
#: The tags that may be read at once, kept: at most this many bytes, this many layers.
LAYER_BYTES = 128 * 2**20
LAYERS_KEPT = 12
COUNTS_KEPT = 4
#: The most outlines a tag keeps for a drawn one to be matched against, as the stack keeps its parcels.
OUTLINES_MAX = data.MAX_PARCELS
#: What the counts say of where the tags come from.
NOTE = ("From OpenStreetMap's map tiles and Overture's infrastructure: other tags (masts, chimneys, "
        "military=*, any key=value) need an OpenStreetMap country pack.")


@dataclass(frozen=True)
class Read:
    """How a tag is read off the tiles: a layer, the classes and subclasses it holds (None for any), other
    properties that must hold one of some values (`where`) or must not (`unless`), how wide a line is drawn
    (metres; None for the layer's own widths), and whether the zoom 12 ring past the detail one holds it."""

    layer: str
    classes: frozenset[str] | None = None
    subclasses: frozenset[Any] | None = None
    where: tuple[tuple[str, frozenset[Any]], ...] = ()
    unless: tuple[tuple[str, frozenset[Any]], ...] = ()
    width: float | None = None
    far: bool = False
    #: For a point of interest (`omt_poi.held`): the (class, subclass) pairs it stands as, None to read
    #: `classes` and `subclasses` instead, and the classes it stands as whatever their subclass.
    pairs: frozenset[tuple[str, str]] | None = None
    free: frozenset[str] = frozenset()

    @property
    def overture(self) -> bool:
        return self.layer == data.BASE_LAYER


@dataclass(frozen=True)
class Tag:
    """One tag a clue may name. `tag` is its id, OpenStreetMap's `key=value`; `osm` the OpenStreetMap tags it
    stands for (the tiles merge some), `read` how the tiles hold it (None for a tag only a pack holds)."""

    tag: str
    label: str
    group: str
    kind: str | None
    geometry: Geometry
    synonyms: tuple[str, ...]
    source: str
    osm: tuple[str, ...]
    reads_as: str
    trusted: bool
    read: Read | None = None
    mass: bool = False
    article: str = ""
    plural: str = ""

    def json(self) -> dict[str, Any]:
        return {"tag": self.tag, "label": self.label, "group": self.group, "kind": self.kind,
                "reads_as": self.reads_as, "geometry": self.geometry, "synonyms": list(self.synonyms),
                "source": self.source, "osm": list(self.osm), "trusted": self.trusted}


def _plural(label: str) -> str:
    """Water towers, places of worship, dry riverbeds (wadi)."""
    head, sep, rest = label.partition(" of ")
    if not sep:
        head, sep, rest = label.partition(" (")
        sep = sep and " ("
    if head.endswith("y") and head[-2:-1] not in "aeiou":
        head = head[:-1] + "ies"
    elif head.endswith(("s", "sh", "ch", "x")):
        head += "es"
    else:
        head += "s"
    return head + sep + rest


def define(tag: str, label: str, group: str, kind: str | None, geometry: Geometry, read: Read | None, *,
       syn: Sequence[str] = (), osm: Sequence[str] = (), trusted: bool | None = None, reads_as: str | None = None,
       mass: bool = False, article: str = "", plural: str = "", source: str | None = None) -> Tag:
    return Tag(
        tag, label, group, kind, geometry, tuple(syn),
        source if source is not None else (OVERTURE if read is not None and read.overture else TILES),
        tuple(osm) or (tag,), reads_as or kind or PROXY[geometry], kind is not None if trusted is None else trusted,
        read, mass, article, plural or (label if mass else _plural(label)),
    )


def _set(*values: Any) -> frozenset[Any]:
    return frozenset(values)


def _poi(tag: str) -> Read:
    """A point of interest's tag read as OpenMapTiles files it (`omt_poi.held`): exactly that tag."""
    key, _, value = tag.partition("=")
    found = omt_poi.held(key, None if value == "*" else value)
    if found is None:
        raise ValueError(f"the tiles' points of interest hold no {tag}")
    pairs, free = found
    return Read("poi", pairs=pairs, free=free)


#: Transportation's lines: tunnels are not seen.
_NO_TUNNEL = (("brunnel", _set("tunnel")),)
#: Water: a stream that runs dry is not water in a photo (a wadi is its own tag), and a pool is a pool.
_WET = (("brunnel", _set("tunnel")), ("intermittent", _set(1)))
_ROADS = frozenset({"motorway", "trunk", "primary", "secondary", "tertiary", "minor", "service", "track", "busway",
                    "raceway"})


def _road(cls: str | Iterable[str], **kw: Any) -> Read:
    return Read("transportation", _set(cls) if isinstance(cls, str) else frozenset(cls), unless=_NO_TUNNEL, **kw)


def _water(cls: str) -> Read:
    return Read("waterway", _set(cls), unless=_WET, far=cls in ("river", "canal"))


def _cover(cls: str | None, sub: str | Iterable[str] | None = None, layer: str = "landcover") -> Read:
    return Read(layer, None if cls is None else _set(cls),
                None if sub is None else _set(sub) if isinstance(sub, str) else frozenset(sub), far=True)


def _infra(cls: str | Iterable[str], sub: str | None = None) -> Read:
    return Read(data.BASE_LAYER, _set(cls) if isinstance(cls, str) else frozenset(cls),
                None if sub is None else _set(sub))


#: Every tag the tiles carry. Labels name the thing as a photo shows it; synonyms are the words an analyst
#: may type for it.
CATALOGUE: tuple[Tag, ...] = (
    # -- religion
    define("amenity=place_of_worship", "Place of worship", "Religion", "worship", "point", _poi("amenity=place_of_worship"),
       syn=("temple", "shrine", "chapel")),
    define("religion=muslim", "Mosque", "Religion", "worship", "point", _poi("religion=muslim"),
       syn=("masjid", "islamic", "minaret"), osm=("amenity=place_of_worship", "religion=muslim")),
    define("religion=christian", "Church", "Religion", "worship", "point", _poi("religion=christian"),
       syn=("chapel", "cathedral", "christian"), osm=("amenity=place_of_worship", "religion=christian")),
    define("religion=jewish", "Synagogue", "Religion", "worship", "point", _poi("religion=jewish"),
       syn=("jewish",), osm=("amenity=place_of_worship", "religion=jewish")),
    define("religion=buddhist", "Buddhist temple", "Religion", "worship", "point", _poi("religion=buddhist"),
       syn=("pagoda", "stupa", "wat"), osm=("amenity=place_of_worship", "religion=buddhist")),
    define("religion=hindu", "Hindu temple", "Religion", "worship", "point", _poi("religion=hindu"),
       syn=("mandir",), osm=("amenity=place_of_worship", "religion=hindu")),
    define("religion=sikh", "Gurdwara", "Religion", "worship", "point", _poi("religion=sikh"),
       syn=("sikh temple",), osm=("amenity=place_of_worship", "religion=sikh")),
    define("religion=shinto", "Shinto shrine", "Religion", "worship", "point", _poi("religion=shinto"),
       syn=("jinja", "torii"), osm=("amenity=place_of_worship", "religion=shinto")),
    define("tower:type=minaret", "Minaret", "Religion", "worship", "point", _infra("minaret"),
       syn=("mosque tower",), osm=("man_made=tower", "tower:type=minaret")),
    define("tower:type=bell_tower", "Bell tower", "Religion", "worship", "point", _infra("bell_tower"),
       syn=("belfry", "campanile", "church tower"), osm=("man_made=tower", "tower:type=bell_tower")),
    define("landuse=cemetery", "Cemetery", "Religion", None, "area", _cover("cemetery", layer="landuse"),
       syn=("graveyard", "grave yard", "tombs", "burial ground"), osm=("landuse=cemetery", "amenity=grave_yard")),
    # -- water
    define("waterway=river", "River", "Water", "water", "line", _water("river"), syn=("watercourse",)),
    define("waterway=stream", "Stream", "Water", "water", "line", _water("stream"), syn=("brook", "creek")),
    define("waterway=canal", "Canal", "Water", "water", "line", _water("canal"), syn=("channel",)),
    define("waterway=drain", "Drain", "Water", "water", "line", _water("drain"), syn=("drainage channel",)),
    define("waterway=ditch", "Ditch", "Water", "water", "line", _water("ditch"), syn=("irrigation channel",)),
    define("intermittent=yes", "Dry riverbed (wadi)", "Water", None, "line",
       Read("waterway", where=(("intermittent", _set(1)),), unless=_NO_TUNNEL),
       syn=("wadi", "seasonal stream", "dry river", "arroyo", "oued"), reads_as="water",
       osm=("waterway=* + intermittent=yes",)),
    define("water=lake", "Lake", "Water", "water", "area",
       Read("water", _set("lake"), unless=(("intermittent", _set(1)),), far=True),
       syn=("reservoir",), osm=("natural=water", "water=lake", "water=reservoir")),
    define("water=pond", "Pond or basin", "Water", "water", "area",
       Read("water", _set("pond"), unless=(("intermittent", _set(1)),), far=True),
       syn=("pond", "basin", "water tank", "cistern"), osm=("water=pond", "water=basin", "landuse=basin")),
    define("water=river", "River (its banks)", "Water", "water", "area",
       Read("water", _set("river"), unless=(("intermittent", _set(1)),), far=True),
       syn=("riverbank", "wide river"), osm=("natural=water", "water=river")),
    define("natural=coastline", "Sea", "Water", "water", "area", Read("water", _set("ocean"), far=True),
       syn=("ocean", "coast", "shore"), mass=True),
    define("leisure=swimming_pool", "Swimming pool", "Water", None, "area", Read("water", _set("swimming_pool")),
       syn=("pool",), reads_as="buildings"),
    define("waterway=dam", "Dam", "Water", None, "area", _cover("dam", layer="landuse"),
       syn=("barrage", "weir")),
    define("waterway=dock", "Dock", "Water", "water", "area", Read("water", _set("dock")), syn=("harbour basin",)),
    define("amenity=drinking_water", "Drinking water", "Water", None, "point", _poi("amenity=drinking_water"),
       syn=("tap", "well", "fountain", "water point"), mass=True),
    # -- transport
    define("highway=motorway", "Motorway", "Transport", "road", "line", _road("motorway", far=True),
       syn=("highway", "freeway", "expressway"), osm=("highway=motorway", "highway=motorway_link")),
    define("highway=trunk", "Trunk road", "Transport", "road", "line", _road("trunk", far=True),
       syn=("main road", "national road", "highway"), osm=("highway=trunk", "highway=trunk_link")),
    define("highway=primary", "Primary road", "Transport", "road", "line", _road("primary", far=True),
       syn=("main road",), osm=("highway=primary", "highway=primary_link")),
    define("highway=secondary", "Secondary road", "Transport", "road", "line", _road("secondary", far=True),
       osm=("highway=secondary", "highway=secondary_link")),
    define("highway=tertiary", "Tertiary road", "Transport", "road", "line", _road("tertiary", far=True),
       osm=("highway=tertiary", "highway=tertiary_link")),
    define("highway=residential", "Minor road", "Transport", "road", "line", _road("minor", far=True),
       syn=("street", "residential road", "lane", "unclassified road"),
       osm=("highway=residential", "highway=unclassified", "highway=living_street", "highway=road")),
    define("highway=service", "Service road", "Transport", "road", "line", _road("service"),
       syn=("driveway", "alley", "parking aisle")),
    define("highway=track", "Track", "Transport", "road", "line", _road("track"),
       syn=("dirt track", "farm track", "4x4 track"), trusted=False),
    define("highway=path", "Path", "Transport", None, "line", _road("path", width=2.0),
       syn=("footpath", "footway", "trail", "steps", "cycleway", "pedestrian street"),
       osm=("highway=path", "highway=footway", "highway=pedestrian", "highway=steps", "highway=cycleway")),
    define("highway=raceway", "Race track", "Transport", "road", "line", _road("raceway"), syn=("circuit",)),
    define("surface=paved", "Paved road", "Transport", "road", "line",
       _road(_ROADS, where=(("surface", _set("paved")),), far=True), syn=("asphalt", "tarmac", "concrete road"),
       trusted=False, osm=("surface=paved", "surface=asphalt", "surface=concrete")),
    define("surface=unpaved", "Unpaved road", "Transport", "road", "line",
       _road(_ROADS, where=(("surface", _set("unpaved")),), far=True),
       syn=("dirt road", "gravel road", "earth road", "sand road"), trusted=False,
       osm=("surface=unpaved", "surface=dirt", "surface=gravel", "surface=ground")),
    define("bridge=yes", "Bridge", "Transport", None, "line",
       Read("transportation", where=(("brunnel", _set("bridge")),), far=True), syn=("overpass", "flyover", "viaduct")),
    define("ford=yes", "Ford", "Transport", None, "line", Read("transportation", where=(("brunnel", _set("ford")),)),
       syn=("river crossing", "irish bridge")),
    define("railway=rail", "Railway", "Transport", "rail", "line", _road("rail", far=True),
       syn=("train line", "rail line", "tracks"), osm=("railway=rail", "railway=narrow_gauge", "railway=preserved")),
    define("railway=tram", "Tram line", "Transport", "rail", "line", _road("transit", subclasses=_set("tram")),
       syn=("tramway", "streetcar")),
    define("railway=light_rail", "Light rail", "Transport", "rail", "line",
       _road("transit", subclasses=_set("light_rail", "monorail")), syn=("metro above ground", "monorail")),
    define("aerialway=cable_car", "Cable car or ski lift", "Transport", None, "line", _road("aerialway", width=4.0),
       syn=("gondola", "chair lift", "ropeway", "telepherique"),
       osm=("aerialway=cable_car", "aerialway=gondola", "aerialway=chair_lift")),
    define("man_made=pier", "Pier", "Transport", None, "line", _road("pier", width=6.0), syn=("jetty", "wharf")),
    define("aeroway=runway", "Runway", "Transport", None, "line", Read("aeroway", _set("runway"), width=45.0, far=True),
       syn=("airstrip", "landing strip")),
    define("aeroway=taxiway", "Taxiway", "Transport", None, "line", Read("aeroway", _set("taxiway"), width=20.0)),
    define("aeroway=apron", "Apron", "Transport", None, "area", Read("aeroway", _set("apron")),
       syn=("tarmac", "parking stand"), article="an"),
    define("aeroway=aerodrome", "Airfield", "Transport", None, "area", Read("aeroway", _set("aerodrome"), far=True),
       syn=("airport", "airbase", "air base"), article="an"),
    define("aeroway=helipad", "Helipad", "Transport", None, "area", Read("aeroway", _set("helipad", "heliport")),
       syn=("heliport", "helicopter pad"), reads_as="buildings"),
    define("amenity=fuel", "Fuel station", "Transport", None, "point", _poi("amenity=fuel"),
       syn=("petrol station", "gas station", "filling station", "garage")),
    define("amenity=bus_station", "Bus station", "Transport", None, "point", _poi("amenity=bus_station"),
       syn=("bus terminal", "coach station")),
    define("highway=bus_stop", "Bus stop", "Transport", None, "point", _poi("highway=bus_stop")),
    define("railway=station", "Railway station", "Transport", None, "point", _poi("railway=station"),
       syn=("train station",)),
    define("amenity=parking", "Car park", "Transport", None, "point", _poi("amenity=parking"), syn=("parking", "parking lot")),
    define("barrier=toll_booth", "Toll booth", "Transport", None, "point", _poi("barrier=toll_booth"), syn=("toll",)),
    define("barrier=border_control", "Border post", "Transport", None, "point", _poi("barrier=border_control"),
       syn=("border control", "checkpoint", "customs")),
    define("barrier=gate", "Gate", "Transport", None, "point", _poi("barrier=gate"), syn=("barrier", "entrance")),
    # -- power and telecoms
    define("power=tower", "Power pylon", "Power and telecoms", "tower", "point", _infra("power_tower"),
       syn=("pylon", "transmission tower", "electricity pylon")),
    define("man_made=communications_tower", "Communication tower", "Power and telecoms", "tower", "point",
       _infra("communication_tower"), syn=("telecom tower", "radio tower", "tv tower", "antenna", "mast"),
       osm=("man_made=communications_tower", "man_made=tower + tower:type=communication")),
    define("communication:mobile_phone=yes", "Mobile phone mast", "Power and telecoms", "tower", "point",
       _infra("mobile_phone_tower"), syn=("cell tower", "gsm mast", "phone mast", "antenna", "5g mast")),
    define("tower:type=radar", "Radar tower", "Power and telecoms", "tower", "point", _infra("radar"),
       syn=("radar dome", "radome"), osm=("man_made=tower", "tower:type=radar")),
    define("tower:type=cooling", "Cooling tower", "Power and telecoms", "tower", "point", _infra("cooling"),
       osm=("man_made=tower", "tower:type=cooling")),
    define("power=line", "Power line", "Power and telecoms", None, "line", _infra("power_line"),
       syn=("high voltage line", "transmission line", "electricity line", "overhead line")),
    define("power=minor_line", "Minor power line", "Power and telecoms", None, "line", _infra("minor_line"),
       syn=("distribution line", "power poles")),
    define("power=substation", "Substation", "Power and telecoms", None, "point", _infra("substation"),
       syn=("transformer station", "switchyard")),
    define("power=plant", "Power plant", "Power and telecoms", None, "point", _infra("plant"),
       syn=("power station", "generating station")),
    define("plant:source=solar", "Solar farm", "Power and telecoms", None, "point", _infra("plant", "solar"),
       syn=("solar park", "photovoltaic plant"), osm=("power=plant", "plant:source=solar")),
    define("generator:source=wind", "Wind turbine", "Power and telecoms", None, "point", _infra("generator", "wind"),
       syn=("windmill", "wind farm"), osm=("power=generator", "generator:source=wind")),
    define("generator:source=solar", "Solar panels", "Power and telecoms", None, "point", _infra("generator", "solar"),
       syn=("photovoltaic", "pv panels"), osm=("power=generator", "generator:source=solar"), plural="Solar panels"),
    define("office=telecommunication", "Telecom office", "Power and telecoms", None, "point",
       _poi("office=telecommunication")),
    # -- buildings and structures
    define("man_made=water_tower", "Water tower", "Buildings and structures", "tower", "point", _infra("water_tower"),
       syn=("water tank on stilts", "elevated tank")),
    define("tower:type=observation", "Observation tower", "Buildings and structures", "tower", "point",
       _infra("observation"), syn=("lookout tower", "viewing tower"), osm=("man_made=tower", "tower:type=observation")),
    define("man_made=silo", "Silo", "Buildings and structures", None, "point", _infra("silo"), syn=("grain silo",)),
    define("man_made=storage_tank", "Storage tank", "Buildings and structures", None, "point", _infra("storage_tank"),
       syn=("oil tank", "fuel tank", "tank farm")),
    define("man_made=gasometer", "Gas holder", "Buildings and structures", None, "point", _infra("gasometer"),
       syn=("gasometer",)),
    define("man_made=pipeline", "Pipeline", "Buildings and structures", None, "line", _infra("pipeline"),
       syn=("pipe",)),
    define("barrier=wall", "Wall", "Buildings and structures", None, "line", _infra("wall"),
       syn=("compound wall", "boundary wall")),
    define("barrier=fence", "Fence", "Buildings and structures", None, "line", _infra("fence"), syn=("fencing",)),
    # -- land
    define("landuse=residential", "Residential area", "Land", None, "area", _cover("residential", layer="landuse"),
       syn=("housing", "neighbourhood", "town", "village")),
    define("landuse=industrial", "Industrial area", "Land", None, "area", _cover("industrial", layer="landuse"),
       syn=("factory", "works", "industrial estate"), article="an"),
    define("landuse=commercial", "Commercial area", "Land", None, "area", _cover("commercial", layer="landuse"),
       syn=("business district", "offices")),
    define("landuse=retail", "Retail area", "Land", None, "area", _cover("retail", layer="landuse"),
       syn=("shopping area",)),
    define("landuse=quarry", "Quarry", "Land", None, "area", _cover("quarry", layer="landuse"),
       syn=("mine", "open pit", "gravel pit")),
    define("landuse=farmland", "Farmland", "Land", "field", "area", _cover("farmland", ("farmland", "farm")),
       syn=("crop field", "arable land", "fields", "crops"), mass=True, trusted=False),
    define("landuse=orchard", "Orchard", "Land", "trees", "area", _cover("farmland", "orchard"),
       syn=("fruit trees", "olive grove", "date palms", "plantation"), trusted=False, article="an"),
    define("landuse=vineyard", "Vineyard", "Land", "field", "area", _cover("farmland", "vineyard"),
       syn=("vines", "grapes"), trusted=False),
    define("landuse=plant_nursery", "Plant nursery", "Land", None, "area", _cover("farmland", "plant_nursery"),
       syn=("greenhouses",)),
    define("natural=wood", "Wood or forest", "Land", "trees", "area", _cover("wood"),
       syn=("forest", "woodland", "trees"), osm=("natural=wood", "landuse=forest"), trusted=False, mass=True),
    define("natural=scrub", "Scrub", "Land", None, "area", _cover("grass", ("scrub", "shrubbery")),
       syn=("bushes", "shrubs", "bush"), mass=True),
    define("landuse=grass", "Grass", "Land", None, "area",
       _cover("grass", ("grass", "grassland", "meadow", "fell", "tundra", "village_green", "recreation_ground")),
       syn=("grassland", "meadow", "lawn", "pasture"), mass=True,
       osm=("landuse=grass", "natural=grassland", "landuse=meadow")),
    define("natural=heath", "Heath", "Land", None, "area", _cover("grass", "heath"), syn=("moor", "moorland"), mass=True),
    define("natural=sand", "Sand", "Land", None, "area", _cover("sand", ("sand", "dune")),
       syn=("desert", "dunes"), mass=True),
    define("natural=beach", "Beach", "Land", None, "area", _cover("sand", "beach"), syn=("shore", "seaside")),
    define("natural=bare_rock", "Bare rock", "Land", None, "area", _cover("rock"), syn=("rock", "scree", "outcrop"),
       mass=True, osm=("natural=bare_rock", "natural=scree")),
    define("natural=wetland", "Wetland", "Land", None, "area", _cover("wetland"),
       syn=("marsh", "swamp", "bog", "reeds", "mangrove", "salt flat"), mass=True),
    define("natural=glacier", "Glacier or ice", "Land", None, "area", _cover("ice"), syn=("ice", "snowfield"),
       mass=True),
    define("natural=peak", "Peak", "Land", None, "point", Read("mountain_peak", _set("peak"), far=True),
       syn=("summit", "mountain", "hill top", "hilltop")),
    define("natural=volcano", "Volcano", "Land", None, "point", Read("mountain_peak", _set("volcano"), far=True)),
    define("natural=saddle", "Mountain pass", "Land", None, "point", Read("mountain_peak", _set("saddle"), far=True),
       syn=("pass", "col", "saddle")),
    define("natural=ridge", "Ridge", "Land", None, "line", Read("mountain_peak", _set("ridge", "arete"), width=20.0,
                                                               far=True), syn=("crest", "arete")),
    define("natural=cliff", "Cliff", "Land", None, "line", Read("mountain_peak", _set("cliff"), width=10.0, far=True),
       syn=("escarpment", "rock face", "bluff")),
    # -- military
    define("landuse=military", "Military area", "Military", None, "area", _cover("military", layer="landuse"),
       syn=("military base", "barracks", "camp", "military zone", "garrison")),
    define("tower:type=watchtower", "Watchtower", "Military", "tower", "point", _infra("watchtower"),
       syn=("guard tower", "lookout"), osm=("man_made=tower", "tower:type=watchtower")),
    define("tower:type=defensive", "Defensive tower", "Military", "tower", "point", _infra("defensive"),
       syn=("fortified tower", "keep", "bastion"), osm=("man_made=tower", "tower:type=defensive")),
    # -- leisure and sport
    define("leisure=pitch", "Sports pitch", "Leisure and sport", None, "area", _cover("pitch", layer="landuse"),
       syn=("pitch", "court", "sports ground", "playing field")),
    define("sport=soccer", "Football pitch", "Leisure and sport", None, "point", _poi("sport=soccer"),
       syn=("soccer field", "football ground"), osm=("leisure=pitch", "sport=soccer")),
    define("sport=tennis", "Tennis court", "Leisure and sport", None, "point", _poi("sport=tennis"),
       osm=("leisure=pitch", "sport=tennis")),
    define("sport=basketball", "Basketball court", "Leisure and sport", None, "point", _poi("sport=basketball"),
       osm=("leisure=pitch", "sport=basketball")),
    define("leisure=stadium", "Stadium", "Leisure and sport", None, "area", _cover("stadium", layer="landuse"),
       syn=("arena", "sports ground")),
    define("leisure=track", "Running track", "Leisure and sport", None, "area", _cover("track", layer="landuse"),
       syn=("athletics track",)),
    define("leisure=playground", "Playground", "Leisure and sport", None, "area", _cover("playground", layer="landuse"),
       syn=("play area",)),
    define("leisure=park", "Park", "Leisure and sport", None, "area", _cover("grass", ("park", "garden")),
       syn=("garden", "public garden"), osm=("leisure=park", "leisure=garden")),
    define("leisure=golf_course", "Golf course", "Leisure and sport", None, "area", _cover("grass", "golf_course"),
       syn=("golf",)),
    define("leisure=sports_centre", "Sports centre", "Leisure and sport", None, "point", _poi("leisure=sports_centre"),
       syn=("gym", "sports hall")),
    define("tourism=theme_park", "Theme park", "Leisure and sport", None, "area", _cover("theme_park", layer="landuse"),
       syn=("amusement park", "fairground")),
    define("tourism=zoo", "Zoo", "Leisure and sport", None, "area", _cover("zoo", layer="landuse"),
       syn=("animal park",)),
    define("tourism=camp_site", "Campsite", "Leisure and sport", None, "point", _poi("tourism=camp_site"),
       syn=("camping",)),
    # -- history and tourism
    define("historic=monument", "Monument", "History and tourism", None, "point", _poi("historic=monument"),
       syn=("memorial", "statue", "obelisk")),
    define("historic=castle", "Castle", "History and tourism", None, "point", _poi("historic=castle"),
       syn=("fort", "fortress", "citadel", "palace")),
    define("historic=ruins", "Ruins", "History and tourism", None, "point", _poi("historic=ruins"),
       syn=("ruin", "archaeological site"), plural="Ruins"),
    define("barrier=city_wall", "City wall", "History and tourism", None, "line", _infra("city_wall"),
       syn=("town wall", "rampart", "old wall")),
    define("tourism=attraction", "Attraction", "History and tourism", None, "point", _poi("tourism=attraction"),
       syn=("landmark", "sight"), article="an"),
    define("tourism=viewpoint", "Viewpoint", "History and tourism", None, "point", _poi("tourism=viewpoint"),
       syn=("lookout", "panorama")),
    define("tourism=museum", "Museum", "History and tourism", None, "point", _poi("tourism=museum")),
    define("tourism=artwork", "Artwork", "History and tourism", None, "point", _poi("tourism=artwork"),
       syn=("statue", "sculpture", "mural"), article="an"),
    define("tourism=hotel", "Hotel", "History and tourism", None, "point", _poi("tourism=hotel"),
       syn=("inn", "lodge")),
    # -- shops and services
    define("shop=*", "Shop", "Shops and services", None, "point", _poi("shop=*"), syn=("store",)),
    define("shop=supermarket", "Supermarket", "Shops and services", None, "point",
       _poi("shop=supermarket"), syn=("grocery", "hypermarket")),
    define("amenity=marketplace", "Market", "Shops and services", None, "point", _poi("amenity=marketplace"),
       syn=("souk", "bazaar", "market place")),
    define("shop=bakery", "Bakery", "Shops and services", None, "point", _poi("shop=bakery"), syn=("bread",)),
    define("amenity=restaurant", "Restaurant", "Shops and services", None, "point", _poi("amenity=restaurant")),
    define("amenity=cafe", "Café", "Shops and services", None, "point", _poi("amenity=cafe"), syn=("cafe", "coffee shop", "tea house")),
    define("amenity=fast_food", "Fast food", "Shops and services", None, "point", _poi("amenity=fast_food"),
       syn=("takeaway", "snack bar"), mass=True),
    define("amenity=bank", "Bank", "Shops and services", None, "point", _poi("amenity=bank")),
    define("amenity=atm", "ATM", "Shops and services", None, "point", _poi("amenity=atm"), syn=("cash machine",), article="an"),
    define("amenity=pharmacy", "Pharmacy", "Shops and services", None, "point", _poi("amenity=pharmacy"),
       syn=("chemist", "drugstore")),
    define("amenity=post_office", "Post office", "Shops and services", None, "point", _poi("amenity=post_office")),
    define("shop=car", "Car dealer", "Shops and services", None, "point", _poi("shop=car"),
       syn=("car showroom",)),
    define("shop=mobile_phone", "Phone shop", "Shops and services", None, "point", _poi("shop=mobile_phone"),
       syn=("mobile phone shop",)),
    # -- public services
    define("amenity=hospital", "Hospital", "Public services", None, "point", _poi("amenity=hospital"),
       syn=("medical centre",)),
    define("amenity=clinic", "Clinic", "Public services", None, "point", _poi("amenity=clinic"),
       syn=("health centre", "dispensary")),
    define("amenity=school", "School", "Public services", None, "point", _poi("amenity=school")),
    define("amenity=university", "University", "Public services", None, "point", _poi("amenity=university"),
       syn=("campus", "faculty")),
    define("amenity=police", "Police station", "Public services", None, "point", _poi("amenity=police"), syn=("police",)),
    define("amenity=fire_station", "Fire station", "Public services", None, "point", _poi("amenity=fire_station")),
    define("amenity=townhall", "Town hall", "Public services", None, "point", _poi("amenity=townhall"),
       syn=("city hall", "municipality")),
    define("office=government", "Government office", "Public services", None, "point", _poi("office=government"),
       syn=("ministry", "administration")),
    define("amenity=courthouse", "Courthouse", "Public services", None, "point", _poi("amenity=courthouse"),
       syn=("court",)),
    define("amenity=prison", "Prison", "Public services", None, "point", _poi("amenity=prison"), syn=("jail", "detention centre")),
    define("amenity=library", "Library", "Public services", None, "point", _poi("amenity=library")),
)

_BY_TAG: dict[str, Tag] = {entry.tag: entry for entry in CATALOGUE}

#: How a point of interest's tag `CATALOGUE` does not label is named (`_poi_entry`): its group by key, what
#: follows its value, and its `key=*` (a pack's dictionary names it first when it can).
_POI_GROUPS = {"amenity": "Shops and services", "shop": "Shops and services", "office": "Shops and services",
               "religion": "Religion", "sport": "Leisure and sport", "leisure": "Leisure and sport",
               "tourism": "History and tourism", "historic": "History and tourism", "zoo": "History and tourism",
               "information": "History and tourism", "highway": "Transport", "railway": "Transport",
               "aerialway": "Transport", "barrier": "Transport", "waterway": "Water", "landuse": "Land",
               "building": "Buildings and structures"}
_POI_NOUNS = {"shop": "shop", "office": "office", "sport": "ground", "religion": "place of worship"}
_POI_ANY = {"amenity": "Amenity", "office": "Office", "tourism": "Tourist place", "leisure": "Leisure place",
            "historic": "Historic place", "sport": "Sports ground", "religion": "Place of worship",
            "zoo": "Zoo enclosure"}


@functools.cache
def _poi_entry(tag: str) -> Tag | None:
    """A tag the tiles' points of interest hold (`omt_poi`) and `CATALOGUE` does not label, named by a
    pack's dictionary when it names it, else after its value; None for one they don't hold."""
    from . import pack  # pack reads this module

    key, _, value = tag.partition("=")
    if not value or (value == "*" and key not in omt_poi.WHOLE_KEYS):
        return None
    try:
        read = _poi(tag)
    except ValueError:
        return None
    named = pack.entry(tag)
    if named is not None:
        label, group, synonyms, article = named.label, named.group, named.synonyms, named.article
    else:
        words = value.replace("_", " ")
        noun = _POI_NOUNS.get(key)
        label = _POI_ANY.get(key, key) if value == "*" else (words[:1].upper() + words[1:]
                                                             + (f" {noun}" if noun else ""))
        group, synonyms, article = _POI_GROUPS.get(key, "Other"), (), ""
    worship = key == "religion"
    return define(tag, label, group, "worship" if worship else None, "point", read, syn=synonyms, article=article,
                  trusted=False if worship else None)


@functools.cache
def entries() -> tuple[Tag, ...]:
    """Every tag the tiles carry: `CATALOGUE`'s, then each other tag their points of interest hold."""
    extra = [f"{key}={value}" for key, values in omt_poi.MAPPING.items() for value in values]
    extra += [f"{key}=*" for key in omt_poi.WHOLE_KEYS]
    made = (_poi_entry(tag) for tag in dict.fromkeys(extra) if tag not in _BY_TAG)
    return (*CATALOGUE, *(entry for entry in made if entry is not None))


def get(tag: str) -> Tag | None:
    """The tiles' tag named so, None for one they don't carry: `CATALOGUE`'s, else one their points of
    interest hold (`_poi_entry`: `shop=convenience`, `religion=druze`)."""
    return _BY_TAG.get(tag) or _poi_entry(tag)


def valid(tag: str) -> bool:
    """Whether a string is a tag an analyst may name: `key=value` or `key=*`."""
    return bool(_TAG.match(tag))


def in_order(entries: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tags as listed: by group in `GROUPS`' order, then by label."""
    order = {group: i for i, group in enumerate(GROUPS)}
    return sorted(entries, key=lambda entry: (order.get(entry["group"], len(order)), entry["label"].lower()))


def catalogue() -> dict[str, Any]:
    """Every tag the tiles carry, and those a country pack names (`pack.DICTIONARY`, `source` the pack),
    in the groups' order."""
    from . import pack  # pack reads this module

    listed = in_order([(get(entry.tag) or entry).json() for entry in (*CATALOGUE, *pack.DICTIONARY)])
    return {"groups": list(GROUPS), "tags": listed, "note": NOTE}


# -- words for a tag, as `explain` says them ---------------------------------------------------


def described(tag: str) -> Tag | None:
    """The tag's entry: the tiles', a pack's dictionary's (`pack.DICTIONARY`), else None."""
    from . import pack  # pack reads this module

    return get(tag) or pack.entry(tag)


def named(name: str) -> bool:
    """Whether a clue's name is a tag, a filter (`filters.py`) or a query (`qlrun.py`), rather than a kind."""
    from . import filters, qlrun  # both read this module

    return qlrun.is_query(name) or valid(name) or filters.is_filter(name)


def phrases(name: str) -> tuple[str, str, str] | None:
    """How a tag (or a filter, `filters.phrases`) is named at the head of a sentence, after "No", and as one
    thing of a drawn outline; None for a name that is neither. A tag no dictionary names is said as itself;
    a query (`qlrun.py`) as what it finds."""
    from . import filters, qlrun  # both read this module

    if qlrun.is_query(name):
        return qlrun.phrases(name)
    if not valid(name):
        return filters.phrases(name) if filters.is_filter(name) else None
    entry = described(name)
    if entry is None:
        return f"Something tagged {name}", name, name
    noun = lowered(entry.label)
    if entry.mass:
        return entry.label, noun, noun
    article = entry.article or ("an" if noun[:1] in "aeiou" else "a")
    return f"{article.capitalize()} {noun}", noun, noun


def lowered(text: str) -> str:
    """A label inside a sentence: its first letter lowered, unless its first word is an acronym (ATM)."""
    first = text.partition(" ")[0]
    return text if len(first) > 1 and first.isupper() else text[:1].lower() + text[1:]


def plural(name: str) -> str:
    """A tag named as a whole: Water towers, Sand, man_made=crane; a filter, as `filters.plural` says it; a
    query, as what it finds."""
    from . import filters, qlrun  # both read this module

    if qlrun.is_query(name):
        return qlrun.PLURAL
    if not valid(name):
        if filters.is_filter(name):
            return filters.plural(name)
    entry = described(name)
    return name if entry is None else entry.plural


# -- what an area's tiles hold ----------------------------------------------------------------


def tile_metres(key: data.Key) -> float:
    """How many metres a tile is wide on the ground, at its middle."""
    z, x, y = key
    lat, _lon = tiles.unproject(x + 0.5, y + 0.5, z)
    return 2 * math.pi * 6_378_137.0 * math.cos(math.radians(lat)) / (1 << z)


def box_of(key: data.Key) -> data.Box:
    west, south, east, north = buildings_model.tile_bounds(*key)
    return south, west, north, east


def holds(read: Read, properties: dict[str, mvt.Value]) -> bool:
    kind = properties.get("class")
    if read.pairs is not None:
        return kind in read.free or (kind, properties.get("subclass")) in read.pairs
    if read.layer == "transportation" and isinstance(kind, str):
        kind = kind.removesuffix("_construction")
    if read.classes is not None and kind not in read.classes:
        return False
    if read.subclasses is not None and properties.get("subclass") not in read.subclasses:
        return False
    if any(properties.get(key) not in values for key, values in read.where):
        return False
    return not any(properties.get(key) in values for key, values in read.unless)


def decode(body: bytes, layer: str, geometry: Geometry) -> list[Any]:
    if geometry == "point":
        return mvt.read_points(body, layer)
    if geometry == "line":
        return mvt.read_lines(body, layer)
    return mvt.read_polygons(body, layer)


def _length(points: Sequence[tuple[float, float]]) -> float:
    """The length of a line's stretches inside its tile, in tile widths."""
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if len(pts) < 2:
        return 0.0
    mid = (pts[1:] + pts[:-1]) / 2
    inside = (mid >= 0).all(axis=1) & (mid < 1).all(axis=1)
    return float(np.hypot(*np.diff(pts, axis=0).T)[inside].sum())


def _ring_area(ring: Sequence[tuple[float, float]]) -> float:
    pts = np.clip(np.asarray(ring, dtype=np.float64).reshape(-1, 2), 0.0, 1.0)
    x, y = pts[:, 0], pts[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2


@dataclass
class _Tally:
    count: int = 0
    metres: float = 0.0
    square_metres: float = 0.0

    def json(self, geometry: Geometry) -> dict[str, Any]:
        return {"count": self.count,
                "km": round(self.metres / 1000, 1) if geometry == "line" else None,
                "km2": round(self.square_metres / 1e6, 2) if geometry == "area" else None}


def _poi_held(properties: dict[str, mvt.Value], listed: list[Tag],
              cache: dict[tuple[Any, Any], list[Tag]]) -> list[Tag]:
    """The tags a point of interest holds: `CATALOGUE`'s, and every other tag it may stand for
    (`omt_poi.tags_of`, and their `key=*`), worked out once per class and subclass."""
    pair = (properties.get("class"), properties.get("subclass"))
    found = cache.get(pair)
    if found is None:
        cls, sub = pair
        named = omt_poi.tags_of(cls, sub if isinstance(sub, str) else None) if isinstance(cls, str) else ()
        tags = dict.fromkeys([f"{k}={v}" for k, v in named] + [f"{k}=*" for k, _v in named])
        made = [entry for entry in (_poi_entry(tag) for tag in tags if tag not in _BY_TAG) if entry is not None]
        found = [entry for entry in (*listed, *made) if holds(entry.read, properties)]  # type: ignore[arg-type]
        cache[pair] = found
    return found


def _tally_tile(body: bytes, key: data.Key, tallies: dict[str, _Tally],
                poi_cache: dict[tuple[Any, Any], list[Tag]] | None = None, box: data.Box | None = None) -> None:
    """Count every tiles' tag in one OpenFreeMap tile of the detail ring: a point inside `box` (the ring's
    box, as a query's `{{bbox}}` reads it), a line or an area by its piece in the tile."""
    poi_cache = {} if poi_cache is None else poi_cache
    metres = tile_metres(key)
    groups: dict[tuple[str, Geometry], list[Tag]] = {}
    for entry in CATALOGUE:
        if entry.read is not None and not entry.read.overture:
            groups.setdefault((entry.read.layer, entry.geometry), []).append(entry)
    groups.setdefault(("poi", "point"), [])
    for (layer, geometry), listed in groups.items():
        for feature in decode(body, layer, geometry):
            properties = feature[-1]
            if layer == "poi":
                held = _poi_held(properties, listed, poi_cache)
            else:
                held = [entry for entry in listed if holds(entry.read, properties)]  # type: ignore[arg-type]
            if not held:
                continue
            if geometry == "point":
                fx, fy = feature[0], feature[1]
                if not (0 <= fx < 1 and 0 <= fy < 1):
                    continue
                if box is not None:
                    lat, lon = tiles.unproject(key[1] + fx, key[2] + fy, key[0])
                    if not inside(box, lat, lon):
                        continue
                for entry in held:
                    tallies.setdefault(entry.tag, _Tally()).count += 1
            elif geometry == "line":
                length = _length(feature[0]) * metres
                if length <= 0:
                    continue
                for entry in held:
                    tallies[entry.tag].count += 1
                    tallies[entry.tag].metres += length
            else:
                rings = feature[0]
                outer = np.asarray(rings[0], dtype=np.float64).reshape(-1, 2)
                middle = outer.mean(axis=0)
                if not (0 <= middle[0] < 1 and 0 <= middle[1] < 1):
                    continue
                area = max(0.0, _ring_area(rings[0]) - sum(_ring_area(hole) for hole in rings[1:])) * metres**2
                for entry in held:
                    tallies[entry.tag].count += 1
                    tallies[entry.tag].square_metres += area


def inside(box: data.Box, lat: float, lon: float) -> bool:
    return box[0] <= lat <= box[2] and box[1] <= lon <= box[3]


def _tally_base(found: data.Infrastructure, key: data.Key, box: data.Box, tallies: dict[str, _Tally]) -> None:
    """Count Overture's tags in one kept base tile, inside the detail ring."""
    entries = [entry for entry in CATALOGUE if entry.read is not None and entry.read.overture]
    own = box_of(key)
    for kept_class, sub, lat, lon in found["points"]:
        if not inside(box, lat, lon):
            continue
        for entry in entries:
            if entry.geometry == "point" and base_holds(entry.read, kept_class, sub):  # type: ignore[arg-type]
                tallies[entry.tag].count += 1
    for kept_class, sub, points in found["lines"]:
        held = [entry for entry in entries if entry.geometry == "line" and base_holds(entry.read, kept_class, sub)]  # type: ignore[arg-type]
        if not held:
            continue
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        if len(pts) < 2:
            continue
        mid = (pts[1:] + pts[:-1]) / 2
        keep = np.array([inside(own, a, b) and inside(box, a, b) for a, b in mid])
        if not keep.any():
            continue
        k = math.radians(1) * 6_371_008.8
        dy = np.diff(pts[:, 0]) * k
        dx = np.diff(pts[:, 1]) * k * np.cos(np.radians(mid[:, 0]))
        length = float(np.hypot(dx, dy)[keep].sum())
        for entry in held:
            tallies[entry.tag].count += 1
            tallies[entry.tag].metres += length


def base_holds(read: Read, kept_class: str, sub: str) -> bool:
    return (read.classes is None or kept_class in read.classes) and (read.subclasses is None or sub in read.subclasses)


_lock = threading.Lock()
_counts: OrderedDict[tuple[str, int], dict[str, Any]] = OrderedDict()
_layers: OrderedDict[tuple[str, int, str], TagLayer] = OrderedDict()


class NotRead(Exception):
    """An area whose map data is not read (yet, or any more)."""


def counts(prepared_id: str) -> dict[str, Any]:
    """The tiles' tags an area holds, in the area and its detail ring round it (`AreaTiles.detail_m`), each
    with how many (`count`; a line's length in `km`, an area's in `km2`), in the groups' order; `unread`
    names a source none of whose tiles are on the disk. Reads the disk only; kept per area. `NotRead` for an
    area not read."""
    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        raise NotRead(prepared_id)
    key = (prepared_id, tiles_of.generation)
    with _lock:
        kept = _counts.get(key)
        if kept is not None:
            _counts.move_to_end(key)
            return kept
        started = time.monotonic()
        tallies = {entry.tag: _Tally() for entry in CATALOGUE}
        poi_cache: dict[tuple[Any, Any], list[Tag]] = {}
        osm_read = base_read = False
        for tile in tiles_of.osm:
            body = data.kept_openfreemap(tile)
            if body is None:
                continue
            osm_read = True
            try:
                _tally_tile(body, tile, tallies, poi_cache, tiles_of.detail_box)
            except ValueError:  # a tile that does not decode is one tile left out, as the stack leaves it
                continue
        for tile in tiles_of.base:
            found = data.kept_base(tile)
            if found is not None:
                base_read = True
                _tally_base(found, tile, tiles_of.detail_box, tallies)
        order = {group: i for i, group in enumerate(GROUPS)}
        counted = (get(tag) for tag, tally in tallies.items() if tally.count)
        present = sorted((entry for entry in counted if entry is not None),
                         key=lambda entry: (order[entry.group], entry.label))
        unread = [name for name, read, asked in (("OpenStreetMap's tiles", osm_read, tiles_of.osm),
                                                  ("Overture's infrastructure", base_read, tiles_of.base))
                  if asked and not read]
        result = {
            "groups": list(GROUPS),
            "tags": [{**entry.json(), **tallies[entry.tag].json(entry.geometry)} for entry in present],
            "within_km": round(tiles_of.detail_m / 1000, 1),
            "note": NOTE,
            "unread": unread,
            "took_s": round(time.monotonic() - started, 2),
        }
        _counts[key] = result
        while len(_counts) > COUNTS_KEPT:
            _counts.popitem(last=False)
        return result


# -- one tag laid on the grid --------------------------------------------------------------


@dataclass
class TagLayer:
    """One tag over an area's grid: its `points` (N×2 metres east and north) for a point tag, else a share
    raster (`presence`, float32, the grid's shape) and, for an area tag, its `outlines` in the detail ring
    (metres). `origin` is the `grid.ORIGINS` code of its source; `read` whether any of its tiles was on the
    disk."""

    points: np.ndarray
    presence: np.ndarray | None
    outlines: list[np.ndarray]
    origin: int
    read: bool

    @property
    def nbytes(self) -> int:
        raster = 0 if self.presence is None else int(self.presence.nbytes)
        return int(self.points.nbytes) + raster + sum(int(o.nbytes) for o in self.outlines)


def one_a_cell(grid: g.Grid, points: list[tuple[float, float]]) -> np.ndarray:
    """Points in metres, one a cell of the grid and on it: the same thing in two tiles' margins is one."""
    if not points:
        return np.zeros((0, 2), dtype=np.float64)
    found = np.asarray(points, dtype=np.float64)
    cols, rows = grid.cell(found[:, 0], found[:, 1])
    ci, ri = np.floor(cols).astype(np.int64), np.floor(rows).astype(np.int64)
    on = (ci >= 0) & (ci < grid.width) & (ri >= 0) & (ri < grid.height)
    found, ci, ri = found[on], ci[on], ri[on]
    _, first = np.unique(ri * grid.width + ci, return_index=True)
    return found[np.sort(first)].copy()


def _width(read: Read, properties: dict[str, mvt.Value]) -> float:
    if read.width is not None:
        return read.width
    kind = str(properties.get("class") or "").removesuffix("_construction")
    if read.layer == "transportation":
        return data.ROAD_WIDTH_M.get(kind, data.RAIL_WIDTH_M if kind in data.RAIL_CLASSES else 3.0)
    if read.layer == "waterway":
        return data.WATERWAY_WIDTH_M.get(kind, 3.0)
    return 5.0


#: A feature's properties as a vector tile holds them; an Overture thing's class and the value telling it apart.
Where = Callable[[dict[str, mvt.Value]], bool]
WhereBase = Callable[[str, str], bool]


def lay_entry(entry: Tag, tiles_of: data.AreaTiles, where: Where | None = None,
         where_base: WhereBase | None = None) -> TagLayer:
    """Read one tag off an area's kept tiles and lay it on its grid; a filter (`filters.py`) narrows the
    features further by their properties (`where`), or Overture's by class (`where_base`)."""
    read = entry.read
    assert read is not None
    grid = tiles_of.grid
    painter = data.Painter(grid, tiles_of.detail_box)
    points: list[tuple[float, float]] = []
    presence = None if entry.geometry == "point" else np.zeros(grid.shape, dtype=np.float32)
    outlines: list[np.ndarray] = []
    seen = False

    def metres(lat: float, lon: float) -> tuple[float, float]:
        x, y = grid.xy(np.array(lat), np.array(lon))
        return float(x), float(y)

    def merge(canvas: np.ndarray, rect: tuple[int, int, int, int], ss: int, far: bool) -> None:
        assert presence is not None
        r0, r1, c0, c1 = rect
        np.maximum(presence[r0:r1, c0:c1], painter.share(canvas, rect, ss, far), out=presence[r0:r1, c0:c1])

    if read.overture:
        ss = data.supersample(data.BASE_ZOOM, grid.res_m)
        for key in tiles_of.base:
            found = data.kept_base(key)
            if found is None:
                continue
            seen = True
            if entry.geometry == "point":
                points += [metres(lat, lon) for kept_class, sub, lat, lon in found["points"]
                           if base_holds(read, kept_class, sub) and (where_base is None or where_base(kept_class, sub))]
                continue
            rect = painter.patch(box_of(key))
            lines = [line for kept_class, sub, line in found["lines"]
                     if base_holds(read, kept_class, sub) and (where_base is None or where_base(kept_class, sub))]
            if rect is None or not lines:
                continue
            canvas = np.zeros(((rect[1] - rect[0]) * ss, (rect[3] - rect[2]) * ss), dtype=np.uint8)
            thickness = max(1, round((read.width or 5.0) / (grid.res_m / ss)))
            for line in lines:
                pts = np.asarray(line, dtype=np.float64).reshape(-1, 2)
                pixels, _ = painter.on_patch(pts[:, 0], pts[:, 1], rect, ss)
                cv2.polylines(canvas, [pixels], False, 255, thickness, cv2.LINE_8, painter.shift)
            merge(canvas, rect, ss, False)
        return TagLayer(one_a_cell(grid, points), presence, outlines, data.OVERTURE, seen)

    rings = [(key, False) for key in tiles_of.osm] + ([(key, True) for key in tiles_of.far] if read.far else [])
    for key, far in rings:
        body = data.kept_openfreemap(key)
        if body is None:
            continue
        seen = True
        try:
            features = [f for f in decode(body, read.layer, entry.geometry)
                        if holds(read, f[-1]) and (where is None or where(f[-1]))]
        except ValueError:
            continue
        if not features:
            continue
        z, x, y = key
        if entry.geometry == "point":
            for fx, fy, _properties in features:
                if 0 <= fx < 1 and 0 <= fy < 1:
                    lat, lon = tiles.unproject(x + fx, y + fy, z)
                    if not (far and inside(tiles_of.detail_box, lat, lon)):
                        points.append(metres(lat, lon))
            continue
        rect = painter.patch(box_of(key))
        if rect is None:
            continue
        ss = data.supersample(z, grid.res_m)
        canvas = np.zeros(((rect[1] - rect[0]) * ss, (rect[3] - rect[2]) * ss), dtype=np.uint8)
        if entry.geometry == "line":
            strokes: dict[int, list[list[tuple[float, float]]]] = {}
            for line, properties in features:
                strokes.setdefault(max(1, round(_width(read, properties) / (grid.res_m / ss))), []).append(line)
            for thickness, stroked in strokes.items():
                parts, _ = painter.split(stroked, key, rect, ss)
                cv2.polylines(canvas, parts, False, 255, thickness, cv2.LINE_8, painter.shift)
        else:
            drawn = painter.fill(canvas, [rings_ for rings_, _properties in features], key, rect, ss)
            if not far:
                for outline in drawn:
                    if len(outlines) < OUTLINES_MAX and len(outline) >= 3:
                        outlines.append(outline.astype(np.float32))
        merge(canvas, rect, ss, far)
    return TagLayer(one_a_cell(grid, points), presence, outlines, data.OSM, seen)


def _keep(key: tuple[str, int, str], made: TagLayer) -> None:
    """Called with the lock held: the layer kept, the oldest let go past the budget."""
    _layers[key] = made
    while len(_layers) > 1 and (len(_layers) > LAYERS_KEPT or sum(t.nbytes for t in _layers.values()) > LAYER_BYTES):
        _layers.popitem(last=False)


def layer(prepared_id: str, tag: str) -> TagLayer:
    """One tiles' tag over a read area (`get`), read once and kept while it is used. `NotRead` for an area
    not read, KeyError for a tag the tiles don't carry."""
    entry = _BY_TAG[tag]
    return kept_layer(prepared_id, tag, lambda tiles_of: lay_entry(entry, tiles_of))


def kept_layer(prepared_id: str, name: str, make: Callable[[data.AreaTiles], TagLayer]) -> TagLayer:
    """A layer over a read area under a name (a tag, a filter and its kind), made once from its tiles and
    kept while it is used, under `LAYER_BYTES`. `NotRead` for an area not read."""
    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        raise NotRead(prepared_id)
    key = (prepared_id, tiles_of.generation, name)
    with _lock:
        # what another reading of the area laid is let go: it is not what the stack shows any more
        for stale in [k for k in _layers if k[0] == prepared_id and k[1] != tiles_of.generation]:
            del _layers[stale]
        kept = _layers.get(key)
        if kept is not None:
            _layers.move_to_end(key)
            return kept
        made = make(tiles_of)
        _keep(key, made)
        return made


def kept_layers() -> int:
    """How many tag layers are kept now. For tests."""
    with _lock:
        return len(_layers)


def forget() -> None:
    """Let every kept count and layer go. For tests."""
    with _lock:
        _counts.clear()
        _layers.clear()


# -- what a tagged clue reads --------------------------------------------------------------


@dataclass(frozen=True)
class View:
    """What a tagged clue is scored on: a stack holding its tag alone, under the kind it reads as, what is
    said when the tag holds nothing here (`unread`, "" for the plain line), which reading it is (`version`:
    a pack read since gives another, so the score's cache reads it afresh), and what is said of it even when
    it holds things (`says`: a query cut at its caps)."""

    stack: g.MapStack
    unread: str = ""
    version: str = ""
    says: str = ""


def stack_of(stack: g.MapStack, entry: Tag, made: TagLayer) -> g.MapStack:
    """The stack a tagged clue reads: its tag under the kind it reads as, trusted as its family where the
    tag is (`Tag.trusted`), never elsewhere. Shares the area's arrays; adds no raster for a point tag."""
    kind = entry.reads_as
    shape = stack.grid.shape
    nothing = np.broadcast_to(np.float32(0), shape)
    family = stack.known.get(entry.kind) if entry.kind is not None else None
    known = family if entry.trusted and family is not None else nothing
    return g.MapStack(
        grid=stack.grid,
        presence={kind: made.presence if made.presence is not None else nothing},
        known={kind: known},
        origin={kind: np.broadcast_to(np.uint8(made.origin), shape)},
        points={kind: made.points} if kind in g.POINT_KINDS else {},
        footprints=made.outlines if kind == "buildings" else [],
        parcels=made.outlines if kind == "field" else [],
    )


def view(prepared_id: str, stack: g.MapStack, tag: str, kind: str) -> View:
    """What a clue naming `tag` as `kind` reads over a read area: the tiles' tag, else what a country pack
    holds (`pack.view`); a filter's, as `filters.view` reads it; a query's, as `qlrun.view` runs it. `NotRead`
    for an area not read."""
    from . import filters, qlrun  # both read this module

    if qlrun.is_query(tag):
        return qlrun.view(prepared_id, stack, tag, kind)
    if not valid(tag):
        return filters.view(prepared_id, stack, tag, kind)
    entry = get(tag)
    if entry is not None:
        return View(stack_of(stack, entry, layer(prepared_id, tag)))
    from . import pack  # pack reads this module

    return pack.view(prepared_id, stack, tag, kind)


def reading(tag: str, kind: str) -> Tag:
    """The entry a clue naming `tag` as `kind` reads: the tiles' own (its kind is theirs), else a pack's,
    read as the kind the analyst gave (a point as a point, a line as a line, an area as an area)."""
    entry = get(tag)
    if entry is not None:
        return entry
    from . import pack

    found = pack.entry(tag)
    geometry: Geometry = "point" if kind in g.POINT_KINDS else "line" if kind in LINE_READ else "area"
    if found is None:
        found = Tag(tag, tag, "Other", None, geometry, (), PACK, (tag,), kind, False, plural=tag)
    return replace(found, reads_as=kind, geometry=geometry)

