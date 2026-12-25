import { expect, test } from '@playwright/test';
import { CASE_ID, PANEL_PATH, installAppFixture, openProofWithPanel, showProofTab } from './app.fixture.js';
import { installWallFixture } from './wall.fixture.js';

/**
 * The panel of what is picked on a wall, how each tie is known, a proof that says who it shows,
 * and the wall as a picture. Names are invented.
 */
const entity = (id, type, label, attrs = {}) => ({ id, type, label, attrs });
const ENTITIES = [
  entity('radko', 'person', 'Radko Vescar'),
  entity('ilen', 'person', 'Ilen Corin'),
  entity('brigade', 'organization', '41st Brigade', { echelon: 'brigade' }),
  entity('page', 'media', 'Order of the day'),
  entity('letter', 'media', 'Letter from the depot'),
];
const LINKS = [{ id: 'lnk_leads', type: 'leads', from: 'radko', to: 'brigade' }];
const at = (x, y) => ({ x, y, auto: false });
const WALL = {
  name: 'North road',
  spec: {
    version: 1, view: 'people', day: '2026-03-20',
    people: { cards: { radko: at(0, 0), ilen: at(0, 260), brigade: at(420, 0) }, groups: [], free: [], lines: [], hidden: [], shown: [] },
    orbat: { roots: [], sides: {}, loose: [], order: {} }, family: { roots: [] },
  },
};

/** The wall fixture, whose statements also take what contradicts them. */
async function install(page, start = {}) {
  const held = await installWallFixture(page, { entities: ENTITIES, links: LINKS, walls: [WALL], ...start });
  await page.route(`**/api/cases/${CASE_ID}/links`, (route) => {
    const body = route.request().postDataJSON();
    if (body.type !== 'contradicts') return route.fallback();
    held.statements.find((claim) => claim.id === body.from_id).contradicts.push(body.to_id);
    return route.fulfill({ json: { id: 'lnk_against', type: 'contradicts', from: body.from_id, to: body.to_id } });
  });
  await page.route(`**/api/cases/${CASE_ID}/entities/*/proofs`, (route) => route.fulfill({ json: [] }));
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/#wall');
  await page.getByRole('button', { name: /North road/ }).first().click();
  await expect(cardOf(page, 'Radko Vescar')).toBeVisible();
  return held;
}
const cardOf = (page, name) => page.getByRole('button', { name: new RegExp(`^${name}, `) });
const choose = async (page, dialog, name) => {
  const field = page.getByRole('dialog', { name: dialog }).getByRole('searchbox');
  await field.fill(name);
  await page.getByRole('option', { name: new RegExp(name) }).first().click();
};

test('a tie gets its day, a source and another that says otherwise', async ({ page }) => {
  const held = await install(page);
  await cardOf(page, '41st Brigade').click();
  const panel = page.getByRole('complementary', { name: '41st Brigade' });
  await expect(panel.getByLabel('Name', { exact: true })).toHaveValue('41st Brigade');

  // the undated tie opens in place, and a day typed in it is all it takes
  await panel.getByRole('button', { name: /Led by/ }).click();
  const since = panel.getByLabel('Since when');
  await since.fill('14/03/2026');
  await since.press('Enter');
  await expect.poll(() => held.statements.length).toBe(1);
  expect(held.statements[0]).toMatchObject({ states: 'led-by', about: 'brigade', joins: 'radko', when: { start: '2026-03-14' } });
  // filed first, then the undated one goes: two requests
  await expect.poll(() => held.links, 'the dated tie takes the place of the undated one').toHaveLength(0);
  await expect(panel.getByText('since 14 Mar 2026').first()).toBeVisible();

  await panel.getByRole('button', { name: 'Add a source' }).click();
  // Enter files nothing while nothing is typed: the first of the list was never chosen
  const finder = page.getByRole('dialog', { name: 'Add a source' }).getByRole('searchbox');
  await expect(finder).toBeFocused();
  await expect(page.getByRole('dialog', { name: 'Add a source' }).getByRole('option').first()).toBeVisible();
  await finder.press('Enter');
  await expect(finder).toBeVisible();
  expect(held.statements[0].cites).toEqual([]);
  await choose(page, 'Add a source', 'Order of the day');
  await expect(panel.getByRole('list', { name: 'Sources' }).getByText('Order of the day')).toBeVisible();
  expect(held.statements[0].cites).toEqual(['page']);

  await panel.getByRole('button', { name: 'Something says otherwise' }).click();
  await panel.getByRole('button', { name: 'Somebody else leads it…' }).click();
  await choose(page, 'Somebody else leads it', 'Ilen Corin');
  await panel.getByRole('button', { name: 'Which source says so?' }).click();
  await choose(page, 'Which source says so?', 'Letter from the depot');
  await panel.getByRole('button', { name: 'Add it' }).click();
  const against = panel.getByRole('region', { name: 'What says otherwise' });
  await expect(against).toContainText('Ilen Corin');
  await expect(against).toContainText('Letter from the depot');
  await expect.poll(() => held.statements).toHaveLength(2);
  expect(held.statements[1]).toMatchObject({ states: 'led-by', about: 'brigade', joins: 'ilen', cites: ['letter'], contradicts: [held.statements[0].id] });

  // one press back takes the contrary off whole
  await page.keyboard.press('Control+z');
  await expect(against).toHaveCount(0);
  await expect.poll(() => held.statements).toHaveLength(1);
});

test('what is typed twice while the case is slow stays with its own tie, another card opened or none', async ({ page }) => {
  const since = (id, about, raw) => ({ id, states: 'member-of', about, joins: 'brigade', at: null, value: null, label: '', when: { raw, start: raw, end: null, approx: false }, confidence: 'certain', cites: [], contradicts: [], status: 'confirmed' });
  const held = await install(page, { links: [], statements: [since('cla_radko', 'radko', '2020-01-01'), since('cla_ilen', 'ilen', '2025-01-01')] });
  let open;
  await page.route(`**/api/cases/${CASE_ID}/timeline/claims/*`, async (route) => {
    if (route.request().method() === 'PATCH') await open;
    return route.fallback();
  });
  const days = () => held.statements.map((claim) => claim.when.raw);
  const panel = (name) => page.getByRole('complementary', { name });
  for (const [first, second, away] of [
    ['05/01/2021', '05/01/2022', async () => {
      await cardOf(page, 'Ilen Corin').click();
      await panel('Ilen Corin').getByRole('button', { name: /41st Brigade/ }).first().click();
      await expect(panel('Ilen Corin').getByLabel('Since when')).toHaveValue('01/01/2025');
    }],
    ['05/01/2023', '05/01/2024', () => panel('Radko Vescar').getByRole('button', { name: 'Close' }).click()],
  ]) {
    let release;
    open = new Promise((done) => { release = done; });
    await cardOf(page, 'Radko Vescar').click();
    await panel('Radko Vescar').getByRole('button', { name: /41st Brigade/ }).first().click();
    const field = panel('Radko Vescar').getByLabel('Since when');
    await field.fill(first);
    await field.press('Enter');
    await field.fill(second);
    await away();
    release();
    await expect.poll(days).toEqual([second.split('/').reverse().join('-'), '2025-01-01']);
  }
});

test('the gaps name what is missing and open the card it is about', async ({ page }) => {
  await install(page, { links: [] });
  // a leader nobody named is found out, not settled: it is counted in the list alone
  const button = page.getByRole('button', { name: 'To check' });
  await button.click();
  const list = page.getByRole('dialog', { name: 'To check' });
  await list.getByRole('button', { name: /41st Brigade.*no known leader/i }).click();
  await expect(page.getByRole('complementary', { name: '41st Brigade' })).toBeVisible();
});

test('who has no card is read by name, put on the wall in one press, and in no picture before that', async ({ page }) => {
  const place = (id, label, lat) => ({ ...entity(id, 'place', label), point: { lat, lon: 31.4 } });
  const said = (id, states, about, more) => ({ id, states, about, joins: null, at: null, value: null, label: '', when: null, confidence: 'certain', cites: ['page'], contradicts: [], status: 'confirmed', ...more });
  const seen = (id, where, raw) => said(id, 'seen-at', 'ilen', { at: where, when: { raw, start: '2026-03-14', end: null, approx: false } });
  await install(page, {
    entities: [...ENTITIES, entity('oren', 'person', 'Oren Falk'), place('kiln', 'Kiln crossing', 48), place('osk', 'Osk depot', 48.33)],
    statements: [
      said('cla_oren', 'led-by', 'brigade', { joins: 'oren', when: { raw: '2026-03-16', start: '2026-03-16', end: null, approx: false } }),
      said('cla_base', 'based-at', 'brigade', { at: 'osk' }), seen('cla_one', 'kiln', '2026-03-14T09:10'), seen('cla_two', 'osk', '2026-03-14T09:22'),
    ],
  });
  await cardOf(page, '41st Brigade').click();
  const panel = page.getByRole('complementary', { name: '41st Brigade' });
  await expect(panel.getByRole('button', { name: /Led by Oren Falk/ }).first()).toBeVisible();
  await expect(panel.getByRole('button', { name: /Based at Osk depot/ }).first()).toBeVisible();
  await expect(panel).not.toContainText('No known');

  await page.getByRole('button', { name: /[Pp]icture/ }).first().click();
  const picture = page.getByRole('dialog', { name: 'Picture of this wall' }).getByRole('img', { name: /North road/ });
  const src = await picture.getAttribute('src');
  const svg = await page.evaluate((url) => fetch(url).then((answer) => answer.text()), src);
  expect(svg).toContain('41st Brigade');
  for (const name of ['Falk', 'Osk', 'Kiln']) expect(svg).not.toContain(name);
  await page.keyboard.press('Escape');

  await panel.getByRole('button', { name: 'Put Oren Falk on the wall' }).click();
  await expect(cardOf(page, 'Oren Falk')).toBeVisible();
  await page.keyboard.press('Control+z');
  await expect(cardOf(page, 'Oren Falk')).toHaveCount(0);

  // two sightings are compared with neither place on the wall, and one press puts both there
  const settle = page.getByRole('button', { name: '1 to settle' });
  await settle.click();
  const [list, bar] = [await page.getByRole('dialog', { name: 'To check' }).boundingBox(), await settle.boundingBox()];
  expect(list.y, 'the list never covers the bar it opens from').toBeGreaterThanOrEqual(bar.y + bar.height);
  await page.getByRole('button', { name: /Ilen Corin.*twelve minutes and 37 km apart/ }).click();
  await page.getByRole('button', { name: 'Put both places on the wall' }).click();
  await expect(cardOf(page, 'Kiln crossing')).toBeVisible();
  await expect(cardOf(page, 'Osk depot')).toBeVisible();
});

test('the wall leaves as a picture, a name and a home hidden in the file itself', async ({ page }) => {
  const home = { ...entity('lane', 'place', '8 Tannery Lane'), point: { lat: -41.6032, lon: 62.9817 } };
  const cards = { ...WALL.spec.people.cards, lane: at(420, 260) };
  await install(page, {
    entities: [...ENTITIES, home], links: [...LINKS, { id: 'lnk_home', type: 'based-at', from: 'ilen', to: 'lane', nature: 'home' }],
    walls: [{ ...WALL, spec: { ...WALL.spec, people: { ...WALL.spec.people, cards } } }],
  });
  // what is hidden is the server's to say (`engine/wallhidden.py`)
  const asked = [];
  await page.route(`**/api/cases/${CASE_ID}/walls/hide`, (route) => {
    const body = route.request().postDataJSON();
    asked.push(body);
    const words = body.words.map((one) => one.replace(/Radko Vescar|Ilen Corin|8 Tannery Lane|-41\.\d+, 62\.\d+/g, '•••'));
    return route.fulfill({ json: { words, places: ['lane'], ties: ['lnk_home'], shared: [], photos: [] } });
  });
  const written = [];
  await page.route(`**/api/cases/${CASE_ID}/plates`, (route) => {
    written.push(route.request().postDataJSON());
    return route.fulfill({ json: { file: 'north-road.svg', path: '/exports/views/north-road.svg', bytes: 10 } });
  });
  await page.getByRole('button', { name: /[Pp]icture/ }).first().click();
  const dialog = page.getByRole('dialog', { name: 'Picture of this wall' });
  await expect(dialog.getByRole('img', { name: /North road/ })).toBeVisible();
  const src = await dialog.getByRole('img', { name: /North road/ }).getAttribute('src');
  expect(await page.evaluate((url) => fetch(url).then((answer) => answer.text()), src)).toContain('Tannery');
  await dialog.getByRole('checkbox', { name: /Names of people/ }).check();
  await expect(dialog.getByRole('checkbox', { name: /Homes/ })).toBeChecked();
  await dialog.getByRole('radio', { name: 'SVG' }).click();
  await dialog.getByRole('button', { name: 'Save the file' }).click();
  await expect.poll(() => written.length).toBe(1);
  expect(asked.at(-1)).toMatchObject({ names: true, homes: true });
  expect(written[0].format).toBe('svg');
  expect(written[0].svg).toContain('41st Brigade');
  expect(written[0].svg).toContain('20 Mar 2026');
  for (const hidden of ['Vescar', 'Tannery', '-41.60', 'lives at']) expect(written[0].svg).not.toContain(hidden);
  await expect(dialog).toHaveCount(0);
});

test('a proof says which unit lost what, and asks before one loss is counted twice', async ({ page }) => {
  const framed = { path: PANEL_PATH, provider_label: 'Esri', lat: 48.8584, lon: 2.2945, center_lat: 48.8584, center_lon: 2.2945, zoom: 17, fetched_at: '2026-09-01T10:00:00Z' };
  const fixture = await installAppFixture(page, { satCaptures: [framed] });
  const case_ = { tank: entity('tank', 'equipment-type', 'T-90M'), brigade: entity('brigade', 'organization', '41st Brigade') };
  await page.route(`**/api/cases/${CASE_ID}/catalog/entities*`, (route) => {
    const url = new URL(route.request().url());
    const types = (url.searchParams.get('type') ?? '').split(',').filter(Boolean);
    const items = Object.values(case_).filter((one) => !types.length || types.includes(one.type));
    return types.some((type) => ['equipment-type', 'organization'].includes(type)) ? route.fulfill({ json: { items, next_cursor: null, total: items.length } }) : route.fallback();
  });
  await page.route(`**/api/cases/${CASE_ID}/walls/scene`, (route) => {
    const { members } = route.request().postDataJSON();
    return route.fulfill({ json: { entities: Object.fromEntries(members.map((id) => [id, case_[id]])), links: [], statements: [], sources: {}, outside: {}, moved: {}, truncated: false } });
  });
  const asked = [];
  await page.route(`**/api/cases/${CASE_ID}/losses-near*`, (route) => {
    asked.push(new URL(route.request().url()).searchParams.get('when'));
    return route.fulfill({ json: [{ id: 'cla_known', label: '41st Brigade lost 3 × T-90M', when: '2026-03-12', count: 3, condition: 'destroyed', from: 'Depot, from above' }] });
  });
  await openProofWithPanel(page);
  await showProofTab(page, 'Proof');
  await page.locator('#proof-when').fill('12/03/2026');
  await page.locator('#proof-when').blur();

  await page.getByRole('button', { name: 'Add a person, a unit or equipment' }).click();
  await choose(page, 'Who or what is seen', 'T-90M');
  await page.getByRole('spinbutton', { name: 'How many T-90M' }).fill('3');
  await page.getByRole('button', { name: 'Whose?' }).click();
  await choose(page, 'Whose it is', '41st Brigade');
  await page.getByRole('button', { name: 'Destroyed' }).click();

  // the case already counts one like it that week: the proof becomes one more source of it
  await expect(page.getByText('Already counted?')).toBeVisible();
  expect(asked.at(-1)).toContain('2026-03-12');
  await page.getByRole('button', { name: 'The same one' }).click();
  await expect(page.getByText(/one more source of it/)).toBeVisible();

  await page.getByRole('button', { name: 'Save proof', exact: true }).click();
  await page.getByRole('dialog', { name: 'Check the point' }).getByRole('button', { name: 'Use this point' }).click();
  await expect.poll(() => fixture.proofSaves.length).toBe(1);
  expect(fixture.proofSaves[0].spec.seen).toEqual([expect.objectContaining({ entity: 'tank', of: 'brigade', count: 3, condition: 'destroyed', same: 'cla_known' })]);
});
