/**
 * A wall started from what the case already holds: its people and units, and what they use,
 * own and stand on, laid out by their ties.
 */
import { api } from '../api.js';
import { buildCatalogQuery } from '../catalog.js';
import { readFacts, today } from './day.js';
import { cardsOf } from './peopleCards.js';
import { tidy } from './peopleLayout.js';
import { tiesAt } from './peopleTies.js';
import { emptySpec } from './spec.js';

/** Who a wall is about. */
const PEOPLE = ['person', 'organization'];
/** What stands beside them when it is tied to them. */
const THEIRS = ['account', 'phone', 'email', 'vehicle', 'vessel', 'aircraft', 'place'];
/** More than this is a crowd nobody reads: the newest are taken, and Find brings the others. */
export const MOST = 150;

/** Cards laid out by their ties, as a layout keeps them: `{ [id]: { x, y, auto } }`. */
export function laidOut(ids, scene, day = today()) {
  const spec = emptySpec();
  for (const id of ids) if (scene.entities[id]) spec.people.cards[id] = { x: 0, y: 0, auto: true };
  const cards = cardsOf(spec, scene.entities);
  const ties = tiesAt({ facts: readFacts(scene), spec, day });
  for (const [id, at] of tidy(cards, ties, new Set(cards.map((card) => card.id)))) spec.people.cards[id] = { ...at, auto: true };
  return spec;
}

/** How many people and units the case holds, to say what such a wall would show. */
export async function caseHolds(caseId, { get = api.get } = {}) {
  const { by_type: held = {} } = await get(`/api/cases/${encodeURIComponent(caseId)}/catalog/summary`);
  return { people: held.person ?? 0, groups: held.organization ?? 0 };
}

/** The layout of a People wall holding them, ready to be created. */
export async function fromTheCase(caseId, { get = api.get, post = api.post } = {}) {
  const at = encodeURIComponent(caseId);
  const list = async (types, limit) => (await get(buildCatalogQuery(at, { types, limit, order: '-created' }))).items ?? [];
  const people = (await list(PEOPLE, MOST)).map((row) => row.id);
  const read = (members) => post(`/api/cases/${at}/walls/scene`, { members, roots: [], family: [] });
  const theirs = people.length < MOST ? (await list(THEIRS, 200)).map((row) => row.id) : [];
  const scene = await read([...people, ...theirs]);
  // a place nobody here is tied to is not about them
  const core = new Set(people);
  const near = new Set();
  const pair = (from, to) => {
    if (core.has(from) && !core.has(to)) near.add(to);
    if (core.has(to) && !core.has(from)) near.add(from);
  };
  for (const link of scene.links ?? []) if (link.status !== 'suggested') pair(link.from, link.to);
  for (const claim of scene.statements ?? []) if (claim.status !== 'suggested') pair(claim.about, claim.joins ?? claim.at);
  return laidOut([...people, ...theirs.filter((id) => near.has(id)).slice(0, MOST - people.length)], scene);
}
