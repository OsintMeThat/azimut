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
const all = (computer, type) => computer.ask('GET', on(computer, `/graph/entities?type=${type}`));

async function sit(page, computer) {
  await page.addInitScript((last) => {
    if (last) localStorage.setItem('azimut:lastCase', last);
    localStorage.setItem('azimut:post-extension', 'not-now');
  }, cases[computer.name] ?? '');
  await page.goto(computer.page);
}

/** Save from the button, whatever its panel calls the press, and see it done. */
async function save(page, label = /^Save\b/) {
  await button(page).click();
  await panel(page).getByRole('button', { name: label }).last().click();
  await expect(panel(page).getByRole('heading', { name: 'Saved' })).toBeVisible({ timeout: 60_000 });
  await page.keyboard.press('Escape');
  await expect(panel(page)).toBeHidden();
}

test.beforeAll(async ({}, info) => {
  const pages = info.project.use.baseURL;
  shared = disk();
  mkdirSync(join(shared.home, 'Shared drive'));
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
  await expect(panel(page).getByRole('heading', { name: 'Saved' })).toBeVisible({ timeout: 60_000 });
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
  await bring(other).getByText('Another folder', { exact: true }).click();
  const look = other.getByRole('dialog', { name: 'Where to save your cases' });
  await look.getByRole('button', { name: 'Shared drive' }).click();
  await look.getByRole('button', { name: 'Save them here' }).click();
  await bring(other).getByRole('button', { name: 'Use this place' }).click();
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
