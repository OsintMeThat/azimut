"""Where things live inside a case folder.

One module owns the on-disk shape. Before this, fourteen modules each knew a
piece of it — `workspace.py` built `case.json` and `case.db` by hand, the sqlite
backend guessed the media folder from the database's parent, and the bundle
importer rebuilt the whole tree from string literals. Moving a directory meant
finding all of them.

Everything here takes a case root and returns a path under it. Nothing touches
the filesystem: these are answers to "where would it be", not "is it there".
Creation and traversal guards stay in `Case`, which is the only thing that owns
a real case on disk.

The bundle importer is the reason these take a root rather than a `Case`: it
builds a case shell in a staging directory that is not a case yet.

**The case root belongs to the analyst; `azimut/` belongs to the tool.** A case
folder holds one directory Azimut writes into, and whatever else its owner wants
to keep beside it. Before the wrapper, every directory in a case was ours, so a
folder someone created for their own material either had nowhere to go or
collided with a tool directory — a user-made `notes/` merging into the app's.
One boundary removes the whole class.

Paths inside a case stay relative to the *tool* root: a media is `media/x.png`
in the graph, in a sidecar and in a bundle, whatever the tree above it looks
like. That is what let the wrapper land without rewriting a single stored path,
and what keeps a bundle portable between versions.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path, PurePosixPath, PureWindowsPath

#: What the tool owns inside a case folder. Everything beside it is the
#: analyst's, and Azimut neither reads nor writes there.
TOOL_DIR = "azimut"

# -- what is visible, and what is not ----------------------------------------
#
# Visible means openable and useful in another program: the media themselves,
# the note bodies, a rendered proof, the manifest that says what this folder is.
# Hidden means only Azimut can read it — session specs, post drafts, saved grid
# state, the sidecars, the database.
#
# `media/` used to interleave as many `.azimut.json` sidecars as real files, and
# `exports/` held post drafts rather than exports, so its name lied. Both are
# fixed here.

#: Post drafts. Named for what they are; `exports/` is now free to mean exports.
DRAFTS_DIR = ".drafts"
#: Inspect's per-file work: the frames cut from one video or image, and their edits.
INSPECT_DIR = ".inspect"
#: Collage layouts. The picture a collage exports is a media working file.
COLLAGE_DIR = ".collages"
#: Map plates: a page laid out round the case's maps, and its preview.
MAPPLATE_DIR = ".mapplates"
#: Saved Compare session specs. Their rendered image is a media working file.
COMPARE_DIR = ".compare"
#: Saved Horizon views, each beside the small preview its list shows.
HORIZON_DIR = ".horizon"
# Searches for where a photo was taken, beside the saved views they open.
HORIZON_FINDS_DIR = "finds"
# Saved analyzer zones, follow-ups and runs with their owned input frames.
ANALYSIS_DIR = ".analysis"
#: Saved Grid Search state.
SEARCH_DIR = ".search"
#: Landmarks searches: the photo's clues, the area and what the search found there.
LANDMARKS_DIR = ".landmarks"
#: Libraries: the analyst's own arrangements of the notes, shelf by shelf (`engine/libraries.py`).
LIBRARIES_DIR = ".libraries"
#: Walls: which people and units of the case stand where on one, and its preview.
WALLS_DIR = ".walls"
#: Posts from X or Bluesky kept for a note to draw: each one's words and who posted it,
#: beside a folder holding its profile picture and its videos' stills.
SOCIAL_POSTS_DIR = ".posts"
#: Source and personal map layers, managed through the Layers panel.
LAYERS_DIR = ".layers"
#: The parsed GeoJSON a layer is drawn from. Derived from the snapshot or spec
#: beside it, dropped on delete and rebuilt on demand rather than carried.
LAYER_CACHE_DIR = ".cache"
#: Machinery that belongs to a visible sibling: `media/.meta/` holds sidecars,
#: `proofs/.meta/` holds the editable specs and pasted assets.
META_DIR = ".meta"
#: A note's public texts as its exports printed them, one folder per note
#: (`engine/noteeditions.py`): `notes/.editions/<note id>/<text sha256>.md`.
NOTE_EDITIONS_DIR = ".editions"
#: The case database. Hidden because it is the one file whose loss costs
#: everything, and the one someone deletes to reclaim space.
DATA_DIR = ".data"
#: Where this machine's saves of the case stand (`engine/saves/`): the place they go to, the
#: last one's file list and database, and the hashes already taken. Under `DATA_DIR`.
SAVES_DIR = "saves"
#: Presentation photos imported directly into an entity. They are deliberately
#: outside ``media/``: adding a portrait or logo must not create evidence in the
#: Media Library. The database records their paths and the entity owns them.
ENTITY_IMAGES_DIR = "entity-images"

#: What each plugin keeps of its own in a case (`plugins.PluginHost.case_dir`): `.plugins/<plugin id>/`,
#: made on its first ask, never at a case's birth. It lives and dies with the case, and stays out of bundles.
PLUGINS_DIR = ".plugins"

#: Content directories, in birth order. The trash is deliberately not one of
#: them — see `TRASH_DIR`.
CASE_SUBDIRS = (
    "media",
    "notes",
    "sheets",
    "proofs",
    "exports",
    DRAFTS_DIR,
    INSPECT_DIR,
    COLLAGE_DIR,
    COMPARE_DIR,
    HORIZON_DIR,
    ANALYSIS_DIR,
    SEARCH_DIR,
    LAYERS_DIR,
    MAPPLATE_DIR,
    SOCIAL_POSTS_DIR,
    LANDMARKS_DIR,
    LIBRARIES_DIR,
    WALLS_DIR,
)

#: Deleted artifacts wait here, hidden at the case root. Outside `CASE_SUBDIRS`
#: on purpose: it is not case content, and the bundle leaves it behind.
TRASH_DIR = ".trash"


# -- how long a path may get -------------------------------------------------
#
# Windows refuses a path over 260 characters, and a case is written by a Python
# process *and* read by a bundled ffmpeg subprocess, so relying on the opt-in
# long-path support is relying on someone else's manifest. The app stays inside
# the limit instead.
#
# The budget is one subtraction. Every name below is capped, so the longest path
# a case can ever produce is a constant, and the only variable left is where the
# workspace lives:
#
#     len(workspace root) + IN_CASE_BUDGET <= WINDOWS_MAX_PATH
#
# `tests/test_layout.py` recomputes IN_CASE_BUDGET from these caps and fails if
# a new directory level or a raised cap breaks the sum. Raising one means
# lowering another.

#: Usable length of a Windows path (260 counts the null terminator).
WINDOWS_MAX_PATH = 259

#: The case folder's own name. Uncapped until the budget was computed, which
#: made a long case name enough to break a case on Windows all by itself.
MAX_CASE_SLUG = 48

#: A media filename, extension included. The visible title is its stem, so both
#: are shortened together rather than allowed to drift.
MAX_MEDIA_NAME = 90

#: The stem of anything the analyst saves under a name — notes, proofs, inspect
#: work, collages, post drafts. Mirrored in `frontend/src/lib/naming.js`.
MAX_SLUG = 68

#: A note's filing folder: total path length, and how deep it may nest.
MAX_FOLDER_PATH = 40
MAX_FOLDER_DEPTH = 4

#: The scratch directory one download works in. A full uuid4 hex bought nothing
#: but 20 characters of the budget.
DOWNLOAD_ID_LENGTH = 12

#: The deepest path a permanent case can hold, counted from the directory that
#: holds the case folder. A constant, because every name inside it is capped.
#:
#: It lives here rather than only in the test that proves it because choosing a
#: workspace root has to enforce it: a folder the analyst picks is the last
#: variable left in the subtraction, and refusing it at that moment is the only
#: place the limit can be explained. `tests/test_layout.py` rebuilds both numbers
#: from the caps and the real directory names, so a new directory level or a
#: raised cap fails there rather than at write time on someone's machine.
IN_CASE_BUDGET = 174

#: The same for a scratch case, which pays for the `.azimut/scratch/` prefix but
#: spends less on its own name: a short generated id rather than a case slug.
IN_SCRATCH_BUDGET = 160


def room_for_workspace_root() -> int:
    """How long a workspace root may be before a case inside it can break.

    The separator between the root and the case folder is counted here, so a
    caller compares this against `len(str(root))` and nothing else.
    """
    return WINDOWS_MAX_PATH - 1 - max(IN_CASE_BUDGET, IN_SCRATCH_BUDGET)


def root_overflow(root: Path | str) -> int:
    """Characters by which *root* is too long to hold cases, 0 when it fits."""
    return max(0, len(str(root)) - room_for_workspace_root())


# -- the note left at the case root ------------------------------------------
#
# The boundary above only works if the person opening the folder knows it is
# there. Hidden directories and a wrapper make damage unlikely; a sentence
# saying which half is theirs is what makes it unnecessary. It is also the
# cheapest part of the whole design.

README_NAME = "README.txt"

#: Built from the constants above so a renamed directory cannot leave the note
#: describing a tree that no longer exists.
README_TEXT = f"""This folder is an Azimut case.

  {TOOL_DIR}/     Azimut's files.
  everything else here is yours.

Azimut does not read your folders, index them or clean them up. They travel
with the case when you export it.

Three things worth knowing:

  Do not move or rename anything inside {TOOL_DIR}/ while Azimut is running.
  Do not name a folder "{TOOL_DIR}" here. Windows would merge it with ours.
  Keep folder names short. A full path over 260 characters breaks on Windows.

To move this case, move the whole folder. To send it somewhere, export it
from Azimut instead of zipping this one: the export is checksummed, and it
can carry a password.
"""


def readme(root: Path) -> Path:
    return root / README_NAME


def is_tool_dir(name: str) -> bool:
    """Whether a case-root entry name is the tool's own, or collides with it.

    Case-folded because Windows and macOS are case-insensitive: an `Azimut/`
    the analyst creates sits beside ours on Linux and merges into it there. The
    bundle refuses to carry one, and the doctor reports one it finds.
    """
    return name.casefold() == TOOL_DIR


_INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
#: Formatting characters a name brings along unseen when it is pasted, beside Arabic
#: or Hebrew text above all: the bidi marks, embeddings and isolates (a proof was saved
#: as ``7H45MFQC+QR`` and a U+2069), the zero-width space, the word joiner and the
#: invisible operators, the soft hyphen and the byte-order mark. Two names that read
#: the same must be one name (frontend `lib/naming.js` mirrors it).
_INVISIBLE = re.compile("[\u00ad\u061c\u180e\u200b\u200e\u200f\u202a-\u202e\u2060-\u2064\u2066-\u206f\ufeff]")
#: A zero-width joiner or non-joiner that joins nothing, at either end of a word. One
#: inside a word stays: it builds an emoji sequence, or shapes a Persian word.
_LOOSE_JOINER = re.compile("(?<!\\S)[\u200c\u200d]+|[\u200c\u200d]+(?!\\S)")
_WINDOWS_RESERVED = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"com{number}" for number in range(1, 10)]
    + [f"lpt{number}" for number in range(1, 10)]
)
#: Control characters, line breaks among them: never part of a one-line title.
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
#: The longest title the analyst can type, as the routes that take one bound it.
MAX_TITLE = 300


#: What a proof and a post are called until the analyst names them (frontend
#: `lib/naming.js` NAME_PREFIX): "Proof 3", "Post 41". A name of that shape is the
#: file's, never shown as the item's name, which reads as its label instead.
DEFAULT_PREFIX = {"proof": "Proof", "draft": "Post"}


def is_default_name(name: str | None, kind: str) -> bool:
    """Whether `name` is one the app gave rather than one the analyst typed."""
    return re.fullmatch(rf"{DEFAULT_PREFIX[kind]} \d+", (name or "").strip()) is not None


def slugify(text: str | None, fallback: str, *, limit: int = MAX_SLUG) -> str:
    """A human-readable, cross-platform filename stem, for a name being given.

    The historical function name stays because every save route already shares
    it, but the result is no longer a URL slug. The filesystem stem is the name
    Azimut shows, so case, spaces and Unicode survive. Only characters Windows
    forbids are replaced, and the invisible ones a paste brings along dropped
    (`_INVISIBLE`). The returned value is the canonical visible name.

    A name that already stands on disk is found with `existing_stem` instead: a
    file saved before names were cleaned keeps its invisible characters, and
    cleaning the lookup would miss it and file a second copy beside it.
    """
    return _stem(text, fallback, limit=limit, clean=True)


def clean_title(text: str | None, fallback: str, *, limit: int = MAX_TITLE) -> str:
    """A title as the analyst typed it, for a note whose file is named after it.

    A note's title holds what a file name cannot (`Map: the front by day`, `Before/after`,
    `Who pays?`): its file is `slugify` of it, and the title keeps its own characters.
    Only what no title should hold goes: the invisible characters a paste brings along,
    control characters and line breaks, and runs of spaces, which become one.
    """
    value = unicodedata.normalize("NFC", str(text or ""))
    value = _LOOSE_JOINER.sub("", _INVISIBLE.sub("", value))
    value = re.sub(r"\s+", " ", _CONTROL.sub(" ", value)).strip()[:limit].rstrip()
    return value or fallback


def existing_stem(name: str | None, fallback: str, *, limit: int = MAX_SLUG) -> str:
    """The stem of something already saved, from the name the app knows it by.

    `slugify` without the cleaning of invisible characters, so a record saved under
    one is still found by its name, and its next save under that name moves it to
    the clean one. Still replaces what Windows forbids, so a name sent by a request
    never climbs out of its folder.
    """
    return _stem(name, fallback, limit=limit, clean=False)


def _stem(text: str | None, fallback: str, *, limit: int, clean: bool) -> str:
    value = unicodedata.normalize("NFC", str(text or ""))
    if clean:
        value = _LOOSE_JOINER.sub("", _INVISIBLE.sub("", value))
    value = re.sub(r"\s+", " ", value).strip()
    value = _INVALID_NAME.sub("_", value).strip(" .")
    while ".." in value:
        value = value.replace("..", "_")
    value = value[:limit].rstrip(" .")
    if not value:
        value = fallback[:limit].rstrip(" .") or "file"
    if value.split(".", 1)[0].casefold() in _WINDOWS_RESERVED:
        value = f"_{value}"[:limit].rstrip(" .")
    return value


def free_stem(taken: set[str], title: str | None, fallback: str) -> str:
    """`title` as a filename stem, numbered past whatever `taken` already holds.

    `taken` is casefolded: two stems differing only by case are one file on Windows
    and macOS, and a bundle refuses the pair.
    """
    base = slugify(title, fallback)
    if base.casefold() not in taken:
        return base
    n = 2
    while True:
        suffix = f" {n}"
        candidate = slugify(f"{base[: MAX_SLUG - len(suffix)]}{suffix}", fallback)
        if candidate.casefold() not in taken:
            return candidate
        n += 1


def visible_filename(title: str | None, suffix: str, fallback: str = "file", *, existing: bool = False) -> str:
    """Canonical visible filename for ``title`` while preserving ``suffix``.

    ``existing`` is a name the file already has, read by `existing_stem`.
    """
    clean_suffix = suffix if suffix.startswith(".") else f".{suffix}" if suffix else ""
    stem_limit = max(1, MAX_MEDIA_NAME - len(clean_suffix))
    stem = (existing_stem if existing else slugify)(title, fallback, limit=stem_limit)
    return f"{stem}{clean_suffix}"


#: Characters a case folder's name may not hold, on top of everything `slugify`
#: already replaces: the folder name *is* the case id, and the id travels in a
#: URL path, where `#` cuts the rest off and `%` opens an escape. A generated
#: slug never contains either; a folder the analyst named can.
URL_HOSTILE_CHARS = "#%"

#: The same rule spelled for a person, so the message and the check cannot drift.
UNUSABLE_NAME_CHARS = '\\ / : * ? " < > | # %'


def names_one_child(name: str) -> bool:
    """Whether ``name`` addresses one directory entry and cannot climb out of it.

    Asked of both path flavours rather than the host's, because the two disagree
    about exactly the string an attacker sends: ``..\\case.json`` is a traversal
    on Windows and an ordinary filename on Linux. A guard that only consulted the
    running machine's `pathlib` would make the Windows binary the one place the
    rule does not hold, and the suite — which runs on Linux too — would never see
    it (`tests/test_regressions.py`).
    """
    if not name or name in {".", ".."}:
        return False
    return name == PurePosixPath(name).name == PureWindowsPath(name).name


def case_folder_name(name: str | None, fallback: str = "case", *, existing: bool = False) -> str:
    """The folder name a case is given, out of the name the analyst typed.

    `slugify` is this repo's naming rule and answers most of it: the folder is
    the name Azimut shows, so case, spaces and Unicode survive and only what
    Windows refuses is replaced. A case folder carries one rule more, because
    its name *is* the case id and the id travels in a URL path, so
    `URL_HOSTILE_CHARS` go as well. ``existing`` reads a folder already there by
    `existing_stem`'s rule, which keeps the invisible characters it holds.

    Held to `MAX_CASE_SLUG`, which the path budget above is computed from.
    """
    value = str(name or "")
    for char in URL_HOSTILE_CHARS:
        value = value.replace(char, "_")
    return (existing_stem if existing else slugify)(value, fallback, limit=MAX_CASE_SLUG)


def usable_case_name(name: str) -> bool:
    """Whether a folder can hold a case under the name it already has.

    A case made in the app is named by `Case.create`, which runs whatever was
    typed through `case_folder_name`. A folder the analyst made themselves
    arrives already named, and adopting it must not rename it — so the name has
    to clear on its own the bar a generated one clears by construction.

    Which is exactly this question: is the name already its own answer? Asking it
    that way is what keeps the folder Azimut names and the folder the analyst
    named under one rule, with no second spelling to drift from. Compared against
    the composed form because macOS hands back decomposed names from a directory
    listing, and "Café" is not two different folders.
    """
    if not name or name in {".", ".."}:
        return False
    # adopting a folder renames nothing, so an invisible character it holds is no reason to refuse it
    return case_folder_name(name, existing=True) == unicodedata.normalize("NFC", name)


class LayoutError(ValueError):
    """A name that is not part of the case layout."""


def tool_root(root: Path) -> Path:
    """The directory Azimut owns inside a case folder.

    Every other answer in this module is relative to this one, so the wrapper is
    one join rather than a prefix repeated everywhere.
    """
    return root / TOOL_DIR


def manifest(root: Path) -> Path:
    """The case manifest, and the file that makes a directory a case.

    Stays visible at the tool root while the database goes into `.data/`. It is
    small, readable, and it is what identifies the folder — the doctor finds a
    case renamed from outside by reading it. Hiding it would also mean a second
    migration keyed on the filesystem, since nothing could read the schema that
    says to run it.
    """
    return tool_root(root) / "case.json"


def data_dir(root: Path) -> Path:
    return tool_root(root) / DATA_DIR


def database(root: Path) -> Path:
    """The case database: entities, links, folders, jobs and the trash journal."""
    return data_dir(root) / "case.db"


def entity_images(root: Path) -> Path:
    """Private presentation photos imported directly into entity details."""
    return data_dir(root) / ENTITY_IMAGES_DIR


def entity_image_thumbs(root: Path) -> Path:
    """Bounded previews for direct entity photos."""
    return entity_images(root) / ".thumbs"


def entity_image_rel(image_id: str, suffix: str) -> str:
    return f"{DATA_DIR}/{ENTITY_IMAGES_DIR}/{image_id}{suffix}"


def entity_image_thumb_rel(image_id: str, suffix: str) -> str:
    return f"{DATA_DIR}/{ENTITY_IMAGES_DIR}/.thumbs/{image_id}{suffix}"


def notes_file(root: Path) -> Path:
    """The case's free-form scratchpad."""
    return tool_root(root) / "notes.md"


def subdir(root: Path, name: str) -> Path:
    """One content directory, refusing a name that is not part of the layout."""
    if name not in CASE_SUBDIRS:
        raise LayoutError(f"unknown case subdir '{name}'")
    return tool_root(root) / name


def media(root: Path) -> Path:
    """The media directory. Named because several callers need it without
    wanting the string."""
    return subdir(root, "media")


def notes(root: Path) -> Path:
    """The note bodies directory."""
    return subdir(root, "notes")


def trash(root: Path) -> Path:
    return tool_root(root) / TRASH_DIR


# -- case-relative paths -----------------------------------------------------
#
# What the graph stores, what a sidecar records and what a bundle names. They
# are built here so a directory rename is one edit, not thirty.


def sidecar_rel(media_rel: str) -> str:
    """A media's sidecar, out of the way in `media/.meta/`.

    It used to sit beside the file as `<name>.azimut.json`, which put one JSON
    file in the listing for every real one. It still travels with the case, and
    it is still what rebuilds the index when the database is gone.
    """
    return f"media/{META_DIR}/{PurePosixPath(media_rel).name}.json"


def proof_spec_rel(name: str) -> str:
    """The editable spec behind a proof. Internal, unlike the PNG it renders."""
    return f"proofs/{META_DIR}/{name}.json"


def proof_export_rel(name: str) -> str:
    """The rendered proof, which is the whole point of the folder."""
    return f"proofs/{name}.png"


def proof_assets_rel(name: str) -> str:
    """Images pasted into one proof, kept with its spec."""
    return f"proofs/{META_DIR}/{name}.assets"


def note_rel(folder: str, name: str) -> str:
    """A note body, mirroring the notebook's filing tree.

    Notes were named after their entity id — visible in `notes/` and illegible,
    the cost of being in the way without the benefit of being readable. They now
    follow the rule every other document already obeys (`api/naming.py`): the
    name is the filename.

    The folder is mirrored rather than flattened because notes are the only
    document type with a filing tree, and flat storage would make two notes
    called "Summary" in two different folders illegal — which guts the feature
    at the exact moment an analyst's workflow is one folder per video. So
    uniqueness is scoped to the folder, not the case.
    """
    # The folders are the catalog's, named as they stand there: a note filed in one
    # lands beside the notes filed in it before.
    parts = [
        existing_stem(segment, "folder") for segment in folder.split("/") if segment.strip()
    ]
    return "/".join(["notes", *parts, f"{name}.md"])


def note_editions_rel(owner: str) -> str:
    """The folder a note's kept public texts live in, named after the note's id rather
    than its file, so a rename or a refiling leaves it where it is. The case notes,
    which have no entity, keep theirs under `case`."""
    return f"notes/{NOTE_EDITIONS_DIR}/{owner}"


def note_edition_text_rel(owner: str, text_sha256: str) -> str:
    """One kept public text, named after its SHA-256 (`text_sha256` in the record)."""
    return f"{note_editions_rel(owner)}/{text_sha256}.md"


def sheet_rel(name: str) -> str:
    """A sheet's table, and deliberately a real CSV in a visible folder.

    The file *is* the sheet: it opens in any spreadsheet, it travels in the bundle
    as itself, and a case that outlives the app keeps a readable table rather than
    rows locked in a database. Flat, like proofs and drafts — sheets have no filing
    tree of their own, so uniqueness is scoped to the case.
    """
    return f"sheets/{name}.csv"


def sheet_meta_rel(name: str) -> str:
    """What the grid remembers about a sheet, beside it and out of the way.

    Column widths, hidden columns, the sort, row colours and the entity each cell
    points at. None of it belongs in the CSV: a width is not a finding, and a
    column of internal ids in a file handed to someone else is noise. What *is* a
    finding — a status, a note, a verdict — is a column of the table itself.
    """
    return f"sheets/{META_DIR}/{name}.json"


def draft_rel(name: str) -> str:
    return f"{DRAFTS_DIR}/{name}.json"


def social_post_rel(name: str) -> str:
    """A post from X or Bluesky as the case keeps it (`engine/socialposts.py`)."""
    return f"{SOCIAL_POSTS_DIR}/{name}.json"


def social_post_files_rel(name: str) -> str:
    """The pictures a kept post owns: its author's profile picture and its videos' stills.
    Its own pictures and videos are media of the case."""
    return f"{SOCIAL_POSTS_DIR}/{name}.files"


def session_rel(name: str) -> str:
    return f"{INSPECT_DIR}/{name}.json"


def session_osa_rel(name: str) -> str:
    """The proof pictures of the geolocations imported onto a file's scenes, kept with
    its work (`engine/osaimport.py`), each named by its own hash like a proof's asset."""
    return f"{INSPECT_DIR}/{name}.osa"


def legacy_session_rel(name: str) -> str:
    """A pre-0.3.1 session exactly as it was, kept by the merge that replaced it."""
    return f"{INSPECT_DIR}/.v1/{name}.json"


def collage_rel(name: str) -> str:
    return f"{COLLAGE_DIR}/{name}.json"


def collage_thumb_rel(name: str) -> str:
    """The preview the collage list shows, drawn by the browser from the open layout."""
    return f"{COLLAGE_DIR}/{name}.webp"


def map_plate_rel(name: str) -> str:
    return f"{MAPPLATE_DIR}/{name}.json"


def map_plate_thumb_rel(name: str) -> str:
    """The preview the saved work lists show, drawn by the browser at each save."""
    return f"{MAPPLATE_DIR}/{name}.webp"


def compare_session_rel(name: str) -> str:
    return f"{COMPARE_DIR}/{name}.json"


def horizon_view_rel(name: str) -> str:
    return f"{HORIZON_DIR}/{name}.json"


def horizon_thumb_rel(name: str) -> str:
    """The preview the saved work lists show, drawn by the browser at each save."""
    return f"{HORIZON_DIR}/{name}.webp"


def horizon_find_rel(name: str) -> str:
    """A search for where a photo was taken: what was asked, how far it got, what it found."""
    return f"{HORIZON_DIR}/{HORIZON_FINDS_DIR}/{name}.json"


def horizon_work_rel() -> str:
    """The work on Horizon's bench, kept as it is made so a reload brings it back.

    One per case and never a view: the leading dot is one no view's name keeps
    (`slugify` strips it), so the views listed beside it never read it as one.
    """
    return f"{HORIZON_DIR}/.work.json"


def landmark_search_rel(name: str) -> str:
    """A Landmarks search: the photo's clues, the area and what the search found there."""
    return f"{LANDMARKS_DIR}/{name}.json"


def library_rel(stem: str) -> str:
    """A library: its shelves and the notes on them, under a stem drawn once (`engine/libraries.py`)."""
    return f"{LIBRARIES_DIR}/{stem}.json"


def wall_rel(name: str) -> str:
    """A wall's layout: the cards and where they lie, never a fact (`engine/walls.py`)."""
    return f"{WALLS_DIR}/{name}.json"


def wall_thumb_rel(name: str) -> str:
    """The preview the walls' list shows, drawn by the browser."""
    return f"{WALLS_DIR}/{name}.webp"


def analysis_rel(kind: str, ident: str) -> str:
    """One Detect record: an area, a zone set, a routine or a run."""
    return f"{ANALYSIS_DIR}/{kind}-{ident}.json"


def analysis_assets_rel(name: str) -> str:
    return f"{ANALYSIS_DIR}/{name}.assets"


def analysis_asset_rel(run_id: str, key: str) -> str:
    """One frame a run read, kept as its evidence under the run's own folder."""
    return f"{analysis_assets_rel(f'runs-{run_id}')}/{key}.png"


def grid_rel(name: str) -> str:
    return f"{SEARCH_DIR}/{name}.json"


def layer_spec_rel(name: str) -> str:
    """What a map layer is: where it came from, how it refreshes, how it draws."""
    return f"{LAYERS_DIR}/{name}.json"


def layer_snapshot_rel(name: str) -> str:
    """The bytes as they arrived, under one extension whatever the format.

    The original filename and media type are recorded in the spec instead. A
    snapshot named after its source would collide with the spec the moment a
    GeoJSON arrived as `.json`, and the suffix is the one thing about the file
    that nothing reads: the format is sniffed from the bytes.
    """
    return f"{LAYERS_DIR}/{name}.src"


def layer_icons_rel(name: str) -> str:
    """The source's own pictograms, composed once and stored beside the snapshot.

    A zip rather than a directory: a layer owns one more path whatever the number
    of icons in it, so the Trash moves one thing, the bundle carries one thing,
    and a My Maps with forty styles costs the path budget the same as one with
    two.
    """
    return f"{LAYERS_DIR}/{name}.icons"


def layer_cache_rel(name: str) -> str:
    """Drawing rebuilt from a source snapshot or the spec's working collection."""
    return f"{LAYERS_DIR}/{LAYER_CACHE_DIR}/{name}.geojson"


def content_dirs(root: Path) -> tuple[Path, ...]:
    """Every directory a case is born with.

    The `.meta/` pair is in here so a case's birth state already has the shape
    its first sidecar or proof spec would create — otherwise emptying a case
    would not return it to the state it was born in, which is a gate the repo
    keeps green (`tests/test_artifacts.py`).
    """
    dirs = [tool_root(root) / name for name in CASE_SUBDIRS]
    dirs += [
        media(root) / META_DIR,
        subdir(root, "proofs") / META_DIR,
        subdir(root, "sheets") / META_DIR,
        # Born for the same reason: a derived cache created on first use would
        # otherwise be one path an emptied case holds and a new one does not.
        subdir(root, LAYERS_DIR) / LAYER_CACHE_DIR,
        subdir(root, HORIZON_DIR) / HORIZON_FINDS_DIR,
    ]
    return tuple(dirs)


def plugins_dir(root: Path) -> Path:
    """Where the plugins keep their own folders in a case (`PLUGINS_DIR`)."""
    return tool_root(root) / PLUGINS_DIR


def hidden_dirs(root: Path) -> tuple[Path, ...]:
    """The directories a leading dot is supposed to keep out of the way.

    Windows hides by attribute rather than by name, and an attribute only
    travels with the directory it was set on: a case that arrives by any route
    other than being born here — a workspace copied to another machine, a folder
    restored from a backup — has these in plain view. Whoever opens a case walks
    this list and puts the attribute back.

    The regenerable caches under `media/` are not in it. They are re-created
    through `ensure_dir` on the next thumbnail or download, which hides them
    again by itself.
    """
    dirs = [path for path in content_dirs(root) if path.name.startswith(".")]
    return (data_dir(root), trash(root), plugins_dir(root), *dirs)


def unwrapped_manifest(root: Path) -> Path:
    """Where the manifest sat before the case gained its `azimut/` wrapper.

    Its presence is the whole signal for the schema-5 migration: a case folder
    with a manifest at its own root has not been wrapped yet.
    """
    return root / "case.json"


#: What an unwrapped case holds at its own root, and therefore all the wrapper
#: migration may move. Anything else there was put by the analyst and stays
#: where they left it — sweeping someone's folder into `azimut/` would be the
#: exact opposite of what the wrapper is for. Names only: this module does not
#: read the filesystem, the caller checks what exists.
#: Spelled out rather than derived from `CASE_SUBDIRS`: this is the shape of a
#: case *before* the wrapper, and it must not follow the current layout as that
#: keeps moving. `inspect/` and `search/` were still visible back then.
UNWRAPPED_ENTRIES = (
    "case.db",
    "notes.md",
    TRASH_DIR,
    "media",
    "notes",
    "proofs",
    "exports",
    "inspect",
    "search",
)

#: Migration backups (`case.pre-migrate-v2.json`), which are ours too.
UNWRAPPED_BACKUP_GLOB = "case.*.json"

#: Where the machinery sat before it was hidden, for the migration that moves
#: it. Old shapes are named here rather than spelled out at the call site, so
#: `tests/test_layout.py`'s guard stays meaningful: nothing else in the app may
#: build these paths.
PRE_HIDDEN_DB = "case.db"
PRE_HIDDEN_SIDECAR_SUFFIX = ".azimut.json"
PRE_HIDDEN_DIRS = {"inspect": INSPECT_DIR, "search": SEARCH_DIR, "exports": DRAFTS_DIR}


def needs_wrapper(root: Path) -> bool:
    """Whether this case folder still holds the tool's files at its own root."""
    return not manifest(root).is_file() and unwrapped_manifest(root).is_file()


def is_case(root: Path) -> bool:
    """Whether this directory holds a case, wrapped or not.

    Cases are found by their manifest, never by folder name, so a case renamed
    from outside is still found. An unwrapped case answers yes as well, or it
    could never be opened to be migrated.
    """
    return manifest(root).is_file() or unwrapped_manifest(root).is_file()


#: Left at the root of a folder a bundle import is building: the new case's shell, its
#: staging folder, and the shell set aside at the swap. Such a folder is not a case
#: yet, so the switcher and the folders to adopt leave it out, and a start that finds
#: one left behind by a crash removes it (`engine/bundles.sweep_scaffolds`).
IMPORT_SCAFFOLD = ".azimut-importing"


def is_import_scaffold(root: Path) -> bool:
    return (root / IMPORT_SCAFFOLD).is_file()


def mark_import_scaffold(root: Path) -> None:
    (root / IMPORT_SCAFFOLD).write_bytes(b"")


def unmark_import_scaffold(root: Path) -> None:
    (root / IMPORT_SCAFFOLD).unlink(missing_ok=True)


def extracted_database(root: Path) -> Path:
    """The case database in a freshly extracted bundle, whatever its vintage.

    A bundle written before the machinery was hidden carries `case.db` at the
    tool root, and the folder migration moves it into `.data/` the first time
    the case is opened. The import has to read the database *before* that, to
    stamp the destination's name into it, so it needs the old address too.
    """
    current = database(root)
    return current if current.is_file() else tool_root(root) / PRE_HIDDEN_DB
