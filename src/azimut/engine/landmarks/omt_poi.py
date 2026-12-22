"""How OpenMapTiles' `poi` layer holds OpenStreetMap's tags, so a tag (`shop=convenience`, `shop=*`,
`religion=muslim`) is read off the tiles as Overpass would find it, not only where the tiles' `class` bears
the key's name.

A tile's point of interest carries a `subclass`, the value of the OpenStreetMap tag it was made from, and a
`class` grouping subclasses (OpenMapTiles' `layers/poi/mapping.yaml` and `poi.yaml`, copied in `MAPPING` and
`CLASSES`). A shop is filed under `shop`, but a supermarket under `grocery`, clothes under
`clothing_store`, wine under `alcohol_shop`, books under `library`, a bakery under `bakery`: the class is the
subclass whenever no group names it. Three subclasses are replaced by another tag's value (`FREE`): a place
of worship's by its `religion`, a pitch's by its `sport`, tourist information's by its `information`.

What the tiles cannot say: which key a subclass two keys share came from (`office=charity` and
`shop=charity` are both class `shop`, `amenity=ice_cream` and `shop=ice_cream` both `ice_cream`), and a
value OpenMapTiles does not map at all (it is not in the tiles; a country pack holds it).
"""

from __future__ import annotations

import functools

#: The OpenStreetMap values each key gives the `poi` layer (`mapping.yaml`).
MAPPING: dict[str, tuple[str, ...]] = {
    "aerialway": ("station",),
    "amenity": (
        "arts_centre", "atm", "bank", "bar", "bbq", "bicycle_parking", "bicycle_rental", "biergarten", "bus_station",
        "cafe", "charging_station", "cinema", "clinic", "college", "community_centre", "courthouse", "dentist",
        "doctors", "drinking_water", "fast_food", "ferry_terminal", "fire_station", "food_court", "fuel",
        "grave_yard", "hospital", "ice_cream", "kindergarten", "library", "marketplace", "motorcycle_parking",
        "nightclub", "nursing_home", "parking", "pharmacy", "place_of_worship", "police", "parcel_locker",
        "post_box", "post_office", "prison", "pub", "public_building", "recycling", "restaurant", "school",
        "shelter", "swimming_pool", "taxi", "telephone", "theatre", "toilets", "townhall", "university",
        "veterinary", "waste_basket"),
    "barrier": ("bollard", "border_control", "cycle_barrier", "gate", "lift_gate", "sally_port", "stile",
                "toll_booth"),
    "building": ("dormitory",),
    "highway": ("bus_stop",),
    "historic": ("monument", "castle", "ruins"),
    "landuse": ("basin", "brownfield", "cemetery", "reservoir", "winter_sports"),
    "leisure": ("dog_park", "escape_game", "garden", "golf_course", "ice_rink", "hackerspace", "marina",
                "miniature_golf", "park", "pitch", "playground", "sports_centre", "stadium", "swimming_area",
                "swimming_pool", "water_park"),
    "office": (
        "accountant", "advertising_agency", "architect", "association", "bail_bond_agent", "charity", "company",
        "construction_company", "consulting", "cooperative", "courier", "coworking", "diplomatic",
        "educational_institution", "employment_agency", "energy_supplier", "engineer", "estate_agent", "financial",
        "financial_advisor", "forestry", "foundation", "geodesist", "government", "graphic_design", "guide",
        "harbour_master", "health_insurance", "insurance", "interior_design", "it", "lawyer", "logistics",
        "marketing", "moving_company", "newspaper", "ngo", "notary", "physician", "political_party",
        "private_investigator", "property_management", "publisher", "quango", "religion", "research", "security",
        "surveyor", "tax_advisor", "taxi", "telecommunication", "therapist", "translator", "travel_agent",
        "tutoring", "union", "university", "water_utility", "web_design", "wedding_planner"),
    "railway": ("halt", "station", "subway_entrance", "train_station_entrance", "tram_stop"),
    "shop": (
        "accessories", "alcohol", "antiques", "art", "bag", "bakery", "beauty", "bed", "beverages", "bicycle",
        "books", "boutique", "butcher", "camera", "car", "car_repair", "car_parts", "carpet", "charity", "chemist",
        "chocolate", "clothes", "coffee", "computer", "confectionery", "convenience", "copyshop", "cosmetics", "deli",
        "delicatessen", "department_store", "doityourself", "dry_cleaning", "electronics", "erotic", "fabric",
        "farm", "florist", "frozen_food", "furniture", "garden_centre", "general", "gift", "greengrocer",
        "hairdresser", "hardware", "hearing_aids", "hifi", "ice_cream", "interior_decoration", "jewelry", "kiosk",
        "lamps", "laundry", "locksmith", "mall", "massage", "mobile_phone", "motorcycle", "music",
        "musical_instrument", "newsagent", "optician", "outdoor", "paint", "perfume", "perfumery", "pet", "photo",
        "second_hand", "shoes", "sports", "stationery", "supermarket", "tailor", "tattoo", "ticket", "tobacco",
        "toys", "travel_agency", "video", "video_games", "watches", "weapons", "wholesale", "wine"),
    "sport": (
        "american_football", "archery", "athletics", "australian_football", "badminton", "baseball", "basketball",
        "beachvolleyball", "billiards", "bmx", "boules", "bowls", "boxing", "canadian_football", "canoe", "chess",
        "climbing", "climbing_adventure", "cricket", "cricket_nets", "croquet", "curling", "cycling", "disc_golf",
        "diving", "dog_racing", "equestrian", "fatsal", "field_hockey", "free_flying", "gaelic_games", "golf",
        "gymnastics", "handball", "hockey", "horse_racing", "horseshoes", "ice_hockey", "ice_stock", "judo",
        "karting", "korfball", "long_jump", "model_aerodrome", "motocross", "motor", "multi", "netball",
        "orienteering", "paddle_tennis", "paintball", "paragliding", "pelota", "racquet", "rc_car", "rowing",
        "rugby", "rugby_league", "rugby_union", "running", "sailing", "scuba_diving", "shooting", "shooting_range",
        "skateboard", "skating", "skiing", "soccer", "surfing", "swimming", "table_soccer", "table_tennis",
        "team_handball", "tennis", "toboggan", "volleyball", "water_ski", "yoga"),
    "zoo": ("enclosure", "petting_zoo", "aviary", "wildlife_park", "birds", "safari_park", "butterfly", "falconry",
            "reptile", "terrarium"),
    "tourism": ("alpine_hut", "aquarium", "artwork", "attraction", "bed_and_breakfast", "camp_site", "caravan_site",
                "chalet", "gallery", "guest_house", "hostel", "hotel", "information", "motel", "museum",
                "picnic_site", "theme_park", "viewpoint", "zoo"),
    "waterway": ("dock",),
}

#: The classes that group subclasses, first match first (`poi.yaml`); any other subclass is its own class.
#: `station` is a `railway` or an `aerialway` by the key it came from (`poi_class`).
CLASSES: tuple[tuple[str, frozenset[str]], ...] = tuple((name, frozenset(values)) for name, values in (
    ("shop", (
        "accessories", "antiques", "beauty", "bed", "boutique", "camera", "carpet", "charity", "chemist",
        "chocolate", "coffee", "computer", "convenience", "confectionery", "copyshop", "cosmetics", "garden_centre",
        "doityourself", "erotic", "electronics", "fabric", "farm", "florist", "frozen_food", "furniture",
        "video_games", "video", "general", "gift", "hardware", "hearing_aids", "hifi", "interior_decoration",
        "jewelry", "kiosk", "locksmith", "lamps", "mall", "massage", "motorcycle", "mobile_phone", "newsagent",
        "optician", "outdoor", "paint", "perfumery", "perfume", "pet", "photo", "second_hand", "shoes", "sports",
        "stationery", "tailor", "tattoo", "ticket", "tobacco", "toys", "travel_agency", "watches", "weapons",
        "wholesale")),
    ("office", MAPPING["office"]),
    ("town_hall", ("townhall", "public_building", "courthouse", "community_centre")),
    ("golf", ("golf", "golf_course", "miniature_golf")),
    ("fast_food", ("fast_food", "food_court")),
    ("park", ("park", "bbq")),
    ("bus", ("bus_stop", "bus_station")),
    ("railway", ("halt", "tram_stop", "subway")),
    ("entrance", ("subway_entrance", "train_station_entrance")),
    ("campsite", ("camp_site", "caravan_site")),
    ("laundry", ("laundry", "dry_cleaning")),
    ("grocery", ("supermarket", "deli", "delicatessen", "department_store", "greengrocer", "marketplace")),
    ("library", ("books", "library")),
    ("college", ("university", "college")),
    ("lodging", ("hotel", "motel", "bed_and_breakfast", "guest_house", "hostel", "chalet", "alpine_hut", "dormitory")),
    ("ice_cream", ("ice_cream",)),
    ("post", ("post_box", "post_office", "parcel_locker")),
    ("cafe", ("cafe",)),
    ("school", ("school", "kindergarten")),
    ("alcohol_shop", ("alcohol", "beverages", "wine")),
    ("bar", ("bar", "nightclub")),
    ("harbor", ("marina", "dock")),
    ("car", ("car", "car_repair", "car_parts", "taxi")),
    ("hospital", ("hospital", "nursing_home", "clinic")),
    ("cemetery", ("grave_yard", "cemetery")),
    ("attraction", ("attraction", "viewpoint")),
    ("beer", ("biergarten", "pub")),
    ("music", ("music", "musical_instrument")),
    ("stadium", ("american_football", "stadium", "soccer")),
    ("art_gallery", ("art", "artwork", "gallery", "arts_centre")),
    ("clothing_store", ("bag", "clothes")),
    ("swimming", ("swimming_area", "swimming")),
    ("castle", ("castle", "ruins")),
    ("atm", ("atm",)),
    ("fuel", ("fuel", "charging_station")),
    ("zoo", ("zoo", "enclosure", "petting_zoo", "aviary", "wildlife_park", "birds", "safari_park", "butterfly",
             "falconry", "reptile", "terrarium")),
))

#: The classes whose subclass is another tag's value, and that tag: (the key and value it was made from).
FREE: dict[str, tuple[str, str, str]] = {
    "place_of_worship": ("amenity", "place_of_worship", "religion"),
    "pitch": ("leisure", "pitch", "sport"),
    "information": ("tourism", "information", "information"),
}
#: The keys whose every value the poi layer reads as points: `key=*` is theirs. Roads, railways, land use
#: and the like are only partly points of interest, and are read from their own layers.
WHOLE_KEYS = ("amenity", "shop", "office", "tourism", "leisure", "historic", "sport", "religion", "zoo")

#: How a tag is held: the (class, subclass) pairs it stands as, and the classes it stands as whatever their
#: subclass (a free class: any religion, any sport).
Held = tuple[frozenset[tuple[str, str]], frozenset[str]]


@functools.cache
def poi_class(subclass: str, key: str) -> str:
    """The class OpenMapTiles gives a subclass made from a key (`poi_class` in its SQL)."""
    if key == "amenity" and subclass == "university":
        return "college"
    if subclass == "station":
        return "aerialway" if key == "aerialway" else "railway"
    for name, values in CLASSES:
        if subclass in values:
            return name
    return subclass


def _subclasses(key: str, value: str) -> frozenset[str]:
    """The subclasses a value may stand as: itself, and `subway` for a railway station (`station=subway`)."""
    return frozenset({"station", "subway"}) if (key, value) == ("railway", "station") else frozenset({value})


@functools.cache
def held(key: str, value: str | None) -> Held | None:
    """How the poi layer holds `key=value` (`value` None for any value), None for a tag it does not hold."""
    pairs: set[tuple[str, str]] = set()
    free: set[str] = set()
    for name, (_key, _value, tag_key) in FREE.items():
        if key == tag_key:  # religion, sport, information: the subclass of a free class
            if value is None:
                free.add(name)
            else:
                pairs.add((name, value))
    values = MAPPING.get(key, ())
    if value is not None and value not in values:
        return (frozenset(pairs), frozenset(free)) if pairs or free else None
    for one in values if value is None else (value,):
        name = poi_class(one, key)
        if name in FREE and FREE[name][:2] == (key, one):
            free.add(name)
        else:
            pairs |= {(name, sub) for sub in _subclasses(key, one)}
    if not pairs and not free:
        return None
    return frozenset(pairs), frozenset(free)


def tags_of(cls: str, subclass: str | None) -> tuple[tuple[str, str], ...]:
    """The OpenStreetMap tags a tile's point of interest may stand for: (key, value) pairs, every key a
    subclass the class takes may come from (two for a shared subclass)."""
    if cls in FREE:
        key, value, tag_key = FREE[cls]
        return ((key, value), (tag_key, subclass)) if subclass else ((key, value),)
    if subclass is None:
        return ()
    found = []
    for key, values in MAPPING.items():
        for one in values:
            if subclass in _subclasses(key, one) and poi_class(one, key) == cls:
                found.append((key, one))
    return tuple(dict.fromkeys(found))
