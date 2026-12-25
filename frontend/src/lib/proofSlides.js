/**
 * The slides of a video, as Geo Proof's strip shows them under the canvas.
 *
 * A slide is a proof resting on the video, or a scene of it still to prove. The strip
 * is a view built from the read Inspect's Scenes tab makes
 * (`GET /cases/{id}/scenes?video=`), so nothing here adds a field to a proof or to the
 * Inspect work: the tiles come in clip order and in the colour Inspect's bar gives each
 * scene (`lib/scenes.sceneList`), the abandoned ones last.
 *
 * Moving from one slide to the next saves the one left, through the save Save proof
 * runs. `switchPlan` says when that save is owed, and `slideStyle` is what a new slide
 * keeps of the one before it: the look, never the content.
 */
import { templateFromProof } from './composer.js';
import { ownName } from './naming.js';
import { proofLabel } from './proofList.js';
import { countWords } from './sceneCounts.js';
import { isAbandoned, sceneColorAt, sceneList, sceneMoments, sceneTime, sceneTitle, unplaced } from './scenes.js';

/** What each tile says it is, in the order a scene goes through them. */
export const PROVED = 'proved';
export const NO_PICTURE = 'nopicture';
export const NEW = 'new';
export const TODO = 'todo';
export const PROGRESS = 'progress';
export const GEOLOCATING = 'geolocating';
export const ABANDONED = 'abandoned';

/** A tile's second row, by state. A scene still to prove shows its counts there instead. */
const WORDS = {
  [NO_PICTURE]: 'No picture yet',
  unplaced: 'No place yet',
  [NEW]: 'Not saved',
  saved: 'Saved',
  [ABANDONED]: 'Abandoned',
};

/**
 * The tile of a proof the server listed. One that states no place yet is `unplaced`,
 * a slide still being geolocated, and can be abandoned like a scene; abandoned, it goes
 * greyed to the end with the scenes given up on.
 */
function proofTile(row) {
  const picture = Boolean(row.png);
  const state = isAbandoned(row) ? ABANDONED : picture ? PROVED : NO_PICTURE;
  const open = state !== ABANDONED && unplaced(row);
  const own = ownName(sceneTitle(row), 'proof');
  const time = sceneTime(row);
  return {
    key: row.key,
    kind: 'proof',
    name: row.proof,
    state,
    unplaced: open,
    // the name the analyst gave it, else its time in the clip, which the strip is in the
    // order of; its place and date (`proofLabel`) on hover. `own` is '' for none, for Rename
    title: own || time || proofLabel(row),
    own,
    place: proofLabel(row),
    time,
    words: state === ABANDONED ? WORDS[ABANDONED] : !picture ? WORDS[NO_PICTURE] : open ? WORDS.unplaced : saidBeside(own, time),
    thumb: row.thumb || null,
    color: row.color,
    reason: row.abandoned?.reason ?? '',
    row,
  };
}

/**
 * The tile of a scene still to prove: its label, else its time, and where it stands
 * with its two counts (`lib/sceneCounts.js`), which its `words` say in full.
 */
function draftTile(row, geolocating, thumbOf) {
  const captures = row.captures ?? [];
  const state = isAbandoned(row) ? ABANDONED : row.id === geolocating ? GEOLOCATING : captures.length ? PROGRESS : TODO;
  const time = sceneTime(row);
  const first = captures[0] ? thumbOf?.(captures[0]) ?? null : null;
  return {
    key: row.key,
    kind: 'draft',
    id: row.id,
    state,
    title: row.label || time,
    time,
    words: state === ABANDONED ? WORDS[ABANDONED] : countWords(row, state === GEOLOCATING),
    thumb: state === ABANDONED ? null : first,
    color: row.color,
    reason: row.abandoned?.reason ?? '',
    row,
  };
}

/**
 * The tiles of a video's strip, in strip order: its scenes in clip order, the slide
 * open here when the server does not list it yet, then the abandoned ones.
 *
 * `answer` is what `/scenes` answered, or null. `open` is the slide on screen:
 * `{ started, name, title, draft, thumb, time, page }`, `name` the saved proof's (null
 * before its first save), `draft` the scene the slide takes up (made from it, or found by
 * its frames), whose place it stands in while the server still lists that scene, `time`
 * the time its Scene tab reads, which its tile says rather than the server's older one,
 * and `page` the scene whose page is shown in place of a proof.
 * `thumbOf(path)` is a case file's thumbnail, for a scene's first capture.
 *
 * Each tile: `{ key, kind, state, title, time, words, thumb, color, number, current }`,
 * `kind` a `proof`, a `draft` or the `new` slide not saved yet.
 */
export function slideTiles(answer, open = {}, { thumbOf = null } = {}) {
  const listed = (answer?.scenes ?? []).filter((s) => s && (s.kind === 'proof' || s.kind === 'draft'));
  const ordered = sceneList(listed, listed.filter((s) => s.kind === 'draft'), answer?.taken ?? []);
  const geolocating = answer?.geolocating ?? null;
  const unsaved = open.started && !open.name;
  // the scene the slide open takes up while the server still lists it
  const takes = open.started && open.draft ? ordered.find((row) => row.kind === 'draft' && row.id === open.draft) ?? null : null;
  let placed = false;
  const tiles = ordered.map((row) => {
    if (row.kind === 'proof') {
      if (open.started && open.name && row.proof === open.name) {
        // it stands where the scene it takes up does
        if (takes) return null;
        placed = true;
        return savedTile(open, row, row.color);
      }
      return { ...proofTile(row), current: false };
    }
    // a proof made from this scene, or found in it by its frames, stands where the scene did
    if (row === takes) {
      placed = true;
      if (unsaved) return newTile(open, row.color, 'new');
      return savedTile(open, ordered.find((one) => one.kind === 'proof' && one.proof === open.name), row.color);
    }
    return { ...draftTile(row, geolocating, thumbOf), current: !open.started && open.page === row.id };
  }).filter(Boolean);
  const live = tiles.filter((t) => t.state !== ABANDONED);
  const left = tiles.filter((t) => t.state === ABANDONED);
  if (open.started && !placed) {
    // a slide the strip has not heard of yet: never saved, or saved a moment ago
    const color = sceneColorAt(ordered.length);
    live.push(open.name ? savedTile(open, null, color) : newTile(open, color, 'new'));
  }
  return [...live, ...left].map((tile, i) => ({ ...tile, number: i + 1 }));
}

/**
 * The saved slide open: its row's tile, else the one its save answered, in `color`. Its
 * time is the one its Scene tab reads, a scene its frames found included, as the server
 * lists it only once that is written.
 */
function savedTile(open, row, color) {
  const tile = row
    ? proofTile(row)
    : { key: `proof:${open.name}`, kind: 'proof', name: open.name, state: PROVED, title: proofLabel({ title: open.name }), place: proofLabel({ title: open.name }), own: '', time: '', words: '', thumb: null };
  const time = open.time ?? tile.time;
  // the name in the header as it is typed, else its time as the Scene tab reads it
  const own = ownName(open.title, 'proof');
  const words = tile.words === saidBeside(tile.own, tile.time) ? saidBeside(own, time) : tile.words;
  return { ...tile, time, words, current: true, thumb: open.thumb || tile.thumb, title: own || time || tile.place, own, color };
}

function newTile(open, color, key) {
  const own = ownName(open.title, 'proof');
  const time = open.time ?? '';
  return { key, kind: 'new', state: NEW, title: own || time || 'New slide', own, time, words: WORDS[NEW], thumb: null, color, current: true };
}

/** What a saved proof's tile says under its title: its time under a name of its own, else
 *  that it is saved, its time being the title. */
function saidBeside(own, time) {
  return own && time ? time : WORDS.saved;
}

/** The slide `step` tiles from `key`, or null past either end. With no slide shown, the first or the last. */
export function neighbour(tiles, key, step) {
  const list = tiles ?? [];
  const at = list.findIndex((t) => t.key === key);
  if (at < 0) return (step > 0 ? list[0] : list.at(-1)) ?? null;
  return list[at + step] ?? null;
}

/**
 * Where the composer goes once the slide `key` is deleted: the next proof of the video,
 * else the one before it, else nowhere (null), and Geo Proof's home shows.
 */
export function slideAfterDelete(tiles, key) {
  const list = tiles ?? [];
  const at = list.findIndex((t) => t.key === key);
  if (at < 0) return null;
  const find = (from, step) => {
    for (let i = from; i >= 0 && i < list.length; i += step) if (list[i].kind === 'proof') return list[i];
    return null;
  };
  return find(at + 1, 1) ?? find(at - 1, -1);
}

/** The tiles a search in the list keeps: by title, label, time or state. */
export function findTiles(tiles, query) {
  const words = String(query ?? '').trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return tiles ?? [];
  return (tiles ?? []).filter((t) => {
    const text = [t.title, t.row?.label, t.time, t.words, t.reason].filter(Boolean).join(' ').toLowerCase();
    return words.every((w) => text.includes(w));
  });
}

/**
 * Where the player opens for a new scene: after the last moment proved, where the next
 * place is likely to show. Null when nothing is proved yet.
 */
export function resumeAt(tiles) {
  let last = null;
  for (const tile of tiles ?? []) {
    if (tile.kind !== 'proof' || !tile.row) continue;
    const moments = sceneMoments(tile.row);
    const ends = moments.length ? moments.map((m) => m.end ?? m.start) : tile.row.at ?? [];
    for (const t of ends) if (Number.isFinite(t) && (last === null || t > last)) last = t;
  }
  return last;
}

// -- a new slide keeps the look ---------------------------------------------------------

/**
 * Every field of the composer's proof, sorted into what a new slide keeps (its look)
 * and what it starts without (its content). `proofSlides.test.js` reads the composer's
 * document and fails on a field in neither list, so a new field is classed on purpose.
 */
export const SLIDE_LOOK = [
  'templateId', 'bg', 'space', 'layout', 'panelDirection', 'captionSize', 'legendSize', 'footerSize',
  'footer', 'footerEnabled', 'footerText', 'footerCoords', 'footerCredits', 'footerColor', 'footerAlign',
  'captionColor', 'captionsEnabled', 'sceneBadge', 'font', 'fontBold', 'signature', 'signatureText', 'azimutMark',
  'watermarks', 'palette',
];
export const SLIDE_CONTENT = [
  'title', 'panels', 'pastes', 'published', 'shapes', 'notes', 'legendOrder', 'points', 'sources', 'material',
  'when', 'whenZone', 'description', 'seen',
];

/**
 * What a new slide takes from the one before it: the house style, the text and footer
 * settings, the signature and the palette. Never its panels, its marks, its legend's
 * words or its facts.
 */
export function slideStyle(proof) {
  return {
    ...templateFromProof(proof),
    footerCredits: proof?.footerCredits === true,
    sceneBadge: proof?.sceneBadge === true,
    templateId: typeof proof?.templateId === 'string' ? proof.templateId : null,
  };
}

// -- moving to another slide ------------------------------------------------------------

/**
 * What moving to another slide does with the one on screen:
 *
 * - `open`: nothing to keep, the other slide opens at once;
 * - `drop`: a slide never saved and never started (no panel, no overlay, nothing typed)
 *   goes without a word;
 * - `ask`: nothing a save could keep (a save needs a panel), but something typed: the
 *   leave question asks first;
 * - `save`: the slide is saved first, and the other opens once the save landed.
 */
export function switchPlan({ started = false, dirty = false, saved = false, panels = 0, pastes = 0, facts = false } = {}) {
  if (!started || !dirty) return 'open';
  if (panels > 0) return 'save';
  return saved || pastes > 0 || facts ? 'ask' : 'drop';
}
