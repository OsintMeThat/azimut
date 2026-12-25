import { expect, test } from '@playwright/test';
import { CASE_ID } from './app.fixture.js';
import { installWallFixture } from './wall.fixture.js';

/**
 * A wall handed over and one brought in: what leaves is listed before it does, a file is
 * compared before any of it enters, and one press takes it back out; a pasted list goes the same
 * way. The server's answers are
 * played here; what it writes is tested beside it (`tests/test_wallexchange.py`).
 */
const at = (x, y) => ({ x, y, auto: false });
const ENTITIES = [
  { id: 'per_radko', type: 'person', label: 'Radko Vescar' },
  { id: 'per_ilse', type: 'person', label: 'Ilse Corvane' },
  { id: 'per_ilen', type: 'person', label: 'Ilen Corin' },
];
/** What Ilen Corin, who has no card here, told of the two who have. */
const TOLD = {
  id: 'clm_told', label: '', states: 'associated-with', value: 'colleague', about: 'per_radko', joins: 'per_ilse', at: null, when: null, ends: null,
  count: null, condition: null, confidence: 'probable', method: null, verbatim: null, cites: ['per_ilen'], contradicts: [], status: 'confirmed', by: 'user',
};
const WALL = {
  name: 'Front north',
  spec: {
    view: 'people', day: '2026-03-20',
    people: { cards: { per_radko: at(0, 0), per_ilse: at(420, 0) }, groups: [], free: [], lines: [], hidden: [] },
    orbat: { roots: [], sides: {}, folds: {}, hidden: [], loose: [], order: {} }, family: { roots: [], folds: {} }, show: {}, camera: {},
  },
};
const side = (text, more = {}) => ({ text, when: null, confidence: null, sources: [], ...more });
const line = (id, state, more) => ({
  id, state, kind: 'fact', title: '', text: '', why: '', unsure: false, needs: [], when: null, yours: null, theirs: null, choices: [], pick: null, ...more,
});
const LINES = [
  line('field:r:born', 'clash', {
    kind: 'field', title: 'When Radko Vescar was born', text: 'The other one is kept in the note', choices: ['mine', 'theirs'],
    yours: side('1981'), theirs: side('1979-04-02'),
  }),
  line('thing:o', 'new', { kind: 'thing', type: 'person', thing: 'o', title: 'Oona Velt', choices: ['add', 'leave'], pick: 'add' }),
  line('fact:s0', 'new', {
    title: 'Oona Velt is the partner of Radko Vescar, married', needs: ['o'], choices: ['add', 'leave'], pick: 'add',
    theirs: side('Radko Vescar', { confidence: 'probable', sources: ['Front south'] }),
  }),
  line('thing:r', 'same', { kind: 'thing', type: 'person', thing: 'r', title: 'Radko Vescar', why: 'Same name', text: 'Nothing new', ours: { id: 'per_radko', label: 'Radko Vescar' } }),
];

async function install(page) {
  const held = await installWallFixture(page, { entities: ENTITIES, statements: [TOLD], walls: [WALL] });
  const sent = { previews: [], files: [], compared: [], brought: [], undone: 0 };
  const walls = `**/api/cases/${CASE_ID}/walls`;
  const asked = (route) => JSON.parse(/name="asked"\r\n\r\n(.*?)\r\n--/s.exec(route.request().postData())[1]);
  await page.route(`${walls}/*/send/preview`, (route) => {
    const body = route.request().postDataJSON();
    sent.previews.push(body);
    const left = [['phones, plates and account numbers', 2, 'identifiers'], ['homes', 1, 'homes'], ['words that would give one away', 1, 'identifiers'], ['names of witnesses', 1, 'witnesses']];
    return route.fulfill({ json: {
      file: 'Front north.azimut-wall', title: 'Front north', ended: 2, bytes: 18_400, loses: '', table: null, inside: [{ count: 2, what: 'people', names: ['Radko Vescar', 'Ilse Corvane'] }],
      left: left.filter(([, , key]) => body.keep[key]).map(([what, count]) => ({ what, count })),
    } });
  });
  await page.route(`${walls}/*/send`, (route) => {
    sent.files.push(route.request().postDataJSON());
    return route.fulfill({ json: { file: 'Front north.azimut-wall', path: 'exports', bytes: 18_400 } });
  });
  await page.route(`${walls}/bring/plan`, (route) => {
    sent.compared.push(route.request().postData());
    return route.fulfill({ json: {
      format: 'wall', file: 'Front south.azimut-wall', title: 'Front south', sender: 'South desk', word: '', table: null, digest: 'd1',
      lines: LINES, layout: false, view: 'people', left: [],
    } });
  });
  await page.route(`${walls}/bring`, (route) => {
    sent.brought.push(asked(route));
    held.entities.set('per_oona', { id: 'per_oona', type: 'person', label: 'Oona Velt', attrs: {}, status: 'confirmed', by: 'wall-import', picture: null, point: null, proofs: 0 });
    held.links.push({ id: 'lnk_oona', type: 'partner-of', from: 'per_oona', to: 'per_radko', confidence: null, nature: 'married', status: 'confirmed', by: 'wall-import' });
    return route.fulfill({ json: {
      source: 'pub_south', receipt: { made: ['per_oona'], links: ['lnk_oona'], fields: {}, rated: {}, images: [] }, counts: { things: 1, facts: 1, matched: 1 }, skipped: [],
      layout: { view: 'people', day: null, cards: { per_oona: at(0, 0) }, place: [], groups: [], free: [], lines: [], roots: [], loose: [], sides: {}, folds: {}, order: {}, family: [], pinned: [], beside: [] },
    } });
  });
  await page.route(`${walls}/bring/undo`, async (route) => {
    sent.undone += 1;
    // hundreds of cards take seconds to go
    await new Promise((resolve) => { setTimeout(resolve, 1500); });
    held.entities.delete('per_oona');
    held.links = held.links.filter((link) => link.id !== 'lnk_oona');
    return route.fulfill({ json: { trash: 'trash_south', links: [], kept: 0 } });
  });
  await page.goto('/#wall');
  await page.getByRole('button', { name: 'Open Front north' }).click();
  await expect(page.locator('[data-card][aria-label^="Radko Vescar"]')).toBeVisible();
  return { held, sent };
}

test('numbers and homes stay unless they are let out, and the file is listed before it is made', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const { sent } = await install(page);
  await page.getByRole('button', { name: 'Share' }).click();
  const box = page.getByRole('dialog', { name: 'Share this wall' });
  await expect(box.getByText('phones, plates and account numbers (2)')).toBeVisible();
  await expect(box.getByText('homes', { exact: true })).toBeVisible();
  expect(sent.previews.at(-1).keep).toEqual({ identifiers: true, homes: true, notes: true, births: true, witnesses: true, sources: false });
  await expect(box.getByText('Ends given for 2 answers the case knows have changed')).toBeVisible();
  await expect(box.getByText('names of witnesses', { exact: true })).toBeVisible();
  await box.getByRole('checkbox', { name: /Names of witnesses/ }).uncheck();
  await expect(box.getByText('names of witnesses', { exact: true })).toHaveCount(0);

  await box.getByRole('checkbox', { name: /Phones, plates and accounts/ }).uncheck();
  await expect(box.getByText(/phones, plates/)).toHaveCount(0);
  await expect(box.getByText('homes', { exact: true })).toBeVisible();
  expect(sent.files).toHaveLength(0);

  await box.getByLabel('From').fill('North desk');
  await box.getByRole('button', { name: 'Save the file' }).click();
  await expect(box).toHaveCount(0);
  expect(sent.files).toEqual([expect.objectContaining({ format: 'wall', sender: 'North desk', keep: expect.objectContaining({ identifiers: false, homes: true }) })]);
});

test('a file is compared, decided and brought in, and one press takes it back', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const { sent } = await install(page);
  await page.getByRole('button', { name: 'Share' }).click();
  const box = page.getByRole('dialog', { name: 'Share this wall' });
  await box.getByRole('tab', { name: 'Bring in' }).click();
  await box.getByLabel('File to bring in').setInputFiles({ name: 'Front south.azimut-wall', mimeType: 'application/zip', buffer: Buffer.from('PK') });

  const born = box.getByRole('radiogroup', { name: 'When Radko Vescar was born' });
  await expect(born.getByText('The other one is kept in the note')).toBeVisible();
  await expect(born.getByText('Keep both')).toHaveCount(0);
  const go = box.getByRole('button', { name: 'Bring in', exact: true });
  await expect(go).toBeDisabled();
  await born.getByRole('radio', { name: /1979/ }).click();
  await box.getByRole('radio', { name: 'This wall' }).click();
  await go.click();

  await expect(box).toHaveCount(0);
  await expect(page.locator('[data-card][aria-label^="Oona Velt"]')).toBeVisible();
  expect(sent.brought).toEqual([expect.objectContaining({ digest: 'd1', sender: 'South desk', choices: { 'field:r:born': 'theirs' } })]);

  await page.keyboard.press('Control+z');
  await expect(page.getByText('Taking Front south.azimut-wall back out…')).toBeVisible();
  await expect(page.locator('[data-card][aria-label^="Oona Velt"]')).toHaveCount(0);
  expect(sent.undone).toBe(1);
  await expect(page.getByText('Taking Front south.azimut-wall back out…')).toHaveCount(0);
});

test('a list is pasted, shown as it is read, and compared like a file', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const { sent } = await install(page);
  await page.getByRole('button', { name: 'Share' }).click();
  const box = page.getByRole('dialog', { name: 'Share this wall' });
  await box.getByRole('tab', { name: 'Bring in' }).click();
  await expect(box.getByRole('button', { name: 'Or paste a list' })).toBeVisible();
  await page.evaluate(() => {
    const clipboardData = new DataTransfer();
    clipboardData.setData('text/plain', '41st Mechanized Brigade\n    1st Battalion\n        A Company\n    2nd Battalion');
    // Firefox ignores `clipboardData` given to the constructor
    (document.activeElement ?? document.body).dispatchEvent(Object.assign(new Event('paste', { bubbles: true, cancelable: true }), { clipboardData }));
  });
  const read = box.getByRole('list', { name: 'As it is read' }).getByRole('listitem');
  await expect(read).toHaveText(['41st Mechanized Brigade', '1st Battalion', 'A Company', '2nd Battalion']);
  // the wall behind opened no box of its own for it: the only one is its bar's
  await expect(page.getByRole('search')).toHaveCount(1);

  await box.getByLabel('The list').fill('41st Mechanized Brigade\n    1st Battalion');
  await expect(read).toHaveCount(2);
  expect(sent.compared).toHaveLength(0);
  await box.getByRole('button', { name: 'Compare with the case' }).click();
  await expect(box.getByRole('radiogroup', { name: 'When Radko Vescar was born' })).toBeVisible();
  expect(sent.compared[0]).toContain('"format":"azimut-list"');
  await box.getByRole('button', { name: 'The list' }).click();
  await expect(read).toHaveCount(2);
});
