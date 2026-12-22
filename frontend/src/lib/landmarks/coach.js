/**
 * The coach of a Landmarks pattern: what each of its things tells, and the one hint that would tell more; and
 * a suggestion for the clue picked, from what tends to go wrong.
 *
 * The engine says, for every thing, the share of the places it is found at (`worth`, `{ id, share, says }`).
 * One found almost everywhere tells little, a road in a town; one found at few tells a lot; one found
 * nowhere is either wrong or not on the map. A share is a count over the area, never a probability.
 *
 * One hint at a time: a thing found nowhere first, then the one that tells least.
 */
import { kindOf } from './clues.js';
import { capital, clueName } from './explain.js';

/** A clue found in this share of the views or more tells little (engine/landmarks/score.py `WEAK_SHARE`). */
export const LITTLE = 0.8;
/** A clue found in this share of the views or fewer is found nowhere to speak of. */
export const NOWHERE = 0.005;

/** The share of the views each clue is found in, by id, from `worth`. */
function sharesOf(result) {
  const out = new Map();
  for (const one of result?.worth ?? []) {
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

/**
 * The one hint that would tell more, or null when every clue tells: `{ id, text, says }`, `id` the clue it
 * is about (null for one about them all), `says` what its share is, in a sentence. The engine's own words
 * on each clue stay on its row.
 */
export function coachHint(result, clues = []) {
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

  const little = rows.filter((row) => row.tone === 'little' && byId.get(row.id)?.seen !== false).sort((a, b) => b.share - a.share)[0];
  if (little) {
    return {
      id: little.id,
      says: `${name(little.id)} ${verb(little.id)} found in ${shareText(little.share)} of the places here.`,
      // a thing is not drawn: only naming it more precisely, or holding it nearer, says more
      text: 'A tag says more than its kind: try More precise, or a pair held nearer.',
    };
  }
  return null;
}

// -- one clue's suggestion, under its card ---------------------------------------------------------

/** Buildings drawn this near the eye, metres, are often what the map lacks: roadside cabins, sheds. */
export const NEAR_BUILDINGS_M = 20;
/** A tower this near the eye, metres, is more often a pole. */
export const NEAR_POLE_M = 60;

/**
 * A suggestion for the clue picked, from what tends to go wrong, or null: `{ id, text, act, patch }`, the
 * patch what Act changes on the clue. `nearest` is how far its nearest drawn point stands, metres (null
 * for a click). Buildings drawn within `NEAR_BUILDINGS_M` are offered May be missing; a tower clicked near
 * the eye and named by nothing yet (no tag, filter or script, which the tag would replace), the
 * `power=pole` tag, said to need a country pack when `packHere` is false (none on this computer covers the
 * area).
 */
export function clueSuggestion(clue, { nearest = null, packHere = null } = {}) {
  if (!clue || clue.off || clue.seen === false) return null;
  const measured = Number(clue.distance_m) > 0 ? Number(clue.distance_m) : null;
  const near = Number.isFinite(nearest) ? nearest : measured;
  if (clue.kind === 'buildings' && clue.mapped !== 'maybe' && near !== null && near <= NEAR_BUILDINGS_M) {
    return { id: 'missing', text: 'Buildings this close are often roadside cabins the map lacks.', act: 'Tick May be missing', patch: { mapped: 'maybe' } };
  }
  const close = near !== null ? near <= NEAR_POLE_M : clue.band === 'near';
  if (clue.kind === 'tower' && !clue.tag && !clue.filter && !clue.query && close) {
    return {
      id: 'pole',
      text: packHere === false ? 'A pole this close? The tag power=pole finds power poles, read from a country pack: load one under Map data.' : 'A pole this close? The tag power=pole finds power poles.',
      act: 'Use power=pole',
      patch: { tag: 'power=pole' },
    };
  }
  return null;
}
