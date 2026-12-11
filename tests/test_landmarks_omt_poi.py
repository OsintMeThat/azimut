"""OpenStreetMap's tags as OpenMapTiles' poi layer files them (engine/landmarks/omt_poi.py): each class family a
key's values land in reads back as that key, so `shop=*`, `[shop]` and `shop=convenience` find every shop
the tiles hold, whatever class it sits in. No network."""

from __future__ import annotations

import pytest

from azimut.engine.landmarks import filters, omt_poi
from azimut.engine.landmarks import tags as t


def _holds(tag: str, cls: str, sub: str | None) -> bool:
    entry = t.get(tag)
    assert entry is not None and entry.read is not None, tag
    return t.holds(entry.read, {"class": cls, "subclass": sub})


#: (key, value, the class OpenMapTiles files it under, its subclass): one row per class family remapped.
FAMILIES = [
    ("shop", "convenience", "shop", "convenience"),
    ("shop", "supermarket", "grocery", "supermarket"),
    ("shop", "greengrocer", "grocery", "greengrocer"),
    ("shop", "clothes", "clothing_store", "clothes"),
    ("shop", "wine", "alcohol_shop", "wine"),
    ("shop", "books", "library", "books"),
    ("shop", "musical_instrument", "music", "musical_instrument"),
    ("shop", "car_repair", "car", "car_repair"),
    ("shop", "dry_cleaning", "laundry", "dry_cleaning"),
    ("shop", "art", "art_gallery", "art"),
    ("shop", "ice_cream", "ice_cream", "ice_cream"),
    ("shop", "bakery", "bakery", "bakery"),
    ("shop", "hairdresser", "hairdresser", "hairdresser"),
    ("amenity", "townhall", "town_hall", "townhall"),
    ("amenity", "food_court", "fast_food", "food_court"),
    ("amenity", "bbq", "park", "bbq"),
    ("amenity", "bus_station", "bus", "bus_station"),
    ("amenity", "post_box", "post", "post_box"),
    ("amenity", "university", "college", "university"),
    ("amenity", "kindergarten", "school", "kindergarten"),
    ("amenity", "clinic", "hospital", "clinic"),
    ("amenity", "grave_yard", "cemetery", "grave_yard"),
    ("amenity", "pub", "beer", "pub"),
    ("amenity", "nightclub", "bar", "nightclub"),
    ("amenity", "arts_centre", "art_gallery", "arts_centre"),
    ("amenity", "charging_station", "fuel", "charging_station"),
    ("amenity", "marketplace", "grocery", "marketplace"),
    ("amenity", "taxi", "office", "taxi"),
    ("amenity", "place_of_worship", "place_of_worship", "muslim"),
    ("leisure", "golf_course", "golf", "golf_course"),
    ("leisure", "marina", "harbor", "marina"),
    ("leisure", "stadium", "stadium", "stadium"),
    ("leisure", "swimming_area", "swimming", "swimming_area"),
    ("leisure", "pitch", "pitch", "tennis"),
    ("tourism", "guest_house", "lodging", "guest_house"),
    ("tourism", "caravan_site", "campsite", "caravan_site"),
    ("tourism", "viewpoint", "attraction", "viewpoint"),
    ("tourism", "artwork", "art_gallery", "artwork"),
    ("tourism", "zoo", "zoo", "zoo"),
    ("tourism", "information", "information", "board"),
    ("historic", "ruins", "castle", "ruins"),
    ("sport", "soccer", "stadium", "soccer"),
    ("sport", "soccer", "pitch", "soccer"),
    ("sport", "golf", "golf", "golf"),
    ("office", "government", "office", "government"),
    ("office", "charity", "shop", "charity"),
    ("railway", "station", "railway", "subway"),
    ("religion", "muslim", "place_of_worship", "muslim"),
    ("zoo", "aviary", "zoo", "aviary"),
]


@pytest.mark.parametrize(("key", "value", "cls", "sub"), FAMILIES)
def test_each_class_family_reads_back_as_its_key(key, value, cls, sub):
    pairs, free = omt_poi.held(key, value)
    assert (cls, sub) in pairs or cls in free
    entry = t.get(f"{key}={value}")
    if entry.read.layer == "poi":  # a park, a pitch, a zoo labelled in the catalogue are read as their areas
        assert _holds(f"{key}={value}", cls, sub)
    if key in omt_poi.WHOLE_KEYS:
        assert _holds(f"{key}=*", cls, sub)
    assert (key, value) in omt_poi.tags_of(cls, sub)


@pytest.mark.parametrize(("tag", "cls", "sub"), [
    ("shop=*", "library", "library"),  # a library is no bookshop, though both are class library
    ("shop=*", "grocery", "marketplace"),  # a market is an amenity
    ("amenity=*", "office", "university"),  # office=university, not amenity=university (class college)
    ("amenity=library", "library", "books"),
    ("shop=supermarket", "grocery", "department_store"),
    ("religion=muslim", "place_of_worship", "christian"),
    ("sport=soccer", "stadium", "stadium"),
    ("amenity=school", "school", "kindergarten"),
])
def test_a_tag_holds_no_other_key_s_things(tag, cls, sub):
    assert not _holds(tag, cls, sub)


def test_every_tag_the_poi_layer_holds_is_a_tile_tag():
    every = {entry.tag for entry in t.entries()}
    for key, values in omt_poi.MAPPING.items():
        for value in values:
            assert f"{key}={value}" in every
    assert {f"{key}=*" for key in omt_poi.WHOLE_KEYS} <= every
    assert t.get("religion=druze") is not None and t.get("religion=druze").reads_as == "worship"
    assert t.get("highway=*") is None and t.get("man_made=mast") is None  # roads and masts are no poi
    assert t.get("shop=convenience").label == "Convenience shop"


@pytest.mark.parametrize("text", ["[shop]", "shop=*", "[shop=convenience]", '[shop~"wine|clothes"]',
                                  "[amenity]", "[religion=druze]", "[sport=archery]", "[office]"])
def test_the_tiles_answer_a_poi_key_or_value(text):
    found = filters.parse(text) if text.startswith("[") else None
    if found is None:
        assert t.get(text) is not None
        return
    plan, why = filters.tile_plan(found)
    assert plan is not None, why
    shop = filters.parse("[shop]")
    plan, _why = filters.tile_plan(shop)
    assert plan is not None and all(group.where({"class": "clothing_store", "subclass": "clothes"})
                                    for group in plan.groups if group.entry.read.layer == "poi")
