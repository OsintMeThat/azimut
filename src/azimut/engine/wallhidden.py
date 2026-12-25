"""What gives somebody away in words and pictures: their names, their numbers, where they live.

Two ways out of a case ask here, so that what one keeps back the other never lets out. A wall sent
as a file (`wallexchange_keep`) leaves out whole whatever holds one, and a picture of a wall
(`POST walls/hide`) covers it where it stands, which is why :class:`Traces` answers both whether a
text tells and where.

**A text is compared as it reads, not as it was typed**: no accent, no case, a digit of any script
by its value, nothing for a character with no width, what an address escapes (`%2C`) by what it
says. A script that writes no space between words is read a character at a time, so a name is found
inside a line of it. A word made of several is read by its parts too: "#IvoMarn", "IMO9321483".

**A name of two or three letters is an ordinary word too**, so it counts only with its capital, and
as it stands in a script that has none.

What no text comparison finds is a name spelled another way or with another ending, or one written
in a photo's pixels.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from functools import lru_cache
from itertools import pairwise
from typing import TYPE_CHECKING, Any, NamedTuple

from . import coords, wallscene
from . import links as link_engine
from .cellread import read_day

if TYPE_CHECKING:
    from ..workspace import Case

#: What stands where something was covered.
HIDDEN = "•••"

#: Cards that are such a number themselves.
NUMBERED = ("phone", "email", "account", "ip")
#: Fields that name one object among all.
NUMBERS = {"vehicle": ("plate",), "vessel": ("imo", "mmsi"), "aircraft": ("registration", "icao24")}
#: What bears a name of several words that a handle may be one of: "@vescar" is no secret where
#: Radko Vescar is named.
_BORNE = ("person", "organization", "place", "structure", "event", "vehicle", "vessel", "aircraft", "equipment-type")
#: After so many years with no date of death, somebody born then is taken to be dead.
LIVING_YEARS = 110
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
    r"(?:(?<![\d.])\+\d|(?<![\w.])00[1-9])(?:[\s().\-/]*\d){7,14}(?!\d)"  # +33 6 12 34 56 78
    r"|(?:(?<![\w.\-/])|(?<!\w)(?i:t[eé]l|phone|mob(?:ile)?|gsm|whatsapp|тел))0[1-9](?:[\s.\-]?\d{2}){4}(?!\d)"  # 06 12 34 56 78, tel0612345678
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

#: What an address escapes: "48.12%2C11.45", "Ivo%20Marn".
_ESCAPED = re.compile(r"(?:%[0-9A-Fa-f]{2})+")
#: What opens a name of two capitals: MacDonald is no Donald.
_OPENS = frozenset({"mc", "mac", "de", "di", "da", "du", "la", "le", "fitz"})
#: The fewest letters a whole name has to be found written as one word: "ivomarn".
_JOINED = 7

#: A position's two numbers, either in degrees and minutes or with decimals, and what may stand
#: between them: "48.12, 11.54", "lat=48.12&lon=11.54", "!3d48.12!4d11.54".
_ANGLES = tuple(re.compile(one, re.IGNORECASE) for one in (
    r"(?:(?<![\d.,])(\d{1,3})\s*(?:[°˚o]|deg\.?)\s*(\d{1,2}(?:[.,]\d+)?)\s*(?:['′’‘]\s*(?:(\d{1,2}(?:[.,]\d+)?)\s*(?:[\"”“]|['′’‘]{2})?)?)?"
    r"|(?<![\d.])(\d{1,3}[.,]\d{2,}))(?:\s*[°˚]?\s*[NSEW](?!\w))?",
    # with nothing but spaces, and the letter that says it is one, after or before: "48 07 24.4 N"
    r"(?<![\d.,])(\d{1,3})\s+(\d{1,2}(?:[.,]\d+)?)(?:\s+(\d{1,2}(?:[.,]\d+)?))?()\s*[NSEW](?!\w)",
    r"(?<!\w)[NSEW]\s*(\d{1,3})\s+(\d{1,2}(?:[.,]\d+)?)(?:\s+(\d{1,2}(?:[.,]\d+)?))?()(?![\d.,]*\d)",
    # and all in one: "480724N"
    r"(?<![\d.,])(\d{2,3})(\d{2})(\d{2}(?:[.,]\d+)?)()\s*[NSEW](?!\w)",
))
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
    #: From where to where each character of `plain` stands in the text as written.
    at: tuple[tuple[int, int], ...]
    words: tuple[_Word, ...]
    #: The same words, each made of several cut into them: "IvoMarn", "IMO9321483".
    pieces: tuple[_Word, ...]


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


def _pieces(plain: str, words: Iterable[_Word]) -> Iterator[_Word]:
    for word in words:
        cuts = [word.start]
        for at in range(word.start + 1, word.end):
            one, two = plain[at - 1], plain[at]
            if (one.isdecimal() != two.isdecimal() and one.isalnum() and two.isalnum()) or (two.isupper() and (
                    (one.islower() and plain[cuts[-1]:at].casefold() not in _OPENS)
                    or (one.isupper() and at + 1 < word.end and plain[at + 1].islower()))):
                cuts.append(at)
        if len(cuts) == 1:
            yield word
            continue
        for start, end in pairwise([*cuts, word.end]):
            yield _Word("".join(_letter(char) or "" for char in plain[start:end]), start, end, _small(plain[start]))


def _unescaped(text: str) -> list[tuple[str, int, int]]:
    """Each character of a text with where it stands, what an address escapes said plainly. An
    address held in another is escaped twice."""
    chars = [(char, at, at + 1) for at, char in enumerate(text)]
    for _ in range(3):
        said, out, done = "".join(char for char, _, _ in chars), [], 0
        for found in _ESCAPED.finditer(said):
            held = bytes.fromhex(found[0].replace("%", ""))
            try:
                codec, plain = "utf-8", held.decode("utf-8")
            except UnicodeDecodeError:
                codec, plain = "latin-1", held.decode("latin-1")
            out += chars[done:found.start()]
            at = found.start()
            for char in plain:
                after = at + 3 * len(char.encode(codec))
                out.append((char, chars[at][1], chars[after - 1][2]))
                at = after
            done = found.end()
        if not done:
            break
        chars = out + chars[done:]
    return chars


@lru_cache(maxsize=1024)
def _read(text: str) -> _Text:
    joined = text
    at: tuple[tuple[int, int], ...] = ()
    if not text.isascii() or _ESCAPED.search(text):
        plain = [(one, start, end) for char, start, end in _unescaped(text) for one in _plain(char)]
        joined, at = "".join(one for one, _, _ in plain), tuple((start, end) for _, start, end in plain)
    words = tuple(_words(joined))
    return _Text(joined, at, words, tuple(_pieces(joined, words)))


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
    _days: set[date] = field(default_factory=set)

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
            for run in (said, [*said[-1:], *said[:-1]]):
                self._run(run)
                if len(joined := "".join(run)) >= _JOINED:
                    self._run([joined])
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

    def number(self, type_: str, row: Mapping[str, Any], borne: Collection[str] = ()) -> None:
        """What one card of the case is told by: a phone's digits, a handle with its @ or without, a
        plate. `borne` is the words of the names others bear, which tell nothing by themselves."""
        attrs = row.get("attrs") or {}
        if type_ in ("phone", "email") and not set(words_of(row["label"])) <= set(borne):
            self.name(row["label"], parts=False)
        if type_ == "phone":
            digits = re.sub(r"\D", "", _read(str(row["label"])).plain)
            if len(digits) >= _TAIL:
                self._tails.add(digits[-_TAIL:])
            elif len(digits) > 3:
                self._plates.add(digits)
        elif type_ == "account":
            for handle in {handle_of(value) for value in (row["label"], attrs.get("url") or "")}:
                if len(handle) > 1:
                    self._handles.add(handle)
                    if not set(words_of(handle)) <= set(borne):
                        self.name(handle, parts=False)
        elif type_ != "email":
            for value in [row["label"]] if type_ == "ip" else [attrs.get(key) for key in NUMBERS.get(type_, ())]:
                joined = "".join(words_of(value)).translate(_ALIKE)
                if len(joined) > 2:
                    self._plates.add(joined)

    def day(self, when: tuple[str, str]) -> None:
        """A day somebody was born on, however it is written. All a month or a year long, it is a
        word like another."""
        if when[0] != when[1]:
            return
        day = date.fromisoformat(when[0])
        self._days.add(day)
        year, months, days = f"{day.year:04d}", {f"{day.month:02d}", str(day.month)}, {f"{day.day:02d}", str(day.day)}
        for month in months:
            for one in days:
                self._plates |= {f"{year}{month}{one}", f"{one}{month}{year}", f"{month}{one}{year}"}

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
        for start, end in sorted((read.at[start][0], read.at[end - 1][1]) if read.at else (start, end) for start, end in self._found(read)):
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
        yield from self._dated(read)
        if self._points:
            for point, start, end in _positions(read.plain):
                # north or south is a letter as often as a sign, and some write the longitude first
                if any(metres((abs(held[0]), abs(held[1])), one) <= _WRITTEN_M for held in self._points
                       for one in (point, (point[1], point[0])) if one[0] <= 90):
                    yield start, end

    def _named(self, read: _Text) -> Iterator[tuple[int, int]]:
        for words in (read.words, read.pieces) if self._said else ():
            for at, word in enumerate(words):
                for run, capital in self._said.get(word.said, ()):
                    # a short name is a whole word: "Li" is not in "LiFePO4"
                    if capital and (word.small or words is not read.words):
                        continue
                    if run == tuple(one.said for one in words[at:at + len(run)]):
                        yield word.start, words[at + len(run) - 1].end

    def _dated(self, read: _Text) -> Iterator[tuple[int, int]]:
        """A day in words: "8 July 2019", "July 8th, 2019". In digits it is a number like another."""
        years = {str(day.year) for day in self._days}
        for at, word in enumerate(read.words) if years else ():
            if word.said not in years:
                continue
            for size in range(3, 7):
                for start in range(max(0, at - size + 1), at + 1):
                    held = read.words[start:start + size]
                    if len(held) == size and (found := read_day(read.plain[held[0].start:held[-1].end])) and found.precision == "day" and found.day in self._days:
                        yield held[0].start, held[-1].end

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
        for at in range(len(read.pieces)):
            joined = ""
            for piece in read.pieces[at:at + _PIECES]:
                joined += piece.said.translate(_ALIKE)
                if len(joined) > _LONGEST:
                    break
                if joined in self._plates or (joined.isdecimal() and len(joined) >= _TAIL and joined[-_TAIL:] in self._tails):
                    yield read.pieces[at].start, piece.end


def _positions(plain: str) -> Iterator[tuple[Point, int, int]]:
    """Every position a text writes, without its sign, and where."""
    for angle in _ANGLES:
        before: tuple[float, int, int] | None = None
        for found in angle.finditer(plain):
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
    """Everybody of the case by all their names, and the numbers that say who somebody is. An
    account is often called after its person, so one that is `shown` counts by each part of its
    name; the others, by the whole of it."""
    people = _rows(case, "person")
    later = later_names(case, [row["id"] for row in people])
    for row in people:
        out.called(names_of(row, later))
    numbers(case, out)
    for row in case.entities_by_ids(list(shown)):
        if row["type"] == "account":
            out.name(row["label"])


def numbers(case: Case, out: Traces) -> set[str]:
    """Every number of the case, on the wall or not. Answers the things that are one or carry one."""
    out.numbers = True
    rows = _rows(case, *NUMBERED, *NUMBERS)
    borne: set[str] = set()
    for type_ in _BORNE if rows else ():
        for _, label in case.labels_of_type(type_):
            if len(words := words_of(label)) > 1:
                borne.update(words)
    for row in rows:
        out.number(row["type"], row, borne)
    return {row["id"] for row in rows if row["type"] in NUMBERED or any((row.get("attrs") or {}).get(key) for key in NUMBERS[row["type"]])}


def tellers(case: Case) -> list[str]:
    """Everybody a claim of the case cites, whatever it says and whoever kept it."""
    people = [ident for ident, _ in case.labels_of_type("person")]
    cited = {link["to"] for link in case.links_touching(people, types=[link_engine.CITES])} if people else set()
    return [ident for ident in people if ident in cited]


def living(attrs: Mapping[str, Any], born: Any) -> bool:
    """Whether somebody may still be alive, as far as the case says. `born` is when, if it is known."""
    if attrs.get("died"):
        return False
    year = re.match(r"\d{4}", str(born or ""))
    return year is None or datetime.now(timezone.utc).year - int(year[0]) < LIVING_YEARS


#: A day, or all of a month or a year: its first day and its last.
Span = tuple[str, str]


def opens(raw: Any) -> Span | None:
    """What a stated date begins on, as closely as it says."""
    when = wallscene.when_of(str(raw or "").partition("/")[0], moment=True)
    return (when["start"], when["end"]) if when and when["start"] and when["end"] else None


def births(case: Case, out: Traces, shown: Mapping[str, Any]) -> dict[str, list[Span]]:
    """When each of the living was born: the date they have, and the day a statement of the wall
    says somebody became their parent."""
    people = {row["id"]: row.get("attrs") or {} for row in _rows(case, "person")}
    said = [(ident, attrs.get("born")) for ident, attrs in people.items()]
    said += [(one["joins"], one["when"]["raw"]) for one in (*shown["statements"], *shown["beyond"]["statements"])
             if one["states"] == link_engine.PARENT_OF and one["joins"] and one["when"]]
    held: dict[str, list[Span]] = defaultdict(list)
    for ident, raw in said:
        if ident in people and (when := opens(raw)) and living(people[ident], raw):
            held[ident].append(when)
            out.day(when)
    return held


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


def titled(cards: Iterable[Mapping[str, Any]], tells: Callable[[Any], bool]) -> set[str]:
    """The files among these cards whose own title says what they show, tied to it or not."""
    return {card["id"] for card in cards if card["type"] in PICTURES and tells(card["label"])}


def hide(case: Case, words: Iterable[str], cards: Collection[str], *, names: bool, homes: bool) -> dict[str, Any]:
    """What a picture of a wall may say: each of its words with what is hidden covered, and what
    of its cards and ties is not to be drawn."""
    out, held, photos = Traces(), Homes(), set[str]()
    if homes:
        held = lived_in(case, out)
        photos = faces(case, cards, pictures_of(case, held.places, held.ties) | titled(case.entities_by_ids(list(cards)), out.tells))
    if names:  # last: a photo named after somebody is shown, or blurred, by the switch on faces
        everybody(case, out, cards)
    on = set(cards)
    return {"words": [out.covered(one) for one in words], "places": sorted(held.places & on), "ties": sorted(held.ties),
            "shared": sorted(held.shared & on), "photos": sorted(photos)}
