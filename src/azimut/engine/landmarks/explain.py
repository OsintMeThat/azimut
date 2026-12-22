"""What Landmarks says of a place, clue by clue, and of its mirrored run: plain words, never a probability.

A clue is named by its kind, or by its tag when it names one (`tags.phrases`: "A water tower 640 m away").
"""

from __future__ import annotations

from . import tags

# How each kind is named: at the head of a sentence, after "No", and as one thing of a drawn outline.
NAMES: dict[str, tuple[str, str, str]] = {
    "road": ("A road", "road", "road"),
    "rail": ("A railway", "railway", "railway"),
    "water": ("Water", "water", "water"),
    "buildings": ("Buildings", "buildings", "building"),
    "trees": ("Trees", "trees", "trees"),
    "field": ("A field", "field", "field"),
    "worship": ("A place of worship", "place of worship", "place of worship"),
    "tower": ("A tower", "tower", "tower"),
}


def _name(kind: str) -> tuple[str, str, str]:
    named = NAMES.get(kind) or tags.phrases(kind)
    return named if named is not None else (kind.capitalize(), kind, kind)


def _reads_as(name: str) -> str:
    """The kind a name is read as: a tag's own (`tags.Tag.reads_as`), else the name."""
    entry = tags.described(name) if name not in NAMES and tags.valid(name) else None
    if entry is None and name not in NAMES and tags.named(name):
        from . import filters  # filters reads `tags`, which this module reads

        return filters.reads_as(name) or name
    return entry.reads_as if entry is not None else name


def distance(metres: float) -> str:
    """640 m, 1.2 km, 12 km."""
    if metres < 1000:
        return f"{max(10, round(metres, -1)):.0f} m"
    km = metres / 1000
    return f"{km:.0f} km" if km >= 10 or abs(km - round(km)) < 0.05 else f"{km:.1f} km"


def reach(near: float, far: float) -> str:
    """150 m to 4 km."""
    if near <= 0:
        return f"within {distance(far)}"
    return f"{distance(near)} to {distance(far)}"


def found(kind: str, metres: float, azimuth: float, *, outline: bool = False) -> str:
    """A road 640 m away at 205°."""
    head = f"A {_name(kind)[2]} of that outline" if outline else _name(kind)[0]
    return f"{head} {distance(metres)} away at {azimuth:.0f}°"


def along(kind: str, metres: float, azimuth: float, off_m: float, fits: bool) -> str:
    """A drawn line, read against the map's."""
    if fits:
        return f"{_name(kind)[0]} along the drawn line, {distance(metres)} away at {azimuth:.0f}°"
    return f"{found(kind, metres, azimuth)}, {distance(off_m)} off the drawn line"


def none_there(kind: str, near: float, far: float, *, outline: bool = False, outlines: bool = True) -> str:
    """No road on the map that way, 150 m to 4 km."""
    if outline and outlines:
        return f"No {_name(kind)[2]} of that outline that way, {reach(near, far)}"
    return f"No {_name(kind)[1]} on the map that way, {reach(near, far)}"


def none_as_said(kind: str) -> str:
    """A clue said "none that way", and the map agrees."""
    return f"No {_name(kind)[1]} that way on the map"


def against(kind: str, metres: float, azimuth: float, thin: bool) -> str:
    """A clue said "none that way", and the map has one: held against the place only where the map is full."""
    if thin:
        return f"{found(kind, metres, azimuth)}, but the map is thin here"
    return f"{found(kind, metres, azimuth)}, where the photo shows none"


def angle(text: str, other: str, seen: float, photo: float, fits: bool) -> str:
    """Two points the photo shows, the angle between them read on the map."""
    if fits:
        return f"{text}, {seen:.0f}° from the {_name(other)[1]} as in the photo"
    return f"{text}, {seen:.0f}° from the {_name(other)[1]} where the photo has {photo:.0f}°"


def mirror(of: int, top: int, places: int, mirrored: int) -> str:
    """One line on the mirrored run: whether the clues tell places apart."""
    if of == 0 or top == 0:
        return ""
    label = f"all {of}" if top == of else f"{top} of {of}"
    if mirrored == 0:
        return f"Mirrored, no place matches {label}: these landmarks tell places apart."
    many = "1 place matches" if mirrored == 1 else f"{mirrored} places match"
    if 2 * mirrored >= places:
        return f"Mirrored, {many} {label}: these landmarks don't tell places apart."
    return f"Mirrored, {many} {label}, against {places} as drawn."


def tied(of: int, matched: int, against: int, places: int, shown: int, unread: int = 0) -> str:
    """One line when the best level holds more places than are given, or places the search read only roughly
    (`unread`): how many, and which are shown."""
    if (places <= shown or shown == 0) and not unread:
        return ""
    label = f"all {of}" if matched == of else f"{matched} of {of}"
    held = "with nothing against" if against == 0 else f"with {against} against"
    rough = f", {unread} of them read only roughly" if unread else ""
    if places <= shown or shown == 0:
        return f"{places} place{'' if places == 1 else 's'} {'matches' if places == 1 else 'match'} {label} {held}{rough}."
    return f"{places} places match {label} {held}{rough}: the {shown} the drawing fits best are shown."


def unread(places: int) -> str:
    """Places the search had no room left to read closely though they could rank as high as the best."""
    one = places == 1
    return (f"{places} place{'' if one else 's'} that could rank as high {'was' if one else 'were'} read only "
            f"roughly, past what one search reads closely: a smaller area reads {'it' if one else 'them'} too.")


def _the(kind: str) -> str:
    head = _name(kind)[0]
    return "The " + head[2:] if head.startswith("A ") else "The " + head[0].lower() + head[1:]


def weak(kind: str, share: float) -> str:
    """A clue lining up from most views here: The road lines up in 96% of the views here: it tells little."""
    many = kind in ("buildings", "trees")
    return (f"{_the(kind)} line{'' if many else 's'} up in {round(100 * share)}% of the views here: "
            f"{'they tell' if many else 'it tells'} little.")


# What would make a clue that is found almost everywhere tell more, by kind.
MORE: dict[str, str] = {
    "road": "draw its bend or a junction to say more",
    "rail": "draw its bend or a crossing to say more",
    "water": "draw its bank or its bend to say more",
    "buildings": "draw one's outline to say more",
    "trees": "draw where the wood ends to say more",
    "field": "draw its outline to say more",
    "worship": "give its distance to say more",
    "tower": "give its distance to say more",
}


# What would tell more of a line already drawn with its shape: a bend drawn, a junction drawn.
MORE_BENT = "draw a junction or where it ends to say more"
MORE_JOINED = "draw another thing the photo shows to say more"


def worth(kind: str, share: float, *, bent: bool = False, joined: bool = False) -> str:
    """The coach: The road is found in 96% of the views: draw its bend or a junction to say more. A line
    drawn with its bend, or meeting another, is told what is left to draw."""
    many = kind in ("buildings", "trees")
    more = MORE_JOINED if joined else MORE_BENT if bent else MORE.get(_reads_as(kind), "draw it closer to say more")
    return f"{_the(kind)} {'are' if many else 'is'} found in {round(100 * share)}% of the views: {more}."


def unknown(text: str) -> str:
    """A clue the map lacks where it is thin, or that may not be mapped: it counts neither way."""
    return f"{text}: the map may lack it"


def in_front(kind: str) -> str:
    """A clicked thing with a nearer one of its kind standing in front of it: Another road stands nearer."""
    if kind == "water":
        return "More water stands nearer on the map, in front of it"
    noun = "wood" if kind == "trees" else _name(kind)[2]
    return f"Another {noun} stands nearer on the map, in front of it"


def none_drawn(kind: str, near: float, far: float, *, line: bool = False, bends: int = 0) -> str:
    """No road on the map where it is drawn, 200 m to 800 m; for a line, along it (and its bend)."""
    if not line:
        return f"No {_name(kind)[1]} on the map where it is drawn, {reach(near, far)}"
    shape = "the drawn line" if not bends else "the drawn line and its bend" if bends == 1 else \
        "the drawn line and its bends"
    return f"No {_name(kind)[1]} on the map along {shape}, {reach(near, far)}"


def fitted(fov_deg: float, eye_height_m: float, tied: bool, nearest: bool = True) -> str:
    """What the search read the lens and the eye's height as, at a place, and whether others fit about as
    well there and this one is the nearest how the shapes were drawn."""
    said = f"Read through a lens about {fov_deg:.0f}° wide, the eye about {eye_height_m:g} m up"
    if tied and nearest:
        return f"{said}: others fit about as well here, and this one is nearest how it was drawn."
    if tied:
        return f"{said}: others fit about as well here, this one a little better."
    return f"{said}: the one the drawing fits best here."


def storeys(count: int, source: str) -> str:
    """Where a found building's storeys come from: 8 storeys, counted by Overture."""
    return f"{count} storey{'' if count == 1 else 's'}, counted by {source}"


def storeys_from_height(metres: float, count: int, source: str) -> str:
    """A found building's storeys read off its height: 25 m high by OpenStreetMap, about 7 storeys."""
    return f"{metres:.0f} m high by {source}, about {count} storey{'' if count == 1 else 's'}"


def no_junction(kind: str, meets: bool = True, bends: bool = False) -> str:
    """Two drawn lines meet, or a drawn line turns, where the map has no such junction or bend."""
    if bends and not meets:
        return f"No bend of the {_name(kind)[1]} on the map turning the way it is drawn"
    if bends:
        return f"No junction or bend of {_name(kind)[1]}s on the map as they are drawn"
    return f"No junction of {_name(kind)[1]}s on the map where the lines are drawn meeting"


def not_underfoot(kind: str) -> str:
    """A thing drawn under the eye, which the map has not there."""
    return f"No {_name(kind)[1]} under the eye on the map"


def underfoot(kind: str, azimuth: float) -> str:
    """A road under the eye, running 340°."""
    return f"{_name(kind)[0]} under the eye, running {azimuth:.0f}°"


def checked(kind: str, yes: bool) -> str:
    """What the analyst saw on the imagery, where the clue should stand from the place."""
    if yes:
        return f"{_name(kind)[0]} on the imagery, as checked"
    return f"No {_name(kind)[1]} on the imagery, as checked"


# A kind named as a whole, for a clue whose map data was not loaded.
PLURALS: dict[str, str] = {
    "road": "Roads", "rail": "Railways", "water": "Water", "buildings": "Buildings", "trees": "Trees",
    "field": "Fields", "worship": "Places of worship", "tower": "Towers",
}


def unloaded(kind: str) -> str:
    """Towers weren't loaded for this area: load the map data again. A tag the map data holds none of round
    the area: No water towers in the map data round this area: it counts neither way."""
    if kind not in PLURALS and tags.named(kind):
        said = tags.lowered(tags.plural(kind)) if tags.described(kind) or not tags.valid(kind) else kind
        return f"No {said} in the map data round this area: it counts neither way."
    name = PLURALS.get(kind, kind.capitalize())
    return f"{name} {'wasn' if kind == 'water' else 'weren'}'t loaded for this area: load the map data again."
