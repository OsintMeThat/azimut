"""The derivation link layer (ONTOLOGY §3), and what deleting an entity means.

Every tool that files an artifact already knows the case paths it was made from:
a proof's panels, a post's proof or a frame's video. This module turns those
paths into typed edges in the case graph so the chain becomes traversable. The
Details panel, derivation breadcrumbs and dependency-aware delete all read the
same edges.

Two link types carry it, and the delete policy reads off the **link type**, not
off the producing tool, so a new tool inherits the right behaviour just by
picking one:

``derived-from`` (artifact → source)
    The artifact holds its own content — pixels, text — and still means
    something once the source is gone. Deleting the source leaves the artifact
    in place, with a tombstone recording what it came from.

``depends-on`` (work → subject)
    The artifact is nothing but a pointer at its subject: a file's Inspect work
    is frames and edits over that file, worthless without it. Deleting the
    subject deletes the work.

The test a new tool applies: *delete the target — is anything usable left in my
file?* Yes → ``derived-from``. No → ``depends-on``. Emitted at save time with
``status: "confirmed"``: a derivation is a mechanical fact of the analyst's own
click, not a tool's guess (ONTOLOGY §4).

Everything else is a **relation**: a statement about the world rather than about
how a file was made. ``RELATION_TYPES`` below is the registry the UI offers and
the API validates against, so one vocabulary serves the Details panel, the map
and the case board rather than one per tool.

Each relation starts from **families** in ``engine/entities.py`` and may narrow an
endpoint to explicit types. A broad verb such as ``owns`` can therefore extend to
new assets, while ``sited-at`` stays limited to a structure.
"""

from __future__ import annotations

import mimetypes
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from ..repository import CaseRepository, EntityStatus
from ..workspace import CaseError
from . import entities

DERIVED_FROM = "derived-from"
DEPENDS_ON = "depends-on"

#: The two link types the derivation chain reads, in either direction.
CHAIN_TYPES = (DERIVED_FROM, DEPENDS_ON)
#: Incoming links of these types take their holder down with the target.
CASCADE_TYPES = (DEPENDS_ON,)
#: Incoming links of these types leave their holder in place, with a tombstone.
TOMBSTONE_TYPES = (DERIVED_FROM,)

#: ``attrs`` key holding the tombstones. Additive — schema stays 0.
LOST = "lost_sources"

#: The producing tools whose output was **made here** — composed out of material the
#: case already holds, rather than collected. Matched against a media item's recorded
#: ``source.type``, which the browse index carries as a column.
#:
#: Here rather than in the module that reads it, because the answer is about the
#: derivation chain and this is where that chain is defined. An upload, a download and
#: a satellite capture are original material brought in — bytes gathered rather than
#: written, which is what puts `media` and `capture` in the `collected` family
#: (ONTOLOGY §2) — and are deliberately not here. A future tool that composes case
#: material joins by stamping its own name and being added to this line.
MADE_HERE: tuple[str, ...] = ("inspect",)

#: The wider set the **Media Library** holds back: not "composed out of what the case
#: holds" but "produced by the app rather than gathered by the analyst".
#:
#: Two questions, so two sets, and the difference is a capture. The graph asks the
#: first — a node that says it was made here is saying its parents are in the picture —
#: and a capture has no parents to draw: it is imagery, and the ontology files it as
#: collected. The library asks the second, which is *what did I actually bring in*, and
#: there a capture is noise: a geolocation ends with sixty of them beside the handful of
#: files the case collected, and the Satellite tool's own Saved panel is where they are
#: read. The extension's screenshot is the same act through another window — a map view
#: grabbed on purpose, filed as a capture — so it is held back with them, and so is the
#: image a saved Compare session renders of two such views. What stays out
#: is material that came from outside: an upload, a paste, a download.
#:
#: Of those, the routes that picture the ground from above (the capture, the map
#: screenshot, the Compare render and the picture Detect keeps under that name) are
#: imagery rather than footage: the Timeline draws the files they made on a lane of
#: their own, apart from the sources' pictures and videos and what Inspect cut from them.
FROM_ABOVE: tuple[str, ...] = ("satellite", "screenshot", "compare")
#: A picture of a saved Horizon view is the app's render of the terrain from the
#: eye: produced here, so held back with the rest, but seen from the ground, not
#: from above, so it stays off the imagery lane. So are a Map plate's page, its days
#: side by side or its export (`mapplates.SOURCE_TYPE`), a wall's picture, and a Graph
#: or Timeline reading drawn as a picture (`api/analysis_views.FIGURE_SOURCE`): a note's Add
#: files them, and they are the case's own drawings, not material it gathered.
PRODUCED_HERE: tuple[str, ...] = (*MADE_HERE, *FROM_ABOVE, "horizon", "map-plate", "wall", "analysis-view")

#: Exact artifact contract. These are not ordinary relations: producing tools
#: record them, and the pair decides delete behaviour. A file path resolving to an
#: entity outside this matrix is a producer bug, not a reason to widen the graph.
CHAIN_ENDPOINTS: dict[str, dict[str, frozenset[str]]] = {
    DERIVED_FROM: {
        "media": frozenset({"media", "capture"}),
        "proof": frozenset({"media", "capture"}),
        "post": frozenset({"proof", "media", "capture"}),
        "note": frozenset({"post", "proof", "media", "capture"}),
    },
    DEPENDS_ON: {
        "inspect-session": frozenset({"media", "capture"}),
    },
}

# -- relations: the non-chain edges (ONTOLOGY §3) -----------------------------
#
# A relation says something about the world — this photo was recorded there, these
# two files are the same picture — where a chain edge says something about how a
# file was produced. Nothing here cascades a delete or leaves a tombstone:
# removing either endpoint just drops the edge.

LOCATED_AT = "located-at"
SAME_IMAGE_AS = "same-image-as"
SAME_SITE_AS = "same-site-as"
DEPICTS = "depicts"
OWNS = "owns"
PART_OF = "part-of"
MEMBER_OF = "member-of"
ASSOCIATED_WITH = "associated-with"
POSTED = "posted"
APPEARS_IN = "appears-in"
SITED_AT = "sited-at"
IN_NETWORK = "in-network"
INSTANCE_OF = "instance-of"
MENTIONS = "mentions"
ABOUT = "about"
AT = "at"
CITES = "cites"
JOINS = "joins"
CONTRADICTS = "contradicts"
LEADS = "leads"
BASED_AT = "based-at"
PARENT_OF = "parent-of"
PARTNER_OF = "partner-of"
USES = "uses"

#: What a statement is built out of: its subjects, the other end of what it states,
#: its place, its evidence. The verbs a source folds across (``engine/graph._fold``)
#: and the ones the Claim editor owns. ``contradicts`` is deliberately **not** here:
#: it joins two statements to each other rather than a statement to what it rests on,
#: so a fold that walked it would collapse an argument into a citation.
CLAIM_CONNECTION_TYPES = (ABOUT, JOINS, AT, CITES)

#: The verbs that stack, and so may not close on themselves: a unit inside itself, a
#: person their own ancestor, a statement resting on what rests on it. Read by the
#: check below and by a merge (``store/merges.py``), which can close one by accident.
CYCLE_TYPES = (PART_OF, IN_NETWORK, CITES, PARENT_OF)

#: Pointers a record holds at another: a document's mention, a claim's subject,
#: other end, place or source. They belong to the record holding them, so deleting it takes
#: them along the way a proof takes its panels, while deleting what they point at
#: leaves that record pointing at nothing (`engine/uses.py`).
POINTER_TYPES = (MENTIONS, *CLAIM_CONNECTION_TYPES)

#: How sure the analyst is that an edge holds, as one closed ordinal (ONTOLOGY §3).
#: No 0-100 slider: a number invites false precision, nobody calibrates it, and the
#: standing criticism of vague estimative language is that it lets a report commit to
#: nothing. Kent's words and ICD 203's bands are ordinal for the same reason.
CERTAIN = 3
PROBABLE = 2
POSSIBLE = 1
#: Ruled out — and that is a finding, not a deletion. "It is not this bridge" is half
#: the work of a geolocation: twelve candidates are checked and eleven are eliminated.
#: Without this state the only options are deleting the work or leaving it at
#: `possible` and polluting the case.
REFUTED = -1

#: Each level with its reading and one clause placing it, served together so the
#: picker, the tooltip and the validator are the same list. The words are ordinal on
#: purpose: a percentage invites a precision nobody calibrates.
CONFIDENCE_LEVELS: tuple[tuple[int, str, str], ...] = (
    (CERTAIN, "Certain", "established and corroborated"),
    (PROBABLE, "Probable", "more likely than not, and short of established"),
    (POSSIBLE, "Possible", "roughly even odds, and it cannot be excluded"),
    (REFUTED, "Ruled out", "checked and eliminated, which is a finding rather than a deletion"),
)

#: Every rating an edge may hold. Absent stays distinct from `POSSIBLE`: most edges in
#: a live case have never been assessed, and assigning them a level manufactures
#: opinions nobody holds.
CONFIDENCE_STATES: tuple[int, ...] = tuple(value for value, _, _ in CONFIDENCE_LEVELS)


@dataclass(frozen=True)
class RelationType:
    """One relation the vocabulary knows, and what it may join.

    Each end starts as a set of **families** (``engine/entities.py``).
    ``from_types`` and ``to_types`` resolve those families plus any narrowing to
    the exact endpoint sets checked by the API and served to the frontend.

    ``from_only``/``to_only`` narrow an end *inside* its family, for a verb
    a whole family is too broad for. They intersect rather than replace, so a
    narrowing can only ever remove a type — it cannot smuggle one in from another
    family. ``from_exclude``/``to_exclude`` remove one invalid family member while
    preserving inheritance for the rest.

    ``label`` completes the sentence *"<from> … <to>"* and is what every surface
    displays instead of the type slug. ``hint`` is one clause saying what the verb
    means where the words alone are ambiguous — "is part of" against "owns" is the
    distinction an order of battle turns on. ``manual`` is whether an analyst may
    state it: some relations are only ever a machine's claim.

    ``action`` keeps distinct gestures distinct. A document mentioning a subject
    is a pointer, not a relation that can be restated into ownership or location,
    so the UI gives it its own button and never mixes both sets in one select.

    ``group`` heads the verb where it does not belong among the rest, the way
    ``Attr.group`` heads a set of fields. Empty is the common case and means "with
    the others". A verb that merely points — a document naming a place it was not
    made from — reads as a finding when it sits in the same list as one, so the
    heading is what keeps a pointer from being mistaken for a statement.

    ``qualifier`` is how a free note on the edge is *labelled*, and empty means this
    verb takes none — the same shape as ``ratable``, and the same guard. It started
    with `associated-with`, where the tie is real and its nature is a word only the
    analyst has: sister, employer, business partner. **It belongs to the verb, never
    to the edge.** A note every edge could carry would leave nothing saying what an
    edge *is*, and the vocabulary would drain into free text within a case or two;
    giving one to another verb later is a word here rather than a decision to retake.

    ``qualifiers`` closes that list where the words change how the tie is read: a home,
    a workplace and a site are three ways of being based somewhere (``PLACE_KINDS``).
    Each is ``(value, words, subject types)``, the words completing the same sentence
    as ``label``; ``unqualified`` names the edge that holds none of them.
    """

    type: str
    label: str
    from_families: frozenset[str]
    to_families: frozenset[str]
    inverse_label: str = ""
    hint: str = ""
    group: str = ""
    action: str = "relation"
    ratable: bool = True
    qualifier: str = ""
    qualifiers: tuple[tuple[str, str, frozenset[str]], ...] = ()
    unqualified: str = ""
    manual: bool = True
    from_only: frozenset[str] = frozenset()
    to_only: frozenset[str] = frozenset()
    from_exclude: frozenset[str] = frozenset()
    to_exclude: frozenset[str] = frozenset()
    from_media_kinds: frozenset[str] = frozenset()
    to_media_kinds: frozenset[str] = frozenset()

    @property
    def symmetric(self) -> bool:
        """Whether both readings are one sentence: a couple, two people who know each
        other, two points on one site. Such an edge is stated once, whichever end it
        was drawn from."""
        return bool(self.inverse_label) and self.inverse_label == self.label

    @property
    def from_types(self) -> frozenset[str]:
        return self._resolve(self.from_families, self.from_only, self.from_exclude)

    @property
    def to_types(self) -> frozenset[str]:
        return self._resolve(self.to_families, self.to_only, self.to_exclude)

    @staticmethod
    def _resolve(
        families: frozenset[str], only: frozenset[str], exclude: frozenset[str]
    ) -> frozenset[str]:
        types = entities.types_in(*families)
        narrowed = types & only if only else types
        return narrowed - exclude


#: What a place is to whoever is based there, where it is not simply their base: the
#: word kept, the sentence it makes, and of whom it is said.
PLACE_KINDS: tuple[tuple[str, str, frozenset[str]], ...] = (
    ("home", "lives at", frozenset({"person"})),
    ("work", "works at", frozenset({"person"})),
    ("site", "has a site at", frozenset({"organization"})),
)


#: The relation vocabulary, in menu order. Deliberately not every type in the
#: ONTOLOGY §3 table: a type reaches this tuple once an entity type exists at both
#: ends, so nothing is offered that cannot be filed. `about`/`at`/`cites` wait on
#: the claim node for the same reason.
RELATION_TYPES: tuple[RelationType, ...] = (
    RelationType(
        LOCATED_AT, "was recorded at",
        inverse_label="was recorded here",
        hint="where the photo, video or audio was recorded",
        from_families=frozenset({entities.COLLECTED}),
        to_families=frozenset({entities.PLACE}),
        from_only=frozenset({"media"}),
        from_media_kinds=frozenset({"image", "video", "audio"}),
    ),
    # A `proof` is here beside the material it composes, and it is the one
    # `document` the verb reaches. A proof is a rendered image: what it shows is a
    # property of its pixels, exactly as it is for a frame or a crop. It is also
    # where a geolocation is *concluded* — the composer's coordinate field is the
    # analyst's own answer, and without this verb that answer could name no point.
    # A note or a post gets `mentions` instead: they are read, not looked at.
    RelationType(
        DEPICTS, "shows",
        inverse_label="is shown in",
        hint="the place is visible in the image or video",
        from_families=frozenset({entities.COLLECTED, entities.DOCUMENT}),
        to_families=frozenset({entities.PLACE}),
        from_only=frozenset({"media", "capture", "proof"}),
        from_media_kinds=frozenset({"image", "video"}),
    ),
    RelationType(
        OWNS, "owns",
        inverse_label="is owned by",
        hint="ownership rather than use, access or operational control",
        from_families=frozenset({entities.ACTOR}),
        to_families=frozenset({entities.ACTOR, entities.ASSET, entities.IDENTIFIER}),
        to_exclude=frozenset({"person"}),
        qualifier="What share, or how",
    ),
    RelationType(
        PART_OF, "is part of",
        inverse_label="contains",
        hint="an internal unit inside its parent organization",
        from_families=frozenset({entities.ACTOR}),
        to_families=frozenset({entities.ACTOR}),
        from_only=frozenset({"organization"}),
        to_only=frozenset({"organization"}),
    ),
    RelationType(
        MEMBER_OF, "is a member of",
        inverse_label="has member",
        hint="membership rather than internal containment",
        from_families=frozenset({entities.ACTOR}),
        to_families=frozenset({entities.ACTOR}),
        to_only=frozenset({"organization"}),
        qualifier="What they do there",
    ),
    # Command is its own verb because it is the one membership a day asks about by
    # itself: who led this unit then. It runs person → organization, so a company's
    # director and a battalion's commander are one reading. Who commands from which day
    # is a Claim that states it (`engine/statements.py`), like every dated tie.
    RelationType(
        LEADS, "leads",
        inverse_label="is led by",
        hint="commands or runs it, where a member only belongs to it",
        from_families=frozenset({entities.ACTOR}),
        to_families=frozenset({entities.ACTOR}),
        from_only=frozenset({"person"}),
        to_only=frozenset({"organization"}),
        qualifier="As what: acting, founder",
    ),
    # The tie between two actors that is neither containment, membership nor
    # ownership — and until this existed the vocabulary had **no** person-to-person
    # verb at all: `owns` refuses a person as its object, `member-of` and `part-of`
    # both end at an organization. Stating that two people are connected, which is
    # the first thing a case does, cost a whole Claim node.
    #
    # `ACTOR → ACTOR` and no wider. Opened to identifiers and assets it becomes the
    # verb that swallows the rest of the vocabulary, and a registry where one entry
    # answers everything is a registry that says nothing.
    #
    # **What kind of tie is the qualifier**, free text, because it is the one field a
    # closed list cannot hold: maintaining a taxonomy of human relationships is a
    # project of its own, and the first case needing "former sister-in-law" breaks
    # it. What the verb asserts is that the tie exists; how sure the analyst is rides
    # on the ordinal like any other relation.
    #
    # Symmetric, so the two readings are one word. `relationOptions` drops the
    # duplicate rather than offering the same sentence twice.
    RelationType(
        ASSOCIATED_WITH, "is associated with",
        inverse_label="is associated with",
        hint="a tie that exists, where what kind it is rides on the edge",
        from_families=frozenset({entities.ACTOR}),
        to_families=frozenset({entities.ACTOR}),
        qualifier="How they are tied",
    ),
    # Family is two verbs, and a tree is drawn from them alone: a generation is
    # `parent-of`, a couple is `partner-of`. Siblings, cousins and grandparents follow
    # from the first, so stating them would hold one fact twice; a tie the case knows
    # without its line ("his cousin") stays `associated-with` and its own words.
    RelationType(
        PARENT_OF, "is a parent of",
        inverse_label="is a child of",
        hint="by birth or adoption, one line of the family tree",
        from_families=frozenset({entities.ACTOR}),
        to_families=frozenset({entities.ACTOR}),
        from_only=frozenset({"person"}),
        to_only=frozenset({"person"}),
    ),
    RelationType(
        PARTNER_OF, "is the partner of",
        inverse_label="is the partner of",
        hint="a couple, married or not",
        from_families=frozenset({entities.ACTOR}),
        to_families=frozenset({entities.ACTOR}),
        from_only=frozenset({"person"}),
        to_only=frozenset({"person"}),
        qualifier="What kind of couple",
    ),
    # What `owns` says it is not: the car somebody drives, the account a company runs,
    # the rifle a guard carries. Kept apart because the difference is the finding as
    # often as not: a car driven every day and registered to somebody else.
    RelationType(
        USES, "uses",
        inverse_label="is used by",
        hint="drives, runs or carries it, which says nothing of who owns it",
        from_families=frozenset({entities.ACTOR}),
        to_families=frozenset({entities.ASSET, entities.IDENTIFIER}),
        qualifier="How they use it",
    ),
    RelationType(
        POSTED, "posted",
        inverse_label="was posted by",
        hint="the account published the content or URL",
        from_families=frozenset({entities.IDENTIFIER}),
        to_families=frozenset({entities.COLLECTED, entities.DOCUMENT}),
        from_only=frozenset({"account"}),
        to_only=frozenset({"media", "bookmark"}),
    ),
    RelationType(
        APPEARS_IN, "appears in",
        inverse_label="shows",
        hint="the entity or a recognizable representation is visible",
        from_families=frozenset({entities.ACTOR, entities.ASSET, entities.IDENTIFIER}),
        to_families=frozenset({entities.COLLECTED}),
        to_only=frozenset({"media", "capture"}),
        to_media_kinds=frozenset({"image", "video"}),
    ),
    RelationType(
        SITED_AT, "is sited at",
        inverse_label="is the site of",
        hint="a permanent site rather than a dated presence",
        from_families=frozenset({entities.ASSET}),
        to_families=frozenset({entities.PLACE}),
        from_only=frozenset({"structure"}),
    ),
    # Where a unit has its barracks, a company its office, a person their home, and where
    # a lorry or a ship is kept. The standing address of what moves, as `sited-at` is a
    # structure's: being seen somewhere one day is a Claim, and so is having moved in from
    # a day.
    RelationType(
        BASED_AT, "is based at",
        inverse_label="is the base of",
        hint="barracks, an office, a home or a yard, never where it was seen once",
        from_families=frozenset({entities.ACTOR, entities.ASSET}),
        to_families=frozenset({entities.PLACE}),
        from_exclude=frozenset({"structure"}),
        qualifier="What it is to them",
        qualifiers=PLACE_KINDS,
        unqualified="Base",
    ),
    # Two points that belong to one site: the hangar and the runway, the camera and
    # what it filmed across the street. Without it, two geolocations on one airfield
    # drew as two islands. `engine/proposals` files it for points under 300 m apart;
    # the analyst states it by hand for a site wider than that.
    #
    # Symmetric, like `associated-with`, and not ratable: whether two points are one
    # site is answered by confirming or dropping the edge, not by grading it.
    RelationType(
        SAME_SITE_AS, "is on the same site as",
        inverse_label="is on the same site as",
        hint="the two points belong to one site",
        from_families=frozenset({entities.PLACE}),
        to_families=frozenset({entities.PLACE}),
        ratable=False,
    ),
    # The only verb the `class` family takes from below. It runs object → model,
    # because a named tank is one of a model and never the other way round, and it is
    # ratable: "this is probably a T-72B3" is a reading of the footage, not a fact
    # the analyst either has or does not.
    #
    # An `equipment-type` deliberately takes no `appears-in`. A model cannot be
    # visible — only one of its members can — and offering the verb would give the
    # case two ways to say "this was in the video", one of which carries no number.
    RelationType(
        INSTANCE_OF, "is a",
        inverse_label="is the model of",
        hint="this particular object is one of that model",
        from_families=frozenset({entities.ASSET}),
        to_families=frozenset({entities.CLASS}),
    ),
    RelationType(
        IN_NETWORK, "is in network",
        inverse_label="contains",
        hint="the address or subnet belongs inside this network",
        from_families=frozenset({entities.IDENTIFIER}),
        to_families=frozenset({entities.IDENTIFIER}),
        from_only=frozenset({"ip", "network"}),
        to_only=frozenset({"network"}),
    ),
    RelationType(
        SAME_IMAGE_AS, "is the same image as",
        inverse_label="is the same image as",
        hint="enrichment matched the perceptual hashes",
        from_families=frozenset({entities.COLLECTED}),
        to_families=frozenset({entities.COLLECTED}),
        manual=False,
        ratable=False,
        from_only=frozenset({"media"}),
        to_only=frozenset({"media"}),
        from_media_kinds=frozenset({"image"}),
        to_media_kinds=frozenset({"image"}),
    ),
    RelationType(
        MENTIONS, "mentions",
        inverse_label="is mentioned by",
        from_families=frozenset({entities.DOCUMENT}),
        to_families=frozenset(entities.FAMILIES),
        from_only=frozenset({"note", "post", "proof", "bookmark", "sheet"}),
        hint="the document refers to the entity",
        group="Mentions",
        action="mention",
        ratable=False,
    ),
    RelationType(
        ABOUT, "is about",
        inverse_label="has claim",
        hint="what the claim concerns",
        from_families=frozenset({entities.CLAIM}),
        # `class` is here because a counted statement has nowhere else to point: "two
        # of these were destroyed" is about the model, not about two objects nobody
        # can name.
        to_families=frozenset({
            entities.ACTOR, entities.ASSET, entities.CLASS, entities.IDENTIFIER,
            entities.PLACE, entities.COLLECTED,
        }),
        action="claim",
        ratable=False,
    ),
    # The other end of a dated tie: *3rd Battalion is part of → 41st Brigade, from 14
    # March* is `about` the battalion and `joins` the brigade. A connector of its own
    # rather than a second `about`, because the two ends are not alike: which one moved
    # is what the statement says. A place keeps `at`, which already means it.
    RelationType(
        JOINS, "ties it to",
        inverse_label="is tied by claim",
        hint="the other end of the tie the claim states",
        from_families=frozenset({entities.CLAIM}),
        to_families=frozenset({
            entities.ACTOR, entities.CLASS, entities.ASSET, entities.IDENTIFIER,
        }),
        action="claim",
        ratable=False,
    ),
    RelationType(
        AT, "places it at",
        inverse_label="is a claim location",
        hint="where the claim places its subject or event",
        from_families=frozenset({entities.CLAIM}),
        to_families=frozenset({entities.PLACE}),
        action="claim",
        ratable=False,
    ),
    RelationType(
        CITES, "cites",
        inverse_label="supports claim",
        hint="the evidence the claim relies on, or who told it",
        from_families=frozenset({entities.CLAIM}),
        # A statement rests on material, and it may rest on **another statement**: an
        # intermediate conclusion is what the next one is built out of. Without it a
        # case could say what stands *against* a statement (`contradicts`) and never
        # what holds it up, so refuting the first left the second standing with nothing
        # naming the loss. It is `cites` rather than a verb of its own because the
        # question is the same one — what does this rest on — and the inverse reading
        # was already written for it.
        #
        # And it may rest on **somebody's word**: a witness is a person of the case, so
        # "told by" is this verb reaching them. Only a person: what an organization or an
        # account says was published somewhere, and that page is what the claim cites.
        to_families=frozenset({entities.DOCUMENT, entities.COLLECTED, entities.CLAIM, entities.ACTOR}),
        to_only=frozenset({
            "bookmark", "note", "proof", "media", "capture", "claim", "social-post", "publication", "person",
        }),
        action="claim",
        ratable=False,
    ),
    # What stands against a statement, which the drawing has always said it reads
    # (``engine/graph``'s four questions) and the vocabulary could not say. A
    # `refuted` confidence records that a statement is dead; it names nothing that
    # killed it, so the case kept the verdict and lost the argument.
    #
    # Statement to statement, both ends, because eliminating a candidate is the
    # other half of a geolocation: twelve are checked and eleven are ruled out, and
    # each of those eleven has its own reasoning and its own sources. Pointed at a
    # subject instead it would say "this vehicle is contradicted", which is not a
    # thing anyone can assess.
    #
    # **No cycle check, unlike `part-of` and `in-network`.** Two statements
    # contradicting each other is not a loop to refuse, it is the ordinary shape of
    # an open question, and it reads the same in both directions.
    #
    # Not ratable, like the three connectors above: how strongly each side is held
    # is already on each Claim, and a third grade on the edge between them would be
    # the mixture ONTOLOGY §3 keeps three assessments apart to prevent.
    RelationType(
        CONTRADICTS, "contradicts",
        inverse_label="is contradicted by",
        hint="the two claims cannot both hold",
        from_families=frozenset({entities.CLAIM}),
        to_families=frozenset({entities.CLAIM}),
        action="claim",
        ratable=False,
    ),
)


def relation_type(type_: str) -> RelationType | None:
    """The registry entry for a relation type, or None if it has no reading."""
    return next((entry for entry in RELATION_TYPES if entry.type == type_), None)


def pair_verbs(
    from_type: str, to_type: str, *, action: str = ""
) -> tuple[RelationType, ...]:
    """Every verb the vocabulary allows from one type to another, in menu order.

    The **type-only** half of `_check_endpoints`, asked before either entity exists.
    That is what planning a batch of edges needs: a plan that had to create the nodes
    first to learn the pair is illegal would have written half of them to find out.
    `place_verb` is the one-column case of the same question, kept apart because it
    ranks its answers rather than listing them.

    Media kinds are deliberately **not** decided here. `located-at` takes image, video
    and audio media and not a PDF, and a type alone does not say which of those a row
    holds. So a verb offered here can still be refused for one row, and the caller that
    writes a batch validates every resolved pair before it writes any of them.

    Only what an analyst may state: `same-image-as` is enrichment's own claim, and the
    derivation chain is recorded by the save that produced it rather than asserted after
    the fact — which is why it is absent from the registry entirely.
    """
    return tuple(
        spec
        for spec in RELATION_TYPES
        if spec.manual
        and (not action or spec.action == action)
        and from_type in spec.from_types
        and to_type in spec.to_types
    )


def add_relation(
    case: CaseRepository,
    from_id: str,
    to_id: str,
    type_: str,
    *,
    by: str,
    status: EntityStatus = "confirmed",
    nature: str | None = None,
) -> dict[str, Any]:
    """State one relation between two entities, as the analyst's own claim.

    ``confirmed`` unless the caller says otherwise: a suggestion is what a program
    proposes for review (ONTOLOGY §4), so an analyst clicking "relate these" has
    nothing left to review. Chain types are refused — a derivation is recorded by
    the save that produced it, never asserted after the fact — and so is any pair
    the registry has no reading for.

    Repeats are idempotent rather than stacked, a symmetric verb read from its other
    end included. Stating by hand what a program had proposed confirms the proposal;
    proposing what is already stated changes nothing.

    ``nature`` says what kind of tie it is (:func:`set_qualifier`). One edge holds one
    answer, so other words on a tie already stated are never written over the first:
    a proposal leaves them as they were, and a second statement is refused.
    """
    spec = _statable(type_)
    if from_id == to_id:
        raise CaseError("an entity cannot relate to itself")
    said = (nature or "").strip()
    _check_endpoints(case, spec, from_id, to_id)
    if status == "confirmed" or spec.type != PARENT_OF:
        # A line of descent only proposed closes nothing (`check_descent`): confirming it asks.
        _check_relation_cycle(case, spec.type, from_id, to_id)
    link = None
    if spec.symmetric:
        link = next(
            (
                held for held in case.links_of(to_id)
                if held["type"] == type_ and held["from"] == to_id and held["to"] == from_id
            ),
            None,
        )
    if link is None:
        link = case.add_link(from_id, to_id, type_, by=by, status=status, unique=True)
    if link["provenance"]["status"] == "suggested":
        if status == "confirmed":
            link = confirm_relation(case, str(link["id"]))
    elif status == "suggested":
        return link
    elif said and link.get("nature"):
        if spec.qualifiers:
            check_kind(spec.qualifiers, said, case.get_entity(from_id))
        _check_same_words(spec, str(link["nature"]), said)
        return link
    return set_qualifier(case, str(link["id"]), said) if said else link


def _check_same_words(spec: RelationType, held: str, said: str) -> None:
    """Refuse a second statement of one tie in other words, naming the words it holds."""
    if said.casefold() == held.casefold():
        return
    words = next((name for value, name, _ in spec.qualifiers if value == held), held)
    raise CaseError(
        f"those two already hold that relation, as “{words}”: change its words, or date the second one"
    )


def check_relation_target(
    case: CaseRepository,
    source: dict[str, Any],
    to_id: str,
    type_: str,
) -> None:
    """Validate one prospective relation without writing it.

    Atomic Claim creation needs to validate its connectors before the new Claim
    exists in storage. Existing Claims also receive the normal cycle check.
    """
    spec = _statable(type_)
    target = _entity(case, to_id)
    source_id = str(source.get("id") or "")
    if source_id and source_id == to_id:
        raise CaseError("an entity cannot relate to itself")
    if source.get("type") not in spec.from_types:
        raise CaseError(f"a {source.get('type')} cannot be the subject of '{spec.type}'")
    if target["type"] not in spec.to_types:
        raise CaseError(f"a {target['type']} cannot be the object of '{spec.type}'")
    _check_media_kind(source, spec.from_media_kinds, spec.type, "subject")
    _check_media_kind(target, spec.to_media_kinds, spec.type, "object")
    if source_id and case.get_entity(source_id) is not None:
        _check_relation_cycle(case, spec.type, source_id, to_id)


def set_relation_type(case: CaseRepository, link_id: str, type_: str) -> dict[str, Any]:
    """Correct which relation an existing edge states.

    The same two entities, a different reading — "shows this place" where the
    analyst first said "was recorded at" — so it is one edge corrected rather than a
    delete and a re-statement, and the wrong reading leaves no trace. Same
    validation as stating one, plus a refusal to collapse onto a relation the pair
    already holds.
    """
    spec = _statable(type_)
    link = case.get_link(link_id)
    if link is None:
        raise CaseError(f"link '{link_id}' not found")
    current = _statable(link["type"])  # a machine's claim is not the analyst's to reword
    if current.action != spec.action:
        raise CaseError("a connection cannot change into another kind")
    # An older out-of-matrix connection stays readable and removable, but cannot
    # be used as a shortcut to mint a new statement under today's rules.
    _check_endpoints(case, current, link["from"], link["to"])
    _check_endpoints(case, spec, link["from"], link["to"])
    _check_relation_cycle(case, spec.type, link["from"], link["to"])
    twin = any(
        other["id"] != link_id
        and other["from"] == link["from"]
        and other["to"] == link["to"]
        and other["type"] == type_
        for other in case.links_of(link["from"])
    )
    if twin:
        raise CaseError("those two already hold that relation")
    # A qualifier belongs to the verb (``RelationType.qualifier``), so correcting the
    # reading to one that takes none takes it with it. Left behind it would be data
    # no surface can show and no analyst can clear — the edge would go on privately
    # holding "sister" while stating that one unit is part of another.
    patch: dict[str, Any] = {"type": type_}
    # The same between a closed list and free words: "home" is no kind of ownership.
    if link.get("nature") and (not spec.qualifier or spec.qualifiers != current.qualifiers):
        patch["nature"] = None
    return case.update_link(link_id, patch)


def confirm_relation(case: CaseRepository, link_id: str) -> dict[str, Any]:
    """Accept a proposed relation, and with it the entities it joins.

    The two halves of an enrichment suggestion are one claim: "this file was recorded
    at this point" cannot be true while the point itself is still only proposed.
    So confirming the edge confirms whichever endpoint is still `suggested` — the
    mirror of confirming an entity, which confirms its incident suggestions
    (api/cases.update_entity). Without both directions the Suggestions list and
    the relation rows disagree about the same click.
    """
    link = case.get_link(link_id)
    if link is None:
        raise CaseError(f"link '{link_id}' not found")
    if link["type"] == PARENT_OF and link.get("confidence") != REFUTED:
        check_descent(case, link["from"], link["to"], ignore=link_id)
    for endpoint in (link["from"], link["to"]):
        entity = case.get_entity(endpoint)
        if entity is not None and entity["provenance"]["status"] == "suggested":
            case.update_entity(endpoint, {"status": "confirmed"})
    return case.update_link(link_id, {"status": "confirmed"})


def set_confidence(case: CaseRepository, link_id: str, value: int | None) -> dict[str, Any]:
    """Rate how sure the analyst is that one relation holds, or clear the rating.

    ``None`` returns the edge to *not assessed*, which is a state an analyst is
    entitled to go back to: a level assigned by mistake must not be a hole they are
    trapped out of. ``REFUTED`` is set the same way as any other level — eliminating
    a candidate is a finding, so it is recorded, not deleted.

    **A chain edge never takes a rating.** ``derived-from`` records a mechanical fact
    of the analyst's own click; "this frame probably came from that video" is not a
    thing the save could have been unsure about. And a machine's suggestion is not
    rated either: the axes are separate — ``prov_status`` is whether the claim has
    been reviewed, ``confidence`` is how sure the reviewer is — so a suggestion is
    confirmed first, and rated after.
    """
    link = case.get_link(link_id)
    if link is None:
        raise CaseError(f"link '{link_id}' not found")
    if link["type"] in CHAIN_TYPES:
        raise CaseError(f"'{link['type']}' is a derivation, and carries no confidence")
    spec = relation_type(str(link["type"]))
    if spec is not None and not spec.ratable:
        raise CaseError(f"'{link['type']}' is a pointer, and carries no confidence")
    if value is not None:
        # bool is an int in Python, and `True` is not a level.
        if isinstance(value, bool) or value not in CONFIDENCE_STATES:
            raise CaseError(f"confidence must be one of {list(CONFIDENCE_STATES)}, or nothing")
    if link["provenance"]["status"] == "suggested":
        raise CaseError("confirm this relation before rating it")
    if link["type"] == PARENT_OF and link.get("confidence") == REFUTED and value != REFUTED:
        # Ruled out, it closed nothing; the case may have stated the other way since.
        check_descent(case, link["from"], link["to"], ignore=link_id)
    return case.update_link(link_id, {"confidence": value})


#: Longest a qualifier may be. Short on purpose: "sister", "employer", "former
#: business partner" are what this field is for, and a box that accepts a paragraph
#: becomes the note on the edge that the qualifier belongs to a verb to avoid.
#: Reasoning that runs to sentences is a Claim, which has a field for it. A dated tie
#: keeps its words in the Claim's ``value``, under the same ceiling.
MAX_QUALIFIER = 200


def set_qualifier(case: CaseRepository, link_id: str, value: str | None) -> dict[str, Any]:
    """Say what kind of tie one edge states, or clear it.

    Only a verb that declares a ``qualifier`` may carry one, exactly as only a
    ``ratable`` verb may carry an ordinal — and refusing it here is what keeps the
    column from becoming a note any edge can hold. An empty string and ``None`` both
    clear it: unstated is a state, and an analyst who typed a word by mistake must
    not be trapped with it.
    """
    link = case.get_link(link_id)
    if link is None:
        raise CaseError(f"link '{link_id}' not found")
    spec = relation_type(str(link["type"]))
    if spec is None or not spec.qualifier:
        raise CaseError(f"'{link['type']}' carries no qualifier")
    if value is None:
        return case.update_link(link_id, {"nature": None})
    if not isinstance(value, str):
        raise CaseError("a qualifier must be text")
    text = value.strip()
    if len(text) > MAX_QUALIFIER:
        raise CaseError(f"a qualifier is at most {MAX_QUALIFIER} characters")
    if text and spec.qualifiers:
        check_kind(spec.qualifiers, text, case.get_entity(link["from"]))
    return case.update_link(link_id, {"nature": text or None})


def check_kind(
    kinds: Sequence[tuple[str, str, frozenset[str]]], value: str, subject: Mapping[str, Any] | None
) -> None:
    """Refuse a word a closed list does not hold, or one that is not said of this subject."""
    held = next((kind for kind in kinds if kind[0] == value), None)
    if held is None:
        raise CaseError(f"'{value}' is not one of {', '.join(kind[0] for kind in kinds)}")
    if subject is not None and subject.get("type") not in held[2]:
        raise CaseError(f"“{held[1]}” is not said of “{subject.get('label')}”")


def remove_relation(case: CaseRepository, link_id: str) -> None:
    """Take back one relation.

    Chain edges are refused here as they are everywhere else in this module: a
    derivation is recorded by the save that produced it, and dropping one behind
    the delete path would lose it without the tombstone `losses` relies on
    (``TOMBSTONE_TYPES``). A relation, by contrast, is a statement, and taking a
    statement back is the only way to correct one.
    """
    link = case.get_link(link_id)
    if link is None:
        raise CaseError(f"link '{link_id}' not found")
    if link["type"] in CHAIN_TYPES:
        raise CaseError(f"'{link['type']}' is a derivation, not a relation to take back")
    case.remove_link(link_id)


def confirm_incident_relations(case: CaseRepository, entity_id: str) -> None:
    """Accept the suggestions hanging off an entity the analyst just confirmed.

    The mirror of :func:`confirm_relation`, and it has to carry the same
    invariant: an edge is confirmed together with the entity at its far end, or
    the map still chips a point "suggested" while the relation row beside it reads
    as a finding. One hop only — accepting a photo's own point is a reading of
    that photo, not a licence to accept whatever that point was separately
    proposed to be.

    A proposed Claim at the far end is left waiting, with its edge: accepting a unit
    says nothing of what was proposed about it, and accepting one statement says
    nothing of the one it contradicts. Each is read and kept on its own.
    """
    for link in case.links_of(entity_id):
        if link["provenance"]["status"] != "suggested":
            continue
        far = link["to"] if link["from"] == entity_id else link["from"]
        neighbour = case.get_entity(far)
        if neighbour is not None and neighbour["provenance"]["status"] == "suggested":
            if neighbour["type"] == "claim":
                continue
            case.update_entity(far, {"status": "confirmed"})
        case.update_link(link["id"], {"status": "confirmed"})


def _statable(type_: str) -> RelationType:
    spec = relation_type(type_)
    if spec is None or not spec.manual:
        raise CaseError(f"'{type_}' is not a relation the analyst can state")
    return spec


def _check_endpoints(
    case: CaseRepository, spec: RelationType, from_id: str, to_id: str
) -> None:
    source, target = _entity(case, from_id), _entity(case, to_id)
    if source["type"] not in spec.from_types:
        raise CaseError(f"a {source['type']} cannot be the subject of '{spec.type}'")
    if target["type"] not in spec.to_types:
        raise CaseError(f"a {target['type']} cannot be the object of '{spec.type}'")
    _check_media_kind(source, spec.from_media_kinds, spec.type, "subject")
    _check_media_kind(target, spec.to_media_kinds, spec.type, "object")


def media_kind(entity: dict[str, Any]) -> str | None:
    if entity.get("type") != "media":
        return None
    attrs = entity.get("attrs") or {}
    kind = attrs.get("kind")
    if isinstance(kind, str) and kind:
        return kind
    path = attrs.get("path")
    mime = mimetypes.guess_type(str(path or ""))[0] or ""
    for candidate in ("image", "video", "audio"):
        if mime.startswith(candidate):
            return candidate
    return "file"


def _check_media_kind(
    entity: dict[str, Any], allowed: frozenset[str], verb: str, end: str
) -> None:
    if not allowed or entity.get("type") != "media":
        return
    kind = media_kind(entity)
    if kind not in allowed:
        expected = ", ".join(sorted(allowed))
        raise CaseError(f"the {end} of '{verb}' must be {expected} media")


def _check_relation_cycle(
    case: CaseRepository, type_: str, from_id: str, to_id: str
) -> None:
    """Keep the verbs that **stack** from closing on themselves.

    Ownership and membership can contain real cross-holdings, so only the relations
    whose meaning stacks are checked: strict containment, descent, and a statement
    resting on another. *A because B, B because A* is circular reasoning rather than a shape a
    case may hold — where two statements contradicting each other is an open question
    and is deliberately left unchecked (`contradicts`).

    Walking `cites` costs nothing on the material end: only a claim may cite, so a
    bookmark or a media has no outgoing edge of this type and the walk stops on it.
    """
    if type_ not in CYCLE_TYPES:
        return
    if type_ == PARENT_OF:
        check_descent(case, from_id, to_id)
        return
    frontier = [to_id]
    seen: set[str] = set()
    while frontier:
        current = frontier.pop()
        if current == from_id:
            raise CaseError(f"'{type_}' cannot create a cycle")
        if current in seen:
            continue
        seen.add(current)
        frontier.extend(
            link["to"]
            for link in case.links_of(current)
            if link["type"] == type_ and link["from"] == current
        )


def check_descent(
    case: CaseRepository, parent_id: str, child_id: str, *, ignore: str = ""
) -> None:
    """Refuse a parent who is already their child's descendant, however far down.

    Descent is stated two ways, by a relation or by a Claim that states it with a date
    or a source (``engine/statements.py``), and the line runs through both. One that is
    ruled out or only proposed states nothing yet, so it closes nothing; confirming it
    asks again. ``ignore`` is the relation or the Claim being changed.
    """
    frontier = [child_id]
    seen: set[str] = set()
    while frontier:
        current = frontier.pop()
        if current == parent_id:
            raise CaseError("nobody can be their own ancestor")
        if current in seen:
            continue
        seen.add(current)
        frontier.extend(_children(case, current, ignore))


def _children(case: CaseRepository, person_id: str, ignore: str) -> list[str]:
    out: list[str] = []
    for link in case.links_of(person_id):
        if link["provenance"]["status"] == "suggested" or link.get("confidence") == REFUTED:
            continue
        if link["type"] == PARENT_OF and link["from"] == person_id and link["id"] != ignore:
            out.append(str(link["to"]))
        elif link["type"] == ABOUT and link["to"] == person_id and link["from"] != ignore:
            claim = case.get_entity(link["from"]) or {}
            attrs = claim.get("attrs") or {}
            if (
                attrs.get("states") != PARENT_OF
                or attrs.get("confidence") == "refuted"
                or (claim.get("provenance") or {}).get("status") == "suggested"
            ):
                continue
            out.extend(
                str(end["to"]) for end in case.links_of(link["from"])
                if end["type"] == JOINS and end["from"] == link["from"]
            )
    return out


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _entity(case: CaseRepository, entity_id: str) -> dict[str, Any]:
    entity = case.get_entity(entity_id)
    if entity is None:
        raise CaseError(f"entity '{entity_id}' not found")
    return entity


def artifact_path(entity: dict[str, Any]) -> str | None:
    """The case-relative file an entity stands for, whichever attr holds it."""
    attrs = entity.get("attrs", {})
    for key in ("path", "spec", "draft"):
        if attrs.get(key):
            return attrs[key]
    return None


def resolve(case: CaseRepository, rel_paths: list[str]) -> tuple[list[str], list[str]]:
    """Map case-relative artifact paths to entity ids, in one read.

    Returns ``(entity_ids, unresolved_paths)``. A path resolves to nothing when
    its artifact was deleted while the tool that references it was open.
    """
    by_path: dict[str, str] = {}
    for entity in case.list_entities():
        path = artifact_path(entity)
        if path:
            by_path.setdefault(path, entity["id"])
    found, missing = [], []
    for path in dict.fromkeys(p for p in rel_paths if p):
        if path in by_path:
            found.append(by_path[path])
        else:
            missing.append(path)
    return found, missing


def collected_roots(case: CaseRepository, start: list[str]) -> list[dict[str, Any]]:
    """The collected files these entities read back to, along ``derived-from``.

    A frame leads to the video it was cut from, and on up to whatever nothing else
    in the case derives from: the footage itself. Captures are walked through and
    left out at the end, since a satellite screenshot is not the thing filmed.
    """
    roots: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    frontier = list(start)
    while frontier:
        current = frontier.pop()
        if current in seen:
            continue
        seen.add(current)
        entity = case.get_entity(current)
        if entity is None:
            continue
        parents = [
            link["to"]
            for link in case.links_of(current)
            if link["type"] == DERIVED_FROM and link["from"] == current
        ]
        collected = [
            parent
            for parent in parents
            if (case.get_entity(parent) or {}).get("type") in {"media", "capture"}
        ]
        if collected:
            frontier.extend(collected)
        elif entity["type"] == "media":
            roots[current] = entity
    return list(roots.values())


def _validated_chain_targets(
    case: CaseRepository, entity_id: str, type_: str, target_ids: list[str]
) -> list[str]:
    holder = _entity(case, entity_id)
    allowed = CHAIN_ENDPOINTS.get(type_, {}).get(str(holder["type"]))
    if allowed is None:
        raise CaseError(f"a {holder['type']} cannot hold '{type_}' sources")
    valid: list[str] = []
    for target_id in dict.fromkeys(target_ids):
        if target_id == entity_id:
            # A derivative that deduplicates onto its input must not create a
            # self-edge. The bytes still exist once, so there is no second artifact
            # whose lineage could be represented.
            continue
        target = _entity(case, target_id)
        if target["type"] not in allowed:
            raise CaseError(
                f"a {holder['type']} cannot be {type_} a {target['type']}"
            )
        _check_chain_cycle(case, entity_id, target_id)
        valid.append(target_id)
    return valid


def _check_chain_cycle(case: CaseRepository, from_id: str, to_id: str) -> None:
    frontier = [to_id]
    seen: set[str] = set()
    while frontier:
        current = frontier.pop()
        if current == from_id:
            raise CaseError("artifact lineage cannot create a cycle")
        if current in seen:
            continue
        seen.add(current)
        frontier.extend(
            link["to"]
            for link in case.links_of(current)
            if link["type"] in CHAIN_TYPES and link["from"] == current
        )


def sync(
    case: CaseRepository, entity_id: str, type_: str, rel_paths: list[str], *, by: str
) -> None:
    """Restate an artifact's sources: reconcile its links, tombstone the rest.

    Called on every save, so a proof that loses a panel loses the matching edge
    and one saved three times still carries one edge per panel. A path that no
    longer resolves cannot be linked, but the fact that it was used is kept as a
    tombstone rather than dropped in silence.
    """
    paths = [path for path in rel_paths if path]
    holder = _entity(case, entity_id)
    if not paths and CHAIN_ENDPOINTS.get(type_, {}).get(str(holder["type"])) is None:
        # Registration is shared by every file-backed type. A capture with no case
        # source has no lineage to write; it is not an invalid attempted edge.
        return
    found, missing = resolve(case, paths)
    valid = _validated_chain_targets(case, entity_id, type_, found)
    case.sync_links(entity_id, type_, valid, by=by)
    add_tombstones(case, entity_id, [{"path": path} for path in missing])


#: Derivation targets an artifact's own body can speak for. A note shows media,
#: captures and proofs; the `post` draft it was composed in is filed by the composer
#: at creation and is named nowhere in the Markdown, so a body-driven restatement
#: must leave that edge alone rather than read its absence as a removal.
EMBEDDED_TYPES = frozenset({"media", "capture", "proof"})


def sync_embedded(
    case: CaseRepository,
    entity_id: str,
    to_ids: list[str],
    *,
    by: str,
    over: frozenset[str] = EMBEDDED_TYPES,
) -> None:
    """Restate the ``derived-from`` edges an artifact's own text names.

    ``sync`` reconciles every edge of its type, which is right for a proof whose spec
    lists all of its panels. A note's Markdown is narrower: it names the files it
    shows and nothing else, so reconciling on it would drop the draft edge nothing in
    the body could have restated. ``over`` is the set of target types the body speaks
    for; an edge pointing anywhere else is left exactly as it is.

    Called on every note save, so a case image inserted afterwards gets its edge and
    one deleted from the text loses it. Without that, a hand-inserted image was a
    dependency nothing in the graph knew about — deleting it left the note showing a
    hole — and a removed one left a scar the note had stopped earning.

    An id the vocabulary cannot join is skipped rather than refused: a body is prose,
    and a note must not fail to save because a token points somewhere odd.
    """
    holder = _entity(case, entity_id)
    allowed = CHAIN_ENDPOINTS.get(DERIVED_FROM, {}).get(str(holder["type"]))
    if allowed is None:
        return

    wanted: list[str] = []
    for to_id in dict.fromkeys(to_ids):
        if to_id == entity_id:
            continue
        target = case.get_entity(to_id)
        if target is None or target["type"] not in allowed or target["type"] not in over:
            continue
        try:
            _check_chain_cycle(case, entity_id, to_id)
        except CaseError:
            continue  # a note embedded inside its own source is prose, not a graph edit
        wanted.append(to_id)

    for link in case.links_of(entity_id):
        if link["type"] != DERIVED_FROM or link["from"] != entity_id:
            continue
        if link["to"] in wanted:
            continue
        neighbour = case.get_entity(link["to"])
        if neighbour is not None and neighbour["type"] in over:
            case.remove_link(link["id"])
    for to_id in wanted:
        case.add_link(entity_id, to_id, DERIVED_FROM, by=by, unique=True)


def link_all(
    case: CaseRepository, entity_id: str, type_: str, rel_paths: list[str], *, by: str
) -> None:
    """Add an artifact's source links without removing any (see ``sync``).

    For one-shot outputs that can dedupe onto an entity already in the case: the
    same bytes really can come from two different videos, and that entity keeps
    both derivations.
    """
    paths = [path for path in rel_paths if path]
    holder = _entity(case, entity_id)
    if not paths and CHAIN_ENDPOINTS.get(type_, {}).get(str(holder["type"])) is None:
        return
    found, missing = resolve(case, paths)
    valid = _validated_chain_targets(case, entity_id, type_, found)
    for to_id in valid:
        case.add_link(entity_id, to_id, type_, by=by, unique=True)
    add_tombstones(case, entity_id, [{"path": path} for path in missing])


def tombstone_of(entity: dict[str, Any]) -> dict[str, Any]:
    """What a survivor keeps of a source about to be deleted (ONTOLOGY §4).

    The sha256 and the source URL are what make the loss auditable six months
    later: the artifact can still say which file it came from and where that
    file was fetched, even though the bytes are gone.
    """
    attrs = entity.get("attrs", {})
    fields = {
        "label": entity.get("label"),
        "type": entity.get("type"),
        "path": artifact_path(entity),
        "sha256": attrs.get("sha256"),
        "source_url": attrs.get("source_url")
        or entity.get("provenance", {}).get("source"),
    }
    return {k: v for k, v in fields.items() if v}


def add_tombstone(case: CaseRepository, entity_id: str, info: dict[str, Any]) -> bool:
    """Record on an artifact that one of its sources is gone.

    Keyed by path, so re-saving or a second delete never stacks duplicates.
    False means this scar was already there — which is what the trash needs to
    know, so an undo only lifts the scars its own delete wrote.
    """
    return bool(add_tombstones(case, entity_id, [info]))


def add_tombstones(
    case: CaseRepository, entity_id: str, infos: list[dict[str, Any]]
) -> list[str]:
    """Record several lost sources with one case read and at most one write.

    Returns the paths actually written, skipping the ones already scarred.
    """
    if not infos:
        return []
    entity = _entity(case, entity_id)
    lost = list(entity.get("attrs", {}).get(LOST, []))
    paths = {item.get("path") for item in lost}
    added: list[str] = []
    for info in infos:
        path = info.get("path")
        if path in paths:
            continue
        lost.append({**info, "at": info.get("at") or _now()})
        paths.add(path)
        added.append(str(path))
    if added:
        case.update_entity(entity_id, {"attrs": {LOST: lost}})
    return added


def remove_tombstone(case: CaseRepository, entity_id: str, path: str) -> None:
    """Lift a scar, because the source it recorded came back.

    Keyed by path like `add_tombstone`, and silent when the entity or the scar is
    already gone: restoring a group whose survivor was deleted in the meantime is
    not an error, there is simply nothing left to unscar.
    """
    entity = case.get_entity(entity_id)
    if entity is None:
        return
    lost = list(entity.get("attrs", {}).get(LOST, []))
    kept = [item for item in lost if item.get("path") != path]
    if len(kept) != len(lost):
        case.update_entity(entity_id, {"attrs": {LOST: kept}})


def losses(case: CaseRepository, doomed_ids: set[str]) -> dict[str, list[dict[str, Any]]]:
    """Per surviving artifact, the doomed sources it *actually* derives from.

    Scars belong only where the derivation was: a proof loses the media it was
    composed from, not whatever else happened to be deleted in the same breath.
    """
    data = case.snapshot()
    by_id = {e["id"]: e for e in data["entities"]}
    out: dict[str, list[dict[str, Any]]] = {}
    for link in data["links"]:
        if (
            link["type"] in TOMBSTONE_TYPES
            and link["to"] in doomed_ids
            and link["from"] not in doomed_ids
            and link["to"] in by_id
        ):
            out.setdefault(link["from"], []).append(by_id[link["to"]])
    return out


def chain_of(case: CaseRepository, entity_id: str) -> dict[str, Any] | None:
    """One entity's derivation chain and direct relations, for Details.

    Mirrors the frontend ``chainOf``: its direct ``sources`` (outgoing
    ``derived-from`` / ``depends-on`` edges), its direct ``dependents`` (the
    incoming ones), direct non-chain ``relations``, and the tombstoned
    ``lost_sources`` it still carries. Reads only the edges incident to this
    entity (``links_of``) plus each neighbour, so it never materialises the whole
    graph. Returns ``None`` if the entity is gone.
    """
    entity = case.get_entity(entity_id)
    if entity is None:
        return None
    sources: list[dict[str, Any]] = []
    dependents: list[dict[str, Any]] = []
    relations: list[dict[str, Any]] = []
    for link in case.links_of(entity_id):
        if link["type"] not in CHAIN_TYPES:
            neighbour_id = link["to"] if link["from"] == entity_id else link["from"]
            neighbour = case.get_entity(neighbour_id)
            if neighbour is not None:
                relations.append(
                    {
                        "entity": neighbour,
                        "link": link,
                        "direction": "out" if link["from"] == entity_id else "in",
                    }
                )
            continue
        if link["from"] == entity_id:
            neighbour = case.get_entity(link["to"])
            if neighbour is not None:
                sources.append({"entity": neighbour, "type": link["type"]})
        elif link["to"] == entity_id:
            neighbour = case.get_entity(link["from"])
            if neighbour is not None:
                dependents.append({"entity": neighbour, "type": link["type"]})
    lost = list(entity.get("attrs", {}).get(LOST, []))
    return {
        "entity": entity,
        "sources": sources,
        "lost": lost,
        "dependents": dependents,
        "relations": relations,
        "empty": not sources and not lost and not dependents and not relations,
    }


def derivation_subgraph(case: CaseRepository, entity_id: str) -> dict[str, Any] | None:
    """The transitive ``derived-from`` closure rooted at an entity.

    Walks only the outgoing ``derived-from`` edges (artifact → source) through
    bounded ``links_of`` reads and returns ``{entities, links}`` — the slice the
    Post composer needs to trace a proof back to the original downloaded media it
    was built from, without shipping the whole graph. Returns ``None`` if the
    root entity is gone.
    """
    root = case.get_entity(entity_id)
    if root is None:
        return None
    entities: dict[str, dict[str, Any]] = {entity_id: root}
    links: list[dict[str, Any]] = []
    seen_links: set[str] = set()
    frontier = [entity_id]
    while frontier:
        current = frontier.pop()
        for link in case.links_of(current):
            if link["type"] != DERIVED_FROM or link["from"] != current:
                continue
            if link["id"] not in seen_links:
                seen_links.add(link["id"])
                links.append(link)
            to_id = link["to"]
            if to_id not in entities:
                neighbour = case.get_entity(to_id)
                if neighbour is not None:
                    entities[to_id] = neighbour
                    frontier.append(to_id)
    return {"entities": list(entities.values()), "links": links}


def plan_delete(case: CaseRepository, entity_id: str) -> dict[str, list[dict[str, Any]]]:
    """What deleting ``entity_id`` takes with it, and what it leaves standing.

    ``cascade`` follows ``depends-on`` transitively (a session dies with its
    subject, and anything depending on that session follows) — never through
    ``derived-from``, which is the whole point: outputs outlive their sources.
    ``tombstone`` lists the artifacts that survive with a scar, computed over
    everything about to go, not just the entity that was asked for.

    A Claim that states a tie goes with either of the two things it ties
    (:func:`_ends_a_tie`), as a relation does. One merely about something stays, and
    loses that subject.
    """
    return plan_delete_many(case, [entity_id])


def _ends_a_tie(link: dict[str, Any], claim: dict[str, Any]) -> bool:
    """Whether this connector is one of the two ends a Claim ties together.

    Without it the statement would read as *there is none from that day*, which nobody
    said (``engine/statements.py``).
    """
    if link["type"] not in (ABOUT, JOINS, AT) or claim["type"] != "claim":
        return False
    states = (claim.get("attrs") or {}).get("states")
    if not states:
        return False
    if link["type"] != AT:
        return True
    from . import statements  # the registry is written with this module's verbs

    # `at` is an end only of the ties that have a place for one; anywhere else it says
    # where the statement was seen to be true.
    spec = statements.statement_type(str(states))
    return spec is not None and spec.target == AT


def plan_delete_many(
    case: CaseRepository, entity_ids: list[str], data: dict[str, Any] | None = None
) -> dict[str, list[dict[str, Any]]]:
    """``plan_delete`` over one act that deletes several entities at once.

    The cascade leaves out the targets themselves, and the tombstones leave out
    everything going, so a proof deleted with its source is not listed as scarred.
    ``data`` is a ``snapshot()`` the caller already holds, so a reader that needs
    the graph again does not load it twice.
    """
    data = data if data is not None else case.snapshot()
    by_id = {e["id"]: e for e in data["entities"]}
    targets = list(dict.fromkeys(entity_ids))
    for entity_id in targets:
        if entity_id not in by_id:
            raise CaseError(f"entity '{entity_id}' not found")

    # Indexed once rather than walked per node: a selection of hundreds of rows over a
    # graph of tens of thousands of edges is one pass, not one pass per row.
    holders: dict[str, list[str]] = {}
    for link in data["links"]:
        if link["from"] in by_id and (
            link["type"] in CASCADE_TYPES or _ends_a_tie(link, by_id[link["from"]])
        ):
            holders.setdefault(link["to"], []).append(link["from"])

    doomed = list(targets)
    going = set(targets)
    frontier = list(targets)
    while frontier:
        current = frontier.pop()
        for holder in holders.get(current, []):
            if holder not in going:
                going.add(holder)
                doomed.append(holder)
                frontier.append(holder)

    scarred: list[str] = []
    marked: set[str] = set()
    for link in data["links"]:
        if (
            link["to"] in going
            and link["type"] in TOMBSTONE_TYPES
            and link["from"] not in going
            and link["from"] not in marked
            and link["from"] in by_id
        ):
            marked.add(link["from"])
            scarred.append(link["from"])

    return {
        "cascade": [by_id[i] for i in doomed[len(targets):]],
        "tombstone": [by_id[i] for i in scarred],
    }
