"""What gives somebody away in words and pictures: their names, their numbers, where they live.

Two ways out of a case ask here, so that what one keeps back the other never lets out. A wall sent
as a file (`wallexchange_keep`) leaves out whole whatever holds one, and a picture of a wall
(`POST walls/hide`) covers it where it stands, which is why :class:`Traces` answers both whether a
text tells and where.

**A text is compared as it reads, not as it was typed**: no accent, no case, a digit of any script
by its value, nothing for a character with no width. A script that writes no space between words is
read a character at a time, so a name is found inside a line of it.

**A name of two or three letters is an ordinary word too**, so it counts only with its capital, and
as it stands in a script that has none.

What no text comparison finds is a name spelled another way, or one written in a photo's pixels.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from typing import TYPE_CHECKING, Any, NamedTuple

from . import coords, wallscene
from . import links as link_engine

if TYPE_CHECKING:
    from ..workspace import Case

#: What stands where something was covered.
HIDDEN = "•••"

#: Cards that are such a number themselves.
NUMBERED = ("phone", "email", "account", "ip")
#: Fields that name one object among all.
NUMBERS = {"vehicle": ("plate",), "vessel": ("imo", "mmsi"), "aircraft": ("registration", "icao24")}
#: How near two points are one place.
NEAR_M = 60.0
#: How near a home a position written in a text has to be to give it away: two decimals of a degree.
_WRITTEN_M = 1_200.0
HOME = "home"
#: The other words of a base: where somebody works, or a site of theirs.
ELSEWHERE = ("work", "site")
#: Kinds of place somebody lives in, whoever it is.
_LIVED_IN = frozenset("""home house flat apartment residence villa cottage dacha maison appartement domicile
    wohnung casa дом квартира дача будинок""".split())
_SEEN_AT, _SITED_AT, _SAME_SITE = "seen-at", "sited-at", "same-site-as"
#: What stands somewhere and may be a home by itself.
_SITES = ("place", "structure")
#: What a picture shows of a thing: one tied so to something kept back stays too. A proof names who
#: is seen in it.
_SHOWS = ("appears-in", "located-at", "depicts", link_engine.MENTIONS)
#: Files that are a picture.
PICTURES = ("media", "capture", "proof")

#: What is written like a number of somebody's, whoever they are.
_LIKE_ONE = re.compile(
    r"(?<![\w.])(?:\+\d|00[1-9])(?:[\s().\-/]*\d){7,14}(?!\d)"  # +33 6 12 34 56 78
    r"|(?<![\w.\-/])0[1-9](?:[\s.\-]?\d{2}){4}(?!\d)"  # 06 12 34 56 78
    r"|(?<![\w.\-/])\(?0\d{2,4}\)?[\s\-]\d{3,4}[\s\-]?\d{3,4}(?!\d)"  # 020 7946 0958
    r"|(?<![\w.+-])[\w.+-]+@[\w-]+\.[\w.-]*\w"  # an e-mail address
    r"|(?<!\w)[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?!\w)"  # a bank account's IBAN
)
#: Written with digits, and nobody's number: the address of a page, a day.
_NOT_ONE = re.compile(r"https?://\S+|www\.\S+|(?<![\d./\-])(?:\d{4}[./\-]\d{1,2}[./\-]\d{1,2}|\d{1,2}[./\-]\d{1,2}[./\-]\d{4})(?![./\-]?\d)",
                      re.IGNORECASE)
_HANDLE = re.compile(r"[@/]([^\s/@?#,;:)\"']{2,})")
_BARE_HANDLE = re.compile(r"[\w.\-]*[\d_][\w.\-]*")
#: The most pieces a number is written in, a phone's digits one by one, and its most characters.
_PIECES = 16
_LONGEST = 40
#: The digits two writings of one phone share, with its country's code or without.
_TAIL = 7
#: The letters of a Russian plate, which are those a Latin one has too.
_ALIKE = str.maketrans("авекмнорстух", "abekmhopctyx")

#: Pieces of a name that name nobody: an article, a title, a rank, a number after it.
_NOBODY = frozenset("""the of and mr mrs ms dr sir jr sr ii iii al el la le de di da du des der dos las los abu ibn umm
    gen col maj lt sgt cpl adm""".split())
#: Those that do when they come first: "van Dyke" is no van, Ben Carter is a Ben.
_JOINING = frozenset({"van", "von", "den", "ben", "bin", "del"})
#: Somebody nobody could name yet, or whose name was kept back in the file they came from.
_UNNAMED = re.compile(r"(?:unknown|unidentified|unnamed|somebody|someone|name unknown|witness \d+)\b", re.IGNORECASE)

#: Letters another keyboard writes without their stroke, which no decomposition gives.
_SPELT = str.maketrans({"ł": "l", "ø": "o", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i", "ħ": "h"})
#: Scripts that write no space between words: Thai, Lao, Burmese, Khmer, Japanese, Chinese.
_UNSPACED = re.compile("[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")

#: A position's two numbers, either in degrees and minutes or with decimals, and what may stand
#: between them: "48.12, 11.54", "lat=48.12&lon=11.54", "!3d48.12!4d11.54".
_ANGLE = re.compile(
    r"(?:(?<![\d.,])(\d{1,3})\s*[°˚o]\s*(\d{1,2}(?:[.,]\d+)?)\s*(?:['′’‘]\s*(?:(\d{1,2}(?:[.,]\d+)?)\s*(?:[\"”“]|['′’‘]{2})?)?)?"
    r"|(?<![\d.])(\d{1,3}[.,]\d{2,}))(?:\s*[°˚]?\s*[NSEW](?!\w))?"
)
_BETWEEN = re.compile(r"(?:\D|!4d){1,24}")
_GRID = re.compile(r"(?<!\w)\d{1,2}\s?[C-X]\s?[A-Z]{2}\s?\d{2,5}\s?\d{2,5}(?!\w)", re.IGNORECASE)

Point = tuple[float, float]


def point_of(attrs: Mapping[str, Any]) -> Point | None:
    lat, lon = attrs.get("lat"), attrs.get("lon")
    return (float(lat), float(lon)) if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) else None


def metres(one: Point, two: Point) -> float:
    lat1, lat2 = math.radians(one[0]), math.radians(two[0])
    half = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(math.radians(two[1] - one[1]) / 2) ** 2
    return 12_742_000 * math.asin(min(1.0, math.sqrt(half)))


def handle_of(label: str) -> str:
    """An account's handle, however its card is named: "@merrow", "merrow", "https://t.me/merrow"."""
    value = str(label).strip().casefold()
    if "/" in value:
        value = re.sub(r"[?#].*", "", value).rstrip("/").rsplit("/", 1)[-1]
    return value.lstrip("@").strip()


# -- a text as it is compared ------------------------------------------------------------


class _Word(NamedTuple):
    said: str
    start: int
    end: int
    #: Whether it begins with a small letter, in a script that has capitals.
    small: bool


class _Text(NamedTuple):
    plain: str
    #: Where each character of `plain` stands in the text as written.
    at: tuple[int, ...]
    words: tuple[_Word, ...]


@lru_cache(maxsize=4096)
def _plain(char: str) -> str:
    """One character as it is compared: a digit by its value, a full-width letter as the plain one."""
    if unicodedata.category(char) == "Cf":
        return ""
    if char == "٫":
        return "."
    value = unicodedata.decimal(char, None)
    return str(value) if value is not None else unicodedata.normalize("NFKC", char)


@lru_cache(maxsize=4096)
def _letter(char: str) -> str | None:
    """One character as a word holds it, empty for an accent, None where a word ends."""
    out = ""
    for one in unicodedata.normalize("NFKD", char):
        if unicodedata.category(one)[0] != "M":
            if not one.isalnum():
                return None
            out += one
    return out.casefold().translate(_SPELT)


def _small(char: str) -> bool:
    return char.islower() and not "\u10d0" <= char <= "\u10ff"  # Georgian is written without capitals


def _words(plain: str) -> Iterator[_Word]:
    said, start = "", 0
    for at, char in enumerate(f"{plain} "):
        letter, alone = _letter(char), bool(_UNSPACED.match(char))
        if letter is None or (alone and letter):
            if said:
                yield _Word(said, start, at, _small(plain[start]))
                said = ""
            if letter:
                yield _Word(letter, at, at + 1, False)
        elif letter or said:
            start = start if said else at
            said += letter


@lru_cache(maxsize=1024)
def _read(text: str) -> _Text:
    if text.isascii():
        return _Text(text, (), tuple(_words(text)))
    plain, at = [], []
    for place, char in enumerate(text):
        for one in _plain(char):
            plain.append(one)
            at.append(place)
    joined = "".join(plain)
    return _Text(joined, tuple(at), tuple(_words(joined)))


def words_of(text: Any) -> list[str]:
    """The words of a text as they are compared."""
    return [word.said for word in _read(str(text or "")).words]


# -- what is looked for ------------------------------------------------------------------


@dataclass
class Traces:
    """What gives somebody away, and where a text holds it."""

    #: Whether anything written like a number of somebody's counts, known here or not.
    numbers: bool = False
    #: Runs of words by their first, each with whether it counts only when it begins with a capital.
    _said: dict[str, list[tuple[tuple[str, ...], bool]]] = field(default_factory=dict)
    _plates: set[str] = field(default_factory=set)
    _tails: set[str] = field(default_factory=set)
    _handles: set[str] = field(default_factory=set)
    _points: list[Point] = field(default_factory=list)

    # -- filling it

    def _run(self, words: Iterable[str], capital: bool = False) -> None:
        run = tuple(words)
        held = self._said.setdefault(run[0], [])
        if (run, capital) not in held:
            held.append((run, capital))

    def _alone(self, word: _Word) -> None:
        """One word by itself: a name, unless it is a single letter or a number."""
        size = word.end - word.start
        if size > 1 and any(char.isalpha() for char in word.said):
            self._run([word.said], capital=size < 4)

    def name(self, label: Any, *, parts: bool = True, but: Collection[str] = ()) -> None:
        """Somebody's name, either way round, and each part of it. `but` is the words that are
        somebody else's too."""
        text = str(label or "").strip()
        words = _read(text).words
        if len(words) == 1:
            self._alone(words[0])
        elif sum(len(word.said) for word in words) > 2 or (words and not text.isascii()):
            said = [word.said for word in words]
            self._run(said)
            self._run([*said[-1:], *said[:-1]])
        if parts and len(words) > 1 and not _UNNAMED.match(text):
            for at, word in enumerate(words):
                if word.said not in _NOBODY and (at == 0 or word.said not in _JOINING) and word.said not in but:
                    self._alone(word)

    def called(self, names: Iterable[Any], **how: Any) -> None:
        for name in names:
            for one in re.split(r"[;,\n]", str(name or "")):
                self.name(one, **how)

    def site(self, row: Mapping[str, Any]) -> None:
        """A home: its names, of an address the part with a number and its street, and its point."""
        attrs = row.get("attrs") or {}
        for name in (row["label"], attrs.get("aliases"), attrs.get("address")):
            for one in re.split(r"[;\n]", str(name or "")):
                self._phrase(one)
                for at, piece in enumerate(one.split(",")):
                    words = words_of(piece)
                    if any(word.isdecimal() for word in words) and len(words) > 1:
                        self._phrase(piece)
                        self._phrase(max((run.strip() for run in re.split(r"\b\w*\d\w*\b", _read(piece).plain)), key=len), least=2)
                    elif at == 0:
                        self._phrase(piece, least=2)
        if at_ := point_of(attrs):
            self._points.append(at_)

    def _phrase(self, text: str, least: int = 1) -> None:
        words = words_of(text)
        if len(words) >= least and len(" ".join(words)) > 3 and not (len(words) == 1 and words[0] in _LIVED_IN):
            self._run(words)

    def number(self, type_: str, row: Mapping[str, Any]) -> None:
        """What one card of the case is told by: a phone's digits, a handle, a plate."""
        attrs = row.get("attrs") or {}
        if type_ == "phone":
            digits = re.sub(r"\D", "", _read(str(row["label"])).plain)
            if len(digits) >= _TAIL:
                self._tails.add(digits[-_TAIL:])
            elif len(digits) > 3:
                self._plates.add(digits)
        elif type_ == "account":
            self._handles |= {handle for value in (row["label"], attrs.get("url") or "") if len(handle := handle_of(value)) > 1}
        else:
            for value in [row["label"]] if type_ == "ip" else [attrs.get(key) for key in NUMBERS.get(type_, ())]:
                joined = "".join(words_of(value)).translate(_ALIKE)
                if len(joined) > 2:
                    self._plates.add(joined)

    # -- asking it

    def tells(self, words: Any) -> bool:
        """Whether a text holds any of it."""
        text = str(words or "")
        return bool(text) and next(self._found(_read(text)), None) is not None

    def covered(self, words: Any) -> str:
        """The text with each of them covered, two in a row once."""
        text = str(words or "")
        read = _read(text)
        out, done = "", 0
        for start, end in sorted((read.at[start], read.at[end - 1] + 1) if read.at else (start, end) for start, end in self._found(read)):
            if end <= done:
                continue
            if start < done or (done and not re.sub(r"[\s.'’\-]+", "", text[done:start])):
                done = end
                continue
            out, done = f"{out}{text[done:start]}{HIDDEN}", end
        return out + text[done:]

    def _found(self, read: _Text) -> Iterator[tuple[int, int]]:
        yield from self._named(read)
        yield from self._numbered(read)
        if self._points:
            for point, start, end in _positions(read.plain):
                # north or south is a letter as often as a sign, and some write the longitude first
                if any(metres((abs(held[0]), abs(held[1])), one) <= _WRITTEN_M for held in self._points
                       for one in (point, (point[1], point[0])) if one[0] <= 90):
                    yield start, end

    def _named(self, read: _Text) -> Iterator[tuple[int, int]]:
        words = read.words
        for at, word in enumerate(words) if self._said else ():
            for run, capital in self._said.get(word.said, ()):
                if not (capital and word.small) and run == tuple(one.said for one in words[at:at + len(run)]):
                    yield word.start, words[at + len(run) - 1].end

    def _numbered(self, read: _Text) -> Iterator[tuple[int, int]]:
        if self.numbers:
            for found in _LIKE_ONE.finditer(_NOT_ONE.sub(lambda skip: " " * len(skip[0]), read.plain)):
                yield found.span()
        if self._handles:
            for found in _HANDLE.finditer(read.plain):
                handle = found[1].rstrip(".!")
                if handle.casefold() in self._handles:
                    yield found.start(1), found.start(1) + len(handle)
            for found in _BARE_HANDLE.finditer(read.plain):
                if found[0].casefold() in self._handles:
                    yield found.span()
        if not self._plates and not self._tails:
            return
        for at in range(len(read.words)):
            joined = ""
            for piece in read.words[at:at + _PIECES]:
                joined += piece.said.translate(_ALIKE)
                if len(joined) > _LONGEST:
                    break
                if joined in self._plates or (joined.isdecimal() and len(joined) >= _TAIL and joined[-_TAIL:] in self._tails):
                    yield read.words[at].start, piece.end


def _positions(plain: str) -> Iterator[tuple[Point, int, int]]:
    """Every position a text writes, without its sign, and where."""
    before: tuple[float, int, int] | None = None
    for found in _ANGLE.finditer(plain):
        degrees, minutes, seconds, whole = (float(one.replace(",", ".")) if one else 0.0 for one in found.groups())
        value = whole or degrees + minutes / 60 + seconds / 3600
        if before and _BETWEEN.fullmatch(plain, before[2], found.start()):
            yield (before[0], value), before[1], found.end()
        before = value, found.start(), found.end()
    for found in _GRID.finditer(plain):
        if at := coords.parse_mgrs(found[0]):
            yield (abs(at[0]), abs(at[1])), *found.span()


# -- what the case holds of it -----------------------------------------------------------


def _rows(case: Case, *types: str) -> list[dict[str, Any]]:
    return case.entities_by_ids([ident for type_ in types for ident, _ in case.labels_of_type(type_)])


def later_names(case: Case, ids: Iterable[str]) -> dict[str, list[str]]:
    """The names a dated statement gives each of these."""
    reader, asked = wallscene.Reader(case), list(ids)
    reader.level(asked, [])
    return {ident: [str(said.attrs.get("value") or "") for said in reader.stated(ident) if said.states == "named" and said.about[:1] == [ident]]
            for ident in asked}


def names_of(row: Mapping[str, Any], later: Mapping[str, list[str]]) -> list[Any]:
    """Every name the case holds for somebody."""
    return [row["label"], (row.get("attrs") or {}).get("aliases"), *later.get(row["id"], ())]


def everybody(case: Case, out: Traces, shown: Collection[str] = ()) -> None:
    """Everybody of the case by all their names, and the accounts, phones and e-mails that say who
    somebody is. An account is often called after its person, so one that is `shown` counts by each
    part of its name; the others, by the whole of it."""
    people = _rows(case, "person")
    later = later_names(case, [row["id"] for row in people])
    for row in people:
        out.called(names_of(row, later))
    out.numbers = True
    for row in _rows(case, "account", "phone", "email"):
        out.number(row["type"], row)
        if row["type"] == "account":
            out.name(handle_of(str(row["label"])), parts=False)
        out.name(row["label"], parts=row["type"] == "account" and row["id"] in shown)


def numbers(case: Case, out: Traces) -> set[str]:
    """Every number of the case, on the wall or not. Answers the things that carry one."""
    out.numbers = True
    rows = _rows(case, "phone", "ip", "account", *NUMBERS)
    for row in rows:
        out.number(row["type"], row)
    return {row["id"] for row in rows if any((row.get("attrs") or {}).get(key) for key in NUMBERS.get(row["type"], ()))}


@dataclass
class Homes:
    """Where people live, whoever they are."""

    #: The places, with every other card of the same spot and what stands there.
    places: set[str] = field(default_factory=set)
    #: The ties and statements saying who lives where.
    ties: set[str] = field(default_factory=set)
    #: The bases others have where somebody lives too: they stay, without that.
    shared: set[str] = field(default_factory=set)


def lived_in(case: Case, out: Traces) -> Homes:
    """The places somebody lives. Of a person said to be based somewhere, with no word on whether
    they live or work there, it is taken that they live there."""
    sites = {row["id"]: row for row in _rows(case, *_SITES)}
    reader = wallscene.Reader(case)
    ties = reader.level(sites, [link_engine.BASED_AT, _SITED_AT, _SAME_SITE])
    based = [(link["id"], link["from"], link["to"], link.get("nature")) for link in ties if link["type"] == link_engine.BASED_AT]
    based += [(said.entity["id"], said.about[0], said.at[0], said.attrs.get("value")) for said in reader.said.values()
              if said.states == link_engine.BASED_AT and said.about and said.at]
    kinds = {row["id"]: row["type"] for row in case.entities_by_ids([who for _, who, _, _ in based])}
    # a car kept somewhere says nothing of whose place it is
    barracks = {place for _, who, place, _ in based if kinds.get(who) == "organization"}
    held = Homes()
    held.places = {ident for ident, row in sites.items()
                   if not _LIVED_IN.isdisjoint(words_of((row.get("attrs") or {}).get("kind")))}
    stands = [(link["from"], link["to"]) for link in ties if link["type"] == _SITED_AT]
    # the ground a house stands on is where that house is
    held.places |= {place for what, place in stands if what in held.places and place not in barracks}
    for tie, who, place, word in based:
        if word == HOME or (kinds.get(who) == "person" and word not in ELSEWHERE):
            held.ties.add(tie)
            # with no word on it, a base others share is theirs too, and only the person's tie to it stays
            (held.places if word == HOME or place not in barracks else held.shared).add(place)
    held.places &= set(sites)
    _same_spot(sites, ties, held.places)
    held.shared -= held.places
    held.places |= {what for what, place in stands if place in held.places}
    for row in case.entities_by_ids(list(held.places)):
        out.site(row)
    return held


def _same_spot(sites: Mapping[str, Mapping[str, Any]], ties: Iterable[Mapping[str, Any]], places: set[str]) -> None:
    """Add every other card of the same address."""
    twins: dict[str, set[str]] = defaultdict(set)
    for link in ties:
        if link["type"] == _SAME_SITE:
            twins[link["from"]].add(link["to"])
            twins[link["to"]].add(link["from"])
    points = {ident: at for ident, row in sites.items() if (at := point_of(row.get("attrs") or {}))}
    cells: dict[tuple[int, int], list[str]] = defaultdict(list)
    for ident, (lat, lon) in points.items():
        cells[(int(lat * 100), int(lon * 100))].append(ident)
    for ident in list(places):
        places |= twins.get(ident, set()) & set(sites)
        if at := points.get(ident):
            places |= {other for lat in (-1, 0, 1) for lon in (-1, 0, 1)
                       for other in cells.get((int(at[0] * 100) + lat, int(at[1] * 100) + lon), ()) if metres(at, points[other]) <= NEAR_M}


def pictures_of(case: Case, things: Collection[str], said: Collection[str] = ()) -> set[str]:
    """The files that would show one of these things: tied to it, naming it, cited by a sighting of
    it or by one of the statements `said`, and whatever was cut from such a file or into it."""
    if not things:
        return set()
    held: set[str] = set()
    for link in case.links_touching(list(things), types=list(_SHOWS)):
        held |= {link["from"], link["to"]}
    reader = wallscene.Reader(case)
    reader.level(things, [])
    seen = [ident for ident, one in reader.said.items() if one.states == _SEEN_AT or ident in said]
    held |= {link["to"] for link in case.links_touching(seen, types=[link_engine.CITES]) if link["from"] in seen} if seen else set()
    held = {row["id"] for row in case.entities_by_ids(list(held - set(things))) if row["type"] in PICTURES}
    return held | _cut(case, held, "from", "to") | _cut(case, held, "to", "from")


def _cut(case: Case, files: set[str], near: str, far: str) -> set[str]:
    """What these files were cut from, or what was cut from them, one end to the other."""
    seen, frontier = set(files), set(files)
    while frontier:
        links = case.links_touching(list(frontier), types=[link_engine.DERIVED_FROM])
        frontier = {link[far] for link in links if link[near] in frontier} - seen
        seen |= frontier
    return seen


def faces(case: Case, ids: Collection[str], files: Collection[str]) -> set[str]:
    """Those of these cards whose picture is one of these files, or the card of one."""
    return {ident for ident in ids if ident in files} | {
        image["entity_id"] for image in case.entity_images_touching(list(ids)) if image["primary"] and image["media_id"] in files}


def hide(case: Case, words: Iterable[str], cards: Collection[str], *, names: bool, homes: bool) -> dict[str, Any]:
    """What a picture of a wall may say: each of its words with what is hidden covered, and what
    of its cards and ties is not to be drawn."""
    out, held, photos = Traces(), Homes(), set[str]()
    if names:
        everybody(case, out, cards)
    if homes:
        held = lived_in(case, out)
        photos = faces(case, cards, pictures_of(case, held.places, held.ties))
    on = set(cards)
    return {"words": [out.covered(one) for one in words], "places": sorted(held.places & on), "ties": sorted(held.ties),
            "shared": sorted(held.shared & on), "photos": sorted(photos)}
