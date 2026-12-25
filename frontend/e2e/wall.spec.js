import { expect, test } from '@playwright/test';
import { installWallFixture } from './wall.fixture.js';

/**
 * The first minutes of somebody who has never seen a wall: a new one, two people, how they are
 * tied, since when, a step back, and the page opened again. Only a browser lays the cards out,
 * so only here does a line go from one to the other.
 */
/** By its own name: a card may also say the unit of another under it. */
const card = (page, name) => page.locator(`[data-card][aria-label^="${name}"]`);
const saved = (held, check) => expect.poll(() => check([...held.walls.values()][0]?.spec)).toBeTruthy();

async function openWalls(page) {
  await page.goto('/#wall');
  await expect(page.getByRole('heading', { name: 'Start a wall' })).toBeVisible();
}
const middle = async (locator) => {
  const box = await locator.boundingBox();
  return { x: box.x + box.width / 2, y: box.y + box.height / 2, box };
};
/** Pull the dot of a card, found at its right edge, to a point. */
async function pull(page, from, to) {
  await from.hover();
  const dot = await middle(from.locator('.dot.r'));
  await page.mouse.move(dot.x, dot.y);
  await page.mouse.down();
  await page.mouse.move((dot.x + to.x) / 2, (dot.y + to.y) / 2, { steps: 4 });
  await page.mouse.move(to.x, to.y, { steps: 4 });
  await page.mouse.up();
}

test('a newcomer adds two people, ties them, dates the tie, takes it back, and finds it all again', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const held = await installWallFixture(page);
  await openWalls(page);
  await page.getByRole('button', { name: /People and links/ }).click();

  // an empty wall says how it starts, and the field of the box has the keyboard
  await page.getByRole('button', { name: 'Create a person' }).click();
  const box = page.getByRole('dialog', { name: 'New person' });
  await expect(box.getByRole('textbox', { name: 'Name' })).toBeFocused();
  await page.keyboard.type('Radko Vescar');
  await page.keyboard.press('Enter');
  await expect(card(page, 'Radko Vescar')).toBeVisible();
  await expect(box).toHaveCount(0);

  // the next one is dragged out of the bar, onto the ground
  const person = await middle(page.getByRole('toolbar', { name: 'Put on the wall' }).getByRole('button', { name: 'Person' }));
  await page.mouse.move(person.x, person.y);
  await page.mouse.down();
  await page.mouse.move(400, 300, { steps: 4 });
  await page.mouse.move(980, 560, { steps: 4 });
  await expect(page.getByRole('status').filter({ hasText: 'New person' })).toContainText('Here');
  await page.mouse.up();
  await expect(box.getByRole('textbox', { name: 'Name' })).toBeFocused();
  await page.keyboard.type('Ilen Vescar');
  await page.keyboard.press('Enter');
  await expect(card(page, 'Ilen Vescar')).toBeVisible();
  const put = await middle(card(page, 'Ilen Vescar'));
  expect(Math.hypot(put.x - 980, put.y - 560)).toBeLessThan(60);
  expect(held.links).toHaveLength(0);

  // how they are tied, and since when
  await pull(page, card(page, 'Radko Vescar'), await middle(card(page, 'Ilen Vescar')));
  const words = page.getByRole('dialog', { name: 'How they are tied' });
  await expect(words.getByRole('option', { name: 'is a parent of' })).toBeVisible();
  await words.getByLabel('Since when').fill('12/03/2026');
  await words.getByRole('option', { name: 'works with' }).click();
  await expect(page.getByRole('button', { name: 'Radko Vescar works with Ilen Vescar', exact: true })).toBeVisible();
  await expect.poll(() => held.statements).toHaveLength(1);
  expect(held.statements[0]).toMatchObject({ states: 'associated-with', when: { start: '2026-03-12' } });

  // one step back, and again
  await page.keyboard.press('Control+z');
  await expect(page.locator('.tag')).toHaveCount(0);
  await expect.poll(() => held.statements).toHaveLength(0);
  await page.keyboard.press('Control+Shift+z');
  await expect(page.locator('.tag')).toHaveCount(1);

  // the page loaded again comes back to the wall, with its cards where they were
  await saved(held, (spec) => Object.keys(spec?.people.cards ?? {}).length === 2);
  const before = await card(page, 'Ilen Vescar').boundingBox();
  await page.reload();
  await expect(card(page, 'Ilen Vescar')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Radko Vescar works with Ilen Vescar', exact: true })).toBeVisible();
  const after = await card(page, 'Ilen Vescar').boundingBox();
  expect(Math.abs(after.x - before.x) + Math.abs(after.y - before.y)).toBeLessThan(6);
});

const PEOPLE = [
  { id: 'per_a001', type: 'person', label: 'Ilse Corvane' },
  { id: 'per_b001', type: 'person', label: 'Hedda Corvane' },
  { id: 'org_c001', type: 'organization', label: 'Quillmere Archive' },
];
const spec = (cards, more = {}) => ({
  view: 'people', day: null, people: { cards, groups: [], free: [], lines: [], hidden: [], ...more }, orbat: { roots: [], sides: {}, folds: {}, hidden: [], loose: [], order: {} }, family: { roots: [], folds: {} }, show: {}, camera: {},
});

test('a new card is tied to the one picked as it is created, by the keyboard too', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const held = await installWallFixture(page, { entities: PEOPLE, walls: [{ name: 'North', spec: spec({ per_a001: { x: 0, y: 0 }, per_b001: { x: 520, y: 0 } }) }] });
  await openWalls(page);
  await page.getByRole('button', { name: 'Open North' }).click();
  await card(page, 'Ilse Corvane').click();
  await page.keyboard.press('+');
  const box = page.getByRole('dialog', { name: 'New person' });
  await expect(box.locator('.target')).toHaveText(/Ilse Corvane/);
  await page.keyboard.type('Oren Falk');
  await box.getByRole('button', { name: 'works with' }).click();
  await box.getByRole('button', { name: /^Create/ }).click();
  await expect(page.getByRole('button', { name: /^(Oren Falk works with Ilse Corvane|Ilse Corvane works with Oren Falk)$/ })).toBeVisible();
  await expect.poll(() => held.links.map((link) => link.type)).toEqual(['associated-with']);

  // a click on another card, and the next one is tied to that one
  await page.getByRole('toolbar', { name: 'Put on the wall' }).getByRole('button', { name: 'Organization' }).click();
  const firm = page.getByRole('dialog', { name: 'New organization' });
  await expect(firm.locator('.target')).toHaveText(/Oren Falk/);
  await card(page, 'Hedda Corvane').click();
  await expect(firm.locator('.target')).toHaveText(/Hedda Corvane/);
  await page.keyboard.type('Halven Freight');
  await page.keyboard.press('Enter');
  await expect(card(page, 'Halven Freight')).toBeVisible();
  await expect.poll(() => held.links).toHaveLength(2);
  expect([held.links[1].from, held.links[1].to]).toContain('per_b001');

  // one step each
  await page.keyboard.press('Control+z');
  await expect(card(page, 'Halven Freight')).toHaveCount(0);
  await expect.poll(() => held.links).toHaveLength(1);
});

test('a tie let go on the ground asks who stands there, and a card off the wall stays in the case', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const held = await installWallFixture(page, { entities: PEOPLE, walls: [{ name: 'North', spec: spec({ per_a001: { x: 0, y: 0 } }) }] });
  await openWalls(page);
  await page.getByRole('button', { name: 'Open North' }).click();
  const ilse = card(page, 'Ilse Corvane');
  await expect(ilse).toBeVisible();
  // the field of the bar has the keyboard, as while something is looked for
  await page.keyboard.press('/');
  await expect(page.getByRole('combobox', { name: 'Find on the wall and in the case' })).toBeFocused();
  const at = await middle(ilse);
  await pull(page, ilse, { x: at.x + 330, y: at.y + 40 });

  // the keyboard is in it, wherever it was, and the case holds her already: she is offered before a new one
  await expect(page.getByRole('dialog', { name: 'New person' }).getByRole('textbox', { name: 'Name' })).toBeFocused();
  await page.getByRole('toolbar', { name: 'Put on the wall' }).getByRole('button', { name: 'Organization' }).click();
  const firm = page.getByRole('dialog', { name: 'New organization' });
  await page.keyboard.type('quill');
  await firm.getByRole('button', { name: 'has member' }).click();
  await firm.getByRole('button', { name: /Quillmere Archive/ }).click();
  await expect(page.getByRole('button', { name: 'Ilse Corvane member of Quillmere Archive' })).toBeVisible();
  await expect.poll(() => held.links.map((link) => [link.type, link.from, link.to])).toEqual([['member-of', 'per_a001', 'org_c001']]);

  // it is picked, clear of the panel that says who it is
  await expect(card(page, 'Quillmere Archive')).toBeFocused();
  await card(page, 'Quillmere Archive').click();
  await page.keyboard.press('Delete');
  await expect(card(page, 'Quillmere Archive')).toHaveCount(0);
  await expect(page.getByText('Quillmere Archive is off this wall, and still in the case.')).toBeVisible();
  expect(held.entities.has('org_c001')).toBe(true);
  await expect.poll(() => held.links).toHaveLength(1);
  // the way back in is on the card it was tied to
  await expect(page.getByRole('button', { name: 'Tied to 1 not on this wall' })).toBeVisible();
});

test('cards are dragged, grouped and laid out, each a step of Undo', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const held = await installWallFixture(page, { entities: PEOPLE, walls: [{ name: 'North', spec: spec({ per_a001: { x: 0, y: 0 }, per_b001: { x: 260, y: 0 }, org_c001: { x: 0, y: 300 } }) }] });
  await openWalls(page);
  await page.getByRole('button', { name: 'Open North' }).click();
  const hedda = card(page, 'Hedda Corvane');
  const start = await middle(hedda);
  await page.mouse.move(start.x, start.y);
  await page.mouse.down();
  await page.mouse.move(start.x + 90, start.y + 130, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => Math.round((await middle(hedda)).x - start.x)).toBeGreaterThan(80);
  // a drag is not a press: no card opened
  await expect(page.locator('.wall-card')).toHaveCount(0);

  await page.keyboard.press('Control+a');
  await expect(page.getByText('3 picked')).toBeVisible();
  await page.getByRole('button', { name: 'Group' }).click();
  await page.getByRole('textbox', { name: 'Name of the group' }).fill('The Corvanes');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'The Corvanes' })).toBeVisible();
  await saved(held, (now) => now?.people.groups[0]?.name === 'The Corvanes' && now.people.groups[0].of.length === 3);

  await page.keyboard.press('Control+z');
  await page.keyboard.press('Control+z');
  await expect(page.getByRole('button', { name: 'The Corvanes' })).toHaveCount(0);
  await page.keyboard.press('Control+z');
  await expect.poll(async () => Math.abs(Math.round((await middle(hedda)).x - start.x))).toBeLessThan(3);
});

test('the panel steps aside while the other card of a way is asked for', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await installWallFixture(page, { entities: PEOPLE, walls: [{ name: 'North', spec: spec({ per_a001: { x: 0, y: 0 }, per_b001: { x: 560, y: 0 }, org_c001: { x: 0, y: 200 } }) }] });
  await openWalls(page);
  await page.getByRole('button', { name: 'Open North' }).click();
  await card(page, 'Ilse Corvane').click();
  const panel = page.locator('.wall-card');
  await expect(panel).toBeVisible();
  await page.keyboard.press('w');
  await expect(page.getByText('Press the card to reach from Ilse Corvane.')).toBeVisible();
  await expect(panel).toBeHidden();
  await page.keyboard.press('Escape');
  await expect(panel).toBeVisible();

  await page.keyboard.press('w');
  await card(page, 'Hedda Corvane').click();
  await expect(page.getByRole('region', { name: 'The way from Ilse Corvane to Hedda Corvane' })).toBeVisible();
  await expect(panel).toBeVisible();
});

test('a tie is filed with the words and the day typed, from the keyboard alone', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const held = await installWallFixture(page, { entities: PEOPLE, walls: [{ name: 'North', spec: spec({ per_a001: { x: 0, y: 0 }, per_b001: { x: 400, y: 0 } }) }] });
  await openWalls(page);
  await page.getByRole('button', { name: 'Open North' }).click();
  await pull(page, card(page, 'Ilse Corvane'), await middle(card(page, 'Hedda Corvane')));
  const words = page.getByRole('dialog', { name: 'How they are tied' });
  await expect(words.getByRole('textbox', { name: 'How they are tied, in your words' })).toBeFocused();
  await page.keyboard.type('owes money to');
  // a press on the ground drops nothing
  await page.mouse.click(700, 650);
  await expect(words.getByRole('textbox', { name: 'How they are tied, in your words' })).toHaveValue('owes money to');
  await words.getByLabel('Since when').click();
  await page.keyboard.type('2012');
  await page.keyboard.press('Enter');
  await expect(words).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Ilse Corvane owes money to Hedda Corvane', exact: true })).toBeVisible();
  await expect.poll(() => held.statements).toMatchObject([{ states: 'associated-with', value: 'owes money to', when: { raw: '2012' } }]);
});

test('a wall opens where its names can be read, and one with nothing on it is not kept', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const entities = Array.from({ length: 60 }, (_, i) => ({ id: `per_${String(i).padStart(4, '0')}`, type: 'person', label: `Somebody ${i}` }));
  const cards = Object.fromEntries(entities.map(({ id }, i) => [id, { x: (i % 10) * 420, y: Math.floor(i / 10) * 260 }]));
  const links = [3, 4, 41, 52, 53].map((i) => ({ id: `lnk_t${i}`, type: 'associated-with', from: 'per_0044', to: entities[i].id }));
  const held = await installWallFixture(page, { entities, links, walls: [{ name: 'North', spec: { ...spec(cards), view: 'family' } }] });
  await openWalls(page);
  await expect(page.getByText(/^People · 60 cards/)).toBeVisible();
  await page.getByRole('button', { name: 'Open North' }).click();
  const most = card(page, 'Somebody 44');
  await expect(most).toBeInViewport();
  const letters = () => most.locator('b').first().evaluate((name) => name.getBoundingClientRect().height / name.offsetHeight * parseFloat(getComputedStyle(name).fontSize));
  expect(await letters()).toBeGreaterThanOrEqual(11);
  // all of it, one press away
  await page.keyboard.press('0');
  await expect(card(page, 'Somebody 0,')).toBeInViewport();
  await expect(card(page, 'Somebody 59')).toBeInViewport();

  await page.getByRole('button', { name: 'Walls', exact: true }).click();
  for (let i = 0; i < 2; i += 1) {
    await page.getByRole('button', { name: /People and links/ }).first().click();
    await expect(page.getByRole('button', { name: 'Create a person' })).toBeVisible();
    await page.getByRole('button', { name: 'Walls', exact: true }).click();
    await expect(page.getByRole('heading', { name: 'Start a wall' })).toBeVisible();
  }
  expect([...held.walls.keys()]).toEqual(['North']);
  // left for the list, the page loaded again stays on the list
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Start a wall' })).toBeVisible();
});

test('leaving a wall loses no words, and a list being added stops there, says so and can be undone', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const held = await installWallFixture(page, { entities: PEOPLE, walls: [{ name: 'North', spec: spec({ per_a001: { x: 0, y: 0 } }) }] });
  await openWalls(page);
  await page.getByRole('button', { name: 'Open North' }).click();
  await expect(card(page, 'Ilse Corvane')).toBeVisible();

  // the note is written in while the wall is looked at elsewhere, then the wall is left
  await page.getByRole('toolbar', { name: 'Put on the wall' }).getByRole('button', { name: 'Note' }).click();
  const words = page.getByRole('textbox', { name: 'The note' });
  await words.pressSequentially('Who paid');
  await page.mouse.move(900, 500);
  for (let i = 0; i < 8; i += 1) await page.mouse.wheel(700, 10);
  await expect(card(page, 'Ilse Corvane')).toHaveCount(0);
  await expect(words).not.toBeInViewport();
  await page.keyboard.type(' for the boat?');
  await page.getByRole('button', { name: 'Walls', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'Start a wall' })).toBeVisible();
  expect(held.walls.get('North').spec.people.free.map((note) => note.text)).toEqual(['Who paid for the boat?']);

  await page.getByRole('button', { name: 'Open North' }).click();
  let asked = 0;
  let go;
  const second = new Promise((done) => (go = done));
  await page.route('**/entities', async (route) => {
    if (route.request().method() === 'POST' && (asked += 1) === 2) await second;
    return route.fallback();
  });
  const field = page.getByRole('combobox', { name: 'Find on the wall and in the case' });
  await field.click();
  await field.evaluate((node) => {
    const data = new DataTransfer();
    data.setData('text/plain', 'Oren Falk\nTilda Quist\nJosse Marn');
    const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true });
    Object.defineProperty(event, 'clipboardData', { value: data });
    node.dispatchEvent(event);
  });
  await expect(field).toHaveValue('Oren Falk and 2 more');
  await field.press('Enter');
  await expect.poll(() => asked).toBe(2);
  await page.getByRole('button', { name: 'Walls', exact: true }).click();
  go();
  await expect(page.getByText('“Added 3 cards” was stopped as you left the wall. Done in the case before that: Added Oren Falk; Added Tilda Quist. The rest was not.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Start a wall' })).toBeVisible();
  const names = () => [...held.entities.values()].map((one) => one.label);
  expect(names()).toEqual(expect.arrayContaining(['Oren Falk', 'Tilda Quist']));
  expect(names()).not.toContain('Josse Marn');
  await page.getByRole('button', { name: 'Undo', exact: true }).click();
  await expect.poll(names).toHaveLength(PEOPLE.length);
});
