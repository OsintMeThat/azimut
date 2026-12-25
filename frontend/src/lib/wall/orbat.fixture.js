/** An invented case for the order of battle's tests, small to write and as large as asked. */
import { dayOf, readFacts } from './day.js';
import { emptySpec } from './spec.js';

export const day = (iso) => dayOf(iso);
const when = (raw) => {
  if (!raw) return null;
  const [start, end = null] = raw.split('/');
  return { raw, start, end, approx: false };
};

/**
 * `units` is `{ id: [parent, echelon, label?] }`, `said` a list of statements with the fields that
 * matter to the test. Answers `{ scene, facts, spec }`, every unit with no parent a force.
 */
export function orbatCase(units, said = [], { orbat = {}, people = {} } = {}) {
  const entities = {};
  const links = [];
  for (const [id, [parent, echelon = null, label = id]] of Object.entries(units)) {
    entities[id] = { id, type: 'organization', label, attrs: echelon ? { echelon } : {}, status: 'confirmed', picture: null };
    if (parent) links.push({ id: `l-${id}`, type: 'part-of', from: id, to: parent, confidence: 3, nature: null, status: 'confirmed' });
  }
  for (const [id, label] of Object.entries(people)) entities[id] = { id, type: 'person', label, attrs: {}, status: 'confirmed', picture: null };
  const statements = said.map((claim, i) => ({
    id: `s${i + 1}`, label: '', joins: null, at: null, value: null, count: null, condition: null, confidence: 'certain', cites: [], contradicts: [], status: 'confirmed',
    ...claim, when: when(claim.when),
  }));
  const scene = { entities, links, statements, sources: {}, outside: {} };
  const spec = emptySpec('orbat');
  spec.orbat = { ...spec.orbat, roots: Object.keys(units).filter((id) => !units[id][0]), ...orbat };
  return { scene, facts: readFacts(scene), spec };
}

/** The same numbers every time. */
export function dice(seed) {
  let state = seed;
  return (below) => {
    state = (state * 1103515245 + 12345) % 2147483648;
    return Math.floor((state / 2147483648) * below);
  };
}

/** An army of about `size` units in `forces` forces, a tenth of its battalions moved at dates, some losses. */
export function bigCase({ size = 500, forces = 3, seed = 7 } = {}) {
  const roll = dice(seed);
  const units = {};
  const brigades = [];
  const battalions = [];
  const said = [];
  const add = (id, parent, echelon, label) => { units[id] = [parent, echelon, label]; return id; };
  for (let f = 0; f < forces; f++) {
    const force = add(`f${f}`, null, null, `Force ${f + 1}`);
    const corps = add(`f${f}c`, force, 'corps', `${f + 1}st Corps`);
    for (let b = 0; b < Math.round(size / forces / 21); b++) brigades.push(add(`f${f}b${b}`, corps, 'brigade', `${b + 11}th Brigade`));
  }
  let n = 0;
  while (Object.keys(units).length < size) {
    const battalion = add(`n${n}`, brigades[n % brigades.length], 'battalion', `${n + 1}th Battalion`);
    battalions.push(battalion);
    for (let c = 0; c < 3 && Object.keys(units).length < size; c++) add(`n${n}c${c}`, battalion, 'company', `Company ${c + 1}`);
    n += 1;
  }
  const date = () => `2026-${String(1 + roll(9)).padStart(2, '0')}-${String(1 + roll(28)).padStart(2, '0')}`;
  for (let i = 0; i < battalions.length / 10; i++) said.push({ states: 'part-of', about: battalions[roll(battalions.length)], joins: brigades[roll(brigades.length)], when: date() });
  for (const battalion of battalions) {
    said.push({ states: 'equipped-with', about: battalion, joins: 'ifv', count: 10 + roll(20), when: '2026-01-01' });
    if (roll(3) === 0) said.push({ states: 'equipped-with', about: battalion, joins: 'ifv', count: 1 + roll(4), condition: 'destroyed', when: date() });
  }
  return orbatCase(units, said);
}
