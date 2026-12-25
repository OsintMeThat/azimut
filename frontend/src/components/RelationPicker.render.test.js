// @vitest-environment happy-dom
/** A relation stated by hand, with what kind of tie it is where the verb takes one. */
import { afterEach, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { relationTypes, statementTypes } from '../../e2e/app.fixture.js';

const TILDA = { id: 'tilda', type: 'person', label: 'Tilda Maren', attrs: {} };
let results = [];
const get = vi.fn(async (url) => {
  if (url.includes('/relation-types')) return relationTypes;
  if (url.includes('/statement-types')) return statementTypes;
  if (url.includes('/catalog/entities')) return { items: results };
  return [];
});
vi.mock('../lib/api.js', () => ({ api: { get } }));
vi.mock('../lib/state.svelte.js', () => ({ caseState: { current: { id: 'c' } } }));

const { default: RelationPicker } = await import('./RelationPicker.svelte');
const { loadRelationTypes } = await import('../lib/relations.svelte.js');

let live = null;
afterEach(() => {
  if (live) unmount(live);
  document.body.innerHTML = '';
});
async function settle() {
  for (let i = 0; i < 12; i += 1) await Promise.resolve();
  flushSync();
}

async function open(found) {
  results = [found];
  await loadRelationTypes();
  const target = document.createElement('div');
  document.body.append(target);
  const oncommit = vi.fn(async () => {});
  live = mount(RelationPicker, {
    target,
    props: { subjectType: 'person', subject: { id: 'oren', type: 'person', attrs: {} }, subjectId: 'oren', expanded: true, oncommit },
  });
  await settle();
  target.querySelector('.result').click();
  await settle();
  return { target, oncommit };
}
const add = async (target) => {
  [...target.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Add relation').click();
  await settle();
};

it('asks what a place is to somebody, from the words the case knows', async () => {
  const { target, oncommit } = await open({ id: 'quay', type: 'place', label: '4 Quay Street', attrs: {} });
  const kind = target.querySelector('select.nature');
  expect([...kind.options].map((one) => one.textContent)).toEqual(['Base', 'Home', 'Work']);
  kind.value = 'home';
  kind.dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
  await add(target);
  expect(oncommit.mock.calls[0][0]).toMatchObject({ entityId: 'quay', type: 'based-at', direction: 'out', nature: 'home' });
});

it('offers the ties two people can have, and asks a couple what kind', async () => {
  const { target, oncommit } = await open(TILDA);

  const verbs = target.querySelector('.verb-select');
  expect([...verbs.options].map((one) => one.textContent)).toEqual([
    'is associated with', 'is a parent of', 'is a child of', 'is the partner of',
  ]);
  verbs.value = 'parent-of:in';
  verbs.dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
  expect(target.querySelector('.nature')).toBeNull();

  verbs.value = 'partner-of:out';
  verbs.dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
  const kind = target.querySelector('.nature');
  expect(kind.placeholder).toBe('What kind of couple');
  kind.value = 'married';
  kind.dispatchEvent(new Event('input', { bubbles: true }));
  await settle();
  await add(target);
  expect(oncommit.mock.calls[0][0]).toMatchObject({ entityId: 'tilda', type: 'partner-of', direction: 'out', nature: 'married' });
});
