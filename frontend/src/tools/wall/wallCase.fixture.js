/**
 * A case in memory for the tests of the Wall's card, its forms and its picture: what the routes
 * they use answer, kept from one act to the next, and the few gestures a test makes.
 */
import { flushSync, tick } from 'svelte';
import { expect } from 'vitest';
import { RELATIONS, STATEMENTS } from '../../lib/wall/people.fixture.js';

/** The case, as the routes the card uses answer for it. */
export const held = { entities: {}, links: [], statements: [], sources: {}, proofs: {}, dates: [], calls: [], /** What the case holds of an address. */ lookup: [], /** Only what is asked for has a card, and the rest is `beyond`. */ apart: false, truncated: false };
const CLAIM = { label: '', joins: null, at: null, value: null, when: null, count: null, condition: null, confidence: null, method: null, verbatim: null, cites: [], contradicts: [], status: 'confirmed', by: 'user' };
const words = (key, label) => ({ key, label, kind: 'text' });
const ATTRS = {
  person: [words('role', 'Role'), words('aliases', 'Also known as')],
  place: [words('kind', 'Kind of place'), { key: 'radius_m', label: 'Uncertainty radius (m)', kind: 'number' }, words('method', 'How this point was found')],
};
const TYPES = ['person', 'organization', 'place', 'equipment-type', 'proof', 'social-post', 'claim', 'media'].map((type) => ({ type, label: type.replace(/^./, (letter) => letter.toUpperCase()), family: 'actor', attrs: ATTRS[type] ?? [], image_gallery: ['person', 'organization', 'equipment-type'].includes(type) }));
/** What a statement may cite, a witness and another statement among them. */
const CITES = { type: 'cites', label: 'cites', inverse_label: 'is cited by', from_types: ['claim'], to_types: ['proof', 'social-post', 'media', 'claim', 'person'], manual: true, action: 'claim', group: '', from_media_kinds: [], to_media_kinds: [] };
let count = 0;
/** What each contradiction filed says: `link id → [the statement, what it contradicts]`. */
const against = new Map();
export const whenOf = (raw, ends) => (raw ? { raw, start: ends ? null : raw.slice(0, 10), end: ends ? raw.slice(0, 10) : raw.split('/')[1] ?? null } : null);
const fields = (body) => ({
  ...('states' in body ? { states: body.states } : {}), ...('about' in body ? { about: body.about[0] } : {}), ...('joins' in body ? { joins: body.joins[0] ?? null } : {}), ...('at' in body ? { at: body.at[0] ?? null } : {}),
  ...Object.fromEntries(['value', 'cites', 'confidence', 'count', 'condition', 'method', 'verbatim', 'status'].filter((key) => key in body).map((key) => [key, body[key]])),
  ...('when' in body ? { when: whenOf(body.when, body.ends) } : {}),
});
function sceneOf({ members }) {
  const { entities, links, statements, sources, truncated } = held;
  if (!held.apart) return { entities, links, statements, sources, outside: {}, truncated };
  const cards = new Set(members);
  const [on, off] = [{}, {}];
  for (const [id, one] of Object.entries(entities)) (cards.has(id) ? on : off)[id] = one;
  const split = (rows, ends) => {
    const [own, far] = [[], []];
    for (const row of rows) {
      const found = ends(row).filter(Boolean);
      if (found.every((id) => on[id])) own.push(row);
      else if (found.some((id) => on[id])) far.push({ ...row, after: own.length });
    }
    return [own, far];
  };
  const [ties, farTies] = split(links, (link) => [link.from, link.to]);
  const [said, farSaid] = split(statements, (claim) => [claim.about, claim.joins ?? claim.at]);
  return { entities: on, links: ties, statements: said, sources: {}, outside: {}, truncated, beyond: { entities: off, links: farTies, statements: farSaid, sources } };
}
const answer = async (method, path, body) => {
  held.calls.push([method, path, body]);
  if (path.includes('relation-types')) return [...RELATIONS, CITES];
  if (path.includes('statement-types')) return STATEMENTS;
  if (path.includes('entity-types')) return TYPES;
  if (path.includes('-types')) return [];
  if (path.startsWith('/api/geo/zone')) return { name: 'Europe/Kyiv' };
  if (path.startsWith('/api/geo/parse')) {
    if (!/\d/.test(body.text)) throw new Error('not a position');
    return { lat: 48.33, lon: 37 };
  }
  if (path.includes('/sources/lookup')) return { title: 'A page', found: held.lookup };
  if (path.endsWith('/walls/scene')) return sceneOf(body);
  if (path.endsWith('/walls')) return method === 'post' ? { name: 'North', title: 'North', revision: 2 } : [];
  if (path.includes('/walls/')) return { name: 'North', title: 'North', revision: 1, spec: held.spec };
  if (path.endsWith('/proofs')) return held.proofs[path.split('/').at(-2)] ?? [];
  if (path.endsWith('/images')) return { images: [] };
  if (path.endsWith('/file-dates') || path.includes('/dates')) return held.dates;
  if (path.includes('/catalog/entities')) {
    const { searchParams } = new URL(path, 'http://case');
    const types = searchParams.get('type')?.split(',') ?? [];
    return { items: [...Object.values(held.entities), ...Object.values(held.sources)].filter((one) => (!types.length || types.includes(one.type)) && one.label.toLowerCase().includes((searchParams.get('q') ?? '').toLowerCase())) };
  }
  if (path.endsWith('/entities')) {
    const made = { id: `new${++count}`, status: 'confirmed', picture: null, proofs: 0, attrs: {}, ...body };
    held.entities = { ...held.entities, [made.id]: made };
    return made;
  }
  if (path.endsWith('/timeline/claims')) {
    const claim = { ...CLAIM, id: `cla${++count}`, ...fields(body) };
    held.statements = [...held.statements, claim];
    return { entity: { id: claim.id, type: 'claim', label: '', attrs: {} } };
  }
  if (path.includes('/timeline/claims/')) {
    held.statements = held.statements.map((claim) => (path.endsWith(`/${claim.id}`) ? { ...claim, ...fields(body) } : claim));
    return {};
  }
  if (path.endsWith('/links')) {
    const same = held.links.find(({ type, from, to }) => type === body.type
      && ((from === body.from_id && to === body.to_id) || (['associated-with', 'partner-of'].includes(type) && from === body.to_id && to === body.from_id)));
    if (same) return same;
    const link = { id: `lnk${++count}`, type: body.type, from: body.from_id, to: body.to_id, nature: body.nature ?? null, confidence: null, status: body.status ?? 'confirmed' };
    if (body.type === 'contradicts') against.set(link.id, [body.from_id, body.to_id]);
    if (body.type === 'contradicts') held.statements = held.statements.map((claim) => (claim.id === body.from_id ? { ...claim, contradicts: [...claim.contradicts, body.to_id] } : claim));
    else held.links = [...held.links, link];
    return link;
  }
  if (path.includes('/links/')) {
    const id = path.split('/').at(-1);
    if (method === 'del') {
      held.links = held.links.filter((link) => link.id !== id);
      const [from, to] = against.get(id) ?? [];
      held.statements = held.statements.map((claim) => (claim.id === from ? { ...claim, contradicts: claim.contradicts.filter((one) => one !== to) } : claim));
    }
    else held.links = held.links.map((link) => (link.id === id ? { ...link, ...body } : link));
    return held.links.find((link) => link.id === id) ?? {};
  }
  if (path.includes('/entities/') && method === 'patch') {
    const id = path.split('/').at(-1);
    const { lat, lon } = body.attrs ?? {};
    const point = lat === undefined ? {} : { point: lat === null ? null : { lat, lon } };
    held.entities = { ...held.entities, [id]: { ...held.entities[id], ...body, attrs: { ...held.entities[id].attrs, ...body.attrs }, ...point } };
    return held.entities[id];
  }
  if (path.includes('/entities/') && method === 'del') {
    const id = path.split('/').at(-1);
    held.statements = held.statements.filter((claim) => claim.id !== id);
    return { trash: `group-${id}` };
  }
  return {};
};
export const api = Object.fromEntries(['get', 'post', 'patch', 'put', 'del'].map((method) => [method, (path, body) => answer(method, path, body)]));

export const thing = (id, type, label, more = {}) => ({ id, type, label, attrs: {}, status: 'confirmed', picture: null, proofs: 0, ...more });
export const claim = (id, states, about, more) => ({ ...CLAIM, id, states, about, ...more });
export const settle = async () => {
  for (let i = 0; i < 8; i += 1) {
    await new Promise((done) => setTimeout(done));
    await tick();
    flushSync();
  }
};
export const text = (at = document.querySelector('.wall-card')) => at?.textContent.replace(/\s+/g, ' ') ?? '';
export const button = (words, at = document) => [...at.querySelectorAll('button')].find((one) => one.textContent.trim().replace(/\s+/g, ' ').includes(words) || one.getAttribute('aria-label')?.includes(words));
export const press = async (words, at) => {
  const one = button(words, at);
  expect(one, `no button says “${words}”`).toBeTruthy();
  one.click();
  await settle();
};
export const type = async (label, words, at = document) => {
  const field = at.querySelector(`[aria-label="${label}"]`);
  field.focus();
  field.value = words;
  field.dispatchEvent(new Event('input', { bubbles: true }));
  field.dispatchEvent(new Event('change', { bubbles: true }));
  field.dispatchEvent(new FocusEvent('blur'));
  field.dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: document.body }));
  await settle();
};
/** One of the case picked in the finder called `label`, or, when it has none of that name, a new one. */
export const choose = async (label, name) => {
  const box = document.querySelector(`[role="dialog"][aria-label="${label}"]`);
  const field = box.querySelector('input');
  field.value = name;
  field.dispatchEvent(new Event('input', { bubbles: true }));
  await settle();
  field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
  await settle();
};
export const sent = (method, part) => held.calls.filter(([one, path]) => one === method && path.includes(part));

export const begin = () => Object.assign(held, {
  entities: {
    radko: thing('radko', 'person', 'Radko Vescar', { attrs: { role: 'Colonel' } }), ilen: thing('ilen', 'person', 'Ilen Corin'), bde: thing('bde', 'organization', '41st Brigade', { attrs: { echelon: 'brigade', arm: 'mechanized' } }),
    kiln: thing('kiln', 'place', 'Kiln crossing', { point: { lat: 48, lon: 37 } }), osk: thing('osk', 'place', 'Osk depot', { point: { lat: 48.33, lon: 37 } }),
  },
  links: [{ id: 'l1', type: 'leads', from: 'radko', to: 'bde', nature: null, confidence: 2, status: 'confirmed' }],
  statements: [], sources: { post: { id: 'post', type: 'social-post', label: 'A post', by: 'Tamsin Rook', at: '2026-03-14' }, page: { id: 'page', type: 'proof', label: 'Kiln crossing proof', by: '@tamsin rook', at: '2026-03-15' } },
  proofs: {}, dates: [], calls: [], lookup: [], apart: false, truncated: false,
});
