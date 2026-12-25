import { CASE_ID, installAppFixture, relationTypes } from './app.fixture.js';

/**
 * A case that keeps what is done to it, for the Wall: its people, their ties, its statements
 * and its walls, in memory for the life of the page, so a reload reads back what was saved.
 *
 * `start` gives it entities, links, statements and walls. Names in a spec are invented.
 */
const attr = (key, label, more = {}) => ({ key, label, kind: 'text', rungs: [], options: [], minimum: null, maximum: null, ...more });
const TYPES = [
  { type: 'person', label: 'Person', family: 'actor', icon: 'user', identity_label: 'Full name', attrs: [attr('aliases', 'Other names'), attr('role', 'Role'), attr('born', 'Born', { kind: 'temporal' })] },
  { type: 'organization', label: 'Organization', family: 'actor', icon: 'layers', identity_label: 'Organization name', attrs: [attr('echelon', 'Echelon'), attr('country', 'Country')] },
  { type: 'account', label: 'Account', family: 'identifier', icon: 'at', attrs: [attr('platform', 'Platform')] },
  { type: 'phone', label: 'Phone', family: 'identifier', icon: 'phone', attrs: [] },
  { type: 'vehicle', label: 'Vehicle', family: 'asset', icon: 'car', attrs: [attr('plate', 'Plate')] },
  { type: 'place', label: 'Place', family: 'place', icon: 'pin', attrs: [attr('lat', 'Latitude', { kind: 'number' }), attr('lon', 'Longitude', { kind: 'number' })] },
  { type: 'media', label: 'Media', family: 'collected', icon: 'image', attrs: [] },
  { type: 'claim', label: 'Claim', family: 'claim', icon: 'flag', attrs: [] },
].map((type) => ({ identity_placeholder: '', hint: '', manual: true, mergeable: !['media', 'claim'].includes(type.type), image_gallery: true, role: 'subject', ...type }));

const spanOf = (raw) => {
  if (!raw) return null;
  const [start, end = null] = raw.split('/');
  return { raw, start, end, approx: false };
};

export async function installWallFixture(page, start = {}) {
  await installAppFixture(page, start.app);
  let next = 1;
  const id = (prefix) => `${prefix}_${String(next++).padStart(4, '0')}`;
  const held = {
    entities: new Map((start.entities ?? []).map((entity) => [entity.id, { attrs: {}, status: 'confirmed', by: 'user', picture: null, point: null, proofs: 0, ...entity }])),
    links: [...(start.links ?? [])].map((link) => ({ confidence: null, nature: null, status: 'confirmed', by: 'user', ...link })),
    statements: [...(start.statements ?? [])],
    walls: new Map((start.walls ?? []).map((wall) => [wall.name, { revision: 1, updated_at: '2026-12-20T10:00:00Z', thumb: null, title: wall.name, ...wall }])),
    trash: new Map(),
    calls: [],
  };
  const base = `**/api/cases/${CASE_ID}`;
  const json = (route, body, status = 200) => route.fulfill({ status, json: body });
  const on = (path, methods) => page.route(`${base}${path}`, (route) => {
    const request = route.request();
    const go = methods[request.method()];
    if (!go) return route.fallback();
    const url = new URL(request.url());
    const parts = url.pathname.split('/').map(decodeURIComponent);
    let body = null;
    try { body = request.postDataJSON(); } catch { /* a form, which is not read here */ }
    held.calls.push([request.method(), url.pathname]);
    return go({ route, body, url, last: parts.at(-1), name: parts[5] });
  });
  const row = (wall) => ({
    name: wall.name, title: wall.title, view: wall.spec.view, cards: Object.keys(wall.spec.people.cards).length, units: 0, family: 0, updated_at: wall.updated_at, thumb: null,
  });
  const inScene = (members) => {
    const shown = new Set(members.filter((one) => held.entities.has(one)));
    const both = (a, b) => shown.has(a) && (!b || shown.has(b));
    const outside = {};
    const count = (a, b) => { if (shown.has(a) !== shown.has(b)) { const one = shown.has(a) ? a : b; outside[one] = (outside[one] ?? 0) + 1; } };
    for (const link of held.links) count(link.from, link.to);
    /** The rows between two cards, and those with something that has none, each saying how many of the first it follows. */
    const split = (rows, ends) => {
      const [own, far] = [[], []];
      for (const row of rows) {
        if (both(...ends(row))) own.push(row);
        else if (ends(row).some((one) => shown.has(one))) far.push({ ...row, after: own.length });
      }
      return [own, far];
    };
    const [links, farLinks] = split(held.links, (link) => [link.from, link.to]);
    const [statements, farStatements] = split(held.statements, (claim) => [claim.about, claim.joins ?? claim.at]);
    const known = (ids) => Object.fromEntries([...new Set(ids)].filter((one) => held.entities.has(one)).map((one) => [one, held.entities.get(one)]));
    const cited = (claims) => Object.fromEntries(Object.entries(known(claims.flatMap((claim) => claim.cites ?? []))).map(([one, { type, label }]) => [one, { id: one, type, label, by: null, at: null, reliability: null, picture: null }]));
    const away = [...farLinks.flatMap((link) => [link.from, link.to]), ...farStatements.flatMap((claim) => [claim.about, claim.joins ?? claim.at])].filter((one) => !shown.has(one));
    return {
      entities: known(shown), links, statements, sources: cited(statements), outside, moved: {}, truncated: false,
      beyond: { entities: known(away), links: farLinks, statements: farStatements, sources: cited(farStatements) },
    };
  };

  await page.route('**/api/cases/relation-types', (route) => json(route, relationTypes));
  await page.route('**/api/cases/entity-types', (route) => json(route, TYPES));
  await on('/walls', {
    GET: ({ route }) => json(route, [...held.walls.values()].map(row).sort((a, b) => b.updated_at.localeCompare(a.updated_at))),
    POST: ({ route, body }) => {
      const before = body.name ? held.walls.get(body.name) : null;
      if (body.name && !before) return json(route, { detail: 'no such wall in the case' }, 404);
      if (before && body.revision !== before.revision) return json(route, { detail: 'this wall changed since it was opened here' }, 409);
      let name = body.title;
      for (let i = 2; name !== before?.name && held.walls.has(name); i += 1) name = `${body.title} ${i}`;
      if (before) held.walls.delete(before.name);
      const wall = { name, title: name, revision: (before?.revision ?? 0) + 1, updated_at: new Date().toISOString(), spec: body.spec, thumb: null };
      held.walls.set(name, wall);
      return json(route, wall);
    },
  });
  await on('/walls/*', {
    GET: ({ route, last }) => (held.walls.has(last) ? json(route, held.walls.get(last)) : json(route, { detail: 'wall not found' }, 404)),
    DELETE: ({ route, last }) => (held.walls.delete(last), json(route, { deleted: ['x'], trash: 'trash_wall' })),
  });
  await on('/walls/scene', { POST: ({ route, body }) => json(route, inScene([...body.members, ...body.roots, ...body.family])) });
  await on('/walls/*/duplicate', {
    POST: ({ route, name }) => {
      const from = held.walls.get(name);
      const copy = { ...structuredClone(from), name: `${name} copy`, title: `${name} copy`, revision: 1, updated_at: new Date().toISOString() };
      held.walls.set(copy.name, copy);
      return json(route, copy);
    },
  });
  await on('/walls/*/thumb', { PUT: ({ route }) => json(route, { thumb: null }) });
  await on('/walls/around/*', {
    GET: ({ route, last }) => {
      const others = new Set(held.links.filter((link) => link.from === last || link.to === last).map((link) => (link.from === last ? link.to : link.from)));
      return json(route, { items: [...others].map((one) => held.entities.get(one)).filter(Boolean), truncated: false });
    },
  });

  /** Out of the case in one group, their ties with them, and back whole. */
  const discard = (ids) => {
    const group = id('trash');
    const links = held.links.filter((link) => ids.includes(link.from) || ids.includes(link.to));
    const claims = held.statements.filter((one) => ids.includes(one.id));
    held.trash.set(group, { entities: ids.map((one) => held.entities.get(one)).filter(Boolean), links, claims });
    for (const one of ids) held.entities.delete(one);
    held.links = held.links.filter((link) => !links.includes(link));
    held.statements = held.statements.filter((one) => !claims.includes(one));
    return { deleted: ids, trash: group };
  };
  const bringBack = ({ entities = [], links, claims = [] }) => {
    for (const entity of entities) held.entities.set(entity.id, entity);
    held.links.push(...links);
    held.statements.push(...claims);
  };
  await on('/entities', {
    POST: ({ route, body }) => {
      const { lat, lon } = body.attrs ?? {};
      const entity = { id: id(body.type.slice(0, 3)), type: body.type, label: body.label, attrs: body.attrs ?? {}, status: 'confirmed', by: 'user', picture: null, point: Number.isFinite(lat) ? { lat, lon } : null, proofs: 0 };
      held.entities.set(entity.id, entity);
      return json(route, entity);
    },
  });
  await on('/entities/*', {
    PATCH: ({ route, body, last }) => {
      const now = held.entities.get(last);
      const attrs = { ...now.attrs, ...body.attrs };
      for (const [key, value] of Object.entries(attrs)) if (value === null) delete attrs[key];
      held.entities.set(last, { ...now, ...body, attrs });
      return json(route, held.entities.get(last));
    },
    DELETE: ({ route, last }) => json(route, discard([last])),
  });
  await on('/entities/delete', { POST: ({ route, body }) => json(route, discard(body.ids)) });
  await on('/trash/*/restore', { POST: ({ route, url }) => { bringBack(held.trash.get(url.pathname.split('/').at(-2))); return json(route, { restored: 1 }); } });
  await on('/links', {
    POST: ({ route, body }) => {
      const link = { id: id('lnk'), type: body.type, from: body.from_id, to: body.to_id, confidence: null, nature: body.nature ?? null, status: body.status ?? 'confirmed', by: 'user' };
      held.links.push(link);
      return json(route, link);
    },
  });
  await on('/links/*', {
    PATCH: ({ route, body, last }) => { const link = held.links.find((one) => one.id === last); Object.assign(link, body); return json(route, link); },
    DELETE: ({ route, last }) => { held.links = held.links.filter((link) => link.id !== last); return json(route, { ok: true }); },
  });
  // a statement given no words says what its fields say, as the server writes it
  const said = (body) => [held.entities.get(body.about?.[0])?.label, body.states, held.entities.get(body.joins?.[0] ?? body.at?.[0])?.label ?? body.value].filter(Boolean).join(' ');
  const claimed = (body, was = {}) => ({
    ...was, id: was.id ?? id('cla'), label: body.statement ?? was.label ?? said(body), states: body.states ?? was.states, about: body.about?.[0] ?? was.about, joins: body.joins ? body.joins[0] ?? null : was.joins ?? null,
    at: body.at ? body.at[0] ?? null : was.at ?? null, value: body.value ?? was.value ?? null, when: 'when' in body ? spanOf(body.when) : was.when ?? null, count: body.count ?? was.count ?? null,
    condition: body.condition ?? was.condition ?? null, confidence: 'confidence' in body ? body.confidence : was.confidence ?? null, method: null, verbatim: null, cites: body.cites ?? was.cites ?? [], contradicts: [], status: 'confirmed', by: 'user',
  });
  await on('/timeline/claims', { POST: ({ route, body }) => { const claim = claimed(body); held.statements.push(claim); return json(route, { entity: { id: claim.id, type: 'claim', label: claim.label, attrs: {} } }); } });
  await on('/timeline/claims/*', {
    PATCH: ({ route, body, last }) => {
      const at = held.statements.findIndex((one) => one.id === last);
      held.statements[at] = claimed(body, held.statements[at]);
      return json(route, { entity: { id: last, type: 'claim', label: held.statements[at].label } });
    },
  });
  await on('/catalog/entities*', {
    GET: ({ route, url }) => {
      const types = (url.searchParams.get('type') ?? '').split(',').filter(Boolean);
      const term = (url.searchParams.get('q') ?? '').toLowerCase();
      const items = [...held.entities.values()].filter((entity) => (!types.length || types.includes(entity.type)) && entity.label.toLowerCase().includes(term)).reverse();
      return json(route, { items, next_cursor: null, total: items.length });
    },
  });
  await on('/catalog/summary', {
    GET: ({ route }) => {
      const by_type = {};
      for (const entity of held.entities.values()) by_type[entity.type] = (by_type[entity.type] ?? 0) + 1;
      return json(route, { by_type, total: held.entities.size });
    },
  });
  return held;
}
