"""The analyst's own fonts: a library in Settings that every case's proofs can use.

What these pin down is the promise made to the analyst: a TrueType or OpenType file
imported once is offered as its family, its faces served to the browser under the
weight and style they were drawn for; anything else is refused with its reason; the
same file twice is one face; deleting a family takes every face of it; and the
settings backup moves the library to another machine. The fonts are built here with
fontTools, so no font file is committed.
"""

import base64
from io import BytesIO

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTCollection, TTFont

from azimut.engine import fontlibrary


def _square(pen) -> None:
    pen.moveTo((100, 0))
    pen.lineTo((100, 700))
    pen.lineTo((500, 700))
    pen.lineTo((500, 0))
    pen.closePath()


def font(family="Test Sans", style="Regular", weight=400, italic=False, cff=False,
         typographic=None, width=600, wght=None) -> bytes:
    """A two-glyph font: TrueType outlines, or CFF ones for an OpenType (`OTTO`) file."""
    builder = FontBuilder(1000, isTTF=not cff)
    order = [".notdef", "A"]
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({ord("A"): "A"})
    if cff:
        def outline():
            pen = T2CharStringPen(width, None)
            _square(pen)
            return pen.getCharString()

        builder.setupCFF(f"TestSans-{style}", {"FullName": f"{family} {style}"}, {name: outline() for name in order}, {})
    else:
        def glyph():
            pen = TTGlyphPen(None)
            _square(pen)
            return pen.glyph()

        builder.setupGlyf({name: glyph() for name in order})
    builder.setupHorizontalMetrics({name: (width, 100) for name in order})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    names = {"familyName": family, "styleName": style}
    if typographic:
        names["typographicFamily"] = typographic
    builder.setupNameTable(names)
    builder.setupOS2(usWeightClass=weight, fsSelection=0x01 if italic else 0x40)
    builder.updateHead(macStyle=0b10 if italic else 0)
    builder.setupPost()
    if wght:
        builder.setupFvar([("wght", wght[0], 400, wght[1], "Weight")], [])
    out = BytesIO()
    builder.save(out)
    return out.getvalue()


def collection() -> bytes:
    """Two faces in one `.ttc` file."""
    held = TTCollection()
    held.fonts = [TTFont(BytesIO(font())), TTFont(BytesIO(font(style="Italic", italic=True)))]
    out = BytesIO()
    held.save(out)
    return out.getvalue()


def upload(client, *files):
    response = client.post("/api/fonts", files=[("files", (name, data, "font/ttf")) for name, data in files])
    assert response.status_code == 200, response.text
    return response.json()


def listed(client):
    return client.get("/api/fonts").json()["families"]


# ---------------------------------------------------------------------------
# Importing
# ---------------------------------------------------------------------------


def test_a_truetype_and_an_opentype_file_become_two_faces_of_one_family(client):
    answer = upload(client, ("TestSans-Regular.ttf", font()), ("TestSans-Bold.otf", font(style="Bold", weight=700, cff=True)))

    assert [(face["subfamily"], face["format"]) for face in answer["added"]] == [("Regular", "ttf"), ("Bold", "otf")]
    assert answer["skipped"] == [] and answer["already"] == 0
    [family] = listed(client)
    assert (family["id"], family["family"]) == ("own:test-sans", "Test Sans")
    assert [(face["weight"], face["style"]) for face in family["faces"]] == [([400, 400], "normal"), ([700, 700], "normal")]
    assert answer["families"] == [family]


def test_faces_are_grouped_by_their_typographic_family_with_their_weight_and_style(client):
    upload(client,
           ("Light-Italic.ttf", font(family="Test Sans Light", typographic="Test Sans", weight=300, italic=True)),
           ("Regular.ttf", font()),
           ("Other.ttf", font(family="Other Serif")),
           ("Variable.ttf", font(family="Wide Sans", wght=(100, 900))))

    families = {family["id"]: family for family in listed(client)}
    assert list(families) == ["own:test-sans", "own:other-serif", "own:wide-sans"]
    # upright before italic, whatever order they came in
    assert [(face["weight"], face["style"]) for face in families["own:test-sans"]["faces"]] == [
        ([400, 400], "normal"), ([300, 300], "italic")]
    assert families["own:wide-sans"]["faces"][0]["weight"] == [100, 900]


def test_the_same_file_imported_twice_is_one_face(client):
    data = font()  # built once: a font's head stamps the second it was made
    first = upload(client, ("Regular.ttf", data))
    again = upload(client, ("Renamed.ttf", data))

    assert len(first["added"]) == 1
    assert again["added"] == [] and again["already"] == 1
    assert len(listed(client)[0]["faces"]) == 1
    assert len(list(fontlibrary.library_dir().glob("*.ttf"))) == 1


def test_a_new_version_of_a_face_takes_the_old_ones_place(client):
    old = upload(client, ("Regular.ttf", font()))["added"][0]
    new = upload(client, ("Regular-v2.ttf", font(width=620)))["added"][0]

    assert new["key"] != old["key"]
    assert [face["key"] for face in listed(client)[0]["faces"]] == [new["key"]]
    assert client.get(f"/api/fonts/{old['key']}").status_code == 404


def test_what_is_not_a_truetype_or_opentype_file_is_skipped_with_its_reason_and_the_rest_kept(client, monkeypatch):
    monkeypatch.setattr(fontlibrary, "MAX_FILE_BYTES", 4096)
    heavy = font() + b"\0" * 4096
    answer = upload(client, ("Good.ttf", font()), ("Pair.ttc", collection()), ("Web.woff2", b"wOF2" + b"\0" * 64),
                    ("notes.txt", b"not a font at all"), ("Broken.ttf", font()[:120]), ("Heavy.ttf", heavy),
                    ("Empty.otf", b""))

    assert [face["subfamily"] for face in answer["added"]] == ["Regular"]
    reasons = {item["name"]: item["reason"] for item in answer["skipped"]}
    assert set(reasons) == {"Pair.ttc", "Web.woff2", "notes.txt", "Broken.ttf", "Heavy.ttf", "Empty.otf"}
    assert "collection" in reasons["Pair.ttc"]
    assert "WOFF" in reasons["Web.woff2"]
    assert reasons["notes.txt"] == "this file is not a TrueType or OpenType font"
    assert reasons["Broken.ttf"] == "this file is not a font the app can read"
    assert "at most" in reasons["Heavy.ttf"]
    assert reasons["Empty.otf"] == "this file is empty"
    assert len(list(fontlibrary.library_dir().iterdir())) == 2  # the good face and the index


def test_a_real_size_cap_is_said_in_megabytes():
    with pytest.raises(fontlibrary.FontError, match="at most 20 MB"):
        fontlibrary.read_face(b"\0\1\0\0" + b"\0" * fontlibrary.MAX_FILE_BYTES)


def test_one_import_request_is_bounded(client, monkeypatch):
    monkeypatch.setattr("azimut.api.fonts.MAX_FILES_PER_REQUEST", 1)

    response = client.post("/api/fonts", files=[("files", ("a.ttf", font(), "font/ttf")),
                                                ("files", ("b.ttf", font(style="Bold", weight=700), "font/ttf"))])

    assert response.status_code == 413
    assert listed(client) == []


def test_the_library_is_bounded_in_faces_and_in_weight(client, monkeypatch):
    monkeypatch.setattr(fontlibrary, "MAX_FACES", 1)
    answer = upload(client, ("Regular.ttf", font()), ("Bold.ttf", font(style="Bold", weight=700)))
    assert answer["skipped"] == [{"name": "Bold.ttf", "reason": "your library holds at most 1 fonts"}]

    monkeypatch.setattr(fontlibrary, "MAX_FACES", 10)
    monkeypatch.setattr(fontlibrary, "MAX_LIBRARY_BYTES", len(font()) + 10)
    answer = upload(client, ("Bold.ttf", font(style="Bold", weight=700)))
    assert answer["added"] == [] and "together" in answer["skipped"][0]["reason"]


# ---------------------------------------------------------------------------
# Serving and deleting
# ---------------------------------------------------------------------------


def test_a_face_is_served_with_its_media_type_and_cached_for_good(client):
    ttf, otf = font(), font(style="Bold", weight=700, cff=True)
    regular, bold = upload(client, ("Regular.ttf", ttf), ("Bold.otf", otf))["added"]

    for face, data, media in ((regular, ttf, "font/ttf"), (bold, otf, "font/otf")):
        response = client.get(f"/api/fonts/{face['key']}")
        assert response.status_code == 200
        assert response.headers["content-type"] == media
        assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert response.content == data
    assert regular["key"] == fontlibrary.key_of(ttf)


@pytest.mark.parametrize("key", ["0123456789abcdef", "../fonts.json", "fonts.json", "remove"])
def test_only_a_face_of_the_library_is_served(client, key):
    upload(client, ("Regular.ttf", font()))

    assert client.get(f"/api/fonts/{key}").status_code == 404


def test_a_page_elsewhere_cannot_read_a_face(client):
    face = upload(client, ("Regular.ttf", font()))["added"][0]

    response = client.get(f"/api/fonts/{face['key']}", headers={"sec-fetch-site": "cross-site"})
    assert response.status_code == 403
    assert client.get("/api/fonts", headers={"origin": "https://elsewhere.example"}).status_code == 403


def test_deleting_a_family_takes_every_face_of_it_and_leaves_the_others(client):
    upload(client, ("Regular.ttf", font()), ("Bold.otf", font(style="Bold", weight=700, cff=True)),
           ("Other.ttf", font(family="Other Serif")))
    faces = [face["key"] for face in listed(client)[0]["faces"]]

    answer = client.post("/api/fonts/remove", json={"families": ["own:test-sans"]}).json()

    assert answer["removed"] == 1
    assert [family["id"] for family in answer["families"]] == ["own:other-serif"]
    assert [family["id"] for family in listed(client)] == ["own:other-serif"]
    for key in faces:
        assert client.get(f"/api/fonts/{key}").status_code == 404
    assert sorted(path.suffix for path in fontlibrary.library_dir().iterdir()) == [".json", ".ttf"]


def test_a_face_file_the_index_no_longer_names_goes_at_the_next_change(client):
    """Windows keeps a file the browser is still being sent, so a delete may leave one."""
    upload(client, ("Regular.ttf", font()))
    left = fontlibrary.library_dir() / "0123456789abcdef.otf"
    left.write_bytes(font(cff=True))
    kept = fontlibrary.library_dir() / "notes.txt"
    kept.write_text("not ours to sweep")

    upload(client, ("Other.ttf", font(family="Other Serif")))

    assert not left.exists() and kept.exists()
    assert len(list(fontlibrary.library_dir().glob("*.ttf"))) == 2


def test_a_remove_names_families_by_their_id(client):
    assert client.post("/api/fonts/remove", json={"families": ["../fonts"]}).status_code == 422
    assert client.post("/api/fonts/remove", json={"families": []}).status_code == 422


# ---------------------------------------------------------------------------
# A family's id
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("family", "expected"), [
    ("Source Serif 4", "own:source-serif-4"),
    ("Équipe  Sans", "own:equipe-sans"),
    ("--Test__Sans--", "own:test-sans"),
])
def test_a_family_id_is_its_name_in_plain_words(family, expected):
    assert fontlibrary.family_id(family) == expected
    assert fontlibrary.is_family_id(expected)


def test_a_family_named_in_another_script_takes_a_stable_id():
    named = fontlibrary.family_id("思源黑体")

    assert named == fontlibrary.family_id("思源黑体") != fontlibrary.family_id("思源宋体")
    assert fontlibrary.is_family_id(named)


# ---------------------------------------------------------------------------
# The settings backup
# ---------------------------------------------------------------------------


def test_the_settings_backup_carries_the_library_to_another_machine(client):
    ttf, otf = font(), font(style="Bold", weight=700, cff=True)
    upload(client, ("Regular.ttf", ttf), ("Bold.otf", otf))
    before = listed(client)
    bundle = client.get("/api/settings/export").json()
    assert sorted(base64.b64decode(face["font_base64"]) for face in bundle["fonts"]) == sorted([ttf, otf])

    client.post("/api/fonts/remove", json={"families": ["own:test-sans"]})
    assert listed(client) == []
    restored = client.post("/api/settings/import", json=bundle).json()

    assert restored["fonts"] == 2
    assert listed(client) == before
    assert client.post("/api/settings/import", json=bundle).json()["fonts"] == 0


def test_a_backup_face_that_is_not_a_font_is_dropped_not_the_whole_restore(client):
    bundle = {"settings": {"units": "imperial"},
              "fonts": [{"font_base64": base64.b64encode(b"not a font").decode()},
                        {"font_base64": "%%% not base64"},
                        {"font_base64": base64.b64encode(font()).decode()}]}

    restored = client.post("/api/settings/import", json=bundle).json()

    assert restored["fonts"] == 1 and "units" in restored["imported"]
    assert [family["id"] for family in listed(client)] == ["own:test-sans"]
