/**
 * The coach of a Landmarks search: what each clue tells as it is drawn, and the one hint that would tell
 * more.
 *
 * The engine says, for every clue, the share of the views (an eye and a heading over the area) it is
 * found in (`worth`, `{ id, share, says }`). A clue found from almost every view tells little, a road in
 * a town; one found from few tells a lot; one found from none is either drawn wrong or not on the map.
 * A share of views is a count over the area, never a probability.
 *
 * One hint at a time, for the clue that would gain most: a clue found nowhere first, then a lens not
 * picked (each click then carries its whole spread), then the clue that tells least, by its kind and how
 * it was drawn ("Draw the bend, if it has one", "A junction says more than a straight road").
 */
import { kindOf } from './clues.js';
import { isDrawn } from './laid.js';
import { capital, clueName } from './explain.js';

/** A clue found in this share of the views or more tells little (engine/landmarks/score.py `WEAK_SHARE`). */
export const LITTLE = 0.8;
/** A clue found in this share of the views or fewer is found nowhere to speak of. */
export const NOWHERE = 0.005;
/** A click this loose either side, degrees, says no lens was picked. */
export const WIDE_SLACK = 8;
/** A line whose points stray from its chord by less than this share of its length is straight. */
const STRAIGHT = 0.06;

/** The share of the views each clue is found in, by id, from `worth` (else the `weak` of a first-kind result). */
function sharesOf(result) {
  const out = new Map();
  for (const one of [...(result?.weak ?? []), ...(result?.worth ?? [])]) {
    if (one?.id == null) continue;
    const share = Number(one.share);
    out.set(one.id, { share: Number.isFinite(share) ? Math.min(1, Math.max(0, share)) : null, says: typeof one.says === 'string' ? one.says.trim() : '' });
  }
  return out;
}

/** How much a share says: 'little', 'nowhere', or 'tells'; null for none known. */
export function toneOf(share) {
  if (share === null || share === undefined || !Number.isFinite(share)) return null;
  if (share >= LITTLE) return 'little';
  if (share <= NOWHERE) return 'nowhere';
  return 'tells';
}

/** A share under this is a rare clue, one that narrows the search; at or over it, a common one. */
export const RARE = 0.5;

/** A clue's share in a word, as its row says it: 'rare', 'common', 'nowhere', or null for none known. */
export function rarityOf(share) {
  if (share === null || share === undefined || !Number.isFinite(share)) return null;
  if (share <= NOWHERE) return 'nowhere';
  return share < RARE ? 'rare' : 'common';
}

/** A share as its hover says it: "Found in 11% of places", "Found in no place here". */
export function placesText(share) {
  if (share === null || share === undefined || !Number.isFinite(share)) return '';
  return share > 0 ? `Found in ${shareText(share)} of places` : 'Found in no place here';
}

/** What no lens costs, as the camera row and the coach both say it: "No lens: ±12° on each point. Most phones: ×1." */
export const noLensText = (degrees) => `No lens: ±${Math.round(degrees)}° on each point. Most phones: ×1.`;

/** A share as the coach writes it: "96%", "under 1%", "none". */
export function shareText(share) {
  if (share === null || share === undefined || !Number.isFinite(share)) return '';
  if (share <= 0) return 'none';
  if (share < 0.01) return 'under 1%';
  return `${Math.round(share * 100)}%`;
}

/**
 * Each clue, in the search's order, with what it tells: `{ id, n, kind, label, share, tone, text, says }`,
 * `n` its number in the list, `share` null where the engine said nothing (a kind not loaded, a result
 * not in yet).
 */
export function worthRows(result, clues = []) {
  const shares = sharesOf(result);
  return (clues ?? []).filter(Boolean).map((clue, index) => {
    const said = shares.get(clue.id);
    const share = said?.share ?? null;
    return {
      id: clue.id,
      n: index + 1,
      kind: clue.kind,
      label: kindOf(clue.kind)?.label ?? capital(clue.kind ?? 'clue'),
      share,
      tone: toneOf(share),
      text: shareText(share),
      says: said?.says ?? '',
    };
  });
}

/** Whether a drawn line runs straight: two points, or none straying far from the line between its ends. */
export function isStraight(points) {
  const list = (points ?? []).filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]));
  if (list.length <= 2) return true;
  const [ax, ay] = list[0];
  const [bx, by] = list.at(-1);
  const length = Math.hypot(bx - ax, by - ay);
  if (!(length > 0)) return false;
  const most = Math.max(...list.slice(1, -1).map(([x, y]) => Math.abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / length));
  return most < STRAIGHT * length;
}

const NOUNS = { road: 'road', rail: 'railway', water: 'bank' };

/** What would make a clue that tells little tell more, by its kind and how it was drawn. */
export function sharperHint(clue) {
  const shape = clue?.shape;
  const line = shape?.kind === 'line' && (shape.points?.length ?? 0) >= 2;
  const outline = shape?.kind === 'polygon' && (shape.points?.length ?? 0) >= 3;
  const measured = Number(clue?.distance_m) > 0 || isDrawn(clue);
  switch (clue?.kind) {
    case 'road':
    case 'rail':
    case 'water':
      if (!line) return 'Draw it as a line: its course says more than a point.';
      if (isStraight(shape.points)) return 'Draw the bend, if it has one.';
      return clue.kind === 'water' ? 'Where it turns or meets a road says more than a bank.' : `A junction says more than a straight ${NOUNS[clue.kind]}.`;
    case 'buildings':
      if (!outline) return 'Draw its outline: a footprint says more than a block.';
      return measured ? 'One building standing out says more than the block.' : 'Say how far it stands: a distance narrows it.';
    case 'field':
      if (!outline) return 'Draw the field’s outline: its shape says more.';
      return 'Its edge with a road or a wood says more.';
    case 'trees':
      return 'Draw where the trees end: an edge says more than a wood.';
    default:
      return measured ? 'A second tower or minaret fixes the angle between them.' : 'Say how far it stands: a distance narrows it.';
  }
}

/**
 * The one hint that would tell more, or null when every clue tells: `{ id, text, says }`, `id` the clue it
 * is about (null for one about them all), `says` what its share is, in a sentence. The engine's own words
 * on each clue stay on its row.
 */
export function coachHint(result, clues = [], { pattern = false, lensCost = 0 } = {}) {
  const list = (clues ?? []).filter(Boolean);
  const rows = worthRows(result, list);
  const byId = new Map(list.map((clue) => [clue.id, clue]));
  const name = (id) => capital(clueName(byId.get(id), list));
  const verb = (id) => (['buildings', 'trees'].includes(byId.get(id)?.kind) ? 'are' : 'is');

  const nowhere = rows.find((row) => row.tone === 'nowhere' && byId.get(row.id)?.seen !== false);
  if (nowhere) {
    const maybe = byId.get(nowhere.id)?.mapped === 'maybe';
    return {
      id: nowhere.id,
      says: `${name(nowhere.id)} ${verb(nowhere.id)} found in no place here.`,
      text: maybe ? 'Check its kind and where it is drawn.' : 'If the map may lack it, tick May be missing from the map.',
    };
  }

  const wide = pattern ? [] : list.filter((clue) => !isDrawn(clue) && !clue.side && Number(clue.slack) >= WIDE_SLACK);
  if (wide.length) {
    // the camera row's own figure when it is given, so the two never say two numbers
    const most = lensCost > 0 ? lensCost : Math.round(Math.max(...wide.map((clue) => Number(clue.slack))));
    return { id: null, says: '', text: noLensText(most) };
  }

  const little = rows.filter((row) => row.tone === 'little' && byId.get(row.id)?.seen !== false).sort((a, b) => b.share - a.share)[0];
  if (little) {
    return {
      id: little.id,
      says: `${name(little.id)} ${verb(little.id)} found in ${shareText(little.share)} of the places here.`,
      // a pattern's thing is not drawn: only naming it more precisely, or holding it nearer, says more
      text: pattern ? 'A tag says more than its kind: try More precise, or a pair held nearer.' : sharperHint(byId.get(little.id)),
    };
  }
  return null;
}
