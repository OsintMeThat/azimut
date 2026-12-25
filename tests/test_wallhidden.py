"""What gives somebody away, found wherever a text holds it, and covered in a wall's picture
(`engine/wallhidden.py`, `POST walls/hide`). What a sent wall does with it is in
`test_wallexchange.py`."""

from __future__ import annotations

import pytest

from azimut.engine.wallhidden import HIDDEN, Traces

from test_wallexchange import Desk, _jpeg


def names(*labels: str, **how) -> Traces:
    out = Traces()
    out.called(labels, **how)
    return out


@pytest.mark.parametrize(("name", "text", "shown"), [
    ("Radko Vescar", "Radko Vescar met Kestrel", "••• met Kestrel"),
    ("Radko Vescar", "VESCAR, Radko: seen twice", "•••: seen twice"),
    ("Radko Vescar", "Vescar’s annex at Vescarov", "•••’s annex at Vescarov"),
    # accents, and the letters another keyboard writes without their stroke
    ("Jürgen Wałek", "jurgen and Walek", "••• and •••"),
    ("Strauß", "Mr Strauss", "Mr •••"),
    # two or three letters: with its capital, as a whole word
    ("Ilya Kos", "Kos drove; the kos drove; Kosta drove", "••• drove; the kos drove; Kosta drove"),
    ("Li Na", "Li said na", "••• said na"),
    ("Kos", "KOS was here", "••• was here"),
    # in a script that has no capitals, as a whole word
    ("علي حسن", "قال علي هذا", "قال ••• هذا"),
    ("עלי כהן", "עלי בא", "••• בא"),
    ("ანა ბერია", "ანა მოვიდა", "••• მოვიდა"),
    # and where no space parts the words, inside the line
    ("王伟", "昨天王伟在这里", "昨天•••在这里"),
    ("สมชาย", "พบสมชายที่นี่", "พบ•••ที่นี่"),
    # what is in a name and names nobody
    ("Dr. Hana al-Masri", "The Dr. went to Al Tanf with Masri", "The Dr. went to Al Tanf with •••"),
    ("Pieter van Dyke", "A Van by the gate, van Dyke in it", "A Van by the gate, van ••• in it"),
    ("Ben Carter", "Ben left", "••• left"),
    ("Witness 1 (Third)", "The third witness, and Witness 1 (Third)", "The third witness, and •••)"),
    ("Unknown driver", "The driver of the lorry", "The driver of the lorry"),
    ("Agent 12", "12 lorries", "12 lorries"),
    ("Ilen Corin", "", ""),
    # one word made of several, and one that is of itself
    ("Ivo Marn", "#IvoMarn saw IvoMarn.jpg by ivomarn", "#••• saw •••.jpg by •••"),
    ("Ivo Marn", "IVOMarn or MarnIvo in Marn2026 and gate_IvoMarnAtNight", "••• or ••• in •••2026 and gate_•••AtNight"),
    ("Donald Reed", "The McDonald house, Donald in it", "The McDonald house, ••• in it"),
    ("Li Na", "LiFePO4 cells, of Li", "LiFePO4 cells, of •••"),
    # as an address escapes it, one in another too
    ("Ivo Marn", "https://example.org/?q=Ivo%20Marn&by=me", "https://example.org/?q=•••&by=me"),
    ("José Marn", "?a=Jos%C3%A9%2520Marn, 100% of it", "?a=•••, 100% of it"),
    ("José Marn", "?a=Jos%E9", "?a=•••"),
])
def test_a_name_is_covered_where_it_stands(name, text, shown):
    assert names(name).covered(text) == shown
    assert names(name).tells(text) is (shown != text)


def test_a_word_somebody_else_bears_can_be_left():
    assert names("Hedda Velt", but={"velt"}).covered("Hedda and Oona Velt") == "••• and Oona Velt"


HOME = {"label": "Tannéry Villa, 8 Mill Lane, New Merrow", "attrs": {"lat": -41.6032, "lon": 62.9817, "address": "Flat 3, 8 Mill Lane"}}


@pytest.mark.parametrize(("text", "tells"), [
    ("Watch tannery villa", True), ("Leaving 8 MILL  Lane at dusk", True), ("All of Mill Lane was shut", True),
    ("In New Merrow", False), ("The mill by the lane", False), ("Flat 3", True),
    ("-41.6040, 62.9820", True), ("41.60 S 62.98 E", True), ("62.9817,-41.6032", True), ("-41,6032; 62,9817", True),
    ("41°36'11.5\"S 62°58'54.1\"E", True), ("41º 36.19′ S, 62º 58.90′ E", True), ("https://maps.example/?lat=-41.6032&lon=62.9817", True),
    ("https://maps.example/x!3d-41.6032!4d62.9817", True), ("https://maps.example/@-41.6032,62.9817,17z", True),
    ("٤١٫٦٠٣٢, ٦٢٫٩٨١٧", True), ("４１.６０３２, ６２.９８１７", True), ("41G PU 98300 93150", False),
    ("https://maps.example/search/?api=1&query=-41.6032%2C62.9817", True), ("?u=https%3A%2F%2Fmaps.example%2F%3Fll%3D-41.6032%252C62.9817", True),
    ("41 36 11.5 S 62 58 54.1 E", True), ("S 41 36 11.5, E 62 58 54.1", True), ("41 36.19 S 62 58.90 E", True), ("413612S 0625854E", True), ("41deg36'11.5\"S 62deg58'54.1\"E", True),
    ("41 36 11.5 and 62 58 54.1", False), ("48 07 24 N 11 27 24 E", False),
    ("41.6032 kg and then 62.9817 kg of it, which is", True), ("48.3300, 37.0000", False), ("41.6032", False), ("On 12.05.2026, 41.60 l", False),
])
def test_a_home_is_found_by_its_name_its_street_and_its_position(text, tells):
    out = Traces()
    out.site(HOME)
    assert out.tells(text) is tells
    assert out.covered(text) == text or HIDDEN in out.covered(text)


def test_a_home_is_found_by_its_grid_reference():
    out = Traces()
    out.site({"label": "Yard", "attrs": {"lat": 48.858, "lon": 2.294}})
    assert out.covered("Seen at 31U DQ 48210 11930 again") == "Seen at ••• again"


@pytest.mark.parametrize(("type_", "row", "text", "shown"), [
    ("phone", "+33 6 12 34 56 78", "Ring 06.12.34.56.78 now", "Ring ••• now"),
    ("phone", "+33 6 12 34 56 78", "0 6 1 2 3 4 5 6 7 8", "•••"),
    ("phone", "٠٧٧٠١٢٣٤٥٦٧", "call 0770 123 4567", "call •••"),
    ("phone", "0770 123 4567", "call ٠٧٧٠١٢٣٤٥٦٧ now", "call ••• now"),
    ("phone", "+33 6 12 34 56 78", "０６１２３４５６７８", "•••"),
    ("phone", "+33 6 12 34 56 78", "06\u200b12\u200b34\u200b56\u200b78", "•••"),
    ("account", "https://t.me/merrow_1", "see @Merrow_1!", "see @•••!"),
    ("account", "@quayline", "posted by quayline, says QuayLine", "posted by •••, says •••"),
    ("account", "@quayline", "quayline.jpg, quayline2", "•••.jpg, •••2"),
    ("account", "Kiln Monitor", "the Kiln Monitor, a monitor", "the •••, a monitor"),
    ("phone", "+33 6 12 34 56 78", "tel0612345678 or WhatsApp+33612345678", "tel••• or WhatsApp+•••"),
    ("email", "ivo.marn@mail.example", "ivo.marn @ mail.example", "•••"),
])
def test_a_number_is_found_however_it_is_written(type_, row, text, shown):
    out = Traces()
    out.number(type_, {"label": row})
    assert out.covered(text) == shown


@pytest.mark.parametrize(("text", "shown"), [
    ("IMO9321483", "IMO•••"), ("imo 9 321 483", "imo •••"), ("MMSI235012345", "MMSI•••"), ("mmsi:235012345", "mmsi:•••"), ("IMO9321484", "IMO9321484"),
])
def test_a_ship_is_found_by_its_numbers(text, shown):
    out = Traces()
    out.number("vessel", {"label": "The ferry", "attrs": {"imo": "9321483", "mmsi": "235012345"}})
    assert out.covered(text) == shown


@pytest.mark.parametrize(("text", "tells"), [
    ("8 July 2019", True), ("July 8th, 2019", True), ("8 JUL 2019", True), ("le 8 juillet 2019 à midi", True), ("8 июля 2019", True), ("2019-07-08", True),
    ("08/07/2019", True), ("7/8/2019", True), ("8.7.2019", True), ("2019年7月8日", True), ("20190708", True),
    ("9 July 2019", False), ("July 2019", False), ("8 July", False), ("8 July 2018", False), ("in 2019, 8 of them", False),
])
def test_a_birth_day_is_found_however_it_is_written(text, tells):
    out = Traces()
    out.day(("2019-07-08", "2019-07-08"))
    assert out.tells(text) is tells
    month = Traces()
    month.day(("2019-07-01", "2019-07-31"))
    assert not month.tells(text)


@pytest.mark.parametrize(("plate", "text"), [("AB-123-CD", "ab123cd"), ("А123ВС77", "a 123 bc 77"), ("١٢٣٤٥ بغداد", "12345 بغداد")])
def test_a_plate_is_found_however_it_is_written(plate, text):
    out = Traces()
    out.number("vehicle", {"label": "The van", "attrs": {"plate": plate}})
    assert out.covered(f"Seen: {text} at noon") == "Seen: ••• at noon"


# -- what the picture of a wall asks ------------------------------------------------------


@pytest.fixture
def ring(client):
    desk = Desk(client, "Ring")
    desk.add("person", "Radko Vescar", aliases="Kestrel")
    desk.add("person", "Ilya Kos")
    desk.add("person", "Mila Orsk")  # of the case, and tied to nobody of the wall
    desk.add("account", "Channel of the yard", url="https://t.me/dunmere_r")
    desk.add("account", "Weapons Monitor")
    desk.add("place", "Tannéry Villa, 8 Mill Lane", lat=48.1234, lon=37.5678)
    desk.add("structure", "Villa with the blue gate", kind="gatehouse")
    desk.add("structure", "The white one", kind="House", address="3 Low Road, Merrow")
    desk.add("place", "Low ground")
    desk.add("organization", "41st Brigade")
    desk.add("place", "Osk barracks")
    desk.home = desk.tie("Ilya Kos", "based-at", "Tannéry Villa, 8 Mill Lane", nature="home")
    desk.lodged = desk.tie("Radko Vescar", "based-at", "Osk barracks")
    desk.tie("41st Brigade", "based-at", "Osk barracks")
    desk.tie("Villa with the blue gate", "sited-at", "Tannéry Villa, 8 Mill Lane")
    desk.tie("The white one", "sited-at", "Low ground")
    desk.say("named", "Radko Vescar", value="Radko Dunmere", when="2024-01-01")
    return desk


def hide(desk: Desk, *words: str, cards=None, **what) -> dict:
    return desk.post("walls/hide", {"words": list(words), "cards": list(desk.ids.values()) if cards is None else cards, **what})


def test_a_name_is_hidden_with_every_name_the_case_holds(ring):
    told = hide(ring, "Dunmere met Orsk; Kos drove", "Dunmere and Kos", "married into the Dunmere family", "Kestrel, @dunmere_r and kestrels",
                "Monitor the 41st Brigade", "Weapons Monitor, on the yard", "Ring +44 20 7946 0958 or ilya@example.org", names=True)
    assert told["words"] == ["••• met •••; ••• drove", "••• and •••", "married into the ••• family", "•••, @••• and kestrels",
                             "••• the 41st Brigade", "•••, on the •••", "Ring ••• or •••"]
    assert not told["places"] and not told["ties"] and not told["photos"]
    # an account with no card here is told by the whole of its name, its words being anybody's
    assert hide(ring, "Monitor the yard", "Weapons Monitor", names=True, cards=[])["words"] == ["Monitor the yard", "•••"]


def test_a_home_is_hidden_with_what_stands_there_and_a_base_is_not(ring):
    told = hide(ring, "Watch Tannery Villa", "48.12 N 37.57 E", "Low Road by night", "Osk barracks", "Ilya Kos", homes=True)
    assert told["words"] == ["Watch •••", "•••", "••• by night", "Osk barracks", "Ilya Kos"]
    assert set(told["places"]) == {ring.ids[one] for one in ("Tannéry Villa, 8 Mill Lane", "Villa with the blue gate", "The white one", "Low ground")}
    assert set(told["ties"]) == {ring.home, ring.lodged} and told["shared"] == [ring.ids["Osk barracks"]]


def test_the_photos_that_show_a_home_are_not_drawn(ring):
    def shot(title: str, tint: int) -> str:
        made = ring._ok(ring.client.post(f"/api/cases/{ring.id}/media/upload", files={"file": (f"{title}.jpg", _jpeg(color=(tint, 60, 40)), "image/jpeg")}))
        ring.ids[title] = made["entity"]["id"]
        return ring.ids[title]

    front, crop, seen, quay = (shot(title, tint) for title, tint in (("front", 10), ("crop", 60), ("seen", 110), ("quay", 160)))
    titled = shot("Tannery Villa at dusk", 210)  # tied to nothing
    shot("Kos at sea", 240)
    ring.tie("front", "located-at", "Tannéry Villa, 8 Mill Lane")
    ring.case.add_link(crop, front, "derived-from", by="tool")
    ring.say("seen-at", "Radko Vescar", at="Tannéry Villa, 8 Mill Lane", when="2026-03-01", cites=["seen"])
    ring.post(f"entities/{ring.ids['Radko Vescar']}/images", {"media_ids": [crop]})
    ring.post(f"entities/{ring.ids['Ilya Kos']}/images", {"media_ids": [quay]})
    assert set(hide(ring, homes=True)["photos"]) == {front, crop, seen, titled, ring.ids["Radko Vescar"]}
    assert set(hide(ring, homes=True, names=True)["photos"]) == {front, crop, seen, titled, ring.ids["Radko Vescar"]}
    assert hide(ring, names=True)["photos"] == []


def test_what_is_not_hidden_is_said_as_written(ring):
    said = "Radko Vescar at 8 Mill Lane"
    assert hide(ring, said)["words"] == [said]
    assert hide(ring, said, names=True, homes=True)["words"] == ["••• at •••"]
