/**
 * A library: the analyst's own order to read a case's notes in (`engine/libraries.py`).
 *
 * Shelves hold notes, by hand (`notes`) or because they follow a folder of the case
 * (`follows`), less the folder's notes taken off them (`hidden`), and shelves nest
 * (`shelves`). A note may stand on several shelves; the reading order takes it once,
 * where it first stands. A library only points at notes: nothing here writes a note.
 *
 * **Folders** is the library the case's own folders make, drawn from the notes index and
 * never kept: the Notebook reads a case on its first day with nothing arranged.
 *
 * Every function is pure. The ones that change a library change the copy they are
 * given (`clone` first), which the Notebook then saves whole.
 */

export const FOLDERS = 'folders';
/** The notes the case itself holds, born with it: always on Folders' first shelf. */
export const CASE_NOTES = 'case';
export const COLOURS = ['#e8a33d', '#3fb6a8', '#9b7be0', '#5aa9e6', '#e0708a', '#c9a46a', '#6cbf6c', '#8a96a8'];
/** As the server bounds them (`engine/libraries.py`). */
export const MAX_DEPTH = 4;
export const MAX_SHELVES = 300;
export const MAX_TITLE = 120;
export const MAX_DESCRIPTION = 500;

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
export const byTitle = (a, b) => collator.compare(a, b);

/**
 * How a folder's notes are ordered, here and in a library's export (`engine/libraries.title_key`),
 * so the two read them in one order: accents, case and punctuation left out, a run of digits
 * read as its number ("10. Fishing" after "9. Wines", "« Le port »" with the P).
 */
export function titleKey(title) {
  const folded = String(title ?? '').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, '').split(/\s+/u).filter(Boolean).join(' ');
  // a number kept as its digits after its length, as `engine/libraries.title_key` does: a long one is never rounded
  return folded.split(/([0-9]+)/).filter(Boolean).map((part) => {
    if (!/^[0-9]+$/.test(part)) return [1, part];
    const number = part.replace(/^0+/, '') || '0';
    return [0, number.length, number];
  });
}

function compareKeys(a, b) {
  for (let at = 0; at < Math.min(a.length, b.length); at++) {
    for (let part = 0; part < Math.min(a[at].length, b[at].length); part++) {
      if (a[at][part] < b[at][part]) return -1;
      if (a[at][part] > b[at][part]) return 1;
    }
  }
  return a.length - b.length;
}

/** Two notes in the order of their titles (`titleKey`), two titles alike by id. */
export const byNoteTitle = (a, b) => compareKeys(titleKey(a.title), titleKey(b.title)) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

export function leaf(path) {
  return String(path ?? '').split('/').pop();
}

/** Each folder's notes, as the notes index lists them, in the order of their titles. */
export function notesByFolder(rows) {
  const folders = new Map();
  for (const row of rows ?? []) {
    if (!row?.id || row.id === CASE_NOTES) continue;
    const folder = row.folder ?? '';
    if (!folders.has(folder)) folders.set(folder, []);
    folders.get(folder).push(row);
  }
  const ids = new Map();
  for (const [folder, list] of folders) ids.set(folder, list.sort(byNoteTitle).map((row) => row.id));
  return ids;
}

/** Every folder the notes stand in, and the folders above them, sorted. */
export function folderPaths(rows) {
  const paths = new Set();
  for (const row of rows ?? []) {
    const parts = String(row?.folder ?? '').split('/').filter(Boolean);
    for (let depth = 1; depth <= parts.length; depth++) paths.add(parts.slice(0, depth).join('/'));
  }
  return [...paths].sort(byTitle);
}

/** The folders right inside `path` ('' for the top level). */
export function childFolders(paths, path) {
  return paths.filter((folder) => (path
    ? folder.startsWith(`${path}/`) && !folder.slice(path.length + 1).includes('/')
    : !folder.includes('/')));
}

/** The notes a shelf shows, in order: its own, then its folder's it does not hold, less the hidden. */
export function shelfIds(shelf, folders, known = null) {
  const hidden = new Set(shelf?.hidden ?? []);
  const out = (shelf?.notes ?? []).filter((id) => !hidden.has(id) && (!known || known.has(id)));
  if (shelf?.follows) {
    const seen = new Set(out);
    for (const id of folders.get(shelf.follows) ?? []) if (!hidden.has(id) && !seen.has(id)) out.push(id);
  }
  return [...new Set(out)];
}

/** Every shelf, each before the shelves inside it: `fn(shelf, depth, parent, list)`. */
export function walk(shelves, fn, depth = 0, parent = null) {
  for (const shelf of shelves ?? []) {
    fn(shelf, depth, parent, shelves);
    walk(shelf.shelves, fn, depth + 1, shelf);
  }
}

/** The shelf of this id, with the list it stands in and the shelf it stands inside. */
export function findShelf(library, id) {
  let hit = null;
  walk(library?.shelves, (shelf, depth, parent, list) => { if (!hit && shelf.id === id) hit = { shelf, list, parent, depth }; });
  return hit;
}

/** The shelves from the top down to this one, itself included. */
export function shelfPath(library, id) {
  const path = [];
  let hit = findShelf(library, id);
  while (hit) {
    path.unshift(hit.shelf);
    hit = hit.parent ? findShelf(library, hit.parent.id) : null;
  }
  return path;
}

/** Each note the library holds once, `{ id, shelf }`, in the order it is read. */
export function readingOrder(library, folders, known = null) {
  const order = [];
  const seen = new Set();
  walk(library?.shelves, (shelf) => {
    for (const id of shelfIds(shelf, folders, known)) {
      if (seen.has(id)) continue;
      seen.add(id);
      order.push({ id, shelf });
    }
  });
  return order;
}

/** The shelf each note first stands on. */
export function placed(library, folders, known = null) {
  return new Map(readingOrder(library, folders, known).map(({ id, shelf }) => [id, shelf]));
}

/** A shelf's notes and its inner shelves' notes, each once. */
export function deepIds(shelf, folders, known = null) {
  const out = new Set(shelfIds(shelf, folders, known));
  walk(shelf?.shelves, (inner) => { for (const id of shelfIds(inner, folders, known)) out.add(id); });
  return [...out];
}

/**
 * The notes to file: written since the library was made, on none of its shelves and
 * not left out. Folders has none, since every note stands in a folder or at the top.
 */
export function toFile(library, rows, folders) {
  if (!library || library.id === FOLDERS) return [];
  const made = String(library.created_at ?? '');
  const known = new Set((rows ?? []).map((row) => row.id));
  const on = placed(library, folders, known);
  const out = new Set(library.left_out ?? []);
  return (rows ?? [])
    .filter((row) => row.id !== CASE_NOTES && row.created_at && made && String(row.created_at) > made)
    .filter((row) => !on.has(row.id) && !out.has(row.id))
    .map((row) => row.id);
}

export function newShelfId() {
  return `s${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
}

/** A shelf following a folder, and a shelf inside it for each folder inside that one. */
export function folderShelf(path, colour, paths, name = '') {
  return {
    id: newShelfId(), name: name || leaf(path) || 'Top level', colour, follows: path, notes: [], hidden: [],
    shelves: childFolders(paths, path).map((inner) => folderShelf(inner, colour, paths)),
  };
}

/**
 * Shelves cut to what a library holds: `MAX_DEPTH` levels counted from `depth`, and `room`
 * shelves, the shallow ones kept first. A shelf that does not fit is folded into the one it
 * stands in, its notes put there by hand after that shelf's own, so no note is lost (a shelf
 * left over at the top folds into the last one kept). Changes the shelves in place and returns
 * how many were folded.
 */
export function fitShelves(shelves, folders, { depth = 0, room = MAX_SHELVES } = {}) {
  const kept = new Set();
  let level = (shelves ?? []).map((shelf) => ({ shelf, depth }));
  let left = room;
  while (level.length) {
    const next = [];
    for (const { shelf, depth: at } of level) {
      if (left <= 0 || at >= MAX_DEPTH) continue;
      kept.add(shelf);
      left -= 1;
      for (const inner of shelf.shelves ?? []) next.push({ shelf: inner, depth: at + 1 });
    }
    level = next;
  }
  let folded = 0;
  const fold = (into, gone) => {
    const ids = shelfIds(into, folders);
    for (const shelf of gone) {
      walk([shelf], () => { folded += 1; });
      for (const id of deepIds(shelf, folders)) if (!ids.includes(id)) ids.push(id);
    }
    into.notes = ids;
    into.hidden = (into.hidden ?? []).filter((id) => !ids.includes(id));
  };
  walk(shelves, (shelf) => {
    if (!kept.has(shelf)) return;
    const gone = (shelf.shelves ?? []).filter((inner) => !kept.has(inner));
    if (!gone.length) return;
    shelf.shelves = shelf.shelves.filter((inner) => kept.has(inner));
    fold(shelf, gone);
  });
  const top = (shelves ?? []).filter((shelf) => kept.has(shelf));
  const over = (shelves ?? []).filter((shelf) => !kept.has(shelf));
  if (over.length && top.length) {
    fold(top[top.length - 1], over);
    shelves.splice(0, shelves.length, ...top);
  }
  return folded;
}

/** What a toast says of the shelves `fitShelves` folded. */
export function foldedSaid(count) {
  const one = count === 1;
  return `${count} inner folder${one ? '' : 's'} went onto the shelf above as notes: a library nests four deep and holds ${MAX_SHELVES} shelves.`;
}

/**
 * Folders, the library the case's own folders make: the case notes and the unfiled
 * notes first, then a shelf per folder, folders inside as shelves inside.
 */
export function foldersLibrary(rows) {
  const paths = folderPaths(rows);
  const top = (rows ?? []).filter((row) => row.id !== CASE_NOTES && !row.folder);
  const shelves = [];
  if ((rows ?? []).some((row) => row.id === CASE_NOTES) || top.length) {
    shelves.push({ id: 'top', name: 'Top level', colour: COLOURS[0], follows: null, hidden: [], shelves: [],
      notes: [CASE_NOTES, ...top.sort(byNoteTitle).map((row) => row.id)] });
  }
  childFolders(paths, '').forEach((path, index) => {
    const shelf = folderShelf(path, COLOURS[(index + 1) % COLOURS.length], paths);
    // a stable id, so an open shelf stays open as notes come and go
    const settle = (one) => { one.id = `f:${one.follows}`; one.shelves.forEach(settle); };
    settle(shelf);
    shelves.push(shelf);
  });
  return { id: FOLDERS, title: 'Folders', description: 'The notes as their folders hold them.', edition: 'internal',
    builtIn: true, created_at: null, left_out: [], shelves };
}

export function clone(library) {
  return JSON.parse(JSON.stringify(library));
}

export function nextColour(library) {
  const used = new Set((library?.shelves ?? []).map((shelf) => shelf.colour));
  return COLOURS.find((colour) => !used.has(colour)) ?? COLOURS[(library?.shelves?.length ?? 0) % COLOURS.length];
}

export function shelfCount(library) {
  let count = 0;
  walk(library?.shelves, () => { count += 1; });
  return count;
}

/** Whether `inner` stands somewhere inside `outer` (a shelf cannot go inside itself). */
export function isInside(library, outerId, innerId) {
  const outer = findShelf(library, outerId);
  let found = false;
  walk(outer?.shelf.shelves, (shelf) => { if (shelf.id === innerId) found = true; });
  return found;
}

/** Take a note off a shelf: out of its own notes, and hidden from the folder it follows. */
export function takeOff(shelf, id, folders) {
  shelf.notes = (shelf.notes ?? []).filter((one) => one !== id);
  if (shelf.follows && (folders.get(shelf.follows) ?? []).includes(id) && !(shelf.hidden ?? []).includes(id)) {
    shelf.hidden = [...(shelf.hidden ?? []), id];
  }
}

/**
 * Put a note on a shelf, before `ref` (after it with `after`), at its end with no `ref`.
 * The shelf then keeps its whole order by hand, its folder's notes included, so a note
 * dropped between two of them stays there; the folder's later notes still come after.
 */
export function putOn(shelf, id, folders, ref = null, after = false) {
  if (ref === id) return;
  const list = shelfIds(shelf, folders).filter((one) => one !== id);
  let at = ref ? list.indexOf(ref) : list.length;
  if (at < 0) at = list.length;
  else if (ref && after) at += 1;
  list.splice(at, 0, id);
  shelf.notes = list;
  shelf.hidden = (shelf.hidden ?? []).filter((one) => one !== id);
}

/** Move a shelf before or after another, at whatever depth that one stands. */
export function moveShelf(library, id, targetId, after = false) {
  if (id === targetId || isInside(library, id, targetId)) return false;
  const from = findShelf(library, id);
  const to = findShelf(library, targetId);
  if (!from || !to) return false;
  if (to.depth + 1 + depthBelow(from.shelf) > MAX_DEPTH) return false;
  from.list.splice(from.list.indexOf(from.shelf), 1);
  const at = to.list.indexOf(to.shelf);
  to.list.splice(after ? at + 1 : at, 0, from.shelf);
  return true;
}

/** How many levels of shelves stand inside this one. */
export function depthBelow(shelf) {
  let deepest = 0;
  walk(shelf?.shelves, (inner, depth) => { deepest = Math.max(deepest, depth + 1); });
  return deepest;
}

/** What the server keeps of a library (`api/libraries.LibraryIn`). */
export function body(library) {
  const shelf = (one) => ({
    id: one.id, name: String(one.name || 'Shelf').slice(0, MAX_TITLE), colour: one.colour || COLOURS[0],
    follows: one.follows || null, notes: one.notes ?? [], hidden: one.hidden ?? [], shelves: (one.shelves ?? []).map(shelf),
  });
  return {
    title: String(library.title || 'Library').slice(0, MAX_TITLE),
    description: String(library.description ?? '').slice(0, MAX_DESCRIPTION),
    edition: library.edition === 'public' ? 'public' : 'internal',
    left_out: library.left_out ?? [],
    shelves: (library.shelves ?? []).map(shelf),
  };
}

/** For each note, the notes that name it, by title. */
export function citedBy(rows) {
  const titles = new Map((rows ?? []).map((row) => [row.id, row.title]));
  const by = new Map();
  for (const row of rows ?? []) {
    for (const id of row.cites ?? []) {
      if (id === row.id || !titles.has(id)) continue;
      if (!by.has(id)) by.set(id, []);
      by.get(id).push(row.id);
    }
  }
  for (const list of by.values()) list.sort((a, b) => byTitle(titles.get(a), titles.get(b)));
  return by;
}

const FENCE = /^\s*(```|~~~)/;
const HEADING = /^\s{0,3}(#{1,3})\s+(\S.*?)\s*#*\s*$/;

/** A note's first three levels of headings, `{ level, line, text }`, read from its text as it is now. */
export function headingsOf(text) {
  const found = [];
  let fenced = false;
  String(text ?? '').split('\n').forEach((line, index) => {
    if (FENCE.test(line)) { fenced = !fenced; return; }
    if (fenced) return;
    const match = HEADING.exec(line);
    if (!match) return;
    const said = plainWords(match[2]);
    if (said) found.push({ level: match[1].length, line: index, text: said });
  });
  return found;
}

/** A line's words as a reader says them: references by name, no marks. */
export function plainWords(line) {
  return String(line ?? '')
    .replace(/\[\[(?:entity|media):[A-Za-z0-9_-]+\|([^\]]*)\]\](?:\{[^}\n]*\})?/g, '$1')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/(\*\*|__|~~|\*|`)/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/** How long a note takes to read, in minutes, at 230 words a minute. */
export function minutes(words) {
  return Math.max(1, Math.round((Number(words) || 0) / 230));
}

/** A reading time: "12 min", "3 h 05". */
export function duration(words) {
  const total = Math.round((Number(words) || 0) / 230);
  if (total < 60) return `${Math.max(1, total)} min`;
  return `${Math.floor(total / 60)} h ${String(total % 60).padStart(2, '0')}`;
}

/**
 * The titles a shelf lists, less the start every one of them shares up to a ": " or
 * " - " (a dated series repeats it on every line). A shelf of one keeps its title whole,
 * and so does a title the cut would leave empty.
 */
export function shelfTitles(titles) {
  const list = [...(titles ?? [])].map((title) => String(title ?? ''));
  if (list.length < 2) return list;
  let common = list[0];
  for (const title of list) {
    let at = 0;
    while (at < common.length && at < title.length && common[at] === title[at]) at += 1;
    common = common.slice(0, at);
  }
  const cut = Math.max(common.lastIndexOf(': '), common.lastIndexOf(' - '));
  if (cut <= 0) return list;
  const prefix = common.slice(0, cut + 2);
  return list.map((title) => title.slice(prefix.length).trim() || title);
}
