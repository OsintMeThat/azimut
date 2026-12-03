"""What Landmarks says of a place, clue by clue, and of its mirrored run: plain words, never a probability."""

from __future__ import annotations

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
    return NAMES.get(kind, (kind.capitalize(), kind, kind))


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
    return f"Mirrored, {many} {label}, against {places} as clicked."


def weak(kind: str, share: float) -> str:
    """A clue lining up from most views here: The road lines up in 96% of the views here: it tells little."""
    head = _name(kind)[0]
    the = "The " + head[2:] if head.startswith("A ") else "The " + head[0].lower() + head[1:]
    many = kind in ("buildings", "trees")
    return (f"{the} line{'' if many else 's'} up in {round(100 * share)}% of the views here: "
            f"{'they tell' if many else 'it tells'} little.")


# A kind named as a whole, for a clue whose map data was not loaded.
PLURALS: dict[str, str] = {
    "road": "Roads", "rail": "Railways", "water": "Water", "buildings": "Buildings", "trees": "Trees",
    "field": "Fields", "worship": "Places of worship", "tower": "Towers",
}


def unloaded(kind: str) -> str:
    """Towers weren't loaded for this area: load the map data again."""
    name = PLURALS.get(kind, kind.capitalize())
    return f"{name} {'wasn' if kind == 'water' else 'weren'}'t loaded for this area: load the map data again."
