/**
 * A pasted list filed on the wall: its units under one another, or its people and their children,
 * as one step of Undo. What the case already has by the same name is taken rather than made twice
 * (`heldLines`), and the box says which before anything is filed.
 */
import { api } from '../api.js';
import { fetchAllEntities } from '../catalog.js';
import { many } from './cardFacts.js';
import { heldAt, readFacts } from './day.js';
import { fold, rankOf } from './echelon.js';
import { settleFamily, settleForces } from './seeds.js';

const BRIGADE = rankOf('brigade');

/** Everything over a unit that day, itself included: none of them can go under it. */
function over(wall, id) {
  const out = new Set();
  for (let up = id; up && !out.has(up); up = heldAt(wall.known, 'part-of', up, wall.day)?.target) out.add(up);
  return out;
}

/**
 * What the case already holds of a list, line by line: `[{ id, under } | null]`, `under` the
 * command it stands under. The same name is the same unit only where the list puts it: under the
 * same command, or when nobody has it. An A Company of another battalion is another company.
 * `by` is what the top of the list goes under, if anything.
 */
export async function heldLines(wall, lines, { type = 'organization', by = null } = {}) {
  const { caseId } = wall.state;
  const wanted = new Set(lines.map((line) => fold(line.label)));
  const named = new Map();
  for (const { id, label, status } of await fetchAllEntities(caseId, { types: [type] })) {
    const name = fold(label);
    if (name && status !== 'suggested' && wanted.has(name)) named.set(name, [...(named.get(name) ?? []), id]);
  }
  if (!named.size) return lines.map(() => null);
  const once = (name) => named.get(name).length === 1 && lines.filter((line) => fold(line.label) === name).length === 1;
  if (type === 'person') return lines.map(({ label }) => (named.has(fold(label)) && once(fold(label)) ? { id: named.get(fold(label))[0], under: null } : null));

  const members = [...named.values()].flat();
  const facts = readFacts(await api.post(`/api/cases/${encodeURIComponent(caseId)}/walls/scene`, { members, roots: [], family: [] }));
  const held = new Map(members.map((id) => [id, heldAt(facts, 'part-of', id, wall.day)]));
  const taken = by ? over(wall, by) : new Set();
  const out = [];
  for (const { label, under } of lines) {
    const name = fold(label);
    const free = (named.get(name) ?? []).filter((id) => !taken.has(id));
    const command = under === null ? by : out[under]?.id;
    const there = command && free.find((id) => held.get(id)?.target === command);
    const alone = free.length && once(name) && (!held.get(free[0]) || (under === null && !by)) ? free[0] : null;
    const id = there || alone;
    if (id) taken.add(id);
    out.push(id ? { id, under: held.get(id)?.target ?? null } : null);
  }
  return out;
}

/** What a list would file, for its button: "Add 8 units", "Add 2 people", or cards for one of several kinds (`type` null). */
export function linesWords(lines, held = [], type = 'organization') {
  const fresh = lines.filter((_, i) => !held[i]).length;
  if (!fresh) return lines.length === 1 ? 'Put it here' : `Put these ${lines.length} here`;
  return `Add ${type === 'person' ? many(fresh, 'person', 'people') : many(fresh, type ? 'unit' : 'card')}`;
}

/** File what is new and tie each line under its own. Answers the ids, in the order of the list. */
async function filed(wall, lines, held, { type, by, tied, tie, onstep }) {
  const ids = [];
  for (const [i, { label, attrs, under }] of lines.entries()) {
    const id = held[i]?.id ?? (await wall.addEntity({ type, label, attrs })).id;
    const command = under === null ? by : ids[under];
    if (command && command !== id && !tied(held[i], id, command)) await wall.tie(tie(id, command));
    ids.push(id);
    onstep(i + 1);
  }
  return ids;
}

/**
 * File a list of units: each under the line it stands under, those at its top under `by`, or on
 * the wall by themselves. There, one that commands others or has no size read is a force, and so
 * is a brigade; smaller ones alone wait under no command. Answers their ids.
 */
export function addLines(wall, lines, held, { by = null, onstep = () => {} } = {}) {
  const label = lines.length === 1 ? `Added ${lines[0].label}` : `Added ${many(lines.length, 'unit')}`;
  return wall.together(label, async (wall) => {
    const ids = await filed(wall, lines, held, {
      type: 'organization', by, onstep,
      tied: (known, id, command) => known?.under === command,
      tie: (id, command) => ({ type: 'part-of', from: id, to: command }),
    });
    await wall.edit(label, (spec) => {
      const { orbat } = spec;
      settleForces(wall.facts, spec);
      const under = new Set(ids.filter((_, i) => by || lines[i].under !== null));
      for (const key of ['roots', 'loose']) orbat[key] = orbat[key].filter((id) => !under.has(id));
      orbat.hidden = orbat.hidden.filter((id) => !ids.includes(id));
      if (by) return;
      lines.forEach(({ under, attrs }, i) => {
        if (under !== null || orbat.roots.includes(ids[i]) || orbat.loose.includes(ids[i])) return;
        const small = attrs.echelon && rankOf(attrs.echelon) < BRIGADE && !lines.some((line) => line.under === i);
        (small ? orbat.loose : orbat.roots).push(ids[i]);
      });
    });
    return ids;
  });
}

/** File a list of people, each a child of the one it stands under, those at its top each with a family. Answers their ids. */
export function addPeople(wall, lines, held, { onstep = () => {} } = {}) {
  const label = lines.length === 1 ? `Added ${lines[0].label}` : `Added ${many(lines.length, 'person', 'people')}`;
  return wall.together(label, async (wall) => {
    const ids = await filed(wall, lines, held, {
      type: 'person', by: null, onstep,
      tied: (known, id, parent) => wall.known.scene.links.some((link) => link.type === 'parent-of' && link.status !== 'suggested' && link.from === parent && link.to === id),
      tie: (id, parent) => ({ type: 'parent-of', from: parent, to: id }),
    });
    await wall.edit(label, (spec) => {
      settleFamily(wall.facts, spec);
      lines.forEach(({ under }, i) => { if (under === null && !spec.family.roots.includes(ids[i])) spec.family.roots.push(ids[i]); });
    });
    return ids;
  });
}
