/**
 * What the order of battle changes, each press one step of Undo: units added and moved in the
 * case, and what only this wall keeps of them (its forces, their order, its folds).
 *
 * `lib/wall/cardActs.js` holds what a unit's own card does too; this adds where the unit stands.
 */
import { api } from '../api.js';
import { addPictures, correct, facePicture, join, keep, readPictures, refuse, remove } from './cardActs.js';
import { tieOf } from './cardFacts.js';
import { heldAt, readFacts } from './day.js';
import { orderWith } from './orbatDrop.js';
import { below } from './orbatTree.js';
import { settleForces } from './seeds.js';

const listed = (list, id) => (list.includes(id) ? list : [...list, id]);
const without = (list, id) => list.filter((each) => each !== id);
/** A list with one put before another, or last. */
const before = (list, id, next) => {
  const rest = without(list, id);
  const at = rest.indexOf(next);
  return at < 0 ? [...rest, id] : [...rest.slice(0, at), id, ...rest.slice(at)];
};

/** Change which forces the wall shows: those its cards made until then become its own first. */
const forces = (wall, label, change) => wall.edit(label, (spec) => {
  settleForces(wall.facts, spec);
  change(spec.orbat, spec);
});

/** The entity a form answered: one the case holds, or one to file first. */
async function filed(wall, unit) {
  if (unit.id) return unit;
  const made = await wall.addEntity({ type: 'organization', label: unit.label, attrs: unit.attrs ?? {} });
  return { id: made.id, label: unit.label };
}

/** The tie a unit hangs by on the wall's day, as the card edits it, or null when it hangs by none. */
export function commandTie(wall, id) {
  const held = heldAt(wall.facts, 'part-of', id, wall.day);
  if (!held) return null;
  return tieOf(wall.known, held.statement ? 'statement' : 'link', held.statement ?? held.link);
}

/** Put a force on the wall, one of the case or a new one: `{ id?, label, attrs? }`, on a `side`, with a `crest` (a file). Answers its id. */
export function addForce(wall, unit, { side = null, crest = null } = {}) {
  return wall.together(`Added ${unit.label}`, async (wall) => {
    const { id } = await filed(wall, unit);
    await forces(wall, `Added ${unit.label}`, (orbat) => {
      orbat.roots = listed(orbat.roots, id);
      orbat.loose = without(orbat.loose, id);
      orbat.hidden = without(orbat.hidden, id);
      // one named again keeps the side it was given
      if (side && (side !== 'unknown' || !orbat.sides[id])) orbat.sides[id] = side;
    });
    if (crest) await addPictures(wall, id, { files: [crest] });
    return id;
  });
}

/** Put a unit on the wall with no command. Answers its id. */
export function addLoose(wall, unit) {
  return wall.together(`Added ${unit.label}`, async (wall) => {
    const { id } = await filed(wall, unit);
    await forces(wall, `Added ${unit.label}`, (orbat) => {
      if (!orbat.roots.includes(id)) orbat.loose = listed(orbat.loose, id);
      orbat.hidden = without(orbat.hidden, id);
    });
    return id;
  });
}

/**
 * Who the case says a unit stands under on the wall's day (`heldAt`), asked of the case when the
 * wall does not hold all it is tied to.
 */
async function standsUnder(wall, id) {
  if (wall.entity(id) && !wall.state.scene.outside?.[id]) return heldAt(wall.facts, 'part-of', id, wall.day);
  const walls = `/api/cases/${encodeURIComponent(wall.state.caseId)}/walls`;
  const { items } = await api.get(`${walls}/around/${encodeURIComponent(id)}`);
  const members = [id, ...items.filter((row) => row.type === 'organization').map((row) => row.id)];
  const facts = readFacts(await api.post(`${walls}/scene`, { members, roots: [], family: [] }));
  const held = heldAt(facts, 'part-of', id, wall.day);
  return held && { ...held, name: held.target ? facts.scene.entities[held.target]?.label ?? '' : '' };
}

/** The command a unit goes to by where it is added; one put over another takes the place that one has in the case. */
const parentBy = (wall, forest, { where, by }) =>
  (where === 'under' ? by : where === 'over' ? heldAt(wall.facts, 'part-of', by, wall.day)?.target ?? null : forest?.nodes.get(by)?.parent ?? null);

/**
 * What adding a unit of the case by another would take it from: `{ parent, from }`, `from` a name
 * or null when it stood under nobody. Null when nothing moves, and the unit is simply added.
 */
export async function movesFrom(wall, forest, unit, { where, by }) {
  const parent = unit.id && where !== 'force' ? parentBy(wall, forest, { where, by }) : null;
  if (!parent) return null;
  const held = await standsUnder(wall, unit.id);
  if (!held || held.target === parent) return null;
  return { parent, from: held.target ? wall.nameOf(held.target) || held.name || '' : null };
}

/**
 * Add a unit by another, `where` 'under' it, 'beside' it or 'over' it. Its tie carries no date:
 * the unit was simply not on the wall. One that stands elsewhere is moved instead (`movesFrom`,
 * `moveUnit`, `moveOver`), since a move has a day. `forest` may be null for a unit put under another, which
 * a wall drawing no order of battle can do too. Answers its id.
 */
export function addUnit(wall, forest, unit, { where, by }) {
  const node = forest?.nodes.get(by);
  const near = { id: by, label: wall.nameOf(by) || node?.label || '' };
  if (where === 'over') return putOver(wall, node, near, unit);
  const parent = parentBy(wall, forest, { where, by });
  if (!parent) return forest.forces.some((force) => force.id === by) ? addForce(wall, unit) : addLoose(wall, unit);
  return wall.together(`Added ${unit.label}`, async (wall) => {
    const made = await filed(wall, unit);
    const to = { id: parent, label: wall.nameOf(parent) || forest?.nodes.get(parent)?.label || '' };
    // new units come with what is under this one: the forces drawn from the cards are kept
    await forces(wall, `Added ${unit.label}`, (orbat) => { orbat.hidden = without(orbat.hidden, made.id); });
    if (!unit.id || (await standsUnder(wall, made.id))?.target !== parent) await join(wall, { states: 'part-of', id: made.id, other: to });
    // the usual order holds unless somebody has set one by hand
    if (where === 'beside' && wall.state.spec.orbat.order[parent]?.length) await reorder(wall, forest, parent, made.id, nextOf(forest, by));
    return made.id;
  });
}

/** A new command between a unit and the one it was under. */
function putOver(wall, node, near, unit) {
  return wall.together(`Added ${unit.label} over ${near.label}`, async (wall) => {
    const made = await filed(wall, unit);
    const tie = commandTie(wall, near.id);
    if (tie?.target) {
      if (!unit.id || (await standsUnder(wall, made.id))?.target !== tie.target) await join(wall, { states: 'part-of', id: made.id, other: { id: tie.target, label: wall.nameOf(tie.target) } });
      await correct(wall, tie, made);
    } else {
      await join(wall, { states: 'part-of', id: near.id, other: made });
    }
    // it heads the force the unit headed, on the same side and in the same place
    if (node.parent === null) {
      await forces(wall, `Added ${unit.label}`, (orbat) => {
        const swap = (list) => (list.includes(near.id) ? list.map((id) => (id === near.id ? made.id : id)) : list);
        orbat.roots = swap(orbat.roots);
        orbat.loose = swap(orbat.loose);
        if (orbat.sides[near.id]) orbat.sides[made.id] = orbat.sides[near.id];
      });
    }
    return made.id;
  });
}

function nextOf(forest, id) {
  const node = forest.nodes.get(id);
  const siblings = node.parent ? forest.nodes.get(node.parent).units : forest.loose;
  return siblings[siblings.findIndex((each) => each.id === id) + 1]?.id ?? null;
}

/** Stand a unit before another of the same command, or last. */
export const reorder = (wall, forest, parent, unit, next) =>
  wall.edit('Set the order', ({ orbat }) => { orbat.order[parent ?? ''] = orderWith(forest, parent, unit, next); });

/**
 * Put a unit under another command, `to` null for none. `when` is the day it holds from, a stored
 * date; `mistake` corrects instead: it was never under the other one, and the tie keeps the dates
 * and the sources it had. `next` is the unit it stands before, undefined to leave the order alone.
 * `label` names a unit the wall does not hold yet. Under none, it waits under no command or is a
 * `force` of its own, on the `side` it was on.
 */
export function moveUnit(wall, forest, unit, { to, when = null, mistake = false, next, force = false, side = null, label = wall.nameOf(unit) || forest?.nodes.get(unit)?.label || 'a unit' }) {
  const other = to ? { id: to, label: wall.nameOf(to) || forest?.nodes.get(to)?.label || '' } : null;
  return wall.together(movedWords(label, other, force), async (wall) => {
    const tie = commandTie(wall, unit);
    if (!mistake) await join(wall, { states: 'part-of', id: unit, other, when });
    else if (tie && other) await correct(wall, tie, other);
    else if (tie) await remove(wall, tie);
    else if (other) await join(wall, { states: 'part-of', id: unit, other });
    await forces(wall, `Moved ${label}`, (orbat) => {
      orbat.hidden = without(orbat.hidden, unit);
      // out of every command it still belongs to the wall, on the days it stands under nobody
      if (!to) (force ? standAlone : waitAlone)(orbat, unit, side);
      if (to && mistake) {
        orbat.roots = without(orbat.roots, unit);
        orbat.loose = without(orbat.loose, unit);
      }
      // under a command it is on its side again
      if (to && !orbat.roots.includes(unit)) delete orbat.sides[unit];
    });
    if (next !== undefined) await reorder(wall, forest, to, unit, next);
  });
}

/** What a move is called in Undo. */
export const movedWords = (label, to, force = false) => (to ? `Moved ${label} to ${to.label}` : force ? `Made ${label} a force of its own` : `Took ${label} out of its command`);
function standAlone(orbat, id, side = null) {
  orbat.loose = without(orbat.loose, id);
  orbat.roots = listed(orbat.roots, id);
  if (side) orbat.sides[id] ??= side;
}
function waitAlone(orbat, id, side = null) {
  orbat.roots = without(orbat.roots, id);
  orbat.loose = listed(orbat.loose, id);
  if (side) orbat.sides[id] ??= side;
}

/** Put a unit of the case over another from a day on: it goes `to` the command that one had, and that one under it. */
export function moveOver(wall, forest, unit, { by, to, when }) {
  return wall.together(`Moved ${unit.label} over ${wall.nameOf(by)}`, async (wall) => {
    await moveUnit(wall, forest, unit.id, { to, when, label: unit.label });
    await join(wall, { states: 'part-of', id: by, other: unit, when });
  });
}

// -- proposals --------------------------------------------------------------------------------

/** Keep a proposal (`{ kind, id }`), with the unit it brought when that was only proposed too. */
export function keepProposal(wall, { kind, id }, unit) {
  const entity = wall.entity(unit);
  return wall.together(`Kept a proposal on ${entity?.label ?? 'a unit'}`, async (wall) => {
    if (entity?.status === 'suggested') {
      await wall.act(`Kept ${entity.label}`, async (at) => {
        const put = (status) => api.patch(`${at.case}/entities/${unit}`, { status });
        return { value: await put('confirmed'), undo: () => put('suggested'), redo: () => put('confirmed') };
      });
    }
    await keep(wall, { kind, id });
  });
}
export const dropProposal = (wall, { kind, id }) => refuse(wall, { kind, id });

// -- what only this wall keeps ----------------------------------------------------------------

/** Take a unit, and all under it, off this wall; the case keeps it. */
export function hide(wall, forest, id) {
  const label = wall.nameOf(id) || forest.nodes.get(id)?.label;
  return forces(wall, `Took ${label} off this wall`, (orbat, spec) => {
    const top = orbat.roots.includes(id) || orbat.loose.includes(id);
    orbat.roots = without(orbat.roots, id);
    orbat.loose = without(orbat.loose, id);
    // a force is simply no longer one of the wall's; a unit under one has to be left out by name,
    // and so does the last force of a wall whose cards would bring it back
    const back = !orbat.roots.length && !orbat.loose.length && Object.keys(spec.people.cards).length;
    if (!top || back || forest.nodes.get(id)?.parent) orbat.hidden = listed(orbat.hidden, id);
    // it comes back to a wall as a new force would: what was written about it here goes with it
    else {
      const gone = new Set([id, ...[...below(forest.nodes.get(id))].map((node) => node.id)]);
      orbat.notes = orbat.notes.filter((note) => !gone.has(note.on));
    }
  });
}
export const showHidden = (wall) => wall.edit('Showed the hidden units', ({ orbat }) => { orbat.hidden = []; });

/** Give a force or a unit its crest, a picture of the case (`media`) or a file: the card shows it from now on. */
export function setCrest(wall, id, { media = null, file = null }) {
  return wall.together(`Gave ${wall.nameOf(id)} a crest`, async (wall) => {
    const had = await readPictures(wall, id);
    const images = await addPictures(wall, id, { ...(media && { media: [media] }), ...(file && { files: [file] }) });
    const crest = images.find((image) => !had.some((one) => one.id === image.id)) ?? images.find((image) => image.id === media);
    if (crest && !crest.primary) await facePicture(wall, id, crest.id, had.find((one) => one.primary)?.id);
  });
}

export const setSide = (wall, force, side) => wall.edit('Set a side', ({ orbat }) => { orbat.sides[force] = side; });

/** Make a unit under no command a force of its own, and a force a unit that waits for its command. */
export const raise = (wall, id) => forces(wall, 'Made a force of its own', (orbat) => standAlone(orbat, id));
export const lower = (wall, id) => forces(wall, 'Put under no command', (orbat) => waitAlone(orbat, id));

/** Stand a force before another, or last. */
export const placeForce = (wall, id, next) => forces(wall, 'Set the order', (orbat) => { orbat.roots = before(orbat.roots, id, next); });
/** Move a force one place left or right. */
export function shiftForce(wall, id, by) {
  return forces(wall, 'Set the order', (orbat) => {
    const at = orbat.roots.indexOf(id);
    const to = Math.max(0, Math.min(orbat.roots.length - 1, at + by));
    orbat.roots.splice(to, 0, ...orbat.roots.splice(at, 1));
  });
}

/** Fold or open a unit by hand. The family tree keeps its own the same way, under `part`. */
export const setFold = (wall, id, folded, part = 'orbat') => wall.edit(folded ? 'Folded a unit' : 'Unfolded a unit', (spec) => { spec[part].folds[id] = folded; });
/** Fold every command, or open them all. */
export const setFolds = (wall, ids, folded, part = 'orbat') =>
  wall.edit(folded ? 'Folded all' : 'Unfolded all', (spec) => { spec[part].folds = Object.fromEntries(ids.map((id) => [id, folded])); });
