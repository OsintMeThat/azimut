"""What a wall sent to somebody keeps back, and what would give it away.

A file that has left cannot be called back. So the numbers that single somebody out (phones,
plates, accounts), the places people live and the names of those who told something stay in the
case unless the sender lets them out, each by its own switch, in every format: this is asked
before a parcel is filled, and a format only ever writes a parcel.

**A thing kept back takes its traces with it.** A quote holding the phone's number, a note naming
the street, a source titled after the account or the photo of the car would say what the card no
longer does. Each such words or picture is left out whole, never blanked in the middle, and
counted. What is looked for is every phone, plate, account and home of the case, since a quote on
the wall may name one that is not on it, and anything written like a phone number, an e-mail
address or a bank account, known here or not.

**A witness is numbered**, "Witness 1", so that a reader still counts how many people a statement
rests on. Somebody with a card of their own keeps it: what stays is that they are who told it, in
the words of what cites them. Of anybody else, the name is looked for everywhere.

It errs towards keeping: a person said to be based somewhere, with no word on whether they live or
work there, counts as at home.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from . import echelon, wallscene
from . import links as link_engine

if TYPE_CHECKING:
    from ..workspace import Case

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
_LIVED_IN = frozenset({"home", "house", "flat", "apartment", "residence"})
_SEEN_AT, _SITED_AT, _SAME_SITE = "seen-at", "sited-at", "same-site-as"
#: What a picture shows of a thing: a photo card tied so to something kept back stays too.
_SHOWS = ("appears-in", "located-at", "depicts")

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
#: Pieces of a name that name nobody.
_PARTICLES = frozenset({"van", "von", "der", "den", "del", "dos", "las", "los", "bin", "ben", "abu", "mrs", "the"})
_HANDLE = re.compile(r"(?:@|/)([^\s/@?#,;:)\"']{2,})")
_POINT = re.compile(r"(-?\d{1,2}\.\d{2,})\s*[°NS]*\s*[,;/ ]\s*(-?\d{1,3}\.\d{2,})")
_TOKEN = re.compile(r"[0-9a-z]+")
#: The most pieces a number is written in: "00 33 6 12 34 56 78" is seven.
_PIECES = 9
#: The digits two writings of one phone share, with its country's code or without.
_TAIL = 7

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


@dataclass(frozen=True)
class Keep:
    """What the sender keeps back."""

    sources: bool = False
    witnesses: bool = True
    notes: bool = True
    births: bool = True
    identifiers: bool = True
    homes: bool = True


@dataclass
class Withheld:
    """What stays in the case, and how it is recognised in what leaves."""

    #: The cards left out whole.
    cards: set[str] = field(default_factory=set)
    #: The cards whose picture shows it, though the card itself leaves.
    unpictured: set[str] = field(default_factory=set)
    #: Whether numbers are kept back at all, so a field holding one is dropped.
    numbers: bool = False
    #: The ties and statements saying where somebody lives, by id.
    ties: set[str] = field(default_factory=set)
    #: The people cited as a source, by what each is called instead.
    witnesses: dict[str, str] = field(default_factory=dict)
    #: What was kept back, by the words it is said in: fed as the parcel is filled.
    left: Counter[str] = field(default_factory=Counter)
    _plates: set[str] = field(default_factory=set)
    _tails: set[str] = field(default_factory=set)
    _handles: set[str] = field(default_factory=set)
    _phrases: list[str] = field(default_factory=list)
    _points: list[Point] = field(default_factory=list)
    #: What each witness may be called in what they told, folded, and the whole names of those the
    #: file has no card of, looked for everywhere.
    _called: dict[str, list[str]] = field(default_factory=dict)
    _absent: list[str] = field(default_factory=list)
    #: Every home of the case, on the wall or not.
    _homes: set[str] = field(default_factory=set)
    _unnamed: Counter[str] = field(default_factory=Counter)

    # -- what would give one away

    def tells(self, words: Any, cited: Iterable[str] = ()) -> bool:
        """Whether a text holds something kept back. `cited` is what the statement it belongs to
        rests on: its words may not name who told it, card or not."""
        text = str(words or "")
        names = [*self._absent, *(name for ident in cited for name in self._called.get(ident, ()))]
        return bool(text) and ((self.numbers and self._numbered(text)) or self._placed(text) or _said_in(names, text))

    def _numbered(self, text: str) -> bool:
        if _LIKE_ONE.search(_NOT_ONE.sub(" ", text)):
            return True
        low = text.casefold()
        if self._handles and any(one.rstrip(".!") in self._handles for one in _HANDLE.findall(low)):
            return True
        pieces = _TOKEN.findall(low)
        for at in range(len(pieces)):
            joined = ""
            for piece in pieces[at:at + _PIECES]:
                joined += piece
                if joined in self._plates or (joined.isdigit() and len(joined) >= _TAIL and joined[-_TAIL:] in self._tails):
                    return True
        return any(one in self._handles for one in re.findall(r"[\w.\-]*[\d_][\w.\-]*", low))

    def _placed(self, text: str) -> bool:
        if _said_in(self._phrases, text):
            return True
        if self._points:
            for lat, lon in _POINT.findall(text):
                if any(metres((float(lat), float(lon)), held) <= _WRITTEN_M for held in self._points):
                    return True
        return False

    # -- what is asked as the parcel is filled

    def words(self, value: Any, cited: Iterable[str] = ()) -> Any:
        """A text as it may leave: itself, or nothing."""
        if not self.tells(value, cited):
            return value
        self.left["words that would give one away"] += 1
        return ""

    def label(self, name: str, kind: str) -> str:
        """A name as it may leave: itself, or what kind of thing it is, numbered."""
        if not self.tells(name):
            return name
        self.left["names that would give one away"] += 1
        self._unnamed[kind] += 1
        return f"{kind} {self._unnamed[kind]}"

    def attrs(self, type_: str, given: Mapping[str, Any]) -> dict[str, Any]:
        """A form's fields as they may leave."""
        kept = dict(given)
        for key in NUMBERS.get(type_, ()) if self.numbers else ():
            if kept.pop(key, None):
                self.left["phones, plates and account numbers"] += 1
        return {key: self.words(value) if isinstance(value, str) else value for key, value in kept.items()}


def _said_in(phrases: list[str], text: str) -> bool:
    """Whether a text holds one of these, each folded already."""
    folded = f" {echelon.fold(text)} " if phrases else ""
    return any(f" {phrase} " in folded for phrase in phrases)


def withheld(case: Case, keep: Keep, shown: Mapping[str, Any]) -> Withheld:
    """What of a wall's scene stays, read once over the case."""
    out = Withheld(numbers=keep.identifiers)
    cards = shown["entities"]
    if keep.identifiers:
        _numbers(case, out)
        numbered = {ident for ident, card in cards.items() if card["type"] in NUMBERED}
        out.cards |= numbered
        out.left["phones, plates and account numbers"] += len(numbered)
        # the photo of a car shows its plate
        out.unpictured |= {ident for ident, card in cards.items()
                           if any(card["attrs"].get(key) for key in NUMBERS.get(card["type"], ())) or out.tells(card["label"])}
    if keep.homes:
        out._homes = _homes(case, out)
        lived = out._homes & set(cards)
        out.cards |= lived
        out.left["homes"] += len(lived)
    _pictured(case, out, cards)
    return out


def unnamed(case: Case, out: Withheld, told: list[str], sent: Collection[str]) -> None:
    """Number the people the statements that leave were told by, in the order they come. `sent`
    is the cards that leave: the name of one of those is on it already."""
    rows = {row["id"]: row for row in case.entities_by_ids(told)}
    for ident in told:
        out.witnesses[ident] = f"Witness {len(out.witnesses) + 1}"
        words = echelon.fold(rows[ident]["label"]).split()
        others = re.split(r"[;,\n]", str((rows[ident].get("attrs") or {}).get("aliases") or ""))
        names = [one for one in (" ".join(words), " ".join([*words[-1:], *words[:-1]]), *map(echelon.fold, others)) if len(one) > 2]
        # what they told may call them by their surname alone, which elsewhere is a cousin's too
        out._called[ident] = [*names, *(word for word in words if len(word) > 2 and word not in _PARTICLES)]
        if ident not in sent:
            out._absent += names
    out.left["names of witnesses"] += len(told)


def _numbers(case: Case, out: Withheld) -> None:
    """Every number of the case, on the wall or not."""
    for _, label in case.labels_of_type("phone"):
        digits = re.sub(r"\D", "", label)
        if len(digits) >= _TAIL:
            out._tails.add(digits[-_TAIL:])
        elif len(digits) > 3:
            out._plates.add(digits)
    for _, label in case.labels_of_type("ip"):
        out._plates.add("".join(_TOKEN.findall(label.casefold())))
    accounts = case.entities_by_ids([ident for ident, _ in case.labels_of_type("account")])
    out._handles |= {handle for row in accounts for value in (row["label"], (row.get("attrs") or {}).get("url") or "") if len(handle := handle_of(value)) > 1}
    for type_, keys in NUMBERS.items():
        for row in case.entities_by_ids([ident for ident, _ in case.labels_of_type(type_)]):
            for key in keys:
                joined = "".join(_TOKEN.findall(str((row.get("attrs") or {}).get(key) or "").casefold()))
                if len(joined) > 2:
                    out._plates.add(joined)


def _homes(case: Case, out: Withheld) -> set[str]:
    """The places somebody lives, whoever they are, with every other card of the same spot."""
    places = {row["id"]: row for row in case.entities_by_ids([ident for ident, _ in case.labels_of_type("place")])}
    reader = wallscene.Reader(case)
    ties = reader.level(places, [link_engine.BASED_AT, _SITED_AT, _SAME_SITE])
    based = [(link["id"], link["from"], link["to"], link.get("nature")) for link in ties if link["type"] == link_engine.BASED_AT]
    based += [(said.entity["id"], said.about[0], said.at[0], said.attrs.get("value")) for said in reader.said.values()
              if said.states == link_engine.BASED_AT and said.about and said.at]
    kinds = {row["id"]: row["type"] for row in case.entities_by_ids([who for _, who, _, _ in based])}
    people = {who for who, kind in kinds.items() if kind == "person"}
    # a car kept somewhere says nothing of whose place it is
    barracks = {place for _, who, place, _ in based if kinds.get(who) == "organization"}
    homes = {ident for ident, row in places.items() if _LIVED_IN & set(echelon.fold((row.get("attrs") or {}).get("kind")).split())}
    for tie, who, place, word in based:
        if word == HOME or (who in people and word not in ELSEWHERE):
            out.ties.add(tie)
            # with no word on it, a base others share is theirs too, and only the person's tie to it stays
            if word == HOME or place not in barracks:
                homes.add(place)
    homes = {ident for ident in homes if ident in places}
    # another card of the same address
    twins: dict[str, set[str]] = defaultdict(set)
    for link in ties:
        if link["type"] == _SAME_SITE:
            twins[link["from"]].add(link["to"])
            twins[link["to"]].add(link["from"])
    cells: dict[tuple[int, int], list[str]] = defaultdict(list)
    for ident, row in places.items():
        if at := point_of(row.get("attrs") or {}):
            cells[(int(at[0] * 100), int(at[1] * 100))].append(ident)
    for ident in list(homes):
        homes |= twins.get(ident, set())
        if at := point_of(places[ident].get("attrs") or {}):
            for lat in (-1, 0, 1):
                for lon in (-1, 0, 1):
                    homes |= {other for other in cells.get((int(at[0] * 100) + lat, int(at[1] * 100) + lon), ())
                              if metres(at, point_of(places[other]["attrs"]) or at) <= NEAR_M}
    stood = {link["from"] for link in ties if link["type"] == _SITED_AT and link["to"] in homes}
    for row in [*(places[ident] for ident in homes), *case.entities_by_ids(list(stood))]:
        attrs = row.get("attrs") or {}
        out._phrases += _addresses([row["label"], attrs.get("aliases"), attrs.get("address")])
        if at := point_of(attrs):
            out._points.append(at)
    out._phrases = list(dict.fromkeys(out._phrases))
    return homes | stood


def _addresses(names: Iterable[Any]) -> list[str]:
    """The words a home is known by: its whole name, and of an address the part with a number."""
    out = []
    for name in names:
        parts = [part for part in re.split(r"[;\n]", str(name or "")) if part.strip()]
        for part in parts:
            out.append(echelon.fold(part))
            out += [fold for piece in part.split(",") if re.search(r"\d", piece) and len(fold := echelon.fold(piece)) > 4 and " " in fold]
    return [phrase for phrase in out if len(phrase) > 3 and phrase not in _LIVED_IN]


def _pictured(case: Case, out: Withheld, cards: Mapping[str, Any]) -> None:
    """The photo cards showing something kept back, whether that is on the wall or not."""
    photos = [ident for ident, card in cards.items() if card["type"] in ("media", "capture", "proof")]
    ties = case.links_touching(photos, types=list(_SHOWS)) if photos and (out.numbers or out._homes) else []
    ends = {end for link in ties for end in (link["from"], link["to"])} - set(photos)
    rows = {row["id"]: row for row in case.entities_by_ids(list(ends))}

    def secret(ident: str) -> bool:
        row = rows.get(ident) or {"type": "", "attrs": {}}
        held = (row.get("attrs") or {}).get
        return ident in out._homes or (out.numbers and (row["type"] in NUMBERED or any(held(key) for key in NUMBERS.get(row["type"], ()))))

    showing = {photo for link in ties for photo, other in ((link["from"], link["to"]), (link["to"], link["from"]))
               if photo in cards and secret(other)} & set(photos)
    out.cards |= showing
    out.left["photos that would show one"] += len(showing)
