/**
 * A case saved online, against real servers: one computer saves it, saves what changed and another
 * brings it back; then two people work on it at once, put it together, and hold the same case.
 * The place is a folder both computers see, as a drive's app keeps one.
 */
import { expect, test } from '@playwright/test';
import { mkdirSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { PYTHON, disk, startAzimut } from './azimut.fixture.js';

const PASSWORD = 'a harbour at dusk';
const EXAMPLE = 'Example case (fictional)';

test.describe.configure({ mode: 'serial' });
test.skip(!PYTHON, 'needs the backend: run uv sync first');
// a whole case sealed, carried and opened again, several times
test.setTimeout(180_000);

let shared;
let kestrel;
let heron;
const cases = {}; // whose computer -> the case there

const button = (page) => page.locator('[data-guide="saves.button"]');
const panel = (page) => page.getByRole('dialog', { name: 'Saves online' });
const bring = (page) => page.getByRole('dialog', { name: 'Bring a case back' });
const on = (computer, path = '') => `/api/cases/${cases[computer.name]}${path}`;
const state = (computer) => computer.ask('GET', on(computer, '/online'));
const file = (computer, type, label, attrs) => computer.ask('POST', on(computer, '/entities'), { type, label, attrs });

async function sit(page, computer) {
  await page.addInitScript((last) => {
    if (last) localStorage.setItem('azimut:lastCase', last);
    localStorage.setItem('azimut:post-extension', 'not-now');
  }, cases[computer.name] ?? '');
  await page.goto(computer.page);
}

/** Save from the button, whatever its panel calls the press, and see what it says once done. */
async function save(page, label = /^Save\b/, done = 'Saved') {
  await button(page).click();
  await panel(page).getByRole('button', { name: label }).last().click();
  // whole: "Heron saved 18:42, while you worked" is there before the press
  await expect(panel(page).getByRole('heading', { name: done, exact: true })).toBeVisible({ timeout: 60_000 });
  await page.keyboard.press('Escape');
  await expect(panel(page)).toBeHidden();
}

/** *Bring a case back* looks in a folder, which chooses it for none of one's own cases. */
async function lookIn(page, folder) {
  await bring(page).getByText('Another folder', { exact: true }).click();
  const walk = page.getByRole('dialog', { name: 'Look in a folder' });
  await walk.getByRole('button', { name: folder }).click();
  await walk.getByRole('button', { name: 'Look here' }).click();
  await bring(page).getByRole('button', { name: 'Look there' }).click();
}

/** Where the analyst's own cases go, which only the app itself may read. */
const ownPlace = (page) => page.evaluate(async () => (await (await fetch('/api/saves/places')).json()).chosen);

test.beforeAll(async ({}, info) => {
  const pages = info.project.use.baseURL;
  shared = disk();
  for (const name of ['Shared drive', 'For the desk']) mkdirSync(join(shared.home, name));
  [kestrel, heron] = await Promise.all([startAzimut(shared, 'kestrel', { pages, me: 'Kestrel' }), startAzimut(shared, 'heron', { pages, me: 'Heron' })]);
  const made = await kestrel.ask('POST', '/api/cases/example');
  cases.kestrel = made.case_id;
  await expect.poll(async () => (await kestrel.ask('GET', `/api/cases/${made.case_id}/bundle/jobs/${made.job_id}`)).state, { timeout: 60_000 }).toBe('ready');
});

test.afterAll(async () => {
  await Promise.all([kestrel?.stop(), heron?.stop()]);
  shared?.clear();
});

test('a case is saved, what changed is saved after it, and another computer brings it back', async ({ page, context }) => {
  await sit(page, kestrel);

  // the first time: where, then a password
  await expect(button(page)).toContainText('Save online');
  await button(page).click();
  await panel(page).getByText('Another folder', { exact: true }).click();
  const walk = page.getByRole('dialog', { name: 'Where to save your cases' });
  await walk.getByRole('button', { name: 'Shared drive' }).click();
  await walk.getByRole('button', { name: 'Save them here' }).click();
  await panel(page).getByRole('button', { name: 'Use this place' }).click();
  await expect(panel(page).getByRole('heading', { name: 'Save this case online' })).toBeVisible();
  const send = panel(page).getByRole('button', { name: /^Save\b/ }).last();
  await expect(send).toBeDisabled();
  await panel(page).getByLabel('Password for this case').fill(PASSWORD);
  await panel(page).getByLabel('The same again').fill(PASSWORD);
  await send.click();
  await expect(panel(page).getByRole('heading', { name: 'Saved', exact: true })).toBeVisible({ timeout: 60_000 });
  await page.keyboard.press('Escape');
  // nothing in the folder says what the case is
  const names = readdirSync(join(shared.home, 'Shared drive'), { recursive: true }).join('\n');
  expect(names.length).toBeGreaterThan(0);
  expect(names).not.toMatch(/example|fictional|\.jpg|\.db/i);

  // a change, counted by the button, then the second save
  await file(kestrel, 'place', 'The launch', { lat: 29.6716, lon: -84.8653 });
  await expect(button(page)).toContainText('1 to save', { timeout: 30_000 });
  await button(page).click();
  await expect(panel(page)).toContainText('1 place added');
  await page.keyboard.press('Escape');
  await save(page);
  expect((await state(kestrel)).due).toBeNull();

  // another computer, with no case and no key
  const other = await context.newPage();
  await sit(other, heron);
  await other.getByRole('button', { name: 'Bring a case back' }).first().click();
  await lookIn(other, 'Shared drive');
  await expect(bring(other).getByRole('heading', { name: 'A locked case' })).toBeVisible();
  await bring(other).getByLabel('Its password').fill('a harbour at noon');
  await other.keyboard.press('Enter');
  await expect(bring(other).getByRole('alert')).toContainText('That password does not open this case.');
  await bring(other).getByLabel('Its password').fill(PASSWORD);
  await other.keyboard.press('Enter');
  await expect(bring(other).getByRole('heading', { name: EXAMPLE })).toBeVisible();
  const saves = bring(other).getByRole('radio');
  await expect(saves).toHaveCount(2);
  await expect(saves.first()).toBeChecked();
  await bring(other).getByRole('button', { name: 'Bring it back' }).click();

  // it opens beside nothing, whole, and goes on with the same saves
  await expect(bring(other)).toBeHidden({ timeout: 60_000 });
  await expect(other.locator('[data-guide="start.case"]')).toContainText(EXAMPLE);
  await expect(button(other)).toContainText('Saved');
  [{ id: cases.heron }] = (await heron.ask('GET', '/api/cases')).filter((one) => one.name === EXAMPLE);
  expect((await state(heron)).last.id).toBe((await state(kestrel)).last.id);
});

/** What a case holds, as both people should end with it: every record, its fields, and every tie. */
async function held(computer) {
  const { items } = await computer.ask('GET', on(computer, '/catalog/entities?limit=500'));
  const { links } = await computer.ask('GET', on(computer, '/graph?limit=500'));
  return {
    records: Object.fromEntries(items.map(({ id, type, label, attrs }) => [id, { type, label, attrs }]).sort()),
    ties: links.map(({ from_id: from, to_id: to, type }) => `${from} ${type} ${to}`).sort(),
    notes: (await computer.ask('GET', on(computer, '/notes'))).text,
  };
}
const named = (said, label) => Object.entries(said.records).find(([, one]) => one.label === label) ?? [];

test('two people change it at once, put it together, and hold the same case', async ({ page, context }) => {
  await sit(page, kestrel);
  const other = await context.newPage();
  await sit(other, heron);
  const sentence = 'The launch lies on the quay.';
  await kestrel.ask('PUT', on(kestrel, '/notes'), { text: `# Notes\n\n${sentence}\n\nNothing else yet.\n` });
  await page.reload();
  await save(page);

  // only one of them worked: the other gets it in one press
  await expect(async () => {
    await other.reload();
    await expect(button(other)).toContainText('Kestrel', { timeout: 3000 });
  }).toPass({ timeout: 30_000 });
  await button(other).click();
  await panel(other).getByRole('button', { name: 'Get it' }).click();
  await expect(panel(other).getByRole('heading', { name: 'You have it all' })).toBeVisible({ timeout: 60_000 });
  await expect.poll(async () => (await heron.ask('GET', on(heron, '/notes'))).text).toContain(sentence);
  const start = await held(kestrel);
  expect(Object.keys(start.records).length).toBeGreaterThan(50);
  expect(start.ties.length).toBeGreaterThan(10);
  expect(await held(heron)).toEqual(start);

  // both at once: one thing changed twice, and something new on each side
  const [launch] = named(start, 'The launch');
  await heron.ask('PATCH', on(heron, `/entities/${launch}`), { attrs: { lat: 29.6725, lon: -84.8641 } });
  await heron.ask('PUT', on(heron, '/notes'), { text: `# Notes\n\n${sentence}\n\nNothing else yet.\n\nThe pier is gone.\n` });
  await file(heron, 'place', 'The old pier', { lat: 29.6731, lon: -84.8612 });
  await kestrel.ask('PATCH', on(kestrel, `/entities/${launch}`), { attrs: { lat: 29.6712, lon: -84.8661 } });
  await file(kestrel, 'place', 'The quay', { lat: 29.6709, lon: -84.8667 });
  await other.reload();
  await save(other);
  await page.reload();
  await save(page, 'Save mine too', 'Heron worked on it too');

  await button(page).click();
  await panel(page).getByRole('button', { name: 'Put together' }).click();
  const view = page.getByRole('dialog', { name: 'Heron worked on this case too' });
  const together = view.getByRole('button', { name: 'Put together' });
  await expect(view.getByRole('heading', { name: 'Where is “The launch”?' })).toBeVisible({ timeout: 60_000 });
  await expect(view).toContainText('One needs you.');
  await expect(together).toBeDisabled();

  // Later changes nothing, and the question waits
  await page.keyboard.press('Escape');
  await expect(view).toBeHidden();
  expect((await held(kestrel)).records[launch].attrs.lat).toBe(29.6712);
  await button(page).click();
  await panel(page).getByRole('button', { name: 'Put together' }).click();
  await expect(view.getByRole('heading', { name: 'Where is “The launch”?' })).toBeVisible({ timeout: 60_000 });
  await page.keyboard.press('2');
  await together.click();
  await expect(view).toBeHidden({ timeout: 60_000 });
  const joined = await held(kestrel);
  expect(joined.records[launch].attrs).toMatchObject({ lat: 29.6725, lon: -84.8641 });
  for (const label of ['The old pier', 'The quay']) expect(named(joined, label), label).toHaveLength(2);
  expect(joined.notes).toContain('The pier is gone.');

  // saved, it is the other person's to get, and nobody has anything left to say
  await save(page);
  await other.reload();
  await expect(async () => {
    await other.reload();
    await expect(button(other)).toContainText('Kestrel', { timeout: 3000 });
  }).toPass({ timeout: 30_000 });
  await button(other).click();
  await panel(other).getByRole('button', { name: 'Get it' }).click();
  await expect(panel(other).getByRole('heading', { name: 'You have it all' })).toBeVisible({ timeout: 60_000 });
  expect(await held(heron)).toEqual(await held(kestrel));
  for (const one of [kestrel, heron]) expect(await state(one)).toMatchObject({ due: null, theirs: null, error: '' });
});

test('one case is shared alone, under its own password, and its earlier saves stay', async ({ page, context }) => {
  const listed = (name) => readdirSync(join(shared.home, name), { recursive: true }).sort();
  const before = listed('Shared drive');
  const secret = 'only for the desk';
  await sit(page, kestrel);
  await button(page).click();
  await panel(page).getByRole('button', { name: 'Options' }).click();
  await panel(page).getByRole('button', { name: 'Share this case…' }).click();
  await panel(page).getByRole('button', { name: 'Choose…' }).click();
  const walk = page.getByRole('dialog', { name: 'Where to save this case' });
  await walk.getByRole('button', { name: 'For the desk' }).click();
  await walk.getByRole('button', { name: 'Save it here' }).click();
  await panel(page).getByRole('button', { name: 'Use this place' }).click();
  await panel(page).getByLabel('A new password, for this share').fill(secret);
  await panel(page).getByLabel('The same again').fill(secret);
  await panel(page).getByRole('button', { name: /^Share\b/ }).last().click();
  await expect(panel(page).getByRole('heading', { name: 'Shared', exact: true })).toBeVisible({ timeout: 60_000 });
  await expect(panel(page)).toContainText(join(shared.home, 'For the desk'));
  expect((await state(kestrel)).due).toBeNull();
  expect(listed('Shared drive')).toEqual(before);
  expect((await ownPlace(page)).path).toBe(join(shared.home, 'Shared drive'));

  const other = await context.newPage();
  await sit(other, heron);
  await other.locator('[data-guide="start.case"]').click();
  await other.getByRole('button', { name: 'Bring a case back' }).first().click();
  await lookIn(other, 'For the desk');
  await expect(bring(other).getByRole('heading', { name: 'A locked case' })).toBeVisible();
  for (const [typed, opens] of [[PASSWORD, false], [secret, true]]) {
    await bring(other).getByLabel('Its password').fill(typed);
    await other.keyboard.press('Enter');
    if (opens) await expect(bring(other).getByRole('heading', { name: EXAMPLE })).toBeVisible();
    else await expect(bring(other).getByRole('alert')).toContainText('That password does not open this case.');
  }
  expect(await ownPlace(other)).toBeNull();
});
